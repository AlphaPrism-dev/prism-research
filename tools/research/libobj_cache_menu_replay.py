#!/usr/bin/env python3
"""Replay libObj.so exports that take over cached images, load menu tables and take widgets apart.

The method is that of ``viewunified2_icon_update_replay``: the rule for an export is its list of steps. The
harness runs the steps one by one with the original routines, undoes them, and then the export must make the
same calls, no others, and leave the same memory. What a called routine does inside is not a claim.

Python rather than Rust: it extends that Python tool and drives the Python Unicorn bindings.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.libobj_cache_menu_replay --write   # replay, ledger, shards
    python -m tools.research.libobj_cache_menu_replay --replay  # replay, compare with the ledgers
    python -m tools.research.libobj_cache_menu_replay --check   # offline ledger and shard check
"""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libobj_widget_replay as first  # noqa: E402
from tools.research import libobj_widget_steps_replay as widgets  # noqa: E402
from tools.research import viewunified2_icon_update_replay as icons  # noqa: E402
from tools.research import viewunified2_menu_table_replay as menus  # noqa: E402
from tools.research import viewunified2_value_update_replay as values  # noqa: E402
from tools.research.libobj_widget_replay import OBJ, Export, nothing  # noqa: E402
from tools.research.libobj_widget_steps_replay import GIVEN, Prepare, Recorder, Steps, export, given  # noqa: E402

CALENDAR, CACHE, SOURCE, MENU = "GEN_Calendar", "GEN_CacheInsImg", "GEN_CacheInsBase", "CmnViewMenuData"
MESSAGE = 0x1FC  # GEN_CacheInsImg: the message that brought the cached image
MESSAGE_COPY, MESSAGE_END = "_ZN3MWF6ObjMsgC2ERKS0_", "_ZN3MWF6ObjMsgD1Ev"
BASE_END = 0x41CD50  # destructor of the class below both widgets
NUMBER, NUMBER_BYTES = 0x345604, 0x14  # constructor and size of a number parameter


# --- steps -----------------------------------------------------------------------------------
def release(r: Recorder, field: int) -> None:
    """Delete the object in this field through its own table, and clear the field."""
    if r.get(field):
        r.slot(r.get(field), 0x08)
        r.word(field, 0)


def end_calendar() -> Steps:
    """Put the class's own table back, give up what the calendar owns, then take its parts apart."""
    def steps(r: Recorder, w: int) -> int:
        r.word(0, r.machine.get(widgets.GOT + 0x4A90) + 8)
        r.word(0x734, 0)  # an array; its release is not compared as a call
        for field in (0x754, 0x758, 0x75C, 0x760):
            release(r, field)
        r.call("_ZN13AppWidgetBase13deleteOwnListEv", w)
        r.call("_ZN8GEN_IconD1Ev", w + 0x514)
        r.call("_ZN12GEN_GridListD1Ev", w + 0x160)
        r.call(BASE_END, w)
        return w

    return steps


def end_source() -> Steps:
    def steps(r: Recorder, w: int) -> int:
        r.word(0, r.machine.get(widgets.GOT + 0x9984) + 8)
        for field in (0x16C, 0x170, 0x174):
            release(r, field)
        if r.get(0x17C):
            r.call(widgets.DELETE, r.get(0x17C))
            r.word(0x17C, 0)
        release(r, 0x178)
        r.call(BASE_END, w)
        return w

    return steps


def show_image() -> Steps:
    """Show the cached image of the stored message, if there is one."""
    def steps(r: Recorder, w: int) -> None:
        if r.get(MESSAGE):
            r.call(0x4043EC, w, r.slot(w, 0x14C, r.get(MESSAGE)))

    return steps


def take_message(message: int) -> Steps:
    """Replace the stored message by a copy of the new one and let the widget read it three times."""
    def steps(r: Recorder, w: int) -> None:
        if not message:
            return
        if r.get(MESSAGE):
            r.call(MESSAGE_END, r.get(MESSAGE))
            r.call(widgets.DELETE, r.get(MESSAGE))
            r.word(MESSAGE, 0)
        copy = r.new(8, MESSAGE_COPY, message)
        r.word(MESSAGE, copy)
        r.slot(w, 0x158, copy)
        r.slot(w, 0x154, copy)
        r.call(0x403C96, w, r.slot(w, 0x150, copy))

    return steps


