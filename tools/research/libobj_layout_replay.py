#!/usr/bin/env python3
"""Replay libObj.so exports that open, switch and search original screen layouts of the camera.

The original start-up routines register the widget classes, and the original resource files of the updater
describe the screens. The rule for an export is its list of steps, as in ``viewunified2_icon_update_replay``.
The harness runs the steps one by one with the original routines, undoes them, and then the export must make
the same calls, no others, and leave the same memory. What a called routine does inside is not a claim.

Python rather than Rust: it extends that Python tool and drives the Python Unicorn bindings.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.libobj_layout_replay --write   # replay, ledger, shards
    python -m tools.research.libobj_layout_replay --replay  # replay, compare with the ledgers
    python -m tools.research.libobj_layout_replay --check   # offline ledger and shard check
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
from tools.research.libobj_widget_replay import OBJ, Export, base, nothing  # noqa: E402
from tools.research.libobj_widget_steps_replay import Prepare, Recorder, Rule, Steps, export  # noqa: E402

SHARDS = first.SHARDS | {"O2D": "O2D_renderer_display.json"}
DATA_FILES = widgets.StepsMachine.data_files | {
    "viewGlobalMenu.uxc": "3e711d9051b499475b2faa1f82b1a27a5c333a29b8dd43ec1b89d66f08857ae6",
    "LayoutMaster_Menu.uxc": "2979f6a373bd63757ce587fef1e2e7c35406874cd76539d6712b426cb9efe484",
    "viewmovierecpatch.uxc": "49e3f8c94ae13efc2c0787a5a029149de3f188fd103fe61d4e2749009ac516b3",
}
LAYOUTER = "_ZN2ux6wgtlay14WidgetLayouter"
PARTS = "PNS2_16TDoubleEndedListINS0_23AnimationPartsConverterENS2_13TLinkAccessorIS9_EEEE"  # type of a list argument
CONVERTER = "ENS_4core2IDEPFPNS0_20LayoutGroupConverterEvEjj"  # layer, group function and the numbers
START_LAYOUTS, REGISTER_CLASSES = 0x5CB701, (0x39AE81, 0x39B169, 0x3A66D5)  # libObj.so; viewUnified2.so
UTILITIES, BACKUPS, LOOKS = 0x3FDA39, 0x41871D, "_ZN11LookManager6CreateEP14UtilityManager"
GET_LAYOUTER, OPEN, SWITCH, REPORT = 0x5CA2A0, 0x5C753C, 0x5C73A8, 0x5C7D10
FIRST, LAST, AFTER, BEFORE = range(4)  # places in the order of the open layouts of a layer
LAYER, TOP_LAYER = 0x863F5760, 0xD1391F90  # numbers of the layers that the original start-up creates
GLOBAL_MENU, MENU_GROUP = icons.VU + 0x1F95F1, 0xB5938F55  # function that builds the converter of a group; its number
MOVIE, MOVIE_GROUP = icons.VU + 0x5F8AC5, 0xE69EF748
MENU_A, MENU_B, MENU_C, MOVIE_A = 0x1D73C8E0, 0x8DD75253, 0x2ECBED31, 0x276DFFCF  # layouts in these groups
HIGHLIGHT, HIGHLIGHTS = "_ZN16HighlightManager", "HighlightManagerCustom"
CREATE_HIGHLIGHTS, PREPARE_HIGHLIGHTS = 0x3F53A1, 0x3F55C9  # in viewUnified2.so
SURFACES = 4  # layouts that the manager can follow at once; the harness chose this number
ITEMS, ITEM_COUNT, CURRENT_ITEM, FRAME, ROWS, CURRENT = 0x08, 0x0C, 0x10, 0x14, 0x18, 0x1C  # fields of the manager
ITEM, ITEM_LIMIT, NO_ITEM = 0x2C, 150, 0xFFFFFFFF
WIDGET_OF = LAYOUTER + "9getWidgetEjjjRNS0_9ErrorCodeE"
WIDGETS_OF = LAYOUTER + "13getWidgetListEjjRNS_4core16TDoubleEndedListINS0_10WidgetInfoENS2_13TLinkAccessorIS4_EEEE"
WIDGET_MODE = "_ZNK2ux6wgtsys6Widget7getModeEv"
TRACE, FAILURE = 0x41B7EE, 0xFFFFFF80  # writes an entry of the camera's log; class of its error entries
HAS_ITEMS, COUNT_ITEMS, ITEM_AREA, PRESS_ITEM, DRAW_ITEM = 0x17C, 0x180, 0x184, 0x188, 0x18C  # virtual functions of a widget
UNKNOWN = 0x1234  # no layout has this number


# --- steps -----------------------------------------------------------------------------------
def open_layout(place: int, line: int) -> Rule:
    """Open a layout at a place in the order of its layer, then report the result."""
    def rule(layer: int, group: int, number: int, *rest: int) -> Steps:
        beside = rest[:-2] or (0, 0)  # group and layout next to which the new one goes
        trigger, parts = rest[-2:]

        def steps(r: Recorder, _w: int) -> int:
            result = r.call(OPEN, r.call(GET_LAYOUTER), place, layer, group, number, trigger, parts, *beside)
            r.call(REPORT, result, 9, line, number, trigger)
            return result

        return steps

    return rule


def switch_layout(place: int, line: int) -> Rule:
    """Open one layout and close another one, then report the result for both."""
    def rule(layer: int, group: int, number: int, old_group: int, old_number: int, trigger: int, parts: int,
             old_trigger: int, old_parts: int) -> Steps:
        def steps(r: Recorder, _w: int) -> int:
            result = r.call(SWITCH, r.call(GET_LAYOUTER), place, layer, group, number, old_group, old_number, trigger,
                            parts, old_trigger, old_parts)
            r.call(REPORT, result, 9, line, number, trigger)
            r.call(REPORT, result, 9, line + 1, old_number, old_trigger)
            return result

        return steps

    return rule


def row_of(r: Recorder, surface: int) -> int:
    """A surface's row: group, layout, chosen widget and item, kind, drawn by itself, way of drawing."""
    return r.get(ROWS) + 0x20 * surface


