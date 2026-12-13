#!/usr/bin/env python3
"""Tests for E9670 Wave 2 #libmpr [TAG] promotion and 15/16 UIPC queue server attribution."""
from __future__ import annotations

import hashlib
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
from tools.research import libmpr_tags_abi_e9670_promote as mod
from tools.research import libmpr_tags_abi_promote as e9662

MAP_DIR = ROOT / "docs" / "libmpr-map"
SUMMARY_PATH = mod.DEFAULT_TRACKED_SUMMARY_PATH
RECEIPT_PATH = mod.DEFAULT_RECEIPT_PATH


class E9670OfflineIntegrityTests(unittest.TestCase):
    def test_tracked_summary_and_shards_check(self) -> None:
        res = mod.check_tracked(MAP_DIR, SUMMARY_PATH)
        self.assertEqual(res["uipc_queues_observed"], 15)
        self.assertEqual(res["tags_promoted_e9670"], 34)
        self.assertGreaterEqual(res["tags_spec_ready"], 902)
        self.assertLessEqual(res["tags_decompiled"], 8)
        self.assertEqual(res["tags_spec_ready"] + res["tags_decompiled"] + res["tags_located_cli"], 998)
        self.assertGreaterEqual(res["curated_tags_pct"], 99.5)

    def test_summary_lf_and_receipt_parity(self) -> None:
        raw = SUMMARY_PATH.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        summary = json.loads(raw.decode("utf-8"))
        self.assertEqual(summary["evidence"], "E9670")
        self.assertEqual(summary["uipc_queues_total"], 16)
        self.assertEqual(summary["uipc_queues_observed"], 15)
        self.assertEqual(summary["uipc_queues_unknown"], 1)
        self.assertEqual(summary["tags_cohort_evaluated"], 42)
        self.assertEqual(summary["tags_promoted_count"], 34)
        self.assertEqual(summary["tags_remaining_decompiled_count"], 8)
        self.assertEqual(len(summary["promoted_tag_names"]), 34)
        self.assertEqual(len(summary["remaining_tag_names"]), 8)
        self.assertEqual(set(summary["promoted_tag_names"]) & set(summary["remaining_tag_names"]), set())
        self.assertIn("mbpMemMgr", summary["remaining_tag_names"])
        self.assertEqual(
            summary["uipc_newly_attributed_0x00af816f"]["server_binary"],
            "nflasha15_unpacked/lib/libInfraMediaDetect.so",
        )
        self.assertEqual(summary["uipc_remaining_unknown_0x0055001f"]["status"], "UNKNOWN")

        if RECEIPT_PATH.exists():
            rec_raw = RECEIPT_PATH.read_bytes()
            self.assertNotIn(b"\r\n", rec_raw)
            self.assertEqual(hashlib.sha256(rec_raw).hexdigest(), summary["receipt_sha256"])
            rec = json.loads(rec_raw.decode("utf-8"))
            for row in rec["tags"]["promoted_tags"]:
                self.assertNotEqual(row["profile"], "args-zero")
                if row["proof_class"] == "TAG_LIVE_VTABLE_REPLAY_V2":
                    outs = row["profile"].split(":", 1)[1]
                    self.assertNotIn("U", outs)
                    self.assertNotIn("V", outs)
                    self.assertNotIn("S", outs)
                    self.assertIn("R", outs[2:])

    def test_rejects_promoting_curated_cli_tag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_map = Path(td) / "libmpr-map"
            shutil.copytree(MAP_DIR, tmp_map)
            cur = json.loads((tmp_map / "curation_e9659.json").read_text(encoding="utf-8"))
            cli_tag = cur["excluded_tags"][0]["tag"]
            bad_tag_res = {
                "promoted_tags": [{"tag": cli_tag, "proof_class": "X", "consumer_fn": "0x0", "profile": "cli-1", "vtable_va": None}],
                "remaining_tags": [],
            }
            with self.assertRaises(mod.PromoteError):
                mod.apply_e9670_to_shards(tmp_map, bad_tag_res, {})

    def test_apply_preserves_exports_functions_and_imports(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_map = Path(td) / "libmpr-map"
            shutil.copytree(MAP_DIR, tmp_map)
            before = {}
            for sp in sorted((tmp_map / "shards").glob("M*.json")):
                d = json.loads(sp.read_text(encoding="utf-8"))
                before[sp.name] = (d["exports"], d["functions"], d["imports"])
            summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
            fake_tag_res = {
                "promoted_tags": [
                    {
                        "tag": t,
                        "proof_class": "TAG_CROSSLIB_CONSUMER_V2",
                        "consumer_fn": "0x0056ad94",
                        "profile": "big-zero",
                        "vtable_va": None,
                    }
                    for t in summary["promoted_tag_names"]
                ],
                "remaining_tags": [{"tag": t} for t in summary["remaining_tag_names"]],
            }
            mod.apply_e9670_to_shards(tmp_map, fake_tag_res, {})
            for sp in sorted((tmp_map / "shards").glob("M*.json")):
                d = json.loads(sp.read_text(encoding="utf-8"))
                self.assertEqual((d["exports"], d["functions"], d["imports"]), before[sp.name])
            dashboard.compute_summary(tmp_map)


class E9670LiveFirmwareSpotCheckTests(unittest.TestCase):
    def test_uipc_0x00af816f_server_and_live_tag_spot_checks(self) -> None:
        try:
            dev_dir = e9662.resolve_fw_root() / "0700_part_image" / "dev"
        except FileNotFoundError:
            self.skipTest("ILCE-6400 2.00 updater firmware tree not present")

        # 1. Re-verify 0x00af816f server [O] and 0x0055001f [U] directly on firmware binaries
        uipc = mod.verify_remaining_2_uipc_queues(dev_dir)
        self.assertEqual(uipc["0x00af816f"]["status"], "OBSERVED")
        self.assertEqual(uipc["0x00af816f"]["registration_fn"], "_ZN16InfraMediaDetectC2Ev")
        self.assertEqual(uipc["0x00af816f"]["osal_symbol"], "osal_reg_sync_msg_queue_cb")
        self.assertEqual(uipc["0x0055001f"]["status"], "UNKNOWN")
        self.assertEqual(uipc["0x0055001f"]["avcam_le32_hits"], 0)
        self.assertEqual(uipc["0x0055001f"]["kmod_le32_hits"], 0)

        # 2. Live Unicorn spot-checks for RINGBUF_EMITTED_V2 (MODE, VIEW_0..3) and CROSSLIB_CONSUMER_V2 (EXT_MS, msec)
        mach = mod.Wave2TagMachine(dev_dir)

        mach.full_restore()
        argc1, argv1 = mach.setup_cli(["cmd"])
        out_mode = mach.call(0x007CBA08, (argc1, argv1, 0, 0), budget=300_000, restore_before=False)
        self.assertEqual(out_mode["status"], "R")
        self.assertFalse(out_mode["unbound"])
        self.assertIn("[MODE]", out_mode["ring"])

        mach.full_restore()
        mach.setup_big_zero(vt=mod.VIEW_TABLE_VTABLE, sub_vt=mod.VIEW_TABLE_VTABLE)
        out_view = mach.call(0x00570A54, (mod.BIG_OBJ, mod.BIG_SUB, 0, 0), budget=1_500_000, restore_before=False)
        self.assertEqual(out_view["status"], "R")
        self.assertFalse(out_view["unbound"])
        for vtag in ("[VIEW_0]", "[VIEW_1]", "[VIEW_2]", "[VIEW_3]"):
            self.assertIn(vtag, out_view["ring"])

        mach.full_restore()
        mach.setup_big_zero(vt=mod.AVIMMGR_VTABLE, sub_vt=mod.AVIMMGR_VTABLE, sub_off=8)
        out_ext = mach.call(0x00765E98, (mod.BIG_OBJ, 0, 0, 0), budget=5_000_000, restore_before=False)
        self.assertEqual(out_ext["status"], "R")
        self.assertFalse(out_ext["unbound"])
        self.assertGreater(len(out_ext["ring"]), 2000)

        mach.full_restore()
        mach.setup_big_zero()
        out_msec = mach.call(0x0069A50C, (mod.BIG_OBJ, 0, 0, 0), budget=1_500_000, restore_before=False)
        self.assertEqual(out_msec["status"], "R")
        self.assertFalse(out_msec["unbound"])


if __name__ == "__main__":
    unittest.main()
