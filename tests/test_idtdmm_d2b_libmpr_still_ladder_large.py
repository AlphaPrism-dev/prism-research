"""E1600023: 10 D2B units libmpr.so picks for stills of up to 0x1300000 to 0x1e00000 bytes.

The still-playback reader turns a picture's size into a DMM unit at 0x8e79f4 and requests it with mode 0x11. This test
runs that function at both ends of each unit's size range, and the original ``dmm.ko`` grants every unit at least the
largest size it is chosen for. The grants equal the ones logged live in QEMU. Shared code: ``tests/idtdmm_libmpr_still_ladder.py``.

Replay checks skip without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests import idtdmm_libmpr_still_ladder as ladder
from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d

RECORD = "E1600023"
SHARD = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
UNITS = (0x1FC, 0x1FD, 0x1FE, 0x1FF, 0x2E3, 0x2E4, 0x2E5, 0x2E6, 0x2E7, 0x2E8)


class TestShard(unittest.TestCase):
    def test_promoted_units(self) -> None:
        items = {int(x["unit"], 16): x for x in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}
        for unit in UNITS:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))

    def test_live_rows(self) -> None:
        """Each picture's size lies in its unit's step, and the unit granted live covers it."""
        rows, steps = ladder.live(), list(ladder.LADDER)
        for unit in UNITS:
            picture, extents, size = rows[unit]
            low = ladder.LADDER[steps[steps.index(unit) - 1]] + 1
            self.assertTrue(low <= picture <= ladder.LADDER[unit], hex(unit))
            self.assertGreaterEqual(extents * size, picture, hex(unit))


class TestLadder(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not s2d.HAVE_RUNTIME:
            raise unittest.SkipTest("Unicorn / pyelftools not installed")
        try:
            import capstone  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Capstone not installed") from None
        if s2d._find_extracted_tar_root() is None:
            raise unittest.SkipTest("Local extracted ILCE-6400 2.00 firmware not present")

    def test_request_path(self) -> None:
        for addr, mnemonic, op_str in ladder.KEYS:
            self.assertEqual(ladder.disassemble(addr), (mnemonic, op_str), hex(addr))

    def test_unit_by_size(self) -> None:
        """Each unit is chosen from one byte above the previous step up to its own step."""
        selector, low = ladder.Selector(), 0
        for unit, high in ladder.LADDER.items():
            if unit in UNITS:
                self.assertEqual((selector.unit(low), selector.unit(high)), (unit, unit), hex(unit))
                self.assertNotEqual(selector.unit(high + 1), unit, hex(unit))
            low = high + 1
        self.assertEqual(selector.unit(low), 0)

    def test_grants_cover_the_sizes(self) -> None:
        for unit in UNITS:
            run = ladder.grant(unit)
            self.assertEqual((run["status"], run["unit"], run["stub_hits"]), (0x8001, unit, []), hex(unit))
            _picture, extents, size = ladder.live()[unit]
            self.assertEqual([got for _pa, got in run["extents"]], [size] * extents, hex(unit))
            self.assertGreaterEqual(run["total"], ladder.LADDER[unit], hex(unit))


if __name__ == "__main__":
    unittest.main()
