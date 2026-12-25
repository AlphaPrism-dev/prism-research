"""Offline tests for the cached image, menu loading and destructor contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_cache_menu_replay as caches
from tools.research import libobj_widget_replay as first


class Log:
    """Stands in for the recorder: keeps fields and the order of the steps."""

    def __init__(self, fields: dict[int, int] | None = None, answer: int = 0) -> None:
        self.fields, self.answer, self.steps = fields or {}, answer, []
        self.machine = SimpleNamespace(get=lambda _address: 0)

    def get(self, offset: int) -> int:
        return self.fields.get(offset, 0)

    def word(self, offset: int, value: int) -> None:
        self.fields[offset] = value

    def call(self, target: Any, *args: Any) -> int:
        self.steps.append((target, *args))
        return self.answer

    def slot(self, item: int, offset: int, *args: Any) -> int:
        return self.call(("slot", offset), item, *args)

    def new(self, _size: int, constructor: str, *args: Any) -> int:
        self.call(constructor, *args)
        return 77


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in caches.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class CacheTests(unittest.TestCase):
    def test_a_new_message_replaces_the_old_one(self) -> None:
        log = Log({caches.MESSAGE: 5})
        caches.take_message(6)(log, 0)
        self.assertEqual([step[0] for step in log.steps[:3]], [caches.MESSAGE_END, "_ZdlPv", caches.MESSAGE_COPY])
        self.assertEqual(log.get(caches.MESSAGE), 77)

    def test_no_message_changes_nothing(self) -> None:
        log = Log({caches.MESSAGE: 5})
        caches.take_message(0)(log, 0)
        self.assertEqual((log.steps, log.get(caches.MESSAGE)), ([], 5))

    def test_owned_objects_are_released_and_cleared(self) -> None:
        log = Log({0x758: 9})
        self.assertEqual(caches.end_calendar()(log, 0x1000), 0x1000)
        self.assertEqual(log.steps[0], (("slot", 0x08), 9))
        self.assertEqual(log.get(0x758), 0)


class MenuTests(unittest.TestCase):
    def test_an_old_menu_is_dropped_first(self) -> None:
        for answer, steps in ((0, 4), (1, 6)):
            log = Log(answer=answer)
            caches.load_menu(5, 0)(log, 0)
            self.assertEqual(len(log.steps), steps)
        self.assertEqual(caches.load_menu(0, 0)(Log(), 0), 0)


if __name__ == "__main__":
    unittest.main()
