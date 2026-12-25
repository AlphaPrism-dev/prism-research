"""Offline tests for the state machine and timer contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_state_machine_replay as states
from tools.research import libobj_widget_replay as first

GUARD, ACT, CHOOSE, ENTER = 1, 2, 3, 4
CELLS = {0x100: (0x1000, 0x200), 0x200: (0x2000, 0)}  # cell: its rows and the next cell


class Table:
    """Stands in for the recorder: two cells of rows and an object in state 1."""

    def __init__(self, *cells: tuple[tuple[int, ...], ...], allow: bool = True) -> None:
        self.rows = {address + 0x18 * i: row for (address, _), rows in zip(CELLS.values(), cells)
                     for i, row in enumerate(rows)}
        self.counts = {cell: len(rows) for cell, rows in zip(CELLS, cells)}
        self.fields, self.allow, self.steps, self.calls, self.watch = {states.STATE: 1}, allow, [], [], 0
        self.machine = SimpleNamespace(words=self.words, get=lambda _address: 0)

    def words(self, address: int, _count: int) -> tuple[int, ...]:
        return self.rows.get(address) or (self.counts[address - 8], CELLS[address - 8][0])

    def get(self, offset: int) -> int:
        return self.fields.get(offset, 0)

    def word(self, offset: int, value: int) -> None:
        self.fields[offset] = value

    def call(self, target: int | str, *args: Any) -> int:
        self.steps.append(target)
        if target == ENTER:
            self.fields[states.STATE] = args[1]
        return {states.FIRST_CELL: 0x100, GUARD: int(self.allow), CHOOSE: 9}.get(
            target, CELLS[args[0]][1] if target == states.NEXT_CELL else 0)


def change(table: Table, event: int) -> tuple[int, int]:
    handled = states.change_state(0x18, ENTER, GUARD, ACT, CHOOSE, False)(event, 0)(table, 0)
    return handled, table.fields[states.STATE]


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in states.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class ChangeTests(unittest.TestCase):
    def test_the_search_goes_through_all_cells(self) -> None:
        self.assertEqual(change(Table(((1, 5, 0, 0, 0, 2),), ((1, 6, 0, 0, 0, 3),)), 6), (1, 3))
        self.assertEqual(change(Table(((2, 5, 0, 0, 0, 2),), ()), 5), (0, 1))

    def test_a_refused_row_ends_the_search_after_its_cell(self) -> None:
        refused, later = (1, 5, 7, 0, 0, 2), (1, 5, 0, 0, 0, 3)
        self.assertEqual(change(Table((refused,), (later,), allow=False), 5), (1, 1))
        self.assertEqual(change(Table((refused, later), (), allow=False), 5), (1, 3))

    def test_a_chooser_replaces_the_next_state_after_the_action(self) -> None:
        table = Table(((1, 5, 0, 7, 7, 2),), ())
        self.assertEqual(change(table, 5), (1, 9))
        self.assertEqual([step for step in table.steps if step in (ACT, CHOOSE, ENTER)], [ACT, CHOOSE, ENTER])


if __name__ == "__main__":
    unittest.main()
