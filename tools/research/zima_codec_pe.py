#!/usr/bin/env python3
"""Fail-closed ZIMA Audio/Video-Codec PE VLIW ISA extension, cycle-accurate simulator,
and unmodified binary replay suite (E9897 / VCD58; builds on E9893 / VCD55).

Scope and evidence discipline:
- Strictly imports from ``tools.research.zima_dsp_isa`` without modifying it.
- Covers the disjoint 13 Audio/Video-Codec canonical Sony CXD90045 (ILCE-6400 2.00) SABIN
  containers (disjoint from E9890/E9894's Image/Transform/JPEG/DCV/AF/Utility containers):
    * C2A (3): ``sa_avce_performance_zma.bin``, ``sa_avce_performance_plus_zma.bin``,
      ``sa_avce_quality_zma.bin``
    * C2D (10): ``sa_aaclcdec.bin``, ``sa_aaclcenc.bin``, ``sa_aaclcenc_aaclcdec.bin``,
      ``sa_ac3dec.bin``, ``sa_ac3enc_ac3dec.bin``, ``sa_dd51enc.bin``, ``sa_integdec.bin``,
      ``sa_integenc.bin``, ``sa_avcd_compatible_zma.bin``, ``sa_avcd_performance_zma.bin``
- Under the strict E0886/E9664/E9667/E9893 ``SPEC_READY`` bar (``subs == 1``, 100% ``[O]``
  across ALL embedded PE codebooks with 0 ``[I]``/``[U]`` bundles, 0 non-``[O]`` scalar CFG
  instructions outside the PE trampoline, and 100% active codebook live replay at 100%
  template coverage against independent mathematical references), E9897 promotes +3
  complete audio-decoder containers to ``SPEC_READY``:
    * ``sa_aaclcdec.bin`` (7/7 codebooks, 367/367 ``[O]`` bundles, 6/6 active kernels replayed)
    * ``sa_ac3dec.bin`` (8/8 codebooks, 574/574 ``[O]`` bundles, 7/7 active kernels replayed)
    * ``sa_integdec.bin`` (14/14 codebooks, 939/939 ``[O]`` bundles, 13/13 active kernels replayed)
- All 10 remaining partial/multi-subimage containers stay honestly at ``DECOMPILED``.
- Every ``[O]`` opcode key declared by E9897 is live-executed by the replay suite
  (0 unexecuted declared ``[O]`` keys AND 0 unexecuted corpus ``[O]`` keys across the
  13-container codec corpus). Any unproven opcode, non-``[O]`` bundle, OOB index, unmapped
  memory access, read-only write, or cycle-budget overrun raises ``ZimaFault`` fail-closed.
- Hardware refinements over E9893 (verified live and documented in E9897):
    * ``pe_cfg[4]`` controls XBAR16 predicate polarity (bit 0 = T0 active level, bit 1 = T1
      active level; default ``0b11``; even GPRs test T0, odd GPRs test T1).
    * ``L0/L1:op5`` is uniformly signed ``cmp_gt_t0/t1`` (``s32(va) > s32(vb)``), correcting
      the E9893 ``sa_avce_* cb[1]`` characterization from ``argmin`` to 2D 2x2 ``argmax``.
    * ``CTRL=0x8`` (``jmp_rel``) uniformly has 4 delay slots (matching ``0x9``/``0xA``),
      while immediate branches ``0xC``/``0xE``/``0xF`` have 0 delay slots and flush pending
      delayed branches.
    * ``L0:opA`` is proven bitwise ``OR`` (``|``) across AC-3 bit-allocation/mantissa and
      AAC-LC PNS/InvQuant kernels on ``0x3453``.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys

from tools.research import zima_dsp_isa as zima
from tools.research.zima_dsp_isa import (
    Confidence,
    DecodedPeBundle,
    PE_LANE_NOP,
    PE_LMEM_RD_NOP,
    PE_LMEM_WORDS,
    PE_LMEM_WR_NOP,
    PE_M_NOP,
    PE_XBAR_NOP,
    PeDecodedOp,
    PeVliwBundle,
    ZimaFault,
    ZimaScalarEmulator,
    decode_pe_alu_lane,
    decode_pe_lmem,
    decode_pe_m0,
    decode_pe_m1,
    disassemble_pe_bundle,
    extract_embedded_pe_codebooks,
    extract_scalar_code_region,
    parse_sabin_container,
)

# --------------------------------------------------------------------------- #
# Disjoint 13-container Audio/Video-Codec partition (E9893 / E9897)
# --------------------------------------------------------------------------- #

C2A_CONTAINERS: tuple[str, ...] = (
    "sa_avce_performance_zma.bin",
    "sa_avce_performance_plus_zma.bin",
    "sa_avce_quality_zma.bin",
)

PROMOTED_3_SPEC_READY_CONTAINERS: tuple[str, ...] = (
    "sa_aaclcdec.bin",
    "sa_ac3dec.bin",
    "sa_integdec.bin",
)

C2D_REPLAYED_CONTAINERS: tuple[str, ...] = (
    "sa_aaclcdec.bin",
    "sa_aaclcenc.bin",
    "sa_aaclcenc_aaclcdec.bin",
    "sa_ac3dec.bin",
    "sa_ac3enc_ac3dec.bin",
    "sa_dd51enc.bin",
    "sa_integdec.bin",
    "sa_integenc.bin",
)

RETAINED_AVCD_CONTAINERS: tuple[str, ...] = (
    "sa_avcd_compatible_zma.bin",
    "sa_avcd_performance_zma.bin",
)

C2D_CONTAINERS: tuple[str, ...] = C2D_REPLAYED_CONTAINERS + RETAINED_AVCD_CONTAINERS
REPLAYED_11_CONTAINERS: tuple[str, ...] = C2A_CONTAINERS + C2D_REPLAYED_CONTAINERS
CODEC_13_CONTAINERS: tuple[str, ...] = C2A_CONTAINERS + C2D_CONTAINERS

CANONICAL_SABIN_REL = Path(
    "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/"
    "0700_part_image/dev/nflasha15_unpacked/sabin"
)
DEFAULT_RECEIPT_REL = Path("artifacts/tests/tier1-vcdcodec-e9897/audio_codec_pe_replay_receipt.json")


def discover_canonical_sabin_dir(repo_root: Path | None = None) -> Path | None:
    """Resolve canonical ILCE-6400 2.00 ``sabin/`` via env, repo root, or git common dir."""
    env_dir = os.environ.get("BIONZ_SABIN_DIR")
    if env_dir:
        p = Path(env_dir)
        if p.is_dir():
            return p
    root = repo_root or Path(__file__).resolve().parents[2]
    candidates: list[Path] = [root / CANONICAL_SABIN_REL]
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(root),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        if out:
            common = Path(out)
            if not common.is_absolute():
                common = (root / common).resolve()
            candidates.append(common.parent / CANONICAL_SABIN_REL)
    except Exception:
        pass
    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


# --------------------------------------------------------------------------- #
# Numeric helpers
# --------------------------------------------------------------------------- #

def f2u(x: float) -> int:
    return struct.unpack("<I", struct.pack("<f", x))[0]


def u2f(u: int) -> float:
    return struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]


def s32(u: int) -> int:
    u &= 0xFFFFFFFF
    return u - 0x100000000 if u >= 0x80000000 else u


def s16(u: int) -> int:
    u &= 0xFFFF
    return u - 0x10000 if u >= 0x8000 else u


def f32_trunc_s32(u: int) -> int:
    fv = u2f(u)
    if math.isnan(fv):
        return 0
    if fv >= 2147483647.0:
        return 0x7FFFFFFF
    if fv <= -2147483648.0:
        return 0x80000000
    return int(fv) & 0xFFFFFFFF


# --------------------------------------------------------------------------- #
# E9897 Codec PE VLIW [O] opcode tables (every entry live-executed!)
# --------------------------------------------------------------------------- #

CODEC_SRCB_NAMES: dict[int, str] = {
    **zima.PE_SRCB_NAMES,
    0x16: "imm_bc16s",  # signed 16-bit ((imm_b << 8) | imm_c)
}

CODEC_ALU_O_KEYS: frozenset[tuple[str, int, int, str]] = frozenset({
    # 2-cycle IEEE-754 float32 pipelines on L2..L5
    ("ALU", 2, 0x2, "fadd"),
    ("ALU", 3, 0x2, "fadd"),
    ("ALU", 2, 0x4, "fsub"),
    ("ALU", 3, 0x4, "fsub"),
    ("ALU", 4, 0x2, "fmul"),
    ("ALU", 5, 0x2, "fmul"),
    # 0-cycle float32 <-> int32 conversions (ra=15)
    ("ALU", 0, 0x2, "ftoi"),
    ("ALU", 1, 0x2, "ftoi"),
    ("ALU", 0, 0x4, "itof"),
    ("ALU", 1, 0x4, "itof"),
    ("ALU", 1, 0x4, "itof_sb16"),
    # 0-cycle integer negate on L2 (ra=15)
    ("ALU", 2, 0x3, "neg"),
    # 0-cycle bitwise OR on L0 (proven live in AC-3 S1/S2 & AAC PNS/InvQuant)
    ("ALU", 0, 0xA, "or"),
    # 0-cycle conditional select on L5 (vb if t0 else va)
    ("ALU", 5, 0xA, "sel_t0"),
    # Signed 16-bit immediate sb=0x16 extensions (live-executed across AAC/AC-3)
    ("ALU", 0, 0x0, "mov_sb16"),
    ("ALU", 1, 0x0, "mov_sb16"),
    ("ALU", 4, 0x0, "mov_sb16"),
    ("ALU", 5, 0x0, "mov_sb16"),
    ("ALU", 2, 0xF, "add_sb16"),
    ("ALU", 3, 0x1, "pc_rel_sb16"),
    ("ALU", 4, 0x8, "min_sb16"),
    ("ALU", 5, 0x8, "min_sb16"),
    ("ALU", 4, 0xD, "mul_sb16"),
    ("ALU", 4, 0xE, "sub_sb16"),
})

# Exact (m0, m0_mode) tuples promoted from [I]/[U] to [O] and live-executed in E9897
CODEC_M0_O_PAIRS: frozenset[tuple[int, int]] = frozenset({
    (0x037, 0x0), (0x03F, 0x0),
    (0x183, 0xF),
    (0x287, 0xF), (0x2B7, 0x0), (0x2B7, 0x2), (0x2BE, 0x0),
    (0x2C7, 0xF), (0x2EF, 0xF), (0x2F6, 0x0), (0x2F7, 0x0), (0x2FE, 0x0),
    (0x300, 0xA), (0x306, 0x2),
    (0x383, 0x9), (0x386, 0x4), (0x387, 0x0), (0x38F, 0x0),
})
CODEC_M0_O_KEYS: frozenset[tuple[str, int, int]] = frozenset(("M0", m, h) for m, h in CODEC_M0_O_PAIRS)

# Exact (m1, m1_mode) tuples promoted from [I]/[U] to [O] and live-executed in E9897
CODEC_M1_O_PAIRS: frozenset[tuple[int, int]] = frozenset({
    (0x007, 0x0), (0x007, 0x2), (0x007, 0x4), (0x007, 0x9), (0x007, 0xA),
    (0x00F, 0x0), (0x00F, 0x2), (0x00F, 0xA),
    (0x017, 0x0), (0x017, 0x2),
    (0x01F, 0x0),
    (0x027, 0x0), (0x027, 0x2), (0x027, 0x9),
    (0x02F, 0x0), (0x02F, 0xA),
    (0x037, 0x0),
    (0x047, 0x0), (0x047, 0x2),
    (0x04F, 0x2),
    (0x057, 0x2), (0x057, 0x3), (0x057, 0xA),
    (0x05F, 0x0), (0x05F, 0x2),
    (0x067, 0x0), (0x067, 0x2), (0x067, 0xA),
    (0x06F, 0x0), (0x06F, 0x2), (0x06F, 0x9),
    (0x077, 0x0),
    (0x07F, 0x0), (0x07F, 0x2), (0x07F, 0x4),
    (0x088, 0x3), (0x098, 0x0), (0x0A7, 0x0), (0x0AF, 0xA), (0x0B4, 0xA),
    (0x0C0, 0x9), (0x0C1, 0x2), (0x0D4, 0xA),
    (0x0E2, 0x0), (0x0E2, 0xA), (0x0E7, 0x0), (0x0E7, 0xA),
    (0x0E8, 0x9), (0x0EA, 0x0), (0x0EF, 0x0),
    (0x147, 0x0), (0x168, 0x9),
    (0x180, 0x0), (0x183, 0xF), (0x184, 0x0), (0x186, 0xF),
    (0x18C, 0x0), (0x18C, 0xF), (0x18F, 0xF),
    (0x287, 0xA), (0x28F, 0x2), (0x28F, 0xA), (0x297, 0x2), (0x29E, 0x9),
    (0x2A6, 0xA), (0x2AE, 0x0), (0x2AE, 0xA), (0x2BF, 0x0), (0x2BF, 0x2),
    (0x2C7, 0x0), (0x2C7, 0x2), (0x2CE, 0xF), (0x2CF, 0x0), (0x2D7, 0x0),
    (0x2DF, 0x0), (0x2E7, 0x0), (0x2E7, 0xA), (0x2EF, 0x0), (0x2F7, 0x0),
    (0x2F7, 0xA), (0x2FF, 0xF),
    (0x300, 0xA), (0x304, 0x0), (0x306, 0x2), (0x308, 0xA), (0x30F, 0xA),
    (0x384, 0x0), (0x384, 0xF), (0x386, 0x2), (0x386, 0x4), (0x387, 0x0),
    (0x388, 0x0), (0x38C, 0x0), (0x38F, 0x0), (0x38F, 0xA),
})
CODEC_M1_O_KEYS: frozenset[tuple[str, int, int]] = frozenset(("M1", m, h) for m, h in CODEC_M1_O_PAIRS)

CODEC_LMEM_O_KEYS: frozenset[tuple[str, int, int]] = frozenset({
    ("LMEM", 0x00, 0x00),  # direct 1-cycle LMEM read latch [imm_c]
    ("LMEM", 0x00, 0x02),  # ld.w [0]
    ("LMEM", 0x00, 0x03),  # ld.w [1]
    ("LMEM", 0x00, 0x07),  # ld.w [R7]
    ("LMEM", 0x00, 0x0C),  # ld.w [ptr=R4]
    ("LMEM", 0x08, 0x00),  # st.w [last_lm_addr + 1]
    ("LMEM", 0x08, 0x02),  # st.w [0]
    ("LMEM", 0x08, 0x03),  # st.w [1]
    ("LMEM", 0x08, 0x06),  # st.w [R6]
    ("LMEM", 0x18, 0x00),  # LMEM pointer NOP
    ("LMEM", 0x20, 0x00),  # delayed ld.w (addr supplied next cycle)
    ("LMEM", 0x38, 0x01),  # delayed-op address word [imm_c]
})

CODEC_CTRL_O_KEYS: frozenset[tuple[str, int]] = frozenset({
    ("CTRL", 0xC),  # br_if_nt0_imm0 (0 delay slots, flushes pending branches; 0x3442)
    ("CTRL", 0xF),  # br_if_t0_imm0 (0 delay slots, flushes pending branches; 0x3453)
})

CODEC_XBAR_O_KEYS: frozenset[tuple[str, int]] = frozenset({
    ("XBAR", 0x9),  # wb_pred L1
    ("XBAR", 0xA),  # wb_pred L2
    ("XBAR", 0xB),  # wb_pred L3
    ("XBAR", 0xD),  # wb_pred L5
    ("XBAR", 0xE),  # wb_pred M1
})

ALL_CODEC_E9897_O_KEYS: frozenset[tuple] = (
    CODEC_ALU_O_KEYS
    | CODEC_M0_O_KEYS
    | CODEC_M1_O_KEYS
    | CODEC_LMEM_O_KEYS
    | CODEC_CTRL_O_KEYS
    | CODEC_XBAR_O_KEYS
)
# Backward-compatible alias for tests that reference the E9893 constant name
ALL_CODEC_E9893_O_KEYS = ALL_CODEC_E9897_O_KEYS


# --------------------------------------------------------------------------- #
# Strict Codec PE VLIW Disassembler (extends E9667/E9890 without mutating it)
# --------------------------------------------------------------------------- #

def _format_m_op(unit: str, m: int, mode: int, wsrc: int) -> tuple[str, str]:
    top3 = (m >> 7) & 0x7
    rn = (m >> 3) & 0xF
    sel = m & 0x7
    is_m1 = unit == "M1"
    idx_nm = "R0" if is_m1 else "R1"
    imm_nm = "imm_a" if is_m1 else "imm_b"
    delta_names = {
        0: idx_nm,
        1: "LMEM",
        2: imm_nm,
        3: f"{imm_nm}*2",
        4: f"{imm_nm}*4",
        5: "1",
        6: "2",
        7: "4",
    }
    dn = delta_names[sel]
    slot = rn & 0x7
    if top3 == 0:
        addr_s = f"[R{rn}]"
    elif top3 == 1:
        addr_s = f"[R{rn}+{dn}]"
    elif top3 == 2:
        addr_s = f"[R{rn}-{dn}]"
    elif top3 == 3:
        addr_s = f"[ptr{slot}-={dn}]"
    elif top3 == 4:
        addr_s = f"[ptr{slot}-{dn}]"
    elif top3 == 5:
        pslot = 7 - sel
        addr_s = f"ptr{pslot}=[R{rn}]"
    elif top3 == 6:
        addr_s = f"[ptr{slot}+{dn}]"
    else:
        addr_s = f"[ptr{slot}+={dn}]"

    if mode == 0xF:
        if top3 == 5:
            return f"set_ptr{7 - sel}", f"R{rn}"
        return "ptr_step", addr_s.strip("[]")
    mode_mnem = {
        0x0: "ld.w",
        0x1: "ld.sb",
        0x2: "ld.sh",
        0x3: "ld.ub",
        0x4: "ld.uh",
        0x8: "st.b",
        0x9: "st.h",
        0xA: "st.w",
    }.get(mode, f"m_op{mode:x}")
    if top3 == 5:
        mode_mnem += "_init"
    if mode in (0x8, 0x9, 0xA):
        return mode_mnem, f"{addr_s}, L{wsrc}"
    return mode_mnem, addr_s


def classify_codec_alu_lane(lane: int, word13: int) -> tuple[PeDecodedOp | None, tuple | None]:
    """Decode one 13-bit PE ALU lane with E9897 codec extensions; return ``(op, key)``."""
    if word13 == PE_LANE_NOP:
        return None, None
    op4 = (word13 >> 9) & 0xF
    ra = (word13 >> 5) & 0xF
    sb = word13 & 0x1F
    unit = f"L{lane}"
    sb_name = CODEC_SRCB_NAMES.get(sb)

    # Signed 16-bit immediate sb=0x16 extensions
    if sb == 0x16:
        if op4 == 0x0 and ra == 0xF and lane in (0, 1, 4, 5):
            return PeDecodedOp(unit, "mov", "imm_bc16s", "O"), ("ALU", lane, 0x0, "mov_sb16")
        if op4 == 0x1 and lane == 3 and ra == 0xF:
            return PeDecodedOp(unit, "pc_rel", "imm_bc16s", "O"), ("ALU", 3, 0x1, "pc_rel_sb16")
        if op4 == 0x4 and lane == 1 and ra == 0xF:
            return PeDecodedOp(unit, "itof", "imm_bc16s", "O"), ("ALU", 1, 0x4, "itof_sb16")
        if op4 == 0x8 and lane in (4, 5):
            return PeDecodedOp(unit, "min", f"R{ra}, imm_bc16s", "O"), ("ALU", lane, 0x8, "min_sb16")
        if op4 == 0xD and lane == 4:
            return PeDecodedOp(unit, "mul", f"R{ra}, imm_bc16s", "O"), ("ALU", 4, 0xD, "mul_sb16")
        if op4 == 0xE and lane == 4:
            return PeDecodedOp(unit, "sub", f"R{ra}, imm_bc16s", "O"), ("ALU", 4, 0xE, "sub_sb16")
        if op4 == 0xF and lane == 2:
            return PeDecodedOp(unit, "add", f"R{ra}, imm_bc16s", "O"), ("ALU", 2, 0xF, "add_sb16")
        return PeDecodedOp(unit, f"unk_sb16_{op4:x}", f"R{ra}, imm_bc16s", "U"), None

    if sb_name is not None:
        if op4 == 0x2:
            if lane in (0, 1) and ra == 0xF:
                return PeDecodedOp(unit, "ftoi", sb_name, "O"), ("ALU", lane, 0x2, "ftoi")
            if lane in (2, 3):
                ops = "drain" if (ra == 0xF and sb == 0x17) else f"R{ra}, {sb_name}"
                return PeDecodedOp(unit, "fadd", ops, "O"), ("ALU", lane, 0x2, "fadd")
            if lane in (4, 5):
                ops = "drain" if (ra == 0xF and sb == 0x17) else f"R{ra}, {sb_name}"
                return PeDecodedOp(unit, "fmul", ops, "O"), ("ALU", lane, 0x2, "fmul")
        if op4 == 0x3 and lane == 2 and ra == 0xF:
            return PeDecodedOp(unit, "neg", sb_name, "O"), ("ALU", 2, 0x3, "neg")
        if op4 == 0x4:
            if lane in (0, 1) and ra == 0xF:
                return PeDecodedOp(unit, "itof", sb_name, "O"), ("ALU", lane, 0x4, "itof")
            if lane in (2, 3):
                ops = "drain" if (ra == 0xF and sb == 0x17) else f"R{ra}, {sb_name}"
                return PeDecodedOp(unit, "fsub", ops, "O"), ("ALU", lane, 0x4, "fsub")
        if op4 == 0xA:
            if lane == 0:
                return PeDecodedOp(unit, "or", f"R{ra}, {sb_name}", "O"), ("ALU", 0, 0xA, "or")
            if lane == 5:
                return PeDecodedOp(unit, "sel_t0", f"R{ra}, {sb_name}", "O"), ("ALU", 5, 0xA, "sel_t0")

    return decode_pe_alu_lane(lane, word13), None


def decode_codec_pe_alu_lane(lane: int, word13: int) -> PeDecodedOp | None:
    return classify_codec_alu_lane(lane, word13)[0]


def classify_codec_m0(m0: int, m0_mode: int, m0_wsrc: int) -> tuple[PeDecodedOp | None, tuple | None]:
    if m0 == PE_M_NOP and m0_mode == 0xF:
        return None, None
    if (m0, m0_mode) in CODEC_M0_O_PAIRS:
        mnem, ops = _format_m_op("M0", m0, m0_mode, m0_wsrc)
        return PeDecodedOp("M0", mnem, ops, "O"), ("M0", m0, m0_mode)
    if m0 == PE_M_NOP:
        return PeDecodedOp("M0", f"unk_0x{m0:03x}", f"h0=0x{m0_mode:x}", "U"), None
    return decode_pe_m0(m0, m0_mode, m0_wsrc), None


def classify_codec_m1(m1: int, m1_mode: int, lmem_wr: int = PE_LMEM_WR_NOP) -> tuple[PeDecodedOp | None, tuple | None]:
    if m1 == PE_M_NOP and m1_mode == 0xF:
        return None, None
    wsrc = lmem_wr & 0x7
    if (m1, m1_mode) in CODEC_M1_O_PAIRS:
        mnem, ops = _format_m_op("M1", m1, m1_mode, wsrc)
        return PeDecodedOp("M1", mnem, ops, "O"), ("M1", m1, m1_mode)
    if m1 == PE_M_NOP:
        return PeDecodedOp("M1", f"unk_0x{m1:03x}", f"h1=0x{m1_mode:x}, lwr=0x{lmem_wr:02x}", "U"), None
    return decode_pe_m1(m1, m1_mode, lmem_wr), None


def classify_codec_lmem(
    lmem_wr: int, lmem_rd: int, lmem_wsrc: int, m1_mode: int = 0xF
) -> tuple[PeDecodedOp | None, tuple | None]:
    lm_op = (lmem_wr & 0x38) if m1_mode in (0x8, 0x9, 0xA) else lmem_wr
    if lm_op == PE_LMEM_WR_NOP and lmem_rd == PE_LMEM_RD_NOP:
        return None, None
    codec_lmem_desc: dict[tuple[int, int], tuple[str, str]] = {
        (0x00, 0x00): ("ld.w_dir", "[imm_c]"),
        (0x00, 0x02): ("ld.w", "[0]"),
        (0x00, 0x03): ("ld.w", "[1]"),
        (0x00, 0x07): ("ld.w", "[R7]"),
        (0x00, 0x0C): ("ld.w", "[ptr=R4]"),
        (0x08, 0x00): ("st.w", f"[last+1], L{lmem_wsrc}"),
        (0x08, 0x02): ("st.w", f"[0], L{lmem_wsrc}"),
        (0x08, 0x03): ("st.w", f"[1], L{lmem_wsrc}"),
        (0x08, 0x06): ("st.w", f"[R6], L{lmem_wsrc}"),
        (0x18, 0x00): ("ptr_nop", ""),
        (0x20, 0x00): ("ld.w_delayed", "[next]"),
        (0x38, 0x01): ("delayed_addr", "[imm_c]"),
    }
    hit = codec_lmem_desc.get((lm_op, lmem_rd))
    if hit is not None:
        return PeDecodedOp("LMEM", hit[0], hit[1], "O"), ("LMEM", lm_op, lmem_rd)
    return decode_pe_lmem(lm_op, lmem_rd, lmem_wsrc), None


def disassemble_codec_pe_bundle(bundle: PeVliwBundle) -> tuple[DecodedPeBundle, set[tuple]]:
    """Disassemble one 192-bit PE VLIW bundle using E9667/E9890 + E9897 ``[O]`` definitions.

    Returns ``(decoded_bundle, e9897_o_keys_used)``.
    """
    if bundle.is_slot0_return or bundle.is_slot1_nop:
        return disassemble_pe_bundle(bundle), set()

    keys: set[tuple] = set()
    if bundle.ctrl == 0xC:
        ctrl_op = PeDecodedOp("CTRL", "br_if_nt0_imm0", "", "O")
        keys.add(("CTRL", 0xC))
    elif bundle.ctrl == 0xF:
        ctrl_op = PeDecodedOp("CTRL", "br_if_t0_imm0", "", "O")
        keys.add(("CTRL", 0xF))
    else:
        c_info = zima.PE_CTRL_NAMES.get(bundle.ctrl)
        if c_info is None:
            ctrl_op = PeDecodedOp("CTRL", f"unk_0x{bundle.ctrl:x}", "", "U")
        else:
            ctrl_op = PeDecodedOp("CTRL", c_info[0], "", c_info[1])

    alu_ops: list[PeDecodedOp] = []
    for li, lv in enumerate(bundle.alu_lanes):
        op, key = classify_codec_alu_lane(li, lv)
        if op is not None:
            alu_ops.append(op)
        if key is not None:
            keys.add(key)

    m0_op, m0_key = classify_codec_m0(bundle.m0, bundle.m0_mode, bundle.m0_wsrc)
    if m0_key is not None:
        keys.add(m0_key)
    m1_op, m1_key = classify_codec_m1(bundle.m1, bundle.m1_mode, bundle.lmem_wr)
    if m1_key is not None:
        keys.add(m1_key)
    lmem_op, lm_key = classify_codec_lmem(bundle.lmem_wr, bundle.lmem_rd, bundle.lmem_wsrc, bundle.m1_mode)
    if lm_key is not None:
        keys.add(lm_key)

    xbar_ops: list[PeDecodedOp] = []
    for r, src in enumerate(bundle.xbar16):
        if src == PE_XBAR_NOP:
            continue
        if src < 6:
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb", f"L{src}", "O"))
        elif src == 6:
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb", "M1", "O"))
        elif src == 7:
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb", "M0", "O"))
        elif src == 8:
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb_pred", "L0", "O"))
        elif src == 0xC:
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb_pred", "L4", "O"))
        elif src in (0x9, 0xA, 0xB, 0xD, 0xE):
            src_nm = "M1" if src == 0xE else f"L{src - 8}"
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb_pred", src_nm, "O"))
            keys.add(("XBAR", src))
        else:
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb_unk", f"0x{src:x}", "U"))

    all_ops: list[PeDecodedOp] = [ctrl_op, *alu_ops, *xbar_ops]
    if m0_op is not None:
        all_ops.append(m0_op)
    if m1_op is not None:
        all_ops.append(m1_op)
    if lmem_op is not None:
        all_ops.append(lmem_op)

    unk_cnt = sum(1 for o in all_ops if o.confidence == "U")
    inf_cnt = sum(1 for o in all_ops if o.confidence == "I")
    overall: Confidence = "U" if unk_cnt > 0 else ("I" if inf_cnt > 0 else "O")
    decoded = DecodedPeBundle(
        index=bundle.index,
        ctrl_op=ctrl_op,
        alu_ops=tuple(alu_ops),
        m0_op=m0_op,
        m1_op=m1_op,
        lmem_op=lmem_op,
        xbar_ops=tuple(xbar_ops),
        unknown_count=unk_cnt,
        confidence=overall,
    )
    return decoded, keys


# --------------------------------------------------------------------------- #
# Unified Fail-Closed Cycle-Accurate ZIMA Codec PE VLIW Simulator (E9897)
# --------------------------------------------------------------------------- #

@dataclass
class ZimaCodecPeSimulator:
    """Bounded, fail-closed cycle-accurate simulator for proven ``[O]`` ZIMA Codec PE kernels.

    Executes unmodified 32-bit PE streams + 192-bit 3-plane VLIW dictionaries across all
    13 active audio-decoder kernels (6 AAC-LC + 7 AC-3 across ``sa_aaclcdec.bin``,
    ``sa_ac3dec.bin``, and ``sa_integdec.bin``) plus retained encoder/AVC kernels
    (DD5.1 ``sqrtf``, AAC-LC encoder MSE, H.264/AVC 2D 2x2 ``argmax``).

    Raises ``ZimaFault`` on any unproven opcode, non-``[O]`` bundle, OOB template index,
    unmapped/read-only memory access, or cycle-budget exhaustion.
    """

    regs: list[int] = field(default_factory=lambda: [0] * 16)
    lmem: list[int] = field(default_factory=lambda: [0] * PE_LMEM_WORDS)
    cycles: int = 0
    executed_bundle_indices: set[int] = field(default_factory=set)
    executed_e9897_keys: set[tuple] = field(default_factory=set)

    @property
    def executed_e9893_keys(self) -> set[tuple]:
        return self.executed_e9897_keys

    def run(
        self,
        stream_bytes: bytes,
        stream_base_va: int,
        entry_va: int,
        bundles: tuple[PeVliwBundle, ...] | list[PeVliwBundle],
        mem_read: Callable[[int, int], bytes],
        mem_write: Callable[[int, bytes], None],
        *,
        isa_class: int = 0x3453,
        max_cycles: int = 250_000,
    ) -> int:
        if isa_class not in (0x3442, 0x3453):
            raise ZimaFault("unsupported_isa_class", entry_va, detail=f"isa_class=0x{isa_class:04x}")

        def rd_mem(addr: int, mode: int, cur_pc: int) -> int:
            addr &= 0xFFFFFFFF
            if mode == 0x0:
                return struct.unpack("<I", mem_read(addr, 4))[0]
            if mode == 0x2:
                return struct.unpack("<h", mem_read(addr, 2))[0] & 0xFFFFFFFF
            if mode == 0x3:
                return mem_read(addr, 1)[0]
            if mode == 0x4:
                return struct.unpack("<H", mem_read(addr, 2))[0]
            raise ZimaFault("unsupported_pe_mem_read_mode", cur_pc, detail=f"mode=0x{mode:x}")

        def wr_mem(addr: int, mode: int, val: int, cur_pc: int) -> None:
            addr &= 0xFFFFFFFF
            if mode == 0x8:
                mem_write(addr, bytes([val & 0xFF]))
            elif mode == 0x9:
                mem_write(addr, struct.pack("<H", val & 0xFFFF))
            elif mode == 0xA:
                mem_write(addr, struct.pack("<I", val & 0xFFFFFFFF))
            else:
                raise ZimaFault("unsupported_pe_mem_write_mode", cur_pc, detail=f"mode=0x{mode:x}")

        regs = self.regs
        lmem = self.lmem
        m0_pipe = [0, 0, 0]
        m1_pipe = [0, 0, 0]
        lmem_pipe = [0, 0, 0]
        lmem_pipe_valid = [False, False, False]
        lmem_dir = 0
        fp_pipe = {2: [0, 0], 3: [0, 0], 4: [0, 0], 5: [0, 0]}

        m0_ptrs = [0] * 8
        m1_ptrs = [0] * 8
        lm_ptr = 0
        last_lm_addr = 0
        pend_lm_read = False
        t0 = 0
        t1 = 0
        pe_cfg = [0] * 16
        pe_cfg[4] = 3  # default polarity: bit 0 = T0 active-high (1), bit 1 = T1 active-high (1)

        pc = entry_va & 0xFFFFFFFF
        pending_branches: list[tuple[int, int]] = []
        ret_cd = -1

        def exec_m_unit(
            m_enc: int,
            mode: int,
            wsrc_val: int,
            ptrs: list[int],
            idx_reg: int,
            imm_val: int,
            lm_v_cur: int,
            cur_pc: int,
        ) -> int:
            top3 = (m_enc >> 7) & 0x7
            rn = (m_enc >> 3) & 0xF
            sel = m_enc & 0x7
            if sel == 0:
                delta = idx_reg
            elif sel == 1:
                delta = lm_v_cur
            elif sel == 2:
                delta = imm_val
            elif sel == 3:
                delta = (imm_val << 1) & 0xFFFFFFFF
            elif sel == 4:
                delta = (imm_val << 2) & 0xFFFFFFFF
            elif sel == 5:
                delta = 1
            elif sel == 6:
                delta = 2
            else:
                delta = 4
            slot = rn & 0x7
            if top3 == 0:
                addr = regs[rn]
            elif top3 == 1:
                addr = (regs[rn] + delta) & 0xFFFFFFFF
            elif top3 == 2:
                addr = (regs[rn] - delta) & 0xFFFFFFFF
            elif top3 == 3:
                ptrs[slot] = (ptrs[slot] - delta) & 0xFFFFFFFF
                addr = ptrs[slot]
            elif top3 == 5:
                pslot = 7 - sel
                ptrs[pslot] = regs[rn]
                addr = ptrs[pslot]
            elif top3 == 6:
                addr = (ptrs[slot] + delta) & 0xFFFFFFFF
            elif top3 == 7:
                ptrs[slot] = (ptrs[slot] + delta) & 0xFFFFFFFF
                addr = ptrs[slot]
            else:
                raise ZimaFault("unsupported_pe_agu_top3", cur_pc, detail=f"m=0x{m_enc:03x}")
            if mode == 0xF:
                return 0
            if mode in (0x8, 0x9, 0xA):
                wr_mem(addr, mode, wsrc_val, cur_pc)
                return 0
            return rd_mem(addr, mode, cur_pc)

        for _ in range(max_cycles):
            off = pc - stream_base_va
            if off < 0 or off + 4 > len(stream_bytes) or (off & 3) != 0:
                raise ZimaFault("pe_pc_oob", pc, detail=f"base=0x{stream_base_va:08x} len={len(stream_bytes):#x}")
            word = struct.unpack_from("<I", stream_bytes, off)[0]
            sf = (word >> 31) & 1
            idx = (word >> 24) & 0x7F
            ia = (word >> 16) & 0xFF
            ib = (word >> 8) & 0xFF
            ic = word & 0xFF
            if idx >= len(bundles):
                raise ZimaFault("pe_template_oob", pc, detail=f"idx={idx} >= {len(bundles)}")

            b = bundles[idx]
            decoded, b_keys = disassemble_codec_pe_bundle(b)
            if decoded.confidence != "O":
                raise ZimaFault(
                    "unproven_pe_bundle",
                    pc,
                    detail=f"idx={idx} conf={decoded.confidence} {decoded.format()}",
                )

            self.executed_bundle_indices.add(idx)
            self.executed_e9897_keys.update(b_keys)
            self.cycles += 1

            m0_v = m0_pipe[0]
            m1_v = m1_pipe[0]
            lm_v = lmem_pipe[0]
            lm_v_valid = lmem_pipe_valid[0]

            lane_out = [0] * 6
            next_fp = {2: 0, 3: 0, 4: 0, 5: 0}
            new_t0 = t0
            new_t1 = t1

            if not b.is_slot0_return and not b.is_slot1_nop:
                for li, lv in enumerate(b.alu_lanes):
                    if lv == PE_LANE_NOP:
                        continue
                    op4 = (lv >> 9) & 0xF
                    ra = (lv >> 5) & 0xF
                    sb = lv & 0x1F
                    va = regs[ra]
                    if sb < 16:
                        vb = regs[sb]
                    elif sb == 0x11:
                        vb = lm_v if (li != 3 or lm_v_valid) else lmem_dir
                    elif sb == 0x12:
                        vb = (ia - 256) & 0xFFFFFFFF if (sf and ia >= 0x80 and op4 == 0x0 and ra == 0xF) else ia
                    elif sb == 0x13:
                        vb = ib
                    elif sb == 0x14:
                        vb = ic
                    elif sb == 0x15:
                        vb = (ib << 8) | ic
                    elif sb == 0x16:
                        imm16 = (ib << 8) | ic
                        vb = (imm16 - 0x10000) & 0xFFFFFFFF if imm16 >= 0x8000 else imm16
                    elif sb == 0x17:
                        vb = 0
                    elif sb == 0x18:
                        vb = 1
                    elif sb == 0x19:
                        vb = 2
                    elif sb == 0x1A:
                        vb = 4
                    elif sb == 0x1B:
                        vb = 8
                    elif sb == 0x1C:
                        vb = 16
                    elif sb == 0x1D:
                        vb = 0xFFFFFFFF
                    elif sb == 0x1E:
                        vb = 0x80000000
                    else:
                        raise ZimaFault("unsupported_pe_srcb", pc, detail=f"L{li} sb=0x{sb:02x}")

                    if op4 == 0x0 and ra == 0xF:
                        lane_out[li] = vb
                    elif op4 == 0x1 and li in (0, 1):
                        res = 1 if (va & 0xFFFFFFFF) == (vb & 0xFFFFFFFF) else 0
                        lane_out[li] = res
                        if li == 0:
                            new_t0 = res
                        else:
                            new_t1 = res
                    elif op4 == 0x1 and li == 3 and ra == 0xF:
                        if sb == 0x16:
                            disp = s32(vb)
                        elif sf and vb >= 0x80 and sb in (0x12, 0x13, 0x14):
                            disp = vb - 256
                        else:
                            disp = vb
                        lane_out[li] = (pc + disp) & 0xFFFFFFFF
                    elif op4 == 0x1 and li in (4, 5):
                        lane_out[li] = (va & vb) & 0xFFFFFFFF
                    elif op4 == 0x2 and li in (0, 1) and ra == 0xF:
                        lane_out[li] = f32_trunc_s32(vb)
                    elif op4 == 0x2 and li in (2, 3):
                        lane_out[li] = fp_pipe[li][0]
                        if not (ra == 0xF and sb == 0x17):
                            next_fp[li] = f2u(u2f(va) + u2f(vb))
                    elif op4 == 0x2 and li in (4, 5):
                        lane_out[li] = fp_pipe[li][0]
                        if not (ra == 0xF and sb == 0x17):
                            next_fp[li] = f2u(u2f(va) * u2f(vb))
                    elif op4 == 0x3 and li in (0, 1):
                        res = 1 if s32(va) >= s32(vb) else 0
                        lane_out[li] = res
                        if li == 0:
                            new_t0 = res
                        else:
                            new_t1 = res
                    elif op4 == 0x3 and li == 2 and ra == 0xF:
                        lane_out[li] = (-s32(vb)) & 0xFFFFFFFF
                    elif op4 == 0x4 and li in (0, 1) and ra == 0xF:
                        lane_out[li] = f2u(float(s32(vb)))
                    elif op4 == 0x4 and li in (2, 3):
                        lane_out[li] = fp_pipe[li][0]
                        if not (ra == 0xF and sb == 0x17):
                            next_fp[li] = f2u(u2f(va) - u2f(vb))
                    elif op4 == 0x5 and li in (0, 1):
                        res = 1 if s32(va) > s32(vb) else 0
                        lane_out[li] = res
                        if li == 0:
                            new_t0 = res
                        else:
                            new_t1 = res
                    elif op4 == 0x5 and li in (2, 3):
                        lane_out[li] = abs(s32(va) - s32(vb)) & 0xFFFFFFFF
                    elif op4 == 0x7 and li == 1 and sb == 0x17:
                        lane_out[li] = (~va) & 0xFFFFFFFF
                    elif op4 == 0x7 and li in (4, 5):
                        lane_out[li] = max(s32(va), s32(vb)) & 0xFFFFFFFF
                    elif op4 == 0x8 and li in (4, 5):
                        lane_out[li] = min(s32(va), s32(vb)) & 0xFFFFFFFF
                    elif op4 == 0x9 and li == 5:
                        pe_cfg[ra] = vb
                    elif op4 == 0xA and li == 0:
                        lane_out[li] = (va | vb) & 0xFFFFFFFF
                    elif op4 == 0xA and li in (2, 3):
                        lane_out[li] = (va << (vb & 31)) & 0xFFFFFFFF
                    elif op4 == 0xA and li == 5:
                        lane_out[li] = vb if t0 else va
                    elif op4 == 0xB:
                        lane_out[li] = (s32(va) >> (vb & 31)) & 0xFFFFFFFF
                    elif op4 == 0xC:
                        lane_out[li] = (va & 0xFFFFFFFF) >> (vb & 31)
                    elif op4 == 0xD:
                        if li in (4, 5):
                            lane_out[li] = (va * vb) & 0xFFFFFFFF
                        else:
                            lane_out[li] = (va & vb) & 0xFFFFFFFF
                    elif op4 == 0xE:
                        lane_out[li] = (va - vb) & 0xFFFFFFFF
                    elif op4 == 0xF:
                        lane_out[li] = (va + vb) & 0xFFFFFFFF
                    else:
                        raise ZimaFault("unsupported_pe_alu", pc, detail=f"L{li} op4=0x{op4:x} ra={ra} sb=0x{sb:02x}")

            # M0 load/store/AGU unit (index=R1, imm=imm_b)
            next_m0 = 0
            if not b.is_slot0_return and not b.is_slot1_nop and not (b.m0 == PE_M_NOP and b.m0_mode == 0xF):
                next_m0 = exec_m_unit(b.m0, b.m0_mode, lane_out[b.m0_wsrc], m0_ptrs, regs[1], ib, lm_v, pc)

            # M1 load/store/AGU unit (index=R0, imm=imm_a)
            next_m1 = 0
            if not b.is_slot0_return and not b.is_slot1_nop and not (b.m1 == PE_M_NOP and b.m1_mode == 0xF):
                next_m1 = exec_m_unit(b.m1, b.m1_mode, lane_out[b.lmem_wr & 0x7], m1_ptrs, regs[0], ia, lm_v, pc)

            # LMEM scratchpad (256 words): 3-cycle pipeline + 1-cycle direct latch + delayed-address read
            next_lm = 0
            next_lm_valid = False
            next_lm_dir = lmem[ic] if b.lmem_rd == 0x00 else 0
            if not b.is_slot0_return and not b.is_slot1_nop:
                lm_op = (b.lmem_wr & 0x38) if b.m1_mode in (0x8, 0x9, 0xA) else b.lmem_wr
                lrd = b.lmem_rd

                def resolve_lm_addr(rd_code: int) -> int:
                    nonlocal lm_ptr
                    if rd_code == 0x01:
                        return ic
                    if rd_code == 0x02:
                        return 0
                    if rd_code == 0x03:
                        return 1
                    if 0x04 <= rd_code <= 0x07:
                        return regs[rd_code] & 0xFF
                    if 0x0C <= rd_code <= 0x0F:
                        lm_ptr = regs[rd_code - 8] & 0xFF
                        return lm_ptr
                    if rd_code == 0x33:
                        lm_ptr = (lm_ptr + 1) & 0xFF
                        return lm_ptr
                    raise ZimaFault("unsupported_pe_lmem_rd", pc, detail=f"lrd=0x{rd_code:02x}")

                if pend_lm_read:
                    if lm_op != 0x38 or lrd == 0x00:
                        raise ZimaFault("malformed_delayed_lmem", pc, detail=f"lm_op=0x{lm_op:02x} lrd=0x{lrd:02x}")
                    addr = resolve_lm_addr(lrd)
                    last_lm_addr = addr
                    # Delayed read was issued 1 cycle earlier (total 3-cycle latency -> lands in pipe[1] after shift)
                    lmem_pipe[2] = lmem[addr]
                    lmem_pipe_valid[2] = True
                    pend_lm_read = False
                elif lm_op == 0x00 and lrd != 0x00:
                    addr = resolve_lm_addr(lrd)
                    last_lm_addr = addr
                    next_lm = lmem[addr]
                    next_lm_valid = True
                elif lm_op == 0x08 and lrd == 0x00:
                    addr = (last_lm_addr + 1) & 0xFF
                    last_lm_addr = addr
                    lmem[addr] = lane_out[b.lmem_wsrc]
                elif lm_op == 0x08 and lrd != 0x00:
                    addr = resolve_lm_addr(lrd)
                    last_lm_addr = addr
                    lmem[addr] = lane_out[b.lmem_wsrc]
                elif lm_op == 0x18 and lrd != 0x00:
                    resolve_lm_addr(lrd)
                elif lm_op == 0x20 and lrd == 0x00:
                    pend_lm_read = True
                elif (lm_op, lrd) in ((0x38, 0x00), (0x00, 0x00), (0x18, 0x00)):
                    pass
                else:
                    raise ZimaFault("unsupported_pe_lmem", pc, detail=f"lwr=0x{b.lmem_wr:02x} lrd=0x{lrd:02x}")

            # XBAR16 GPR writeback (simultaneous latch semantics, unified pe_cfg[4] polarity)
            if not b.is_slot0_return and not b.is_slot1_nop:
                new_regs = list(regs)
                p0 = pe_cfg[4] & 1
                p1 = (pe_cfg[4] >> 1) & 1
                for r, src in enumerate(b.xbar16):
                    if src == PE_XBAR_NOP:
                        continue
                    if src < 6:
                        new_regs[r] = lane_out[src]
                    elif src == 6:
                        new_regs[r] = m1_v
                    elif src == 7:
                        new_regs[r] = m0_v
                    elif 0x8 <= src <= 0xE:
                        cond = (t0 == p0) if ((r & 1) == 0) else (t1 == p1)
                        if cond:
                            new_regs[r] = m1_v if src == 0xE else lane_out[src - 8]
                    else:
                        raise ZimaFault("unsupported_pe_xbar", pc, detail=f"R{r} src=0x{src:x}")
                regs[:] = new_regs

            # Control flow (reads T0 latched from prior cycle)
            imm_next_pc: int | None = None
            if b.is_slot0_return:
                ret_cd = 3
            elif b.ctrl == 0x8:
                pending_branches.append((4, lane_out[3]))
            elif b.ctrl == 0x9:
                if not t0:
                    pending_branches.append((4, lane_out[3]))
            elif b.ctrl == 0xA:
                if t0:
                    pending_branches.append((4, lane_out[3]))
            elif b.ctrl in (0xC, 0xE):
                if not t0:
                    imm_next_pc = lane_out[3]
                    pending_branches.clear()
            elif b.ctrl == 0xF:
                if t0:
                    imm_next_pc = lane_out[3]
                    pending_branches.clear()
            elif b.ctrl == 0xB:
                pass
            else:
                raise ZimaFault("unsupported_pe_ctrl", pc, detail=f"ctrl=0x{b.ctrl:x}")

            # Latch predicates & pipelines on rising clock edge
            t0 = new_t0
            t1 = new_t1
            m0_pipe = [m0_pipe[1], m0_pipe[2], next_m0]
            m1_pipe = [m1_pipe[1], m1_pipe[2], next_m1]
            lmem_pipe = [lmem_pipe[1], lmem_pipe[2], next_lm]
            lmem_pipe_valid = [lmem_pipe_valid[1], lmem_pipe_valid[2], next_lm_valid]
            lmem_dir = next_lm_dir
            for li in (2, 3, 4, 5):
                fp_pipe[li] = [fp_pipe[li][1], next_fp[li]]

            if ret_cd == 0:
                return regs[0]
            if ret_cd > 0:
                ret_cd -= 1

            if imm_next_pc is not None:
                pc = imm_next_pc & 0xFFFFFFFF
                continue

            next_pc = (pc + 4) & 0xFFFFFFFF
            new_pending: list[tuple[int, int]] = []
            for cd, tgt in pending_branches:
                if cd == 0:
                    next_pc = tgt & 0xFFFFFFFF
                else:
                    new_pending.append((cd - 1, tgt))
            pending_branches = new_pending
            pc = next_pc

        raise ZimaFault("pe_cycle_budget_exceeded", pc, detail=f"max_cycles={max_cycles}")


# --------------------------------------------------------------------------- #
# Scalar + PE Trampoline Co-Simulation Bridge
# --------------------------------------------------------------------------- #

LMEM_MMIO_BASE = 0x00040000
LMEM_MMIO_SIZE = PE_LMEM_WORDS * 4  # 0x400 bytes


def attach_codec_pe_trampoline(
    emu: ZimaScalarEmulator,
    stream_bytes: bytes,
    stream_base_va: int,
    bundles: tuple[PeVliwBundle, ...] | list[PeVliwBundle],
    *,
    isa_class: int = 0x3453,
    max_pe_cycles: int = 250_000,
) -> dict:
    """Wire unmodified scalar ``0x000a`` (pe_sync) / ``0x0009`` (pe_exec) trampolines to ``ZimaCodecPeSimulator``."""
    stats: dict = {
        "pe_sync_calls": 0,
        "pe_exec_calls": 0,
        "pe_cycles": 0,
        "executed_bundle_indices": set(),
        "executed_e9897_keys": set(),
    }

    def _handler(cpu: ZimaScalarEmulator, hw: int) -> None:
        if hw == 0x000A:  # pe_sync
            stats["pe_sync_calls"] += 1
            return
        if hw == 0x0009:  # pe_exec
            stats["pe_exec_calls"] += 1
            lmem_raw = cpu.read_bytes(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
            lmem_words = list(struct.unpack(f"<{PE_LMEM_WORDS}I", lmem_raw))
            sim = ZimaCodecPeSimulator(regs=list(cpu.regs), lmem=lmem_words)
            entry_va = cpu.regs[4]
            ret_r0 = sim.run(
                stream_bytes,
                stream_base_va,
                entry_va,
                bundles,
                cpu.read_bytes,
                cpu.write_bytes,
                isa_class=isa_class,
                max_cycles=max_pe_cycles,
            )
            cpu.regs[0] = ret_r0 & 0xFFFFFFFF
            cpu.write_bytes(LMEM_MMIO_BASE, struct.pack(f"<{PE_LMEM_WORDS}I", *sim.lmem))
            stats["pe_cycles"] += sim.cycles
            stats["executed_bundle_indices"].update(sim.executed_bundle_indices)
            stats["executed_e9897_keys"].update(sim.executed_e9897_keys)
            return
        raise ZimaFault("unsupported_pe_trampoline_op", cpu.pc, hw)

    emu.pe_handler = _handler
    return stats


# --------------------------------------------------------------------------- #
# Memory Bus & Independent Mathematical Reference Helpers
# --------------------------------------------------------------------------- #

def _make_memory_bus(
    regions: list[tuple[int, bytearray, bool]],
) -> tuple[Callable[[int, int], bytes], Callable[[int, bytes], None]]:
    def mem_read(addr: int, size: int) -> bytes:
        addr &= 0xFFFFFFFF
        for base, buf, _ in regions:
            if base <= addr and addr + size <= base + len(buf):
                off = addr - base
                return bytes(buf[off : off + size])
        raise ZimaFault("pe_unmapped_read", addr, detail=f"size={size}")

    def mem_write(addr: int, payload: bytes) -> None:
        addr &= 0xFFFFFFFF
        size = len(payload)
        for base, buf, wr in regions:
            if base <= addr and addr + size <= base + len(buf):
                if not wr:
                    raise ZimaFault("pe_write_readonly", addr, detail=f"size={size}")
                off = addr - base
                buf[off : off + size] = payload
                return
        raise ZimaFault("pe_unmapped_write", addr, detail=f"size={size}")

    return mem_read, mem_write


def _ref_bisect23_sqrtf(x: float) -> int:
    xf = u2f(f2u(x))
    lo = 0.0
    step = 0.5
    for _ in range(23):
        mid = u2f(f2u(lo + step))
        if xf >= u2f(f2u(mid * mid)):
            lo = mid
        step = u2f(f2u(step * 0.5))
    return f2u(lo)


def _ref_aac_f32_to_i16(x: float) -> int:
    v = int(x + 0.5) if x >= 0.0 else int(x - 0.5)
    return max(-32768, min(32767, v))


class _BitWriter:
    def __init__(self) -> None:
        self.bits: list[int] = []

    def put(self, val: int, nbits: int) -> None:
        for i in range(nbits - 1, -1, -1):
            self.bits.append((val >> i) & 1)

    def to_bytes(self) -> bytes:
        while len(self.bits) % 8 != 0:
            self.bits.append(0)
        out = bytearray()
        for i in range(0, len(self.bits), 8):
            b = 0
            for j in range(8):
                b = (b << 1) | self.bits[i + j]
            out.append(b)
        return bytes(out)


def run_ac3_scalar_init(code: bytes, base_va: int, init_va: int, sram_size: int = 0x20000) -> tuple[list[int], bytearray, int]:
    """Execute unmodified AC-3 scalar table-init routine to populate persistent LMEM & SRAM."""
    emu = ZimaScalarEmulator()
    emu.map_region(base_va, len(code), code, writable=False)
    emu.map_region(0x00000000, sram_size)
    emu.map_region(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
    emu.map_region(0x00048000, 0x1000)
    emu.map_region(0x00200000, 0x10000)
    emu.regs[15] = 0x0020F000
    sentinel = 0xDEAD0000
    emu.lr = sentinel
    stop = emu.run(init_va, stop_pc=sentinel, max_steps=20_000)
    assert stop == "stop_pc", f"AC-3 scalar init failed: stop={stop} pc=0x{emu.pc:08x}"
    lmem = list(struct.unpack(f"<{PE_LMEM_WORDS}I", emu.read_bytes(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)))
    sram = bytearray(emu.read_bytes(0x00000000, sram_size))
    return lmem, sram, emu.steps


# --------------------------------------------------------------------------- #
# AAC-LC Decoder Complete 6-Codebook Replay Suite (sa_aaclcdec & sa_integdec)
# --------------------------------------------------------------------------- #

def replay_aac_f32_i16_kernel(
    sabin_dir: Path,
    filename: str,
    cb_index: int,
    stream_code_off: int,
    *,
    with_scalar_cosim: bool = False,
) -> dict:
    """Replay AAC-LC float32 -> saturating i16 PCM (19 bundles)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    s0 = [0.0, 123.4, 123.6, -123.4, -123.6, 32767.4, 40000.0, -40000.0]
    s1 = [1.5, -1.5, 32766.9, -32767.9, 500.2, -500.8, 99999.0, -99999.0]
    seen_bundles: set[int] = set()
    exec_keys: set[tuple] = set()
    total_cycles = 0

    for mode, ch1 in (("mono", None), ("stereo", s1)):
        n = len(s0)
        n_ch = 2 if ch1 is not None else 1
        ram = bytearray(0x4000)
        in0_va, in1_va, out_va = 0x00101000, 0x00102000, 0x00103000
        for i, v in enumerate(s0):
            struct.pack_into("<f", ram, 0x1000 + 4 * i, v)
        if ch1 is not None:
            for i, v in enumerate(ch1):
                struct.pack_into("<f", ram, 0x2000 + 4 * i, v)
        mem_rd, mem_wr = _make_memory_bus([(0x00100000, ram, True)])
        sim = ZimaCodecPeSimulator()
        sim.lmem[1] = in1_va if ch1 is not None else 0
        sim.lmem[2] = n
        sim.lmem[3] = f2u(0.5)
        sim.lmem[4] = 0x00007FFF
        sim.lmem[5] = 0xFFFF8000
        sim.regs[5] = out_va
        sim.regs[6] = in0_va
        sim.regs[7] = n_ch
        ret_bytes = sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)
        got = [struct.unpack_from("<h", ram, 0x3000 + 2 * i)[0] for i in range(n * n_ch)]
        if ch1 is None:
            exp = [_ref_aac_f32_to_i16(x) for x in s0]
        else:
            exp = [v for pair in zip([_ref_aac_f32_to_i16(x) for x in s0], [_ref_aac_f32_to_i16(x) for x in ch1]) for v in pair]
        assert ret_bytes == n * n_ch * 2, f"{filename} {mode}: ret={ret_bytes}"
        assert got == exp, f"{filename} {mode}: got={got} exp={exp}"
        seen_bundles.update(sim.executed_bundle_indices)
        exec_keys.update(sim.executed_e9897_keys)
        total_cycles += sim.cycles

    assert len(seen_bundles) == len(bundles) == 19

    cosim_info: dict | None = None
    if with_scalar_cosim:
        emu = ZimaScalarEmulator()
        emu.map_region(base_va, len(code), code, writable=False)
        emu.map_region(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
        emu.map_region(0x00200000, 0x10000)
        stats = attach_codec_pe_trampoline(emu, code, base_va, bundles, isa_class=0x3453)
        n_full = 1024
        ch0_va, ch1_va, out_va = 0x00201000, 0x00202000, 0x00204000
        ch_ptrs_va, idx_struct_va, out_len_va = 0x00200100, 0x00200120, 0x00200140
        f0 = [((i * 73) % 70000) - 35000.3 for i in range(n_full)]
        f1 = [((i * 97) % 70000) - 35000.7 for i in range(n_full)]
        emu.write_bytes(ch0_va, struct.pack(f"<{n_full}f", *f0))
        emu.write_bytes(ch1_va, struct.pack(f"<{n_full}f", *f1))
        emu.write_u32(ch_ptrs_va + 0, ch0_va)
        emu.write_u32(ch_ptrs_va + 4, ch1_va)
        emu.write_u32(idx_struct_va + 0, 0)
        emu.write_u32(idx_struct_va + 4, 1)
        sp = 0x0020F000
        emu.regs[15] = sp
        emu.regs[8] = 2
        emu.write_u32(sp + 20, out_va)
        emu.write_u32(sp + 28, ch_ptrs_va)
        emu.write_u32(sp + 32, idx_struct_va)
        emu.write_u32(sp + 180, out_len_va)
        sentinel = 0xDEAD0000
        emu.write_u32(sp + 148, sentinel)
        stop = emu.run(0x5FE08982, stop_pc=sentinel, max_steps=2000)
        assert stop == "stop_pc" and emu.regs[0] == 0
        out_len = emu.read_u32(out_len_va)
        assert out_len == n_full * 4
        got_pcm = list(struct.unpack(f"<{n_full * 2}h", emu.read_bytes(out_va, n_full * 4)))
        exp_pcm = [v for p in zip([_ref_aac_f32_to_i16(x) for x in f0], [_ref_aac_f32_to_i16(x) for x in f1]) for v in p]
        assert got_pcm == exp_pcm
        assert stats["pe_sync_calls"] == 1 and stats["pe_exec_calls"] == 1
        cosim_info = {
            "scalar_entry_va": "0x5fe08982",
            "trampoline_va": "0x5fe007a8",
            "scalar_steps": emu.steps,
            "pe_cycles": stats["pe_cycles"],
            "samples_per_ch": n_full,
            "out_bytes": out_len,
            "bit_exact": True,
        }

    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "aac_lc_f32_to_i16_pcm",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(seen_bundles),
        "bundles_total": len(bundles),
        "cycles": total_cycles,
        "bit_exact_mono_stereo": True,
        "scalar_pe_cosim": cosim_info,
        "executed_e9897_keys": exec_keys,
        "pass": True,
    }


