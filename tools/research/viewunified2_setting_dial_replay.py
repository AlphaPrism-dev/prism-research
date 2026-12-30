"""Replay the last menu exports of the ILCE-6400 2.00 viewUnified2.so: setting belt, dial, popup and two mode questions.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay`` and the setting trees of ``viewunified2_pas_widget_replay``. The rule for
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

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_hdmi_mode_replay as displays
from tools.research import viewunified2_icon_update_replay as icons
from tools.research import viewunified2_menu_table_replay as tables
from tools.research import viewunified2_pas_widget_replay as pas
from tools.research import viewunified2_playback_service_replay as services
from tools.research import viewunified2_view_life_replay as life
from tools.research.libobj_widget_replay import Export, UiMachine, nothing
from tools.research.viewunified2_icon_update_replay import Recorder, Steps, symbol
from tools.research.viewunified2_playback_list_replay import PLACE, VECTOR, single
from tools.research.viewunified2_value_update_replay import Prepare, Rule, Widgets, cases_of

MAP_DIR = icons.MAP_DIR
SHARDS = tables.SHARDS
VU = icons.VU
HELPER, BELT, DIAL, POPUP, QUESTIONS = pas.MENU, "PAS_MenuSelectBeltZako", "PAS_DialSelect", "PAS_MenuPopup", "WrapperSettingUtil"
SETTINGS = 0x158350  # returns the table of camera settings
# virtual functions of a setting node
SELECTED, ITEM, COUNT, NUMBER, GREYED, HAS_ITEMS, SELECT_ITSELF, SELECT_INDEX = \
    0x28, 0x24, 0x10, 0x5C, 0xA0, 0xAC, 0xB8, 0xC0
KIND, VALUE = 0x0E, 0x10  # number properties of a setting node
ISO, PICTURE_EFFECT = 0x1B, 0x2B  # settings with images of their own
NONE = 0xFFFFFFFF
# PAS_DialSelect: grid list, items, start, marks for ISO and effects, image size and row, node, shift
GRID, ITEMS, START, FOR_ISO, FOR_EFFECT, IMAGE_SIZE, ROW, NODE, SHIFT = \
    0x3F8, 0x7A8, 0x7B0, 0x7B5, 0x7B6, 0x7BC, 0x7B8, 0x9E4, 0x9E8
MARKS = 0xA1C  # six places on the dial, 0x14 bytes each
IMAGES, NO_IMAGE = 0x7D739C, 0x205C6BD
CIRCLE = 0xB04CC4  # centre x and y, radius and angle of the dial
PI = 3.1416  # as the firmware rounds it
PLACES = 0x802170  # places of the popup
OFFSET_TABLE, MODE_ITEM, SOCKET_EVENT = 0x9446A0, 0x10708BF, 0x15040010


# --- steps -----------------------------------------------------------------------------------
def signed(value: int) -> int:
    return value - (value >> 31 << 32)


def follow_steps() -> Steps:
    """Select what the belt shows. If the item left behind keeps a greyed-out value, give it the camera's value back."""
    def steps(r: Recorder, w: int) -> None:
        get = r.machine.get
        old = r.out(get(w + 0xC), SELECTED)[1]
        shown, below = (r.call(symbol(BELT, name + "EN26PAS_MenuSelectBeltBaseZako6BeltIDE"), get(w + 0x18), 0)
                        for name in ("21getCurrentItemMenuID1", "20getCurrentItemMenuID"))
        r.slot(get(w + 8), SELECT_ITSELF)
        if get(w + 0xC):
            r.slot(get(w + 0xC), SELECT_ITSELF)
            item = r.out(get(w + 0xC), ITEM, shown)[1]
            if item:
                r.slot(item, SELECT_ITSELF)
                if r.slot(item, HAS_ITEMS):
                    deeper = r.out(item, ITEM, below)[1]
                    if deeper:
                        r.slot(deeper, SELECT_ITSELF)
        new = r.out(get(w + 0xC), SELECTED)[1]
        if new == old or not r.slot(old, HAS_ITEMS):
            return
        chosen = r.out(old, SELECTED)[1]
        if not chosen or not r.slot(chosen, GREYED, 0):
            return
        setting = r.call(symbol(HELPER, "16getProcIdForItemEP18CmnViewSettingNode"), w, get(w + 0xC))
        value = r.call(symbol(HELPER, "19getProcValIdForItemEP18CmnViewSettingNode"), w, old)
        now = r.out(get(w + 0x10), NUMBER, setting, value, start=NONE)[1]
        for i in range(1, signed(r.out(old, COUNT)[1]) + 1):
            item = r.out(old, ITEM, i)[1]
            if item and r.out(item, NUMBER, VALUE, start=NONE)[1] == now:
                r.slot(old, SELECT_INDEX, i)
                return

    return steps


