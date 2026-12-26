"""Offline tests for the contracts that close the wired remote and for the timer replies."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_dial_service_replay as dials
from tools.research import libobj_widget_replay as first

SERVICE, BLOCK = 0x5000, 0x100


class Log:
    """Stands in for the recorder: the wired remote with ``count`` users."""

    def __init__(self, count: int, service: int = SERVICE) -> None:
        self.steps: list[tuple[Any, ...]] = []
        self.memory = {dials.OBJ + dials.POINTER: service, dials.OBJ + dials.COUNT: count}
        self.machine = SimpleNamespace(get=self.memory.__getitem__, put=self.memory.__setitem__)

    def call(self, target: str, *args: int) -> int:
        self.steps.append((target, *args))
        return 0

    def slot(self, item: int, offset: int) -> int:
        self.steps.append((item, offset))
        return 9

    @property
    def left(self) -> tuple[int, int]:
        return self.memory[dials.OBJ + dials.POINTER], self.memory[dials.OBJ + dials.COUNT]


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in dials.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class WiredRemoteTests(unittest.TestCase):
    def test_only_the_last_user_deletes_the_service(self) -> None:
        for count, service, left, deleted in ((2, SERVICE, (SERVICE, 1), False), (1, SERVICE, (0, 0), True),
                                              (0, SERVICE, (0, 0xFFFFFFFF), True), (0, 0, (0, 0xFFFFFFFF), False)):
            log = Log(count, service)
            dials.wired_release()(log, 0)
            self.assertEqual(log.left, left)
            self.assertEqual((SERVICE, dials.DELETE) in log.steps, deleted)
            self.assertEqual((log.steps[0][0], log.steps[-1][0]), (dials.WAIT, dials.SIGNAL))

    def test_the_end_of_the_subsystem_ignores_the_count(self) -> None:
        log = Log(5)
        self.assertEqual(dials.wired_exit()(log, 0), 9)
        self.assertEqual((log.left, log.steps), ((0, 0), [(SERVICE, dials.DELETE)]))


class TimerTests(unittest.TestCase):
    def test_a_timer_keeps_its_queue_and_handle(self) -> None:
        memory: dict[int, int] = {}
        machine = SimpleNamespace(get=lambda at: memory.get(at, 0), put=memory.__setitem__, offsets={})

        def ask(request: int, number: int = 0, handle: int = 0) -> tuple[int, int, int]:
            memory.update({BLOCK + 0x10: request, BLOCK + 0x18: number, BLOCK + 0x28: handle})
            self.assertEqual(dials.TimerMachine.timer(machine, BLOCK), 0)
            return memory[BLOCK + 0x18], memory.get(BLOCK + 0x20, 0), memory.get(BLOCK + 0x24, 0)

        self.assertEqual(ask(dials.NEW_TIMER)[:2], (1, dials.EVENT_QUEUES + 1))
        self.assertEqual(ask(dials.NEW_TIMER)[:2], (2, dials.EVENT_QUEUES + 2))
        ask(dials.SET_TIMER, 1, 0x77)
        self.assertEqual(ask(dials.READ_TIMER, 1), (1, dials.EVENT_QUEUES + 1, 0x77))
        self.assertEqual(ask(dials.READ_TIMER, 2), (2, dials.EVENT_QUEUES + 2, 0))


if __name__ == "__main__":
    unittest.main()
