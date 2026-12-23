"""Tests for ``libmpr_hash_table_ops`` (E2300035): four hash-table queries.

``Oracle`` and ``TrackedLedger`` use no firmware. ``Firmware`` runs only when the pinned
updater tree and the local libmpr index are present: it rebuilds the ledger byte for byte at
both load bases and runs two negative controls in memory.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    from tools.research import libmpr_hash_table_ops as ht  # noqa: E402
    from tools.research import libmpr_process_scope as scope  # noqa: E402
    HAVE_TOOLS = True
except ImportError:  # pragma: no cover - unicorn/capstone/pyelftools missing
    HAVE_TOOLS = False

SHARD = ROOT / "docs/libmpr-map/shards/M9R_residue.json"


@unittest.skipUnless(HAVE_TOOLS, "research dependencies missing")
class Oracle(unittest.TestCase):
    def test_bucket_formula(self) -> None:
        self.assertEqual(ht.bucket_of(b"", 7), 17 % 7)
        self.assertEqual(ht.bucket_of(b"\x01", 1000), (17 * 37 + 1) % 1000)
        h = 17
        for byte in b"\xff" * 12:
            h = (h * 37 + byte) & 0xFFFFFFFF
        self.assertEqual(ht.bucket_of(b"\xff" * 12, 31), h % 31)

    def test_fixture_chains_and_expected_links(self) -> None:
        for spec in ht.tables():
            nodes, heads, chains = ht.layout(spec)
            self.assertEqual(sum(len(c) for c in chains.values()), len(spec["keys"]))
            self.assertEqual(len(set(spec["keys"])), len(spec["keys"]))
            self.assertFalse(set(spec["absent"]) & set(spec["keys"]))
            built = {"nodes": nodes, "chains": chains, "heads": heads}
            for i, key in enumerate(spec["keys"]):
                link, index = ht.expected_slot(spec, built, key)
                self.assertEqual(index, i)
                bucket = ht.bucket_of(key, spec["buckets"])
                chain = chains[bucket]
                position = chain.index(i)
                want = ht.BUCKETS + 4 * bucket if position == 0 else nodes[chain[position - 1]]
                self.assertEqual(link, want)
            for key in spec["absent"]:
                link, index = ht.expected_slot(spec, built, key)
                self.assertIsNone(index)
                chain = chains[ht.bucket_of(key, spec["buckets"])]
                self.assertEqual(link, nodes[chain[-1]] if chain else
                                 ht.BUCKETS + 4 * ht.bucket_of(key, spec["buckets"]))


@unittest.skipUnless(HAVE_TOOLS, "research dependencies missing")
class TrackedLedger(unittest.TestCase):
    def test_ledger_pin_and_rows(self) -> None:
        header, rows = ht.read_ledger()
        self.assertEqual(header["stubbed_calls"], 0)
        self.assertEqual(sum(row["cases"] for row in rows), header["cases_per_layout"])
        for row in rows:
            self.assertEqual((row["prior"], row["state"], row["shard"]), ("DECOMPILED", "SPEC_READY", "M9R"))
            self.assertEqual(row["unexecuted"], sorted(ht.UNREACHABLE.get(int(row["va"], 16), set())))

    def test_shard_records_the_promotion(self) -> None:
        functions = json.loads(SHARD.read_text(encoding="utf-8"))["functions"]
        for va in ht.FUNCTIONS:
            self.assertEqual(functions["states"][f"{va:#010x}"], {"state": "SPEC_READY", "evidence": [ht.EVIDENCE]})
        self.assertEqual(functions["unmapped"] + functions["located"] + functions["decompiled"]
                         + functions["spec_ready"], functions["total"])

    def test_tampered_ledger_fails_closed(self) -> None:
        raw = ht.LEDGER.read_bytes().replace(b'"cases":209', b'"cases":210', 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ht.LEDGER.name
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                ht.read_ledger(path)


FIRMWARE = HAVE_TOOLS and (scope.DEV / "nflasha15_unpacked/lib/libmpr.so").is_file() and ht.DATABASE.is_file()


@unittest.skipUnless(FIRMWARE, "pinned updater tree or local libmpr index absent")
class Firmware(unittest.TestCase):
    def test_rebuild_matches_ledger(self) -> None:
        self.assertEqual(ht.build(scope.DEV, ht.DATABASE), ht.LEDGER.read_bytes().replace(b"\r\n", b"\n"))

    def test_wrong_hash_target_stops(self) -> None:
        extents = ht.row_extents(ht.DATABASE)
        original = ht.HashMachine.__init__

        def wrong(machine, image):
            original(machine, image)
            machine.target = image.target.base + 0x2519F2

        ht.HashMachine.__init__ = wrong
        try:
            with self.assertRaisesRegex(SystemExit, "indirect-call"):
                ht.replay_base(scope.DEV, extents, ht.BASES[0], False)
        finally:
            ht.HashMachine.__init__ = original

    def test_wrong_bucket_oracle_is_detected(self) -> None:
        extents = ht.row_extents(ht.DATABASE)
        original = ht.bucket_of
        ht.bucket_of = lambda key, buckets: (original(key, buckets) + 1) % buckets if buckets > 1 \
            else original(key, buckets)
        try:
            with self.assertRaisesRegex(SystemExit, "differs"):
                ht.replay_base(scope.DEV, extents, ht.BASES[0], False)
        finally:
            ht.bucket_of = original


if __name__ == "__main__":
    unittest.main()
