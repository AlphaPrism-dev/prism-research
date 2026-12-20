"""Build-time asserts for SMOD v2 mod objects, for hosts without llvm-readelf/llvm-objdump.

Mirrors the checks in mods/cine422/build_macos.sh and mods/menu_touch_full/build_mtf_v2_macos.sh:
  * the object has no absolute or GOT relocation (position-independent code only);
  * the linked ELF calls no runtime helper (memcpy, memset, __aeabi_*);
  * optionally (--no-neon) the Thumb code holds no NEON instruction (ILCE-7M3 builds use -mfpu=vfpv3-d16).

    python -m tools.research.smod_build_checks --obj mod.o --elf mod.elf [--no-neon]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
from elftools.elf.sections import SymbolTableSection

# R_ARM_ABS32, GOTOFF32, GOTPC, GOT32, PLT32, GLOB_DAT, JUMP_SLOT, TARGET1, MOVW_ABS_NC, MOVT_ABS,
# THM_MOVW_ABS_NC, THM_MOVT_ABS
BAD_RELOCS = {2: "ABS32", 24: "GOTOFF32", 25: "GOTPC", 26: "GOT32", 27: "PLT32", 21: "GLOB_DAT",
              22: "JUMP_SLOT", 38: "TARGET1", 43: "MOVW_ABS_NC", 44: "MOVT_ABS", 47: "THM_MOVW_ABS_NC",
              48: "THM_MOVT_ABS"}
HELPER_RE = re.compile(r"^(memcpy|memset|memmove|__aeabi_\w*)$")
NEON_RE = re.compile(r"^(vld[1-4]|vst[1-4]|vdup|vmov\.i|vorr|veor|vadd\.i)")
NEON_REG_RE = re.compile(r"(^|[\s,{])q\d+|(^|[\s,{])d(1[6-9]|2\d|3[01])\b")


def bad_relocations(obj: Path) -> list[str]:
    out = []
    with obj.open("rb") as f:
        e = ELFFile(f)
        for sec in e.iter_sections():
            if isinstance(sec, RelocationSection):
                for r in sec.iter_relocations():
                    t = r["r_info_type"]
                    if t in BAD_RELOCS:
                        out.append(f"{sec.name}+{r['r_offset']:#x}: R_ARM_{BAD_RELOCS[t]}")
    return out


def helper_symbols(elf: Path) -> list[str]:
    with elf.open("rb") as f:
        e = ELFFile(f)
        names = []
        for sec in e.iter_sections():
            if isinstance(sec, SymbolTableSection):
                names += [s.name for s in sec.iter_symbols() if HELPER_RE.match(s.name or "")]
        return names


def neon_instructions(elf: Path) -> list[str]:
    import capstone

    with elf.open("rb") as f:
        e = ELFFile(f)
        text = e.get_section_by_name(".text")
        data, base = text.data(), text["sh_addr"]
        maps = []
        for sec in e.iter_sections():
            if isinstance(sec, SymbolTableSection):
                for s in sec.iter_symbols():
                    if s.name in ("$t", "$a", "$d") or (s.name or "").startswith(("$t.", "$a.", "$d.")):
                        maps.append((s["st_value"], s.name[:2]))
    maps.sort()
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    hits = []
    for i, (start, kind) in enumerate(maps):
        if kind != "$t":
            continue
        end = maps[i + 1][0] if i + 1 < len(maps) else base + len(data)
        for ins in md.disasm(data[start - base:end - base], start):
            if NEON_RE.match(ins.mnemonic) or NEON_REG_RE.search(ins.op_str):
                hits.append(f"{ins.address:#x} {ins.mnemonic} {ins.op_str}")
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--obj", type=Path, action="append", default=[], required=True)
    ap.add_argument("--elf", type=Path, required=True)
    ap.add_argument("--no-neon", action="store_true")
    a = ap.parse_args()
    errors = []
    for o in a.obj:
        errors += [f"{o.name}: {x}" for x in bad_relocations(o)]
    errors += [f"{a.elf.name}: runtime helper {x}" for x in helper_symbols(a.elf)]
    if a.no_neon:
        errors += [f"{a.elf.name}: NEON {x}" for x in neon_instructions(a.elf)]
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"checks ok: {', '.join(o.name for o in a.obj)} -> {a.elf.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
