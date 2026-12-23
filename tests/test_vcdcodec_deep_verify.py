"""Tests for E9656 vcdcodec deep string and KSEG1-MMIO function replay."""
from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAP_DIR = ROOT / "docs" / "vcdcodec-map"
DEEP_IDX = MAP_DIR / "mips-deep-index.json"


class TestVcdcodecDeepVerify(unittest.TestCase):
    def test_deep_ledger_and_string_promotions(self) -> None:
        idx = json.loads(DEEP_IDX.read_text(encoding="utf-8"))
        self.assertEqual(idx["evidence"], "E9656")
        total_rows = 0
        for part in idx["parts"]:
            raw = (MAP_DIR / part["file"]).read_bytes()
            self.assertLess(len(raw), 1_500_000)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), part["sha256"])
            lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), part["rows"])
            total_rows += len(lines)
        self.assertEqual(total_rows, idx["rows"])

        spec_strs = 0
        dec_strs = 0
        for p in sorted((MAP_DIR / "shards").glob("*.json")):
            sc = json.loads(p.read_text(encoding="utf-8"))["coverage"]["strings"]
            spec_strs += sc["spec_ready"]
            dec_strs += sc["decompiled"]
        self.assertGreaterEqual(spec_strs, 204)
        self.assertGreaterEqual(spec_strs + dec_strs, 1186)


if __name__ == "__main__":
    unittest.main()
