"""Replay the ILCE-6400 v2.00 XAVC S audio stop request (E1300022).

Python connects the existing avcam_leaf_specs image gate to Unicorn's ARM hooks.
Only the updater image and event counts are required. The caller objects are
fixtures. No service responses or predicted sample positions enter the guest.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
import struct
import sys
from typing import NamedTuple

import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research import avcam_leaf_specs as stock

DEFAULT_IMAGE = (PROJECT_ROOT / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked"
                 / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin")
DEFAULT_COUNTS = (1, 2, 5, 6, 59, 60, 89, 90, 299, 300, 329, 330, 1770, 1800, 1830, 1860, 1890)

# Private, non-executable caller objects and disjoint producer / consumer stacks.
INPUT, CODEC, TASK = 0x20000000, 0x20010000, 0x20020000
YC, AUDIO = INPUT + 8, INPUT + 0x1838
INPUT_IF, ACTIVE = INPUT + 0x4000, INPUT + 0x4100
TIMING, PARAMS = INPUT + 0x5000, INPUT + 0x6000
ENCODER, OUTER, SYSTEM = CODEC + 0x408, CODEC + 0x7000, CODEC + 0x7100
CONTROL, STATE, RESOURCE_IF = TASK + 0xC0, TASK + 0x1000, TASK + 0x1400
DRIVER, MODULE, SHARED = CONTROL + 0x14, CONTROL + 0x1A0, TASK + 0x2000
SENDER, VIDEO_QUEUE, AUDIO_QUEUE = 0x5700F9, 0x6800F3, 0x68015F
STACK, RETURN = 0x21000000, 0x22000000
TICK_RESULT, APPEND_RESULT = 0x63C3BB5A, 0x63D5F43A
SEND, NOTIFY = 0x63A93972, 0x639D725E  # Before OS allocation and SA notification


class Observation(NamedTuple):
    events: int
    ticks_90k: int
    prior_codec: int
    stop_sample: int
    command_id: int
    command_bytes: int


def ensure_ready(image: Path = DEFAULT_IMAGE) -> bytes:
    if not image.is_file():
        raise FileNotFoundError(
            f"Missing ILCE-6400 v2.00 av-cam.bin at {image}. Run "
            "'python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe' "
            f"and use {DEFAULT_IMAGE}."
        )
    if image.stat().st_size != stock.IMAGE_SIZE:
        raise ValueError(f"{image} must contain exactly {stock.IMAGE_SIZE} bytes")
    if uc.__version__ != "2.1.4":
        raise RuntimeError("Install Unicorn 2.1.4 with 'python -m pip install -r requirements.txt'.")
    try:
        return stock.load_image(image)
    except SystemExit as exc:
        raise ValueError(str(exc)) from exc


def _check(actual, expected, label: str) -> None:
    if actual != expected:
        raise ValueError(f"{label}: got {actual}, expected {expected}")


def _verify(row: Observation) -> None:
    """Compare only after the guest has built and copied the command."""
    prior_ticks = (row.events - 1) * 90_000 * 1001 // 60_000
    _check(row.ticks_90k, row.events * 90_000 * 1001 // 60_000, "90 kHz conversion")
    _check(row.prior_codec, prior_ticks * 48_000 // 90_000, "previous codec position")
    _check(row.stop_sample, row.ticks_90k * 48_000 // 90_000, "48 kHz conversion")
    _check((row.command_id, row.command_bytes), (0x43, 16), "SA command")


class _Replay:
    """One read-only ORIL mapping with fresh private memory for each count."""

    def __init__(self, image: Path):
        data = ensure_ready(image)
        vm = self.vm = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        vm.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        vm.mem_map(stock.BASE, (len(data) + 4095) & ~4095, uc.UC_PROT_READ)
        vm.mem_write(stock.BASE, data)
        vm.mem_protect(stock.BASE, 0x63DD6000 - stock.BASE, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        # Initialized logger fixture in BSS. Leave diagnostic levels at their quiet image values.
        vm.mem_write(0x64386FAC, struct.pack("<I", 1))
        for addr, length in ((INPUT, 0x23000), (STACK, 0x10000)):
            vm.mem_map(addr, length, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        self.initial = vm.context_save()
        self.ticks: list[int] = []
        self.appends: list[int] = []
        for pc in (TICK_RESULT, APPEND_RESULT, SEND):
            vm.hook_add(uc.UC_HOOK_CODE, self.observe, begin=pc, end=pc)

    def observe(self, cpu, pc, size, user_data):
        if pc == SEND:
            cpu.emu_stop()  # An early request must also end the call.
        elif pc == APPEND_RESULT:
            self.appends.append(cpu.reg_read(arm.UC_ARM_REG_R0))
        else:
            self.ticks.append(cpu.reg_read(arm.UC_ARM_REG_R0) | (cpu.reg_read(arm.UC_ARM_REG_R1) << 32))

    def call(self, pc, end, *regs, sp=STACK + 0xF000):
        vm = self.vm
        vm.context_restore(self.initial)
        vm.reg_write(arm.UC_ARM_REG_SP, sp)
        vm.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        for i, value in enumerate(regs):
            vm.reg_write(arm.UC_ARM_REG_R0 + i, value)
        vm.emu_start(pc | 1, end, count=12_000)
        _check(vm.reg_read(arm.UC_ARM_REG_PC), end, f"exit from {pc:#x}")
        if end not in (SEND, NOTIFY):
            _check(vm.reg_read(arm.UC_ARM_REG_SP), sp, "balanced stack")

    def word(self, addr, length=4):
        return int.from_bytes(self.vm.mem_read(addr, length), "little")

    def prepare(self, n: int) -> None:
        vm = self.vm
        self.ticks.clear()
        self.appends.clear()
        vm.mem_write(INPUT, bytes(0x23000))
        vm.mem_write(STACK, b"\xa7" * 0x10000)
        # Constructor suffix initializes the rates, PTS bases and counters.
        self.call(0x63C3BF80, 0x63C3BFD8, INPUT_IF, 0, 0, 0, AUDIO, 0, 1)
        _check((self.word(AUDIO + 0x50), self.word(AUDIO + 0xB8)), (5, 48_000), "profile")
        _check(self.word(AUDIO + 0x20, 16), 0, "initial PTS bases")
        vm.mem_write(YC + 0x435, b"\x01")
        vm.mem_write(PARAMS, struct.pack("<Q", n))
        for addr, value in (
            # Channel zero, progressive mode, ACTIVE input (4).
            (TIMING + 4, OUTER), (TIMING + 12, CODEC), (TIMING + 16, INPUT),
            (INPUT + 4, OUTER), (INPUT + 0x2598, CODEC), (YC + 8, AUDIO),
            (AUDIO + 8, CODEC), (AUDIO + 0x54, 1), (INPUT_IF, ACTIVE), (ACTIVE, AUDIO), (ACTIVE + 4, 4),
            # Sender and destinations, ENCODING controller (5), idle driver (2).
            (CODEC + 8, OUTER), (ENCODER, OUTER), (OUTER, SYSTEM), (SYSTEM + 8, SENDER),
            (SYSTEM + 0x1C, VIDEO_QUEUE), (ENCODER + 0x63DC, AUDIO_QUEUE),
            (CONTROL + 8, RESOURCE_IF), (RESOURCE_IF, STATE), (STATE, CONTROL), (STATE + 4, 5),
            (MODULE + 4, DRIVER), (DRIVER + 8, SHARED), (DRIVER + 12, 2),
        ):
            vm.mem_write(addr, struct.pack("<I", value))
        # A partial append must not inherit a zero high word from blank scratch.
        vm.mem_write(DRIVER + 0x30, b"\xa5" * 16)
        vm.mem_write(SHARED + 0x100, b"\xa5" * 0x100)
        self.call(0x63D5D5B6, RETURN, SHARED + 0x100)
        _check(vm.mem_read(SHARED + 0x100, 0x100) == bytes(0x100), True, "shared initialization")

    def envelope(self, queue, kind):
        vm = self.vm
        _check((vm.reg_read(arm.UC_ARM_REG_R0), vm.reg_read(arm.UC_ARM_REG_R2)), (queue, 44), "send")
        obj = vm.reg_read(arm.UC_ARM_REG_R4)
        _check(self.word(obj + 4), 1, "message count")
        _check((self.word(obj + 12), self.word(obj + 16)), (SENDER, SENDER), "sender")
        record = obj + 0x24
        _check(struct.unpack("<4HI", vm.mem_read(record, 12)), (0x2103, kind, 24, 0, 0), "record")
        return obj, self.word(record + 16, 8)

    def measure(self, n: int) -> Observation:
        self.prepare(n)
        self.call(0x6369FFCC, SEND, TIMING, PARAMS)
        _, video = self.envelope(VIDEO_QUEUE, 0x10B)
        _check((self.word(YC + 0x38, 8), self.word(AUDIO + 0xC0, 8), video), (n, n, n), "frame targets")

        # Each unmarked YC event enters the ACTIVE action via the original dispatch table.
        for _ in range(n - 1):
            self.call(0x6367B1CC, 0x6367B1D4, 0, 0, 0, 0, YC)
        prior = self.word(ENCODER + 0x63C0, 8)
        self.call(0x6367B1CC, SEND, 0, 0, 0, 0, YC)
        _check((self.word(AUDIO + 0xC8, 8), self.word(AUDIO + 0xD0, 8)), (n, 0), "event counters")
        _check(len(self.ticks), n, "conversions")
        _check(self.word(ENCODER + 0x63C0, 8), prior, "codec position at send")
        envelope, sample = self.envelope(AUDIO_QUEUE, 0x305)

        # Cut across OS transport. The receiver unpacks the same envelope on a separate stack.
        self.call(0x639DFA6E, 0x639DFADE, 0, 0, 0, 0, envelope, TASK, 0, sp=STACK + 0x7000)
        _check((self.word(envelope + 4), self.word(STATE + 4)), (0, 6), "consume and transition")
        counters = DRIVER + 0x1C
        _check((self.appends, self.word(counters), self.word(counters + 4)), ([0], 1, 16), "append")
        local = self.vm.mem_read(DRIVER + 0x30, 16)
        # Separate flush invocation ends before the external notification.
        self.call(0x63D5F092, NOTIFY, MODULE)
        _check(struct.unpack("<III", self.vm.mem_read(SHARED + 0x100, 12)), (1, 1, 1), "shared header")
        _check(self.word(counters, 8), 0, "cleared driver counters")
        _check(self.vm.mem_read(DRIVER + 0x30, 16) == local, True, "retained command")
        _check(self.vm.mem_read(SHARED + 0x10C, 16) == local, True, "shared copy")
        command, size, request = struct.unpack("<IIQ", local)
        _check(request, sample, "message to driver")
        row = Observation(n, self.ticks[-1], prior, request, command, size)

        # Independent input-buffer suffix. Stop at the descriptor call with start in
        # r2:r3 and length on the stack, before it needs any ring or clock service.
        self.call(0x63678CE8, 0x63678D2E, 0, 0, 0, 0, n, 0, AUDIO)
        start = self.vm.reg_read(arm.UC_ARM_REG_R2) | (self.vm.reg_read(arm.UC_ARM_REG_R3) << 32)
        length = self.word(self.vm.reg_read(arm.UC_ARM_REG_SP), 8)
        _check((start, start + length), (prior, request), "exclusive input interval")
        _verify(row)
        return row


def replay(image: Path, counts: tuple[int, ...] = DEFAULT_COUNTS) -> list[Observation]:
    if not counts or any(type(n) is not int or not 1 <= n <= 10_000 for n in counts):
        raise ValueError("Supply event counts in 1..10000")
    guest = _Replay(image)
    return [guest.measure(n) for n in counts]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=DEFAULT_IMAGE)
    parser.add_argument("counts", nargs="*", type=int, help="unmarked YC events, 1..10000 each")
    args = parser.parse_args()
    try:
        rows = replay(args.image, tuple(args.counts) or DEFAULT_COUNTS)
    except (OSError, RuntimeError, ValueError, uc.UcError) as exc:
        parser.error(str(exc))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(Observation._fields)
    writer.writerows(rows)


if __name__ == "__main__":
    main()
