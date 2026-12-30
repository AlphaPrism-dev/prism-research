"""Replay exports of the ILCE-6400 2.00 libObj.so that suspend, resume and close the wired remote and the dials.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the services of
``libobj_input_service_replay``. These two services also need timers. The harness answers the timer queue
as E0041 and E2747 describe it, but no timer ever ends. The rule for each export is its list of steps. The
export must make the same calls, no others, and leave the same memory. What a called routine does inside is
not a claim.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_input_service_replay as inputs
from tools.research import libobj_widget_replay as first
from tools.research import libobj_widget_steps_replay as widgets
from tools.research.libobj_input_service_replay import (
    DELETE, FOREVER, GET, MODES, RELEASE, SCOPE, SIGNAL, WAIT, method)
from tools.research.libobj_widget_replay import Export
from tools.research.libobj_widget_steps_replay import OBJ, Recorder, Steps

WIRED, DIALS = "InfraLanc", "InfraDial"
POINTER, COUNT, LOCK = 0x14252AC, 0x14252C4, 0x11982D3  # the wired remote service, its users and its lock
WIRED_SUSPEND, WIRED_RESUME = 8, 0xC  # table offsets
DIRECT, TIMER_QUEUE = 0x80000006, 0x910040
NEW_TIMER, SET_TIMER, READ_TIMER = 0, 1, 4  # timer requests that carry or return a number
EVENT_QUEUES = 0xEE0000  # the harness chose this number; the driver's own numbers are not known


# --- steps -----------------------------------------------------------------------------------
def wired_steps(slot: int) -> Steps:
    """Get the service, let it change its state, and give it back."""
    def steps(r: Recorder, _w: int) -> int:
        r.slot(r.call(method(WIRED, GET)), slot)
        return r.call(method(WIRED, RELEASE))

    return steps


def wired_release() -> Steps:
    """One user less. The last user deletes the service, under the lock of the service."""
    def steps(r: Recorder, _w: int) -> int:
        get, put = r.machine.get, r.machine.put
        r.call(WAIT, LOCK, FOREVER)
        put(OBJ + COUNT, get(OBJ + COUNT) - 1 & 0xFFFFFFFF)
        service = get(OBJ + POINTER)
        if widgets.signed(get(OBJ + COUNT)) <= 0 and service:
            r.slot(service, DELETE)
            put(OBJ + POINTER, 0)
        return r.call(SIGNAL, LOCK)

    return steps


def wired_exit() -> Steps:
    """The subsystem ends: delete the service, however many users it has."""
    def steps(r: Recorder, _w: int) -> int:
        service = r.machine.get(OBJ + POINTER)
        answer = r.slot(service, DELETE) if service else 0
        r.machine.put(OBJ + POINTER, 0)
        r.machine.put(OBJ + COUNT, 0)
        return answer

    return steps


# --- cases -----------------------------------------------------------------------------------
WIRED_USERS = inputs.users(method(WIRED, GET), "infra_lanc_sus")
DIAL_USERS = inputs.users(method(DIALS, GET), "infra_dial_sus")
SERVICE_EXPORTS: tuple[Export, ...] = (
    inputs.export("infra_lanc_sus", 0x868F46, 22, lambda: wired_steps(WIRED_SUSPEND), ((),), WIRED_USERS),
    inputs.export("infra_lanc_res", 0x868F30, 22, lambda: wired_steps(WIRED_RESUME), ((),), WIRED_USERS),
    inputs.export(method(WIRED, RELEASE), 0x868BE4, 68, wired_release, ((),),
                  (*WIRED_USERS, inputs.uncounted(method(WIRED, GET), COUNT))),
    inputs.export("infra_lanc_exit", 0x868BB4, 48, wired_exit, ((),), WIRED_USERS),
    inputs.export("infra_dial_res", 0x853CB4, 92,
                  inputs.change_steps(DIALS, inputs.RESUME, 0x11B, (5, 0xFFF587), (0x10065AF, 0x100722C)), MODES, DIAL_USERS),
)


class TimerMachine(inputs.DriverlessMachine):
    """Adds the timer service. ``offsets`` is part of each snapshot, so the timers are too."""

    def serve(self, uc: Any, service: int, r: list[int]) -> int | None:
        if service == 54 and r[1] == DIRECT and self.get(r[2]) == TIMER_QUEUE:
            return self.timer(self.get(r[2] + 4))
        return super().serve(uc, service, r)

    def timer(self, block: int) -> int:
        """Request at +0x10, status at +0x14, timer number at +0x18, queue at +0x20, callback handle after it."""
        request, number = self.get(block + 0x10), self.get(block + 0x18)
        if request == NEW_TIMER:
            number = self.offsets["timers"] = self.offsets.get("timers", 0) + 1
            self.put(block + 0x18, number)
            self.put(block + 0x20, EVENT_QUEUES + number)
        elif request == SET_TIMER:
            self.offsets["timer", number] = self.get(block + 0x28)
        elif request == READ_TIMER:
            self.put(block + 0x20, EVENT_QUEUES + number)
            self.put(block + 0x24, self.offsets.get(("timer", number), 0))
        self.put(block + 0x14, 0)
        return 0


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine, objects, _state = inputs.start_machine(fw_dev_dir)
    machine.__class__ = TimerMachine
    return machine, {SCOPE: objects[SCOPE]}, machine.snapshot()


BATCHES = (
    first.Batch("E2400025", "dial-service-replay.json", SERVICE_EXPORTS, (), start_machine,
                stand_ins=(*inputs.BATCHES[0].stand_ins, "timers of E0041 and E2747 that never end")),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
