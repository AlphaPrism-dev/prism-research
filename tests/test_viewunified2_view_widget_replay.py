"""Offline tests for the view and widget contracts."""
from __future__ import annotations

import struct
import unittest

from tests.test_libobj_widget_replay import BASE, FakeMemory
from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_view_widget_replay as view

SLOTS, ITEMS = 0x2000, 0x3000
WIDGETS = {"HighlightManagerCustom": BASE, "ViewBaseProduct": BASE + 0x100}


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in view.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class HighlightTests(unittest.TestCase):
    def setUp(self) -> None:
        memory = FakeMemory()
        struct.pack_into("<2I", memory.data, BASE + 8, ITEMS, 2)
        struct.pack_into("<I", memory.data, BASE + 0x18, SLOTS)
        struct.pack_into("<I", memory.data, BASE + 0x220, 1)
        for i, area in enumerate(((300.0, 200.0, 40.0, 20.0), (20.0, 90.0, 10.0, 11.0))):
            struct.pack_into("<2I4f", memory.data, ITEMS + view.ENTRY * i, 40 + i, i, *area)
        struct.pack_into("<2I", memory.data, SLOTS + view.SLOT + 8, 41, 1)
        self.shadow = memory.shadow()

    def pair(self) -> tuple[int, int]:
        return self.shadow.u32(SLOTS + view.SLOT + 8), self.shadow.u32(SLOTS + view.SLOT + 0xC)

    def test_an_unknown_item_leaves_the_slot(self) -> None:
        view.highlight_set(self.shadow, WIDGETS, (9, 9))
        self.assertEqual(self.pair(), (41, 1))

    def test_an_unlisted_item_is_replaced_by_the_nearest_one(self) -> None:
        view.highlight_update(self.shadow, WIDGETS)
        self.assertEqual(self.pair(), view.NO_ITEM)
        self.assertEqual(self.shadow.u32(BASE + 0x10), 1)


class WaitListTests(unittest.TestCase):
    def test_equal_records_are_kept_once_and_a_full_list_doubles(self) -> None:
        memory = FakeMemory()
        memory.heap = 0x4000
        struct.pack_into("<I", memory.data, BASE + 0x138, 0x2000)
        shadow = memory.shadow()
        for record in ((1, 2, 3, 4), (1, 2, 3, 4), (1, 2, 3, 5), (0, 2, 3, 4)):
            view.wait_for(shadow, BASE, record)
        begin, end, limit = (shadow.u32(0x2000 + 4 * i) for i in range(3))
        self.assertEqual(((end - begin) // 4, (limit - begin) // 4), (3, 4))


if __name__ == "__main__":
    unittest.main()
