"""Replay ViewBaseProduct and widget exports of the ILCE-6400 2.00 viewUnified2.so.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``. The objects come from the
original constructors. Those that are not exported are named by their address. An export that hands its
request on is also checked for the function it calls and the arguments it passes.
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research import libobj_widget_state_replay as state
from tools.research.libobj_widget_replay import Case, Export, ReplayError, Shadow, UiMachine, base, nothing, stored

MAP_DIR = first.MAP_DIR.parent / "viewunified2-map"
SHARDS = {"V1A": "V1A_elf_abi_viewbase.json", "V1B": "V1B_ux_widgets_pas.json"}
OBJ, VU = base.OBJ_BASE, base.VU_BASE
Widgets = dict[str, int]

# Constructors without an exported name, found through the method table that they store.
CONSTRUCTORS = {"PAS_IconFlex": 0x5BA454, "PAS_BarCtrlDial": 0x5B94FC, "LayoutableWidgetBaseCustom": 0x401268,
                "HighlightManagerCustom": 0x3F5368}
OBJECT_BYTES = 0x6000  # more than any of these objects uses
CLEAR_SLOT = 0x409794  # HighlightManager: mark one slot as unused

VIEW = "_ZN15ViewBaseProduct"
SLOTS, SLOT, TABLE, ENTRY = 4, 0x20, 150, 0x2C
NO_ITEM = (0x02E78155, 0xFFFFFFFF)


class ViewMachine(UiMachine):
    """Adds a check of one forwarded call: which function an export reaches and with which arguments."""

    forward: tuple[int, tuple[int, ...]] | None = None

    def call(self, entry: int, *args: int) -> tuple[str, int]:
        if self.forward is None:
            return super().call(entry, *args)
        (target, wanted), self.forward = self.forward, None
        seen: list[tuple[int, ...]] = []

        def arrived(uc: Any, _address: int, _size: int, _data: Any) -> None:
            registers = [uc.reg_read(self.a.UC_ARM_REG_R0 + i) for i in range(min(4, len(wanted)))]
            seen.append((*registers, *self.words(uc.reg_read(self.a.UC_ARM_REG_SP), max(0, len(wanted) - 4))))

        hook = self.uc.hook_add(self.u.UC_HOOK_CODE, arrived, begin=target & ~1, end=target & ~1)
        outcome, result = super().call(entry, *args)
        self.uc.hook_del(hook)
        if seen != [tuple(value & 0xFFFFFFFF for value in wanted)]:
            raise ReplayError(f"{self.where(entry)} forwarded {seen}, expected {wanted}")
        return outcome, result


# --- rules -----------------------------------------------------------------------------------
def slot_of(m: Shadow, manager: int, index: int) -> int:
    return m.u32(manager + 0x18) + SLOT * index


def reset_table(m: Shadow, manager: int) -> None:
    """Without an open layout the item table is only emptied. The item count stays."""
    for i in range(TABLE):
        m.put32((m.u32(manager + 8) + ENTRY * i, NO_ITEM[0]), (m.u32(manager + 8) + ENTRY * i + 4, NO_ITEM[1]))


def find_item(m: Shadow, manager: int, item: tuple[int, int]) -> int:
    entries = m.u32(manager + 8)
    return next((i for i in range(m.u32(manager + 0xC))
                 if (m.u32(entries + ENTRY * i), m.u32(entries + ENTRY * i + 4)) == item), -1)


def clear_drawn(m: Shadow, slot: int) -> None:
    m.put32((slot + 0x18, 0))
    m.put8(slot + 0x14, 0)


def highlight_set(m: Shadow, w: Widgets, item: tuple[int, int]) -> None:
    manager = w["HighlightManagerCustom"]
    slot = slot_of(m, manager, m.u32(w["ViewBaseProduct"] + 0x120))
    reset_table(m, manager)
    found = find_item(m, manager, item)
    if found >= 0:
        clear_drawn(m, slot)
        m.put32((manager + 0x10, found), (slot + 8, item[0]), (slot + 0xC, item[1]))


def highlight_get(m: Shadow, w: Widgets, targets: tuple[int, int]) -> None:
    slot = slot_of(m, w["HighlightManagerCustom"], m.u32(w["ViewBaseProduct"] + 0x120))
    m.put32((targets[0], m.u32(slot + 8)), (targets[1], m.u32(slot + 0xC)))


def highlight_update(m: Shadow, w: Widgets) -> None:
    """Keep the item if it is still listed. Otherwise take the one whose centre is nearest to (0, 0)."""
    manager = w["HighlightManagerCustom"]
    slot = slot_of(m, manager, m.u32(w["ViewBaseProduct"] + 0x120))
    wanted = m.u32(slot + 8), m.u32(slot + 0xC)
    clear_drawn(m, slot)
    reset_table(m, manager)
    found = find_item(m, manager, wanted)
    if found < 0:
        distances = []
        for i in range(m.u32(manager + 0xC)):
            x, y, width, height = struct.unpack("<4f", m.read(m.u32(manager + 8) + ENTRY * i + 8, 16))
            distances.append(int(x + width / 2) ** 2 + int(y + height / 2) ** 2)
        found = distances.index(min(distances)) if distances else -1
        m.put32((slot + 8, NO_ITEM[0]), (slot + 0xC, NO_ITEM[1]))
    m.put32((manager + 0x10, found))


def wait_for(m: Shadow, view: int, record: tuple[int, ...]) -> None:
    """Append a record to the view's list unless the same one is there. A full list doubles."""
    vector = m.u32(view + 0x138)
    begin, end, limit = (m.u32(vector + 4 * i) for i in range(3))
    if any(m.read(m.u32(p), 16) == struct.pack("<4I", *record) for p in range(begin, end, 4)):
        return
    entry = m.alloc(16)
    m.write(entry, struct.pack("<4I", *record))
    if end == limit:
        count = (end - begin) // 4
        room = max(1, 2 * count)
        moved = m.alloc(4 * room)
        m.write(moved, m.read(begin, 4 * count))
        begin, end, limit = moved, moved + 4 * count, moved + 4 * room
    m.put32((end, entry), (vector, begin), (vector + 4, end + 4), (vector + 8, limit))


