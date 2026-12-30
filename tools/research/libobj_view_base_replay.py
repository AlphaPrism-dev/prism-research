#!/usr/bin/env python3
"""Replay libObj.so exports of the base class of all camera screens and of the input service.

The screens and the process are those of ``viewunified2_view_life_replay``. The rule for an export is its list
of steps, as in ``viewunified2_icon_update_replay``. The harness runs the steps one by one with the original
routines, undoes them, and then the export must make the same calls, no others, and leave the same memory.
What a called routine does inside is not a claim.

Python rather than Rust: it extends that Python tool and drives the Python Unicorn bindings.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.libobj_view_base_replay --write   # replay, ledger, shards
    python -m tools.research.libobj_view_base_replay --replay  # replay, compare with the ledgers
    python -m tools.research.libobj_view_base_replay --check   # offline ledger and shard check
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libobj_widget_replay as first  # noqa: E402
from tools.research import libobj_widget_steps_replay as widgets  # noqa: E402
from tools.research import viewunified2_playback_service_replay as services  # noqa: E402
from tools.research import viewunified2_view_life_replay as life  # noqa: E402
from tools.research.libobj_widget_replay import Case, Export, nothing  # noqa: E402
from tools.research.libobj_widget_steps_replay import (  # noqa: E402
    GIVEN, Prepare, Recorder, Rule, Steps, export, given)

VIEW, INPUT = "ViewBase", "InputService"
INPUT_CONTEXT = 0xC4  # virtual function: which table of key meanings the screen uses
WAIT, SIGNAL, FOREVER = "osal_wai_sem_tmo", "osal_sig_sem", 0xFFFFFFFF
QUEUE_LOCK, DIAL_LOCK = 0x107035E, 0x1070360
EVENT = 0x11012001  # an event id of the camera


# --- steps: screens --------------------------------------------------------------------------
def translates_keys() -> Steps:
    return lambda r, w: r.call(0x3D01D0, r.slot(w, INPUT_CONTEXT))


def translate(event: int) -> Steps:
    """Turn a key event into the event that it means on this screen."""
    def steps(r: Recorder, w: int) -> int:
        return r.call(0x3D037C, event, r.slot(w, INPUT_CONTEXT))

    return steps


def translate_with(event: int, params: int) -> Steps:
    def steps(r: Recorder, w: int) -> int:
        return r.call(0x3D0334, event, r.slot(w, INPUT_CONTEXT), params)

    return steps


def begin(answer: int) -> Steps:
    """Start a screen: caution state, the screen's own set-up, and its number in the event filter."""
    def steps(r: Recorder, w: int) -> None:
        r.call(0x3EC056, w)
        r.slot(w, 0xB4, answer)
        r.call(0x3CB828, w + 0x28, (r.call("_ZNK4View7getViewEv", w) << 12) + 0x13000000)

    return steps


def end() -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.slot(w, 0xB8)
        r.call(0x3EC0C8, w)

    return steps


# --- steps: input ----------------------------------------------------------------------------
def direct_input(restart_timer: bool) -> Rule:
    """Hand an input event on. Input of the user also restarts the timer for the power-saving mode."""
    def rule(source: int, event: int) -> Steps:
        def steps(r: Recorder, _w: int) -> None:
            r.call(0x3D2B7C, source, event, 0)
            if restart_timer:
                r.call("_ZN12InputService18reloadTimer_MSS_UIEv")

        return steps

    return rule


def turn_mode_dial(source: int, event: int) -> Steps:
    def steps(r: Recorder, _w: int) -> None:
        r.call(WAIT, DIAL_LOCK, FOREVER)
        r.call(0x3D1FF0, source, event, 0)
        r.call(SIGNAL, DIAL_LOCK)

    return steps


