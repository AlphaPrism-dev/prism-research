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

    def meter(self, kind: int, value: int, *answers: int) -> list[tuple]:
        log = Log(*answers)
        icons.meter_steps(kind, value)(log, 0)
        return log.steps

    def test_meter_style_follows_the_meter_kind(self) -> None:
        def style(*answers: int) -> tuple:
            return next(step for step in self.meter(1, 0, *answers) if step[0] == 0x59C6C8)[2:]

        self.assertEqual(style(2), (3, 0, 0))
        self.assertEqual(style(0, 0), (3, 0, 0))
        self.assertEqual(style(3, 3, 0), (2, 0, 0))
        self.assertEqual(style(3, 3, 1, 1), (2, 1, 1))

    def test_meter_value_is_kept_only_for_property_0(self) -> None:
        self.assertNotIn("word", [step[0] for step in self.meter(1, 2)])
        self.assertEqual(self.meter(0, 2)[-3:], [(0x59BB04, 0x1D8, 2), ("word", 0x1B90, 2), (0x4D736C, 0)])
        for value in (4, -1):
            self.assertEqual(self.meter(0, value)[-1], ("word", 0x1B90, 4))

    def test_exposure_property_picks_one_of_two_image_sets(self) -> None:
        images = []
        for value in (0, 1, 2):
            log = Log()
            icons.exposure_steps(value)(log, 0)
            images.append([step[-1] for step in log.steps])
        self.assertEqual(images[0], images[2])
        self.assertFalse(set(images[0][:-1]) & set(images[1][:-1]))


if __name__ == "__main__":
    unittest.main()
