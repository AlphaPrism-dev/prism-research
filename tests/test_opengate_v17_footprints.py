"""Overlap checks between Open Gate 7M3 / LiveView Desqueeze 7M3 and the other ILCE-7M3 4.04 mods.

The im.elf hook ranges are always checked. The Open Gate av-cam ranges come from the Kit 2 v17 header
(env OG_KIT_HEADER); those checks skip when it is absent.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

from tools.research import opengate_7m3_plan as plan
from tools.research import opengate_v17_footprints as fp

KIT_HEADER = Path(os.environ.get(
    "OG_KIT_HEADER", "/tmp/a7iii-open-gate-test/windows/tools/camera_tests/K2_open_gate/helper/m3og_design.h"))


class TestFootprints(unittest.TestCase):
    def test_desqueeze_hooks_do_not_overlap(self):
        self.assertEqual(fp.collisions(fp.DESQUEEZE), [])
        self.assertFalse(fp.DESQUEEZE[0].overlaps(fp.DESQUEEZE[1]))

    def test_overlap_logic(self):
        a = fp.Range("x", "pa", 0x100, 0x10, "", "")
        self.assertTrue(a.overlaps(fp.Range("y", "pa", 0x10F, 1, "", "")))
        self.assertFalse(a.overlaps(fp.Range("y", "pa", 0x110, 1, "", "")))
        self.assertFalse(a.overlaps(fp.Range("y", "imelf", 0x100, 0x10, "", "")))


@unittest.skipUnless(KIT_HEADER.is_file(), "Kit 2 v17 header not present")
class TestOpenGateFootprints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = plan.build_plan(plan.parse_header(KIT_HEADER.read_text(encoding="ascii")), {})

    def owners(self, mode: str) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for mine, other in fp.collisions(fp.opengate_ranges(self.plan["modes"][mode])):
            out.setdefault(other.owner, set()).add(mine.what)
        return out

    def test_mode_a_and_c_touch_no_other_mod(self):
        self.assertEqual(self.owners("A"), {})
        self.assertEqual(self.owners("C"), {})

    def test_mode_b_overlaps_cine422_encoder_tables_only(self):
        self.assertEqual(self.owners("B"), {"Cine422": {"enc_avc_rows_a", "enc_ch_rows_a"}})

    def test_mode_b_qemu_r3_sites_touch_no_other_mod(self):
        """QEMU round-3 Mode B sites (B-A6 APL rows, B-A9 strip imm, B-A10 T180 heights) as listed in the plan tool."""
        rng = []
        for _sid, name, va, kind, _f in plan.QEMU_R3_B:
            start, n = (va - 2, 4) if kind == "imm" else (va, 4 if kind == "wh" else 2)
            rng.append(fp.Range("OpenGate7M3", "pa", start - plan.PHYS_DELTA, n, name, "qemu-r3"))
        self.assertEqual(len(rng), 5)
        self.assertEqual(fp.collisions(rng), [])
        self.assertEqual(fp.collisions(rng, fp.DESQUEEZE), [])

    def test_desqueeze_and_opengate_are_disjoint(self):
        for m in "ABC":
            self.assertEqual(fp.collisions(fp.opengate_ranges(self.plan["modes"][m]), fp.DESQUEEZE), [])


if __name__ == "__main__":
    unittest.main()
