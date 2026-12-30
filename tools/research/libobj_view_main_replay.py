"""Replay exports of the ILCE-6400 2.00 libObj.so that load and run a screen, and two of its widget base class.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the steps of
``libobj_widget_steps_replay`` and the original screens of ``viewunified2_view_life_replay``. The rule for
each export is its list of steps. The export must make the same calls, no others, and leave the same
memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_view_base_replay as screens
from tools.research import libobj_widget_replay as first
from tools.research import libobj_widget_steps_replay as widgets
from tools.research import viewunified2_view_life_replay as life
from tools.research.libobj_widget_replay import Export, nothing
from tools.research.libobj_widget_steps_replay import Prepare, Recorder, Steps, given

VIEW, WIDGET = "ViewBase", "LayoutableWidgetBase"
GET_VIEW, LOG = "_ZNK4View7getViewEv", "_Z17blogEventSequence15BlogViewOrModeli21BlogEventSequenceTypeiiii"
EVENT_ID, EVENT_PARAMETER = "_ZNK5Event5getIdEv", "_ZN5Event12getParameterEmm"
LOG_WITH_EVENT = LOG[:-1] + "P5Event"
FOLLOW_UP, SELECT, FIRST, OTHER = 0x90, 0xA0, 0xA4, 0xA8  # virtual functions of a screen
CURRENT_EVENT, LOADED = 0x14, 0x64  # fields of a screen
UNKNOWN = 0xFFFFFFFF
FRESH = 0xFFFFFFF6  # answer of 0x37D5B0 for a screen that was not loaded yet
FOCUS_EVENT = 0x11012001


def signed(value: int) -> int:
    return value - (value >> 31 << 32)


# --- steps: screens --------------------------------------------------------------------------
def load_steps() -> Steps:
    """Choose the state in which a screen opens. A screen that was loaded before starts from its last state."""
    def steps(r: Recorder, w: int) -> int:
        get, start = r.machine.get, struct.pack("<i", -1)
        element = signed(r.call("_ZN8ViewBase18getViewBootElementEv", w))
        fresh = r.call(0x37D5B0, w) == FRESH
        if fresh:
            r.slot(w, SELECT, start, start)
            model, state = get(r.room(1)), get(r.room(2))
            r.call(0x3EC048, w)
            if model != UNKNOWN and not r.call(0x3EBF8C, w, model):
                state = UNKNOWN
            if not r.slot(w, FIRST):
                state = UNKNOWN
            r.word(LOADED, state)
            if state == UNKNOWN:
                r.call("_ZN8ViewBase17setCautionTriggerEtb", w, r.call(0x3EC2B8, w), 1)
        else:
            r.slot(w, OTHER, get(w + LOADED).to_bytes(4, "little"))
            state = get(r.room(1))
        r.call(LOG, 1, r.call(GET_VIEW, w), 4 if fresh else 5, element >> 16, element & 0xFFFF, UNKNOWN, state)
        return state

    return steps


def main_steps(state: int, layout: int) -> Steps:
    """Handle the current event. If it was handled, let the screen choose its next state, and change to that."""
    def steps(r: Recorder, w: int) -> None:
        get = r.machine.get
        number, event = r.call(GET_VIEW, w), get(w + CURRENT_EVENT)
        if r.call(EVENT_ID, event) == FOCUS_EVENT:
            wanted = r.call(EVENT_PARAMETER, event, 0x21, 1)
            if wanted and r.call(0x3490E6, wanted) == number:
                r.call(0x3F6768)
        handled = r.call(0x3EDC7C, w, state, layout)
        if handled == 1:
            r.slot(w, FOLLOW_UP, state, layout)
            number, model = r.call(GET_VIEW, w), r.call(0x37D5B0, w)
            r.call(LOG_WITH_EVENT, 1, number, 0, model, get(state), get(layout), get(w + CURRENT_EVENT))
        r.call(0x3EBF38, w, state, layout)

    return steps


# --- steps: widgets --------------------------------------------------------------------------
def bind_steps(change: int, params: int) -> Steps:
    """Tell the widget around this one about a change, if it takes such news. The parameters are deleted then."""
    def steps(r: Recorder, w: int) -> None:
        parent = r.call("_ZNK2ux6wgtsys6Widget9getParentEv", w)
        if parent and r.slot(parent, 0x50) == 2 and r.slot(parent, 0x110, 0) == 1:
            r.slot(parent, 0x128, r.call("_ZNK2ux6wgtsys10WidgetBase5getIDEv", w), change, params)
        if params:
            r.call("_ZN9ParamListD1Ev", params)
            r.call(widgets.DELETE, params)

    return steps


def destroy_steps() -> Steps:
    """Delete what a widget owns: the list of its events, the color format and the pending events, and then its base class."""
    def steps(r: Recorder, w: int) -> int:
        get = r.machine.get
        r.word(0, get(widgets.GOT + 0x45E0) + 8)
        r.word(0x174, 0)
        if get(w + 0x160):
            r.slot(get(w + 0x160), 4)
            r.word(0x160, 0)
        if get(w + 0x184):
            r.call(0x3CBCF4)
            r.word(0x184, 0)
        events = w + 0x188
        at, end = r.call(0x412BDC, events), r.call(0x412BB8, events)
        while r.call(0x4129D8, at.to_bytes(4, "little"), end.to_bytes(4, "little")):
            event = get(r.call(0x4129E8, at.to_bytes(4, "little")) + 4)
            if event:
                r.call("_ZN5EventD1Ev", event)
                r.call(widgets.DELETE, event)
            r.call(0x4129F2, at.to_bytes(4, "little"), 0)
            at = get(r.room(0))
        r.call(0x3EDAA4, w + 0x1A0)
        r.call(0x4130EA, events)
        r.call(0x40917C, w + 0x164)
        r.call(0x3FE8A4, w)
        return w

    return steps


# --- cases -----------------------------------------------------------------------------------
def event_of(number: int, *params: tuple[int, int]) -> Prepare:
    """Each screen has this event as its current one. ``params``: identifier and value."""
    def state(m: Any, w: dict[str, int]) -> None:
        event = m.must(m.allocators[widgets.NEW], 0x10)
        m.run("_ZN5EventC1Emhh", event, number, 1, 0)
        for name, value in params:
            entry = m.must(m.allocators[widgets.NEW], 0x14)
            m.must(widgets.OBJ + 0x345604 | 1, entry, value)
            m.run("_ZN5Event12addParameterEmP9ParamBase", event, name, entry)
        for screen in life.SCREENS:
            m.put(w[screen] + CURRENT_EVENT, event)

    return state


def then(*states: Prepare) -> Prepare:
    def state(m: Any, w: dict[str, int]) -> None:
        for step in states:
            step(m, w)

    return state


def fields(**values: int) -> Prepare:
    """Write words of each screen: ``w64=3`` puts 3 at offset 0x64."""
    def state(m: Any, w: dict[str, int]) -> None:
        for screen in life.SCREENS:
            for name, value in values.items():
                m.put(w[screen] + int(name[1:], 16), value)

    return state


def second_answer(_m: Any, w: dict[str, int]) -> int:
    return w[life.ANSWER] + 4


PLAIN = event_of(0x11010001)
MAIN = (PLAIN, event_of(FOCUS_EVENT), event_of(FOCUS_EVENT, (0x21, 0)), event_of(0x11012007), event_of(0x1100400B))
VIEW_EXPORTS: tuple[Export, ...] = (
    screens.on_screens("6onLoadEv", 0x3EC2C6, 210, load_steps, ((),),
                       (PLAIN, then(PLAIN, fields(w4=3)), then(PLAIN, fields(w4=3, w64=2)))),
    screens.on_screens("4MainEPiS0_", 0x3EDDC4, 152, main_steps, ((screens.answer, second_answer),), MAIN),
)


def child_of(parent: str) -> Prepare:
    return lambda m, w: void(m.run("_ZN2ux6wgtsys6Widget9setParentERNS0_10WidgetBaseE", w[WIDGET], w[parent]))


def void(_value: Any) -> None:
    pass


def with_events(count: int, colors: bool = False) -> Prepare:
    """The widget has ``count`` events to handle. ``colors``: it chose the color format of its images as well."""
    def state(m: Any, w: dict[str, int]) -> None:
        for i in range(count):
            m.run("_ZN20LayoutableWidgetBase13attachEventIdEi", w[WIDGET], EVENTS[i])
            event = 0
            if i != 1:  # an entry without event is allowed
                event = m.must(m.allocators[widgets.NEW], 0x10)
                m.run("_ZN5EventC1Emhh", event, EVENTS[i], 1, 0)
            m.run("_ZN20LayoutableWidgetBase20sendLocalEventToSelfEmP5Event", w[WIDGET], EVENTS[i], event)
        if colors:
            m.run("_ZN20LayoutableWidgetBase11setRGBA8888Ev", w[WIDGET])

    return state


NODE = "PAS_NodeBind"  # the only class of the application that takes news of its children
PARENTS = {NODE: 0x5BC574, "ACT_IconCautionSteady": 0x50B71C, "PAS_DialSelect": 0x567BDC}
EVENTS = FOCUS_EVENT, 0x11010001, 0x11012007
CHANGES = tuple((change, params) for change in (1, 3) for params in (0, given))
MAIN_EXPORTS: tuple[Export, ...] = (
    *VIEW_EXPORTS,
    widgets.export("O1B", WIDGET, "14callBindUpdateEjP9ParamList", 0x4125AC, 94, 0, bind_steps, CHANGES,
                   tuple(then(widgets.give_params, place) for place in (nothing, *map(child_of, PARENTS)))),
    widgets.export("O1B", WIDGET, "D2Ev", 0x4130F8, 208, 0, destroy_steps, ((),),
                   (nothing, with_events(1), with_events(3, True))),
)


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine, objects, _state = screens.start_machine(fw_dev_dir)
    config = machine.run("getConfig")
    for screen in life.SCREENS:
        machine.run("_ZN8ViewBase9setConfigEP11AppConfigIF", objects[screen], config)
    objects |= {name: machine.alloc(0x8000) for name in (WIDGET, *PARENTS)}
    machine.run("_ZN20LayoutableWidgetBaseC2Ev", objects[WIDGET])
    for name, constructor in PARENTS.items():
        machine.must(first.requests.VU_BASE + constructor | 1, objects[name], 0)
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E2400022", "view-main-replay.json", MAIN_EXPORTS, (*life.SCREENS, WIDGET), start_machine,
                stand_ins=screens.BATCHES[0].stand_ins),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