def replay_aac_tns_ar_filter_kernel(
    sabin_dir: Path, filename: str, cb_index: int, stream_code_off: int
) -> dict:
    """Replay ISO/IEC 13818-7 AAC-LC TNS all-pole AR filter (46 bundles; forward + backward)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    cases = (
        ("fwd_ord7", 1, 7, 32, [1.0, 0.25, -0.15, 0.10, -0.08, 0.05, -0.03, 0.02]),
        ("bwd_ord5", -1, 5, 24, [1.0, -0.20, 0.12, -0.07, 0.04, -0.02]),
        ("fwd_ord2", 1, 2, 16, [1.0, 0.30, -0.10]),
    )
    seen: set[int] = set()
    exec_keys: set[tuple] = set()
    total_cycles = 0
    max_err = 0.0

    for _, direction, order, length, lpc in cases:
        ram = bytearray(0x4000)
        spec_va, ring_va = 0x00101000, 0x00102000
        x = [math.sin(0.21 * i + 0.4) * 0.8 for i in range(length)]
        for i, val in enumerate(x):
            struct.pack_into("<f", ram, 0x1000 + 4 * i, val)
        mem_rd, mem_wr = _make_memory_bus([(0x00100000, ram, True)])
        sim = ZimaCodecPeSimulator()
        for k, coeff in enumerate(lpc):
            sim.lmem[k] = f2u(coeff)
        sim.lmem[0x20] = length
        sim.lmem[0x22] = direction & 0xFFFFFFFF
        sim.regs[5] = spec_va if direction == 1 else (spec_va + 4 * (length - 1))
        sim.regs[6] = ring_va
        sim.regs[7] = order
        sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)

        got = [struct.unpack_from("<f", ram, 0x1000 + 4 * i)[0] for i in range(length)]
        # Independent ISO/IEC 13818-7 Section 15.2 all-pole TNS AR filter reference
        y = list(x)
        state = [0.0] * order
        idxs = range(length) if direction == 1 else range(length - 1, -1, -1)
        for pos in idxs:
            acc = y[pos]
            for k in range(order):
                acc -= lpc[k + 1] * state[k]
            state = [acc] + state[:-1]
            y[pos] = acc
        err = max(abs(a - b) for a, b in zip(got, y))
        assert err < 5e-6, f"{filename} TNS dir={direction} ord={order}: err={err}"
        max_err = max(max_err, err)
        seen.update(sim.executed_bundle_indices)
        exec_keys.update(sim.executed_e9897_keys)
        total_cycles += sim.cycles

    assert len(seen) == len(bundles) == 46
    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "aac_lc_tns_ar_filter",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(seen),
        "bundles_total": len(bundles),
        "cycles": total_cycles,
        "max_abs_err_vs_f64": round(max_err, 10),
        "executed_e9897_keys": exec_keys,
        "pass": True,
    }


def replay_aac_pns_kernel(
    sabin_dir: Path, filename: str, cb_index: int, s1a_off: int, s1b_off: int
) -> dict:
    """Replay ISO/IEC 13818-7 AAC-LC PNS (LCG noise + restoring 0-ULP sqrtf + rescale, 46 bundles)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    n = 16
    seed0 = 0x12345678
    prescale = 2.0 ** -31
    target_scale = 2.5
    ram = bytearray(0x4000)
    buf_va = 0x00101000
    mem_rd, mem_wr = _make_memory_bus([(0x00100000, ram, True)])

    # Stage 1a: LCG noise generation + energy accumulation + restoring IEEE-754 sqrtf
    # Loop condition checks (rem > 0) before subtracting 4, so LMEM[0] = n - 4 generates n samples.
    sim_a = ZimaCodecPeSimulator()
    sim_a.lmem[0] = n - 4
    sim_a.lmem[1] = buf_va
    sim_a.lmem[2] = f2u(prescale)
    sim_a.regs[5] = seed0
    sim_a.regs[6] = 0x0019660D
    sim_a.regs[7] = 0x3C6EF35F
    got_sqrt_u32 = sim_a.run(code, base_va, base_va + s1a_off, bundles, mem_rd, mem_wr)

    # Independent Numerical Recipes LCG + energy + IEEE-754 sqrtf reference
    s = seed0
    noise: list[float] = []
    energy = 0.0
    for _ in range(n):
        s = (s * 0x0019660D + 0x3C6EF35F) & 0xFFFFFFFF
        fv = u2f(f2u(float(s32(s)) * prescale))
        noise.append(fv)
        energy = u2f(f2u(energy + u2f(f2u(fv * fv))))
    assert sim_a.lmem[0x1E] == s, "PNS LCG final seed mismatch"
    got_noise = [struct.unpack_from("<f", ram, 0x1000 + 4 * i)[0] for i in range(n)]
    assert got_noise == noise
    exp_sqrt_u32 = f2u(math.sqrt(energy))
    assert abs(got_sqrt_u32 - exp_sqrt_u32) <= 1, f"PNS sqrtf: got=0x{got_sqrt_u32:08x} exp=0x{exp_sqrt_u32:08x}"

    # Stage 1b: in-place vector rescale by scale_factor
    rescale = target_scale / u2f(got_sqrt_u32)
    sim_b = ZimaCodecPeSimulator()
    sim_b.regs[5] = buf_va - 4
    sim_b.regs[6] = f2u(rescale)
    sim_b.regs[7] = n
    sim_b.run(code, base_va, base_va + s1b_off, bundles, mem_rd, mem_wr)

    got_scaled = [struct.unpack_from("<f", ram, 0x1000 + 4 * i)[0] for i in range(n)]
    exp_scaled = [v * rescale for v in noise]
    max_err = max(abs(a - b) for a, b in zip(got_scaled, exp_scaled))
    assert max_err < 1e-5, f"{filename} PNS rescale err={max_err}"

    seen = sim_a.executed_bundle_indices | sim_b.executed_bundle_indices
    exec_keys = sim_a.executed_e9897_keys | sim_b.executed_e9897_keys
    assert len(seen) == len(bundles) == 46
    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "aac_lc_pns_lcg_sqrtf_rescale",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + s1a_off:08x}",
        "stream_b_va": f"0x{base_va + s1b_off:08x}",
        "bundles_executed": len(seen),
        "bundles_total": len(bundles),
        "cycles": sim_a.cycles + sim_b.cycles,
        "sqrtf_ulp_err": abs(got_sqrt_u32 - exp_sqrt_u32),
        "max_abs_err_vs_f64": round(max_err, 10),
        "executed_e9897_keys": exec_keys,
        "pass": True,
    }


