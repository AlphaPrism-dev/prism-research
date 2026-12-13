#!/usr/bin/env python3
"""Fail-closed ZIMA Audio/Video-Codec PE VLIW ISA extension, cycle-accurate simulator,
and unmodified binary replay suite (E9893 / VCD55).

Scope and evidence discipline:
- Strictly imports from ``tools.research.zima_dsp_isa`` without modifying it.
- Covers the 13 Audio/Video-Codec canonical Sony CXD90045 (ILCE-6400 2.00) SABIN
  containers owned by E9893 (disjoint from E9890's 34 Image/Transform/JPEG/DCV/AF/Utility
  containers):
    * C2A (3): ``sa_avce_performance_zma.bin``, ``sa_avce_performance_plus_zma.bin``,
      ``sa_avce_quality_zma.bin``
    * C2D (10): ``sa_aaclcdec.bin``, ``sa_aaclcenc.bin``, ``sa_aaclcenc_aaclcdec.bin``,
      ``sa_ac3dec.bin``, ``sa_ac3enc_ac3dec.bin``, ``sa_dd51enc.bin``, ``sa_integdec.bin``,
      ``sa_integenc.bin``, ``sa_avcd_compatible_zma.bin``, ``sa_avcd_performance_zma.bin``
- Verifies 5 distinct ZIMA PE VLIW kernels bit-exact across 11/13 unmodified containers
  (including scalar+PE trampoline co-simulation for all 4 codec families), while honestly
  retaining all 13 partial-coverage containers at ``DECOMPILED`` under the E0886/E9664/E9667
  100%-[O]-codebook strict bar.
- Every ``[O]`` opcode key introduced by E9893 is live-executed by the replay suite
  (0 unexecuted ``[O]`` keys across the 13-container codec corpus). Any unproven opcode,
  OOB index, unmapped memory access, read-only write, or cycle-budget overrun raises
  ``ZimaFault`` fail-closed.
"""
from __future__ import annotations

import argparse
from collections import Counter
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
    PE_CTRL_RETURN,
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
# Disjoint 13-container Audio/Video-Codec partition (E9893)
# --------------------------------------------------------------------------- #

