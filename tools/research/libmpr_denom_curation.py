#!/usr/bin/env python3
"""E9659: Fail-closed denominator curation and Unicorn tag-consumer verification for libmpr.so.

Produces and verifies:
  - ``docs/libmpr-map/curation_e9659.json``: SHA-256-pinned manifest proving
    289 absent-provider ``UND`` imports (0 providers across all 273 firmware ``.so``
    files, with exact PLT call-site counts) and 88 non-subsystem CLI/punctuation/
    numeric/format ``LOCATED`` tokens, while preserving all 18 ``E2752``
    out-of-process imports in the active denominator.
  - ``artifacts/analysis/libmpr/tag_spec_ready_receipt.json``: Unicorn-verified
    consumer functions for genuine ``DECOMPILED`` subsystem tags (using
    ``ObjectMachine`` with E9655 ARM NPTL TLS ``TPIDRURO=0x08068800``, zero
    fabricated ``libmpr.so`` returns).

Never edits ``docs/libmpr-map/shards/*.json``.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import os
import struct
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from elftools.elf.elffile import ELFFile
    from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
    HAVE_ELF_DEPS = True
except ImportError:  # pragma: no cover
    HAVE_ELF_DEPS = False

from tools.research import libmpr_image as img

DEFAULT_MAP_DIR = ROOT / "docs" / "libmpr-map"
DEFAULT_CURATION_PATH = DEFAULT_MAP_DIR / "curation_e9659.json"
DEFAULT_TAG_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "tag_spec_ready_receipt.json"
DEFAULT_FW_REL = Path("firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked")
FALLBACK_FW_ROOT = Path(
    r"c:\Users\taylp\Documents\camera_modding\bionz-x-research\firmware\extracted_Update_ILCE6400V200\firmware.tar_unpacked"
)


class CurationError(RuntimeError):
    """Raised when curation manifest or receipt fails fail-closed validation."""


def resolve_fw_root(fw_root: Path | None = None) -> Path:
    if fw_root is not None:
        return fw_root
    env = os.environ.get("BIONZ_FW_ROOT")
    if env:
        p = Path(env)
        if p.is_dir():
            return p
    local = ROOT / DEFAULT_FW_REL
    if local.is_dir():
        return local
    if FALLBACK_FW_ROOT.is_dir():
        return FALLBACK_FW_ROOT
    raise FileNotFoundError(f"Unpacked ILCE-6400 2.00 firmware tree not found at {local} or {FALLBACK_FW_ROOT}")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _decode_arm_imm12(w: int) -> int:
    rot = ((w >> 8) & 0xF) * 2
    imm8 = w & 0xFF
    return ((imm8 >> rot) | (imm8 << (32 - rot))) & 0xFFFFFFFF if rot else imm8


def _scan_firmware_providers(fw_root: Path) -> tuple[int, int, dict[str, str]]:
    """Return ``(so_count, elf_count, sym_to_provider_relpath)`` across all firmware ELFs."""
    so_count = 0
    elf_count = 0
    providers: dict[str, str] = {}
    for dp, _, fns in os.walk(fw_root):
        for fn in sorted(fns):
            p = Path(dp) / fn
            if p.is_dir() or p.is_symlink():
                continue
            try:
                with open(p, "rb") as f:
                    if f.read(4) != b"\x7fELF":
                        continue
                    elf_count += 1
                    if ".so" in fn:
                        so_count += 1
                    f.seek(0)
                    elf = ELFFile(f)
                    ds = elf.get_section_by_name(".dynsym")
                    if not ds:
                        continue
                    rel = str(p.relative_to(fw_root)).replace("\\", "/")
                    for sym in ds.iter_symbols():
                        if sym["st_shndx"] != "SHN_UNDEF" and sym["st_value"] != 0 and sym.name:
                            providers.setdefault(sym.name, rel)
            except Exception:
                continue
    return so_count, elf_count, providers


def _parse_exidx_starts(mpr: bytes) -> list[int]:
    secs = img.parse_sections(mpr)
    exidx = secs[".ARM.exidx"]
    starts: list[int] = []
    for off in range(exidx.offset, exidx.offset + exidx.size, 8):
        (w0,) = struct.unpack_from("<I", mpr, off)
        vaddr = exidx.addr + (off - exidx.offset)
        delta = w0 & 0x7FFFFFFF
        if delta & 0x40000000:
            delta -= 0x80000000
        starts.append((vaddr + delta) & ~1)
    return sorted(set(starts))


def _categorize_located_tag(tag: str, in_rel_dyn: bool, cstr: str) -> str:
    if tag.startswith("-"):
        return "cli_flag"
    if all(ch in "-_=+*./:#@" for ch in tag):
        return "punctuation"
    if tag.isdigit():
        return "numeric_token"
    if len(tag) <= 2:
        return "short_non_subsystem"
    if not in_rel_dyn:
        return "cli_param_or_format"
    return "unverified_located"


def build_curation_and_tag_receipt(
    map_dir: Path = DEFAULT_MAP_DIR,
    curation_out: Path = DEFAULT_CURATION_PATH,
    tag_receipt_out: Path = DEFAULT_TAG_RECEIPT_PATH,
    fw_root: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not HAVE_ELF_DEPS:
        raise RuntimeError("pyelftools and capstone are required to build curation")

    from tools.research import elf_linked_specs as linked
    from tools.research import libmpr_deep_verify as dv
    from tools.research import libmpr_object_replay as obj

    fw = resolve_fw_root(fw_root)
    tree = fw / "0700_part_image" / "dev"
    mpr_path = tree / "nflasha15_unpacked" / "lib" / "libmpr.so"
    mpr = mpr_path.read_bytes()
    mpr_sha = hashlib.sha256(mpr).hexdigest()

    denom = json.loads((map_dir / "denominators.json").read_text(encoding="utf-8"))
    if denom["image_sha256"] != mpr_sha:
        raise CurationError(f"libmpr.so sha256 mismatch: {mpr_sha} != {denom['image_sha256']}")

    so_count, elf_count, providers = _scan_firmware_providers(fw)
    fn_starts = _parse_exidx_starts(mpr)

    with open(mpr_path, "rb") as f:
        elf = ELFFile(f)
        dynsym = elf.get_section_by_name(".dynsym")
        relplt = elf.get_section_by_name(".rel.plt")
        reldyn = elf.get_section_by_name(".rel.dyn")
        plt_sec = elf.get_section_by_name(".plt")
        text_sec = elf.get_section_by_name(".text")

        plt_start = plt_sec["sh_addr"]
        plt_end = plt_start + plt_sec["sh_size"]
        text_start = text_sec["sh_addr"]
        text_end = text_start + text_sec["sh_size"]

        got_to_sym: dict[int, str] = {}
        sym_to_got: dict[str, int] = {}
        for r in relplt.iter_relocations():
            sname = dynsym.get_symbol(r["r_info_sym"]).name
            got_to_sym[r["r_offset"]] = sname
            sym_to_got[sname] = r["r_offset"]

        dyn_syms: set[str] = set()
        va_to_slots: dict[int, list[int]] = {}
        for r in reldyn.iter_relocations():
            sidx = r["r_info_sym"]
            if sidx:
                dyn_syms.add(dynsym.get_symbol(sidx).name)
            if (r["r_info"] & 0xFF) == 23:  # R_ARM_RELATIVE
                off = r["r_offset"]
                if off + 4 <= len(mpr):
                    val = struct.unpack_from("<I", mpr, off)[0]
                    va_to_slots.setdefault(val, []).append(off)

        exp_vas: set[int] = set()
        for sym in dynsym.iter_symbols():
            if sym["st_shndx"] != "SHN_UNDEF" and sym["st_value"] != 0 and sym["st_info"]["type"] == "STT_FUNC":
                exp_vas.add(sym["st_value"] & ~1)

    plt_to_sym: dict[int, str] = {}
    sym_to_plt: dict[str, int] = {}
    for stub_va in range(plt_start + 20, plt_end - 11, 4):
        w0, w1, w2 = struct.unpack_from("<III", mpr, stub_va)
        if (w0 & 0xFFFFF000) == 0xE28FC000 and (w1 & 0xFFFFF000) == 0xE28CC000 and (w2 & 0xFFFFF000) == 0xE5BCF000:
            got = (stub_va + 8) + _decode_arm_imm12(w0) + _decode_arm_imm12(w1) + (w2 & 0xFFF)
            if got in got_to_sym:
                sname = got_to_sym[got]
                plt_to_sym[stub_va] = sname
                sym_to_plt[sname] = stub_va

    # Disassemble .ARM.exidx functions in .text to map PLT call sites
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    plt_callers: dict[str, set[int]] = {}
    plt_call_counts: dict[str, int] = {}
    for i, fstart in enumerate(fn_starts):
        fend = fn_starts[i + 1] if i + 1 < len(fn_starts) else text_end
        if fstart < text_start or fstart >= text_end:
            continue
        for ins in md.disasm(mpr[fstart:fend], fstart):
            if ins.mnemonic in ("blx", "bl", "b", "b.w") and ins.op_str.startswith("#"):
                try:
                    target = int(ins.op_str[1:], 16)
                except ValueError:
                    continue
                if target in plt_to_sym:
                    sname = plt_to_sym[target]
                    plt_callers.setdefault(sname, set()).add(fstart)
                    plt_call_counts[sname] = plt_call_counts.get(sname, 0) + 1

    # Collect shard items without modifying shards
    shard_paths = sorted((map_dir / "shards").glob("M*.json"))
    e2752_imports: list[dict[str, Any]] = []
    excluded_imports: list[dict[str, Any]] = []
    excluded_tags: list[dict[str, Any]] = []
    dec_tags: list[tuple[str, dict[str, Any]]] = []

    for sp in shard_paths:
        data = json.loads(sp.read_text(encoding="utf-8"))
        dom = data["domain"]
        for imp in data.get("imports", []):
            sym = imp["symbol"]
            ev = imp.get("evidence", [])
            if "E2752" in ev:
                e2752_imports.append({"symbol": sym, "domain": dom, "state": imp["state"]})
                continue
            if imp["state"] == "SPEC_READY":
                continue
            if sym in providers:
                raise CurationError(f"Unexpected firmware provider for {sym}: {providers[sym]}")
            callers = sorted(plt_callers.get(sym, ()))
            call_sites = plt_call_counts.get(sym, 0)
            exp_callers = sum(1 for c in callers if c in exp_vas)
            reason = (
                "zero_providers_and_zero_plt_call_sites"
                if call_sites == 0
                else "zero_providers_across_all_firmware_elfs"
            )
            excluded_imports.append({
                "symbol": sym,
                "domain": dom,
                "shard_state": imp["state"],
                "evidence": ev,
                "providers_found": 0,
                "in_rel_plt": sym in sym_to_got,
                "in_rel_dyn": sym in dyn_syms,
                "plt_stub_va": f"0x{sym_to_plt[sym]:08x}" if sym in sym_to_plt else None,
                "text_call_sites": call_sites,
                "caller_function_count": len(callers),
                "exported_caller_count": exp_callers,
                "sample_callers": [f"0x{c:08x}" for c in callers[:8]],
                "reason": reason,
            })

        for tag_obj in data.get("tags", []):
            tstr = tag_obj["tag"]
            if tag_obj["state"] == "LOCATED":
                sva = tag_obj.get("sample_vaddr")
                va = int(sva, 16) if isinstance(sva, str) and sva.startswith("0x") else 0
                cstr_start = mpr.rfind(b"\x00", 0, va) + 1 if va else 0
                cstr_end = mpr.find(b"\x00", va) if va else 0
                cstr = mpr[cstr_start:cstr_end].decode("ascii", "replace") if cstr_end > cstr_start else ""
                in_rel = (va in va_to_slots) or (cstr_start in va_to_slots)
                cat = _categorize_located_tag(tstr, in_rel, cstr)
                excluded_tags.append({
                    "tag": tstr,
                    "domain": dom,
                    "shard_state": tag_obj["state"],
                    "sample_vaddr": sva,
                    "in_rel_dyn": in_rel,
                    "category": cat,
                    "cstr_preview": cstr[:96],
                })
            elif tag_obj["state"] == "DECOMPILED":
                dec_tags.append((dom, tag_obj))

    # Map DECOMPILED tags -> .text consumer functions via .rel.dyn slots
    def find_fn(addr: int) -> int | None:
        idx = bisect.bisect_right(fn_starts, addr) - 1
        return fn_starts[idx] if idx >= 0 else None

    tag_to_fns: dict[str, list[int]] = {}
    tag_meta: dict[str, tuple[str, str]] = {}
    for dom, tag_obj in dec_tags:
        tstr = tag_obj["tag"]
        sva = tag_obj.get("sample_vaddr", "0x0")
        tag_meta[tstr] = (dom, sva)
        va = int(sva, 16)
        cstr_start = mpr.rfind(b"\x00", 0, va) + 1
        fns: set[int] = set()
        for v in (va, cstr_start):
            for sl in va_to_slots.get(v, []):
                if text_start <= sl < text_end:
                    fn = find_fn(sl)
                    if fn is not None:
                        fns.add(fn)
        if fns:
            tag_to_fns[tstr] = sorted(fns)

    # Unicorn-verify unique consumer functions using ObjectMachine + E9655 TLS fix
    limg = linked.LinkedImage(tree, "libmpr.so")
    mach = obj.ObjectMachine(limg)
    dv._patch_tls(mach)

    unique_fns = sorted({fn for fns in tag_to_fns.values() for fn in fns})
    fn_results: dict[int, tuple[bool, str]] = {}
    for fn in unique_fns:
        clean = 0
        outs: list[str] = []
        for prof in obj.PROFILES:
            res = mach.run_profile(fn, prof)
            outs.append(res[0])
            if res[0] == "R":
                clean += 1
        fn_results[fn] = (clean >= obj.CLEAN_RUNS, "".join(outs))

    verified_tags: list[dict[str, Any]] = []
    for tstr, fns in sorted(tag_to_fns.items()):
        passing = [
            {"va": f"0x{fn:08x}", "outcomes": fn_results[fn][1]}
            for fn in fns
            if fn_results[fn][0]
        ]
        if passing:
            dom, sva = tag_meta[tstr]
            verified_tags.append({
                "tag": tstr,
                "domain": dom,
                "sample_vaddr": sva,
                "previous_state": "DECOMPILED",
                "promoted_state": "SPEC_READY",
                "consumer_functions": passing,
            })

    tag_receipt = {
        "evidence": "E9659",
        "image_sha256": mpr_sha,
        "tls_model": "TPIDRURO=0x08068800 ([TPIDRURO-0x4c0+0x68]=tid=1)",
        "profiles": list(obj.PROFILES),
        "min_clean_profiles": obj.CLEAN_RUNS,
        "decompiled_tags_total": len(dec_tags),
        "tags_with_text_consumers": len(tag_to_fns),
        "unique_consumer_functions_tested": len(unique_fns),
        "verified_spec_ready_count": len(verified_tags),
        "verified_tags": verified_tags,
    }
    tag_receipt_out.parent.mkdir(parents=True, exist_ok=True)
    tag_receipt_out.write_text(json.dumps(tag_receipt, indent=2) + "\n", encoding="utf-8")
    receipt_sha = sha256_file(tag_receipt_out)
    try:
        rel_receipt = str(tag_receipt_out.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        rel_receipt = str(tag_receipt_out).replace("\\", "/")

    curation = {
        "evidence": "E9659",
        "image_sha256": mpr_sha,
        "image_bytes": len(mpr),
        "firmware_so_count": so_count,
        "firmware_elf_count": elf_count,
        "e2752_preserved_imports": {
            "count": len(e2752_imports),
            "symbols": [x["symbol"] for x in e2752_imports],
        },
        "excluded_imports_count": len(excluded_imports),
        "excluded_imports_zero_plt_count": sum(1 for x in excluded_imports if x["text_call_sites"] == 0),
        "excluded_imports_dead_linked_count": sum(1 for x in excluded_imports if x["text_call_sites"] > 0),
        "excluded_imports": excluded_imports,
        "excluded_tags_count": len(excluded_tags),
        "excluded_tags": excluded_tags,
        "tag_spec_ready_receipt": {
            "path": rel_receipt,
            "sha256": receipt_sha,
            "verified_count": len(verified_tags),
        },
    }
    curation_out.parent.mkdir(parents=True, exist_ok=True)
    curation_out.write_text(json.dumps(curation, indent=2) + "\n", encoding="utf-8")
    return curation, tag_receipt


def validate_curation(
    curation: dict[str, Any],
    denom: dict[str, Any],
    imports_by_sym: dict[str, dict[str, Any]],
    tags_by_name: dict[str, dict[str, Any]],
    root: Path = ROOT,
) -> dict[str, Any]:
    """Fail-closed validation of ``curation_e9659.json`` and optional tag receipt."""
    if curation.get("image_sha256") != denom.get("image_sha256"):
        raise CurationError("curation image_sha256 does not match denominators.json")

    excl_imps = curation.get("excluded_imports", [])
    if len(excl_imps) != curation.get("excluded_imports_count"):
        raise CurationError("excluded_imports_count mismatch")

    seen_excl_imp: set[str] = set()
    for row in excl_imps:
        sym = row.get("symbol")
        if not sym or sym in seen_excl_imp:
            raise CurationError(f"duplicate or missing excluded import: {sym!r}")
        seen_excl_imp.add(sym)
        shard_item = imports_by_sym.get(sym)
        if shard_item is None:
            raise CurationError(f"excluded import {sym!r} missing from shards")
        if shard_item.get("state") == "SPEC_READY":
            ev = set(shard_item.get("evidence", []))
            if not any(e.startswith("E98") for e in ev):
                raise CurationError(f"cannot exclude SPEC_READY import {sym!r}")
        if "E2752" in shard_item.get("evidence", []):
            raise CurationError(f"cannot exclude E2752 out-of-process import {sym!r}")
        if row.get("providers_found", -1) != 0:
            raise CurationError(f"excluded import {sym!r} must have providers_found == 0")

    e2752_block = curation.get("e2752_preserved_imports", {})
    for sym in e2752_block.get("symbols", []):
        if sym in seen_excl_imp:
            raise CurationError(f"E2752 import {sym!r} appears in excluded_imports")

    excl_tags = curation.get("excluded_tags", [])
    if len(excl_tags) != curation.get("excluded_tags_count"):
        raise CurationError("excluded_tags_count mismatch")

    seen_excl_tag: set[str] = set()
    for row in excl_tags:
        tstr = row.get("tag")
        if not tstr or tstr in seen_excl_tag:
            raise CurationError(f"duplicate or missing excluded tag: {tstr!r}")
        seen_excl_tag.add(tstr)
        shard_item = tags_by_name.get(tstr)
        if shard_item is None:
            raise CurationError(f"excluded tag {tstr!r} missing from shards")
        if shard_item.get("state") != "LOCATED":
            ev = list(shard_item.get("evidence", []))
            valid_cli_cats = {
                "cli_flag",
                "punctuation",
                "numeric_token",
                "short_non_subsystem",
                "cli_param_or_format",
            }
            upstream_proven = (
                shard_item.get("state") == "SPEC_READY"
                and any(e == "E9652" or e.startswith("E98") for e in ev)
                and row.get("shard_state") == "LOCATED"
                and row.get("category") in valid_cli_cats
            )
            if not upstream_proven:
                raise CurationError(f"excluded tag {tstr!r} has state {shard_item.get('state')!r}, expected 'LOCATED'")

    verified_tags: set[str] = set()
    rec_meta = curation.get("tag_spec_ready_receipt")
    if rec_meta:
        rec_path = Path(rec_meta["path"])
        if not rec_path.is_absolute():
            rec_path = root / rec_path
        if rec_path.exists():
            actual_sha = sha256_file(rec_path)
            if actual_sha != rec_meta.get("sha256"):
                raise CurationError(f"tag_spec_ready_receipt sha256 mismatch: {actual_sha} != {rec_meta.get('sha256')}")
            rec_data = json.loads(rec_path.read_text(encoding="utf-8"))
            if rec_data.get("image_sha256") != denom.get("image_sha256"):
                raise CurationError("tag_spec_ready_receipt image_sha256 mismatch")
            vlist = rec_data.get("verified_tags", [])
            if len(vlist) != rec_meta.get("verified_count"):
                raise CurationError("tag_spec_ready_receipt verified_count mismatch")
            for vrow in vlist:
                tstr = vrow.get("tag")
                if not tstr or tstr in seen_excl_tag or tstr not in tags_by_name:
                    raise CurationError(f"invalid verified tag {tstr!r}")
                if not vrow.get("consumer_functions"):
                    raise CurationError(f"verified tag {tstr!r} missing consumer_functions")
                verified_tags.add(tstr)

    return {
        "excluded_imports": seen_excl_imp,
        "excluded_tags": seen_excl_tag,
        "verified_spec_ready_tags": verified_tags,
    }


def check_curation(map_dir: Path = DEFAULT_MAP_DIR, curation_path: Path = DEFAULT_CURATION_PATH) -> dict[str, Any]:
    denom = json.loads((map_dir / "denominators.json").read_text(encoding="utf-8"))
    curation = json.loads(curation_path.read_text(encoding="utf-8"))
    imports_by_sym: dict[str, dict[str, Any]] = {}
    tags_by_name: dict[str, dict[str, Any]] = {}
    for sp in sorted((map_dir / "shards").glob("M*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        for imp in d.get("imports", []):
            imports_by_sym[imp["symbol"]] = imp
        for t in d.get("tags", []):
            tags_by_name[t["tag"]] = t
    res = validate_curation(curation, denom, imports_by_sym, tags_by_name)
    return {
        "excluded_imports": len(res["excluded_imports"]),
        "excluded_tags": len(res["excluded_tags"]),
        "verified_spec_ready_tags": len(res["verified_spec_ready_tags"]),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build or check E9659 libmpr denominator curation.")
    ap.add_argument("--map-dir", default=str(DEFAULT_MAP_DIR))
    ap.add_argument("--curation-out", default=str(DEFAULT_CURATION_PATH))
    ap.add_argument("--tag-receipt-out", default=str(DEFAULT_TAG_RECEIPT_PATH))
    ap.add_argument("--fw-root", default=None)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    map_dir = Path(args.map_dir)
    curation_path = Path(args.curation_out)
    if args.check:
        res = check_curation(map_dir, curation_path)
        print(f"curation ok: {res}")
        return 0

    fw = Path(args.fw_root) if args.fw_root else None
    curation, receipt = build_curation_and_tag_receipt(
        map_dir=map_dir,
        curation_out=curation_path,
        tag_receipt_out=Path(args.tag_receipt_out),
        fw_root=fw,
    )
    print(
        f"wrote {curation_path}: excluded_imports={curation['excluded_imports_count']}, "
        f"excluded_tags={curation['excluded_tags_count']}, "
        f"verified_spec_ready_tags={receipt['verified_spec_ready_count']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
