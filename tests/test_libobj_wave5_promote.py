"""Unit tests for E2400002 Wave 5 libObj.so functions/exports live vtable + Tarjan SCC promotion."""
from __future__ import annotations

import unittest
from pathlib import Path

from tools.research import libmpr_image as img_scan
from tools.research import libmpr_qemu_ipc_trace as ipc_mod
from tools.research import libmpr_vtable_cfg_promote as vprom
from tools.research import libobj_dashboard as dashboard
from tools.research import libobj_wave5_promote as w5
from tools.research import render_libobj_status as renderer

ROOT = Path(__file__).resolve().parents[1]
MAP_DIR = ROOT / "docs" / "libobj-map"
SHARDS_DIR = MAP_DIR / "shards"


class TestLibobjWave5Promote(unittest.TestCase):
    def test_verify_wave5_ledger_and_hashes(self) -> None:
        res = w5.verify_wave5_ledger(MAP_DIR, SHARDS_DIR)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["parts"], 5)
        self.assertEqual(res["total_rows"], 53285)
        self.assertEqual(res["states"]["S"], 50909)
        self.assertEqual(res["proof_classes"]["LIVE_VTABLE_OBJ_REPLAY"], 38519)
        self.assertEqual(res["proof_classes"]["REC_DAG_CLOSED_OBJ"], 12390)
        self.assertEqual(res["proof_classes"]["LIVE_VTABLE_OBJ_PARTIAL"], 835)
        self.assertEqual(res["proof_classes"]["STATIC_CFG_LOCATED"], 1541)

    def test_classifier_fail_closed_invariants(self) -> None:
        # Must reject U, V, S, hit_unbound, and POSIX_IO_BLOCKED_PLT unconditionally
        for bad_outs in ("RRRURRRRRRRRRRRR", "RRRVRRRRRRRRRRRR", "RRRSRRRRRRRRRRRR"):
            st, pcls = w5.classify_libobj_wave5(0x1000, bad_outs, False, False, {0x1000})
            self.assertEqual((st, pcls), ("L", "STATIC_CFG_LOCATED"))
        self.assertEqual(
            w5.classify_libobj_wave5(0x1000, "RRRRRRRRRRRRRRRR", False, True, {0x1000}),
            ("L", "STATIC_CFG_LOCATED"),
        )
        self.assertEqual(
            w5.classify_libobj_wave5(0x1000, "RRRRRRRRRRRRRRRR", False, False, {0x1000}, has_blocked_plt=True),
            ("L", "STATIC_CFG_LOCATED"),
        )
        # Must reject NULL-guard-only baselines (indices 0..2 only) for LIVE_VTABLE_OBJ_REPLAY
        self.assertEqual(
            w5.classify_libobj_wave5(0x1000, "RRRFFFFFFFFFFFFF", False, False, set()),
            ("D", "LIVE_VTABLE_OBJ_PARTIAL"),
        )
        # Accepts genuine nontrivial live replay (clean >= 3, nontrivial_r >= 2)
        self.assertEqual(
            w5.classify_libobj_wave5(0x1000, "RFFRRFFFFFFFFFFF", False, False, set()),
            ("S", "LIVE_VTABLE_OBJ_REPLAY"),
        )
        # Accepts Tarjan SCC closure when not blocked
        self.assertEqual(
            w5.classify_libobj_wave5(0x1000, "FFFFFFFFFFFFFFFF", False, False, {0x1000}),
            ("S", "REC_DAG_CLOSED_OBJ"),
        )

    def test_dashboard_and_svg_parity(self) -> None:
        summary = dashboard.compute_summary(MAP_DIR)
        self.assertGreaterEqual(summary["metrics"]["exports"]["maturity_pct"], 93.8)
        self.assertGreaterEqual(summary["metrics"]["functions"]["maturity_pct"], 92.8)
        self.assertEqual(summary["metrics"]["functions"]["states"].get("UNMAPPED", 0), 0)
        self.assertEqual(renderer.main(["--check"]), 0)

    def test_live_unicorn_spot_replays(self) -> None:
        try:
            fw_dev = ipc_mod.resolve_firmware_root(ROOT) / "0700_part_image" / "dev"
            snap_dir = vprom.resolve_snapshot_dir(None)
        except Exception as exc:
            self.skipTest(f"local firmware/snapshot unavailable in CI: {exc}")
        obj_path = fw_dev / "nflasha15_unpacked" / "lib" / "libObj.so"
        if not obj_path.is_file() or not (snap_dir / "im_maps.txt").is_file():
            self.skipTest("local libObj.so or im_snapshot unavailable in CI")

        obj_data = obj_path.read_bytes()
        secs = img_scan.parse_sections(obj_data)
        ia_ctors = img_scan.scan_init_array(obj_data, secs)
        mach = w5.LiveSnapshotMachineLibObj(fw_dev, snap_dir, ia_ctors)
        self.assertEqual(mach.warmup_status["libobj_init_array_ok"], 269)
        self.assertEqual(mach.warmup_status["libobj_init_array_failed"], 0)
        self.assertEqual(mach.warmup_status["libobj_widget_layouter_sys_init_ok"], 1)

        # Re-replay verified SPEC_READY LIVE_VTABLE_OBJ_REPLAY targets across shards
        spot_vas = [
            0x003DCCF8,  # O1A DefRootView::ActionCheckerListBase::Initialize
            0x003CF150,  # O1B InputService::setResourceTpSettings
            0x00418E98,  # O1A DefRootView::CheckerBase::~CheckerBase (self-ptr std::list sentinel)
            0x005CB700,  # O1B ux::wgtlay::WidgetLayouter::sys_initialize
        ]
        for va in spot_vas:
            codes = []
            any_unb = False
            for prof in w5.PROFILES_OBJ:
                c, _sv, unb = mach.run_profile_obj(va, prof, mode="T", vtable_va=None)
                codes.append(c)
                any_unb = any_unb or unb
            outs = "".join(codes)
            self.assertFalse(any_unb, f"0x{va:08x}: unexpected unbound hit")
            for bad in ("U", "V", "S"):
                self.assertNotIn(bad, outs, f"0x{va:08x}: forbidden {bad} in {outs}")
            self.assertGreaterEqual(outs.count("R"), 3, f"0x{va:08x}: clean R < 3 in {outs}")
            self.assertGreaterEqual(outs[3:].count("R"), 2, f"0x{va:08x}: nontrivial R < 2 in {outs}")


if __name__ == "__main__":
    unittest.main()
