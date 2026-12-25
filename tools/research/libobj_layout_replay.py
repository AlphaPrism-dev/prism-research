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
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
