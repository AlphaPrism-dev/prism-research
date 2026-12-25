#!/usr/bin/env python3
"""Replay libObj.so widget state, hit-test, timer, highlight and parameter-list exports.

It uses the process of ``libobj_widget_replay``: the same original
constructors, the same byte comparison and no replaced Sony function. Only the rules are new.

Python rather than Rust: it extends that Python tool and drives the Python Unicorn bindings.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.libobj_widget_state_replay --write   # replay, ledger, shards
    python -m tools.research.libobj_widget_state_replay --replay  # replay, compare with the ledgers
    python -m tools.research.libobj_widget_state_replay --check   # offline ledger and shard check
"""
from __future__ import annotations

from pathlib import Path
import struct
import sys
from typing import Any, Callable, Iterator

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libobj_widget_replay as first  # noqa: E402
from tools.research.libobj_widget_replay import OBJ, REDRAW_DONE, Case, Export, ReplayError, Shadow, UiMachine, nothing, redraw, stored  # noqa: E402

# libObj.so image virtual addresses
INT_PARAM, INT_PARAM_BASE = 0x345604, 0xF05660  # constructor; vtable left by the destructor
BOOL_PARAM = 0x345638
PARAM_BASE = 0x108DB4B0  # loaded address of the ParamBase vtable, which viewUnified2.so provides
INT_TYPE, BOOL_TYPE = 1, 5

STAGE = 0x134A380  # method table of the container that holds the layers. It has no position
ELEMENT = 0x30  # a widget's graphics element
WIDGET_LINKS, ELEMENT_LINKS = 0x10, 0x14  # child list inside a widget node and inside an element


# --- tree and element rules ------------------------------------------------------------------
def pointer(m: Shadow, address: int) -> int:
    return m.u32(address) & ~3


def set_pointer(m: Shadow, address: int, value: int) -> None:
    """The two low bits of a link word are flags and stay."""
    m.put32((address, value | m.u32(address) & 3))


def visible(m: Shadow, node: int) -> bool:
    return bool(m.u8(node + 8) & 2)


def touch(m: Shadow, node: int) -> None:
    m.put8(node + 8, m.u8(node + 8) | 1)


def set_flag_visible(m: Shadow, node: int, on: bool) -> bool:
    if visible(m, node) == on:
        return False
    m.put8(node + 8, m.u8(node + 8) & ~2 | 2 * on | 1)
    parent = pointer(m, node + 0xC)
    if parent and not on and visible(m, parent):
        touch(m, parent)
    return True


def set_visible(m: Shadow, element: int, on: bool) -> None:
    if set_flag_visible(m, element, on):
        m.put8(m.machine.graphics + REDRAW_DONE, 0)


def set_mode(m: Shadow, widget: int, mode: int) -> None:
    """Mode 3 hides the widget. A mode other than 0 also resets it, which does nothing without children."""
    mode &= 0xFF
    if m.u8(widget + 0x21) != mode:
        m.put8(widget + 0x21, mode)
        set_visible(m, widget + ELEMENT, mode != 3)


def move_node(m: Shadow, node: int, parent: int, links: int) -> None:
    """Take a node out of its list and put it at the end of the new parent's list."""
    link, old = node + 4, pointer(m, node + 0xC)
    if old:
        after, before = m.u32(link), pointer(m, link + 4)
        if before:
            m.put32((before, after))
        else:
            m.put32((old + links, after))
        set_pointer(m, (after if after else old + links) + 4, before)
        if visible(m, node) and visible(m, old):
            touch(m, old)
    last = pointer(m, parent + links + 4)
    m.put32((last if last else parent + links, link), (link, 0))
    set_pointer(m, link + 4, last)
    set_pointer(m, parent + links + 4, link)
    set_pointer(m, node + 0xC, parent)


def set_layer(m: Shadow, widget: int, layer: int) -> None:
    move_node(m, widget + 4, layer + 0x18, WIDGET_LINKS)
    move_node(m, widget + ELEMENT, layer_element(m, layer), ELEMENT_LINKS)
    redraw(m, widget + ELEMENT)


def layer_element(m: Shadow, layer: int) -> int:
    return m.u32(layer + 0x34) + 0x20


def children(m: Shadow, node: int) -> Iterator[int]:
    link = m.u32(node + WIDGET_LINKS)
    while link:
        yield link - 4
        link = m.u32(link)


