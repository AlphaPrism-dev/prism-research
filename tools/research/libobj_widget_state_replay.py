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
from tools.research.libobj_widget_replay import (  # noqa: E402
    OBJ, REDRAW_DONE, Case, Export, ReplayError, Shadow, UiMachine, bits, nothing, redraw, stored)


# libObj.so image virtual addresses
NEXT_ID = 0x1381F0C  # counter behind ux::core::ID::genID
INT_PARAM, INT_PARAM_BASE = 0x345604, 0xF05660  # constructor; vtable left by the destructor
BOOL_PARAM = 0x345638
PARAM_BASE = 0x108DB4B0  # loaded address of the ParamBase vtable, which viewUnified2.so provides
INT_TYPE, BOOL_TYPE = 1, 5

STAGE = 0x134A380  # method table of the container that holds the layers. It has no position
ELEMENT = 0x30  # a widget's graphics element
WIDGET_LINKS, ELEMENT_LINKS = 0x10, 0x14  # child list inside a widget node and inside an element
NOW_MS = 1000 * 1000  # the clock stand-in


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


def set_local_pos(m: Shadow, widget: int, x: float, y: float) -> None:
    if m.floats(widget + ELEMENT + 0x1C, x, y):
        m.put8(widget + ELEMENT + 0x18, m.u8(widget + ELEMENT + 0x18) | 1)
        touch(m, widget + ELEMENT)
        redraw(m, widget + ELEMENT)


# --- timers and icons ------------------------------------------------------------------------
def add_timer(m: Shadow, widget: int, kind: int, interval: int) -> int:
    node, number, system = m.alloc(0x30), m.u32(OBJ + NEXT_ID), m.machine.system
    due, tail = (NOW_MS + interval) * 1000, m.u32(system + 0x508)
    m.put32((OBJ + NEXT_ID, number + 1), (node, m.u32(widget + 0x24)), (node + 4, number), (node + 8, kind),
            (node + 0xC, interval), (node + 0x10, due), (node + 0x14, due >> 32), (node + 0x18, 0),
            (node + 0x20, NOW_MS), (node + 0x24, 0), (node + 0x28, tail), (node + 0x2C, 0),
            (tail + 0x2C if tail else system + 0x504, node), (system + 0x508, node))
    return number


def remove_timer(m: Shadow, widget: int, field: int) -> None:
    """Drop the timer whose id the widget keeps in ``field``."""
    wanted, system = m.u32(widget + field), m.machine.system
    if not wanted:
        return
    m.put32((widget + field, 0))
    node = m.u32(system + 0x504)
    while node and (m.u32(node), m.u32(node + 4)) != (m.u32(widget + 0x24), wanted):
        node = m.u32(node + 0x2C)
    if node:
        before, after = m.u32(node + 0x28), m.u32(node + 0x2C)
        m.put32((before + 0x2C if before else system + 0x504, after), (after + 0x28 if after else system + 0x508, before),
                (node + 0x28, 0), (node + 0x2C, 0))


def blink_interval(m: Shadow, box: int, interval: int) -> None:
    m.put16(box + 0x6D8, interval)
    remove_timer(m, box, 0x6D4)
    if interval & 0xFFFF:
        m.put32((box + 0x6D4, add_timer(m, box, 1, interval & 0xFFFF)))


def stop_blink(m: Shadow, icon: int) -> None:
    remove_timer(m, icon, 0x218)
    if m.u8(icon + 0x6F) != 0xFF:
        m.put8(icon + 0x6F, 0xFF)
        touch(m, icon + ELEMENT)
        redraw(m, icon + ELEMENT)
    m.put16(icon + 0x214, 0)
    m.put32((icon + 0x21C, 0))


def icon_size(m: Shadow, icon: int, width: float, height: float) -> None:
    first.widget_size(m, icon, width, height)
    m.put8(icon + 0x205, 1)


def clip_scaling(m: Shadow, icon: int, *v: float) -> None:
    """Show the image part v[0:4] in the area v[4:8]. An icon with an own image size ignores it."""
    if m.u32(icon + 0x1F0) or m.u32(icon + 0x1F4) or min(v[2], v[3], v[6], v[7]) < 0:
        return
    first.set_pos(m, icon + 0x15C, 0, v[4], v[5])
    first.set_image_pos(m, icon + 0x15C, 0, v[0], v[1])
    first.set_size(m, icon + 0x15C, 0, v[6], v[7], image=(v[2], v[3]))
    m.put8(icon + 0x209, 1)


