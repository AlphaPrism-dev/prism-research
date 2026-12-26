"""Offline tests for the contracts that load and run a screen."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_view_main_replay as screen
from tools.research import libobj_widget_replay as first


class Log:
    """Stands in for the recorder: answers by routine and keeps the order of the steps."""

    def __init__(self, answers: dict[Any, int], memory: dict[int, int] | None = None) -> None:
        self.answers, self.steps, self.written = answers, [], {}
        self.machine = SimpleNamespace(get=lambda at: (memory or {}).get(at, 0))

    def room(self, index: int) -> int:
        return 0x9000 + index

    def word(self, offset: int, value: int) -> None:
        self.written[offset] = value

    def call(self, target: Any, *args: Any) -> int:
        self.steps.append((target, *args))
        return self.answers.get(target, 0)

    def slot(self, _item: int, offset: int, *args: Any) -> int:
        return self.call(("slot", offset), *args)

    def ran(self, target: Any) -> bool:
        return any(step[0] == target for step in self.steps)


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in screen.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class LoadTests(unittest.TestCase):
    CAUTION = "_ZN8ViewBase17setCautionTriggerEtb"

    def load(self, ready: int, model: int) -> tuple[int, Log]:
        log = Log({0x37D5B0: screen.FRESH, ("slot", screen.FIRST): ready}, {0x9001: model, 0x9002: 7})
        return screen.load_steps()(log, 0), log

    def test_first_load(self) -> None:
        for ready, model, state in ((1, screen.UNKNOWN, 7), (0, screen.UNKNOWN, screen.UNKNOWN), (1, 3, screen.UNKNOWN)):
            result, log = self.load(ready, model)
            self.assertEqual((result, log.written[screen.LOADED]), (state, state))
            self.assertEqual(log.ran(self.CAUTION), state == screen.UNKNOWN)

    def test_second_load_keeps_the_state(self) -> None:
        log = Log({0x37D5B0: 3}, {0x9001: 5})
        self.assertEqual(screen.load_steps()(log, 0), 5)
        self.assertFalse(log.written)


class MainTests(unittest.TestCase):
    def test_only_a_handled_event_has_a_follow_up(self) -> None:
        for handled in (0, 1, 2):
            log = Log({0x3EDC7C: handled})
            screen.main_steps(0x10, 0x14)(log, 0)
            self.assertEqual(log.ran(("slot", screen.FOLLOW_UP)), handled == 1)
            self.assertEqual(log.steps[-1], (0x3EBF38, 0, 0x10, 0x14))


class BindTests(unittest.TestCase):
    def test_news_goes_only_to_a_parent_that_takes_it(self) -> None:
        parent = "_ZNK2ux6wgtsys6Widget9getParentEv"
        for answers, told in (({}, False), ({parent: 1}, False), ({parent: 1, ("slot", 0x50): 2}, False),
                              ({parent: 1, ("slot", 0x50): 2, ("slot", 0x110): 1}, True)):
            log = Log(answers)
            screen.bind_steps(3, 0x20)(log, 0)
            self.assertEqual(log.ran(("slot", 0x128)), told)
            self.assertTrue(log.ran("_ZN9ParamListD1Ev"))


if __name__ == "__main__":
    unittest.main()
