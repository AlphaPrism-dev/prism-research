"""Offline tests for the caution, configuration and drop contracts."""
from __future__ import annotations

import struct
from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_service_replay as service
from tools.research import libobj_widget_replay as first


class Log:
    """Stands in for the recorder: answers by routine and keeps the order of the steps."""

    def __init__(self, answers: dict[Any, int], everywhere: int = 0) -> None:
        self.answers, self.everywhere, self.steps = answers, everywhere, []
        self.machine = SimpleNamespace(uc=SimpleNamespace(mem_read=lambda _address, size: struct.pack("<2H", 7, 8)[:size]),
                                       get=lambda address: address, words=lambda _address, count: (0,) * count)

    def call(self, target: Any, *args: Any) -> int:
        self.steps.append((target, *args))
        return self.answers.get(target, 0)

    enter = call

    def slot(self, _item: int, offset: int, *args: Any) -> int:
        return self.call(("slot", offset), *args)

    def flag(self, _offset: int) -> int:
        return self.everywhere

    def room(self, index: int) -> int:
        return index


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in service.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class CautionTests(unittest.TestCase):
    def test_a_view_reports_for_its_surface_or_for_the_camera(self) -> None:
        for everywhere, step in ((0, (0x3FF0C8, 7, 8, 5, 1, 0)), (1, ("_ZN12SvcCautionIF10SetTriggerEttb", 5, 1, 0))):
            log = Log({}, everywhere)
            service.view_caution(5, 0)(log, 0)
            self.assertEqual(log.steps, [step])

    def test_the_empty_message_is_not_reported(self) -> None:
        log = Log({})
        service.view_caution(service.NO_CAUTION, 1)(log, 0)
        self.assertEqual(log.steps, [])


class DropTests(unittest.TestCase):
    def test_a_target_is_told_only_after_it_agreed(self) -> None:
        for agrees in (0, 1):
            log = Log({("slot", 0x9C): agrees})
            self.assertEqual(service.drop_on(0, 0, 3, 4)(log, 0), agrees)
            self.assertEqual(("slot", 0x98) in [step[0] for step in log.steps], bool(agrees))


if __name__ == "__main__":
    unittest.main()