def loop_shift(m: Shadow, loop: int, shift: int) -> None:
    """Split the loop at the shift. The second icon fills the gap that the first one leaves."""
    width, height = m.f32(loop + 0x88), m.f32(loop + 0x8C)
    if not int(width):
        return
    rest = abs(shift) % int(width) * (-1 if shift < 0 else 1)
    m.put16(loop + 0x59C, rest)
    near = float(rest) if rest >= 0 else width + rest
    far = width - rest if rest >= 0 else float(-rest)
    icon_size(m, loop + 0x37C, far, height)
    icon_size(m, loop + 0x15C, near, height)
    set_local_pos(m, loop + 0x37C, near, 0.0)
    for icon, start, part in ((loop + 0x37C, 0.0, far), (loop + 0x15C, far, near)):
        first.set_image_pos(m, icon + 0x15C, 0, start, 0.0)
        first.set_size(m, icon + 0x15C, 0, part, height, image=(part, height))
        m.put8(icon + 0x209, 1)


# --- other widget rules ----------------------------------------------------------------------
def set_arena(m: Shadow, widget: int, arena: int) -> None:
    m.put8(widget + 0x154, arena)
    node = m.u32(widget + 0x144)
    while node:
        set_arena(m, m.u32(node + 8), arena)
        node = m.u32(node)


def edit_box_size(m: Shadow, box: int, width: float, height: float) -> None:
    first.widget_size(m, box, width, height)
    first.widget_size(m, box + 0x300, width, height)
    letter = m.u32(box + 0x2E4)
    if letter:
        m.put32((box + 0x6CC, int(width / letter)))


def cached_image_reset(m: Shadow, widget: int) -> None:
    redraw(m, widget + 0x164)
    m.put32(*((widget + at, 0) for at in (0x1F4, 0x1F8, 0x204, 0x208)))


def meter(m: Shadow, widget: int, level: int, peak: int) -> None:
    if not m.u16(widget + 0x61C) or (level, peak) == (m.u16(widget + 0x63E), m.u16(widget + 0x640)):
        return
    m.put16(widget + 0x63E, level)
    m.put16(widget + 0x640, peak)
    base = m.u16(widget + 0x62A)
    step = m.u16(widget + 0x620) + m.u16(widget + 0x626) - base
    first.set_size(m, widget + 0x43C, 0, float(base + level * step if level else 0), float(m.u16(widget + 0x628)))
    mark = widget + 0x55C
    set_visible(m, mark, bool(peak) and level <= peak)
    if peak and level <= peak:
        first.set_pos(m, mark, 0, float((peak - 1) * step), 0.0)
        first.set_image_pos(m, mark, 0, float((peak - 1) * step), 0.0)


