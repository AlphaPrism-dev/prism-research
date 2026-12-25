"""Offline tests for the setting save and exposure icon contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_setting_save_replay as saving

WRITE = "_ZN13BackupManager23Bkup_Write_Setting_AttrEiiPKv"


class Log:
    """Stands in for the recorder: a list with items 1 to 3 at the start, a gap everywhere else."""

    def __init__(self, turned: int = 0, mode: int = 0) -> None:
        self.turned, self.mode, self.steps = turned, mode, []
        self.machine = SimpleNamespace(get=self.get)

    def get(self, at: int) -> int:
        if at == 4:
            return self.mode
        if at >= saving.VU:
            return 0x5000
        return (at - 0x5000) // 4 + 1 if 0x5000 <= at < 0x500C else 0x77 if at < 0x1000 else 0

    def call(self, target: Any, *args: Any) -> int:
        self.steps.append((target, *args))
        return {0x2E5C42: self.turned, 0x2E5C58: 0x99}.get(target, 0)


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in saving.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class SaveTests(unittest.TestCase):
    def test_gaps_are_skipped(self) -> None:
        for mode, value in ((0, 0x77), (saving.LIVE, 0x99)):
            log = Log(mode=mode)
            saving.save_steps(2, 1)(log, 0)
            self.assertEqual([step[1:] for step in log.steps if step[0] == WRITE],
                             [(2, item, value.to_bytes(4, "little")) for item in (1, 2, 3)])

    def test_values_are_turned_only_for_the_first_place_and_list(self) -> None:
        for place, kind, turned, count in ((0, 0, 1, 3), (0, 0, 0, 0), (1, 0, 1, 0), (0, 1, 1, 0)):
            log = Log(turned)
            saving.save_steps(place, kind)(log, 0)
            self.assertEqual(sum(step[0] == 0x2EC77C for step in log.steps), count)

    def test_wrong_place_or_list_writes_nothing(self) -> None:
        for place, kind in ((8, 0), (0, 2)):
            log = Log()
            saving.save_steps(place, kind)(log, 0)
            self.assertEqual(len(log.steps), 1)


if __name__ == "__main__":
    unittest.main()
