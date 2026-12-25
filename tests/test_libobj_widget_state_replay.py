"""Offline tests for the widget state contracts."""
from __future__ import annotations

import struct
import unittest

from tests.test_libobj_widget_replay import BASE, FakeMemory
from tools.research import libobj_widget_replay as first
from tools.research import libobj_widget_state_replay as state


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in state.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class RuleTests(unittest.TestCase):
    def test_hit_area_includes_left_and_top_only(self) -> None:
        memory = FakeMemory()
        struct.pack_into("<4f", memory.data, BASE + state.ELEMENT + 0x60, 10.0, 20.0, 30.0, 40.0)
        struct.pack_into("<4h", memory.data, BASE + 0x130, 1, 0, 2, 0)
        shadow = memory.shadow()
        points = ((9.0, 20.0), (8.5, 20.0), (41.5, 59.5), (42.0, 30.0), (20.0, 60.0))
        self.assertEqual([state.is_hit(shadow, BASE, point) for point in points], [1, 0, 1, 0, 0])


if __name__ == "__main__":
    unittest.main()
