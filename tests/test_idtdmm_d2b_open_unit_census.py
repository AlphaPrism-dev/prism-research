"""E1600028: a census of the D2B units that still have no proven owner. It promotes nothing.

The receipt lists the units requested live in full-system QEMU, and the 101 units that were open when it was written,
sorted by what the original ``dmm.ko`` answers under rule 0 and under every rule av-cam can set (E2793). The replay
repeats that answer for a sample of each group. Skips without Unicorn or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_setallocrule_grants as e2793

ROOT = Path(__file__).resolve().parents[1]
CENSUS = json.loads((ROOT / "docs/idtdmm-map/e1600028-open-unit-census.json").read_text(encoding="utf-8"))
SHARD = ROOT / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
OPEN = CENSUS["open_units"]
REFUSED = 0xFFFFFFFD                      # -3
RULES = (None, *e2793.AVCAM_RULES)        # None: the VM's own rule 0


class TestCensus(unittest.TestCase):
    def setUp(self) -> None:
        self.states = {i["unit"]: i["state"] for i in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}

    def test_groups(self) -> None:
        groups = [set(units) for units in OPEN.values()]
        self.assertEqual([len(g) for g in groups], [25, 28, 48])
        self.assertEqual(len(set().union(*groups)), 101)
        self.assertLessEqual(set().union(*groups), set(self.states))

    def test_every_live_unit_is_proven(self) -> None:
        self.assertEqual(len(CENSUS["live_units"]), 206)
        self.assertEqual({self.states[u] for u in CENSUS["live_units"]}, {"SPEC_READY"})

    def test_every_unproven_unit_is_in_the_census(self) -> None:
        unproven = {u for u, state in self.states.items() if state != "SPEC_READY"}
        self.assertLessEqual(unproven, set().union(*[set(units) for units in OPEN.values()]))


class TestReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not s2d.HAVE_RUNTIME:
            raise unittest.SkipTest("Unicorn / pyelftools not installed")
        if s2d._find_extracted_tar_root() is None:
            raise unittest.SkipTest("Local extracted ILCE-6400 2.00 firmware not present")

    def _sizes(self, unit: str, rule: int | None) -> list[int]:
        run = e2793._under_rule(int(unit, 16), "mode1", rule)
        if run["ret"] == REFUSED:
            return []
        self.assertEqual(run["ret"], 0, (unit, rule))
        return [size for _pa, size in run["extents"]]

    def test_refused_under_every_rule(self) -> None:
        for unit in ("0x25c", "0x3f0"):
            for rule in RULES:
                self.assertEqual(self._sizes(unit, rule), [], (unit, rule))

    def test_granted_under_rule_0_only(self) -> None:
        unit, size = "0x35c", int(OPEN["granted_under_rule_0_only"]["0x35c"], 16)
        self.assertEqual([sum(self._sizes(unit, rule)) for rule in RULES], [size] + [0] * 6)

    def test_granted_under_every_rule(self) -> None:
        unit, size = "0x3b0", int(OPEN["granted_under_every_rule"]["0x3b0"], 16)
        self.assertEqual([sum(self._sizes(unit, rule)) for rule in RULES], [size] * 7)


if __name__ == "__main__":
    unittest.main()
