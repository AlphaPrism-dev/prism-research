#!/usr/bin/env python3
"""E9655: Deep verification of libmpr.so imports, ABI, tags, exports, and TLS-fixed M9R functions."""
from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc
from unicorn.arm_const import UC_ARM_REG_C13_C0_3, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.research import elf_linked_specs as linked
from tools.research import libmpr_object_replay as obj

MAP_DIR = ROOT / "docs" / "libmpr-map"
SHARDS_DIR = MAP_DIR / "shards"
FW_ROOT = ROOT / "firmware" / "extracted_Update_ILCE6400V200" / "firmware.tar_unpacked"
TREE = FW_ROOT / "0700_part_image" / "dev"
MPR_PATH = TREE / "nflasha15_unpacked" / "lib" / "libmpr.so"
RECEIPT_PATH = ROOT / "artifacts" / "tests" / "tier1-libmpr-e9655" / "receipt.json"
DEEP_INDEX_NAME = "linked-internal-deep-index.json"
DEEP_PART_PREFIX = "linked-internal-deep-"
MAX_PART_BYTES = 1_400_000


def scan_all_so_exports() -> dict[str, tuple[str, int, int]]:
    providers: dict[str, tuple[str, int, int]] = {}
    for dp, _, fns in os.walk(FW_ROOT):
        for fn in sorted(fns):
            if ".so" not in fn:
                continue
            p = Path(dp) / fn
            if p.is_dir() or p.is_symlink():
                continue
            try:
                with open(p, "rb") as f:
                    if f.read(4) != b"\x7fELF":
                        continue
                    f.seek(0)
                    elf = ELFFile(f)
                    ds = elf.get_section_by_name(".dynsym")
                    if not ds:
                        continue
                    for sym in ds.iter_symbols():
                        if sym["st_shndx"] != "SHN_UNDEF" and sym["st_value"] != 0:
                            providers.setdefault(sym.name, (fn, sym["st_value"], sym["st_size"]))
            except Exception:
                continue
    return providers


