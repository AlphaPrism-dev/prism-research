#!/usr/bin/env python3
"""Replay libObj.so widget, sprite and layer exports on widgets built by Sony's constructors.

The process of E3700003 is extended with the original widget system, graphics engine and layers.
Each widget then comes from its own original constructor. For every case a rule in this file
predicts each byte that changes; the replay compares that prediction with all writable library
memory and the heap. No Sony function is replaced.

``BATCHES`` lists the evidence records; ``--evidence`` selects one of them.

Python rather than Rust: it drives the Python Unicorn bindings and reuses the E3700003 process.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.libobj_widget_replay --write   # replay, ledger, shards
    python -m tools.research.libobj_widget_replay --replay  # replay, compare with the ledgers
    python -m tools.research.libobj_widget_replay --check   # offline ledger and shard check
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import sys
from typing import Any, Callable, Iterator, NamedTuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import viewunified2_orientation_replay as base  # noqa: E402
from tools.research import viewunified2_orientation_requests as requests  # noqa: E402

MAP_DIR = ROOT / "docs" / "libobj-map"
SHARDS = {"O1B": "O1B_ux_viewbase_input.json", "O1C": "O1C_gen_widgets_menus.json", "O9R": "O9R_residue.json"}
ReplayError = base.ReplayError
OBJ = base.OBJ_BASE

# libObj.so image virtual addresses
DISPLAY_POINTER = 0x13EF7D8
CORE_POINTER = 0x13EF810
CORE_INIT = 0x641220
EASING_INIT = 0x5EFAD4
GRAPHICS_CREATE = 0x5ECEF8
WIDGET_SYSTEM_CTOR = 0x5F2B3C
WIDGET_SYSTEM_SIZE = 0x528
DISPLAY_SIZE_SLOT, DISPLAY_STATE_SLOT = 0x5C, 0x24
SCREEN = (640, 480)  # the size libObj.so 0x600F94 asks for
WIDGET_BYTES = 0x1400  # more than any widget here uses

RECT = 0x2C  # bytes per sprite rectangle
BLANK_RECT = bytes(0x22) + b"\xff" * 4 + bytes(2) + b"\xff" * 4  # white, no color id
REDRAW_DONE = 0x224  # graphics-engine byte; a visible change clears it


class UiMachine(requests.BackupMachine):
    """The E3700003 process with the original widget system on top."""

    def bring_up_ui(self) -> None:
        a, uc = self.a, self.uc
        # The camera's kernel enables VFP for user processes. Unicorn starts with it off.
        uc.reg_write(a.UC_ARM_REG_C1_C0_2, uc.reg_read(a.UC_ARM_REG_C1_C0_2) | 0xF << 20)
        uc.reg_write(a.UC_ARM_REG_FPEXC, 1 << 30)
        self.bring_up()
        core = self.alloc(0x18)
        self.must(OBJ + CORE_INIT | 1, core, 0, 0)
        self.put(OBJ + CORE_POINTER, core)
        # Stand-in for the display driver: it reports a size. Any other use stops the run.
        self.screen = self.alloc(4)
        uc.mem_write(self.screen, struct.pack("<2H", *SCREEN))
        table = self.alloc(0x100)
        uc.mem_write(table, struct.pack("<64I", *(self._stub(f"display+0x{4 * i:x}") for i in range(64))))
        display = self.alloc(4)
        self.put(display, table)
        self.put(OBJ + DISPLAY_POINTER, display)
        self.must(OBJ + EASING_INIT | 1)
        # The creator's last step sets OpenGL state. Every object exists by then.
        outcome, _ = self.call(OBJ + GRAPHICS_CREATE | 1)
        if outcome != f"unbound:display+0x{DISPLAY_STATE_SLOT:x}":
            raise ReplayError(f"graphics engine creation ended with {outcome}")
        self.graphics = self.must(self.exports["_ZN2ux6gfxeng14GraphicsEngine15sys_getInstanceEv"])
        self.must(OBJ + WIDGET_SYSTEM_CTOR | 1, self.alloc(WIDGET_SYSTEM_SIZE), 1)
        self.system = self.must(self.exports["_ZN2ux6wgtsys12WidgetSystem15sys_getInstanceEv"])

    def _on_stub(self, uc: Any, address: int, size: int, data: Any) -> None:
        name = self.stubs[address]
        if name == "clock_gettime":  # librt is not loaded; the clock stands still
            uc.mem_write(uc.reg_read(self.a.UC_ARM_REG_R1), struct.pack("<2I", 1000, 0))
            uc.reg_write(self.a.UC_ARM_REG_R0, 0)
        elif name == f"display+0x{DISPLAY_SIZE_SLOT:x}":
            uc.reg_write(self.a.UC_ARM_REG_R0, self.screen)
        else:
            super()._on_stub(uc, address, size, data)

    def call(self, entry: int, *args: int) -> tuple[str, int]:
        self.uc.mem_write(base.STACK_TOP, struct.pack(f"<{len(args[4:])}I", *args[4:]))  # the rest goes on the stack
        return super().call(entry, *args)

    def put(self, address: int, value: int) -> None:
        self.uc.mem_write(address, struct.pack("<I", value & 0xFFFFFFFF))

    def get(self, address: int) -> int:
        return self.words(address, 1)[0]

    def run(self, symbol: str, *args: int) -> int:
        return self.must(self.exports[symbol], *args)

    def widget(self, name: str) -> int:
        widget = self.alloc(WIDGET_BYTES)
        self.run(f"_ZN{len(name)}{name}C1Ev", widget)
        return widget


def bits(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", value))[0]


class Shadow:
    """Memory before the call plus the changes a rule predicts."""

    def __init__(self, machine: UiMachine) -> None:
        self.machine, self.mark, self.heap = machine, machine.heap, machine.heap
        self.changes: dict[int, int] = {}

    def read(self, address: int, size: int) -> bytes:
        old = bytes(size) if address >= self.mark and address < base.STACK else self.machine.uc.mem_read(address, size)
        return bytes(self.changes.get(address + i, byte) for i, byte in enumerate(old))

    def write(self, address: int, data: bytes) -> None:
        self.changes.update((address + i, byte) for i, byte in enumerate(data))

    def u8(self, address: int) -> int:
        return self.read(address, 1)[0]

    def u16(self, address: int) -> int:
        return int.from_bytes(self.read(address, 2), "little")

    def u32(self, address: int) -> int:
        return int.from_bytes(self.read(address, 4), "little")

    def f32(self, address: int) -> float:
        return struct.unpack("<f", self.read(address, 4))[0]

    def put8(self, address: int, value: int) -> None:
        self.write(address, bytes((value & 0xFF,)))

    def put16(self, address: int, value: int) -> None:
        self.write(address, struct.pack("<H", value & 0xFFFF))

    def put32(self, *pairs: tuple[int, int]) -> None:
        for address, value in pairs:
            self.write(address, struct.pack("<I", value & 0xFFFFFFFF))

    def floats(self, address: int, *values: float) -> bool:
        """Store consecutive floats. Return whether any of them changed."""
        values = struct.unpack(f"<{len(values)}f", struct.pack(f"<{len(values)}f", *values))
        changed = any(self.f32(address + 4 * i) != value for i, value in enumerate(values))
        if changed:
            self.write(address, struct.pack(f"<{len(values)}f", *values))
        return changed

    def alloc(self, size: int) -> int:
        address, self.heap = self.heap, self.heap + ((max(size, 16) + 15) & ~7)
        return address


# --- rules -----------------------------------------------------------------------------------
def redraw(m: Shadow, element: int) -> None:
    if m.u32(element + 8) >> 1 & 1:  # visible
        m.put8(m.machine.graphics + REDRAW_DONE, 0)


def rect(m: Shadow, sprite: int, index: int) -> int:
    return m.u32(sprite + 0x88) + RECT * index


def set_pos(m: Shadow, sprite: int, index: int, x: float, y: float) -> None:
    if m.floats(rect(m, sprite, index), x, y):
        redraw(m, sprite)


def set_image_pos(m: Shadow, sprite: int, index: int, u: float, v: float) -> None:
    if m.floats(rect(m, sprite, index) + 0x10, u, v):
        redraw(m, sprite)


def set_size(m: Shadow, sprite: int, index: int, width: float, height: float,
             image: tuple[float, float] | None = None, tile: int = 0) -> None:
    """Set a rectangle's size and its image size, and flag how the image fills it."""
    where, source = rect(m, sprite, index), image or (width, height)
    old = flags = m.u8(where + 0x20)
    differs = source != (width, height)
    if image is not None:
        flags = flags & ~4 | (4 if tile else 0)
        flags = flags & ~2 | (2 if differs and tile else 0)
    flags = flags & ~1 | (1 if differs and not tile else 0)
    changed = m.floats(where + 8, width, height)
    changed = m.floats(where + 0x18, *source) or changed
    m.put8(where + 0x20, flags)
    if changed or (old ^ flags) & 3:
        redraw(m, sprite)