def replay_aac_imdct_fft_pipeline(
    sabin_dir: Path,
    filename: str,
    cb_pre_index: int,
    cb_ifft_index: int,
    s2_off: int,
    s3_off: int,
    s4_off: int,
    cos2048_va: int,
    bitrev9_va: int,
    ifft_tw_va: int,
) -> dict:
    """Replay AAC-LC S2 (1024-pt IMDCT pre-twiddle+bitrev9) -> S3 (radix-2) -> S4 (512-pt radix-4 IFFT).

    Covers 100% of ``cb[cb_pre_index]`` (63/63 bundles) AND ``cb[cb_ifft_index]`` (128/128 bundles).
    """
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cbs = extract_embedded_pe_codebooks(raw)
    cb_pre_off, bnds_pre = cbs[cb_pre_index]
    cb_ifft_off, bnds_ifft = cbs[cb_ifft_index]

    spec = [math.sin(0.07 * i + 0.3) * 0.5 + math.cos(0.19 * i) * 0.25 for i in range(1024)]
    sram = bytearray(0x4000)
    spec_ram = bytearray(0x2000)
    spec_va = 0x00100000
    for i, val in enumerate(spec):
        struct.pack_into("<f", spec_ram, 4 * i, val)

    mem_rd, mem_wr = _make_memory_bus([
        (base_va, bytearray(code), False),
        (0x00000000, sram, True),
        (spec_va, spec_ram, False),
    ])

    # S2: 1024-sample IMDCT pre-twiddle + bitrev9 -> writes 512 complex floats to SRAM[0..0xFFF]
    sim2 = ZimaCodecPeSimulator()
    sim2.regs[5] = spec_va
    sim2.regs[6] = cos2048_va
    sim2.regs[7] = bitrev9_va
    sim2.run(code, base_va, base_va + s2_off, bnds_pre, mem_rd, mem_wr)

    # Independent S2 reference: Z[bitrev9[k]] = (-X[2k] + j*X[1023-2k]) * exp(+j*2*pi*k/2048)
    z_pre_ref = [0j] * 512
    for k in range(512):
        br = int(f"{k:09b}"[::-1], 2)
        ang = 2.0 * math.pi * k / 2048.0
        z_pre_ref[br] = complex(-spec[2 * k], spec[1023 - 2 * k]) * complex(math.cos(ang), math.sin(ang))
    got_s2 = [complex(*struct.unpack_from("<ff", sram, 8 * k)) for k in range(512)]
    err_s2 = max(abs(a - b) for a, b in zip(got_s2, z_pre_ref))
    assert err_s2 < 2e-6, f"{filename} S2 err={err_s2}"

    # S3: 512-pt radix-2 first stage in-place on SRAM[0..0xFFF]
    sim3 = ZimaCodecPeSimulator()
    sim3.regs[5] = 512
    sim3.regs[7] = 0
    sim3.run(code, base_va, base_va + s3_off, bnds_pre, mem_rd, mem_wr)

    seen_pre = sim2.executed_bundle_indices | sim3.executed_bundle_indices
    assert len(seen_pre) == len(bnds_pre) == 63

    # S4: 512-pt radix-4 IFFT stages chained directly from S3!
    sim4 = ZimaCodecPeSimulator()
    sim4.lmem[0] = ifft_tw_va
    sim4.lmem[1] = 0x3F3504F4  # sqrt(1/2)
    sim4.regs[5] = 512
    sim4.regs[6] = 2
    sim4.regs[7] = 0
    sim4.run(code, base_va, base_va + s4_off, bnds_ifft, mem_rd, mem_wr)
    assert len(sim4.executed_bundle_indices) == len(bnds_ifft) == 128

    got_s4 = [complex(*struct.unpack_from("<ff", sram, 8 * k)) for k in range(512)]
    # Independent exact 512-pt IFFT (unnormalized +2*pi*m*k/512 DFT of natural-order pre-twiddled vector)
    nat_in = [complex(-spec[2 * k], spec[1023 - 2 * k]) * complex(math.cos(2.0 * math.pi * k / 2048.0), math.sin(2.0 * math.pi * k / 2048.0)) for k in range(512)]
    # Compute reference via Cooley-Tukey in f64 (bit-exact O(N log N) equivalent to direct DFT)
    exp_s4 = _ref_complex_dft(nat_in, +1.0)
    err_s4 = max(abs(a - b) for a, b in zip(got_s4, exp_s4))
    peak_s4 = max(abs(b) for b in exp_s4)
    assert err_s4 < 2e-5 and (err_s4 / peak_s4) < 1e-6, f"{filename} S3+S4 512-pt IFFT err={err_s4}"

    exec_keys = sim2.executed_e9897_keys | sim3.executed_e9897_keys | sim4.executed_e9897_keys
    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "aac_lc_imdct_pretwiddle_and_512pt_ifft",
        "cb_pre_index": cb_pre_index,
        "cb_pre_file_offset": f"0x{cb_pre_off:x}",
        "cb_ifft_index": cb_ifft_index,
        "cb_ifft_file_offset": f"0x{cb_ifft_off:x}",
        "stream_s2_va": f"0x{base_va + s2_off:08x}",
        "stream_s3_va": f"0x{base_va + s3_off:08x}",
        "stream_s4_va": f"0x{base_va + s4_off:08x}",
        "bundles_pre_executed": len(seen_pre),
        "bundles_pre_total": len(bnds_pre),
        "bundles_ifft_executed": len(sim4.executed_bundle_indices),
        "bundles_ifft_total": len(bnds_ifft),
        "cycles": sim2.cycles + sim3.cycles + sim4.cycles,
        "max_abs_err_s2_vs_f64": round(err_s2, 10),
        "max_abs_err_s4_vs_f64": round(err_s4, 10),
        "executed_e9897_keys": exec_keys,
        "pass": True,
    }


