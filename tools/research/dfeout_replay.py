"""Cold ILCE-6400 v2.00 DFE guest for bounded, offline producer/consumer replays.

Python harness glue reuses the repository's ELF relocator, kernel symbol decoder
and Unicorn ARM/Thumb bindings. See E1500001 for the fixtures and limits.
"""
from __future__ import annotations

import hashlib
import struct
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research import avcam_linked_v2_specs as linked
from tools.research.avcam_image import ORIL_BASE, parse_header
from tools.research.decode_kernel_kallsyms import decode

DEFAULT_DEV = PROJECT_ROOT / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev"
FILES = {
    "nflasha3_unpacked/av-cam.bin": (16_674_456, linked.AVCAM_SHA256),
    "nflasha3_unpacked/vmlinux.bin": (
        4_085_888, "12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707"),
    "nflasha15_unpacked/kmod/osal_uipc.ko": (38_940, linked.OSAL_UIPC_SHA256),
    "nflasha15_unpacked/kmod/liro.ko": (65_276, linked.LIRO_KO_SHA256),
}
KERNEL_SYMBOLS = {
    "__kmalloc": 0x601B0A54, "memset": 0x60259220,
    "_raw_spin_lock_irqsave": 0x603C6F90, "_raw_spin_unlock_irqrestore": 0x603C6C5C,
}
RETURN = 0x00A00000
STACK = 0x201C00
IRQ_STACK = 0x20E800
AFTER_TRIGGER = 0x6378B47C
REGS = tuple(getattr(arm, f"UC_ARM_REG_R{i}") for i in range(13))
RW = uc.UC_PROT_READ | uc.UC_PROT_WRITE
RX = uc.UC_PROT_READ | uc.UC_PROT_EXEC


class ReplayError(RuntimeError):
    """The input, machine boundary or predicted observation did not match."""


def check(label: str, actual, expected) -> None:
    if actual != expected:
        raise ReplayError(f"{label}: expected {expected!r}, observed {actual!r}")


def pinned(path: Path, size: int, digest: str) -> bytes:
    if not path.is_file():
        raise ReplayError(f"Missing regular file {path}")
    check(f"{path} size", path.stat().st_size, size)
    data = path.read_bytes()
    check(f"{path} SHA-256", hashlib.sha256(data).hexdigest(), digest)
    return data


@dataclass(frozen=True)
class Inputs:
    image: bytes
    kernel: bytes
    osal: bytes
    liro: bytes


def ensure_ready(dev: Path = DEFAULT_DEV) -> Inputs:
    """Check all four original files before constructing any guest."""
    files = []
    for name, pin in FILES.items():
        path = dev / name
        if not path.is_file():
            raise ReplayError(
                f"Missing ILCE-6400 v2.00 input {path}. Point --dev to the existing "
                "0700_part_image/dev directory or prepare the updater as in E1500001 "
                "with python -m tools.research.unpack_firmware Update_ILCE6400V200.exe"
            )
        files.append(pinned(path, *pin))
    inputs = Inputs(*files)
    header = parse_header(inputs.image)
    check("ORIL", (header.base, header.version), (ORIL_BASE, 4))
    matches = [(s["name"], s["address"]) for s in decode(inputs.kernel)["symbols"]
               if s["name"] in KERNEL_SYMBOLS]
    check("unique kernel imports", sorted(matches), sorted(KERNEL_SYMBOLS.items()))
    return inputs


class Access(NamedTuple):
    pc: int
    operation: int
    address: int
    width: int
    value: int


class Visit(NamedTuple):
    pc: int
    lr: int
    r0: int
    r1: int
    r2: int
    r3: int


@dataclass
class Trace:
    io: list[Access] = field(default_factory=list)
    calls: list[Visit] = field(default_factory=list)
    logs: list[tuple[int, bytes]] = field(default_factory=list)
    message_returns: Counter[int] = field(default_factory=Counter)
    irq_count: int = 0
    result: int = 0

    def at(self, pc: int) -> list[Visit]:
        return [v for v in self.calls if v.pc == pc]

    def stores(self, address: int) -> list[int]:
        return [a.value for a in self.io if a.operation == uc.UC_MEM_WRITE and a.address == address]


