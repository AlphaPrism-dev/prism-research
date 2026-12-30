"""Replay exports of the ILCE-6400 2.00 libObj.so that start the compass and sensor services and use their settings file.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the process of
``libobj_dial_service_replay``. The harness keeps one small file in memory and gives out service numbers in
the layout of E0301. The rule for each export is its list of steps. The export must make the same calls, no
others, and leave the same memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

from pathlib import Path
import struct
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_dial_service_replay as dials
from tools.research import libobj_input_service_replay as inputs
from tools.research import libobj_widget_replay as first
from tools.research.libobj_widget_replay import Export, nothing
from tools.research.libobj_widget_steps_replay import GIVEN, GOT, OBJ, Prepare, Recorder, Steps, given, signed

COMPASS, COMPASS_START = 0x7B860C, 0x7B9434
OPEN, CLOSE, READ, WRITE, FLUSH, REPORT = 0x83CCE8, 0x83CCFC, 0x83D304, 0x83D32C, 0x83D380, 0x83BE20
FILE_NAME, FILE_BYTES, HANDLE = 0x1001152, 0x58, 77
READ_FLAGS, WRITE_FLAGS, FAILED = 0x1000, 0x1241, 0x81  # open: synchronous; write only, new, empty, synchronous
STATUS_OF, UPDATE_MARK = 0xE39C50, 0x10016AD  # stat(), and the name of the file that marks an update
NO_MARK, SETTING = 0x8CEC, 0x98F8  # offset table entries: result of the search, and the backup value
SETTING_KEY, REQUESTS, TRANSFERS = 0x4B0000, 0x4B0231, 0x4B0376
MESSAGES = 0x10016BE, 0x10016EE, 0x1001711
NEW_ID, WATCH, PATHS, DESCRIPTOR = 0x8000000C, 0x80000008, (33, 195), (3, 4, 6, 118, 197, 221)
BAD_HANDLE, REFUSED, READ_ONLY = -9, -1, -30


# --- steps -----------------------------------------------------------------------------------
def compass_steps() -> Steps:
    return lambda r, _w: r.call(COMPASS_START, r.call(COMPASS))


def handle_of(r: Recorder, flags: int) -> bytes:
    """Open the settings file. The routines keep the file number in an object on the stack."""
    r.call(OPEN, None, OBJ + FILE_NAME, flags)
    return struct.pack("<I", *r.answer(0))


def read_steps(buffer: int) -> Steps:
    """1 if the file gave all its bytes, else a report and 0."""
    def steps(r: Recorder, _w: int) -> int:
        handle = handle_of(r, READ_FLAGS)
        count = r.call(READ, handle, buffer, FILE_BYTES)
        r.call(CLOSE, handle)
        if count == FILE_BYTES:
            return 1
        r.call(REPORT, FAILED, OBJ + 0x1001173)
        return 0

    return steps


def reset_steps() -> Steps:
    """Replace the file with zeros."""
    def steps(r: Recorder, _w: int) -> int:
        handle = handle_of(r, WRITE_FLAGS)
        r.call("memset", None, 0, FILE_BYTES)
        done = r.call(WRITE, handle, bytes(FILE_BYTES), FILE_BYTES) != 0xFFFFFFFF
        if done:
            r.call(FLUSH, handle)
        else:
            r.call(REPORT, FAILED, OBJ + 0x1001161)
        r.call(CLOSE, handle)
        return int(done)

    return steps


def sensor_steps() -> Steps:
    """Listen for requests. Outside an update, also listen for transfers if the backup value is 1 or 2."""
    def steps(r: Recorder, _w: int) -> int:
        get, put = r.machine.get, r.machine.put
        missing = r.call(STATUS_OF, OBJ + UPDATE_MARK, None)
        put(get(GOT + NO_MARK), missing)
        answer = r.call("osal_reg_sync_msg_queue_cb", REQUESTS, OBJ + 0x1420CF8, OBJ + 0x83E79D, REQUESTS)
        if answer:
            r.call("printf", OBJ + MESSAGES[0], answer)
        elif missing:
            setting = get(GOT + SETTING)
            answer = r.call("Backup_read", SETTING_KEY, setting)
            if signed(answer) <= 0:
                r.call("printf", OBJ + MESSAGES[1], answer)
            elif r.machine.uc.mem_read(setting, 1)[0] in (1, 2):
                answer = r.call("osal_reg_msg_queue_cb", TRANSFERS, OBJ + 0x1420D00, OBJ + 0x83E5B9, TRANSFERS)
                if answer:
                    r.call("printf", OBJ + MESSAGES[2], answer)
        return answer

    return steps


# --- cases -----------------------------------------------------------------------------------
def after(*names: str) -> Prepare:
    def state(m: Any, _w: dict[str, int]) -> None:
        for name in names:
            m.must(m.exports[name])

    return state


def world(**facts: Any) -> Prepare:
    """What the system answers. ``file``: bytes of the settings file. ``refused``: a queue that cannot be watched."""
    def state(m: Any, _w: dict[str, int]) -> None:
        if "setting" in facts:
            store = m.preset_span[0] + m.layout.search_id(SETTING_KEY).data_offset
            m.kernel.cpu.mem_write(store, bytes((facts["setting"],)))  # by hand: Sony's storage code refuses to change it
        m.offsets.update({name: value for name, value in facts.items() if name != "setting"})

    return state


COMPASS_STATES = nothing, after("compass_init"), after("compass_init", "compass_sus")
CONTENT = bytes(range(1, FILE_BYTES + 1))
SENSOR_EXPORTS: tuple[Export, ...] = (
    inputs.export("compass_init", 0x7B867C, 16, compass_steps, ((),), COMPASS_STATES),
    inputs.export("compass_res", 0x7B869C, 16, compass_steps, ((),), COMPASS_STATES),
    inputs.export("Read_Hasp", 0x83CD80, 88, read_steps, ((given,),),
                  (nothing, world(file=CONTENT), world(file=CONTENT[:0x20]), world(file=b""))),
    inputs.export("Reset_Hasp", 0x83CD0C, 116, reset_steps, ((),), (nothing, world(file=CONTENT), world(read_only=True))),
    inputs.export("udtr_senser_init", 0x83EBA8, 184, sensor_steps, ((),),
                  (*(world(setting=value) for value in (0, 1, 2, 3, 0xFF)), world(update=True, setting=1),
                   world(refused=REQUESTS), world(refused=TRANSFERS, setting=1), world(refused=TRANSFERS, setting=0))),
)


class SensorMachine(dials.TimerMachine):
    """Adds one settings file, a mark for updates, and service numbers. ``offsets`` is part of each snapshot."""

    def serve(self, uc: Any, service: int, r: list[int]) -> int | None:
        if service == 5 and self._text(r[0]) == "/setting/.hasp":
            return self.open_file(r[1])
        if service in PATHS:
            if not self.offsets.get("update") or self._text(r[0]) != "/root/IAMUPDATER":
                return inputs.MISSING
            uc.mem_write(r[1], bytes(104))
            return 0
        if service in DESCRIPTOR and r[0] in (1, HANDLE, 0xFFFFFFFF):
            return self.use_file(uc, service, r)
        if service == 54 and r[1] == WATCH and self.get(r[2]) == self.offsets.get("refused"):
            return REFUSED
        if service == 54 and r[1] == NEW_ID:
            kind, key, answer = self.words(self.get(r[2] + 4), 3)
            if kind != 0x32:  # a semaphore; nothing else is asked for here
                return None
            count = self.offsets["ids"] = self.offsets.get("ids", 0) + 1
            self.put(answer, key << 16 | 0x6000 + count - 1)
            return 0
        return super().serve(uc, service, r)

    def open_file(self, flags: int) -> int:
        if flags & 3:
            if self.offsets.get("read_only"):
                return READ_ONLY
            self.offsets["file"] = b""
        return HANDLE if "file" in self.offsets else inputs.MISSING

    def use_file(self, uc: Any, service: int, r: list[int]) -> int:
        if r[0] == 1:
            return r[2] if service == 4 else BAD_HANDLE  # printed text goes nowhere
        if r[0] != HANDLE:
            return BAD_HANDLE
        if service == 3:
            part = self.offsets["file"][:r[2]]
            uc.mem_write(r[1], part)
            return len(part)
        if service == 4:
            self.offsets["file"] = bytes(uc.mem_read(r[1], r[2]))
            return r[2]
        return 0


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine, objects, _state = dials.start_machine(fw_dev_dir)
    machine.__class__ = SensorMachine
    objects[GIVEN] = machine.alloc(8)
    machine.put(objects[GIVEN], machine.alloc(0x60))
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E2400026", "sensor-service-replay.json", SENSOR_EXPORTS, (), start_machine,
                stand_ins=(*dials.BATCHES[0].stand_ins, "one settings file in memory", "service numbers of E0301",
                           "printed text discarded")),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
