"""E1300023. Replay the ILCE-6400 v2.00 SA report reader in isolation.

Python uses the existing Unicorn image gate, bounded calls and register hooks.
The slots are synthetic inputs. The guest consumes the flags and constructs
the status message and any local command. The codec sees the same message
across an explicit OS transport cut. There is no SA service or MP4 writer.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, field
from pathlib import Path
import struct
import sys
from typing import NamedTuple

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import avcam_audio_stop as stop

PRODUCER = 0x63D5F6FE
CONSUMER = 0x636716DC
STATUS_BRANCH = 0x6367171E
STOP_DONE = 0x6367151A
SELECT = 0x639DB3AA
RING = stop.SHARED + 0x200
SLOT_BYTES = 32
SLOTS = 10


class Case(NamedTuple):
    name: str
    index: int
    flag: int
    plus4: int
    plus8: int


CASES = (
    Case("standby", 0, 1, 0x36, 0),
    Case("start", 1, 1, 0x42, 0),
    Case("stop", 2, 1, 0x44, 0),
    Case("not_ready", 2, 0, 0x44, 0x44),
    Case("flag_two", 2, 2, 0x44, 0x44),
    Case("also_at_8", 2, 1, 0x44, 0x44),
    Case("only_at_8", 2, 1, 0, 0x44),
    Case("wrap", 9, 1, 0x36, 0x44),
)


class Result(NamedTuple):
    next_index: int
    selector: int | None
    status: int | None
    command: int | None
    command_bytes: int
    stop_done_hits: int


@dataclass
class _Witness:
    selected: list[int] = field(default_factory=list)
    codec: list[int] = field(default_factory=list)
    reads: list[tuple[int, int, int]] = field(default_factory=list)
    writes: list[tuple[int, int, int, int]] = field(default_factory=list)

    def verify(self, case: Case) -> None:
        """Check exactly which words the original reader touched and which branch ran."""
        slot = RING + case.index * SLOT_BYTES
        ready = case.flag == 1
        matched = ready and case.plus8 == 0x44
        expected = [(0x63D5D5A6, slot, 4)]
        if ready:
            # The 0x44 path reads the same result a second time for diagnostics.
            expected += [(0x63D5E0BA, slot + 8, 4)] * (2 if matched else 1)
            expected.append((0x63D5D5A6, RING + (case.index + 1) % SLOTS * SLOT_BYTES, 4))
        stop._check(self.reads, expected, "slot reads")
        stop._check(self.writes, [(0x63D5D5A2, slot, 4, 0)] if ready else [], "slot writes")
        stop._check(self.selected, [case.plus8] if ready else [], "selector")
        codec_path = [STATUS_BRANCH, STOP_DONE] if matched else [STATUS_BRANCH]
        stop._check(self.codec, codec_path, "codec branches")


def ensure_ready(image: Path = stop.DEFAULT_IMAGE) -> stop._Replay:
    """Require the same hash-pinned updater and Unicorn build as the stop producer."""
    return stop._Replay(image)


def _trial(guest: stop._Replay, case: Case, witness: _Witness) -> Result:
    vm = guest.vm
    # Fresh channel-zero objects and an empty descriptor ring isolate report processing.
    vm.mem_write(stop.INPUT, bytes(0x23000))
    vm.mem_write(stop.STACK, b"\xa7" * 0x10000)
    vm.mem_write(stop.CONTROL + 0x214, struct.pack("<I", stop.SENDER))
    vm.mem_write(stop.ENCODER, struct.pack("<I", stop.OUTER))
    vm.mem_write(stop.OUTER, struct.pack("<I", stop.SYSTEM))
    vm.mem_write(stop.DRIVER + 8, struct.pack("<II", stop.SHARED, 2))
    vm.mem_write(stop.DRIVER + 0x24, struct.pack("<I", case.index))
    vm.mem_write(stop.DRIVER + 0x30, b"\xa5" * 8)
    vm.mem_write(stop.MODULE + 4, struct.pack("<I", stop.DRIVER))
    vm.mem_write(stop.MODULE + 0x49, b"\x01")
    slot = RING + case.index * SLOT_BYTES
    vm.mem_write(slot, struct.pack("<III", case.flag, case.plus4, case.plus8))
    guest.call(PRODUCER, stop.SEND, stop.CONTROL)

    # Stop before OS allocation. Pass the original 0x311 record to the
    # codec on a disjoint stack without supplying a transport result.
    destination = vm.reg_read(arm.UC_ARM_REG_R0)
    size = vm.reg_read(arm.UC_ARM_REG_R2)
    envelope = vm.reg_read(arm.UC_ARM_REG_R4)
    stop._check((destination, size, guest.word(envelope + 4)), (stop.SENDER, 96, 1), "send")
    record = envelope + 0x24
    stop._check(struct.unpack("<4H", vm.mem_read(record, 8)), (0x2103, 0x311, 76, 0), "status")
    stop._check(guest.word(record + 0x48), 0, "descriptor count")
    count, status = struct.unpack("<II", vm.mem_read(record + 0x10, 8))
    guest.call(CONSUMER, stop.RETURN, stop.ENCODER, record, sp=stop.STACK + 0x4000)

    witness.verify(case)
    ready = case.flag == 1
    matched = ready and case.plus8 == 0x44
    next_index = guest.word(stop.DRIVER + 0x24)
    stop._check(next_index, (case.index + int(ready)) % SLOTS, "report cursor")
    words = (0 if ready else case.flag, case.plus4, case.plus8)
    stop._check(struct.unpack("<III", vm.mem_read(slot, 12)), words, "slot")
    stop._check((count, status), (1, 0x4005) if matched else (0, 0), "results")
    queued, used = struct.unpack("<II", vm.mem_read(stop.DRIVER + 0x1C, 8))
    command, length = struct.unpack("<II", vm.mem_read(stop.DRIVER + 0x30, 8))
    expected = (1, 8, 0x23, 8) if matched else (0, 0, 0xA5A5A5A5, 0xA5A5A5A5)
    stop._check((queued, used, command, length), expected, "driver")
    return Result(next_index, witness.selected[0] if witness.selected else None,
                  status if count else None, command if queued else None, used,
                  witness.codec.count(STOP_DONE))


def replay(image: Path = stop.DEFAULT_IMAGE) -> dict[Case, Result]:
    """Run the original report loop with one occupied slot or a not-ready control."""
    guest = ensure_ready(image)
    vm = guest.vm

    def selector(cpu, pc, size, data):
        witness.selected.append(cpu.reg_read(arm.UC_ARM_REG_R0))

    def codec(cpu, pc, size, data):
        witness.codec.append(pc)

    def observe(cpu, access, addr, size, value, data):
        pc = cpu.reg_read(arm.UC_ARM_REG_PC)
        if access == uc.UC_MEM_READ:
            witness.reads.append((pc, addr, size))
        else:
            witness.writes.append((pc, addr, size, value))

    vm.hook_add(uc.UC_HOOK_CODE, selector, begin=SELECT, end=SELECT)
    for site in (STATUS_BRANCH, STOP_DONE, 0x6367137A, 0x636714FC):
        vm.hook_add(uc.UC_HOOK_CODE, codec, begin=site, end=site)
    vm.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, observe,
                begin=RING, end=RING + SLOTS * SLOT_BYTES - 1)
    results = {}
    for case in CASES:
        witness = _Witness()
        results[case] = _trial(guest, case, witness)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=stop.DEFAULT_IMAGE)
    args = parser.parse_args()
    try:
        rows = replay(args.image)
    except (OSError, RuntimeError, ValueError, uc.UcError) as exc:
        parser.error(str(exc))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(Case._fields + Result._fields)
    writer.writerows((*case, *result) for case, result in rows.items())


if __name__ == "__main__":
    main()
