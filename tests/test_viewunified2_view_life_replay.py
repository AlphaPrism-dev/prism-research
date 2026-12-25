"""Offline tests for the screen life-cycle and exposure value contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_view_life_replay as life


class Log:
    """Stands in for the recorder: answers by routine and keeps the order of the steps."""

    def __init__(self, answers: dict[Any, Any] | None = None) -> None:
        self.answers, self.steps, self.memory = answers or {}, [], {}
        self.machine = SimpleNamespace(put=self.memory.__setitem__)

    def word(self, _offset: int, _value: int) -> None:
        pass

    def call(self, target: Any, *args: Any) -> Any:
        self.steps.append((target, *args))
        return self.answers.get(target, 0)

    def slot(self, _item: int, offset: int, *args: Any) -> Any:
        return self.call(("slot", offset), *args)

    def out(self, *_step: Any, start: int = 0) -> Any:
        return self.answers.get("setting", (0, start))

    def count(self, part: str) -> int:
        return sum(part in str(step[0]) for step in self.steps)


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in life.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class LifeTests(unittest.TestCase):
    def test_a_warning_keeps_the_time_code_display(self) -> None:
        hit, message = "_ZN12SvcCautionIF12IsCautionHitEt", "_ZN12SvcCautionIF13GetHitCautionEt"
        for answers, off in (({}, 1), ({hit: 1, message: life.CARD_WARNING}, 0), ({hit: 1, message: 5}, 1), ({0x41180C: 1}, 0)):
            log = Log(answers)
            life.begin_view(0)(log, 0)
            self.assertEqual(log.count("SetTcubDisplayForceOff"), off)

    def test_nfc_gets_0_1_or_2(self) -> None:
        for answer, passed in ((0, 0), (1, 1), (7, 2)):
            log = Log({("slot", 0x138): answer})
            life.set_nfc()(log, 0)
            self.assertEqual(log.steps[-1], (0x2CA69C, 0, passed))


class ValueTests(unittest.TestCase):
    def test_a_missing_setting_gives_minus_one_and_zero(self) -> None:
        for setting, result, stored in (((0, 9), life.FAILED, 0), ((1, 9), 0, 9)):
            log = Log({"setting": setting})
            self.assertEqual(life.read_setting(0x40, life.store_level)(1, 0x100)(log, 0), result)
            self.assertEqual(log.memory[0x100], stored)


if __name__ == "__main__":
    unittest.main()