def icon_pos(m: Shadow, flex: int, x: int, y: int, centre: int, limit: int) -> None:
    mover = flex + 0x1D8
    item = m.u32(mover + 0x168)
    size = [m.f32(item + 0x88 + i) if item else 0.0 for i in (0, 4)]
    if item:
        first.widget_size(m, mover, *size)
    state.set_local_pos(m, mover, *(value - half / 2 * centre for value, half in zip((x, y), size)))
    if not item:
        return
    element = mover + state.ELEMENT
    state.update_world(m, element)
    place = []
    for i, value in enumerate((x, y)):
        scale = m.f32(element + 0x34 + 4 * i)
        local = (value - m.f32(element + 0x2C + 4 * i)) / scale if scale else 0.0
        local -= size[i] / 2 * centre
        if limit:  # keep the item inside the mover, which has the item's own size
            local = min(max(local, 0.0), m.f32(mover + 0x88 + 4 * i) - size[i])
        place.append(local)
    state.set_local_pos(m, item, *place)


def display_level(m: Shadow, widget: int, level: int) -> None:
    """Level 2 hides the widget, as does any of its three display switches."""
    m.put32((widget + 0x1CC, level))
    shown = level != 2 and all(m.u8(widget + switch) for switch in (0x15C, 0x15D, 0x1D0))
    state.set_mode(m, widget, m.u32(widget + 0x180) if shown else 3)


# --- cases -----------------------------------------------------------------------------------
def highlighted(m: UiMachine, w: Widgets, surface: int, item: tuple[int, int], count: int) -> None:
    """Item tables as the camera's set-up step makes them. No layout is open in any slot."""
    manager, slots, table = w["HighlightManagerCustom"], m.alloc(SLOT * SLOTS), m.alloc(ENTRY * TABLE)
    for index in range(SLOTS):
        m.must(OBJ + CLEAR_SLOT | 1, slots + SLOT * index)
        m.uc.mem_write(slots + SLOT * index + 8, struct.pack("<2I", 100 + index, 7))
        m.uc.mem_write(slots + SLOT * index + 0x14, struct.pack("<2I", 1, 2))
    m.uc.mem_write(slots + SLOT * surface + 8, struct.pack("<2I", *item))
    for index, area in enumerate(((300.0, 200.0, 40.0, 20.0), (20.0, 90.0, 10.0, 11.0), (80.5, 30.25, 9.0, 8.0))):
        m.uc.mem_write(table + ENTRY * index, struct.pack("<2I4f", 40 + index, index, *area))
    for offset, value in ((8, table), (0xC, count), (0x10, 5), (0x18, slots), (0x1C, (surface + 1) % SLOTS),
                          (0x20, SLOTS)):
        m.put(manager + offset, value)
    m.put(w["ViewBaseProduct"] + 0x120, surface)


