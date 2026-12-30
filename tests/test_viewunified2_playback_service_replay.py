"""Offline tests for the playback contracts that use the caution service."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_playback_service_replay as playback


class Log:
    """Stands in for the recorder: answers by routine and keeps the order of the steps."""

    def __init__(self, answers: dict[Any, Any], mark: int = 0) -> None:
        self.answers, self.steps = answers, []
        self.machine = SimpleNamespace(uc=SimpleNamespace(mem_read=lambda _address, _size: bytes((mark,))))

    def call(self, target: Any, *args: Any) -> Any:
        self.steps.append((target, *args))
        return self.answers.get(target, 0)

    def out(self, *_step: Any, start: int = 0) -> Any:
        return self.answers.get("setting", (0, start))

    def byte(self, offset: int, value: int) -> None:
        self.steps.append(("byte", offset, value))


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in playback.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class ProtectTests(unittest.TestCase):
    def message(self, answers: dict[Any, Any]) -> tuple[Any, ...]:
        log = Log(answers)
        playback.protect_steps()(log, 0)
        return log.steps[-1]

    def test_each_obstacle_has_its_message(self) -> None:
        for answers, message in (({0x2F4248: 1}, 0xA45), ({0x2F4030: 1}, 0x249), ({"setting": (1, 0x50123)}, 0x123),
                                 ({0x2F419A: 1}, 0x10C2), ({}, 0xA45)):
            self.assertEqual(self.message(answers), (playback.CAUTION, message, 1, 1))

    def test_a_possible_protection_is_requested(self) -> None:
        self.assertEqual(self.message({0x2F4152: 1})[0], playback.VIEW_REQUEST)


class CalendarTests(unittest.TestCase):
    def test_a_list_is_taken_once(self) -> None:
        for mark, steps in ((0, 3), (1, 0)):
            log = Log({}, mark)
            playback.content_steps(5)(log, 0)
            self.assertEqual(len(log.steps), steps)


if __name__ == "__main__":
    unittest.main()
