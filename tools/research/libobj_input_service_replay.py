"""Replay exports of the ILCE-6400 2.00 libObj.so that suspend, resume and close the input services.

Python: a batch for the existing Unicorn harness in ``libobj_widget_replay``, with the steps of
``libobj_widget_steps_replay``. The services are buttons, touch panel, infrared remote and accessory shoe.
The original code opens each service. The camera's drivers do not run here: their files and queues are
absent. The rule for each export is its list of steps. The export must make the same calls, no others, and
leave the same memory. What a called routine does inside is not a claim.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.research import libobj_widget_replay as first
from tools.research import libobj_widget_steps_replay as widgets
from tools.research import viewunified2_hdmi_mode_replay as displays
from tools.research import viewunified2_playback_service_replay as services
from tools.research.libobj_widget_replay import Export
from tools.research.libobj_widget_steps_replay import OBJ, Prepare, Recorder, Steps

BUTTONS, TOUCH = "InfraInput", "InfraTp"
SCOPE = "input services"  # the exports are plain functions: no object of a case belongs to them
TRACE, TRACE_TEXT = 0x104C90, 0x104BCC  # the two routines that write to the trace log
SHOE_OPEN, SHOE_CLOSE, SHOE_RESUME = 0x84C310, 0x84B334, 0x84BD54
WAIT, SIGNAL, FOREVER = "osal_wai_sem_tmo", "osal_sig_sem", 0xFFFFFFFF
DELETE, SUSPEND, RESUME = 4, 0x14, 0x18  # table offsets of a service object
STATUS, UNREGISTER, NEW_MESSAGE, FREE_MESSAGE = 0x80000003, 0x80000009, 0x8000000A, 0x8000000B
BACKUP_QUEUE, LOG_QUEUE = 0x3E014D, 0x8F013A
MISSING = -2
DRIVER_FOLDERS = "/dev/", "/tmp/"


# --- steps -----------------------------------------------------------------------------------
def method(name: str, what: str) -> str:
    return f"_ZN{len(name)}{name}{what}Ev"


GET, RELEASE = "11GetInstance", "15ReleaseInstance"


def change_steps(name: str, slot: int, number: int, line: tuple[int, int],
                 text: tuple[int, int] | None = None) -> Callable[[int], Steps]:
    """Get the service, write to the trace, let the service change its state, and give it back.

    ``line`` and ``text`` hold what the trace gets: a code and the address of its text, and two texts.
    """
    def rule(mode: int) -> Steps:
        def steps(r: Recorder, _w: int) -> int:
            service = r.call(method(name, GET))
            if text:
                r.call(TRACE_TEXT, number, 0, 3, OBJ + text[0], OBJ + text[1])
            r.call(TRACE, number, 0, line[0], 0, mode, 0, 0, OBJ + line[1])
            r.slot(service, slot)
            return r.call(method(name, RELEASE))

        return steps

    return rule


def shoe_steps(resume: bool) -> Callable[[int], Steps]:
    def rule(mode: int) -> Steps:
        def steps(r: Recorder, _w: int) -> int:
            service = r.call(SHOE_OPEN)
            if resume:
                r.call(TRACE_TEXT, 0x7C, 0, 3, OBJ + 0x100393E, OBJ + 0x100434A)
                r.call(TRACE, 0x7C, 0, 5, 0, mode, 0, 0, OBJ + 0xFFF587)
                r.call(SHOE_RESUME, service, mode)
            else:
                r.call(TRACE_TEXT, 0x7C, 0, 3, OBJ + 0x100393E, OBJ + 0x10043C1)
                r.call(TRACE, 0x7C, 0, 4, 0, service, mode, 0, OBJ + 0xFFF3C3)
                r.slot(service, SUSPEND)
            return r.call(SHOE_CLOSE)

        return steps

    return rule


def release_steps(number: int, lock: int, pointer: int, count: int, texts: tuple[int, int],
                  clears_count: bool) -> Callable[[], Steps]:
    """One user less. The last user deletes the service, under the lock of the service."""
    def rule() -> Steps:
        def steps(r: Recorder, _w: int) -> int:
            get, put = r.machine.get, r.machine.put
            r.call(TRACE, number, 0, 1, 0, get(OBJ + pointer), get(OBJ + count), 0, OBJ + texts[0])
            r.call(WAIT, lock, FOREVER)
            put(OBJ + count, get(OBJ + count) - 1 & 0xFFFFFFFF)
            service = get(OBJ + pointer)
            if widgets.signed(get(OBJ + count)) <= 0 and service:
                r.slot(service, DELETE)
                put(OBJ + pointer, 0)
                if clears_count:
                    put(OBJ + count, 0)
                r.call(TRACE, number, 0, 1, 0, 0, get(OBJ + count), 0, OBJ + texts[1])
            return r.call(SIGNAL, lock)

        return steps

    return rule


def exit_steps(number: int, pointer: int, count: int, text: int) -> Callable[[], Steps]:
    """The subsystem ends: delete the service, however many users it has."""
    def rule() -> Steps:
        def steps(r: Recorder, _w: int) -> int:
            service = r.machine.get(OBJ + pointer)
            r.call(TRACE, number, 0, 3, 0, service, 0, 0, OBJ + text)
            answer = r.slot(service, DELETE) if service else 0
            r.machine.put(OBJ + pointer, 0)
            r.machine.put(OBJ + count, 0)
            return answer

        return steps

    return rule


# --- cases -----------------------------------------------------------------------------------
def opened(way: str | int, times: int, *after: str) -> Prepare:
    """The service has ``times`` users. ``after``: exports that already ran."""
    def state(m: Any, _w: dict[str, int]) -> None:
        for _ in range(times):
            m.must(m.exports[way] if isinstance(way, str) else OBJ + way | 1)
        for name in after:
            m.must(m.exports[name], 0)

    return state


def uncounted(way: str, count: int) -> Prepare:
    """The service is open, but its count of users is already 0."""
    def state(m: Any, w: dict[str, int]) -> None:
        opened(way, 1)(m, w)
        m.put(OBJ + count, 0)

    return state


def export(name: str, va: int, size: int, rule: Any, arguments: tuple[tuple[int, ...], ...],
           states: tuple[Prepare, ...]) -> Export:
    return widgets.export("O9R", SCOPE, "", va, size, 0, rule, arguments, states, owner=name, static=True)


def users(way: str | int, *after: str) -> tuple[Prepare, ...]:
    return (*(opened(way, times) for times in (0, 1, 2)), *((opened(way, 1, *after),) if after else ()))


MODES = (0,), (1,), (2,)
SIRCS_OPEN = "infra_sircs_init"
BUTTON_USERS, TOUCH_USERS = users(method(BUTTONS, GET), "infra_input_sus"), users(method(TOUCH, GET), "infra_tp_sus")
SHOE_USERS = users(SHOE_OPEN, "infra_hotshoe_sus")
SERVICE_EXPORTS: tuple[Export, ...] = (
    export("infra_input_sus", 0x860478, 60, change_steps(BUTTONS, SUSPEND, 0x7A, (0x11, 0xFFF3C3)), MODES, BUTTON_USERS),
    export("infra_input_res", 0x86043C, 60, change_steps(BUTTONS, RESUME, 0x7A, (0x12, 0xFFF587)), MODES, BUTTON_USERS),
    export(method(BUTTONS, RELEASE), 0x85F8F4, 140,
           release_steps(0x7A, 0x7A008C, 0x1425190, 0x1425194, (0x100C407, 0x100C40F), True), ((),),
           (*BUTTON_USERS, uncounted(method(BUTTONS, GET), 0x1425194))),
    export("infra_tp_sus", 0x857F30, 88,
           change_steps(TOUCH, SUSPEND, 0x7B, (0x10, 0xFFF3C3), (0x1007E3F, 0x1007E23)), MODES, TOUCH_USERS),
    export(method(TOUCH, RELEASE), 0x8551DC, 140,
           release_steps(0x7B, 0x7B80CE, 0x1425164, 0x1425168, (0x1007EBA, 0x1007EC5), False), ((),),
           (*TOUCH_USERS, uncounted(method(TOUCH, GET), 0x1425168))),
    export("infra_sircs_exit", 0x8543C0, 84, exit_steps(0x7D, 0x1425130, 0x1425138, 0x1007727), ((),),
           users(SIRCS_OPEN, "infra_sircs_sus")),
    export("infra_hotshoe_sus", 0x84C410, 88, shoe_steps(False), MODES, SHOE_USERS),
    export("infra_hotshoe_res", 0x84C3B8, 88, shoe_steps(True), MODES, SHOE_USERS),
    export("infra_hotshoe_exit", 0x84B704, 84, exit_steps(0x7C, 0x14250F4, 0x14250F8, 0x1003595), ((),), SHOE_USERS),
)


class DriverlessMachine(services.ServiceMachine):
    """The process without the camera's drivers: their files do not open and their queues do not exist."""

    def serve(self, uc: Any, service: int, r: list[int]) -> int | None:
        if service == 5 and self._text(r[0]).startswith(DRIVER_FOLDERS):
            return MISSING
        if service == 54:
            queue = self.get(r[2])
            if r[1] == STATUS or r[1] == NEW_MESSAGE and queue != BACKUP_QUEUE:
                return MISSING
            if r[1] == UNREGISTER or r[1] == FREE_MESSAGE and queue == LOG_QUEUE:
                return 0
        return super().serve(uc, service, r)

    def finish_threads(self) -> None:
        """No service has a second thread here, so there is none to wait for."""
        entry = self.exports["pthread_join"] & ~1
        self.uc.hook_add(self.u.UC_HOOK_CODE, lambda *_: self._give(0), begin=entry, end=entry)


def start_machine(fw_dev_dir: Path) -> tuple[Any, dict[str, int], Any]:
    machine, _objects, _state = displays.start_machine(fw_dev_dir)
    machine.__class__ = DriverlessMachine
    machine.finish_threads()
    return machine, {SCOPE: machine.alloc(8)}, machine.snapshot()


BATCHES = (
    first.Batch("E2400024", "input-service-replay.json", SERVICE_EXPORTS, (), start_machine,
                stand_ins=(*displays.STAND_INS, "driver files and driver queues absent", "no threads to wait for")),
)


def main(argv: list[str] | None = None) -> int:
    return first.main(argv, BATCHES, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
