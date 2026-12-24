"""Tests for E2400003 libObj.so ABI, external UND imports, and [TAG] subsystem verification."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import unittest

from tools.research import libobj_dashboard as dashboard
from tools.research import libobj_domains as domains
from tools.research import libobj_e9904_promote as e9904

ROOT = Path(__file__).resolve().parents[1]
MAP_DIR = ROOT / "docs" / "libobj-map"
SUMMARY_PATH = MAP_DIR / "tags_abi_imports_e9904_summary.json"
RECEIPT_SHA256 = "fda922992470462ac8f49c23494454824bccf6d8a61a894b4a30a7f7976bcf50"


class TestLibobjE9904Promote(unittest.TestCase):
    def test_tracked_summary_and_shard_parity(self) -> None:
        self.assertTrue(SUMMARY_PATH.is_file())
        tracked = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(tracked["evidence"], "E2400003")
        self.assertEqual(tracked["image_sha256"], e9904.LIBOBJ_SHA256)
        self.assertEqual(tracked["abi"]["spec_ready"], 10)
        self.assertEqual(tracked["abi"]["total"], 10)
        self.assertEqual(tracked["imports"]["spec_ready"], 1918)
        self.assertEqual(tracked["imports"]["decompiled"], 1)
        self.assertEqual(tracked["imports"]["kernel_only_unresolved"], ["arch_phys_to_cache"])
        self.assertEqual(tracked["tags"]["spec_ready"], 1512)
        self.assertEqual(tracked["tags"]["decompiled"], 36)

        dash = e9904.check_shards_against_summary(MAP_DIR, SUMMARY_PATH)
        self.assertAlmostEqual(dash["metrics"]["abi"]["maturity_pct"], 100.0, places=2)
        self.assertAlmostEqual(dash["metrics"]["imports"]["maturity_pct"], 99.98, places=2)
        self.assertAlmostEqual(dash["metrics"]["tags"]["maturity_pct"], 99.07, places=2)

    def test_fail_closed_arch_phys_to_cache_and_data_table_tags(self) -> None:
        o9r = json.loads((MAP_DIR / "shards" / "O9R_residue.json").read_text(encoding="utf-8"))
        ap = next(x for x in o9r["imports"] if x["symbol"] == "arch_phys_to_cache")
        self.assertEqual(ap["state"], "DECOMPILED")
        self.assertIn("E2400003", ap["evidence"])

        o2c = json.loads((MAP_DIR / "shards" / "O2C_effect_decoder_still.json").read_text(encoding="utf-8"))
        for tg in ("StillAspect", "StillSize"):
            item = next(x for x in o2c["tags"] if x["tag"] == tg)
            self.assertEqual(item["state"], "DECOMPILED")
            self.assertIn("E2400003", item["evidence"])

    def test_cli_check_passes(self) -> None:
        rc = e9904.main(["--check", "--map-dir", str(MAP_DIR), "--summary", str(SUMMARY_PATH)])
        self.assertEqual(rc, 0)

    def test_disjoint_from_exports_and_functions_vs_base_if_available(self) -> None:
        # Verify E2400003 evidence tag never leaked into any export entry
        for d in domains.DOMAINS:
            shard = json.loads((MAP_DIR / "shards" / d.filename).read_text(encoding="utf-8"))
            for exp in shard.get("exports", []):
                self.assertNotIn("E2400003", exp.get("evidence", []))

    def test_live_unicorn_spot_replay_if_firmware_present(self) -> None:
        try:
            dev_dir = e9904.discover_firmware_dev_dir()
        except e9904.PromoteError:
            self.skipTest("ILCE-6400 2.00 firmware not present on host")

        # Spot re-verify ABI (10/10) live in Unicorn 2.1.4 (~10s)
        abi_res = e9904.verify_abi_live(dev_dir, MAP_DIR)
        self.assertEqual(abi_res["spec_ready"], 10)
        self.assertEqual(abi_res["total"], 10)
        self.assertEqual(abi_res["total_live_abi_cases"], 194)
        self.assertEqual(abi_res["cross_lib_vu2_action_dummy_traced_va"], "0x102a3e50")

        # Verify receipt SHA-256 if already generated locally
        receipt = e9904.DEFAULT_RECEIPT_PATH
        if receipt.is_file():
            self.assertEqual(e9904._sha256_file(receipt), RECEIPT_SHA256)


if __name__ == "__main__":
    unittest.main()