def get_widget(m: Shadow, wanted: int) -> int:
    waiting = [layer + 0x18 for layer in first.layers(m)]
    while waiting:
        for node in children(m, waiting.pop()):
            if m.u32(node + 0x20) == wanted:
                return node - 4
            waiting.append(node)
    return 0


def layer_active(m: Shadow, layer: int, on: int) -> None:
    """Mark the whole screen as changed, then switch both parts of the layer."""
    output, view = m.machine.graphics + 0x94, m.u32(layer + 0x34)
    region = output + 0x44 * m.u8(output + 6) + 8
    m.put8(region, 1)
    m.put8(region + 2, 1)
    m.write(region + 4, bytes(4) + m.read(output, 4))
    m.put8(m.machine.graphics + REDRAW_DONE, 1)
    set_visible(m, view + 0x20, bool(on))
    set_flag_visible(m, view + 0xA0, bool(on))


# --- position rules --------------------------------------------------------------------------
def update_world(m: Shadow, element: int) -> None:
    """Refresh a stale element: world position and scale, then its rectangle clipped to the parent."""
    if not m.u8(element + 0x18) & 1:
        return
    m.put8(element + 0x18, m.u8(element + 0x18) & ~1)
    local, scale = [[m.f32(element + at + i) for i in (0, 4)] for at in (0x1C, 0x24)]
    parent = pointer(m, element + 0xC)
    if m.u32(parent) == OBJ + STAGE:  # a layer
        m.floats(element + 0x2C, *local, *scale)
        m.write(element + 0x60, m.read(element + 0x50, 16))
        m.put32((element + 0x48, 0))
        return
    update_world(m, parent)
    if not (m.u8(parent + 0x4C) & 1 and m.u8(element + 0x4C) & 1):
        raise ReplayError("the rule covers clipping elements only")
    origin, factor = [[m.f32(parent + at + i) for i in (0, 4)] for at in (0x2C, 0x34)]
    world = [origin[i] + local[i] * factor[i] for i in (0, 1)]
    scale = [scale[i] * factor[i] for i in (0, 1)]
    m.floats(element + 0x2C, *world, *scale)
    m.put32((element + 0x48, parent))
    low, high = [], []
    for i in (0, 1):
        offset, size = m.f32(element + 0x50 + 4 * i), m.f32(element + 0x58 + 4 * i)
        start, room = m.f32(parent + 0x60 + 4 * i), m.f32(parent + 0x68 + 4 * i)
        low.append((world[i] + offset * scale[i], start))
        high.append((world[i] + (offset + size) * scale[i], start + room))
    if any(high[i][0] < low[i][1] or high[i][1] < low[i][0] for i in (0, 1)):
        m.floats(element + 0x60, 0.0, 0.0, 0.0, 0.0)
        return
    corner = [max(pair) for pair in low]
    m.floats(element + 0x60, *corner, *(min(high[i]) - corner[i] for i in (0, 1)))


def is_hit(m: Shadow, widget: int, point: tuple[float, float]) -> int:
    """The visible rectangle, grown by the four 16-bit margins at +0x130: left, top, right, bottom."""
    element = widget + ELEMENT
    update_world(m, element)
    margin = struct.unpack("<4h", m.read(widget + 0x130, 8))
    area = [m.f32(element + 0x60 + 4 * i) for i in range(4)]
    return int(all(area[i + 2] > 0 and area[i] - margin[i] <= point[i] < area[i] + area[i + 2] + margin[i + 2]
                   for i in (0, 1)))


def local_mouse(m: Shadow, result: int, widget: int, mouse: int) -> int:
    element = widget + ELEMENT
    update_world(m, element)
    point = struct.unpack("<2h", m.read(m.machine.system + 0x14 * mouse + 0x4A8, 4))
    values = []
    for i in (0, 1):
        scale = m.f32(element + 0x34 + 4 * i)
        values.append((point[i] - m.f32(element + 0x2C + 4 * i)) / scale if scale else 0.0)
    m.floats(result, *values)
    return result


# --- timers and icons ------------------------------------------------------------------------


# --- other widget rules ----------------------------------------------------------------------
def set_arena(m: Shadow, widget: int, arena: int) -> None:
    m.put8(widget + 0x154, arena)
    node = m.u32(widget + 0x144)
    while node:
        set_arena(m, m.u32(node + 8), arena)
        node = m.u32(node)