def chosen_widget(r: Recorder, surface: int, line: int) -> tuple[int, bool]:
    """Find the widget of the chosen item. A failure goes to the log."""
    group, layout, name, item = r.machine.words(row_of(r, surface), 4)
    widget = r.call(WIDGET_OF, group, layout, name, None)
    failure = r.answer(3)[0]
    if failure:
        r.call(TRACE, FAILURE, 2, line, 4, surface, name, item, failure)
    return widget, not failure


def list_items(surface: int) -> Steps:
    """Collect the selectable items of all shown widgets of the surface's layout."""
    def steps(r: Recorder, w: int) -> None:
        table = r.get(ITEMS)
        for i in range(ITEM_LIMIT):
            r.call(0x409780, table + ITEM * i)
        if not r.call(0x409A04, w, surface):
            return
        group, layout = r.machine.words(row_of(r, surface), 2)
        r.call(0x3CE6A0, None)
        failure = r.call(WIDGETS_OF, group, layout, None)
        found = struct.pack("<2I", *r.answer(2, 2))
        if failure:
            r.call(TRACE, FAILURE, 3, 0x198, 4, surface, group, layout, failure)
        else:
            r.word(ITEM_COUNT, 0)
            node = r.call(0x3CE6AC, found)
            while node:
                name, widget = r.machine.words(node, 2)
                if r.call(WIDGET_MODE, widget) == 0 and r.slot(widget, HAS_ITEMS):
                    for item in range(r.slot(widget, COUNT_ITEMS)):
                        entry = table + ITEM * r.get(ITEM_COUNT)
                        r.machine.uc.mem_write(entry, struct.pack("<2I", name, item))
                        r.slot(widget, ITEM_AREA, item, entry + 8)
                        r.word(ITEM_COUNT, r.get(ITEM_COUNT) + 1)
                node = r.call(0x3CE818, node)
        r.call(0x3CE82C, found, r.machine.get(widgets.GOT + 0x8F84))

    return steps


def show_target(surface: int) -> Steps:
    """Put the frame on the chosen item, or let the widget draw the item itself."""
    def steps(r: Recorder, w: int) -> None:
        current, frame, row = surface == r.get(CURRENT), r.get(FRAME), row_of(r, surface)
        if not r.slot(w, 0x1C, surface):
            if current:
                r.slot(frame, 0xAC, 0)
            return
        widget, found = chosen_widget(r, surface, 0x277)
        if not found:
            return
        if not widget:
            if current:
                r.slot(frame, 0xAC, 0)
            return
        if not r.slot(widget, HAS_ITEMS):
            return
        item = r.machine.get(row + 0xC)
        r.call(0x409768, None)
        r.slot(widget, ITEM_AREA, item, None)
        area, alone = r.answer(2, 8)[4:], r.machine.uc.mem_read(r.room(2) + 0x20, 1)[0]
        if alone:
            r.machine.put(row + 0x18, 1 if current else 3)
        if current:
            r.slot(frame, 0xA0, *area)
            r.slot(frame, 0xAC, 0 if alone else 1)
        if alone:
            r.slot(widget, DRAW_ITEM, item, r.machine.get(row + 0x18))
            r.machine.uc.mem_write(row + 0x14, b"\1")

    return steps


