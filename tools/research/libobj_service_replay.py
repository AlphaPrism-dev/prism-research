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
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libobj_widget_replay as first  # noqa: E402
from tools.research import libobj_widget_steps_replay as widgets  # noqa: E402
from tools.research import viewunified2_playback_service_replay as services  # noqa: E402
from tools.research.libobj_widget_replay import OBJ, Export, nothing  # noqa: E402
from tools.research.libobj_widget_steps_replay import GIVEN, Prepare, Rule, Steps, export  # noqa: E402

SERVICE = widgets.GOT + 0x4ED8  # offset table entry of the word that holds the caution service
CONFIGURATION, BUILD_CONFIGURATION = OBJ + 0x13EF1C4, 0x3FD794
CAUTIONS, VIEW, CONFIG = "SvcCautionIF", "ViewBase", "application configuration"
SENDER, TARGET = "GEN_Panel", "GEN_Button"
MESSAGES = 0x249, 0xA45, 0x10BA  # numbers that playback views use


# --- steps -----------------------------------------------------------------------------------
def ask_service(slot: int) -> Rule:
    """Hand the call to the caution service."""
    return lambda *args: lambda r, _w: r.slot(r.machine.get(r.machine.get(SERVICE)), slot, *args)


def make_configuration() -> Steps:
    """Build the configuration, which loads the parts of three libraries, and publish it."""
    return lambda r, _w: r.machine.put(CONFIGURATION, r.new(0x18, BUILD_CONFIGURATION))


# --- cases -----------------------------------------------------------------------------------
def told(message: int) -> Prepare:
    """The service already knows about this message."""
    return lambda m, _w: widgets.void(m.run("_ZN12SvcCautionIF10SetTriggerEttb", message, 1, 1))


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
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