def set_color(m: Shadow, sprite: int, index: int, color: bytes) -> None:
    if m.read(rect(m, sprite, index) + 0x22, 4) != color:
        m.write(rect(m, sprite, index) + 0x22, color)
        redraw(m, sprite)


def widget_size(m: Shadow, widget: int, width: float, height: float) -> None:
    """The second pair keeps its previous distance from the first."""
    extra = [m.f32(widget + 0x108 + i) - m.f32(widget + 0x88 + i) for i in (0, 4)]
    if m.floats(widget + 0x88, width, height):
        redraw(m, widget + 0x30)
    if m.floats(widget + 0x108, width + extra[0], height + extra[1]):
        redraw(m, widget + 0xB0)


def init_sprite(m: Shadow, widget: int, sprite: int, count: int) -> None:
    kept = min(m.u16(sprite + 0x8E), count)
    old = b"".join(m.read(rect(m, sprite, i), RECT) for i in range(kept))
    records = m.alloc(RECT * count)
    m.write(records, old + BLANK_RECT * (count - kept))
    m.put32((sprite + 0x88, records), (sprite + 0x50, 0))
    m.put16(sprite + 0x8C, count)
    m.put16(sprite + 0x8E, count)
    if not m.u32(sprite + 0x10):  # first use: the sprite becomes the widget's only child
        parent, link = widget + 0xB0, sprite + 4
        m.put32((parent + 0x14, link), (parent + 0x18, link | 1), (sprite + 0xC, parent))
    redraw(m, sprite)


def flat_image(m: Shadow, sprite: int, width: float, height: float) -> None:
    set_image_pos(m, sprite, 0, 0.0, 0.0)
    set_pos(m, sprite, 0, 0.0, 0.0)
    set_size(m, sprite, 0, width, height)


def panel_edges(m: Shadow, panel: int, width: float, height: float) -> None:
    sprite, sides = panel + 0x15C, panel + 0x1EC
    m.floats(sides, height, height, width, width)
    full_w, full_h = m.f32(panel + 0x88), m.f32(panel + 0x8C)
    if not full_w or not full_h:
        return
    if not width and not height:
        set_pos(m, sprite, 0, 0.0, 0.0)
        set_size(m, sprite, 0, full_w, full_h)
        return
    top = bottom = min(max(height, 0.0), full_h)
    left = right = min(max(width, 0.0), full_w)
    if top + bottom > full_h:
        bottom = full_h - top
    if left + right > full_w:
        right = full_w - left
    m.floats(sides, top, bottom, left, right)
    inner_h = full_h - (top + bottom)
    for index, side, x, y, w, h in ((1, top, 0.0, 0.0, full_w, top), (2, bottom, 0.0, full_h - bottom, full_w, bottom),
                                    (3, left, 0.0, top, left, inner_h), (4, right, full_w - right, top, right, inner_h)):
        if side:
            set_pos(m, sprite, index, x, y)
            set_size(m, sprite, index, w, h)
    set_pos(m, sprite, 0, left, top)
    set_size(m, sprite, 0, full_w - (left + right), inner_h)


