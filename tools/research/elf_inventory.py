"""Static ELF/dependency inventory. Candidate providers are not runtime bindings."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path, PureWindowsPath
import sys

from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
from project_paths import PROJECT_ROOT
from tools.research.inventory import digest
from tools.research.knowledge_map import load_inventories


def inspect_elf(path):
    with path.open('rb') as stream:
        if stream.read(4) != b'\x7fELF':
            return None
        stream.seek(0)
        elf = ELFFile(stream)
        dynamic = elf.get_section_by_name('.dynamic')
        needed, soname, runtime_paths, init = [], None, [], []
        if dynamic:
            for tag in dynamic.iter_tags():
                kind = tag.entry.d_tag
                if kind == 'DT_NEEDED':
                    needed.append(tag.needed)
                elif kind == 'DT_SONAME':
                    soname = tag.soname
                elif kind in ('DT_RPATH', 'DT_RUNPATH'):
                    runtime_paths.append(getattr(tag, 'rpath', getattr(tag, 'runpath', None)))
                elif kind in ('DT_INIT', 'DT_INIT_ARRAY', 'DT_INIT_ARRAYSZ'):
                    init.append({'tag': kind, 'value': tag.entry.d_val})
        imports, exports = [], []
        symbols = elf.get_section_by_name('.dynsym')
        if symbols:
            for symbol in symbols.iter_symbols():
                if not symbol.name:
                    continue
                binding = symbol['st_info']['bind']
                record = {'name': symbol.name, 'binding': binding,
                          'type': symbol['st_info']['type'], 'value': symbol['st_value'],
                          'visibility': symbol['st_other']['visibility']}
                if symbol['st_shndx'] == 'SHN_UNDEF':
                    imports.append(record)
                elif binding in ('STB_GLOBAL', 'STB_WEAK'):
                    exports.append(record)
        relocations = Counter()
        for section in elf.iter_sections():
            if isinstance(section, RelocationSection):
                for rel in section.iter_relocations():
                    relocations[f'{section.name}:{rel["r_info_type"]}'] += 1
        segments, interpreter = [], None
        for segment in elf.iter_segments():
            if segment['p_type'] == 'PT_LOAD':
                segments.append({key: segment[key] for key in
                                 ('p_vaddr', 'p_memsz', 'p_filesz', 'p_offset', 'p_flags', 'p_align')})
            elif segment['p_type'] == 'PT_INTERP':
                interpreter = segment.get_interp_name()
        return {'path': path.relative_to(PROJECT_ROOT).as_posix(), 'sha256': digest(path),
                'class': elf.elfclass, 'little_endian': elf.little_endian,
                'machine': elf['e_machine'], 'type': elf['e_type'], 'entry': elf['e_entry'],
                'flags': elf['e_flags'], 'soname': soname, 'needed': needed,
                'runtime_paths': runtime_paths, 'interpreter': interpreter,
                'initializers': init, 'segments': segments,
                'tls': any(s['p_type'] == 'PT_TLS' for s in elf.iter_segments()),
                'relocations': dict(sorted(relocations.items())), 'imports': imports, 'exports': exports}


def summarize(entries):
    names, providers = defaultdict(list), defaultdict(list)
    for entry in entries:
        for name in {Path(entry['path']).name, entry['soname']} - {None}:
            names[name].append(entry['path'])
        for symbol in entry['exports']:
            if symbol['visibility'] in ('STV_DEFAULT', 'STV_PROTECTED'):
                providers[symbol['name']].append(entry['path'])
    focus = []
    for entry in entries:
        if Path(entry['path']).name in ('libObj.so', 'viewUnified2.so', 'WS_SubProcess.elf', 'im.elf'):
            focus.append({'path': entry['path'], 'needed': entry['needed'],
                          'dependency_candidates': {n: names.get(n, []) for n in entry['needed']},
                          'unlocated_imports': [s['name'] for s in entry['imports'] if s['name'] not in providers],
                          'imports': [{'name': s['name'], 'binding': s['binding'],
                                       'candidate_providers': providers.get(s['name'], [])}
                                      for s in entry['imports']]})
    target = '_ZTVN10__cxxabiv120__si_class_type_infoE'
    return {'elf_count': len(entries), 'architectures': dict(Counter(e['machine'] for e in entries)),
            'types': dict(Counter(e['type'] for e in entries)),
            'first_blocker_symbol': target, 'first_blocker_providers': providers.get(target, []),
            'focus': focus,
            'missing_needed': [{'path': e['path'], 'needed': n} for e in entries for n in e['needed'] if n not in names],
            'limitations': ['Candidates are static name matches, not verified loader search order or symbol-version bindings.',
                            'Only extracted local ELF files are included; missing providers may be external or absent from this update.',
                            'Architecture fields do not establish CPU model, core count, memory map, or boot behavior.']}


def inventory_bytes(entries, errors):
    # The firmware.elf pin was made with Windows path ordering and CRLF.
    # Keep actual project-relative names and input hashes on every host.
    data = json.dumps({'entries': entries, 'errors': errors}, indent=2)
    return data.replace('\n', '\r\n').encode('utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='elf_inventory',
        description='Inventory an extracted firmware tree. The default destination '
                    'artifacts/inventory is reserved for the pinned ILCE-6400 inventory.')
    parser.add_argument('--root', type=Path, default=PROJECT_ROOT / 'firmware/extracted_a6400',
                        help='extracted firmware tree (default: firmware/extracted_a6400)')
    parser.add_argument('--report-dir', type=Path,
                        help='new directory under artifacts for a separate inventory and summary')
    args = parser.parse_args(argv)
    entries, errors = [], []
    root = (PROJECT_ROOT / args.root).resolve()
    if not root.is_relative_to(PROJECT_ROOT):
        parser.error('The input tree must be inside the project')
    output = PROJECT_ROOT / 'artifacts/inventory'
    if args.report_dir is not None:
        output = (PROJECT_ROOT / args.report_dir).resolve()
        if not output.is_relative_to(PROJECT_ROOT / 'artifacts') or output.exists():
            parser.error('--report-dir must name a new directory under artifacts')
        if output == PROJECT_ROOT / 'artifacts/inventory':
            parser.error('Use a separate directory for an unpinned inventory')
    if not root.is_dir() or not any(root.iterdir()):
        # An absent input is unknown, not an empty inventory: keep the existing reports.
        print(f'elf_inventory: input tree {root} is missing or empty; the existing reports under '
              'artifacts/inventory are left unchanged. The firmware/ folder is git-ignored and '
              'comes from the documented firmware extraction or the data sync '
              '(docs/HOST_SWITCHING.md).', file=sys.stderr)
        return 2
    for path in sorted(root.rglob('*'), key=lambda p: (PureWindowsPath(p), p.as_posix())):
        if not path.is_file():
            continue
        try:
            entry = inspect_elf(path)
            if entry:
                entries.append(entry)
        except Exception as error:
            errors.append({'path': path.relative_to(PROJECT_ROOT).as_posix(), 'error': str(error)})
    if not entries:
        # Zero ELF files found (all files skipped or failed) is not a verified empty inventory:
        # keep the existing reports, as for a missing input tree.
        print(f'elf_inventory: no ELF files found (0 parsed) under {root} ({len(errors)} parse error(s)); '
              'the existing reports under artifacts/inventory are left unchanged.', file=sys.stderr)
        return 2
    data = inventory_bytes(entries, errors)
    if args.report_dir is None:
        pin = next((item['source_sha256'] for item in load_inventories(PROJECT_ROOT)
                    if item['id'] == 'firmware.elf'), None)
        actual = hashlib.sha256(data).hexdigest()
        if actual != pin:
            print(f'elf_inventory: SHA-256 {actual} differs from firmware.elf ({pin}). '
                  'Existing reports are unchanged. Use --report-dir artifacts/analysis/NEW_ELF '
                  'for a separate inventory.', file=sys.stderr)
            return 2
    output.mkdir(parents=True, exist_ok=args.report_dir is None)
    summary = summarize(entries)
    (output / 'elf-inventory.json').write_bytes(data)
    (output / 'elf-summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps({key: summary[key] for key in ('elf_count', 'architectures', 'types', 'first_blocker_providers')}, indent=2))
    print(f'Parse errors: {len(errors)}; reports: {output}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
