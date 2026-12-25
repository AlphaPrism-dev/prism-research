#!/usr/bin/env python3
"""E2400007: replay libObj.so exports that hand their work to other routines.

The method is that of E3700006 (``viewunified2_icon_update_replay``): the rule for an export is its list of
steps. The harness runs the steps one by one with the original routines, undoes them, and then the export
must make the same calls and leave the same memory. What a called routine does inside is not a claim.

Python rather than Rust: it extends that Python tool and drives the Python Unicorn bindings.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.libobj_widget_steps_replay --write   # replay, ledger, shards
    python -m tools.research.libobj_widget_steps_replay --replay  # replay, compare with the ledger
    python -m tools.research.libobj_widget_steps_replay --check   # offline ledger and shard check
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libobj_widget_replay as first  # noqa: E402
from tools.research import viewunified2_icon_update_replay as icons  # noqa: E402
from tools.research import viewunified2_pas_widget_replay as pas  # noqa: E402
from tools.research import viewunified2_view_widget_replay as views  # noqa: E402
from tools.research.libobj_widget_replay import OBJ, Case, Export, bits, nothing  # noqa: E402

EVIDENCE = "E2400007"
Steps = Callable[["Recorder", int], "int | None"]
Rule = Callable[..., Steps]
Prepare = Callable[[Any, dict[str, int]], None]

GOT = OBJ + 0x136A320
EMPTY_ID, LAYER_SYSTEM, LABEL_CALLBACK = 0x6320, 0x71F4, 0x33C8  # GOT entries
ALLOCATORS = NEW, MALLOC, DELETE, FREE = "_Znwj", "malloc", "_ZdlPv", "free"
ID_DIFFERS = "_ZNK2ux4core2IDneES1_"
REMOVE_TIMER = "_ZN2ux6wgtsys10WidgetBase11removeTimerERKNS_4core2IDE"
BASE_SIZE = "_ZN2ux6wgtsys6Widget7setSizeEff"
MODE = "_ZNK2ux6wgtsys6Widget7getModeEv"
READ_BACKUP = "_ZN13BackupManager9Bkup_ReadEiPv"
RECT_COLOR = "_ZN2ux6gfxeng6Sprite17setRectColorResIDEtj"
ICON_IMAGE = "_ZN8GEN_Icon8setImageEjb"
PARAMS, ADD_PARAM = "_ZN9ParamListC1Ej", "_ZN9ParamList3addEmP9ParamBase"
CONTENTS = "_ZN14PrmCntInfoList"
HIGHLIGHT = "_ZN16HighlightManager"
HIGHLIGHTS = "HighlightManagerCustom"


class Recorder(icons.Recorder):
    """The recorder of E3700006 for steps in libObj.so."""

    def call(self, target: int | str, *args: int | bytes | None) -> int:
        if target in ALLOCATORS:  # not compared as a call: the heap shows the size and the order
            return self.machine.must(self.machine.allocators[target], *args)
        return self.enter(self.machine.exports[target] if isinstance(target, str) else OBJ + target | 1, *args)

    def get(self, offset: int) -> int:
        return self.machine.get(self.icon + offset)

    def flag(self, offset: int) -> int:
        return self.machine.uc.mem_read(self.icon + offset, 1)[0]

    def half(self, offset: int, value: int) -> None:
        self.machine.uc.mem_write(self.icon + offset, struct.pack("<H", value & 0xFFFF))

    def answer(self, index: int, count: int = 1) -> tuple[int, ...]:
        """The words that the last call left in the room of argument ``index``."""
        return tuple(self.machine.words(self.room(index), count))

    def new(self, size: int, constructor: str | int, *args: int, allocate: str = NEW) -> int:
        item = self.call(allocate, size)
        self.call(constructor, item, *args)
        return item


def number(value: int) -> float:
    return struct.unpack("<f", struct.pack("<I", value))[0]


def signed(value: int) -> int:
    return value - (value >> 31 << 32)


def void(_value: Any) -> None:
    pass


# --- text, icon and image steps --------------------------------------------------------------
def stop_blink() -> Steps:
    def steps(r: Recorder, w: int) -> None:
        empty = r.machine.get(r.machine.get(GOT + EMPTY_ID))
        if r.call(ID_DIFFERS, w + 0x160, empty):
            r.call(REMOVE_TIMER, w, w + 0x160)
            r.word(0x160, empty)
        r.slot(w, 0x44, 0xFF)
        r.half(0x15C, 0)

    return steps


def label_size(width: int, height: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.word(0x164, width)
        r.word(0x168, height)
        r.call(BASE_SIZE, w, width, height)
        r.call(0x5FFBA6, w + 0x16C, width, height)
        r.call(0x3C8E94, w)
        r.call(READ_BACKUP, 0x1070CC7, None)
        if r.answer(1)[0] & 0xFF:
            r.call(0x3C9224, w)

    return steps


def label_scroll(on: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        if r.flag(0x370) == on:
            return
        r.byte(0x370, on)
        if on:
            r.call("_ZN9GEN_Label20setImageLoadCallbackEPFvPN2ux6gfxeng10TextSpriteEPN5libra9ImageDataEPvES7_", w,
                   r.machine.get(GOT + LABEL_CALLBACK), w)
            r.call(0x3C9614, w)
        else:
            r.call(0x3C958C, w)

    return steps


def edge_color(color: int) -> Steps:
    """The four edges are rectangles 1 to 4. The first refusal ends the work."""
    def steps(r: Recorder, w: int) -> None:
        all(r.call(RECT_COLOR, w + 0x15C, edge, color) for edge in range(1, 5))

    return steps


def rect_color(rect: int, color: int) -> Steps:
    def steps(r: Recorder, sprite: int) -> int:
        if color == 0xFFFFFFFF:
            return 0
        entry = r.get(0x88) + first.RECT * rect
        r.machine.put(entry + 0x28, color)
        r.call(0x5EA404, None, color)
        r.call("_ZN6stella6CColorC1ERKS0_", None, struct.pack("<I", *r.answer(0)))
        if r.call(0x5EE47C, sprite, entry + 0x22, struct.pack("<I", *r.answer(0))):
            r.call(0x60174A, sprite, 0)
        return 1

    return steps


def loop_image(image: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.call(ICON_IMAGE, w + 0x15C, image, 0)
        r.call(ICON_IMAGE, w + 0x37C, image, 0)
        if image != 0xFFFFFFFF:
            r.call(icons.IMAGE_SIZE, image, None, None)
            size = [r.answer(i)[0] & 0xFFFF for i in (1, 2)]
            r.slot(w, 0x2C, *(bits(float(value)) for value in size))
        r.call("_ZN12GEN_IconLoop10setSiftPosEs", w, 0)

    return steps


def balloon_point(field: int, size: Callable[[Recorder, int], tuple[int, int]], *parts: int) -> Rule:
    """Keep the point. A visible balloon with a size is then placed, and its tail is drawn to the point."""
    first_place, second_place, corner, fit, draw = parts

    def rule(x: int, y: int) -> Steps:
        def steps(r: Recorder, w: int) -> None:
            r.word(field, x)
            r.word(field + 4, y)
            width, height = size(r, w)
            if not number(width) or not number(height) or r.call(MODE, w) == 3:
                return
            across, down = r.call(first_place, w, width), r.call(second_place, w, height)
            r.call(corner, None, w, width, height)
            r.call(fit, None, w, *r.answer(0, 2), across, down)
            r.call(draw, w, *r.answer(0, 2), across, down)

        return steps

    return rule


def own_size(r: Recorder, w: int) -> tuple[int, int]:
    return r.slot(w, 0x24), r.slot(w, 0x28)


def image_size(r: Recorder, w: int) -> tuple[int, int]:
    r.call(icons.IMAGE_SIZE, r.slot(w, 0x108), None, None)
    width, height = (bits(float(r.answer(i)[0] & 0xFFFF)) for i in (1, 2))
    return width, height


# --- content steps ---------------------------------------------------------------------------
def content(slot: int, look: bool) -> Rule:
    """Ask the widget to describe the content in a new list, then delete the list."""
    def rule(index: int) -> Steps:
        def steps(r: Recorder, w: int) -> int:
            entry = r.new(0x60, CONTENTS + "C1Ev")
            found = r.slot(w, slot, index, entry)
            if look:
                found = r.call(CONTENTS + "8getGroupEj", entry, 0) and r.call(CONTENTS + "7getItemEj", entry, 0)
                found = int(bool(found))
            r.slot(entry, 8)
            return found

        return steps

    return rule


def send_content(r: Recorder, w: int, field: int, key: int, a: int, b: int) -> None:
    """Post the event kept in ``field`` with one parameter, a list that holds the content (a, b)."""
    params = r.new(0x14, PARAMS, 0)
    entry = r.new(0x60, CONTENTS + "C1Ev")
    r.call(CONTENTS + "3addEjj", entry, a, b)
    r.call(ADD_PARAM, params, key, entry)
    r.call("_ZN13AppWidgetBase9pushEventEmP9ParamList", w, r.get(field), params)


def answer_slot(r: Recorder, w: int, slot: int, *args: int) -> tuple[int, int]:
    """Call a virtual function that returns a pair."""
    r.enter(r.machine.get(r.machine.get(w) + slot), None, w, *args)
    a, b = r.answer(0, 2)
    return a, b


def enter_day(key: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        item = r.slot(w, 0x150, key & 0xFF) - 1 & 0xFF
        a, b = (0, 0) if item & 0x80 else answer_slot(r, w, 0x128, item)
        if r.slot(w, 0x130, a, b):
            send_content(r, w, 0x74C, 4, a, b)

    return steps


def release_thumbnail(index: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        a, b = answer_slot(r, w, 0x230, index)
        if signed(a) > 0 and signed(b) > 0:
            send_content(r, w, 0x59C, 0, a, b)

    return steps


# --- widget steps ----------------------------------------------------------------------------
def reset(children: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.slot(w, 0x78)
        if r.machine.get(r.machine.get(r.machine.get(GOT + LAYER_SYSTEM)) + 0x520):
            for pointer in range(4):
                r.call("_ZN2ux6wgtsys10WidgetBase15setMouseCaptureEhb", w, pointer, 0)
            r.call("_ZN2ux6wgtsys6Widget9resetDescEb", w, children)
        else:
            r.call(0x5EDB62, w, children)

    return steps


def update() -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.slot(w, 0x138)
        r.call(0x3FEEDA, w)

    return steps


def dirty_event() -> Steps:
    def steps(r: Recorder, w: int) -> None:
        if r.slot(w, 0x178):
            r.call(0x412B02, w)
        if not r.call(0x412B68, w + 0x188) and r.slot(w, 0x104):
            r.call(0x412FC0, w)

    return steps


def user_test(params: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        if params:
            r.slot(w, 0xE0, params)
            r.call(0x3FED92, w, params)

    return steps


def create_layer(number_: int) -> Steps:
    """``number_`` points to the layer number."""
    return lambda r, _w: r.new(0x3C, 0x5EF27C, r.machine.get(number_), allocate=MALLOC)


def font_file(face: int, path: int, option: int) -> Steps:
    """The font engine's own routine does the work."""
    def steps(r: Recorder, _w: int) -> int:
        engine = r.call(0x79EB1C, r.call(0x79EA98))
        return r.slot(engine, 8, face, path, option)

    return steps


