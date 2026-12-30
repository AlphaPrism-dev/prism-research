"""Offline tests for the screen base class and input contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_view_base_replay as views
from tools.research import libobj_widget_replay as first


class Queue:
    """Stands in for the recorder: a queue that holds a number of events."""

    def __init__(self, events: int, application: int = 0) -> None:
        self.events, self.steps = events, []
        self.machine = SimpleNamespace(get=lambda _address: application)

    def call(self, target: Any, *args: Any) -> int:
        self.steps.append(target)
        if target == 0x3D0BFA:
            self.events -= 1
        return int(not self.events) if target == 0x3D04E0 else 0

    enter = call


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in views.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class InputTests(unittest.TestCase):
    def test_all_queued_events_are_sent_under_the_lock(self) -> None:
        queue = Queue(3)
        views.push_event(5)(queue, 0)
        self.assertEqual(queue.steps.count(0x3E775A), 3)
        self.assertEqual((queue.steps[0], queue.steps[-1]), (views.WAIT, views.SIGNAL))

    def test_the_application_can_filter_an_event(self) -> None:
        for application in (0, 0x1234):
            queue = Queue(0, application)
            views.push_event(5)(queue, 0)
            self.assertEqual(0x1234 in queue.steps, bool(application))
            self.assertEqual(0x3D1562 in queue.steps, not application)

    def test_only_user_input_restarts_the_timer(self) -> None:
        for user in (True, False):
            queue = Queue(0)
            views.direct_input(user)(0, 0)(queue, 0)
            self.assertEqual(len(queue.steps), 1 + user)


if __name__ == "__main__":
    unittest.main()