C2A_CONTAINERS: tuple[str, ...] = (
    "sa_avce_performance_zma.bin",
    "sa_avce_performance_plus_zma.bin",
    "sa_avce_quality_zma.bin",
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
DEFAULT_RECEIPT_REL = Path("artifacts/tests/tier1-vcdcodec-e9893/codec_pe_replay_receipt.json")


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
# E9893 Codec PE VLIW [O] opcode tables (every entry live-executed!)
# --------------------------------------------------------------------------- #

CODEC_SRCB_NAMES: dict[int, str] = {
    **zima.PE_SRCB_NAMES,
    0x16: "imm_bc16s",  # signed 16-bit ((imm_b << 8) | imm_c)
}


def _sb_kind(sb: int) -> str:
    if sb < 16:
        return "reg"
    return f"sb{sb:02x}"


# Exact raw keys for every [O] opcode added or promoted from [I]/[U] by E9893.
# Key formats:
#   ("ALU", lane, op4, variant)
#   ("M0", m0, m0_mode)
#   ("M1", m1, m1_mode)
#   ("LMEM", lm_op, lmem_rd)
#   ("CTRL", ctrl)
#   ("XBAR", src)
CODEC_ALU_O_KEYS: frozenset[tuple[str, int, int, str]] = frozenset({
    # 2-cycle IEEE-754 float32 pipelines on L2..L5
    ("ALU", 2, 0x2, "fadd"),
    ("ALU", 3, 0x2, "fadd"),
    ("ALU", 2, 0x4, "fsub"),
    ("ALU", 3, 0x4, "fsub"),
    ("ALU", 4, 0x2, "fmul"),
    ("ALU", 5, 0x2, "fmul"),
    # 0-cycle float-to-int32 truncation (ra=15)
    ("ALU", 0, 0x2, "ftoi"),
    ("ALU", 1, 0x2, "ftoi"),
    # 0-cycle integer negate on L2 (ra=15)
    ("ALU", 2, 0x3, "neg"),
    # 0-cycle compares on L0 (writes T0 & pred) and L1 (writes pred)
    ("ALU", 0, 0x1, "cmp_eq"),
    ("ALU", 0, 0x3, "cmp_ge"),
    ("ALU", 0, 0x5, "cmp_gt"),
    ("ALU", 1, 0x5, "fcmp_ge0"),
    ("ALU", 1, 0x5, "cmp_lt_u"),
    # 0-cycle integer clamp / conditional select / multiply / sub
    ("ALU", 4, 0x8, "min_s32"),
    ("ALU", 5, 0x7, "max_s32"),
    ("ALU", 5, 0xA, "sel_t0"),
    ("ALU", 4, 0xD, "mul"),
    ("ALU", 5, 0xD, "mul"),
    ("ALU", 0, 0xE, "sub"),
    ("ALU", 2, 0xE, "sub"),
    # Signed 16-bit immediate sb=0x16 on L1 mov (AAC enc sf_diff -4)
    ("ALU", 4, 0x0, "mov_sb16"),
})

CODEC_M0_O_KEYS: frozenset[tuple[str, int, int]] = frozenset({
    # Register-direct u32 loads (bit9=0)
    ("M0", 0x037, 0x0),  # ld.w [R6]
    ("M0", 0x03F, 0x0),  # ld.w [R7]
    # Dual-pointer AGU u32 loads (ptr0/ptr1)
    ("M0", 0x2B7, 0x0),  # ld.w_init ptr0=[R6]
    ("M0", 0x2BE, 0x0),  # ld.w_init ptr1=[R7]
    ("M0", 0x387, 0x0),  # ld.w [ptr0+=4]
    ("M0", 0x38F, 0x0),  # ld.w [ptr1+=4]
    # Halfword AGU loads & pointer steps (H.264 2D SAD argmin)
    ("M0", 0x2EF, 0xF),  # set_ptr0 R13
    ("M0", 0x186, 0xF),  # sub_ptr0 #2
    ("M0", 0x386, 0x4),  # ld.uh [ptr0+=2]
    ("M0", 0x183, 0xF),  # sub_ptr0 imm_b*2
})

CODEC_M1_O_KEYS: frozenset[tuple[str, int, int]] = frozenset({
    # Register-direct loads & halfword store (bit9=0)
    ("M1", 0x017, 0x0),  # ld.w [R2]
    ("M1", 0x027, 0x0),  # ld.w [R4]
    ("M1", 0x037, 0x0),  # ld.w [R6]
    ("M1", 0x067, 0x2),  # ld.sh [R12]
    ("M1", 0x007, 0x9),  # st.h [R0], L(m1_wsrc)
    # Dual-pointer AGU pointer/base init & u32 loads/stores
    ("M1", 0x2B7, 0xF),  # set_ptr0 R6
    ("M1", 0x2BE, 0xF),  # set_base1 R7
    ("M1", 0x2C7, 0x0),  # ld.w_init ptr0=[R8]
    ("M1", 0x2AE, 0x0),  # ld.w_init ptr1=[R5]
    ("M1", 0x180, 0x0),  # ld.w [ptr0-=R0]
    ("M1", 0x388, 0x0),  # ld.w [ptr1+=R0]
    ("M1", 0x387, 0x0),  # ld.w [ptr0+=4]
    ("M1", 0x38F, 0x0),  # ld.w [ptr1+=4]
    ("M1", 0x287, 0xA),  # st.w_init ptr0=[R0], L(m1_wsrc)
    ("M1", 0x28F, 0xA),  # st.w_init ptr0=[R1], L(m1_wsrc)
    ("M1", 0x387, 0xA),  # st.w [ptr0+=4], L(m1_wsrc)
    # Halfword AGU loads & pointer steps (H.264 2D SAD argmin)
    ("M1", 0x2FF, 0xF),  # set_ptr0 R15
    ("M1", 0x186, 0xF),  # sub_ptr0 #2
    ("M1", 0x386, 0x4),  # ld.uh [ptr0+=2]
    ("M1", 0x183, 0xF),  # sub_ptr0 imm_a*2
})

CODEC_LMEM_O_KEYS: frozenset[tuple[str, int, int]] = frozenset({
    ("LMEM", 0x00, 0x00),  # direct 1-cycle LMEM read latch
    ("LMEM", 0x18, 0x00),  # LMEM pointer NOP
})

CODEC_CTRL_O_KEYS: frozenset[tuple[str, int]] = frozenset({
    ("CTRL", 0x8),  # jmp_rel (0 delay slots, non-slot0)
    ("CTRL", 0xA),  # br_if_t0 (4 delay slots)
    ("CTRL", 0xC),  # br_if_nt0_imm0 (0 delay slots, 0x3442)
})

CODEC_XBAR_O_KEYS: frozenset[tuple[str, int]] = frozenset({
    ("XBAR", 0x9),  # wb_pred L1
    ("XBAR", 0xA),  # wb_pred L2
    ("XBAR", 0xD),  # wb_pred L5
})

ALL_CODEC_E9893_O_KEYS: frozenset[tuple] = (
    CODEC_ALU_O_KEYS
    | CODEC_M0_O_KEYS
    | CODEC_M1_O_KEYS
    | CODEC_LMEM_O_KEYS
    | CODEC_CTRL_O_KEYS
    | CODEC_XBAR_O_KEYS
)


# --------------------------------------------------------------------------- #
# Strict Codec PE VLIW Disassembler (extends E9667 without mutating it)
# --------------------------------------------------------------------------- #

def classify_codec_alu_lane(lane: int, word13: int) -> tuple[PeDecodedOp | None, tuple | None]:
    """Decode one 13-bit PE ALU lane with E9893 codec extensions; return ``(op, e9893_key)``."""
    if word13 == PE_LANE_NOP:
        return None, None
    op4 = (word13 >> 9) & 0xF
    ra = (word13 >> 5) & 0xF
    sb = word13 & 0x1F
    unit = f"L{lane}"
    sb_name = CODEC_SRCB_NAMES.get(sb)

    # Check E9893-specific [O] encodings first (including corrections to E9667 [I] stubs)
    if sb == 0x16:
        if lane == 4 and op4 == 0x0 and ra == 0xF:
            return PeDecodedOp(unit, "mov", "imm_bc16s", "O"), ("ALU", 4, 0x0, "mov_sb16")
        return PeDecodedOp(unit, f"unk_sb16_{op4:x}", f"R{ra}, imm_bc16s", "U"), None

    if sb_name is not None:
        if op4 == 0x1 and lane == 0 and sb == 0x18:
            return PeDecodedOp(unit, "cmp_eq", f"R{ra}, #1", "O"), ("ALU", 0, 0x1, "cmp_eq")
        if op4 == 0x2:
            if lane in (0, 1) and ra == 0xF:
                return PeDecodedOp(unit, "ftoi", sb_name, "O"), ("ALU", lane, 0x2, "ftoi")
            if lane in (2, 3):
                ops = "drain" if (ra == 0xF and sb == 0x17) else f"R{ra}, {sb_name}"
                return PeDecodedOp(unit, "fadd", ops, "O"), ("ALU", lane, 0x2, "fadd")
            if lane in (4, 5):
                ops = "drain" if (ra == 0xF and sb == 0x17) else f"R{ra}, {sb_name}"
                return PeDecodedOp(unit, "fmul", ops, "O"), ("ALU", lane, 0x2, "fmul")
        if op4 == 0x3:
            if lane == 0:
                return PeDecodedOp(unit, "cmp_ge", f"R{ra}, {sb_name}", "O"), ("ALU", 0, 0x3, "cmp_ge")
            if lane == 2 and ra == 0xF:
                return PeDecodedOp(unit, "neg", sb_name, "O"), ("ALU", 2, 0x3, "neg")
        if op4 == 0x4 and lane in (2, 3):
            ops = "drain" if (ra == 0xF and sb == 0x17) else f"R{ra}, {sb_name}"
            return PeDecodedOp(unit, "fsub", ops, "O"), ("ALU", lane, 0x4, "fsub")
        if op4 == 0x5:
            if lane == 0:
                return PeDecodedOp(unit, "cmp_gt", f"R{ra}, {sb_name}", "O"), ("ALU", 0, 0x5, "cmp_gt")
            if lane == 1 and sb == 0x17:
                return PeDecodedOp(unit, "fcmp_ge0", f"R{ra}", "O"), ("ALU", 1, 0x5, "fcmp_ge0")
            if lane == 1 and sb < 16:
                return PeDecodedOp(unit, "cmp_lt_u", f"R{ra}, {sb_name}", "O"), ("ALU", 1, 0x5, "cmp_lt_u")
        if op4 == 0x7 and lane == 5:
            return PeDecodedOp(unit, "max_s32", f"R{ra}, {sb_name}", "O"), ("ALU", 5, 0x7, "max_s32")
        if op4 == 0x8 and lane == 4:
            return PeDecodedOp(unit, "min_s32", f"R{ra}, {sb_name}", "O"), ("ALU", 4, 0x8, "min_s32")
        if op4 == 0xA and lane == 5:
            return PeDecodedOp(unit, "sel_t0", f"R{ra}, {sb_name}", "O"), ("ALU", 5, 0xA, "sel_t0")
        if op4 == 0xD and lane in (4, 5):
            return PeDecodedOp(unit, "mul", f"R{ra}, {sb_name}", "O"), ("ALU", lane, 0xD, "mul")
        if op4 == 0xE and lane in (0, 2):
            return PeDecodedOp(unit, "sub", f"R{ra}, {sb_name}", "O"), ("ALU", lane, 0xE, "sub")

    return decode_pe_alu_lane(lane, word13), None


def decode_codec_pe_alu_lane(lane: int, word13: int) -> PeDecodedOp | None:
    return classify_codec_alu_lane(lane, word13)[0]


def classify_codec_m0(m0: int, m0_mode: int, m0_wsrc: int) -> tuple[PeDecodedOp | None, tuple | None]:
    if m0 == PE_M_NOP:
        return None, None
    key = ("M0", m0, m0_mode)
    codec_table: dict[tuple[int, int], tuple[str, str]] = {
        (0x037, 0x0): ("ld.w", "[R6]"),
        (0x03F, 0x0): ("ld.w", "[R7]"),
        (0x2B7, 0x0): ("ld.w_init", "ptr0=[R6]"),
        (0x2BE, 0x0): ("ld.w_init", "ptr1=[R7]"),
        (0x387, 0x0): ("ld.w", "[ptr0+=4]"),
        (0x38F, 0x0): ("ld.w", "[ptr1+=4]"),
        (0x2EF, 0xF): ("set_ptr0", "R13"),
        (0x186, 0xF): ("sub_ptr0", "#2"),
        (0x386, 0x4): ("ld.uh", "[ptr0+=2]"),
        (0x183, 0xF): ("sub_ptr0", "imm_b*2"),
    }
    hit = codec_table.get((m0, m0_mode))
    if hit is not None:
        return PeDecodedOp("M0", hit[0], hit[1], "O"), key
    return decode_pe_m0(m0, m0_mode, m0_wsrc), None


def classify_codec_m1(m1: int, m1_mode: int, lmem_wr: int = PE_LMEM_WR_NOP) -> tuple[PeDecodedOp | None, tuple | None]:
    # Register-direct M1 stores can have m1==0x007 (which equals PE_M_NOP when m1_mode==0xF!)
    if m1 == PE_M_NOP and m1_mode == 0xF:
        return None, None
    wsrc = lmem_wr & 0x7
    key = ("M1", m1, m1_mode)
    codec_table: dict[tuple[int, int], tuple[str, str]] = {
        (0x017, 0x0): ("ld.w", "[R2]"),
        (0x027, 0x0): ("ld.w", "[R4]"),
        (0x037, 0x0): ("ld.w", "[R6]"),
        (0x067, 0x2): ("ld.sh", "[R12]"),
        (0x007, 0x9): ("st.h", f"[R0], L{wsrc}"),
        (0x2B7, 0xF): ("set_ptr0", "R6"),
        (0x2BE, 0xF): ("set_base1", "R7"),
        (0x2C7, 0x0): ("ld.w_init", "ptr0=[R8]"),
        (0x2AE, 0x0): ("ld.w_init", "ptr1=[R5]"),
        (0x180, 0x0): ("ld.w", "[ptr0-=R0]"),
        (0x388, 0x0): ("ld.w", "[ptr1+=R0]"),
        (0x387, 0x0): ("ld.w", "[ptr0+=4]"),
        (0x38F, 0x0): ("ld.w", "[ptr1+=4]"),
        (0x287, 0xA): ("st.w_init", f"ptr0=[R0], L{wsrc}"),
        (0x28F, 0xA): ("st.w_init", f"ptr0=[R1], L{wsrc}"),
        (0x387, 0xA): ("st.w", f"[ptr0+=4], L{wsrc}"),
        (0x2FF, 0xF): ("set_ptr0", "R15"),
        (0x186, 0xF): ("sub_ptr0", "#2"),
        (0x386, 0x4): ("ld.uh", "[ptr0+=2]"),
        (0x183, 0xF): ("sub_ptr0", "imm_a*2"),
    }
    hit = codec_table.get((m1, m1_mode))
    if hit is not None:
        return PeDecodedOp("M1", hit[0], hit[1], "O"), key
    if m1 == PE_M_NOP:
        return PeDecodedOp("M1", f"unk_0x{m1:03x}", f"h1=0x{m1_mode:x}, lwr=0x{lmem_wr:02x}", "U"), None
    return decode_pe_m1(m1, m1_mode, lmem_wr), None


def classify_codec_lmem(
    lmem_wr: int, lmem_rd: int, lmem_wsrc: int, m1_mode: int = 0xF
) -> tuple[PeDecodedOp | None, tuple | None]:
    # When M1 issues a store (m1_mode in (0x9, 0xA)), lmem_wr[2:0] encodes m1_wsrc
    # while lmem_wr[5:3] remains the LMEM operation nibble (0x00=RD, 0x08=WR, 0x18=PTR, 0x38=NOP).
    lm_op = (lmem_wr & 0x38) if m1_mode in (0x9, 0xA) else lmem_wr
    if lm_op == PE_LMEM_WR_NOP and lmem_rd == PE_LMEM_RD_NOP:
        return None, None
    if lm_op == 0x00 and lmem_rd == 0x00:
        return PeDecodedOp("LMEM", "ld.w_dir", "[imm_c]", "O"), ("LMEM", 0x00, 0x00)
    if lm_op == 0x18 and lmem_rd == 0x00:
        return PeDecodedOp("LMEM", "ptr_nop", "", "O"), ("LMEM", 0x18, 0x00)
    return decode_pe_lmem(lm_op, lmem_rd, lmem_wsrc), None


def disassemble_codec_pe_bundle(bundle: PeVliwBundle) -> tuple[DecodedPeBundle, set[tuple]]:
    """Disassemble one 192-bit PE VLIW bundle using E9667 + E9893 ``[O]`` definitions.

    Returns ``(decoded_bundle, e9893_o_keys_used)``.
    """
    if bundle.is_slot0_return or bundle.is_slot1_nop:
        return disassemble_pe_bundle(bundle), set()

    e9893_keys: set[tuple] = set()
    if bundle.ctrl == 0x8:
        ctrl_op = PeDecodedOp("CTRL", "jmp_rel", "", "O")
        e9893_keys.add(("CTRL", 0x8))
    elif bundle.ctrl == 0xA:
        ctrl_op = PeDecodedOp("CTRL", "br_if_t0", "", "O")
        e9893_keys.add(("CTRL", 0xA))
    elif bundle.ctrl == 0xC:
        ctrl_op = PeDecodedOp("CTRL", "br_if_nt0_imm0", "", "O")
        e9893_keys.add(("CTRL", 0xC))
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
            e9893_keys.add(key)

    m0_op, m0_key = classify_codec_m0(bundle.m0, bundle.m0_mode, bundle.m0_wsrc)
    if m0_key is not None:
        e9893_keys.add(m0_key)
    m1_op, m1_key = classify_codec_m1(bundle.m1, bundle.m1_mode, bundle.lmem_wr)
    if m1_key is not None:
        e9893_keys.add(m1_key)
    lmem_op, lm_key = classify_codec_lmem(bundle.lmem_wr, bundle.lmem_rd, bundle.lmem_wsrc, bundle.m1_mode)
    if lm_key is not None:
        e9893_keys.add(lm_key)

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
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb_t0", "L0", "O"))
        elif src == 0xC:
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb_t1", "L4", "O"))
        elif src in (0x9, 0xA, 0xD):
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb_pred", f"L{src - 8}", "O"))
            e9893_keys.add(("XBAR", src))
        elif src == 0xB:
            xbar_ops.append(PeDecodedOp(f"R{r}", "wb_pred", "L3", "I"))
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
    return decoded, e9893_keys


# --------------------------------------------------------------------------- #
# Unified Fail-Closed Cycle-Accurate ZIMA Codec PE VLIW Simulator
# --------------------------------------------------------------------------- #

@dataclass
class ZimaCodecPeSimulator:
    """Bounded, fail-closed cycle-accurate simulator for proven ``[O]`` ZIMA Codec PE kernels.

    Executes unmodified 32-bit PE streams + 192-bit 3-plane VLIW dictionaries across all
    5 Audio/Video-Codec kernel families (IEEE-754 sqrtf, AAC-LC float32->i16 PCM,
    AAC-LC scalefactor-band pow(4/3) MSE, AC-3 512/256-pt IMDCT pre-twiddle, and
    H.264/AVC 2D 17x65 2x2 SAD argmin).

    Raises ``ZimaFault`` on any unproven opcode, non-``[O]`` bundle, OOB template index,
    unmapped/read-only memory access, or cycle-budget exhaustion.
    """

    regs: list[int] = field(default_factory=lambda: [0] * 16)
    lmem: list[int] = field(default_factory=lambda: [0] * PE_LMEM_WORDS)
    cycles: int = 0
    executed_bundle_indices: set[int] = field(default_factory=set)
    executed_e9893_keys: set[tuple] = field(default_factory=set)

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

        def rd_u32(addr: int) -> int:
            return struct.unpack("<I", mem_read(addr & 0xFFFFFFFF, 4))[0]

        def rd_u16(addr: int) -> int:
            return struct.unpack("<H", mem_read(addr & 0xFFFFFFFF, 2))[0]

        def rd_s16(addr: int) -> int:
            return struct.unpack("<h", mem_read(addr & 0xFFFFFFFF, 2))[0]

        def wr_u32(addr: int, val: int) -> None:
            mem_write(addr & 0xFFFFFFFF, struct.pack("<I", val & 0xFFFFFFFF))

        def wr_u16(addr: int, val: int) -> None:
            mem_write(addr & 0xFFFFFFFF, struct.pack("<H", val & 0xFFFF))

        regs = self.regs
        lmem = self.lmem
        m0_pipe = [0, 0, 0]
        m1_pipe = [0, 0, 0]
        lmem_pipe = [0, 0, 0]
        lmem_pipe_valid = [False, False, False]
        lmem_dir = 0
        # 2-cycle IEEE-754 float32 ALU pipelines on lanes L2..L5
        fp_pipe = {2: [0, 0], 3: [0, 0], 4: [0, 0], 5: [0, 0]}

        m0_ptr0 = 0
        m0_ptr1 = 0
        m1_ptr0 = 0
        m1_ptr1 = 0
        m1_base1 = 0
        t0 = 0
        pred = 0

        pc = entry_va & 0xFFFFFFFF
        pending_branches: list[tuple[int, int]] = []
        ret_cd = -1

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
            # Fail closed on any non-[O] bundle before executing
            decoded, b_keys = disassemble_codec_pe_bundle(b)
            if decoded.confidence != "O":
                raise ZimaFault(
                    "unproven_pe_bundle",
                    pc,
                    detail=f"idx={idx} conf={decoded.confidence} {decoded.format()}",
                )

            self.executed_bundle_indices.add(idx)
            self.executed_e9893_keys.update(b_keys)
            self.cycles += 1

            m0_v = m0_pipe[0]
            m1_v = m1_pipe[0]
            lm_v = lmem_pipe[0]
            lm_v_valid = lmem_pipe_valid[0]

            lane_out = [0] * 6
            next_fp = {2: 0, 3: 0, 4: 0, 5: 0}
            new_t0 = t0
            l0_cmp: int | None = None
            l1_cmp: int | None = None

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
                    else:
                        raise ZimaFault("unsupported_pe_srcb", pc, detail=f"L{li} sb=0x{sb:02x}")

                    if op4 == 0x0 and ra == 0xF:
                        lane_out[li] = vb
                    elif op4 == 0x1 and li == 0 and sb in (0x17, 0x18):
                        l0_cmp = 1 if va == vb else 0
                        new_t0 = l0_cmp
                    elif op4 == 0x1 and li == 3 and ra == 0xF:
                        disp = (vb - 256) if (sf and vb >= 0x80) else vb
                        lane_out[li] = (pc + disp) & 0xFFFFFFFF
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
                    elif op4 == 0x3 and li == 0:
                        res = 1 if s32(va) >= s32(vb) else 0
                        lane_out[li] = res
                        l0_cmp = res
                        new_t0 = res
                    elif op4 == 0x3 and li == 2 and ra == 0xF:
                        lane_out[li] = (-s32(vb)) & 0xFFFFFFFF
                    elif op4 == 0x4 and li in (2, 3):
                        lane_out[li] = fp_pipe[li][0]
                        if not (ra == 0xF and sb == 0x17):
                            next_fp[li] = f2u(u2f(va) - u2f(vb))
                    elif op4 == 0x5 and li == 0:
                        res = 1 if s32(va) > s32(vb) else 0
                        lane_out[li] = res
                        l0_cmp = res
                        new_t0 = res
                    elif op4 == 0x5 and li == 1 and sb == 0x17:
                        l1_cmp = 1 if u2f(va) >= 0.0 else 0
                    elif op4 == 0x5 and li == 1 and sb < 16:
                        l1_cmp = 1 if va < vb else 0
                    elif op4 == 0x7 and li == 5:
                        lane_out[li] = max(s32(va), s32(vb)) & 0xFFFFFFFF
                    elif op4 == 0x8 and li == 4:
                        lane_out[li] = min(s32(va), s32(vb)) & 0xFFFFFFFF
                    elif op4 == 0x9 and li == 5:
                        pass  # agu_cfg (hardware stride hint, no GPR side effect)
                    elif op4 == 0xA and li == 5:
                        lane_out[li] = vb if t0 else va
                    elif op4 == 0xD:
                        if li in (4, 5):
                            lane_out[li] = (va * vb) & 0xFFFFFFFF
                        else:
                            lane_out[li] = va & vb
                    elif op4 == 0xE:
                        lane_out[li] = (va - vb) & 0xFFFFFFFF
                    elif op4 == 0xF:
                        lane_out[li] = (va + vb) & 0xFFFFFFFF
                    else:
                        raise ZimaFault("unsupported_pe_alu", pc, detail=f"L{li} op4=0x{op4:x} ra={ra} sb=0x{sb:02x}")

            # M0 load/AGU unit
            next_m0 = 0
            if not b.is_slot0_return and not b.is_slot1_nop and b.m0 != PE_M_NOP:
                m0, h0 = b.m0, b.m0_mode
                if m0 == 0x037 and h0 == 0x0:
                    next_m0 = rd_u32(regs[6])
                elif m0 == 0x03F and h0 == 0x0:
                    next_m0 = rd_u32(regs[7])
                elif m0 == 0x2B7 and h0 == 0x0:
                    m0_ptr0 = regs[6]
                    next_m0 = rd_u32(m0_ptr0)
                elif m0 == 0x2BE and h0 == 0x0:
                    m0_ptr1 = regs[7]
                    next_m0 = rd_u32(m0_ptr1)
                elif m0 == 0x387 and h0 == 0x0:
                    m0_ptr0 = (m0_ptr0 + 4) & 0xFFFFFFFF
                    next_m0 = rd_u32(m0_ptr0)
                elif m0 == 0x38F and h0 == 0x0:
                    m0_ptr1 = (m0_ptr1 + 4) & 0xFFFFFFFF
                    next_m0 = rd_u32(m0_ptr1)
                elif m0 == 0x2EF and h0 == 0xF:
                    m0_ptr0 = regs[13]
                elif m0 == 0x186 and h0 == 0xF:
                    m0_ptr0 = (m0_ptr0 - 2) & 0xFFFFFFFF
                elif m0 == 0x386 and h0 == 0x4:
                    m0_ptr0 = (m0_ptr0 + 2) & 0xFFFFFFFF
                    next_m0 = rd_u16(m0_ptr0)
                elif m0 == 0x183 and h0 == 0xF:
                    m0_ptr0 = (m0_ptr0 - (ib << 1)) & 0xFFFFFFFF
                else:
                    raise ZimaFault("unsupported_pe_m0", pc, detail=f"m0=0x{m0:03x} h0=0x{h0:x}")

            # M1 load/store/AGU unit
            next_m1 = 0
            if not b.is_slot0_return and not b.is_slot1_nop and not (b.m1 == PE_M_NOP and b.m1_mode == 0xF):
                m1, h1 = b.m1, b.m1_mode
                m1_wsrc = b.lmem_wr & 0x7
                if m1 == 0x017 and h1 == 0x0:
                    next_m1 = rd_u32(regs[2])
                elif m1 == 0x027 and h1 == 0x0:
                    next_m1 = rd_u32(regs[4])
                elif m1 == 0x037 and h1 == 0x0:
                    next_m1 = rd_u32(regs[6])
                elif m1 == 0x067 and h1 == 0x2:
                    next_m1 = rd_s16(regs[12]) & 0xFFFFFFFF
                elif m1 == 0x007 and h1 == 0x9:
                    wr_u16(regs[0], lane_out[m1_wsrc])
                elif m1 == 0x2B7 and h1 == 0xF:
                    m1_ptr0 = regs[6]
                elif m1 == 0x2BE and h1 == 0xF:
                    m1_base1 = regs[7]
                elif m1 == 0x308 and h1 == 0x0:
                    next_m1 = rd_u32((m1_base1 + regs[0]) & 0xFFFFFFFF)
                elif m1 == 0x2C7 and h1 == 0x0:
                    m1_ptr0 = regs[8]
                    next_m1 = rd_u32(m1_ptr0)
                elif m1 == 0x2AE and h1 == 0x0:
                    m1_ptr1 = regs[5]
                    next_m1 = rd_u32(m1_ptr1)
                elif m1 == 0x180 and h1 == 0x0:
                    m1_ptr0 = (m1_ptr0 - regs[0]) & 0xFFFFFFFF
                    next_m1 = rd_u32(m1_ptr0)
                elif m1 == 0x388 and h1 == 0x0:
                    m1_ptr1 = (m1_ptr1 + regs[0]) & 0xFFFFFFFF
                    next_m1 = rd_u32(m1_ptr1)
                elif m1 == 0x387 and h1 == 0x0:
                    m1_ptr0 = (m1_ptr0 + 4) & 0xFFFFFFFF
                    next_m1 = rd_u32(m1_ptr0)
                elif m1 == 0x38F and h1 == 0x0:
                    m1_ptr1 = (m1_ptr1 + 4) & 0xFFFFFFFF
                    next_m1 = rd_u32(m1_ptr1)
                elif m1 == 0x287 and h1 == 0xA:
                    m1_ptr0 = regs[0]
                    wr_u32(m1_ptr0, lane_out[m1_wsrc])
                elif m1 == 0x28F and h1 == 0xA:
                    m1_ptr0 = regs[1]
                    wr_u32(m1_ptr0, lane_out[m1_wsrc])
                elif m1 == 0x387 and h1 == 0xA:
                    m1_ptr0 = (m1_ptr0 + 4) & 0xFFFFFFFF
                    wr_u32(m1_ptr0, lane_out[m1_wsrc])
                elif m1 == 0x2FF and h1 == 0xF:
                    m1_ptr0 = regs[15]
                elif m1 == 0x186 and h1 == 0xF:
                    m1_ptr0 = (m1_ptr0 - 2) & 0xFFFFFFFF
                elif m1 == 0x386 and h1 == 0x4:
                    m1_ptr0 = (m1_ptr0 + 2) & 0xFFFFFFFF
                    next_m1 = rd_u16(m1_ptr0)
                elif m1 == 0x183 and h1 == 0xF:
                    m1_ptr0 = (m1_ptr0 - (ia << 1)) & 0xFFFFFFFF
                else:
                    raise ZimaFault("unsupported_pe_m1", pc, detail=f"m1=0x{m1:03x} h1=0x{h1:x}")

            # LMEM unit (256-word scratchpad): 3-cycle pipeline (lmem_rd=0x01) + 1-cycle direct L3 latch (lmem_rd=0x00)
            next_lm = 0
            next_lm_valid = False
            next_lm_dir = lmem[ic] if b.lmem_rd == 0x00 else 0
            if not b.is_slot0_return and not b.is_slot1_nop:
                lm_op = (b.lmem_wr & 0x38) if b.m1_mode in (0x9, 0xA) else b.lmem_wr
                if lm_op == 0x00 and b.lmem_rd == 0x01:
                    next_lm = lmem[ic]
                    next_lm_valid = True
                elif lm_op == 0x08 and b.lmem_rd == 0x01:
                    lmem[ic] = lane_out[b.lmem_wsrc]
                elif (lm_op, b.lmem_rd) in ((0x38, 0x00), (0x00, 0x00), (0x18, 0x00)):
                    pass
                else:
                    raise ZimaFault("unsupported_pe_lmem", pc, detail=f"lwr=0x{b.lmem_wr:02x} lrd=0x{b.lmem_rd:02x}")

            # XBAR16 GPR writeback (simultaneous latch semantics)
            if not b.is_slot0_return and not b.is_slot1_nop:
                new_regs = list(regs)
                for r, src in enumerate(b.xbar16):
                    if src == PE_XBAR_NOP:
                        continue
                    if src < 6:
                        new_regs[r] = lane_out[src]
                    elif src == 6:
                        new_regs[r] = m1_v
                    elif src == 7:
                        new_regs[r] = m0_v
                    elif src in (0x8, 0x9, 0xA, 0xC, 0xD):
                        if pred:
                            new_regs[r] = lane_out[src - 8]
                    else:
                        raise ZimaFault("unsupported_pe_xbar", pc, detail=f"R{r} src=0x{src:x}")
                regs[:] = new_regs

            # Control flow (reads T0 latched from prior cycle, before current cycle ALU updates T0)
            imm_next_pc: int | None = None
            if b.is_slot0_return:
                ret_cd = 3
            elif b.ctrl == 0x8:
                imm_next_pc = lane_out[3]
            elif b.ctrl == 0x9:
                if not t0:
                    pending_branches.append((4, lane_out[3]))
            elif b.ctrl == 0xA:
                if t0:
                    pending_branches.append((4, lane_out[3]))
            elif b.ctrl == 0xC:
                if not t0:
                    imm_next_pc = lane_out[3]
            elif b.ctrl == 0xE:
                cond = (not t0) if isa_class == 0x3442 else bool(t0)
                if cond:
                    imm_next_pc = lane_out[3]
            elif b.ctrl == 0xB:
                pass
            else:
                raise ZimaFault("unsupported_pe_ctrl", pc, detail=f"ctrl=0x{b.ctrl:x}")

            # Latch predicates & pipelines on rising clock edge
            t0 = new_t0
            if l1_cmp is not None:
                pred = l1_cmp
            elif l0_cmp is not None:
                pred = l0_cmp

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
    """Wire unmodified scalar ``0x000a`` (pe_sync) / ``0x0009`` (pe_exec) trampolines to ``ZimaCodecPeSimulator``.

    The scalar CPU maps LMEM at ``0x00040000..0x000403ff``; on ``0x0009`` (`pe_exec`),
    ``r4`` holds the PE stream entry VA, ``r0..r15`` and LMEM synchronize across the
    scalar/PE boundary, the unmodified PE kernel executes fail-closed, and ``r0`` + LMEM
    return directly to the scalar trampoline epilogue.
    """
    stats: dict = {
        "pe_sync_calls": 0,
        "pe_exec_calls": 0,
        "pe_cycles": 0,
        "executed_bundle_indices": set(),
        "executed_e9893_keys": set(),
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
            stats["executed_e9893_keys"].update(sim.executed_e9893_keys)
            return
        raise ZimaFault("unsupported_pe_trampoline_op", cpu.pc, hw)

    emu.pe_handler = _handler
    return stats


# --------------------------------------------------------------------------- #
# Independent Mathematical Reference Functions & Unmodified Binary Replays
# --------------------------------------------------------------------------- #

def _ref_bisect23_sqrtf(x: float) -> int:
    """Exact 23-iteration IEEE-754 float32 bisection sqrtf reference (matches DD5.1/AC-3 bit-exact)."""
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


def _make_memory_bus(regions: list[tuple[int, bytearray, bool]]) -> tuple[Callable[[int, int], bytes], Callable[[int, bytes], None]]:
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


def replay_sqrtf_kernel(sabin_dir: Path, filename: str, cb_index: int, stream_code_off: int) -> dict:
    """Replay Kernel 1 (IEEE-754 24-bit binary-search sqrtf, 13 bundles) on unmodified binary."""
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
        exec_keys.update(sim.executed_e9893_keys)
        total_cycles += sim.cycles

    assert len(seen_bundles) == len(bundles) == 13, f"{filename}: executed {len(seen_bundles)}/{len(bundles)}"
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
        "executed_e9893_keys": exec_keys,
        "pass": True,
    }


def replay_aac_f32_i16_kernel(
    sabin_dir: Path,
    filename: str,
    cb_index: int,
    stream_code_off: int,
    *,
    with_scalar_cosim: bool = False,
) -> dict:
    """Replay Kernel 2 (ISO/IEC 13818-7 AAC-LC float32 -> saturating i16 PCM, 19 bundles)."""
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
        exec_keys.update(sim.executed_e9893_keys)
        total_cycles += sim.cycles

    assert len(seen_bundles) == len(bundles) == 19, f"{filename}: executed {len(seen_bundles)}/{len(bundles)}"

    cosim_info: dict | None = None
    if with_scalar_cosim:
        # Execute unmodified sa_aaclcdec.bin scalar wrapper 0x5fe08982..0x5fe089d6 -> trampoline 0x5fe007a8 -> PE 0x5fe00050
        emu = ZimaScalarEmulator()
        emu.map_region(base_va, len(code), code, writable=False)
        emu.map_region(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
        emu.map_region(0x00200000, 0x10000)  # stack + buffers
        stats = attach_codec_pe_trampoline(emu, code, base_va, bundles, isa_class=0x3453)
        n_full = 1024  # hardcoded 0x0400 in sa_aaclcdec.bin 0x5fe08996!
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
        emu.regs[8] = 2  # stereo
        emu.write_u32(sp + 20, out_va)
        emu.write_u32(sp + 28, ch_ptrs_va)
        emu.write_u32(sp + 32, idx_struct_va)
        emu.write_u32(sp + 180, out_len_va)  # [sp + 124 + 56]
        sentinel = 0xDEAD0000
        emu.write_u32(sp + 148, sentinel)  # popped lr after sp += 72 + 76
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
        "executed_e9893_keys": exec_keys,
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
    """Replay Kernel 3 (ISO/IEC 13818-7 AAC-LC pow(4/3) scalefactor-band MSE, 38 bundles)."""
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
        exec_keys.update(sim.executed_e9893_keys)
        total_cycles += sim.cycles

    assert len(seen_bundles) == len(bundles) == 38, f"{filename}: executed {len(seen_bundles)}/{len(bundles)}"

    cosim_info: dict | None = None
    if with_scalar_cosim:
        # Execute unmodified sa_aaclcenc.bin scalar loop body 0x5fe07d54..0x5fe07da8 -> trampoline 0x5fe00ee4 -> PE 0x5fe00528
        emu = ZimaScalarEmulator()
        emu.map_region(base_va, len(code), code, writable=False)
        emu.map_region(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
        emu.map_region(0x00200000, 0x10000)
        stats = attach_codec_pe_trampoline(emu, code, base_va, bundles, isa_class=0x3453)
        orig_va, q_va, out_mse_va = 0x00201000, 0x00202000, 0x00203000
        sfb_struct_va, sf_arr_va = 0x00204000, 0x00205000
        emu.write_bytes(orig_va, struct.pack(f"<{len(orig)}f", *orig))
        emu.write_bytes(q_va, struct.pack(f"<{len(q_vals)}h", *q_vals))
        # Scalar loads: sfb_off = [r11+r9+0xac] = 0, sfb_len = [r11+r8+120] = 8, sf = [r13+r9] = 100, r14 = 105 -> sf_diff = +5
        emu.write_u16(sfb_struct_va + 0xAC, 0)
        emu.write_u8(sfb_struct_va + 120, len(orig))
        emu.write_u16(sf_arr_va, 100)
        sp = 0x0020F000
        emu.regs[15] = sp
        emu.regs[8] = 0       # sfb idx = 0
        emu.regs[9] = 0       # byte idx = 0
        emu.regs[10] = 1      # 1 band -> exit loop at 0x5fe07da8
        emu.regs[11] = sfb_struct_va
        emu.regs[13] = sf_arr_va
        emu.regs[14] = 105    # global_gain -> sf_diff = 105 - 100 = +5
        emu.write_u32(sp + 36, q_va)
        emu.write_u32(sp + 40, orig_va)
        emu.write_u32(sp + 44, out_mse_va)
        stop = emu.run(0x5FE07D54, stop_pc=0x5FE07DA8, max_steps=2000)
        assert stop == "stop_pc"
        got_mse = u2f(emu.read_u32(out_mse_va))
        exp_mse = sum((x - (qv ** (4.0 / 3.0)) * (2.0 ** (5 / 4.0))) ** 2 for x, qv in zip(orig, q_vals))
        cosim_rel = abs(got_mse - exp_mse) / exp_mse
        assert cosim_rel < 1e-5, f"aaclcenc cosim mismatch: got={got_mse} exp={exp_mse}"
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
        "executed_e9893_keys": exec_keys,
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
    """Replay Kernel 4 (ATSC A/52 AC-3 512/256-pt IMDCT pre-twiddle, 42 bundles) using ROM twiddles."""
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
        ram = bytearray(0x2000)
        in_va, out0_va, out1_va = 0x00100000, 0x00101000, 0x00101200
        for i, v in enumerate(x):
            struct.pack_into("<f", ram, 4 * i, v)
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
        exec_keys.update(sim.executed_e9893_keys)
        total_cycles += sim.cycles

    assert len(seen_bundles) == len(bundles) == 42, f"{filename}: executed {len(seen_bundles)}/{len(bundles)}"

    cosim_info: dict | None = None
    if with_scalar_cosim:
        # Execute unmodified sa_ac3dec.bin scalar wrapper 0x5fe0ecc6..0x5fe0ecf8 -> tail jmp trampoline 0x5fe00b08 -> PE 0x5fe0082c
        cosim_errs: dict[str, float] = {}
        cosim_steps = 0
        cosim_pe_cycles = 0
        for blksw, tag, exp_vec in ((0, "long_512", exp_long), (1, "short_256x2", exp_short)):
            emu = ZimaScalarEmulator()
            emu.map_region(base_va, len(code), code, writable=False)
            emu.map_region(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
            emu.map_region(0x00200000, 0x10000)
            stats = attach_codec_pe_trampoline(emu, code, base_va, bundles, isa_class=0x3453)
            in_va, out_va = 0x00201000, 0x00202000
            emu.write_bytes(in_va, struct.pack("<256f", *x))
            emu.write_u32(LMEM_MMIO_BASE + 0x9C * 4, cos_short_va)
            emu.write_u32(LMEM_MMIO_BASE + 0x9D * 4, sin_short_va)
            sp = 0x0020F000
            sentinel = 0xDEAD0000
            emu.regs[15] = sp
            emu.write_u32(sp + 0, sentinel)  # popped lr
            emu.regs[8] = out_va
            emu.regs[9] = in_va
            emu.regs[10] = sin_long_va
            emu.regs[11] = cos_long_va
            emu.regs[12] = blksw
            stop = emu.run(0x5FE0ECC6, stop_pc=sentinel, max_steps=2000)
            assert stop == "stop_pc"
            got = list(struct.unpack("<256f", emu.read_bytes(out_va, 256 * 4)))
            err = max(abs(a - b) for a, b in zip(got, exp_vec))
            assert err < 1e-6, f"ac3dec cosim {tag}: err={err}"
            assert stats["pe_sync_calls"] == 1 and stats["pe_exec_calls"] == 1
            cosim_errs[tag] = round(err, 10)
            cosim_steps += emu.steps
            cosim_pe_cycles += stats["pe_cycles"]
        cosim_info = {
            "scalar_entry_va": "0x5fe0ecc6",
            "trampoline_va": "0x5fe00b08",
            "scalar_steps": cosim_steps,
            "pe_cycles": cosim_pe_cycles,
            "max_abs_err": cosim_errs,
        }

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
        "scalar_pe_cosim": cosim_info,
        "executed_e9893_keys": exec_keys,
        "pass": True,
    }


def replay_avce_2d_argmin_kernel(
    sabin_dir: Path,
    filename: str,
    stream_code_off: int,
    lmem_base_idx: int,
    *,
    with_scalar_cosim: bool = False,
) -> dict:
    """Replay Kernel 5 (H.264/AVC 2D 17x65 2x2 sliding-window SAD argmin, 17 bundles)."""
    raw = (sabin_dir / filename).read_bytes()
    c = parse_sabin_container(raw, filename)
    code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
    cb_off, bundles = extract_embedded_pe_codebooks(raw)[1]

    w, h = 65, 17
    grid = [[500 + ((y * 37 + x * 19) % 200) for x in range(w)] for y in range(h)]
    grid[9][41], grid[9][42], grid[10][41], grid[10][42] = 7, 11, 13, 17
    exp_min, exp_idx = min(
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
    got_min = sim.regs[9]
    assert (got_idx, got_min) == (exp_idx, exp_min), f"{filename}: got=({got_idx},{got_min}) exp=({exp_idx},{exp_min})"
    assert len(sim.executed_bundle_indices) == len(bundles) == 17

    cosim_info: dict | None = None
    if with_scalar_cosim:
        # Execute unmodified sa_avce_performance_zma.bin scalar caller 0x5000ac60..0x5000ac7e -> trampoline 0x500005ec -> PE 0x50000484
        emu = ZimaScalarEmulator()
        emu.map_region(base_va, len(code), code, writable=False)
        emu.map_region(0x00000000, 0x8000, bytes(sram), writable=True)
        emu.map_region(LMEM_MMIO_BASE, LMEM_MMIO_SIZE)
        emu.map_region(0x00010000, 0x2000)  # stack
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
            "got_argmin_idx": emu.regs[0],
            "exp_argmin_idx": exp_idx,
            "bit_exact": True,
        }

    return {
        "file": filename,
        "sha256": c.sha256,
        "kernel": "h264_avce_2d_sad_argmin",
        "cb_index": 1,
        "cb_file_offset": f"0x{cb_off:x}",
        "stream_va": f"0x{base_va + stream_code_off:08x}",
        "lmem_base_idx": lmem_base_idx,
        "bundles_executed": len(sim.executed_bundle_indices),
        "bundles_total": len(bundles),
        "cycles": sim.cycles,
        "got_argmin_idx": got_idx,
        "got_min_sad": got_min,
        "exp_argmin_idx": exp_idx,
        "exp_min_sad": exp_min,
        "bit_exact": True,
        "scalar_pe_cosim": cosim_info,
        "executed_e9893_keys": set(sim.executed_e9893_keys),
        "pass": True,
    }


# --------------------------------------------------------------------------- #
# Full 13-Container Audit & Live Replay Suite
# --------------------------------------------------------------------------- #

def run_all_codec_pe_replays(sabin_dir: Path) -> dict:
    """Run all 15 unmodified kernel replays across 11/13 codec containers + 13-container ISA census."""
    sabin_dir = Path(sabin_dir)
    if not sabin_dir.is_dir():
        raise FileNotFoundError(f"sabin directory not found: {sabin_dir}")

    replay_specs: list[tuple[str, Callable[[], dict]]] = [
        # Kernel 1: IEEE-754 24-bit floor sqrtf (3 containers)
        ("sa_dd51enc_sqrtf", lambda: replay_sqrtf_kernel(sabin_dir, "sa_dd51enc.bin", 1, 0x0158)),
        ("sa_ac3enc_ac3dec_sqrtf", lambda: replay_sqrtf_kernel(sabin_dir, "sa_ac3enc_ac3dec.bin", 1, 0x0158)),
        ("sa_integenc_sqrtf", lambda: replay_sqrtf_kernel(sabin_dir, "sa_integenc.bin", 1, 0x0158)),
        # Kernel 2: AAC-LC float32 -> i16 PCM (3 containers, + scalar+PE co-sim on sa_aaclcdec.bin)
        ("sa_aaclcdec_f32_i16", lambda: replay_aac_f32_i16_kernel(sabin_dir, "sa_aaclcdec.bin", 0, 0x0050, with_scalar_cosim=True)),
        ("sa_aaclcenc_aaclcdec_f32_i16", lambda: replay_aac_f32_i16_kernel(sabin_dir, "sa_aaclcenc_aaclcdec.bin", 8, 0x0EE4)),
        ("sa_integdec_f32_i16", lambda: replay_aac_f32_i16_kernel(sabin_dir, "sa_integdec.bin", 7, 0x0B08)),
        # Kernel 3: AAC-LC pow(4/3) scalefactor-band MSE (3 containers, + scalar+PE co-sim on sa_aaclcenc.bin)
        ("sa_aaclcenc_mse", lambda: replay_aacenc_mse_kernel(sabin_dir, "sa_aaclcenc.bin", 2, 0x0528, 0x5FE117F0, 0x5FE1986C, 0x5FE199AC, with_scalar_cosim=True)),
        ("sa_aaclcenc_aaclcdec_mse", lambda: replay_aacenc_mse_kernel(sabin_dir, "sa_aaclcenc_aaclcdec.bin", 2, 0x0528, 0x5FE1F690, 0x5FE2770C, 0x5FE2784C)),
        ("sa_integenc_mse", lambda: replay_aacenc_mse_kernel(sabin_dir, "sa_integenc.bin", 14, 0x1908, 0x5FE21AA0, 0x5FE29B1C, 0x5FE29C5C)),
        # Kernel 4: AC-3 512/256-pt IMDCT pre-twiddle (3 containers, + scalar+PE co-sim on sa_ac3dec.bin)
        ("sa_ac3dec_imdct", lambda: replay_ac3_imdct_kernel(sabin_dir, "sa_ac3dec.bin", 5, 0x082C, 0x5FE0FE60, 0x5FE10060, 0x5FE10260, 0x5FE10360, with_scalar_cosim=True)),
        ("sa_ac3enc_ac3dec_imdct", lambda: replay_ac3_imdct_kernel(sabin_dir, "sa_ac3enc_ac3dec.bin", 17, 0x1C0C, 0x5FE22530, 0x5FE22730, 0x5FE22930, 0x5FE22A30)),
        ("sa_integdec_imdct", lambda: replay_ac3_imdct_kernel(sabin_dir, "sa_integdec.bin", 5, 0x082C, 0x5FE19870, 0x5FE19A70, 0x5FE19C70, 0x5FE19D70)),
        # Kernel 5: H.264/AVC 2D 17x65 SAD argmin (3 containers, + scalar+PE co-sim on sa_avce_performance_zma.bin)
        ("sa_avce_perf_argmin", lambda: replay_avce_2d_argmin_kernel(sabin_dir, "sa_avce_performance_zma.bin", 0x0484, 0x78, with_scalar_cosim=True)),
        ("sa_avce_perf_plus_argmin", lambda: replay_avce_2d_argmin_kernel(sabin_dir, "sa_avce_performance_plus_zma.bin", 0x04D8, 0xA1)),
        ("sa_avce_quality_argmin", lambda: replay_avce_2d_argmin_kernel(sabin_dir, "sa_avce_quality_zma.bin", 0x0998, 0xB2)),
    ]

    replays: dict[str, dict] = {}
    live_executed_e9893_keys: set[tuple] = set()
    replayed_files_seen: set[str] = set()
    for name, fn in replay_specs:
        res = fn()
        live_executed_e9893_keys.update(res.pop("executed_e9893_keys"))
        replayed_files_seen.add(res["file"])
        replays[name] = res

    assert replayed_files_seen == set(REPLAYED_11_CONTAINERS), (
        f"replayed container mismatch: {sorted(replayed_files_seen ^ set(REPLAYED_11_CONTAINERS))}"
    )

    # Corpus audit across all 13 Audio/Video-Codec containers (disjoint from E9890)
    corpus_e9893_keys: set[tuple] = set()
    total_codebooks = 0
    total_bundles = 0
    e9667_fully_o = 0
    e9893_fully_o = 0
    per_container: list[dict] = []
    scalar_cfg_total = 0
    scalar_cfg_non_o = 0

    for fname in CODEC_13_CONTAINERS:
        raw = (sabin_dir / fname).read_bytes()
        c = parse_sabin_container(raw, fname)
        # Verify scalar CFG outside PE trampoline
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
        c_b_e9667_o = 0
        c_b_e9893_o = 0
        for _, bnds in cbs:
            for b in bnds:
                c_b_tot += 1
                if disassemble_pe_bundle(b).confidence == "O":
                    c_b_e9667_o += 1
                dec, keys = disassemble_codec_pe_bundle(b)
                corpus_e9893_keys.update(keys)
                if dec.confidence == "O":
                    c_b_e9893_o += 1

        total_codebooks += len(cbs)
        total_bundles += c_b_tot
        e9667_fully_o += c_b_e9667_o
        e9893_fully_o += c_b_e9893_o
        per_container.append({
            "file": fname,
            "sha256": c.sha256,
            "shard": "C2A" if fname in C2A_CONTAINERS else "C2D",
            "status_after_e9893": "DECOMPILED",
            "live_kernel_replayed": fname in REPLAYED_11_CONTAINERS,
            "codebooks": len(cbs),
            "bundles_total": c_b_tot,
            "bundles_e9667_O": c_b_e9667_o,
            "bundles_e9893_O": c_b_e9893_o,
            "entry_reachable_scalar_cfg_insns": c_cfg_total,
            "entry_reachable_scalar_cfg_non_O_outside_trampoline": c_cfg_non_o,
        })

    unexecuted_declared = sorted(str(k) for k in (ALL_CODEC_E9893_O_KEYS - live_executed_e9893_keys))
    unexecuted_corpus = sorted(str(k) for k in (corpus_e9893_keys - live_executed_e9893_keys))
    assert not unexecuted_declared, f"declared E9893 [O] keys not live-executed: {unexecuted_declared}"
    assert not unexecuted_corpus, f"corpus E9893 [O] keys not live-executed: {unexecuted_corpus}"

    return {
        "evidence_id": "E9893",
        "claim_id": "VCD55",
        "codec_containers_audited": len(CODEC_13_CONTAINERS),
        "promoted_spec_ready_count": 0,
        "replayed_container_count": len(REPLAYED_11_CONTAINERS),
        "replayed_c2a": list(C2A_CONTAINERS),
        "replayed_c2d": list(C2D_REPLAYED_CONTAINERS),
        "unreplayed_avcd": list(RETAINED_AVCD_CONTAINERS),
        "retained_decompiled_count": len(CODEC_13_CONTAINERS),
        "entry_reachable_scalar_cfg_insns_13": scalar_cfg_total,
        "entry_reachable_scalar_cfg_non_O_outside_trampoline_13": scalar_cfg_non_o,
        "codec_13_codebooks": total_codebooks,
        "codec_13_bundles_total": total_bundles,
        "codec_13_bundles_e9667_O": e9667_fully_o,
        "codec_13_bundles_e9893_O": e9893_fully_o,
        "declared_e9893_O_keys_count": len(ALL_CODEC_E9893_O_KEYS),
        "live_executed_e9893_O_keys_count": len(live_executed_e9893_keys),
        "unexecuted_declared_e9893_O_keys": unexecuted_declared,
        "unexecuted_corpus_e9893_O_keys": unexecuted_corpus,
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
    ap = argparse.ArgumentParser(description="ZIMA Audio/Video-Codec PE VLIW ISA & live replay verifier (E9893).")
    ap.add_argument("--sabin-dir", type=Path, default=None, help="Path to canonical ILCE-6400 2.00 sabin/ directory.")
    ap.add_argument("--write-receipt", action="store_true", help="Write canonical LF receipt JSON.")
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
            f"E9893 PASS: {report['replay_count']} live replays across "
            f"{report['replayed_container_count']}/{report['codec_containers_audited']} codec containers "
            f"(all {report['retained_decompiled_count']} retained DECOMPILED under 100%-[O] strict bar); "
            f"13-container fully-[O] bundles: {report['codec_13_bundles_e9667_O']} -> "
            f"{report['codec_13_bundles_e9893_O']} / {report['codec_13_bundles_total']}; "
            f"E9893 [O] keys live-executed: {report['live_executed_e9893_O_keys_count']}/"
            f"{report['declared_e9893_O_keys_count']} (0 unexecuted)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