# --- parameter list --------------------------------------------------------------------------
def params_of(m: Shadow, params: int) -> list[int]:
    vector = m.u32(params)
    return [m.u32(at) for at in range(m.u32(vector), m.u32(vector + 4), 4)]


def param_get(m: Shadow, params: int, key: int, kind: int) -> int:
    """The newest match, or in search mode the match after sorting the list by type and key."""
    found = params_of(m, params)
    if m.u8(m.u32(params + 0x10)):
        if not m.u8(m.u32(params + 8)):
            found.sort(key=lambda p: (m.u32(p + 4), m.u32(p + 8)))
            m.put32(*((m.u32(m.u32(params)) + 4 * i, p) for i, p in enumerate(found)))
            m.put8(m.u32(params + 8), 1)
    return next((p for p in reversed(found) if (m.u32(p + 8), m.u32(p + 4)) == (key, kind)), 0)


def param_clear(m: Shadow, params: int) -> None:
    vector = m.u32(params)
    for param in params_of(m, params):
        m.put32((param, OBJ + INT_PARAM_BASE if m.u32(param + 4) == INT_TYPE else PARAM_BASE))
    m.put32((vector + 4, m.u32(vector)), (m.u32(params + 0xC), 1))
    m.put8(m.u32(params + 8), 0)
    m.put8(m.u32(params + 0x10), 0)


# --- cases -----------------------------------------------------------------------------------
Widgets = dict[str, int]
Prepare = Callable[[UiMachine, Widgets], None]
SET_POS = "_ZN2ux6wgtsys6Widget11setLocalPosERKNS_4core7Vector2E"
SET_MODE, SET_LAYER = "_ZN2ux6wgtsys6Widget7setModeENS1_10WidgetModeE", "_ZN2ux6wgtsys6Widget10setLayerIDERKNS_4core2IDE"
IS_HIT, ACTIVE = "_ZN2ux6wgtsys6Widget5isHitERKNS_4core7Vector2E", "_ZN2ux6wgtsys5Layer9setActiveEb"
SCROLL, METER = "_ZN13GEN_BarScroll15updateBarScrollEtttb", "_ZN18GEN_AudioLvMeterBI13updateLvMeterEtt"
GET_PARAM, CLEAR_PARAMS = "_ZNK9ParamList3getEmm", "_ZN9ParamList5clearEv"


def vector(m: UiMachine, x: float, y: float) -> int:
    return stored(m, struct.pack("<2f", x, y))


def chain(*steps: Prepare) -> Prepare:
    def prepare(m: UiMachine, w: Widgets) -> None:
        for step in steps:
            step(m, w)
    return prepare


def called(symbol: str, name: str, *args: int) -> Prepare:
    return lambda m, w: first.void(m.run(symbol, w[name], *args))


def poked(name: str, offset: int, layout: str, *values: Any) -> Prepare:
    return lambda m, w: m.uc.mem_write(w[name] + offset, struct.pack("<" + layout, *values))


def mode_cases() -> Iterator[Case]:
    for name in ("GEN_Panel", "GEN_Histogram"):
        for before in (None, 1, 3):
            for mode in (0, 1, 2, 3, 4, 0x103):
                yield Case(nothing if before is None else called(SET_MODE, name, before),
                           lambda m, w, n=name, v=mode: (w[n], v), lambda s, w, n=name, v=mode: set_mode(s, w[n], v))


def used_region(m: UiMachine, _w: Widgets) -> None:
    m.uc.mem_write(m.graphics + 0x9C, bytes(0x88))


def active_cases() -> Iterator[Case]:
    def off(m: UiMachine, _w: Widgets) -> None:
        for layer in first.layers(Shadow(m)):
            m.run(ACTIVE, layer, 0)

    for prepare in (nothing, used_region, off, chain(off, used_region)):
        for index in (0, 1):
            for on in (0, 1):
                yield Case(prepare, lambda m, w, a=(index, on): (first.layers(Shadow(m))[a[0]], a[1]),
                           lambda s, w, a=(index, on): layer_active(s, first.layers(s)[a[0]], a[1]))


def on_layer(name: str, index: int) -> Prepare:
    return lambda m, w: first.void(m.run(SET_LAYER, w[name], first.layers(Shadow(m))[index] + 4))