# --- grid list steps -------------------------------------------------------------------------
def grid_unset(index: int) -> Steps:
    """The first request whose widget has this item id loses its widget."""
    def steps(r: Recorder, w: int) -> None:
        r.slot(w, 0x1D4, 0)
        r.slot(w, 0x170)
        node = r.call(0x3EA834, w + 0x350)
        while node:
            item = r.machine.get(node + 8)
            if item and r.slot(item, 0xB8) == index:
                r.machine.put(node + 8, 0)
                return
            node = r.call(0x3EAAB0, node)

    return steps


def grid_step(direction: int, mode: int, count: int, wait: int, rate: int) -> Steps:
    """Mode 1 moves by lines, mode 2 by pages, any other mode goes to line 0. Directions 1 and 3 go on."""
    def steps(r: Recorder, w: int) -> None:
        line = r.get(0x358) if r.get(0x19C) == 3 and wait else r.slot(w, 0x114)
        step = {1: 1, 2: 0}.get(mode)
        if step == 0:
            step = r.slot(w, 0x120)
        target = 0 if step is None else line + count * step * (1 if direction in (1, 3) else -1)
        r.slot(w, 0x11C, target, rate, wait)

    return steps


def grid_way(distance: int, total: int, loop: bool) -> tuple[int, int]:
    """Direction (0 on, 1 back) and number of lines. A looped list takes the shorter way."""
    if not loop:
        return int(distance <= 0), abs(distance)
    if not distance:
        return 1, 0
    other = abs(total - distance)
    if distance > 0:
        return (1, other) if other < distance else (0, distance)
    return (0, other) if other < -distance else (1, -distance)  # the first case needs a negative total