def move_highlight(surface: int, key: int) -> Steps:
    """Keys 0, 2, 4 and 6 choose another item, 8 presses the chosen one and 9 lets it go."""
    def steps(r: Recorder, w: int) -> None:
        if not r.slot(w, 0x18, surface) or key not in (0, 2, 4, 6, 8, 9):
            return
        row = row_of(r, surface)
        if key < 8:
            item = r.slot(w, 0x20, r.machine.get(row + 0x10), key)
            if item == NO_ITEM:
                return
            r.machine.put(row + 0x18, 0)
            r.call(HIGHLIGHT + "19clearSelfDrawTargetEi", w, surface)
            r.word(CURRENT_ITEM, item)
            for i, value in enumerate(r.machine.words(r.get(ITEMS) + ITEM * item, 2)):
                r.machine.put(row + 8 + 4 * i, value)
            r.call(HIGHLIGHT + "12updateTargetEi", w, surface)
        else:
            if r.get(CURRENT_ITEM) == NO_ITEM:
                return
            widget, _found = chosen_widget(r, surface, 0x239 if key == 8 else 0x24E)
            if not widget:
                return
            r.slot(widget, PRESS_ITEM, r.machine.get(r.get(ITEMS) + ITEM * r.get(CURRENT_ITEM) + 4), int(key == 8))
        r.slot(w, 0x34, surface, key)

    return steps


def follow_layout(surface: int, group: int, layout: int, kind: int) -> Steps:
    """Follow a layout that opened (kind 1: closed) and highlight its default item."""
    def steps(r: Recorder, w: int) -> None:
        r.call(TRACE, 0, 0, 0x5D, 4, surface, group, layout, kind)
        if kind == 1:
            r.call(HIGHLIGHT + "17notifyCloseLayoutEi", w, surface)
            return
        current = r.get(CURRENT)
        row, old = row_of(r, surface), row_of(r, current)
        if [group, layout] in (list(r.machine.words(row, 2)), list(r.machine.words(old, 2))):
            return
        if current < surface:
            r.machine.put(old + 0x18, 3 if r.machine.uc.mem_read(old + 0x14, 1)[0] else 0)
            r.call(HIGHLIGHT + "19clearSelfDrawTargetEi", w, current)
            r.call(TRACE, 0, 1, 0x7C, 2, surface, r.get(CURRENT))
            r.word(CURRENT, surface)
        else:
            r.machine.put(row + 0x18, 0)
            r.call(HIGHLIGHT + "19clearSelfDrawTargetEi", w, surface)
        for offset, value in ((0, group), (4, layout), (0x10, kind)):
            r.machine.put(row + offset, value)
        r.slot(w, 0x38, surface)
        r.call(HIGHLIGHT + "12updateTargetEi", w, surface)
        r.slot(w, 0x24, surface)

    return steps


