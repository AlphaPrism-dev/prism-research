"""Replay the last playback widget exports of the ILCE-6400 2.00 viewUnified2.so: image list, date code and still icon.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay`` and the services of ``viewunified2_hdmi_mode_replay``. The rule for each
export is its list of steps. The export must make the same calls, no others, and leave the same memory.
What a called routine does inside is not a claim.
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
from tools.research.libobj_widget_replay import Export, UiMachine, nothing
from tools.research.viewunified2_icon_update_replay import SYNC, Recorder, Steps, symbol
from tools.research.viewunified2_value_update_replay import Prepare, Rule, Widgets, cases_of

MAP_DIR = icons.MAP_DIR
SHARDS = {"V2E": "V2E_playback_index_rating.json"}
VU = icons.VU
TRINITY, DATE_CODE, INDEX = "ACT_IconTrinityShotPb", "ACT_IconLabelPbDatacode", "PAS_Index"
VECTOR, SCALE, PLACE = "_ZN2ux4core7Vector2C1Eff", "_ZN2ux6wgtsys6Widget13setLocalScaleERKNS_4core7Vector2E", \
    "_ZN2ux6wgtsys6Widget11setLocalPosERKNS_4core7Vector2E"
GAPS = 0x7EE08C, 0x7EDFA0  # two tables with a row of 0x10 bytes for each layout of the list; image and gap come first
LAYOUT = 0x4C08  # PAS_Index: number of its layout
OBJECT_BYTES = 0x40000  # more than any of these widgets uses
SMALL, TRINITY_SYNC = 2, 0x10C0  # appearance mode; sync byte of the still icon


def number(value: int) -> float:
    return struct.unpack("<f", struct.pack("<I", value))[0]


def single(value: float) -> float:
    """Round to the 32-bit floats of the camera."""
    return struct.unpack("<f", struct.pack("<f", value))[0]


def whole(value: int) -> int:
    """Float bits to an unsigned number, as vcvt.u32 does it, cut to 16 bits."""
    return max(0, int(number(value))) & 0xFFFF


# --- steps -----------------------------------------------------------------------------------
def trinity_steps() -> Steps:
    def steps(r: Recorder, w: int) -> None:
        r.byte(TRINITY_SYNC, 1)
        r.call(0x54181C, w)
        r.byte(TRINITY_SYNC, 0)

    return steps


def size_steps(answer: int) -> Steps:
    """Store width, height and the place of the widget's corner on the screen as four 16-bit numbers."""
    def steps(r: Recorder, w: int) -> None:
        r.call("memset", answer, 0, 8)
        r.call(VECTOR, None, 0, 0)
        r.enter(r.machine.get(r.machine.get(w) + 0x58), None, w, bytes(8))
        corner = r.machine.words(r.room(0), 2)
        width, height = r.slot(w, 0x24), r.slot(w, 0x28)
        r.machine.uc.mem_write(answer, struct.pack("<4H", *map(whole, (width, height, *corner))))

    return steps


def appearance_steps(mode: int) -> Steps:
    """Mode 2 lowers the list to three quarters of its height and moves it down by an eighth."""
    def steps(r: Recorder, w: int) -> None:
        x, y = (number(value) for value in r.machine.words(r.call("_ZNK2ux6wgtsys6Widget11getLocalPosEv", w + 0x318), 2))
        row = 0x10 * r.machine.get(w + LAYOUT)
        image, first_gap = r.machine.words(VU + GAPS[0] + row, 2)
        gaps = [number(first_gap), number(r.machine.get(VU + GAPS[1] + row + 4))]
        height = 1.0
        if mode == SMALL:
            size = number(r.call("_ZNK2ux6wgtsys6Widget9getHeightEv", w + 0x318))
            shift, height = single(single(size * 0.25) * 0.5), 0.75
            y, gaps = single(y + shift), [single(gap + shift) for gap in gaps]
        else:
            x = y = 0.0
        r.call(VECTOR, None, first.bits(1.0), first.bits(height))
        r.call(SCALE, w + 0x1D8, struct.pack("<2f", 1.0, height))
        r.call(0x594234, w + 0xE44, image, first.bits(gaps[0]))
        r.call(0x5695D0, w + 0x3B08, image, first.bits(gaps[1]))
        r.call(PLACE, w + 0x1D8, struct.pack("<2f", x, y))

    return steps


# --- cases -----------------------------------------------------------------------------------
def export(name: str, method: str, va: int, size: int, watch: int, rule: Rule, arguments: tuple[tuple[Any, ...], ...],
           states: tuple[Prepare, ...] = (nothing,)) -> Export:
    return Export("V2E", symbol(name, method), va, size, cases_of(name, size, watch, rule, arguments, states))


def arranged(layout: int) -> Prepare:
    """One of the layouts of the image list."""
    return lambda m, w: m.put(w[INDEX] + LAYOUT, layout)


def sized(width: float, height: float, x: float, y: float) -> Prepare:
    """Give the date code a size and a place."""
    def state(m: Any, w: Widgets) -> None:
        m.run("_ZN2ux6wgtsys6Widget7setSizeEff", w[DATE_CODE], first.bits(width), first.bits(height))
        m.run(PLACE, w[DATE_CODE], first.stored(m, struct.pack("<2f", x, y)))

    return state


ANSWER = 0x3FF00  # offset in the memory of the date code widget, behind the widget itself


def answer_cases() -> Any:
    """The export writes its answer to a pointer that the caller gives."""
    for state in (nothing, sized(120.0, 24.5, 30.0, 400.75), sized(700.0, 0.0, -5.0, 10.0)):
        yield first.Case(state, lambda m, w: (w[DATE_CODE], w[DATE_CODE] + ANSWER),
                         lambda m, w: icons.by_steps(m, w[DATE_CODE], 132, 0, size_steps(w[DATE_CODE] + ANSWER), None))


LIST_EXPORTS: tuple[Export, ...] = (
    export(TRINITY, SYNC, 0x541A2E, 22, TRINITY_SYNC, trinity_steps, ((),)),
    Export("V2E", symbol(DATE_CODE, "19getDataCodeSizeInfoEPNS_17DATACODE_SIZEINFOE"), 0x525510, 132, answer_cases),
    export(INDEX, "17setAppearanceModeE18WGT_AppearanceMode", 0x58C024, 220, LAYOUT, appearance_steps,
           tuple((mode,) for mode in range(4)), tuple(arranged(i) for i in range(5))),
)


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine, _objects, _state = displays.start_machine(fw_dev_dir)
    machine.run("_ZN7InfraTp11GetInstanceEv")  # the input service of a running camera keeps the touch panel open
    objects = {}
    for name, constructor in ((TRINITY, 0x516AD8), (DATE_CODE, 0x4E2FD0), (INDEX, 0x58B47C)):
        objects[name] = machine.alloc(OBJECT_BYTES)
        machine.must(VU + constructor | 1, objects[name], 0)
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E3700022", "playback-list-replay.json", LIST_EXPORTS, (TRINITY, DATE_CODE, INDEX), start_machine, MAP_DIR,
                SHARDS, "viewunified2-widget-replay-v1", (*displays.STAND_INS, "getpid")),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