def genlock_steps() -> Steps:
    """1 only while a movie mode is controlled by a computer and none of the other conditions forbids it."""
    def steps(r: Recorder, w: int) -> int:
        r.call(0x414ABC, w)
        function = r.call("_ZN12InputService22getCurrentDualFuncModeEv")
        if r.call(0x41167C):
            return 0
        if not r.call(symbol(QUESTIONS, "9isHFRModeEP15ViewBaseProduct"), w, 0) \
                and not r.call(symbol(QUESTIONS, "11isMovieModeEP15ViewBaseProduct"), w, 0):
            return 0
        if not r.call(symbol(QUESTIONS, "14isPCRemoteModeEP15ViewBaseProduct"), w, 0):
            return 0
        if r.call(0x414BEC, w, 0x15040010, function) != 2 or r.call("_ZN27CmnForUseMultipleViewStatus16getInitialStatusEv") != 2:
            return 0
        if r.machine.uc.mem_read(w + 4, 1)[0] or r.call(0x414B28, w) != 2:
            return 0
        return (r.call(0x414EFC, w) ^ 1) & 0xFF

    return steps


def destination_steps() -> Steps:
    """Setting 0xBF, 0 or 1, as a number from a table; 0 for all other values."""
    def steps(r: Recorder, _w: int) -> int:
        r.slot(r.call(SETTINGS, 0), 0x0C, 0xBF, None)
        value = r.machine.get(r.room(2))
        return r.machine.get(VU + 0x7AECA0 + 4 * value) if value <= 1 else 0

    return steps


def popup_steps(info: int) -> Steps:
    """Open the popup on the current item of a menu. A popup that is open, or a menu without items, closes it."""
    def steps(r: Recorder, w: int) -> int:
        get = r.machine.get
        shown = r.call(0x5A5258, w)
        data = get(info)
        if not shown and data:
            r.word(0x6494, data)
            r.slot(data, tables.CURRENT, w + 0x6490)
        if shown or not data or not get(w + 0x6490):
            r.call(symbol(POPUP, "14closeMenuPopupEv"), w)
            return 0
        r.call(0x5A5D70, w, get(info + 0x14))
        x, y = (struct.unpack("<H", r.machine.uc.mem_read(VU + PLACES + 8 * signed(r.call(0x5A5286, w)) + part, 2))[0] + margin
                for part, margin in ((0, 7.0), (2, 20.0)))
        r.call(VECTOR, None, first.bits(x), first.bits(y))
        r.call(PLACE, w + 0x60D8, struct.pack("<2f", x, y))
        r.call("_ZN9GEN_Label7setTextEj", w + 0x60D8, r.slot(get(info), tables.TEXT, get(w + 0x6490)))
        r.call(0x5A6D14, w)
        for routine in (0x5A511E, 0x5A514A):
            r.call(routine, w, 1)
        r.call(0x5A60FE, w)
        return 1

    return steps


def item_at(r: Recorder, node: int, index: int) -> int:
    """An item of the menu, or the selected item inside it."""
    item = r.out(node, ITEM, index)[1]
    return (r.out(item, SELECTED)[1] or item) if item and r.slot(item, HAS_ITEMS) else item


def image_property(r: Recorder, w: int) -> int:
    """Which property of an item holds the number of its image."""
    iso, effect = r.machine.uc.mem_read(w + FOR_ISO, 2)
    return 0x18 if iso else 0x15 if effect else 0x14


