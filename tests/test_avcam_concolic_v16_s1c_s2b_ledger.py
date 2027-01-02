"""Ledger and accounting tests of the v16 contracts in shards 1C and 2B (E1300002, E1300034)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

try:
    from tools.research import avcam_concolic_v16_specs as v16
    from tools.research import avcam_leaf_specs as leaf_specs
except ImportError as exc:
    raise unittest.SkipTest(f"optional dependency missing: {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
MAP_DIR = ROOT / "docs" / "avcam-map"
#: Rows that a later record promoted in the same shard (E1300035).
PROMOTED_LATER = {"1C": 8}
# shard -> (ledger, shard file, promoted, DECOMPILED before, SPEC_READY before)
CASES = {
    "1C": ("concolic-v16-s1c-upgrades-1.jsonl", "S1C_memory_dma.json", 51, 176, 160),
    "2B": ("concolic-v16-s2b-upgrades-1.jsonl", "S2B_sensor_readout.json", 39, 88, 79),
}
#: Later ledgers of the same shards (E1300034): shard -> (ledger, promoted)
LATER = {"2B": ("concolic-v16-s2b-upgrades-2.jsonl", 5)}
SEEDS = MAP_DIR / "concolic-v16-s2b-seeds-2.json"


def _addresses(value) -> set[int]:
    """Every address in a test constant: entries may be ints, strings, tuples or dict keys."""
    if isinstance(value, bool):
        return set()
    if isinstance(value, int):
        return {value}
    if isinstance(value, str):
        return {int(value, 16)} if value.startswith("0x") else set()
    if isinstance(value, dict):
        value = value.keys()
    return set().union(set(), *map(_addresses, value))


class ConcolicV16S1cS2bLedgerTest(unittest.TestCase):
    def test_rows_are_complete_and_owned_by_the_shard(self) -> None:
        owners = v16.read_owners(MAP_DIR / "function-owners.tsv")
        for shard, (ledger, _f, promoted, _d, _s) in CASES.items():
            rows = leaf_specs.read_ledger(MAP_DIR / ledger)
            with self.subTest(shard):
                self.assertEqual(v16.check_ledger(rows), {shard: promoted})
                self.assertEqual({owners.get(int(r["va"], 16)) for r in rows}, {shard})

    def test_rows_were_not_already_spec_ready(self) -> None:
        from tests import test_avcam_s2_s1c_dmm_linked_tags_and_contracts as e4008
        from tests import test_avcam_s2_s1c_zero_unmapped_closure as e4012
        from tests import test_avcam_s2_s2b_100pct_replayed_closure as e4011
        from tests import test_avcam_s2_s2b_sens_idt_and_linked_contracts as e4009

        graded = {
            "1C": [e4008.PRIOR_S1C_SPEC_READY, e4008.LV2_SR_ROWS, e4008.DAG_SR_ROWS, 0x638DD51C,
                   e4012.V4_S1C_SPEC_READY_VAS, e4012.PAIRED_STATIC_ACCESSOR_SPEC_READY_VAS,
                   e4012.PBL_DMAC_DUMP_SPEC_READY_VAS],
            "2B": [e4009.PRIOR_S2B_SPEC_READY, e4009.LV2_SR_2B_ROWS, e4011.V4_S2B_SPEC_READY_VAS,
                   e4011.DFE_TARGETED_SPEC_READY_VAS],
        }
        owners = v16.read_owners(MAP_DIR / "function-owners.tsv")
        for shard, (ledger, _f, _p, dec_before, sr_before) in CASES.items():
            owned = {va for va, s in owners.items() if s == shard}
            spec = _addresses(graded[shard]) & owned
            with self.subTest(shard):
                self.assertEqual((len(spec), len(owned - spec)), (sr_before, dec_before))
                rows = {int(r["va"], 16) for r in leaf_specs.read_ledger(MAP_DIR / ledger)}
                if shard in LATER:
                    rows |= {int(r["va"], 16) for r in leaf_specs.read_ledger(MAP_DIR / LATER[shard][0])}
                self.assertFalse(rows & spec)

    def test_seeded_rows_are_new_and_owned_by_the_shard(self) -> None:
        owners = v16.read_owners(MAP_DIR / "function-owners.tsv")
        ledger, promoted = LATER["2B"]
        rows = leaf_specs.read_ledger(MAP_DIR / ledger)
        self.assertEqual(v16.check_ledger(rows), {"2B": promoted})
        vas = {int(r["va"], 16) for r in rows}
        self.assertEqual({owners.get(va) for va in vas}, {"2B"})
        self.assertFalse(vas & {int(r["va"], 16) for r in leaf_specs.read_ledger(MAP_DIR / CASES["2B"][0])})
        self.assertEqual(set(v16.read_seeds(SEEDS)), vas)

    def test_seeds_must_not_supply_code(self) -> None:
        row = {"0x63b3f418": {"inputs": [{"boot": 1, "vpool": 1, "r": ["0x0"] * 4, "mem": {"0x63a00000": "0x0"}}]}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seeds.json"
            path.write_text(json.dumps(row), encoding="utf-8")
            with self.assertRaises(ValueError):
                v16.read_seeds(path)

    def test_shard_counters_move_by_the_ledger(self) -> None:
        for shard, (_l, name, promoted, dec_before, sr_before) in CASES.items():
            promoted += LATER.get(shard, ("", 0))[1]
            data = json.loads((MAP_DIR / "shards" / name).read_text(encoding="utf-8"))
            fn = data["functions"]
            with self.subTest(shard):
                moved = promoted + PROMOTED_LATER.get(shard, 0)
                self.assertEqual((fn["decompiled"], fn["spec_ready"]), (dec_before - moved, sr_before + moved))
                self.assertEqual(fn["unmapped"] + fn["located"] + fn["decompiled"] + fn["spec_ready"], fn["total"])
                self.assertTrue(any(n.startswith("E1300002") for n in data["notes"]))


if __name__ == "__main__":
    unittest.main()
