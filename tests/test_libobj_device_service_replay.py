"""Offline tests for the graphics register, helper thread and HDMI-CEC contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_device_service_replay as devices
from tools.research import libobj_widget_replay as first
from tools.research.libobj_widget_steps_replay import GOT, OBJ

PRINTER, NAMES = 0x100, {1: "print"}


class Log:
    """Stands in for the recorder. ``answers``: what a called routine returns, 0 if not listed."""

    def __init__(self, memory: dict[int, int] | None = None, **answers: int) -> None:
        self.answers, self.steps = answers, []
        self.memory = {GOT + devices.PRINT: PRINTER, PRINTER: 1, **(memory or {})}
        self.machine = SimpleNamespace(
            get=lambda at: self.memory.get(at, 0), put=self.memory.__setitem__,
            uc=SimpleNamespace(mem_read=lambda at, _n: bytes((self.memory.get(at, 0),)),
                               mem_write=lambda at, data: self.memory.__setitem__(at, data[0])))

    def call(self, target: int | str, *_args: Any) -> int:
        name = target if isinstance(target, str) else hex(target)
        self.steps.append(name)
        return self.answers.get(name, 0)

    def enter(self, entry: int, *_args: Any) -> int:
        self.steps.append(NAMES[entry])
        return 0


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in devices.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class RegisterTests(unittest.TestCase):
    def test_a_failure_closes_what_was_opened(self) -> None:
        for answers, closed, error in (({"open": 0xFFFFFFFF}, 0, -1), ({"open": 5, "ioctl": 1}, 2, -3),
                                       ({"open": 5, "mmap": 0xFFFFFFFF}, 2, -4)):
            log = Log(**answers)
            self.assertEqual(devices.open_registers()(log, 0), error & 0xFFFFFFFF)
            self.assertEqual(log.steps.count("close"), closed)
            self.assertEqual(log.memory[OBJ + devices.IN_USE], 0)

    def test_a_second_start_does_nothing(self) -> None:
        log = Log({OBJ + devices.IN_USE: 1})
        self.assertEqual(devices.open_registers()(log, 0), 0)
        self.assertEqual(log.steps, [])

    def test_only_open_registers_are_closed(self) -> None:
        log = Log()
        devices.close_registers()(log, 0)
        self.assertEqual(log.steps, [])
        log = Log({OBJ + devices.IN_USE: 1, OBJ + devices.REGISTERS: 7, OBJ + devices.SPAN_LENGTH: 8})
        devices.close_registers()(log, 0)
        self.assertEqual(log.steps, ["munmap", "close", "close"])


class ServiceTests(unittest.TestCase):
    def test_the_end_routine_is_registered_once(self) -> None:
        for done, wanted in ((0, True), (1, False)):
            log = Log({OBJ + devices.THREAD_DONE: done})
            devices.start_thread()(log, 0)
            self.assertEqual(hex(devices.AT_EXIT) in log.steps, wanted)

    def test_cec_starts_and_stops_only_when_needed(self) -> None:
        for running in (0, 1):
            log = Log({OBJ + devices.CEC_RUNNING: running}, _Znwj=0x9000)
            devices.cec_start()(log, 0)
            self.assertEqual(hex(devices.CEC_START) in log.steps, not running)
            self.assertEqual(log.memory[OBJ + devices.CEC], 0x9000)
            log = Log({OBJ + devices.CEC_RUNNING: running, OBJ + devices.CEC: 0x9000})
            devices.cec_end()(log, 0)
            self.assertEqual(hex(devices.CEC_STOP) in log.steps, bool(running))
            self.assertEqual(log.memory[OBJ + devices.CEC], 0x9000)


if __name__ == "__main__":
    unittest.main()
