"""Replay exports of the ILCE-6400 2.00 viewUnified2.so: main step and configuration of a screen, places for remote control.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay`` and the original screens of ``viewunified2_view_life_replay``. The rule
for each export is its list of steps. The export must make the same calls, no others, and leave the same
memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, Callable, Iterator

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_hdmi_mode_replay as displays
from tools.research import viewunified2_icon_update_replay as icons
from tools.research import viewunified2_orientation_replay as base
from tools.research import viewunified2_setting_save_replay as saving
from tools.research import viewunified2_view_life_replay as life
from tools.research.libobj_widget_replay import Case, Export, UiMachine, nothing
from tools.research.viewunified2_icon_update_replay import Recorder, Steps, symbol
from tools.research.viewunified2_value_update_replay import Prepare, Rule, Widgets

MAP_DIR = icons.MAP_DIR
SHARDS = life.SHARDS
VU, OBJ = icons.VU, icons.OBJ
VIEW, REMOTE, DATA = "ViewBaseProduct", saving.REMOTE, saving.DATA
CURRENT_EVENT = 0x14  # field of a screen
SETTINGS, NUMBER_OF = 0x158350, 0x15820C  # the table of camera settings; the value of a parameter
PARAMETER = "_ZN8ViewBase17GetEventParameterEmm"
PRINT, PRINTER = "testmode_debugPrint", VU + 0x7877C0
MOVES = {0xF01: 0, 0xF03: 2, 0xF05: 4, 0xF07: 6, 0xF09: 8, 0xF0A: 9}  # events that move the highlight, with the direction
ANY_VIEW_EVENT = 0x11FFF001
CHANGE_SETTING, MENU_ACTION, FOCUS_FRAME, LAYOUT_EVENT = 0xF0B, 0xF0C, 0xF0D, 0x11014003
VALUES = 23  # parameters of a change of a setting
FLAGS = ((0x28, True, 2), (0x2C, False, 4), (0x30, True, 8), (0x34, False, 0x10), (0x38, True, 0x20))
# What to do with a setting: virtual function of the table, and how many of the values 6, 7, 8, 9, 10 it gets.
ACTIONS = {0x4C: 0, 0x3C: 1, 0x48: 1, 0x44: 3, 0x40: 5}
ACTION_TABLE = 0x2F3082  # eight half distances to the code of an action
ACTION_CODE = {0x2F308A: 0x4C, 0x2F3096: 0x3C, 0x2F309C: 0x44, 0x2F30AE: 0x40, 0x2F30DC: 0x48}
KINDS, PLACES, STATES = 0x80, 0x8C, 0x98  # lists of the remote helper


# --- steps: main step --------------------------------------------------------------------------
def parameter(r: Recorder, w: int, index: int) -> int:
    return r.call(PARAMETER, w, index, 1)


def layout_event(r: Recorder, w: int) -> None:
    r.call(PRINT, 1, 8, 0, VU + 0x787704, PRINTER, 0xFE)
    r.call(0x2F1B3C, w, r.call("_ZNK8ViewBase17GetEventParamListEv", w))
    r.call("_ZN8ViewBase12layoutChangeEv", w)
    if r.call("_ZN19LkmLayoutModeMngrIF13GetLayoutModeEi", 0) == 7:
        if r.call(0x417B20, r.call("_ZN19CmnViewBigModelUtil11getInstanceEv")) and not r.call(0x401844):
            r.call(PRINT, 1, 8, 0, VU + 0x787741, PRINTER, 0x107)
            r.call(displays.LEAVE_FINDER, r.call(symbol(displays.CONTROL, "11getInstanceEv")))


def menu_action(r: Recorder, w: int) -> None:
    what, page, item = (parameter(r, w, i) for i in range(3))
    kind = r.call(NUMBER_OF, what) if what else -1
    if kind == 0:
        r.call(0x3EF7B8)
    elif kind == 1 and page and item:
        number = r.call(NUMBER_OF, page)
        r.call(0x3F435C, number, r.call(NUMBER_OF, item) & 0xFF)


def focus_frame(r: Recorder, w: int) -> None:
    what = parameter(r, w, 1)
    routine = {1: 0x3141C0, 2: 0x314248}.get(r.call(NUMBER_OF, what)) if what else None
    if routine:
        r.call(routine, r.call("_ZN13CmnViewAfDraw11getInstanceEv"))


def change_setting(r: Recorder, w: int) -> None:
    """Ask the state of a setting, write it to the log, and do what value 4 says with the setting of value 3."""
    table = r.call(SETTINGS, w)
    given = []
    for i in range(VALUES):
        found = parameter(r, w, i)
        given.append(r.call(NUMBER_OF, found) if found else None)
    value = [number or 0 for number in given]
    setting, more = value[3], value[6]
    state = now = 0
    if given[3] is not None:
        state = r.slot(table, 0x24, setting)
        for function, with_more, bit in FLAGS:
            if r.slot(table, function, setting, *((more,) if with_more else ())):
                state = (state | bit) & 0xFFFF
        now = r.out(table, 0x0C, setting)[1]
    shown = [half(number) for number in (value[4], setting, more, value[7], value[8], state, now)]
    r.call("_ZN13BackupManager14view_test_blogEasssssss", -0x3F, *shown)
    if 8 <= value[4] <= 15:
        code = ACTION_TABLE + 2 * r.machine.uc.mem_read(VU + ACTION_TABLE + value[4] - 8, 1)[0]
        action = ACTION_CODE.get(code)
        if action:
            r.slot(table, action, setting, *value[6:6 + ACTIONS[action]])


def half(number: int) -> int:
    """The low 16 bits as a signed number."""
    return (number & 0xFFFF ^ 0x8000) - 0x8000


def other_event(state: int, layout: int) -> Callable[[Recorder, int], None]:
    def steps(r: Recorder, w: int) -> None:
        get = r.machine.get
        if r.call("_ZNK5Event5getIdEv", get(w + CURRENT_EVENT)) == get(get(VU + saving.OFFSET_TABLE + 0xA894)):
            r.slot(w, 0x120)
        r.call(0x2F2D3A, w)
        r.call(SETTINGS, w)
        found = r.call("_ZN5Event12getParameterEmm", get(w + CURRENT_EVENT), 0x12, 1)
        if found:
            r.slot(w, 0xC8, r.call(NUMBER_OF, found))
        r.slot(w, 0xEC)
        r.slot(w, 0xF4, state, layout)
        r.slot(w, 0xF0)

    return steps


def main_steps(state: int, layout: int) -> Steps:
    """The events that every screen handles in the same way. All others go to the functions of the screen."""
    def steps(r: Recorder, w: int) -> None:
        event = r.call("_ZNK8ViewBase10GetEventIdEv", w)
        if event in MOVES:
            r.call(symbol(VIEW, "18UpdateHighlightPosE21HighlightKeyDirection"), w, MOVES[event])
        else:
            {LAYOUT_EVENT: layout_event, MENU_ACTION: menu_action, FOCUS_FRAME: focus_frame,
             CHANGE_SETTING: change_setting}.get(event, other_event(state, layout))(r, w)

    return steps


def configure(config: int) -> Steps:
    return lambda r, w: life.void(r.call("_ZN8ViewBase9setConfigEP11AppConfigIF", w, config))


# --- steps: remote control -----------------------------------------------------------------------
def place_steps(view: int) -> Steps:
    """Collect the places of all frames in the menu of the remote helper and ask a model to send them."""
    def steps(r: Recorder, w: int) -> None:
        get = r.machine.get
        params = r.machine.alloc(0x14)
        r.call("_ZN9ParamListC1Ej", params, 0)
        item = place = 0
        for i in range(r.slot(get(w + 0xD4), 0x20, get(w + 0xC8))):
            item = r.out(get(w + 0xD4), 0x64, get(w + 0xC8), i, start=item)[1]
            if not item:
                continue
            number = r.call(symbol(DATA, "5getIdEPK21CmnViewMenuItemStruct"), get(w + 0xD4), item)
            if r.call(0x32C540, w, number):
                r.call(0x330E08, w, view, number, struct.pack("<I", place))
                place = get(r.room(3))
                for offset, value in ((KINDS, 3), (PLACES, place), (STATES, 0)):
                    r.call(0x230BA4, w + offset, struct.pack("<I", value))
        if r.call(0x230824, w + STATES):
            for offset, name in ((KINDS, 0x103), (PLACES, 0x104), (STATES, 0x105)):
                r.call(0x230C6A, None, w + offset)
                copy = bytes(r.machine.uc.mem_read(r.room(0), 12))
                entry = r.machine.alloc(0x1C)
                r.call("_ZN13PrmNumberListC1ESt6vectorIjSaIjEE", entry, copy)
                r.call("_ZN9ParamList3addEmP9ParamBase", params, name, entry)
                r.call(0x23094A, copy)
            r.call("_ZN8ViewBase19requestModelExecuteEPKcmP9ParamList", view, VU + 0x6688D8, 4, params)
        else:
            r.call("_ZN9ParamListD1Ev", params)

    return steps


# --- cases ---------------------------------------------------------------------------------------
def event_of(number: int, *params: tuple[int, int]) -> Prepare:
    """Each screen has this event as its current one. ``params``: identifier and value."""
    def state(m: Any, w: Widgets) -> None:
        event = m.alloc(0x10)
        m.run("_ZN5EventC1Emhh", event, number, 1, 0)
        for name, value in params:
            entry = m.alloc(0x14)
            m.must(OBJ + icons.NUMBER_PARAM | 1, entry, value)
            m.run("_ZN5Event12addParameterEmP9ParamBase", event, name, entry)
        for screen in life.SCREENS:
            m.put(w[screen] + CURRENT_EVENT, event)

    return state


def on_screens(method: str, va: int, size: int, rule: Rule, arguments: Callable[[Any, Widgets], tuple[int, ...]],
               states: tuple[Prepare, ...], not_run: str = "") -> Export:
    """Run the export on each of the original screens."""
    def cases() -> Iterator[Case]:
        for screen in life.SCREENS:
            for state in states:
                yield Case(state, lambda m, w, screen=screen: (w[screen], *arguments(m, w)),
                           lambda m, w, screen=screen: icons.by_steps(m, w[screen], size, 0, rule(*arguments(m, w)), None))

    return Export("V1A", symbol(VIEW, method), va, size, cases, not_run)


def two_words(_m: Any, w: Widgets) -> tuple[int, ...]:
    return w[life.ANSWER], w[life.ANSWER] + 4


def config_of(_m: Any, w: Widgets) -> tuple[int, ...]:
    return (w[CONFIG],)


def empty_menu(m: Any, w: Widgets) -> None:
    """The remote helper stands on an item without items of its own."""
    helper, found = w[REMOTE], first.stored(m, bytes(4))
    data = m.get(helper + 0xD4)
    m.must(m.get(m.get(data) + 0x64), data, m.get(helper + 0xC8), 0, found)
    m.put(helper + 0xC8, m.get(found))


CONFIG = "configuration"
MAIN_EVENTS = (*map(event_of, MOVES), event_of(LAYOUT_EVENT), event_of(0x11010001), event_of(0x11010001, (0x12, 3)),
               event_of(MENU_ACTION), event_of(MENU_ACTION, (0, 0)), event_of(MENU_ACTION, (0, 1)),
               event_of(MENU_ACTION, (0, 1), (1, 5)), event_of(MENU_ACTION, (0, 2)), event_of(ANY_VIEW_EVENT),
               *(event_of(FOCUS_FRAME, *params) for params in ((), ((1, 2),), ((1, 3),))), event_of(CHANGE_SETTING),
               *(event_of(CHANGE_SETTING, (3, setting), (4, 7), (6, 1)) for setting in (0x48, 3, 0xAE, 7, 0x169)),
               *(event_of(CHANGE_SETTING, (3, 0x48), (4, action), (6, 1), (7, 2), (8, 3), (9, 4), (10, 5))
                 for action in range(8, 17)))
NOT_RUN = ("two commands that write files or storage (a byte of the feature table, and /tmp/view_vdf.bin); "
           "leaving the viewfinder when layout mode 7 begins")
MAIN_EXPORTS: tuple[Export, ...] = (
    on_screens("9setConfigEP11AppConfigIF", 0x2F1488, 12, configure, config_of, (nothing,)),
    on_screens("11ProductMainEPiS0_", 0x2F2DF4, 920, main_steps, two_words, MAIN_EVENTS, NOT_RUN),
    Export("V1A", symbol(REMOTE, "35requestNewCoordinatesDuringMovementEP15ViewBaseProduct"), 0x335EAC, 424, lambda: iter(
        Case(state, lambda m, w: (w[REMOTE], w["ViewIRShooting"]),
             lambda m, w: icons.by_steps(m, w[REMOTE], 424, KINDS, place_steps(w["ViewIRShooting"]), None))
        for state in (nothing, empty_menu))),
)


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine, objects, _state = life.start_machine(fw_dev_dir)
    displays.finish_services(machine)
    objects |= {REMOTE: machine.alloc(0x100), CONFIG: machine.run("getConfig")}
    limit, base.BUDGET = base.BUDGET, saving.MENU_BUDGET
    try:
        machine.run(symbol(REMOTE, "C1Ev"), objects[REMOTE])
    finally:
        base.BUDGET = limit
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E3700025", "product-main-replay.json", MAIN_EXPORTS, (*life.SCREENS, REMOTE), start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", displays.STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
