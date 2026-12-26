"""Replay exports of the ILCE-6400 2.00 libObj.so that keep overlays in step with the screen: icon guide, lines, cautions.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the steps of
``libobj_widget_steps_replay`` and the open layouts of ``libobj_layout_replay``. The rule for each export is
its list of steps. The export must make the same calls, no others, and leave the same memory. What a
called routine does inside is not a claim.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_layout_replay as layouts
from tools.research import libobj_widget_replay as first
from tools.research import libobj_widget_steps_replay as widgets
from tools.research import viewunified2_orientation_replay as base
from tools.research import viewunified2_playback_service_replay as services
from tools.research.libobj_widget_replay import Export, nothing
from tools.research.libobj_widget_steps_replay import GIVEN, OBJ, Prepare, Recorder, Steps, given

GUIDE, LINES, CAUTIONS = "LkmIconguide", "LkmLineout", "CautionRsrcMgrIF"
GUIDE_LAYER, LAYOUT_LAYER = 0x24, 0x984516C0  # field of the guide; widget number that stands for a whole layout
ID_OF, VALUE_OF = "_ZNK2ux6wgtsys10WidgetBase5getIDEv", "_ZNK2ux4core2ID8getValueEv"
LAYOUTS_OF = (layouts.LAYOUTER + "15getLayoutStatusENS_4core2IDERNS2_16TDoubleEndedListINS0_12LayoutStatusE"
              "NS2_13TLinkAccessorIS5_EEEE")
CLOSED_LAYER, HIDDEN = 3, 0xFFFFFFFF
ROW = 0x1C  # bytes for each line: on, held back, layer, and four numbers
CAUTION_LIBRARY = ("CautionRsrcConfig.so", "nflasha15", 0x16000000,
                   "ef4efa090db135ad8c82d50f6153b080afd5b9699f29cc725903741b70d116c0")
LAYERS = 4  # number of layers; the harness chose it
PREPARE_CAUTIONS = 0x3CC05D  # start-up routine that creates the manager of the caution resources


def signed(value: int) -> int:
    return value - (value >> 31 << 32)


# --- steps -----------------------------------------------------------------------------------
def close_steps(widget: int, layer: int) -> Steps:
    """A layout closes: forget the guide of another layer, and tell all widgets of the layout that ``widget`` belongs to."""
    def steps(r: Recorder, w: int) -> None:
        get, item = r.machine.get, widget

        def number(of: int) -> int:
            return r.call(VALUE_OF, r.call(ID_OF, of))

        def heads(index: int) -> bytes:
            return bytes(r.machine.uc.mem_read(r.room(index), 8))

        if get(w + GUIDE_LAYER) != layer:
            r.call("_ZN12LkmIconguide10clearResIDEv", w)
        r.word(GUIDE_LAYER, layer)
        while r.call(0x606810, item):
            item = r.call("_ZNK2ux6wgtsys6Widget9getParentEv", item)
        r.call(0x3CE68C, None)
        failed = r.call(LAYOUTS_OF, get(r.call(0x6067E4, item)), bytes(8))
        open_layouts = heads(1)
        if not failed:
            layout = r.call(0x3CE698, open_layouts)
            while layout:
                place = get(layout), get(layout + 4)
                top = r.call(layouts.WIDGET_OF, *place, LAYOUT_LAYER, None)
                if number(item) == number(top):
                    r.call(0x3CE6A0, None)
                    failed = r.call(layouts.WIDGETS_OF, *place, bytes(8))
                    members = heads(2)
                    if not failed:
                        member = r.call(0x3CE6AC, members)
                        while member:
                            r.slot(get(member + 4), 0x134)
                            member = r.call(0x3CE818, member)
                    r.call(0x3CE82C, members, get(widgets.GOT + 0x8F84))
                layout = r.call(0x3CE6BC, layout)
        r.call(0x3CE6D0, open_layouts, get(widgets.GOT + 0x6808))

    return steps


def line_steps(layer: int, line: int, on: int, *numbers: int) -> Steps:
    """Draw or remove a line around an area. It is held back while a visible layer above its own is open."""
    def steps(r: Recorder, w: int) -> None:
        get, put = r.machine.get, r.machine.put
        row = get(w + 0x18) + ROW * line
        put(row, on)
        put(row + 8, layer)
        for i, value in enumerate(numbers):
            put(row + 0xC + 4 * i, value)
        if get(w + 0x10) == 2:
            put(row + 4, 1)
        else:
            for above in range(signed(get(w + 0x20)) - 1, layer, -1):
                if r.call("_ZN14LkmLayerinfoIF14IsVisibleLayerEi", above) and get(get(w + 0xC) + 4 * above) != CLOSED_LAYER:
                    put(row + 4, 1)
                    break
        if not get(row + 4):
            if on == 1:
                r.slot(w, 0x20, line, *numbers)
            r.slot(w, 0x1C, on, line)
        if not on:
            put(row + 4, 0)
            put(row + 8, HIDDEN)

    return steps


def resource_steps(caution: int, kind: int) -> Steps:
    return lambda r, _w: r.slot(r.machine.get(r.machine.get(widgets.GOT + 0x7FFC)), 8, caution, kind)


# --- cases -----------------------------------------------------------------------------------
def member_of(group: int, layout: int, inside: bool) -> Prepare:
    """The argument is the top widget of an open layout, or a widget inside it."""
    def state(m: Any, w: dict[str, int]) -> None:
        error = m.alloc(8)
        top = m.run(layouts.WIDGET_OF, group, layout, LAYOUT_LAYER, error)
        if inside:
            found = m.alloc(8)
            m.run(layouts.WIDGETS_OF, group, layout, found)
            info = m.get(found)
            while m.get(info + 4) == top or not m.run("_ZNK2ux6wgtsys6Widget9getParentEv", m.get(info + 4)):
                info = m.must(OBJ + 0x3CE818 | 1, info)
            top = m.get(info + 4)
        m.put(w[GIVEN], top)

    return state


def then(*states: Prepare) -> Prepare:
    def state(m: Any, w: dict[str, int]) -> None:
        for step in states:
            step(m, w)

    return state


def lines(**values: int) -> Prepare:
    """Fields of the line drawer. ``above``: state of the highest layer. ``visible``: that layer is shown."""
    def state(m: Any, w: dict[str, int]) -> None:
        drawer = w[LINES]
        if "mode" in values:
            m.put(drawer + 0x10, values["mode"])
        if "visible" in values:
            layers = m.get(OBJ + 0x13EF198)
            m.uc.mem_write(m.get(layers + 0x10) + m.get(layers + 0xC) - 1, bytes((values["visible"],)))
        if "above" in values:
            m.put(m.get(drawer + 0xC) + 4 * (m.get(drawer + 0x20) - 1), values["above"])

    return state


MENUS = tuple(then(layouts.TWO_MENUS, member_of(layouts.MENU_GROUP, menu, inside))
              for menu in (layouts.MENU_A, layouts.MENU_B) for inside in (False, True))
AREA = 10, 20, 300, 200
OVERLAY_EXPORTS: tuple[Export, ...] = (
    widgets.export("O9R", GUIDE, "17notifyCloseLayoutEP20LayoutableWidgetBasei", 0x40F210, 248, 0, close_steps,
                   ((given, 0), (given, 1)), MENUS),
    widgets.export("O9R", LINES, "22reqestForceLineoutRectEiiiiiii", 0x41B47C, 202, 0, line_steps,
                   tuple((layer, line, on, *AREA) for layer in (0, 2) for line in (0, 1) for on in (0, 1, 2)),
                   (nothing, lines(mode=2), lines(visible=1), lines(visible=1, above=0), lines(visible=0, above=0))),
    widgets.export("O9R", CAUTIONS, "11GetResourceEtt", 0x3DAFE0, 36, 0, resource_steps,
                   tuple((caution, kind) for caution in (1, 0xA45, 0xE7E, 0xFFFF) for kind in (0, 1, 2)), (nothing,), static=True),
)


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    libraries = base.LIBS
    base.LIBS = (*libraries, CAUTION_LIBRARY)  # only this group needs it; the program loader looks here as well
    try:
        machine, _objects, _state = services.start_machine(fw_dev_dir)
        machine.must(OBJ + PREPARE_CAUTIONS)
    finally:
        base.LIBS = libraries
    machine.run("_ZN14LkmLayerinfoIF6CreateEi", LAYERS)
    objects = {name: machine.alloc(0x100) for name in (GUIDE, LINES, CAUTIONS)} | {GIVEN: machine.alloc(8)}
    machine.must(first.requests.VU_BASE + 0x4095E8 | 1, objects[GUIDE], 0)
    machine.must(first.requests.VU_BASE + 0x3FFA24 | 1, objects[LINES], 2)
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E2400023", "overlay-replay.json", OVERLAY_EXPORTS, (GUIDE, LINES), start_machine,
                stand_ins=(*services.STAND_INS, "CautionRsrcConfig.so loaded with the other libraries")),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
