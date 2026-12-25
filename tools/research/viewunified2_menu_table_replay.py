"""Replay exports of the ILCE-6400 2.00 viewUnified2.so that read and set the older menu tables.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay``. The menus are tables in the data of viewUnified2.so itself. The rule for
each export is its list of steps. The export must make the same calls, no others, and leave the same
memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_icon_update_replay as icons
from tools.research.libobj_widget_replay import Export, UiMachine
from tools.research.viewunified2_icon_update_replay import Recorder, Steps, symbol
from tools.research.viewunified2_value_update_replay import CompleteMachine, Prepare, Rule, Widgets, cases_of

MAP_DIR = icons.MAP_DIR
SHARDS = {"V1C": "V1C_menus_fn_settings.json"}
VU = icons.VU
HELPER, LAYERED, DATA = "CmnMenuTableUtil", "CmnZakoMenuUtil", "CmnViewMenuData"
TABLES = 0x950D20, 0xB05908, 0x950E8C  # three menus of the application in viewUnified2.so; the last one has layers
ITEM = "PK21CmnViewMenuItemStruct"
FILL = "12initMenuDataEPP15CmnViewMenuDataP21CmnViewMenuItemStruct"
CURRENT, COUNT, CHOSEN, HAS_ITEMS, BY_INDEX = 0x08, 0x1C, 0x64, 0x60, 0x74  # virtual functions of the menu data
TEXT, ICON, GUIDE = 0x38, 0x40, 0x9C  # virtual functions that return a resource number of an item


# --- steps -----------------------------------------------------------------------------------
def chosen_item(r: Recorder, data: int, item: int) -> int:
    """The item inside ``item`` on which the cursor stands."""
    return r.out(data, CHOSEN, item, r.slot(data, COUNT, item))[1]


def of_chosen_item(answer: Callable[[Recorder, int, int], int]) -> Rule:
    """Ask something about the chosen item, up to two levels below the current menu."""
    def rule() -> Steps:
        def steps(r: Recorder, w: int) -> int:
            data = r.machine.get(w)
            item = chosen_item(r, data, r.out(data, CURRENT)[1])
            if r.slot(data, HAS_ITEMS, item):
                item = chosen_item(r, data, item)
            return answer(r, data, item)

        return steps

    return rule


def number_of(r: Recorder, data: int, item: int) -> int:
    return r.call(symbol(DATA, "5getIdE" + ITEM), data, item)


def resource(slot: int) -> Rule:
    return of_chosen_item(lambda r, data, item: r.slot(data, slot, item))


def grey_steps(index: int, on: int) -> Steps:
    """Grey an item out or make it available. The result tells whether this changed anything."""
    def steps(r: Recorder, w: int) -> int:
        data = r.machine.get(w)
        item = r.out(data, BY_INDEX, index)[1]
        if bool(r.call(symbol(DATA, "13isItemGreyoutE" + ITEM), data, item)) == bool(on):
            return 0
        r.call(symbol(DATA, "10setGreyOutEP21CmnViewMenuItemStructb"), data, item, on)
        return 1

    return steps


def cursor_steps(number: int) -> Steps:
    """Move the cursor to the item with this number, first in the menu above it if that is another one."""
    def steps(r: Recorder, w: int) -> int:
        data = r.machine.get(w)
        current = r.out(data, CURRENT)[1]
        r.call(symbol(DATA, "16getSuperItemByIdEiPP21CmnViewMenuItemStruct"), data, number, bytes(4))
        above = r.machine.get(r.room(2))
        move = symbol(DATA, "16cursorMoveToByIdEi")
        if current and above:
            parent = number_of(r, data, above)
            if parent != number_of(r, data, current):
                r.call(move, data, parent)
        r.call(move, data, number)
        return int(bool(current and above))

    return steps


def third_steps() -> Steps:
    """Does the chosen item have items of its own?"""
    def steps(r: Recorder, w: int) -> int:
        data = r.machine.get(w + 4)
        current = r.out(data, CURRENT)[1]
        item = chosen_item(r, data, current) if current else 0
        return r.slot(data, HAS_ITEMS, item) if item else 0

    return steps


# --- cases -----------------------------------------------------------------------------------
def filled(name: str, table: int, *numbers: int) -> Prepare:
    """Load a menu of the application and move the cursor to these items."""
    def state(m: Any, w: Widgets) -> None:
        m.run(symbol(name, FILL), w[name], first.stored(m, struct.pack("<I", w[DATA])), VU + table)
        for number in numbers:
            m.run(symbol(DATA, "16cursorMoveToByIdEi"), w[DATA], number)

    return state


def export(name: str, method: str, va: int, size: int, rule: Rule, arguments: tuple[tuple[int, ...], ...],
           states: tuple[Prepare, ...], not_run: str = "") -> Export:
    return Export("V1C", symbol(name, method), va, size, cases_of(name, size, 0, rule, arguments, states), not_run)


def greyed(table: int) -> Prepare:
    """The first item of the menu is greyed out."""
    def state(m: Any, w: Widgets) -> None:
        filled(HELPER, table)(m, w)
        m.run(symbol(HELPER, "10setGreyoutEib"), w[HELPER], 0, 1)

    return state


DEEPER = ((3,), (3, 5))  # item 3 of the layered menu has the items 4, 5 and 6
MENUS = (*(filled(HELPER, table) for table in TABLES), *(filled(HELPER, TABLES[2], *numbers) for numbers in DEEPER))
MENU_EXPORTS: tuple[Export, ...] = (
    export(HELPER, "9getMenuIdEv", 0x3EAEFE, 112, of_chosen_item(number_of), ((),), MENUS),
    export(HELPER, "12getIconResIdEv", 0x3EAF6E, 120, resource(ICON), ((),), MENUS),
    export(HELPER, "14getStringResIdEv", 0x3EAFE6, 120, resource(TEXT), ((),), MENUS),
    export(HELPER, "13getGuideResIdEv", 0x3EB05E, 124, resource(GUIDE), ((),), MENUS),
    export(HELPER, "10setGreyoutEib", 0x3EACB4, 82, grey_steps, tuple((i, on) for i in (0, 1) for on in (0, 1)),
           (*MENUS, *(greyed(table) for table in TABLES))),
    export(HELPER, "9setCursorEi", 0x3EAD06, 108, cursor_steps, ((0,), (1,), (5,), (0x999,)), MENUS),
    export(LAYERED, "18hasThirdLayerItemsEv", 0x3ECBA6, 74, third_steps, ((),),
           (*(filled(LAYERED, table) for table in TABLES), *(filled(LAYERED, TABLES[2], *numbers) for numbers in DEEPER)),
           "a menu without a current item"),
)


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine = CompleteMachine(fw_dev_dir)
    machine.bring_up_ui()
    machine.bring_up_thread_data(fw_dev_dir)
    machine.bring_up_resources()
    objects = {name: machine.alloc(icons.OBJECT_BYTES) for name in (HELPER, LAYERED, DATA)}
    for name, address in objects.items():
        machine.run(symbol(name, "C1Ev"), address)
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E3700018", "menu-table-replay.json", MENU_EXPORTS, (HELPER, LAYERED, DATA), start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", icons.STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
