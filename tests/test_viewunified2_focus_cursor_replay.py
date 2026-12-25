"""Offline tests for the E3700004 focus cursor contracts."""
from __future__ import annotations

import unittest

from tools.research import viewunified2_focus_cursor_replay as cursor


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shard_agree(self) -> None:
        self.assertEqual(cursor.check(), len(cursor.EXPORTS))


class MovementRuleTests(unittest.TestCase):
    def test_moves_from_a_selectable_cell_stay_selectable(self) -> None:
        for limits in cursor.LAYOUTS.values():
            for _limit, layout in limits:
                areas = layout.areas()
                self.assertEqual(len(areas), layout.count)
                for export in cursor.EXPORTS[:10]:
                    for area in areas:
                        self.assertIn(cursor.move(export.direction, layout, area), areas)

    def test_ratio_limits_are_inclusive(self) -> None:
        self.assertEqual(cursor.layout_for((0, 1), 104).count, 323)
        self.assertEqual(cursor.layout_for((0, 1), 105).count, 225)
        self.assertEqual(cursor.layout_for((0, 1), 305), cursor.SINGLE)
        self.assertEqual(cursor.layout_for((0, 1), None).count, 323)

    def test_known_moves(self) -> None:
        full = cursor.Layout(19, 17)
        self.assertEqual(cursor.move("Down", full, 162), 179)
        self.assertEqual(cursor.move("UpLeft", full, 162), 144)
        self.assertEqual(cursor.move("Left", full, 1), 1)
        self.assertEqual(cursor.move("SpiralClockwise", full, 323), 1)
        self.assertIsNone(cursor.move("Up", cursor.SINGLE, cursor.CENTER))

    def test_zone_tables_cover_fifteen_zones(self) -> None:
        self.assertEqual({len(row) for row in cursor.ZONES.values()}, {15})


if __name__ == "__main__":
    unittest.main()
