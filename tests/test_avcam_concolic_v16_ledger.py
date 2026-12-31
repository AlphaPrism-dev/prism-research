"""Ledger, ownership and accounting tests of the av-cam v16 replay contracts (E1300001)."""

from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import unittest

try:
    from tools.research import avcam_concolic_v16_specs as v16
    from tools.research import avcam_leaf_specs as leaf_specs
except ImportError as exc:
    raise unittest.SkipTest(f"optional dependency missing: {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
MAP_DIR = ROOT / "docs" / "avcam-map"
LEDGERS = sorted(MAP_DIR.glob("concolic-v16-s9r-upgrades-*.jsonl"))
PROMOTED = 3_940  # E1300001 (3,659), E1300003 (272) and E1300036 (9)
OPEN_BEFORE = 11_565
BEFORE = {"unmapped": 171, "located": 776, "decompiled": 11_878, "spec_ready": 43_957}


class ConcolicV16LedgerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.records = [r for p in LEDGERS for r in leaf_specs.read_ledger(p)]

    def test_rows_are_complete_and_in_the_residue_shard(self) -> None:
        total: Counter = Counter()
        for path in LEDGERS:
            total += v16.check_ledger(leaf_specs.read_ledger(path))
        self.assertEqual(total, Counter({"9R": PROMOTED}))
        vas = [r["va"] for r in self.records]
        self.assertEqual(len(vas), len(set(vas)), "a row appears in two ledgers")
        owners = v16.read_owners(MAP_DIR / "function-owners.tsv")
        self.assertFalse([r["va"] for r in self.records if int(r["va"], 16) in owners])

    def test_seeds_belong_to_their_ledger(self) -> None:
        rows = leaf_specs.read_ledger(MAP_DIR / "concolic-v16-s9r-upgrades-5.jsonl")
        seeds = v16.read_seeds(MAP_DIR / "concolic-v16-s9r-seeds-5.json")
        self.assertEqual(set(seeds), {int(r["va"], 16) for r in rows})

    def test_owner_file_reproduces_every_shard_total(self) -> None:
        owners = Counter(v16.read_owners(MAP_DIR / "function-owners.tsv").values())
        totals = {}
        for path in (MAP_DIR / "shards").glob("*.json"):
            shard = json.loads(path.read_text(encoding="utf-8"))
            totals[shard["domain"]] = shard["functions"]["total"]
        self.assertEqual(totals.pop("9R"), 58_144 - sum(owners.values()))
        self.assertEqual(dict(owners), totals)

    def test_rows_were_open_and_uncredited(self) -> None:
        still_open = v16.open_rows(MAP_DIR, "9R")
        promoted = {int(r["va"], 16) for r in self.records}
        self.assertFalse(still_open & promoted)
        self.assertEqual(len(still_open) + len(promoted), OPEN_BEFORE)

    def test_tampered_rows_are_refused(self) -> None:
        base = json.loads(json.dumps(next(r for r in self.records if any(run["mem"] for run in r["runs"]))))
        for change in ("code", "receipt", "single", "partial"):
            row = json.loads(json.dumps(base))
            if change == "code":
                row["runs"][0]["mem"]["0x63a00000"] = "0x0"
                row["receipt_sha256"] = v16.runs_receipt(row["runs"])
            elif change == "receipt":
                row["runs"][0]["r"][0] = "0x1234"
            elif change == "single":
                row["runs"] = row["runs"][:1]
                row["receipt_sha256"] = v16.runs_receipt(row["runs"])
            else:
                row["visited_insns"] -= 1
            with self.subTest(change), self.assertRaises(ValueError):
                v16.check_ledger([row])

    def test_shard_counters_move_by_the_ledger(self) -> None:
        shard = json.loads((MAP_DIR / "shards" / "S9R_residue.json").read_text(encoding="utf-8"))
        fn = shard["functions"]
        self.assertEqual(sum(fn[k] for k in BEFORE), fn["total"])
        self.assertGreaterEqual(fn["spec_ready"], BEFORE["spec_ready"] + PROMOTED)
        self.assertLessEqual(fn["decompiled"], BEFORE["decompiled"] - PROMOTED)
        self.assertTrue(any(n.startswith("E1300001") for n in shard["notes"]))

    def test_sample_replays_on_the_original_image(self) -> None:
        """Opt-in: set PRISM_AVCAM_TAR_ROOT and PRISM_AVCAM_DB to the local firmware tree and index."""
        tar, db = os.environ.get("PRISM_AVCAM_TAR_ROOT"), os.environ.get("PRISM_AVCAM_DB")
        if not tar or not db:
            self.skipTest("PRISM_AVCAM_TAR_ROOT / PRISM_AVCAM_DB not set")
        v16._init(tar, db, str(ROOT))
        for rec in self.records[:: max(1, len(self.records) // 24)]:
            with self.subTest(rec["va"]):
                self.assertEqual(v16._verify_one(rec), (rec["va"], ""))


if __name__ == "__main__":
    unittest.main()