def layer_id_cases() -> Iterator[Case]:
    hidden = called(SET_MODE, "GEN_Panel", 3)
    for prepare in (first.add_layers, chain(first.add_layers, hidden), chain(first.add_layers, on_layer("GEN_QRCode", 2)),
                    chain(first.add_layers, on_layer("GEN_Panel", 2), on_layer("GEN_QRCode", 2), on_layer("GEN_Lines", 2))):
        for name in ("GEN_Panel", "GEN_QRCode", "GEN_CalcHltInfo"):
            for index in range(4):
                yield Case(prepare, lambda m, w, n=name, i=index: (w[n], first.layers(Shadow(m))[i] + 4),
                           lambda s, w, n=name, i=index: set_layer(s, w[n], first.layers(s)[i]))


def numbered(m: UiMachine, w: Widgets) -> None:
    for number, widget in enumerate(w.values()):
        m.put(widget + 0x24, 0x5000 + number)


def find_cases() -> Iterator[Case]:
    for prepare in (numbered, chain(numbered, first.add_layers, on_layer("GEN_Panel", 2), on_layer("GEN_Button", 3))):
        for number in range(len(WIDGETS) + 1):
            yield Case(prepare, lambda m, w, n=number: (m.system, stored(m, struct.pack("<I", 0x5000 + n))),
                       lambda s, w, n=number: get_widget(s, 0x5000 + n))


def placed(x: float, y: float, scale: tuple[float, float], margins: tuple[int, ...] = (0, 0, 0, 0)) -> Prepare:
    return chain(first.sized("GEN_Panel", (40.0, 30.0)), poked("GEN_Panel", ELEMENT + 0x24, "2f", *scale),
                 poked("GEN_Panel", 0x130, "4h", *margins),
                 lambda m, w: first.void(m.run(SET_POS, w["GEN_Panel"], vector(m, x, y))))


def hit_cases() -> Iterator[Case]:
    for prepare in (nothing, placed(0.0, 0.0, (1.0, 1.0)), placed(100.0, 50.0, (1.0, 1.0)),
                    placed(100.0, 50.0, (2.0, 0.5)), placed(-10.0, 470.0, (1.0, 1.0)), placed(700.0, 0.0, (1.0, 1.0)),
                    placed(100.0, 50.0, (1.0, 1.0), (1, 2, 3, 4)), placed(100.0, 50.0, (1.0, 1.0), (-1, -2, -3, -4)),
                    chain(placed(100.0, 50.0, (1.0, 1.0)), known_position)):
        for point in ((0.0, 0.0), (100.0, 50.0), (99.0, 48.0), (98.5, 48.0), (139.5, 79.5), (140.0, 60.0), (120.0, 80.0),
                      (142.5, 83.5), (143.0, 60.0), (101.0, 52.0), (170.0, 60.0), (29.5, 475.0), (120.0, 65.0)):
            yield Case(prepare, lambda m, w, p=point: (w["GEN_Panel"], vector(m, *p)),
                       lambda s, w, p=point: is_hit(s, w["GEN_Panel"], p))


def known_position(m: UiMachine, w: Widgets) -> None:
    m.run(IS_HIT, w["GEN_Panel"], vector(m, 0.0, 0.0))


def mouse_cases() -> Iterator[Case]:
    def mice(m: UiMachine, _w: Widgets) -> None:
        for index in range(4):
            m.uc.mem_write(m.system + 0x14 * index + 0x4A8, struct.pack("<2h", 120 * index, 300 - 200 * index))

    for prepare in (mice, chain(mice, placed(100.0, 50.0, (2.0, 0.5))), chain(mice, placed(100.0, 50.0, (0.0, 4.0))),
                    chain(mice, placed(100.0, 50.0, (4.0, 0.0)))):
        for index in range(4):
            def args(m: UiMachine, w: Widgets, i: int = index) -> tuple[int, ...]:
                result = stored(m, b"\x55" * 8)
                return result, w["GEN_Panel"], i

            yield Case(prepare, args, lambda s, w, i=index: local_mouse(s, s.mark - 0x18, w["GEN_Panel"], i))


def arena_cases() -> Iterator[Case]:
    for name in ("GEN_Panel", "GEN_IconLoop", "GEN_BarScroll", "GEN_Calendar", "GEN_EditBox"):
        for arena in (0, 3, 0xFF):
            yield Case(nothing, lambda m, w, n=name, a=arena: (w[n], a), lambda s, w, n=name, a=arena: set_arena(s, w[n], a))


