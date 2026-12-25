"""Offline tests for the widget and settings-menu contracts."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_pas_widget_replay as pas


class Log:
    """Stands in for the recorder: answers from a list and keeps the order of the steps."""

    def __init__(self, *answers: Any, memory: dict[int, int] | None = None) -> None:
        self.answers, self.steps, self.memory = list(answers), [], memory or {}
        self.machine = SimpleNamespace(get=lambda address: self.memory.get(address, 0))

    def word(self, offset: int, value: int) -> None:
        self.memory[offset] = value

    def byte(self, offset: int, value: int) -> None:
        self.steps.append(("byte", offset, value))

    def take(self, *step: Any) -> Any:
        self.steps.append(step)
        return self.answers.pop(0) if self.answers else 0

    call = slot = take

    def out(self, *step: Any, start: int = 0) -> Any:
        return self.take(*step)


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in pas.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class ZoneTests(unittest.TestCase):
    def grid(self, other: int, kind: int, wide: int) -> tuple[int, ...]:
        """First position and the position one column and one row further."""
        log = Log(*[wide] * (0 if other else 25), memory={0x1DC: 90, 0x1E0: 50})
        pas.zone_position_steps(other, kind)(log, 0)
        return tuple(log.memory.get(0x1E4 + 8 * i + j, -1) for i in (0, 6) for j in (0, 4))

    def test_icons_stand_one_apart_on_a_five_by_five_grid(self) -> None:
        self.assertEqual(self.grid(0, 1, 1), (0x6C, 0x2B, 0x6C + 91, 0x2B + 51))
        self.assertEqual(self.grid(0, 3, 1), (0x44, 3, 0x44 + 91, 3 + 51))
        self.assertEqual(self.grid(0, 1, 0)[:2], (0x44, 0x25))
        self.assertEqual(self.grid(1, 1, 1)[:2], (0x44, 0x3F))
        self.assertEqual(self.grid(0, 0, 1), (-1,) * 4)

    def test_icon_size_follows_panel_and_kind(self) -> None:
        for other, kind, wide, size in ((0, 1, 1, (0x54, 0x4E)), (0, 6, 1, (0x64, 0x5E)), (0, 1, 0, (0x64, 0x46)),
                                        (1, 1, 1, (0x64, 0x46)), (0, 0, 1, (1, 2))):
            log = Log(wide, memory={0x1DC: 1, 0x1E0: 2})
            pas.zone_size_steps(other, kind)(log, 0)
            self.assertEqual((log.memory[0x1DC], log.memory[0x1E0]), size)


class MenuTests(unittest.TestCase):
    def test_the_deepest_selected_item_counts_up_to_two_levels(self) -> None:
        memory = {0xC: 100}
        self.assertEqual(pas.item_of(Log(0, memory=memory), 0), 0)
        self.assertEqual(pas.item_of(Log(1, (1, 200), 0, memory=memory), 0), 200)
        self.assertEqual(pas.item_of(Log(1, (1, 200), 1, (1, 300), memory=memory), 0), 300)

    def test_a_node_without_items_closes_the_popup(self) -> None:
        for answer in ((0, 0), (1, 0), (1, 0xFFFFFFFF)):
            log = Log(0, answer)
            self.assertEqual(pas.open_steps(pas.LIST_TAB, pas.TAB_POPUP)(9)(log, 0), 0)
            self.assertEqual(log.steps[-1], (pas.symbol(pas.LIST_TAB, "16closeLevel2PopupEv"), 0))

    def test_zebra_switch_swaps_the_first_two_places(self) -> None:
        def places(on: int) -> list[int]:
            log = Log()
            pas.zebra_steps(*range(1, 8), on)(log, 0)
            return [step[2] for step in log.steps[:2]]

        self.assertEqual(places(0), places(1)[::-1])


if __name__ == "__main__":
    unittest.main()
