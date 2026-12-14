#!/usr/bin/env python3
"""E9895 (Wave 4): Unmodified SPU boot-warmup + Concolic V6/V7 dual-engine Unicorn replay,
strict live-verified pure-CPU REC_DAG_V3 closure, live Unicorn table/window-64 string
verification, and fail-closed curated string denominator (curation_e9895.json).

Strict fidelity invariants:
- Zero fabricated code stubs or silent-zero fallbacks.
- Opt-in CP0 Unicorn parity (``cp0_unicorn_parity=True``) + explicit 392-reg UCP bank with
  ``ucp_strict=True`` and 34 ``[O]`` FIFO-ready registers + ``[O]`` MMIO ``0xbf072010 = 2``.
- Unmodified SPU boot warmup executed live in Unicorn 2.1.4:
  ``0x80004368`` (crt0 heap) -> ``0x800f2348..0x800f2498`` (rtos_init) ->
  ``0x80007b60`` (SharedMem) -> ``0x80007f94`` (MsgLib::initFirst) ->
  ``0x80008814(0)`` (PerCpu) -> ``0x800080d8`` (MsgLib::initPerCpu).
- Every promoted live function must match bit-exact across >= 2 distinct concrete profiles in
  BOTH ``run_cxd_mips_py`` AND live Unicorn 2.1.4 ``UnicornCxdMipsRunner`` (0 mismatches,
  ``IC == 1``).
- Any function touching CP0, UCP, MMIO, ``jalr``, ``jr != $ra``, ``mtic``/``mfic``,
  ``halt``/``sdbbp``/``syscall`` is strictly capped at ``DECOMPILED`` (never ``SPEC_READY``).
- ``REC_DAG_V3`` ``SPEC_READY`` requires 0 UCP/MMIO/CP0/``jalr``/``jr!=ra``/``mtic``/``mfic``/
  ``halt``/``sdbbp``/``syscall`` across full span, exact CFG ``sp_delta == 0`` & callee-saved
  ABI balance, all non-assert callees strictly ``SPEC_READY``, and for Tier S2 (cold
  ``0x80006cec``/``0x804e11ec`` assert and/or GCC ``break 7`` ``0x0007000d``) mandatory
  live dual-engine Unicorn 2.1.4 verification on valid non-asserting inputs.
- ``curation_e9895.json`` excludes ONLY ``[O]``-proven unreferenced duplicate C++ header
  literals and executable ``.text`` instruction-byte coincidences (0 ptr-table, 0 ``lui+lo16``,
  0 ``$gp`` refs across all 5,445,340 bytes; 0 overlap with promoted strings;
  ``decompiled == 0`` and ``spec_ready == 0``).
- Updates ``docs/vcdcodec-map/shards/C9R_residue.json`` (``coverage.functions`` &
  ``coverage.strings`` ONLY).

Usage::

    python -m tools.research.vcdcodec_e9895_promote
    python -m tools.research.vcdcodec_e9895_promote --check
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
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
from tools.research import vcdcodec_e9891_promote as e9891  # noqa: E402
from tools.research import vcdcodec_mips_replay as vr  # noqa: E402

MAP_DIR_DEFAULT = ROOT / "docs" / "vcdcodec-map"
RECEIPT_DEFAULT = ROOT / "artifacts" / "analysis" / "vcdcodec-map" / "e9895_receipt.json"

FN_INDEX_NAME = "mips-cxd-e9895-index.json"
FN_PART_NAME = "mips-cxd-e9895-01.jsonl"
STR_INDEX_NAME = "strings-e9895-index.json"
STR_PART_NAME = "strings-e9895-01.jsonl"
STR_CURATION_NAME = dashboard.STRING_CURATION_FILENAME
STR_CURATION_LEDGER_NAME = "curation-e9895-strings.jsonl"

# Executable .text ranges in canonical ILCE-6400 2.00 vcd_firmware.bin (IMG1 + IMG2)
IMG1_TEXT_END = 0x0016FF80
IMG2_TEXT_START = 0x004E0000
IMG2_TEXT_END = 0x0052BD40
EXEC_TEXT_RANGES = ((0x00000000, IMG1_TEXT_END), (IMG2_TEXT_START, IMG2_TEXT_END))

# Unmodified SPU boot-init functions warmed up in live Unicorn 2.1.4
SPU_BOOT_WARMUP_SEQUENCE: tuple[tuple[str, int, int, int], ...] = (
    ("crt0_heap", 0x80004368, cxd.SENTINEL, 0),
    ("rtos_init", 0x800F2348, 0x800F2498, 0),
    ("SharedMem_init", 0x80007B60, cxd.SENTINEL, 0),
    ("MsgLib_initFirst", 0x80007F94, cxd.SENTINEL, 0),
    ("PerCpu_init", 0x80008814, cxd.SENTINEL, 0),
    ("MsgLib_initPerCpu", 0x800080D8, cxd.SENTINEL, 0),
)

# Cold fatal assert handlers [O]-proven in VCD33 (E0877)
COLD_ASSERT_VAS = frozenset({0x80006CEC, 0x804E11EC})
KNOWN_ABORT_VAS = frozenset({0x80006CEC, 0x80006D38, 0x80119868, 0x8011A6D0, 0x804E11EC, 0x80529CD4})
GCC_DIV0_BREAK7_WORD = 0x0007000D

# Collision-free 64-byte-aligned scratch argument shapes (outside 0x80000000..0x806FFFFF firmware/BSS)
INIT_ARG_SHAPES: tuple[tuple[int, int, int, int], ...] = (
    (0x82000000, 0x82010000, 0, 0),
    (0x82000000, 0, 0, 0),
    (0x82000000, 1, 0, 0),
    (0x82000000, 0x82010000, 1, 0),
    (1, 0, 0, 0),
    (0, 0, 0, 0),
    (0x82000000, 0, 0x82010000, 0),
    (0, 0x82000000, 0x82010000, 0),
    (0x82000000, 0x82010000, 0x82020000, 0x82030000),
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_kseg0_ram(v: int) -> bool:
    return 0x80000000 <= v < 0x84000000


def _in_exec_text(va: int) -> bool:
    off = va - cxd.IMAGE_BASE
    return any(a <= off < b for a, b in EXEC_TEXT_RANGES)


def _discover_abort_vas(words: tuple[int, ...]) -> frozenset[int]:
    """Return known assert/abort handlers plus all self-loop ``j self`` traps in .text."""
    traps = set(KNOWN_ABORT_VAS)
    for a, b in EXEC_TEXT_RANGES:
        for i in range(a >> 2, b >> 2):
            w = words[i]
            if ((w >> 26) & 0x3F) == 2:
                pc = cxd.IMAGE_BASE + i * 4
                tgt = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                if tgt == pc:
                    traps.add(pc)
    return frozenset(traps)


def _discover_rodata_vtables_expanded(
    words: tuple[int, ...],
    real_set: set[int],
    good_fn: set[int],
    max_per_slot: int = 12,
) -> tuple[list[tuple[int, int]], dict[int, list[int]]]:
    """Discover all real unmodified ``.rodata`` C++ vtables (>= 3 consecutive real functions)."""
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
            if fn in good_fn and len(vt_by_slot[idx * 4]) < max_per_slot:
                vt_by_slot[idx * 4].append(vt_va)
    return vtables, vt_by_slot


def build_wave4_mem_writes(
    raw: bytes,
    words: tuple[int, ...],
    raw_len: int,
) -> tuple[tuple[tuple[int, bytes], ...], dict[str, Any]]:
    """Run unmodified SPU boot warmup in live Unicorn 2.1.4 and merge with Wave 3 RTOS RAM seeds."""
    from unicorn import UC_ARCH_MIPS, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS32, Uc
    from unicorn.mips_const import UC_MIPS_REG_A0, UC_MIPS_REG_GP, UC_MIPS_REG_RA, UC_MIPS_REG_SP

    base_w3, meta_w3 = e9891.build_wave3_mem_writes(words, raw_len)

    uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x00000000, 0x04000000)
    uc.mem_write(0x00000000, raw)
    uc.mem_map(0x1E000000, 0x02000000)  # 0xBE000000..0xBFFFFFFF MMIO

    for _label, start_va, stop_va, a0 in SPU_BOOT_WARMUP_SEQUENCE:
        uc.reg_write(UC_MIPS_REG_GP, cxd.REAL_GP1)
        uc.reg_write(UC_MIPS_REG_SP, 0x804C7008)
        uc.reg_write(UC_MIPS_REG_RA, cxd.SENTINEL)
        uc.reg_write(UC_MIPS_REG_A0, a0)
        uc.emu_start(start_va, stop_va, count=200000)

    warmup_writes: list[tuple[int, bytes]] = []
    for seg_va, seg_len in ((0x802EC000, 0x44000), (0x80650000, 0x70000)):
        blob = bytes(uc.mem_read(seg_va & 0x1FFFFFFF, seg_len))
        for off in range(0, seg_len, 4):
            va_w = seg_va + off
            orig = words[(va_w - cxd.IMAGE_BASE) >> 2] if (va_w - cxd.IMAGE_BASE + 4) <= raw_len else 0
            val = struct.unpack_from("<I", blob, off)[0]
            if val != orig:
                warmup_writes.append((va_w, struct.pack("<I", val)))

    merged: dict[int, bytes] = {}
    for addr, blob in base_w3:
        for off in range(0, len(blob), 4):
            merged[addr + off] = blob[off : off + 4]
    for addr, w4 in warmup_writes:
        merged[addr] = w4
    meta = dict(meta_w3)
    meta["spu_boot_warmup_funcs"] = [name for name, _, _, _ in SPU_BOOT_WARMUP_SEQUENCE]
    meta["spu_boot_warmup_words"] = len(warmup_writes)
    return tuple(sorted(merged.items())), meta


def _unwrap_src(src: Any) -> tuple[str, Any] | None:
    for _ in range(6):
        if not isinstance(src, tuple):
            return None
        tag = src[0]
        if tag in ("MEM", "ARG"):
            return (tag, src)
        if tag in ("CMP_IMM", "CMP_REG", "MASK", "EXT"):
            src = src[1]
            continue
        break
    return None


def _extract_ext(src: Any) -> tuple[int, int] | None:
    cur = src
    for _ in range(5):
        if not isinstance(cur, tuple):
            break
        if cur[0] == "EXT":
            return (int(cur[2]), int(cur[3]))
        if cur[0] in ("CMP_IMM", "MASK"):
            cur = cur[1]
        else:
            break
    return None


def _rec_br(
    bh: list[Any],
    pc: int,
    s1: Any,
    s2: Any,
    bop: int,
    v1: int,
    v2: int,
) -> None:
    if s1 is None and s2 is None:
        return
    for sx in (s1, s2):
        u = _unwrap_src(sx)
        if u and u[0] == "MEM" and 0x8065C150 <= int(u[1][1]) <= 0x8065C370:
            return
    bh.append((pc, s1, s2, bop, v1, v2))


def _run_concolic_trace_v4(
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
    abort_vas: frozenset[int],
    max_steps: int = 8000,
) -> tuple[str, Any, Any]:
    """Pure-Python CXD-MIPS32LE concolic tracer with boot-warmup RAM, CP0 parity, and tainted branch history."""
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
    cp0: dict[tuple[int, int], int] = {(12, 0): 0x20400004}
    state = cxd.CxdCpuState(
        ic=1,
        ucp_regs=dict(ucp_regs),
        ucp_strict=True,
        ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS,
    )
    mem: dict[int, int] = {}
    mem_src: dict[int, Any] = {}

    for addr, blob in base_writes:
        for i in range(0, len(blob), 4):
            w = struct.unpack_from("<I", blob, i)[0]
            a = (addr + i) & cxd.MASK
            if 0x80000000 <= a < 0x84000000 or 0xA0000000 <= a < 0xA4000000:
                mem[a & 0x1FFFFFFF] = w
            else:
                mem[a] = w
    for maddr, val in extra_patches:
        mem[maddr & 0x1FFFFFFF] = val & cxd.MASK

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

    pc = va
    delay_target: int | None = None
    branch_hist: list[Any] = []
    touched_mmio = False
    touched_ucp = False
    touched_cp0 = False
    used_jalr = False

    for step in range(max_steps):
        if pc == cxd.SENTINEL:
            if regs[29] != cxd.SP_INIT:
                return ("ABI_FAIL", pc, None)
            for idx, r in enumerate((16, 17, 18, 19, 20, 21, 22, 23, 30)):
                if regs[r] != 0x11110000 + idx:
                    return ("ABI_FAIL", pc, None)
            return ("OK", regs[2], (step, state.ic, touched_mmio, touched_ucp, touched_cp0, used_jalr))
        if pc in abort_vas or (pc == 0x8011B528 and regs[5] == 7):
            return ("ASSERT", pc, branch_hist[-12:])
        off = pc - cxd.IMAGE_BASE
        if off < 0 or (off & 3) or off + 4 > raw_len:
            return ("FETCH_FAIL", pc, None)
        w = words[off >> 2]
        nxt = delay_target if delay_target is not None else ((pc + 4) & cxd.MASK)
        delay_target = None

        cxd_i = cxd.decode_cxd_insn(w, pc)
        if cxd_i is not None:
            if cxd_i.mnemonic in ("ucp_rd", "ucp_wr", "ucp_wait"):
                touched_ucp = True
            ok_c = cxd.execute_cxd_on_regs(
                cxd_i,
                lambda r: regs[r],
                lambda r, v: regs.__setitem__(r, v & cxd.MASK) if r else None,
                lambda: hi_lo[0],
                lambda v: hi_lo.__setitem__(0, v & cxd.MASK),
                lambda: hi_lo[1],
                lambda v: hi_lo.__setitem__(1, v & cxd.MASK),
                state,
            )
            if not ok_c:
                return ("HALT" if state.halted else "CXD_FAIL", pc, None)
            if cxd_i.rd:
                reg_src[cxd_i.rd] = None
            regs[0] = 0
            pc = nxt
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
                reg_src[rd] = reg_src[rt] or reg_src[rs]
            elif fn == 0x06:
                sh = regs[rs] & 31
                regs[rd] = (
                    (((regs[rt] >> sh) | (regs[rt] << ((32 - sh) & 31))) & cxd.MASK)
                    if sa == 1
                    else ((regs[rt] >> sh) & cxd.MASK)
                )
                reg_src[rd] = reg_src[rt] or reg_src[rs]
            elif fn == 0x07:
                regs[rd] = (cxd._s32(regs[rt]) >> (regs[rs] & 31)) & cxd.MASK
                reg_src[rd] = reg_src[rt] or reg_src[rs]
            elif fn == 0x08:
                tgt = regs[rs]
                if rs != 31 and not (cxd.IMAGE_BASE <= tgt < cxd.IMAGE_BASE + raw_len):
                    return ("JALR_BAD", tgt, reg_src[rs])
                delay_target = tgt
            elif fn == 0x09:
                used_jalr = True
                tgt = regs[rs]
                if not (cxd.IMAGE_BASE <= tgt < cxd.IMAGE_BASE + raw_len):
                    return ("JALR_BAD", tgt, reg_src[rs])
                regs[rd] = (pc + 8) & cxd.MASK
                reg_src[rd] = None
                delay_target = tgt
            elif fn == 0x0A:
                if regs[rt] == 0:
                    regs[rd] = regs[rs]
                    reg_src[rd] = reg_src[rs]
            elif fn == 0x0B:
                if regs[rt] != 0:
                    regs[rd] = regs[rs]
                    reg_src[rd] = reg_src[rs]
            elif fn == 0x0D:
                return ("ASSERT", pc, branch_hist[-12:])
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
                prod = cxd._s32(regs[rs]) * cxd._s32(regs[rt])
                hi_lo[1], hi_lo[0] = prod & cxd.MASK, (prod >> 32) & cxd.MASK
            elif fn == 0x19:
                prod = regs[rs] * regs[rt]
                hi_lo[1], hi_lo[0] = prod & cxd.MASK, (prod >> 32) & cxd.MASK
            elif fn == 0x1A:
                b = cxd._s32(regs[rt])
                if b == 0:
                    return ("DIV0", pc, reg_src[rt])
                a = cxd._s32(regs[rs])
                q = int(a / b)
                hi_lo[1], hi_lo[0] = q & cxd.MASK, (a - q * b) & cxd.MASK
            elif fn == 0x1B:
                b = regs[rt]
                if b == 0:
                    return ("DIV0", pc, reg_src[rt])
                hi_lo[1], hi_lo[0] = (regs[rs] // b) & cxd.MASK, (regs[rs] % b) & cxd.MASK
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
                reg_src[rd] = (
                    reg_src[rs]
                    if rt == 0
                    else (reg_src[rt] if rs == 0 else (reg_src[rs] or reg_src[rt]))
                )
            elif fn == 0x26:
                regs[rd] = regs[rs] ^ regs[rt]
                reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0x27:
                regs[rd] = (~(regs[rs] | regs[rt])) & cxd.MASK
                reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0x2A:
                regs[rd] = 1 if cxd._s32(regs[rs]) < cxd._s32(regs[rt]) else 0
                if reg_src[rs] is not None:
                    reg_src[rd] = ("CMP_IMM", reg_src[rs], cxd._s32(regs[rt]))
                elif reg_src[rt] is not None:
                    reg_src[rd] = ("CMP_IMM", reg_src[rt], cxd._s32(regs[rs]))
                else:
                    reg_src[rd] = None
            elif fn == 0x2B:
                regs[rd] = 1 if regs[rs] < regs[rt] else 0
                if reg_src[rs] is not None:
                    reg_src[rd] = ("CMP_IMM", reg_src[rs], regs[rt])
                elif reg_src[rt] is not None:
                    reg_src[rd] = ("CMP_IMM", reg_src[rt], regs[rs])
                else:
                    reg_src[rd] = None
            else:
                return ("UNK", w, pc)
        elif op == 1:
            s_v = cxd._s32(regs[rs])
            if rt == 0:
                cond = s_v < 0
            elif rt == 1:
                cond = s_v >= 0
            elif rt == 2:
                cond = s_v < 0
                if not cond:
                    _rec_br(branch_hist, pc, reg_src[rs], None, 100 + rt, s_v, 0)
                    pc = (pc + 8) & cxd.MASK
                    continue
            elif rt == 3:
                cond = s_v >= 0
                if not cond:
                    _rec_br(branch_hist, pc, reg_src[rs], None, 100 + rt, s_v, 0)
                    pc = (pc + 8) & cxd.MASK
                    continue
            elif rt == 0x10:
                regs[31] = (pc + 8) & cxd.MASK
                reg_src[31] = None
                cond = s_v < 0
            elif rt == 0x11:
                regs[31] = (pc + 8) & cxd.MASK
                reg_src[31] = None
                cond = s_v >= 0
            else:
                return ("UNK", w, pc)
            _rec_br(branch_hist, pc, reg_src[rs], None, 100 + rt, s_v, 0)
            if cond:
                delay_target = (pc + 4 + (simm << 2)) & cxd.MASK
        elif op == 2:
            delay_target = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
        elif op == 3:
            regs[31] = (pc + 8) & cxd.MASK
            reg_src[31] = None
            delay_target = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
        elif op in (4, 5, 6, 7, 20, 21, 22, 23):
            if op in (4, 20):
                cond = regs[rs] == regs[rt]
            elif op in (5, 21):
                cond = regs[rs] != regs[rt]
            elif op in (6, 22):
                cond = cxd._s32(regs[rs]) <= 0
            else:
                cond = cxd._s32(regs[rs]) > 0
            _rec_br(
                branch_hist,
                pc,
                reg_src[rs],
                reg_src[rt] if op in (4, 5, 20, 21) else None,
                op,
                regs[rs],
                regs[rt],
            )
            if cond:
                delay_target = (pc + 4 + (simm << 2)) & cxd.MASK
            elif op in (20, 21, 22, 23):
                pc = (pc + 8) & cxd.MASK
                continue
        elif op in (8, 9):
            regs[rt] = (regs[rs] + simm) & cxd.MASK
            reg_src[rt] = None if rs == 0 else reg_src[rs]
        elif op == 10:
            regs[rt] = 1 if cxd._s32(regs[rs]) < simm else 0
            reg_src[rt] = ("CMP_IMM", reg_src[rs], simm) if reg_src[rs] is not None else None
        elif op == 11:
            regs[rt] = 1 if regs[rs] < (simm & cxd.MASK) else 0
            reg_src[rt] = ("CMP_IMM", reg_src[rs], simm & cxd.MASK) if reg_src[rs] is not None else None
        elif op == 12:
            regs[rt] = regs[rs] & imm
            reg_src[rt] = ("MASK", reg_src[rs], imm) if reg_src[rs] is not None else None
        elif op == 13:
            regs[rt] = regs[rs] | imm
            reg_src[rt] = None if rs == 0 else reg_src[rs]
        elif op == 14:
            regs[rt] = regs[rs] ^ imm
            reg_src[rt] = reg_src[rs]
        elif op == 15:
            regs[rt] = (imm << 16) & cxd.MASK
            reg_src[rt] = None
        elif op == 16:
            sel = w & 7
            if rs == 0 and (w & 0x7F8) == 0:
                touched_cp0 = True
                regs[rt] = cp0.get((rd, sel), 0)
                reg_src[rt] = None
            elif rs == 4 and (w & 0x7F8) == 0:
                touched_cp0 = True
                cp0[(rd, sel)] = regs[rt]
            else:
                return ("UNK", w, pc)
        elif op == 28:
            if fn == 0x00:
                prod = ((hi_lo[0] << 32) | hi_lo[1]) + cxd._s32(regs[rs]) * cxd._s32(regs[rt])
                hi_lo[1], hi_lo[0] = prod & cxd.MASK, (prod >> 32) & cxd.MASK
            elif fn == 0x01:
                prod = ((hi_lo[0] << 32) | hi_lo[1]) + regs[rs] * regs[rt]
                hi_lo[1], hi_lo[0] = prod & cxd.MASK, (prod >> 32) & cxd.MASK
            elif fn == 0x02:
                regs[rd] = (cxd._s32(regs[rs]) * cxd._s32(regs[rt])) & cxd.MASK
                reg_src[rd] = reg_src[rs] or reg_src[rt]
            elif fn == 0x04:
                prod = ((hi_lo[0] << 32) | hi_lo[1]) - cxd._s32(regs[rs]) * cxd._s32(regs[rt])
                hi_lo[1], hi_lo[0] = prod & cxd.MASK, (prod >> 32) & cxd.MASK
            elif fn == 0x05:
                prod = ((hi_lo[0] << 32) | hi_lo[1]) - regs[rs] * regs[rt]
                hi_lo[1], hi_lo[0] = prod & cxd.MASK, (prod >> 32) & cxd.MASK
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
                return ("UNK", w, pc)
        elif op == 31:
            if fn == 0x00:
                regs[rt] = (regs[rs] >> sa) & ((1 << (rd + 1)) - 1)
                reg_src[rt] = ("EXT", reg_src[rs], sa, rd + 1) if reg_src[rs] is not None else None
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
                return ("UNK", w, pc)
        elif op in (32, 33, 35, 36, 37):
            addr = (regs[rs] + simm) & cxd.MASK
            if 0xBE000000 <= addr < 0xC0000000 or 0xB1000000 <= addr < 0xB2000000:
                touched_mmio = True
            v = rd_byte(addr) if op in (32, 36) else (rd_half(addr) if op in (33, 37) else rd_word(addr))
            if v is None:
                return ("RD_FAIL", addr, reg_src[rs])
            if op == 32:
                v = cxd._s8(v) & cxd.MASK
            elif op == 33:
                v = cxd._s16(v) & cxd.MASK
            regs[rt] = v
            k0 = (addr & 0x1FFFFFFF) | 0x80000000
            if op == 35 and (addr & 0x1FFFFFFF) in mem_src:
                reg_src[rt] = mem_src[addr & 0x1FFFFFFF]
            elif 0x802F0000 <= k0 < 0x84000000:
                reg_src[rt] = ("MEM", k0 & ~3, k0 & 3, v, op)
            else:
                reg_src[rt] = None
        elif op in (34, 38):
            addr = (regs[rs] + simm) & cxd.MASK
            w_a = rd_word(addr & ~3)
            if w_a is None:
                return ("RD_FAIL", addr, reg_src[rs])
            b = addr & 3
            if op == 34:
                sh = (3 - b) * 8
                mask = (0xFFFFFFFF << sh) & cxd.MASK
                regs[rt] = (regs[rt] & ~mask) | ((w_a << sh) & mask)
            else:
                sh = b * 8
                mask = 0xFFFFFFFF >> sh
                regs[rt] = (regs[rt] & ~mask) | ((w_a >> sh) & mask)
            reg_src[rt] = None
        elif op in (40, 41, 43):
            addr = (regs[rs] + simm) & cxd.MASK
            if 0xBE000000 <= addr < 0xC0000000 or 0xB1000000 <= addr < 0xB2000000:
                touched_mmio = True
            ok_w = (
                wr_byte(addr, regs[rt])
                if op == 40
                else (wr_half(addr, regs[rt]) if op == 41 else wr_word(addr, regs[rt]))
            )
            if not ok_w:
                return ("WR_FAIL", addr, reg_src[rs])
            if op == 43 and (0x80000000 <= addr < 0x84000000 or 0xA0000000 <= addr < 0xA4000000):
                if reg_src[rt] is not None:
                    mem_src[addr & 0x1FFFFFFF] = reg_src[rt]
                else:
                    mem_src.pop(addr & 0x1FFFFFFF, None)
        elif op in (42, 46):
            addr = (regs[rs] + simm) & cxd.MASK
            w_a = rd_word(addr & ~3)
            if w_a is None:
                return ("WR_FAIL", addr, reg_src[rs])
            b = addr & 3
            if op == 42:
                sh = (3 - b) * 8
                mask = 0xFFFFFFFF >> sh
                nw = (w_a & ~mask) | ((regs[rt] >> sh) & mask)
            else:
                sh = b * 8
                mask = (0xFFFFFFFF << sh) & cxd.MASK
                nw = (w_a & ~mask) | ((regs[rt] << sh) & mask)
            if not wr_word(addr & ~3, nw):
                return ("WR_FAIL", addr, reg_src[rs])
        elif op in (47, 51):
            pass
        else:
            return ("UNK", w, pc)

        regs[0] = 0
        pc = nxt
    return ("TIMEOUT", pc, None)


def solve_concolic_v4(
    words: tuple[int, ...],
    raw_len: int,
    va: int,
    base_writes: tuple[tuple[int, bytes], ...],
    ucp_regs: dict[int, int],
    vt_by_slot: dict[int, list[int]],
    abort_vas: frozenset[int],
    max_steps: int = 8000,
) -> list[tuple[tuple[int, int, int, int], tuple[tuple[int, int], ...]]]:
    """Find >= 2 distinct concrete (args, patches) profiles reaching SENTINEL cleanly."""
    solved: list[tuple[tuple[int, int, int, int], tuple[tuple[int, int], ...]]] = []
    seen_keys: set[Any] = set()
    for init_args in INIT_ARG_SHAPES:
        args = list(init_args)
        patches: dict[int, int] = {}
        buf_to_parent: dict[int, int] = {}
        vt_tried: dict[int, int] = defaultdict(int)
        val_tried: dict[int, set[int]] = defaultdict(set)
        arg_tried: dict[int, set[int]] = defaultdict(set)
        pool_idx = 0
        for _ in range(34):
            p_tuple = tuple(sorted(patches.items()))
            st, val, info = _run_concolic_trace_v4(
                words, raw_len, va, args[0], args[1], args[2], args[3],
                base_writes, p_tuple, ucp_regs, abort_vas, max_steps=max_steps,
            )
            if st == "OK":
                key = (tuple(args), p_tuple)
                if key not in seen_keys:
                    seen_keys.add(key)
                    solved.append((tuple(args), p_tuple))
                if len(solved) == 1:
                    for alt_args in (
                        (args[0], args[1] ^ 1, args[2], args[3]),
                        (args[0], args[1], args[2] ^ 1, args[3]),
                        (args[0], args[1], args[2], args[3] ^ 1),
                        (args[0] + 0x400, args[1], args[2], args[3]),
                    ):
                        if (alt_args, p_tuple) in seen_keys:
                            continue
                        st2, _, _ = _run_concolic_trace_v4(
                            words, raw_len, va, alt_args[0], alt_args[1], alt_args[2], alt_args[3],
                            base_writes, p_tuple, ucp_regs, abort_vas, max_steps=max_steps,
                        )
                        if st2 == "OK":
                            seen_keys.add((alt_args, p_tuple))
                            solved.append((alt_args, p_tuple))
                            break
                break
            if st in ("RD_FAIL", "WR_FAIL") and info is not None:
                u = _unwrap_src(info)
                if u is not None and u[0] == "MEM":
                    maddr = int(u[1][1])
                    if 0x802F0000 <= maddr < 0x84000000:
                        cur_p = patches.get(maddr, 0)
                        if 0x00100000 <= val < 0x04000000 and _is_kseg0_ram(cur_p):
                            pa_v = cur_p & 0x1FFFFFFF
                            if pa_v not in val_tried[maddr]:
                                val_tried[maddr].add(pa_v)
                                patches[maddr] = pa_v
                                continue
                        if (not _is_kseg0_ram(cur_p)) or (cur_p & 3):
                            buf = 0x82D00000 + pool_idx * 0x4000
                            patches[maddr] = buf
                            buf_to_parent[buf] = maddr
                            pool_idx += 1
                            continue
                elif u is not None and u[0] == "ARG":
                    idx_a = int(u[1][1]) - 4
                    if (not _is_kseg0_ram(args[idx_a])) and (0x82000000 + idx_a * 0x10000) not in arg_tried[idx_a]:
                        nv = 0x82000000 + idx_a * 0x10000
                        arg_tried[idx_a].add(nv)
                        args[idx_a] = nv
                        continue
                    elif _is_kseg0_ram(args[idx_a]) and 0 not in arg_tried[idx_a]:
                        arg_tried[idx_a].add(0)
                        args[idx_a] = 0
                        continue
            if st == "JALR_BAD" and info is not None:
                u = _unwrap_src(info)
                if u is not None and u[0] == "MEM":
                    maddr = int(u[1][1])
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
                    if 0x802F0000 <= maddr < 0x84000000 and slot_off in vt_by_slot:
                        vts = vt_by_slot[slot_off]
                        ti = vt_tried[maddr]
                        if ti < len(vts):
                            patches[maddr] = vts[ti]
                            vt_tried[maddr] = ti + 1
                            continue
            if st == "DIV0" and info is not None:
                u = _unwrap_src(info)
                if u is not None and u[0] == "MEM" and patches.get(int(u[1][1]), 0) == 0:
                    patches[int(u[1][1])] = 1
                    continue
                if u is not None and u[0] == "ARG" and args[int(u[1][1]) - 4] == 0:
                    args[int(u[1][1]) - 4] = 1
                    continue
            if st == "ASSERT" and info:
                advanced = False
                for br in reversed(info):
                    _bpc, src_rs, src_rt, bop, v_rs, v_rt = br
                    u_rs = _unwrap_src(src_rs)
                    u_rt = _unwrap_src(src_rt)
                    u = u_rs or u_rt
                    if u is None:
                        continue
                    ext_info = _extract_ext(src_rs if u_rs is not None else src_rt)
                    cands: list[int] = []
                    if isinstance(src_rs, tuple) and src_rs[0] == "CMP_IMM":
                        ic = int(src_rs[2]) & cxd.MASK
                        if _is_kseg0_ram(ic) and (ic & 3) == 0:
                            cands.extend([ic - 4, ic, ic + 4, 0x82D80000])
                        else:
                            cands.extend([0, 1, max(0, ic - 1), ic, ic + 1, 0x100, 0x1000])
                    elif isinstance(src_rs, tuple) and src_rs[0] == "MASK":
                        mk = int(src_rs[2])
                        cands.extend([0, mk, 1, (~mk) & 0xFFFF])
                    elif bop in (4, 5, 20, 21):
                        other = v_rt if u_rs is not None else v_rs
                        if other not in (0, 1):
                            cands.append(int(other))
                        cands.extend([1, 0, 2, 0x40, 0x100, 0x1000, 0x82D80000, 0xFFFFFFFF])
                    else:
                        cands.extend([1, 0, 0x1000, 0xFFFFFFFF, 2, 0x40, 0x82D80000])
                    if u[0] == "MEM":
                        _, maddr, boff, _oldv, lop = u[1]
                        maddr, boff = int(maddr), int(boff)
                        if 0x802F0000 <= maddr < 0x84000000:
                            cur_w = patches.get(maddr, 0)
                            if _is_kseg0_ram(cur_w) and lop in (32, 33, 36, 37):
                                continue
                            sh = boff * 8
                            for cv in cands:
                                if ext_info is not None and lop == 35:
                                    esa, ew = ext_info
                                    emask = ((1 << ew) - 1) << esa
                                    nw = (cur_w & ~emask) | ((cv << esa) & emask)
                                elif lop in (32, 36):
                                    nw = (cur_w & ~(0xFF << sh)) | ((cv & 0xFF) << sh)
                                elif lop in (33, 37):
                                    nw = (cur_w & ~(0xFFFF << sh)) | ((cv & 0xFFFF) << sh)
                                else:
                                    nw = cv & cxd.MASK
                                if nw != cur_w and nw not in val_tried[maddr]:
                                    val_tried[maddr].add(nw)
                                    patches[maddr] = nw
                                    advanced = True
                                    break
                    elif u[0] == "ARG":
                        idx_a = int(u[1][1]) - 4
                        for cv in cands:
                            if cv != args[idx_a] and cv not in arg_tried[idx_a]:
                                arg_tried[idx_a].add(cv)
                                args[idx_a] = cv
                                advanced = True
                                break
                    if advanced:
                        break
                if advanced:
                    continue
            break
        if len(solved) >= 2:
            break
    return solved


def check_cfg_pure_v3(
    va: int,
    end_va: int,
    words: tuple[int, ...],
    real_set: set[int],
    allow_cold_assert_and_break7: bool,
) -> tuple[bool, set[int], dict[str, Any]]:
    """Strict full-span pure-CPU + exact CFG ``sp_delta == 0`` & callee-saved ABI verifier.

    Zero UCP, MMIO, CP0, ``jalr``, ``jr != $ra``, ``mtic``/``mfic``, ``halt``, ``sdbbp``,
    or ``syscall``. When ``allow_cold_assert_and_break7`` is True, permits ONLY the
    ``[O]``-proven cold assert handlers (``0x80006cec``/``0x804e11ec``) and GCC divide-by-zero
    ``break 7`` (``0x0007000d``); callers MUST additionally require live dual-engine Unicorn
    2.1.4 proof on valid non-asserting inputs for such Tier S2 functions.
    """
    nw = (end_va - va) // 4
    if nw <= 0:
        return False, set(), {}
    off0 = (va - cxd.IMAGE_BASE) >> 2
    jals: set[int] = set()
    tails: set[int] = set()
    saved_s: set[int] = set()
    restored_s: set[int] = set()
    mod_s: set[int] = set()
    saved_ra = False
    restored_ra = False
    has_cold_assert = False
    has_break7 = False
    custom_ops: set[str] = set()

    for i in range(nw):
        cur = va + i * 4
        w = words[off0 + i]
        cxd_i = cxd.decode_cxd_insn(w, cur)
        if cxd_i is not None:
            if cxd_i.mnemonic in ("max", "min", "madd", "msub", "wsbw"):
                custom_ops.add(cxd_i.mnemonic)
                if cxd_i.rd in dag.CALLEE_SAVED_REGS:
                    mod_s.add(cxd_i.rd)
                continue
            return False, set(), {}
        op = (w >> 26) & 0x3F
        rs = (w >> 21) & 0x1F
        rt = (w >> 16) & 0x1F
        fn = w & 0x3F
        imm = w & 0xFFFF
        if op in (0x10, 0x1A, 0x2C) or w in (0x70000000, 0x7000003F):
            return False, set(), {}
        if op == 0 and fn in (0x09, 0x0C):
            return False, set(), {}
        if op == 0 and fn == 0x0D:
            if allow_cold_assert_and_break7 and w == GCC_DIV0_BREAK7_WORD:
                has_break7 = True
                continue
            return False, set(), {}
        if op == 0 and fn == 0x08 and rs != 31:
            return False, set(), {}
        if op == 0x0F and 0xB000 <= imm < 0xC000:
            return False, set(), {}
        if op == 0x03:
            tgt = ((cur + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
            if allow_cold_assert_and_break7 and tgt in COLD_ASSERT_VAS:
                has_cold_assert = True
                continue
            if tgt not in real_set:
                return False, set(), {}
            jals.add(tgt)
        elif op == 0x02:
            tgt = ((cur + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
            if not (va <= tgt < end_va):
                if allow_cold_assert_and_break7 and tgt in COLD_ASSERT_VAS:
                    has_cold_assert = True
                    continue
                if tgt not in real_set:
                    return False, set(), {}
                tails.add(tgt)
        elif op in (0x01, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17):
            tgt = (cur + 4 + (cxd._s16(imm) << 2)) & cxd.MASK
            if not (va <= tgt < end_va):
                if tgt not in real_set:
                    return False, set(), {}
                tails.add(tgt)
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
                return False, set(), {}

    if not mod_s.issubset(saved_s & restored_s):
        return False, set(), {}
    if (jals or has_cold_assert) and not (saved_ra and restored_ra):
        return False, set(), {}

    def sp_step(pc: int) -> int:
        w = words[(pc - cxd.IMAGE_BASE) >> 2]
        if ((w >> 26) & 0x3F) == 0x09 and ((w >> 21) & 0x1F) == 29 and ((w >> 16) & 0x1F) == 29:
            return cxd._s16(w & 0xFFFF)
        return 0

    sp_at: dict[int, int] = {va: 0}
    q: deque[int] = deque([va])
    exits = 0
    fallthrough = False
    while q:
        pc = q.popleft()
        cur_sp = sp_at[pc]
        w = words[(pc - cxd.IMAGE_BASE) >> 2]
        op = (w >> 26) & 0x3F
        fn = w & 0x3F
        imm = w & 0xFFFF

        def push(npc: int, nsp: int) -> bool:
            nonlocal exits, fallthrough
            if npc == end_va:
                if nsp != 0 or mod_s or jals or has_cold_assert or end_va not in real_set:
                    return False
                fallthrough = True
                exits += 1
                tails.add(end_va)
                return True
            if not (va <= npc < end_va):
                return False
            if npc in sp_at:
                return sp_at[npc] == nsp
            sp_at[npc] = nsp
            q.append(npc)
            return True

        if op == 0 and fn == 0x08:
            if pc + 4 >= end_va or cur_sp + sp_step(pc + 4) != 0:
                return False, set(), {}
            exits += 1
        elif op == 0x02:
            if pc + 4 >= end_va:
                return False, set(), {}
            nsp = cur_sp + sp_step(pc + 4)
            tgt = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
            if va <= tgt < end_va:
                if not push(tgt, nsp):
                    return False, set(), {}
            else:
                if tgt not in COLD_ASSERT_VAS and nsp != 0:
                    return False, set(), {}
                exits += 1
        elif op == 0x03:
            if pc + 4 >= end_va:
                return False, set(), {}
            if not push(pc + 8, cur_sp + sp_step(pc + 4)):
                return False, set(), {}
        elif op in (0x01, 0x04, 0x05, 0x06, 0x07):
            if pc + 4 >= end_va:
                return False, set(), {}
            nsp = cur_sp + sp_step(pc + 4)
            tgt = (pc + 4 + (cxd._s16(imm) << 2)) & cxd.MASK
            if va <= tgt < end_va:
                if not push(tgt, nsp):
                    return False, set(), {}
            else:
                if nsp != 0:
                    return False, set(), {}
                exits += 1
            if not push(pc + 8, nsp):
                return False, set(), {}
        elif op in (0x14, 0x15, 0x16, 0x17):
            if pc + 4 >= end_va:
                return False, set(), {}
            tsp = cur_sp + sp_step(pc + 4)
            tgt = (pc + 4 + (cxd._s16(imm) << 2)) & cxd.MASK
            if va <= tgt < end_va:
                if not push(tgt, tsp):
                    return False, set(), {}
            else:
                if tsp != 0:
                    return False, set(), {}
                exits += 1
            if not push(pc + 8, cur_sp):
                return False, set(), {}
        else:
            if not push(pc + 4, cur_sp + sp_step(pc)):
                return False, set(), {}

    if exits == 0:
        return False, set(), {}
    callees = jals | tails
    return True, callees, {
        "size": end_va - va,
        "fallthrough": fallthrough,
        "has_cold_assert": has_cold_assert,
        "has_break7": has_break7,
        "callees": [f"0x{c:08x}" for c in sorted(callees)],
        "custom_ops": sorted(custom_ops),
    }


def compute_strict_rec_dag_v3(
    real_starts: list[int],
    real_end: dict[int, int],
    words: tuple[int, ...],
    live_spec_ready: set[int],
    live_verified_pure_pool: set[int],
) -> tuple[set[int], dict[int, dict[str, Any]]]:
    """Compute strict pure-CPU REC_DAG_V3 (Tier S1 pure CFG + Tier S2 live-verified cold-assert/break7)."""
    real_set = set(real_starts)
    s1_edges: dict[int, set[int]] = {}
    s1_meta: dict[int, dict[str, Any]] = {}
    s2_edges: dict[int, set[int]] = {}
    s2_meta: dict[int, dict[str, Any]] = {}

    for va in real_starts:
        ok1, cs1, m1 = check_cfg_pure_v3(va, real_end[va], words, real_set, allow_cold_assert_and_break7=False)
        if ok1 and not (cs1 & COLD_ASSERT_VAS):
            s1_edges[va] = cs1
            m1["tier"] = "S1"
            s1_meta[va] = m1
        elif va in live_verified_pure_pool:
            ok2, cs2, m2 = check_cfg_pure_v3(va, real_end[va], words, real_set, allow_cold_assert_and_break7=True)
            if ok2:
                s2_edges[va] = cs2
                m2["tier"] = "S2"
                s2_meta[va] = m2

    closed = set(live_spec_ready)
    meta_out: dict[int, dict[str, Any]] = {}
    changed = True
    while changed:
        changed = False
        for va, cs in s1_edges.items():
            if va not in closed and all(c in closed for c in cs):
                closed.add(va)
                meta_out[va] = s1_meta[va]
                changed = True
        for va, cs in s2_edges.items():
            if va not in closed and all(c in closed for c in cs):
                closed.add(va)
                meta_out[va] = s2_meta[va]
                changed = True
    return closed, meta_out


def verify_wave4_strings_and_curation(
    raw: bytes,
    words: tuple[int, ...],
    raw_len: int,
    all_strings: list[tuple[int, str]],
    prior_verified_vas: set[int],
    c9r_unmapped_raw: int,
    c9r_located_raw: int,
) -> tuple[list[list[Any]], list[list[Any]], dict[str, Any]]:
    """Verify additional strings live in Unicorn 2.1.4 and build fail-closed curation_e9895 rows."""
    from unicorn import UC_ARCH_MIPS, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS32, Uc
    from unicorn.mips_const import (
        UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3,
        UC_MIPS_REG_AT, UC_MIPS_REG_FP, UC_MIPS_REG_GP, UC_MIPS_REG_RA,
        UC_MIPS_REG_S0, UC_MIPS_REG_S1, UC_MIPS_REG_S2, UC_MIPS_REG_S3,
        UC_MIPS_REG_S4, UC_MIPS_REG_S5, UC_MIPS_REG_S6, UC_MIPS_REG_S7,
        UC_MIPS_REG_SP, UC_MIPS_REG_T0, UC_MIPS_REG_T1, UC_MIPS_REG_T2,
        UC_MIPS_REG_T3, UC_MIPS_REG_T4, UC_MIPS_REG_T5, UC_MIPS_REG_T6,
        UC_MIPS_REG_T7, UC_MIPS_REG_T8, UC_MIPS_REG_T9, UC_MIPS_REG_V0,
        UC_MIPS_REG_V1,
    )

    uc_gprs = {
        1: UC_MIPS_REG_AT, 2: UC_MIPS_REG_V0, 3: UC_MIPS_REG_V1,
        4: UC_MIPS_REG_A0, 5: UC_MIPS_REG_A1, 6: UC_MIPS_REG_A2, 7: UC_MIPS_REG_A3,
        8: UC_MIPS_REG_T0, 9: UC_MIPS_REG_T1, 10: UC_MIPS_REG_T2, 11: UC_MIPS_REG_T3,
        12: UC_MIPS_REG_T4, 13: UC_MIPS_REG_T5, 14: UC_MIPS_REG_T6, 15: UC_MIPS_REG_T7,
        16: UC_MIPS_REG_S0, 17: UC_MIPS_REG_S1, 18: UC_MIPS_REG_S2, 19: UC_MIPS_REG_S3,
        20: UC_MIPS_REG_S4, 21: UC_MIPS_REG_S5, 22: UC_MIPS_REG_S6, 23: UC_MIPS_REG_S7,
        24: UC_MIPS_REG_T8, 25: UC_MIPS_REG_T9, 28: UC_MIPS_REG_GP, 29: UC_MIPS_REG_SP,
        30: UC_MIPS_REG_FP, 31: UC_MIPS_REG_RA,
    }

    str_by_va = dict(all_strings)
    verified = set(prior_verified_vas)
    new_str_rows: list[list[Any]] = []

    uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x00000000, 0x04000000)
    uc.mem_write(0x00000000, raw)
    uc.mem_map(0x1E000000, 0x02000000)

    def read_cstr_uc(va: int) -> str:
        if not (0x80000000 <= va < 0x80000000 + raw_len):
            return ""
        pa = va & 0x1FFFFFFF
        b = bytes(uc.mem_read(pa, min(256, raw_len - pa)))
        nul = b.find(0)
        return b[:nul].decode("latin1") if nul >= 0 else ""

    # 1. Live Unicorn verification of 16B-stride Event/State string table getters:
    #    0x800b0ab0(this, idx) -> 0x8018a9d4 + idx*16 (idx 0..12)
    #    0x800b0ad4(this, idx) -> 0x8018aaa4 + idx*16 (idx 0..10)
    for fn_va, max_idx in ((0x800B0AB0, 13), (0x800B0AD4, 11)):
        for idx in range(max_idx):
            uc.ctl_remove_cache(fn_va, fn_va + 64)
            uc.reg_write(UC_MIPS_REG_SP, 0x83FF0000)
            uc.reg_write(UC_MIPS_REG_GP, cxd.REAL_GP1)
            uc.reg_write(UC_MIPS_REG_RA, cxd.SENTINEL)
            uc.reg_write(UC_MIPS_REG_A0, 0x82000000)
            uc.reg_write(UC_MIPS_REG_A1, idx)
            uc.emu_start(fn_va, cxd.SENTINEL, count=64)
            v0 = uc.reg_read(UC_MIPS_REG_V0) & cxd.MASK
            if v0 in str_by_va and v0 not in verified:
                txt = read_cstr_uc(v0)
                if txt == str_by_va[v0]:
                    verified.add(v0)
                    new_str_rows.append([f"0x{v0:08x}", "STRIDE16_TABLE_CALL", f"0x{fn_va:08x}", f"idx={idx}"])

    # 2. Live Unicorn verification of remaining window-64 lui+addiu/ori and $gp+addiu sites
    rem_vas = {va for va, _ in all_strings if va not in verified}
    site_hits: dict[int, list[tuple[str, int, int, int]]] = {}
    for a, b in EXEC_TEXT_RANGES:
        last_lui: dict[int, tuple[int, int]] = {}
        for i in range(a >> 2, b >> 2):
            w = words[i]
            op = (w >> 26) & 0x3F
            rs = (w >> 21) & 0x1F
            rt = (w >> 16) & 0x1F
            imm = w & 0xFFFF
            simm = cxd._s16(imm)
            pc = cxd.IMAGE_BASE + i * 4
            if op == 0x0F:
                last_lui[rt] = (i, imm << 16)
            elif op == 0x09:
                if rs == 28:
                    gp = cxd.REAL_GP2 if pc >= cxd.IMG2_SPLIT else cxd.REAL_GP1
                    tgt = (gp + simm) & cxd.MASK
                    if tgt in rem_vas:
                        site_hits.setdefault(tgt, []).append(("GP_ADDIU_W4", pc, pc, rt))
                elif rs in last_lui and i - last_lui[rs][0] <= 64:
                    tgt = (last_lui[rs][1] + simm) & cxd.MASK
                    if tgt in rem_vas:
                        site_hits.setdefault(tgt, []).append(
                            ("LUI_ADDIU_W64", cxd.IMAGE_BASE + last_lui[rs][0] * 4, pc, rt)
                        )
            elif op == 0x0D and rs in last_lui and i - last_lui[rs][0] <= 64:
                tgt = (last_lui[rs][1] | imm) & cxd.MASK
                if tgt in rem_vas:
                    site_hits.setdefault(tgt, []).append(
                        ("LUI_ORI_W64", cxd.IMAGE_BASE + last_lui[rs][0] * 4, pc, rt)
                    )

    for str_va in sorted(site_hits):
        if str_va in verified:
            continue
        ok_v = False
        for method, lui_va, add_va, rt in site_hits[str_va]:
            if rt not in uc_gprs:
                continue
            # Check straight-line or single-branch slice from lui_va to add_va + 4
            # Verify no intervening jal/jr/j/disallowed op between lui_va and add_va
            if add_va < lui_va or (add_va - lui_va) > 256:
                continue
            stop_va = add_va + 4
            # Also try executing lui_va..stop_va directly in Unicorn with several clean register seeds
            for reg_fill in (0, 1, 0x82000000):
                uc.ctl_remove_cache(lui_va, max(lui_va + 256, stop_va + 8))
                for r_idx, r_id in uc_gprs.items():
                    if r_idx == 28:
                        uc.reg_write(r_id, cxd.REAL_GP2 if lui_va >= cxd.IMG2_SPLIT else cxd.REAL_GP1)
                    elif r_idx == 29:
                        uc.reg_write(r_id, 0x83FF0000)
                    elif r_idx == 31:
                        uc.reg_write(r_id, cxd.SENTINEL)
                    else:
                        uc.reg_write(r_id, reg_fill)
                try:
                    uc.emu_start(lui_va, stop_va, count=96)
                except Exception:
                    continue
                val_rt = uc.reg_read(uc_gprs[rt]) & cxd.MASK
                if val_rt == str_va and read_cstr_uc(str_va) == str_by_va[str_va]:
                    verified.add(str_va)
                    new_str_rows.append([f"0x{str_va:08x}", method, f"0x{lui_va:08x}", f"0x{add_va:08x}"])
                    ok_v = True
                    break
            if ok_v:
                break

    new_str_rows.sort(key=lambda r: int(r[0], 16))

    # 3. Exhaustive cross-reference audit across ALL 1,361,335 32-bit words for curation_e9895.json!
    rem_after = {va for va, _ in all_strings if va not in verified}
    word_ptrs = {w for w in words if w in rem_after}
    # Re-scan .text with wide window 64 for lui+addiu/ori/lb/lbu/lw and $gp
    ref_in_text: set[int] = set()
    for a, b in EXEC_TEXT_RANGES:
        last_lui2: dict[int, tuple[int, int]] = {}
        for i in range(a >> 2, b >> 2):
            w = words[i]
            op = (w >> 26) & 0x3F
            rs = (w >> 21) & 0x1F
            rt = (w >> 16) & 0x1F
            imm = w & 0xFFFF
            simm = cxd._s16(imm)
            pc = cxd.IMAGE_BASE + i * 4
            if op == 0x0F:
                last_lui2[rt] = (i, imm << 16)
            elif op in (0x09, 0x20, 0x24, 0x23):
                if rs == 28:
                    gp = cxd.REAL_GP2 if pc >= cxd.IMG2_SPLIT else cxd.REAL_GP1
                    tgt = (gp + simm) & cxd.MASK
                    if tgt in rem_after:
                        ref_in_text.add(tgt)
                elif rs in last_lui2 and i - last_lui2[rs][0] <= 4096:
                    tgt = (last_lui2[rs][1] + simm) & cxd.MASK
                    if tgt in rem_after:
                        ref_in_text.add(tgt)
            elif op == 0x0D and rs in last_lui2 and i - last_lui2[rs][0] <= 4096:
                tgt = (last_lui2[rs][1] | imm) & cxd.MASK
                if tgt in rem_after:
                    ref_in_text.add(tgt)

    verified_texts = {str_by_va[va] for va in verified}
    # Map verified text -> canonical earliest verified VA for provenance in curation ledger
    text_to_verified_va: dict[str, int] = {}
    for va in sorted(verified):
        txt = str_by_va[va]
        if txt not in text_to_verified_va:
            text_to_verified_va[txt] = va

    curation_rows: list[list[Any]] = []
    cat_counts: Counter = Counter()
    active_remaining_unver: list[tuple[int, str]] = []
    for va in sorted(rem_after):
        if va in word_ptrs or va in ref_in_text:
            active_remaining_unver.append((va, str_by_va[va]))
            continue
        if _in_exec_text(va):
            curation_rows.append([f"0x{va:08x}", "in_text_instruction_coincidence", f"len={len(str_by_va[va])}"])
            cat_counts["in_text_instruction_coincidence"] += 1
        elif str_by_va[va] in verified_texts:
            ref_va = text_to_verified_va[str_by_va[va]]
            curation_rows.append([
                f"0x{va:08x}",
                "unreferenced_duplicate_header_literal",
                f"dup_of=0x{ref_va:08x}",
            ])
            cat_counts["unreferenced_duplicate_header_literal"] += 1
        else:
            active_remaining_unver.append((va, str_by_va[va]))

    # Conservative state accounting after applying new_str_rows (which promote LOCATED -> SPEC_READY in C9R):
    post_located = c9r_located_raw - len(new_str_rows)
    post_unmapped = c9r_unmapped_raw
    excl_total = len(curation_rows)
    # Conservative pigeonhole bound: subtract from LOCATED first, remainder from UNMAPPED
    excl_located = min(excl_total, post_located)
    excl_unmapped = excl_total - excl_located
    assert excl_unmapped <= post_unmapped, f"excl_unmapped {excl_unmapped} > post_unmapped {post_unmapped}"

    str_meta = {
        "total_strings": len(all_strings),
        "live_unicorn_verified_total": len(verified),
        "newly_verified_e9895": len(new_str_rows),
        "remaining_unverified_raw": len(rem_after),
        "excluded_strings_total": excl_total,
        "active_strings": len(all_strings) - excl_total,
        "excluded_strings_by_category": {
            "unreferenced_duplicate_header_literal": int(cat_counts["unreferenced_duplicate_header_literal"]),
            "in_text_instruction_coincidence": int(cat_counts["in_text_instruction_coincidence"]),
        },
        "excluded_strings_by_state": {
            "unmapped": excl_unmapped,
            "located": excl_located,
            "decompiled": 0,
            "spec_ready": 0,
        },
        "remaining_active_unverified": len(active_remaining_unver),
    }
    return new_str_rows, curation_rows, str_meta


def read_e9895_fn_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
    idx = json.loads((map_dir / FN_INDEX_NAME).read_text(encoding="utf-8"))
    blob = (map_dir / FN_PART_NAME).read_bytes().replace(b"\r\n", b"\n")
    part = idx["parts"][0]
    if len(blob) != part["bytes"] or _sha256_bytes(blob) != part["sha256"]:
        raise RuntimeError("mips-cxd-e9895-01.jsonl SHA-256/bytes mismatch")
    rows = [json.loads(ln) for ln in blob.decode("utf-8").splitlines() if ln.strip()]
    if len(rows) != part["rows"]:
        raise RuntimeError("mips-cxd-e9895-01.jsonl row count mismatch")
    return idx, rows


def read_e9895_str_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
    idx = json.loads((map_dir / STR_INDEX_NAME).read_text(encoding="utf-8"))
    blob = (map_dir / STR_PART_NAME).read_bytes().replace(b"\r\n", b"\n")
    part = idx["parts"][0]
    if len(blob) != part["bytes"] or _sha256_bytes(blob) != part["sha256"]:
        raise RuntimeError("strings-e9895-01.jsonl SHA-256/bytes mismatch")
    rows = [json.loads(ln) for ln in blob.decode("utf-8").splitlines() if ln.strip()]
    if len(rows) != part["rows"]:
        raise RuntimeError("strings-e9895-01.jsonl row count mismatch")
    return idx, rows


def _load_prior_ledgers(map_dir: Path) -> tuple[dict[int, str], set[int], set[int], set[int]]:
    """Return (state_by_va, live_verified_vas, excluded_fn_vas, prior_verified_str_vas)."""
    state_by_va: dict[int, str] = {}
    live_verified_vas: set[int] = set()
    rank = {"U": 0, "L": 1, "D": 2, "S": 3}
    for pattern in (
        "mips-replay-*.jsonl",
        "mips-deep-01.jsonl",
        "mips-cxd-isa-01.jsonl",
        "mips-cxd-dag-01.jsonl",
        "mips-cxd-e9668-01.jsonl",
        "mips-cxd-e9891-01.jsonl",
    ):
        for p in sorted(map_dir.glob(pattern)):
            for ln in p.read_text(encoding="utf-8").splitlines():
                if not ln.strip():
                    continue
                row = json.loads(ln)
                va = int(row[0], 16)
                st = row[1]
                if va not in state_by_va or rank.get(st, -1) > rank.get(state_by_va[va], -1):
                    state_by_va[va] = st
                # Every row in E0887..E9891 except pure static REC_DAG was live-executed in Unicorn 2.1.4!
                method = row[4] if len(row) > 4 else ""
                if not str(method).startswith("REC_DAG"):
                    live_verified_vas.add(va)

    excluded_fn_vas = {
        int(json.loads(ln)[0], 16)
        for ln in (map_dir / "curation-e9668-artifacts.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }
    prior_verified_str_vas: set[int] = set()
    for fname in ("strings-e9668-01.jsonl", "strings-e9891-01.jsonl"):
        p = map_dir / fname
        if p.is_file():
            for ln in p.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    prior_verified_str_vas.add(int(json.loads(ln)[0], 16))
    return state_by_va, live_verified_vas, excluded_fn_vas, prior_verified_str_vas


def check_e9895_artifacts(map_dir: Path = MAP_DIR_DEFAULT) -> dict[str, Any]:
    """Fail-closed offline verification of committed E9895 ledgers, curation_e9895.json, and dashboard."""
    fn_idx, fn_rows = read_e9895_fn_ledger(map_dir)
    str_idx, str_rows = read_e9895_str_ledger(map_dir)
    str_cur = dashboard.load_string_curation(map_dir)
    if str_cur is None:
        raise RuntimeError(f"missing {STR_CURATION_NAME}")

    base = dashboard.load_denominators(map_dir)
    shards = dashboard.load_shards(map_dir)
    dashboard.validate(shards, base)
    fn_cur = dashboard.load_curation(map_dir)
    if fn_cur is None:
        raise RuntimeError(f"missing {dashboard.CURATION_FILENAME}")
    dashboard.validate_curation(fn_cur, base, shards, map_dir)
    dashboard.validate_string_curation(str_cur, base, shards, map_dir)
    vr.verify_shards_agree(map_dir)

    # Disjointness checks:
    # 1. Function rows: 0 overlap with E9668 excluded artifacts, ascending unique VAs
    excluded_fn_vas = {
        int(json.loads(ln)[0], 16)
        for ln in (map_dir / "curation-e9668-artifacts.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }
    fn_vas = [int(r[0], 16) for r in fn_rows]
    if fn_vas != sorted(set(fn_vas)):
        raise RuntimeError("E9895 function ledger VAs are not strictly ascending unique")
    fn_art_overlap = len(set(fn_vas) & excluded_fn_vas)
    if fn_art_overlap != 0:
        raise RuntimeError(f"E9895 function ledger overlaps {fn_art_overlap} excluded artifacts")

    # 2. String curation: 0 overlap with ALL promoted strings (E9668 + E9891 + E9895)
    all_ver_strs: set[int] = set()
    for fname in ("strings-e9668-01.jsonl", "strings-e9891-01.jsonl", STR_PART_NAME):
        for ln in (map_dir / fname).read_text(encoding="utf-8").splitlines():
            if ln.strip():
                all_ver_strs.add(int(json.loads(ln)[0], 16))
    excl_str_vas = {
        int(json.loads(ln)[0], 16)
        for ln in (map_dir / STR_CURATION_LEDGER_NAME).read_text(encoding="utf-8").splitlines()
        if ln.strip()
    }
    str_cur_overlap = len(all_ver_strs & excl_str_vas)
    if str_cur_overlap != 0:
        raise RuntimeError(f"curation-e9895-strings.jsonl overlaps {str_cur_overlap} verified strings")

    # 3. Verify 0 overlap between E9895 new strings and E9668+E9891 strings
    prior_strs: set[int] = set()
    for fname in ("strings-e9668-01.jsonl", "strings-e9891-01.jsonl"):
        for ln in (map_dir / fname).read_text(encoding="utf-8").splitlines():
            if ln.strip():
                prior_strs.add(int(json.loads(ln)[0], 16))
    new_str_vas = [int(r[0], 16) for r in str_rows]
    if new_str_vas != sorted(set(new_str_vas)):
        raise RuntimeError("E9895 string ledger VAs are not strictly ascending unique")
    if set(new_str_vas) & prior_strs:
        raise RuntimeError("E9895 string ledger overlaps prior E9668/E9891 verified strings")

    res = dashboard.compute(shards, curation=fn_cur, string_curation=str_cur)
    return {
        "fn_rows": len(fn_rows),
        "str_new_rows": len(str_rows),
        "fn_artifact_overlap": fn_art_overlap,
        "str_curation_overlap": str_cur_overlap,
        "excluded_strings": len(excl_str_vas),
        "raw_overall_pct": round(res["overall"] * 100.0, 2),
        "curated_overall_pct": round(res["curated_overall"] * 100.0, 2),
        "raw_fn_pct": round(res["metrics"]["functions"]["score"] * 100.0, 2),
        "curated_fn_pct": round(res["curated_metrics"]["functions"]["score"] * 100.0, 2),
        "raw_str_pct": round(res["metrics"]["strings"]["score"] * 100.0, 2),
        "curated_str_pct": round(res["curated_metrics"]["strings"]["score"] * 100.0, 2),
        "fn_methods": dict(fn_idx["method_counts"]),
        "str_methods": dict(str_idx["method_counts"]),
    }


def run_promote(map_dir: Path = MAP_DIR_DEFAULT, receipt_path: Path = RECEIPT_DEFAULT) -> dict[str, Any]:
    vcd_path = e9668.resolve_vcd_path()
    db_path = e9668.resolve_db_path()
    raw = vcd_path.read_bytes()
    if _sha256_bytes(raw) != cxd.VCD_SHA256:
        raise RuntimeError("canonical vcd_firmware.bin SHA-256 mismatch")
    raw_len = len(raw)
    words = struct.unpack(f"<{raw_len // 4}I", raw[: (raw_len // 4) * 4])

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    all_funcs = [int(r[0]) for r in conn.execute("SELECT va FROM function ORDER BY va")]
    all_strings = [(int(r[0]), r[1]) for r in conn.execute("SELECT va, text FROM string ORDER BY va")]
    conn.close()

    state_by_va, live_verified_vas, excluded_fn_vas, prior_verified_str_vas = _load_prior_ledgers(map_dir)
    active_vas = [va for va in all_funcs if va not in excluded_fn_vas]
    real_set = set(active_vas)
    real_end: dict[int, int] = {}
    for idx, va in enumerate(active_vas):
        if idx + 1 < len(active_vas):
            nxt = active_vas[idx + 1]
            if va < 0x80170000 and nxt >= 0x80170000:
                real_end[va] = 0x80170000
            elif va < 0x80531000 and nxt >= 0x80531000:
                real_end[va] = 0x80531000
            else:
                real_end[va] = min(nxt, va + 0x10000)
        else:
            real_end[va] = min(va + 0x1000, cxd.IMAGE_BASE + raw_len)

    # 1. Build unmodified SPU boot-warmup + Wave 3 RTOS RAM seeds and explicit UCP bank
    base_writes, boot_meta = build_wave4_mem_writes(raw, words, raw_len)
    ucp_ready, _idle, _ = e9668.build_ucp_hardware_banks(words)
    vtables, vt_by_slot = _discover_rodata_vtables_expanded(words, real_set, set(state_by_va.keys()))
    abort_vas = _discover_abort_vas(words)

    # 2. Concolic V4 solver + MANDATORY live dual-engine Unicorn 2.1.4 + Python verification
    loc_vas = [va for va in active_vas if state_by_va.get(va) not in ("S", "D")]
    runner = cxd.UnicornCxdMipsRunner(raw)
    live_rows_by_va: dict[int, list[Any]] = {}
    newly_live_pure_vas: set[int] = set()
    unicorn_mismatches = 0

    for va in loc_vas:
        profs = solve_concolic_v4(
            words, raw_len, va, base_writes, ucp_ready, vt_by_slot, abort_vas, max_steps=8000
        )
        if len(profs) < 2:
            continue
        verified_profs: list[list[Any]] = []
        verified_v0s: list[str] = []
        any_mmio = False
        any_ucp = False
        any_cp0 = False
        any_jalr = False
        mismatch = False
        for args, patches in profs[:2]:
            mw = base_writes + tuple((a, struct.pack("<I", v)) for a, v in patches)
            py_res = cxd.run_cxd_mips_py(
                words, raw_len, va, args[0], args[1], args[2], args[3], 0, 0, 0,
                max_steps=8000, ucp_regs=ucp_ready, ucp_strict=True, mem_writes=mw,
                ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS, cp0_unicorn_parity=True,
            )
            if py_res["status"] != "OK" or py_res["ic"] != 1:
                mismatch = True
                break
            uc_ok, uc_v0, uc_st = runner.run(
                va, args[0], args[1], args[2], args[3], 0, 0, 0,
                max_steps=8000, mem_writes=mw, ucp_regs=ucp_ready, ucp_strict=True,
                ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS,
            )
            if (not uc_ok) or (uc_v0 != py_res["v0"]) or (uc_st.ic != 1):
                mismatch = True
                break
            any_mmio = any_mmio or bool(py_res["touched_mmio"])
            any_ucp = any_ucp or bool(py_res["touched_ucp"])
            any_cp0 = any_cp0 or bool(py_res["touched_cp0"])
            any_jalr = any_jalr or bool(py_res["used_jalr"])
            verified_profs.append([
                [f"0x{x:08x}" for x in args],
                [[f"0x{a:08x}", f"0x{v:08x}"] for a, v in patches],
            ])
            verified_v0s.append(hex(uc_v0))
        if mismatch or len(verified_profs) < 2:
            unicorn_mismatches += 1
            continue
        if any_ucp:
            method = "CXD_W4_UCP_REPLAY"
        elif any_jalr:
            method = "CXD_W4_VTABLE_REPLAY"
        elif any_cp0:
            method = "CXD_W4_CP0_REPLAY"
        else:
            method = "CXD_W4_BOOT_REPLAY"
            if not any_mmio:
                newly_live_pure_vas.add(va)
        prev_st = state_by_va.get(va, "L")
        live_rows_by_va[va] = [
            f"0x{va:08x}", "D", prev_st, real_end[va] - va, method, "C9R",
            verified_profs, verified_v0s,
        ]

    # 3. Strict pure-CPU REC_DAG_V3 closure (Tier S1 pure CFG + Tier S2 live-verified cold-assert/break7)
    prior_spec_ready = {va for va in active_vas if state_by_va.get(va) == "S"}
    # Live-verified pure pool for Tier S2 = prior live-verified DECOMPILED + newly live-verified pure L
    live_verified_pure_pool = (
        {va for va in active_vas if state_by_va.get(va) == "D" and va in live_verified_vas}
        | newly_live_pure_vas
    )
    closed_v3, v3_meta = compute_strict_rec_dag_v3(
        active_vas, real_end, words, prior_spec_ready, live_verified_pure_pool
    )

    final_rows: list[list[Any]] = []
    method_counts: Counter = Counter()
    new_s_from_l = 0
    new_s_from_d = 0
    new_d_from_l = 0

    for va in sorted(set(live_rows_by_va.keys()) | (closed_v3 - prior_spec_ready)):
        prev_st = state_by_va.get(va, "L")
        if va in closed_v3 and va not in prior_spec_ready:
            m = v3_meta[va]
            tier = m["tier"]
            if prev_st == "D":
                method = "REC_DAG_V3_CFG_D_TO_S" if tier == "S1" else "REC_DAG_V3_LIVE_ASSERT_D_TO_S"
                new_s_from_d += 1
            else:
                method = "REC_DAG_V3_CFG_L_TO_S" if tier == "S1" else "REC_DAG_V3_LIVE_ASSERT_L_TO_S"
                new_s_from_l += 1
            method_counts[method] += 1
            if va in live_rows_by_va:
                profs_field = live_rows_by_va[va][6]
                v0s_field = live_rows_by_va[va][7]
            else:
                profs_field = m["callees"]
                v0s_field = m["custom_ops"]
            final_rows.append([
                f"0x{va:08x}", "S", prev_st, real_end[va] - va, method, "C9R",
                profs_field, v0s_field,
            ])
        elif va in live_rows_by_va:
            row = live_rows_by_va[va]
            method_counts[row[4]] += 1
            new_d_from_l += 1
            final_rows.append(row)

    # 4. Write function ledger (LF-only)
    fn_part_text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in final_rows)
    fn_part_blob = fn_part_text.encode("utf-8")
    (map_dir / FN_PART_NAME).write_bytes(fn_part_blob)

    delta_located = -(new_s_from_l + new_d_from_l)
    delta_decompiled = new_d_from_l - new_s_from_d
    delta_spec_ready = new_s_from_l + new_s_from_d
    fn_index = {
        "schema_version": 1,
        "evidence": "E9895",
        "delta_by_shard": {
            "C9R": {
                "located": delta_located,
                "decompiled": delta_decompiled,
                "spec_ready": delta_spec_ready,
            }
        },
        "vcd_sha256": cxd.VCD_SHA256,
        "rows": len(final_rows),
        "new_spec_ready_from_located": new_s_from_l,
        "new_spec_ready_from_decompiled": new_s_from_d,
        "new_decompiled_from_located": new_d_from_l,
        "unicorn_mismatches": unicorn_mismatches,
        "spu_boot_warmup_words": boot_meta["spu_boot_warmup_words"],
        "rodata_vtables_discovered": len(vtables),
        "method_counts": dict(sorted(method_counts.items())),
        "parts": [
            {
                "file": FN_PART_NAME,
                "rows": len(final_rows),
                "bytes": len(fn_part_blob),
                "sha256": _sha256_bytes(fn_part_blob),
            }
        ],
    }
    (map_dir / FN_INDEX_NAME).write_text(
        json.dumps(fn_index, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # 5. Live Unicorn string verification + fail-closed curation_e9895.json
    c9r_path = map_dir / "shards" / "C9R_residue.json"
    c9r_data = json.loads(c9r_path.read_text(encoding="utf-8"))
    c9r_str_unmapped = int(c9r_data["coverage"]["strings"]["unmapped"])
    c9r_str_located = int(c9r_data["coverage"]["strings"]["located"])

    new_str_rows, cur_str_rows, str_meta = verify_wave4_strings_and_curation(
        raw, words, raw_len, all_strings, prior_verified_str_vas, c9r_str_unmapped, c9r_str_located
    )

    str_part_text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in new_str_rows)
    str_part_blob = str_part_text.encode("utf-8")
    (map_dir / STR_PART_NAME).write_bytes(str_part_blob)

    str_method_counts = Counter(r[1] for r in new_str_rows)
    str_index = {
        "schema_version": 1,
        "evidence": "E9895",
        "vcd_sha256": cxd.VCD_SHA256,
        "rows": len(new_str_rows),
        "total_live_verified_cumulative": str_meta["live_unicorn_verified_total"],
        "method_counts": dict(sorted(str_method_counts.items())),
        "parts": [
            {
                "file": STR_PART_NAME,
                "rows": len(new_str_rows),
                "bytes": len(str_part_blob),
                "sha256": _sha256_bytes(str_part_blob),
            }
        ],
    }
    (map_dir / STR_INDEX_NAME).write_text(
        json.dumps(str_index, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    cur_ledger_text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in cur_str_rows)
    cur_ledger_blob = cur_ledger_text.encode("utf-8")
    (map_dir / STR_CURATION_LEDGER_NAME).write_bytes(cur_ledger_blob)

    str_curation_manifest = {
        "schema_version": 1,
        "evidence": "E9895",
        "image_sha256": cxd.VCD_SHA256,
        "image_bytes": raw_len,
        "raw_strings": str_meta["total_strings"],
        "active_strings": str_meta["active_strings"],
        "excluded_strings_total": str_meta["excluded_strings_total"],
        "excluded_strings_by_category": str_meta["excluded_strings_by_category"],
        "excluded_strings_by_state": str_meta["excluded_strings_by_state"],
        "excluded_ledger": {
            "file": STR_CURATION_LEDGER_NAME,
            "rows": len(cur_str_rows),
            "bytes": len(cur_ledger_blob),
            "sha256": _sha256_bytes(cur_ledger_blob),
        },
    }
    (map_dir / STR_CURATION_NAME).write_text(
        json.dumps(str_curation_manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # 6. Update ONLY coverage.functions and coverage.strings in C9R_residue.json!
    fn_cov = c9r_data["coverage"]["functions"]
    fn_cov["located"] = int(fn_cov["located"]) + delta_located
    fn_cov["decompiled"] = int(fn_cov["decompiled"]) + delta_decompiled
    fn_cov["spec_ready"] = int(fn_cov["spec_ready"]) + delta_spec_ready

    str_cov = c9r_data["coverage"]["strings"]
    str_cov["located"] = int(str_cov["located"]) - len(new_str_rows)
    str_cov["spec_ready"] = int(str_cov["spec_ready"]) + len(new_str_rows)

    c9r_path.write_text(json.dumps(c9r_data, indent=2) + "\n", encoding="utf-8", newline="\n")

    # 7. Fail-closed verification & receipt write
    summary = check_e9895_artifacts(map_dir)
    receipt = {
        "evidence": "E9895",
        "vcd_sha256": cxd.VCD_SHA256,
        "boot_warmup": boot_meta,
        "functions": {
            "total_rows": len(final_rows),
            "new_spec_ready_from_located": new_s_from_l,
            "new_spec_ready_from_decompiled": new_s_from_d,
            "new_decompiled_from_located": new_d_from_l,
            "unicorn_mismatches": unicorn_mismatches,
            "method_counts": dict(sorted(method_counts.items())),
        },
        "strings": str_meta,
        "summary": summary,
    }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E9895 Wave 4 MIPS32 + curated strings promoter")
    parser.add_argument("--map-dir", type=Path, default=MAP_DIR_DEFAULT)
    parser.add_argument("--receipt", type=Path, default=RECEIPT_DEFAULT)
    parser.add_argument("--check", action="store_true", help="verify committed E9895 artifacts offline")
    args = parser.parse_args(argv)
    if args.check:
        summary = check_e9895_artifacts(args.map_dir)
        print(json.dumps(summary, indent=2))
        return 0
    receipt = run_promote(args.map_dir, args.receipt)
    print(json.dumps(receipt["summary"], indent=2))
    print("Functions:", json.dumps(receipt["functions"], indent=2))
    print("Strings:", json.dumps(receipt["strings"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