def new_list(m: UiMachine, entries: tuple[tuple[int, int], ...], search: int) -> int:
    params = m.alloc(0x14)
    m.run("_ZN9ParamListC1Ej", params, 0)
    for number, (key, kind) in enumerate(entries):
        param = m.alloc(0x14)
        m.must(OBJ + (INT_PARAM if kind == INT_TYPE else BOOL_PARAM) | 1, param, number)
        m.run("_ZN9ParamList3addEmP9ParamBase", params, key, param)
    m.uc.mem_write(m.get(params + 0x10), bytes((search,)))
    return params


ENTRIES = ((5, INT_TYPE), (2, BOOL_TYPE), (2, INT_TYPE), (9, BOOL_TYPE), (0, INT_TYPE))


def param_cases(clear: bool) -> Callable[[], Iterator[Case]]:
    lists = ((), ENTRIES[:1], ENTRIES, *(() if clear else (ENTRIES + ENTRIES[:2],)))

    def cases() -> Iterator[Case]:
        for entries in lists:
            for search in (0, 1):
                if search and len(set(entries)) != len(entries):
                    continue  # the original sort does not keep the order of equal entries
                box: list[int] = []

                def args(m: UiMachine, _w: Widgets, *rest: int, e: Any = entries, f: int = search,
                         b: list[int] = box) -> tuple[int, ...]:
                    b[:] = [new_list(m, e, f)]
                    return b[0], *rest

                if clear:
                    yield Case(nothing, args, lambda s, w, b=box: param_clear(s, b[0]))
                    continue
                for key, kind in (*ENTRIES, (5, BOOL_TYPE), (7, INT_TYPE)):
                    yield Case(nothing, lambda m, w, k=(key, kind), a=args: a(m, w, *k),
                               lambda s, w, k=(key, kind), b=box: param_get(s, b[0], *k))
    return cases


WIDGET_EXPORTS: tuple[Export, ...] = (
    Export("O1B", SET_MODE, 0x5ED9A0, 12, mode_cases, "the reset of child widgets"),
    Export("O1B", ACTIVE, 0x5EF1A6, 14, active_cases),
    Export("O1B", SET_LAYER, 0x5ED584, 92, layer_id_cases, "the reset for the empty id"),
    Export("O1B", IS_HIT, 0x5ED0F8, 218, hit_cases, "a class with its own hit test"),
    Export("O1B", "_ZN2ux6wgtsys6Widget17calcLocalMousePosEh", 0x5ED268, 96, mouse_cases),
    Export("O1B", "_ZN13AppWidgetBase10setArenaIDEh", 0x3FEDEA, 94, arena_cases),
)
LOOKUP_EXPORTS: tuple[Export, ...] = (
    Export("O9R", "_ZNK2ux6wgtsys12WidgetSystem9getWidgetERKNS_4core2IDE", 0x5F19F8, 30, find_cases,
           "a widget that reports itself deleted"),
    Export("O9R", GET_PARAM, 0x841EA4, 284, param_cases(False)),
    Export("O9R", CLEAR_PARAMS, 0x84135C, 12, param_cases(True)),
)
WIDGETS = ("GEN_Panel", "GEN_Histogram", "GEN_Lines", "GEN_CacheInsImg", "GEN_QRCode", "GEN_Button", "GEN_BarScroll",
           "GEN_EditBox", "GEN_Icon", "GEN_IconLoop", "GEN_AudioLvMeterBI", "GEN_Calendar", "GEN_CalcHltInfo")


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine = UiMachine(fw_dev_dir)
    machine.bring_up_ui()
    # The first notice of a scroll bar computes its event id once. A spare bar takes that step.
    machine.run(SCROLL, machine.widget("GEN_BarScroll"), 10, 3, 0, 1)
    widgets = {name: machine.widget(name) for name in WIDGETS}
    return machine, widgets, machine.snapshot()


BATCHES = (
    first.Batch("E2400009", "widget-state-replay.json", WIDGET_EXPORTS, WIDGETS, start_machine),
    first.Batch("E2400010", "parameter-list-replay.json", LOOKUP_EXPORTS, WIDGETS, start_machine),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