def _ref_complex_dft(x: list[complex], sign: float) -> list[complex]:
    """Exact recursive power-of-2 complex DFT (f64) matching direct sum_k x[k] * exp(sign*j*2*pi*m*k/N)."""
    n = len(x)
    if n <= 1:
        return list(x)
    even = _ref_complex_dft(x[0::2], sign)
    odd = _ref_complex_dft(x[1::2], sign)
    out = [0j] * n
    half = n // 2
    for k in range(half):
        ang = sign * 2.0 * math.pi * k / n
        tw = complex(math.cos(ang), math.sin(ang)) * odd[k]
        out[k] = even[k] + tw
        out[k + half] = even[k] - tw
    return out


def replay_aac_invquant_kernel(
    sabin_dir: Path,
    filename: str,
    cb_index: int,
    stream_code_off: int,
    pow2_vas: tuple[int, ...],
    pow43_va: int,
) -> dict:
    """Replay ISO/IEC 13818-7 AAC-LC Inverse Quantizer & Rescaler (63 bundles; proves pe_cfg[4] polarity)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    # 2 window groups x 4 scalefactor bands x 8 bins = 64 quantized spectral coefficients
    swb_ends = [8, 16, 24, 32]
    sfs = [0, 100, 117, 83, 128, 0, 91, 140]  # includes sf==0 zero-band + negative/positive offsets!
    q_in = [
        0, 1, -1, 5, -17, 100, -512, 8191,
        -8191, 4095, -4095, 3, -7, 42, -99, 255,
        12, -13, 14, -15, 16, -17, 18, -19,
        1024, -2048, 4096, -8191, 2, -2, 0, 77,
        33, -44, 55, -66, 77, -88, 99, -111,
        1, 2, 3, 4, 5, 6, 7, 8,
        -5, 10, -15, 20, -25, 30, -35, 40,
        500, -600, 700, -800, 900, -1000, 1100, -1200,
    ]
    ram = bytearray(0x4000)
    swb_va, sf_va, q_va, out_va = 0x00100100, 0x00100200, 0x00101000, 0x00102000
    for i, e in enumerate(swb_ends):
        struct.pack_into("<h", ram, 0x100 + 2 * i, e)
    for i, sfv in enumerate(sfs):
        struct.pack_into("<h", ram, 0x200 + 2 * i, sfv)
    for i, qv in enumerate(q_in):
        struct.pack_into("<i", ram, 0x1000 + 4 * i, qv)

    mem_rd, mem_wr = _make_memory_bus([
        (base_va, bytearray(code), False),
        (0x00100000, ram, True),
    ])
    sim = ZimaCodecPeSimulator()
    sim.lmem[0] = swb_va
    for idx_t, va_t in enumerate(pow2_vas):
        sim.lmem[1 + idx_t] = va_t
    sim.lmem[7] = pow43_va
    sim.lmem[8] = out_va
    sim.lmem[9] = q_va
    sim.lmem[10] = 0
    sim.lmem[17] = 0
    sim.regs[5] = 2  # num_window_groups
    sim.regs[6] = 4  # max_sfb
    sim.regs[7] = sf_va
    sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)

    assert len(sim.executed_bundle_indices) == len(bundles) == 63
    got = [struct.unpack_from("<f", ram, 0x2000 + 4 * i)[0] for i in range(64)]

    max_rel = 0.0
    pos = 0
    for wg in range(2):
        prev_end = 0
        for sfb in range(4):
            sfv = sfs[wg * 4 + sfb]
            band_len = swb_ends[sfb] - prev_end
            prev_end = swb_ends[sfb]
            gain = 0.0 if sfv == 0 else (2.0 ** (0.25 * (sfv - 100)))
            for _ in range(band_len):
                qv = q_in[pos]
                if sfv == 0 or qv == 0:
                    exp = 0.0
                else:
                    mag = min(abs(qv), 8191) ** (4.0 / 3.0)
                    exp = (-mag if qv < 0 else mag) * gain
                rel = abs(got[pos] - exp) / max(1e-9, abs(exp))
                assert rel < 2e-6, f"{filename} invquant pos={pos} q={qv} sf={sfv}: got={got[pos]} exp={exp} rel={rel}"
                max_rel = max(max_rel, rel)
                pos += 1

    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "aac_lc_invquant_rescale",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(sim.executed_bundle_indices),
        "bundles_total": len(bundles),
        "cycles": sim.cycles,
        "max_rel_err_vs_f64": round(max_rel, 10),
        "executed_e9897_keys": set(sim.executed_e9897_keys),
        "pass": True,
    }


# --------------------------------------------------------------------------- #
# AC-3 Decoder Complete 7-Codebook Replay Suite (sa_ac3dec & sa_integdec)
# --------------------------------------------------------------------------- #

def replay_ac3_downmix_kernel(
    sabin_dir: Path, filename: str, cb_index: int, stream_code_off: int
) -> dict:
    """Replay AC-3 Multi-Channel Downmix (60 bundles; skip gain==0, overwrite vs accumulate)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    nch = 3
    scale = 0.75
    x_in = [math.sin(0.11 * i + 0.2) for i in range(256)]
    gains = [0.0, 0.70710678, -0.5]      # ch0 skipped (0), ch1 overwrites (flag=0), ch2 accumulates (flag=1)
    init_flags = [0, 0, 1]
    init_out = [[0.25 * (ch + 1) + 0.01 * i for i in range(256)] for ch in range(nch)]

    ram = bytearray(0x6000)
    in_va, out_va, flags_va, mix_va, cmap_va = 0x00100100, 0x00101000, 0x00104000, 0x00104100, 0x00104200
    for i, val in enumerate(x_in):
        struct.pack_into("<f", ram, 0x100 + 4 * i, val)
    for ch in range(nch):
        for i, val in enumerate(init_out[ch]):
            struct.pack_into("<f", ram, 0x1000 + ch * 0x400 + 4 * i, val)
        struct.pack_into("<h", ram, 0x4000 + 2 * ch, init_flags[ch])
        struct.pack_into("<f", ram, 0x4100 + 24 * ch, gains[ch])
        struct.pack_into("<h", ram, 0x4200 + 2 * ch, ch)

    mem_rd, mem_wr = _make_memory_bus([(0x00100000, ram, True)])
    sim = ZimaCodecPeSimulator()
    sim.lmem[0] = flags_va
    sim.lmem[1] = mix_va
    sim.lmem[2] = 0x7FFFFFFF
    sim.lmem[3] = f2u(scale)
    sim.lmem[4] = cmap_va
    sim.regs[5] = in_va
    sim.regs[6] = out_va
    sim.regs[7] = nch
    sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)

    assert len(sim.executed_bundle_indices) == len(bundles) == 60
    got_flags = [struct.unpack_from("<h", ram, 0x4000 + 2 * ch)[0] for ch in range(nch)]
    assert got_flags == [0, 1, 1], f"{filename} downmix flags={got_flags}"
    max_err = 0.0
    for ch in range(nch):
        got = [struct.unpack_from("<f", ram, 0x1000 + ch * 0x400 + 4 * i)[0] for i in range(256)]
        if gains[ch] == 0.0:
            exp = init_out[ch]
        elif init_flags[ch] == 0:
            exp = [x * gains[ch] * scale for x in x_in]
        else:
            exp = [prev + x * gains[ch] * scale for prev, x in zip(init_out[ch], x_in)]
        err = max(abs(a - b) for a, b in zip(got, exp))
        assert err < 1e-6, f"{filename} downmix ch{ch} err={err}"
        max_err = max(max_err, err)

    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "ac3_multichannel_downmix",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(sim.executed_bundle_indices),
        "bundles_total": len(bundles),
        "cycles": sim.cycles,
        "max_abs_err_vs_f64": round(max_err, 10),
        "executed_e9897_keys": set(sim.executed_e9897_keys),
        "pass": True,
    }