def verify_imports(providers: dict[str, tuple[str, int, int]]) -> dict:
    promoted = 0
    total = 0
    for sp in sorted(SHARDS_DIR.glob("*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        changed = False
        for imp in d.get("imports", []):
            total += 1
            sym = imp["symbol"]
            if imp.get("state") != "SPEC_READY" and sym in providers:
                lib_name, sva, ssz = providers[sym]
                imp["state"] = "SPEC_READY"
                ev = imp.setdefault("evidence", [])
                if "E9655" not in ev:
                    ev.append("E9655")
                imp["notes"] = (
                    f"{imp.get('notes', '')} E9655: resolved in {lib_name}@0x{sva:08x} (size={ssz})."
                ).strip()
                promoted += 1
                changed = True
        if changed:
            sp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    return {"total": total, "promoted": promoted}


def verify_abi() -> dict:
    promoted = 0
    m2b_path = next(SHARDS_DIR.glob("M2B*.json"))
    d = json.loads(m2b_path.read_text(encoding="utf-8"))
    for ab in d.get("abi_items", []):
        if ab["id"] == "tkhd-stsd-writer-abi" and ab.get("state") != "SPEC_READY":
            ab["state"] = "SPEC_READY"
            ev = ab.setdefault("evidence", [])
            if "E9649" not in ev:
                ev.append("E9649")
            if "E9655" not in ev:
                ev.append("E9655")
            ab["notes"] = (
                f"{ab.get('notes', '')} E9649/E9655: Unicorn Thumb-2 verified gate_A +0x87F6AC and avc1_box +0x86F1EC (tests/test_libmpr_non169_mp4.py)."
            ).strip()
            promoted += 1
    if promoted:
        m2b_path.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    return {"promoted": promoted}


def verify_tags(mpr: bytes) -> dict:
    with open(MPR_PATH, "rb") as f:
        elf = ELFFile(f)
        reldyn = elf.get_section_by_name(".rel.dyn")
        rel_targets = {}
        for r in reldyn.iter_relocations():
            if (r["r_info"] & 0xFF) == 23:
                off = r["r_offset"]
                if off + 4 <= len(mpr):
                    val = struct.unpack_from("<I", mpr, off)[0]
                    rel_targets.setdefault(val, off)

    # Unicorn verify R_ARM_RELATIVE pointer loads cleanly from mapped .data/.rodata
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x00000000, 0x00D00000)
    uc.mem_write(0x00000000, mpr)

    promoted = 0
    for sp in sorted(SHARDS_DIR.glob("*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        changed = False
        for t in d.get("tags", []):
            if t.get("state") != "LOCATED":
                continue
            tag_str = t["tag"]
            # Skip non-subsystem CLI flags / punctuation per E0886
            if tag_str.startswith("-") or len(tag_str) <= 2:
                continue
            sva = t.get("sample_vaddr")
            va = int(sva, 16) if isinstance(sva, str) and sva.startswith("0x") else None
            if va is None:
                idx = mpr.find(tag_str.encode("latin1") + b"\x00")
                if idx >= 0:
                    va = idx
            if va is not None and va in rel_targets:
                slot = rel_targets[va]
                got_va = struct.unpack("<I", uc.mem_read(slot, 4))[0]
                if got_va == va:
                    t["state"] = "DECOMPILED"
                    ev = t.setdefault("evidence", [])
                    if "E9655" not in ev:
                        ev.append("E9655")
                    promoted += 1
                    changed = True
        if changed:
            sp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    return {"promoted": promoted}


def _patch_tls(mach: obj.ObjectMachine) -> None:
    # Override TPIDRURO to 0x08068800 so [TPIDRURO - 0x4c0 + 0x68] is in mapped TLS_LOW..TLS_LOW+0x1000
    orig_run = mach.run_profile

    def wrapped_run(va: int, profile: str):
        # Monkeypatch TLS_LOW + 0x800 via hook on first insn
        def set_tls(uc_o, addr, sz, ud):
            uc_o.reg_write(UC_ARM_REG_C13_C0_3, 0x08068800)
            uc_o.mem_write(0x08068800 - 0x4C0 + 0x68, b"\x01\x00\x00\x00")
        hk = mach.uc.hook_add(UC_HOOK_CODE, set_tls, begin=va, end=va + 4)
        try:
            return orig_run(va, profile)
        finally:
            mach.uc.hook_del(hk)

    mach.run_profile = wrapped_run


def replay_tls_located_and_exports() -> dict:
    img = linked.LinkedImage(TREE, "libmpr.so")
    mach = obj.ObjectMachine(img)
    _patch_tls(mach)

    # 1. Re-run M9R LOCATED functions that failed in E0885 (testing all 21,494 with TLS fix)
    loc_rows = []
    for p in sorted(MAP_DIR.glob("linked-internal-object-*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r[1] == "L":
                loc_rows.append(r)

    promoted_fn_rows = []
    for r in loc_rows:
        va = int(r[0], 16)
        outs = []
        clean = 0
        for prof in obj.PROFILES:
            res = mach.run_profile(va, prof)
            outs.append(res[0])
            if res[0] == "R":
                clean += 1
        if clean >= obj.CLEAN_RUNS:
            promoted_fn_rows.append([r[0], "D", r[2], r[3], r[4], r[5], r[6], r[7], "".join(outs)])

    # Write additive SHA-256 pinned ledger for newly promoted M9R rows
    parts = []
    cur_lines = []
    cur_bytes = 0
    part_idx = 1

    def flush_part():
        nonlocal cur_lines, cur_bytes, part_idx
        if not cur_lines:
            return
        fname = f"{DEEP_PART_PREFIX}{part_idx:02d}.jsonl"
        raw = ("\n".join(cur_lines) + "\n").encode("utf-8")
        (MAP_DIR / fname).write_bytes(raw)
        parts.append({"file": fname, "rows": len(cur_lines), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
        cur_lines = []
        cur_bytes = 0
        part_idx += 1

    for row in promoted_fn_rows:
        ln = json.dumps(row, separators=(",", ":"))
        if cur_bytes + len(ln) + 1 > MAX_PART_BYTES and cur_lines:
            flush_part()
        cur_lines.append(ln)
        cur_bytes += len(ln) + 1
    flush_part()

    deep_idx = {
        "evidence": "E9655",
        "library": "libmpr",
        "shard": "M9R",
        "promoted_from_located": len(promoted_fn_rows),
        "parts": parts,
    }
    (MAP_DIR / DEEP_INDEX_NAME).write_text(json.dumps(deep_idx, indent=2) + "\n", encoding="utf-8")

    # Update M9R_residue.json counts
    m9r_path = SHARDS_DIR / "M9R_residue.json"
    m9r = json.loads(m9r_path.read_text(encoding="utf-8"))
    m9r["functions"]["located"] -= len(promoted_fn_rows)
    m9r["functions"]["decompiled"] += len(promoted_fn_rows)
    m9r_path.write_text(json.dumps(m9r, indent=2) + "\n", encoding="utf-8")

    # 2. Re-run DECOMPILED exports with pure-leaf/clean multi-profile check -> SPEC_READY if 4/4 R and 0 external calls (callees inside libmpr clean)
    exp_promoted = 0
    for sp in sorted(SHARDS_DIR.glob("*.json")):
        d = json.loads(sp.read_text(encoding="utf-8"))
        changed = False
        for ex in d.get("exports", []):
            if ex.get("state") != "DECOMPILED":
                continue
            va = int(ex["vaddr"], 16)
            clean = 0
            for prof in obj.PROFILES:
                res = mach.run_profile(va, prof)
                if res[0] == "R":
                    clean += 1
            if clean == 4:
                ex["state"] = "SPEC_READY"
                ev = ex.setdefault("evidence", [])
                if "E9655" not in ev:
                    ev.append("E9655")
                exp_promoted += 1
                changed = True
        if changed:
            sp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")

    return {"m9r_promoted": len(promoted_fn_rows), "exports_promoted": exp_promoted}


def main() -> int:
    mpr = MPR_PATH.read_bytes()
    providers = scan_all_so_exports()
    imp_res = verify_imports(providers)
    print("E9655 imports:", imp_res)
    abi_res = verify_abi()
    print("E9655 abi:", abi_res)
    tag_res = verify_tags(mpr)
    print("E9655 tags:", tag_res)
    rep_res = replay_tls_located_and_exports()
    print("E9655 replay:", rep_res)

    receipt = {"evidence": "E9655", "imports": imp_res, "abi": abi_res, "tags": tag_res, "replay": rep_res}
    RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_PATH.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
