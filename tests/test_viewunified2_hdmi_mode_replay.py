"""Offline tests for the HDMI display mode contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_hdmi_mode_replay as displays


class Log:
    """Stands in for the recorder: answers by routine and keeps the order of the steps."""

    def __init__(self, answers: dict[Any, int]) -> None:
        self.answers, self.steps = answers, []
        self.machine = SimpleNamespace(get=lambda _at: 0, uc=SimpleNamespace(mem_read=lambda _at, size: bytes(size)))

    def room(self, _index: int) -> int:
        return 0

    def call(self, target: Any, *_args: Any) -> int:
        self.steps.append(target)
        return self.answers.get(target, 0)


def actions(steps: Any, answers: dict[Any, int]) -> list[int]:
    log = Log(answers)
    steps(log, 0)
    wanted = displays.LEAVE_FINDER, displays.STOP, displays.START, displays.SAVE
    return [step for step in log.steps if step in wanted]


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in displays.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class DisplayTests(unittest.TestCase):
    def test_output_starts_only_if_chosen_and_not_active(self) -> None:
        chosen = {displays.WANTED: 1}
        self.assertEqual(actions(displays.begin_hdmi(1), chosen), [displays.START])
        self.assertEqual(actions(displays.begin_hdmi(1), {}), [])
        self.assertEqual(actions(displays.begin_hdmi(1), chosen | {displays.ACTIVE: 1}), [])

    def test_the_viewfinder_is_left_first(self) -> None:
        answers = {displays.WANTED: 1, displays.IN_FINDER: 1}
        self.assertEqual(actions(displays.begin_with_usb(), answers), [displays.LEAVE_FINDER, displays.STOP, displays.START])
        self.assertEqual(actions(displays.begin_hdmi(0), answers), [displays.LEAVE_FINDER, displays.SAVE, displays.START])
        self.assertEqual(actions(displays.end_output(), answers), [displays.LEAVE_FINDER, displays.STOP])


if __name__ == "__main__":
    unittest.main()
