"""Replay widget exports of the ILCE-6400 2.00 viewUnified2.so that set up their child widgets.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay``. The rule for each export is its list of steps. The harness runs
the steps one by one with the original routines, and the export must make the same calls and leave the
same memory. What a called routine does inside is not a claim of these records.
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_icon_update_replay as icons
from tools.research import viewunified2_orientation_replay as base
from tools.research.libobj_widget_replay import Case, Export, UiMachine, bits
from tools.research.viewunified2_icon_update_replay import Recorder, Steps, by_steps, symbol

MAP_DIR = icons.MAP_DIR
SHARDS = {"V1B": "V1B_ux_widgets_pas.json", "V1C": "V1C_menus_fn_settings.json"}
VU = icons.VU
Widgets = dict[str, int]
DATA_FILES = icons.DATA_FILES | {
    "color_cmn.uxc": "0bcce3983df45ac38e888f556e4f359c06e51ff8550e5e69b239d7b486dc485b",
    "image_DSLR_Only_169.uxc": "ebe8caa9880294296701fe8f12798122bf80e09f40badd799643130d3016fd21"}
MENU_START = 0x128251F9, 0x1293B075  # CautionConfig.so start-up routines that build the settings tree
MENU_BUDGET = 60_000_000  # instructions; the first routine needs more than the shared limit

SET_IMAGE, SET_ICON = icons.SET_IMAGE, "_ZN8GEN_Icon8setImageEjb"
SET_POSITION = "_ZN2ux6wgtsys6Widget11setLocalPosERKNS_4core7Vector2E"
SET_MODE = "_ZN2ux6wgtsys6Widget7setModeENS1_10WidgetModeE"
SET_TEXT = "_ZN9GEN_Label7setTextEj"
WIDE_PANEL = "_ZN21CmnViewFeatureManager17isPanelAspect16_9Ev"
FEATURES, PANEL_KIND = 0x9446A0 + 0x83D4, 0x86
NO_IMAGE, NO_TEXT = 0x205C6BD, 0x204E003
IMAGES = (0x205C06A, 0x205D497, 0x20E8080, 0x205D498, 0x205C06A, 0x205D499, NO_IMAGE)

LEVEL_BAR, BALLOON, FOCUS_WINDOW, FN_MENU = "PAS_IconLevelBarAndSetting", "PAS_BtnImageTpBalloon", "PAS_FocusWindow", "PAS_BtnFnMenu"
LIST_TAB, LIST_ITEM, ZONE, POPUP = "PAS_SelectListTab", "PAS_SelectListItem", "PAS_ZoneArea_C", "PAS_MenuPopup"
MENU = "CmnSettingNodeUtil"
CONSTRUCTORS = {LEVEL_BAR: 0x5A3C90, BALLOON: 0x5A49C0, FOCUS_WINDOW: 0x583DB8, FN_MENU: 0x566D28,
                LIST_TAB: 0x5B57D4, LIST_ITEM: 0x5C042C, ZONE: 0x5BA90C, POPUP: 0x5A625C}
WIDGETS = (MENU, *CONSTRUCTORS)
NEED_MENU = MENU, LIST_TAB, LIST_ITEM  # these have no use without a settings node
OBJECT_BYTES = 0x20000  # more than any of these widgets uses
Rule = Callable[..., Steps]


def pair(x: float, y: float) -> bytes:
    return struct.pack("<2f", x, y)


# --- steps -----------------------------------------------------------------------------------
def one_call(offset: int, routine: int) -> Rule:
    """Hand the arguments to one routine of a child widget."""
    return lambda *args: lambda r, w: void(r.call(routine, w + offset, *args))


def void(_value: Any) -> None:
    pass


def place(offset: int, image: int) -> Rule:
    """Move a child, set its size and give it its image."""
    def rule(x: int, y: int, width: int, height: int) -> Steps:
        def steps(r: Recorder, w: int) -> None:
            r.call(SET_POSITION, w + offset, pair(x, y))
            r.call(0x575CCE, w + offset, bits(width), bits(height))
            r.call(SET_IMAGE, w + offset, image)

        return steps

    return rule


def focus_steps(on: int) -> Steps:
    return lambda r, w: void(r.call(0x5A3F68, w, 1 if on else 0))


def bar_steps() -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.call(0x5A4414, w)
        r.call(0x5A3E48, w)
        r.call(0x5A3F68, w, 2 if r.machine.get(w + 0x1DC) else 0)

    return steps


def magnification_steps(rate: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.word(0x2C34, rate)
        r.call(0x581768, w)
        r.call(0x583CF0, w)

    return steps


def button_images(button: int, targets: tuple[tuple[int, int], ...]) -> Rule:
    """Set the button's own image, then one image per child. ``targets`` is (child offset, argument index)."""
    def rule(*images: int) -> Steps:
        def steps(r: Recorder, w: int) -> None:
            r.call(SET_ICON, w + 0x5A0, images[button] if button >= 0 else NO_IMAGE, 0)
            for offset, index in targets:
                r.call(SET_IMAGE, w + offset, images[index])

        return steps

    return rule


