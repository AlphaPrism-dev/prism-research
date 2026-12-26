#!/usr/bin/env python3
"""Replay libObj.so exports that use the camera's caution service, configuration and pointer input.

The process is that of ``viewunified2_playback_service_replay``: the original start-up code builds the
services. The rule for an export is its list of steps, as in ``viewunified2_icon_update_replay``. The harness
runs the steps one by one with the original routines, undoes them, and then the export must make the same
calls, no others, and leave the same memory. What a called routine does inside is not a claim.

Python rather than Rust: it extends that Python tool and drives the Python Unicorn bindings.

Inputs and setup: the unpacked ILCE-6400 2.00 updater, found by
``viewunified2_e9902_promote.resolve_fw_dev_dir`` (``A6400_FW_DEV_DIR`` overrides it).

    python -m tools.research.libobj_service_replay --write   # replay, ledger, shards
    python -m tools.research.libobj_service_replay --replay  # replay, compare with the ledgers
    python -m tools.research.libobj_service_replay --check   # offline ledger and shard check
"""
from __future__ import annotations

from pathlib import Path
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libobj_layout_replay as layouts  # noqa: E402
from tools.research import libobj_widget_replay as first  # noqa: E402
from tools.research import libobj_widget_steps_replay as widgets  # noqa: E402
from tools.research import viewunified2_playback_service_replay as services  # noqa: E402
from tools.research.libobj_widget_replay import OBJ, Export, nothing  # noqa: E402
from tools.research.libobj_widget_steps_replay import (  # noqa: E402
    GIVEN, Prepare, Recorder, Rule, Steps, export, give, given)

SERVICE = widgets.GOT + 0x4ED8  # offset table entry of the word that holds the caution service
CONFIGURATION, BUILD_CONFIGURATION = OBJ + 0x13EF1C4, 0x3FD794
CAUTIONS, VIEW, CONFIG = "SvcCautionIF", "ViewBase", "application configuration"
SENDER, TARGET = "GEN_Panel", "GEN_Button"
NO_CAUTION = 0xFFFF
MESSAGES = 0x249, 0xA45, 0x10BA  # numbers that playback views use


# --- steps -----------------------------------------------------------------------------------
def ask_service(slot: int) -> Rule:
    """Hand the call to the caution service."""
    return lambda *args: lambda r, _w: r.slot(r.machine.get(r.machine.get(SERVICE)), slot, *args)


def make_configuration() -> Steps:
    """Build the configuration, which loads the parts of three libraries, and publish it."""
    return lambda r, _w: r.machine.put(CONFIGURATION, r.new(0x18, BUILD_CONFIGURATION))


def view_caution(message: int, on: int) -> Steps:
    """A view with byte 0xE4 set reports to the whole camera, any other view for its own surface."""
    def steps(r: Recorder, w: int) -> None:
        if r.flag(0xE4):
            r.call("_ZN12SvcCautionIF10SetTriggerEttb", message, 1, on)
        elif message != NO_CAUTION:
            owner, surface = struct.unpack("<2H", r.machine.uc.mem_read(w + 0xE6, 4))
            r.call(0x3FF0C8, owner, surface, message, 1, on)

    return steps


def view_enable(message: int, on: int) -> Steps:
    return lambda r, _w: widgets.void(r.call(0x3FF124, message, on))


def view_configuration(config: int) -> Steps:
    """Copy eight answers of the application's configuration into the view."""
    def steps(r: Recorder, _w: int) -> None:
        more = r.call(0x3FD9D4, config)
        for field, source, slot in ((0x5C, config, 0x08), (0x7C, config, 0x40), (0x60, more, 0x34), (0x9C, config, 0x44),
                                    (0x98, config, 0x48), (0x68, more, 0x38), (0x6C, more, 0x40), (0x70, more, 0x3C)):
            r.word(field, r.slot(source, slot))

    return steps


def dump_property(answers: int) -> Steps:
    return lambda r, w: r.slot(w, 0xF0, answers)


def moved(r: Recorder, item: int, slot: int, point: bytes) -> bytes:
    """Convert a point with a virtual function that returns a new point."""
    r.enter(r.machine.get(r.machine.get(item) + slot), None, item, point)
    return struct.pack("<2I", *r.machine.words(r.room(0), 2))


def offer(r: Recorder, sender: int, target: int, point: bytes, kind: int, data: int) -> bytes:
    """What the target is told about a drop: sender, place, kind and data."""
    place = moved(r, target, 0x54, point)
    r.call("memset", None, 0, 0x14)
    return struct.pack("<I", sender) + place + struct.pack("<2I", kind, data)


def drop_on(point: int, target: int, kind: int, data: int) -> Steps:
    """Drop something on a widget. It is asked first and told only if it agrees."""
    def steps(r: Recorder, w: int) -> int:
        given_point = bytes(r.machine.uc.mem_read(point, 8))
        event = offer(r, w, target, moved(r, w, 0x58, given_point), kind, data)
        if not r.slot(target, 0x9C, event):
            return 0
        r.slot(target, 0x98, event)
        return 1

    return steps


def find_receiver(point: int, kind: int, data: int) -> Steps:
    """The widget at this place that takes the drop, or 0."""
    def steps(r: Recorder, w: int) -> int:
        screen = moved(r, w, 0x58, bytes(r.machine.uc.mem_read(point, 8)))
        target = r.call(0x5F1B44, r.machine.get(r.machine.get(widgets.GOT + widgets.LAYER_SYSTEM)),
                        *struct.unpack("<2I", screen), w)
        if not target or r.slot(target, 0x08):
            return 0
        return target if r.slot(target, 0x9C, offer(r, w, target, screen, kind, data)) else 0

    return steps


