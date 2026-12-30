"""E1600025: the register page 0xF3030000 and the live-view layer on display channel 51 (D1B).

Static: every direct access av-cam makes to the page, found again from the binary. Replay: the original small
access functions, and the original layer code from its settings to the channel registers. Live values come from the
full-system QEMU receipt. The binary tests skip without Unicorn, Capstone or the extracted ILCE-6400 2.00 tree.
"""
from __future__ import annotations

import hashlib
import json
import unittest
from collections import Counter
from pathlib import Path

from tests import idtdmm_d1b_page as page

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = json.loads((ROOT / "docs/idtdmm-map/e1600025-live-d1b-registers.json").read_text(encoding="utf-8"))
SHARD = ROOT / "docs/idtdmm-map/shards/D1B_idt_mode_geometry.json"
REGS = {int(k, 16): v for k, v in RECEIPT["registers"].items()}
CLASSES = {"write-only": 53, "read-only": 28, "read-back": 20, "interrupt-cause": 7}
DRIVER = ((0x63778E10, 0x63778F64), (0x637791C8, 0x63779350))   # one register each, address loaded first
BULK_CLEAR, INDEX_WRITE, INDEX_READ = 0x637792E8, 0x63778E08, 0x63779300
GEOMETRY, PUT_BUFFER, PUT_LINES, PORT = 0x63D76C10, 0x63D76A48, 0x63D76A74, 57
CH51 = 0xF3441200


def _expand(runs):
    return {a for lo, hi in runs for a in range(int(lo, 16), int(hi, 16) + 4, 4)}


class ReceiptTests(unittest.TestCase):
    def test_shard_items(self):
        items = {i["id"]: i for i in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}
        for name in ("rcraw-page", "vph-ch51-buffers"):
            self.assertEqual(items[name]["state"], "SPEC_READY", name)
            self.assertIn("E1600025", items[name]["evidence"], name)

    def test_live_accesses_never_contradict_the_code(self):
        self.assertEqual(Counter(r["class"] for r in REGS.values()), CLASSES)
        self.assertEqual(sum(bool(r["live"]) for r in REGS.values()), 62)
        for offset, row in REGS.items():
            self.assertLessEqual(set(row["live"]), set(row["code"]), hex(offset))
        live = RECEIPT["live_only"]
        self.assertEqual(_expand(live["bulk_clear"]), set(range(0x1000, 0x1800, 4)))
        self.assertLess({int(x, 16) for x in live["indexed_reader"]}, set(range(0x1000, 0x1800, 4)))
        self.assertLess(_expand(live["indexed_writer"]) | _expand(live["memcpy"]), set(range(0x1000, 0x1800, 4)))

    def test_every_layer_fits_its_memory(self):
        for row in RECEIPT["channel51"]["layers"]:
            self.assertLessEqual(row["stride"] * row["lines"], int(row["grant"], 16))


class FirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import capstone  # noqa: F401
            import unicorn  # noqa: F401
        except ImportError as exc:
            raise unittest.SkipTest(str(exc))
        cls.img = page.load()
        if cls.img is None:
            raise unittest.SkipTest("Local extracted ILCE-6400 2.00 firmware not present")
        if hashlib.sha256(cls.img).hexdigest() != page.AVCAM_SHA256:
            raise unittest.SkipTest("av-cam.bin is not ILCE-6400 2.00")
        cls.map = page.access_map(cls.img)
        cls.leaf = page.Leaf(cls.img)

    def test_direct_accesses_match_the_record(self):
        self.assertEqual({a - page.PAGE_LO: "".join(d) for a, d in self.map.items()}, {a: r["code"] for a, r in REGS.items()})

    def test_driver_functions_touch_only_their_register(self):
        sites = [s for s in page.literal_sites(self.img) if any(lo <= s[0] < hi for lo, hi in DRIVER)]
        checked = 0
        for at, _reg, _value in sites:
            if at in (BULK_CLEAR + 2, INDEX_READ):
                continue
            end = next(a for a in range(at, at + 0x20, 2) if self.img[a - page.BASE:a - page.BASE + 2] == b"\x70\x47")   # bx lr
            want = {(d, a) for a, dirs in self.map.items() for d, pcs in dirs.items() for pc in pcs if at < pc < end}
            self.assertTrue(want, hex(at))
            self.leaf.call(at, 1)
            self.assertEqual({(d, a) for d, a, _ in self.leaf.log}, want, hex(at))
            checked += 1
        self.assertEqual(checked, 56)

    def test_clear_and_indexed_access_cover_the_upper_block(self):
        block = 0xF3031000
        self.leaf.call(BULK_CLEAR)
        self.assertEqual(self.leaf.log, [("W", block + 4 * i, 0) for i in range(512)])
        for index in (0x2E, 0x60, 0x181):
            self.leaf.call(INDEX_WRITE, index, 0xA5A50000 + index)
            self.assertEqual(self.leaf.log, [("W", block + 4 * index, 0xA5A50000 + index)])
            self.assertEqual(self.leaf.call(INDEX_READ, index), 0xA5A50000 + index)
            self.assertEqual(self.leaf.log, [("R", block + 4 * index, 0xA5A50000 + index)])

    def test_layer_registers_match_the_live_run(self):
        for row in RECEIPT["channel51"]["layers"]:
            base, lines = int(row["base"], 16), row["lines"]
            settings, layer = page.SCRATCH, page.SCRATCH + 0x100
            size = lines << 16
            self.leaf.poke(settings, 1, base, size | row["stride"], 0, size | row["width"], 1, 1)
            self.leaf.poke(layer, *[0] * 12)
            self.leaf.uc.mem_write(CH51, bytes(0x80))
            self.leaf.call(GEOMETRY, settings, layer)
            self.assertEqual(self.leaf.peek(layer, 10), [0, 0, 0, 0, base, 0x400, 0x400, 0x80, lines, 0])
            writes = []
            for fn in (PUT_BUFFER, PUT_LINES):
                self.assertEqual(self.leaf.call(fn, layer, PORT), 0)
                writes += [(a - CH51, v) for d, a, v in self.leaf.log if d == "W"]
            clear = [(o, 0) for o in range(0x28, 0x48, 4)] + [(o, 0) for o in range(0x50, 0x60, 4)]
            self.assertEqual(writes, [(0x0C, 0), (0x24, 0x400), (0x20, base), (0x00, 2)] + clear
                             + [(0x28, 0x80), (0x2C, lines - 1)] + [(o, 0) for o in range(0x30, 0x48, 4)])

    def test_offsets_and_wide_pixels_change_the_start_and_gap(self):
        settings, layer = page.SCRATCH, page.SCRATCH + 0x100
        # 2 bytes per pixel, start at pixel (16, 2): the start is rounded down to 64 pixels.
        self.leaf.poke(settings, 2, 0x20000000, 570 << 16 | 0x480, 2 << 16 | 16, 570 << 16 | 0x400, 1, 1)
        self.leaf.poke(layer, *[0] * 12)
        self.leaf.call(GEOMETRY, settings, layer)
        self.assertEqual(self.leaf.peek(layer, 9), [16, 32, 48, 0, 0x20000000 + 2 * 0x480 * 2, 0x440, 0x880, 0x80, 570])


if __name__ == "__main__":
    unittest.main()