def zebra_steps(*images: int) -> Steps:
    """The last argument selects where the first image goes. The other place becomes empty."""
    def steps(r: Recorder, w: int) -> None:
        shown = images[0], NO_IMAGE
        icon, child = shown[::-1] if images[7] else shown
        r.call(SET_ICON, w + 0x5A0, icon, 0)
        r.call(SET_IMAGE, w + 0x3208, child)
        for i in range(1, 7):
            r.call(SET_IMAGE, w + 0x3208 + 0x404 * i, images[i])

    return steps


def close_steps(popup: int, close: int, flag: int, first_mode: int, second_mode: int,
                fields: tuple[int, ...], state: int) -> Rule:
    """Close the second-level popup and put the list back into its state 2."""
    def rule() -> Steps:
        def steps(r: Recorder, w: int) -> int:
            answer = r.call(close, w + popup)
            if answer:
                r.byte(flag, 0)
                r.call(first_mode, w, 0)
                r.call(second_mode, w, 1)
                for offset, value in zip(fields, (0xFFFFFFFF, 0)):
                    r.word(offset, value)
                r.call(state, w, 2)
                r.slot(w, 0x1AC)
            return answer

        return steps

    return rule


class Level2(NamedTuple):
    """A list widget with a second-level popup: offsets and routines of its class."""

    popup: int
    flag: int
    before: int
    describe: int
    reset: tuple[int, ...]
    fill: int
    clear: tuple[int, ...]
    place: int
    move: int
    state: int
    after: int
    fields: tuple[int, ...]


TAB_POPUP = Level2(0xE618, 0x16055, 0x5B56DC, 0x5B411E, (0x55D70E,), 0x55F468, (0x208,), 0x55D9B0, 0x5B4964, 0x5B4BCA, 0x5B6954,
                   (0x20C, 0x208))
ITEM_POPUP = Level2(0x13FD0, 0x1B3AD, 0x5C027C, 0x5615BA, (0x5AFA3A, 0x5B163C), 0x5B0E20, (), 0x5AFCD8, 0x5BF54C, 0x5BF812, 0x5BF82C,
                    (0xD250,))


def open_steps(name: str, k: Level2) -> Rule:
    """Open the popup for a settings node that has selectable items, else close it."""
    close = symbol(name, "16closeLevel2PopupEv")

    def rule(node: int) -> Steps:
        def steps(r: Recorder, w: int) -> int:
            r.call(k.before, w)
            known, count = r.out(node, 0x10)
            if not known or not 0 < count < 1 << 31:
                r.call(close, w)
                return 0
            r.call(k.describe, b"")
            info = bytes(r.machine.uc.mem_read(base.STACK + 0x100, 0x10)) + bytes(4)
            if r.machine.uc.mem_read(w + 0x1D8, 1) != b"\0":
                return 0
            r.call(k.reset[0], w + k.popup, 5)
            for routine in k.reset[1:]:
                r.call(routine, w + k.popup)
            answer = r.call(k.fill, w + k.popup, info, node)
            for offset in k.clear:
                r.word(offset, 0)
            r.byte(k.flag, answer)
            r.call(k.place, b"", w + k.popup)
            r.call(k.move, w, *r.machine.words(base.STACK + 0x100, 2))
            if answer:
                r.call(k.state, w, 3)
            else:
                r.call(close, w)
            r.call(k.after, w)
            return answer

        return steps

    return rule


