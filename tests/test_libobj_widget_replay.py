"""Offline tests for the widget contracts."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import struct
import tempfile
from types import SimpleNamespace
import unittest

from tools.research import libobj_widget_replay as widgets

BASE = 0x1000
SPRITE, RECTS, GRAPHICS = BASE + 0x15C, 0x3000, 0x5000


class FakeMemory:
    """A flat memory with only what the rules need."""

    heap = 0x40000000
    graphics = GRAPHICS
    system = 0x6000

    def __init__(self) -> None:
        self.data = bytearray(0x8000)
        self.uc = SimpleNamespace(mem_read=lambda address, size: bytes(self.data[address:address + size]))
        struct.pack_into("<I", self.data, SPRITE + 0x88, RECTS)

    def shadow(self) -> widgets.Shadow:
        return widgets.Shadow(self)  # type: ignore[arg-type]


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in widgets.BATCHES:
            self.assertEqual(widgets.check(batch), len(batch.exports))

    def test_a_changed_ledger_or_shard_is_rejected(self) -> None:
        batch = widgets.BATCHES[0]
        for name in (batch.ledger, "shards/" + widgets.SHARDS[batch.exports[0].shard]):
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                copy = Path(folder)
                (copy / "shards").mkdir()
                for file in (batch.ledger, *("shards/" + shard for shard in widgets.SHARDS.values())):
                    shutil.copy(widgets.MAP_DIR / file, copy / file)
                self.assertEqual(widgets.check(batch, copy), len(batch.exports))
                document = json.loads((copy / name).read_text(encoding="utf-8"))
                row = next(e for e in document["exports"] if e["symbol"] == batch.exports[0].symbol)
                row["size"] += 2
                (copy / name).write_bytes(widgets.base.render(document))
                with self.assertRaises(widgets.ReplayError):
                    widgets.check(batch, copy)


class RuleTests(unittest.TestCase):
    def rect(self, shadow: widgets.Shadow, index: int) -> tuple[float, ...]:
        return struct.unpack("<4f", shadow.read(RECTS + widgets.RECT * index, 16))

    def panel(self, width: float, height: float, edge: tuple[float, float]) -> widgets.Shadow:
        memory = FakeMemory()
        struct.pack_into("<2f", memory.data, BASE + 0x88, width, height)
        shadow = memory.shadow()
        widgets.panel_edges(shadow, BASE, *edge)
        return shadow

    def test_panel_edges_frame_the_middle(self) -> None:
        shadow = self.panel(40.0, 30.0, (2.0, 3.0))
        self.assertEqual([self.rect(shadow, i) for i in range(5)], [
            (2.0, 3.0, 36.0, 24.0), (0.0, 0.0, 40.0, 3.0), (0.0, 27.0, 40.0, 3.0),
            (0.0, 3.0, 2.0, 24.0), (38.0, 3.0, 2.0, 24.0)])

    def test_panel_edges_are_cut_to_the_panel(self) -> None:
        self.assertEqual(self.rect(self.panel(40.0, 30.0, (900.0, 900.0)), 0), (40.0, 30.0, 0.0, 0.0))

    def test_an_unchanged_value_writes_nothing(self) -> None:
        shadow = FakeMemory().shadow()
        widgets.set_pos(shadow, SPRITE, 0, 0.0, 0.0)
        widgets.set_color(shadow, SPRITE, 0, bytes(4))
        self.assertEqual(shadow.changes, {})

    def test_a_visible_change_asks_for_a_redraw(self) -> None:
        memory = FakeMemory()
        memory.data[GRAPHICS + widgets.REDRAW_DONE] = 1
        memory.data[SPRITE + 8] = 2
        shadow = memory.shadow()
        widgets.set_pos(shadow, SPRITE, 0, 1.0, 0.0)
        self.assertEqual(shadow.u8(GRAPHICS + widgets.REDRAW_DONE), 0)

    def test_index_layout_divides_whole_pixels(self) -> None:
        memory = FakeMemory()
        struct.pack_into("<2f", memory.data, BASE + 0x88, 640.0, 480.0)
        shadow = memory.shadow()
        widgets.index_layout(shadow, BASE, 7, 5)
        self.assertEqual((shadow.f32(BASE + 0x324), shadow.f32(BASE + 0x328)), (91.0, 96.0))


if __name__ == "__main__":
    unittest.main()
