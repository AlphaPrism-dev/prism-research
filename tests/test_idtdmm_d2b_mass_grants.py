"""Tests for E9654 D2B mass firmware-reference and original dmm.ko grant verification."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests import test_idtdmm_d2b_avcam_site_grants as site_grants

ROOT = Path(__file__).resolve().parents[1]
D2B_PATH = ROOT / "docs" / "idtdmm-map" / "shards" / "D2B_dmm_opengate_budgets.json"
RECEIPT_PATH = ROOT / "artifacts" / "tests" / "tier1-idtdmm-e9654" / "receipt.json"


class TestIdtdmmD2bMassGrants(unittest.TestCase):
    def test_d2b_shard_summary_and_spec_ready_count(self) -> None:
        d2b = json.loads(D2B_PATH.read_text(encoding="utf-8"))
        items = d2b["items"]
        self.assertEqual(len(items), 592)
        counts = {"UNMAPPED": 0, "LOCATED": 0, "DECOMPILED": 0, "SPEC_READY": 0}
        for x in items:
            counts[x["state"]] += 1
        self.assertEqual(d2b["summary"]["spec_ready"], counts["SPEC_READY"])
        # E1600011 restored 171 literal-only units to their pre-E9654 state.
        self.assertGreaterEqual(counts["SPEC_READY"], 389)

    @unittest.skipUnless(RECEIPT_PATH.exists(), "E9654 local receipt not staged")
    def test_receipt_and_spot_unicorn_dmm_ko_grants(self) -> None:
        receipt = json.loads(RECEIPT_PATH.read_text(encoding="utf-8"))
        promoted = [r for r in receipt["records"] if r["new_state"] == "SPEC_READY"]
        self.assertEqual(len(promoted), receipt["promoted_to_spec_ready"])
        self.assertGreaterEqual(len(promoted), 477)

        if site_grants.s2d.HAVE_RUNTIME and site_grants.s2d._find_extracted_tar_root() is not None:
            step = max(1, len(promoted) // 10)
            for rec in promoted[::step][:10]:
                uid = int(rec["unit"], 16)
                rule = rec["grant"]["rule"]
                g = site_grants._grant(uid, 1, 0, rule)
                self.assertEqual(g["ret"], 0)
                self.assertEqual(hex(g["extents"][0][0]), rec["grant"]["pa"])
                self.assertEqual(g["extents"][0][1], rec["grant"]["size"])


if __name__ == "__main__":
    unittest.main()
