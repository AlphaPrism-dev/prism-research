#!/usr/bin/env python3
"""Replay libObj.so exports that change states and start timers.

The method is that of E3700007 (``viewunified2_icon_update_replay``): the rule for an export is its list of
steps. The harness runs the steps one by one with the original routines, undoes them, and then the export
must make the same calls and leave the same memory. What a called routine does inside is not a claim.

Python rather than Rust: it extends that Python tool and drives the Python Unicorn bindings.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.libobj_state_machine_replay --write   # replay, ledger, shards
    python -m tools.research.libobj_state_machine_replay --replay  # replay, compare with the ledgers
    python -m tools.research.libobj_state_machine_replay --check   # offline ledger and shard check
"""
from __future__ import annotations

from pathlib import Path
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libobj_widget_replay as first  # noqa: E402
from tools.research import libobj_widget_steps_replay as widgets  # noqa: E402
from tools.research import viewunified2_icon_update_replay as icons  # noqa: E402
from tools.research import viewunified2_value_update_replay as values  # noqa: E402
from tools.research.libobj_widget_replay import OBJ, Export, nothing  # noqa: E402
from tools.research.libobj_widget_steps_replay import (  # noqa: E402
    GIVEN, Prepare, Recorder, Rule, Steps, export, give, given)

LOCK, UNLOCK = 0x1377B0, 0x1377BE
PRINT = "_ZNK7MonCtrl16ConPrintfMessageEPKcz"
FIRST_CELL, NEXT_CELL = "_ZN8UtilList18GetTopCellFromListEPNS_8_utlListE", "_ZN8UtilList11GetNextCellEPNS_8_utlCellE"
NESTED, UNHANDLED = OBJ + 0xEE9774, OBJ + 0xEE979D  # two messages of the debug monitor
STATE, CELLS, STATE_LOCK, ROW_LOCK, DEPTH, MONITOR = 0x08, 0x0C, 0x18, 0x1C, 0x20, 0x28
MESSAGE_STATES, EVENT_STATES, TIMERS, VIEW = "StateMgr", "StatMgr", "TimerManager", "View"
ANY = 0xFFFFFFFF
MONITOR_GOT, QUEUE_BYTES = 0x24040BA8, 0x1000  # libMWF.so global offset table; room for messages
PROCESS = 0x321  # the process id that the harness reports


