"""E2300047. Replay the ILCE-6400 XAVC S audio list and end-marker test.

Python drives the E9816 linked Unicorn machine and its original ARM providers.
The list, audio records and caller state are fixtures. Each cut stops before
the next check or call. No queue, file, device or service is simulated here.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
from struct import pack
import sys
from typing import NamedTuple

from tools.research import elf_linked_specs as elf
from tools.research import libmpr_mp4_writers as writers
from tools.research.libmpr_mp4_writers import require

SLOTS = 820
LIMIT = 80
STRIDE = 24
DEFER, NEXT_CHECK, PUBLISH, ADVANCED = 0x59B904, 0x59B970, 0x59D778, 0x56B482


class Case(NamedTuple):
    name: str
    reader: int
    writer: int
    video_end: int = 1
    extra_end: int | None = None


CASES = (
    Case("short", 16, 64),
    Case("long", 116, 264),
    Case("t4_indices", 116, 265),
    Case("distance_80", 185, 265),
    Case("distance_81", 184, 265),
    Case("wrap_80", 817, 77),
    Case("wrap_81", 816, 77),
    Case("empty", 116, 116),
    Case("before_video_end", 116, 265, video_end=0),
    # Deliberately inconsistent rings. Change just one visible type byte.
    Case("earlier_type_7", 116, 265, extra_end=195),
    Case("last_type_7", 116, 265, extra_end=196),
)


class Result(NamedTuple):
    visible: int
    tested_slot: int | None
    tested_type: int | None
    branch: str
    conditional_count: int | None
    conditional_reader: int | None


def _stop(cpu, pc, _width, machine):
    machine.stop_reason = hex(pc - machine.base)
    cpu.emu_stop()


def ensure_ready(tree: Path, base: int) -> writers.Machine:
    """Load the original E2749 closure and check the E2741 provider table."""
    setup = ("Run 'python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe' "
             "and pass its firmware.tar_unpacked/0700_part_image/dev directory.")
    for subdir in elf.LIB_DIRS:
        if not (tree / subdir).is_dir():
            raise FileNotFoundError(f"Missing ILCE-6400 v2.00 libraries at {tree / subdir}. {setup}")
    try:
        machine = writers.Machine(tree, base)
    except KeyError as exc:
        raise FileNotFoundError(f"Missing {exc} in the ILCE-6400 v2.00 library tree at {tree}. {setup}") from exc
    except SystemExit as exc:
        raise ValueError(f"{exc}. {setup}") from exc
    for va in (DEFER, NEXT_CHECK, PUBLISH, ADVANCED):
        machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, _stop, machine,
                            begin=base + va, end=base + va)
    return machine


def _cut(machine: writers.Machine, start: int, *ends: int, **registers: int) -> int:
    machine.trace.clear()
    reason = machine.run_profile(start, "args-zero", saved_inputs=registers)
    pc = machine.uc.reg_read(machine.arm.UC_ARM_REG_PC) - machine.base
    require(pc in ends and reason == hex(pc), f"Unexpected exit from {start:#x} at {pc:#x} ({reason})")
    return pc


def _check_read(reads: list[tuple[int, int, int]], ring: int, records: bytes,
                slot: int | None, edge: int, count: int) -> int | None:
    """Distinguish a skipped terminal test from a tested non-marker."""
    expected = []
    if slot is not None:
        offset = slot * STRIDE
        expected.append((ring + offset, 1, records[offset]))
    require(reads == expected, "Unexpected terminal audio read")
    kind = reads[0][2] if reads else None
    # The ordinary, non-terminal fixture has a sufficient list and no carry.
    proceed = count != 0 and (slot is None or kind == 7)
    require(edge == (NEXT_CHECK if proceed else DEFER), "Unexpected audio decision")
    return kind


class _Window:
    def __init__(self, machine: writers.Machine):
        self.m = machine
        self.mux = machine.reserve(0x400)
        self.frame = machine.reserve(0x100)
        self.info = machine.reserve(20)
        self.entries = machine.reserve((LIMIT + 1) * 8)
        self.ring = machine.reserve(SLOTS * STRIDE)
        self.cursor = machine.reserve(8)

    def _fill(self, case: Case, records: bytes) -> list[int]:
        m = self.m
        require(len(records) == SLOTS * STRIDE, "Expected exactly one 820-slot audio ring")
        m.uc.mem_write(self.ring, records)
        m.put(self.info, m.base + 0xAAE5B8, self.entries, LIMIT + 1, 3, 7)
        fill = b"\xa7" * ((LIMIT + 1) * 8)
        m.uc.mem_write(self.entries, fill)
        require(m.call(0x6CE738, (self.info,)) == 0, "List reset failed")
        stack = (0, 0, STRIDE, case.writer, case.reader, self.info)
        require(m.call(0x565DF0, (0, 0, self.ring, SLOTS), stack) == 0, "List fill failed")
        count = m.call(0x6CE674, (self.info,))
        expected = min((case.writer - case.reader) % SLOTS, LIMIT)
        require(count == expected, "Unexpected list length")
        slots = [(case.reader + i + 1) % SLOTS for i in range(count)]
        pairs = b"".join(pack("<II", self.ring + STRIDE * i, STRIDE) for i in slots)
        require(m.read(self.entries, len(fill)) == pairs + fill[len(pairs):], "Wrong list or unused slot")
        return slots

    def trial(self, case: Case, *, records: bytes | None = None) -> Result:
        """Use a supplied ring verbatim, or the named E2300047 control fixture."""
        m = self.m
        data = _records(case) if records is None else records
        slots = self._fill(case, data)
        count = len(slots)
        m.uc.mem_write(self.mux, bytes(0x400))
        m.put(self.mux + 0xB8, 1)
        m.put(self.mux + 0xC4, 48000)
        m.put(self.mux + 0x12C, case.video_end)
        m.put(self.mux + 0x370, self.info)
        m.uc.mem_write(self.frame, bytes(0x100))
        m.put(self.frame + 0x38, 16)  # Ordinary group quota with no fractional carry.

        # Enter after the ordinary quota calculation. Record the original byte read.
        reads = []

        def watch(cpu, _access, address, size, _value, _data):
            if cpu.reg_read(m.arm.UC_ARM_REG_PC) == m.base + 0x59B63C:
                reads.append((address, size, cpu.mem_read(address, size)[0]))

        hook = m.uc.hook_add(m.unicorn.UC_HOOK_MEM_READ, watch, begin=self.ring,
                             end=self.ring + len(data) - 1)
        try:
            edge = _cut(m, 0x59B60A, DEFER, NEXT_CHECK, r4=self.mux, r7=self.frame, r8=1, r10=0, r11=count)
        finally:
            m.uc.hook_del(hook)
        slot = slots[-1] if count and case.video_end else None
        kind = _check_read(reads, self.ring, data, slot, edge, count)
        require(m.read(self.ring, len(data)) == data, "The gate mutated a record")
        if edge == DEFER:
            return Result(count, slot, kind, "defer", None, None)

        # Separate conditional continuation. Intervening mux checks are outside this replay.
        _cut(m, 0x59D758, PUBLISH, r4=self.mux)
        amount = m.uc.reg_read(m.arm.UC_ARM_REG_R1)
        require(amount == (count if case.video_end else 16), "Unexpected publication argument")
        m.put(self.cursor, case.reader, SLOTS)
        stores = []

        def watch_store(cpu, _access, address, size, value, _data):
            stores.append((cpu.reg_read(m.arm.UC_ARM_REG_PC) - m.base, address, size, value))

        hook = m.uc.hook_add(m.unicorn.UC_HOOK_MEM_WRITE, watch_store, begin=self.cursor, end=self.cursor + 7)
        try:
            _cut(m, 0x56B434, ADVANCED, r4=self.mux, r5=self.mux + 0x40, r6=self.cursor,
                 r7=self.frame, r8=self.ring, r9=self.cursor, r10=0, r11=amount)
        finally:
            m.uc.hook_del(hook)
        final = m.word(self.cursor)
        require(stores == [(0x56B460, self.cursor, 4, i) for i in slots[:amount]] and
                final == slots[amount - 1], "Wrong reader stores")
        require(m.read(self.ring, len(data)) == data, "The reader mutated a record")
        return Result(count, slot, kind, "next_check", amount, final)


def _records(case: Case) -> bytes:
    """Keep record bytes fixed between the two reader positions at each boundary."""
    data = bytearray(pack("<6I", 5, 0, 0, 0, 0, 5760) * SLOTS)
    data[case.writer * STRIDE:(case.writer + 1) * STRIDE] = pack("<B23x", 7)
    if case.extra_end is not None:
        data[case.extra_end * STRIDE] = 7
    return bytes(data)


def replay(tree: Path) -> list[Result]:
    layouts = []
    for base in writers.BASES:
        window = _Window(ensure_ready(tree, base))
        layouts.append([window.trial(case) for case in CASES])
    require(len(layouts) == 2 and layouts[0] == layouts[1], "The two load bases disagree")
    return layouts[0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path, help="Unpacked updater firmware.tar_unpacked/0700_part_image/dev")
    args = parser.parse_args()
    try:
        results = replay(args.tree)
    except (FileNotFoundError, ValueError) as exc:
        parser.error(str(exc))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(Case._fields + Result._fields)
    for case, result in zip(CASES, results, strict=True):
        writer.writerow(case + result)


if __name__ == "__main__":
    main()