def grid_show(item: int, place: int, wait: int) -> Steps:
    """Scroll so that the item stands in the given line of the page."""
    def steps(r: Recorder, w: int) -> None:
        index = signed(r.call("_ZN12GEN_GridList13calcItemIndexEi", w, item))
        line = int(index / r.slot(w, 0x128)) - signed(r.slot(w, 0x114))
        if line < 0:
            line += r.slot(w, 0x138)
        loop = bool(r.flag(0x1D4))
        direction, count = grid_way(signed(place) - line, r.slot(w, 0x138) if loop else 0, loop)
        r.slot(w, 0x164, direction, 1, count, wait, 0)

    return steps


def grid_position(line: int, offset: int, keep: int) -> Steps:
    """Keep the first line inside the allowed range, unless the list is looped."""
    def steps(r: Recorder, w: int) -> None:
        if not keep:
            r.word(0x19C, 0)
            r.slot(w, 0x1D4, 1)
        if r.flag(0x314):
            r.call(0x3E8F84, w, line, offset, keep)
            return
        target = line
        if signed(line) > signed(r.slot(w, 0x1CC)) and not r.flag(0x1D4):
            target = r.slot(w, 0x1CC)
        elif signed(line) < signed(r.slot(w, 0x1C8)) and not r.flag(0x1D4):
            target = r.slot(w, 0x1C8)
        r.slot(w, 0x1E4, target, offset, 1)

    return steps


