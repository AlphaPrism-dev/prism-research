"""Helpers for the D1B register page and channel 51 tests (E1600025): static access map and a leaf runner.

The original ILCE-6400 2.00 ``av-cam.bin`` is loaded at its link address. Nothing in it is changed. The two register
pages are plain memory, so a read returns what was written (the assumption named in E0796).
"""
from __future__ import annotations

import re
import struct

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d

BASE = 0x635C6000
AVCAM_SHA256 = "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
PAGE_LO, PAGE_HI = 0xF3030000, 0xF303FFFF
STOP, STACK, SCRATCH = 0x70000000, 0x70100000, 0x70200000
_REGS = [f"r{i}" for i in range(8)] + ["r8", "sb", "sl", "fp", "ip", "sp", "lr", "pc"]


def load() -> bytes | None:
    root = s2d._find_extracted_tar_root()
    return None if root is None else (root / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin").read_bytes()


def literal_sites(img: bytes) -> list[tuple[int, int, int]]:
    """(address, register, value) of every PC-relative Thumb load of a word inside the page."""
    out = []
    for off in range(0, len(img) - 3, 4):
        value = struct.unpack_from("<I", img, off)[0]
        if not PAGE_LO <= value <= PAGE_HI:
            continue
        for at in range(max(0, off - 4096), off, 2):
            half = struct.unpack_from("<H", img, at)[0]
            pc = (at + 4) & ~3
            if half & 0xF800 == 0x4800 and pc + (half & 0xFF) * 4 == off:
                out.append((BASE + at, half >> 8 & 7, value))
            elif half == 0xF8DF:
                low = struct.unpack_from("<H", img, at + 2)[0]
                if pc + (low & 0xFFF) == off:
                    out.append((BASE + at, low >> 12, value))
    return out


def access_map(img: bytes) -> dict[int, dict[str, list[int]]]:
    """register -> {"R": [pcs], "W": [pcs]}, following each loaded address forward to the end of its basic block."""
    import capstone

    cs = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    found: dict[int, dict[str, set[int]]] = {}
    for at, reg, value in literal_sites(img):
        live = {_REGS[reg]: value}
        for ins in cs.disasm(img[at - BASE:at - BASE + 160], at):
            if ins.address == at:
                continue
            name, ops = ins.mnemonic, [x.strip() for x in ins.op_str.split(",")]
            access = re.match(r"(ldr|str)(?:b|h|sb|sh|d)?(?:\.w)?$", name)
            mem = re.search(r"\[(\w+)(?:, #(-?0x[0-9a-f]+|-?\d+))?\]", ins.op_str)
            if access and mem and mem[1] in live:
                addr = live[mem[1]] + int(mem[2] or "0", 0)
                if PAGE_LO <= addr <= PAGE_HI:
                    found.setdefault(addr, {}).setdefault("RW"[access[1] == "str"], set()).add(ins.address)
            if name in ("add.w", "adds", "add", "addw", "sub.w", "subs") and ops[-1].startswith("#") and ops[-2] in live:
                step = int(ops[-1][1:], 0)
                live[ops[0]] = live[ops[-2]] + (-step if name.startswith("sub") else step)
            elif name in ("mov", "movs", "mov.w") and ops[1] in live:
                live[ops[0]] = live[ops[1]]
            elif not name.startswith(("str", "cmp", "tst", "stm", "b", "cb", "push", "it")):
                live.pop(ops[0], None)
            if name in ("bl", "blx"):
                for x in ("r0", "r1", "r2", "r3", "ip", "lr"):
                    live.pop(x, None)
            if name in ("b", "bx", "b.w") or name.startswith("pop") and "pc" in ins.op_str or not live:
                break
    return {k: {d: sorted(p) for d, p in sorted(v.items())} for k, v in sorted(found.items())}


class Leaf:
    """Runs one original function and records its register accesses in order."""

    def __init__(self, img: bytes) -> None:
        from unicorn import UC_ARCH_ARM, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MODE_THUMB, Uc
        from unicorn.arm_const import UC_CPU_ARM_CORTEX_A9

        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)
        size = (len(img) + 0xFFF & ~0xFFF) + 0x1000000          # the image, then its zeroed data
        self.uc.mem_map(BASE & ~0xFFF, size)
        self.uc.mem_write(BASE, img)
        self.uc.mem_map(STOP, 0x300000)
        self.log: list[tuple[str, int, int]] = []
        for lo in (0xF3030000, 0xF3440000):
            self.uc.mem_map(lo, 0x10000)
            self.uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _a, at, _s, v, _d: self.log.append(("W", at, v & 0xFFFFFFFF)),
                             begin=lo, end=lo + 0xFFFF)
            self.uc.hook_add(UC_HOOK_MEM_READ, lambda u, _a, at, _s, _v, _d: self.log.append(
                ("R", at, struct.unpack("<I", u.mem_read(at, 4))[0])), begin=lo, end=lo + 0xFFFF)

    def poke(self, at: int, *words: int) -> None:
        self.uc.mem_write(at, struct.pack(f"<{len(words)}I", *words))

    def peek(self, at: int, count: int) -> list[int]:
        return list(struct.unpack(f"<{count}I", self.uc.mem_read(at, 4 * count)))

    def call(self, fn: int, *args: int) -> int:
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

        self.log.clear()
        for i, value in enumerate(args):
            self.uc.reg_write(UC_ARM_REG_R0 + i, value)
        self.uc.reg_write(UC_ARM_REG_SP, STACK)
        self.uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        self.uc.emu_start(fn | 1, STOP, count=200000)
        assert self.uc.reg_read(UC_ARM_REG_PC) == STOP, hex(self.uc.reg_read(UC_ARM_REG_PC))
        return self.uc.reg_read(UC_ARM_REG_R0)