def dial_steps(node: int, start: int, _shown: int) -> Steps:
    """Show the items of a setting on the dial, beginning with item ``start``."""
    def steps(r: Recorder, w: int) -> int:
        get = r.machine.get
        for offset in (ITEMS, START, 0x9E0, NODE, 0x9EC):
            r.word(offset, 0)
        for offset in (SHIFT, 0x9E9, 0x9EA, 0xAAD):
            r.byte(offset, 0)
        for offset in (0x9F0, 0x9F8, 0xA00):
            r.call(VECTOR, None, 0, 0)
            r.machine.uc.mem_write(w + offset, bytes(r.machine.uc.mem_read(r.room(0), 8)))
        r.word(0xA08, 0)
        if not node:
            return 0
        kind = r.out(node, NUMBER, KIND, start=NONE)[1]
        if kind == PICTURE_EFFECT:
            r.byte(FOR_EFFECT, 1)
        else:
            r.byte(0xAAC, kind == ISO)
        if kind == ISO:
            r.byte(FOR_ISO, 1)
        r.call("_ZN12GEN_GridList7setLoopEb", w + GRID, 1)
        r.word(NODE, node)
        r.slot(node, COUNT, w + ITEMS)
        count = get(w + ITEMS)
        if not count:
            r.word(NODE, 0)
            return 0
        r.word(0xAA8, count + 2 if count <= 4 else 7)
        r.call(0x568030, w, 5)
        item = item_at(r, get(w + NODE), 1)
        image = r.out(item, NUMBER, image_property(r, w), start=NONE)[1] if item else NONE
        r.machine.uc.mem_write(w + IMAGE_SIZE, bytes(4))
        r.call("_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv")
        r.call("_ZN2ux6resmgr15ResourceManager12getImageSizeEjRtS2_",
               get(VU + IMAGES + 0xC * image) if signed(image) >= 0 else NO_IMAGE, w + IMAGE_SIZE, w + IMAGE_SIZE + 2)
        if 0 in struct.unpack("<2H", r.machine.uc.mem_read(w + IMAGE_SIZE, 4)):
            return 0
        r.word(START, start)
        front = item_at(r, get(w + NODE), start)
        if front:
            wanted = image_property(r, w)
            image = r.out(item if wanted == 0x15 else front, NUMBER, wanted, start=NONE)[1]
            if signed(image) >= 0:
                r.word(ROW, get(VU + IMAGES + 0xC * image + 4))
        r.call("_ZN12GEN_GridList22setScrollAreaFirstLineEi", w + GRID, get(w + START) - r.machine.uc.mem_read(w + SHIFT, 1)[0])
        r.call("_ZN12GEN_GridList14setListItemNumEj", w + GRID, get(w + ITEMS))
        x, y, radius, angle = struct.unpack("<4f", r.machine.uc.mem_read(VU + CIRCLE, 16))
        step, begin = single(angle / 6.0), single(single(180.0 - angle) * 0.5)
        for i in range(6):
            turn = single(single(begin + single(step * i)) * PI / 180.0)
            r.call("sincos", *struct.unpack("<2I", struct.pack("<d", turn)), None, None)
            sine, cosine = (struct.unpack("<d", r.machine.uc.mem_read(r.room(at), 8))[0] for at in (2, 3))
            r.machine.uc.mem_write(w + MARKS + 0x14 * i, struct.pack("<3f", x - radius * cosine, y - radius * sine, i))
        r.call(0x567EB0, w, 0)
        r.slot(w, 0x1AC)
        r.call("_ZN12GEN_GridList16setScrollAreaPosEifb", w + GRID, get(w + START) - r.machine.uc.mem_read(w + SHIFT, 1)[0], 0, 0)
        r.call("_ZN12GEN_GridList11reqScrollToE17WGT_MoveDirection14WGT_ScrollModejbf", w + GRID, 3, 1, 0, 1, 0)
        r.call(0x568504, w)
        return 1

    return steps


# --- cases -----------------------------------------------------------------------------------
def node(m: Any, name: str) -> int:
    return getattr(m, "machine", m).exports[name] if name else 0


