"""Ledger and seed tests of the second shard 1C batch of v16 contracts (E1300035)."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

try:
    from tools.research import avcam_concolic_v16_specs as v16
    from tools.research import avcam_leaf_specs as leaf_specs
except ImportError as exc:
    raise unittest.SkipTest(f"optional dependency missing: {exc}") from exc

MAP_DIR = Path(__file__).resolve().parents[1] / "docs" / "avcam-map"
PROMOTED = 8
#: Finished by the longer search alone, so they have no seed.
UNSEEDED = {0x638D29A8, 0x63ACD394}


class SeededS1cLedgerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rows = leaf_specs.read_ledger(MAP_DIR / "concolic-v16-s1c-upgrades-2.jsonl")
        cls.vas = {int(r["va"], 16) for r in cls.rows}

    def test_rows_are_complete_and_owned_by_the_shard(self) -> None:
        self.assertEqual(v16.check_ledger(self.rows), {"1C": PROMOTED})
        owners = v16.read_owners(MAP_DIR / "function-owners.tsv")
        self.assertEqual({owners.get(va) for va in self.vas}, {"1C"})

    def test_rows_were_not_already_spec_ready(self) -> None:
        from tests import test_avcam_concolic_v16_s1c_s2b_ledger as first
        from tests import test_avcam_s2_s1c_dmm_linked_tags_and_contracts as e4008
        from tests import test_avcam_s2_s1c_zero_unmapped_closure as e4012

        spec = first._addresses(
            [e4008.PRIOR_S1C_SPEC_READY, e4008.LV2_SR_ROWS, e4008.DAG_SR_ROWS, 0x638DD51C,
             e4012.V4_S1C_SPEC_READY_VAS, e4012.PAIRED_STATIC_ACCESSOR_SPEC_READY_VAS,
             e4012.PBL_DMAC_DUMP_SPEC_READY_VAS])
        earlier = leaf_specs.read_ledger(MAP_DIR / "concolic-v16-s1c-upgrades-1.jsonl")
        self.assertFalse(self.vas & (spec | {int(r["va"], 16) for r in earlier}))

    def test_seeds_belong_to_the_ledger(self) -> None:
        seeds = v16.read_seeds(MAP_DIR / "concolic-v16-s1c-seeds-2.json")
        self.assertEqual(set(seeds), self.vas - UNSEEDED)

    def test_shard_note_cites_the_record(self) -> None:
        shard = json.loads((MAP_DIR / "shards" / "S1C_memory_dma.json").read_text(encoding="utf-8"))
        self.assertTrue(any(n.startswith("E1300035") for n in shard["notes"]))


if __name__ == "__main__":
    unittest.main()
