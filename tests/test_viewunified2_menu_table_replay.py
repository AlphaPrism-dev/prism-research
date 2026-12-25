"""Offline tests for the menu table contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_menu_table_replay as menus


class Menu:
    """Stands in for the recorder: a menu whose items are numbers, each with a chosen item inside."""

    def __init__(self, chosen: dict[int, int], current: int = 1, grey: int = 0, above: int = 0) -> None:
        self.chosen, self.current, self.grey, self.steps = chosen, current, grey, []
        self.machine = SimpleNamespace(get=lambda address: above if address == "room" else 0)

    def out(self, _data: int, slot: int, *args: int, start: int = 0) -> tuple[int, int]:
        return 1, self.current if slot in (menus.CURRENT, menus.BY_INDEX) else self.chosen.get(args[0], 0)

    def slot(self, _data: int, slot: int, item: int) -> int:
        return int(item in self.chosen) if slot == menus.HAS_ITEMS else item

    def call(self, target: str, *args: Any) -> int:
        self.steps.append((target, *args[1:]))
        return args[1] if "getId" in target else self.grey

    def room(self, _index: int) -> str:
        return "room"


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in menus.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class MenuTests(unittest.TestCase):
    def test_the_chosen_item_is_up_to_two_levels_below(self) -> None:
        for chosen, item in (({1: 2}, 2), ({1: 2, 2: 3}, 3), ({1: 2, 2: 3, 3: 4}, 3)):
            self.assertEqual(menus.of_chosen_item(menus.number_of)()(Menu(chosen), 0), item)

    def test_only_a_change_of_the_grey_state_is_written(self) -> None:
        for grey in (0, 1):
            for on in (0, 1):
                menu = Menu({}, grey=grey)
                self.assertEqual(menus.grey_steps(0, on)(menu, 0), int(grey != on))
                self.assertEqual(len(menu.steps), 1 + int(grey != on))

    def test_the_cursor_enters_the_menu_above_first(self) -> None:
        for above, moves in ((0, [9]), (1, [9]), (4, [4, 9])):
            menu = Menu({}, above=above)
            self.assertEqual(menus.cursor_steps(9)(menu, 0), int(bool(above)))
            self.assertEqual([step[1] for step in menu.steps if "cursorMove" in step[0]], moves)


if __name__ == "__main__":
    unittest.main()
