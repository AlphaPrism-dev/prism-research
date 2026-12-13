"""Tests for E9662 libmpr.so [TAG] subsystems, cross-core ELF ABI, and E2752 imports verification."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libmpr_dashboard as dashboard
from tools.research import libmpr_tags_abi_promote as mod
from tools.research import render_libmpr_status as renderer

MAP_DIR = ROOT / "docs" / "libmpr-map"
SUMMARY_PATH = MAP_DIR / "tags_abi_e9662_summary.json"
RECEIPT_PATH = ROOT / "artifacts" / "analysis" / "libmpr" / "tags_abi_e9662_receipt.json"

try:
    FW_ROOT = mod.resolve_fw_root()
    FW_DEV = FW_ROOT / "0700_part_image" / "dev"
    HAVE_FW = (FW_DEV / "nflasha15_unpacked" / "lib" / "libmpr.so").is_file()
except FileNotFoundError:
    FW_ROOT = None
    FW_DEV = None
    HAVE_FW = False


class TestTrackedE9662(unittest.TestCase):
    def test_tracked_check_and_dashboard_parity(self) -> None:
        res = mod.check_tracked(MAP_DIR, SUMMARY_PATH)
        self.assertEqual(res["abi_spec_ready"], 12)
        self.assertEqual(res["abi_total"], 12)
        self.assertEqual(res["e2752_spec_ready"], 18)
        self.assertGreaterEqual(res["tags_spec_ready"], 868)
        self.assertLessEqual(res["tags_decompiled"], 42)
        self.assertIn(res["tags_located_cli"], (0, 1, 88))

        dash = dashboard.compute_summary(MAP_DIR)
        self.assertAlmostEqual(dash["metrics"]["abi"]["maturity_pct"], 100.0, places=2)
        self.assertAlmostEqual(dash["curated_metrics"]["imports"]["curated_maturity_pct"], 100.0, places=2)
        self.assertGreaterEqual(dash["curated_metrics"]["tags"]["curated_maturity_pct"], 98.0)
        self.assertEqual(dash["curated_metrics"]["imports"]["active_denominator"], 297)
        self.assertEqual(dash["curated_metrics"]["tags"]["active_denominator"], 910)
        self.assertEqual(renderer.main(["--check"]), 0)

    def test_summary_and_receipt_lf_and_sha256(self) -> None:
        raw_sum = SUMMARY_PATH.read_bytes()
        self.assertNotIn(b"\r\n", raw_sum, "tags_abi_e9662_summary.json must use LF line endings")
        summary = json.loads(raw_sum.decode("utf-8"))
        self.assertEqual(summary["evidence"], "E9662")
        self.assertEqual(summary["e2752_imports_verified_count"], 18)
        self.assertEqual(summary["uipc_queues_attributed"], 14)
        self.assertEqual(summary["uipc_queues_total"], 16)
        self.assertEqual(summary["tags_promoted_count"], 220)
        self.assertEqual(summary["tags_remaining_decompiled_count"], 42)
        self.assertEqual(len(summary["promoted_tag_names"]), 220)

        if RECEIPT_PATH.exists():
            raw_rec = RECEIPT_PATH.read_bytes()
            self.assertNotIn(b"\r\n", raw_rec, "tags_abi_e9662_receipt.json must use LF line endings")
            self.assertEqual(hashlib.sha256(raw_rec).hexdigest(), summary["receipt_sha256"])
            rec = json.loads(raw_rec.decode("utf-8"))
            # Fail-closed bar: zero promoted tags may rely solely on args-zero NULL guard
            for row in rec["tags"]["promoted_tags"]:
                if "profiles" in row:
                    self.assertTrue(
                        any(p != "args-zero" for p in row["profiles"]),
                        f"tag {row['tag']} promoted on args-zero alone",
                    )


class TestFailClosedGuards(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "shards").mkdir()
        for fname in ("denominators.json", "curation_e9659.json", "tags_abi_e9662_summary.json"):
            (self.tmp / fname).write_bytes((MAP_DIR / fname).read_bytes())
        for p in (MAP_DIR / "shards").glob("M*.json"):
            (self.tmp / "shards" / p.name).write_bytes(p.read_bytes())

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp)

    def test_rejects_promoting_curated_cli_tag(self) -> None:
        cur = json.loads((self.tmp / "curation_e9659.json").read_text(encoding="utf-8"))
        cli_tag = cur["excluded_tags"][0]["tag"]
        for p in (self.tmp / "shards").glob("M*.json"):
            d = json.loads(p.read_text(encoding="utf-8"))
            for t in d.get("tags", []):
                if t["tag"] == cli_tag:
                    t["state"] = "SPEC_READY"
                    t["evidence"] = ["E9662"]
                    p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8", newline="\n")
        with self.assertRaises((mod.PromoteError, dashboard.DashboardError)):
            mod.check_tracked(self.tmp, self.tmp / "tags_abi_e9662_summary.json")

    def test_rejects_missing_e9662_on_e2752_import(self) -> None:
        m1a = self.tmp / "shards" / "M1A_elf_abi_osal_log.json"
        d = json.loads(m1a.read_text(encoding="utf-8"))
        for imp in d["imports"]:
            if imp["symbol"] == "osal_snd_sync_direct":
                imp["evidence"] = ["E2752"]
        m1a.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8", newline="\n")
        with self.assertRaises(mod.PromoteError):
            mod.check_tracked(self.tmp, self.tmp / "tags_abi_e9662_summary.json")

    def test_apply_is_idempotent_and_preserves_exports_and_functions(self) -> None:
        before = {}
        for p in sorted((self.tmp / "shards").glob("M*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            before[p.name] = (d["exports"], d["functions"])

        synthetic_receipt = {
            "tags": {"promoted_tags": []},
            "e2752_imports": {sym: {"provider": "test.so", "st_value": "0x0", "st_size": 4, "proof": "ok"} for sym in mod.E2752_IMPORTS},
            "abi_items": {aid: {"verified": True} for aid in ("osal-uipc-bridge", "wfs-fsys-io-contract", "xavc-multiplex-abi", "ifo-metadata-abi")},
        }
        deltas = mod.apply_promotions_to_shards(self.tmp, synthetic_receipt)
        self.assertEqual(deltas["tags_promoted"], 0)
        self.assertEqual(deltas["abi_promoted"], 0)
        self.assertEqual(deltas["imports_promoted"], 0)

        for p in sorted((self.tmp / "shards").glob("M*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual((d["exports"], d["functions"]), before[p.name])


@unittest.skipUnless(HAVE_FW and mod.HAVE_REPLAY_DEPS, "pinned ILCE-6400 2.00 firmware tree or Unicorn missing")
class TestLiveFirmwareSpotChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        assert FW_DEV is not None and FW_ROOT is not None
        cls.pins = mod.verify_firmware_pins(FW_DEV)
        cls.uipc_peers = mod.verify_uipc_queue_peers(FW_DEV)
        cls.mach = mod.CrossLibTagAbiMachine(FW_DEV)

    def test_pins_and_uipc_queue_attribution(self) -> None:
        self.assertEqual(len(self.pins), 11)
        by_qid = {r["qid"]: r for r in self.uipc_peers}
        self.assertEqual(by_qid["0x0061003c"]["server"], "nflasha15_unpacked/kmod/dmm.ko")
        self.assertEqual(by_qid["0x00930101"]["server"], "nflasha3_unpacked/av-cam.bin")
        self.assertEqual(by_qid["0x00930101"]["avcam_literal_hits"], 14)
        self.assertEqual(by_qid["0x00920277"]["server"], "nflasha15_unpacked/kmod/upm.ko")
        self.assertEqual(by_qid["0x0090013d"]["server"], "nflasha15_unpacked/kmod/udate.ko")
        self.assertEqual(by_qid["0x019c0506"]["server"], "nflasha15_unpacked/lib/libInfraMetaSupplier.so")
        self.assertEqual(by_qid["0x00a00214"]["server"], "nflasha15_unpacked/lib/libObj.so")
        self.assertEqual(by_qid["0x00c70047"]["server"], "nflasha15_unpacked/lib/libmpr.so")
        self.assertEqual(by_qid["0x0055001f"]["status"], "UNKNOWN_CONSUMER")

    def test_e2752_abi_and_tag_unicorn_spot_checks(self) -> None:
        assert FW_DEV is not None
        # 1. All 18 E2752 out-of-process imports verified in their real provider ELFs
        e2752 = mod.verify_e2752_imports(self.mach)
        self.assertEqual(len(e2752), 18)
        self.assertTrue(all(v["verified"] for v in e2752.values()))

        # 2. All 4 ABI items verified (M1A linked 6-ioctl DMM + M1C WFS + M2B XAVC + M2E IFO)
        mpr = (FW_DEV / "nflasha15_unpacked" / "lib" / "libmpr.so").read_bytes()
        abis = mod.verify_abi_items(self.mach, FW_DEV, mpr, self.uipc_peers)
        self.assertEqual(set(abis.keys()), {"osal-uipc-bridge", "wfs-fsys-io-contract", "xavc-multiplex-abi", "ifo-metadata-abi"})

        # 3. Tag spot checks: 0x259718(2) returns '[COMMON]   ', 0x3626e8 emits '[ADEC]' into real 0x7ccf68 ringbuf
        r_tbl = self.mach.call(0x259718, (2,), restore_before=True)
        self.assertEqual(r_tbl["status"], "R")
        s_tbl = bytes(self.mach.uc.mem_read(r_tbl["r0"], 16)).split(b"\x00")[0].decode("ascii")
        self.assertEqual(s_tbl, "[COMMON]   ")

        r_log = self.mach.call(0x3626E8, (1, self.mach.HELP_BASE, 0, 0), restore_before=True)
        self.assertEqual(r_log["status"], "R")
        self.assertIn("[ADEC]", r_log["ring"])
        self.assertIn("[MENC]", r_log["ring"])


if __name__ == "__main__":
    unittest.main()