def grid_bar(size: int, unused: int, place: int) -> Steps:
    """Turn a place on the scroll bar into a pixel position of the list, then into line and rest."""
    def steps(r: Recorder, w: int) -> None:
        if signed(size) <= 0:
            return
        r.slot(w, 0x1D4, 0)
        lines = r.slot(w, 0x138)
        if r.get(0x33C) == 1:
            lines += r.slot(w, 0x120) - 1
        height = [int(number(r.call("_ZNK12GEN_GridList14getItemGapLineEv", w))) for _use in range(3)][0]
        pixel = int(place * lines * height / size)
        if r.flag(0x380):
            r.byte(0x381, 1)
            r.word(0x1C4, pixel)
        else:
            r.word(0x37C, pixel)
            r.byte(0x380, 1)
            r.byte(0x381, 0)
        r.slot(w, 0x1E4, pixel // height, bits(float(pixel % height)), 0)

    return steps


def grid_request() -> Steps:
    """Go to a valid first line, drop the old requests and queue one request per cached item."""
    def steps(r: Recorder, w: int) -> None:
        r.word(0x340, -1)
        if signed(r.get(0x194)) > signed(r.slot(w, 0x1CC)) and not r.flag(0x1D4):
            r.slot(w, 0x154, r.slot(w, 0x1CC))
        r.slot(w, 0x1E4, r.get(0x194), 0, 1)
        while node := r.call(0x3EB25E, w + 0x350):
            item = r.machine.get(node + 8)
            if item:
                r.call(0x3EA828, item)
                r.call(FREE, item)
            r.call(FREE, node)
        r.word(0x344, 0x80000001)
        r.word(0x348, 0x80000001)
        r.byte(0x314, 1)
        for index in range(r.get(0x318) * (r.get(0x31C) + 2 * r.get(0x334)) if r.flag(0x369) else 0):
            node = r.call(MALLOC, 0x14)
            r.machine.put(node + 0xC, index)
            r.machine.put(node + 0x10, 0)
            r.call(0x3E9124, w, node, index)
            r.call(0x3EB38E, w + 0x350, node)
        r.call(0x3E977C, w, 1)

    return steps


# --- highlight and view steps ----------------------------------------------------------------
def highlight_default(surface: int) -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.slot(w, 0x38, surface)
        r.call(HIGHLIGHT + "12updateTargetEi", w, surface)

    return steps


def highlight_update(surface: int) -> Steps:
    """Build the table of the surface again and look the old item up. A lost item gives way to the default."""
    def steps(r: Recorder, w: int) -> None:
        row = r.get(0x18) + 0x20 * surface
        item = r.machine.words(row + 8, 2)
        r.machine.put(row + 0x18, 0)
        r.call(HIGHLIGHT + "19clearSelfDrawTargetEi", w, surface)
        r.call(HIGHLIGHT + "21getHighlightInfoTableEi", w, surface)
        found = r.call(HIGHLIGHT + "19highlightInfoSearchEjj", w, *item)
        r.word(0x10, found)
        if found == 0xFFFFFFFF:
            r.slot(w, 0x38, surface)
        r.call(HIGHLIGHT + "12updateTargetEi", w, surface)

    return steps


def forward(routine: int, *fields: int) -> Rule:
    """Hand words of the object to one routine."""
    return lambda: lambda r, w: void(r.call(routine, *(r.get(offset) for offset in fields)))


# --- cases -----------------------------------------------------------------------------------
Argument = int | Callable[[Any, dict[str, int]], int]
Arguments = tuple[tuple[Argument, ...], ...]


def machine_of(m: Any) -> Any:
    """The rule sees the memory through a view of the machine."""
    return getattr(m, "machine", m)


def given(m: Any, w: dict[str, int]) -> int:
    """The argument that the state prepared."""
    return machine_of(m).get(w[GIVEN])


def system(m: Any, w: dict[str, int]) -> int:
    return machine_of(m).get(w[GIVEN] + 4)


def resolve(m: Any, w: dict[str, int], args: tuple[Argument, ...]) -> tuple[int, ...]:
    return tuple(arg(m, w) if callable(arg) else arg for arg in args)


def cases_of(name: str, size: int, watch: int, rule: Rule, arguments: Arguments, states: tuple[Prepare, ...],
             offset: int = 0, static: bool = False) -> Callable[[], Iterator[Case]]:
    """Every argument list in every state. Without states: fresh, and after each other argument list."""
    def by_steps(m: Any, w: dict[str, int], args: tuple[Argument, ...]) -> int | None:
        return icons.by_steps(m, w[name] + offset, size, watch, rule(*resolve(m, w, args)), None, Recorder)

    def passed(m: Any, w: dict[str, int], args: tuple[Argument, ...]) -> tuple[int, ...]:
        return (() if static else (w[name] + offset,)) + resolve(m, w, args)

    def after(args: tuple[Any, ...]) -> Prepare:
        return lambda m, w: void(rule(*args)(Recorder(m, w[name] + offset, watch), w[name] + offset))

    def cases() -> Iterator[Case]:
        for state in states or (nothing, *(after(args) for args in arguments)):
            for args in arguments:
                yield Case(state, lambda m, w, a=args: passed(m, w, a), lambda m, w, a=args: by_steps(m, w, a))

    return cases


def export(shard: str, name: str, method: str, va: int, size: int, watch: int, rule: Rule, arguments: Arguments,
           states: tuple[Prepare, ...] = (), not_run: str = "", offset: int = 0, owner: str = "",
           static: bool = False) -> Export:
    symbol = owner + method if owner else pas.symbol(name, method)
    cases = cases_of(name, size, watch, rule, arguments, states, offset, static)
    return Export(shard, symbol, va, size, cases, not_run)


def words(name: str, **values: int) -> Prepare:
    """Set words of an object. ``b314`` is a byte."""
    def state(m: Any, w: dict[str, int]) -> None:
        for key, value in values.items():
            data = bytes((value,)) if key[0] == "b" else struct.pack("<I", value & 0xFFFFFFFF)
            m.uc.mem_write(w[name] + int(key[1:], 16), data)

    return state


def run(name: str, *calls: tuple[Any, ...]) -> Prepare:
    """Call methods of the object: (method, arguments...)."""
    def state(m: Any, w: dict[str, int]) -> None:
        for method, *args in calls:
            m.run(pas.symbol(name, method), w[name], *args)

    return state


def both(*states: Prepare) -> Prepare:
    def state(m: Any, w: dict[str, int]) -> None:
        for prepare in states:
            prepare(m, w)

    return state


def grid(loop: int = 0, live: bool = False, step: int = 5, **values: int) -> Prepare:
    """40 items, 4 lines of 3 items on a page, 1 line cached on each side. ``live`` has requested the items."""
    def state(m: Any, w: dict[str, int]) -> None:
        factory = m.exports["_ZN20LayoutableWidgetBase11getBindTypeEh"]  # answers 0: no widget
        run(GRID, ("24setListItemFactoryMethodEPFP13AppWidgetBasevE", factory),
            ("21setUpdateListItemModeEb", 1), ("10setItemGapEff", F(24.0), F(30.0)), ("20setScrollAreaStepNumEj", 3),
            ("20setScrollAreaLineNumEj", 4), ("14setListItemNumEj", 40), ("7setLoopEb", loop))(m, w)
        words(GRID, w334=1, w194=step)(m, w)
        if live:
            m.run(pas.symbol(GRID, "16startItemRequestEv"), w[GRID])
            nodes = queued(m, w[GRID])
            for node, item in zip(nodes[1:3], (LABEL, PANEL)):  # two of the requests got their widget
                m.put(node + 8, w[item])
                m.must(m.get(m.get(w[item]) + 0xBC), w[item], m.get(node + 0xC))
        words(GRID, **values)(m, w)

    return state


def queued(m: Any, w: int) -> list[int]:
    nodes, node = [], m.must(OBJ + 0x3EA834 | 1, w + 0x350)
    while node:
        nodes.append(node)
        node = m.must(OBJ + 0x3EAAB0 | 1, node)
    return nodes


def content_list(m: Any, *pairs: tuple[int, int]) -> int:
    entry = m.alloc(0x60)
    m.run(CONTENTS + "C1Ev", entry)
    for pair in pairs:
        m.run(CONTENTS + "3addEjj", entry, *pair)
    return entry


def days(m: Any, w: dict[str, int]) -> None:
    """A month of 31 days. Days 1, 2 and 5 have content."""
    m.run(pas.symbol(CALENDAR, "14setContentListEP14PrmCntInfoList"), w[CALENDAR],
          content_list(m, (7, 1), (7, 2), (0, 0), (0, 0), (9, 1)))
    words(CALENDAR, b73c=31, w74c=0x1234)(m, w)


def index_items(name: str) -> Prepare:
    """One group of 12 items in 3 lines of 4. The count comes from a callback, which the harness provides."""
    def state(m: Any, w: dict[str, int]) -> None:
        count = m.alloc(8)
        m.uc.mem_write(count, struct.pack("<4H", 0x230C, 0x600B, 0x4770, 0))  # *answer = 12
        lines, marks, table = m.alloc(4), m.alloc(4), w[name] + 0x3B4
        for offset, value in ((0x15C, 4), (0x160, 3), (0x164, 0), (0x174, marks), (0x178, marks + 1), (0x180, 1),
                              (0x184, 3), (0x188, 0), (0x198, count | 1), (0x19C, lines),
                              (0x1A0, lines + 4), (0x1A4, lines + 4), (0x1A8, 1)):
            m.put(table + offset, value)

    return state


def touch_items(m: Any, w: dict[str, int]) -> None:
    """The same group for the touch index, whose table has other offsets."""
    count = m.alloc(8)
    m.uc.mem_write(count, struct.pack("<4H", 0x230C, 0x600B, 0x4770, 0))
    lines, table = m.alloc(4), w[TOUCH_INDEX] + 0x3B4
    for offset, value in ((0x15C, 4), (0x160, 3), (0x178, 3), (0x18C, count | 1), (0x194, lines), (0x198, lines + 4),
                          (0x19C, lines + 4), (0x1A0, 1)):
        m.put(table + offset, value)


def give(data: bytes) -> Prepare:
    def state(m: Any, w: dict[str, int]) -> None:
        m.put(w[GIVEN], first.stored(m, data))

    return state


def give_params(m: Any, w: dict[str, int]) -> None:
    """An empty parameter list, made the way the callers make it."""
    params = m.must(m.allocators[NEW], 0x14)
    m.run(PARAMS, params, 0)
    m.put(w[GIVEN], params)


def highlighted(surface: int, item: tuple[int, int], count: int) -> Prepare:
    return lambda m, w: views.highlighted(m, {**w, "ViewBaseProduct": w["View"]}, surface, item, count)


F = bits
HIGHLIGHTED = tuple(highlighted(0, item, count) for item in views.ITEMS for count in (0, 3))
GRIDS = (grid(), grid(live=True), grid(1), grid(1, True, 11), grid(live=True, step=90, w33c=1),
         grid(b380=1, w19c=3, w358=7))
SWITCH: Arguments = ((0,), (1,))
NONE: Arguments = ((),)
IMAGES: Arguments = ((0x205C06A,), (0x20E8080,), (0x205D498,), (0xFFFFFFFF,))
COLORS: Arguments = tuple((value,) for value in (0x1000001, 0xFFFFFFFF, 0))
LABEL, PANEL, LOOP, GRID = "GEN_Label", "GEN_Panel", "GEN_IconLoop", "GEN_GridList"
INDEX, TOUCH_INDEX, CALENDAR, CACHE = "GEN_Index", "GEN_IndexTp", "GEN_Calendar", "GEN_CacheInsImg"
BALLOON, ICON_BALLOON, LAYOUT = "GEN_Balloon", "GEN_IconBalloon", "LayoutableWidgetBaseCustom"
VIEW, GIVEN = "View", "given"
WIDGET, SPRITE, LAYOUT_CLASS = "_ZN2ux6wgtsys6Widget", "_ZN2ux6gfxeng6Sprite", "_ZN20LayoutableWidgetBase"

EXPORTS: tuple[Export, ...] = (
    export("O1C", LABEL, "9stopBlinkEv", 0x3C8770, 68, 0x160, stop_blink, NONE,
           (nothing, words(LABEL, w15c=0x50003),
            *(run(LABEL, ("10startBlinkE10WGT_Period", period)) for period in (1, 2)))),
    export("O1C", LABEL, "7setSizeEff", 0x3C93F8, 72, 0x168, label_size,
           ((F(0.0), F(0.0)), (F(40.0), F(30.0)), (F(12.5), F(7.25)), (F(640.0), F(480.0))),
           not_run="the branch for a set backup flag"),
    export("O1C", LABEL, "14setAutoHScrollEb", 0x3C973C, 64, 0x370, label_scroll, SWITCH,
           (nothing, words(LABEL, b370=1), words(LABEL, w378=500), words(LABEL, w378=500, b2d4=1),
            both(words(LABEL, w378=500), run(LABEL, ("14setAutoHScrollEb", 1))))),
    export("O1C", PANEL, "12setEdgeColorEj", 0x4148B0, 62, 0, edge_color, COLORS),
    export("O1C", PANEL, "8setColorEj", 0x4148EE, 20, 0,
           lambda color: lambda r, w: void(r.call(RECT_COLOR, w + 0x15C, 0, color)), COLORS),
    export("O1B", PANEL, "17setRectColorResIDEtj", 0x605FCC, 136, 0, rect_color,
           tuple((rect, *color) for rect in (0, 3) for color in COLORS), offset=0x15C, owner=SPRITE,
           not_run="a rectangle number that does not exist, which stops the program"),
    export("O1C", LOOP, "8setImageEj", 0x3E8134, 110, 0x59C, loop_image, IMAGES),
    export("O1C", BALLOON, "23setBalloonPointWorldPosEN2ux4core7Vector2E", 0x3D6F88, 174, 0x3B4,
           balloon_point(0x3B0, own_size, 0x3D6918, 0x3D693C, 0x3D698C, 0x3D6BB4, 0x3D6DF2),
           ((F(10.0), F(20.0)), (F(600.0), F(400.0)), (F(320.0), F(0.0))),
           tuple(both(words(BALLOON, b51=mode), run(BALLOON, ("12setDirectionENS_12BlnDirectionE", way)),
                      lambda m, w, s=size: void(m.run(BASE_SIZE, w[BALLOON], *s)))
                 for mode in (0, 3) for way in range(5) for size in ((F(0.0), F(9.0)), (F(100.0), F(50.0))))),
    export("O1C", ICON_BALLOON, "23setBalloonPointWorldPosEN2ux4core7Vector2E", 0x3C7EF0, 206, 0x23C,
           balloon_point(0x238, image_size, 0x3C79EC, 0x3C7A10, 0x3C7A6E, 0x3C7C88, 0x3C7EA6),
           ((F(10.0), F(20.0)), (F(600.0), F(400.0)), (F(320.0), F(0.0))),
           tuple(both(run(ICON_BALLOON, ("12setDirectionENS_12BlnDirectionE", way), ("8setImageEjb", image, 0)))
                 for way in range(5) for image in (0x20E8080, 0xFFFFFFFF))),
    export("O1C", INDEX, "9isContentEi", 0x3FB4A0, 86, 0, content(0x23C, True), ((0,), (3,), (0xFFFFFFFF,)),
           (nothing, index_items(INDEX))),
    export("O1C", TOUCH_INDEX, "9isContentEi", 0x4015D8, 60, 0, content(0x250, False), ((0,), (3,), (0xFFFFFFFF,)),
           (nothing, touch_items)),
    export("O1C", INDEX, "17onThumnailReleaseEi", 0x3FB182, 132, 0x59C, release_thumbnail, ((0,), (3,), (90,)),
           (nothing, words(INDEX, w59c=0x1234), both(index_items(INDEX), words(INDEX, w59c=0x1234)))),
    export("O1C", CALENDAR, "19onHighlightEnterKeyEj", 0x3E0B22, 170, 0x74C, enter_day,
           ((0,), (1,), (5,), (0x101,)),
           (nothing, words(CALENDAR, w74c=0x1234), days)),
    export("O1C", CACHE, "21setReadingImageCenterEj", 0x40359A, 14, 0,
           lambda image: lambda r, w: void(r.slot(w, 0x128, image)), IMAGES),
    export("O1C", CACHE, "19setErrorImageCenterEj", 0x4035A8, 14, 0,
           lambda image: lambda r, w: void(r.slot(w, 0x128, image)), IMAGES),
    export("O1B", PANEL, "5resetEb", 0x5EDB94, 84, 0x20, reset, SWITCH,
           (nothing, lambda m, w: m.put(m.system + 0x520, w[PANEL])), owner=WIDGET),
    export("O1B", LAYOUT, "12widgetUpdateEv", 0x412668, 24, 0, update, NONE, (nothing,), owner=LAYOUT_CLASS),
    export("O1B", LAYOUT, "24checkAndHandleDirtyEventEv", 0x41309C, 56, 0x188, dirty_event, NONE,
           (nothing, words(LAYOUT, w19c=1)), owner=LAYOUT_CLASS,
           not_run="the step for a widget whose class answers yes to virtual function 0x178"),
    export("O1B", LAYOUT, "14widgetUserTestEPK9ParamList", 0x3FEDCA, 32, 0, user_test, ((0,), (given,)), (give_params,),
           owner="_ZN13AppWidgetBase"),
    export("O1B", PANEL, "11createLayerERKNS_4core2IDE", 0x5F0FC0, 26, 0,
           lambda _system, number_: create_layer(number_), ((system, given),), (give(b"\5\0\0\0"), give(b"\x07\1\0\0")),
           static=True, owner="_ZN2ux6wgtsys12WidgetSystem"),
    export("O1B", PANEL, "20registerFontFaceFileEhPKch", 0x63DDEC, 76, 0, font_file, ((1, given, 0), (3, given, 1)),
           (give(b"/missing.ttf\0"),), static=True, owner="_ZN2ux4core10TextLayout",
           not_run="the branch without a font engine"),
    export("O1C", GRID, "13unsetListItemEi", 0x3EB100, 74, 0x350, grid_unset, ((0,), (13,), (14,)),
           (nothing, *GRIDS[1:])),
    export("O1C", GRID, "11reqScrollToE17WGT_MoveDirection14WGT_ScrollModejbf", 0x3E85EE, 138, 0x19C, grid_step,
           tuple((way, mode, 2, wait, F(0.5)) for way in range(4) for mode in range(3) for wait in (0, 1)), GRIDS),
    export("O1C", GRID, "11reqScrollToEiib", 0x3EA8D2, 196, 0, grid_show,
           tuple((item, place, 0) for item in (0, 7, 15, 38) for place in (0, 2, 40, 0xFFFFFFFF)), GRIDS,
           not_run="one branch that needs a list with a negative number of lines"),
    export("O1C", GRID, "16setScrollAreaPosEifb", 0x3E9074, 148, 0x19C, grid_position,
           tuple((line, F(1.5), keep) for line in (0, 3, 50, 0xFFFFFFFD) for keep in (0, 1)), GRIDS),
    export("O1C", GRID, "20reqScrollByBarScrollEiii", 0x3EA098, 226, 0x37C, grid_bar,
           ((0, 0, 5), (100, 0, 0), (100, 7, 33), (100, 0, 99)), GRIDS),
    export("O1C", GRID, "16startItemRequestEv", 0x3EB3BC, 212, 0x340, grid_request, NONE, (*GRIDS, grid(step=90))),
    export("O2D", HIGHLIGHTS, "22setDefaultHighlightPosEi", 0x4099E8, 26, 0x10, highlight_default, ((0,),),
           HIGHLIGHTED, owner=HIGHLIGHT),
    export("O2D", HIGHLIGHTS, "19updateHighlightInfoEi", 0x40A324, 78, 0x10, highlight_update, ((0,),),
           HIGHLIGHTED, owner=HIGHLIGHT, not_run="a successful search, which needs an open screen layout"),
    export("O9R", VIEW, "19beginLayoutChangingEv", 0x840E52, 18, 0, forward(0x844902, 0x24, 0x18), NONE, (nothing,)),
)
WIDGETS = (LABEL, PANEL, LOOP, GRID, INDEX, TOUCH_INDEX, CALENDAR, BALLOON, ICON_BALLOON, CACHE, LAYOUT,
           HIGHLIGHTS, VIEW)


class StepsMachine(icons.IconMachine):
    data_files = pas.DATA_FILES

    @property
    def allocators(self) -> dict[str, int]:
        """The harness's memory functions, which every library of the process uses."""
        return {name: address for address, name in self.stubs.items() if name in ALLOCATORS}


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine = StepsMachine(fw_dev_dir)
    machine.bring_up_ui()
    machine.bring_up_thread_data(fw_dev_dir)
    machine.bring_up_resources()
    objects = {}
    for name in WIDGETS:
        if name in views.CONSTRUCTORS:
            objects[name] = machine.alloc(first.WIDGET_BYTES)
            machine.must(icons.VU + views.CONSTRUCTORS[name] | 1, objects[name], 0)
        elif name != VIEW:
            objects[name] = machine.widget(name)
    objects[VIEW] = machine.alloc(first.WIDGET_BYTES)
    machine.run("_ZN4ViewC2EP11ViewManager", objects[VIEW], machine.get(first.requests.VIEW_MANAGER_POINTER))
    objects[GIVEN] = machine.alloc(8)  # not an object: the argument that a state prepared, and the widget system
    machine.put(objects[GIVEN] + 4, machine.system)
    return machine, objects, machine.snapshot()


BATCH = first.Batch(EVIDENCE, "widget-steps-replay.json", EXPORTS, WIDGETS, start_machine,
                    stand_ins=icons.BATCH.stand_ins, shards=first.SHARDS | {"O2D": "O2D_renderer_display.json"})


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCH, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