def choose_default(surface: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.slot(w, 0x38, surface)
        r.call(HIGHLIGHT + "12updateTargetEi", w, surface)

    return steps


def refresh_items(surface: int) -> Steps:
    """List the items again and look the chosen one up. A lost item gives way to the default."""
    def steps(r: Recorder, w: int) -> None:
        row = row_of(r, surface)
        item = r.machine.words(row + 8, 2)
        r.machine.put(row + 0x18, 0)
        r.call(HIGHLIGHT + "19clearSelfDrawTargetEi", w, surface)
        r.call(HIGHLIGHT + "21getHighlightInfoTableEi", w, surface)
        found = r.call(HIGHLIGHT + "19highlightInfoSearchEjj", w, *item)
        r.word(CURRENT_ITEM, found)
        if found == NO_ITEM:
            r.slot(w, 0x38, surface)
        r.call(HIGHLIGHT + "12updateTargetEi", w, surface)

    return steps


# --- states ----------------------------------------------------------------------------------
def opened(*layouts: tuple[int, int]) -> Prepare:
    """Open original screens the way the camera does it."""
    def state(m: Any, _w: dict[str, int]) -> None:
        for group, number in layouts:
            m.run(LAYOUTER + "9openFirst" + CONVERTER + PARTS, LAYER, group, number, 0, 0)

    return state


TWO_MENUS = opened((GLOBAL_MENU, MENU_A), (GLOBAL_MENU, MENU_B))
OPENINGS = ((LAYER, GLOBAL_MENU, MENU_A), (LAYER, GLOBAL_MENU, MENU_C), (LAYER, MOVIE, MOVIE_A),
            (LAYER, GLOBAL_MENU, UNKNOWN), (TOP_LAYER, GLOBAL_MENU, MENU_C))
OPEN_CASES = tuple((*opening, trigger, 0) for opening in OPENINGS for trigger in (0, 5))
BESIDE_CASES = tuple((*opening, MENU_GROUP, neighbour, 0, 0) for opening in OPENINGS for neighbour in (MENU_A, MENU_B, UNKNOWN))
SWITCH_CASES = tuple((*opening, MENU_GROUP, old, 0, 0, trigger, 0) for opening in OPENINGS
                     for old, trigger in ((MENU_A, 0), (MENU_B, 5), (UNKNOWN, 0)))


def layouter(method: str, va: int, size: int, rule: Rule, arguments: widgets.Arguments, states: tuple[Prepare, ...],
             more: str = "", end: str = "") -> Export:
    return export("O1B", "", method + CONVERTER + more + PARTS + end, va, size, 0, rule, arguments, states, owner=LAYOUTER,
                  static=True)


OPEN_EXPORTS: tuple[Export, ...] = (
    layouter("9openFirst", 0x5CA2B8, 64, open_layout(FIRST, 0xA8), OPEN_CASES, (nothing, TWO_MENUS)),
    layouter("8openLast", 0x5CA2F8, 66, open_layout(LAST, 0xAF), OPEN_CASES, (nothing, TWO_MENUS)),
    layouter("10openBefore", 0x5CA33A, 78, open_layout(BEFORE, 0xB6), BESIDE_CASES, (nothing, TWO_MENUS), "jj"),
    layouter("9openAfter", 0x5CA388, 78, open_layout(AFTER, 0xBD), BESIDE_CASES, (nothing, TWO_MENUS), "jj"),
    layouter("11switchFirst", 0x5CA584, 110, switch_layout(FIRST, 0xE7), SWITCH_CASES, (nothing, TWO_MENUS),
             "jj", "jSD_"),
    layouter("10switchLast", 0x5CA5F2, 110, switch_layout(LAST, 0xEF), SWITCH_CASES, (nothing, TWO_MENUS),
             "jj", "jSD_"),
    layouter("12switchBefore", 0x5CA660, 110, switch_layout(BEFORE, 0xF7), SWITCH_CASES, (nothing, TWO_MENUS),
             "jj", "jSD_"),
    layouter("11switchAfter", 0x5CA6CE, 112, switch_layout(AFTER, 0xFF), SWITCH_CASES, (nothing, TWO_MENUS),
             "jj", "jSD_"),
)


def followed(*layouts: tuple[int, int, int], kind: int = 3, **changes: int) -> Prepare:
    """Open menus and tell the manager, as the camera does. ``w8`` then changes that word of the first row."""
    def state(m: Any, w: dict[str, int]) -> None:
        for surface, (function, group, number) in enumerate(layouts):
            opened((function, number))(m, w)
            m.run(HIGHLIGHT + "18setHighlightLayoutEijji", w[HIGHLIGHTS], surface, group, number, kind)
        for key, value in changes.items():
            m.put(m.get(w[HIGHLIGHTS] + ROWS) + int(key[1:], 16), value)

    return state


ON_A, ON_B, ON_C = ((GLOBAL_MENU, MENU_GROUP, number) for number in (MENU_A, MENU_B, MENU_C))
ON_MOVIE = (MOVIE, MOVIE_GROUP, MOVIE_A)
FOLLOWED = (nothing, followed(ON_A), followed(ON_B, kind=4), followed(ON_A, ON_C), followed(ON_MOVIE),
            followed(ON_A, w8=0x999), followed(ON_A, w0=0x999), followed(ON_A, w14=0, w18=2))
BOTH_SURFACES = ((0,), (1,))


def highlights(method: str, va: int, size: int, rule: Rule, arguments: widgets.Arguments, not_run: str = "",
               states: tuple[Prepare, ...] = FOLLOWED) -> Export:
    return export("O2D", HIGHLIGHTS, method, va, size, CURRENT_ITEM, rule, arguments, states, not_run, owner=HIGHLIGHT)


HIGHLIGHT_EXPORTS: tuple[Export, ...] = (
    highlights("22setDefaultHighlightPosEi", 0x4099E8, 26, choose_default, BOTH_SURFACES),
    highlights("19updateHighlightInfoEi", 0x40A324, 78, refresh_items, BOTH_SURFACES),
    highlights("12updateTargetEi", 0x4098AE, 314, show_target, BOTH_SURFACES,
               "an item that leaves its frame to the manager and a missing widget without an error"),
    highlights("21getHighlightInfoTableEi", 0x40A030, 356, list_items, BOTH_SURFACES,
               "a list entry without a widget and a layout with more than 149 items"),
    highlights("18updateHighlightPosEi21HighlightKeyDirection", 0x409B42, 354, move_highlight,
               tuple((surface, key) for surface in (0, 1) for key in range(11))),
    highlights("18setHighlightLayoutEijji", 0x40A466, 200, follow_layout,
               tuple((surface, MENU_GROUP, number, kind) for surface in (0, 1, 2) for number in (MENU_A, MENU_C)
                     for kind in (1, 3))),
)


class LayoutMachine(values.CompleteMachine, widgets.StepsMachine):
    data_files = DATA_FILES

    def bring_up_thread_data(self, fw_dev_dir: Path) -> None:
        """libpthread.so reports errors through libc's variable. The program loader links the two."""
        super().bring_up_thread_data(fw_dev_dir)
        libc, pthread = (next(load for name, _part, load, _digest in base.LIBS if name.startswith(start))
                         for start in ("libc-", "libpthread-"))
        self.put(pthread + ERRNO_SLOT, self.exports["errno"] - libc + 8)

    def serve(self, uc: Any, service: int, r: list[int]) -> int | None:
        if service == 54 and r[1] == WATCH_QUEUE:  # ioctl: tell this process about messages; none arrive
            return 0
        if service == 54 and r[1] == GET_MESSAGE and self.get(r[2]) in LOG_QUEUES:
            return -2  # the camera's log service does not run here: no such queue
        return super().serve(uc, service, r)


ERRNO_SLOT = 0x18130  # libpthread.so: where its code finds the offset of errno
WATCH_QUEUE, GET_MESSAGE, LOG_QUEUES = 0x80000008, 0x8000000A, (0x8F013A, 0x8F0313)


def bring_up(machine: LayoutMachine, fw_dev_dir: Path) -> dict[str, int]:
    """Start the layout system and the managers, and return the objects for the cases."""
    machine.bring_up_ui()
    machine.bring_up_thread_data(fw_dev_dir)
    machine.bring_up_resources()
    if machine.must(OBJ + START_LAYOUTS) != 1 or any(machine.must(icons.VU + entry) != 1 for entry in REGISTER_CLASSES):
        raise first.ReplayError("the layout system did not start")
    utilities = machine.alloc(first.WIDGET_BYTES)
    machine.must(OBJ + UTILITIES, utilities)
    machine.must(OBJ + BACKUPS, utilities)
    machine.run(LOOKS, utilities)
    objects = {"": machine.alloc(8), "UtilityManager": utilities,
               HIGHLIGHTS: machine.must(icons.VU + CREATE_HIGHLIGHTS, utilities)}
    machine.must(icons.VU + PREPARE_HIGHLIGHTS, LAYER, SURFACES, first.stored(machine, bytes(4 * SURFACES)))
    return objects


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine = LayoutMachine(fw_dev_dir)
    objects = bring_up(machine, fw_dev_dir)
    return machine, objects, machine.snapshot()


STAND_INS = (*icons.STAND_INS, "registration for backup messages accepted, none delivered",
             "log service of the camera not running")
BATCHES = (
    first.Batch("E2400016", "layout-open-replay.json", OPEN_EXPORTS, ("UtilityManager",), start_machine, shards=SHARDS,
                stand_ins=STAND_INS),
    first.Batch("E2400017", "highlight-replay.json", HIGHLIGHT_EXPORTS, ("UtilityManager", HIGHLIGHTS), start_machine,
                shards=SHARDS, stand_ins=STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
