"""Unit and live-Unicorn verification tests for #uxcscn Phase-3 (E3500005)."""
from __future__ import annotations

from pathlib import Path
import unittest

from tools.research import uxcscn_dashboard as dashboard
from tools.research import uxcscn_phase1_verify as p1
from tools.research import uxcscn_phase3_verify as p3

ROOT = Path(__file__).resolve().parents[1]
MAP_DIR = ROOT / "docs" / "uxcscn-map"


class TestUxcscnPhase3(unittest.TestCase):
    def test_x1a_shard_and_dashboard_consistency(self) -> None:
        denominators = dashboard.load_denominators(MAP_DIR)
        shards = dashboard.load_shards(MAP_DIR)
        dashboard.validate(denominators, shards)
        score = dashboard.compute(denominators, shards)
        x1a = score["shards"]["X1A_container_header_parser"]
        self.assertEqual(x1a["states"]["UNMAPPED"], 0)
        self.assertEqual(x1a["states"]["LOCATED"], 0)
        self.assertEqual(x1a["states"]["SPEC_READY"], 5)
        self.assertEqual(x1a["states"]["DECOMPILED"], 7)
        self.assertGreaterEqual(round(score["overall"]["maturity"], 6), 0.988333)

    def test_x1a_final8_live_unicorn_audit(self) -> None:
        try:
            fw = p1.resolve_nflasha15_root(ROOT)
            libobj = fw / "lib" / "libObj.so"
            viewu2 = fw / "lib" / "viewUnified2.so"
            if not (libobj.is_file() and viewu2.is_file()):
                self.skipTest("unpacked ILCE-6400 2.00 firmware not available")
        except Exception:
            self.skipTest("unpacked ILCE-6400 2.00 firmware not available")

        lo = p3.PosixElfRunner(libobj, p3.LIBOBJ_SHA256)
        vu = p3.PosixElfRunner(viewu2, p3.VIEWUNIFIED2_SHA256)
        audit = p3.verify_x1a_final8(lo, vu)
        self.assertEqual(audit["promoted_spec_ready"], ["uxc.libobj.layout_converter_get_widget"])
        self.assertEqual(len(audit["retained_decompiled"]), 7)
        gw = audit["layout_converter_get_widget"]
        self.assertEqual((gw["pre_group_err"], gw["post_group_err"]), (2, 3))
        self.assertEqual((gw["pre_ret"], gw["post_ret"]), (0, 0))
        walls = audit["hard_runtime_walls"]
        self.assertEqual(walls["layouter_open_layout"]["valid_wall_va"], "0x005f1504")
        self.assertEqual(walls["layouter_switch"]["valid_wall_va"], "0x005f1504")
        self.assertEqual(walls["layouter_open"]["valid_wall_va"], "0x005f1504")
        self.assertEqual(walls["view_setting_menu_instance"]["external_dso_symbol"], "_ZN8ViewBaseC2EP11ViewManager")
        self.assertEqual(walls["view_setting_menu_action1"]["external_dso_symbol"], "_ZN8ViewBase9getWidgetEj")


if __name__ == "__main__":
    unittest.main()
