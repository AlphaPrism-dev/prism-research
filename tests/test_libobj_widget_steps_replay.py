"""Offline tests for the widget contracts."""
from __future__ import annotations

import unittest

from tests.test_viewunified2_pas_widget_replay import Log
from tools.research import libobj_widget_replay as first
from tools.research import libobj_widget_steps_replay as steps


class GridLog(Log):
    def get(self, offset: int) -> int:
        return self.memory.get(offset, 0)

    flag = get


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in steps.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class GridTests(unittest.TestCase):
    def test_a_looped_list_takes_the_shorter_way(self) -> None:
        for distance, total, loop, way in ((3, 0, False, (0, 3)), (-3, 0, False, (1, 3)), (0, 0, False, (1, 0)),
                                           (2, 14, True, (0, 2)), (12, 14, True, (1, 2)), (-4, 14, True, (1, 4)),
                                           (0, 14, True, (1, 0))):
            self.assertEqual(steps.grid_way(distance, total, loop), way)

    def test_scroll_modes_move_by_line_by_page_or_to_the_start(self) -> None:
        def target(direction: int, mode: int, *answers: int) -> int:
            log = GridLog(*answers)
            steps.grid_step(direction, mode, 2, 0, 0)(log, 0)
            return log.steps[-1][2]

        self.assertEqual(target(1, 1, 10), 12)
        self.assertEqual(target(0, 1, 10), 8)
        self.assertEqual(target(3, 2, 10, 4), 18)
        self.assertEqual(target(1, 0, 10), 0)

    def test_the_first_line_stays_in_range_unless_looped(self) -> None:
        def target(line: int, loop: int, *answers: int) -> int:
            log = GridLog(*answers, memory={0x1D4: loop})
            steps.grid_position(line, 0, 1)(log, 0)
            return log.steps[-1][2]

        self.assertEqual(target(50, 0, 10, 10), 10)
        self.assertEqual(target(0xFFFFFFFD, 0, 10, 0, 0), 0)
        self.assertEqual(target(50, 1, 10), 50)


class PanelTests(unittest.TestCase):
    def test_a_refused_edge_ends_the_work(self) -> None:
        for answers, edges in (((1, 1, 1, 1), 4), ((1, 0), 2)):
            log = Log(*answers)
            steps.edge_color(5)(log, 0)
            self.assertEqual(len(log.steps), edges)


if __name__ == "__main__":
    unittest.main()