def push_event(event: int) -> Steps:
    """Put an event through the filter of the application, or into the queue, and send all queued events."""
    def steps(r: Recorder, w: int) -> None:
        r.call(WAIT, QUEUE_LOCK, FOREVER)
        queue = w + 0x0C
        r.call(0x3D0BCC, queue)
        application = r.machine.get(r.machine.get(widgets.GOT + 0x491C))
        if application:
            r.enter(application, queue, event)
        else:
            r.call(0x3D1562, queue, struct.pack("<I", event))
        while not r.call(0x3D04E0, queue):
            r.call(0x3E775A, w, r.machine.get(r.call(0x3D093A, queue)))
            r.call(0x3D0BFA, queue)
        r.call(0x3E7768, w)
        r.call(SIGNAL, QUEUE_LOCK)

    return steps


# --- cases -----------------------------------------------------------------------------------
def on_screens(method: str, va: int, size: int, rule: Rule, arguments: widgets.Arguments,
               states: tuple[Prepare, ...] = (nothing,)) -> Export:
    """Run the export on each of the original screens."""
    def cases() -> Iterator[Case]:
        for screen in life.SCREENS:
            yield from widgets.cases_of(screen, size, 0, rule, arguments, states)()

    return Export("O1B", f"_ZN8{VIEW}{method}", va, size, cases)


def input_event(*fields: int) -> Prepare:
    """A record of the input driver: code, two words and three values."""
    return widgets.give(struct.pack("<8I", *fields, *(0,) * (8 - len(fields))))


def camera_event(m: Any, w: dict[str, int]) -> None:
    event = m.must(m.allocators[widgets.NEW], 0x10)
    m.run("_ZN5EventC1Emhh", event, EVENT, 1, 0)
    m.put(w[GIVEN], event)


def numbered(m: Any, w: dict[str, int]) -> None:
    """The view manager gave the screens a number."""
    for screen in life.SCREENS:
        m.put(w[screen] + 0x18, 0x25)


def answer(_m: Any, w: dict[str, int]) -> int:
    return w[life.ANSWER]


KEYS = tuple((code,) for code in (0x11010001, 0x11010002, 0x1101000A, EVENT))
RECORDS = tuple(input_event(code, 0, *values) for code in (0x11010001, 0x1101000A) for values in ((1, 0, 0), (0xA, 1, 2)))
SCREEN_EXPORTS: tuple[Export, ...] = (
    on_screens("26isNeedTransformToFuncEventEv", 0x3EBB80, 20, translates_keys, ((),)),
    on_screens("20transformToFuncEventEm", 0x3EBBB2, 28, translate, KEYS),
    on_screens("20transformToFuncEventEmR9ParamList", 0x3EBB94, 30, translate_with, tuple((*key, given) for key in KEYS),
               (widgets.give_params,)),
    on_screens("11ConstructorEPi", 0x3EC098, 48, begin, ((answer,),), (nothing, numbered)),
    on_screens("10DestructorEv", 0x3EC104, 24, end, ((),)),
    export("O1B", INPUT, "15callback_directEiP16_InfraInputEvent", 0x3D2D06, 18, 0, direct_input(True), ((0, given),), RECORDS,
           static=True),
    export("O1B", INPUT, "53callback_direct_not_user_operation_and_not_reload_mssEiP16_InfraInputEvent", 0x3D2CB4, 14, 0,
           direct_input(False), ((0, given),), RECORDS, static=True),
    export("O1B", INPUT, "18callback_mode_dialEiP16_InfraInputEvent", 0x3D21EC, 44, 0, turn_mode_dial, ((0, given),), RECORDS,
           static=True),
    export("O1B", INPUT, "15pushFilterEventEP5Event", 0x3D1678, 124, 0, push_event, ((given,),), (camera_event,)),
)


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine, objects, _state = life.start_machine(fw_dev_dir)
    objects |= {GIVEN: machine.alloc(8), INPUT: machine.get(machine.get(widgets.GOT + 0x3588))}
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E2400021", "view-base-replay.json", SCREEN_EXPORTS, (*life.SCREENS, INPUT), start_machine,
                stand_ins=(*services.STAND_INS, "one byte to the wake-up pipe of the main loop accepted")),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