def belt_at(tree: str, *moves: int) -> Prepare:
    """The helper on a setting tree, with its belt open and moved to these items."""
    def state(m: Any, w: Widgets) -> None:
        pas.menu_at(tree)(m, w[HELPER])
        m.run(symbol(HELPER, "14initBeltWidgetEP22PAS_MenuSelectBeltZako"), w[HELPER], w[BELT])
        for index in moves:
            m.run(symbol(HELPER, "9setCursorEi"), w[HELPER], index)

    return state


def left_item(tree: str, index: int, grey: bool) -> Prepare:
    """The menu stands on item ``index``, the belt shows item 1. ``grey``: the value chosen in the old item is greyed out."""
    def state(m: Any, w: Widgets) -> None:
        def ask(item: int, slot: int, *args: int) -> int:
            return m.must(m.get(m.get(item) + slot), item, *args)

        def selected(item: int) -> int:
            answer = first.stored(m, bytes(4))
            ask(item, SELECTED, answer)
            return m.get(answer)

        ask(m.exports[tree], 8, 0, 0)  # the node's own initialisation
        belt_at(tree)(m, w)
        menu = m.get(w[HELPER] + 0xC)
        ask(menu, SELECT_INDEX, index)
        if grey:
            m.run("_ZN18CmnViewSettingNode14setItemGrayoutEbb", selected(selected(menu)), 1, 0)

    return state


def remote_movie(mode: int = 20, remote: int = 1, socket: int = 2, status: int = 2, output: int = 0, link: int = 2,
                 stop: int = 0, *backup: tuple[int, int]) -> Prepare:
    """A movie mode under control of a computer, with something on the socket and the link up."""
    def state(m: Any, w: Widgets) -> None:
        def variable(offset: int) -> int:
            return m.get(VU + OFFSET_TABLE + offset)

        for item, value in ((MODE_ITEM, mode), *backup):
            m.run(displays.WRITE_BACKUP, item, first.stored(m, bytes((value,))))
        m.put(variable(0x5790), m.get(variable(0x5790)) | 0x800)  # movie mode
        m.put(variable(0x5E38), status)
        m.uc.mem_write(variable(0xA658), bytes((stop,)))
        m.store(VU + 0x6688D8, {1: {0x101: 0}, 2: {0x102: remote}})
        m.store(VU + 0x786D66, {0: {0x101: bytes((0, 0, output, 0))}, 6: {0x106: link}})
        # The input service keeps the last answers of its drivers. Change the kept one for this event.
        event, cache = first.stored(m, SOCKET_EVENT.to_bytes(4, "little")), m.get(icons.OBJ + 0x136F070)
        m.must(VU + 0x414BEC | 1, w[QUESTIONS], SOCKET_EVENT, m.run("_ZN12InputService22getCurrentDualFuncModeEv"))
        entry = m.must(icons.OBJ + 0x3D0E5A | 1, cache, event)
        number_, answer = m.alloc(0x20), m.get(entry + 0x14)
        m.must(icons.OBJ + icons.NUMBER_PARAM | 1, number_, socket)
        m.run("_ZN9ParamList3addEmP9ParamBase", answer, 0x17005008, number_)

    return state


def setting(value: int) -> Prepare:
    return lambda m, _w: m.store(VU + life.CAMERA, {0xBF: {0: value}})


def export(name: str, method: str, va: int, size: int, watch: int, rule: Rule, arguments: tuple[tuple[int, ...], ...],
           states: tuple[Prepare, ...] = (nothing,), not_run: str = "") -> Export:
    return Export("V1C", symbol(name, method), va, size, cases_of(name, size, watch, rule, arguments, states), not_run)


def opened(table: int, *numbers: int, active: bool = False) -> Prepare:
    """A menu of the application in the record that opens the popup. ``active``: the popup is open already."""
    def state(m: Any, w: Widgets) -> None:
        if table:
            tables.filled(tables.HELPER, table, *numbers)(m, w)
            m.put(w[INFO], w[tables.DATA])
        if active:
            pas.popup_open(m, w[POPUP])

    return state


