"""Offline tests for the setting belt, dial and genlock contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_setting_dial_replay as menus


class Log:
    """Stands in for the recorder: answers by the name or address of a routine."""

    def __init__(self, answers: dict[Any, int], output: int = 0) -> None:
        self.answers = answers
        self.machine = SimpleNamespace(uc=SimpleNamespace(mem_read=lambda _at, size: bytes([output] * size)))

    def call(self, target: Any, *_args: Any) -> int:
        return next((value for key, value in self.answers.items() if str(key) in str(target)), 0)


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in menus.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class GenlockTests(unittest.TestCase):
    ALL = {"isMovieMode": 1, "isPCRemoteMode": 1, 0x414BEC: 2, "getInitialStatus": 2, 0x414B28: 2}

    def test_every_condition_is_needed(self) -> None:
        self.assertEqual(menus.genlock_steps()(Log(self.ALL), 0), 1)
        for name in self.ALL:
            self.assertEqual(menus.genlock_steps()(Log({**self.ALL, name: 0}), 0), 0)

    def test_what_forbids_it(self) -> None:
        for blocked in (Log({**self.ALL, 0x41167C: 1}), Log({**self.ALL, 0x414EFC: 1}), Log(self.ALL, output=1)):
            self.assertEqual(menus.genlock_steps()(blocked, 0), 0)


class DialTests(unittest.TestCase):
    def test_iso_and_effects_have_their_own_images(self) -> None:
        for marks, wanted in ((b"\0\0", 0x14), (b"\1\0", 0x18), (b"\0\1", 0x15), (b"\1\1", 0x18)):
            log = SimpleNamespace(machine=SimpleNamespace(uc=SimpleNamespace(mem_read=lambda _at, _size, marks=marks: marks)))
            self.assertEqual(menus.image_property(log, 0), wanted)

    def test_signed_numbers(self) -> None:
        self.assertEqual([menus.signed(value) for value in (5, 0xFFFFFFFF)], [5, -1])


if __name__ == "__main__":
    unittest.main()