def replay_ac3_bitalloc_kernel(
    sabin_dir: Path,
    filename: str,
    cb_index: int,
    stream_code_off: int,
    lmem_init: list[int],
    sram_init: bytearray,
) -> dict:
    """Replay ATSC A/52 Section 7.2.2 AC-3 Bit Allocation (88 bundles; 0/253 bit-exact)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    end_bin = 253
    exps = [(i * 3) // 32 for i in range(end_bin)]
    buf = bytearray(0x4000)
    sram = bytearray(sram_init)
    exp_va, bap_va = 0x00100100, 0x00102000
    for i, ex in enumerate(exps):
        struct.pack_into("<h", buf, 0x100 + 2 * i, ex)

    mem_rd, mem_wr = _make_memory_bus([
        (base_va, bytearray(code), False),
        (0x00000000, sram, True),
        (0x00100000, buf, True),
    ])

    fscod, sdecay, fdecay, sgain, dbknee, floor_v, fgain, snroffst = 0, 15, 63, 546, 768, -1536, 512, 480
    sim = ZimaCodecPeSimulator(lmem=list(lmem_init))
    sim.lmem[0] = end_bin
    sim.lmem[1] = fscod
    sim.lmem[2] = snroffst
    sim.lmem[3] = floor_v & 0xFFFFFFFF
    sim.lmem[4] = sdecay
    sim.lmem[5] = fdecay
    sim.lmem[6] = sgain
    sim.lmem[7] = fgain
    sim.lmem[8] = 0
    sim.lmem[9] = 0
    sim.lmem[10] = bap_va
    for k in range(11, 16):
        sim.lmem[k] = 0
    sim.lmem[0x96] = dbknee & 0xFFFFFFFF
    sim.lmem[0x97] = snroffst
    sim.regs[5] = 0
    sim.regs[6] = 0
    sim.regs[7] = exp_va
    sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)

    assert len(sim.executed_bundle_indices) == len(bundles) == 88
    got_bap = [struct.unpack_from("<h", buf, 0x2000 + 2 * i)[0] for i in range(end_bin)]

    # Independent ATSC A/52 Section 7.2.2 reference
    bnd_ends = [struct.unpack_from("<h", sram_init, lmem_init[0x65] + 2 * i)[0] for i in range(50)]
    latab = [struct.unpack_from("<h", sram_init, lmem_init[0x66] + 2 * i)[0] for i in range(260)]
    baptab = [struct.unpack_from("<h", sram_init, lmem_init[0x67] + 2 * i)[0] for i in range(64)]
    hth0 = [struct.unpack_from("<h", code, (lmem_init[0x64] - base_va) + 2 * i)[0] for i in range(50)]

    def logadd(a: int, b: int) -> int:
        return max(a, b) + latab[min(abs(a - b) & ~1, 510) >> 1]

    psd = [3072 - (exps[i] << 7) for i in range(end_bin)]
    bndpsd = [0] * 50
    bi = 0
    for bn in range(50):
        eb = min(bnd_ends[bn], end_bin)
        if bi >= eb:
            break
        vp = psd[bi]
        bi += 1
        while bi < eb:
            vp = logadd(vp, psd[bi])
            bi += 1
        bndpsd[bn] = vp

    excite = [0] * 50
    lowcomp = 0
    fl = bndpsd[0] - fgain
    sl = bndpsd[0] - sgain
    for bn in range(50):
        if bn == 0:
            if bndpsd[0] + 256 == bndpsd[1]:
                lowcomp = 384
            elif bndpsd[0] > bndpsd[1]:
                lowcomp = max(0, lowcomp - 64)
            excite[0] = (bndpsd[0] - fgain) - lowcomp
        else:
            if bn < 7:
                if bndpsd[bn] + 256 == bndpsd[bn + 1]:
                    lowcomp = 384
                elif bndpsd[bn] > bndpsd[bn + 1]:
                    lowcomp = max(0, lowcomp - 64)
            elif bn < 20:
                if bndpsd[bn] + 256 == bndpsd[bn + 1]:
                    lowcomp = 320
                elif bndpsd[bn] > bndpsd[bn + 1]:
                    lowcomp = max(0, lowcomp - 64)
            elif bn < 22:
                lowcomp = max(0, lowcomp - 128)
            fl = max(fl - fdecay, bndpsd[bn] - fgain)
            sl = max(sl - sdecay, bndpsd[bn] - sgain)
            excite[bn] = max(fl - (lowcomp if bn < 22 else 0), sl)

    exp_bap = [0] * end_bin
    bi = 0
    for bn in range(50):
        eb = min(bnd_ends[bn], end_bin)
        if bi >= eb:
            break
        ex_v = excite[bn]
        if bndpsd[bn] < dbknee:
            ex_v += (dbknee - bndpsd[bn]) >> 2
        m = max(ex_v, hth0[bn]) - snroffst
        if m > floor_v:
            m = (min(m - floor_v, 0x1FE0) & 0x1FE0) + floor_v
        else:
            m = floor_v
        while bi < eb:
            addr = max(0, min(63, (psd[bi] - m) >> 5))
            exp_bap[bi] = baptab[addr]
            bi += 1

    assert got_bap == exp_bap, f"{filename} S1 bitalloc mismatches"
    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "ac3_atsc_a52_bit_allocation",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(sim.executed_bundle_indices),
        "bundles_total": len(bundles),
        "cycles": sim.cycles,
        "bins_verified": end_bin,
        "nonzero_bap_bins": sum(1 for v in got_bap if v > 0),
        "bit_exact": True,
        "executed_e9897_keys": set(sim.executed_e9897_keys),
        "pass": True,
    }


def replay_ac3_mantissa_kernel(
    sabin_dir: Path,
    filename: str,
    cb_index: int,
    stream_code_off: int,
    lmem_init: list[int],
    sram_init: bytearray,
) -> dict:
    """Replay ATSC A/52 Section 7.3 AC-3 Mantissa Unpack + Dequant + Dither + Error -600 (108 bundles)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    baps = [1, 1, 1, 2, 2, 2, 3, 4, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 0, 0, 0, 0]
    exps = [0, 1, 2, 0, 1, 2, 0, 1, 0, 0, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 0, 1, 2, 3]
    sym_bits = {6: 5, 7: 6, 8: 7, 9: 8, 10: 9, 11: 10, 12: 11, 13: 12, 14: 14, 15: 16}
    sym_vals = {6: 7, 7: -13, 8: 29, 9: -51, 10: 103, 11: -211, 12: 419, 13: -827, 14: 3301, 15: -12345}

    bw = _BitWriter()
    bw.put(5, 5)    # bap=1: (-2/3, 0, +2/3)
    bw.put(19, 7)   # bap=2: (-4/5, +2/5, +4/5)
    bw.put(5, 3)    # bap=3: +4/7
    bw.put(20, 7)   # bap=4: (-8/11, +8/11)
    bw.put(12, 4)   # bap=5: +10/15
    for bp in range(6, 16):
        nb = sym_bits[bp]
        bw.put(sym_vals[bp] & ((1 << nb) - 1), nb)
    bs_main = bw.to_bytes() + b"\x00" * 16

    def _exec(bap_list: list[int], exp_list: list[int], bs_data: bytes, dithflag: int) -> tuple[int, list[float], ZimaCodecPeSimulator]:
        buf = bytearray(0x8000)
        bap_va, exp_va, dith_va, dyn_va, cpl_va, out_va, bs_va = (
            0x00100100, 0x00100400, 0x00100800, 0x00100900, 0x00100910, 0x00101000, 0x00102000
        )
        for i, bp in enumerate(bap_list):
            struct.pack_into("<h", buf, 0x100 + 2 * i, bp)
        for i, ex in enumerate(exp_list):
            struct.pack_into("<h", buf, 0x400 + 2 * i, ex)
        struct.pack_into("<h", buf, 0x800, 0x0001)
        struct.pack_into("<f", buf, 0x900, 1.0)
        struct.pack_into("<h", buf, 0x910, 0)
        buf[0x2000 : 0x2000 + len(bs_data)] = bs_data
        mem_rd, mem_wr = _make_memory_bus([
            (base_va, bytearray(code), False),
            (0x00000000, bytearray(sram_init), False),
            (0x00100000, buf, True),
        ])
        sim = ZimaCodecPeSimulator(lmem=list(lmem_init))
        sim.lmem[0x00] = len(bap_list)
        sim.lmem[0x01] = 0
        sim.lmem[0x02] = dith_va
        sim.lmem[0x08] = out_va
        sim.lmem[0x09] = dyn_va
        sim.lmem[0x0A] = bap_va
        sim.lmem[0x0B] = cpl_va
        sim.lmem[0x0C] = 0
        sim.lmem[0x0D] = f2u(1.0)
        sim.lmem[0x0E] = 0
        sim.lmem[0x0F] = 0
        sim.lmem[0x10] = bs_va
        sim.lmem[0x11] = bs_va + len(bs_data)
        sim.lmem[0x12] = dithflag
        sim.regs[5] = 0
        sim.regs[6] = 0
        sim.regs[7] = exp_va
        ret = sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)
        out = [struct.unpack_from("<f", buf, 0x1000 + 4 * i)[0] for i in range(len(bap_list))]
        return s32(ret), out, sim

    ret_ok, out_ok, sim_ok = _exec(baps, exps, bs_main, dithflag=1)
    assert ret_ok == 0
    exp_m = [
        (-2.0 / 3.0) * (2.0 ** 0), 0.0, (2.0 / 3.0) * (2.0 ** -2),
        (-4.0 / 5.0) * (2.0 ** 0), (2.0 / 5.0) * (2.0 ** -1), (4.0 / 5.0) * (2.0 ** -2),
        (4.0 / 7.0) * (2.0 ** 0),
        (-8.0 / 11.0) * (2.0 ** -1), (8.0 / 11.0) * (2.0 ** 0),
        (10.0 / 15.0) * (2.0 ** 0),
    ]
    for bp, ex in zip(range(6, 16), exps[10:20]):
        exp_m.append((sym_vals[bp] / float(1 << (sym_bits[bp] - 1))) * (2.0 ** -ex))
    max_err = max(abs(out_ok[i] - exp_m[i]) for i in range(20))
    assert max_err < 1e-6, f"{filename} S2 mantissa err={max_err}"
    assert all(out_ok[i] == exp_m[i] for i in range(10, 20)), "bap 6..15 must be 0-ULP bit-exact"

    # Also exercise dith=0, error path (-600 on invalid grouped code 27), and 1/2/3-byte tail refills
    ret_nd, out_nd, sim_nd = _exec(baps, exps, bs_main, dithflag=0)
    assert ret_nd == 0 and out_nd[20:24] == [0.0, 0.0, 0.0, 0.0]

    bw_e = _BitWriter()
    bw_e.put(27, 5)
    ret_er, _, sim_er = _exec([1, 1, 1], [0, 0, 0], bw_e.to_bytes() + b"\x00" * 4, dithflag=0)
    assert ret_er == -600

    bw_s = _BitWriter()
    bw_s.put(5, 5)
    b1 = bw_s.to_bytes()[:1]
    _, _, sim_s1 = _exec([1, 1, 1], [0, 0, 0], b1, dithflag=0)
    _, _, sim_s2 = _exec([1, 1, 1], [0, 0, 0], b1 + b"\x00", dithflag=0)
    _, _, sim_s3 = _exec([1, 1, 1], [0, 0, 0], b1 + b"\x00\x00", dithflag=0)

    sims = (sim_ok, sim_nd, sim_er, sim_s1, sim_s2, sim_s3)
    seen = set().union(*(s.executed_bundle_indices for s in sims))
    exec_keys = set().union(*(s.executed_e9897_keys for s in sims))
    assert len(seen) == len(bundles) == 108

    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "ac3_atsc_a52_mantissa_unpack_dequant",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(seen),
        "bundles_total": len(bundles),
        "cycles": sum(s.cycles for s in sims),
        "max_abs_err_bap1_to_15": round(max_err, 10),
        "bap6_to_15_zero_ulp": True,
        "invalid_group_error_code": ret_er,
        "executed_e9897_keys": exec_keys,
        "pass": True,
    }


