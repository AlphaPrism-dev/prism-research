"""Offline tests for the icon update contracts."""
from __future__ import annotations

import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_icon_update_replay as icons

VU = icons.VU


class Log:
    """Stands in for the recorder: answers from a list and keeps the order of the steps."""

    def __init__(self, *answers: int) -> None:
        self.answers, self.steps = list(answers), []

    def byte(self, offset: int, value: int) -> None:
        self.steps.append(("byte", offset, value))

    def word(self, offset: int, value: int) -> None:
        self.steps.append(("word", offset, value))

    def call(self, target: int | str, *args: int) -> int:
        self.steps.append((target, *args))
        return self.answers.pop(0) if self.answers else 0


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in icons.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class StepTests(unittest.TestCase):
    def test_sync_update_stops_at_the_first_model_that_shows_the_icon(self) -> None:
        steps = icons.update_sync(0x5E0, 0x1000, (0x10, 0x20, 0x30))
        for answers, asked in (((1,), 1), ((0, 5), 2), ((0, 0, 0), 3)):
            log = Log(*answers)
            steps(log, 7)
            calls = [(0x1000, 7, VU + name) for name in (0x10, 0x20, 0x30)[:asked]]
            self.assertEqual(log.steps, [("byte", 0x5E0, 1), *calls, ("byte", 0x5E0, 0)])


if __name__ == "__main__":
    unittest.main()
