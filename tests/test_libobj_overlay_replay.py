"""Offline tests for the overlay line and caution resource contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_overlay_replay as overlay
from tools.research import libobj_widget_replay as first

DRAWER, STATES, ROWS, LAYERS = 0x100, 0x200, 0x300, 4


class Log:
    """Stands in for the recorder: a line drawer with four layers, of which ``visible`` are shown."""

    def __init__(self, visible: tuple[int, ...] = (), mode: int = 3) -> None:
        self.visible, self.steps = visible, []
        self.memory = {DRAWER + 0x0C: STATES, DRAWER + 0x10: mode, DRAWER + 0x18: ROWS, DRAWER + 0x20: LAYERS}
        self.machine = SimpleNamespace(get=lambda at: self.memory.get(at, 0), put=self.memory.__setitem__)

    def call(self, _target: str, layer: int) -> int:
        return int(layer in self.visible)

    def slot(self, _item: int, offset: int, *args: Any) -> int:
        self.steps.append((offset, *args))
        return 0


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in overlay.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class LineTests(unittest.TestCase):
    def draw(self, log: Log, on: int) -> Log:
        overlay.line_steps(1, 1, on, 10, 20, 30, 40)(log, DRAWER)
        return log

    def test_a_visible_layer_above_holds_the_line_back(self) -> None:
        for visible, mode, held in (((), 3, 0), ((0, 1), 3, 0), ((3,), 3, 1), ((), 2, 1)):
            log = self.draw(Log(visible, mode), 1)
            self.assertEqual(log.memory.get(ROWS + overlay.ROW + 4, 0), held)
            self.assertEqual(log.steps, [] if held else [(0x20, 1, 10, 20, 30, 40), (0x1C, 1, 1)])

    def test_switching_off_frees_the_line(self) -> None:
        log = self.draw(Log((3,)), 0)
        self.assertEqual([log.memory[ROWS + overlay.ROW + at] for at in (0, 4, 8)], [0, 0, overlay.HIDDEN])


if __name__ == "__main__":
    unittest.main()