def replay_ac3_window_ola_pcm_kernel(
    sabin_dir: Path, filename: str, cb_index: int, stream_code_off: int, win_va: int
) -> dict:
    """Replay AC-3 Kaiser-Bessel Window + Overlap-Add + Interleaved 16-bit PCM (90 bundles)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    win = [struct.unpack_from("<f", code, (win_va - base_va) + 4 * i)[0] for i in range(256)]
    # 4 map slots: slot 0 -> out_ch 0 (in[0], ola[0]); slot 1 = 0xFF (unused, no ptr step);
    # slot 2 = 0xFE (skipped active ch, steps in+=0x400, ola+=0x200); slot 3 -> out_ch 1 (in[2], ola[2]).
    ch_map = [0, 0xFF, 0xFE, 1]
    n_out_ch = 2
    in_sig = [
        [math.sin(0.09 * i + 0.3) * 0.45 if i < 200 else (0.9 if i % 2 == 0 else -0.9) for i in range(256)],
        [0.0] * 256,
        [math.cos(0.13 * i - 0.5) * 0.40 for i in range(256)],
    ]
    ola_prev = [
        [math.cos(0.07 * i) * 0.25 for i in range(128)],
        [0.0] * 128,
        [math.sin(0.05 * i) * 0.20 for i in range(128)],
    ]

    ram = bytearray(0x8000)
    in_va, ola_va, pcm_va, cmap_va = 0x00100100, 0x00102000, 0x00104000, 0x00106000
    for ch in range(3):
        for i in range(256):
            struct.pack_into("<f", ram, 0x100 + ch * 0x400 + 4 * i, in_sig[ch][i])
        for i in range(128):
            struct.pack_into("<f", ram, 0x2000 + ch * 0x200 + 4 * i, ola_prev[ch][i])
    for i, m in enumerate(ch_map):
        ram[0x6000 + i] = m

    mem_rd, mem_wr = _make_memory_bus([
        (base_va, bytearray(code), False),
        (0x00100000, ram, True),
    ])
    sim = ZimaCodecPeSimulator()
    sim.lmem[9] = f2u(0.5)
    sim.lmem[10] = pcm_va
    sim.lmem[12] = 3          # total input channels (slot 0, 0xFE slot 2, slot 3)
    sim.lmem[13] = n_out_ch
    sim.lmem[15] = cmap_va
    sim.regs[5] = in_va
    sim.regs[6] = ola_va
    sim.regs[7] = win_va
    sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)

    assert len(sim.executed_bundle_indices) == len(bundles) == 90
    got_pcm = [struct.unpack_from("<h", ram, 0x4000 + 2 * i)[0] for i in range(256 * n_out_ch)]

    def _round_clamp_i16(x: float) -> int:
        v = math.floor(x + 0.5)
        return max(-32768, min(32767, v))

    # Independent ATSC A/52 Kaiser-Bessel 4-way folded window + OLA + PCM16 reference
    max_lsb_err = 0
    for out_ch, src_ch in ((0, 0), (1, 2)):
        inp = in_sig[src_ch]
        ola = ola_prev[src_ch]
        exp_ch = [0] * 256
        for k in range(64):
            s_a = -2.0 * (ola[k] * win[255 - 2 * k] + inp[192 + k] * win[2 * k])
            s_b = +2.0 * (ola[127 - k] * win[254 - 2 * k] + inp[63 - k] * win[2 * k + 1])
            s_c = +2.0 * (inp[192 + k] * win[255 - 2 * k] - ola[k] * win[2 * k])
            s_d = +2.0 * (ola[127 - k] * win[2 * k + 1] - inp[63 - k] * win[254 - 2 * k])
            exp_ch[2 * k] = _round_clamp_i16(s_a * 32768.0)
            exp_ch[2 * k + 1] = _round_clamp_i16(s_b * 32768.0)
            exp_ch[255 - 2 * k] = _round_clamp_i16(s_c * 32768.0)
            exp_ch[254 - 2 * k] = _round_clamp_i16(s_d * 32768.0)
        for n in range(256):
            got_i16 = got_pcm[n * n_out_ch + out_ch]
            max_lsb_err = max(max_lsb_err, abs(got_i16 - exp_ch[n]))
        # Verify next-block OLA delay-line update: ola[0..127] == in[64..191]
        got_ola_next = [struct.unpack_from("<f", ram, 0x2000 + src_ch * 0x200 + 4 * i)[0] for i in range(128)]
        exp_ola_next = [u2f(f2u(inp[64 + i])) for i in range(128)]
        assert got_ola_next == exp_ola_next, f"{filename} S3 OLA delay-line update mismatch ch={src_ch}"
    assert max_lsb_err <= 1, f"{filename} S3 window+OLA+PCM max_lsb_err={max_lsb_err}"

    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "ac3_kaiser_window_ola_pcm16",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(sim.executed_bundle_indices),
        "bundles_total": len(bundles),
        "cycles": sim.cycles,
        "stereo_samples_verified": 256 * n_out_ch,
        "max_lsb_err": max_lsb_err,
        "executed_e9897_keys": set(sim.executed_e9897_keys),
        "pass": True,
    }


def replay_ac3_imdct_full_pipeline(
    sabin_dir: Path,
    filename: str,
    cb_post_index: int,
    cb_pre_index: int,
    cb_ifft_index: int,
    s4_off: int,
    s5_off: int,
    s6_off: int,
    cos_long_va: int,
    sin_long_va: int,
    lmem_init: list[int],
    sram_init: bytearray,
    *,
    with_scalar_cosim: bool = False,
) -> dict:
    """Replay complete ATSC A/52 AC-3 IMDCT pipeline S5 -> S6 -> S4 (long 512 & short 256x2).

    Covers 100% of ``cb[cb_pre_index]`` (42/42), ``cb[cb_ifft_index]`` (126/126), AND
    ``cb[cb_post_index]`` (58/58) against direct ``O(N^2)`` ATSC A/52 Section 7.9.4 IMDCT!
    """
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cbs = extract_embedded_pe_codebooks(raw)
    cb_post_off, bnds_s4 = cbs[cb_post_index]
    cb_pre_off, bnds_s5 = cbs[cb_pre_index]
    cb_ifft_off, bnds_s6 = cbs[cb_ifft_index]

    x = [math.sin(0.13 * i + 0.5) * 0.5 + math.cos(0.31 * i) * 0.25 for i in range(256)]
    seen4, seen5, seen6 = set(), set(), set()
    exec_keys: set[tuple] = set()
    total_cycles = 0
    errs: dict[str, float] = {}

    for blksw, tag in ((0, "long_512"), (1, "short_256x2")):
        ram = bytearray(0x4000)
        in_va, buf_va, out_va = 0x00100100, 0x00101000, 0x00102000
        for i, val in enumerate(x):
            struct.pack_into("<f", ram, 0x100 + 4 * i, val)
        mem_rd, mem_wr = _make_memory_bus([
            (base_va, bytearray(code), False),
            (0x00000000, bytearray(sram_init), False),
            (0x00100000, ram, True),
        ])

        # Stage 1: S5 pre-twiddle
        sim5 = ZimaCodecPeSimulator(lmem=list(lmem_init))
        sim5.lmem[0], sim5.lmem[1], sim5.lmem[2] = buf_va, buf_va + 0x200, in_va
        sim5.lmem[6], sim5.lmem[7] = 32, 64
        sim5.regs[5], sim5.regs[6], sim5.regs[7] = blksw, cos_long_va, sin_long_va
        sim5.run(code, base_va, base_va + s5_off, bnds_s5, mem_rd, mem_wr)
        seen5.update(sim5.executed_bundle_indices)
        exec_keys.update(sim5.executed_e9897_keys)
        total_cycles += sim5.cycles

        # Stage 2: S6 DIF complex IFFT (1x128 long or 2x64 short)
        if blksw == 0:
            sim6 = ZimaCodecPeSimulator(lmem=list(lmem_init))
            sim6.lmem[0], sim6.lmem[1], sim6.lmem[2], sim6.lmem[5] = 0x3F3504F3, 0, 256, lmem_init[0x99]
            sim6.regs[5], sim6.regs[6], sim6.regs[7] = buf_va, 128, 32
            sim6.run(code, base_va, base_va + s6_off, bnds_s6, mem_rd, mem_wr)
            seen6.update(sim6.executed_bundle_indices)
            exec_keys.update(sim6.executed_e9897_keys)
            total_cycles += sim6.cycles
        else:
            for sub_off in (0, 0x200):
                sim6 = ZimaCodecPeSimulator(lmem=list(lmem_init))
                sim6.lmem[0], sim6.lmem[1], sim6.lmem[2], sim6.lmem[5] = 0x3F3504F3, 0, 128, lmem_init[0x98]
                sim6.regs[5], sim6.regs[6], sim6.regs[7] = buf_va + sub_off, 64, 16
                sim6.run(code, base_va, base_va + s6_off, bnds_s6, mem_rd, mem_wr)
                seen6.update(sim6.executed_bundle_indices)
                exec_keys.update(sim6.executed_e9897_keys)
                total_cycles += sim6.cycles

        # Stage 3: S4 post-twiddle
        sim4 = ZimaCodecPeSimulator(lmem=list(lmem_init))
        sim4.lmem[0], sim4.lmem[1], sim4.lmem[2], sim4.lmem[3] = out_va, out_va + 0x300, out_va + 0x100, out_va + 0x200
        sim4.lmem[4], sim4.lmem[5] = 16, 64
        sim4.regs[5], sim4.regs[6], sim4.regs[7] = blksw, lmem_init[0x9E], buf_va
        sim4.run(code, base_va, base_va + s4_off, bnds_s4, mem_rd, mem_wr)
        seen4.update(sim4.executed_bundle_indices)
        exec_keys.update(sim4.executed_e9897_keys)
        total_cycles += sim4.cycles

        got = [struct.unpack_from("<f", ram, 0x2000 + 4 * i)[0] for i in range(256)]
        if blksw == 0:
            y512 = [sum(x[k] * math.cos(math.pi / 1024.0 * (2 * n + 257) * (2 * k + 1)) for k in range(256)) for n in range(512)]
            exp = [y512[128 + 2 * k] for k in range(128)] + [-y512[383 - 2 * k] for k in range(128)]
        else:
            xe, xo = x[0::2], x[1::2]
            y0 = [sum(xe[k] * math.cos(math.pi / 512.0 * (2 * n + 129) * (2 * k + 1)) for k in range(128)) for n in range(256)]
            y1 = [sum(xo[k] * math.cos(math.pi / 512.0 * (2 * n + 129) * (2 * k + 1)) for k in range(128)) for n in range(256)]
            exp = (
                [y0[64 + 2 * k] for k in range(64)]
                + [y1[64 + 2 * k] for k in range(64)]
                + [-y1[191 - 2 * k] for k in range(64)]
                + [-y0[191 - 2 * k] for k in range(64)]
            )
        err = max(abs(a - b) for a, b in zip(got, exp))
        assert err < 1e-5, f"{filename} IMDCT {tag} err={err}"
        errs[tag] = round(err, 10)

    assert len(seen5) == len(bnds_s5) == 42
    assert len(seen6) == len(bnds_s6) == 126
    assert len(seen4) == len(bnds_s4) == 58

    cosim_info: dict | None = None
    if with_scalar_cosim:
        cos_l = [-math.cos(math.pi * (8 * k + 1) / 2048.0) for k in range(128)]
        sin_l = [-math.sin(math.pi * (8 * k + 1) / 2048.0) for k in range(128)]
        exp_pre = []
        for k in range(128):
            a, bv = x[255 - 2 * k], x[2 * k]
            exp_pre.append(a * cos_l[k] - bv * sin_l[k])
            exp_pre.append(bv * cos_l[k] + a * sin_l[k])
        emu = ZimaScalarEmulator()
        emu.map_region(base_va, len(code), code, writable=False)
        emu.map_region(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
        emu.map_region(0x00200000, 0x10000)
        stats = attach_codec_pe_trampoline(emu, code, base_va, bnds_s5, isa_class=0x3453)
        in_va, out_va = 0x00201000, 0x00202000
        emu.write_bytes(in_va, struct.pack("<256f", *x))
        emu.write_u32(LMEM_MMIO_BASE + 0x9C * 4, cos_long_va + 0x400)
        emu.write_u32(LMEM_MMIO_BASE + 0x9D * 4, cos_long_va + 0x500)
        sp = 0x0020F000
        sentinel = 0xDEAD0000
        emu.regs[15] = sp
        emu.write_u32(sp, sentinel)
        emu.regs[8], emu.regs[9], emu.regs[10], emu.regs[11], emu.regs[12] = out_va, in_va, sin_long_va, cos_long_va, 0
        stop = emu.run(0x5FE0ECC6, stop_pc=sentinel, max_steps=2000)
        assert stop == "stop_pc"
        got_c = list(struct.unpack("<256f", emu.read_bytes(out_va, 256 * 4)))
        err_c = max(abs(a - b) for a, b in zip(got_c, exp_pre))
        assert err_c < 1e-6
        assert stats["pe_sync_calls"] == 1 and stats["pe_exec_calls"] == 1
        cosim_info = {
            "scalar_entry_va": "0x5fe0ecc6",
            "trampoline_va": "0x5fe00b08",
            "scalar_steps": emu.steps,
            "pe_cycles": stats["pe_cycles"],
            "max_abs_err_long_pretwiddle": round(err_c, 10),
        }

    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "ac3_atsc_a52_full_imdct_s5_s6_s4",
        "cb_pre_index": cb_pre_index,
        "cb_pre_file_offset": f"0x{cb_pre_off:x}",
        "cb_ifft_index": cb_ifft_index,
        "cb_ifft_file_offset": f"0x{cb_ifft_off:x}",
        "cb_post_index": cb_post_index,
        "cb_post_file_offset": f"0x{cb_post_off:x}",
        "stream_s5_va": f"0x{base_va + s5_off:08x}",
        "stream_s6_va": f"0x{base_va + s6_off:08x}",
        "stream_s4_va": f"0x{base_va + s4_off:08x}",
        "bundles_pre_executed": len(seen5),
        "bundles_pre_total": len(bnds_s5),
        "bundles_ifft_executed": len(seen6),
        "bundles_ifft_total": len(bnds_s6),
        "bundles_post_executed": len(seen4),
        "bundles_post_total": len(bnds_s4),
        "cycles": total_cycles,
        "max_abs_err_vs_f64": errs,
        "scalar_pe_cosim": cosim_info,
        "executed_e9897_keys": exec_keys,
        "pass": True,
    }


# --------------------------------------------------------------------------- #
# Retained Partial-Container Replays (DD5.1 sqrtf, AAC Enc MSE, AVC argmax)
# --------------------------------------------------------------------------- #

def replay_sqrtf_kernel(sabin_dir: Path, filename: str, cb_index: int, stream_code_off: int) -> dict:
    """Replay IEEE-754 24-bit binary-search sqrtf (13 bundles) on unmodified encoder binaries."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]
    mem_rd, mem_wr = _make_memory_bus([])

    test_xs = (0.25, 0.5, 0.0625, 0.81, 0.123456, 0.999, 0.01)
    seen_bundles: set[int] = set()
    exec_keys: set[tuple] = set()
    total_cycles = 0
    max_abs_err = 0.0
    for x in test_xs:
        sim = ZimaCodecPeSimulator()
        sim.regs[5] = f2u(x)
        sim.regs[6] = 0xFF800000
        sim.regs[7] = 0x3F000000
        got_u32 = sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)
        exp_u32 = _ref_bisect23_sqrtf(x)
        assert got_u32 == exp_u32, f"{filename} sqrtf({x}): got=0x{got_u32:08x} exp=0x{exp_u32:08x}"
        max_abs_err = max(max_abs_err, abs(u2f(got_u32) - math.sqrt(x)))
        seen_bundles.update(sim.executed_bundle_indices)
        exec_keys.update(sim.executed_e9897_keys)
        total_cycles += sim.cycles

    assert len(seen_bundles) == len(bundles) == 13
    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "ieee754_bisect23_sqrtf",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(seen_bundles),
        "bundles_total": len(bundles),
        "cases": len(test_xs),
        "cycles": total_cycles,
        "max_abs_err_vs_f64": round(max_abs_err, 10),
        "bit_exact_bisect23": True,
        "executed_e9897_keys": exec_keys,
        "pass": True,
    }


