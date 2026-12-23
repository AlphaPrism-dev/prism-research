"""Tests for ``libmpr_sort_helpers`` (E2300034): six record-pointer sort helpers.

``Oracle`` and ``TrackedLedger`` use no firmware. ``Firmware`` runs only when the pinned
updater tree and the local libmpr index are present: it rebuilds the ledger byte for byte at
both load bases and runs two negative controls in memory.
"""
from __future__ import annotations

import json
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    from tools.research import libmpr_sort_helpers as sh  # noqa: E402
    from tools.research import libmpr_process_scope as scope  # noqa: E402
    HAVE_TOOLS = True
except ImportError:  # pragma: no cover - unicorn/capstone/pyelftools missing
    HAVE_TOOLS = False

SHARD = ROOT / "docs/libmpr-map/shards/M9R_residue.json"


@unittest.skipUnless(HAVE_TOOLS, "research dependencies missing")
class Oracle(unittest.TestCase):
    def test_algorithms_sort_and_partition(self) -> None:
        rng = random.Random(7)
        for n in range(0, 30):
            keys = [rng.randrange(-5, 6) for _ in range(n)]
            for middle in range(0, n + 1):
                a = list(range(n))
                sh.partial_sort(a, 0, middle, n, sh.Less(keys))
                self.assertEqual(sorted(a), list(range(n)))
                self.assertEqual([keys[i] for i in a[:middle]], sorted(keys)[:middle])
            a = list(range(n))
            sh.make_heap(a, 0, n, sh.Less(keys))
            for child in range(1, n):
                self.assertGreaterEqual(keys[a[(child - 1) // 2]], keys[a[child]])
            sh.sort_heap(a, 0, n, sh.Less(keys))
            self.assertEqual([keys[i] for i in a], sorted(keys))

    def test_unguarded_insertion_sort_needs_only_a_smaller_prefix(self) -> None:
        keys = [-9, 4, 1, 3, 1, 0]
        a = list(range(len(keys)))
        sh.unguarded_insertion_sort(a, 1, len(keys), sh.Less(keys))
        self.assertEqual([keys[i] for i in a], sorted(keys))

    def test_move_median_first_places_the_median(self) -> None:
        for ka in range(3):
            for kb in range(3):
                for kc in range(3):
                    keys = [ka, kb, kc]
                    a = [0, 1, 2]
                    sh.move_median_first(a, 0, 1, 2, sh.Less(keys))
                    self.assertEqual(keys[a[0]], sorted(keys)[1])
                    self.assertEqual(sorted(a), [0, 1, 2])

    def test_case_population_is_fixed(self) -> None:
        population = sh.cases()
        self.assertEqual(len(population), 484)
        self.assertTrue(all(len(case["keys"]) <= sh.MAX_RECORDS for case in population))
        self.assertEqual({case["fn"] for case in population}, set(sh.FUNCTIONS))


@unittest.skipUnless(HAVE_TOOLS, "research dependencies missing")
class TrackedLedger(unittest.TestCase):
    def test_ledger_pin_and_rows(self) -> None:
        header, rows = sh.read_ledger()
        self.assertEqual(header["stubbed_calls"], 0)
        self.assertEqual(header["cases_per_layout"], len(sh.cases()))
        self.assertEqual(sum(row["cases"] for row in rows), header["cases_per_layout"])
        for row in rows:
            self.assertEqual((row["prior"], row["state"], row["shard"]),
                             ("DECOMPILED", "SPEC_READY", "M9R"))
            self.assertEqual(set(row["trace_sha256"]), set(header["bases"]))

    def test_shard_records_the_promotion(self) -> None:
        functions = json.loads(SHARD.read_text(encoding="utf-8"))["functions"]
        for va in sh.FUNCTIONS:
            self.assertEqual(functions["states"][f"{va:#010x}"],
                             {"state": "SPEC_READY", "evidence": [sh.EVIDENCE]})
        self.assertEqual(functions["unmapped"] + functions["located"] + functions["decompiled"]
                         + functions["spec_ready"], functions["total"])

    def test_tampered_ledger_fails_closed(self) -> None:
        import tempfile
        raw = sh.LEDGER.read_bytes().replace(b'"cases":108', b'"cases":109', 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / sh.LEDGER.name
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                sh.read_ledger(path)


FIRMWARE = HAVE_TOOLS and (scope.DEV / "nflasha15_unpacked/lib/libmpr.so").is_file() \
    and sh.DATABASE.is_file()


@unittest.skipUnless(FIRMWARE, "pinned updater tree or local libmpr index absent")
class Firmware(unittest.TestCase):
    def test_rebuild_matches_ledger(self) -> None:
        data = sh.build(scope.DEV, sh.DATABASE)
        self.assertEqual(data, sh.LEDGER.read_bytes().replace(b"\r\n", b"\n"))

    def test_wrong_comparator_target_stops(self) -> None:
        extents = sh.row_extents(sh.DATABASE)
        original = sh.SortMachine.__init__

        def wrong(machine, image):
            original(machine, image)
            machine.comparator = image.target.base + 0x92C9E8

        sh.SortMachine.__init__ = wrong
        try:
            with self.assertRaisesRegex(SystemExit, "indirect-call"):
                sh.replay_base(scope.DEV, extents, sh.BASES[0], False)
        finally:
            sh.SortMachine.__init__ = original

    def test_wrong_call_count_is_detected(self) -> None:
        extents = sh.row_extents(sh.DATABASE)
        original = sh.Less.__call__

        def counted(less, left, right):
            result = original(less, left, right)
            if less.calls == 3:
                less.calls += 1
            return result

        sh.Less.__call__ = counted
        try:
            with self.assertRaisesRegex(SystemExit, "comparator calls"):
                sh.replay_base(scope.DEV, extents, sh.BASES[0], False)
        finally:
            sh.Less.__call__ = original


if __name__ == "__main__":
    unittest.main()