def highlight(m: Shadow, calendar: int, item: int, show: int) -> None:
    icon = calendar + 0x514
    if not show:
        set_mode(m, icon, 3)
        return
    set_mode(m, icon, 0)
    columns = m.u32(calendar + 0x478)
    cell = (item % columns, item // columns) if columns else (0, 0)
    place = struct.unpack("<4H", m.read(calendar + 0x740, 8))
    set_local_pos(m, icon, *(cell[i] * m.f32(calendar + 0x484 + 4 * i) + place[i] for i in (0, 1)))
    icon_size(m, icon, float(place[2]), float(place[3]))
    m.put32((icon + 0x210, 0xFFFFFFFF))  # the calendar has no highlight image
    m.put16(icon + 0x207, m.u16(icon + 0x207) & 0xFF00)
    redraw(m, icon + 0x15C)
    m.put8(icon + 0x205, 0)


def quotient(a: int, b: int) -> int:
    return abs(a) // b * (-1 if a < 0 else 1)


def scroll_update(m: Shadow, scroll: int, total: int, page: int, top: int, notify: int) -> None:
    """Size and place the knob for ``page`` of ``total`` lines from ``top`` on."""
    bar, before, after = scroll + 0x190, m.u16(scroll + 0xD36), m.u16(scroll + 0xD38)
    if page >= total:
        page, top = total, 0
    elif page + top >= total:
        top = total - page
    track = int(m.f32(scroll + (0x8C if m.u32(bar + 0x27C) else 0x88)))
    head, tail, room = m.u16(bar + 0x284), m.u16(bar + 0x286), track - before - after
    knob = quotient(page * room, total) & 0xFFFF if total else 0
    start = quotient(top * room, total) & 0xFFFF if total else 0
    if knob < head + tail:
        if total:
            start = quotient(top * (room - head - tail + knob), total) & 0xFFFF
        knob = head + tail
    if page + top == total:
        start = room - knob & 0xFFFF
    for part, used in ((bar, True), (scroll + 0x430, m.u8(scroll + 0x18C) and m.u8(scroll + 0xD44)),
                       (scroll + 0x6D0, m.u8(scroll + 0x18C) and m.u8(scroll + 0xD45))):
        if used:
            offset = before + start & 0xFFFF
            m.put16(part + 0x288, offset)
            if m.floats(part + 0x1EC + (0x20 if m.u32(part + 0x27C) else 0x1C), float(offset)):
                redraw(m, part + 0x1EC)
            first.bar_length(m, part, knob, 1, 1)
    full, known, was = knob == m.u16(bar + 0x28E) - before - after, m.u8(scroll + 0xD34), m.u8(scroll + 0xD35)
    if known and bool(was) == full:
        return
    m.write(scroll + 0xD34, bytes((1, full)))
    dropped_event(m, full)


def dropped_event(m: Shadow, value: bool) -> None:
    """The scroll bar has no event number, so the list with the flag is built, then freed unsent."""
    params, vector, owners, is_sorted, ids, by_search = (m.alloc(size) for size in (0x14, 0xC, 4, 1, 4, 1))
    param, store = m.alloc(0x14), m.alloc(4)
    m.put32((params, vector), (params + 4, owners), (params + 8, is_sorted), (params + 0xC, ids), (params + 0x10, by_search),
            (vector, store), (vector + 4, store), (vector + 8, store + 4), (owners, 0), (ids, 1),
            (param, PARAM_BASE), (param + 4, BOOL_TYPE), (param + 8, 3), (param + 0xC, 1), (store, param))
    m.put8(param + 0x10, value)


def next_item(m: Shadow, info: int, direction: int, item: int, result: int) -> int:
    """Step the highlight: 0 line back, 1 line on, 2 item back, 3 item on. Each edge has its own loop type."""
    count, lines, per_line = m.u32(info + 0x15C), m.u16(info + 0x160), m.u16(info + 0x162)
    if per_line == 1:
        lines, width = count, 1
    elif lines == 1:
        width = count
    else:
        lines, width = -(-count // per_line), per_line
    line, at = divmod(item, width)
    loop = [m.u32(info + address) for address in (0x16C, 0x170, 0x174)]
    if direction == 0:
        line -= 1
        if line < 0:
            line = lines - 1 if loop[0] in (1, 2) else 0
            if loop[0] == 2:
                at = at + 1 if at + 1 < width else 0
    elif direction == 1:
        line += 1
        if line >= lines:
            line = 0 if loop[1] in (1, 2) else lines - 1
            if loop[1] == 2:
                at = at - 1 if at else width - 1
    elif direction == 2:
        at -= 1
        if at < 0:
            at = width - 1 if loop[2] in (1, 2) else 0
            if loop[2] == 2:
                line = line - 1 if line else lines - 1
    elif direction == 3:
        at += 1
        if at >= width or line * per_line + at > count - 1:
            at = 0 if loop[2] in (1, 2) else width - 1
            if loop[2] == 2:
                line = line + 1 if line + 1 < lines else 0
    found = min(line * per_line + at, count - 1)
    m.put32((result, found))
    return int(found != item)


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
BLINK, START_BLINK = "_ZN11GEN_EditBox22setCursorBlinkIntervalEt", "_ZN8GEN_Icon10startBlinkE10WGT_Period"
CLIP, SHIFT = "_ZN8GEN_Icon19setImageClipScalingEffffffff", "_ZN12GEN_IconLoop10setSiftPosEs"
SCROLL, METER = "_ZN13GEN_BarScroll15updateBarScrollEtttb", "_ZN18GEN_AudioLvMeterBI13updateLvMeterEtt"
HIGHLIGHT, NEXT_ITEM = "_ZN12GEN_Calendar11setHltImageEjb", "_ZN15GEN_CalcHltInfo15calcNextItemPosE17WGT_MoveDirectionjPj"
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


def blinking(m: UiMachine, w: Widgets) -> None:
    """Three timers, so that a removal from the start, the middle and the end is seen."""
    m.run(START_BLINK, w["GEN_Icon"], 500)
    m.run(BLINK, w["GEN_EditBox"], 700)
    m.run(START_BLINK, w["GEN_IconLoop"] + 0x15C, 500)


def blink_cases() -> Iterator[Case]:
    for prepare in (nothing, blinking, called(BLINK, "GEN_EditBox", 9)):
        for interval in (0, 1, 500, 65535):
            yield Case(prepare, lambda m, w, n=interval: (w["GEN_EditBox"], n),
                       lambda s, w, n=interval: blink_interval(s, w["GEN_EditBox"], n))


def stop_cases() -> Iterator[Case]:
    for prepare in (nothing, called(START_BLINK, "GEN_Icon", 500), blinking):
        for name, inner in (("GEN_Icon", 0), ("GEN_IconLoop", 0x15C)):
            yield Case(prepare, lambda m, w, n=name, i=inner: (w[n] + i,), lambda s, w, n=name, i=inner: stop_blink(s, w[n] + i))


def edit_box_sizes() -> Iterator[Case]:
    for letter in (0, 1, 7, 24):
        for size in first.SIZES:
            yield Case(poked("GEN_EditBox", 0x2E4, "I", letter), lambda m, w, z=size: (w["GEN_EditBox"], bits(z[0]), bits(z[1])),
                       lambda s, w, z=size: edit_box_size(s, w["GEN_EditBox"], *z))


def reset_cases() -> Iterator[Case]:
    for prepare in (nothing, chain(poked("GEN_CacheInsImg", 0x1F4, "2I", 5, 6), poked("GEN_CacheInsImg", 0x204, "2I", 7, 8))):
        yield Case(prepare, lambda m, w: (w["GEN_CacheInsImg"],), lambda s, w: cached_image_reset(s, w["GEN_CacheInsImg"]))


def clip_cases() -> Iterator[Case]:
    values = ((1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0), (0.0,) * 8, (1.0, 2.0, 7.0, 8.0, 5.0, 6.0, 7.0, 8.0),
              *(tuple(-1.0 if i == j else 9.0 for i in range(8)) for j in range(8)))
    for prepare in (nothing, called(CLIP, "GEN_Icon", *map(bits, values[0])), poked("GEN_Icon", 0x1F0, "2I", 1, 0),
                    poked("GEN_Icon", 0x1F0, "2I", 0, 1)):
        for value in values:
            yield Case(prepare, lambda m, w, v=value: (w["GEN_Icon"], *map(bits, v)),
                       lambda s, w, v=value: clip_scaling(s, w["GEN_Icon"], *v))


def shift_cases() -> Iterator[Case]:
    for size in ((0.0, 30.0), (0.5, 30.0), (40.0, 30.0), (12.5, 7.25), (640.0, 480.0)):
        for before in (0, 5):
            for shift in (0, 5, 40, 47, 1000, -5, -40, -47, 32767, -32768):
                yield Case(chain(first.sized("GEN_IconLoop", size), called(SHIFT, "GEN_IconLoop", before)),
                           lambda m, w, n=shift: (w["GEN_IconLoop"], n & 0xFFFFFFFF),
                           lambda s, w, n=shift: loop_shift(s, w["GEN_IconLoop"], n))


def meter_cases() -> Iterator[Case]:
    for segments, built in ((0, 0), (20, 1)):
        prepare = chain(poked("GEN_AudioLvMeterBI", 0x61C, "H", segments), poked("GEN_AudioLvMeterBI", 0x620, "H", 9),
                        poked("GEN_AudioLvMeterBI", 0x626, "3H", 6, 12, 4), poked("GEN_AudioLvMeterBI", 0x63C, "B", built))
        for before in ((0, 0), (3, 5)):
            for call in ((0, 0), (3, 5), (5, 5), (6, 5), (0, 1), (20, 0), (0, 20)):
                yield Case(chain(prepare, called(METER, "GEN_AudioLvMeterBI", *before)),
                           lambda m, w, c=call: (w["GEN_AudioLvMeterBI"], *c), lambda s, w, c=call: meter(s, w["GEN_AudioLvMeterBI"], *c))


def highlight_cases() -> Iterator[Case]:
    grid = chain(poked("GEN_Calendar", 0x740, "4H", 3, 4, 20, 30), poked("GEN_Calendar", 0x478, "I", 7),
                 poked("GEN_Calendar", 0x484, "2f", 24.0, 18.5))
    for prepare in (nothing, grid, chain(grid, called(HIGHLIGHT, "GEN_Calendar", 3, 1)),
                    chain(grid, called(HIGHLIGHT, "GEN_Calendar", 0, 0)), chain(grid, poked("GEN_Calendar", 0x478, "I", 0))):
        for item, show in ((0, 1), (3, 1), (7, 1), (41, 1), (3, 0)):
            yield Case(prepare, lambda m, w, a=(item, show): (w["GEN_Calendar"], *a),
                       lambda s, w, a=(item, show): highlight(s, w["GEN_Calendar"], *a))


def scroll_cases() -> Iterator[Case]:
    calls = ((0, 0, 0, 1), (10, 3, 0, 1), (10, 3, 5, 0), (10, 3, 7, 1), (10, 3, 9, 1), (10, 10, 2, 1), (10, 20, 2, 0),
             (1000, 3, 400, 1), (1000, 3, 997, 1), (1, 1, 0, 0))
    for shape in first.BARS:
        def prepare(m: UiMachine, w: Widgets, b: first.Bar = shape) -> None:
            scroll = w["GEN_BarScroll"]
            for inner in (0x190, 0x430, 0x6D0):
                first.set_bar(m, scroll + inner, b)
            first.margins(m, scroll, b)
            m.run(first.SET_SIZE, scroll, *([bits(float(b.length))] * 2))
            m.uc.mem_write(scroll + 0x18C, bytes((b.tile or b.plain,)))
            m.uc.mem_write(scroll + 0xD44, bytes((1, b.plain)))

        for before in (nothing, called(SCROLL, "GEN_BarScroll", 10, 3, 0, 0), called(SCROLL, "GEN_BarScroll", 10, 10, 0, 0)):
            for call in calls:
                yield Case(chain(prepare, before), lambda m, w, c=call: (w["GEN_BarScroll"], *c),
                           lambda s, w, c=call: scroll_update(s, w["GEN_BarScroll"], *c))


def next_item_cases() -> Iterator[Case]:
    for count, lines, per_line in ((12, 3, 4), (10, 3, 4), (5, 5, 1), (5, 1, 4), (1, 3, 4)):
        for loop in (0, 1, 2):
            prepare = chain(poked("GEN_CalcHltInfo", 0x15C, "I2H", count, lines, per_line),
                            poked("GEN_CalcHltInfo", 0x16C, "3I", loop, loop, loop))
            for direction in range(5):
                for item in range(count):
                    yield Case(prepare, lambda m, w, a=(direction, item): (w["GEN_CalcHltInfo"], *a, stored(m, b"\x55" * 4)),
                               lambda s, w, a=(direction, item): next_item(s, w["GEN_CalcHltInfo"], *a, s.mark - 0x18))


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
CONTROL_EXPORTS: tuple[Export, ...] = (
    Export("O1C", BLINK, 0x3F76A4, 30, blink_cases),
    Export("O1C", "_ZN11GEN_EditBox7setSizeEff", 0x3F71C4, 100, edit_box_sizes),
    Export("O1C", "_ZN15GEN_CacheInsImg5resetEv", 0x403C44, 82, reset_cases, "a reset with a pending image message"),
    Export("O1C", "_ZN8GEN_Icon9stopBlinkEv", 0x3E1914, 72, stop_cases),
    Export("O1C", CLIP, 0x3E1CB6, 172, clip_cases),
    Export("O1C", SHIFT, 0x3E8010, 282, shift_cases),
    Export("O1C", METER, 0x3E762C, 252, meter_cases, "the creation of the meter image on first use"),
    Export("O1C", HIGHLIGHT, 0x3E0BCC, 166, highlight_cases, "a calendar with a highlight image"),
    Export("O1C", NEXT_ITEM, 0x4075E2, 284, next_item_cases),
    Export("O1C", SCROLL, 0x3CCE4A, 690, scroll_cases, "a registered scroll handler and sending the event of a bar that has an event number"),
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
    first.Batch("E2400011", "timer-image-bar-replay.json", CONTROL_EXPORTS, WIDGETS, start_machine),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
