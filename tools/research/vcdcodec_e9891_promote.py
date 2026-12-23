#!/usr/bin/env python3
"""E9891 (Wave 3): Concolic V3 concrete-RAM/arg/vtable + UCP FIFO-ready live Unicorn replay, strict fall-through REC_DAG_V2, and expanded live Unicorn strings.

Builds strictly additively on E0887 (`mips-replay-*`), E9656 (`mips-deep-*`),
E9663 (`mips-cxd-isa-*`), E9665 (`mips-cxd-dag-*`), and E9668 (`mips-cxd-e9668-*`):

1. **Concolic V3 concrete-input + real `.rodata` vtable + `[O]` UCP FIFO-ready replay (zero fabricated stubs):**
   - Tracks RAM loads (KSEG0 & KSEG1) and argument registers `$a0..$a3` feeding NULL derefs
     (`RD_FAIL`/`WR_FAIL`), `DIV0`, virtual dispatch (`jalr` -> real unmodified `.rodata`
     vtable pointers from `vcd_firmware.bin`, including `SBSS_POOL` singletons), and
     `assert()` guards (`0x80006cec` / `0x804e11ec`), extracting exact expected branch
     constants directly from the failing `beq`/`bne`/`sltiu` instruction.
   - Models the `[O]`-observed Sony CXD UCP FIFO write/status-read split (`ucp_fifo_ready_regs=READY_BIT0_UCP_REGS`,
     `ucp_strict=True`: writing a command word to a ready-poll FIFO port does not clear the
     hardware ready status bit read back by subsequent `ucp_rd` polls) plus `[O]` MMIO
     `0xbf072010` bit 1 ready status (`0x8010b200..0x8010b228`).
   - Cross-verifies EVERY promoted live function across ``>= 2`` distinct concrete profiles
     in BOTH `run_cxd_mips_py` AND live Unicorn 2.1.4 `UnicornCxdMipsRunner` (`ucp_strict=True`,
     `0` mismatches allowed; every UCP/MMIO/vtable/RTOS row strictly capped at `DECOMPILED`).
   - Pins exact concrete `(args, patches)` in `mips-cxd-e9891-01.jsonl` so every row is
     100% independently replayable in live Unicorn 2.1.4.
2. **Ultra-strict ABI-balanced `REC_DAG_V2` (`D -> S` and `L -> S`):**
   - Extends `compute_strict_rec_dag_closed` with two 100%-sound pure-CPU cases:
     (a) GCC hoisted-prologue entries (`addiu $sp, $sp, -frame` at index `0..5`);
     (b) Pure-CPU fall-through entries (`frame == 0`, zero `$sp`/callee-saved writes,
         zero `jal`/`jalr`/CP0/UCP/MMIO/`mtic`/`mfic`/`halt`/`sdbbp`/`syscall`/`break`)
         falling directly into `real_end[va]` which is `SPEC_READY` or closed.
3. **Expanded live Unicorn 2.1.4 string verification (`strings-e9891-*`):**
   - Verifies additional fallthrough-branch `lui`+`addiu` strings live in Unicorn 2.1.4
     and records the exact `[O]` forensic census of unreferenced compiled-out C++ header
     template duplicate literals and `.text` byte coincidences.
4. Updates ONLY `coverage.functions` and `coverage.strings` in
   `docs/vcdcodec-map/shards/C9R_residue.json` (zero edits to `items.containers`,
   `items.anchors`, `items.questions`, or `#libmpr`).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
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
from tools.research import vcdcodec_cxd_dag_promote as dag  # noqa: E402
from tools.research import vcdcodec_dashboard as dashboard  # noqa: E402
from tools.research import vcdcodec_e9668_promote as e9668  # noqa: E402
from tools.research import vcdcodec_mips_replay as vr  # noqa: E402

EVIDENCE_ID = "E9891"
FN_INDEX_NAME = "mips-cxd-e9891-index.json"
FN_PART_PREFIX = "mips-cxd-e9891-"
STR_INDEX_NAME = "strings-e9891-index.json"
STR_PART_PREFIX = "strings-e9891-"
MAX_PART_BYTES = 1_400_000

ASSERT_VAS: frozenset[int] = frozenset({
    0x80006CEC,
    0x80006D38,
    0x804E11EC,
    0x80119868,
    0x80529CD4,
})

# [O]-observed MMIO hardware ready bit: 0x8010b200..0x8010b228 polls
# `lw $v0, 0x2010(0xbf070000); andi $v0, $v0, 2; bnez $v0, ready`.
VERIFIED_MMIO_READY_WRITES: tuple[tuple[int, bytes], ...] = (
    (0xBF072010, struct.pack("<I", 2)),
)

CONCOLIC_SEEDS: tuple[tuple[int, int, int, int], ...] = (
    (cxd.OBJ_BASE, 0, 0, 0),
    (cxd.OBJ_BASE, 1, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 0, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, 1, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, 0),
    (cxd.OBJ_BASE, cxd.OBJ_BASE + 0x4000, cxd.OBJ_BASE + 0x8000, cxd.OBJ_BASE + 0xC000),
    (cxd.OBJ_BASE, 0, cxd.OBJ_BASE + 0x4000, 0),
    (0, cxd.OBJ_BASE, 0, 0),
    (1, cxd.OBJ_BASE, 0, 0),
    (0, 0, 0, 0),
    (1, 0, 0, 0),
    (cxd.OBJ_BASE, 0x40, 0x40, 0),
)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_wave3_mem_writes(
    words: tuple[int, ...], raw_len: int
) -> tuple[tuple[tuple[int, bytes], ...], dict[str, Any]]:
    rtos_writes, rtos_meta = e9668.build_rtos_mem_writes(words, raw_len)
    return rtos_writes + VERIFIED_MMIO_READY_WRITES, rtos_meta


def discover_rodata_vtables(
    words: tuple[int, ...],
    real_set: set[int],
    good_fn: set[int],
) -> tuple[list[tuple[int, int]], dict[int, list[int]]]:
    """Discover all real unmodified `.rodata` C++ vtables (`>= 3` consecutive real functions)."""
    max_va = cxd.IMAGE_BASE + len(words) * 4
    vtables: list[tuple[int, int]] = []
    for seg_s, seg_e in ((0x8016FE00, 0x802F0000), (0x8052BC34, max_va)):
        va = seg_s
        while va < seg_e:
            if words[(va - cxd.IMAGE_BASE) >> 2] in real_set:
                run_s = va
                cnt = 0
                while va < seg_e and words[(va - cxd.IMAGE_BASE) >> 2] in real_set:
                    cnt += 1
                    va += 4
                if cnt >= 3:
                    vtables.append((run_s, cnt))
            else:
                va += 4
    vt_by_slot: dict[int, list[int]] = defaultdict(list)
    for vt_va, cnt in sorted(vtables, key=lambda x: -x[1]):
        for idx in range(cnt):
            fn = words[((vt_va + idx * 4) - cxd.IMAGE_BASE) >> 2]
            if fn in good_fn and len(vt_by_slot[idx * 4]) < 6:
                vt_by_slot[idx * 4].append(vt_va)
    return vtables, vt_by_slot


def _unwrap_mem(src: Any) -> tuple[Any, ...] | None:
    if not isinstance(src, tuple):
        return None
    if src[0] == "MEM":
        return src
    if src[0] == "CMP":
        return _unwrap_mem(src[1]) or _unwrap_mem(src[2])
    if src[0] == "CMP_IMM":
        return _unwrap_mem(src[1])
    return None


def _unwrap_arg(src: Any) -> int | None:
    if not isinstance(src, tuple):
        return None
    if src[0] == "ARG":
        return int(src[1])
    if src[0] == "CMP":
        return _unwrap_arg(src[1]) or _unwrap_arg(src[2])
    if src[0] == "CMP_IMM":
        return _unwrap_arg(src[1])
    return None


def _run_concolic_trace_v3(
    words: tuple[int, ...],
    raw_len: int,
    va: int,
    a0: int,
    a1: int,
    a2: int,
    a3: int,
    base_writes: tuple[tuple[int, bytes], ...],
    extra_patches: tuple[tuple[int, int], ...],
    ucp_regs: dict[int, int],
    max_steps: int = 3000,
) -> tuple[str, int, Any]:
    """Pure-Python CXD-MIPS32LE concolic tracer with UCP FIFO-ready & arg/RAM taint tracking."""
    regs = [0] * 32
    reg_src: list[Any] = [None] * 32
    regs[29] = cxd.SP_INIT
    regs[31] = cxd.SENTINEL
    regs[28] = cxd.REAL_GP2 if va >= cxd.IMG2_SPLIT else cxd.REAL_GP1
    regs[4], regs[5], regs[6], regs[7] = a0 & cxd.MASK, a1 & cxd.MASK, a2 & cxd.MASK, a3 & cxd.MASK
    for r in (4, 5, 6, 7):
        reg_src[r] = ("ARG", r)
    for idx, r in enumerate((16, 17, 18, 19, 20, 21, 22, 23, 30)):
        regs[r] = 0x11110000 + idx
    hi_lo = [0, 0]
    state = cxd.CxdCpuState(
        ic=1,
        ucp_regs=dict(ucp_regs),
        ucp_strict=True,
        ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS,
    )
    mem: dict[int, int] = {}

    def rd_word(addr: int) -> int | None:
        if addr & 3:
            return None
        if 0x80000000 <= addr < 0x84000000 or 0xA0000000 <= addr < 0xA4000000:
            pa = addr & 0x1FFFFFFF
            if pa in mem:
                return mem[pa]
            if pa + 4 <= raw_len:
                return words[pa >> 2]
            return 0
        if 0xBE000000 <= addr < 0xC0000000 or 0xB1000000 <= addr < 0xB2000000:
            return mem.get(addr, 0)
        return None

    def wr_word(addr: int, val: int) -> bool:
        if addr & 3:
            return False
        if 0x80000000 <= addr < 0x84000000 or 0xA0000000 <= addr < 0xA4000000:
            mem[addr & 0x1FFFFFFF] = val & cxd.MASK
            return True
        if 0xBE000000 <= addr < 0xC0000000 or 0xB1000000 <= addr < 0xB2000000:
            mem[addr] = val & cxd.MASK
            return True
        return False

    def rd_byte(a: int) -> int | None:
        w = rd_word(a & ~3)
        return None if w is None else ((w >> ((a & 3) * 8)) & 0xFF)

    def rd_half(a: int) -> int | None:
        if a & 1:
            return None
        w = rd_word(a & ~3)
        return None if w is None else ((w >> ((a & 2) * 8)) & 0xFFFF)

    def wr_byte(a: int, v: int) -> bool:
        w = rd_word(a & ~3)
        if w is None:
            return False
        sh = (a & 3) * 8
        return wr_word(a & ~3, (w & ~(0xFF << sh)) | ((v & 0xFF) << sh))

    def wr_half(a: int, v: int) -> bool:
        if a & 1:
            return False
        w = rd_word(a & ~3)
        if w is None:
            return False
        sh = (a & 2) * 8
        return wr_word(a & ~3, (w & ~(0xFFFF << sh)) | ((v & 0xFFFF) << sh))

    for addr, data in base_writes:
        for i, b in enumerate(data):
            wr_byte((addr + i) & cxd.MASK, b)
    for addr, val in extra_patches:
        wr_word(addr, val)

    last_branch: Any = None
    pc = va & cxd.MASK
    next_pc: int | None = None
    for _step in range(max_steps):
        if pc == cxd.SENTINEL:
            sp_ok = regs[29] == cxd.SP_INIT
            s_ok = all(
                regs[r] == 0x11110000 + idx
                for idx, r in enumerate((16, 17, 18, 19, 20, 21, 22, 23, 30))
            )
            return ("OK" if (sp_ok and s_ok) else "ABI_FAIL", regs[2], None)
        if pc in ASSERT_VAS:
            return ("ASSERT", 0, last_branch)
        pa = pc & 0x1FFFFFFF
        if not (0x80000000 <= pc < 0x80600000) or (pc & 3) or pa + 4 > raw_len:
            return ("FETCH_FAIL", pc, None)
        w = words[pa >> 2]
        cur_next = next_pc
        next_pc = None

        cxd_i = cxd.decode_cxd_insn(w, pc)
        if cxd_i is not None:
            ok = cxd.execute_cxd_on_regs(
                cxd_i,
                lambda r: regs[r],
                lambda r, v: regs.__setitem__(r, v & cxd.MASK) if r else None,
                lambda: hi_lo[0],
                lambda v: hi_lo.__setitem__(0, v & cxd.MASK),
                lambda: hi_lo[1],
                lambda v: hi_lo.__setitem__(1, v & cxd.MASK),
                state,
            )
            if not ok:
                return ("HALT" if state.halted else "UCP_BLOCKED", 0, None)
            regs[0] = 0
            pc = cur_next if cur_next is not None else ((pc + 4) & cxd.MASK)
            continue

        op = (w >> 26) & 0x3F
        rs = (w >> 21) & 0x1F
        rt = (w >> 16) & 0x1F
        rd = (w >> 11) & 0x1F
        sa = (w >> 6) & 0x1F
        fn = w & 0x3F
        imm = w & 0xFFFF
        simm = cxd._s16(imm)

        if op == 0:
            if fn == 0x00:
                regs[rd] = (regs[rt] << sa) & cxd.MASK
                reg_src[rd] = reg_src[rt]
            elif fn == 0x02:
                regs[rd] = (
                    (((regs[rt] >> sa) | (regs[rt] << (32 - sa))) & cxd.MASK)
                    if rs == 1
                    else ((regs[rt] >> sa) & cxd.MASK)
                )
                reg_src[rd] = reg_src[rt]
            elif fn == 0x03:
                regs[rd] = (cxd._s32(regs[rt]) >> sa) & cxd.MASK
                reg_src[rd] = reg_src[rt]
            elif fn == 0x04:
                regs[rd] = (regs[rt] << (regs[rs] & 31)) & cxd.MASK
                reg_src[rd] = None
            elif fn == 0x06:
                sh = regs[rs] & 31
                regs[rd] = (
                    (((regs[rt] >> sh) | (regs[rt] << ((32 - sh) & 31))) & cxd.MASK)
                    if sa == 1
                    else ((regs[rt] >> sh) & cxd.MASK)
                )
                reg_src[rd] = None
            elif fn == 0x07:
                regs[rd] = (cxd._s32(regs[rt]) >> (regs[rs] & 31)) & cxd.MASK
                reg_src[rd] = None
            elif fn == 0x08:
                next_pc = regs[rs]
            elif fn == 0x09:
                if not (0x80000000 <= regs[rs] < 0x80600000):
                    return ("JALR_BAD", regs[rs], reg_src[rs])
                next_pc = regs[rs]
                regs[rd] = (pc + 8) & cxd.MASK
                reg_src[rd] = None
            elif fn == 0x0A:
                if regs[rt] == 0:
                    regs[rd] = regs[rs]
                    reg_src[rd] = reg_src[rs]
            elif fn == 0x0B:
                if regs[rt] != 0:
                    regs[rd] = regs[rs]
                    reg_src[rd] = reg_src[rs]
            elif fn == 0x0F:
                pass
            elif fn == 0x10:
                regs[rd] = hi_lo[0]
                reg_src[rd] = None
            elif fn == 0x11:
                hi_lo[0] = regs[rs]
            elif fn == 0x12:
                regs[rd] = hi_lo[1]
                reg_src[rd] = None
            elif fn == 0x13:
                hi_lo[1] = regs[rs]
            elif fn == 0x18:
                p = cxd._s32(regs[rs]) * cxd._s32(regs[rt])
                hi_lo[1] = p & cxd.MASK
                hi_lo[0] = (p >> 32) & cxd.MASK
            elif fn == 0x19:
                p = regs[rs] * regs[rt]
                hi_lo[1] = p & cxd.MASK
                hi_lo[0] = (p >> 32) & cxd.MASK
            elif fn == 0x1A:
                d = cxd._s32(regs[rt])
                if d == 0:
                    return ("DIV0", 0, reg_src[rt])
                hi_lo[1] = int(cxd._s32(regs[rs]) / d) & cxd.MASK
                hi_lo[0] = (cxd._s32(regs[rs]) - int(cxd._s32(regs[rs]) / d) * d) & cxd.MASK
            elif fn == 0x1B:
                if regs[rt] == 0:
                    return ("DIV0", 0, reg_src[rt])
                hi_lo[1] = (regs[rs] // regs[rt]) & cxd.MASK
                hi_lo[0] = (regs[rs] % regs[rt]) & cxd.MASK
            elif fn in (0x20, 0x21):
                regs[rd] = (regs[rs] + regs[rt]) & cxd.MASK
                reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn in (0x22, 0x23):
                regs[rd] = (regs[rs] - regs[rt]) & cxd.MASK
                reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0x24:
                regs[rd] = regs[rs] & regs[rt]
                reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0x25:
                regs[rd] = regs[rs] | regs[rt]
                reg_src[rd] = reg_src[rs] if rt == 0 else (reg_src[rt] if rs == 0 else None)
            elif fn == 0x26:
                regs[rd] = regs[rs] ^ regs[rt]
                reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0x27:
                regs[rd] = (~(regs[rs] | regs[rt])) & cxd.MASK
                reg_src[rd] = None
            elif fn == 0x2A:
                regs[rd] = 1 if cxd._s32(regs[rs]) < cxd._s32(regs[rt]) else 0
                reg_src[rd] = ("CMP", reg_src[rs], reg_src[rt], regs[rs], regs[rt])
            elif fn == 0x2B:
                regs[rd] = 1 if regs[rs] < regs[rt] else 0
                reg_src[rd] = ("CMP", reg_src[rs], reg_src[rt], regs[rs], regs[rt])
            else:
                return ("UNK", w, None)
        elif op == 1:
            if rt in (0x00, 0x02, 0x10):
                cond = cxd._s32(regs[rs]) < 0
                if reg_src[rs]:
                    last_branch = (reg_src[rs], None, op, regs[rs], 0)
                if cond:
                    next_pc = (pc + 4 + (simm << 2)) & cxd.MASK
                elif rt == 0x02:
                    pc = (pc + 8) & cxd.MASK
                    regs[0] = 0
                    continue
                if rt == 0x10:
                    regs[31] = (pc + 8) & cxd.MASK
            elif rt in (0x01, 0x03, 0x11):
                cond = cxd._s32(regs[rs]) >= 0
                if reg_src[rs]:
                    last_branch = (reg_src[rs], None, op, regs[rs], 0)
                if cond:
                    next_pc = (pc + 4 + (simm << 2)) & cxd.MASK
                elif rt == 0x03:
                    pc = (pc + 8) & cxd.MASK
                    regs[0] = 0
                    continue
                if rt == 0x11:
                    regs[31] = (pc + 8) & cxd.MASK
            else:
                return ("UNK", w, None)
        elif op == 2:
            next_pc = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
        elif op == 3:
            next_pc = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
            regs[31] = (pc + 8) & cxd.MASK
        elif op in (4, 5, 6, 7, 20, 21, 22, 23):
            if reg_src[rs] or (op in (4, 5, 20, 21) and reg_src[rt]):
                last_branch = (
                    reg_src[rs],
                    reg_src[rt] if op in (4, 5, 20, 21) else None,
                    op,
                    regs[rs],
                    regs[rt],
                )
            if op in (4, 20):
                cond = regs[rs] == regs[rt]
            elif op in (5, 21):
                cond = regs[rs] != regs[rt]
            elif op in (6, 22):
                cond = cxd._s32(regs[rs]) <= 0
            else:
                cond = cxd._s32(regs[rs]) > 0
            if cond:
                next_pc = (pc + 4 + (simm << 2)) & cxd.MASK
            elif op >= 20:
                pc = (pc + 8) & cxd.MASK
                regs[0] = 0
                continue
        elif op in (8, 9):
            regs[rt] = (regs[rs] + simm) & cxd.MASK
            reg_src[rt] = reg_src[rs]
        elif op == 10:
            regs[rt] = 1 if cxd._s32(regs[rs]) < simm else 0
            reg_src[rt] = ("CMP_IMM", reg_src[rs], simm, regs[rs])
        elif op == 11:
            regs[rt] = 1 if regs[rs] < (simm & cxd.MASK) else 0
            reg_src[rt] = ("CMP_IMM", reg_src[rs], simm & cxd.MASK, regs[rs])
        elif op == 12:
            regs[rt] = regs[rs] & imm
            reg_src[rt] = reg_src[rs]
        elif op == 13:
            regs[rt] = regs[rs] | imm
            reg_src[rt] = reg_src[rs]
        elif op == 14:
            regs[rt] = regs[rs] ^ imm
            reg_src[rt] = reg_src[rs]
        elif op == 15:
            regs[rt] = (imm << 16) & cxd.MASK
            reg_src[rt] = None
        elif op == 16:
            if rs == 0:
                regs[rt] = 0x10400001 if rd == 12 else 0
                reg_src[rt] = None
            elif rs == 4:
                pass
            elif rs == 11 and rd == 12:
                regs[rt] = 0x10400001
                reg_src[rt] = None
            else:
                return ("UNK", w, None)
        elif op == 28:
            if fn == 0x02:
                regs[rd] = (cxd._s32(regs[rs]) * cxd._s32(regs[rt])) & cxd.MASK
                reg_src[rd] = None
            elif fn == 0x20:
                v = regs[rs]
                c = 0
                for b in range(31, -1, -1):
                    if (v >> b) & 1:
                        break
                    c += 1
                regs[rd] = c
                reg_src[rd] = None
            elif fn == 0x21:
                v = regs[rs]
                c = 0
                for b in range(31, -1, -1):
                    if not ((v >> b) & 1):
                        break
                    c += 1
                regs[rd] = c
                reg_src[rd] = None
            else:
                return ("UNK", w, None)
        elif op == 31:
            if fn == 0x00:
                regs[rt] = (regs[rs] >> sa) & ((1 << (rd + 1)) - 1)
                reg_src[rt] = reg_src[rs]
            elif fn == 0x04:
                m = ((1 << (rd - sa + 1)) - 1) << sa
                regs[rt] = (regs[rt] & ~m) | ((regs[rs] << sa) & m)
                reg_src[rt] = None
            elif fn == 0x20 and sa == 0x10:
                regs[rd] = cxd._s8(regs[rt] & 0xFF) & cxd.MASK
                reg_src[rd] = reg_src[rt]
            elif fn == 0x20 and sa == 0x18:
                regs[rd] = cxd._s16(regs[rt] & 0xFFFF) & cxd.MASK
                reg_src[rd] = reg_src[rt]
            elif fn == 0x20 and sa == 0x02:
                v = regs[rt]
                regs[rd] = (
                    ((v & 0xFF) << 8)
                    | ((v >> 8) & 0xFF)
                    | (((v >> 16) & 0xFF) << 24)
                    | (((v >> 24) & 0xFF) << 16)
                )
                reg_src[rd] = reg_src[rt]
            else:
                return ("UNK", w, None)
        elif op in (32, 33, 35, 36, 37):
            addr = (regs[rs] + simm) & cxd.MASK
            v = rd_byte(addr) if op in (32, 36) else (rd_half(addr) if op in (33, 37) else rd_word(addr))
            if v is None:
                return ("RD_FAIL", addr, reg_src[rs])
            if op == 32:
                v = cxd._s8(v) & cxd.MASK
            elif op == 33:
                v = cxd._s16(v) & cxd.MASK
            regs[rt] = v
            k0 = (addr & 0x1FFFFFFF) | 0x80000000
            if 0x802F0000 <= k0 < 0x84000000:
                reg_src[rt] = ("MEM", k0 & ~3, k0 & 3, v, op)
            else:
                reg_src[rt] = None
        elif op in (40, 41, 43):
            addr = (regs[rs] + simm) & cxd.MASK
            ok_w = (
                wr_byte(addr, regs[rt])
                if op == 40
                else (wr_half(addr, regs[rt]) if op == 41 else wr_word(addr, regs[rt]))
            )
            if not ok_w:
                return ("WR_FAIL", addr, reg_src[rs])
        elif op in (47, 51):
            pass
        else:
            return ("UNK", w, None)

        regs[0] = 0
        pc = cur_next if cur_next is not None else ((pc + 4) & cxd.MASK)
    return ("TIMEOUT", pc, None)


def solve_concolic_v3(
    words: tuple[int, ...],
    raw_len: int,
    va: int,
    base_writes: tuple[tuple[int, bytes], ...],
    init_buf_to_parent: dict[int, int],
    ucp_ready: dict[int, int],
    vt_by_slot: dict[int, list[int]],
) -> list[tuple[tuple[int, int, int, int], tuple[tuple[int, int], ...]]]:
    """Find up to 2 distinct concrete `((a0..a3), extra_patches)` pairs returning cleanly."""
    solved: list[tuple[tuple[int, int, int, int], tuple[tuple[int, int], ...]]] = []
    seen_sig: set[Any] = set()
    for seed in CONCOLIC_SEEDS:
        args = list(seed)
        patches: dict[int, int] = {}
        buf_to_parent = dict(init_buf_to_parent)
        vt_tried: Counter[int] = Counter()
        val_tried: dict[int, list[int]] = defaultdict(list)
        arg_tried: dict[int, list[int]] = defaultdict(list)
        pool_idx = 0
        for _it in range(20):
            ew = tuple(sorted(patches.items()))
            st, _val, hint = _run_concolic_trace_v3(
                words, raw_len, va, args[0], args[1], args[2], args[3],
                base_writes, ew, ucp_ready, max_steps=3000,
            )
            if st == "OK":
                sig = (tuple(args), ew)
                if sig not in seen_sig:
                    seen_sig.add(sig)
                    solved.append(sig)
                break
            if st in ("RD_FAIL", "WR_FAIL") and hint is not None:
                ms = _unwrap_mem(hint)
                ag = _unwrap_arg(hint)
                if ms is not None:
                    maddr = int(ms[1])
                    if maddr not in patches and 0x802F0000 <= maddr < 0x84000000:
                        buf = 0x82D00000 + pool_idx * 0x4000
                        patches[maddr] = buf
                        buf_to_parent[buf] = maddr
                        pool_idx += 1
                        continue
                elif ag is not None:
                    idx_a = ag - 4
                    if args[idx_a] < 0x80000000:
                        args[idx_a] = cxd.OBJ_BASE + idx_a * 0x4000
                        continue
            if st == "JALR_BAD" and hint is not None:
                ms = _unwrap_mem(hint)
                if ms is not None:
                    maddr = int(ms[1])
                    buf_base = maddr & ~0x3FFF
                    slot_off = maddr - buf_base
                    parent = buf_to_parent.get(buf_base)
                    if parent is not None and slot_off in vt_by_slot:
                        vts = vt_by_slot[slot_off]
                        ti = vt_tried[parent]
                        if ti < len(vts):
                            patches[parent] = vts[ti]
                            vt_tried[parent] = ti + 1
                            continue
            if st == "DIV0" and hint is not None:
                ms = _unwrap_mem(hint)
                ag = _unwrap_arg(hint)
                if ms is not None and int(ms[1]) not in patches:
                    patches[int(ms[1])] = 1
                    continue
                if ag is not None and args[ag - 4] == 0:
                    args[ag - 4] = 1
                    continue
            if st == "ASSERT" and hint is not None:
                src_rs, src_rt, bop, v_rs, v_rt = hint
                ms = _unwrap_mem(src_rs) or _unwrap_mem(src_rt)
                ag = _unwrap_arg(src_rs) or _unwrap_arg(src_rt)
                cands: list[int] = []
                if isinstance(src_rs, tuple) and src_rs[0] == "CMP_IMM":
                    imm_c = int(src_rs[2])
                    cands.extend([0, 1, max(0, imm_c - 1), imm_c, imm_c + 1])
                elif bop in (4, 5, 20, 21):
                    other = v_rt if (_unwrap_mem(src_rs) or _unwrap_arg(src_rs)) else v_rs
                    if other not in (0, 1):
                        cands.append(int(other))
                    cands.extend([1, 0, 2, 0x40, 0x82D80000])
                else:
                    cands.extend([1, 0, 2, 0x40, 0x82D80000])

                advanced = False
                if ms is not None:
                    _, maddr, boff, _old_v, lop = ms
                    maddr = int(maddr)
                    boff = int(boff)
                    if 0x802F0000 <= maddr < 0x84000000:
                        cur_w = patches.get(maddr, 0)
                        sh = boff * 8
                        for cv in cands:
                            if lop in (32, 36):
                                nw = (cur_w & ~(0xFF << sh)) | ((cv & 0xFF) << sh)
                            elif lop in (33, 37):
                                nw = (cur_w & ~(0xFFFF << sh)) | ((cv & 0xFFFF) << sh)
                            else:
                                nw = cv & cxd.MASK
                            if nw != cur_w and nw not in val_tried[maddr]:
                                val_tried[maddr].append(nw)
                                patches[maddr] = nw
                                advanced = True
                                break
                elif ag is not None:
                    idx_a = ag - 4
                    for cv in cands:
                        if cv != args[idx_a] and cv not in arg_tried[idx_a]:
                            arg_tried[idx_a].append(cv)
                            args[idx_a] = cv
                            advanced = True
                            break
                if advanced:
                    continue
            break
        if len(solved) >= 2:
            break
    return solved


def compute_strict_rec_dag_v2(
    real_starts: list[int],
    real_end: dict[int, int],
    words: tuple[int, ...],
    live_spec_ready: set[int],
) -> tuple[set[int], dict[int, dict[str, Any]]]:
    """Ultra-strict ABI-balanced pure-CPU `REC_DAG_V2` with hoisted-prologue & fall-through support."""
    real_set = set(real_starts)
    strict_edges: dict[int, set[int]] = {}
    strict_meta: dict[int, dict[str, Any]] = {}

    for va in real_starts:
        end_va = real_end[va]
        nw = (end_va - va) // 4
        if nw <= 0:
            continue
        off = va - cxd.IMAGE_BASE

        frame = 0
        sp_pro_idx = -1
        for k in range(min(nw, 6)):
            wk = words[(off >> 2) + k]
            if (wk & 0xFFFF8000) == 0x27BD8000:
                frame = -cxd._s16(wk & 0xFFFF)
                sp_pro_idx = k
                break
            opk = (wk >> 26) & 0x3F
            if opk in (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17) or wk == 0x03E00008:
                break

        has_jr = False
        has_tail_j = False
        bad = False
        jals: set[int] = set()
        tails: set[int] = set()
        sp_restores: list[int] = []
        saved_s: set[int] = set()
        restored_s: set[int] = set()
        mod_s: set[int] = set()
        saved_ra = False
        restored_ra = False
        custom_ops: set[str] = set()

        for i in range(nw):
            cur = va + i * 4
            w = words[(off >> 2) + i]
            cxd_i = cxd.decode_cxd_insn(w, cur)
            if cxd_i is not None:
                if cxd_i.mnemonic in ("max", "min", "madd", "msub", "wsbw"):
                    custom_ops.add(cxd_i.mnemonic)
                    if cxd_i.rd in dag.CALLEE_SAVED_REGS:
                        mod_s.add(cxd_i.rd)
                    continue
                bad = True
                break
            op = (w >> 26) & 0x3F
            rs = (w >> 21) & 0x1F
            rt = (w >> 16) & 0x1F
            fn = w & 0x3F
            imm = w & 0xFFFF
            if op in (0x10, 0x1A, 0x2C) or w in (0x70000000, 0x7000003F):
                bad = True
                break
            if op == 0 and fn in (0x09, 0x0C, 0x0D):
                bad = True
                break
            if op == 0 and fn == 0x08:
                if rs != 31:
                    bad = True
                    break
                has_jr = True
            if op == 0x0F and 0xB000 <= imm < 0xC000:
                bad = True
                break
            if op == 0x03:
                tgt = ((cur + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                if tgt not in real_set:
                    bad = True
                    break
                jals.add(tgt)
            elif op == 0x02:
                tgt = ((cur + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                if not (va <= tgt < end_va):
                    if tgt not in real_set:
                        bad = True
                        break
                    tails.add(tgt)
                    has_tail_j = True
            elif op in (0x01, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17):
                tgt = (cur + 4 + (cxd._s16(imm) << 2)) & cxd.MASK
                if not (va <= tgt < end_va):
                    bad = True
                    break
            if op == 0x09 and rs == 29 and rt == 29:
                simm = cxd._s16(imm)
                if i == sp_pro_idx:
                    pass
                elif simm > 0:
                    sp_restores.append(simm)
                else:
                    bad = True
                    break
            if op == 0x2B and rs == 29:
                if rt in dag.CALLEE_SAVED_REGS:
                    saved_s.add(rt)
                elif rt == 31:
                    saved_ra = True
            elif op == 0x23 and rs == 29:
                if rt in dag.CALLEE_SAVED_REGS:
                    restored_s.add(rt)
                elif rt == 31:
                    restored_ra = True
            else:
                dst = dag._writes_gpr(w)
                if dst in dag.CALLEE_SAVED_REGS:
                    mod_s.add(dst)
                elif dst == 29 and not (op == 0x09 and rs == 29 and rt == 29):
                    bad = True
                    break

        if bad:
            continue

        if not has_jr and not has_tail_j:
            if frame == 0 and not sp_restores and not mod_s and not jals and end_va in real_set:
                strict_edges[va] = {end_va}
                strict_meta[va] = {
                    "size": end_va - va,
                    "frame": 0,
                    "kind": "fallthrough",
                    "callees": [f"0x{end_va:08x}"],
                    "custom_ops": sorted(custom_ops),
                }
            continue

        if frame > 0:
            if not sp_restores or any(r != frame for r in sp_restores):
                continue
        else:
            if sp_restores:
                continue
        if not (mod_s <= saved_s and mod_s <= restored_s):
            continue
        if jals and not (saved_ra and restored_ra):
            continue
        strict_edges[va] = jals | tails
        strict_meta[va] = {
            "size": end_va - va,
            "frame": frame,
            "kind": "normal",
            "callees": sorted(f"0x{c:08x}" for c in (jals | tails)),
            "custom_ops": sorted(custom_ops),
        }

    closed = set(strict_edges.keys())
    changed = True
    while changed:
        changed = False
        drop = [
            u
            for u in closed
            if any(v not in closed and v not in live_spec_ready for v in strict_edges[u])
        ]
        if drop:
            for u in drop:
                closed.remove(u)
            changed = True
    return closed, strict_meta


def verify_additional_strings_unicorn(
    raw: bytes,
    words: tuple[int, ...],
    strs: list[tuple[int, str]],
    prior_verified: set[int],
) -> tuple[list[list[Any]], Counter[str], dict[str, int]]:
    """Verify additional fallthrough-branch / long-range strings live in Unicorn 2.1.4."""
    from unicorn import UC_ARCH_MIPS, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS32, Uc
    from unicorn import mips_const as mc

    raw_len = len(raw)
    rem_set = {va for va, _ in strs if va not in prior_verified}
    cand_sites: dict[int, list[tuple[int, int, int, int]]] = defaultdict(list)

    for seg_s, seg_e in (cxd.IMG1_TEXT_RANGE, cxd.IMG2_TEXT_RANGE):
        for va in range(seg_s, seg_e, 4):
            w = words[(va - cxd.IMAGE_BASE) >> 2]
            op = (w >> 26) & 0x3F
            if op not in (0x08, 0x09, 0x0D):
                continue
            rs = (w >> 21) & 0x1F
            rt = (w >> 16) & 0x1F
            imm = w & 0xFFFF
            for base_hi in (0x8000, 0x8017, 0x8018, 0x8019, 0x801A, 0x802E, 0x802F, 0x8052, 0x8053):
                cand = ((base_hi << 16) + (imm if op == 0x0D else cxd._s16(imm))) & cxd.MASK
                if cand in rem_set:
                    for b in range(1, 160):
                        vb = va - b * 4
                        if vb < seg_s:
                            break
                        wb = words[(vb - cxd.IMAGE_BASE) >> 2]
                        if ((wb >> 26) & 0x3F) == 0x0F and (wb & 0xFFFF) == base_hi and ((wb >> 16) & 0x1F) == rs:
                            cand_sites[cand].append((vb, va, rs, rt))
                            break

    uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x00000000, 0x04000000)
    uc.mem_write(0x00000000, raw)
    uc_gprs = tuple(mc.UC_MIPS_REG_ZERO + i for i in range(32))

    new_rows: list[list[Any]] = []
    methods: Counter[str] = Counter()

    def try_contiguous_or_fallthrough(sva: int, lui_va: int, add_va: int, rt: int) -> str | None:
        prev_w = words[((add_va - 4) - cxd.IMAGE_BASE) >> 2] if add_va >= cxd.IMAGE_BASE + 4 else 0
        in_jal_ds = ((prev_w >> 26) & 0x3F) == 0x03
        jal_target = ((add_va & 0xF0000000) | ((prev_w & 0x03FFFFFF) << 2)) if in_jal_ds else 0
        span_e = (add_va - 4) if in_jal_ds else add_va
        if span_e < lui_va or (span_e - lui_va) > 64 * 4:
            return None
        branches: list[tuple[int, int, int, int]] = []
        for cur in range(lui_va, span_e, 4):
            w = words[(cur - cxd.IMAGE_BASE) >> 2]
            op = (w >> 26) & 0x3F
            fn = w & 0x3F
            if op in (0x02, 0x03) or (op == 0 and fn in (0x08, 0x09, 0x0C, 0x0D)) or cxd.decode_cxd_insn(w, cur) is not None:
                return None
            if op in (0x01, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17):
                branches.append((op, (w >> 21) & 0x1F, (w >> 16) & 0x1F, cur))
        if len(branches) > 2:
            return None

        for seed_mode in (0, 1):
            for r in range(1, 32):
                uc.reg_write(uc_gprs[r], cxd.OBJ_BASE if r in (4, 5, 6, 7, 16, 17, 18, 19, 20, 21, 22, 23, 30) else seed_mode)
            uc.reg_write(uc_gprs[29], cxd.SP_INIT)
            uc.reg_write(uc_gprs[31], cxd.SENTINEL)
            uc.reg_write(uc_gprs[28], cxd.REAL_GP2 if lui_va >= cxd.IMG2_SPLIT else cxd.REAL_GP1)
            for bop, brs, brt, _ in branches:
                if bop in (0x04, 0x14):
                    if brs and brt:
                        uc.reg_write(uc_gprs[brs], 1)
                        uc.reg_write(uc_gprs[brt], 0)
                    elif brs:
                        uc.reg_write(uc_gprs[brs], 1)
                    elif brt:
                        uc.reg_write(uc_gprs[brt], 1)
                elif bop in (0x05, 0x15):
                    if brs:
                        uc.reg_write(uc_gprs[brs], 0)
                    if brt:
                        uc.reg_write(uc_gprs[brt], 0)
                elif bop in (0x06, 0x16):
                    if brs:
                        uc.reg_write(uc_gprs[brs], 1)
                elif bop in (0x07, 0x17):
                    if brs:
                        uc.reg_write(uc_gprs[brs], 0)
                elif bop == 0x01:
                    if brt in (0x00, 0x02, 0x10) and brs:
                        uc.reg_write(uc_gprs[brs], 0)
                    elif brt in (0x01, 0x03, 0x11) and brs:
                        uc.reg_write(uc_gprs[brs], 0xFFFFFFFF)

            stop_va = jal_target if in_jal_ds else ((add_va + 4) & cxd.MASK)
            try:
                uc.ctl_remove_cache(lui_va, max(lui_va + 256, add_va + 8))
                uc.emu_start(lui_va, stop_va, count=120)
                got = uc.reg_read(uc_gprs[rt]) & cxd.MASK
                if got != sva:
                    continue
                off = sva - cxd.IMAGE_BASE
                nul = raw.find(b"\x00", off, min(raw_len, off + 1024))
                if nul <= off:
                    continue
                if bytes(uc.mem_read(sva & 0x1FFFFFFF, nul - off)) == raw[off:nul]:
                    return "BR_FALLTHROUGH_ADDIU" if branches else "LONG_LUI_ADDIU"
            except Exception:
                continue
        return None

    for sva in sorted(cand_sites):
        for lui_va, add_va, _rs, rt in cand_sites[sva]:
            m = try_contiguous_or_fallthrough(sva, lui_va, add_va, rt)
            if m is not None:
                off = sva - cxd.IMAGE_BASE
                nul = raw.find(b"\x00", off, min(raw_len, off + 1024))
                s_sha = _sha256(raw[off:nul])[:16]
                methods[m] += 1
                new_rows.append([
                    f"0x{sva:08x}", m, f"0x{lui_va:08x}", f"0x{add_va:08x}", rt, s_sha
                ])
                break

    verified_all = prior_verified | {int(r[0], 16) for r in new_rows}
    str_dict = dict(strs)
    ver_texts = {str_dict[va] for va in verified_all}
    still_rem = [va for va, _ in strs if va not in verified_all]
    forensic = {
        "total_strings": len(strs),
        "live_unicorn_verified_total": len(verified_all),
        "newly_verified_e9891": len(new_rows),
        "remaining_unverified": len(still_rem),
        "remaining_duplicate_of_verified_text": sum(1 for va in still_rem if str_dict[va] in ver_texts),
        "remaining_in_text_coincidence": sum(
            1
            for va in still_rem
            if (cxd.IMG1_TEXT_RANGE[0] <= va < cxd.IMG1_TEXT_RANGE[1])
            or (cxd.IMG2_TEXT_RANGE[0] <= va < cxd.IMG2_TEXT_RANGE[1])
        ),
    }
    return new_rows, methods, forensic


def read_e9891_fn_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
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


def read_e9891_str_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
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


def check_e9891_artifacts(map_dir: Path) -> dict[str, Any]:
    """Offline fail-closed verification of E9891 ledgers, shard agreement, and zero artifact overlap."""
    fn_idx, fn_rows = read_e9891_fn_ledger(map_dir)
    str_idx, str_rows = read_e9891_str_ledger(map_dir)
    vr.verify_shards_agree(map_dir)

    base = dashboard.load_denominators(map_dir)
    shards = dashboard.load_shards(map_dir)
    dashboard.validate(shards, base)
    curation = dashboard.load_curation(map_dir)
    if curation is None:
        raise SystemExit(f"missing {map_dir / dashboard.CURATION_FILENAME}")
    dashboard.validate_curation(curation, base, shards, map_dir)

    art_path = map_dir / curation["excluded_ledger"]["file"]
    art_vas = {
        json.loads(ln)[0]
        for ln in art_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }
    fn_vas = {r[0] for r in fn_rows}
    if art_vas & fn_vas:
        raise SystemExit(f"fail-closed violation: {len(art_vas & fn_vas)} excluded artifacts in E9891 ledger")

    for row in fn_rows:
        st_ch, method = row[1], row[4]
        if method in ("CXD_CONCOLIC_UCP", "CXD_CONCOLIC_VTABLE", "CXD_CONCOLIC_REPLAY") and st_ch != "D":
            raise SystemExit(f"fail-closed violation: non-pure method {method} promoted as {st_ch} at {row[0]}")

    res = dashboard.compute(shards, curation=curation)
    return {
        "fn_rows": len(fn_rows),
        "str_new_rows": len(str_rows),
        "artifact_overlap": 0,
        "raw_overall_pct": round(res["overall"] * 100.0, 2),
        "curated_overall_pct": round(res["curated_overall"] * 100.0, 2),
        "raw_fn_pct": round(res["metrics"]["functions"]["score"] * 100.0, 2),
        "curated_fn_pct": round(res["curated_metrics"]["functions"]["score"] * 100.0, 2),
        "str_pct": round(res["metrics"]["strings"]["score"] * 100.0, 2),
        "fn_methods": fn_idx.get("method_counts", {}),
        "str_methods": str_idx.get("method_counts", {}),
    }


def promote_e9891(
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
    _w2_idx, w2_rows = e9668.read_e9668_fn_ledger(map_dir)
    _s2_idx, s2_rows = e9668.read_e9668_str_ledger(map_dir)

    prior_s: set[int] = set()
    prior_d: set[int] = set()
    prior_shard_of_d: dict[int, str] = {}
    for rows in (r_rows, d_rows, c_rows, g_rows, w2_rows):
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
    prior_strs = {int(r[0], 16) for r in s2_rows}

    taxonomy, real_starts, real_end = dag.classify_candidates(funcs, words, raw_len)
    real_set = set(real_starts)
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

    base_writes, rtos_meta = build_wave3_mem_writes(words, raw_len)
    init_buf_to_parent: dict[int, int] = {}
    for addr, data in base_writes:
        if len(data) == 4:
            val = struct.unpack("<I", data)[0]
            if 0x82800000 <= val < 0x82C00000:
                init_buf_to_parent[val] = addr

    ucp_ready, _ucp_idle, ucp_obs_count = e9668.build_ucp_hardware_banks(words)
    vtables, vt_by_slot = discover_rodata_vtables(words, real_set, prior_s | prior_d)

    runner = cxd.UnicornCxdMipsRunner(raw)
    live_rows: list[list[Any]] = []
    live_new_s: set[int] = set()
    live_new_d: set[int] = set()
    unicorn_mismatches = 0
    method_counts: Counter[str] = Counter()

    for va in real_starts:
        if va in prior_all:
            continue
        sols = solve_concolic_v3(
            words, raw_len, va, base_writes, init_buf_to_parent, ucp_ready, vt_by_slot
        )
        if len(sols) < 2:
            continue
        all_match = True
        any_mmio = any_ucp = any_jalr = False
        all_ic_one = True
        p_specs: list[list[Any]] = []
        v0_out: list[str] = []
        uc_custom: set[str] = set()
        for (a0, a1, a2, a3), extra_patches in sols:
            mw = base_writes + tuple((addr, struct.pack("<I", val)) for addr, val in extra_patches)
            py_res = cxd.run_cxd_mips_py(
                words, raw_len, va, a0, a1, a2, a3, 0, 0, 0,
                max_steps=3000,
                ucp_regs=ucp_ready,
                ucp_strict=True,
                mem_writes=mw,
                ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS,
            )
            if py_res["status"] != "OK":
                all_match = False
                break
            uc_ok, uc_v0, st = runner.run(
                va, a0, a1, a2, a3, 0, 0, 0,
                max_steps=3000,
                mem_writes=mw,
                ucp_regs=ucp_ready,
                ucp_strict=True,
                ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS,
            )
            if not uc_ok or uc_v0 != py_res["v0"]:
                all_match = False
                break
            any_mmio |= py_res["touched_mmio"]
            any_ucp |= py_res["touched_ucp"] or st.touched_ucp
            any_jalr |= py_res["used_jalr"]
            if st.ic != 1:
                all_ic_one = False
            p_specs.append([
                [f"0x{x:08x}" for x in (a0, a1, a2, a3)],
                [[f"0x{a:08x}", f"0x{v:08x}"] for a, v in extra_patches],
            ])
            v0_out.append(hex(uc_v0))
            uc_custom |= set(st.custom_counts)
        if not all_match:
            unicorn_mismatches += 1
            continue

        is_spec = (va in pure_dag_static) and all_ic_one and (not any_mmio) and (not any_ucp) and (not any_jalr)
        if is_spec:
            st_ch = "S"
            method = "CXD_CONCOLIC_DAG"
            live_new_s.add(va)
        else:
            st_ch = "D"
            if any_ucp:
                method = "CXD_CONCOLIC_UCP"
            elif any_jalr:
                method = "CXD_CONCOLIC_VTABLE"
            else:
                method = "CXD_CONCOLIC_REPLAY"
            live_new_d.add(va)
        method_counts[method] += 1
        sz = real_end[va] - va
        off = va - cxd.IMAGE_BASE
        body_sha = _sha256(raw[off : min(raw_len, off + sz)])[:16]
        live_rows.append([
            f"0x{va:08x}", st_ch, "C9R", sz, method, "L", p_specs, v0_out, sorted(uc_custom), body_sha
        ])

    closed_set, strict_meta = compute_strict_rec_dag_v2(
        real_starts, real_end, words, prior_s | live_new_s
    )
    dag_rows: list[list[Any]] = []
    for va in sorted(closed_set):
        if va in prior_s or va in live_new_s or va in live_new_d:
            continue
        prev = "D" if va in prior_d else "L"
        sh = prior_shard_of_d.get(va, "C9R") if prev == "D" else "C9R"
        if sh != "C9R":
            continue
        meta = strict_meta[va]
        sz = meta["size"]
        off = va - cxd.IMAGE_BASE
        body_sha = _sha256(raw[off : min(raw_len, off + sz)])[:16]
        method_counts[f"REC_DAG_V2_{meta['kind'].upper()}_{prev}_TO_S"] += 1
        dag_rows.append([
            f"0x{va:08x}",
            "S",
            "C9R",
            sz,
            "REC_DAG_V2",
            prev,
            meta["callees"][:8],
            [f"frame={meta['frame']}", f"kind={meta['kind']}"],
            meta["custom_ops"],
            body_sha,
        ])

    all_fn_rows = sorted(live_rows + dag_rows, key=lambda r: int(r[0], 16))
    new_str_rows, str_methods, str_forensic = verify_additional_strings_unicorn(
        raw, words, strs, prior_strs
    )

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

    fn_parts = e9668._write_jsonl_parts(map_dir, FN_PART_PREFIX, all_fn_rows)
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
        "rodata_vtables_discovered": len(vtables),
        "ucp_observed_registers": ucp_obs_count,
        "ucp_fifo_ready_registers": len(e9668.READY_BIT0_UCP_REGS),
        "method_counts": dict(sorted(method_counts.items())),
        "parts": fn_parts,
    }
    (map_dir / FN_INDEX_NAME).write_text(
        json.dumps(fn_index, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    str_parts = e9668._write_jsonl_parts(map_dir, STR_PART_PREFIX, new_str_rows)
    str_index = {
        "schema_version": 1,
        "evidence": EVIDENCE_ID,
        "vcd_sha256": vcd_sha,
        "rows": len(new_str_rows),
        "total_live_verified_cumulative": str_forensic["live_unicorn_verified_total"],
        "method_counts": dict(sorted(str_methods.items())),
        "forensic_census": str_forensic,
        "parts": str_parts,
    }
    (map_dir / STR_INDEX_NAME).write_text(
        json.dumps(str_index, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    shard_updates: dict[str, Any] = {}
    if write_shards:
        c9r_path = map_dir / "shards" / "C9R_residue.json"
        c9r = json.loads(c9r_path.read_text(encoding="utf-8"))
        fc = c9r["coverage"]["functions"]
        d_c9r = delta_by_shard.get("C9R", {})
        if d_c9r:
            fc["located"] += d_c9r.get("located", 0)
            fc["decompiled"] += d_c9r.get("decompiled", 0)
            fc["spec_ready"] += d_c9r.get("spec_ready", 0)
            assert fc["located"] >= 0 and fc["decompiled"] >= 0
            assert fc["unmapped"] + fc["located"] + fc["decompiled"] + fc["spec_ready"] == fc["total"]
            shard_updates["C9R.functions"] = dict(fc)
        if len(new_str_rows) > 0:
            sc = c9r["coverage"]["strings"]
            take_d = min(sc["decompiled"], len(new_str_rows))
            take_l = len(new_str_rows) - take_d
            assert sc["located"] >= take_l
            sc["decompiled"] -= take_d
            sc["located"] -= take_l
            sc["spec_ready"] += len(new_str_rows)
            assert sc["unmapped"] + sc["located"] + sc["decompiled"] + sc["spec_ready"] == sc["total"]
            shard_updates["C9R.strings"] = dict(sc)
        c9r_path.write_text(json.dumps(c9r, indent=2) + "\n", encoding="utf-8", newline="\n")

    check_summary = check_e9891_artifacts(map_dir)
    receipt = {
        "evidence": EVIDENCE_ID,
        "vcd_sha256": vcd_sha,
        "vcd_bytes": raw_len,
        "taxonomy": taxonomy,
        "rtos_seed": rtos_meta,
        "rodata_vtables_discovered": len(vtables),
        "functions_promoted": {
            "total_rows": len(all_fn_rows),
            "new_spec_ready_from_located": fn_index["new_spec_ready_from_located"],
            "new_spec_ready_from_decompiled": fn_index["new_spec_ready_from_decompiled"],
            "new_decompiled_from_located": fn_index["new_decompiled_from_located"],
            "unicorn_mismatches": unicorn_mismatches,
            "method_counts": fn_index["method_counts"],
        },
        "strings_live_unicorn": str_forensic,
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
        default=ROOT / "artifacts" / "analysis" / "vcdcodec-map" / "e9891_receipt.json",
    )
    ap.add_argument("--check", action="store_true", help="verify committed E9891 ledgers offline")
    ap.add_argument("--no-write-shards", action="store_true")
    args = ap.parse_args(argv)

    if args.check:
        print(json.dumps(check_e9891_artifacts(args.map_dir), indent=2))
        return 0

    vcd_path = e9668.resolve_vcd_path(args.vcd)
    db_path = e9668.resolve_db_path(args.db)
    receipt = promote_e9891(
        vcd_path=vcd_path,
        db_path=db_path,
        map_dir=args.map_dir,
        receipt_path=args.receipt,
        write_shards=not args.no_write_shards,
    )
    print(json.dumps(receipt["dashboard_verification"], indent=2))
    print("Function promotions:", json.dumps(receipt["functions_promoted"], indent=2))
    print("String promotions:", json.dumps(receipt["strings_live_unicorn"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
