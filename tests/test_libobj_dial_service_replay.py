"""Offline tests for the contracts that close the wired remote and for the timer replies."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from tools.research import libobj_dial_service_replay as dials
from tools.research import libobj_widget_replay as first

SERVICE, BLOCK = 0x5000, 0x100


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in dials.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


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