ITEMS = ((9, 1), (41, 1), NO_ITEM)


def highlight_cases(kind: str) -> Callable[[], Iterator[Case]]:
    name = {"set": "15setHighlightPosEijj", "get": "15getHighlightPosEiPjS0_", "update": "19updateHighlightInfoEi"}[kind]

    def case(surface: int, count: int, item: tuple[int, int]) -> Case:
        def rest(mark: int) -> tuple[int, ...]:
            return {"set": item, "get": (mark, mark + 8), "update": ()}[kind]

        def prepare(m: UiMachine, w: Widgets) -> None:
            highlighted(m, w, surface, (500, 3) if kind == "set" else item, count)

        def args(m: UiMachine, w: Widgets) -> tuple[int, ...]:
            return w["ViewBaseProduct"], *rest(stored(m, b"\x55" * 16) if kind == "get" else 0)

        def rule(m: Shadow, w: Widgets) -> None:
            extra = rest(m.mark - 0x18)
            m.machine.forward = m.machine.exports[f"_ZN16HighlightManager{name}"], (w["HighlightManagerCustom"], surface, *extra)
            if kind == "update":
                highlight_update(m, w)
            else:
                (highlight_set if kind == "set" else highlight_get)(m, w, extra)

        return Case(prepare, args, rule)

    return lambda: (case(s, n, item) for s in range(SLOTS) for n in range(4) for item in ITEMS)


def trigger_cases(kind: str) -> Callable[[], Iterator[Case]]:
    """The base class hook does nothing, so the proof is that all five arguments reach it."""
    hook = {"Open": "32UserGetOpenAnimationTriggerParamEiiPjP15ContainerHelper",
            "Close": "33UserGetCloseAnimationTriggerParamEiiPjP15ContainerHelper"}[kind]

    def cases() -> Iterator[Case]:
        for values in ((0, 0, 0, 0), (1, 2, 0x51000010, 0x51000020), (-1, 0x7FFFFFFF, 5, 6)):
            def rule(m: Shadow, w: Widgets, v: tuple[int, ...] = values) -> None:
                m.machine.forward = m.machine.exports[VIEW + hook], (w["ViewBaseProduct"], *v)

            yield Case(nothing, lambda m, w, v=values: (w["ViewBaseProduct"], *v), rule)

    return cases


def wait_cases() -> Iterator[Case]:
    for held in range(6):
        records = [(i, 10 + i, 0x51000001, i * 4) for i in range(held)]

        def prepare(m: UiMachine, w: Widgets, old: list[tuple[int, ...]] = records) -> None:
            for record in old:
                m.run(WAIT, w["ViewBaseProduct"], *record)

        last = records[-1] if records else (0, 10, 0x51000001, 0)
        near = [tuple(value + (i == j) for j, value in enumerate(last)) for i in range(4)]
        for record in (*dict.fromkeys((*records, last, *near)),):
            yield Case(prepare, lambda m, w, r=record: (w["ViewBaseProduct"], *r),
                       lambda m, w, r=record: wait_for(m, w["ViewBaseProduct"], r))


def icon_cases() -> Iterator[Case]:
    def prepare(m: UiMachine, w: Widgets, size: tuple[float, float], corner: tuple[float, float],
                scale: tuple[float, float], item: bool) -> None:
        flex = w["PAS_IconFlex"]
        m.run(state.SET_POS, flex, state.vector(m, *corner))
        m.uc.mem_write(flex + state.ELEMENT + 0x24, struct.pack("<2f", *scale))
        if item:
            m.run(first.SET_SIZE, m.get(flex + 0x1D8 + 0x168), *(first.bits(value) for value in size))
        else:
            m.put(flex + 0x1D8 + 0x168, 0)

    for size, corner, scale, item in (((0.0, 0.0), (0.0, 0.0), (1.0, 1.0), True), ((40.0, 30.0), (0.0, 0.0), (1.0, 1.0), True),
                                      ((41.0, 25.5), (15.0, 60.0), (1.0, 1.0), True), ((40.0, 30.0), (100.0, 9.0), (2.0, 0.5), True),
                                      ((40.0, 30.0), (100.0, 9.0), (0.0, 1.0), True), ((40.0, 30.0), (5.0, 6.0), (1.0, 1.0), False)):
        for x, y in ((0, 0), (30, 40), (-12, 400)):
            for centre in (0, 1):
                for limit in (0, 1):
                    yield Case(lambda m, w, a=(size, corner, scale, item): prepare(m, w, *a),
                               lambda m, w, a=(x, y, centre, limit): (w["PAS_IconFlex"], *a),
                               lambda m, w, a=(x, y, centre, limit): icon_pos(m, w["PAS_IconFlex"], *a))


