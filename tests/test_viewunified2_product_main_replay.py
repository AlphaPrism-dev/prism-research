"""Offline tests for the main step of a screen."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_product_main_replay as screen

EVENT = "_ZNK8ViewBase10GetEventIdEv"


class Log:
    """Stands in for the recorder: an event with parameters, and a table that answers 1 for the functions in ``yes``."""

    def __init__(self, event: int, params: dict[int, int], yes: tuple[int, ...] = (), code: int = 0) -> None:
        self.event, self.params, self.yes, self.steps = event, params, yes, []
        self.machine = SimpleNamespace(uc=SimpleNamespace(mem_read=lambda _at, _size: bytes((code,))))

    def call(self, target: Any, *args: Any) -> int:
        self.steps.append((target, *args))
        if target == EVENT:
            return self.event
        if target == screen.PARAMETER:
            return 0x100 + args[1] if args[1] in self.params else 0
        return self.params[args[0] - 0x100] if target == screen.NUMBER_OF else 0

    def slot(self, _item: int, offset: int, *args: Any) -> int:
        self.steps.append((("slot", offset), *args))
        return int(offset in self.yes)

    def out(self, item: int, offset: int, *args: Any, start: int = 0) -> tuple[int, int]:
        return self.slot(item, offset, *args), start


def run(log: Log) -> list[tuple[Any, ...]]:
    screen.main_steps(0x10, 0x14)(log, 0)
    return log.steps


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in screen.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class MainTests(unittest.TestCase):
    def test_a_setting_reports_its_state_bits(self) -> None:
        for yes, state in (((), 0), ((0x24,), 1), ((0x28, 0x38), 0x22), ((0x24, 0x2C, 0x30, 0x34), 0x1D)):
            steps = run(Log(screen.CHANGE_SETTING, {3: 0x48, 4: 7}, yes))
            self.assertEqual(steps[-1][7], state)  # last step: the log line; its sixth number is the state

    def test_an_action_gets_the_values_of_the_event(self) -> None:
        code = (0x2F309C - screen.ACTION_TABLE) // 2
        steps = run(Log(screen.CHANGE_SETTING, {3: 0x48, 4: 8, 6: 1, 7: 2, 8: 3}, code=code))
        self.assertEqual(steps[-1], (("slot", 0x44), 0x48, 1, 2, 3))

    def test_menu_action_needs_both_numbers(self) -> None:
        for params, ran in (({0: 1}, False), ({0: 1, 1: 5}, False), ({0: 1, 1: 5, 2: 0x101}, True)):
            steps = run(Log(screen.MENU_ACTION, params))
            self.assertEqual((0x3F435C, 5, 1) in steps, ran)

    def test_sixteen_bit_numbers(self) -> None:
        self.assertEqual([screen.half(value) for value in (5, 0xFFFF, 0x18000)], [5, -1, -0x8000])


if __name__ == "__main__":
    unittest.main()