def item_of(r: Recorder, util: int) -> int:
    """The selected item of the selected item of the current settings node, as deep as the tree goes."""
    node = r.machine.get(util + 0xC)
    if not r.slot(node, 0xAC):
        return 0
    _found, item = r.out(node, 0x28)
    if r.slot(item, 0xAC):
        _found, item = r.out(item, 0x28)
    return item


def value_steps() -> Steps:
    def steps(r: Recorder, util: int) -> int:
        item = item_of(r, util)
        return r.call(symbol(MENU, "19getProcValIdForItemEP18CmnViewSettingNode"), util, item) if item else 0xFFFFFFFF

    return steps


def text_steps(kind: int) -> Rule:
    """The text id that the selected item keeps as its property of the given kind."""
    def rule() -> Steps:
        def steps(r: Recorder, util: int) -> int:
            item = item_of(r, util)
            return r.out(item, 0x80, kind, start=0xFFFFFFFF)[1] if item else 0xFFFFFFFF

        return steps

    return rule


WIDE_KINDS, TALL_KINDS = (1, 2, 4, 5, 7), (3, 6)


def zone_size_steps(other: int, kind: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        size: tuple[int, int] | None = (0x64, 0x46)
        if not other and r.call(WIDE_PANEL):
            size = (0x54, 0x4E) if kind in WIDE_KINDS else (0x64, 0x5E) if kind in TALL_KINDS else None
        if size:
            r.word(0x1DC, size[0])
            r.word(0x1E0, size[1])
        for i in range(25):
            r.slot(w + 0x2AC + 0x404 * i, 0x2C, *(bits(r.machine.get(w + at)) for at in (0x1DC, 0x1E0)))

    return steps


def zone_position_steps(other: int, kind: int) -> Steps:
    """A grid of five by five icons, one apart. The origin depends on the panel and the kind."""
    def steps(r: Recorder, w: int) -> None:
        width, height = (r.machine.get(w + at) for at in (0x1DC, 0x1E0))
        for i in range(25):
            origin: tuple[int, int] | None = (0x44, 0x25 if not other and kind in WIDE_KINDS else 0x3F)
            if not other and r.call(WIDE_PANEL):
                origin = (0x6C, 0x2B) if kind in WIDE_KINDS else (0x44, 3) if kind in TALL_KINDS else None
            if origin:
                r.word(0x1E4 + 8 * i, origin[0] + (width + 1) * (i % 5))
                r.word(0x1E8 + 8 * i, origin[1] + (height + 1) * (i // 5))
        for i in range(25):
            r.slot(w + 0x2AC + 0x404 * i, 0x20, pair(*(r.machine.get(w + at + 8 * i) for at in (0x1E4, 0x1E8))))

    return steps


def alpha_steps(index: int, alpha: int) -> Steps:
    return lambda r, w: void(r.slot(w + 0x1070 + 0x398 * index, 0x44, alpha & 0xFF))


def popup_close_steps() -> Steps:
    """Switch every part to widget mode 3, empty all texts and images and forget the open menu."""
    def steps(r: Recorder, w: int) -> int:
        for offset in (0x314, 0x510, 0x2780):
            r.call(SET_MODE, w + offset, 3)
        for i in range(6):
            for offset in (0x1070 + 0x398 * i, 0x36A8 + 0x220 * i, 0x4368 + 0x220 * i, *((0x5028 + 0x220 * i,) if i < 5 else ())):
                r.call(SET_MODE, w + offset, 3)
            r.slot(w + 0x1070 + 0x398 * i, 0x10C, NO_TEXT)
            r.slot(w + 0x36A8 + 0x220 * i, 0x104, NO_IMAGE, 0)
        r.call(SET_TEXT, w + 0x60D8, NO_TEXT)
        r.call(SET_ICON, w + 0xC30, NO_IMAGE, 0)
        r.word(0x6494, 0)
        r.word(0x6490, 0)
        r.call(0x5A514A, w, 0)
        return 1

    return steps


# --- cases -----------------------------------------------------------------------------------
Prepare = Callable[[Any, int], None]


def cases_of(name: str, size: int, watch: int, rule: Rule, arguments: tuple[tuple[int | str, ...], ...],
             states: tuple[Prepare, ...] = ()) -> Callable[[], Iterator[Case]]:
    """Every argument list from the fresh widget if it can be used so, after each other argument list, and in each given state."""
    def known(m: Any, args: tuple[int | str, ...]) -> list[int]:
        return [m.exports[value] if isinstance(value, str) else value for value in args]

    def after(args: tuple[int | str, ...]) -> Prepare:
        return lambda m, w: void(rule(*known(m, args))(Recorder(m, w, watch), w))

    def cases() -> Iterator[Case]:
        for state in (*(() if name in NEED_MENU else (lambda m, w: None,)), *(states or tuple(after(args) for args in arguments))):
            for args in arguments:
                yield Case(lambda m, w, s=state: s(m, w[name]), lambda m, w, a=args: (w[name], *known(m, a)),
                           lambda m, w, a=args: by_steps(m, w[name], size, watch, rule(*known(m.machine, a)), None))

    return cases


def words(**values: int) -> Prepare:
    def state(m: Any, w: int) -> None:
        for key, value in values.items():
            m.put(w + int(key[1:], 16), value)

    return state


def zone_state(panel: int, width: int = 90, height: int = 50) -> Prepare:
    """Panel kinds 2 and 4 count as 16:9."""
    def state(m: Any, w: int) -> None:
        m.uc.mem_write(m.get(VU + FEATURES) + PANEL_KIND, bytes((panel,)))
        m.put(w + 0x1DC, width)
        m.put(w + 0x1E0, height)

    return state


def list_of(name: str, node: str) -> Callable[[Any, int], None]:
    return lambda m, w: void(m.run(symbol(name, "19initMenuDataForListEP18CmnViewSettingNode"), w, m.exports[node]))


def used(name: str, k: Level2, node: str, shown: bool) -> Prepare:
    """A list on a settings node, with its popup open or not."""
    def state(m: Any, w: int) -> None:
        list_of(name, node)(m, w)
        if shown:
            opened(k.popup, k.flag)(m, w)
            for offset in k.fields:  # the choice that closing has to forget
                m.put(w + offset, 3)

    return state


def locked(name: str, k: Level2) -> Prepare:
    """The byte at 0x1D8 keeps the popup from opening."""
    def state(m: Any, w: int) -> None:
        list_of(name, TREES[0])(m, w)
        m.uc.mem_write(w + 0x1D8, b"\x01")

    return state


def menu_at(node: str, current: str = "") -> Prepare:
    """The menu helper on a settings tree. ``current`` then moves it to a single item."""
    def state(m: Any, w: int) -> None:
        m.run(symbol(MENU, "19initSettingNodeDataEP18CmnViewSettingNode"), w, m.exports[node])
        if current:
            m.put(w + 0xC, m.exports[current])

    return state


def opened(offset: int, flag: int) -> Prepare:
    """Text, image and mode of the popup as after an earlier use, so that closing has something to undo."""
    def state(m: Any, w: int) -> None:
        popup = w + offset
        for part in (0x314, 0x510, 0x2780, 0x1070, 0x36A8, 0x4368, 0x5028):
            m.run(SET_MODE, popup + part, 1)
        m.run(SET_ICON, popup + 0xC30, 0x205C06A, 0)
        m.run(SET_ICON, popup + 0x36A8, 0x205C06A, 0)
        if flag:
            m.uc.mem_write(w + flag, b"\x01")

    return state


def popup_open(m: Any, w: int) -> None:
    opened(0, 0)(m, w)
    m.put(w + 0x6490, w)
    m.put(w + 0x6494, w)
    m.uc.mem_write(w + 0x648E, b"\x01")


NODE = "cmnViewSettingNode"
# Settings trees of one to five levels, and single items.
TREES = tuple(NODE + name for name in ("RootISOSetting", "RootCustomFunctionShooting", "RootDispButton", "PictureProfileKneePage1",
                                       "AFMFButton1GroupZoom"))
ITEMS = tuple(NODE + name for name in ("DriveModeSelftimer", "DriveModeSingleImageShooting", "DriveModeBracketCont"))
BOXES = ((0, 0, 0, 0), (10, 20, 100, 50), (0xFFFFFFF6, 5, 640, 480))
SEVEN = (IMAGES, IMAGES[::-1])
FOUR = (IMAGES[:4], IMAGES[3:])
ZONES = tuple((other, kind) for other in (0, 1) for kind in range(9))
ZONE_STATES = tuple(zone_state(panel) for panel in (0, 1, 2, 3, 4))
SWITCH = ((0,), (1,))
NO_FILL = "closing the popup again when it could not be filled"
MENUS = (*(menu_at(node) for node in TREES), menu_at(TREES[0], ITEMS[1]))
BAR_KINDS = tuple(words(w1dc=value) for value in (0, 1, 7))


def signed_box(rule: Rule) -> Rule:
    return lambda *box: rule(*(value - (value >> 31 << 32) for value in box))


def export(shard: str, name: str, method: str, va: int, size: int, watch: int, rule: Rule,
           arguments: tuple[tuple[int | str, ...], ...], states: tuple[Prepare, ...] = (), not_run: str = "") -> Export:
    return Export(shard, symbol(name, method), va, size, cases_of(name, size, watch, rule, arguments, states), not_run)


WIDGET_EXPORTS: tuple[Export, ...] = (
    export("V1B", LEVEL_BAR, "10setFocusOnEb", 0x5A404C, 16, 0x1DC, focus_steps, SWITCH, BAR_KINDS),
    export("V1B", LEVEL_BAR, "15setMinusPosSizeEiiii", 0x5A405C, 112, 0, signed_box(place(0xA8C, 0x205D497)), BOXES),
    export("V1B", LEVEL_BAR, "17setChannelPosSizeEiiii", 0x5A40CC, 112, 0, signed_box(place(0x16D4, 0x205D499)), BOXES),
    export("V1B", LEVEL_BAR, "14setPlusPosSizeEiiii", 0x5A41A8, 112, 0, signed_box(place(0xE90, 0x205D498)), BOXES),
    export("V1B", LEVEL_BAR, "7initBarEv", 0x5A4598, 38, 0x1DC, bar_steps, ((),), BAR_KINDS),
    export("V1B", BALLOON, "8setImageEj", 0x5A4B16, 16, 0, one_call(0x1D8, 0x5991C4), tuple((i,) for i in IMAGES[:3])),
    export("V1B", BALLOON, "8setAlignE19WGT_HorizontalAlign17WGT_VerticalAlign", 0x5A4B26, 16, 0,
           one_call(0x1D8, 0x5990FC), tuple((h, v) for h in range(3) for v in range(3))),
    export("V1B", FOCUS_WINDOW, "20setMagnificationRateEf", 0x583D32, 26, 0x2C34, magnification_steps,
           tuple((bits(rate),) for rate in (0.0, 1.0, 5.9, 11.7))),
    export("V1B", ZONE, "11setIconSizeEbi", 0x5BB7FC, 134, 0x1DC, zone_size_steps, ZONES, ZONE_STATES),
    export("V1B", ZONE, "19selLocalCoordinatesEbi", 0x5BB03A, 386, 0x1E4, zone_position_steps, ZONES, ZONE_STATES),
)
BUTTON_EXPORTS: tuple[Export, ...] = (
    export("V1C", FN_MENU, "10setImageWbEjjjjjjj", 0x5673C8, 114, 0,
           button_images(0, ((0x9E0, 6), (0x1DF4, 1), (0x21F8, 2), (0x25FC, 3), (0x2A00, 4), (0x2E04, 5))), SEVEN),
    export("V1C", FN_MENU, "10setImageCsEjjjj", 0x56743C, 88, 0,
           button_images(-1, ((0xDE4, 0), (0x11E8, 1), (0x15EC, 2), (0x19F0, 3))), FOUR),
    export("V1C", FN_MENU, "13setImageZebraEjjjjjjjb", 0x567494, 168, 0, zebra_steps,
           tuple((*images, on) for images in SEVEN for on in (0, 1))),
    export("V1C", POPUP, "19setFilterAlphaValueEii", 0x5A688C, 34, 0, alpha_steps,
           tuple((i, alpha) for i in range(6) for alpha in (0, 128, 255, 0x1FF)), (words(),)),
    export("V1C", POPUP, "14closeMenuPopupEv", 0x5A5158, 256, 0x6490, popup_close_steps, ((),), (popup_open,)),
)
LIST_EXPORTS: tuple[Export, ...] = (
    export("V1C", LIST_TAB, "16closeLevel2PopupEv", 0x5B558C, 80, 0x208,
           close_steps(0xE618, 0x55D738, 0x16055, 0x5B5570, 0x5B551E, TAB_POPUP.fields, 0x5B4BCA), ((),),
           tuple(used(LIST_TAB, TAB_POPUP, tree, shown) for tree in TREES for shown in (False, True))),
    export("V1C", LIST_ITEM, "16closeLevel2PopupEv", 0x5C0164, 80, 0xD250,
           close_steps(0x13FD0, 0x5AFA64, 0x1B3AD, 0x5C014A, 0x5C00F2, ITEM_POPUP.fields, 0x5BF812), ((),),
           tuple(used(LIST_ITEM, ITEM_POPUP, tree, shown) for tree in TREES for shown in (False, True))),
    export("V1C", LIST_TAB, "15openLevel2PopupEP18CmnViewSettingNode", 0x5B6A50, 196, 0x208, open_steps(LIST_TAB, TAB_POPUP),
           tuple((node,) for node in (*ITEMS, *TREES)), (*(used(LIST_TAB, TAB_POPUP, tree, False) for tree in TREES[:2]), locked(LIST_TAB, TAB_POPUP)),
           NO_FILL),
    export("V1C", LIST_ITEM, "15openLevel2PopupEP18CmnViewSettingNode", 0x5C02D0, 196, 0xD250,
           open_steps(LIST_ITEM, ITEM_POPUP), tuple((node,) for node in (*ITEMS, *TREES)),
           (*(used(LIST_ITEM, ITEM_POPUP, tree, False) for tree in TREES[:2]), locked(LIST_ITEM, ITEM_POPUP)),
           NO_FILL),
    export("V1C", MENU, "10getProcValEv", 0x2FEA8A, 90, 0xC, value_steps, ((),), MENUS),
    export("V1C", MENU, "17getGuideTitleTextEv", 0x2FED78, 102, 0xC, text_steps(0), ((),), MENUS),
    export("V1C", MENU, "12getGuideTextEv", 0x2FEDDE, 102, 0xC, text_steps(6), ((),), MENUS),
)


class WidgetMachine(icons.IconMachine):
    data_files = DATA_FILES

    def bring_up_menus(self) -> None:
        """Run the start-up routines that did not fit into the shared instruction limit."""
        limit, base.BUDGET = base.BUDGET, MENU_BUDGET
        try:
            for entry in MENU_START:
                self.must(entry)
            for name in (*TREES, *ITEMS):
                node = self.exports[name]
                self.must(self.get(self.get(node) + 8), node, 0, 0)  # the node's own initialisation
        finally:
            base.BUDGET = limit


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine = WidgetMachine(fw_dev_dir)
    machine.bring_up_ui()
    machine.bring_up_thread_data(fw_dev_dir)
    machine.bring_up_resources()
    objects = {name: machine.alloc(OBJECT_BYTES) for name in WIDGETS}
    machine.bring_up_menus()
    machine.run(symbol(MENU, "C1Ev"), objects[MENU])
    for name, address in CONSTRUCTORS.items():
        machine.must(VU + address | 1, objects[name], 0)
    bar = objects[LEVEL_BAR]  # draw it once with its other image set, which opens the last image file
    machine.put(bar + 0x1DC, 1)
    machine.must(VU + 0x5A3F68 | 1, bar, 2)
    machine.put(bar + 0x1DC, 0)
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E3700010", "pas-widget-replay.json", WIDGET_EXPORTS, WIDGETS, start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", icons.STAND_INS),
    first.Batch("E3700011", "fn-menu-popup-replay.json", BUTTON_EXPORTS, WIDGETS, start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", icons.STAND_INS),
    first.Batch("E3700012", "settings-list-replay.json", LIST_EXPORTS, WIDGETS, start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1", icons.STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
