"""Replay exports of the ILCE-6400 2.00 viewUnified2.so that need the camera's caution service and configuration.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the method of
``viewunified2_icon_update_replay`` and the original screens of ``libobj_layout_replay``. The original
start-up routines load the configuration through the program loader, whose part the harness plays for
libraries that are already in the process. The rule for each export is its list of steps. The export must
make the same calls, no others, and leave the same memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_layout_replay as layouts
from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_icon_update_replay as icons
from tools.research.libobj_widget_replay import OBJ, Export, base, nothing
from tools.research.viewunified2_icon_update_replay import (
    PLAYBACK, SYNC, TWO, Recorder, Steps, symbol)
from tools.research.viewunified2_value_update_replay import Prepare, Rule, cases_of

MAP_DIR = icons.MAP_DIR
SHARDS = {"V2E": "V2E_playback_index_rating.json"}
VU = icons.VU
Widgets = dict[str, int]

QUEUE_CALLS, ABSENT_QUEUES = (0x80000003, 0x8000000A), (0x8F0139, 0x1010227)  # status and new message
WAIT, SIGNAL = 0x80000001, 0x80000002
PROCESS = 0x321  # the process id that the harness reports
WAKE_PIPE = 0x136CFD0  # libObj.so offset table entry of the pipe's file number
SET_MANAGERS, CAUTION_SERVICE, CONFIGURATION, FACTORS = 0x843097, 0x3FF4F9, "initializeConfig", 0x100
LOADER = "dlopen", "dlsym", "dlerror"
FOLDER, CALENDAR, PROTECT, RATING = \
    "ACT_FolderView", "PAS_GridListCalendar", "CmnViewPbProtect", "CmnViewPbRating"
CAUTION = "_ZN12SvcCautionIF10SetTriggerEttb"
VIEW_REQUEST = "_ZN13viewManagerIf19requestModelExecuteEPKcmP9ParamList"
SETTINGS = 0x158350  # returns the table of camera settings


# --- steps -----------------------------------------------------------------------------------
def content_steps(contents: int) -> Steps:
    """Take over a list of days once."""
    def steps(r: Recorder, w: int) -> None:
        if r.machine.uc.mem_read(w + 0xB68, 1)[0]:
            return
        r.call("_ZN12GEN_Calendar14setContentListEP14PrmCntInfoList", w + 0x1D8, contents)
        r.call(0x56A59C, w)
        r.byte(0xB68, 1)

    return steps


def setting_caution(r: Recorder, setting: int) -> int | None:
    """The message that belongs to a greyed-out setting."""
    found, message = r.out(r.call(SETTINGS), 0x1C, setting, start=0xFFFFFFFF)
    return message & 0xFFFF if found else None


def protect_steps() -> Steps:
    """Protect the image, or say why this is not possible."""
    def steps(r: Recorder, _w: int) -> None:
        if r.call(0x2F4248):
            message = 0xA45
        elif r.call(0x2F4152):
            r.call(VIEW_REQUEST, VU + PLAYBACK, 0xD13, 0)
            return
        elif r.call(0x2F4030):
            message = 0x249
        else:
            reason = setting_caution(r, 0xA4)
            message = reason if reason is not None else 0x10C2 if r.call(0x2F419A) else 0xA45
        r.call(CAUTION, message, 1, 1)

    return steps


def rating_steps() -> Steps:
    """Rate the image, or say why this is not possible."""
    def steps(r: Recorder, _w: int) -> None:
        if r.call(symbol(RATING, "15isRatingCapableEv")):
            params = r.machine.must(r.machine.allocators["_Znwj"], 0x14)
            r.call("_ZN9ParamListC1Ej", params, 0)
            one = r.machine.must(r.machine.allocators["_Znwj"], 0x14)
            r.call(0x1581CC, one, 1)
            r.call("_ZN9ParamList3addEmP9ParamBase", params, 0x11FFFE6B, one)
            r.call(VIEW_REQUEST, VU + PLAYBACK, 0xD12, params)
            return
        if r.call(symbol(RATING, "16isPbSimulatedRecEv")):
            message = 0x249
        else:
            reason = setting_caution(r, 0x219)
            message = 0x10BA if reason is None else reason
        r.call(CAUTION, message, 1, 1)

    return steps


# --- cases -----------------------------------------------------------------------------------
def export(name: str, method: str, va: int, size: int, watch: int, rule: Rule, arguments: tuple[tuple[Any, ...], ...],
           states: tuple[Prepare, ...] = (nothing,), not_run: str = "", static: bool = False) -> Export:
    cases = cases_of(name, size, watch, rule, arguments, states, static)
    return Export("V2E", symbol(name, method), va, size, cases, not_run)


def filled(m: Any, w: Widgets) -> None:
    """The calendar already took over a list."""
    m.uc.mem_write(w[CALENDAR] + 0xB68, b"\1")


def folder(kind: int, playing: bool, old: int) -> Prepare:
    def state(m: Any, w: Widgets) -> None:
        if playing:
            m.store(VU + icons.PLAY_STATE, {0x40: {0x40: True}})
        m.put(w[FOLDER] + 0xB54, kind)
        m.uc.mem_write(w[FOLDER] + 0x1D8, bytes((old,)))

    return state


def busy(m: Any, _w: Widgets) -> None:
    """The playback model is working on something else."""
    m.store(VU + PLAYBACK, {0xD21: {0x11FFFE4A: True}})


def refused(m: Any, _w: Widgets) -> None:
    """The medium reports state 200 for this operation."""
    m.store(VU + MEDIUM, {1: {0x103: 200}})


MEDIUM = 0x666EC4
FOLDER_STATES = tuple(folder(kind, playing, old) for kind in range(3) for playing in (False, True) for old in (0, 0xFF))
IMAGE_STATES = nothing, busy, refused
CONTENTS = 0
SERVICE_EXPORTS: tuple[Export, ...] = (
    export(FOLDER, SYNC, 0x4E1C80, 48, 0x1D8, lambda: icons.update_sync(0x1D8, 0x4E13F8, TWO), ((),), FOLDER_STATES),
    export(CALENDAR, "14setContentListEP14PrmCntInfoList", 0x56A750, 34, 0xB68, content_steps, ((CONTENTS,),),
           (nothing, filled)),
    export(PROTECT, "16setCustomProtectEv", 0x2F42A8, 116, 0, protect_steps, ((),), IMAGE_STATES,
           "a simulated recording, and a setting without a message", static=True),
    export(RATING, "15setCustomRatingEv", 0x34FD38, 156, 0, rating_steps, ((),), IMAGE_STATES,
           "a simulated recording, and a setting without a message", static=True),
)


class ServiceMachine(layouts.LayoutMachine):
    def serve(self, uc: Any, service: int, r: list[int]) -> int | None:
        if service == 54 and r[1] in (WAIT, SIGNAL):
            return self.semaphore(r[1], self.get(r[2]))
        if service == 20:
            return PROCESS  # getpid
        if service == 4 and r[2] == 1 and r[0] == self.get(self.get(OBJ + WAKE_PIPE)):
            return 1  # EventManager wakes the main loop with one byte
        if service == 54 and r[1] in QUEUE_CALLS and self.get(r[2]) in ABSENT_QUEUES:
            return -2  # text log and touch panel service do not run here: no such queue
        return super().serve(uc, service, r)

    def semaphore(self, command: int, number: int) -> int:
        """The binary semaphores of E0020 for one thread. ``offsets`` is part of each snapshot, so they are too."""
        if command == WAIT and self.offsets.get(-number):
            raise first.ReplayError(f"waiting for semaphore 0x{number:x}, which this thread holds")
        self.offsets[-number] = int(command == WAIT)
        return 0

    def bring_up_services(self, utilities: int) -> None:
        """Let the original start-up code load its configuration and build the caution service."""
        for name in LOADER:
            entry = self.exports[name] & ~1
            self.uc.hook_add(self.u.UC_HOOK_CODE, getattr(self, "_" + name), begin=entry, end=entry)
        events, views = self.get(self.exports["g_pEvtMgr"]), self.get(first.requests.VIEW_MANAGER_POINTER)
        self.must(OBJ + SET_MANAGERS, utilities, events, views, 0, 0, 0)
        self.must(OBJ + CAUTION_SERVICE, utilities, FACTORS)
        self.run(CONFIGURATION)

    def _text(self, address: int) -> str:
        return bytes(self.uc.mem_read(address, 0x80)).split(b"\0")[0].decode("ascii")

    def _give(self, value: int) -> None:
        self.uc.reg_write(self.a.UC_ARM_REG_R0, value)
        self.uc.reg_write(self.a.UC_ARM_REG_PC, self.uc.reg_read(self.a.UC_ARM_REG_LR))

    def _dlopen(self, uc: Any, _address: int, _size: int, _data: Any) -> None:
        """Only libraries that the process already holds. Others are reported as missing."""
        name = self._text(uc.reg_read(self.a.UC_ARM_REG_R0)).rsplit("/", 1)[-1]
        self._give(next((load for library, _part, load, _digest in base.LIBS if library == name), 0))

    def _dlsym(self, uc: Any, _address: int, _size: int, _data: Any) -> None:
        self._give(self.exports.get(self._text(uc.reg_read(self.a.UC_ARM_REG_R1)), 0))

    def _dlerror(self, _uc: Any, _address: int, _size: int, _data: Any) -> None:
        self._give(0)


CONSTRUCTORS = {FOLDER: 0x50E130, CALENDAR: 0x56A354}


def start_machine(fw_dev_dir: Path) -> tuple[Any, Widgets, Any]:
    machine = ServiceMachine(fw_dev_dir)
    objects = layouts.bring_up(machine, fw_dev_dir)
    machine.bring_up_services(objects["UtilityManager"])
    for name, address in CONSTRUCTORS.items():
        objects[name] = machine.alloc(icons.OBJECT_BYTES)
        machine.must(VU + address | 1, objects[name], 0)
    objects |= {name: machine.alloc(0x10) for name in (PROTECT, RATING)}
    return machine, objects, machine.snapshot()


STAND_INS = (*layouts.STAND_INS, "program loader for libraries that are already in the process",
             "text log and touch panel service not running", "semaphores of E0020 for one thread")
BATCHES = (
    first.Batch("E3700017", "playback-service-replay.json", SERVICE_EXPORTS, (FOLDER, CALENDAR), start_machine, MAP_DIR,
                SHARDS, "viewunified2-widget-replay-v1", STAND_INS),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
