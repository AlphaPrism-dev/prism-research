"""Unit tests for the claim-coverage checker's validation rules (FC-2).

Every negative is a deep copy of the real ``docs/map/coverage.toml`` data
structures, so the tests need no fixture tree and no firmware. Each test name
states the rule it defends, and each asserts the checker's rule prefix (R1,
R3..R9) rather than merely that "something" failed.
"""
import copy
import tomllib
import unittest

from tools.research import claim_coverage as cc


class ClaimCoverageValidationTest(unittest.TestCase):
    """Exercise ``claim_coverage.validate`` against the delivered ledger."""

    @classmethod
    def setUpClass(cls):
        cls.ledger_text = cc.LEDGER_PATH.read_text(encoding="utf-8")
        cls.ledger = tomllib.loads(cls.ledger_text)
        backlog = cls.ledger.get("backlog")
        cls.backlog_text = (cc.ROOT / backlog).read_text(encoding="utf-8")
        cls.areas = cc.load_areas()

    def copy_ledger(self):
        return copy.deepcopy(self.ledger)

    @staticmethod
    def row(ledger, outcome_id):
        for row in ledger["outcome"]:
            if row.get("id") == outcome_id:
                return row
        raise AssertionError(f"no {outcome_id} row in the real ledger")

    @staticmethod
    def recompute_summary(ledger):
        """Keep R9 quiet when a mutation intentionally changes a verdict."""
        counts = {verdict: 0 for verdict in cc.VERDICTS}
        for row in ledger["outcome"]:
            verdict = row.get("verdict")
            if verdict in counts:
                counts[verdict] += 1
        ledger["summary"] = counts

    def validate(self, ledger):
        violations, _, _ = cc.validate(ledger, self.backlog_text, self.areas)
        return violations

    def assert_clean(self, ledger):
        self.assertEqual([], self.validate(ledger))

    def assert_violates(self, ledger, rule, needle):
        reasons = [reason for _, reason in self.validate(ledger)]
        self.assertTrue(
            any(reason.startswith(f"{rule}:") and needle in reason for reason in reasons),
            f"expected a {rule} violation containing {needle!r}, got {reasons!r}",
        )

    def delivered_copy(self):
        """Promote U-01 to a well-formed delivered row and reconcile the summary."""
        ledger = self.copy_ledger()
        row = self.row(ledger, "U-01")
        row["verdict"] = "delivered"
        row["gap"] = ""
        self.recompute_summary(ledger)
        self.assert_clean(ledger)
        return ledger, row

    def test_clean_real_ledger_passes(self):
        violations, outcomes, counts = cc.validate(
            self.ledger, self.backlog_text, self.areas
        )
        self.assertEqual([], violations)
        self.assertEqual(len(cc.EXPECTED_OUTCOME_IDS), len(outcomes))
        self.assertEqual(self.ledger["summary"], counts)

    def test_unknown_claim_id_fails_r8(self):
        ledger = self.copy_ledger()
        self.row(ledger, "U-01")["claims"].append("VCD99")
        self.assert_violates(ledger, "R8", "claim id VCD99 does not resolve in area vcdcodec")

    def test_unknown_frontier_id_fails_r8(self):
        ledger = self.copy_ledger()
        self.row(ledger, "U-01")["frontiers"].append("F99")
        self.assert_violates(ledger, "R8", "frontier id F99 does not resolve in area vcdcodec")

    def test_unknown_evidence_id_fails_r6(self):
        ledger = self.copy_ledger()
        self.row(ledger, "U-01")["evidence"].append("E9999")
        self.assert_violates(ledger, "R6", "evidence id 'E9999' does not resolve")

    def test_delivered_with_no_evidence_fails_r5(self):
        ledger, row = self.delivered_copy()
        row["evidence"] = []
        self.assert_violates(ledger, "R5", "delivered requires at least one resolving evidence id")

    def test_delivered_with_evidence_but_no_claim_or_frontier_fails_r5(self):
        ledger, row = self.delivered_copy()
        row["claims"] = []
        row["frontiers"] = []
        self.assert_violates(ledger, "R5", "delivered requires a resolving claim or frontier id")

    def test_delivered_with_non_empty_gap_fails_r5(self):
        ledger, row = self.delivered_copy()
        row["gap"] = "the shipped-path store is still unlocated"
        self.assert_violates(ledger, "R5", "delivered requires an empty gap")

    def test_partial_with_no_gap_fails_r6(self):
        ledger = self.copy_ledger()
        self.row(ledger, "U-01")["gap"] = "   "
        self.assert_violates(ledger, "R6", "partial requires a non-empty gap")

    def test_untouched_with_no_gap_fails_r7(self):
        ledger = self.copy_ledger()
        row = self.row(ledger, "U-02")
        row["verdict"] = "untouched"
        row["evidence"] = []
        row["claims"] = []
        row["gap"] = ""
        self.assert_violates(ledger, "R7", "untouched requires a non-empty gap")

    def test_invalid_verdict_fails_r4(self):
        ledger = self.copy_ledger()
        self.row(ledger, "U-01")["verdict"] = "shipped"
        self.assert_violates(ledger, "R4", "verdict 'shipped' is not one of")

    def test_summary_count_mismatch_fails_r9(self):
        ledger = self.copy_ledger()
        wrong = ledger["summary"]["delivered"] + 1
        ledger["summary"]["delivered"] = wrong
        self.assert_violates(ledger, "R9", f"summary.delivered={wrong} but rows compute")

    def test_duplicate_outcome_id_fails_r1(self):
        ledger = self.copy_ledger()
        self.row(ledger, "U-14")["id"] = "U-13"
        self.assert_violates(ledger, "R1", "duplicate outcome id U-13")

    def test_backlog_phrase_absent_from_backlog_fails_r3(self):
        ledger = self.copy_ledger()
        self.row(ledger, "U-01")["backlog_phrase"] = (
            "this phrase is absent from the backlog file"
        )
        self.assert_violates(ledger, "R3", "does not occur in the backlog file")

    def test_map_area_without_source_file_fails_r1(self):
        ledger = self.copy_ledger()
        self.row(ledger, "U-01")["map_area"] = "no-such-map-area"
        self.assert_violates(ledger, "R1", "is not a [meta] area in docs/map/sources")

    def test_evidence_slug_collision_rejected_by_r6(self):
        # E9655 exists as 9655-a6700-*; unrelated or partial/numeric slugs must NOT resolve.
        for bad in (
            "E9655:libmpr",
            "E9655:a",
            "E9655:0",
            "E9655:6700",
            "E2300001:f",
            "E2300001:2300001",
        ):
            self.assertFalse(cc.evidence_resolves(bad), bad)
        for good in (
            "E9655:a6700",
            "E0602:sabin",
            "E0795:a6400-libmpr",
            "E0813:a6400",
            "E0825:7rm4a",
            "E9566:f01-bitrate-vbv-gop",
        ):
            self.assertTrue(cc.evidence_resolves(good), good)
        ledger = self.copy_ledger()
        self.row(ledger, "U-13")["evidence"].append("E9655:libmpr")
        self.assert_violates(ledger, "R6", "evidence id 'E9655:libmpr' does not resolve")


if __name__ == "__main__":
    unittest.main()