def level_cases() -> Iterator[Case]:
    name = "LayoutableWidgetBaseCustom"
    for switches in ((1, 1, 1), (0, 1, 1), (1, 0, 1), (1, 1, 0)):
        for mode in (0, 2):
            for before in (0, 3):
                for layer in (0, 1):
                    def prepare(m: UiMachine, w: Widgets, s: tuple[int, ...] = switches, mode: int = mode,
                                before: int = before, layer: int = layer) -> None:
                        m.run(state.SET_MODE, w[name], before)
                        for offset, value in zip((0x15C, 0x15D, 0x1D0), s):
                            m.uc.mem_write(w[name] + offset, bytes((value,)))
                        m.put(w[name] + 0x180, mode)
                        m.put(w[name] + 0x1D4, layer)

                    for level in range(4):
                        yield Case(prepare, lambda m, w, v=level: (w[name], v), lambda m, w, v=level: display_level(m, w[name], v))


def dial_cases() -> Iterator[Case]:
    """The drag button refuses every step here, so only the request to it is checked."""
    for resets in (0, 1):
        def prepare(m: UiMachine, w: Widgets, r: int = resets) -> None:
            m.uc.mem_write(w["PAS_BarCtrlDial"] + 0x590 + 0x9C6, struct.pack("<2H", 1, 0))  # lowest above highest
            m.uc.mem_write(w["PAS_BarCtrlDial"] + 0x331D, bytes((r,)))

        for direction in range(4):
            for flag in (0, 1):
                for finish in (0, 1):
                    def rule(m: Shadow, w: Widgets, a: tuple[int, int] = (direction, flag)) -> None:
                        if a[0] < 2:
                            m.machine.forward = m.machine.exports[STEP], (w["PAS_BarCtrlDial"] + 0x590, (1, -1)[a[0]], a[1])

                    yield Case(prepare, lambda m, w, a=(direction, flag, finish): (w["PAS_BarCtrlDial"], *a), rule)


WAIT = VIEW + "11WaitForCompEiiPFbPvES0_"
STEP = "_ZN14GEN_ButtonDrag9moveScaleEsb"

VIEW_EXPORTS: tuple[Export, ...] = (
    Export("V1A", VIEW + "19UpdateHighlightInfoEv", 0x2F161A, 18, highlight_cases("update")),
    Export("V1A", VIEW + "15SetHighlightPosEjj", 0x2F162C, 26, highlight_cases("set")),
    Export("V1A", VIEW + "15GetHighlightPosEPjS0_", 0x2F1646, 26, highlight_cases("get")),
    Export("V1A", VIEW + "30ProductGetOpenAnimationTriggerEiiPjP15ContainerHelper", 0x2F17A8, 50, trigger_cases("Open")),
    Export("V1A", VIEW + "31ProductGetCloseAnimationTriggerEiiPjP15ContainerHelper", 0x2F17E0, 50, trigger_cases("Close")),
    Export("V1A", WAIT, 0x2F330A, 148, wait_cases),
)
WIDGET_EXPORTS: tuple[Export, ...] = (
    Export("V1B", "_ZN26LayoutableWidgetBaseCustom12setDispLevelE13WGT_DispLevel", 0x40129C, 18, level_cases),
    Export("V1B", "_ZN15PAS_BarCtrlDial9moveScaleE17WGT_MoveDirectionbb", 0x5B8964, 56, dial_cases),
    Export("V1B", "_ZN12PAS_IconFlex10setIconPosEiiNS_13StandardPointEb", 0x5BA518, 232, icon_cases),
)
WIDGETS = ("ViewBaseProduct", *CONSTRUCTORS)


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine = ViewMachine(fw_dev_dir)
    machine.bring_up_ui()
    objects = {name: machine.alloc(OBJECT_BYTES) for name in WIDGETS}
    machine.run(VIEW + "C2EP11ViewManager", objects["ViewBaseProduct"], 0)
    for name, address in CONSTRUCTORS.items():
        machine.must(VU + address | 1, objects[name], 0)
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E3700005", "view-highlight-replay.json", VIEW_EXPORTS, WIDGETS, start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1"),
    first.Batch("E3700006", "widget-position-replay.json", WIDGET_EXPORTS, WIDGETS, start_machine, MAP_DIR, SHARDS,
                "viewunified2-widget-replay-v1"),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