# --- cases -----------------------------------------------------------------------------------
def told(message: int) -> Prepare:
    """The service already knows about this message."""
    return lambda m, _w: widgets.void(m.run("_ZN12SvcCautionIF10SetTriggerEttb", message, 1, 1))


def object_of(name: str) -> widgets.Argument:
    return lambda m, w: w[name]


SWITCHES = tuple((message, on) for message in MESSAGES for on in (0, 1))
TOLD = nothing, told(0xA45)
CAUTION_EXPORTS: tuple[Export, ...] = (
    export("O9R", CAUTIONS, "10SetTriggerEttb", 0x3FF0A0, 40, 0, ask_service(0x10),
           tuple((message, on, now) for message in MESSAGES for on in (0, 1) for now in (0, 1)), TOLD, static=True),
    export("O9R", CAUTIONS, "9SetFactorEtb", 0x3FF100, 36, 0, ask_service(0x18), SWITCHES, TOLD, static=True),
    export("O9R", CAUTIONS, "12IsCautionHitEt", 0x3FF190, 32, 0, ask_service(0x30), tuple((m,) for m in MESSAGES), TOLD,
           static=True),
    export("O9R", CAUTIONS, "16IsCautionInvalidEv", 0x3FF1B0, 32, 0, ask_service(0x24), ((),), TOLD, static=True),
    export("O9R", CAUTIONS, "", 0x3FD8C0, 40, 0, make_configuration, ((),), (nothing,), "a failed construction",
           owner="initializeConfig", static=True),
)

VIEWS = nothing, widgets.words(VIEW, be4=1), widgets.words(VIEW, we6=0x00030002)
PLACES = tuple(give(struct.pack("<2f", *place)) for place in ((5.0, 5.0), (0.0, 0.0), (900.0, 5.0)))
def touchable_menu(m: Any, w: dict[str, int]) -> None:
    """An original menu on a layer that takes input."""
    layouts.opened((layouts.GLOBAL_MENU, layouts.MENU_A))(m, w)
    layer = m.run("_ZNK2ux6wgtsys12WidgetSystem8getLayerERKNS_4core2IDE", m.system,
                  first.stored(m, struct.pack("<I", layouts.LAYER)))
    m.run("_ZN2ux6wgtsys5Layer9setActiveEb", layer, 1)


ON_MENU = tuple(widgets.both(touchable_menu, place)
                for place in (*PLACES, *(give(struct.pack("<2f", x, y)) for x, y in ((60.0, 100.0), (320.0, 240.0), (320.0, 440.0)))))
INPUT_EXPORTS: tuple[Export, ...] = (
    export("O1B", VIEW, "17setCautionTriggerEtb", 0x3EC1A6, 70, 0xE4, view_caution, (*SWITCHES, (NO_CAUTION, 1)), VIEWS),
    export("O1B", VIEW, "13enableCautionEtb", 0x3EC230, 16, 0xE4, view_enable, SWITCHES, VIEWS),
    export("O1B", VIEW, "9setConfigEP11AppConfigIF", 0x3EBBCE, 102, 0x5C, view_configuration, ((object_of(CONFIG),),),
           (nothing,)),
    export("O1B", SENDER, "23__onDumpElementPropertyERN2ux4core16TDoubleEndedListINS_21PropertyListContainerENS1_"
           "13TLinkAccessorIS3_EEEE", 0x3FE87A, 14, 0, dump_property, ((given,),), (give(bytes(8)),),
           owner="_ZN13AppWidgetBase"),
    export("O1B", SENDER, "4dropERKNS_4core7Vector2ERS1_iPv", 0x5EDE20, 118, 0, drop_on,
           tuple((given, object_of(TARGET), kind, 0x1234) for kind in (0, 3)), PLACES,
           "a target that accepts the drop; no widget class of the updater does", owner=widgets.WIDGET),
    export("O1B", SENDER, "21findDropReceiveWidgetERKNS_4core7Vector2EiPv", 0x5EDD80, 160, 0, find_receiver,
           tuple((given, kind, 0x1234) for kind in (0, 3)), ON_MENU,
           "a target that accepts the drop or that reports itself deleted", owner=widgets.WIDGET),
)


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine, objects, _state = services.start_machine(fw_dev_dir)
    objects = {CAUTIONS: machine.get(machine.get(SERVICE)), VIEW: machine.alloc(first.WIDGET_BYTES), GIVEN: machine.alloc(8)}
    machine.run("_ZN8ViewBaseC2EP11ViewManager", objects[VIEW], machine.get(first.requests.VIEW_MANAGER_POINTER))
    objects[CONFIG] = machine.get(CONFIGURATION)
    objects |= {name: machine.widget(name) for name in (SENDER, TARGET)}
    for name in (SENDER, TARGET):
        machine.run(widgets.BASE_SIZE, objects[name], first.bits(100.0), first.bits(80.0))
    return machine, objects, machine.snapshot()


BATCHES = (
    first.Batch("E2400018", "caution-service-replay.json", CAUTION_EXPORTS, (CAUTIONS,), start_machine,
                stand_ins=services.STAND_INS),
    first.Batch("E2400019", "view-input-replay.json", INPUT_EXPORTS, (VIEW, SENDER, TARGET), start_machine,
                stand_ins=services.STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
