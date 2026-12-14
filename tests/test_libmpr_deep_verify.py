"""Tests for E9655 libmpr deep verification (imports, ABI, tags, exports, TLS-fixed M9R)."""
from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAP_DIR = ROOT / "docs" / "libmpr-map"
DEEP_IDX = MAP_DIR / "linked-internal-deep-index.json"


class TestLibmprDeepVerify(unittest.TestCase):
    def test_deep_ledger_parts_and_sha256(self) -> None:
        idx = json.loads(DEEP_IDX.read_text(encoding="utf-8"))
        self.assertEqual(idx["evidence"], "E9655")
        self.assertEqual(idx["library"], "libmpr")
        total_rows = 0
        for part in idx["parts"]:
            p = MAP_DIR / part["file"]
            raw = p.read_bytes()
            self.assertLess(len(raw), 1_500_000)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), part["sha256"])
            lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), part["rows"])
            total_rows += len(lines)
        self.assertEqual(total_rows, idx["promoted_from_located"])
        self.assertGreaterEqual(total_rows, 3000)


if __name__ == "__main__":
    unittest.main()
