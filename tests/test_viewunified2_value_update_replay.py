"""Offline tests for the time counter, ISO and focus position contracts."""
from __future__ import annotations

import struct
from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_widget_replay as first
from tools.research import viewunified2_value_update_replay as values


class Log:
    """Stands in for the recorder: answers from a list and keeps the order of the steps."""

    def __init__(self, *answers: Any, byte: int = 0) -> None:
        self.answers, self.steps = list(answers), []
        self.machine = SimpleNamespace(uc=SimpleNamespace(mem_read=lambda _address, _size: bytes((byte,))),
                                       get=lambda address: address)

    def word(self, offset: int, value: int) -> None:
        self.steps.append(("word", offset, value))

    def take(self, *step: Any) -> Any:
        self.steps.append(step)
        return self.answers.pop(0) if self.answers else 0

    call = slot = take

    def out(self, *step: Any, start: int = 0) -> Any:
        return self.take(*step)

    def room(self, index: int) -> int:
        return index


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in values.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class CounterTests(unittest.TestCase):
    def texts(self, kind: int, byte: int = 0) -> list[bytes]:
        log = Log(byte=byte)
        values.counter_steps(kind)(log, 0)
        return [step[3].rstrip(b"\0") for step in log.steps if len(step) == 4]

    def test_each_format_has_its_numbers(self) -> None:
        for kind, count, last in ((0, 24, b"23"), (1, 60, b"59"), (3, 30, b"29"), (4, 25, b"24"), (5, 6, b"20"),
                                  (6, 256, b"FF"), (7, 10, b"9"), (8, 100, b"99"), (9, 25, b"24")):
            texts = self.texts(kind)
            self.assertEqual((len(texts), texts[-1]), (count, last))

    def test_sixty_numbers_can_start_at_one(self) -> None:
        self.assertEqual(self.texts(1, byte=1)[::59], [b"1", b"60"])
        self.assertEqual(self.texts(0, byte=1)[0], b"00")


class IsoTests(unittest.TestCase):
    def test_a_missing_value_is_not_stored(self) -> None:
        for found, writes in ((0, 0), (1, 1)):
            log = Log(5, (found, 100))
            values.iso_steps()(log, 0)
            self.assertEqual([step[1:] for step in log.steps[2:]], [(0x1071BE3, struct.pack("<I", 100))] * writes)


class FocusTests(unittest.TestCase):
    def test_a_recall_stops_the_request_and_the_setting_adds_the_reset(self) -> None:
        for answers, steps in (((1,), 1), ((0, 0, 0, 0), 4), ((0, 0, 0, 1), 7)):
            log = Log(*answers)
            values.coordinate_steps(1, 2)(log, 0)
            self.assertEqual(len(log.steps), steps)


class SettingTests(unittest.TestCase):
    def test_a_setting_without_a_value_is_not_invalid(self) -> None:
        self.assertEqual(values.invalid_steps()(Log((0, 7), 1), 0), 0)
        self.assertEqual(values.invalid_steps()(Log((1, 7), 1), 0), 1)


if __name__ == "__main__":
    unittest.main()