def popup_cases() -> Any:
    states = (opened(0), opened(tables.TABLES[0], active=True), *(opened(table) for table in tables.TABLES),
              *(opened(tables.TABLES[2], *numbers) for numbers in tables.DEEPER))
    for state in states:
        for place in (0, 1, NONE):
            yield first.Case(lambda m, w, state=state, place=place: (state(m, w), m.put(w[INFO] + 0x14, place)),
                             lambda m, w: (w[POPUP], w[INFO]),
                             lambda m, w: icons.by_steps(m, w[POPUP], 256, 0x6490, popup_steps(w[INFO]), None))


def prepared(name: str) -> Prepare:
    """Run the node's own initialisation, if the start-up of the harness did not."""
    def state(m: Any, _w: Widgets) -> None:
        if name in DIAL_TREES:
            m.must(m.get(m.get(m.exports[name]) + 8), m.exports[name], 0, 0)

    return state


def dial_cases() -> Any:
    for name in ("", *pas.TREES, *pas.ITEMS, *DIAL_TREES):
        for start in (0, 1, 2):
            yield first.Case(prepared(name), lambda m, w, name=name, start=start: (w[DIAL], node(m, name), start, 0),
                             lambda m, w, name=name, start=start: icons.by_steps(
                                 m, w[DIAL], 920, ITEMS, dial_steps(node(m, name), start, 0), None))


INFO = "popup record"
DIAL_TREES = tuple(pas.NODE + name for name in ("RootISOSensitivity", "RootPictureEffect", "RootAfTrackingSpeed"))
MORE_TREES = tuple(pas.NODE + name for name in ("RootPictureProfileKnee", "RootExposureStandard"))
LEFT = (pas.TREES[1], 2), (pas.TREES[1], 3), (MORE_TREES[0], 2), (MORE_TREES[1], 2)
BELTS = (*(belt_at(tree) for tree in pas.TREES),
         *(left_item(tree, index, grey) for tree, index in LEFT for grey in (False, True)))
REMOTE = (nothing, remote_movie(), remote_movie(mode=1), remote_movie(mode=39), remote_movie(remote=0), remote_movie(socket=1),
          remote_movie(status=1), remote_movie(output=1), remote_movie(link=1), remote_movie(stop=1),
          remote_movie(39, 1, 2, 2, 0, 2, 0, (0x10704FD, 1), (0x10714A1, 0)))
SETTING_EXPORTS: tuple[Export, ...] = (
    export(HELPER, "21setCursorOnItemChangeEv", 0x2FEF78, 340, 0xC, follow_steps, ((),), BELTS),
    export(QUESTIONS, "16getGenlockStatusEv", 0x414F20, 116, 4, genlock_steps, ((),), REMOTE),
    export(QUESTIONS, "29getBackupValforSaveinPCRemoteEv", 0x415344, 52, 0, destination_steps, ((),),
           (setting(0), setting(1), setting(2))),
    Export("V1C", symbol(POPUP, "13openMenuPopupERNS_8OpenInfoE"), 0x5A6D44, 256, popup_cases),
    Export("V1C", symbol(DIAL, "18initializeMenuDataEP18CmnViewSettingNodetb"), 0x568610, 920, dial_cases),
)


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine, started, _state = services.start_machine(fw_dev_dir)
    life.bring_up_input(machine, started["UtilityManager"])
    displays.finish_services(machine)
    pas.WidgetMachine.bring_up_menus(machine)
    objects = {name: machine.alloc(pas.OBJECT_BYTES) for name in (HELPER, QUESTIONS, BELT, DIAL, POPUP, tables.DATA, tables.HELPER)}
    objects[INFO] = machine.alloc(0x40)
    for name, constructor in ((BELT, 0x5CBE4C), (DIAL, 0x567BDC), (POPUP, 0x5A625C)):
        machine.must(VU + constructor | 1, objects[name], 0)
    for name in (HELPER, tables.DATA, tables.HELPER):
        machine.run(symbol(name, "C1Ev"), objects[name])
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E3700023", "setting-dial-replay.json", SETTING_EXPORTS, (HELPER, QUESTIONS, BELT, DIAL, POPUP), start_machine,
                MAP_DIR, SHARDS, "viewunified2-widget-replay-v1", displays.STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
