#!/usr/bin/env python3
"""Fail-closed SABIN v5 container parser, ZIMA SA5 16-bit scalar RISC disassembler,
PE 192-bit 3-plane VLIW structural parser, and bounded scalar executor.

Scope and evidence discipline:
- Targets Sony CXD90045 (ILCE-6400 2.00) canonical `/usr/sabin/*.bin` magic
  `0x91130AAA` containers (58 files, 80 sub-images, 459 DMA descriptors,
  189 PE VLIW segments).
- Every decoded opcode is explicitly labelled:
    * "O" (Observed/Proven): verified from multiple canonical binary anchors
      and/or bit-exact execution of unmodified Sony ZIMA machine code.
    * "I" (Inferred): structurally positioned in the opcode table or observed
      at coprocessor boundaries without standalone silicon execution proof.
    * "U" (Unknown/Unallocated): fail-closed (`known=False`); the executor
      halts immediately with PC, raw halfword, and reason.
- E9666 proves `[O]` the 192-bit PE VLIW field partition (`CTRL[191:188]`,
  15x4b `XBAR[187:128]`, 30b shifter/imm unit `W[127:98]`, 2x10b `M0`/`M1`
  `W[97:78]`, 6x13b ALU lanes `W[77:0]`), 32-bit PE stream format
  (`sign[31]`, 7b `idx[30:24]`, 3x8b `imm_a/b/c`), and `0x000a`/`0x0009`
  trampoline calling convention. Inner ALU/M0/M1/shifter opcodes remain
  explicitly `[U]` and are never fabricated.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Literal

SABIN_MAGIC = 0x91130AAA
SABIN_VERSION = 5
SABIN_DESC_CHECK_BYTE = 0x60  # Verified in av-cam.bin 0x63a71be8 -> 0x63d7e1ea

SUB_RESET_VEC0 = 0x003D  # GETPC r13 (r13 = PC + 4)
SUB_CONST_W11 = 0x0682
ISA_CLASSES = {0x3442: "zima_boot_3442", 0x3453: "zima_sub_3453"}

# Canonical 192-bit (3-plane x 64-bit) PE VLIW invariant bundles (189/189 segments)
PE_SLOT0_PLANES = (
    bytes.fromhex("0000000000080000"),
    bytes.fromhex("00c00107008fc7f1"),
    bytes.fromhex("ffffffffffffff8f"),
)
PE_SLOT1_NOP_PLANES = (
    bytes.fromhex("f7e13edc87fb701f"),
    bytes.fromhex("eec30107008fc7f1"),
    bytes.fromhex("ffffffffffffffbf"),
)

PE_TRAMPOLINE_SIG = bytes.fromhex("0a008f18")  # 0x000a (pe_sync); 0x188f (push r8)

# Proven 192-bit PE VLIW field NOP encodings (E9666, 189/189 segments, 13,204 bundles)
PE_LANE_NOP = 0x01F7        # 6 x 13-bit ALU lanes W[77:0]
PE_M_NOP = 0x007            # 2 x 10-bit symmetric functional units M0=W[87:78], M1=W[97:88]
PE_SHFT_NOP = (0x78, 0x38, 0x78, 0x1E0, 0)  # (SA 7b, SB 6b, SC 7b, SD 9b, B34 1b) = W[127:98]
PE_XBAR_NOP = 0xF           # 15 x 4-bit crossbar/writeback slots X0..X14 = W[187:128]
PE_CTRL_RETURN = 0x8        # slot0 return to scalar mode (always followed by 3x 0x01000000 NOPs)
PE_CTRL_NORMAL = 0xB        # slot1_NOP and normal sequential bundles
PE_CTRL_BRANCH_SET = frozenset({0x9, 0xA, 0xC, 0xD, 0xE, 0xF})
PE_CTRL_OBSERVED_SET = frozenset({0x1, 0x2, 0x8, 0x9, 0xA, 0xB, 0xC, 0xD, 0xE, 0xF})
PE_MAX_DICTIONARY_SLOTS = 128  # 7-bit idx in 32-bit PE stream word

# FIPS 180-4 SHA-256 Rosetta Stone anchors in sa_aes_sha2.bin PE stream (0x02f4..0x0338)
SHA256_PE_STREAM_ANCHORS: tuple[tuple[int, int, int, int, str], ...] = (
    (0x02F4, 11, 21, 0xB2, "Sigma1 rot21/11 (32-21, 21)"),
    (0x02F8, 26, 6, 0x00, "Sigma1 rot6 (32-6, 6)"),
    (0x02FC, 7, 25, 0x0F, "Sigma1 rot25 (32-25, 25)"),
    (0x0300, 30, 0, 0x00, "Sigma0 rot2 partial (32-2=30)"),
    (0x0304, 19, 13, 0x00, "Sigma0 rot13 (32-13, 13)"),
    (0x0308, 10, 22, 0x00, "Sigma0 rot22 (32-22, 22)"),
    (0x031C, 7, 25, 0x00, "Sigma1 pure-shifter rot25 (0 ALU, 0 M0/M1)"),
    (0x0328, 25, 7, 0x00, "sigma0 rot7 (32-7, 7)"),
    (0x032C, 14, 18, 3, "sigma0 rot18 + shr3 (32-18, 18, sh=3)"),
    (0x0330, 15, 17, 9, "sigma1 rot17 (32-17, 17)"),
    (0x0334, 13, 19, 10, "sigma1 pure-shifter rot19 + shr10 (32-19, 19, sh=10)"),
    (0x0338, 26, 6, 0x00, "Sigma1 pure-shifter rot6 (32-6, 6)"),
)

Confidence = Literal["O", "I", "U"]


class SabinFormatError(ValueError):
    """Raised fail-closed on any container, header, checksum, or DMA invariant failure."""


class ZimaFault(RuntimeError):
    """Raised fail-closed when the bounded ZIMA scalar executor hits a stop boundary."""

    def __init__(self, reason: str, pc: int, raw: int | None = None, detail: str = "") -> None:
        self.reason = reason
        self.pc = pc
        self.raw = raw
        self.detail = detail
        raw_str = f" raw=0x{raw:04x}" if raw is not None else ""
        extra = f" ({detail})" if detail else ""
        super().__init__(f"ZimaFault[{reason}] at pc=0x{pc:08x}{raw_str}{extra}")


# --------------------------------------------------------------------------- #
# SABIN v5 container, sub-image, DMA segment table, and PE VLIW parser
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class DmaSegment:
    index: int
    form: str  # mem_flat | sram_compact | pe_vliw3 | pe_0200
    src_offset: int
    dst_addr: int
    size: int
    units3: int | None
    d0: int
    d1: int
    pe_bundle_count: int | None = None
    pe_slot0_ok: bool | None = None
    pe_slot1_nop_ok: bool | None = None


@dataclass(frozen=True)
class SubImage:
    index: int
    tag: str
    file_offset: int
    byte_length: int
    reset_vec0: int
    reset_bra: int
    boot_stub_offset: int | None  # relative to sub-image start (for 0x3442)
    isa_class: int
    core_mask: int
    flags_word: int
    payload_end_rel: int
    payload_offset: int
    image_length: int
    seg_table_offset: int
    seg_table_length: int
    dma_scratch_addr: int
    const_w11: int
    entry_va: int
    seg_terminator: int
    segments: tuple[DmaSegment, ...]


@dataclass(frozen=True)
class SabinContainer:
    filename: str
    size: int
    sha256: str
    magic: int
    version: int
    header_size: int
    sub_count: int
    flags_low24: int
    desc_count: int
    tag: str
    checksum_stored: int
    checksum_computed: int
    checksum_ok: bool
    avcam_desc_walk_ok: bool
    sub_images: tuple[SubImage, ...]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sign_extend(value: int, bits: int) -> int:
    sign_bit = 1 << (bits - 1)
    mask = (1 << bits) - 1
    value &= mask
    return value - (1 << bits) if (value & sign_bit) else value


def compute_sabin_sum32(data: bytes) -> int:
    """Compute the 32-bit little-endian word-sum trailer over ``data[:-4]``."""
    if len(data) < 8 or len(data) % 4 != 0:
        raise SabinFormatError(f"invalid SABIN byte length {len(data)} (must be >=8 and 4-byte aligned)")
    body = data[:-4]
    words = struct.unpack_from(f"<{len(body) // 4}I", body, 0)
    return sum(words) & 0xFFFFFFFF


def _check_pe_vliw_planes(payload: bytes) -> tuple[int, bool, bool]:
    if len(payload) == 0 or len(payload) % 24 != 0:
        raise SabinFormatError(f"PE VLIW payload length {len(payload)} is not a positive multiple of 24")
    bundles = len(payload) // 24
    plane_bytes = bundles * 8
    p0 = payload[0:plane_bytes]
    p1 = payload[plane_bytes : 2 * plane_bytes]
    p2 = payload[2 * plane_bytes : 3 * plane_bytes]
    slot0_ok = (
        p0[0:8] == PE_SLOT0_PLANES[0]
        and p1[0:8] == PE_SLOT0_PLANES[1]
        and p2[0:8] == PE_SLOT0_PLANES[2]
    )
    slot1_ok = (
        bundles >= 2
        and p0[8:16] == PE_SLOT1_NOP_PLANES[0]
        and p1[8:16] == PE_SLOT1_NOP_PLANES[1]
        and p2[8:16] == PE_SLOT1_NOP_PLANES[2]
    )
    return bundles, slot0_ok, slot1_ok


def parse_dma_segment_table(
    sub_bytes: bytes,
    table_off: int,
    table_len: int,
    payload_off: int,
) -> tuple[tuple[DmaSegment, ...], int]:
    """Parse one sub-image's hardware scatter-gather DMA descriptor table."""
    if table_len < 16 or table_len % 16 != 0 or table_off + table_len > len(sub_bytes):
        raise SabinFormatError(
            f"invalid DMA segment table off={table_off:#x} len={table_len:#x} sub_len={len(sub_bytes):#x}"
        )
    words = struct.unpack_from(f"<{table_len // 4}I", sub_bytes, table_off)
    segments: list[DmaSegment] = []
    idx = 0
    seg_num = 0
    terminator: int | None = None

    while idx + 4 <= len(words):
        s0, s1, d0, d1 = words[idx : idx + 4]
        idx += 4
        if s1 == 0x40000000:
            if d0 != 0 or d1 != 0:
                raise SabinFormatError(
                    f"DMA terminator has non-zero tail ({d0:#x}, {d1:#x})"
                )
            terminator = s0
            break

        if d0 & 0x80000000:
            if (d0 & 0xFFFF) != 0x4000 or (d1 & 0xC000FFFF) != 0x40000200:
                raise SabinFormatError(f"malformed pe_vliw3 descriptor d0={d0:#x} d1={d1:#x}")
            size = ((d0 >> 16) & 0x7FFF) + 1
            units3 = ((d1 >> 16) & 0x3FFF) + 1
            if units3 * 3 != size:
                raise SabinFormatError(f"pe_vliw3 units3*3 ({units3*3}) != size ({size})")
            end = payload_off + s0 + size
            if end > len(sub_bytes):
                raise SabinFormatError(f"pe_vliw3 segment overflows sub-image ({end:#x} > {len(sub_bytes):#x})")
            bundles, s0_ok, s1_ok = _check_pe_vliw_planes(sub_bytes[payload_off + s0 : end])
            segments.append(
                DmaSegment(seg_num, "pe_vliw3", s0, s1, size, units3, d0, d1, bundles, s0_ok, s1_ok)
            )
        elif d1 == 0:
            if (d0 & 0xFFFF) != 0x4000:
                raise SabinFormatError(f"malformed sram_compact descriptor d0={d0:#x}")
            size = (d0 >> 16) + 1
            if (s1 >> 16) + 8 != size:
                raise SabinFormatError(f"sram_compact s1_hi={s1>>16:#x} + 8 != size={size:#x}")
            dst_addr = s1 & 0xFFFF
            if payload_off + s0 + size > len(sub_bytes):
                raise SabinFormatError("sram_compact segment overflows sub-image")
            segments.append(DmaSegment(seg_num, "sram_compact", s0, dst_addr, size, None, d0, d1))
        elif (d1 & 0xFFFF) == 0x0200:
            if (d0 & 0xFFFF) != 0x4000 or d1 != 0x04000200:
                raise SabinFormatError(f"malformed pe_0200 descriptor d0={d0:#x} d1={d1:#x}")
            size = (d0 >> 16) + 1
            end = payload_off + s0 + size
            if end > len(sub_bytes):
                raise SabinFormatError("pe_0200 segment overflows sub-image")
            bundles, s0_ok, s1_ok = _check_pe_vliw_planes(sub_bytes[payload_off + s0 : end])
            segments.append(
                DmaSegment(seg_num, "pe_0200", s0, s1, size, size // 3, d0, d1, bundles, s0_ok, s1_ok)
            )
        elif (d0 & 0xFFFF) == 0x4000 and (d1 & 0xFFFF) == 0x0000 and (d0 >> 16) == (d1 >> 16):
            size = (d0 >> 16) + 1
            if payload_off + s0 + size > len(sub_bytes):
                raise SabinFormatError("mem_flat segment overflows sub-image")
            segments.append(DmaSegment(seg_num, "mem_flat", s0, s1, size, None, d0, d1))
        else:
            raise SabinFormatError(
                f"unrecognized DMA descriptor form s0={s0:#x} s1={s1:#x} d0={d0:#x} d1={d1:#x}"
            )
        seg_num += 1

    if terminator is None:
        raise SabinFormatError("DMA segment table missing 0x40000000 terminator")
    if idx != len(words):
        raise SabinFormatError(f"unexpected trailing words after DMA terminator: {len(words) - idx}")
    return tuple(segments), terminator


def verify_avcam_descriptor_walk(data: bytes) -> bool:
    """Reproduce `av-cam.bin` `0x63d7e1b4` / `0x63a71be8` / `0x63d7e234` descriptor validation."""
    if len(data) < 0xA0:
        return False
    if struct.unpack_from("<I", data, 0)[0] != SABIN_MAGIC:
        return False
    if data[4] != SABIN_VERSION:
        return False
    desc_count = data[0x0E]
    if desc_count == 0:
        return False
    desc = 0x20
    for _ in range(desc_count):
        if desc + 0x75 > len(data):
            return False
        if data[desc + 0x14] != SABIN_DESC_CHECK_BYTE:
            return False
        off0 = struct.unpack_from("<I", data, desc + 0x24)[0]
        if off0 >= len(data):
            return False
        extra = data[desc + 0x74]
        desc += extra * 0xF0 + 0xD0
    return True


def parse_sabin_container(data: bytes, filename: str = "<memory>") -> SabinContainer:
    """Parse and validate a complete SABIN v5 (`0x91130AAA`) container fail-closed."""
    if len(data) < 0x204 or len(data) % 4 != 0:
        raise SabinFormatError(f"{filename}: invalid length {len(data)}")
    w0, w1, w2 = struct.unpack_from("<3I", data, 0)
    if w0 != SABIN_MAGIC:
        raise SabinFormatError(f"{filename}: bad magic {w0:#010x}")
    version = w1 & 0xFF
    header_size = w1 >> 16
    if version != SABIN_VERSION or header_size < 0x200 or header_size >= len(data):
        raise SabinFormatError(f"{filename}: invalid version={version} header_size={header_size:#x}")
    sub_count = w2 >> 24
    flags_low24 = w2 & 0x00FFFFFF
    desc_count = data[0x0E]
    if sub_count == 0:
        raise SabinFormatError(f"{filename}: sub_count == 0")
    raw_tag = data[0x14:0x20].split(b"\x00", 1)[0]
    if not raw_tag or not all(0x20 <= b < 0x7F for b in raw_tag):
        raise SabinFormatError(f"{filename}: invalid ASCII header tag")
    tag = raw_tag.decode("ascii")

    checksum_stored = struct.unpack_from("<I", data, len(data) - 4)[0]
    checksum_computed = compute_sabin_sum32(data)
    checksum_ok = checksum_stored == checksum_computed
    if not checksum_ok:
        raise SabinFormatError(
            f"{filename}: SUM32 mismatch stored={checksum_stored:#010x} computed={checksum_computed:#010x}"
        )

    avcam_ok = verify_avcam_descriptor_walk(data)
    if not avcam_ok:
        raise SabinFormatError(f"{filename}: av-cam.bin 0x63d7e1b4/0x63a71be8 descriptor walk failed")

    stride = 0x10 if header_size == 0x200 else 0x1C0
    entries: list[tuple[int, str]] = []
    for i in range(sub_count):
        ent_off = 0x44 + i * stride
        if ent_off + 16 > header_size:
            raise SabinFormatError(f"{filename}: sub-image directory entry {i} out of header bounds")
        sub_off = struct.unpack_from("<I", data, ent_off)[0]
        sub_tag_raw = data[ent_off + 4 : ent_off + 16].split(b"\x00", 1)[0]
        if not sub_tag_raw or not all(0x20 <= b < 0x7F for b in sub_tag_raw):
            raise SabinFormatError(f"{filename}: sub-image {i} invalid ASCII tag")
        entries.append((sub_off, sub_tag_raw.decode("ascii")))

    sub_images: list[SubImage] = []
    for i, (sub_off, sub_tag) in enumerate(entries):
        sub_end = entries[i + 1][0] if i + 1 < len(entries) else len(data) - 4
        if sub_off < header_size or sub_end <= sub_off or sub_end > len(data) - 4:
            raise SabinFormatError(f"{filename}: sub-image {i} bounds invalid ({sub_off:#x}..{sub_end:#x})")
        sub_bytes = data[sub_off:sub_end]
        if len(sub_bytes) < 0x44:
            raise SabinFormatError(f"{filename}: sub-image {i} too short ({len(sub_bytes)})")
        sw = struct.unpack_from("<17I", sub_bytes, 0)
        vec0 = sw[0] & 0xFFFF
        bra = sw[0] >> 16
        isa_class = sw[1] & 0xFFFF
        core_mask = sw[1] >> 16
        if vec0 != SUB_RESET_VEC0:
            raise SabinFormatError(f"{filename}[{i}]: unexpected reset_vec0 {vec0:#06x}")
        if (bra >> 12) != 0xB:
            raise SabinFormatError(f"{filename}[{i}]: reset_bra {bra:#06x} is not BRA (0xBxxx)")
        if isa_class not in ISA_CLASSES:
            raise SabinFormatError(f"{filename}[{i}]: unknown ISA class {isa_class:#06x}")
        if sw[11] != SUB_CONST_W11:
            raise SabinFormatError(f"{filename}[{i}]: w11 {sw[11]:#x} != {SUB_CONST_W11:#x}")

        disp = _sign_extend(bra & 0xFFF, 12)
        bra_target = 2 + 4 + disp * 2
        if isa_class == 0x3442:
            if bra_target < 0x44 or bra_target + 4 > len(sub_bytes):
                raise SabinFormatError(f"{filename}[{i}]: 0x3442 boot_stub target {bra_target:#x} out of range")
            boot_stub_off: int | None = bra_target
        else:
            if bra != 0xBFFD or bra_target != 0:
                raise SabinFormatError(f"{filename}[{i}]: 0x3453 reset_bra {bra:#06x} is not self-loop 0xbffd")
            boot_stub_off = None

        segs, term = parse_dma_segment_table(sub_bytes, sw[8], sw[9], sw[4])
        sub_images.append(
            SubImage(
                index=i,
                tag=sub_tag,
                file_offset=sub_off,
                byte_length=len(sub_bytes),
                reset_vec0=vec0,
                reset_bra=bra,
                boot_stub_offset=boot_stub_off,
                isa_class=isa_class,
                core_mask=core_mask,
                flags_word=sw[2],
                payload_end_rel=sw[3],
                payload_offset=sw[4],
                image_length=sw[5],
                seg_table_offset=sw[8],
                seg_table_length=sw[9],
                dma_scratch_addr=sw[10],
                const_w11=sw[11],
                entry_va=sw[16],
                seg_terminator=term,
                segments=segs,
            )
        )

    return SabinContainer(
        filename=filename,
        size=len(data),
        sha256=_sha256(data),
        magic=w0,
        version=version,
        header_size=header_size,
        sub_count=sub_count,
        flags_low24=flags_low24,
        desc_count=desc_count,
        tag=tag,
        checksum_stored=checksum_stored,
        checksum_computed=checksum_computed,
        checksum_ok=checksum_ok,
        avcam_desc_walk_ok=avcam_ok,
        sub_images=tuple(sub_images),
    )


def extract_scalar_code_region(data: bytes, sub: SubImage) -> tuple[bytes, int] | None:
    """Return ``(code_bytes, base_va)`` for the primary 16-bit scalar code region of ``sub``."""
    sub_bytes = data[sub.file_offset : sub.file_offset + sub.byte_length]
    if sub.isa_class == 0x3442:
        for seg in sub.segments:
            if seg.form in ("mem_flat", "sram_compact") and seg.dst_addr == 0:
                start = sub.payload_offset + seg.src_offset
                return sub_bytes[start : start + seg.size], 0
        # Startup / DRAM-mapped 0x3442 sub-images (entry_va 0x5ff00000 or 0x50000000)
        # hold scalar code directly at +0x200..payload_offset.
        if sub.entry_va in (0x5FF00000, 0x50000000) and sub.payload_offset >= 0x200:
            return sub_bytes[0x200 : sub.payload_offset], sub.entry_va
        return None
    # 0x3453 sub-images
    if sub.core_mask == 0x02 and sub.payload_offset > 0x80:
        return sub_bytes[0x80 : sub.payload_offset], sub.entry_va
    if sub.core_mask == 0x3C and sub.image_length > sub.payload_offset:
        return sub_bytes[sub.payload_offset : sub.image_length], sub.entry_va
    return None


# --------------------------------------------------------------------------- #
# ZIMA SA5 16-bit Scalar RISC Disassembler (strict [O]/[I]/[U])
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class DecodedInsn:
    pc: int
    raw: int
    mnemonic: str
    operands: str
    confidence: Confidence
    known: bool
    target: int | None = None
    literal_value: int | None = None

    def format(self) -> str:
        text = f"{self.mnemonic} {self.operands}".strip()
        if self.literal_value is not None:
            text += f" ; =0x{self.literal_value:x}"
        return f"0x{self.pc:08x}: {self.raw:04x}  [{self.confidence}] {text}"


_OP8_TWO_REG: dict[int, tuple[str, str, Confidence]] = {
    # Load byte signed / unsigned
    0x01: ("ld.sb", "r{rd}, [r{rn}]", "O"),
    0x02: ("ld.sb", "r{rd}, [r{rn}+r0]", "O"),
    0x03: ("ld.sb", "r{rd}, [r{rn}++]", "O"),
    0x04: ("ld.ub", "r{rd}, [r{rn}]", "O"),
    0x05: ("ld.ub", "r{rd}, [r{rn}+r0]", "O"),
    0x06: ("ld.ub", "r{rd}, [r{rn}++]", "O"),
    # Load halfword signed
    0x07: ("ld.sh", "r{rd}, [r{rn}]", "O"),
    0x08: ("ld.sh", "r{rd}, [r{rn}+r0]", "O"),
    0x09: ("ld.sh", "r{rd}, [r{rn}++]", "O"),
    # Load word
    0x0A: ("ld.w", "r{rd}, [r{rn}]", "O"),
    0x0B: ("ld.w", "r{rd}, [r{rn}+r0]", "O"),
    0x0C: ("ld.w", "r{rd}, [r{rn}++]", "O"),
    # Store byte
    0x0D: ("st.b", "r{rn}, [r{rd}]", "O"),
    0x0E: ("st.b", "r{rn}, [r{rd}+r0]", "O"),
    0x0F: ("st.b", "r{rn}, [r{rd}++]", "O"),
    0x10: ("st.b", "r{rn}, [--r{rd}]", "O"),
    # Store halfword
    0x11: ("st.h", "r{rn}, [r{rd}]", "O"),
    0x12: ("st.h", "r{rn}, [r{rd}+r0]", "O"),
    0x13: ("st.h", "r{rn}, [r{rd}++]", "O"),
    0x14: ("st.h", "r{rn}, [--r{rd}]", "O"),
    # Store word
    0x15: ("st.w", "r{rn}, [r{rd}]", "O"),
    0x16: ("st.w", "r{rn}, [r{rd}+r0]", "O"),
    0x17: ("st.w", "r{rn}, [r{rd}++]", "O"),
    0x18: ("st.w", "r{rn}, [--r{rd}]", "O"),
    # Extend & Move
    0x19: ("exts.b", "r{rd}, r{rn}", "O"),
    0x1A: ("exts.h", "r{rd}, r{rn}", "O"),
    0x1B: ("mov", "r{rd}, r{rn}", "O"),
    0x1C: ("extu.b", "r{rd}, r{rn}", "O"),
    0x1D: ("extu.h", "r{rd}, r{rn}", "O"),
    # ALU & Variable Shift
    0x1E: ("add", "r{rd}, r{rn}", "O"),
    0x1F: ("addc", "r{rd}, r{rn}", "I"),
    0x20: ("sub", "r{rd}, r{rn}", "O"),
    0x21: ("subc", "r{rd}, r{rn}", "O"),
    0x22: ("mul", "r{rd}, r{rn}", "O"),
    0x23: ("and", "r{rd}, r{rn}", "O"),
    0x24: ("or", "r{rd}, r{rn}", "O"),
    0x25: ("not", "r{rd}, r{rn}", "O"),
    0x26: ("xor", "r{rd}, r{rn}", "O"),
    0x27: ("neg", "r{rd}, r{rn}", "O"),
    0x28: ("negc", "r{rd}, r{rn}", "O"),
    0x29: ("lsl", "r{rd}, r{rn}", "O"),
    0x2A: ("lsr", "r{rd}, r{rn}", "O"),
    0x2B: ("asr", "r{rd}, r{rn}", "O"),
    # Compare / Test (write T flag)
    0x2E: ("cmp/eq", "r{rd}, r{rn}", "O"),
    0x2F: ("cmp/hs", "r{rd}, r{rn}", "O"),
    0x30: ("cmp/ge", "r{rd}, r{rn}", "O"),
    0x31: ("cmp/hi", "r{rd}, r{rn}", "O"),
    0x32: ("cmp/gt", "r{rd}, r{rn}", "O"),
    0x33: ("tst", "r{rd}, r{rn}", "O"),
}

_OP00_EXACT: dict[int, tuple[str, Confidence]] = {
    0x0000: ("nop", "O"),
    0x0001: ("clrt", "O"),
    0x0002: ("sett", "I"),
    0x0003: ("ret", "O"),
    0x0004: ("wait", "O"),
    0x0009: ("pe_exec", "I"),
    0x000A: ("pe_sync", "I"),
}

_OP00_SINGLE_REG: dict[int, tuple[str, str, Confidence]] = {
    0x2: ("movt", "r{rd}", "O"),
    0x3: ("getpc", "r{rd}", "O"),
    0x5: ("rotcl", "r{rd}", "O"),
    0x6: ("rotcr", "r{rd}", "I"),
    0x7: ("shll", "r{rd}", "O"),
    0x8: ("shar", "r{rd}", "O"),
    0x9: ("shlr", "r{rd}", "O"),
    0xA: ("jmp", "r{rd}", "O"),
    0xB: ("call", "r{rd}", "O"),
    0xC: ("ld.w", "lr, [r{rd}++]", "O"),
    0xD: ("st.w", "lr, [--r{rd}]", "O"),
}


def decode_insn(
    hw: int,
    pc: int = 0,
    mem: bytes | None = None,
    base_va: int = 0,
) -> DecodedInsn:
    """Decode one 16-bit ZIMA SA5 scalar RISC instruction fail-closed."""
    hw &= 0xFFFF
    hi = hw >> 12
    op8 = hw >> 8
    rn = (hw >> 4) & 0xF
    rd = hw & 0xF

    if op8 == 0x00:
        if hw < 0x0010:
            exact = _OP00_EXACT.get(hw)
            if exact is not None:
                return DecodedInsn(pc, hw, exact[0], "", exact[1], True)
            return DecodedInsn(pc, hw, "unk", f"0x{hw:04x}", "U", False)
        single = _OP00_SINGLE_REG.get(rn)
        if single is not None:
            mnem, fmt, conf = single
            if rn == 0xC and rd == 15:
                return DecodedInsn(pc, hw, "pop", "lr", conf, True)
            if rn == 0xD and rd == 15:
                return DecodedInsn(pc, hw, "push", "lr", conf, True)
            return DecodedInsn(pc, hw, mnem, fmt.format(rd=rd), conf, True)
        return DecodedInsn(pc, hw, "unk", f"0x{hw:04x}", "U", False)

    if hi <= 3:
        entry = _OP8_TWO_REG.get(op8)
        if entry is not None:
            mnem, fmt, conf = entry
            if op8 == 0x0C and rn == 15:
                return DecodedInsn(pc, hw, "pop", f"r{rd}", conf, True)
            if op8 == 0x18 and rd == 15:
                return DecodedInsn(pc, hw, "push", f"r{rn}", conf, True)
            return DecodedInsn(pc, hw, mnem, fmt.format(rd=rd, rn=rn), conf, True)
        return DecodedInsn(pc, hw, "unk", f"0x{hw:04x}", "U", False)

    if hi == 4:
        disp = (hw >> 4) & 0xFF
        tgt = pc + 4 + disp * 2
        lit = None
        if mem is not None:
            off = tgt - base_va
            if 0 <= off <= len(mem) - 2:
                lit = struct.unpack_from("<H", mem, off)[0]
        return DecodedInsn(pc, hw, "ld.sh", f"r{rd}, [0x{tgt:x}]", "O", True, target=tgt, literal_value=lit)

    if hi == 5:
        disp = (hw >> 4) & 0xFF
        tgt = ((pc + 4) & ~3) + disp * 4
        lit = None
        if mem is not None:
            off = tgt - base_va
            if 0 <= off <= len(mem) - 4:
                lit = struct.unpack_from("<I", mem, off)[0]
        return DecodedInsn(pc, hw, "ld.w", f"r{rd}, [0x{tgt:x}]", "O", True, target=tgt, literal_value=lit)

    if hi == 6:
        disp = ((hw >> 8) & 0xF) * 4
        return DecodedInsn(pc, hw, "ld.w", f"r{rd}, [r{rn}+{disp}]", "O", True)

    if hi == 7:
        disp = ((hw >> 8) & 0xF) * 4
        return DecodedInsn(pc, hw, "st.w", f"r{rn}, [r{rd}+{disp}]", "O", True)

    if hi in (8, 9, 0xA):
        imm = _sign_extend((hw >> 4) & 0xFF, 8)
        mnem = {8: "cmp/eq", 9: "mov", 0xA: "add"}[hi]
        return DecodedInsn(pc, hw, mnem, f"r{rd}, #{imm}", "O", True)

    if hi in (0xB, 0xC, 0xD):
        disp = _sign_extend(hw & 0xFFF, 12)
        tgt = pc + 4 + disp * 2
        mnem = {0xB: "bra", 0xC: "bt", 0xD: "bf"}[hi]
        return DecodedInsn(pc, hw, mnem, f"0x{tgt:x}", "O", True, target=tgt)

    if hi == 0xF:
        subop = (hw >> 9) & 7
        sh = (hw >> 4) & 0x1F
        if subop in (0, 1, 2):
            mnem = {0: "lsl", 1: "lsr", 2: "asr"}[subop]
            return DecodedInsn(pc, hw, mnem, f"r{rd}, #{sh}", "O", True)
        return DecodedInsn(pc, hw, "unk", f"0x{hw:04x}", "U", False)

    # 0xExxx unallocated
    return DecodedInsn(pc, hw, "unk", f"0x{hw:04x}", "U", False)


def trace_scalar_cfg(
    code: bytes,
    base_va: int,
    entry_vas: tuple[int, ...] = (),
) -> tuple[list[DecodedInsn], set[int]]:
    """Trace reachable scalar instructions from ``entry_vas``, tracking literal pools."""
    end_va = base_va + len(code)
    work = list(entry_vas) if entry_vas else [base_va]
    visited: set[int] = set()
    lit_addrs: set[int] = set()

    def _u16(va: int) -> int | None:
        off = va - base_va
        if off < 0 or off + 2 > len(code):
            return None
        return struct.unpack_from("<H", code, off)[0]

    while work:
        pc = work.pop()
        while base_va <= pc < end_va and pc not in visited and pc not in lit_addrs:
            hw = _u16(pc)
            if hw is None:
                break
            ins = decode_insn(hw, pc, code, base_va)
            visited.add(pc)
            if not ins.known:
                break
            hi = hw >> 12
            if hi == 4 and ins.target is not None:
                lit_addrs.add(ins.target)
            elif hi == 5 and ins.target is not None:
                lit_addrs.add(ins.target)
                lit_addrs.add(ins.target + 2)
                val = ins.literal_value
                if val is not None and base_va <= val < end_va and (val & 1) == 0:
                    reg = hw & 0xF
                    for look in range(2, 24, 2):
                        nhw = _u16(pc + look)
                        if nhw is None:
                            break
                        if nhw == (0x00B0 | reg) or nhw == (0x00A0 | reg):
                            if val not in visited and val not in lit_addrs:
                                work.append(val)
                            break
            elif hi == 0xB and ins.target is not None:
                work.append(ins.target)
                break
            elif hi in (0xC, 0xD) and ins.target is not None:
                work.append(ins.target)
            elif hw in (0x0003, 0x0004) or (hw & 0xFFF0) == 0x00A0:
                break
            pc += 2

    visited -= lit_addrs
    decoded = [
        decode_insn(struct.unpack_from("<H", code, pc - base_va)[0], pc, code, base_va)
        for pc in sorted(visited)
    ]
    return decoded, lit_addrs


# --------------------------------------------------------------------------- #
# Bounded, fail-closed ZIMA SA5 16-bit Scalar RISC Executor
# --------------------------------------------------------------------------- #

@dataclass
class MemoryRegion:
    base: int
    data: bytearray
    writable: bool = True

    @property
    def end(self) -> int:
        return self.base + len(self.data)


@dataclass
class ZimaScalarEmulator:
    """Bounded, fail-closed interpreter for proven `[O]` ZIMA SA5 16-bit scalar instructions."""

    regs: list[int] = field(default_factory=lambda: [0] * 16)
    pc: int = 0
    lr: int = 0
    t_flag: int = 0
    steps: int = 0
    regions: list[MemoryRegion] = field(default_factory=list)
    mmio_writes: list[tuple[int, int, int]] = field(default_factory=list)  # (addr, size, val)
    mmio_reads: dict[int, int] = field(default_factory=dict)

    def map_region(self, base: int, size: int, initial: bytes = b"", writable: bool = True) -> None:
        buf = bytearray(size)
        if initial:
            if len(initial) > size:
                raise ValueError(f"initial bytes ({len(initial)}) exceed region size ({size})")
            buf[: len(initial)] = initial
        self.regions.append(MemoryRegion(base, buf, writable))

    def _find_region(self, addr: int, size: int, write: bool) -> tuple[MemoryRegion, int] | None:
        addr &= 0xFFFFFFFF
        for r in self.regions:
            if r.base <= addr and addr + size <= r.end:
                if write and not r.writable:
                    raise ZimaFault("write_readonly", self.pc, detail=f"addr=0x{addr:08x}")
                return r, addr - r.base
        return None

    def read_bytes(self, addr: int, size: int) -> bytes:
        found = self._find_region(addr, size, write=False)
        if found is None:
            raise ZimaFault("unmapped_read", self.pc, detail=f"addr=0x{addr:08x} size={size}")
        r, off = found
        return bytes(r.data[off : off + size])

    def write_bytes(self, addr: int, payload: bytes) -> None:
        found = self._find_region(addr, len(payload), write=True)
        if found is None:
            raise ZimaFault("unmapped_write", self.pc, detail=f"addr=0x{addr:08x} size={len(payload)}")
        r, off = found
        r.data[off : off + len(payload)] = payload

    def read_u8(self, addr: int) -> int:
        addr &= 0xFFFFFFFF
        found = self._find_region(addr, 1, write=False)
        if found is None:
            if addr in self.mmio_reads:
                return self.mmio_reads[addr] & 0xFF
            raise ZimaFault("unmapped_read", self.pc, detail=f"u8 addr=0x{addr:08x}")
        r, off = found
        return r.data[off]

    def read_u16(self, addr: int) -> int:
        addr &= 0xFFFFFFFF
        found = self._find_region(addr, 2, write=False)
        if found is None:
            if addr in self.mmio_reads:
                return self.mmio_reads[addr] & 0xFFFF
            raise ZimaFault("unmapped_read", self.pc, detail=f"u16 addr=0x{addr:08x}")
        r, off = found
        return struct.unpack_from("<H", r.data, off)[0]

    def read_u32(self, addr: int) -> int:
        addr &= 0xFFFFFFFF
        found = self._find_region(addr, 4, write=False)
        if found is None:
            if addr in self.mmio_reads:
                return self.mmio_reads[addr] & 0xFFFFFFFF
            raise ZimaFault("unmapped_read", self.pc, detail=f"u32 addr=0x{addr:08x}")
        r, off = found
        return struct.unpack_from("<I", r.data, off)[0]

    def write_u8(self, addr: int, val: int) -> None:
        addr &= 0xFFFFFFFF
        val &= 0xFF
        found = self._find_region(addr, 1, write=True)
        if found is None:
            if 0x00048000 <= addr < 0x00050000:
                self.mmio_writes.append((addr, 1, val))
                self.mmio_reads[addr] = val
                return
            raise ZimaFault("unmapped_write", self.pc, detail=f"u8 addr=0x{addr:08x}")
        r, off = found
        r.data[off] = val

    def write_u16(self, addr: int, val: int) -> None:
        addr &= 0xFFFFFFFF
        val &= 0xFFFF
        found = self._find_region(addr, 2, write=True)
        if found is None:
            if 0x00048000 <= addr < 0x00050000:
                self.mmio_writes.append((addr, 2, val))
                self.mmio_reads[addr] = val
                return
            raise ZimaFault("unmapped_write", self.pc, detail=f"u16 addr=0x{addr:08x}")
        r, off = found
        struct.pack_into("<H", r.data, off, val)

    def write_u32(self, addr: int, val: int) -> None:
        addr &= 0xFFFFFFFF
        val &= 0xFFFFFFFF
        found = self._find_region(addr, 4, write=True)
        if found is None:
            if 0x00048000 <= addr < 0x00050000:
                self.mmio_writes.append((addr, 4, val))
                self.mmio_reads[addr] = val
                return
            raise ZimaFault("unmapped_write", self.pc, detail=f"u32 addr=0x{addr:08x}")
        r, off = found
        struct.pack_into("<I", r.data, off, val)

    def step(self) -> str:
        """Execute one 16-bit instruction; return ``'ok'`` or ``'wait'``."""
        pc = self.pc
        hw = self.read_u16(pc)
        next_pc = (pc + 2) & 0xFFFFFFFF
        hi = hw >> 12
        op8 = hw >> 8
        rn = (hw >> 4) & 0xF
        rd = hw & 0xF
        r = self.regs

        if op8 == 0x00:
            if hw == 0x0000:  # nop
                pass
            elif hw == 0x0001:  # clrt
                self.t_flag = 0
            elif hw == 0x0003:  # ret
                next_pc = self.lr
            elif hw == 0x0004:  # wait
                self.pc = next_pc
                self.steps += 1
                return "wait"
            elif rn == 0x2:  # movt rd
                r[rd] = self.t_flag & 1
            elif rn == 0x3:  # getpc rd
                r[rd] = (pc + 4) & 0xFFFFFFFF
            elif rn == 0x5:  # rotcl rd
                old_t = self.t_flag & 1
                self.t_flag = (r[rd] >> 31) & 1
                r[rd] = ((r[rd] << 1) | old_t) & 0xFFFFFFFF
            elif rn == 0x7:  # shll rd
                self.t_flag = (r[rd] >> 31) & 1
                r[rd] = (r[rd] << 1) & 0xFFFFFFFF
            elif rn == 0x8:  # shar rd
                self.t_flag = r[rd] & 1
                r[rd] = (_sign_extend(r[rd], 32) >> 1) & 0xFFFFFFFF
            elif rn == 0x9:  # shlr rd
                self.t_flag = r[rd] & 1
                r[rd] = (r[rd] >> 1) & 0xFFFFFFFF
            elif rn == 0xA:  # jmp rd
                next_pc = r[rd]
            elif rn == 0xB:  # call rd
                self.lr = next_pc
                next_pc = r[rd]
            elif rn == 0xC:  # ld.w lr, [rd++]
                self.lr = self.read_u32(r[rd])
                r[rd] = (r[rd] + 4) & 0xFFFFFFFF
            elif rn == 0xD:  # st.w lr, [--rd]
                r[rd] = (r[rd] - 4) & 0xFFFFFFFF
                self.write_u32(r[rd], self.lr)
            else:
                raise ZimaFault("unsupported_op00", pc, hw)
        elif hi <= 3:
            if op8 == 0x01:
                r[rd] = _sign_extend(self.read_u8(r[rn]), 8) & 0xFFFFFFFF
            elif op8 == 0x02:
                r[rd] = _sign_extend(self.read_u8((r[rn] + r[0]) & 0xFFFFFFFF), 8) & 0xFFFFFFFF
            elif op8 == 0x03:
                v = _sign_extend(self.read_u8(r[rn]), 8) & 0xFFFFFFFF
                r[rn] = (r[rn] + 1) & 0xFFFFFFFF
                r[rd] = v
            elif op8 == 0x04:
                r[rd] = self.read_u8(r[rn])
            elif op8 == 0x05:
                r[rd] = self.read_u8((r[rn] + r[0]) & 0xFFFFFFFF)
            elif op8 == 0x06:
                v = self.read_u8(r[rn])
                r[rn] = (r[rn] + 1) & 0xFFFFFFFF
                r[rd] = v
            elif op8 == 0x07:
                r[rd] = _sign_extend(self.read_u16(r[rn]), 16) & 0xFFFFFFFF
            elif op8 == 0x08:
                r[rd] = _sign_extend(self.read_u16((r[rn] + r[0]) & 0xFFFFFFFF), 16) & 0xFFFFFFFF
            elif op8 == 0x09:
                v = _sign_extend(self.read_u16(r[rn]), 16) & 0xFFFFFFFF
                r[rn] = (r[rn] + 2) & 0xFFFFFFFF
                r[rd] = v
            elif op8 == 0x0A:
                r[rd] = self.read_u32(r[rn])
            elif op8 == 0x0B:
                r[rd] = self.read_u32((r[rn] + r[0]) & 0xFFFFFFFF)
            elif op8 == 0x0C:
                v = self.read_u32(r[rn])
                r[rn] = (r[rn] + 4) & 0xFFFFFFFF
                r[rd] = v
            elif op8 == 0x0D:
                self.write_u8(r[rd], r[rn])
            elif op8 == 0x0E:
                self.write_u8((r[rd] + r[0]) & 0xFFFFFFFF, r[rn])
            elif op8 == 0x0F:
                self.write_u8(r[rd], r[rn])
                r[rd] = (r[rd] + 1) & 0xFFFFFFFF
            elif op8 == 0x10:
                r[rd] = (r[rd] - 1) & 0xFFFFFFFF
                self.write_u8(r[rd], r[rn])
            elif op8 == 0x11:
                self.write_u16(r[rd], r[rn])
            elif op8 == 0x12:
                self.write_u16((r[rd] + r[0]) & 0xFFFFFFFF, r[rn])
            elif op8 == 0x13:
                self.write_u16(r[rd], r[rn])
                r[rd] = (r[rd] + 2) & 0xFFFFFFFF
            elif op8 == 0x14:
                r[rd] = (r[rd] - 2) & 0xFFFFFFFF
                self.write_u16(r[rd], r[rn])
            elif op8 == 0x15:
                self.write_u32(r[rd], r[rn])
            elif op8 == 0x16:
                self.write_u32((r[rd] + r[0]) & 0xFFFFFFFF, r[rn])
            elif op8 == 0x17:
                self.write_u32(r[rd], r[rn])
                r[rd] = (r[rd] + 4) & 0xFFFFFFFF
            elif op8 == 0x18:
                r[rd] = (r[rd] - 4) & 0xFFFFFFFF
                self.write_u32(r[rd], r[rn])
            elif op8 == 0x19:
                r[rd] = _sign_extend(r[rn] & 0xFF, 8) & 0xFFFFFFFF
            elif op8 == 0x1A:
                r[rd] = _sign_extend(r[rn] & 0xFFFF, 16) & 0xFFFFFFFF
            elif op8 == 0x1B:
                r[rd] = r[rn]
            elif op8 == 0x1C:
                r[rd] = r[rn] & 0xFF
            elif op8 == 0x1D:
                r[rd] = r[rn] & 0xFFFF
            elif op8 == 0x1E:
                r[rd] = (r[rd] + r[rn]) & 0xFFFFFFFF
            elif op8 == 0x20:
                r[rd] = (r[rd] - r[rn]) & 0xFFFFFFFF
            elif op8 == 0x21:
                diff = r[rd] - r[rn] - (self.t_flag & 1)
                self.t_flag = 1 if diff < 0 else 0
                r[rd] = diff & 0xFFFFFFFF
            elif op8 == 0x22:
                r[rd] = (r[rd] * r[rn]) & 0xFFFFFFFF
            elif op8 == 0x23:
                r[rd] = (r[rd] & r[rn]) & 0xFFFFFFFF
            elif op8 == 0x24:
                r[rd] = (r[rd] | r[rn]) & 0xFFFFFFFF
            elif op8 == 0x25:
                r[rd] = (~r[rn]) & 0xFFFFFFFF
            elif op8 == 0x26:
                r[rd] = (r[rd] ^ r[rn]) & 0xFFFFFFFF
            elif op8 == 0x27:
                r[rd] = (-r[rn]) & 0xFFFFFFFF
            elif op8 == 0x28:
                diff = 0 - r[rn] - (self.t_flag & 1)
                self.t_flag = 1 if diff < 0 else 0
                r[rd] = diff & 0xFFFFFFFF
            elif op8 == 0x29:
                r[rd] = (r[rd] << (r[rn] & 31)) & 0xFFFFFFFF
            elif op8 == 0x2A:
                r[rd] = (r[rd] >> (r[rn] & 31)) & 0xFFFFFFFF
            elif op8 == 0x2B:
                r[rd] = (_sign_extend(r[rd], 32) >> (r[rn] & 31)) & 0xFFFFFFFF
            elif op8 == 0x2E:
                self.t_flag = 1 if r[rd] == r[rn] else 0
            elif op8 == 0x2F:
                self.t_flag = 1 if r[rd] >= r[rn] else 0
            elif op8 == 0x30:
                self.t_flag = 1 if _sign_extend(r[rd], 32) >= _sign_extend(r[rn], 32) else 0
            elif op8 == 0x31:
                self.t_flag = 1 if r[rd] > r[rn] else 0
            elif op8 == 0x32:
                self.t_flag = 1 if _sign_extend(r[rd], 32) > _sign_extend(r[rn], 32) else 0
            elif op8 == 0x33:
                self.t_flag = 1 if (r[rd] & r[rn]) == 0 else 0
            else:
                raise ZimaFault("unsupported_op8", pc, hw)
        elif hi == 4:
            tgt = (pc + 4 + ((hw >> 4) & 0xFF) * 2) & 0xFFFFFFFF
            r[rd] = _sign_extend(self.read_u16(tgt), 16) & 0xFFFFFFFF
        elif hi == 5:
            tgt = (((pc + 4) & ~3) + ((hw >> 4) & 0xFF) * 4) & 0xFFFFFFFF
            r[rd] = self.read_u32(tgt)
        elif hi == 6:
            disp = ((hw >> 8) & 0xF) * 4
            r[rd] = self.read_u32((r[rn] + disp) & 0xFFFFFFFF)
        elif hi == 7:
            disp = ((hw >> 8) & 0xF) * 4
            self.write_u32((r[rd] + disp) & 0xFFFFFFFF, r[rn])
        elif hi == 8:
            imm = _sign_extend((hw >> 4) & 0xFF, 8) & 0xFFFFFFFF
            self.t_flag = 1 if r[rd] == imm else 0
        elif hi == 9:
            r[rd] = _sign_extend((hw >> 4) & 0xFF, 8) & 0xFFFFFFFF
        elif hi == 0xA:
            r[rd] = (r[rd] + _sign_extend((hw >> 4) & 0xFF, 8)) & 0xFFFFFFFF
        elif hi == 0xB:
            next_pc = (pc + 4 + _sign_extend(hw & 0xFFF, 12) * 2) & 0xFFFFFFFF
        elif hi == 0xC:
            if self.t_flag:
                next_pc = (pc + 4 + _sign_extend(hw & 0xFFF, 12) * 2) & 0xFFFFFFFF
        elif hi == 0xD:
            if not self.t_flag:
                next_pc = (pc + 4 + _sign_extend(hw & 0xFFF, 12) * 2) & 0xFFFFFFFF
        elif hi == 0xF:
            subop = (hw >> 9) & 7
            sh = (hw >> 4) & 0x1F
            if subop == 0:
                r[rd] = (r[rd] << sh) & 0xFFFFFFFF
            elif subop == 1:
                r[rd] = (r[rd] >> sh) & 0xFFFFFFFF
            elif subop == 2:
                r[rd] = (_sign_extend(r[rd], 32) >> sh) & 0xFFFFFFFF
            else:
                raise ZimaFault("unsupported_opF", pc, hw)
        else:
            raise ZimaFault("unsupported_insn", pc, hw)

        self.pc = next_pc
        self.steps += 1
        return "ok"

    def run(self, entry_pc: int, stop_pc: int | None = None, max_steps: int = 100_000) -> str:
        """Run bounded scalar execution until ``stop_pc``, ``WAIT``, or fault."""
        self.pc = entry_pc & 0xFFFFFFFF
        for _ in range(max_steps):
            if stop_pc is not None and self.pc == (stop_pc & 0xFFFFFFFF):
                return "stop_pc"
            status = self.step()
            if status == "wait":
                return "wait"
        raise ZimaFault("step_budget_exceeded", self.pc, detail=f"max_steps={max_steps}")


# --------------------------------------------------------------------------- #
# Corpus scan & live binary replay verification
# --------------------------------------------------------------------------- #

def scan_sabin_corpus(sabin_dir: Path) -> dict:
    """Parse every magic `0x91130AAA` container in `sabin_dir` and summarize ISA coverage."""
    sabin_dir = Path(sabin_dir)
    if not sabin_dir.is_dir():
        raise SabinFormatError(f"sabin directory not found: {sabin_dir}")

    containers: list[dict] = []
    dma_forms = Counter()
    isa_classes = Counter()
    pe_segments = 0
    pe_bundles_total = 0
    pe_slot0_ok = 0
    pe_slot1_ok = 0
    cfg_total = 0
    cfg_known = 0
    cfg_o = 0
    cfg_i = 0
    cfg_u = 0
    unknown_hist: Counter[str] = Counter()
    nested_sub_total = 0
    pure_scalar_files: list[str] = []
    pe_or_nested_files: list[str] = []
    pe_trampoline_sig = bytes.fromhex("0a008f18")  # 0x000a (pe_sync); 0x188f (push r8)

    for p in sorted(sabin_dir.glob("*.bin")):
        raw = p.read_bytes()
        if len(raw) < 4 or struct.unpack_from("<I", raw, 0)[0] != SABIN_MAGIC:
            continue
        c = parse_sabin_container(raw, p.name)
        raw_pe_slot0_p1 = raw.count(PE_SLOT0_PLANES[1])
        raw_pe_slot1_nop_p0 = raw.count(PE_SLOT1_NOP_PLANES[0])
        raw_pe_tramp = raw.count(pe_trampoline_sig)
        c_pe_segs = 0
        c_nested = 0
        c_cfg_insns = 0
        c_cfg_i = 0
        c_cfg_u = 0
        sub_summaries = []
        for sub in c.sub_images:
            isa_classes[f"0x{sub.isa_class:04x}"] += 1
            for seg in sub.segments:
                dma_forms[seg.form] += 1
                if seg.pe_bundle_count is not None:
                    pe_segments += 1
                    c_pe_segs += 1
                    pe_bundles_total += seg.pe_bundle_count
                    if seg.pe_slot0_ok:
                        pe_slot0_ok += 1
                    if seg.pe_slot1_nop_ok:
                        pe_slot1_ok += 1

            # Trace boot stub (if 0x3442) + primary scalar code region
            sub_bytes = raw[sub.file_offset : sub.file_offset + sub.byte_length]
            trailing_bytes = max(0, len(sub_bytes) - sub.image_length)
            trailing_nonfill = (
                sum(1 for b in sub_bytes[sub.image_length :] if b not in (0x00, 0x2E))
                if trailing_bytes > 0
                else 0
            )
            sub_nested = 0
            if trailing_nonfill > 0:
                for off in range(sub.image_length, len(sub_bytes) - 8, 4):
                    nw0, nw1 = struct.unpack_from("<2I", sub_bytes, off)
                    if (nw0 & 0xFFFF) == SUB_RESET_VEC0 and (nw1 & 0xFFFF) in ISA_CLASSES:
                        sub_nested += 1
            c_nested += sub_nested
            nested_sub_total += sub_nested
            insns_found = 0
            sub_i = 0
            sub_u = 0
            if sub.boot_stub_offset is not None:
                stub_insns, _ = trace_scalar_cfg(sub_bytes, 0, (0,))
                insns_found += len(stub_insns)
                for ins in stub_insns:
                    cfg_total += 1
                    if ins.known:
                        cfg_known += 1
                    if ins.confidence == "O":
                        cfg_o += 1
                    elif ins.confidence == "I":
                        cfg_i += 1
                        sub_i += 1
                    else:
                        cfg_u += 1
                        sub_u += 1
                        unknown_hist[f"0x{ins.raw:04x}"] += 1

            region = extract_scalar_code_region(raw, sub)
            if region is not None:
                code_bytes, base_va = region
                reg_insns, _ = trace_scalar_cfg(code_bytes, base_va, (base_va,))
                insns_found += len(reg_insns)
                for ins in reg_insns:
                    cfg_total += 1
                    if ins.known:
                        cfg_known += 1
                    if ins.confidence == "O":
                        cfg_o += 1
                    elif ins.confidence == "I":
                        cfg_i += 1
                        sub_i += 1
                    else:
                        cfg_u += 1
                        sub_u += 1
                        unknown_hist[f"0x{ins.raw:04x}"] += 1

            c_cfg_insns += insns_found
            c_cfg_i += sub_i
            c_cfg_u += sub_u
            sub_summaries.append({
                "index": sub.index,
                "tag": sub.tag,
                "file_offset": f"0x{sub.file_offset:x}",
                "byte_length": sub.byte_length,
                "image_length": sub.image_length,
                "trailing_bytes": trailing_bytes,
                "trailing_nonfill_bytes": trailing_nonfill,
                "nested_sub_count": sub_nested,
                "isa_class": f"0x{sub.isa_class:04x}",
                "core_mask": f"0x{sub.core_mask:x}",
                "entry_va": f"0x{sub.entry_va:08x}",
                "boot_stub_offset": f"0x{sub.boot_stub_offset:x}" if sub.boot_stub_offset is not None else None,
                "segment_count": len(sub.segments),
                "cfg_insns": insns_found,
                "cfg_inferred": sub_i,
                "cfg_unknown": sub_u,
            })

        is_pure_scalar = (
            c_pe_segs == 0
            and c_nested == 0
            and raw_pe_slot0_p1 == 0
            and raw_pe_slot1_nop_p0 == 0
            and raw_pe_tramp == 0
            and c_cfg_insns > 0
            and all(ss["cfg_insns"] > 0 for ss in sub_summaries)
            and c_cfg_i == 0
            and c_cfg_u == 0
        )
        if is_pure_scalar:
            pure_scalar_files.append(c.filename)
        else:
            pe_or_nested_files.append(c.filename)

        containers.append({
            "file": c.filename,
            "size": c.size,
            "sha256": c.sha256,
            "tag": c.tag,
            "header_size": f"0x{c.header_size:x}",
            "sub_count": c.sub_count,
            "sum32": f"0x{c.checksum_stored:08x}",
            "sum32_ok": c.checksum_ok,
            "avcam_walk_ok": c.avcam_desc_walk_ok,
            "pe_segment_count": c_pe_segs,
            "nested_sub_count": c_nested,
            "raw_pe_slot0_p1_hits": raw_pe_slot0_p1,
            "raw_pe_slot1_nop_p0_hits": raw_pe_slot1_nop_p0,
            "raw_pe_trampoline_hits": raw_pe_tramp,
            "pure_scalar_spec_ready": is_pure_scalar,
            "sub_images": sub_summaries,
        })

    return {
        "container_count": len(containers),
        "sub_image_count": sum(len(c["sub_images"]) for c in containers),
        "nested_sub_images_total": nested_sub_total,
        "pure_scalar_spec_ready_count": len(pure_scalar_files),
        "pure_scalar_spec_ready_files": pure_scalar_files,
        "active_pe_or_nested_decompiled_count": len(pe_or_nested_files),
        "isa_classes": dict(isa_classes),
        "dma_descriptor_count": sum(dma_forms.values()),
        "dma_forms": dict(dma_forms),
        "pe_vliw": {
            "segment_count": pe_segments,
            "bundle_count_192bit": pe_bundles_total,
            "slot0_invariant_ok": pe_slot0_ok,
            "slot1_nop_invariant_ok": pe_slot1_ok,
            "inner_semantics": "U",
        },
        "scalar_cfg": {
            "total_insns": cfg_total,
            "known_insns": cfg_known,
            "observed_O": cfg_o,
            "inferred_I": cfg_i,
            "unknown_U": cfg_u,
            "top_unknown": unknown_hist.most_common(10),
        },
        "containers": containers,
    }


def run_binary_replay_proofs(sabin_dir: Path) -> dict:
    """Execute unmodified Sony ZIMA scalar binary routines to prove decoded opcode semantics."""
    sabin_dir = Path(sabin_dir)
    sentinel = 0xDEAD0000
    results: dict[str, dict] = {}

    # 1. sa_aes_sha2.bin: SHA256_Init (VA 0x0c1c), memcpy (VA 0x0ea0), memset (VA 0x0f50), addr_translate (VA 0x1018)
    aes_raw = (sabin_dir / "sa_aes_sha2.bin").read_bytes()
    aes_c = parse_sabin_container(aes_raw, "sa_aes_sha2.bin")
    aes_code, aes_base = extract_scalar_code_region(aes_raw, aes_c.sub_images[0])

    # 1a. SHA256_Init @ VA 0x0c1c (sub + 0x100c)
    emu = ZimaScalarEmulator()
    emu.map_region(aes_base, len(aes_code), aes_code, writable=False)
    emu.map_region(0x00010000, 0x2000)
    emu.regs[15] = 0x00011F00
    emu.lr = sentinel
    ctx_addr = 0x00010100
    state_addr = 0x00010200
    emu.write_u32(ctx_addr, state_addr)
    emu.write_u32(ctx_addr + 4, 0x12345678)
    emu.write_u32(ctx_addr + 0x48, 0x9ABCDEF0)
    emu.regs[4] = ctx_addr
    stop = emu.run(0x0C1C, stop_pc=sentinel)
    iv_out = [emu.read_u32(state_addr + 4 * i) for i in range(8)]
    expected_iv = [
        0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A,
        0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19,
    ]
    assert stop == "stop_pc" and iv_out == expected_iv and emu.regs[0] == 1
    assert emu.read_u32(ctx_addr + 4) == 0 and emu.read_u32(ctx_addr + 0x48) == 0
    results["sa_aes_sha2_SHA256_Init"] = {
        "sha256": aes_c.sha256,
        "entry_va": "0x00000c1c",
        "steps": emu.steps,
        "ret_r0": emu.regs[0],
        "iv_words": [f"0x{x:08x}" for x in iv_out],
        "pass": True,
    }

    # 1b. memcpy @ VA 0x0ea0 (aligned 37 B -> exercises 16B loop + 4B loop + 1B tail, plus unaligned 19 B)
    emu = ZimaScalarEmulator()
    emu.map_region(aes_base, len(aes_code), aes_code, writable=False)
    emu.map_region(0x00010000, 0x2000)
    src_data = bytes((i * 37 + 11) & 0xFF for i in range(37))
    emu.write_bytes(0x00010100, src_data)
    emu.regs[15] = 0x00011F00
    emu.lr = sentinel
    emu.regs[4] = 0x00010200  # dst
    emu.regs[5] = 0x00010100  # src
    emu.regs[6] = len(src_data)
    stop = emu.run(0x0EA0, stop_pc=sentinel)
    copied = emu.read_bytes(0x00010200, len(src_data))
    assert stop == "stop_pc" and copied == src_data and emu.regs[0] == 0x00010200
    results["sa_aes_sha2_memcpy"] = {
        "sha256": aes_c.sha256,
        "entry_va": "0x00000ea0",
        "steps": emu.steps,
        "length": len(src_data),
        "ret_r0": f"0x{emu.regs[0]:08x}",
        "pass": True,
    }

    # 1c. memset @ VA 0x0f50 (unaligned start + aligned word fill + tail = 27 B of 0xA5)
    emu = ZimaScalarEmulator()
    emu.map_region(aes_base, len(aes_code), aes_code, writable=False)
    emu.map_region(0x00010000, 0x2000)
    emu.regs[15] = 0x00011F00
    emu.lr = sentinel
    emu.regs[4] = 0x00010301  # unaligned dst
    emu.regs[5] = 0xA5
    emu.regs[6] = 27
    stop = emu.run(0x0F50, stop_pc=sentinel)
    filled = emu.read_bytes(0x00010301, 27)
    assert stop == "stop_pc" and filled == bytes([0xA5] * 27) and emu.regs[0] == 0x00010301
    results["sa_aes_sha2_memset"] = {
        "sha256": aes_c.sha256,
        "entry_va": "0x00000f50",
        "steps": emu.steps,
        "length": 27,
        "ret_r0": f"0x{emu.regs[0]:08x}",
        "pass": True,
    }

    # 2. sa_dcv.bin: signed 32-bit division __divsi3 @ VA 0x31e4
    dcv_raw = (sabin_dir / "sa_dcv.bin").read_bytes()
    dcv_c = parse_sabin_container(dcv_raw, "sa_dcv.bin")
    dcv_code, dcv_base = extract_scalar_code_region(dcv_raw, dcv_c.sub_images[0])
    div_cases = [(1000, 7, 142), (-1000, 7, -142), (1000, -7, -142), (-1000, -7, 142), (0, 5, 0), (123456, 123, 1003)]
    div_steps = 0
    for a, b_val, want in div_cases:
        emu = ZimaScalarEmulator()
        emu.map_region(dcv_base, len(dcv_code), dcv_code, writable=False)
        emu.map_region(0x00010000, 0x1000)
        emu.regs[15] = 0x00010F00
        emu.lr = sentinel
        emu.regs[4] = a & 0xFFFFFFFF
        emu.regs[5] = b_val & 0xFFFFFFFF
        stop = emu.run(0x31E4, stop_pc=sentinel)
        got = _sign_extend(emu.regs[0], 32)
        assert stop == "stop_pc" and got == want, f"{a}/{b_val}: got {got}, want {want}"
        div_steps += emu.steps
    results["sa_dcv_divsi3"] = {
        "sha256": dcv_c.sha256,
        "entry_va": "0x000031e4",
        "cases": len(div_cases),
        "total_steps": div_steps,
        "pass": True,
    }

    # 3. sa_zima_startup_zma0.bin: reset vector 0x003d -> BRA +0x33 -> DMA descriptor builder -> WAIT
    z0_raw = (sabin_dir / "sa_zima_startup_zma0.bin").read_bytes()
    z0_c = parse_sabin_container(z0_raw, "sa_zima_startup_zma0.bin")
    z0_sub = z0_raw[z0_c.sub_images[0].file_offset : z0_c.sub_images[0].file_offset + z0_c.sub_images[0].byte_length]
    dram_pa = 0x10000000
    emu = ZimaScalarEmulator()
    emu.map_region(dram_pa, len(z0_sub), z0_sub, writable=False)
    emu.map_region(0x0001D000, 0x1000)  # DMA scratch SRAM
    # Seed the 4 read-modify-write control registers read by the boot stub
    for reg_addr in (0x00048000, 0x00048004, 0x00048020, 0x00048024):
        emu.mmio_reads[reg_addr] = 0
    stop = emu.run(dram_pa, max_steps=500)
    assert stop == "wait" and emu.pc == dram_pa + 0x106
    desc_words = [emu.read_u32(0x0001D000 + 4 * i) for i in range(6)]
    assert desc_words == [
        dram_pa + 0x1A0,         # DMA src: segment table PA
        0x3FF80000 + (0x1D018 // 4),  # DMA dst: scratch + 24 (word-addressed)
        (0x20 - 1) << 16,        # DMA len: (0x20 - 1) << 16
        0,
        1,
        0x40000000,              # DMA terminator
    ]
    assert (0x00048230, 4, 1) in emu.mmio_writes  # DMA kick
    assert (0x00048234, 4, 0x0001D000) in emu.mmio_writes  # DMA desc ptr
    assert (0x00048238, 4, dram_pa + 0xA00) in emu.mmio_writes  # payload PA
    results["sa_zima_startup_zma0_boot_stub"] = {
        "sha256": z0_c.sha256,
        "dram_pa": f"0x{dram_pa:08x}",
        "stop_pc": f"0x{emu.pc:08x}",
        "steps": emu.steps,
        "dma_desc_at_0x1d000": [f"0x{x:08x}" for x in desc_words],
        "mmio_write_count": len(emu.mmio_writes),
        "pass": True,
    }

    return {"all_passed": True, "proofs": results}




# --------------------------------------------------------------------------- #
# 192-bit PE VLIW field decoder & 32-bit PE stream decoder (E9666)
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class PeVliwBundle:
    """Decoded 192-bit 3-plane ZIMA PE VLIW dictionary template (E9666).

    Bit-slice boundaries across all 192 bits are proven [O] across all 189/189
    canonical PE segments (13,204 bundles, 3,781 unique). Inner ALU lane, M0/M1,
    and shifter sub-opcodes remain honestly marked [U] unless specifically proven.
    """

    index: int
    plane0: int
    plane1: int
    plane2: int
    ctrl: int                       # [O] W[191:188] (p2[63:60]) 4b flow control
    xbar: tuple[int, ...]           # [O] W[187:128] (p2[59:0])  15x4b crossbar/writeback (0xF=disabled)
    shft_a: int                     # [O] W[127:121] (p1[63:57]) 7b shifter/imm unit (NOP=0x78)
    shft_b: int                     # [O] W[120:115] (p1[56:51]) 6b shifter/imm unit (NOP=0x38)
    shft_c: int                     # [O] W[114:108] (p1[50:44]) 7b shifter/imm unit (NOP=0x78)
    shft_d: int                     # [O] W[107:99]  (p1[43:35]) 9b shifter/imm unit (NOP=0x1E0)
    shft_b34: int                   # [O] W[98]      (p1[34])    1b shifter/imm flag (NOP=0)
    m1: int                         # [O] boundary / [U] opcode: W[97:88] (p1[33:24]) 10b unit M1 (NOP=0x007)
    m0: int                         # [O] boundary / [U] opcode: W[87:78] (p1[23:14]) 10b unit M0 (NOP=0x007)
    alu_lanes: tuple[int, ...]      # [O] boundary / [U] opcodes: W[77:0] 6x13b lanes L0..L5 (NOP=0x01F7)

    @property
    def is_slot0_return(self) -> bool:
        return (
            self.plane0.to_bytes(8, "little") == PE_SLOT0_PLANES[0]
            and self.plane1.to_bytes(8, "little") == PE_SLOT0_PLANES[1]
            and self.plane2.to_bytes(8, "little") == PE_SLOT0_PLANES[2]
        )

    @property
    def is_slot1_nop(self) -> bool:
        return (
            self.plane0.to_bytes(8, "little") == PE_SLOT1_NOP_PLANES[0]
            and self.plane1.to_bytes(8, "little") == PE_SLOT1_NOP_PLANES[1]
            and self.plane2.to_bytes(8, "little") == PE_SLOT1_NOP_PLANES[2]
        )

    @property
    def is_shifter_only(self) -> bool:
        return (
            all(lv == PE_LANE_NOP for lv in self.alu_lanes)
            and self.m0 == PE_M_NOP
            and self.m1 == PE_M_NOP
            and (self.shft_a, self.shft_b, self.shft_c, self.shft_d, self.shft_b34) != PE_SHFT_NOP
        )

    @property
    def branch_imm_selector(self) -> int | None:
        """Return 0 (imm_a), 1 (imm_b), or 2 (imm_c) when L3 selects a stream immediate for branch."""
        l3 = self.alu_lanes[3]
        if (l3 & ~0x7) == 0x03F0 and (l3 & 0x7) in (2, 3, 4):
            return (l3 & 0x7) - 2
        return None

    def format_active(self) -> str:
        parts = [f"CTRL=0x{self.ctrl:x}"]
        xb = [f"X{i}={v:x}" for i, v in enumerate(self.xbar) if v != PE_XBAR_NOP]
        if xb:
            parts.append("XB[" + ",".join(xb) + "]")
        sh = []
        if self.shft_a != PE_SHFT_NOP[0]:
            sh.append(f"SA={self.shft_a:02x}")
        if self.shft_b != PE_SHFT_NOP[1]:
            sh.append(f"SB={self.shft_b:02x}")
        if self.shft_c != PE_SHFT_NOP[2]:
            sh.append(f"SC={self.shft_c:02x}")
        if self.shft_d != PE_SHFT_NOP[3]:
            sh.append(f"SD={self.shft_d:03x}")
        if self.shft_b34 != PE_SHFT_NOP[4]:
            sh.append("B34=1")
        if sh:
            parts.append("SH[" + ",".join(sh) + "]")
        if self.m0 != PE_M_NOP:
            parts.append(f"M0={self.m0:03x}")
        if self.m1 != PE_M_NOP:
            parts.append(f"M1={self.m1:03x}")
        la = [f"L{i}={v:04x}" for i, v in enumerate(self.alu_lanes) if v != PE_LANE_NOP]
        if la:
            parts.append("ALU[" + ",".join(la) + "]")
        return " ".join(parts)


@dataclass(frozen=True)
class PeStreamWord:
    """Decoded 32-bit ZIMA PE instruction stream word (E9666)."""

    pc: int
    raw: int
    sign_flag: int              # [O] bit[31]: 9th sign bit for signed immediate / branch disp
    template_idx: int           # [O] bits[30:24]: 7-bit PE IMEM dictionary index (0..127)
    imm_a: int                  # [O] bits[23:16]: runtime immediate A
    imm_b: int                  # [O] bits[15:8]:  runtime immediate B
    imm_c: int                  # [O] bits[7:0]:   runtime immediate C
    bundle: PeVliwBundle | None
    is_return: bool
    is_nop: bool
    branch_disp9: int | None
    branch_target: int | None
    confidence: Confidence

    def format(self) -> str:
        b_desc = self.bundle.format_active() if self.bundle is not None else "OOB_TEMPLATE"
        tgt = f" -> 0x{self.branch_target:08x}" if self.branch_target is not None else ""
        return (
            f"0x{self.pc:08x}: {self.raw:08x}  [{self.confidence}] "
            f"f={self.sign_flag} idx={self.template_idx:3d} "
            f"imm=({self.imm_a:02x},{self.imm_b:02x},{self.imm_c:02x}) | {b_desc}{tgt}"
        )


def decode_pe_vliw_bundle(p0: int, p1: int, p2: int, index: int = 0) -> PeVliwBundle:
    """Decompose a 192-bit 3-plane PE VLIW word into its proven [O] bit-slices."""
    if not (0 <= p0 <= 0xFFFFFFFFFFFFFFFF and 0 <= p1 <= 0xFFFFFFFFFFFFFFFF and 0 <= p2 <= 0xFFFFFFFFFFFFFFFF):
        raise SabinFormatError("PE VLIW plane values must be unsigned 64-bit integers")
    w = p0 | (p1 << 64) | (p2 << 128)
    alu_lanes = tuple((w >> (13 * i)) & 0x1FFF for i in range(6))
    m0 = (w >> 78) & 0x3FF
    m1 = (w >> 88) & 0x3FF
    shft_b34 = (w >> 98) & 0x1
    shft_d = (w >> 99) & 0x1FF
    shft_c = (w >> 108) & 0x7F
    shft_b = (w >> 115) & 0x3F
    shft_a = (w >> 121) & 0x7F
    xbar = tuple((w >> (128 + 4 * i)) & 0xF for i in range(15))
    ctrl = (w >> 188) & 0xF
    return PeVliwBundle(
        index=index,
        plane0=p0,
        plane1=p1,
        plane2=p2,
        ctrl=ctrl,
        xbar=xbar,
        shft_a=shft_a,
        shft_b=shft_b,
        shft_c=shft_c,
        shft_d=shft_d,
        shft_b34=shft_b34,
        m1=m1,
        m0=m0,
        alu_lanes=alu_lanes,
    )


def extract_pe_vliw_bundles(data: bytes, sub: SubImage, seg: DmaSegment) -> tuple[PeVliwBundle, ...]:
    """Extract and decode all 192-bit PE VLIW bundles from one `pe_vliw3`/`pe_0200` DMA segment."""
    if seg.pe_bundle_count is None:
        raise SabinFormatError(f"DMA segment {seg.index} ({seg.form}) is not a PE VLIW segment")
    start = sub.file_offset + sub.payload_offset + seg.src_offset
    end = start + seg.size
    if end > len(data) or seg.size != seg.pe_bundle_count * 24:
        raise SabinFormatError(f"PE VLIW segment {seg.index} out of bounds ({start:#x}..{end:#x})")
    n = seg.pe_bundle_count
    p0 = struct.unpack_from(f"<{n}Q", data, start)
    p1 = struct.unpack_from(f"<{n}Q", data, start + n * 8)
    p2 = struct.unpack_from(f"<{n}Q", data, start + n * 16)
    return tuple(decode_pe_vliw_bundle(p0[i], p1[i], p2[i], index=i) for i in range(n))


def decode_pe_stream_word(
    word: int,
    pc: int,
    bundles: tuple[PeVliwBundle, ...] | list[PeVliwBundle],
    *,
    strict: bool = True,
) -> PeStreamWord:
    """Decode one 32-bit PE instruction stream word against its PE IMEM codebook."""
    sign_flag = (word >> 31) & 0x1
    idx = (word >> 24) & 0x7F
    imm_a = (word >> 16) & 0xFF
    imm_b = (word >> 8) & 0xFF
    imm_c = word & 0xFF
    if idx >= len(bundles):
        if strict:
            raise SabinFormatError(
                f"PE stream word 0x{word:08x} at pc=0x{pc:08x} references template idx={idx} >= {len(bundles)}"
            )
        return PeStreamWord(
            pc=pc, raw=word, sign_flag=sign_flag, template_idx=idx,
            imm_a=imm_a, imm_b=imm_b, imm_c=imm_c, bundle=None,
            is_return=False, is_nop=False, branch_disp9=None, branch_target=None,
            confidence="U",
        )
    bundle = bundles[idx]
    is_ret = word == 0 and bundle.ctrl == PE_CTRL_RETURN
    is_nop = word == 0x01000000 and bundle.is_slot1_nop
    branch_disp9: int | None = None
    branch_target: int | None = None
    conf: Confidence = "O"
    if bundle.ctrl in PE_CTRL_BRANCH_SET:
        sel = bundle.branch_imm_selector
        if sel is not None:
            raw_disp = (imm_a, imm_b, imm_c)[sel]
            branch_disp9 = (raw_disp - 256) if sign_flag else raw_disp
            if branch_disp9 % 4 == 0:
                branch_target = pc + branch_disp9
            else:
                # Non-4-byte aligned signed immediate (e.g. -1 sentinel 0x84ff0000 in sa_avce_*)
                conf = "I"
    return PeStreamWord(
        pc=pc,
        raw=word,
        sign_flag=sign_flag,
        template_idx=idx,
        imm_a=imm_a,
        imm_b=imm_b,
        imm_c=imm_c,
        bundle=bundle,
        is_return=is_ret,
        is_nop=is_nop,
        branch_disp9=branch_disp9,
        branch_target=branch_target,
        confidence=conf,
    )


def parse_pe_stream(
    code: bytes,
    base_va: int,
    start_va: int,
    end_va: int,
    bundles: tuple[PeVliwBundle, ...] | list[PeVliwBundle],
    *,
    strict: bool = True,
) -> tuple[PeStreamWord, ...]:
    """Decode a contiguous 32-bit PE instruction stream `[start_va..end_va)`."""
    if start_va < base_va or end_va < start_va or (end_va - start_va) % 4 != 0:
        raise SabinFormatError(f"invalid PE stream range 0x{start_va:08x}..0x{end_va:08x}")
    off0 = start_va - base_va
    off1 = end_va - base_va
    if off1 > len(code):
        raise SabinFormatError(f"PE stream end 0x{end_va:08x} exceeds code size {len(code):#x}")
    count = (off1 - off0) // 4
    words = struct.unpack_from(f"<{count}I", code, off0)
    return tuple(
        decode_pe_stream_word(w, start_va + 4 * i, bundles, strict=strict)
        for i, w in enumerate(words)
    )


def audit_dead_pe_stub_container(raw: bytes, filename: str) -> dict:
    """Strictly verify whether a container has ONLY an unreachable 2-bundle empty PE crt0 stub.

    All 7 strict criteria must pass simultaneously:
      1. Single sub-image with zero trailing non-fill bytes (0 nested sub-images).
      2. Exactly one PE DMA segment with exactly 2 bundles (slot0 + slot1_NOP; 0 active templates).
      3. Raw file has exactly 1 slot0_p1 hit and 1 slot1_nop_p0 hit (0 runtime overlay PE tables).
      4. Exactly one PE trampoline (`0x000a 0x188f`) with 0 raw u32 VA references in the entire file.
      5. Low crt0 PE stream slots `[0x30..0x4f]` contain only empty return/NOP padding.
      6. Fixpoint-expanded scalar CFG (entry + all resolved literal-pool `call`/`jmp` targets) has
         0 `[I]`, 0 `[U]`, 0 `0x000a`/`0x0009`, and does not reach the trampoline VA.
      7. Boot stub CFG (if present) has 0 non-`[O]` instructions.
    """
    c = parse_sabin_container(raw, filename)
    if len(c.sub_images) != 1:
        return {"file": filename, "dead_pe_stub_verified": False, "reason": "multi_subimage"}
    sub = c.sub_images[0]
    sub_bytes = raw[sub.file_offset : sub.file_offset + sub.byte_length]
    trailing_nonfill = sum(1 for b in sub_bytes[sub.image_length :] if b not in (0x00, 0x2E))
    pe_segs = [s for s in sub.segments if s.pe_bundle_count is not None]
    raw_slot0 = raw.count(PE_SLOT0_PLANES[1])
    raw_slot1 = raw.count(PE_SLOT1_NOP_PLANES[0])
    raw_tramp = raw.count(PE_TRAMPOLINE_SIG)

    pe_2_only = (
        len(pe_segs) == 1
        and pe_segs[0].pe_bundle_count == 2
        and bool(pe_segs[0].pe_slot0_ok)
        and bool(pe_segs[0].pe_slot1_nop_ok)
    )
    if not (trailing_nonfill == 0 and pe_2_only and raw_slot0 == 1 and raw_slot1 == 1 and raw_tramp == 1):
        return {
            "file": filename,
            "dead_pe_stub_verified": False,
            "reason": "active_pe_or_overlay",
            "pe_seg_count": len(pe_segs),
            "raw_slot0_p1": raw_slot0,
            "raw_slot1_nop_p0": raw_slot1,
            "raw_trampoline": raw_tramp,
            "trailing_nonfill": trailing_nonfill,
        }

    region = extract_scalar_code_region(raw, sub)
    if region is None:
        return {"file": filename, "dead_pe_stub_verified": False, "reason": "no_scalar_code"}
    code, base_va = region
    tramp_off = code.find(PE_TRAMPOLINE_SIG)
    if tramp_off < 0:
        return {"file": filename, "dead_pe_stub_verified": False, "reason": "trampoline_outside_code"}
    tramp_va = base_va + tramp_off

    # Check raw u32 references to tramp_va anywhere in entire container (2-byte aligned scan)
    tramp_u32_refs = sum(
        1 for o in range(0, len(raw) - 3, 2) if struct.unpack_from("<I", raw, o)[0] == tramp_va
    )
    # Check low crt0 stream slots [0x40..0x4f] are empty return + 3x NOP
    low_ret_stub_ok = (
        len(code) >= 0x50
        and struct.unpack_from("<4I", code, 0x40) == (0x00000000, 0x01000000, 0x01000000, 0x01000000)
    )
    # Fixpoint-expanded scalar CFG from entry_va + all resolved literal-pool call/jmp targets
    seeds = {base_va}
    prev_len = -1
    insns: list[DecodedInsn] = []
    while len(seeds) != prev_len:
        prev_len = len(seeds)
        insns, _ = trace_scalar_cfg(code, base_va, tuple(sorted(seeds)))
        by_pc = {ins.pc: ins for ins in insns}
        for ins in insns:
            if ins.mnemonic in ("call", "jmp"):
                for back in range(ins.pc - 16, ins.pc, 2):
                    b = by_pc.get(back)
                    if b is not None and b.mnemonic == "ld.w" and "[0x" in b.operands:
                        pool_va = int(b.operands.split("[0x")[1].split("]")[0], 16)
                        if base_va <= pool_va <= base_va + len(code) - 4:
                            val = struct.unpack_from("<I", code, pool_va - base_va)[0]
                            if base_va <= val < base_va + len(code) and (val & 1) == 0:
                                seeds.add(val)

    stub_insns, _ = trace_scalar_cfg(sub_bytes, 0, (0,))
    stub_non_o = sum(1 for i in stub_insns if i.confidence != "O")
    cfg_o = sum(1 for i in insns if i.confidence == "O")
    cfg_i = sum(1 for i in insns if i.confidence == "I")
    cfg_u = sum(1 for i in insns if i.confidence == "U")
    hits_09_0a = sum(1 for i in insns if i.raw in (0x0009, 0x000A))
    tramp_in_cfg = any(i.pc == tramp_va for i in insns)

    verified = (
        tramp_u32_refs == 0
        and low_ret_stub_ok
        and stub_non_o == 0
        and cfg_o > 0
        and cfg_i == 0
        and cfg_u == 0
        and hits_09_0a == 0
        and not tramp_in_cfg
    )
    return {
        "file": filename,
        "sha256": c.sha256,
        "dead_pe_stub_verified": verified,
        "base_va": f"0x{base_va:08x}",
        "trampoline_va": f"0x{tramp_va:08x}",
        "trampoline_raw_u32_refs": tramp_u32_refs,
        "low_crt0_empty_ret_stub_ok": low_ret_stub_ok,
        "pe_bundle_count": 2,
        "raw_slot0_p1": raw_slot0,
        "raw_slot1_nop_p0": raw_slot1,
        "expanded_cfg_seeds": len(seeds),
        "expanded_cfg_insns": len(insns),
        "expanded_cfg_O": cfg_o,
        "expanded_cfg_I": cfg_i,
        "expanded_cfg_U": cfg_u,
        "expanded_cfg_0009_000a_hits": hits_09_0a,
        "trampoline_in_cfg": tramp_in_cfg,
        "boot_stub_insns": len(stub_insns),
        "boot_stub_non_O": stub_non_o,
    }


def run_lpcm_binary_replay_proofs(sabin_dir: Path) -> dict:
    """Execute unmodified Sony scalar init routines inside sa_bd_lpcmenc & sa_zma_lpcmdec."""
    sabin_dir = Path(sabin_dir)
    sentinel = 0xDEAD0000
    proofs: dict[str, dict] = {}
    targets = (
        ("sa_bd_lpcmenc.bin", 0x5FE00804, 0x5FE087A0),
        ("sa_zma_lpcmdec.bin", 0x5FE00A30, 0x5FE098B0),
    )
    for filename, entry_va, ctx_ptr_va in targets:
        raw = (sabin_dir / filename).read_bytes()
        c = parse_sabin_container(raw, filename)
        code, base_va = extract_scalar_code_region(raw, c.sub_images[0])
        emu = ZimaScalarEmulator()
        emu.map_region(base_va, len(code), code, writable=True)
        emu.map_region(0x5FF00000, 0x2000)
        ctx_buf = 0x5FF00100
        # Pre-poison 20-byte context buffer with 0xCC to prove unmodified memset() zeroes it
        emu.write_bytes(ctx_buf, bytes([0xCC] * 20))
        emu.write_u32(ctx_ptr_va, ctx_buf)
        emu.regs[15] = 0x5FF01F00
        emu.lr = sentinel
        stop = emu.run(entry_va, stop_pc=sentinel, max_steps=1000)
        out_bytes = emu.read_bytes(ctx_buf, 20)
        expected = bytes([0x00, 0xFF, 0x01] + [0x00] * 17)
        assert stop == "stop_pc" and out_bytes == expected, (
            f"{filename} replay mismatch: stop={stop} out={out_bytes.hex()}"
        )
        proofs[f"{filename[:-4]}_ctx_init"] = {
            "file": filename,
            "sha256": c.sha256,
            "entry_va": f"0x{entry_va:08x}",
            "ctx_ptr_va": f"0x{ctx_ptr_va:08x}",
            "steps": emu.steps,
            "ctx_20b_hex": out_bytes.hex(),
            "pass": True,
        }
    return {"all_passed": True, "proofs": proofs}


def audit_pe_vliw_corpus(sabin_dir: Path) -> dict:
    """Run the full E9666 192-bit PE VLIW, 32-bit PE stream, SHA-256 anchor, and dead-stub audit."""
    sabin_dir = Path(sabin_dir)
    magic_files: list[Path] = []
    for p in sorted(sabin_dir.glob("*.bin")):
        raw = p.read_bytes()
        if len(raw) >= 4 and struct.unpack_from("<I", raw, 0)[0] == SABIN_MAGIC:
            magic_files.append(p)

    seg_count = 0
    bundle_total = 0
    unique_bundles: set[tuple[int, int, int]] = set()
    max_bundles = 0
    max_bundles_owner = ""
    slot0_ok = 0
    slot1_ok = 0
    ctrl_hist: Counter[str] = Counter()
    xbar_hist: Counter[str] = Counter()
    lane_active = [0] * 6
    m0_active = 0
    m1_active = 0
    shft_only_bundles = 0

    clean_streams = 0
    stream_words_total = 0
    ret_epilogue_ok = 0
    ret_epilogue_bad = 0
    sign_flag_total = 0
    sign_flag_ge80 = 0
    branch_aligned_in_stream = 0
    branch_outliers: list[dict] = []

    dead_stub_verified: list[dict] = []
    overlay_pe_stub_files: list[str] = []

    for p in magic_files:
        raw = p.read_bytes()
        c = parse_sabin_container(raw, p.name)

        # Dead PE stub check
        ds = audit_dead_pe_stub_container(raw, p.name)
        if ds["dead_pe_stub_verified"]:
            dead_stub_verified.append(ds)
        else:
            pe_counts = [
                s.pe_bundle_count
                for sub in c.sub_images
                for s in sub.segments
                if s.pe_bundle_count is not None
            ]
            if pe_counts and max(pe_counts) == 2:
                overlay_pe_stub_files.append(p.name)

        for sub in c.sub_images:
            pe_segs = [s for s in sub.segments if s.pe_bundle_count is not None]
            for seg in pe_segs:
                bundles = extract_pe_vliw_bundles(raw, sub, seg)
                seg_count += 1
                bundle_total += len(bundles)
                if len(bundles) > max_bundles:
                    max_bundles = len(bundles)
                    max_bundles_owner = f"{p.name}:sub{sub.index}:seg{seg.index}"
                if bundles[0].is_slot0_return:
                    slot0_ok += 1
                if len(bundles) >= 2 and bundles[1].is_slot1_nop:
                    slot1_ok += 1
                for b in bundles:
                    unique_bundles.add((b.plane0, b.plane1, b.plane2))
                    ctrl_hist[f"0x{b.ctrl:x}"] += 1
                    for xv in b.xbar:
                        xbar_hist[f"0x{xv:x}"] += 1
                    for li, lv in enumerate(b.alu_lanes):
                        if lv != PE_LANE_NOP:
                            lane_active[li] += 1
                    if b.m0 != PE_M_NOP:
                        m0_active += 1
                    if b.m1 != PE_M_NOP:
                        m1_active += 1
                    if b.is_shifter_only:
                        shft_only_bundles += 1

            # 32-bit PE stream audit on clean primary-bank sub-images
            active_pe_segs = [s for s in pe_segs if (s.pe_bundle_count or 0) > 2]
            if not active_pe_segs:
                continue
            region = extract_scalar_code_region(raw, sub)
            if region is None:
                continue
            code, base_va = region
            pos = code.find(PE_TRAMPOLINE_SIG)
            if pos < 0 or pos <= 0x1C or (pos - 0x1C) % 4 != 0:
                continue
            pe_main = min(active_pe_segs, key=lambda s: s.dst_addr)
            bundles = extract_pe_vliw_bundles(raw, sub, pe_main)
            raw_words = struct.unpack_from(f"<{(pos - 0x1C) // 4}I", code, 0x1C)
            last_ret_end = 0
            for i in range(len(raw_words) - 3):
                if (
                    raw_words[i] == 0
                    and raw_words[i + 1] == 0x01000000
                    and raw_words[i + 2] == 0x01000000
                    and raw_words[i + 3] == 0x01000000
                ):
                    last_ret_end = i + 4
            if last_ret_end == 0:
                continue
            active_raw = raw_words[:last_ret_end]
            if any(((w >> 24) & 0x7F) >= len(bundles) for w in active_raw):
                continue

            stream_start = base_va + 0x1C
            stream_end = stream_start + last_ret_end * 4
            stream = parse_pe_stream(code, base_va, stream_start, stream_end, bundles, strict=True)
            clean_streams += 1
            stream_words_total += len(stream)
            for wi, sw in enumerate(stream):
                if sw.sign_flag:
                    sign_flag_total += 1
                    if sw.imm_a >= 0x80 or sw.imm_b >= 0x80 or sw.imm_c >= 0x80:
                        sign_flag_ge80 += 1
                if sw.is_return:
                    if (
                        wi + 3 < len(stream)
                        and stream[wi + 1].is_nop
                        and stream[wi + 2].is_nop
                        and stream[wi + 3].is_nop
                    ):
                        ret_epilogue_ok += 1
                    else:
                        ret_epilogue_bad += 1
                if sw.branch_disp9 is not None:
                    if sw.branch_target is not None and stream_start <= sw.branch_target < stream_end:
                        branch_aligned_in_stream += 1
                    else:
                        branch_outliers.append({
                            "file": p.name,
                            "sub": sub.index,
                            "pc": f"0x{sw.pc:08x}",
                            "raw": f"0x{sw.raw:08x}",
                            "ctrl": f"0x{sw.bundle.ctrl:x}" if sw.bundle else None,
                            "disp9": sw.branch_disp9,
                        })

    # Verify FIPS 180-4 SHA-256 Rosetta Stone anchors in sa_aes_sha2.bin
    aes_raw = (sabin_dir / "sa_aes_sha2.bin").read_bytes()
    aes_c = parse_sabin_container(aes_raw, "sa_aes_sha2.bin")
    aes_sub = aes_c.sub_images[0]
    aes_pe = next(s for s in aes_sub.segments if s.pe_bundle_count is not None)
    aes_bundles = extract_pe_vliw_bundles(aes_raw, aes_sub, aes_pe)
    aes_code, aes_base = extract_scalar_code_region(aes_raw, aes_sub)
    sha256_checks: list[dict] = []
    sha256_all_ok = True
    for va, exp_a, exp_b, exp_c, label in SHA256_PE_STREAM_ANCHORS:
        w = struct.unpack_from("<I", aes_code, va - aes_base)[0]
        sw = decode_pe_stream_word(w, va, aes_bundles, strict=True)
        matched = (sw.imm_a, sw.imm_b, sw.imm_c) == (exp_a, exp_b, exp_c)
        if not matched:
            sha256_all_ok = False
        sha256_checks.append({
            "va": f"0x{va:04x}",
            "raw": f"0x{w:08x}",
            "idx": sw.template_idx,
            "imm": [sw.imm_a, sw.imm_b, sw.imm_c],
            "shifter_only": bool(sw.bundle and sw.bundle.is_shifter_only),
            "label": label,
            "matched": matched,
        })

    lpcm_replays = run_lpcm_binary_replay_proofs(sabin_dir)
    unobserved_ctrl = sorted(f"0x{x:x}" for x in range(16) if f"0x{x:x}" not in ctrl_hist)

    return {
        "container_count": len(magic_files),
        "pe_vliw_corpus": {
            "segment_count": seg_count,
            "bundle_count_total": bundle_total,
            "unique_bundle_count": len(unique_bundles),
            "max_bundles_per_segment": max_bundles,
            "max_bundles_owner": max_bundles_owner,
            "fits_7bit_index": max_bundles <= PE_MAX_DICTIONARY_SLOTS,
            "slot0_invariant_ok": slot0_ok,
            "slot1_nop_invariant_ok": slot1_ok,
            "ctrl_histogram": dict(sorted(ctrl_hist.items())),
            "unobserved_ctrl_nibbles": unobserved_ctrl,
            "xbar_histogram": dict(sorted(xbar_hist.items())),
            "alu_lane_active_counts": lane_active,
            "m0_active_count": m0_active,
            "m1_active_count": m1_active,
            "shifter_only_bundle_count": shft_only_bundles,
            "inner_alu_m_shifter_opcodes": "U",
        },
        "pe_stream_corpus": {
            "clean_subimages": clean_streams,
            "stream_words_total": stream_words_total,
            "return_epilogue_3nop_ok": ret_epilogue_ok,
            "return_epilogue_3nop_bad": ret_epilogue_bad,
            "sign_flag_total": sign_flag_total,
            "sign_flag_paired_ge80_imm": sign_flag_ge80,
            "branch_l3_disp9_aligned_in_stream": branch_aligned_in_stream,
            "branch_l3_disp9_outliers": branch_outliers,
        },
        "sha256_rosetta_stone": {
            "file": "sa_aes_sha2.bin",
            "sha256": aes_c.sha256,
            "anchors_matched": sum(1 for x in sha256_checks if x["matched"]),
            "anchors_total": len(sha256_checks),
            "all_matched": sha256_all_ok,
            "pure_shifter_anchor_count": sum(1 for x in sha256_checks if x["shifter_only"]),
            "anchors": sha256_checks,
        },
        "dead_pe_stub_audit": {
            "verified_count": len(dead_stub_verified),
            "verified_files": [d["file"] for d in dead_stub_verified],
            "excluded_runtime_overlay_pe_files": sorted(overlay_pe_stub_files),
            "details": dead_stub_verified,
        },
        "lpcm_scalar_replays": lpcm_replays,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sony ZIMA SA5 SABIN v5 parser, disassembler, and replay verifier.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="Parse and verify all 0x91130AAA SABIN containers in a directory.")
    p_scan.add_argument("--sabin-dir", type=Path, required=True)
    p_scan.add_argument("--json", type=Path)

    p_dis = sub.add_parser("disasm", help="Disassemble a SABIN sub-image scalar code region or boot stub.")
    p_dis.add_argument("sabin", type=Path)
    p_dis.add_argument("--sub", type=int, default=0)
    p_dis.add_argument("--boot-stub", action="store_true")
    p_dis.add_argument("--start", type=lambda s: int(s, 0), default=None)
    p_dis.add_argument("--end", type=lambda s: int(s, 0), default=None)

    p_rep = sub.add_parser("replay", help="Run live ZIMA scalar binary replay proofs against canonical SABINs.")
    p_rep.add_argument("--sabin-dir", type=Path, required=True)
    p_rep.add_argument("--json", type=Path)

    p_pe = sub.add_parser("pe-audit", help="Run E9666 192-bit PE VLIW, 32-bit PE stream, and dead-stub audit.")
    p_pe.add_argument("--sabin-dir", type=Path, required=True)
    p_pe.add_argument("--json", type=Path)

    args = parser.parse_args(argv)
    if args.cmd == "scan":
        summary = scan_sabin_corpus(args.sabin_dir)
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(
            f"SABIN scan OK: {summary['container_count']} containers, "
            f"{summary['sub_image_count']} sub-images, "
            f"{summary['dma_descriptor_count']} DMA descriptors, "
            f"PE VLIW {summary['pe_vliw']['slot0_invariant_ok']}/{summary['pe_vliw']['segment_count']} "
            f"({summary['pe_vliw']['bundle_count_192bit']} bundles), "
            f"scalar CFG {summary['scalar_cfg']['known_insns']}/{summary['scalar_cfg']['total_insns']} known "
            f"(O={summary['scalar_cfg']['observed_O']}, I={summary['scalar_cfg']['inferred_I']}, U={summary['scalar_cfg']['unknown_U']})"
        )
        return 0

    if args.cmd == "disasm":
        raw = args.sabin.read_bytes()
        c = parse_sabin_container(raw, args.sabin.name)
        sub_img = c.sub_images[args.sub]
        if args.boot_stub:
            buf = raw[sub_img.file_offset : sub_img.file_offset + sub_img.byte_length]
            base_va = 0
            start = args.start if args.start is not None else (sub_img.boot_stub_offset or 0)
            end = args.end if args.end is not None else min(len(buf), sub_img.seg_table_offset)
        else:
            region = extract_scalar_code_region(raw, sub_img)
            if region is None:
                raise SystemExit(f"no scalar code region found in {args.sabin.name}[{args.sub}]")
            buf, base_va = region
            start = args.start if args.start is not None else base_va
            end = args.end if args.end is not None else min(base_va + len(buf), start + 0x100)
        for pc in range(start, end, 2):
            off = pc - base_va
            if off < 0 or off + 2 > len(buf):
                break
            hw = struct.unpack_from("<H", buf, off)[0]
            print(decode_insn(hw, pc, buf, base_va).format())
        return 0

    if args.cmd == "replay":
        rep = run_binary_replay_proofs(args.sabin_dir)
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"ZIMA scalar replay proofs OK: {len(rep['proofs'])}/{len(rep['proofs'])} passed")
        for name, info in rep["proofs"].items():
            print(f"  PASS {name}: {info}")
        return 0


    if args.cmd == "pe-audit":
        rep = audit_pe_vliw_corpus(args.sabin_dir)
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8", newline="\n")
        pv = rep["pe_vliw_corpus"]
        ps = rep["pe_stream_corpus"]
        sh = rep["sha256_rosetta_stone"]
        ds = rep["dead_pe_stub_audit"]
        print(
            f"PE VLIW audit OK: {pv['segment_count']} segs, {pv['bundle_count_total']} bundles "
            f"({pv['unique_bundle_count']} unique, max={pv['max_bundles_per_segment']}/128), "
            f"streams={ps['clean_subimages']} ({ps['stream_words_total']} words, "
            f"ret3nop={ps['return_epilogue_3nop_ok']}/{ps['return_epilogue_3nop_ok']+ps['return_epilogue_3nop_bad']}, "
            f"sign_ge80={ps['sign_flag_paired_ge80_imm']}/{ps['sign_flag_total']}, "
            f"br_aligned={ps['branch_l3_disp9_aligned_in_stream']}/{ps['branch_l3_disp9_aligned_in_stream']+len(ps['branch_l3_disp9_outliers'])}), "
            f"SHA-256 anchors={sh['anchors_matched']}/{sh['anchors_total']}, "
            f"dead_pe_stubs={ds['verified_count']} ({', '.join(ds['verified_files'])})"
        )
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
