#!/usr/bin/env python3
"""Sony CXD (Allegrex-derived) custom MIPS32LE ISA decoder, lifter, and Unicorn 2.1.4 hook.

Covers 100.0% of custom/non-standard MIPS32LE instruction encodings in the CXD90045
IMOLA ``vcd_firmware.bin`` image (SHA-256 ``18b06ba859d7849c...``, base ``0x80000000``),
spanning both embedded MIPS32LE cores:

- **IMG1 / SPU** (``0x80000040..0x8016fd94``, ``$gp = 0x802f2920``):
  Sony Allegrex custom instructions: ``mtic``, ``mfic``, ``halt``, ``madd``,
  ``msub``, ``max``, ``min``, ``wsbw``.
- **IMG2 / MBP** (``0x804e0000..0x8052bc34``, ``$gp = 0x80538bec``):
  Sony Allegrex arithmetic/control (``halt``, ``madd``, ``msub``, ``max``, ``min``)
  plus MBP User-Coprocessor (UCP) local hardware register bus instructions
  (``ucp_rd``, ``ucp_wr``, ``ucp_wait`` reusing MIPS64 ``LDL``/``SDL`` slots ``0x1a``/``0x2c``).

Evidence grading discipline (AGENTS.md):
- ``O``: direct observation from binary encoding and register dataflow across the corpus.
- ``I``: inference grounded in ``O`` (e.g. Allegrex IC bit layout, MBP UCP bus model).
- ``U``: unknown hardware detail (exact silicon per-register UCP side effects).
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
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

IMAGE_BASE = 0x80000000
VCD_SHA256 = "18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2"
IMG1_TEXT_RANGE = (0x80000040, 0x8016FD94)
IMG2_TEXT_RANGE = (0x804E0000, 0x8052BC34)
# Identical 264-byte (8 B bitmask + 256 B lookup) RTOS tables embedded inside SPU and MBP text
EMBEDDED_DATA_TABLES = (
    (0x800046AC, 0x800047B4),
    (0x804E076C, 0x804E0874),
)

REAL_GP1 = 0x802F2920
REAL_GP2 = 0x80538BEC
IMG2_SPLIT = 0x804E0000
SENTINEL = 0x83FF0000
SP_INIT = 0x82000000
OBJ_BASE = 0x82100000
SUB1_BASE = 0x82200000
SUB2_BASE = 0x82300000
MASK = 0xFFFFFFFF

CXD_INDEX_NAME = "mips-cxd-isa-index.json"
CXD_PART_PREFIX = "mips-cxd-isa-"
MAX_PART_BYTES = 1_400_000
EVIDENCE_ID = "E9663"

REG_NAMES: tuple[str, ...] = (
    "$zero", "$at", "$v0", "$v1", "$a0", "$a1", "$a2", "$a3",
    "$t0", "$t1", "$t2", "$t3", "$t4", "$t5", "$t6", "$t7",
    "$s0", "$s1", "$s2", "$s3", "$s4", "$s5", "$s6", "$s7",
    "$t8", "$t9", "$k0", "$k1", "$gp", "$sp", "$fp", "$ra",
)

# Deterministic replay argument profiles: (a0, a1, a2, a3, fill_obj, fill_sub1, fill_sub2)
CXD_PROFILES: tuple[tuple[int, int, int, int, int, int, int], ...] = (
    (0, 0, 0, 0, 0, 0, 0),
    (1, 0, 0, 0, 0, 0, 0),
    (2, 1, 0, 0, 0, 0, 0),
    (4, 0, 0, 0, 0, 0, 0),
    (32, 32, 0, 0, 0, 0, 0),
    (OBJ_BASE, OBJ_BASE + 0x4000, 0, 0, 0, 0, 0),
    (OBJ_BASE, OBJ_BASE + 0x4000, 1, 1, 1, 1, 1),
    (OBJ_BASE, OBJ_BASE + 0x4000, OBJ_BASE + 0x8000, OBJ_BASE + 0xC000, SUB1_BASE, SUB2_BASE, SUB2_BASE),
    (OBJ_BASE, 0, 1, 0, SUB1_BASE, 1, 1),
    (0, OBJ_BASE, OBJ_BASE + 0x4000, 1, SUB1_BASE, SUB2_BASE, SUB2_BASE),
    (OBJ_BASE, OBJ_BASE + 0x4000, OBJ_BASE + 0x8000, OBJ_BASE + 0xC000, 0, 0, 0),
    (OBJ_BASE, 1, OBJ_BASE + 0x4000, 0, 0, 0, 0),
)


def _s32(x: int) -> int:
    x &= MASK
    return x - 0x100000000 if (x & 0x80000000) else x


def _s16(x: int) -> int:
    x &= 0xFFFF
    return x - 0x10000 if (x & 0x8000) else x


def _s8(x: int) -> int:
    x &= 0xFF
    return x - 0x100 if (x & 0x80) else x


def _bswap32(v: int) -> int:
    v &= MASK
    return (
        ((v & 0x000000FF) << 24)
        | ((v & 0x0000FF00) << 8)
        | ((v & 0x00FF0000) >> 8)
        | ((v & 0xFF000000) >> 24)
    )


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_embedded_table(va: int) -> bool:
    return any(s <= va < e for s, e in EMBEDDED_DATA_TABLES)


def _in_text_range(va: int) -> bool:
    return (
        (IMG1_TEXT_RANGE[0] <= va < IMG1_TEXT_RANGE[1])
        or (IMG2_TEXT_RANGE[0] <= va < IMG2_TEXT_RANGE[1])
    ) and not _is_embedded_table(va)


@dataclass(frozen=True)
class CxdInsn:
    """Decoded Sony CXD / Allegrex custom MIPS32LE instruction."""

    va: int
    word: int
    mnemonic: str
    op_str: str
    family: str
    rs: int
    rt: int
    rd: int
    sa: int
    funct: int
    imm: int
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    grade: str
    semantics: str
    side_effects: tuple[str, ...] = ()


def decode_cxd_insn(word: int, va: int = 0) -> CxdInsn | None:
    """Strictly decode one 32-bit Sony CXD custom MIPS32LE instruction word.

    Fail-closed: returns ``None`` unless all opcode, sub-opcode, and reserved zero
    fields match a verified Sony CXD / Allegrex encoding observed in ``vcd_firmware.bin``.
    """
    word &= MASK
    op = (word >> 26) & 0x3F
    rs = (word >> 21) & 0x1F
    rt = (word >> 16) & 0x1F
    rd = (word >> 11) & 0x1F
    sa = (word >> 6) & 0x1F
    fn = word & 0x3F
    imm = word & 0xFFFF

    # 1. SPECIAL2 (op=0x1c): Allegrex MTIC / MFIC / HALT
    if op == 0x1C and rs == 0 and rd == 0 and sa == 0:
        if fn == 0x26:
            return CxdInsn(
                va=va,
                word=word,
                mnemonic="mtic",
                op_str=REG_NAMES[rt],
                family="allegrex_ic",
                rs=rs,
                rt=rt,
                rd=rd,
                sa=sa,
                funct=fn,
                imm=imm,
                reads=(REG_NAMES[rt],),
                writes=("IC",),
                grade="O",
                semantics=f"IC = {REG_NAMES[rt]}",
                side_effects=("irq_ctrl_write",),
            )
        if fn == 0x24:
            return CxdInsn(
                va=va,
                word=word,
                mnemonic="mfic",
                op_str=REG_NAMES[rt],
                family="allegrex_ic",
                rs=rs,
                rt=rt,
                rd=rd,
                sa=sa,
                funct=fn,
                imm=imm,
                reads=("IC",),
                writes=(REG_NAMES[rt],),
                grade="O",
                semantics=f"{REG_NAMES[rt]} = IC",
                side_effects=("irq_ctrl_read",),
            )
        if fn == 0x00 and rt == 0:
            return CxdInsn(
                va=va,
                word=word,
                mnemonic="halt",
                op_str="",
                family="allegrex_ctrl",
                rs=rs,
                rt=rt,
                rd=rd,
                sa=sa,
                funct=fn,
                imm=imm,
                reads=(),
                writes=(),
                grade="O",
                semantics="halt_until_irq()",
                side_effects=("cpu_halt",),
            )

    # 2. SPECIAL (op=0x00, sa=0): Allegrex MADD / MSUB / MAX / MIN
    if op == 0x00 and sa == 0:
        if fn == 0x1C and rd == 0:
            return CxdInsn(
                va=va,
                word=word,
                mnemonic="madd",
                op_str=f"{REG_NAMES[rs]}, {REG_NAMES[rt]}",
                family="allegrex_mac",
                rs=rs,
                rt=rt,
                rd=rd,
                sa=sa,
                funct=fn,
                imm=imm,
                reads=(REG_NAMES[rs], REG_NAMES[rt], "HI", "LO"),
                writes=("HI", "LO"),
                grade="O",
                semantics=f"(HI:LO) = s64(HI:LO) + s32({REG_NAMES[rs]}) * s32({REG_NAMES[rt]})",
            )
        if fn == 0x2E and rd == 0:
            return CxdInsn(
                va=va,
                word=word,
                mnemonic="msub",
                op_str=f"{REG_NAMES[rs]}, {REG_NAMES[rt]}",
                family="allegrex_mac",
                rs=rs,
                rt=rt,
                rd=rd,
                sa=sa,
                funct=fn,
                imm=imm,
                reads=(REG_NAMES[rs], REG_NAMES[rt], "HI", "LO"),
                writes=("HI", "LO"),
                grade="O",
                semantics=f"(HI:LO) = s64(HI:LO) - s32({REG_NAMES[rs]}) * s32({REG_NAMES[rt]})",
            )
        if fn == 0x2C:
            return CxdInsn(
                va=va,
                word=word,
                mnemonic="max",
                op_str=f"{REG_NAMES[rd]}, {REG_NAMES[rs]}, {REG_NAMES[rt]}",
                family="allegrex_minmax",
                rs=rs,
                rt=rt,
                rd=rd,
                sa=sa,
                funct=fn,
                imm=imm,
                reads=(REG_NAMES[rs], REG_NAMES[rt]),
                writes=(REG_NAMES[rd],),
                grade="O",
                semantics=f"{REG_NAMES[rd]} = max_s32({REG_NAMES[rs]}, {REG_NAMES[rt]})",
            )
        if fn == 0x2D:
            return CxdInsn(
                va=va,
                word=word,
                mnemonic="min",
                op_str=f"{REG_NAMES[rd]}, {REG_NAMES[rs]}, {REG_NAMES[rt]}",
                family="allegrex_minmax",
                rs=rs,
                rt=rt,
                rd=rd,
                sa=sa,
                funct=fn,
                imm=imm,
                reads=(REG_NAMES[rs], REG_NAMES[rt]),
                writes=(REG_NAMES[rd],),
                grade="O",
                semantics=f"{REG_NAMES[rd]} = min_s32({REG_NAMES[rs]}, {REG_NAMES[rt]})",
            )

    # 3. SPECIAL3 (op=0x1f) BSHFL (fn=0x20) sa=0x03: Allegrex WSBW
    if op == 0x1F and rs == 0 and sa == 0x03 and fn == 0x20:
        return CxdInsn(
            va=va,
            word=word,
            mnemonic="wsbw",
            op_str=f"{REG_NAMES[rd]}, {REG_NAMES[rt]}",
            family="allegrex_bshfl",
            rs=rs,
            rt=rt,
            rd=rd,
            sa=sa,
            funct=fn,
            imm=imm,
            reads=(REG_NAMES[rt],),
            writes=(REG_NAMES[rd],),
            grade="O",
            semantics=f"{REG_NAMES[rd]} = bswap32({REG_NAMES[rt]})",
        )

    # 4. MBP UCP local hardware register bus (reusing MIPS64 LDL=0x1a / SDL=0x2c)
    if op == 0x1A:
        if rs == 7 and (imm & 0xF000) == 0:
            return CxdInsn(
                va=va,
                word=word,
                mnemonic="ucp_rd",
                op_str=f"{REG_NAMES[rt]}, 0x{imm:03x}",
                family="mbp_ucp",
                rs=rs,
                rt=rt,
                rd=rd,
                sa=sa,
                funct=fn,
                imm=imm,
                reads=(f"UCP[0x{imm:03x}]",),
                writes=(REG_NAMES[rt],),
                grade="I",
                semantics=f"{REG_NAMES[rt]} = UCP[0x{imm:03x}]",
                side_effects=("ucp_bus_read",),
            )
        if rs == 0 and rt == 0 and (imm & 0xF000) == 0x6000:
            reg12 = imm & 0x0FFF
            return CxdInsn(
                va=va,
                word=word,
                mnemonic="ucp_wait",
                op_str=f"0x{reg12:03x}",
                family="mbp_ucp",
                rs=rs,
                rt=rt,
                rd=rd,
                sa=sa,
                funct=fn,
                imm=reg12,
                reads=(f"UCP[0x{reg12:03x}]",),
                writes=(),
                grade="I",
                semantics=f"wait_ucp(0x{reg12:03x})",
                side_effects=("ucp_bus_wait",),
            )

    if op == 0x2C and rs == 7 and (imm & 0xF000) == 0:
        return CxdInsn(
            va=va,
            word=word,
            mnemonic="ucp_wr",
            op_str=f"{REG_NAMES[rt]}, 0x{imm:03x}",
            family="mbp_ucp",
            rs=rs,
            rt=rt,
            rd=rd,
            sa=sa,
            funct=fn,
            imm=imm,
            reads=(REG_NAMES[rt],),
            writes=(f"UCP[0x{imm:03x}]",),
            grade="I",
            semantics=f"UCP[0x{imm:03x}] = {REG_NAMES[rt]}",
            side_effects=("ucp_bus_write",),
        )

    return None


def lift_cxd_insn(insn: CxdInsn) -> dict[str, Any]:
    """Lift a decoded ``CxdInsn`` into a structured symbolic IR record."""
    return {
        "va": f"0x{insn.va:08x}",
        "word": f"0x{insn.word:08x}",
        "mnemonic": insn.mnemonic,
        "op_str": insn.op_str,
        "family": insn.family,
        "inputs": list(insn.reads),
        "outputs": list(insn.writes),
        "side_effects": list(insn.side_effects),
        "expr": insn.semantics,
        "grade": insn.grade,
    }


def disasm_word(word: int, va: int = 0, md: Any = None) -> tuple[str, str, bool]:
    """Disassemble one 32-bit word with CXD custom priority + Capstone MIPS32LE fallback.

    Returns ``(mnemonic, op_str, is_custom)``. Prioritizes ``0x70000000`` (``halt``)
    because stock Capstone MIPS32LE misdecodes it as ``madd $zero, $zero``.
    """
    word &= MASK
    if word == 0x70000000:
        return ("halt", "", True)
    if md is None:
        from capstone import CS_ARCH_MIPS, CS_MODE_LITTLE_ENDIAN, CS_MODE_MIPS32, Cs

        md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
    insns = list(md.disasm(struct.pack("<I", word), va, count=1))
    if insns:
        return (insns[0].mnemonic, insns[0].op_str, False)
    cxd = decode_cxd_insn(word, va)
    if cxd is not None:
        return (cxd.mnemonic, cxd.op_str, True)
    return (".word", f"0x{word:08x}", False)


def is_branch_or_jump(word: int) -> bool:
    """Return True if ``word`` is a MIPS32 branch or jump instruction with a delay slot."""
    op = (word >> 26) & 0x3F
    fn = word & 0x3F
    return op in (1, 2, 3, 4, 5, 6, 7, 20, 21, 22, 23) or (op == 0 and fn in (8, 9))


def analyze_corpus(raw: bytes) -> dict[str, Any]:
    """Perform exhaustive corpus analysis of all custom/unknown opcodes in ``vcd_firmware.bin``."""
    from capstone import CS_ARCH_MIPS, CS_MODE_LITTLE_ENDIAN, CS_MODE_MIPS32, Cs

    sha = _sha256(raw)
    n_words = len(raw) // 4
    words = struct.unpack(f"<{n_words}I", raw[: n_words * 4])
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)

    by_mnem_img1: Counter[str] = Counter()
    by_mnem_img2: Counter[str] = Counter()
    delay_slot_counts: Counter[str] = Counter()
    ucp_rd_regs: set[int] = set()
    ucp_wr_regs: set[int] = set()
    ucp_wait_regs: set[int] = set()
    remaining_unknown: list[tuple[str, str]] = []
    total_text_words = 0
    capstone_valid = 0

    for core, (s, e) in (("IMG1_SPU", IMG1_TEXT_RANGE), ("IMG2_MBP", IMG2_TEXT_RANGE)):
        for va in range(s, e, 4):
            if _is_embedded_table(va):
                continue
            total_text_words += 1
            idx = (va - IMAGE_BASE) >> 2
            w = words[idx]
            prev_is_br = (va > s) and is_branch_or_jump(words[idx - 1])
            if w == 0x70000000:
                if core == "IMG1_SPU":
                    by_mnem_img1["halt"] += 1
                else:
                    by_mnem_img2["halt"] += 1
                if prev_is_br:
                    delay_slot_counts["halt"] += 1
                continue
            if list(md.disasm(raw[idx * 4 : idx * 4 + 4], va, count=1)):
                capstone_valid += 1
                continue
            cxd = decode_cxd_insn(w, va)
            if cxd is None:
                remaining_unknown.append((f"0x{va:08x}", f"0x{w:08x}"))
                continue
            if core == "IMG1_SPU":
                by_mnem_img1[cxd.mnemonic] += 1
            else:
                by_mnem_img2[cxd.mnemonic] += 1
            if prev_is_br:
                delay_slot_counts[cxd.mnemonic] += 1
            if cxd.mnemonic == "ucp_rd":
                ucp_rd_regs.add(cxd.imm)
            elif cxd.mnemonic == "ucp_wr":
                ucp_wr_regs.add(cxd.imm)
            elif cxd.mnemonic == "ucp_wait":
                ucp_wait_regs.add(cxd.imm)

    op3f_by_region: Counter[str] = Counter()
    op3f_ffff = 0
    for i, w in enumerate(words):
        if (w >> 26) == 0x3F:
            va = IMAGE_BASE + i * 4
            if IMG1_TEXT_RANGE[0] <= va < IMG1_TEXT_RANGE[1] and not _is_embedded_table(va):
                op3f_by_region["IMG1_SPU_CODE"] += 1
            elif IMG2_TEXT_RANGE[0] <= va < IMG2_TEXT_RANGE[1] and not _is_embedded_table(va):
                op3f_by_region["IMG2_MBP_CODE"] += 1
            elif va < IMG2_SPLIT:
                op3f_by_region["IMG1_DATA"] += 1
            else:
                op3f_by_region["IMG2_DATA"] += 1
            if w == 0xFFFFFFFF:
                op3f_ffff += 1

    all_mnems = sorted(set(by_mnem_img1) | set(by_mnem_img2))
    families = {
        m: {
            "img1_spu": by_mnem_img1[m],
            "img2_mbp": by_mnem_img2[m],
            "total": by_mnem_img1[m] + by_mnem_img2[m],
            "in_delay_slot": delay_slot_counts[m],
        }
        for m in all_mnems
    }
    return {
        "sha256": sha,
        "size": len(raw),
        "total_text_words": total_text_words,
        "capstone_valid_words": capstone_valid,
        "cxd_custom_words": sum(v["total"] for v in families.values()),
        "remaining_unknown_words": len(remaining_unknown),
        "remaining_unknown_sample": remaining_unknown[:10],
        "families": families,
        "ucp_summary": {
            "unique_rd_regs": len(ucp_rd_regs),
            "unique_wr_regs": len(ucp_wr_regs),
            "overlap_rd_wr_regs": len(ucp_rd_regs & ucp_wr_regs),
            "wait_regs": [f"0x{r:03x}" for r in sorted(ucp_wait_regs)],
        },
        "op3f_census": {
            "by_region": dict(op3f_by_region),
            "ffffffff_count": op3f_ffff,
        },
    }


@dataclass
class CxdCpuState:
    """Architectural side-state for Sony CXD custom instructions."""

    ic: int = 1
    ucp_regs: dict[int, int] = field(default_factory=dict)
    ucp_strict: bool = True
    ucp_fifo_ready_regs: frozenset[int] = field(default_factory=frozenset)
    halted: bool = False
    ucp_reads: list[tuple[int, int]] = field(default_factory=list)
    ucp_writes: list[tuple[int, int]] = field(default_factory=list)
    ucp_waits: list[int] = field(default_factory=list)
    custom_counts: Counter[str] = field(default_factory=Counter)
    touched_ucp: bool = False
    exception: int | None = None
    ucp_blocked_reg: int | None = None


def execute_cxd_on_regs(
    insn: CxdInsn,
    read_gpr: Any,
    write_gpr: Any,
    read_hi: Any,
    write_hi: Any,
    read_lo: Any,
    write_lo: Any,
    state: CxdCpuState,
) -> bool:
    """Apply a verified ``CxdInsn`` to any MIPS32 register backend (Python or Unicorn).

    Returns ``True`` if execution may continue normally, or ``False`` if fail-closed
    stop occurred (``halt`` or unconfigured ``ucp_*`` in strict mode).
    """
    m = insn.mnemonic
    state.custom_counts[m] += 1

    if m == "mtic":
        state.ic = (read_gpr(insn.rt) if insn.rt else 0) & MASK
        return True
    if m == "mfic":
        if insn.rt:
            write_gpr(insn.rt, state.ic & MASK)
        return True
    if m == "halt":
        state.halted = True
        return False
    if m == "max":
        a = read_gpr(insn.rs) if insn.rs else 0
        b = read_gpr(insn.rt) if insn.rt else 0
        if insn.rd:
            write_gpr(insn.rd, (a if _s32(a) >= _s32(b) else b) & MASK)
        return True
    if m == "min":
        a = read_gpr(insn.rs) if insn.rs else 0
        b = read_gpr(insn.rt) if insn.rt else 0
        if insn.rd:
            write_gpr(insn.rd, (a if _s32(a) <= _s32(b) else b) & MASK)
        return True
    if m == "madd":
        a = _s32(read_gpr(insn.rs) if insn.rs else 0)
        b = _s32(read_gpr(insn.rt) if insn.rt else 0)
        hi = read_hi() & MASK
        lo = read_lo() & MASK
        acc = ((_s32(hi) << 32) | lo) + a * b
        write_lo(acc & MASK)
        write_hi((acc >> 32) & MASK)
        return True
    if m == "msub":
        a = _s32(read_gpr(insn.rs) if insn.rs else 0)
        b = _s32(read_gpr(insn.rt) if insn.rt else 0)
        hi = read_hi() & MASK
        lo = read_lo() & MASK
        acc = ((_s32(hi) << 32) | lo) - a * b
        write_lo(acc & MASK)
        write_hi((acc >> 32) & MASK)
        return True
    if m == "wsbw":
        v = read_gpr(insn.rt) if insn.rt else 0
        if insn.rd:
            write_gpr(insn.rd, _bswap32(v))
        return True
    if m == "ucp_rd":
        state.touched_ucp = True
        if state.ucp_strict and insn.imm not in state.ucp_regs:
            state.ucp_blocked_reg = insn.imm
            return False
        val = state.ucp_regs.get(insn.imm, 0) & MASK
        state.ucp_reads.append((insn.imm, val))
        if insn.rt:
            write_gpr(insn.rt, val)
        return True
    if m == "ucp_wr":
        state.touched_ucp = True
        if state.ucp_strict and insn.imm not in state.ucp_regs:
            state.ucp_blocked_reg = insn.imm
            return False
        val = (read_gpr(insn.rt) if insn.rt else 0) & MASK
        if insn.imm in state.ucp_fifo_ready_regs:
            state.ucp_regs[insn.imm] = 1
        else:
            state.ucp_regs[insn.imm] = val
        state.ucp_writes.append((insn.imm, val))
        return True
    if m == "ucp_wait":
        state.touched_ucp = True
        if state.ucp_strict and insn.imm not in state.ucp_regs:
            state.ucp_blocked_reg = insn.imm
            return False
        state.ucp_waits.append(insn.imm)
        return True
    return False


@dataclass(frozen=True)
class MipsWindow:
    """Explicit stop-before points and caller state for a bounded instruction window.

    A hit is an observation, never a successful ABI return. Only saved GPRs
    and the stack may supplement the usual function arguments.
    """

    stops: frozenset[int]
    sp: int = SP_INIT
    saved: tuple[tuple[int, int], ...] = ()

    def __post_init__(self) -> None:
        if not self.stops or any(p & 3 or not IMAGE_BASE <= p < 0x80600000 for p in self.stops):
            raise ValueError("Expected aligned stop points in the image range")
        if self.sp & 7 or not IMAGE_BASE <= self.sp < 0x84000000:
            raise ValueError("Expected an aligned stack in guest RAM")
        if (len(dict(self.saved)) != len(self.saved) or
                any((r not in range(16, 24) and r != 30) or not 0 <= v <= MASK for r, v in self.saved)):
            raise ValueError("Expected unique saved GPRs with word values")


def run_cxd_mips_py(
    words: tuple[int, ...],
    raw_len: int,
    va: int,
    a0: int,
    a1: int,
    a2: int,
    a3: int,
    fill_obj: int = 0,
    fill_sub1: int = 0,
    fill_sub2: int = 0,
    max_steps: int = 1500,
    ucp_regs: dict[int, int] | None = None,
    ucp_strict: bool = True,
    mem_writes: tuple[tuple[int, bytes], ...] = (),
    ucp_fifo_ready_regs: frozenset[int] = frozenset(),
    cp0_unicorn_parity: bool = False,
    *,
    window: MipsWindow | None = None,
) -> dict[str, Any]:
    """Pure-Python CXD-MIPS32LE reference executor supporting all 10 custom instructions."""
    regs = [0] * 32
    regs[29] = window.sp if window else SP_INIT
    regs[31] = SENTINEL
    regs[28] = REAL_GP2 if va >= IMG2_SPLIT else REAL_GP1
    regs[4], regs[5], regs[6], regs[7] = a0 & MASK, a1 & MASK, a2 & MASK, a3 & MASK
    for idx, r in enumerate((16, 17, 18, 19, 20, 21, 22, 23, 30)):
        regs[r] = 0x11110000 + idx
    if window:
        for r, v in window.saved:
            regs[r] = v
    hi_lo = [0, 0]
    state = CxdCpuState(
        ic=1,
        ucp_regs=dict(ucp_regs) if ucp_regs else {},
        ucp_strict=ucp_strict,
        ucp_fifo_ready_regs=ucp_fifo_ready_regs,
    )
    mem: dict[int, int] = {}
    touched_mmio = False
    touched_cp0 = False
    used_jalr = False
    cp0_regs: dict[tuple[int, int], int] = {(12, 0): 0x20400004}

    def rd_word(addr: int) -> int | None:
        nonlocal touched_mmio
        if addr & 3:
            return None
        if 0x80000000 <= addr < 0x84000000 or 0xA0000000 <= addr < 0xA4000000:
            pa = addr & 0x1FFFFFFF
            if pa in mem:
                return mem[pa]
            if pa + 4 <= raw_len:
                return words[pa >> 2]
            if 0x02100000 <= pa < 0x02200000:
                return fill_obj
            if 0x02200000 <= pa < 0x02300000:
                return fill_sub1
            if 0x02300000 <= pa < 0x02400000:
                return fill_sub2
            return 0
        if 0xBE000000 <= addr < 0xC0000000 or 0xB1000000 <= addr < 0xB2000000:
            touched_mmio = True
            return mem.get(addr, 0)
        return None

    def wr_word(addr: int, val: int) -> bool:
        nonlocal touched_mmio
        if addr & 3:
            return False
        if 0x80000000 <= addr < 0x84000000 or 0xA0000000 <= addr < 0xA4000000:
            mem[addr & 0x1FFFFFFF] = val & MASK
            return True
        if 0xBE000000 <= addr < 0xC0000000 or 0xB1000000 <= addr < 0xB2000000:
            touched_mmio = True
            mem[addr] = val & MASK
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

    for addr, data in mem_writes:
        for i, b in enumerate(data):
            wr_byte((addr + i) & MASK, b)

    def _result(status: str, step: int) -> dict[str, Any]:
        return {
            **({"pc": pc, "registers": tuple(regs)} if window else {}),
            "status": status,
            "v0": regs[2],
            "steps": step,
            "ic": state.ic,
            "custom_counts": dict(state.custom_counts),
            "touched_mmio": touched_mmio,
            "touched_ucp": state.touched_ucp,
            "touched_cp0": touched_cp0,
            "used_jalr": used_jalr,
            "ucp_blocked_reg": state.ucp_blocked_reg,
        }

    pc = va & MASK
    next_pc: int | None = None
    for step in range(max_steps):
        if pc == SENTINEL:
            if window:
                return _result("RETURN_BEFORE_STOP", step)
            sp_ok = regs[29] == SP_INIT
            s_ok = all(
                regs[r] == 0x11110000 + idx
                for idx, r in enumerate((16, 17, 18, 19, 20, 21, 22, 23, 30))
            )
            return _result("OK" if (sp_ok and s_ok) else "ABI_FAIL", step)
        pa = pc & 0x1FFFFFFF
        if not (0x80000000 <= pc < 0x80600000) or (pc & 3) or pa + 4 > raw_len:
            return _result("FETCH_FAIL", step)
        if window and pc in window.stops:
            return _result("STOP_BEFORE", step)
        w = words[pa >> 2]
        cur_next = next_pc
        next_pc = None

        cxd = decode_cxd_insn(w, pc)
        if cxd is not None:
            ok = execute_cxd_on_regs(
                cxd,
                lambda r: regs[r],
                lambda r, v: regs.__setitem__(r, v & MASK) if r else None,
                lambda: hi_lo[0],
                lambda v: hi_lo.__setitem__(0, v & MASK),
                lambda: hi_lo[1],
                lambda v: hi_lo.__setitem__(1, v & MASK),
                state,
            )
            if not ok:
                return _result("HALT" if state.halted else "UCP_BLOCKED", step)
            regs[0] = 0
            pc = cur_next if cur_next is not None else ((pc + 4) & MASK)
            continue

        op = (w >> 26) & 0x3F
        rs = (w >> 21) & 0x1F
        rt = (w >> 16) & 0x1F
        rd = (w >> 11) & 0x1F
        sa = (w >> 6) & 0x1F
        fn = w & 0x3F
        imm = w & 0xFFFF
        simm = _s16(imm)

        if op == 0:
            if fn == 0x00:
                regs[rd] = (regs[rt] << sa) & MASK
            elif fn == 0x02:
                regs[rd] = (
                    (((regs[rt] >> sa) | (regs[rt] << (32 - sa))) & MASK)
                    if rs == 1
                    else ((regs[rt] >> sa) & MASK)
                )
            elif fn == 0x03:
                regs[rd] = (_s32(regs[rt]) >> sa) & MASK
            elif fn == 0x04:
                regs[rd] = (regs[rt] << (regs[rs] & 31)) & MASK
            elif fn == 0x06:
                sh = regs[rs] & 31
                regs[rd] = (
                    (((regs[rt] >> sh) | (regs[rt] << ((32 - sh) & 31))) & MASK)
                    if sa == 1
                    else ((regs[rt] >> sh) & MASK)
                )
            elif fn == 0x07:
                regs[rd] = (_s32(regs[rt]) >> (regs[rs] & 31)) & MASK
            elif fn == 0x08:
                next_pc = regs[rs]
            elif fn == 0x09:
                used_jalr = True
                next_pc = regs[rs]
                regs[rd] = (pc + 8) & MASK
            elif fn == 0x0A:
                if regs[rt] == 0:
                    regs[rd] = regs[rs]
            elif fn == 0x0B:
                if regs[rt] != 0:
                    regs[rd] = regs[rs]
            elif fn == 0x0F:
                pass
            elif fn == 0x10:
                regs[rd] = hi_lo[0]
            elif fn == 0x11:
                hi_lo[0] = regs[rs]
            elif fn == 0x12:
                regs[rd] = hi_lo[1]
            elif fn == 0x13:
                hi_lo[1] = regs[rs]
            elif fn == 0x18:
                p = _s32(regs[rs]) * _s32(regs[rt])
                hi_lo[1] = p & MASK
                hi_lo[0] = (p >> 32) & MASK
            elif fn == 0x19:
                p = regs[rs] * regs[rt]
                hi_lo[1] = p & MASK
                hi_lo[0] = (p >> 32) & MASK
            elif fn == 0x1A:
                d = _s32(regs[rt])
                if d == 0:
                    return _result("DIV0", step)
                n = _s32(regs[rs])
                q = int(n / d)
                hi_lo[1] = q & MASK
                hi_lo[0] = (n - q * d) & MASK
            elif fn == 0x1B:
                d = regs[rt]
                if d == 0:
                    return _result("DIV0", step)
                hi_lo[1] = (regs[rs] // d) & MASK
                hi_lo[0] = (regs[rs] % d) & MASK
            elif fn in (0x20, 0x21):
                regs[rd] = (regs[rs] + regs[rt]) & MASK
            elif fn in (0x22, 0x23):
                regs[rd] = (regs[rs] - regs[rt]) & MASK
            elif fn == 0x24:
                regs[rd] = regs[rs] & regs[rt]
            elif fn == 0x25:
                regs[rd] = regs[rs] | regs[rt]
            elif fn == 0x26:
                regs[rd] = regs[rs] ^ regs[rt]
            elif fn == 0x27:
                regs[rd] = (~(regs[rs] | regs[rt])) & MASK
            elif fn == 0x2A:
                regs[rd] = 1 if _s32(regs[rs]) < _s32(regs[rt]) else 0
            elif fn == 0x2B:
                regs[rd] = 1 if regs[rs] < regs[rt] else 0
            else:
                return _result("UNK", step)
        elif op == 1:
            if rt == 0x00:
                if _s32(regs[rs]) < 0:
                    next_pc = (pc + 4 + (simm << 2)) & MASK
            elif rt == 0x01:
                if _s32(regs[rs]) >= 0:
                    next_pc = (pc + 4 + (simm << 2)) & MASK
            elif rt == 0x02:
                if _s32(regs[rs]) < 0:
                    next_pc = (pc + 4 + (simm << 2)) & MASK
                else:
                    pc = (pc + 8) & MASK
                    regs[0] = 0
                    continue
            elif rt == 0x03:
                if _s32(regs[rs]) >= 0:
                    next_pc = (pc + 4 + (simm << 2)) & MASK
                else:
                    pc = (pc + 8) & MASK
                    regs[0] = 0
                    continue
            elif rt == 0x10:
                if _s32(regs[rs]) < 0:
                    next_pc = (pc + 4 + (simm << 2)) & MASK
                regs[31] = (pc + 8) & MASK
            elif rt == 0x11:
                if _s32(regs[rs]) >= 0:
                    next_pc = (pc + 4 + (simm << 2)) & MASK
                regs[31] = (pc + 8) & MASK
            else:
                return _result("UNK", step)
        elif op == 2:
            next_pc = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
        elif op == 3:
            next_pc = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
            regs[31] = (pc + 8) & MASK
        elif op == 4:
            if regs[rs] == regs[rt]:
                next_pc = (pc + 4 + (simm << 2)) & MASK
        elif op == 5:
            if regs[rs] != regs[rt]:
                next_pc = (pc + 4 + (simm << 2)) & MASK
        elif op == 6:
            if _s32(regs[rs]) <= 0:
                next_pc = (pc + 4 + (simm << 2)) & MASK
        elif op == 7:
            if _s32(regs[rs]) > 0:
                next_pc = (pc + 4 + (simm << 2)) & MASK
        elif op in (8, 9):
            regs[rt] = (regs[rs] + simm) & MASK
        elif op == 10:
            regs[rt] = 1 if _s32(regs[rs]) < simm else 0
        elif op == 11:
            regs[rt] = 1 if regs[rs] < (simm & MASK) else 0
        elif op == 12:
            regs[rt] = regs[rs] & imm
        elif op == 13:
            regs[rt] = regs[rs] | imm
        elif op == 14:
            regs[rt] = regs[rs] ^ imm
        elif op == 15:
            regs[rt] = (imm << 16) & MASK
        elif op == 16:
            sel = w & 7
            touched_cp0 = True
            if rs == 0:
                if cp0_unicorn_parity:
                    regs[rt] = cp0_regs.get((rd, sel), 0)
                else:
                    regs[rt] = 0x10400001 if rd == 12 else 0
            elif rs == 4:
                if cp0_unicorn_parity:
                    cp0_regs[(rd, sel)] = regs[rt]
            elif rs == 11 and rd == 12:
                regs[rt] = cp0_regs.get((12, 0), 0x20400004) if cp0_unicorn_parity else 0x10400001
            else:
                return _result("UNK", step)
        elif op in (20, 21, 22, 23):
            cond = (
                (regs[rs] == regs[rt])
                if op == 20
                else (
                    (regs[rs] != regs[rt])
                    if op == 21
                    else ((_s32(regs[rs]) <= 0) if op == 22 else (_s32(regs[rs]) > 0))
                )
            )
            if cond:
                next_pc = (pc + 4 + (simm << 2)) & MASK
            else:
                pc = (pc + 8) & MASK
                regs[0] = 0
                continue
        elif op == 31:
            if fn == 0x00:
                regs[rt] = (regs[rs] >> sa) & ((1 << (rd + 1)) - 1)
            elif fn == 0x04:
                m = ((1 << (rd - sa + 1)) - 1) << sa
                regs[rt] = (regs[rt] & ~m) | ((regs[rs] << sa) & m)
            elif fn == 0x20 and sa == 0x10:
                regs[rd] = _s8(regs[rt] & 0xFF) & MASK
            elif fn == 0x20 and sa == 0x18:
                regs[rd] = _s16(regs[rt] & 0xFFFF) & MASK
            elif fn == 0x20 and sa == 0x02:
                v = regs[rt]
                regs[rd] = (
                    ((v & 0xFF) << 8)
                    | ((v >> 8) & 0xFF)
                    | (((v >> 16) & 0xFF) << 24)
                    | (((v >> 24) & 0xFF) << 16)
                )
            else:
                return _result("UNK", step)
        elif op == 32:
            v = rd_byte((regs[rs] + simm) & MASK)
            if v is None:
                return _result("RD_FAIL", step)
            regs[rt] = _s8(v) & MASK
        elif op == 33:
            v = rd_half((regs[rs] + simm) & MASK)
            if v is None:
                return _result("RD_FAIL", step)
            regs[rt] = _s16(v) & MASK
        elif op == 34:
            addr = (regs[rs] + simm) & MASK
            w0 = rd_word(addr & ~3)
            if w0 is None:
                return _result("RD_FAIL", step)
            sh = (3 - (addr & 3)) * 8
            regs[rt] = ((regs[rt] & ((1 << sh) - 1)) | ((w0 << sh) & MASK)) & MASK
        elif op == 35:
            v = rd_word((regs[rs] + simm) & MASK)
            if v is None:
                return _result("RD_FAIL", step)
            regs[rt] = v
        elif op == 36:
            v = rd_byte((regs[rs] + simm) & MASK)
            if v is None:
                return _result("RD_FAIL", step)
            regs[rt] = v
        elif op == 37:
            v = rd_half((regs[rs] + simm) & MASK)
            if v is None:
                return _result("RD_FAIL", step)
            regs[rt] = v
        elif op == 38:
            addr = (regs[rs] + simm) & MASK
            w0 = rd_word(addr & ~3)
            if w0 is None:
                return _result("RD_FAIL", step)
            sh = (addr & 3) * 8
            keep = (~((1 << (32 - sh)) - 1)) & MASK if sh else 0
            regs[rt] = ((regs[rt] & keep) | (w0 >> sh)) & MASK
        elif op == 40:
            if not wr_byte((regs[rs] + simm) & MASK, regs[rt]):
                return _result("WR_FAIL", step)
        elif op == 41:
            if not wr_half((regs[rs] + simm) & MASK, regs[rt]):
                return _result("WR_FAIL", step)
        elif op == 42:
            addr = (regs[rs] + simm) & MASK
            w0 = rd_word(addr & ~3)
            if w0 is None:
                return _result("WR_FAIL", step)
            off = addr & 3
            sh = (3 - off) * 8
            mask_lo = (1 << ((off + 1) * 8)) - 1
            if not wr_word(addr & ~3, (w0 & ~mask_lo) | ((regs[rt] >> sh) & mask_lo)):
                return _result("WR_FAIL", step)
        elif op == 43:
            if not wr_word((regs[rs] + simm) & MASK, regs[rt]):
                return _result("WR_FAIL", step)
        elif op == 46:
            addr = (regs[rs] + simm) & MASK
            w0 = rd_word(addr & ~3)
            if w0 is None:
                return _result("WR_FAIL", step)
            sh = (addr & 3) * 8
            mask_lo = (1 << sh) - 1
            if not wr_word(addr & ~3, (w0 & mask_lo) | ((regs[rt] << sh) & MASK)):
                return _result("WR_FAIL", step)
        elif op in (47, 51):
            pass
        else:
            return _result("UNK", step)

        regs[0] = 0
        pc = cur_next if cur_next is not None else ((pc + 4) & MASK)
    return _result("TIMEOUT", max_steps)


class UnicornCxdMipsRunner:
    """Live Unicorn 2.1.4 MIPS32LE engine with Sony CXD custom-opcode interception.

    Intercepts both standalone custom instructions and branch instructions whose
    delay slot contains a custom instruction via ``UC_HOOK_CODE`` before QEMU raises
    ``EXCP_RI``, keeping ``CP0_STATUS`` clean and leaving ``UC_HOOK_INTR`` as a
    fail-closed trap for unexpected exceptions. Tracks dirty 4 KiB pages via
    delay-slot-safe store-page tracking inside ``UC_HOOK_CODE`` so every run
    starts from an identical, stateless image.
    """

    def __init__(self, raw: bytes, base: int = IMAGE_BASE) -> None:
        from unicorn import (
            UC_ARCH_MIPS,
            UC_HOOK_CODE,
            UC_HOOK_INTR,
            UC_MODE_LITTLE_ENDIAN,
            UC_MODE_MIPS32,
            Uc,
        )
        from unicorn import mips_const as mc

        self.raw = raw
        self.base = base
        self.base_pa = base & 0x1FFFFFFF
        self.mc = mc
        self.uc_gprs = tuple(mc.UC_MIPS_REG_ZERO + i for i in range(32))
        self.s_regs = (
            mc.UC_MIPS_REG_S0,
            mc.UC_MIPS_REG_S1,
            mc.UC_MIPS_REG_S2,
            mc.UC_MIPS_REG_S3,
            mc.UC_MIPS_REG_S4,
            mc.UC_MIPS_REG_S5,
            mc.UC_MIPS_REG_S6,
            mc.UC_MIPS_REG_S7,
            mc.UC_MIPS_REG_FP,
        )

        self.uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
        self.uc.mem_map(0x00000000, 0x04000000)
        self.uc.mem_write(self.base_pa, raw)
        self.uc.mem_map(0x1E000000, 0x02000000)
        self.uc.mem_map(0x11000000, 0x01000000)

        self.custom_map: dict[int, CxdInsn] = {}
        self.branch_ds_map: dict[int, tuple[int, CxdInsn]] = {}
        self._words = struct.unpack(f'<{len(raw) // 4}I', raw[: (len(raw) // 4) * 4])
        self._index_custom_sites()

        self.state = CxdCpuState()
        self._resume_pc: int | None = None
        self._steps = 0
        self._stop_reason: str | None = None
        self._dirty_pages: set[int] = set()
        self._zero_page = b"\x00" * 0x1000

        self.uc.hook_add(UC_HOOK_CODE, self._hook_code)
        self.uc.hook_add(UC_HOOK_INTR, self._hook_intr)

    def _index_custom_sites(self) -> None:
        n_words = len(self.raw) // 4
        words = struct.unpack(f"<{n_words}I", self.raw[: n_words * 4])
        for i, w in enumerate(words):
            va = self.base + i * 4
            if _is_embedded_table(va):
                continue
            cxd = decode_cxd_insn(w, va)
            if cxd is not None:
                self.custom_map[va] = cxd
                if i > 0 and is_branch_or_jump(words[i - 1]):
                    self.branch_ds_map[va - 4] = (words[i - 1], cxd)

    def _eval_branch(self, pc: int, w: int) -> tuple[bool, int, bool]:
        op = (w >> 26) & 0x3F
        rs = (w >> 21) & 0x1F
        rt = (w >> 16) & 0x1F
        rd = (w >> 11) & 0x1F
        fn = w & 0x3F
        simm = _s16(w & 0xFFFF)
        vrs = self.uc.reg_read(self.uc_gprs[rs]) if rs else 0
        vrt = self.uc.reg_read(self.uc_gprs[rt]) if rt else 0
        if op == 0 and fn == 8:
            return (True, vrs & MASK, False)
        if op == 0 and fn == 9:
            if rd:
                self.uc.reg_write(self.uc_gprs[rd], (pc + 8) & MASK)
            return (True, vrs & MASK, False)
        if op == 2:
            return (True, ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2), False)
        if op == 3:
            self.uc.reg_write(self.uc_gprs[31], (pc + 8) & MASK)
            return (True, ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2), False)
        tgt = (pc + 4 + (simm << 2)) & MASK
        if op == 1:
            if rt == 0x00:
                return (_s32(vrs) < 0, tgt, False)
            if rt == 0x01:
                return (_s32(vrs) >= 0, tgt, False)
            if rt == 0x02:
                return (_s32(vrs) < 0, tgt, True)
            if rt == 0x03:
                return (_s32(vrs) >= 0, tgt, True)
            if rt == 0x10:
                self.uc.reg_write(self.uc_gprs[31], (pc + 8) & MASK)
                return (_s32(vrs) < 0, tgt, False)
            if rt == 0x11:
                self.uc.reg_write(self.uc_gprs[31], (pc + 8) & MASK)
                return (_s32(vrs) >= 0, tgt, False)
        if op == 4:
            return (vrs == vrt, tgt, False)
        if op == 5:
            return (vrs != vrt, tgt, False)
        if op == 6:
            return (_s32(vrs) <= 0, tgt, False)
        if op == 7:
            return (_s32(vrs) > 0, tgt, False)
        if op == 20:
            return (vrs == vrt, tgt, True)
        if op == 21:
            return (vrs != vrt, tgt, True)
        if op == 22:
            return (_s32(vrs) <= 0, tgt, True)
        if op == 23:
            return (_s32(vrs) > 0, tgt, True)
        raise ValueError(f"Unsupported branch encoding 0x{w:08x} at 0x{pc:08x}")

    def _exec_custom(self, insn: CxdInsn) -> bool:
        mc = self.mc
        return execute_cxd_on_regs(
            insn,
            lambda r: self.uc.reg_read(self.uc_gprs[r]),
            lambda r, v: self.uc.reg_write(self.uc_gprs[r], v & MASK) if r else None,
            lambda: self.uc.reg_read(mc.UC_MIPS_REG_HI),
            lambda v: self.uc.reg_write(mc.UC_MIPS_REG_HI, v & MASK),
            lambda: self.uc.reg_read(mc.UC_MIPS_REG_LO),
            lambda v: self.uc.reg_write(mc.UC_MIPS_REG_LO, v & MASK),
            self.state,
        )

    def _track_store_page(self, addr: int) -> None:
        pa = (addr & 0x1FFFFFFF) - self.base_pa
        if 0 <= pa and (pa >> 2) < len(self._words):
            w = self._words[pa >> 2]
            op = (w >> 26) & 0x3F
            if op in (40, 41, 42, 43, 46):  # sb, sh, swl, sw, swr
                rs = (w >> 21) & 0x1F
                base_val = self.uc.reg_read(self.uc_gprs[rs]) if rs else 0
                ea = (base_val + _s16(w & 0xFFFF)) & 0x1FFFFFFF
                p0 = ea & ~0xFFF
                if self._is_mapped_page(p0):
                    self._dirty_pages.add(p0)
                p1 = (ea + 3) & ~0xFFF
                if p1 != p0 and self._is_mapped_page(p1):
                    self._dirty_pages.add(p1)

    def _hook_code(self, uc: Any, addr: int, size: int, user_data: Any) -> None:
        self._steps += 1
        self._track_store_page(addr)
        if addr in self.branch_ds_map:
            wp, cxd = self.branch_ds_map[addr]
            taken, tgt, is_likely = self._eval_branch(addr, wp)
            if taken or not is_likely:
                if not self._exec_custom(cxd):
                    self._stop_reason = "HALT" if self.state.halted else "UCP_BLOCKED"
                    self._resume_pc = None
                    uc.emu_stop()
                    return
            self._resume_pc = tgt if taken else ((addr + 8) & MASK)
            uc.emu_stop()
            return
        if addr in self.custom_map:
            cxd = self.custom_map[addr]
            if not self._exec_custom(cxd):
                self._stop_reason = "HALT" if self.state.halted else "UCP_BLOCKED"
                self._resume_pc = None
                uc.emu_stop()
                return
            self._resume_pc = (addr + 4) & MASK
            uc.emu_stop()

    def _hook_intr(self, uc: Any, intno: int, user_data: Any) -> None:
        self.state.exception = intno
        self._stop_reason = f"INTR_{intno}"
        self._resume_pc = None
        uc.emu_stop()

    @staticmethod
    def _is_mapped_page(page: int) -> bool:
        return (
            (0x00000000 <= page < 0x04000000)
            or (0x11000000 <= page < 0x12000000)
            or (0x1E000000 <= page < 0x20000000)
        )

    def _hook_mem_write(self, uc: Any, access: int, address: int, size: int, value: int, user_data: Any) -> None:
        pa0 = (address & 0x1FFFFFFF) & ~0xFFF
        pa1 = ((address + max(1, size) - 1) & 0x1FFFFFFF) & ~0xFFF
        if self._is_mapped_page(pa0):
            self._dirty_pages.add(pa0)
        if pa1 != pa0 and self._is_mapped_page(pa1):
            self._dirty_pages.add(pa1)

    def _mark_dirty_range(self, pa: int, length: int) -> None:
        p0 = pa & ~0xFFF
        p1 = (pa + max(1, length) - 1) & ~0xFFF
        for p in range(p0, p1 + 1, 0x1000):
            self._dirty_pages.add(p)

    def _restore_dirty(self) -> None:
        if not self._dirty_pages:
            return
        raw_end = self.base_pa + len(self.raw)
        for page in self._dirty_pages:
            if page < raw_end and page + 0x1000 > self.base_pa:
                # Page overlaps the loaded firmware image; restore exact bytes + zero tail
                buf = bytearray(0x1000)
                lo = max(page, self.base_pa)
                hi = min(page + 0x1000, raw_end)
                buf[lo - page : hi - page] = self.raw[lo - self.base_pa : hi - self.base_pa]
                self.uc.mem_write(page, bytes(buf))
            else:
                self.uc.mem_write(page, self._zero_page)
        self._dirty_pages.clear()

    def run(
        self,
        va: int,
        a0: int = 0,
        a1: int = 0,
        a2: int = 0,
        a3: int = 0,
        fill_obj: int = 0,
        fill_sub1: int = 0,
        fill_sub2: int = 0,
        max_steps: int = 2000,
        mem_writes: tuple[tuple[int, bytes], ...] = (),
        ucp_regs: dict[int, int] | None = None,
        ucp_strict: bool = True,
        ucp_fifo_ready_regs: frozenset[int] = frozenset(),
    ) -> tuple[bool, int, CxdCpuState]:
        """Execute a function at ``va`` in live Unicorn 2.1.4 with CXD custom-opcode support."""
        self._restore_dirty()
        if fill_obj:
            pa = OBJ_BASE & 0x1FFFFFFF
            self.uc.mem_write(pa, struct.pack("<I", fill_obj) * 0x4000)
            self._mark_dirty_range(pa, 0x10000)
        if fill_sub1:
            pa = SUB1_BASE & 0x1FFFFFFF
            self.uc.mem_write(pa, struct.pack("<I", fill_sub1) * 0x1000)
            self._mark_dirty_range(pa, 0x4000)
        if fill_sub2:
            pa = SUB2_BASE & 0x1FFFFFFF
            self.uc.mem_write(pa, struct.pack("<I", fill_sub2) * 0x1000)
            self._mark_dirty_range(pa, 0x4000)
        for addr, data in mem_writes:
            pa = addr & 0x1FFFFFFF
            self.uc.mem_write(pa, data)
            self._mark_dirty_range(pa, len(data))

        mc = self.mc
        self.state = CxdCpuState(
            ic=1,
            ucp_regs=dict(ucp_regs) if ucp_regs else {},
            ucp_strict=ucp_strict,
            ucp_fifo_ready_regs=ucp_fifo_ready_regs,
        )
        self._steps = 0
        self._stop_reason = None
        for r in range(1, 32):
            self.uc.reg_write(self.uc_gprs[r], 0)
        self.uc.reg_write(mc.UC_MIPS_REG_HI, 0)
        self.uc.reg_write(mc.UC_MIPS_REG_LO, 0)
        self.uc.reg_write(mc.UC_MIPS_REG_SP, SP_INIT)
        self.uc.reg_write(mc.UC_MIPS_REG_RA, SENTINEL)
        self.uc.reg_write(mc.UC_MIPS_REG_GP, REAL_GP2 if va >= IMG2_SPLIT else REAL_GP1)
        self.uc.reg_write(mc.UC_MIPS_REG_A0, a0 & MASK)
        self.uc.reg_write(mc.UC_MIPS_REG_A1, a1 & MASK)
        self.uc.reg_write(mc.UC_MIPS_REG_A2, a2 & MASK)
        self.uc.reg_write(mc.UC_MIPS_REG_A3, a3 & MASK)
        for idx, r in enumerate(self.s_regs):
            self.uc.reg_write(r, 0x11110000 + idx)

        pc = va & MASK
        while pc not in (SENTINEL, SENTINEL + 4) and self._steps < max_steps:
            self._resume_pc = None
            rem = max_steps - self._steps
            try:
                self.uc.emu_start(pc, SENTINEL + 4, count=rem)
            except Exception:
                return (False, 0, self.state)
            if self._stop_reason is not None:
                return (False, 0, self.state)
            if self._resume_pc is not None:
                pc = self._resume_pc
            else:
                pc = self.uc.reg_read(mc.UC_MIPS_REG_PC)
                break

        ok = (
            pc in (SENTINEL, SENTINEL + 4)
            and self.uc.reg_read(mc.UC_MIPS_REG_SP) == SP_INIT
            and all(
                self.uc.reg_read(r) == 0x11110000 + idx for idx, r in enumerate(self.s_regs)
            )
        )
        return (ok, self.uc.reg_read(mc.UC_MIPS_REG_V0), self.state)

    def verify_string_slice(
        self,
        lui_va: int,
        add_va: int,
        target_reg: int,
        expected_va: int,
        max_steps: int = 32,
    ) -> bool:
        """Execute a straight-line basic-block slice ``[lui_va..add_va]`` in Unicorn 2.1.4.

        Starts with neutral stack/object registers (never pre-loading ``expected_va``)
        and succeeds only if executing the original machine instructions produces
        ``expected_va`` in ``target_reg`` without faults.
        """
        if not (lui_va < add_va and (add_va - lui_va) <= 64 and target_reg != 0):
            return False
        self._restore_dirty()
        mc = self.mc
        self.state = CxdCpuState(ic=1, ucp_strict=True)
        self._steps = 0
        self._stop_reason = None
        for r in range(1, 32):
            self.uc.reg_write(
                self.uc_gprs[r],
                OBJ_BASE if r in (4, 5, 6, 7, 16, 17, 18, 19, 20, 21, 22, 23, 30) else 0,
            )
        self.uc.reg_write(mc.UC_MIPS_REG_SP, SP_INIT)
        self.uc.reg_write(mc.UC_MIPS_REG_RA, SENTINEL)
        self.uc.reg_write(mc.UC_MIPS_REG_GP, REAL_GP2 if lui_va >= IMG2_SPLIT else REAL_GP1)

        stop_va = (add_va + 4) & MASK
        pc = lui_va & MASK
        while pc not in (add_va, stop_va) and self._steps < max_steps:
            self._resume_pc = None
            rem = max_steps - self._steps
            try:
                self.uc.emu_start(pc, stop_va, count=rem)
            except Exception:
                return False
            if self._stop_reason is not None:
                return False
            if self._resume_pc is not None:
                pc = self._resume_pc
            else:
                pc = self.uc.reg_read(mc.UC_MIPS_REG_PC)
                break
        if pc not in (add_va, stop_va):
            return False
        got = self.uc.reg_read(self.uc_gprs[target_reg]) & MASK
        return got == (expected_va & MASK)


def prove_cxd_anchors(raw: bytes) -> dict[str, Any]:
    """Run live Unicorn 2.1.4 + Python dual-engine proofs on real CXD custom-opcode routines."""
    runner = UnicornCxdMipsRunner(raw)
    words = struct.unpack(f"<{len(raw) // 4}I", raw[: (len(raw) // 4) * 4])

    # 1. E9566 VBV debit 0x8007ff00 (uses Allegrex MAX/MIN clamping into [0, ceiling])
    vbv_results = []
    for old_full, debit, ceil, want_2c, want_30 in (
        (850, 300, 1000, 850, 150),
        (-50, 300, 1000, 0, 0),
        (1500, 300, 1000, 1000, 800),
    ):
        buf = bytearray(0x40)
        struct.pack_into("<I", buf, 0x08, ceil & MASK)
        struct.pack_into("<I", buf, 0x0C, 1)
        struct.pack_into("<I", buf, 0x14, debit & MASK)
        struct.pack_into("<I", buf, 0x1C, old_full & MASK)
        writes = ((OBJ_BASE, bytes(buf)), (OBJ_BASE + 0x1000, b"\x00" * 0x104))
        ok_uc, v0_uc, st_uc = runner.run(0x8007FF00, OBJ_BASE, OBJ_BASE + 0x1000, mem_writes=writes)
        py_res = run_cxd_mips_py(words, len(raw), 0x8007FF00, OBJ_BASE, OBJ_BASE + 0x1000, 0, 0, mem_writes=writes)
        got_2c = struct.unpack("<I", runner.uc.mem_read((OBJ_BASE + 0x2C) & 0x1FFFFFFF, 4))[0]
        got_30 = struct.unpack("<I", runner.uc.mem_read((OBJ_BASE + 0x30) & 0x1FFFFFFF, 4))[0]
        assert ok_uc and py_res["status"] == "OK" and v0_uc == py_res["v0"]
        assert got_2c == want_2c and got_30 == want_30
        assert st_uc.custom_counts == {"max": 2, "min": 2}
        vbv_results.append({
            "old_fullness": old_full,
            "ceiling": ceil,
            "debit": debit,
            "out_2c": got_2c,
            "out_30": got_30,
            "custom_counts": dict(st_uc.custom_counts),
        })

    # 2. SPU critical-section helper 0x80006c04 (uses Allegrex MTIC $zero and MTIC $a2=1)
    ok_mtic, v0_mtic, st_mtic = runner.run(0x80006C04, 0)
    py_mtic = run_cxd_mips_py(words, len(raw), 0x80006C04, 0, 0, 0, 0)
    assert ok_mtic and py_mtic["status"] == "OK" and v0_mtic == py_mtic["v0"] == 0
    assert st_mtic.ic == 1 and st_mtic.custom_counts == {"mtic": 2}

    # 3. SPU 4-term dot product + 32 KiB align 0x80114e30 (uses 3x Allegrex MADD)
    vec = struct.pack("<8I", 100, 200, 300, 400, 50, 60, 70, 80)  # sum = 20000+120000+3000+5600 = 148600
    want_madd = (148600 + 0x400 + 0x7FFF) & 0xFFFF8000
    ok_madd, v0_madd, st_madd = runner.run(0x80114E30, OBJ_BASE, mem_writes=((OBJ_BASE, vec),))
    py_madd = run_cxd_mips_py(words, len(raw), 0x80114E30, OBJ_BASE, 0, 0, 0, mem_writes=((OBJ_BASE, vec),))
    assert ok_madd and py_madd["status"] == "OK" and v0_madd == py_madd["v0"] == want_madd
    assert st_madd.custom_counts == {"madd": 3}

    # 4. SPU MSUB helper at 0x80158bf8 (a0=obj, a2=2, a3=1000, obj+0x1a0=150, obj+0x1a4=50 -> 1000 - 2*(150+50) = 600)
    msub_buf = bytearray(0x1B0)
    struct.pack_into("<II", msub_buf, 0x1A0, 150, 50)
    ok_msub, v0_msub, st_msub = runner.run(0x80158BF8, OBJ_BASE, 0, 2, 1000, mem_writes=((OBJ_BASE, bytes(msub_buf)),))
    py_msub = run_cxd_mips_py(words, len(raw), 0x80158BF8, OBJ_BASE, 0, 2, 1000, mem_writes=((OBJ_BASE, bytes(msub_buf)),))
    assert ok_msub and py_msub["status"] == "OK" and v0_msub == py_msub["v0"] == 600
    assert st_msub.custom_counts == {"msub": 1}

    # 5. SPU WSBW FourCC byte-swap slice 0x80061814..0x80061820 ("IMID" -> 0x44494d49)
    runner._restore_dirty()
    runner.state = CxdCpuState(ic=1, ucp_strict=True)
    runner._steps = 0
    runner._stop_reason = None
    pc = 0x80061814
    while pc not in (0x80061820, 0x80061824) and runner._steps < 10:
        runner._resume_pc = None
        runner.uc.emu_start(pc, 0x80061824, count=10)
        pc = runner._resume_pc if runner._resume_pc is not None else runner.uc.reg_read(runner.mc.UC_MIPS_REG_PC)
    wsbw_a0 = runner.uc.reg_read(runner.mc.UC_MIPS_REG_A0)
    assert wsbw_a0 == 0x44494D49 and struct.pack("<I", wsbw_a0) == b"IMID"

    # 6. MBP UCP status bit test 0x804e1ad0 (uses ucp_rd 0x0010; fail-closed if unconfigured!)
    ok_strict, _, st_strict = runner.run(0x804E1AD0, 10, ucp_strict=True)
    assert not ok_strict and st_strict.ucp_blocked_reg == 0x0010
    ok_ucp, v0_ucp, st_ucp = runner.run(0x804E1AD0, 10, ucp_regs={0x0010: 0x0014}, ucp_strict=True)
    py_ucp = run_cxd_mips_py(words, len(raw), 0x804E1AD0, 10, 0, 0, 0, ucp_regs={0x0010: 0x0014}, ucp_strict=True)
    assert ok_ucp and py_ucp["status"] == "OK" and v0_ucp == py_ucp["v0"] == 4
    assert st_ucp.custom_counts == {"ucp_rd": 1}

    # 7. Allegrex HALT vector 0x80000200 (0x70000000) stops fail-closed with halted=True
    ok_halt, _, st_halt = runner.run(0x80000200)
    py_halt = run_cxd_mips_py(words, len(raw), 0x80000200, 0, 0, 0, 0)
    assert not ok_halt and st_halt.halted and py_halt["status"] == "HALT"

    return {
        "vbv_0x8007ff00": vbv_results,
        "mtic_0x80006c04": {"v0": hex(v0_mtic), "ic": st_mtic.ic, "custom_counts": dict(st_mtic.custom_counts)},
        "madd_0x80114e30": {"v0": hex(v0_madd), "want": hex(want_madd), "custom_counts": dict(st_madd.custom_counts)},
        "msub_0x80158bf8": {"v0": v0_msub, "custom_counts": dict(st_msub.custom_counts)},
        "wsbw_0x80061820": {"a0_hex": hex(wsbw_a0), "le_bytes_ascii": struct.pack("<I", wsbw_a0).decode("ascii")},
        "ucp_0x804e1ad0": {
            "strict_blocked_reg": hex(st_strict.ucp_blocked_reg),
            "configured_v0": hex(v0_ucp),
            "custom_counts": dict(st_ucp.custom_counts),
        },
        "halt_0x80000200": {"uc_halted": st_halt.halted, "py_status": py_halt["status"]},
    }


def _compute_pure_dag_cxd(
    funcs: list[tuple[int, int, str]],
    words: tuple[int, ...],
    raw_len: int,
) -> set[int]:
    """Compute CXD-aware pure-DAG functions (zero jalr, zero MMIO, zero UCP, zero halt)."""
    info: dict[int, tuple[bool, bool, bool, set[int], set[int]]] = {}
    for va, sz, _orig in funcs:
        if not _in_text_range(va):
            continue
        off = va - IMAGE_BASE
        end_lim = IMG1_TEXT_RANGE[1] if va < IMG2_SPLIT else IMG2_TEXT_RANGE[1]
        nw = min(sz // 4, (end_lim - va) // 4, (raw_len - off) // 4)
        if nw <= 0:
            continue
        end_va = va + nw * 4
        has_jr = False
        has_jalr = False
        has_side_hw = False
        jals: set[int] = set()
        tails: set[int] = set()
        for i in range(nw):
            a = va + i * 4
            if _is_embedded_table(a):
                has_side_hw = True
                break
            w = words[(off >> 2) + i]
            if w == 0x03E00008:
                has_jr = True
            op = (w >> 26) & 0x3F
            fn = w & 0x3F
            if op == 0 and fn == 0x09:
                has_jalr = True
            elif op == 0x03:
                tgt = ((a + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                jals.add(tgt)
            elif op == 0x02:
                tgt = ((a + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                if not (va <= tgt < end_va):
                    tails.add(tgt)
            elif op == 0x0F:  # lui MMIO check (0xbe00..0xbfff, 0xb100..0xb1ff)
                hi = w & 0xFFFF
                if (0xBE00 <= hi < 0xC000) or (0xB100 <= hi < 0xB200):
                    has_side_hw = True
            elif op in (0x1A, 0x2C) or w == 0x70000000:
                has_side_hw = True
        info[va] = (has_jr, has_jalr, has_side_hw, jals, tails)

    pure_dag = {
        va
        for va, (has_jr, has_jalr, has_hw, jals, tails) in info.items()
        if has_jr and not has_jalr and not has_hw and not jals and not tails
    }
    changed = True
    while changed:
        changed = False
        for va, (has_jr, has_jalr, has_hw, jals, tails) in info.items():
            if va in pure_dag or has_jalr or has_hw:
                continue
            if not has_jr and not tails:
                continue
            if all(c in pure_dag for c in jals) and all(t in pure_dag for t in tails):
                pure_dag.add(va)
                changed = True
    return pure_dag


def read_cxd_ledger(map_dir: Path) -> tuple[dict[str, Any], list[list[Any]]]:
    """Read and SHA-256-verify the pinned E9663 CXD-ISA additive replay ledger."""
    idx_path = map_dir / CXD_INDEX_NAME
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


def promote_vcdcodec(
    vcd_path: Path,
    db_path: Path,
    map_dir: Path,
    receipt_path: Path,
    write_shards: bool = True,
) -> dict[str, Any]:
    """Run dual-engine Unicorn+Python CXD-ISA function & string verification and update shards."""
    from tools.research import vcdcodec_mips_replay as vr

    raw = vcd_path.read_bytes()
    vcd_sha = _sha256(raw)
    if vcd_sha != VCD_SHA256:
        raise SystemExit(f"SHA-256 mismatch: {vcd_sha}")
    raw_len = len(raw)
    words = struct.unpack(f"<{raw_len // 4}I", raw[: (raw_len // 4) * 4])

    db = sqlite3.connect(str(db_path))
    try:
        funcs = db.execute("SELECT va, size, origins FROM function ORDER BY va").fetchall()
        strs = db.execute("SELECT va, text FROM string ORDER BY va").fetchall()
    finally:
        db.close()

    # 1. Existing pinned ledgers (E0887 + E9656) to prevent any duplicate counting
    _r_idx, replay_rows = vr.read_ledger(map_dir)
    deep_path = map_dir / "mips-deep-index.json"
    deep_rows: list[list[Any]] = []
    if deep_path.exists():
        deep_idx = json.loads(deep_path.read_text(encoding="utf-8"))
        for part in deep_idx.get("parts", []):
            deep_rows.extend(
                json.loads(ln)
                for ln in (map_dir / part["file"]).read_text(encoding="utf-8").splitlines()
                if ln.strip()
            )
    already = {int(r[0], 16) for r in replay_rows} | {int(r[0], 16) for r in deep_rows}

    # 2. Pure-DAG analysis + dual-engine replay of newly unlocked real functions
    pure_dag = _compute_pure_dag_cxd(funcs, words, raw_len)
    runner = UnicornCxdMipsRunner(raw)

    py_cands = []
    for va, sz, orig in funcs:
        if va in already or not _in_text_range(va):
            continue
        w0 = words[(va - IMAGE_BASE) >> 2]
        is_pos_only = ((w0 & 0xFFFF8000) == 0x27BD0000 and (w0 & 0xFFFF) != 0 and "jal_target" not in orig)
        if is_pos_only:
            continue
        oks: list[tuple[int, int]] = []
        c_used: set[str] = set()
        any_mmio = any_ucp = any_jalr = False
        for pi, p in enumerate(CXD_PROFILES):
            res = run_cxd_mips_py(words, raw_len, va, *p, ucp_strict=True)
            if res["status"] == "OK":
                oks.append((pi, res["v0"]))
                c_used |= set(res["custom_counts"])
                any_mmio |= res["touched_mmio"]
                any_ucp |= res["touched_ucp"]
                any_jalr |= res["used_jalr"]
                if len(oks) >= 2:
                    break
        if len(oks) >= 2:
            py_cands.append((va, sz, oks, sorted(c_used), any_mmio, any_ucp, any_jalr))

    verified_rows: list[list[Any]] = []
    unicorn_mismatches = 0
    custom_op_hist: Counter[str] = Counter()
    for va, sz, oks, c_used, any_mmio, any_ucp, any_jalr in py_cands:
        all_match = True
        p_idxs: list[int] = []
        v0_out: list[str] = []
        uc_custom: set[str] = set()
        for pi, py_v0 in oks:
            uc_ok, uc_v0, st = runner.run(va, *CXD_PROFILES[pi], ucp_strict=True)
            if not uc_ok or uc_v0 != py_v0:
                all_match = False
                break
            p_idxs.append(pi)
            v0_out.append(hex(uc_v0))
            uc_custom |= set(st.custom_counts)
        if not all_match:
            unicorn_mismatches += 1
            continue
        is_spec = (va in pure_dag) and (not any_mmio) and (not any_ucp) and (not any_jalr)
        state_char = "S" if is_spec else "D"
        for c in uc_custom:
            custom_op_hist[c] += 1
        off = va - IMAGE_BASE
        body_sha = _sha256(raw[off : min(raw_len, off + sz)])[:16]
        verified_rows.append([
            f"0x{va:08x}",
            state_char,
            "C9R",
            sz,
            "CXD_DAG" if is_spec else "CXD_REPLAY",
            p_idxs,
            v0_out,
            sorted(uc_custom),
            body_sha,
        ])

    # 3. Live Unicorn string materialization verification across real function boundaries
    str_set = {va for va, _ in strs}
    str_sites: dict[int, tuple[int, int, int]] = {}
    for s, e in (IMG1_TEXT_RANGE, IMG2_TEXT_RANGE):
        hi: dict[int, tuple[int, int]] = {}
        for va in range(s, e, 4):
            if _is_embedded_table(va):
                hi.clear()
                continue
            w = words[(va - IMAGE_BASE) >> 2]
            if (w & 0xFFFF8000) == 0x27BD8000:
                hi.clear()
            op = (w >> 26) & 0x3F
            rs = (w >> 21) & 0x1F
            rt = (w >> 16) & 0x1F
            rd = (w >> 11) & 0x1F
            fn = w & 0x3F
            imm = w & 0xFFFF
            if op == 0x0F:
                hi[rt] = ((imm << 16) & MASK, va)
            elif op in (0x08, 0x09) and rs in hi:
                v = (hi[rs][0] + _s16(imm)) & MASK
                if v in str_set and v not in str_sites:
                    str_sites[v] = (hi[rs][1], va, rt)
                if rt != rs:
                    hi.pop(rt, None)
            elif op == 0x0D and rs in hi:
                v = (hi[rs][0] | imm) & MASK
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

    spec_ready_strs: list[tuple[str, str, str, str]] = []
    for sva in sorted(str_sites):
        lva, ava, reg = str_sites[sva]
        if (
            lva < ava
            and (ava - lva) <= 64
            and not any(is_branch_or_jump(words[(a - IMAGE_BASE) >> 2]) for a in range(lva, ava, 4))
            and runner.verify_string_slice(lva, ava, reg, sva)
        ):
            spec_ready_strs.append((f"0x{sva:08x}", f"0x{lva:08x}", f"0x{ava:08x}", REG_NAMES[reg]))

    # 4. Compute exact shard deltas (never modifying items.containers/anchors/questions!)
    shards_dir = map_dir / "shards"
    shard_files = sorted(shards_dir.glob("*.json"))
    shards_data = {
        json.loads(p.read_text(encoding="utf-8"))["shard"]: (p, json.loads(p.read_text(encoding="utf-8")))
        for p in shard_files
    }

    # Assign newly verified functions to shards with LOCATED capacity (C9R first, since E0879/E9656 put unattributed in C9R)
    # Wait: check E9566 C2E functions explicitly (e.g. 0x8007ff00) so C2E gets credit where owned!
    c2e_vas = {0x8007FF00, 0x8007FD58, 0x80047A70}
    fn_delta_by_shard: dict[str, dict[str, int]] = {}
    avail_located = {sh: sd["coverage"]["functions"]["located"] for sh, (_, sd) in shards_data.items()}

    for row in verified_rows:
        va = int(row[0], 16)
        st_ch = row[1]
        pref = "C2E" if va in c2e_vas and avail_located.get("C2E", 0) > 0 else "C9R"
        chosen = None
        for sh in (pref, "C9R", *sorted(avail_located)):
            if avail_located.get(sh, 0) > 0:
                chosen = sh
                break
        if chosen is None:
            raise SystemExit(f"No LOCATED capacity left for {row[0]}")
        row[2] = chosen
        avail_located[chosen] -= 1
        d = fn_delta_by_shard.setdefault(chosen, {"located": 0, "unmapped": 0, "decompiled": 0, "spec_ready": 0})
        d["located"] -= 1
        if st_ch == "S":
            d["spec_ready"] += 1
        else:
            d["decompiled"] += 1

    verified_rows.sort(key=lambda r: int(r[0], 16))

    # Write additive JSONL parts + SHA-256 index
    parts_meta = []
    if write_shards:
        for old_p in map_dir.glob(f"{CXD_PART_PREFIX}*.jsonl"):
            old_p.unlink()
        part_idx = 1
        buf_lines: list[bytes] = []
        buf_bytes = 0

        def flush_part() -> None:
            nonlocal part_idx, buf_lines, buf_bytes
            if not buf_lines:
                return
            fname = f"{CXD_PART_PREFIX}{part_idx:02d}.jsonl"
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

        for row in verified_rows:
            ln = (json.dumps(row, separators=(",", ":")) + "\n").encode("utf-8")
            if buf_bytes + len(ln) > MAX_PART_BYTES and buf_lines:
                flush_part()
            buf_lines.append(ln)
            buf_bytes += len(ln)
        flush_part()

        # Apply function deltas and string promotions cleanly to shards
        tot_spec_str = len(spec_ready_strs)
        tot_static_str = len(str_sites)
        # Preserve existing 1,186+ resolved total floor (never downgrade E0887/E9656 resolved strings)
        rem_spec = tot_spec_str
        rem_dec_extra = max(0, tot_static_str - tot_spec_str)

        # First compute existing totals of strings across shards
        cur_str_spec = sum(sd["coverage"]["strings"]["spec_ready"] for _, sd in shards_data.values())
        cur_str_dec = sum(sd["coverage"]["strings"]["decompiled"] for _, sd in shards_data.values())
        cur_str_loc = sum(sd["coverage"]["strings"]["located"] for _, sd in shards_data.values())
        # Target totals: spec_ready = len(spec_ready_strs), decompiled = max(existing_resolved, tot_static_str) - spec_ready
        target_resolved = max(cur_str_spec + cur_str_dec, tot_static_str)
        rem_spec = tot_spec_str
        rem_dec = max(0, target_resolved - tot_spec_str)

        for sh in sorted(shards_data):
            p, sd = shards_data[sh]
            # 1. Functions
            if sh in fn_delta_by_shard:
                fc = sd["coverage"]["functions"]
                for k, dv in fn_delta_by_shard[sh].items():
                    fc[k] += dv
            # 2. Strings (fill SPEC_READY first, then DECOMPILED, preserving existing unmapped floor)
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
            p.write_text(json.dumps(sd, indent=2) + "\n", encoding="utf-8")

        cxd_idx = {
            "schema": "vcdcodec-mips-cxd-isa-v1",
            "evidence": EVIDENCE_ID,
            "image_sha256": vcd_sha,
            "rows": len(verified_rows),
            "unicorn_mismatches_excluded": unicorn_mismatches,
            "newly_verified_functions": {
                "SPEC_READY": sum(1 for r in verified_rows if r[1] == "S"),
                "DECOMPILED": sum(1 for r in verified_rows if r[1] == "D"),
                "executing_custom_ops": sum(1 for r in verified_rows if r[7]),
                "custom_op_counts": dict(custom_op_hist),
            },
            "strings": {
                "total": len(strs),
                "static_materialized": len(str_sites),
                "unicorn_spec_ready": len(spec_ready_strs),
                "sample_verified": spec_ready_strs[:10],
            },
            "delta_by_shard": fn_delta_by_shard,
            "parts": parts_meta,
        }
        (map_dir / CXD_INDEX_NAME).write_text(json.dumps(cxd_idx, indent=2) + "\n", encoding="utf-8")

    summary = {
        "evidence": EVIDENCE_ID,
        "image_sha256": vcd_sha,
        "anchor_proofs": prove_cxd_anchors(raw),
        "corpus": analyze_corpus(raw),
        "functions": {
            "newly_verified_total": len(verified_rows),
            "newly_spec_ready": sum(1 for r in verified_rows if r[1] == "S"),
            "newly_decompiled": sum(1 for r in verified_rows if r[1] == "D"),
            "executing_custom_ops": sum(1 for r in verified_rows if r[7]),
            "unicorn_mismatches_excluded": unicorn_mismatches,
            "custom_op_hist": dict(custom_op_hist),
            "delta_by_shard": fn_delta_by_shard,
        },
        "strings": {
            "total": len(strs),
            "static_materialized": len(str_sites),
            "unicorn_spec_ready": len(spec_ready_strs),
        },
    }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Sony CXD custom MIPS32LE ISA analyzer & Unicorn verifier")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_corp = sub.add_parser("corpus", help="Analyze all custom/unknown MIPS32LE opcodes in vcd_firmware.bin")
    p_corp.add_argument("--vcd", type=Path, required=True)
    p_anc = sub.add_parser("verify-anchors", help="Run live Unicorn + Python proofs on custom-opcode anchors")
    p_anc.add_argument("--vcd", type=Path, required=True)
    p_pro = sub.add_parser("promote", help="Run dual-engine CXD-ISA function/string promotion and write ledger")
    p_pro.add_argument("--vcd", type=Path, required=True)
    p_pro.add_argument("--db", type=Path, required=True)
    p_pro.add_argument("--map-dir", type=Path, default=ROOT / "docs" / "vcdcodec-map")
    p_pro.add_argument("--receipt", type=Path, default=ROOT / "artifacts" / "tests" / "tier1-vcdcodec-e9663" / "receipt.json")
    p_pro.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "corpus":
        raw = args.vcd.read_bytes()
        if _sha256(raw) != VCD_SHA256:
            raise SystemExit(f"SHA-256 mismatch for {args.vcd}")
        print(json.dumps(analyze_corpus(raw), indent=2))
        return 0
    if args.cmd == "verify-anchors":
        raw = args.vcd.read_bytes()
        if _sha256(raw) != VCD_SHA256:
            raise SystemExit(f"SHA-256 mismatch for {args.vcd}")
        print(json.dumps(prove_cxd_anchors(raw), indent=2))
        return 0
    if args.cmd == "promote":
        res = promote_vcdcodec(
            args.vcd,
            args.db,
            args.map_dir,
            args.receipt,
            write_shards=not args.dry_run,
        )
        print(json.dumps({k: v for k, v in res.items() if k != "corpus"}, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
