"""Offline tests for the layout and highlight contracts."""
from __future__ import annotations

from typing import Any
import unittest

from tools.research import libobj_layout_replay as layouts
from tools.research import libobj_widget_replay as first


class Log:
    """Stands in for the recorder: answers by routine and keeps the order of the steps."""

    def __init__(self, answers: dict[Any, int], memory: dict[int, int] | None = None) -> None:
        self.answers, self.memory, self.steps, self.machine = answers, memory or {}, [], self

    def get(self, address: int) -> int:
        return self.memory.get(address, 0)

    def put(self, address: int, value: int) -> None:
        self.memory[address] = value

    word = put

    def words(self, address: int, count: int) -> tuple[int, ...]:
        return tuple(self.get(address + 4 * i) for i in range(count))

    def call(self, target: Any, *args: Any) -> int:
        self.steps.append((target, *args))
        return self.answers.get(target, 0)

    def slot(self, _item: int, offset: int, *args: Any) -> int:
        return self.call(("slot", offset), *args)

    def answer(self, _index: int, count: int = 1) -> tuple[int, ...]:
        return (self.answers.get("failure", 0),) * count

    def names(self) -> list[Any]:
        return [step[0] for step in self.steps]


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in layouts.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class OpenTests(unittest.TestCase):
    def test_the_result_is_reported_and_returned(self) -> None:
        log = Log({layouts.GET_LAYOUTER: 7, layouts.OPEN: 11})
        self.assertEqual(layouts.open_layout(layouts.AFTER, 1)(2, 3, 4, 5, 6, 8, 9)(log, 0), 11)
        self.assertEqual(log.steps[1:], [(layouts.OPEN, 7, layouts.AFTER, 2, 3, 4, 8, 9, 5, 6),
                                         (layouts.REPORT, 11, 9, 1, 4, 8)])

    def test_a_switch_reports_both_layouts(self) -> None:
        log = Log({layouts.SWITCH: 3})
        layouts.switch_layout(layouts.LAST, 1)(2, 3, 4, 5, 6, 7, 8, 9, 10)(log, 0)
        self.assertEqual(log.steps[2:], [(layouts.REPORT, 3, 9, 1, 4, 7), (layouts.REPORT, 3, 9, 2, 6, 9)])


if __name__ == "__main__":
    unittest.main()
