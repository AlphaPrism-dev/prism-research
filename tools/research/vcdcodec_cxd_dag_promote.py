#!/usr/bin/env python3
"""E9665: Candidate function taxonomy, real-vtable/rich-profile Unicorn replay, and ABI-checked REC_DAG_CLOSED promotion.

Builds additively on E0887 (`mips-replay-*`), E9656 (`mips-deep-*`), and E9663 (`mips-cxd-isa-*`)
without relaxing any fidelity invariant:
- Exhaustively classifies all 11,764 Phase-0 candidate function entries (separating the 4,978
  non-function epilogue/BSS scanner artifacts from the 6,786 true executable functions).
- Executes remaining true functions across richer genuine struct/scalar profiles AND real
  unmodified C++ vtable pointers from `vcd_firmware.bin` `.rodata` (zero fabricated stubs),
  requiring 100% dual-engine agreement between `run_cxd_mips_py` and live Unicorn 2.1.4
  `UnicornCxdMipsRunner` across >= 2 profiles with `ucp_strict=True`.
- Computes ultra-strict ABI-balanced pure-CPU `REC_DAG_CLOSED` closure over 100%-decoded
  functions (zero `jalr`, zero indirect `jr != $ra`, zero MMIO/UCP/CP0/`mtic`/`mfic`/`halt`/`break`/`sdbbp`,
  balanced `$sp` frame and callee-saved `$s0..$s7/$fp/$ra` save/restore, every callee either
  live-Unicorn `SPEC_READY` or closed in the pure-CPU call graph).
- Expands live Unicorn straight-line string-materialization verification (`<= 40` insns, zero
  branches/jumps/calls).
- Touches ONLY `coverage.functions` and `coverage.strings` in `docs/vcdcodec-map/shards/*.json`
  (zero edits to `items.containers`, `items.anchors`, or `items.questions`).
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import cxd_mips32_isa as cxd  # noqa: E402
from tools.research import vcdcodec_mips_replay as vr  # noqa: E402

DAG_INDEX_NAME = "mips-cxd-dag-index.json"
DAG_PART_PREFIX = "mips-cxd-dag-"
MAX_PART_BYTES = 1_400_000
EVIDENCE_ID = "E9665"

CALLEE_SAVED_REGS = frozenset((16, 17, 18, 19, 20, 21, 22, 23, 30))

# Richer genuine struct/scalar profiles (all 64-byte aligned pointers + small valid integers)
RICH_PROFILES: tuple[tuple[int, int, int, int, int, int, int], ...] = (
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, cxd.OBJ_BASE + 0xC000, 1, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, cxd.OBJ_BASE + 0xC000, 2, 1, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, cxd.OBJ_BASE + 0xC000, 16, 16, 16),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, cxd.OBJ_BASE + 0xC000, 64, 64, 64),
    (cxd.OBJ_BASE, 0, 0, 0, 0, 0, 0),
    (cxd.OBJ_BASE, 1, 0, 0, 0, 0, 0),
    (cxd.OBJ_BASE, 0, cxd.OBJ_BASE + 0x4000, 0, 0, 0, 0),
    (cxd.OBJ_BASE, 0, 0, cxd.OBJ_BASE + 0x4000, 0, 0, 0),
    (0, cxd.OBJ_BASE, 0, 0, 0, 0, 0),
    (1, cxd.OBJ_BASE, 0, 0, 0, 0, 0),
    (0, 0, cxd.OBJ_BASE, 0, 0, 0, 0),
    (0, 0, 0, cxd.OBJ_BASE, 0, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, cxd.SUB1_BASE, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 1, 0, cxd.SUB1_BASE, 1, 0),
    (cxd.OBJ_BASE, 1, 1, 1, cxd.SUB1_BASE, 0, 0),
    (cxd.OBJ_BASE, 0, 0, 0, cxd.SUB1_BASE, cxd.SUB2_BASE, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, 0, cxd.SUB1_BASE, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 1, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 16, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x100, 0, 0),
    (1, 1, 1, 1, 0, 0, 0),
    (0, 1, 0, 0, 0, 0, 0),
    (16, 16, 16, 16, 0, 0, 0),
    (0xFFFFFFFF, 0, 0, 0, 0, 0, 0),
)

# Real unmodified C++ vtables discovered in vcd_firmware.bin .rodata (0x80170000..0x801a0000)
# Zero fabricated stubs: virtual calls dispatch to genuine Sony firmware methods.
REAL_VTABLE_PROFILES: tuple[tuple[int, int, int, int, int, int, int], ...] = (
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, cxd.OBJ_BASE + 0xC000, 0x80196F2C, 0x80196F2C, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x8019A8C4, 0x8019A8C4, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 1, 0, 0x80196E0C, 0x80196E0C, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x801975C4, 0x801975C4, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x8019605C, 0x8019605C, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x80198998, 0x80198998, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x80199678, 0x80199678, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0, 0x801978FC, 0x801978FC, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, 0, cxd.SUB1_BASE, 0x80196F2C, 0x80196F2C),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, 0, cxd.SUB1_BASE, 0x8019A8C4, 0x8019A8C4),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, 0, cxd.SUB1_BASE, 0x80196E0C, 0x80196E0C),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, 0, cxd.SUB1_BASE, 0x801975C4, 0x801975C4),
)

ALL_PROFILES: tuple[tuple[int, int, int, int, int, int, int], ...] = (
    cxd.CXD_PROFILES + RICH_PROFILES + REAL_VTABLE_PROFILES
)
VTABLE_START_IDX = len(cxd.CXD_PROFILES) + len(RICH_PROFILES)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _writes_gpr(w: int) -> int | None:
    op = (w >> 26) & 0x3F
    rt = (w >> 16) & 0x1F
    rd = (w >> 11) & 0x1F
    fn = w & 0x3F
    if op == 0:
        if fn in (
            0x00, 0x02, 0x03, 0x04, 0x06, 0x07, 0x09, 0x0A, 0x0B, 0x10, 0x12,
            0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x2A, 0x2B, 0x2C, 0x2D,
        ):
            return rd if rd else None
        return None
    if op in (0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26):
        return rt if rt else None
    if op == 0x1C and fn == 0x24:
        return rt if rt else None
    if op == 0x1F:
        if fn in (0x00, 0x04):
            return rt if rt else None
        if fn == 0x20:
            return rd if rd else None
    return None


def classify_candidates(
    funcs: list[tuple[int, int, str]],
    words: tuple[int, ...],
    raw_len: int,
) -> tuple[dict[str, Any], list[int], dict[int, int]]:
    """Exhaustively classify all 11,764 Phase-0 candidate functions into true functions vs scanner artifacts."""
    ptr_targets = {
        words[o >> 2]
        for o in range(0, raw_len - 3, 4)
        if (words[o >> 2] & 3) == 0 and cxd._in_text_range(words[o >> 2])
    }
    counts: Counter[str] = Counter()
    real_starts: list[int] = []
    non_code_sample: list[str] = []

    for va, _sz, orig in funcs:
        off = va - cxd.IMAGE_BASE
        w0 = words[off >> 2]
        if not cxd._in_text_range(va):
            if cxd._is_embedded_table(va):
                counts["embedded_rtos_table"] += 1
            else:
                counts["non_code_data_region"] += 1
                if len(non_code_sample) < 15:
                    non_code_sample.append(f"0x{va:08x}")
            continue
        is_pos = (w0 & 0xFFFF8000) == 0x27BD0000 and (w0 & 0xFFFF) != 0
        is_jal = "jal_target" in orig
        is_ptr = va in ptr_targets
        if is_pos and not is_jal and not is_ptr:
            wp = words[(off >> 2) - 1] if off >= 4 else 0
            if wp == 0x03E00008:
                counts["pos_sp_jr_ra_delay_slot"] += 1
            elif cxd.is_branch_or_jump(wp):
                counts["pos_sp_other_branch_delay_slot"] += 1
            else:
                counts["pos_sp_inline_epilogue"] += 1
            continue
        counts["true_executable_functions"] += 1
        real_starts.append(va)

    real_starts.sort()
    real_end: dict[int, int] = {}
    for idx_s, va in enumerate(real_starts):
        lim = cxd.IMG1_TEXT_RANGE[1] if va < cxd.IMG2_SPLIT else cxd.IMG2_TEXT_RANGE[1]
        nxt = real_starts[idx_s + 1] if idx_s + 1 < len(real_starts) else lim
        real_end[va] = min(nxt, lim)

    artifacts_total = (
        counts["pos_sp_jr_ra_delay_slot"]
        + counts["pos_sp_inline_epilogue"]
        + counts["pos_sp_other_branch_delay_slot"]
        + counts["non_code_data_region"]
        + counts["embedded_rtos_table"]
    )
    taxonomy = {
        "total_candidates": len(funcs),
        "true_executable_functions": counts["true_executable_functions"],
        "phase0_scanner_artifacts_total": artifacts_total,
        "artifact_breakdown": {
            "pos_sp_jr_ra_delay_slot": counts["pos_sp_jr_ra_delay_slot"],
            "pos_sp_inline_epilogue": counts["pos_sp_inline_epilogue"],
            "pos_sp_other_branch_delay_slot": counts["pos_sp_other_branch_delay_slot"],
            "non_code_data_region": counts["non_code_data_region"],
            "embedded_rtos_table": counts["embedded_rtos_table"],
        },
        "non_code_data_vas": non_code_sample,
    }
    return taxonomy, real_starts, real_end


def compute_strict_rec_dag_closed(
    real_starts: list[int],
    real_end: dict[int, int],
    words: tuple[int, ...],
    live_spec_ready: set[int],
) -> tuple[set[int], dict[int, dict[str, Any]]]:
    """Compute ultra-strict ABI-checked pure-CPU `REC_DAG_CLOSED` set.

    Requirements for every node in the closed set:
    - 100% decoded body (standard MIPS32 + CXD Allegrex pure-CPU arithmetic only).
    - Zero `jalr`, zero indirect `jr $reg` (`rs != $ra`), zero `syscall`/`break`/`sdbbp`,
      zero CP0, zero MMIO, zero UCP, zero `halt`, zero `mtic`/`mfic` (so `IC` is strictly untouched).
    - Balanced `$sp` stack frame on every `jr $ra` exit (or leaf `frame == 0` never modifies `$sp`).
    - Every modified callee-saved register (`$s0..$s7`, `$fp`) is saved & restored via `$sp`;
      if the function executes `jal`, `$ra` is saved & restored via `$sp`.
    - Every `jal` and external sibling `j` target is either in `live_spec_ready` or in the closed set.
    """
    strict_edges: dict[int, set[int]] = {}
    strict_meta: dict[int, dict[str, Any]] = {}

    for va in real_starts:
        end_va = real_end[va]
        nw = (end_va - va) // 4
        if nw <= 0:
            continue
        off = va - cxd.IMAGE_BASE
        w0 = words[off >> 2]
        frame = -cxd._s16(w0 & 0xFFFF) if (w0 & 0xFFFF8000) == 0x27BD8000 else 0
        has_jr = False
        disq = False
        jals: set[int] = set()
        tails: set[int] = set()
        saved_regs: set[int] = set()
        restored_regs: set[int] = set()
        written_s: set[int] = set()
        ra_saved = False
        ra_restored = False
        sp_restores: list[bool] = []
        custom_ops: set[str] = set()

        for i in range(nw):
            a = va + i * 4
            if cxd._is_embedded_table(a):
                disq = True
                break
            w = words[(off >> 2) + i]
            op = (w >> 26) & 0x3F
            rs = (w >> 21) & 0x1F
            rt = (w >> 16) & 0x1F
            fn = w & 0x3F
            if op == 0 and fn == 0x08:  # jr
                if rs != 31:
                    disq = True
                    break
                has_jr = True
                if frame > 0:
                    wn = words[(off >> 2) + i + 1] if i + 1 < nw else 0
                    wp = words[(off >> 2) + i - 1] if i > 0 else 0
                    ok_sp = (
                        ((wn & 0xFFFF0000) == 0x27BD0000 and cxd._s16(wn & 0xFFFF) == frame)
                        or ((wp & 0xFFFF0000) == 0x27BD0000 and cxd._s16(wp & 0xFFFF) == frame)
                    )
                    sp_restores.append(ok_sp)
            if op == 0 and fn in (0x09, 0x0C, 0x0D):  # jalr, syscall, break
                disq = True
                break
            if op == 0x10 or op in (0x1A, 0x2C) or op == 0x1C:  # CP0, UCP, SPECIAL2 (mtic/mfic/halt/sdbbp)
                disq = True
                break
            if op == 0x0F:
                hi = w & 0xFFFF
                if (0xBE00 <= hi < 0xC000) or (0xB100 <= hi < 0xB200):
                    disq = True
                    break
            c_ins = cxd.decode_cxd_insn(w, a)
            if c_ins is not None:
                custom_ops.add(c_ins.mnemonic)
            if op == 0x03:
                jals.add(((a + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2))
            elif op == 0x02:
                tgt = ((a + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                if not (va <= tgt < end_va):
                    tails.add(tgt)
            elif (w & 0xFFFF0000) == 0x27BD0000 and i > 0 and frame == 0:
                disq = True
                break
            if op == 0x2B and rs == 29:
                if rt in CALLEE_SAVED_REGS:
                    saved_regs.add(rt)
                elif rt == 31:
                    ra_saved = True
            elif op == 0x23 and rs == 29:
                if rt in CALLEE_SAVED_REGS:
                    restored_regs.add(rt)
                elif rt == 31:
                    ra_restored = True
            else:
                wr = _writes_gpr(w)
                if wr in CALLEE_SAVED_REGS:
                    written_s.add(wr)

        if disq or (not has_jr and not tails):
            continue
        if frame > 0 and (not sp_restores or not all(sp_restores)):
            continue
        if not written_s.issubset(saved_regs & restored_regs):
            continue
        if jals and has_jr and not (ra_saved and ra_restored):
            continue
        strict_edges[va] = jals | tails
        strict_meta[va] = {
            "frame": frame,
            "size": end_va - va,
            "callees": sorted(f"0x{c:08x}" for c in (jals | tails)),
            "custom_ops": sorted(custom_ops),
        }

    closed = set(strict_edges.keys())
    changed = True
    while changed:
        changed = False
        drop = [u for u in closed if any(v not in closed and v not in live_spec_ready for v in strict_edges[u])]
        if drop:
            for u in drop:
                closed.remove(u)
            changed = True
    return closed, strict_meta


def read_dag_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
    """Read and SHA-256-verify the pinned E9665 additive ledger."""
    idx_path = map_dir / DAG_INDEX_NAME
    if not idx_path.exists():
        raise SystemExit(f"missing {idx_path}")
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    rows: list[list[Any]] = []
    for part in idx.get("parts", []):
        p = map_dir / part["file"]
        if not p.exists():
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


def promote_e9665(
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

    db = sqlite3.connect(str(db_path))
    try:
        funcs = db.execute("SELECT va, size, origins FROM function ORDER BY va").fetchall()
        strs = db.execute("SELECT va, text FROM string ORDER BY va").fetchall()
    finally:
        db.close()

    # 1. Load prior ledgers (E0887 + E9656 + E9663)
    _r_idx, r_rows = vr.read_ledger(map_dir)
    deep_idx = json.loads((map_dir / "mips-deep-index.json").read_text(encoding="utf-8"))
    d_rows = [
        json.loads(ln)
        for p in deep_idx.get("parts", [])
        for ln in (map_dir / p["file"]).read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    _c_idx, c_rows = cxd.read_cxd_ledger(map_dir)

    prior_s = {int(r[0], 16) for r in r_rows if r[1] == "S"} | {int(r[0], 16) for r in c_rows if r[1] == "S"}
    prior_d = (
        {int(r[0], 16) for r in r_rows if r[1] == "D"}
        | {int(r[0], 16) for r in d_rows}
        | {int(r[0], 16) for r in c_rows if r[1] == "D"}
    )
    prior_shard_of_d: dict[int, str] = {}
    for r in r_rows:
        if r[1] == "D":
            prior_shard_of_d[int(r[0], 16)] = r[2]
    for r in d_rows:
        prior_shard_of_d[int(r[0], 16)] = r[2]
    for r in c_rows:
        if r[1] == "D":
            prior_shard_of_d[int(r[0], 16)] = r[2]
    prior_all = prior_s | prior_d

    # 2. Exhaustive 11,764 candidate taxonomy
    taxonomy, real_starts, real_end = classify_candidates(funcs, words, raw_len)
    # Compute pure-DAG strictly over the FULL true function span [va .. real_end[va])
    # (never truncated at early-return pos_sp epilogues!), forbidding jalr/CP0/UCP/MMIO/halt/sdbbp/syscall/break.
    full_funcs = [(va, real_end[va] - va, "real") for va in real_starts]
    pure_dag_static = cxd._compute_pure_dag_cxd(full_funcs, words, raw_len)
    # Additionally reject CP0 (0x10), syscall/break (0x00:0x0c/0x0d), sdbbp (0x7000003f) anywhere in [va..real_end[va])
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

    # 3. Dual-engine live Unicorn 2.1.4 + Python replay across RICH_PROFILES + REAL_VTABLE_PROFILES
    runner = cxd.UnicornCxdMipsRunner(raw)
    py_cands = []
    for va in real_starts:
        if va in prior_all:
            continue
        oks: list[tuple[int, int]] = []
        any_mmio = any_ucp = any_jalr = any_vtable_prof = False
        c_used: set[str] = set()
        for pi, prof in enumerate(ALL_PROFILES):
            res = cxd.run_cxd_mips_py(words, raw_len, va, *prof, max_steps=2000, ucp_strict=True)
            if res["status"] == "OK":
                oks.append((pi, res["v0"]))
                c_used |= set(res["custom_counts"])
                any_mmio |= res["touched_mmio"]
                any_ucp |= res["touched_ucp"]
                any_jalr |= res["used_jalr"]
                if pi >= VTABLE_START_IDX:
                    any_vtable_prof = True
                if len(oks) >= 2:
                    break
        if len(oks) >= 2:
            py_cands.append((va, real_end[va] - va, oks, any_mmio, any_ucp, any_jalr, any_vtable_prof))

    live_rows: list[list[Any]] = []
    live_new_s: set[int] = set()
    live_new_d: set[int] = set()
    unicorn_mismatches = 0
    method_counts: Counter[str] = Counter()

    for va, sz, oks, any_mmio, any_ucp, any_jalr, any_vtable_prof in py_cands:
        all_match = True
        p_idxs: list[int] = []
        v0_out: list[str] = []
        uc_custom: set[str] = set()
        all_ic_one = True
        for pi, py_v0 in oks:
            uc_ok, uc_v0, st = runner.run(va, *ALL_PROFILES[pi], max_steps=2000, ucp_strict=True)
            if not uc_ok or uc_v0 != py_v0:
                all_match = False
                break
            if st.ic != 1:
                all_ic_one = False
            p_idxs.append(pi)
            v0_out.append(hex(uc_v0))
            uc_custom |= set(st.custom_counts)
        if not all_match:
            unicorn_mismatches += 1
            continue
        is_spec = (va in pure_dag_static) and all_ic_one and (not any_mmio) and (not any_ucp) and (not any_jalr)
        if is_spec:
            st_ch = "S"
            method = "CXD_RICH_DAG"
            live_new_s.add(va)
        else:
            st_ch = "D"
            method = "CXD_VTABLE_REPLAY" if (any_jalr and any_vtable_prof) else "CXD_RICH_REPLAY"
            live_new_d.add(va)
        method_counts[method] += 1
        off = va - cxd.IMAGE_BASE
        body_sha = _sha256(raw[off : min(raw_len, off + sz)])[:16]
        live_rows.append([
            f"0x{va:08x}", st_ch, "C9R", sz, method, "L", p_idxs, v0_out, sorted(uc_custom), body_sha,
        ])

    # 4. Ultra-strict ABI-checked pure-CPU REC_DAG_CLOSED over (prior_s | live_new_s)
    closed_set, strict_meta = compute_strict_rec_dag_closed(
        real_starts, real_end, words, prior_s | live_new_s
    )
    dag_rows: list[list[Any]] = []
    for va in sorted(closed_set):
        if va in prior_s or va in live_new_s:
            continue
        if va in live_new_d:
            # Already verified live in this pass as non-DAG? Shouldn't happen since closed has 0 jalr/mmio/ucp
            continue
        prev = "D" if va in prior_d else "L"
        meta = strict_meta[va]
        sz = meta["size"]
        off = va - cxd.IMAGE_BASE
        body_sha = _sha256(raw[off : min(raw_len, off + sz)])[:16]
        method_counts[f"REC_DAG_CLOSED_{prev}_TO_S"] += 1
        dag_rows.append([
            f"0x{va:08x}", "S", prior_shard_of_d.get(va, "C9R") if prev == "D" else "C9R",
            sz, "REC_DAG_CLOSED", prev, meta["callees"][:8], [f"frame={meta['frame']}"], meta["custom_ops"], body_sha,
        ])

    all_rows = sorted(live_rows + dag_rows, key=lambda r: int(r[0], 16))

    # 5. Expanded live Unicorn straight-line string verification (<= 40 insns, zero branches/jumps/calls)
    str_set = {va for va, _ in strs}
    str_sites: dict[int, tuple[int, int, int]] = {}
    for s, e in (cxd.IMG1_TEXT_RANGE, cxd.IMG2_TEXT_RANGE):
        hi: dict[int, tuple[int, int]] = {}
        for va in range(s, e, 4):
            if cxd._is_embedded_table(va):
                hi.clear()
                continue
            w = words[(va - cxd.IMAGE_BASE) >> 2]
            if (w & 0xFFFF8000) == 0x27BD8000:
                hi.clear()
            op = (w >> 26) & 0x3F
            rs = (w >> 21) & 0x1F
            rt = (w >> 16) & 0x1F
            rd = (w >> 11) & 0x1F
            fn = w & 0x3F
            imm = w & 0xFFFF
            if op == 0x0F:
                hi[rt] = ((imm << 16) & cxd.MASK, va)
            elif op in (0x08, 0x09) and rs in hi:
                v = (hi[rs][0] + cxd._s16(imm)) & cxd.MASK
                if v in str_set and v not in str_sites:
                    str_sites[v] = (hi[rs][1], va, rt)
                if rt != rs:
                    hi.pop(rt, None)
            elif op == 0x0D and rs in hi:
                v = (hi[rs][0] | imm) & cxd.MASK
                if v in str_set and v not in str_sites:
                    str_sites[v] = (hi[rs][1], va, rt)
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
                for cr in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 24, 25):
                    hi.pop(cr, None)
            elif op == 0x1C and fn == 0x24:
                hi.pop(rt, None)
            elif op == 0x1A and rs == 7:
                hi.pop(rt, None)

    spec_strs = 0
    for sva in sorted(str_sites):
        lva, ava, reg = str_sites[sva]
        if (
            lva < ava
            and (ava - lva) <= 160
            and not any(cxd.is_branch_or_jump(words[(a - cxd.IMAGE_BASE) >> 2]) for a in range(lva, ava, 4))
        ):
            # Allow up to 48 steps for 40-insn straight-line basic block
            runner._restore_dirty()
            runner.state = cxd.CxdCpuState(ic=1, ucp_strict=True)
            runner._steps = 0
            runner._stop_reason = None
            for r in range(1, 32):
                runner.uc.reg_write(
                    runner.uc_gprs[r],
                    cxd.OBJ_BASE if r in (4, 5, 6, 7, 16, 17, 18, 19, 20, 21, 22, 23, 30) else 0,
                )
            runner.uc.reg_write(runner.mc.UC_MIPS_REG_SP, cxd.SP_INIT)
            runner.uc.reg_write(runner.mc.UC_MIPS_REG_RA, cxd.SENTINEL)
            runner.uc.reg_write(runner.mc.UC_MIPS_REG_GP, cxd.REAL_GP2 if lva >= cxd.IMG2_SPLIT else cxd.REAL_GP1)
            stop_va = (ava + 4) & cxd.MASK
            pc = lva & cxd.MASK
            while pc not in (ava, stop_va) and runner._steps < 48:
                runner._resume_pc = None
                try:
                    runner.uc.emu_start(pc, stop_va, count=48 - runner._steps)
                except Exception:
                    break
                if runner._stop_reason is not None:
                    break
                if runner._resume_pc is not None:
                    pc = runner._resume_pc
                else:
                    pc = runner.uc.reg_read(runner.mc.UC_MIPS_REG_PC)
                    break
            if (
                runner._stop_reason is None
                and pc in (ava, stop_va)
                and (runner.uc.reg_read(runner.uc_gprs[reg]) & cxd.MASK) == sva
            ):
                spec_strs += 1

    # 6. Compute exact shard deltas (never modifying items.containers/anchors/questions!)
    shards_dir = map_dir / "shards"
    shards_data = {
        json.loads(p.read_text(encoding="utf-8"))["shard"]: (p, json.loads(p.read_text(encoding="utf-8")))
        for p in sorted(shards_dir.glob("*.json"))
    }
    avail_loc = {sh: sd["coverage"]["functions"]["located"] for sh, (_, sd) in shards_data.items()}
    avail_dec = {sh: sd["coverage"]["functions"]["decompiled"] for sh, (_, sd) in shards_data.items()}
    fn_delta_by_shard: dict[str, dict[str, int]] = {}

    for row in all_rows:
        st_ch = row[1]
        pref = row[2]
        prev = row[5]
        if prev == "D":
            chosen = pref if avail_dec.get(pref, 0) > 0 else next(
                (s for s in ("C9R", *sorted(avail_dec)) if avail_dec.get(s, 0) > 0), None
            )
            if chosen is None:
                raise SystemExit(f"No DECOMPILED capacity for D->S upgrade {row[0]}")
            row[2] = chosen
            avail_dec[chosen] -= 1
            d = fn_delta_by_shard.setdefault(chosen, {"located": 0, "unmapped": 0, "decompiled": 0, "spec_ready": 0})
            d["decompiled"] -= 1
            d["spec_ready"] += 1
        else:
            chosen = pref if avail_loc.get(pref, 0) > 0 else next(
                (s for s in ("C9R", *sorted(avail_loc)) if avail_loc.get(s, 0) > 0), None
            )
            if chosen is None:
                raise SystemExit(f"No LOCATED capacity for {row[0]}")
            row[2] = chosen
            avail_loc[chosen] -= 1
            d = fn_delta_by_shard.setdefault(chosen, {"located": 0, "unmapped": 0, "decompiled": 0, "spec_ready": 0})
            d["located"] -= 1
            if st_ch == "S":
                d["spec_ready"] += 1
            else:
                d["decompiled"] += 1

    parts_meta = []
    if write_shards:
        for old_p in map_dir.glob(f"{DAG_PART_PREFIX}*.jsonl"):
            old_p.unlink()
        part_idx = 1
        buf_lines: list[bytes] = []
        buf_bytes = 0

        def flush_part() -> None:
            nonlocal part_idx, buf_lines, buf_bytes
            if not buf_lines:
                return
            fname = f"{DAG_PART_PREFIX}{part_idx:02d}.jsonl"
            blob = b"".join(buf_lines)
            (map_dir / fname).write_bytes(blob)
            parts_meta.append({
                "file": fname,
                "rows": len(buf_lines),
                "bytes": len(blob),
                "sha256": _sha256(blob),
            })
            part_idx += 1
            buf_lines = []
            buf_bytes = 0

        for row in all_rows:
            ln = (json.dumps(row, separators=(",", ":")) + "\n").encode("utf-8")
            if buf_bytes + len(ln) > MAX_PART_BYTES and buf_lines:
                flush_part()
            buf_lines.append(ln)
            buf_bytes += len(ln)
        flush_part()

        # Apply function deltas and string promotions cleanly (LF line endings)
        cur_str_resolved = sum(
            sd["coverage"]["strings"]["spec_ready"] + sd["coverage"]["strings"]["decompiled"]
            for _, sd in shards_data.values()
        )
        target_resolved = max(cur_str_resolved, len(str_sites))
        rem_spec = spec_strs
        rem_dec = max(0, target_resolved - spec_strs)

        for sh in sorted(shards_data):
            p, sd = shards_data[sh]
            if sh in fn_delta_by_shard:
                fc = sd["coverage"]["functions"]
                for k, dv in fn_delta_by_shard[sh].items():
                    fc[k] += dv
            sc = sd["coverage"]["strings"]
            tot = sc["total"]
            unm_keep = sc["unmapped"]
            avail = tot - unm_keep
            take_s = min(avail, rem_spec)
            rem_spec -= take_s
            take_d = min(avail - take_s, rem_dec)
            rem_dec -= take_d
            sc["spec_ready"] = take_s
            sc["decompiled"] = take_d
            sc["located"] = avail - take_s - take_d
            sc["unmapped"] = unm_keep
            p.write_text(json.dumps(sd, indent=2) + "\n", encoding="utf-8", newline="\n")

        dag_idx = {
            "schema": "vcdcodec-mips-cxd-dag-v1",
            "evidence": EVIDENCE_ID,
            "image_sha256": vcd_sha,
            "rows": len(all_rows),
            "unicorn_mismatches_excluded": unicorn_mismatches,
            "method_counts": dict(method_counts),
            "taxonomy": taxonomy,
            "strings": {
                "total": len(strs),
                "static_materialized": len(str_sites),
                "unicorn_spec_ready": spec_strs,
            },
            "delta_by_shard": fn_delta_by_shard,
            "parts": parts_meta,
        }
        (map_dir / DAG_INDEX_NAME).write_text(json.dumps(dag_idx, indent=2) + "\n", encoding="utf-8", newline="\n")

    summary = {
        "evidence": EVIDENCE_ID,
        "image_sha256": vcd_sha,
        "taxonomy": taxonomy,
        "functions": {
            "total_ledger_rows": len(all_rows),
            "live_unicorn_verified": len(live_rows),
            "live_spec_ready": len(live_new_s),
            "live_decompiled": len(live_new_d),
            "rec_dag_closed_total": len(dag_rows),
            "rec_dag_l_to_s": sum(1 for r in dag_rows if r[5] == "L"),
            "rec_dag_d_to_s": sum(1 for r in dag_rows if r[5] == "D"),
            "unicorn_mismatches_excluded": unicorn_mismatches,
            "method_counts": dict(method_counts),
            "delta_by_shard": fn_delta_by_shard,
        },
        "strings": {
            "total": len(strs),
            "static_materialized": len(str_sites),
            "unicorn_spec_ready": spec_strs,
        },
    }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E9665 vcdcodec taxonomy, vtable/rich replay, and REC_DAG_CLOSED promotion")
    ap.add_argument("--vcd", type=Path, required=True)
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--map-dir", type=Path, default=ROOT / "docs" / "vcdcodec-map")
    ap.add_argument("--receipt", type=Path, default=ROOT / "artifacts" / "tests" / "tier1-vcdcodec-e9665" / "receipt.json")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    res = promote_e9665(args.vcd, args.db, args.map_dir, args.receipt, write_shards=not args.dry_run)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
