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
    def step(self, direction: int, item: int, loop: int, count: int = 10) -> int:
        """Ten items in three lines of four: the last line has two items."""
        memory = FakeMemory()
        struct.pack_into("<I2H", memory.data, BASE + 0x15C, count, 3, 4)
        struct.pack_into("<3I", memory.data, BASE + 0x16C, loop, loop, loop)
        shadow = memory.shadow()
        changed = state.next_item(shadow, BASE, direction, item, 0x4000)
        self.assertEqual(changed, shadow.u32(0x4000) != item)
        return shadow.u32(0x4000)

    def test_highlight_steps_follow_the_loop_type(self) -> None:
        self.assertEqual([self.step(3, 3, loop) for loop in (0, 1, 2)], [3, 0, 4])
        self.assertEqual([self.step(3, 9, loop) for loop in (0, 1, 2)], [9, 8, 0])
        self.assertEqual([self.step(2, 4, loop) for loop in (0, 1, 2)], [4, 7, 3])
        self.assertEqual([self.step(0, 0, loop) for loop in (0, 1, 2)], [0, 8, 9])
        self.assertEqual([self.step(1, 8, loop) for loop in (0, 1, 2)], [8, 0, 3])

    def test_hit_area_includes_left_and_top_only(self) -> None:
        memory = FakeMemory()
        struct.pack_into("<4f", memory.data, BASE + state.ELEMENT + 0x60, 10.0, 20.0, 30.0, 40.0)
        struct.pack_into("<4h", memory.data, BASE + 0x130, 1, 0, 2, 0)
        shadow = memory.shadow()
        points = ((9.0, 20.0), (8.5, 20.0), (41.5, 59.5), (42.0, 30.0), (20.0, 60.0))
        self.assertEqual([state.is_hit(shadow, BASE, point) for point in points], [1, 0, 1, 0, 0])

    def test_moving_a_node_keeps_both_lists_linked(self) -> None:
        memory = FakeMemory()
        old, new, nodes = 0x2000, 0x2100, (0x2200, 0x2300, 0x2400)
        shadow = memory.shadow()
        for node in nodes:
            state.move_node(shadow, node, old, state.WIDGET_LINKS)
        state.move_node(shadow, nodes[1], new, state.WIDGET_LINKS)
        self.assertEqual(list(state.children(shadow, old)), [nodes[0], nodes[2]])
        self.assertEqual(list(state.children(shadow, new)), [nodes[1]])
        self.assertEqual(shadow.u32(nodes[2] + 8), nodes[0] + 4)

    def test_quotient_rounds_toward_zero(self) -> None:
        self.assertEqual([state.quotient(a, 4) for a in (7, -7, 0)], [1, -1, 0])


if __name__ == "__main__":
    unittest.main()
