"""Replay exports of the ILCE-6400 2.00 viewUnified2.so that switch the displays for HDMI and USB output.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay`` and the services of ``viewunified2_playback_service_replay``. The rule for
each export is its list of steps. The export must make the same calls, no others, and leave the same
memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_icon_update_replay as icons
from tools.research import viewunified2_playback_service_replay as services
from tools.research import viewunified2_view_life_replay as life
from tools.research.libobj_widget_replay import Export, UiMachine
from tools.research.viewunified2_icon_update_replay import Recorder, Steps, field, put_and_call, symbol
from tools.research.viewunified2_value_update_replay import Prepare, Rule, Widgets, cases_of

MAP_DIR = icons.MAP_DIR
SHARDS = {"V2A": "V2A_panel_aspect_disp.json"}
VU = icons.VU
CONTROL, CAUTION_ICON, PLAYBACK_ICON = "CmnViewDisplayDeviceControl", "ACT_IconCautionSteady", "ACT_IconPlaybackView"
CALLBACK_POOL = 0x2510EF60  # libosal_uipc.so: address of the numbers that the message driver gives at start-up
DRIVER_INSTRUCTIONS = 200_000  # limit for one call of the original backup.ko; the default is too low for large items
# questions to the display control: is the viewfinder in use; is HDMI output next to the monitor chosen; is it active
IN_FINDER, WANTED, ACTIVE = 0x4098D8, 0x409FD4, 0x40A004
LEAVE_FINDER, STOP, START, SAVE = 0x40AE08, 0x40A048, 0x40A098, 0x40A0E8
CHOICE, STATE = 0x1070B63, 0x1070A47  # backup items behind the last two questions
WRITE_BACKUP = "_ZN13BackupManager10Bkup_WriteEiPKv"


# --- steps -----------------------------------------------------------------------------------
def set_display_table(r: Recorder, w: int) -> bytes:
    """Choose the table of displays for the present state. Returns the helper object that made the choice."""
    r.call(0x2A9128, None)
    chooser = bytes(r.machine.uc.mem_read(r.room(0), 4))
    r.call(0x2A9170, None, *(r.call(question, w) for question in (IN_FINDER, WANTED, ACTIVE)))
    flags = bytes(r.machine.uc.mem_read(r.room(0), 3))
    r.call(0x2DC618, None, chooser, flags)
    r.call(0x409AC0, w, r.machine.get(r.room(0) + 4))
    return chooser


def begin_output(*last: int) -> Steps:
    """Switch HDMI output next to the monitor on, if it is chosen and not active yet."""
    def steps(r: Recorder, w: int) -> None:
        chooser = set_display_table(r, w)
        if not r.call(ACTIVE, w) and r.call(WANTED, w):
            if r.call(IN_FINDER, w):
                r.call(LEAVE_FINDER, w)
            for routine in last:
                r.call(routine, w)
        r.call(0x2DC248, chooser)

    return steps


def begin_with_usb() -> Steps:
    return begin_output(STOP, START)


def begin_hdmi(keep: int) -> Steps:
    return begin_output(START) if keep else begin_output(SAVE, START)


def end_output() -> Steps:
    def steps(r: Recorder, w: int) -> None:
        chooser = set_display_table(r, w)
        if r.call(WANTED, w):
            if r.call(IN_FINDER, w):
                r.call(LEAVE_FINDER, w)
            r.call(STOP, w)
            r.call(0x40A138, w)
        r.call(0x2DC248, chooser)

    return steps


# --- cases -----------------------------------------------------------------------------------
def output(chosen: int, active: int, finder: bool = False) -> Prepare:
    """The stored choice and state, and whether the viewfinder is in use."""
    def state(m: Any, _w: Widgets) -> None:
        for item, value in ((CHOICE, chosen), (STATE, active)):
            m.run(WRITE_BACKUP, item, first.stored(m, value.to_bytes(4, "little")))
        if finder:
            m.store(VU + 0x668876, {6: {0x12006007: 4}})

    return state


def export(method: str, va: int, size: int, rule: Rule, arguments: tuple[tuple[int, ...], ...]) -> Export:
    return Export("V2A", symbol(CONTROL, method), va, size, cases_of(CONTROL, size, 0, rule, arguments, OUTPUTS))


OUTPUTS = tuple(output(chosen, active, finder) for chosen in (0, 1) for active in (0, 1) for finder in (False, True))
DISPLAY_EXPORTS: tuple[Export, ...] = (
    field("V2A", CAUTION_ICON, "14forceDispStateEb", 0x4E7588, 16, 0x5ED, (0, 1), put_and_call("byte", 0x5ED, 0x4E74BC)),
    field("V2A", PLAYBACK_ICON, "17setForceDispStateEb", 0x51DE34, 16, 0x5E1, (0, 1), put_and_call("byte", 0x5E1, 0x51DDD0)),
    export("26enterConcurrentHdmiUsbModeEv", 0x40B1B4, 144, begin_with_usb, ((),)),
    export("23enterConcurrentHdmiModeEb", 0x40B2CC, 156, begin_hdmi, ((0,), (1,))),
    export("22exitConcurrentHdmiModeEv", 0x40B244, 136, end_output, ((),)),
)


def finish_services(machine: Any) -> None:
    """Let widgets register for backup messages, without threads that would deliver them, and read large items."""
    machine.put(CALLBACK_POOL, machine.alloc(0x40))  # number of callback threads: 0
    machine.kernel.execute = functools.partial(machine.kernel.execute, budget=DRIVER_INSTRUCTIONS)


def start_machine(fw_dev_dir: Path) -> tuple[UiMachine, Widgets, Any]:
    machine, started, _state = services.start_machine(fw_dev_dir)
    life.bring_up_input(machine, started["UtilityManager"])
    finish_services(machine)
    objects = {CONTROL: machine.run(symbol(CONTROL, "11getInstanceEv"))}
    for name, constructor in ((CAUTION_ICON, 0x50B71C), (PLAYBACK_ICON, 0x4CB290)):
        objects[name] = machine.alloc(icons.OBJECT_BYTES)
        machine.must(VU + constructor | 1, objects[name], 0)
    return machine, objects, machine.snapshot()


STAND_INS = (*services.STAND_INS, "no callback threads for messages")
BATCHES = (
    first.Batch("E3700021", "hdmi-mode-replay.json", DISPLAY_EXPORTS, (CAUTION_ICON, PLAYBACK_ICON, CONTROL), start_machine,
                MAP_DIR, SHARDS, "viewunified2-widget-replay-v1", STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
