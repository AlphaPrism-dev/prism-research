"""Offline tests for the image list, date code and still icon contracts."""
from __future__ import annotations

import struct
from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_playback_list_replay as playback


class Log:
    """Stands in for the recorder: a list 480 high at (10, 20), in a layout with gaps of 5 and 7."""

    def __init__(self) -> None:
        self.steps: list[tuple[Any, ...]] = []
        self.machine = SimpleNamespace(get=lambda at: first.bits(7.0) if at >= playback.VU else 0, words=self.words)

    @staticmethod
    def words(at: int, _count: int) -> tuple[int, int]:
        return (3, first.bits(5.0)) if at >= playback.VU else (first.bits(10.0), first.bits(20.0))

    def call(self, target: Any, *args: Any) -> int:
        self.steps.append((target, *args))
        return first.bits(480.0) if "getHeight" in str(target) else 0


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in playback.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class AppearanceTests(unittest.TestCase):
    def test_small_list_is_lower_and_moved_down(self) -> None:
        for mode, height, move, gaps in ((0, 1.0, (0.0, 0.0), (5.0, 7.0)), (2, 0.75, (10.0, 80.0), (65.0, 67.0))):
            log = Log()
            playback.appearance_steps(mode)(log, 0)
            by_target = {step[0]: step for step in log.steps}
            self.assertEqual(by_target[playback.SCALE][2], struct.pack("<2f", 1.0, height))
            self.assertEqual(by_target[playback.PLACE][2], struct.pack("<2f", *move))
            self.assertEqual([by_target[at][3] for at in (0x594234, 0x5695D0)], [first.bits(gap) for gap in gaps])


class SizeTests(unittest.TestCase):
    def test_numbers_are_cut_and_never_negative(self) -> None:
        self.assertEqual([playback.whole(first.bits(value)) for value in (24.5, -5.0, 400.75)], [24, 0, 400])


if __name__ == "__main__":
    unittest.main()
