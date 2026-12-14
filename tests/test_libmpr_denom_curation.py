"""Tests for E9659 libmpr.so denominator curation and tag consumer Unicorn verification."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libmpr_dashboard as dashboard
from tools.research import libmpr_denom_curation as curation_mod
from tools.research import render_libmpr_status as renderer

MAP_DIR = ROOT / "docs" / "libmpr-map"
CURATION_PATH = MAP_DIR / "curation_e9659.json"
TAG_RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "tag_spec_ready_receipt.json"

try:
    FW_ROOT = curation_mod.resolve_fw_root()
    HAVE_FW = (FW_ROOT / "0700_part_image" / "dev" / "nflasha15_unpacked" / "lib" / "libmpr.so").exists()
except FileNotFoundError:
    FW_ROOT = None
    HAVE_FW = False


class TestTrackedCuration(unittest.TestCase):
    def test_tracked_curation_and_receipt_counts(self) -> None:
        res = curation_mod.check_curation(MAP_DIR, CURATION_PATH)
        self.assertEqual(res["excluded_imports"], 289)
        self.assertEqual(res["excluded_tags"], 88)

        cur = json.loads(CURATION_PATH.read_text(encoding="utf-8"))
        self.assertEqual(cur["e2752_preserved_imports"]["count"], 18)
        self.assertEqual(cur["tag_spec_ready_receipt"]["verified_count"], 411)
        excl_syms = {r["symbol"] for r in cur["excluded_imports"]}
        for sym in cur["e2752_preserved_imports"]["symbols"]:
            self.assertNotIn(sym, excl_syms)

        if TAG_RECEIPT_PATH.exists():
            self.assertEqual(res["verified_spec_ready_tags"], 411)
            rec = json.loads(TAG_RECEIPT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(rec["verified_spec_ready_count"], 411)
            self.assertEqual(len(rec["verified_tags"]), 411)

    def test_dashboard_reports_both_raw_and_curated(self) -> None:
        s = dashboard.compute_summary(MAP_DIR)
        self.assertGreaterEqual(s["overall_pct"], 71.8)
        self.assertEqual(s["metrics"]["imports"]["denominator"], 586)
        self.assertEqual(s["metrics"]["tags"]["denominator"], 998)

        self.assertIsNotNone(s["curation"])
        self.assertEqual(s["curation"]["excluded_imports"], 289)
        self.assertEqual(s["curation"]["excluded_tags"], 88)
        self.assertEqual(s["curation"]["e2752_preserved_imports"], 18)
        self.assertGreaterEqual(s["metrics"]["tags"]["states"]["SPEC_READY"], 411)

        self.assertEqual(s["curated_metrics"]["imports"]["active_denominator"], 297)
        self.assertEqual(s["curated_metrics"]["tags"]["active_denominator"], 910)
        self.assertGreaterEqual(s["curated_overall_pct"], s["overall_pct"])
        self.assertGreaterEqual(s["curated_overall_pct"], 76.0)
        self.assertEqual(renderer.main(["--check"]), 0)


class TestFailClosedCuration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "shards").mkdir()
        (self.tmp / "denominators.json").write_text(
            (MAP_DIR / "denominators.json").read_text(encoding="utf-8"), encoding="utf-8"
        )
        for p in (MAP_DIR / "shards").glob("M*.json"):
            (self.tmp / "shards" / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
        (self.tmp / "curation_e9659.json").write_text(
            CURATION_PATH.read_text(encoding="utf-8"), encoding="utf-8"
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp)

    def test_rejects_image_sha256_mismatch(self) -> None:
        cur = json.loads((self.tmp / "curation_e9659.json").read_text(encoding="utf-8"))
        cur["image_sha256"] = "0" * 64
        (self.tmp / "curation_e9659.json").write_text(json.dumps(cur), encoding="utf-8")
        with self.assertRaises(dashboard.DashboardError):
            dashboard.compute_summary(self.tmp)

    def test_rejects_excluding_e2752_import(self) -> None:
        cur = json.loads((self.tmp / "curation_e9659.json").read_text(encoding="utf-8"))
        e2752_sym = cur["e2752_preserved_imports"]["symbols"][0]
        cur["excluded_imports"].append({"symbol": e2752_sym, "providers_found": 0})
        cur["excluded_imports_count"] += 1
        (self.tmp / "curation_e9659.json").write_text(json.dumps(cur), encoding="utf-8")
        with self.assertRaises(dashboard.DashboardError):
            dashboard.compute_summary(self.tmp)

    def test_rejects_excluding_decompiled_tag(self) -> None:
        cur = json.loads((self.tmp / "curation_e9659.json").read_text(encoding="utf-8"))
        cur["excluded_tags"].append({"tag": "FLASH"})
        cur["excluded_tags_count"] += 1
        (self.tmp / "curation_e9659.json").write_text(json.dumps(cur), encoding="utf-8")
        with self.assertRaises(dashboard.DashboardError):
            dashboard.compute_summary(self.tmp)

    def test_rejects_tampered_tag_receipt_sha256(self) -> None:
        cur = json.loads((self.tmp / "curation_e9659.json").read_text(encoding="utf-8"))
        fake_rec = self.tmp / "tag_spec_ready_receipt.json"
        fake_rec.write_text("{}", encoding="utf-8")
        cur["tag_spec_ready_receipt"]["path"] = str(fake_rec)
        cur["tag_spec_ready_receipt"]["sha256"] = "f" * 64
        (self.tmp / "curation_e9659.json").write_text(json.dumps(cur), encoding="utf-8")
        with self.assertRaises(dashboard.DashboardError):
            dashboard.compute_summary(self.tmp)


@unittest.skipUnless(HAVE_FW and curation_mod.HAVE_ELF_DEPS, "firmware tree or elftools missing")
class TestFirmwareSpots(unittest.TestCase):
    def test_spot_check_unicorn_tag_consumers(self) -> None:
        if not TAG_RECEIPT_PATH.exists():
            self.skipTest("local git-ignored tag_spec_ready_receipt.json not present")
        from tools.research import elf_linked_specs as linked
        from tools.research import libmpr_deep_verify as dv
        from tools.research import libmpr_object_replay as obj

        rec = json.loads(TAG_RECEIPT_PATH.read_text(encoding="utf-8"))
        tree = FW_ROOT / "0700_part_image" / "dev"
        limg = linked.LinkedImage(tree, "libmpr.so")
        mach = obj.ObjectMachine(limg)
        dv._patch_tls(mach)

        for row in rec["verified_tags"][:5]:
            fn_info = row["consumer_functions"][0]
            va = int(fn_info["va"], 16)
            outs = "".join(mach.run_profile(va, prof)[0] for prof in obj.PROFILES)
            self.assertEqual(outs, fn_info["outcomes"])
            self.assertGreaterEqual(outs.count("R"), obj.CLEAN_RUNS)


if __name__ == "__main__":
    unittest.main()