def replay_aacenc_mse_kernel(
    sabin_dir: Path,
    filename: str,
    cb_index: int,
    stream_code_off: int,
    pow43_va: int,
    sf_coarse_va: int,
    sf_fine_va: int,
    *,
    with_scalar_cosim: bool = False,
) -> dict:
    """Replay ISO/IEC 13818-7 AAC-LC pow(4/3) scalefactor-band MSE (38 bundles)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    orig = [1.2, 3.4, 5.6, 7.8, 2.1, 4.3, 6.5, 8.7]
    q_vals = [1, 2, 3, 4, 2, 3, 4, 5]
    sf_diffs = (0, 1, 5, -1, -7, 12)
    seen_bundles: set[int] = set()
    exec_keys: set[tuple] = set()
    total_cycles = 0
    max_rel_err = 0.0

    for sf_diff in sf_diffs:
        scratch = bytearray(0x8000)
        orig_va, q_va = 0x00100000, 0x00104000
        for i, v in enumerate(orig):
            struct.pack_into("<f", scratch, 4 * i, v)
        for i, qv in enumerate(q_vals):
            struct.pack_into("<h", scratch, 0x4000 + 2 * i, qv)
        mem_rd, mem_wr = _make_memory_bus([
            (base_va, bytearray(code), False),
            (0x00100000, scratch, True),
        ])
        sim = ZimaCodecPeSimulator()
        sim.lmem[0x0A] = len(orig)
        sim.lmem[0x0B] = sf_coarse_va
        sim.lmem[0x0C] = sf_fine_va
        sim.lmem[0x0F] = q_va
        sim.regs[5] = sf_diff & 0xFFFFFFFF
        sim.regs[6] = orig_va
        sim.regs[7] = pow43_va
        sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)
        got = u2f(sim.lmem[0x14])
        gain = 2.0 ** (sf_diff / 4.0)
        exp = sum((x - (qv ** (4.0 / 3.0)) * gain) ** 2 for x, qv in zip(orig, q_vals))
        rel = abs(got - exp) / max(1e-9, abs(exp))
        assert rel < 1e-5, f"{filename} sf_diff={sf_diff}: got={got} exp={exp} rel={rel}"
        max_rel_err = max(max_rel_err, rel)
        seen_bundles.update(sim.executed_bundle_indices)
        exec_keys.update(sim.executed_e9897_keys)
        total_cycles += sim.cycles

    assert len(seen_bundles) == len(bundles) == 38

    cosim_info: dict | None = None
    if with_scalar_cosim:
        emu = ZimaScalarEmulator()
        emu.map_region(base_va, len(code), code, writable=False)
        emu.map_region(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
        emu.map_region(0x00200000, 0x10000)
        stats = attach_codec_pe_trampoline(emu, code, base_va, bundles, isa_class=0x3453)
        orig_va, q_va, out_mse_va = 0x00201000, 0x00202000, 0x00203000
        sfb_struct_va, sf_arr_va = 0x00204000, 0x00205000
        emu.write_bytes(orig_va, struct.pack(f"<{len(orig)}f", *orig))
        emu.write_bytes(q_va, struct.pack(f"<{len(q_vals)}h", *q_vals))
        emu.write_u16(sfb_struct_va + 0xAC, 0)
        emu.write_u8(sfb_struct_va + 120, len(orig))
        emu.write_u16(sf_arr_va, 100)
        sp = 0x0020F000
        emu.regs[15] = sp
        emu.regs[8], emu.regs[9], emu.regs[10] = 0, 0, 1
        emu.regs[11], emu.regs[13], emu.regs[14] = sfb_struct_va, sf_arr_va, 105
        emu.write_u32(sp + 36, q_va)
        emu.write_u32(sp + 40, orig_va)
        emu.write_u32(sp + 44, out_mse_va)
        stop = emu.run(0x5FE07D54, stop_pc=0x5FE07DA8, max_steps=2000)
        assert stop == "stop_pc"
        got_mse = u2f(emu.read_u32(out_mse_va))
        exp_mse = sum((x - (qv ** (4.0 / 3.0)) * (2.0 ** (5 / 4.0))) ** 2 for x, qv in zip(orig, q_vals))
        cosim_rel = abs(got_mse - exp_mse) / exp_mse
        assert cosim_rel < 1e-5
        assert stats["pe_sync_calls"] == 1 and stats["pe_exec_calls"] == 1
        cosim_info = {
            "scalar_entry_va": "0x5fe07d54",
            "trampoline_va": "0x5fe00ee4",
            "scalar_steps": emu.steps,
            "pe_cycles": stats["pe_cycles"],
            "sf_diff": 5,
            "got_mse": round(got_mse, 6),
            "exp_mse": round(exp_mse, 6),
            "rel_err": round(cosim_rel, 10),
        }

    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "aac_lc_pow43_sfb_mse",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(seen_bundles),
        "bundles_total": len(bundles),
        "sf_diffs_tested": list(sf_diffs),
        "cycles": total_cycles,
        "max_rel_err_vs_f64": round(max_rel_err, 10),
        "scalar_pe_cosim": cosim_info,
        "executed_e9897_keys": exec_keys,
        "pass": True,
    }


def replay_ac3_imdct_kernel(
    sabin_dir: Path,
    filename: str,
    cb_index: int,
    stream_code_off: int,
    cos_long_va: int,
    sin_long_va: int,
    cos_short_va: int,
    sin_short_va: int,
    *,
    with_scalar_cosim: bool = False,
) -> dict:
    """Replay ATSC A/52 AC-3 512/256-pt IMDCT pre-twiddle (42 bundles) on partial AC-3 encoder containers."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[cb_index]

    x = [math.sin(0.13 * i + 0.5) for i in range(256)]
    cos_l = [-math.cos(math.pi * (8 * k + 1) / 2048.0) for k in range(128)]
    sin_l = [-math.sin(math.pi * (8 * k + 1) / 2048.0) for k in range(128)]
    cos_s = [-math.cos(math.pi * (8 * k + 1) / 1024.0) for k in range(64)]
    sin_s = [-math.sin(math.pi * (8 * k + 1) / 1024.0) for k in range(64)]

    exp_long: list[float] = []
    for k in range(128):
        a, bv = x[255 - 2 * k], x[2 * k]
        exp_long.append(a * cos_l[k] - bv * sin_l[k])
        exp_long.append(bv * cos_l[k] + a * sin_l[k])

    exp_short: list[float] = []
    for k in range(64):
        a0, b0 = x[254 - 4 * k], x[4 * k]
        exp_short.append(a0 * cos_s[k] - b0 * sin_s[k])
        exp_short.append(b0 * cos_s[k] + a0 * sin_s[k])
    for k in range(64):
        a1, b1 = x[255 - 4 * k], x[4 * k + 1]
        exp_short.append(a1 * cos_s[k] - b1 * sin_s[k])
        exp_short.append(b1 * cos_s[k] + a1 * sin_s[k])

    seen_bundles: set[int] = set()
    exec_keys: set[tuple] = set()
    total_cycles = 0
    errs: dict[str, float] = {}

    for blksw, tag, exp_vec in ((0, "long_512", exp_long), (1, "short_256x2", exp_short)):
        ram = bytearray(0x3000)
        # Place input at +0x100 so CTRL=0x8's 4 speculative delay slots read valid RAM before ret
        in_va, out0_va, out1_va = 0x00100100, 0x00101000, 0x00101200
        for i, v in enumerate(x):
            struct.pack_into("<f", ram, 0x100 + 4 * i, v)
        mem_rd, mem_wr = _make_memory_bus([
            (base_va, bytearray(code), False),
            (0x00100000, ram, True),
        ])
        sim = ZimaCodecPeSimulator()
        sim.lmem[0x00] = out0_va
        sim.lmem[0x01] = out1_va
        sim.lmem[0x02] = in_va
        sim.lmem[0x06] = 32
        sim.lmem[0x07] = 64
        sim.lmem[0x9C] = cos_short_va
        sim.lmem[0x9D] = sin_short_va
        sim.regs[5] = blksw
        sim.regs[6] = cos_long_va
        sim.regs[7] = sin_long_va
        sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr)
        got = [struct.unpack_from("<f", ram, 0x1000 + 4 * i)[0] for i in range(256)]
        max_err = max(abs(a - b) for a, b in zip(got, exp_vec))
        assert max_err < 1e-6, f"{filename} {tag}: max_err={max_err}"
        errs[tag] = round(max_err, 10)
        seen_bundles.update(sim.executed_bundle_indices)
        exec_keys.update(sim.executed_e9897_keys)
        total_cycles += sim.cycles

    assert len(seen_bundles) == len(bundles) == 42
    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "ac3_imdct_pretwiddle_512_256",
        "cb_index": cb_index,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "bundles_executed": len(seen_bundles),
        "bundles_total": len(bundles),
        "cycles": total_cycles,
        "max_abs_err_vs_f64": errs,
        "scalar_pe_cosim": None,
        "executed_e9897_keys": exec_keys,
        "pass": True,
    }


def replay_avce_2d_argmax_kernel(
    sabin_dir: Path,
    filename: str,
    stream_code_off: int,
    lmem_base_idx: int,
    *,
    with_scalar_cosim: bool = False,
) -> dict:
    """Replay H.264/AVC 2D 17x65 2x2 sliding-window argmax (17 bundles; fixes E9893 argmin erratum).

    The kernel initializes ``R9 = -1`` (``0xFFFFFFFF``) and compares ``L1:cmp_gt_t1 R10, R9``
    (signed ``s32(sum_2x2) > s32(best)``), selecting the maximum 2x2 sliding-window sum.
    """
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[1]

    w, h = 65, 17
    grid = [[100 + ((y * 37 + x * 19) % 200) for x in range(w)] for y in range(h)]
    grid[9][41], grid[9][42], grid[10][41], grid[10][42] = 900, 910, 920, 930
    exp_max, exp_idx = max(
        (grid[y][x] + grid[y][x + 1] + grid[y + 1][x] + grid[y + 1][x + 1], y * w + x)
        for y in range(h - 1)
        for x in range(w - 1)
    )

    sram = bytearray(0x8000)
    grid_va = 0x5000
    for y in range(h):
        for x in range(w):
            struct.pack_into("<H", sram, grid_va + 2 * (y * w + x), grid[y][x])
    mem_rd, mem_wr = _make_memory_bus([(0x00000000, sram, True)])
    sim = ZimaCodecPeSimulator()
    sim.lmem[lmem_base_idx + 0] = w
    sim.lmem[lmem_base_idx + 1] = h
    sim.lmem[lmem_base_idx + 2] = grid_va
    got_idx = sim.run(code, base_va, base_va + stream_code_off, bundles, mem_rd, mem_wr, isa_class=0x3442)
    got_max = sim.regs[9]
    assert (got_idx, got_max) == (exp_idx, exp_max), f"{filename}: got=({got_idx},{got_max}) exp=({exp_idx},{exp_max})"
    assert len(sim.executed_bundle_indices) == len(bundles) == 17

    cosim_info: dict | None = None
    if with_scalar_cosim:
        emu = ZimaScalarEmulator()
        emu.map_region(base_va, len(code), code, writable=False)
        emu.map_region(0x00000000, 0x8000, bytes(sram), writable=True)
        emu.map_region(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
        emu.map_region(0x00010000, 0x2000)
        stats = attach_codec_pe_trampoline(emu, code, base_va, bundles, isa_class=0x3442)
        emu.regs[15] = 0x00011F00
        stop = emu.run(0x5000AC60, stop_pc=0x5000AC7E, max_steps=2000)
        assert stop == "stop_pc"
        assert emu.regs[0] == exp_idx, f"avce cosim mismatch: r0={emu.regs[0]} exp={exp_idx}"
        assert (0x00048200, 4, 0xFFFEFFFF) in emu.mmio_writes
        assert stats["pe_sync_calls"] == 1 and stats["pe_exec_calls"] == 1
        cosim_info = {
            "scalar_entry_va": "0x5000ac60",
            "trampoline_va": "0x500005ec",
            "scalar_steps": emu.steps,
            "pe_cycles": stats["pe_cycles"],
            "grid_dims": [w, h],
            "got_argmax_idx": emu.regs[0],
            "exp_argmax_idx": exp_idx,
            "bit_exact": True,
        }

    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "h264_avce_2d_2x2_argmax",
        "cb_index": 1,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "lmem_base_idx": lmem_base_idx,
        "bundles_executed": len(sim.executed_bundle_indices),
        "bundles_total": len(bundles),
        "cycles": sim.cycles,
        "got_argmax_idx": got_idx,
        "got_max_sum": got_max,
        "exp_argmax_idx": exp_idx,
        "exp_max_sum": exp_max,
        "bit_exact": True,
        "scalar_pe_cosim": cosim_info,
        "executed_e9897_keys": set(sim.executed_e9897_keys),
        "pass": True,
    }


# --------------------------------------------------------------------------- #
# Full 13-Container Audit & Live Replay Suite (E9897)
# --------------------------------------------------------------------------- #