def load_menu(table: int, exclusive: int) -> Steps:
    """Take over a menu table. What an earlier menu left behind is dropped first."""
    def steps(r: Recorder, w: int) -> int:
        if not table:
            return 0
        r.word(4, table)
        if r.call(0x40BA12, w + 0x14):
            r.call(0x40BFE0, w)
        if r.call(0x40BA26, w + 0x2C):
            r.call(0x40C0F2, w)
        r.call(0x40D734, w, table, 1)
        return r.call(0x40CBC8, w, table, 1, exclusive, 0)

    return steps


# --- cases -----------------------------------------------------------------------------------
def owning(name: str, *fields: int, plain: int = 0) -> Prepare:
    """Give the widget number parameters of its own, as its set-up calls do. ``plain`` is a bare block."""
    def state(m: Any, w: dict[str, int]) -> None:
        for field in fields:
            item = m.must(m.allocators[widgets.NEW], NUMBER_BYTES)
            m.must(OBJ + NUMBER | 1, item, field)
            m.put(w[name] + field, item)
        if plain:
            m.put(w[name] + plain, m.must(m.allocators[widgets.NEW], NUMBER_BYTES))

    return state


def message(category: int, number: int) -> Prepare:
    """A message for the case. ``again`` hands one to the widget first."""
    def state(m: Any, w: dict[str, int]) -> None:
        item = m.alloc(8)
        m.run(NEW_MESSAGE, item, category, number)
        m.put(w[GIVEN], item)

    return state


def took(prepare: Prepare) -> Prepare:
    """The widget already took this message."""
    def state(m: Any, w: dict[str, int]) -> None:
        prepare(m, w)
        m.run("_ZN15GEN_CacheInsImg11setCacheInsEPN3MWF6ObjMsgE", w[CACHE], m.get(w[GIVEN]))

    return state


NEW_MESSAGE = "_ZN3MWF6ObjMsgC1Ejj"
PLAY = message(0x6010, 0x3001)  # the kind of message that the widget keeps a second copy of
OTHER = message(0x6010, 0x3002)
MENU_TABLES = tuple(icons.VU + table for table in menus.TABLES)
CACHE_EXPORTS: tuple[Export, ...] = (
    export("O1C", CALENDAR, "D1Ev", 0x3E0F18, 180, 0, end_calendar, ((),),
           (nothing, widgets.days, owning(CALENDAR, 0x754, 0x758, 0x75C, 0x760))),
    export("O1C", SOURCE, "D1Ev", 0x419B90, 136, 0, end_source, ((),),
           (nothing, owning(SOURCE, 0x16C, 0x170, 0x174, 0x178, plain=0x17C))),
    export("O1C", CACHE, "11setCacheInsEPN3MWF6ObjMsgE", 0x403CF4, 122, MESSAGE, take_message, ((given,), (0,)),
           (PLAY, OTHER, took(PLAY))),
    export("O1C", CACHE, "8setImageEv", 0x40451A, 34, MESSAGE, show_image, ((),), (nothing, took(PLAY))),
    export("O1C", MENU, "12initMenuDataEP21CmnViewMenuItemStructP22CmnViewMenuExclusiveIF", 0x40D90E, 80, 4, load_menu,
           tuple((table, 0) for table in (*MENU_TABLES, 0))),
)


class CacheMachine(values.CompleteMachine, widgets.StepsMachine):
    silent = values.CompleteMachine.silent | {"_ZdaPv"}


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine = CacheMachine(fw_dev_dir)
    machine.bring_up_ui()
    machine.bring_up_thread_data(fw_dev_dir)
    machine.bring_up_resources()
    objects = {name: machine.widget(name) for name in (CALENDAR, CACHE, SOURCE)}
    objects |= {MENU: machine.alloc(first.WIDGET_BYTES), GIVEN: machine.alloc(8)}
    machine.run(icons.symbol(MENU, "C1Ev"), objects[MENU])
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E2400020", "cache-menu-replay.json", CACHE_EXPORTS, (CALENDAR, CACHE, SOURCE, MENU), start_machine,
                stand_ins=icons.STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