def bar_layout(m: Shadow, bar: int, head: int, tail: int, show_head: int, show_tail: int) -> None:
    """Lay out the two ends and the middle of a bar. It has no image, so image sizes count as 0."""
    sprite, length = bar + 0x1EC, float(m.u16(bar + 0x28A))
    vertical, plain, tile = m.u32(bar + 0x27C), m.u32(bar + 0x298) == 1, m.u8(bar + 0x29E)
    thick = float(m.u16(bar + 0x28C)) if plain else 0.0
    middle = max(length - (head + tail), 0.0)
    image_length = length if plain else 0.0
    parts = ((0.0, float(head), 0.0, float(head)),
             (float(head), middle, float(head), max(image_length - head - tail, 0.0)),
             (head + middle, float(tail), max(image_length - tail, 0.0), float(tail)))
    for index, (start, size, image_start, image_size) in enumerate(parts):
        def along(value: float, across: float = 0.0) -> tuple[float, float]:
            return (across, value) if vertical else (value, across)

        set_pos(m, sprite, index, *along(start))
        if not plain:
            set_image_pos(m, sprite, index, *along(image_start))
        if index == 1 and not plain:
            set_size(m, sprite, index, *along(size, thick), image=along(image_size, thick), tile=tile)
        elif (index == 0 and not show_head) or (index == 2 and not show_tail):
            set_size(m, sprite, index, 0.0, 0.0)
        else:
            set_size(m, sprite, index, *along(size, thick))


def bar_length(m: Shadow, bar: int, length: int, show_head: int, show_tail: int) -> None:
    m.put16(bar + 0x28A, length)
    bar_layout(m, bar, m.u16(bar + 0x284), m.u16(bar + 0x286), show_head, show_tail)


def bar_progress(m: Shadow, bar: int, percent: int) -> None:
    percent = min(percent, 100)
    m.put16(bar + 0x29C, percent)
    rest = m.u16(bar + 0x28A) * (100 - percent) // 100
    vertical = m.u32(bar + 0x27C)
    bar_layout(m, bar, rest if vertical else 0, 0 if vertical else rest, 0, 0)


def scroll_divide(m: Shadow, scroll: int, parts: int) -> None:
    bar, share = scroll + 0x190, 0
    m.put16(scroll + 0x182, parts)
    if parts:
        track = m.u16(bar + 0x28E) - m.u16(scroll + 0xD36) - m.u16(scroll + 0xD38)
        share = int(track / parts) & 0xFFFF
    knob = max(share, m.u16(bar + 0x284) + m.u16(bar + 0x286) + 1)
    m.put16(scroll + 0x184, knob)
    bar_length(m, bar, knob, 1, 1)


