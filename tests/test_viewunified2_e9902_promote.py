"""Tests for E3700001 Wave 5 viewUnified2.so LiveSnapshotMachine + REC_DAG_CLOSED promotion."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libmpr_image as img_scan  # noqa: E402
from tools.research import libmpr_vtable_cfg_promote as vprom  # noqa: E402
from tools.research import render_viewunified2_status as vu_renderer  # noqa: E402
from tools.research import viewunified2_dashboard as vu_dashboard  # noqa: E402
from tools.research import viewunified2_e9902_promote as e9902  # noqa: E402


class SyntheticClassifyTests(unittest.TestCase):
    def test_fail_closed_rejections_and_promotions(self) -> None:
        # NULL-guard-only baselines (indices 0..2 only) MUST NOT promote!
        self.assertEqual(e9902.classify_vu2_target(0x1000, "RRRFFFFFFF", False, False, set()), ("D", "NONE"))
        # Any U / V / S / hit_unbound / POSIX_IO_BLOCKED_PLT MUST reject even if in rec_dag_closed_vas!
        for bad in ("RRRRRRRRRU", "RRRRRRRRRV", "RRRRRRRRRS"):
            self.assertEqual(e9902.classify_vu2_target(0x1000, bad, False, False, {0x1000}), ("D", "NONE"))
        self.assertEqual(e9902.classify_vu2_target(0x1000, "RRRRRRRRRR", False, True, {0x1000}), ("D", "NONE"))
        self.assertEqual(
            e9902.classify_vu2_target(0x1000, "RRRRRRRRRR", False, False, {0x1000}, has_blocked_plt=True),
            ("D", "NONE"),
        )
        # Valid LIVE_VTABLE_REPLAY (clean >= 3, nontrivial_r >= 2)
        self.assertEqual(
            e9902.classify_vu2_target(0x1000, "FRFRRFFFFF", False, False, set()),
            ("S", "LIVE_VTABLE_REPLAY"),
        )
        # Valid REC_DAG_CLOSED when live replay did not reach >= 3 R
        self.assertEqual(
            e9902.classify_vu2_target(0x1000, "FFFFFFFFFF", False, False, {0x1000}),
            ("S", "REC_DAG_CLOSED"),
        )


class CommittedE9902OfflineTests(unittest.TestCase):
    def test_committed_e9902_ledgers_shards_dashboard_and_svg(self) -> None:
        map_dir = ROOT / "docs" / "viewunified2-map"
        summary = e9902.check_e9902_artifacts(map_dir)
        self.assertGreater(summary["ledger_rows"], 10000)
        self.assertGreater(summary["overall_pct"], 90.0)
        self.assertGreater(summary["exports_pct"], 85.0)
        self.assertGreater(summary["functions_pct"], 85.0)

        # Dashboard and SVG check
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            self.assertEqual(vu_dashboard.main(["--check", "--out", str(map_dir)]), 0)
        self.assertEqual(vu_renderer.main(["--check"]), 0)

        # Ensure all ledger parts are < 1.4 MiB and LF-only
        idx, _rows = e9902.read_e9902_ledger(map_dir)
        for part in idx["parts"]:
            p = map_dir / part["file"]
            blob = p.read_bytes()
            self.assertLessEqual(len(blob), e9902.MAX_PART_BYTES)
            self.assertNotIn(b"\r\n", blob)
            self.assertFalse(blob.startswith(b"\xef\xbb\xbf"))


class LiveUnicornE9902SpotTests(unittest.TestCase):
    def test_live_unicorn_spot_check_e9902_rows(self) -> None:
        try:
            fw_dev = e9902.resolve_fw_dev_dir()
            snap = vprom.resolve_snapshot_dir()
        except FileNotFoundError:
            self.skipTest("viewUnified2.so or im_snapshot not present on host")
        vu_path = fw_dev / "nflasha15_unpacked" / "lib" / "viewUnified2.so"
        obj_path = fw_dev / "nflasha15_unpacked" / "lib" / "libObj.so"
        vu_raw = vu_path.read_bytes()
        self.assertEqual(hashlib.sha256(vu_raw).hexdigest(), e9902.VU_SHA256)
        obj_raw = obj_path.read_bytes()
        vu_secs = img_scan.parse_sections(vu_raw)
        vu_ctors = img_scan.scan_init_array(vu_raw, vu_secs)
        obj_ctors = img_scan.scan_init_array(obj_raw, img_scan.parse_sections(obj_raw))

        mach = e9902.ViewUnified2LiveMachine(fw_dev, snap, obj_ctors, vu_ctors)
        self.assertEqual(mach.warmup_status["libobj_init_array_ok"], 269)
        self.assertEqual(mach.warmup_status["libobj_subsystem_inits_ok"], 5)
        self.assertGreaterEqual(mach.warmup_status["vu2_init_array_ok"], 1427)

        map_dir = ROOT / "docs" / "viewunified2-map"
        _idx, rows = e9902.read_e9902_ledger(map_dir)
        live_rows = [r for r in rows if r[2] == "LIVE_VTABLE_REPLAY"]
        self.assertGreater(len(live_rows), 1000)

        exps, _ = img_scan.parse_dynsym(vu_raw, vu_secs)
        exp_by_va = {s.value & ~1: s.name for s in exps}
        text_s, text_e = vu_secs[".text"].addr, vu_secs[".text"].addr + vu_secs[".text"].size
        m2vt, c2vt, _ = e9902.scan_vu2_vtables(vu_path, vu_raw, text_s, text_e, exp_by_va)

        step = max(1, len(live_rows) // 12)
        checked = 0
        for row in live_rows[::step][:12]:
            va = int(row[0], 16)
            mode = row[5]
            exp_outs = row[6]
            vt_va = m2vt.get(va)
            if vt_va is None and va in exp_by_va:
                from tools.research import libmpr_symbolic_dag as dag
                cls = dag.parse_cpp_class_name(exp_by_va[va])
                if cls:
                    vt_va = c2vt.get(cls)
            codes = []
            for prof in e9902.PROFILES_VU2:
                c, _sv, unb = mach.run_profile(va, prof, mode=mode, vtable_va=vt_va)
                self.assertFalse(unb, f"unbound hit on 0x{va:08x}")
                codes.append(c)
            outs = "".join(codes)
            self.assertEqual(outs, exp_outs, f"outcome mismatch on 0x{va:08x}")
            self.assertNotIn("U", outs)
            self.assertNotIn("V", outs)
            self.assertNotIn("S", outs)
            self.assertGreaterEqual(outs.count("R"), 3)
            self.assertGreaterEqual(outs[3:].count("R"), 2)
            checked += 1
        self.assertEqual(checked, 12)


if __name__ == "__main__":
    unittest.main()