class Guest:
    """Run original code only. Unknown imports and other device pages are unmapped."""

    def __init__(self, inputs: Inputs, watch: tuple[int, ...]):
        m = self.vm = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        m.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        self.trace = Trace()
        self._resume = False
        self._fault = ""
        self._format: int | None = None
        m.mem_map(ORIL_BASE, linked.CODE_END - ORIL_BASE, RX)
        m.mem_map(linked.CODE_END, 0x64A00000 - linked.CODE_END, RW)
        m.mem_write(ORIL_BASE, inputs.image)
        # ORIL's initialized RW copy, also used by E4006.
        src = 0x645ACF00 - ORIL_BASE
        m.mem_write(0x644D3380, inputs.image[src:src + 0xCEE64])
        m.mem_map(0x60100000, 0x300000, RX)
        m.mem_map(0x60400000, 0x300000, RW)
        m.mem_write(0x60108000, inputs.kernel)
        self._link(inputs)
        for start, size in (
            (0x200000, 0x40000), (0x880000, 0x20000), (0x900000, 0x30000),
            (0xF2A00000, 0x1000), (0xF3000000, 0x1000), (0xF3100000, 0x1000),
            (0xF3120000, 0x4000), (0xF3402000, 0x1000), (0xFC000000, 0x100000),
        ):
            m.mem_map(start, size, RW)
        m.mem_map(RETURN, 0x1000, RX)
        self._task_and_slab()
        m.hook_add(uc.UC_HOOK_MEM_INVALID, self._invalid)
        m.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self._io,
                   begin=0xF0000000, end=0xFFFFFFFF)
        for pc in set(watch) | {AFTER_TRIGGER, 0x6393FF0C, 0x6393FF30, 0x635DD4BE}:
            m.hook_add(uc.UC_HOOK_CODE, self._observe, begin=pc, end=pc)

    def _link(self, inputs: Inputs) -> None:
        # Keep R_ARM_CALL within range of the original kernel text. The common
        # relocator assigns unresolved imports to 0x61100000+, which stays unmapped.
        known = KERNEL_SYMBOLS.copy()
        unresolved = {}
        self._names: dict[int, str] = {}
        for raw, base, text_size in ((inputs.osal, 0x61000000, 0x6000), (inputs.liro, 0x61020000, 0x9000)):
            self.vm.mem_map(base, 0x10000, RW)
            symbols, sections, elf = linked.LinkedHarnessV2._load_ko(
                self.vm, raw, base, 0x61100000, unresolved, self._names, known)
            self.vm.mem_protect(base, text_size, RX)
            known.update(symbols)
        table = sections[elf.get_section_index(".init.data")]
        check("LIRO service table size", elf.get_section_by_name(".init.data")["sh_size"], 209 * 4)
        check("LIRO allocator", self.word(table + 0x188), known["liro_malloc"])
        check("LIRO logger allocation", self.word(table + 0x1CC), known["osal_valloc_msg_wait"])
        self.vm.mem_write(0x635C60D8, bytes(self.vm.mem_read(table, 209 * 4)))

    def _task_and_slab(self) -> None:
        # E4006 task fields and E8130 uncontended CPU-0 slab, without its alias.
        self.put(0x200008, 0x5F000000, 0x220000)
        self.put(0x220008, 0x200000)
        self.put(0x220104, 0x101)
        self.put(0x230018, 1)
        self.put(0x23003C, 0x23003C, 0x23003C)
        self.vm.reg_write(arm.UC_ARM_REG_C13_C0_3, 0x230000)
        self.vm.reg_write(arm.UC_ARM_REG_C1_C0_2, 0xF00000)
        self.vm.reg_write(arm.UC_ARM_REG_FPEXC, 0x40000000)
        check("slab class", self.word(0x604DFA1C), 32)
        self.put(0x604DFA20, 0x901000)
        self.put(0x901000, 0x900000)
        self.put(0x90101C, 32)
        self.put(0x900000, 100)
        self.put(0x90002C, *(0x920000 + 32 * i for i in range(100)))
        self.put(0x604B99D8, 0x220000, 1)

    def word(self, address: int, size: int = 4) -> int:
        return int.from_bytes(self.vm.mem_read(address, size), "little")

    def put(self, address: int, *values: int) -> None:
        self.vm.mem_write(address, struct.pack(f"<{len(values)}I", *values))

    def byte(self, address: int, value: int) -> None:
        self.vm.mem_write(address, bytes([value]))

    def _invalid(self, _m, kind, address, width, _value, _data):
        self._fault = f"access {kind} at {address:#x}/{width} {self._names.get(address, '')}"
        return False

    def _io(self, m, op, address, width, value, _data):
        if op == uc.UC_MEM_READ:
            value = self.word(address, width)
        self.trace.io.append(Access(m.reg_read(arm.UC_ARM_REG_PC), op, address, width, value))

    def _observe(self, m, pc, _width, _data):
        if pc == AFTER_TRIGGER and self._resume:
            self._resume = False
            return
        r0 = m.reg_read(REGS[0])
        if pc == 0x635DD4BE:
            self.trace.message_returns[r0] += 1
        elif pc == 0x6393FF0C:
            self._format = r0
        elif pc == 0x6393FF30:
            if self._format is None:
                raise ReplayError("formatting returned without a logger entry")
            text = bytes(m.mem_read(m.reg_read(arm.UC_ARM_REG_SP), 129)).split(b"\0", 1)[0]
            self.trace.logs.append((self._format, text))
            self._format = None
        else:
            self.trace.calls.append(Visit(pc, m.reg_read(arm.UC_ARM_REG_LR),
                                          *(m.reg_read(r) for r in REGS[:4])))
            if pc == AFTER_TRIGGER and r0 == 2:
                m.emu_stop()

    def _enter(self, pc: int, stop: int, budget: int) -> int:
        try:
            self.vm.emu_start(pc | 1, stop, count=budget)
        except uc.UcError as exc:
            here = self.vm.reg_read(arm.UC_ARM_REG_PC)
            raise ReplayError(f"{pc:#x} fault at {here:#x}: {exc} {self._fault}") from exc
        return self.vm.reg_read(arm.UC_ARM_REG_PC)

    def _interrupt(self) -> None:
        # E8157 pending vector 0. Only CPU state is restored after the real ISR.
        m = self.vm
        saved = m.context_save()
        self.put(0xFC01FF00, 0)
        for reg, value in zip(REGS, (136, 0x6377DC09, 1, 0x5F4EB580)):
            m.reg_write(reg, value)
        m.reg_write(arm.UC_ARM_REG_SP, IRQ_STACK)
        m.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        check("IRQ 136 return", self._enter(0x6377DC08, RETURN, 100_000), RETURN)
        check("IRQ stack", m.reg_read(arm.UC_ARM_REG_SP), IRQ_STACK)
        m.context_restore(saved)
        self.trace.irq_count += 1

    def run(self, pc: int, *args: int, stop: int = RETURN, registers: dict[int, int] | None = None,
            p2s: bool = False) -> Trace:
        """A function through its return, or an explicitly delimited Thumb interval."""
        self.trace = Trace()
        m = self.vm
        if len(args) > 4:
            self.put(STACK, *args[4:])
        for i in range(4):
            m.reg_write(REGS[i], args[i] if i < len(args) else 0)
        for i, value in (registers or {}).items():
            m.reg_write(REGS[i], value)
        m.reg_write(arm.UC_ARM_REG_SP, STACK)
        m.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        saved = [m.reg_read(r) for r in REGS[4:12]]
        if stop != RETURN:
            # A previous call may already have translated straight through a
            # newly requested interior stop (notably 0x63d1fc74 on the repeat).
            m.ctl_flush_tb()
        end = self._enter(pc, stop, 2_000_000)
        while end == AFTER_TRIGGER and p2s and self.trace.irq_count < 4:
            check("P2S kind before interrupt", m.reg_read(REGS[0]), 2)
            self._interrupt()
            self._resume = True
            end = self._enter(AFTER_TRIGGER, stop, 2_000_000)
        check(f"{pc:#x} stop PC", hex(end), hex(stop))
        if stop == RETURN:
            check(f"{pc:#x} stack", m.reg_read(arm.UC_ARM_REG_SP), STACK)
            check(f"{pc:#x} saved registers", [m.reg_read(r) for r in REGS[4:12]], saved)
        check("unfinished logger call", self._format, None)
        check("restored allocator nesting", self.word(0x604B99DC), 1)
        self.trace.result = m.reg_read(REGS[0])
        return self.trace
