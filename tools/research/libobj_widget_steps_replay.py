#!/usr/bin/env python3
"""Replay libObj.so exports that hand their work to other routines.

The method is that of E3700007 (``viewunified2_icon_update_replay``): the rule for an export is its list of
steps. The harness runs the steps one by one with the original routines, undoes them, and then the export
must make the same calls and leave the same memory. What a called routine does inside is not a claim.

Python rather than Rust: it extends that Python tool and drives the Python Unicorn bindings.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.libobj_widget_steps_replay --write   # replay, ledger, shards
    python -m tools.research.libobj_widget_steps_replay --replay  # replay, compare with the ledgers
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
from tools.research.libobj_widget_replay import OBJ, Case, Export, nothing  # noqa: E402

Steps = Callable[["Recorder", int], "int | None"]
Rule = Callable[..., Steps]
Prepare = Callable[[Any, dict[str, int]], None]

GOT = OBJ + 0x136A320
EMPTY_ID, LAYER_SYSTEM, LABEL_CALLBACK = 0x6320, 0x71F4, 0x33C8  # GOT entries
ALLOCATORS = NEW, MALLOC, DELETE, FREE = "_Znwj", "malloc", "_ZdlPv", "free"
PARAMS, ADD_PARAM = "_ZN9ParamListC1Ej", "_ZN9ParamList3addEmP9ParamBase"


class Recorder(icons.Recorder):
    """The recorder of E3700007 for steps in libObj.so."""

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


def void(_value: Any) -> None:
    pass


# --- text, icon and image steps --------------------------------------------------------------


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


# --- content steps ---------------------------------------------------------------------------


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


# --- highlight and view steps ----------------------------------------------------------------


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


def give(data: bytes) -> Prepare:
    def state(m: Any, w: dict[str, int]) -> None:
        m.put(w[GIVEN], first.stored(m, data))

    return state


def give_params(m: Any, w: dict[str, int]) -> None:
    """An empty parameter list, made the way the callers make it."""
    params = m.must(m.allocators[NEW], 0x14)
    m.run(PARAMS, params, 0)
    m.put(w[GIVEN], params)


SWITCH: Arguments = ((0,), (1,))
NONE: Arguments = ((),)
COLORS: Arguments = tuple((value,) for value in (0x1000001, 0xFFFFFFFF, 0))
LABEL, PANEL, LOOP, GRID = "GEN_Label", "GEN_Panel", "GEN_IconLoop", "GEN_GridList"
INDEX, TOUCH_INDEX, CALENDAR, CACHE = "GEN_Index", "GEN_IndexTp", "GEN_Calendar", "GEN_CacheInsImg"
BALLOON, ICON_BALLOON, LAYOUT = "GEN_Balloon", "GEN_IconBalloon", "LayoutableWidgetBaseCustom"
GIVEN = "given"
WIDGET, SPRITE, LAYOUT_CLASS = "_ZN2ux6wgtsys6Widget", "_ZN2ux6gfxeng6Sprite", "_ZN20LayoutableWidgetBase"

WIDGET_EXPORTS: tuple[Export, ...] = (
    export("O1B", PANEL, "17setRectColorResIDEtj", 0x605FCC, 136, 0, rect_color,
           tuple((rect, *color) for rect in (0, 3) for color in COLORS), offset=0x15C, owner=SPRITE,
           not_run="a rectangle number that does not exist, which stops the program"),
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
)
WIDGETS = (LABEL, PANEL, LOOP, GRID, INDEX, TOUCH_INDEX, CALENDAR, BALLOON, ICON_BALLOON, CACHE, LAYOUT)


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
        else:
            objects[name] = machine.widget(name)
    objects[GIVEN] = machine.alloc(8)  # not an object: the argument that a state prepared, and the widget system
    machine.put(objects[GIVEN] + 4, machine.system)
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E2400012", "layout-layer-replay.json", WIDGET_EXPORTS, WIDGETS, start_machine, stand_ins=icons.STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
