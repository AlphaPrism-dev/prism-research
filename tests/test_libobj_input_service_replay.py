"""Offline tests for the contracts that close the input services."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_input_service_replay as inputs
from tools.research import libobj_widget_replay as first

POINTER, COUNT, SERVICE, LOCK = 0x10, 0x14, 0x5000, 7


class Log:
    """Stands in for the recorder: one service with ``count`` users."""

    def __init__(self, count: int, service: int = SERVICE) -> None:
        self.steps: list[tuple[Any, ...]] = []
        self.memory = {inputs.OBJ + POINTER: service, inputs.OBJ + COUNT: count}
        self.machine = SimpleNamespace(get=self.memory.__getitem__, put=self.memory.__setitem__)

    def call(self, target: Any, *args: Any) -> int:
        if target != inputs.TRACE:
            self.steps.append((target, *args))
        return 0

    def slot(self, item: int, offset: int) -> int:
        self.steps.append((item, offset))
        return 9

    @property
    def left(self) -> tuple[int, int]:
        return self.memory[inputs.OBJ + POINTER], self.memory[inputs.OBJ + COUNT]


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in inputs.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class CloseTests(unittest.TestCase):
    def release(self, log: Log, clears: bool) -> Log:
        inputs.release_steps(0x7A, LOCK, POINTER, COUNT, (1, 2), clears)()(log, 0)
        self.assertEqual(log.steps[0], (inputs.WAIT, LOCK, inputs.FOREVER))
        self.assertEqual(log.steps[-1], (inputs.SIGNAL, LOCK))
        return log

    def test_only_the_last_user_deletes_the_service(self) -> None:
        log = self.release(Log(2), True)
        self.assertEqual((log.left, len(log.steps)), ((SERVICE, 1), 2))
        log = self.release(Log(1), True)
        self.assertEqual((log.left, log.steps[1]), ((0, 0), (SERVICE, inputs.DELETE)))

    def test_a_count_below_zero_stays_unless_the_service_clears_it(self) -> None:
        self.assertEqual(self.release(Log(0), False).left, (0, 0xFFFFFFFF))
        self.assertEqual(self.release(Log(0), True).left, (0, 0))
        self.assertEqual(self.release(Log(0, 0), True).left, (0, 0xFFFFFFFF))

    def test_the_end_of_the_subsystem_ignores_the_count(self) -> None:
        log = Log(5)
        self.assertEqual(inputs.exit_steps(0x7C, POINTER, COUNT, 1)()(log, 0), 9)
        self.assertEqual((log.left, log.steps), ((0, 0), [(SERVICE, inputs.DELETE)]))
        log = Log(5, 0)
        self.assertEqual(inputs.exit_steps(0x7C, POINTER, COUNT, 1)()(log, 0), 0)
        self.assertEqual((log.left, log.steps), ((0, 0), []))


if __name__ == "__main__":
    unittest.main()