# --- steps -----------------------------------------------------------------------------------
def change_state(row_size: int, set_state: int, guard: int, action: int, choose: int, with_detail: bool) -> Rule:
    """Find the row of the table for this state and event, ask its guard, act and enter the next state.

    A row is: state, event, (detail,) guard, action, chooser of the next state, next state.
    """
    def rule(event: int, *rest: int) -> Steps:
        detail, message = (rest[0], rest[1:]) if with_detail else (0, rest)

        def steps(r: Recorder, w: int) -> int:
            if r.get(DEPTH):
                r.call(PRINT, r.get(MONITOR), NESTED)
            r.call(LOCK, r.get(ROW_LOCK))
            r.word(DEPTH, r.get(DEPTH) + 1)
            handled, cell = 0, r.call(FIRST_CELL, w + CELLS)
            while cell and not handled:
                count, rows = r.machine.words(cell + 8, 2)
                for row in range(rows, rows + row_size * count, row_size):
                    state, wanted, *more = r.machine.words(row, row_size // 4)
                    if state != r.get(STATE) or wanted != event or with_detail and more.pop(0) not in (ANY, detail):
                        continue
                    handled = 1
                    asks, acts, chooses, following = more
                    if asks and not r.call(guard, w, row, *message):
                        continue  # a refused row also ends the search after this cell
                    if acts:
                        r.call(action, w, row, *message)
                    if chooses:
                        following = r.call(choose, w, row, *(() if with_detail else message))
                    r.call(set_state, w, following)
                    # That routine ends with a jump to the unlock routine, which then returns to the export.
                    r.calls.append((OBJ + UNLOCK, r.machine.get(r.watch), r.get(STATE_LOCK)))
                    break
                else:
                    cell = 0 if handled else r.call(NEXT_CELL, cell)
            r.word(DEPTH, r.get(DEPTH) - 1)
            r.call(UNLOCK, r.get(ROW_LOCK))
            if not handled:
                r.call(PRINT, r.get(MONITOR), UNHANDLED, r.get(STATE), event)
            return handled

        return steps

    return rule


def add_timer(when: int, callback: int, argument: int) -> Steps:
    """Add a timer to the list of the process that created the manager."""
    def steps(r: Recorder, w: int) -> int:
        r.call("getpid")
        r.call(0x84274A, w)
        timer = r.call(0x8400F2, w + 4, when, callback, argument)
        r.call(0x84275C, w)
        return timer

    return steps


def begin_layout_change() -> Steps:
    """Hand the view manager and the number of the view to one routine."""
    return lambda r, _w: widgets.void(r.call(0x844902, r.get(0x24), r.get(0x18)))


# --- states ----------------------------------------------------------------------------------
# Small functions of libObj.so that stand in the tables: two answer yes or no, one returns its second argument.
NO, YES, SECOND = OBJ + 0x10C894 | 1, OBJ + 0x118468 | 1, OBJ + 0x192D20 | 1
# state, event, detail, guard, action, chooser, next state. StateMgr has no detail.
TABLES = (((1, 10, ANY, 0, 0, 0, 2), (1, 11, 5, YES, NO, 0, 3), (1, 12, ANY, NO, 0, 0, 4), (1, 12, ANY, YES, 0, SECOND, 7),
           (1, 13, ANY, NO, 0, 0, 5)),
          ((1, 13, ANY, 0, 0, 0, 6), (1, 14, ANY, 0, YES, SECOND, 8), (2, 10, 6, 0, 0, 0, 1)))
EVENTS = range(10, 16)


def fields(name: str, **values: int) -> Prepare:
    return widgets.words(name, **values)


CHANGE_STATES = (nothing, fields(MESSAGE_STATES, w8=2), fields(MESSAGE_STATES, w20=1))
CHANGE_EVENTS = (nothing, fields(EVENT_STATES, w8=2), fields(EVENT_STATES, w20=1))
STATE_EXPORTS: tuple[Export, ...] = (
    export("O9R", MESSAGE_STATES, "11ChangeStateEjPN3MWF6ObjMsgE", 0xD66778, 228, STATE,
           change_state(0x18, 0xD6671A, 0xD66734, 0xD66746, 0xD66756, False),
           tuple((event, 0x1234) for event in EVENTS), CHANGE_STATES),
    export("O9R", EVENT_STATES, "11ChangeStateEjjPvj", 0xD697F4, 248, STATE,
           change_state(0x1C, 0xD697A2, 0xD697BC, 0xD697D0, 0xD697E2, True),
           tuple((event, detail, 0x1234, 0x5678) for event in EVENTS for detail in (5, 6)), CHANGE_EVENTS),
    export("O9R", TIMERS, "3addEP8timespecPFvP18timeCallBackRecordS1_PvES4_", 0x8427C2, 90, 4, add_timer,
           ((given, YES, 0x1234), (given, 0, 0x1234), (0, YES, 0x1234)),
           tuple(widgets.both(give(struct.pack("<2I", 5, 700)), fields(TIMERS, w20=held)) for held in (0, 1)),
           "the calls from another process, which wake that process through a pipe"),
    export("O9R", VIEW, "19beginLayoutChangingEv", 0x840E52, 18, 0, begin_layout_change, ((),), (nothing,)),
)
OBJECTS = (MESSAGE_STATES, EVENT_STATES, TIMERS, VIEW)


class ProcessMachine(values.CompleteMachine, widgets.StepsMachine):
    def serve(self, uc: Any, service: int, r: list[int]) -> int | None:
        return PROCESS if service == 20 else super().serve(uc, service, r)  # getpid


def bring_up_monitor(machine: ProcessMachine) -> None:
    """Build the queue for debug messages. Its own start-up routine also opens the serial port, so it is not run."""
    queue, ends = machine.alloc(0x10), machine.alloc(8)
    machine.run("_ZN8MonQueueC1EPmS0_Phm", queue, ends, ends + 4, machine.alloc(QUEUE_BYTES), QUEUE_BYTES)
    machine.put(machine.get(MONITOR_GOT + 0xC88), queue)
    machine.put(machine.get(MONITOR_GOT + 0xCE8), QUEUE_BYTES)  # characters before the writer waits for the port


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine = ProcessMachine(fw_dev_dir)
    machine.bring_up_ui()
    machine.bring_up_thread_data(fw_dev_dir)
    bring_up_monitor(machine)
    objects = {name: machine.alloc(first.WIDGET_BYTES) for name in OBJECTS}
    for name, constructor, size in ((MESSAGE_STATES, 0xD66574, 0x18), (EVENT_STATES, 0xD695FC, 0x1C)):
        machine.must(OBJ + constructor | 1, objects[name], first.stored(machine, b"test\0"), 0x4321, 1, 0)
        for rows in TABLES:
            data = b"".join(struct.pack("<7I", *row) if size == 0x1C else struct.pack("<6I", *row[:2], *row[3:]) for row in rows)
            machine.run(icons.symbol(name, "8AddEntryEjPNS_10_FuncEntryE"), objects[name], len(rows), first.stored(machine, data))
    machine.must(OBJ + 0x842770 | 1, objects[TIMERS], 0)
    machine.run("_ZN4ViewC2EP11ViewManager", objects[VIEW], machine.get(first.requests.VIEW_MANAGER_POINTER))
    objects[GIVEN] = machine.alloc(8)  # not an object: the argument that a state prepared
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E2400015", "state-machine-replay.json", STATE_EXPORTS, OBJECTS, start_machine,
                stand_ins=("display driver size 640x480", "clock_gettime", "getpid")),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