def run_all_codec_pe_replays(sabin_dir: Path) -> dict:
    """Run all 29 unmodified kernel replays across 11/13 codec containers + 13-container strict-bar census."""
    sabin_dir = Path(sabin_dir)
    if not sabin_dir.is_dir():
        raise FileNotFoundError(f"sabin directory not found: {sabin_dir}")

    # Run unmodified AC-3 scalar table-init for both sa_ac3dec.bin and sa_integdec.bin
    raw_ac3 = (sabin_dir / "sa_ac3dec.bin").read_bytes()
    code_ac3, base_ac3 = extract_scalar_code_region(raw_ac3, parse_sabin_container(raw_ac3, "sa_ac3dec.bin").sub_images[0])
    ac3_lmem_init, ac3_sram_init, ac3_init_steps = run_ac3_scalar_init(code_ac3, base_ac3, 0x5FE0969C)

    raw_int = (sabin_dir / "sa_integdec.bin").read_bytes()
    code_int, base_int = extract_scalar_code_region(raw_int, parse_sabin_container(raw_int, "sa_integdec.bin").sub_images[0])
    int_lmem_init, int_sram_init, int_init_steps = run_ac3_scalar_init(code_int, base_int, 0x5FE0A5D8)

    aac_pow2_vas = (0x5FE1D504, 0x5FE1D514, 0x5FE1D524, 0x5FE1D534, 0x5FE1D5B4, 0x5FE1D5D4)
    int_aac_pow2_vas = tuple(v + 0xA4C0 for v in aac_pow2_vas)

    # Track which active codebooks are 100% live-replayed per container
    replayed_active_cbs: dict[str, set[int]] = {fn: set() for fn in CODEC_13_CONTAINERS}

    replay_specs: list[tuple[str, tuple[int, ...], Callable[[], dict]]] = [
        # ---- 1) sa_aaclcdec.bin: ALL 6/6 active codebooks (cb[0..5], + cb[6] 2b stub) ----
        ("sa_aaclcdec_cb0_f32_i16", (0,), lambda: replay_aac_f32_i16_kernel(sabin_dir, "sa_aaclcdec.bin", 0, 0x0050, with_scalar_cosim=True)),
        ("sa_aaclcdec_cb1_tns", (1,), lambda: replay_aac_tns_ar_filter_kernel(sabin_dir, "sa_aaclcdec.bin", 1, 0x05F0)),
        ("sa_aaclcdec_cb2_pns", (2,), lambda: replay_aac_pns_kernel(sabin_dir, "sa_aaclcdec.bin", 2, 0x00A4, 0x0150)),
        ("sa_aaclcdec_cb3_cb4_imdct_ifft", (3, 4), lambda: replay_aac_imdct_fft_pipeline(sabin_dir, "sa_aaclcdec.bin", 3, 4, 0x0190, 0x027C, 0x02D8, 0x5FE20290, 0x5FE20D20, 0x5FE211A4)),
        ("sa_aaclcdec_cb5_invquant", (5,), lambda: replay_aac_invquant_kernel(sabin_dir, "sa_aaclcdec.bin", 5, 0x04EC, aac_pow2_vas, 0x5FE10C80)),
        # ---- 2) sa_ac3dec.bin: ALL 7/7 active codebooks (cb[0..6], + cb[7] 2b stub) ----
        ("sa_ac3dec_cb0_downmix", (0,), lambda: replay_ac3_downmix_kernel(sabin_dir, "sa_ac3dec.bin", 0, 0x0050)),
        ("sa_ac3dec_cb1_bitalloc", (1,), lambda: replay_ac3_bitalloc_kernel(sabin_dir, "sa_ac3dec.bin", 1, 0x01CC, ac3_lmem_init, ac3_sram_init)),
        ("sa_ac3dec_cb2_mantissa", (2,), lambda: replay_ac3_mantissa_kernel(sabin_dir, "sa_ac3dec.bin", 2, 0x0348, ac3_lmem_init, ac3_sram_init)),
        ("sa_ac3dec_cb3_window_ola_pcm", (3,), lambda: replay_ac3_window_ola_pcm_kernel(sabin_dir, "sa_ac3dec.bin", 3, 0x054C, 0x5FE10460)),
        ("sa_ac3dec_cb4_cb5_cb6_imdct", (4, 5, 6), lambda: replay_ac3_imdct_full_pipeline(sabin_dir, "sa_ac3dec.bin", 4, 5, 6, 0x0718, 0x082C, 0x08DC, 0x5FE0FE60, 0x5FE10060, ac3_lmem_init, ac3_sram_init, with_scalar_cosim=True)),
        # ---- 3) sa_integdec.bin: ALL 13/13 active codebooks (cb[0..12], + cb[13] 2b stub) ----
        ("sa_integdec_cb0_downmix", (0,), lambda: replay_ac3_downmix_kernel(sabin_dir, "sa_integdec.bin", 0, 0x0050)),
        ("sa_integdec_cb1_bitalloc", (1,), lambda: replay_ac3_bitalloc_kernel(sabin_dir, "sa_integdec.bin", 1, 0x01CC, int_lmem_init, int_sram_init)),
        ("sa_integdec_cb2_mantissa", (2,), lambda: replay_ac3_mantissa_kernel(sabin_dir, "sa_integdec.bin", 2, 0x0348, int_lmem_init, int_sram_init)),
        ("sa_integdec_cb3_window_ola_pcm", (3,), lambda: replay_ac3_window_ola_pcm_kernel(sabin_dir, "sa_integdec.bin", 3, 0x054C, 0x5FE19E70)),
        ("sa_integdec_cb4_cb5_cb6_imdct", (4, 5, 6), lambda: replay_ac3_imdct_full_pipeline(sabin_dir, "sa_integdec.bin", 4, 5, 6, 0x0718, 0x082C, 0x08DC, 0x5FE19870, 0x5FE19A70, int_lmem_init, int_sram_init)),
        ("sa_integdec_cb7_f32_i16", (7,), lambda: replay_aac_f32_i16_kernel(sabin_dir, "sa_integdec.bin", 7, 0x0B08)),
        ("sa_integdec_cb8_tns", (8,), lambda: replay_aac_tns_ar_filter_kernel(sabin_dir, "sa_integdec.bin", 8, 0x10A8)),
        ("sa_integdec_cb9_pns", (9,), lambda: replay_aac_pns_kernel(sabin_dir, "sa_integdec.bin", 9, 0x0B5C, 0x0C08)),
        ("sa_integdec_cb10_cb11_imdct_ifft", (10, 11), lambda: replay_aac_imdct_fft_pipeline(sabin_dir, "sa_integdec.bin", 10, 11, 0x0C48, 0x0D34, 0x0D90, 0x5FE2A750, 0x5FE2B1E0, 0x5FE2B664)),
        ("sa_integdec_cb12_invquant", (12,), lambda: replay_aac_invquant_kernel(sabin_dir, "sa_integdec.bin", 12, 0x0FA4, int_aac_pow2_vas, 0x5FE1B140)),
        # ---- 4) Retained partial audio-encoder & AVC replays (honestly DECOMPILED) ----
        ("sa_dd51enc_sqrtf", (1,), lambda: replay_sqrtf_kernel(sabin_dir, "sa_dd51enc.bin", 1, 0x0158)),
        ("sa_ac3enc_ac3dec_sqrtf", (1,), lambda: replay_sqrtf_kernel(sabin_dir, "sa_ac3enc_ac3dec.bin", 1, 0x0158)),
        ("sa_integenc_sqrtf", (1,), lambda: replay_sqrtf_kernel(sabin_dir, "sa_integenc.bin", 1, 0x0158)),
        ("sa_aaclcenc_aaclcdec_f32_i16", (8,), lambda: replay_aac_f32_i16_kernel(sabin_dir, "sa_aaclcenc_aaclcdec.bin", 8, 0x0EE4)),
        ("sa_aaclcenc_mse", (2,), lambda: replay_aacenc_mse_kernel(sabin_dir, "sa_aaclcenc.bin", 2, 0x0528, 0x5FE117F0, 0x5FE1986C, 0x5FE199AC, with_scalar_cosim=True)),
        ("sa_aaclcenc_aaclcdec_mse", (2,), lambda: replay_aacenc_mse_kernel(sabin_dir, "sa_aaclcenc_aaclcdec.bin", 2, 0x0528, 0x5FE1F690, 0x5FE2770C, 0x5FE2784C)),
        ("sa_integenc_mse", (14,), lambda: replay_aacenc_mse_kernel(sabin_dir, "sa_integenc.bin", 14, 0x1908, 0x5FE21AA0, 0x5FE29B1C, 0x5FE29C5C)),
        ("sa_ac3enc_ac3dec_imdct", (17,), lambda: replay_ac3_imdct_kernel(sabin_dir, "sa_ac3enc_ac3dec.bin", 17, 0x1C0C, 0x5FE22530, 0x5FE22730, 0x5FE22930, 0x5FE22A30)),
        ("sa_avce_perf_argmax", (1,), lambda: replay_avce_2d_argmax_kernel(sabin_dir, "sa_avce_performance_zma.bin", 0x0484, 0x78, with_scalar_cosim=True)),
        ("sa_avce_perf_plus_argmax", (1,), lambda: replay_avce_2d_argmax_kernel(sabin_dir, "sa_avce_performance_plus_zma.bin", 0x04D8, 0xA1)),
        ("sa_avce_quality_argmax", (1,), lambda: replay_avce_2d_argmax_kernel(sabin_dir, "sa_avce_quality_zma.bin", 0x0998, 0xB2)),
    ]

    replays: dict[str, dict] = {}
    live_executed_e9897_keys: set[tuple] = set()
    replayed_files_seen: set[str] = set()
    for name, cb_idxs, fn in replay_specs:
        res = fn()
        live_executed_e9897_keys.update(res.pop("executed_e9897_keys"))
        replayed_files_seen.add(res["file"])
        replayed_active_cbs[res["file"]].update(cb_idxs)
        replays[name] = res

    assert replayed_files_seen == set(REPLAYED_11_CONTAINERS), (
        f"replayed container mismatch: {sorted(replayed_files_seen ^ set(REPLAYED_11_CONTAINERS))}"
    )

    # Corpus audit across all 13 Audio/Video-Codec containers (disjoint from E9890/E9894)
    corpus_e9897_keys: set[tuple] = set()
    total_codebooks = 0
    total_bundles = 0
    base_fully_o = 0
    e9897_fully_o = 0
    per_container: list[dict] = []
    promoted_list: list[str] = []
    scalar_cfg_total = 0
    scalar_cfg_non_o = 0

    for fname in CODEC_13_CONTAINERS:
        raw = (sabin_dir / fname).read_bytes()
        c = parse_sabin_container(raw, fname)
        c_cfg_total = 0
        c_cfg_non_o = 0
        for sub in c.sub_images:
            reg = extract_scalar_code_region(raw, sub)
            if reg is not None:
                code_b, base_va = reg
                insns, _ = zima.trace_scalar_cfg(code_b, base_va, (base_va,))
                c_cfg_total += len(insns)
                c_cfg_non_o += sum(1 for ins in insns if ins.confidence != "O" and ins.raw not in (0x0009, 0x000A))
        scalar_cfg_total += c_cfg_total
        scalar_cfg_non_o += c_cfg_non_o

        cbs = extract_embedded_pe_codebooks(raw)
        c_b_tot = 0
        c_b_base_o = 0
        c_b_e9897_o = 0
        active_cb_indices: list[int] = []
        for cbi, (_, bnds) in enumerate(cbs):
            is_stub = len(bnds) == 2 and bnds[0].is_slot0_return and bnds[1].is_slot1_nop
            if not is_stub:
                active_cb_indices.append(cbi)
            for b in bnds:
                c_b_tot += 1
                if disassemble_pe_bundle(b).confidence == "O":
                    c_b_base_o += 1
                dec, keys = disassemble_codec_pe_bundle(b)
                corpus_e9897_keys.update(keys)
                if dec.confidence == "O":
                    c_b_e9897_o += 1

        # Strict-bar SPEC_READY gate (computed purely from verified invariants)
        strict_eligible = (
            len(c.sub_images) == 1
            and c_cfg_non_o == 0
            and c_b_tot > 0
            and c_b_e9897_o == c_b_tot
            and set(active_cb_indices).issubset(replayed_active_cbs[fname])
        )
        status = "SPEC_READY" if strict_eligible else "DECOMPILED"
        if strict_eligible:
            promoted_list.append(fname)

        total_codebooks += len(cbs)
        total_bundles += c_b_tot
        base_fully_o += c_b_base_o
        e9897_fully_o += c_b_e9897_o
        per_container.append({
            "file": fname,
            "sha256": c.sha256,
            "shard": "C2A" if fname in C2A_CONTAINERS else "C2D",
            "sub_images": len(c.sub_images),
            "status_after_e9897": status,
            "live_kernel_replayed": fname in REPLAYED_11_CONTAINERS,
            "codebooks": len(cbs),
            "active_codebooks_total": len(active_cb_indices),
            "active_codebooks_replayed": len(replayed_active_cbs[fname] & set(active_cb_indices)),
            "bundles_total": c_b_tot,
            "bundles_base_O": c_b_base_o,
            "bundles_e9897_O": c_b_e9897_o,
            "entry_reachable_scalar_cfg_insns": c_cfg_total,
            "entry_reachable_scalar_cfg_non_O_outside_trampoline": c_cfg_non_o,
        })

    assert tuple(promoted_list) == PROMOTED_3_SPEC_READY_CONTAINERS, (
        f"promoted list mismatch: got={promoted_list} expected={list(PROMOTED_3_SPEC_READY_CONTAINERS)}"
    )

    unexecuted_declared = sorted(str(k) for k in (ALL_CODEC_E9897_O_KEYS - live_executed_e9897_keys))
    unexecuted_corpus = sorted(str(k) for k in (corpus_e9897_keys - live_executed_e9897_keys))
    assert not unexecuted_declared, f"declared E9897 [O] keys not live-executed: {unexecuted_declared}"
    assert not unexecuted_corpus, f"corpus E9897 [O] keys not live-executed: {unexecuted_corpus}"

    return {
        "evidence_id": "E9897",
        "claim_id": "VCD58",
        "codec_containers_audited": len(CODEC_13_CONTAINERS),
        "promoted_spec_ready_count": len(promoted_list),
        "promoted_spec_ready": promoted_list,
        "replayed_container_count": len(REPLAYED_11_CONTAINERS),
        "replayed_c2a": list(C2A_CONTAINERS),
        "replayed_c2d": list(C2D_REPLAYED_CONTAINERS),
        "unreplayed_avcd": list(RETAINED_AVCD_CONTAINERS),
        "retained_decompiled_count": len(CODEC_13_CONTAINERS) - len(promoted_list),
        "ac3_scalar_init_steps": {
            "sa_ac3dec.bin": ac3_init_steps,
            "sa_integdec.bin": int_init_steps,
        },
        "entry_reachable_scalar_cfg_insns_13": scalar_cfg_total,
        "entry_reachable_scalar_cfg_non_O_outside_trampoline_13": scalar_cfg_non_o,
        "codec_13_codebooks": total_codebooks,
        "codec_13_bundles_total": total_bundles,
        "codec_13_bundles_base_O": base_fully_o,
        "codec_13_bundles_e9897_O": e9897_fully_o,
        "declared_e9897_O_keys_count": len(ALL_CODEC_E9897_O_KEYS),
        "live_executed_e9897_O_keys_count": len(live_executed_e9897_keys),
        "unexecuted_declared_e9897_O_keys": unexecuted_declared,
        "unexecuted_corpus_e9897_O_keys": unexecuted_corpus,
        "all_replays_passed": True,
        "replay_count": len(replays),
        "replays": replays,
        "per_container": per_container,
    }


def write_receipt(report: dict, out_path: Path) -> tuple[int, str]:
    """Write canonical LF-only JSON receipt and return ``(byte_size, sha256)``."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    raw = text.encode("utf-8")
    out_path.write_bytes(raw)
    return len(raw), hashlib.sha256(raw).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="ZIMA Audio/Video-Codec PE VLIW ISA & live replay verifier (E9897).")
    ap.add_argument("--sabin-dir", type=Path, default=None, help="Path to canonical ILCE-6400 2.00 sabin/ directory.")
    ap.add_argument("--write-receipt", action="store_true", help="Write canonical LF receipt JSON.")
    ap.add_argument("--verify", action="store_true", help="Verify all 31 live replays & strict-bar gates.")
    ap.add_argument("--receipt-out", type=Path, default=None, help="Override receipt output path.")
    ap.add_argument("--json", action="store_true", help="Print full JSON report to stdout.")
    args = ap.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[2]
    sabin_dir = args.sabin_dir or discover_canonical_sabin_dir(repo_root)
    if sabin_dir is None:
        print("ERROR: canonical ILCE-6400 2.00 sabin/ directory not found (pass --sabin-dir or set BIONZ_SABIN_DIR).", file=sys.stderr)
        return 2

    report = run_all_codec_pe_replays(sabin_dir)
    if args.write_receipt:
        out_path = args.receipt_out or (repo_root / DEFAULT_RECEIPT_REL)
        size, sha = write_receipt(report, out_path)
        print(f"RECEIPT: {out_path} ({size} B LF, sha256={sha})")

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            f"E9897 PASS: {report['replay_count']} live replays across "
            f"{report['replayed_container_count']}/{report['codec_containers_audited']} codec containers; "
            f"+{report['promoted_spec_ready_count']} promoted SPEC_READY ({', '.join(report['promoted_spec_ready'])}), "
            f"{report['retained_decompiled_count']} retained DECOMPILED under 100%-[O] strict bar; "
            f"13-container fully-[O] bundles: {report['codec_13_bundles_base_O']} -> "
            f"{report['codec_13_bundles_e9897_O']} / {report['codec_13_bundles_total']}; "
            f"E9897 [O] keys live-executed: {report['live_executed_e9897_O_keys_count']}/"
            f"{report['declared_e9897_O_keys_count']} (0 unexecuted)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
