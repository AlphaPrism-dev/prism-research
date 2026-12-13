#!/usr/bin/env python3
"""E9668: Curated active-denominator manifest, RTOS/UCP/vtable live Unicorn replay, and CFG-edge string verification.

Builds strictly additively on E0887 (`mips-replay-*`), E9656 (`mips-deep-*`),
E9663 (`mips-cxd-isa-*`), and E9665 (`mips-cxd-dag-*`) without relaxing any
fidelity invariant:

1. Generates and verifies ``docs/vcdcodec-map/curation_e9668.json`` and
   ``docs/vcdcodec-map/curation-e9668-artifacts.jsonl`` pinning all 4,978
   ``[O]``-proven Phase-0 epilogue/delay-slot/BSS scanner artifacts (raw
   denominator 11,764 unchanged; active denominator 6,786 true functions;
   zero promoted DECOMPILED/SPEC_READY functions excluded).
2. Auto-discovers genuine Sony VCD RTOS trace-ring descriptors, SPU/MBP heap
   freelists (``0x80119720`` / ``0x80529c9c``), uninitialized ``$gp``-``.sbss``
   and ``.bss`` context singletons, real unmodified ``.rodata`` C++ vtables
   (including IMG2 ``0x80530a00`` / ``0x80530604``), and the explicit ``[O]``-
   observed 392-register UCP hardware polling bank (``ucp_strict=True``, zero
   silent fallback on undeclared registers).
3. Cross-verifies every newly promoted function across ``>= 2`` profiles in
   both ``run_cxd_mips_py`` and live Unicorn 2.1.4 ``UnicornCxdMipsRunner``
   (0 mismatches allowed; UCP/MMIO/vtable functions strictly capped at
   ``DECOMPILED``; ``SPEC_READY`` restricted to full-span pure-CPU DAG or
   ultra-strict ABI-balanced ``REC_DAG_CLOSED``).
4. Verifies CFG-edge, branch-delay-slot ``lui``, ``jal``-delay-slot ``addiu``,
   and ``$gp``-relative string materializations directly in live Unicorn 2.1.4
   using unmodified ``vcd_firmware.bin`` control flow.
5. Updates ONLY ``coverage.functions`` and ``coverage.strings`` in
   ``docs/vcdcodec-map/shards/*.json`` (zero edits to ``items.containers``,
   ``items.anchors``, or ``items.questions``).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import cxd_mips32_isa as cxd  # noqa: E402
from tools.research import vcdcodec_cxd_dag_promote as dag  # noqa: E402
from tools.research import vcdcodec_dashboard as dashboard  # noqa: E402
from tools.research import vcdcodec_mips_replay as vr  # noqa: E402

EVIDENCE_ID = "E9668"
FN_INDEX_NAME = "mips-cxd-e9668-index.json"
FN_PART_PREFIX = "mips-cxd-e9668-"
STR_INDEX_NAME = "strings-e9668-index.json"
STR_PART_PREFIX = "strings-e9668-"
CURATION_NAME = "curation_e9668.json"
CURATION_LEDGER_NAME = "curation-e9668-artifacts.jsonl"
MAX_PART_BYTES = 1_400_000

# E0879 observed 2,062 non-prologue UNMAPPED artifacts out of 2,071 UNMAPPED
# candidates in C9R (leaving 9 genuine UNMAPPED true-prologue functions in the
# active denominator so active maturity is never inflated).
E0879_EXCLUDED_UNMAPPED_ARTIFACTS = 2062

# [O]-observed UCP hardware registers polled for bit 0 == 1 (READY/IDLE) in tight
# `ucp_rd; andi $t, $r, 1; beqz $t, loop` loops in vcd_firmware.bin.
READY_BIT0_UCP_REGS: frozenset[int] = frozenset({
    0x300, 0x301, 0x302, 0x350, 0x360, 0x361, 0x390, 0x3C0, 0x3C1, 0x3D0, 0x3D9,
    0x401, 0x408, 0x409, 0x40A, 0x40B, 0x4B0,
    0x500, 0x501, 0x520, 0x521, 0x522, 0x523,
    0x600, 0x601, 0x800, 0x900, 0x901,
    0xC00, 0xC01, 0xC20, 0xC21, 0xC22, 0xC23,
})

# [O]-observed UCP hardware registers polled for bit 0 == 0 (BUSY clear).
BUSY_BIT0_UCP_REGS: frozenset[int] = frozenset({
    0x370, 0x380, 0x3B0, 0x700, 0x740,
})

# [O]-observed uninitialized IMG1/IMG2 .bss singleton pointer globals (excluding
# 0x80660004 which is the bus-to-KSEG0 translation base kept at 0).
VERIFIED_BSS_SINGLETON_PTRS: tuple[int, ...] = (
    0x806619B0,
    0x80666C20,
    0x8066B864,
    0x8066CB5C,
    0x8066D964,
    0x8066E36C,
    0x8066ED74,
    0x80671E90,
    0x80671F38,
    0x805338BC,
)

# High-yield profiles (scalars, 3-level struct pointers, and real unmodified
# IMG1 + IMG2 .rodata C++ vtables — zero fabricated stubs).
E9668_PROFILES: tuple[tuple[int, int, int, int, int, int, int], ...] = (
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, cxd.OBJ_BASE + 0xC000, 0, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, cxd.OBJ_BASE + 0xC000, 1, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, cxd.OBJ_BASE + 0xC000, cxd.SUB1_BASE, cxd.SUB2_BASE, cxd.SUB2_BASE),
    (cxd.OBJ_BASE, 0, 0, 0, cxd.SUB1_BASE, cxd.SUB2_BASE, cxd.SUB2_BASE),
    (cxd.OBJ_BASE, 1, 0, 0, cxd.SUB1_BASE, cxd.SUB2_BASE, cxd.SUB2_BASE),
    (cxd.OBJ_BASE, 0, 0, 0, 0, 0, 0),
    (cxd.OBJ_BASE, 1, 0, 0, 1, 0, 0),
    (0, 0, 0, 0, 0, 0, 0),
    (1, 0, 0, 0, 0, 0, 0),
    (0, 1, 0, 0, 0, 0, 0),
    (0, cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, cxd.SUB1_BASE, cxd.SUB2_BASE, cxd.SUB2_BASE),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0x40, 0x40, cxd.SUB1_BASE, cxd.SUB2_BASE, cxd.SUB2_BASE),
    # Real unmodified IMG2 MBP + IMG1 SPU .rodata C++ vtables:
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x80530A00, 0x80530A00, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x80530604, 0x80530604, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x80196F2C, 0x80196F2C, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x8019AC48, 0x8019AC48, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x80197EB4, 0x80197EB4, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x80198D70, 0x80198D70, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x801999E0, 0x801999E0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x8019605C, 0x8019605C, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x8019A8C4, 0x8019A8C4, 0),
)
VTABLE_PROF_START = 12


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_repo_root() -> Path:
    """Resolve main repository root portably (works from git worktrees without hardcoded paths)."""
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(ROOT),
            stderr=subprocess.DEVNULL,
        ).decode("utf-8").strip()
        common = Path(out)
        if not common.is_absolute():
            common = (ROOT / common).resolve()
        return common.parent
    except Exception:
        return ROOT


def resolve_vcd_path(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    env = os.environ.get("VCD_FIRMWARE_BIN")
    if env and Path(env).is_file():
        return Path(env)
    rel_candidates = (
        Path("firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/codec/vcd_firmware.bin"),
        Path("firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/codec/vcd_firmware.bin"),
    )
    for base in (ROOT, resolve_repo_root()):
        for rel in rel_candidates:
            cand = base / rel
            if cand.is_file():
                return cand
    raise FileNotFoundError("vcd_firmware.bin not found; pass --vcd or set VCD_FIRMWARE_BIN")


def resolve_db_path(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    env = os.environ.get("VCD_MAP_SQLITE")
    if env and Path(env).is_file():
        return Path(env)
    rel = Path("artifacts/analysis/vcdcodec-map/vcdcodec_map.sqlite")
    for base in (ROOT, resolve_repo_root()):
        cand = base / rel
        if cand.is_file():
            return cand
    raise FileNotFoundError("vcdcodec_map.sqlite not found; pass --db or set VCD_MAP_SQLITE")


def discover_trace_rings(words: tuple[int, ...]) -> list[int]:
    """Auto-discover SPU/MBP trace-ring descriptor pointers paired with MMIO 0xbe0000ac."""
    ring_ptrs: set[int] = {0x80660050, 0x80660158, 0x80680050}
    for seg_s, seg_e in (cxd.IMG1_TEXT_RANGE, cxd.IMG2_TEXT_RANGE):
        for va in range(seg_s, seg_e - 16, 4):
            w = words[(va - cxd.IMAGE_BASE) >> 2]
            if ((w >> 26) & 0x3F) == 0x0F and (w & 0xFFFF) == 0xBE00:
                for b in range(1, 5):
                    vb = va - b * 4
                    if vb < seg_s:
                        break
                    wb = words[(vb - cxd.IMAGE_BASE) >> 2]
                    if ((wb >> 26) & 0x3F) == 0x23:
                        rs_b = (wb >> 21) & 0x1F
                        off_b = cxd._s16(wb & 0xFFFF)
                        for b2 in range(b + 1, b + 6):
                            vb2 = va - b2 * 4
                            if vb2 < seg_s:
                                break
                            wb2 = words[(vb2 - cxd.IMAGE_BASE) >> 2]
                            if ((wb2 >> 26) & 0x3F) == 0x0F and ((wb2 >> 16) & 0x1F) == rs_b:
                                hi_b = wb2 & 0xFFFF
                                if hi_b in (0x8066, 0x8068):
                                    ring_ptrs.add(((hi_b << 16) + off_b) & cxd.MASK)
                                break
    return sorted(ring_ptrs)


def discover_gp_sbss_pointers(words: tuple[int, ...], raw_len: int) -> list[int]:
    """Auto-discover uninitialized ``$gp``-``.sbss`` pointer globals dereferenced in IMG1/IMG2 text."""
    seen: set[int] = set()
    heap_heads = {
        (cxd.REAL_GP1 - 0x5FF4) & cxd.MASK,
        (cxd.REAL_GP2 - 0x66D4) & cxd.MASK,
    }
    for seg_s, seg_e, gp in (
        (*cxd.IMG1_TEXT_RANGE, cxd.REAL_GP1),
        (*cxd.IMG2_TEXT_RANGE, cxd.REAL_GP2),
    ):
        for va in range(seg_s, seg_e - 8, 4):
            w = words[(va - cxd.IMAGE_BASE) >> 2]
            if ((w >> 26) & 0x3F) == 0x23 and ((w >> 21) & 0x1F) == 28:
                rt = (w >> 16) & 0x1F
                if rt == 0:
                    continue
                addr = (gp + cxd._s16(w & 0xFFFF)) & cxd.MASK
                if addr in seen or addr in heap_heads:
                    continue
                for k in range(1, 5):
                    w2 = words[((va + k * 4) - cxd.IMAGE_BASE) >> 2]
                    if ((w2 >> 26) & 0x3F) in (0x20, 0x21, 0x23, 0x24, 0x25, 0x28, 0x29, 0x2B) and (
                        (w2 >> 21) & 0x1F
                    ) == rt:
                        pa = addr & 0x1FFFFFFF
                        if pa + 4 > raw_len or words[pa >> 2] == 0:
                            seen.add(addr)
                        break
    return sorted(seen)


def build_rtos_mem_writes(
    words: tuple[int, ...], raw_len: int
) -> tuple[tuple[tuple[int, bytes], ...], dict[str, Any]]:
    """Build deterministic RTOS RAM initialization writes (identical for Python & Unicorn)."""
    trace_rings = discover_trace_rings(words)
    gp_sbss = discover_gp_sbss_pointers(words, raw_len)

    heap1 = 0x82400000
    heap2 = 0x82500000
    writes: list[tuple[int, bytes]] = [
        # SPU heap freelist (spu_heap_init @ 0x80119720) & MBP heap freelist (mbp_heap_init @ 0x80529c9c)
        ((cxd.REAL_GP1 - 0x5FF4) & cxd.MASK, struct.pack("<I", heap1)),
        (heap1, struct.pack("<IIII", 0x00100001, 0, 0, 0)),
        ((cxd.REAL_GP2 - 0x66D4) & cxd.MASK, struct.pack("<I", heap2)),
        (heap2, struct.pack("<IIII", 0x00100001, 0, 0, 0)),
        # MIPS32 O32 stack arguments (+0x10..+0x1c($sp))
        (
            cxd.SP_INIT + 0x10,
            struct.pack(
                "<IIII",
                cxd.OBJ_BASE + 0x10000,
                cxd.OBJ_BASE + 0x14000,
                cxd.OBJ_BASE + 0x18000,
                cxd.OBJ_BASE + 0x1C000,
            ),
        ),
    ]
    for ptr_addr in trace_rings:
        writes.append((ptr_addr, struct.pack("<II", (ptr_addr + 8) & cxd.MASK, 0)))

    pool_base = 0x82800000
    all_singletons = sorted(set(gp_sbss) | set(VERIFIED_BSS_SINGLETON_PTRS))
    for idx, addr in enumerate(all_singletons):
        writes.append((addr, struct.pack("<I", (pool_base + idx * 0x4000) & cxd.MASK)))

    meta = {
        "trace_ring_count": len(trace_rings),
        "trace_ring_addrs": [f"0x{a:08x}" for a in trace_rings],
        "gp_sbss_singleton_count": len(gp_sbss),
        "bss_singleton_count": len(VERIFIED_BSS_SINGLETON_PTRS),
        "total_singleton_ptrs": len(all_singletons),
        "spu_heap_head": f"0x{(cxd.REAL_GP1 - 0x5FF4) & cxd.MASK:08x}",
        "mbp_heap_head": f"0x{(cxd.REAL_GP2 - 0x66D4) & cxd.MASK:08x}",
    }
    return tuple(writes), meta


def build_ucp_hardware_banks(words: tuple[int, ...]) -> tuple[dict[int, int], dict[int, int], int]:
    """Build explicit ``[O]``-observed UCP register banks (``ucp_strict=True``, zero fallback)."""
    obs: set[int] = set()
    for seg_s, seg_e in (cxd.IMG1_TEXT_RANGE, cxd.IMG2_TEXT_RANGE):
        for va in range(seg_s, seg_e, 4):
            if cxd._is_embedded_table(va):
                continue
            d = cxd.decode_cxd_insn(words[(va - cxd.IMAGE_BASE) >> 2], va)
            if d and d.mnemonic.startswith("ucp_"):
                obs.add(d.imm)
    ready_bank = {r: (1 if (r in READY_BIT0_UCP_REGS or r == 0x400) else 0) for r in sorted(obs)}
    idle_bank = {r: (1 if r in READY_BIT0_UCP_REGS else 0) for r in sorted(obs)}
    return ready_bank, idle_bank, len(obs)


def collect_artifact_rows(
    funcs: list[tuple[int, int, str]],
    words: tuple[int, ...],
    raw_len: int,
) -> tuple[list[list[str]], Counter[str]]:
    """Classify and return exact per-VA rows for all 4,978 Phase-0 scanner artifacts."""
    rows: list[list[str]] = []
    counts: Counter[str] = Counter()
    for va, _sz, _orig in funcs:
        in_text = (cxd.IMG1_TEXT_RANGE[0] <= va < cxd.IMG1_TEXT_RANGE[1]) or (
            cxd.IMG2_TEXT_RANGE[0] <= va < cxd.IMG2_TEXT_RANGE[1]
        )
        off = va - cxd.IMAGE_BASE
        w0 = words[off >> 2] if (0 <= off and off + 4 <= raw_len) else 0
        prev = words[(off >> 2) - 1] if (off >= 4 and off <= raw_len) else 0
        if not in_text:
            cat = "non_code_data_region"
        elif cxd._is_embedded_table(va):
            cat = "embedded_rtos_table"
        elif (w0 & 0xFFFF8000) == 0x27BD0000:
            if prev == 0x03E00008:
                cat = "pos_sp_jr_ra_delay_slot"
            else:
                op_p = (prev >> 26) & 0x3F
                if op_p in (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17) or (
                    op_p == 0 and (prev & 0x3F) in (0x08, 0x09)
                ):
                    cat = "pos_sp_other_branch_delay_slot"
                else:
                    cat = "pos_sp_inline_epilogue"
        else:
            continue
        counts[cat] += 1
        rows.append([f"0x{va:08x}", cat, f"0x{w0:08x}", f"0x{prev:08x}"])
    rows.sort(key=lambda r: int(r[0], 16))
    return rows, counts


def verify_strings_live_unicorn(
    raw: bytes,
    words: tuple[int, ...],
    strs: list[tuple[int, str]],
) -> tuple[list[list[Any]], Counter[str]]:
    """Verify CFG-edge, branch-delay-slot ``lui``, ``jal``-delay-slot, and ``$gp`` strings live in Unicorn 2.1.4."""
    from unicorn import UC_ARCH_MIPS, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS32, Uc
    from unicorn import mips_const as mc

    raw_len = len(raw)
    str_set = {va for va, _ in strs}
    sites: dict[int, list[tuple[str, int, int, int, int, int]]] = defaultdict(list)

    for seg_s, seg_e, gp in (
        (*cxd.IMG1_TEXT_RANGE, cxd.REAL_GP1),
        (*cxd.IMG2_TEXT_RANGE, cxd.REAL_GP2),
    ):
        br_ds_hi: dict[int, list[tuple[int, int, int, int]]] = defaultdict(list)
        for cur in range(seg_s, seg_e - 4, 4):
            if cxd._is_embedded_table(cur):
                continue
            w = words[(cur - cxd.IMAGE_BASE) >> 2]
            op = (w >> 26) & 0x3F
            imm = w & 0xFFFF
            tgt = None
            if op in (0x01, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17):
                tgt = (cur + 4 + (cxd._s16(imm) << 2)) & cxd.MASK
            elif op == 0x02:
                tgt = ((cur + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
            if tgt is not None and seg_s <= tgt < seg_e:
                ds_w = words[((cur + 4) - cxd.IMAGE_BASE) >> 2]
                if ((ds_w >> 26) & 0x3F) == 0x0F:
                    ds_rt = (ds_w >> 16) & 0x1F
                    ds_imm = ds_w & 0xFFFF
                    br_ds_hi[tgt].append((ds_rt, (ds_imm << 16) & cxd.MASK, cur + 4, cur))

        hi: dict[int, tuple[int, int, int, int]] = {}
        clear_after_ds = False
        for cur in range(seg_s, seg_e, 4):
            if cxd._is_embedded_table(cur):
                hi.clear()
                clear_after_ds = False
                continue
            w = words[(cur - cxd.IMAGE_BASE) >> 2]
            op = (w >> 26) & 0x3F
            rs = (w >> 21) & 0x1F
            rt = (w >> 16) & 0x1F
            rd = (w >> 11) & 0x1F
            fn = w & 0x3F
            imm = w & 0xFFFF

            if cur in br_ds_hi:
                for drt, dhi, dlui, dbr in br_ds_hi[cur]:
                    hi[drt] = (dhi, dlui, dbr, cur)

            if op == 0x0F:
                hi[rt] = ((imm << 16) & cxd.MASK, cur, 0, 0)
            elif op in (0x08, 0x09):
                if rs == 28:
                    v = (gp + cxd._s16(imm)) & cxd.MASK
                    if v in str_set:
                        sites[v].append(("GP_ADDIU", cur, cur, rt, 0, 0))
                elif rs in hi:
                    v = (hi[rs][0] + cxd._s16(imm)) & cxd.MASK
                    if v in str_set:
                        kind = "BR_DS_LUI_ADDIU" if hi[rs][2] else "LUI_ADDIU"
                        sites[v].append((kind, hi[rs][1], cur, rt, hi[rs][2], hi[rs][3]))
                if rt != rs:
                    hi.pop(rt, None)
            elif op == 0x0D and rs in hi:
                v = (hi[rs][0] | imm) & cxd.MASK
                if v in str_set:
                    kind = "BR_DS_LUI_ORI" if hi[rs][2] else "LUI_ORI"
                    sites[v].append((kind, hi[rs][1], cur, rt, hi[rs][2], hi[rs][3]))
                if rt != rs:
                    hi.pop(rt, None)
            elif op == 0 and fn in (0x21, 0x25) and rt == 0 and rs in hi:
                hi[rd] = hi[rs]
            elif op == 0 and fn in (
                0x00, 0x02, 0x03, 0x04, 0x06, 0x07, 0x0A, 0x0B, 0x10, 0x12,
                0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x2A, 0x2B, 0x2C, 0x2D,
            ):
                hi.pop(rd, None)
            elif op in (0x0A, 0x0B, 0x0C, 0x0E, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26):
                hi.pop(rt, None)
            elif op == 0x03:
                if cur + 4 < seg_e:
                    ds_w = words[((cur + 4) - cxd.IMAGE_BASE) >> 2]
                    ds_op = (ds_w >> 26) & 0x3F
                    ds_rs = (ds_w >> 21) & 0x1F
                    ds_rt = (ds_w >> 16) & 0x1F
                    ds_imm = ds_w & 0xFFFF
                    if ds_op in (0x08, 0x09) and ds_rs in hi:
                        v = (hi[ds_rs][0] + cxd._s16(ds_imm)) & cxd.MASK
                        if v in str_set:
                            kind = "BR_DS_JAL_DS_ADDIU" if hi[ds_rs][2] else "JAL_DS_ADDIU"
                            sites[v].append((kind, hi[ds_rs][1], cur + 4, ds_rt, hi[ds_rs][2], hi[ds_rs][3]))
                    elif ds_op == 0x0D and ds_rs in hi:
                        v = (hi[ds_rs][0] | ds_imm) & cxd.MASK
                        if v in str_set:
                            kind = "BR_DS_JAL_DS_ORI" if hi[ds_rs][2] else "JAL_DS_ORI"
                            sites[v].append((kind, hi[ds_rs][1], cur + 4, ds_rt, hi[ds_rs][2], hi[ds_rs][3]))
                for cr in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 24, 25):
                    hi.pop(cr, None)
            elif op == 0x1C and fn == 0x24:
                hi.pop(rt, None)
            elif op == 0x1A and rs == 7:
                hi.pop(rt, None)

            if clear_after_ds:
                hi.clear()
                clear_after_ds = False
            elif op == 0 and fn == 0x08 and rs == 31:
                clear_after_ds = True

    uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x00000000, 0x04000000)
    uc.mem_write(0x00000000, raw)
    uc_gprs = tuple(mc.UC_MIPS_REG_ZERO + i for i in range(32))

    def is_ctrl(w: int) -> bool:
        op = (w >> 26) & 0x3F
        fn = w & 0x3F
        return op in (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17) or (
            op == 0 and fn in (0x08, 0x09, 0x0C, 0x0D)
        )

    def try_site(sva: int, kind: str, lui_va: int, add_va: int, rt: int, br_va: int, tgt_va: int) -> tuple[bool, int]:
        prev_w = words[((add_va - 4) - cxd.IMAGE_BASE) >> 2] if add_va >= cxd.IMAGE_BASE + 4 else 0
        in_jal_ds = ((prev_w >> 26) & 0x3F) == 0x03
        jal_target = ((add_va & 0xF0000000) | ((prev_w & 0x03FFFFFF) << 2)) if in_jal_ds else 0

        if kind == "GP_ADDIU":
            start_va = add_va
            span_s, span_e = add_va, add_va
        elif br_va:
            start_va = br_va
            span_s = tgt_va
            span_e = (add_va - 4) if in_jal_ds else add_va
            if span_e < span_s or (span_e - span_s) > 64 * 4:
                return False, 0
        else:
            start_va = lui_va
            span_s = lui_va
            span_e = (add_va - 4) if in_jal_ds else add_va
            if span_e < span_s or (span_e - span_s) > 64 * 4:
                return False, 0

        for cur in range(span_s, span_e, 4):
            w = words[(cur - cxd.IMAGE_BASE) >> 2]
            if is_ctrl(w) or cxd.decode_cxd_insn(w, cur) is not None:
                return False, 0

        for r in range(1, 32):
            uc.reg_write(uc_gprs[r], cxd.OBJ_BASE if r in (4, 5, 6, 7, 16, 17, 18, 19, 20, 21, 22, 23, 30) else 0)
        uc.reg_write(uc_gprs[29], cxd.SP_INIT)
        uc.reg_write(uc_gprs[31], cxd.SENTINEL)
        uc.reg_write(uc_gprs[28], cxd.REAL_GP2 if start_va >= cxd.IMG2_SPLIT else cxd.REAL_GP1)

        if br_va:
            bw = words[(br_va - cxd.IMAGE_BASE) >> 2]
            bop = (bw >> 26) & 0x3F
            brs = (bw >> 21) & 0x1F
            brt = (bw >> 16) & 0x1F
            if bop in (0x04, 0x14):
                if brs:
                    uc.reg_write(uc_gprs[brs], 0)
                if brt:
                    uc.reg_write(uc_gprs[brt], 0)
            elif bop in (0x05, 0x15):
                if brs and brt:
                    uc.reg_write(uc_gprs[brs], 1)
                    uc.reg_write(uc_gprs[brt], 0)
                elif brs:
                    uc.reg_write(uc_gprs[brs], 1)
                elif brt:
                    uc.reg_write(uc_gprs[brt], 1)
            elif bop in (0x06, 0x16):
                if brs:
                    uc.reg_write(uc_gprs[brs], 0)
            elif bop in (0x07, 0x17):
                if brs:
                    uc.reg_write(uc_gprs[brs], 1)
            elif bop == 0x01:
                if brt in (0x00, 0x02, 0x10) and brs:
                    uc.reg_write(uc_gprs[brs], 0xFFFFFFFF)
                elif brt in (0x01, 0x03, 0x11) and brs:
                    uc.reg_write(uc_gprs[brs], 0)

        stop_va = jal_target if in_jal_ds else ((add_va + 4) & cxd.MASK)
        try:
            uc.ctl_remove_cache(start_va, max(start_va + 256, add_va + 8))
            if br_va and tgt_va:
                uc.ctl_remove_cache(tgt_va, max(tgt_va + 256, add_va + 8))
            uc.emu_start(start_va, stop_va, count=100)
            got = uc.reg_read(uc_gprs[rt]) & cxd.MASK
            if got != sva:
                return False, 0
            off = sva - cxd.IMAGE_BASE
            nul = raw.find(b"\x00", off, min(raw_len, off + 1024))
            if nul <= off:
                return False, 0
            mem_bytes = bytes(uc.mem_read(sva & 0x1FFFFFFF, nul - off))
            if mem_bytes != raw[off:nul]:
                return False, 0
            return True, start_va
        except Exception:
            return False, 0

    rows: list[list[Any]] = []
    methods: Counter[str] = Counter()
    for sva in sorted(sites):
        for kind, lui_va, add_va, rt, br_va, tgt_va in sites[sva]:
            ok, start_va = try_site(sva, kind, lui_va, add_va, rt, br_va, tgt_va)
            if ok:
                off = sva - cxd.IMAGE_BASE
                nul = raw.find(b"\x00", off, min(raw_len, off + 1024))
                s_sha = _sha256(raw[off:nul])[:16]
                methods[kind] += 1
                rows.append([
                    f"0x{sva:08x}",
                    kind,
                    f"0x{start_va:08x}",
                    f"0x{add_va:08x}",
                    rt,
                    s_sha,
                ])
                break
    return rows, methods


def _write_jsonl_parts(
    map_dir: Path,
    prefix: str,
    rows: list[list[Any]],
) -> list[dict[str, Any]]:
    parts_meta: list[dict[str, Any]] = []
    cur_lines: list[str] = []
    cur_bytes = 0
    part_no = 1

    def flush() -> None:
        nonlocal cur_lines, cur_bytes, part_no
        if not cur_lines:
            return
        fname = f"{prefix}{part_no:02d}.jsonl"
        text = "".join(cur_lines)
        blob = text.encode("utf-8")
        (map_dir / fname).write_text(text, encoding="utf-8", newline="\n")
        parts_meta.append({
            "file": fname,
            "rows": len(cur_lines),
            "bytes": len(blob),
            "sha256": _sha256(blob),
        })
        cur_lines = []
        cur_bytes = 0
        part_no += 1

    for row in rows:
        ln = json.dumps(row, separators=(",", ":")) + "\n"
        b = len(ln.encode("utf-8"))
        if cur_lines and cur_bytes + b > MAX_PART_BYTES:
            flush()
        cur_lines.append(ln)
        cur_bytes += b
    flush()
    return parts_meta


def read_e9668_fn_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
    idx_path = map_dir / FN_INDEX_NAME
    if not idx_path.is_file():
        raise SystemExit(f"missing {idx_path}")
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    rows: list[list[Any]] = []
    for part in idx.get("parts", []):
        p = map_dir / part["file"]
        if not p.is_file():
            raise SystemExit(f"missing part {p}")
        blob = p.read_bytes().replace(b"\r\n", b"\n")
        if _sha256(blob) != part["sha256"] or len(blob) != part["bytes"]:
            raise SystemExit(f"sha256/size mismatch in {p}")
        part_rows = [json.loads(ln) for ln in blob.decode("utf-8").splitlines() if ln.strip()]
        if len(part_rows) != part["rows"]:
            raise SystemExit(f"row count mismatch in {p}")
        rows.extend(part_rows)
    if len(rows) != idx.get("rows"):
        raise SystemExit(f"total row mismatch: {len(rows)} != {idx.get('rows')}")
    return idx, rows


def read_e9668_str_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
    idx_path = map_dir / STR_INDEX_NAME
    if not idx_path.is_file():
        raise SystemExit(f"missing {idx_path}")
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    rows: list[list[Any]] = []
    for part in idx.get("parts", []):
        p = map_dir / part["file"]
        if not p.is_file():
            raise SystemExit(f"missing part {p}")
        blob = p.read_bytes().replace(b"\r\n", b"\n")
        if _sha256(blob) != part["sha256"] or len(blob) != part["bytes"]:
            raise SystemExit(f"sha256/size mismatch in {p}")
        part_rows = [json.loads(ln) for ln in blob.decode("utf-8").splitlines() if ln.strip()]
        if len(part_rows) != part["rows"]:
            raise SystemExit(f"row count mismatch in {p}")
        rows.extend(part_rows)
    if len(rows) != idx.get("rows"):
        raise SystemExit(f"total row mismatch: {len(rows)} != {idx.get('rows')}")
    return idx, rows


def check_e9668_artifacts(map_dir: Path) -> dict[str, Any]:
    """Offline fail-closed verification of all E9668 ledgers, curation manifest, and shards."""
    fn_idx, fn_rows = read_e9668_fn_ledger(map_dir)
    str_idx, str_rows = read_e9668_str_ledger(map_dir)

    base = dashboard.load_denominators(map_dir)
    shards = dashboard.load_shards(map_dir)
    dashboard.validate(shards, base)
    curation = dashboard.load_curation(map_dir)
    if curation is None:
        raise SystemExit(f"missing {map_dir / CURATION_NAME}")
    dashboard.validate_curation(curation, base, shards, map_dir)

    # Verify zero overlap between excluded artifacts and ALL promoted ledger VAs (E0887..E9668)
    art_path = map_dir / curation["excluded_ledger"]["file"]
    art_vas = {
        json.loads(ln)[0]
        for ln in art_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }
    _r_idx, r_rows = vr.read_ledger(map_dir)
    deep_idx = json.loads((map_dir / "mips-deep-index.json").read_text(encoding="utf-8"))
    d_rows = [
        json.loads(ln)
        for p in deep_idx.get("parts", [])
        for ln in (map_dir / p["file"]).read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    _c_idx, c_rows = cxd.read_cxd_ledger(map_dir)
    _g_idx, g_rows = dag.read_dag_ledger(map_dir)

    all_promoted_vas = (
        {r[0] for r in r_rows}
        | {r[0] for r in d_rows}
        | {r[0] for r in c_rows}
        | {r[0] for r in g_rows}
        | {r[0] for r in fn_rows}
    )
    overlap = art_vas & all_promoted_vas
    if overlap:
        raise SystemExit(f"fail-closed violation: {len(overlap)} excluded artifacts appear in promoted ledgers")

    # Verify strict promotion bar on E9668 function rows: UCP/VTABLE/RTOS rows cannot be "S"
    for row in fn_rows:
        st_ch, method = row[1], row[4]
        if method in ("CXD_UCP_HW_REPLAY", "CXD_VTABLE_E9668", "CXD_RTOS_REPLAY") and st_ch != "D":
            raise SystemExit(f"fail-closed violation: non-pure method {method} promoted as {st_ch} at {row[0]}")

    res = dashboard.compute(shards, curation=curation)
    return {
        "fn_rows": len(fn_rows),
        "str_rows": len(str_rows),
        "excluded_artifacts": len(art_vas),
        "artifact_promoted_overlap": 0,
        "raw_overall_pct": round(res["overall"] * 100.0, 2),
        "curated_overall_pct": round(res["curated_overall"] * 100.0, 2),
        "fn_methods": fn_idx.get("method_counts", {}),
        "str_methods": str_idx.get("method_counts", {}),
    }


def promote_e9668(
    vcd_path: Path,
    db_path: Path,
    map_dir: Path,
    receipt_path: Path,
    write_shards: bool = True,
) -> dict[str, Any]:
    raw = vcd_path.read_bytes()
    vcd_sha = _sha256(raw)
    if vcd_sha != cxd.VCD_SHA256:
        raise SystemExit(f"SHA-256 mismatch: {vcd_sha}")
    raw_len = len(raw)
    words = struct.unpack(f"<{raw_len // 4}I", raw[: (raw_len // 4) * 4])

    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        funcs = db.execute("SELECT va, size, origins FROM function ORDER BY va").fetchall()
        strs = db.execute("SELECT va, text FROM string ORDER BY va").fetchall()
    finally:
        db.close()

    # 1. Load all 4 prior ledgers (E0887 + E9656 + E9663 + E9665)
    _r_idx, r_rows = vr.read_ledger(map_dir)
    deep_idx = json.loads((map_dir / "mips-deep-index.json").read_text(encoding="utf-8"))
    d_rows = [
        json.loads(ln)
        for p in deep_idx.get("parts", [])
        for ln in (map_dir / p["file"]).read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    _c_idx, c_rows = cxd.read_cxd_ledger(map_dir)
    _g_idx, g_rows = dag.read_dag_ledger(map_dir)

    prior_s: set[int] = set()
    prior_d: set[int] = set()
    prior_shard_of_d: dict[int, str] = {}
    for rows in (r_rows, d_rows, c_rows, g_rows):
        for r in rows:
            va = int(r[0], 16)
            st = r[1]
            if st == "S":
                prior_s.add(va)
                prior_d.discard(va)
                prior_shard_of_d.pop(va, None)
            elif st == "D" and va not in prior_s:
                prior_d.add(va)
                prior_shard_of_d[va] = r[2]
    prior_all = prior_s | prior_d

    # 2. Classify all 11,764 candidates & collect exact 4,978 artifact rows
    taxonomy, real_starts, real_end = dag.classify_candidates(funcs, words, raw_len)
    art_rows, art_cats = collect_artifact_rows(funcs, words, raw_len)
    assert len(art_rows) == taxonomy["phase0_scanner_artifacts_total"]
    art_va_ints = {int(r[0], 16) for r in art_rows}
    assert not (art_va_ints & prior_all), "prior ledger overlaps Phase-0 artifact"

    # Full-span pure-CPU DAG set (forbidding CP0/UCP/MMIO/jalr/syscall/break/halt/sdbbp)
    full_funcs = [(va, real_end[va] - va, "real") for va in real_starts]
    pure_dag_static = cxd._compute_pure_dag_cxd(full_funcs, words, raw_len)
    clean_full: set[int] = set()
    for va in pure_dag_static:
        off = va - cxd.IMAGE_BASE
        nw = (real_end[va] - va) // 4
        bad_op = False
        for i in range(nw):
            w = words[(off >> 2) + i]
            op = (w >> 26) & 0x3F
            fn = w & 0x3F
            if op in (0x10, 0x1A, 0x2C) or (op == 0 and fn in (0x09, 0x0C, 0x0D)) or w in (0x70000000, 0x7000003F):
                bad_op = True
                break
        if not bad_op:
            clean_full.add(va)
    pure_dag_static = clean_full

    # 3. Build genuine RTOS RAM seed + explicit [O] UCP hardware banks
    rtos_writes, rtos_meta = build_rtos_mem_writes(words, raw_len)
    ucp_ready, ucp_idle, ucp_obs_count = build_ucp_hardware_banks(words)

    # Pre-filter with run_cxd_mips_py
    py_cands: list[tuple[int, int, list[tuple[int, int, int]], bool, bool, bool]] = []
    for va in real_starts:
        if va in prior_all:
            continue
        oks: list[tuple[int, int, int]] = []  # (bank_id, prof_idx, py_v0)
        any_mmio = any_ucp = any_jalr = False
        for pi, prof in enumerate(E9668_PROFILES):
            res = cxd.run_cxd_mips_py(
                words, raw_len, va, *prof,
                max_steps=3000,
                ucp_regs=ucp_ready,
                ucp_strict=True,
                mem_writes=rtos_writes,
            )
            if res["status"] == "OK":
                oks.append((0, pi, res["v0"]))
                any_mmio |= res["touched_mmio"]
                any_ucp |= res["touched_ucp"]
                any_jalr |= res["used_jalr"]
                if len(oks) >= 2:
                    break
        if len(oks) < 2:
            for pi, prof in enumerate(E9668_PROFILES[:4]):
                res = cxd.run_cxd_mips_py(
                    words, raw_len, va, *prof,
                    max_steps=3000,
                    ucp_regs=ucp_idle,
                    ucp_strict=True,
                    mem_writes=rtos_writes,
                )
                if res["status"] == "OK":
                    oks.append((1, pi, res["v0"]))
                    any_mmio |= res["touched_mmio"]
                    any_ucp |= res["touched_ucp"]
                    any_jalr |= res["used_jalr"]
                    if len(oks) >= 2:
                        break
        if len(oks) >= 2:
            py_cands.append((va, real_end[va] - va, oks, any_mmio, any_ucp, any_jalr))

    # 4. Cross-verify EVERY candidate in live Unicorn 2.1.4 (0 mismatches allowed!)
    runner = cxd.UnicornCxdMipsRunner(raw)
    live_rows: list[list[Any]] = []
    live_new_s: set[int] = set()
    live_new_d: set[int] = set()
    unicorn_mismatches = 0
    method_counts: Counter[str] = Counter()

    for va, sz, oks, any_mmio, any_ucp, any_jalr in py_cands:
        all_match = True
        p_tags: list[str] = []
        v0_out: list[str] = []
        uc_custom: set[str] = set()
        all_ic_one = True
        uc_touched_ucp = False
        for bank_id, pi, py_v0 in oks:
            bank = ucp_ready if bank_id == 0 else ucp_idle
            uc_ok, uc_v0, st = runner.run(
                va, *E9668_PROFILES[pi],
                max_steps=3000,
                mem_writes=rtos_writes,
                ucp_regs=bank,
                ucp_strict=True,
            )
            if not uc_ok or uc_v0 != py_v0:
                all_match = False
                break
            if st.ic != 1:
                all_ic_one = False
            uc_touched_ucp |= st.touched_ucp
            p_tags.append(f"{'R' if bank_id == 0 else 'I'}{pi}")
            v0_out.append(hex(uc_v0))
            uc_custom |= set(st.custom_counts)
        if not all_match:
            unicorn_mismatches += 1
            continue
        any_ucp_all = any_ucp or uc_touched_ucp
        is_spec = (va in pure_dag_static) and all_ic_one and (not any_mmio) and (not any_ucp_all) and (not any_jalr)
        if is_spec:
            st_ch = "S"
            method = "CXD_RTOS_DAG"
            live_new_s.add(va)
        else:
            st_ch = "D"
            if any_ucp_all:
                method = "CXD_UCP_HW_REPLAY"
            elif any_jalr:
                method = "CXD_VTABLE_E9668"
            else:
                method = "CXD_RTOS_REPLAY"
            live_new_d.add(va)
        method_counts[method] += 1
        off = va - cxd.IMAGE_BASE
        body_sha = _sha256(raw[off : min(raw_len, off + sz)])[:16]
        live_rows.append([
            f"0x{va:08x}", st_ch, "C9R", sz, method, "L", p_tags, v0_out, sorted(uc_custom), body_sha,
        ])

    # 5. Re-run ultra-strict ABI-balanced REC_DAG_CLOSED on expanded live_spec_ready
    closed_set, strict_meta = dag.compute_strict_rec_dag_closed(
        real_starts, real_end, words, prior_s | live_new_s
    )
    dag_rows: list[list[Any]] = []
    for va in sorted(closed_set):
        if va in prior_s or va in live_new_s or va in live_new_d:
            continue
        prev = "D" if va in prior_d else "L"
        meta = strict_meta[va]
        sz = meta["size"]
        off = va - cxd.IMAGE_BASE
        body_sha = _sha256(raw[off : min(raw_len, off + sz)])[:16]
        method_counts[f"REC_DAG_CLOSED_{prev}_TO_S"] += 1
        dag_rows.append([
            f"0x{va:08x}",
            "S",
            prior_shard_of_d.get(va, "C9R") if prev == "D" else "C9R",
            sz,
            "REC_DAG_CLOSED",
            prev,
            meta["callees"][:8],
            [f"frame={meta['frame']}"],
            meta["custom_ops"],
            body_sha,
        ])

    all_fn_rows = sorted(live_rows + dag_rows, key=lambda r: int(r[0], 16))

    # 6. Live Unicorn 2.1.4 CFG-edge + delay-slot string verification
    str_rows, str_methods = verify_strings_live_unicorn(raw, words, strs)
    spec_strs_total = len(str_rows)

    # 7. Write LF-only pinned ledgers + curation manifest + updated shards (functions & strings ONLY!)
    fn_parts = _write_jsonl_parts(map_dir, FN_PART_PREFIX, all_fn_rows)
    delta_by_shard: dict[str, dict[str, int]] = {}
    for r in all_fn_rows:
        st_ch, sh, prev = r[1], r[2], r[5]
        d_sh = delta_by_shard.setdefault(sh, {"located": 0, "decompiled": 0, "spec_ready": 0})
        if st_ch == "S" and prev == "L":
            d_sh["located"] -= 1
            d_sh["spec_ready"] += 1
        elif st_ch == "S" and prev == "D":
            d_sh["decompiled"] -= 1
            d_sh["spec_ready"] += 1
        elif st_ch == "D" and prev == "L":
            d_sh["located"] -= 1
            d_sh["decompiled"] += 1
    fn_index = {
        "schema_version": 1,
        "evidence": EVIDENCE_ID,
        "delta_by_shard": delta_by_shard,
        "vcd_sha256": vcd_sha,
        "rows": len(all_fn_rows),
        "new_spec_ready_from_located": sum(1 for r in all_fn_rows if r[1] == "S" and r[5] == "L"),
        "new_spec_ready_from_decompiled": sum(1 for r in all_fn_rows if r[1] == "S" and r[5] == "D"),
        "new_decompiled_from_located": sum(1 for r in all_fn_rows if r[1] == "D" and r[5] == "L"),
        "unicorn_mismatches": unicorn_mismatches,
        "ucp_observed_registers": ucp_obs_count,
        "rtos_seed": rtos_meta,
        "method_counts": dict(sorted(method_counts.items())),
        "parts": fn_parts,
    }
    (map_dir / FN_INDEX_NAME).write_text(
        json.dumps(fn_index, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    str_parts = _write_jsonl_parts(map_dir, STR_PART_PREFIX, str_rows)
    str_index = {
        "schema_version": 1,
        "evidence": EVIDENCE_ID,
        "vcd_sha256": vcd_sha,
        "rows": spec_strs_total,
        "method_counts": dict(sorted(str_methods.items())),
        "parts": str_parts,
    }
    (map_dir / STR_INDEX_NAME).write_text(
        json.dumps(str_index, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # Write curation-e9668-artifacts.jsonl & curation_e9668.json (LF-only)
    art_text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in art_rows)
    art_blob = art_text.encode("utf-8")
    (map_dir / CURATION_LEDGER_NAME).write_text(art_text, encoding="utf-8", newline="\n")
    excl_total = len(art_rows)
    excl_u = E0879_EXCLUDED_UNMAPPED_ARTIFACTS
    excl_l = excl_total - excl_u
    curation_manifest = {
        "schema_version": 1,
        "evidence": EVIDENCE_ID,
        "image_sha256": vcd_sha,
        "image_bytes": raw_len,
        "raw_functions": len(funcs),
        "active_functions": len(funcs) - excl_total,
        "excluded_functions_total": excl_total,
        "excluded_functions_by_category": {
            cat: int(art_cats.get(cat, 0)) for cat in dashboard.ARTIFACT_CATEGORIES
        },
        "excluded_functions_by_state": {
            "unmapped": excl_u,
            "located": excl_l,
            "decompiled": 0,
            "spec_ready": 0,
        },
        "excluded_ledger": {
            "file": CURATION_LEDGER_NAME,
            "rows": excl_total,
            "bytes": len(art_blob),
            "sha256": _sha256(art_blob),
        },
        "notes": [
            "Raw function denominator (11,764) is preserved unchanged in all shards and dashboards.",
            "All 4,978 excluded entries are [O]-proven Phase-0 prologue-scanner artifacts "
            "(4,939 pos_sp_jr_ra_delay_slot, 22 pos_sp_inline_epilogue, 4 pos_sp_other_branch_delay_slot, "
            "13 non_code_data_region) with 0 overlap against all promoted ledgers (E0887..E9668).",
            "State split uses E0879's measured 2,062 non-prologue UNMAPPED artifacts + 2,916 LOCATED "
            "epilogue artifacts, retaining 9 genuine UNMAPPED true-prologue functions in the active denominator.",
        ],
    }
    (map_dir / CURATION_NAME).write_text(
        json.dumps(curation_manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    shard_updates: dict[str, Any] = {}
    if write_shards:
        # Update ONLY coverage.functions (and C9R coverage.strings) without touching items.*
        by_shard_l_to_s: Counter[str] = Counter()
        by_shard_d_to_s: Counter[str] = Counter()
        by_shard_l_to_d: Counter[str] = Counter()
        for r in all_fn_rows:
            st_ch, sh, prev = r[1], r[2], r[5]
            if st_ch == "S" and prev == "L":
                by_shard_l_to_s[sh] += 1
            elif st_ch == "S" and prev == "D":
                by_shard_d_to_s[sh] += 1
            elif st_ch == "D" and prev == "L":
                by_shard_l_to_d[sh] += 1

        # Compute current total SPEC_READY strings across all shards
        shards_data: dict[str, tuple[Path, dict[str, Any]]] = {}
        cur_str_s_total = 0
        for p in sorted((map_dir / "shards").glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            shards_data[d["shard"]] = (p, d)
            cur_str_s_total += d["coverage"]["strings"]["spec_ready"]

        str_delta = max(0, spec_strs_total - cur_str_s_total)

        for sh, (p, d) in shards_data.items():
            changed = False
            fc = d["coverage"]["functions"]
            l2s = by_shard_l_to_s.get(sh, 0)
            d2s = by_shard_d_to_s.get(sh, 0)
            l2d = by_shard_l_to_d.get(sh, 0)
            if l2s or d2s or l2d:
                assert fc["located"] >= l2s + l2d, f"{sh}: located underflow"
                assert fc["decompiled"] >= d2s, f"{sh}: decompiled underflow"
                fc["located"] -= l2s + l2d
                fc["decompiled"] = fc["decompiled"] - d2s + l2d
                fc["spec_ready"] += l2s + d2s
                assert fc["unmapped"] + fc["located"] + fc["decompiled"] + fc["spec_ready"] == fc["total"]
                changed = True
                shard_updates[f"{sh}.functions"] = dict(fc)
            if sh == "C9R" and str_delta > 0:
                sc = d["coverage"]["strings"]
                take_d = min(sc["decompiled"], str_delta)
                take_l = str_delta - take_d
                assert sc["located"] >= take_l, f"C9R string located underflow ({sc['located']} < {take_l})"
                sc["decompiled"] -= take_d
                sc["located"] -= take_l
                sc["spec_ready"] += str_delta
                assert sc["unmapped"] + sc["located"] + sc["decompiled"] + sc["spec_ready"] == sc["total"]
                changed = True
                shard_updates["C9R.strings"] = dict(sc)
            if changed:
                p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8", newline="\n")

    # Validate everything fail-closed!
    check_summary = check_e9668_artifacts(map_dir)

    receipt = {
        "evidence": EVIDENCE_ID,
        "vcd_sha256": vcd_sha,
        "vcd_bytes": raw_len,
        "taxonomy": taxonomy,
        "curation": curation_manifest,
        "rtos_seed": rtos_meta,
        "ucp_observed_registers": ucp_obs_count,
        "ucp_ready_bit0_registers": sorted(f"0x{r:03x}" for r in READY_BIT0_UCP_REGS),
        "ucp_busy_bit0_registers": sorted(f"0x{r:03x}" for r in BUSY_BIT0_UCP_REGS),
        "functions_promoted": {
            "total_rows": len(all_fn_rows),
            "new_spec_ready_from_located": fn_index["new_spec_ready_from_located"],
            "new_spec_ready_from_decompiled": fn_index["new_spec_ready_from_decompiled"],
            "new_decompiled_from_located": fn_index["new_decompiled_from_located"],
            "unicorn_mismatches": unicorn_mismatches,
            "method_counts": fn_index["method_counts"],
        },
        "strings_live_unicorn": {
            "total_verified": spec_strs_total,
            "method_counts": str_index["method_counts"],
        },
        "shard_updates": shard_updates,
        "dashboard_verification": check_summary,
    }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    return receipt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--map-dir", type=Path, default=ROOT / "docs" / "vcdcodec-map")
    ap.add_argument("--vcd", type=Path, default=None)
    ap.add_argument("--db", type=Path, default=None)
    ap.add_argument(
        "--receipt",
        type=Path,
        default=ROOT / "artifacts" / "analysis" / "vcdcodec-map" / "e9668_receipt.json",
    )
    ap.add_argument("--check", action="store_true", help="verify committed E9668 ledgers & curation offline")
    ap.add_argument("--no-write-shards", action="store_true")
    args = ap.parse_args(argv)

    if args.check:
        summary = check_e9668_artifacts(args.map_dir)
        print(json.dumps(summary, indent=2))
        return 0

    vcd_path = resolve_vcd_path(args.vcd)
    db_path = resolve_db_path(args.db)
    receipt = promote_e9668(
        vcd_path=vcd_path,
        db_path=db_path,
        map_dir=args.map_dir,
        receipt_path=args.receipt,
        write_shards=not args.no_write_shards,
    )
    print(json.dumps(receipt["dashboard_verification"], indent=2))
    print("Function promotions:", json.dumps(receipt["functions_promoted"], indent=2))
    print("Live Unicorn strings:", json.dumps(receipt["strings_live_unicorn"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
