"""libmpr.so's still-playback buffer units: the size ladder at 0x8e79f4, for the E1600021 series of tests.

``StillReader`` calls 0x8e7c80 with a picture's size. 0x8e79f4 turns the size into a DMM unit, 0x8e7c80 stores the
unit in the reader object and requests it through 0x716538 -> 0x719174 -> 0x718db0, with mode 0x11. The ladder has 46
steps; the last value of each step is listed here.

``live()`` reads the grants logged in full-system QEMU while the camera's Folder View stepped through one JPEG padded to
a size inside each step (``docs/idtdmm-map/e1600021-live-still-ladder.json``).
"""
from __future__ import annotations

import io
import json
import struct
from pathlib import Path

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800

RECEIPT = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/e1600021-live-still-ladder.json"
LIB = "0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so"
SELECT, SELECT_END = 0x8E79F4, 0x8E7C80
MODE = 0x11
MIB = 0x100000

# unit -> largest size it is chosen for
LADDER = {0x1E7: 0x11000, 0x2F6: 0x20000, 0x1E8: 0x40000, 0x1E9: 0x80000, 0x1EA: MIB,
          **{0x1EB + k: (2 + k) * MIB for k in range(23)},
          **{0x2E3 + k: (25 + k) * MIB for k in range(12)},
          **{0x312 + k: (37 + k) * MIB for k in range(6)}}

# The selection's caller, the store and load of the unit, and the request.
KEYS = [(0x8E7CB0, "bl", "#0x8e79f4"), (0x8E7CB4, "mov", "r3, r0"), (0x8E7CCC, "str", "r3, [r4, #0x10]"),
        (0x8E7CF6, "ldr", "r0, [r4, #0x10]"), (0x8E7CFA, "bl", "#0x716538"), (0x71655C, "mov", "r0, r5"),
        (0x716560, "bl", "#0x719174"), (0x71919A, "strh", "r1, [r7]"), (0x7191A0, "movs", "r3, #0x11"),
        (0x7191A2, "str", "r6, [r7, #4]"), (0x7191A6, "strh", "r3, [r7, #0x16]"), (0x7191A8, "bl", "#0x718db0")]


def live() -> dict[int, tuple[int, int, int]]:
    """unit -> (picture size, number of extents, size of each extent)"""
    rows = json.loads(RECEIPT.read_text(encoding="utf-8"))["units"]
    return {int(u, 16): (int(r["picture"], 16), r["extents"], int(r["extent_size"], 16)) for u, r in rows.items()}


def text(addr: int, size: int) -> bytes:
    from elftools.elf.elffile import ELFFile

    raw = (s2d._find_extracted_tar_root() / LIB).read_bytes()
    for seg in ELFFile(io.BytesIO(raw)).iter_segments():
        if seg["p_type"] == "PT_LOAD" and seg["p_vaddr"] <= addr < seg["p_vaddr"] + seg["p_filesz"]:
            at = addr - seg["p_vaddr"] + seg["p_offset"]
            return raw[at:at + size]
    raise AssertionError(hex(addr))


def disassemble(addr: int) -> tuple[str, str]:
    from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

    insn = next(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(text(addr, 4), addr))
    return insn.mnemonic, insn.op_str


class Selector:
    """Runs Sony's own size-to-unit function."""

    def __init__(self) -> None:
        from unicorn import UC_ARCH_ARM, UC_MODE_THUMB, Uc

        self.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.mu.mem_map(SELECT & ~0xFFF, 0x1000)
        self.mu.mem_map(0x20000000, 0x10000)
        self.mu.mem_write(SELECT, text(SELECT, SELECT_END - SELECT))

    def unit(self, size: int) -> int:
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_SP

        for reg, value in ((UC_ARM_REG_R0, size), (UC_ARM_REG_SP, 0x20008000), (UC_ARM_REG_LR, 0x20000001)):
            self.mu.reg_write(reg, value)
        self.mu.emu_start(SELECT | 1, 0x20000000, count=300)
        return self.mu.reg_read(UC_ARM_REG_R0)


def grant(unit: int) -> dict:
    """The original dmm.ko's answer to libmpr's message (message-equivalent, E2800), on a fresh VM."""
    run = e2800._send(unit, {0x8: ("<I", 0), 0xC: ("<I", 0xFFFFFFFF), 0x14: ("<H", 0), 0x16: ("<H", MODE)})
    return {**run, "total": sum(size for _pa, size in run["extents"])}