def scroll_lines(m: Shadow, scroll: int, lines: int, per_page: int) -> None:
    m.put16(scroll + 0x17C, lines)
    m.put16(scroll + 0x180, per_page)
    scroll_divide(m, scroll, -(-lines // per_page))


def scroll_top(m: Shadow, scroll: int, index: int) -> None:
    bar, parts, knob = scroll + 0x190, m.u16(scroll + 0x182), m.u16(scroll + 0x184)
    track, before, after = m.u16(bar + 0x28E), m.u16(scroll + 0xD36), m.u16(scroll + 0xD38)
    top = 0
    if index < parts:
        room = track - before - after - knob
        if index == parts - 1:
            top = max(track - after - knob, 0)
        elif room >= 0:
            top = int(before + room / (parts - 1) * index)
    m.put16(bar + 0x288, top)
    if m.floats(bar + 0x1EC + (0x20 if m.u32(bar + 0x27C) else 0x1C), float(top)):
        redraw(m, bar + 0x1EC)
    bar_length(m, bar, knob, 1, 1)


def index_layout(m: Shadow, index: int, columns: int, rows: int) -> None:
    m.put32((index + 0x318, columns), (index + 0x31C, rows), (index + 0x510, columns), (index + 0x514, rows))
    line, step = int(m.f32(index + 0x8C)) // rows, int(m.f32(index + 0x88)) // columns
    m.floats(index + 0x324, float(step), float(line))


def eased(m: Shadow, ratio: float) -> float:
    """The original curve of the current easing mode, in single precision."""
    if m.u32(m.machine.system + 0x480) != 1:
        raise ReplayError("the rule covers easing mode 1 only")
    return ratio * struct.unpack("<f", struct.pack("<f", 2.0 - ratio))[0]


def line_scroll(m: Shadow, index: int, direction: int, start: int) -> None:
    """Start a repeated line scroll, or end one. The list is empty, so its only line is 0."""
    animating, wanted = m.u8(index + 0x20) >> 2 & 1, 1
    if start:
        forward = direction in (1, 3)
        if not forward and direction not in (0, 2):
            return
        m.put8(index + 0x1C0, forward)
        m.put8(index + 0x1C1, not forward)
        m.put32((index + 0x19C, 4))
    elif not m.u8(index + 0x338):  # no smooth scrolling: stop at once
        m.put32((index + 0x19C, 0))
        m.write(index + 0x1C0, bytes(2))
        wanted = 0
    elif m.u16(index + 0x1C0):  # scrolling: settle on the target line
        m.put32((index + 0x358, 0), (index + 0x35C, 0), (index + 0x19C, 3))
        m.floats(index + 0x360, eased(m, m.f32(index + 0x364)))
        m.write(index + 0x1C0, bytes(2))
    else:
        return
    if animating != wanted:
        m.put8(index + 0x20, m.u8(index + 0x20) ^ 4)
        count = m.machine.system + 0x510
        m.put32((count, m.u32(count) + (1 if wanted else -1)))


BUTTON_STATES = {0: (0, 0), 1: (1, 0), 5: (0, 1), 6: (1, 1)}


def button_state(m: Shadow, button: int, state: int) -> None:
    """Any other state keeps the two flags."""
    m.write(button + 0x29D, bytes(BUTTON_STATES.get(state, m.read(button + 0x29D, 2))))


def item_count(m: Shadow, grid: int, count: int) -> None:
    step = m.u32(grid + 0x318)
    m.put32((grid + 0x320, count), (grid + 0x38C, m.alloc((count - 1) // step + 1 if step and count else 0)))


def layers(m: Shadow) -> list[int]:
    node, found = m.u32(m.machine.system + 0x490), []
    while node != m.machine.system + 0x494:
        found.append(m.u32(node))
        node = m.u32(node + 0xC)
    return found


def get_layer(m: Shadow, system: int, wanted: int) -> int:
    return next((layer for layer in layers(m) if m.u32(layer + 4) == m.u32(wanted)), 0)


def move_last(m: Shadow, layer: int) -> None:
    node, tail = layer + 8, m.machine.system + 0x494
    before, after = m.u32(node + 8), m.u32(node + 0xC)
    m.put32((before + 0xC, after), (after + 8, before))
    last = m.u32(tail + 8)
    m.put32((last + 0xC, node), (node + 8, last), (node + 0xC, tail), (tail + 8, node))


# --- cases -----------------------------------------------------------------------------------
class Case(NamedTuple):
    prepare: Callable[[UiMachine, dict[str, int]], None]
    args: Callable[[UiMachine, dict[str, int]], tuple[int, ...]]
    rule: Callable[..., int | None]  # (Shadow, widgets) -> return value, or None when undefined


class Export(NamedTuple):
    shard: str
    symbol: str
    va: int
    size: int
    cases: Callable[[], Iterator[Case]]
    not_run: str = ""


SPRITE, SPRITE_GET = "_ZN2ux6gfxeng6Sprite", "_ZNK2ux6gfxeng6Sprite"
SET_SIZE = "_ZN2ux6wgtsys6Widget7setSizeEff"
SIZES = ((0.0, 0.0), (40.0, 30.0), (640.0, 480.0), (12.5, 7.25))
COLORS = (bytes((1, 2, 3, 4)), bytes((255, 128, 0, 255)), bytes(4))


def nothing(_m: UiMachine, _w: dict[str, int]) -> None:
    pass


def stored(machine: UiMachine, data: bytes) -> int:
    address = machine.alloc(len(data))
    machine.uc.mem_write(address, data)
    return address


def panel_sprite(w: dict[str, int]) -> int:
    return w["GEN_Panel"] + 0x15C


def fill_rects(m: UiMachine, w: dict[str, int]) -> None:
    for index in range(5):
        address = m.get(panel_sprite(w) + 0x88) + RECT * index
        m.uc.mem_write(address, struct.pack("<8f", *(index * 16.0 + i for i in range(8))))
        m.uc.mem_write(address + 0x22, bytes((index, 9, 8, 7)))
        m.put(address + 0x28, 0x100 + index)


def sprite_reads(rule: Callable[[Shadow, int], int]) -> Callable[[], Iterator[Case]]:
    def cases() -> Iterator[Case]:
        for index in range(5):
            yield Case(fill_rects, lambda m, w, i=index: (panel_sprite(w), i),
                       lambda s, w, i=index: rule(s, rect(s, panel_sprite(w), i)))
    return cases


def sprite_counts() -> Iterator[Case]:
    for count in range(6):
        yield Case(nothing, lambda m, w, n=count: (panel_sprite(w), n),
                   lambda s, w, n=count: count_rule(s, panel_sprite(w), n))


def count_rule(m: Shadow, sprite: int, count: int) -> None:
    if m.u16(sprite + 0x8C) != count:
        m.put16(sprite + 0x8C, count)
        redraw(m, sprite)


def sprite_positions() -> Iterator[Case]:
    for prepare in (nothing, fill_rects):
        for index in range(5):
            for x, y in ((0.0, 0.0), (10.0, -20.5), (index * 16.0, index * 16.0 + 1)):
                yield Case(prepare, lambda m, w, i=index, p=(x, y): (panel_sprite(w), i, stored(m, struct.pack("<2f", *p))),
                           lambda s, w, i=index, p=(x, y): set_pos(s, panel_sprite(w), i, *p))


def sprite_colors() -> Iterator[Case]:
    for prepare in (nothing, fill_rects):
        for index in range(5):
            for color in (*COLORS, bytes((index, 9, 8, 7))):
                yield Case(prepare, lambda m, w, i=index, c=color: (panel_sprite(w), i, stored(m, c)),
                           lambda s, w, i=index, c=color: set_color(s, panel_sprite(w), i, c))


def flagged_rects(m: UiMachine, w: dict[str, int]) -> None:
    for index in range(5):
        m.uc.mem_write(m.get(panel_sprite(w) + 0x88) + RECT * index + 0x20, b"\x07")


def sprite_sizes() -> Iterator[Case]:
    for prepare in (nothing, fill_rects, flagged_rects):
        for index in range(5):
            for size in (*SIZES, (index * 16.0 + 2, index * 16.0 + 3)):
                yield Case(prepare, lambda m, w, i=index, z=size: (panel_sprite(w), i, bits(z[0]), bits(z[1])),
                           lambda s, w, i=index, z=size: set_size(s, panel_sprite(w), i, *z))


def panel_colors(indexes: range) -> Callable[[], Iterator[Case]]:
    def rule(m: Shadow, w: dict[str, int], color: bytes) -> None:
        for index in indexes:
            set_color(m, panel_sprite(w), index, color)

    def cases() -> Iterator[Case]:
        for prepare in (nothing, fill_rects):
            for color in COLORS:
                yield Case(prepare, lambda m, w, c=color: (w["GEN_Panel"], stored(m, c)),
                           lambda s, w, c=color: rule(s, w, c))
    return cases


def sized(name: str, size: tuple[float, float]) -> Callable[[UiMachine, dict[str, int]], None]:
    return lambda m, w: void(m.run(SET_SIZE, w[name], bits(size[0]), bits(size[1])))


def void(_value: Any) -> None:
    pass


def panel_sizes() -> Iterator[Case]:
    for size in (*SIZES, (40.0, 0.0), (0.0, 30.0)):
        for edge in ((0.0, 0.0), (2.0, 3.0), (0.0, 3.0), (2.0, 0.0), (25.0, 20.0), (900.0, 900.0), (-1.0, -2.0), (-1.0, 5.0)):
            yield Case(sized("GEN_Panel", size), lambda m, w, e=edge: (w["GEN_Panel"], bits(e[0]), bits(e[1])),
                       lambda s, w, e=edge: panel_edges(s, w["GEN_Panel"], *e))


def sprite_setup(name: str, sprite: int, field: int = 0, width: int = 0) -> Callable[[], Iterator[Case]]:
    """Cases for exports that give a widget's sprite its rectangles, first and repeated use."""
    helper = "_ZN2ux6wgtsys6Widget10initSpriteERNS_6gfxeng6SpriteEt"

    def rule(m: Shadow, w: dict[str, int], count: int) -> None:
        if width:
            m.write(w[name] + field, count.to_bytes(width, "little"))
        init_sprite(m, w[name], w[name] + sprite, count)

    def cases() -> Iterator[Case]:
        for before in (0, 2, 5):
            for count in (1, 2, 4, 100):
                def prepare(m: UiMachine, w: dict[str, int], n: int = before) -> None:
                    if n:
                        m.run(helper, w[name], w[name] + sprite, n)
                        m.uc.mem_write(m.get(w[name] + sprite + 0x88), bytes(range(1, 0x21)))

                yield Case(prepare, lambda m, w, n=count: (w[name], n) if width else (w[name], w[name] + sprite, n),
                           lambda s, w, n=count: rule(s, w, n))
    return cases


def image_sizes(name: str, rule: Callable[[Shadow, int, float, float], None]) -> Callable[[], Iterator[Case]]:
    def cases() -> Iterator[Case]:
        for before in (None, (100.0, 50.0)):
            for size in (*SIZES, (-1.0, 5.0), (5.0, -1.0)):
                yield Case(sized(name, before) if before else nothing,
                           lambda m, w, z=size: (w[name], bits(z[0]), bits(z[1])),
                           lambda s, w, z=size: rule(s, w[name], *z))
    return cases


def cached_image_size(m: Shadow, widget: int, width: float, height: float) -> None:
    if width >= 0 and height >= 0:
        widget_size(m, widget, width, height)
        flat_image(m, widget + 0x164, width, height)


def code_size(m: Shadow, widget: int, width: float, height: float) -> None:
    widget_size(m, widget, width, height)
    m.floats(widget + 0x1EC, width)
    m.floats(widget + 0x1F4, height)
    if width >= 0 and height >= 0:
        flat_image(m, widget + 0x15C, width, height)


def index_layouts(name: str) -> Callable[[], Iterator[Case]]:
    def cases() -> Iterator[Case]:
        for size in SIZES:
            for grid in ((1, 1), (3, 2), (5, 7), (700, 3)):
                yield Case(sized(name, size), lambda m, w, g=grid: (w[name], *g),
                           lambda s, w, g=grid: index_layout(s, w[name], *g))
    return cases


LINE_SCROLL = "_ZN11GEN_IndexTp17reqContLineScrollE17WGT_MoveDirectionb"


def line_scrolls() -> Iterator[Case]:
    for smooth, before in ((1, None), (1, 1), (1, 0), (0, None), (0, 1)):
        def prepare(m: UiMachine, w: dict[str, int], on: int = smooth, running: int | None = before) -> None:
            m.uc.mem_write(w["GEN_IndexTp"] + 0x338, bytes((on,)))
            if running is not None:
                m.run(LINE_SCROLL, w["GEN_IndexTp"], running, 1)

        for start in (0, 1):
            for direction in range(6):
                yield Case(prepare, lambda m, w, a=(direction, start): (w["GEN_IndexTp"], *a),
                           lambda s, w, a=(direction, start): line_scroll(s, w["GEN_IndexTp"], *a))


BUTTON = "_ZN10GEN_Button15initButtonStateE15WGT_ButtonState"


def button_cases() -> Iterator[Case]:
    for before in (0, 1, 5, 6):
        for state in range(9):
            yield Case(lambda m, w, b=before: void(m.run(BUTTON, w["GEN_Button"], b)),
                       lambda m, w, n=state: (w["GEN_Button"], n), lambda s, w, n=state: button_state(s, w["GEN_Button"], n))


ITEM_COUNT = "_ZN12GEN_GridList14setListItemNumEj"


def item_counts() -> Iterator[Case]:
    for before in (None, 5):
        for step in (0, 1, 3):
            def prepare(m: UiMachine, w: dict[str, int], n: int = step, old: int | None = before) -> None:
                m.put(w["GEN_GridList"] + 0x318, n)
                if old is not None:
                    m.run(ITEM_COUNT, w["GEN_GridList"], old)

            for count in (0, 1, 3, 4, 1000):
                yield Case(prepare, lambda m, w, n=count: (w["GEN_GridList"], n),
                           lambda s, w, n=count: item_count(s, w["GEN_GridList"], n))


class Bar(NamedTuple):
    vertical: int
    plain: int
    tile: int
    length: int
    ends: tuple[int, int]


BARS = tuple(Bar(v, p, t, n, e) for v in (0, 1) for p, t in ((0, 0), (0, 1), (1, 0))
             for n, e in ((200, (0, 0)), (200, (6, 4)), (8, (6, 4))))


def set_bar(m: UiMachine, bar: int, shape: Bar) -> None:
    m.put(bar + 0x27C, shape.vertical)
    m.put(bar + 0x298, shape.plain)
    m.uc.mem_write(bar + 0x284, struct.pack("<2H", *shape.ends))
    m.uc.mem_write(bar + 0x28A, struct.pack("<3H", shape.length, 12, shape.length))
    m.uc.mem_write(bar + 0x29E, bytes((shape.tile,)))
    m.put(m.get(bar + 0x1EC + 0x88) + 0x28, 7)  # a plain bar needs a color id


def bar_cases(name: str, inner: int, prepare_more: Callable[[UiMachine, int, Bar], None],
              calls: tuple[tuple[int, ...], ...], rule: Callable[..., None]) -> Callable[[], Iterator[Case]]:
    def cases() -> Iterator[Case]:
        for shape in BARS:
            def prepare(m: UiMachine, w: dict[str, int], b: Bar = shape) -> None:
                set_bar(m, w[name] + inner, b)
                prepare_more(m, w[name], b)

            for call in calls:
                yield Case(prepare, lambda m, w, c=call: (w[name], *c), lambda s, w, c=call: rule(s, w[name], *c))
    return cases


def margins(m: UiMachine, scroll: int, shape: Bar) -> None:
    m.uc.mem_write(scroll + 0xD36, struct.pack("<2H", 2 * (shape.length // 100), shape.length // 100))


def divided(m: UiMachine, scroll: int, shape: Bar) -> None:
    margins(m, scroll, shape)
    m.run("_ZN13GEN_BarScroll12setDivideNumEt", scroll, 4 if shape.ends[0] else 1)


def add_layers(m: UiMachine, _w: dict[str, int]) -> None:
    for number in (0x1111, 0x2222):
        m.run("_ZN2ux6wgtsys12WidgetSystem11createLayerERKNS_4core2IDE", m.system, stored(m, struct.pack("<I", number)))


def layer_cases(lookup: bool) -> Callable[[], Iterator[Case]]:
    def cases() -> Iterator[Case]:
        for prepare, count in ((nothing, 2), (add_layers, 4)):
            for index in range(count):
                if lookup:
                    yield Case(prepare, lambda m, w, i=index: (m.system, layers(Shadow(m))[i] + 4),
                               lambda s, w, i=index: get_layer(s, s.machine.system, layers(s)[i] + 4))
                else:
                    yield Case(prepare, lambda m, w, i=index: (layers(Shadow(m))[i],),
                               lambda s, w, i=index: move_last(s, layers(s)[i]))
            if lookup:
                yield Case(prepare, lambda m, w: (m.system, stored(m, b"\x33\x33\0\0")), lambda s, w: 0)
    return cases


BAD_INDEX = "the error path for an index past the last rectangle"
SPRITE_EXPORTS: tuple[Export, ...] = (
    Export("O1B", SPRITE + "13setCurRectNumEt", 0x605ED4, 68, sprite_counts, BAD_INDEX),
    Export("O1B", SPRITE + "10setRectPosEtRKNS_4core7Vector2E", 0x605F18, 76, sprite_positions, BAD_INDEX),
    Export("O1B", SPRITE + "12setRectColorEtRKN6stella6CColorE", 0x606054, 80, sprite_colors, BAD_INDEX),
    Export("O1B", SPRITE + "11setRectSizeEtff", 0x60652C, 180, sprite_sizes, BAD_INDEX),
    Export("O1B", "_ZN2ux6wgtsys9LayerBase8moveLastEv", 0x6013A8, 24, layer_cases(False)),
    Export("O1B", "_ZN2ux6wgtsys6Widget10initSpriteERNS_6gfxeng6SpriteEt", 0x5EDBFC, 22,
           sprite_setup("GEN_Histogram", 0x160)),
)
LOOKUP_EXPORTS: tuple[Export, ...] = (
    Export("O9R", SPRITE_GET + "12getRectWidthEt", 0x6051C8, 52, sprite_reads(lambda m, r: m.u32(r + 8)), BAD_INDEX),
    Export("O9R", SPRITE_GET + "13getRectHeightEt", 0x6051FC, 52, sprite_reads(lambda m, r: m.u32(r + 0xC)), BAD_INDEX),
    Export("O9R", SPRITE_GET + "12getRectColorEt", 0x605298, 52, sprite_reads(lambda m, r: r + 0x22), BAD_INDEX),
    Export("O9R", SPRITE_GET + "17getRectColorResIDEt", 0x6052CC, 80, sprite_reads(lambda m, r: m.u32(r + 0x28)),
           BAD_INDEX + " and the warning for an unset id"),
    Export("O9R", "_ZNK2ux6wgtsys12WidgetSystem8getLayerERKNS_4core2IDE", 0x5F2AC8, 30, layer_cases(True),
           "a layer that reports itself deleted"),
)
SIZE_EXPORTS: tuple[Export, ...] = (
    Export("O1C", "_ZN9GEN_Panel14setColorDirectERKN6stella6CColorE", 0x41495C, 20, panel_colors(range(1))),
    Export("O1C", "_ZN9GEN_Panel18setEdgeColorDirectERKN6stella6CColorE", 0x414926, 54, panel_colors(range(1, 5))),
    Export("O1C", "_ZN9GEN_Panel11setEdgeSizeEff", 0x414E4A, 28, panel_sizes),
    Export("O1C", "_ZN13GEN_Histogram12setHistoSizeEt", 0x3DABB8, 24, sprite_setup("GEN_Histogram", 0x160, 0x15C, 2)),
    Export("O1C", "_ZN9GEN_Lines10setLineNumEh", 0x41B36C, 24, sprite_setup("GEN_Lines", 0x15C, 0x1EC, 1)),
    Export("O1C", "_ZN15GEN_CacheInsImg7setSizeEff", 0x403704, 108, image_sizes("GEN_CacheInsImg", cached_image_size)),
    Export("O1C", "_ZN10GEN_QRCode7setSizeEff", 0x3DF3E0, 130, image_sizes("GEN_QRCode", code_size)),
    Export("O1C", "_ZN9GEN_Index14setIndexLayoutEii", 0x3FB0B0, 162, index_layouts("GEN_Index")),
    Export("O1C", "_ZN11GEN_IndexTp14setIndexLayoutEii", 0x401D86, 162, index_layouts("GEN_IndexTp")),
)
BAR_EXPORTS: tuple[Export, ...] = (
    Export("O1C", LINE_SCROLL, 0x40153C, 24, line_scrolls, "a list with content"),
    Export("O1C", BUTTON, 0x3F8BB2, 30, button_cases),
    Export("O1C", ITEM_COUNT, 0x3E8A30, 126, item_counts,
           "the scroll back when the first line is past the new end"),
    Export("O1C", "_ZN12GEN_BarImage12setLengthTopEtbb", 0x3FBEA4, 98,
           bar_cases("GEN_BarImage", 0, lambda *_: None, ((50, 1, 1), (50, 0, 1), (120, 1, 0), (0, 0, 0)), bar_length)),
    Export("O1C", "_ZN12GEN_BarImage20setProgressIndicatorEt", 0x3FC08E, 76,
           bar_cases("GEN_BarImage", 0, lambda *_: None, ((0,), (33,), (100,), (250,)), bar_progress),
           "a direction other than 0 and 1"),
    Export("O1C", "_ZN13GEN_BarScroll12setDivideNumEt", 0x3CC58C, 102,
           bar_cases("GEN_BarScroll", 0x190, margins, ((0,), (1,), (3,), (500,)), scroll_divide)),
    Export("O1C", "_ZN13GEN_BarScroll14setLineNumInfoEtt", 0x3CC500, 74,
           bar_cases("GEN_BarScroll", 0x190, margins, ((0, 4), (11, 4), (12, 4)), scroll_lines),
           "0 lines per page, which divides by zero"),
    Export("O1C", "_ZN13GEN_BarScroll12setBarTopPosEt", 0x3CD488, 44,
           bar_cases("GEN_BarScroll", 0x190, divided, ((0,), (1,), (2,), (3,), (4,)), scroll_top)),
)
WIDGETS = ("GEN_Panel", "GEN_Histogram", "GEN_Lines", "GEN_CacheInsImg", "GEN_QRCode", "GEN_Index", "GEN_IndexTp",
           "GEN_Button", "GEN_GridList", "GEN_BarImage", "GEN_BarScroll")


# --- replay ----------------------------------------------------------------------------------
class Batch(NamedTuple):
    """One evidence record: its exports, their ledger and the process they run in."""

    evidence: str
    ledger: str
    exports: tuple[Export, ...]
    widgets: tuple[str, ...]
    start: Callable[[Path], tuple[UiMachine, dict[str, int], Any]]
    map_dir: Path = MAP_DIR
    shards: dict[str, str] = SHARDS
    schema: str = "libobj-widget-replay-v1"
    stand_ins: tuple[str, ...] = ("display driver size 640x480", "clock_gettime")


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, dict[str, int], Any]:
    machine = UiMachine(fw_dev_dir)
    machine.bring_up_ui()
    # The first event of each kind computes its id once. Spare widgets take that step.
    spare = machine.widget("GEN_IndexTp")
    machine.run(LINE_SCROLL, spare, 1, 1)
    machine.run(LINE_SCROLL, spare, 1, 0)
    machine.run(BUTTON, machine.widget("GEN_Button"), 0)
    widgets = {name: machine.widget(name) for name in WIDGETS}
    return machine, widgets, machine.snapshot()


BATCHES = (
    Batch("E2400005", "sprite-replay.json", SPRITE_EXPORTS, WIDGETS, start_machine),
    Batch("E2400006", "sprite-lookup-replay.json", LOOKUP_EXPORTS, WIDGETS, start_machine),
    Batch("E2400007", "widget-size-replay.json", SIZE_EXPORTS, WIDGETS, start_machine),
    Batch("E2400008", "bar-list-replay.json", BAR_EXPORTS, WIDGETS, start_machine),
)


def run_case(machine: UiMachine, widgets: dict[str, int], state: Any, export: Export, case: Case) -> set[int]:
    """Run one case. Raise unless the return value and every changed byte are as predicted."""
    machine.restore(state)
    case.prepare(machine, widgets)
    args = case.args(machine, widgets)
    machine.uc.mem_write(machine.graphics + REDRAW_DONE, b"\x01")
    before = base.UpdaterMachine.snapshot(machine)
    shadow = Shadow(machine)
    wanted = case.rule(shadow, widgets)
    executed: set[int] = set()
    entry = machine.exports[export.symbol] & ~1
    if entry & 0xFFFFFFF != export.va:
        raise ReplayError(f"{export.symbol} is at {machine.where(entry)}")
    hook = machine.uc.hook_add(machine.u.UC_HOOK_CODE, lambda _u, address, size, _d: executed.update(
        range(address - entry, address - entry + size)), begin=entry, end=entry + export.size - 1)
    outcome, result = machine.call(machine.exports[export.symbol], *args)
    machine.uc.hook_del(hook)
    if outcome != "R" or (wanted is not None and result != wanted):
        raise ReplayError(f"{export.symbol} {args}: {outcome}, returned 0x{result:x}, expected {wanted}")
    mark, spans = before
    changed: dict[int, tuple[int, int]] = {}
    for start, old in (*spans, (mark, bytes(machine.heap - mark))):
        new = b"" if start == base.STACK else bytes(machine.uc.mem_read(start, len(old))) if old else b""
        for page in range(0, len(new), 4096):
            if new[page:page + 4096] != old[page:page + 4096]:
                changed.update((start + i, (old[i], new[i])) for i in range(page, min(page + 4096, len(new)))
                               if old[i] != new[i])
    expected = {address: byte for address, byte in shadow.changes.items()
                if byte != (0 if mark <= address < base.STACK else original(before, address))}
    got = {address: new for address, (_old, new) in changed.items()}
    if got != expected or machine.heap != shadow.heap:
        differing = sorted(a for a in got.keys() | expected.keys() if got.get(a) != expected.get(a))
        named = [(next((f"{n}+0x{a - w:x}" for n, w in widgets.items() if w <= a < w + WIDGET_BYTES), machine.where(a)),
                  expected.get(a), got.get(a)) for a in differing[:12]]
        raise ReplayError(f"{export.symbol} {tuple(hex(a) for a in args)}: (address, expected, got) {named}")
    return executed


def original(state: tuple[int, list[tuple[int, bytes]]], address: int) -> int:
    return next(data[address - start] for start, data in state[1] if start <= address < start + len(data))


def spans_of(offsets: set[int]) -> list[list[int]]:
    found: list[list[int]] = []
    for offset in sorted(offsets):
        if found and found[-1][1] == offset:
            found[-1][1] += 1
        else:
            found.append([offset, offset + 1])
    return found


def replay(batch: Batch, fw_dev_dir: Path) -> dict[str, Any]:
    machine, widgets, state = batch.start(fw_dev_dir)
    unexecuted = {}
    for export in batch.exports:
        covered: set[int] = set()
        for case in export.cases():
            covered |= run_case(machine, widgets, state, export, case)
        unexecuted[export.symbol] = spans_of(set(range(export.size)) - covered)
    return document(batch, unexecuted)


def document(batch: Batch, unexecuted: dict[str, list[list[int]]]) -> dict[str, Any]:
    rows = [{"symbol": e.symbol, "shard": e.shard, "vaddr": f"0x{e.va:08x}", "size": e.size,
             "cases": sum(1 for _ in e.cases()), "not_run": e.not_run,
             "bytes_not_executed": unexecuted[e.symbol]} for e in batch.exports]
    return {
        "schema": batch.schema,
        "evidence": batch.evidence,
        "inputs": {name: digest for name, _part, _base, digest in base.LIBS},
        "sony_functions_replaced": 0,
        "stand_ins": list(batch.stand_ins),
        "widgets_built_by_original_constructors": list(batch.widgets),
        "cases_passed": sum(row["cases"] for row in rows),
        "exports": rows,
    }


def check(batch: Batch, map_dir: Path | None = None) -> int:
    """Verify, without firmware, that ledger, rules and shards agree. Return the export count."""
    map_dir = map_dir or batch.map_dir
    raw = (map_dir / batch.ledger).read_bytes()
    ledger = json.loads(raw)
    if raw != base.render(ledger):
        raise ReplayError("ledger is not in canonical form")
    if raw != base.render(document(batch, {row["symbol"]: row["bytes_not_executed"] for row in ledger["exports"]})):
        raise ReplayError("ledger differs from the pinned exports")
    credited = base.credits(map_dir, batch.evidence, batch.shards.values())
    if credited != {row["symbol"]: (row["vaddr"], row["size"], "SPEC_READY") for row in ledger["exports"]}:
        raise ReplayError("shard credits differ from the ledger")
    return len(credited)


def apply(batch: Batch, map_dir: Path | None = None) -> None:
    """Credit the exports and move their function counts from the old state."""
    map_dir = map_dir or batch.map_dir
    for shard_id, name in batch.shards.items():
        path, names = map_dir / "shards" / name, {e.symbol for e in batch.exports if e.shard == shard_id}
        shard = json.loads(path.read_text(encoding="utf-8"))
        for export in shard["exports"]:
            if export["symbol"] in names and batch.evidence not in export["evidence"]:
                if export["state"] != "SPEC_READY":
                    shard["functions"][export["state"].lower()] -= 1
                    shard["functions"]["spec_ready"] += 1
                export["state"] = "SPEC_READY"
                export["evidence"].append(batch.evidence)
        path.write_bytes((json.dumps(shard, indent=2) + "\n").encode("utf-8"))


def main(argv: list[str] | None = None, batches: tuple[Batch, ...] = BATCHES,
         summary: str = __doc__.splitlines()[0]) -> int:
    parser = argparse.ArgumentParser(description=summary)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="replay, then write the ledger and shards")
    mode.add_argument("--replay", action="store_true", help="replay and compare with the ledger")
    mode.add_argument("--check", action="store_true", help="offline ledger and shard check")
    parser.add_argument("--fw-dev", type=Path, help="0700_part_image/dev of the unpacked updater")
    parser.add_argument("--evidence", choices=[batch.evidence for batch in batches], help="only this record")
    args = parser.parse_args(argv)
    for batch in batches:
        if args.evidence not in (None, batch.evidence):
            continue
        if not args.check:
            from tools.research.viewunified2_e9902_promote import resolve_fw_dev_dir

            rendered = base.render(replay(batch, resolve_fw_dev_dir(args.fw_dev)))
            if args.write:
                (batch.map_dir / batch.ledger).write_bytes(rendered)
                apply(batch)
            elif rendered != (batch.map_dir / batch.ledger).read_bytes():
                raise ReplayError(f"replay differs from the committed ledger of {batch.evidence}")
        print(f"OK: {check(batch)} exports, evidence {batch.evidence}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
