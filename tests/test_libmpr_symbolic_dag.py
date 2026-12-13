#!/usr/bin/env python3
"""Tests for E9658 libmpr.so symbolic call-DAG closure and stateful C++ Unicorn replay."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import elf_linked_specs as linked
from tools.research import libmpr_symbolic_dag as dag


class SymbolicDagUnitTests(unittest.TestCase):
    def test_tarjan_scc_and_static_closure(self) -> None:
        funcs = {
            0x100: dag.StaticFuncInfo(0x100, 4, 2, "T", "a", (), (), (), False, False, False),
            0x200: dag.StaticFuncInfo(0x200, 8, 3, "T", "b", (0x100,), (), (), False, False, False),
            0x300: dag.StaticFuncInfo(0x300, 8, 3, "T", "c", (0x200,), ("libc.so.6:memcpy",), (), False, False, False),
            0x400: dag.StaticFuncInfo(0x400, 8, 3, "T", "d", (0x300,), (), ("missing_sym",), False, False, False),
        }
        sccs = dag.compute_tarjan_sccs(funcs)
        pure, closed = dag.compute_static_closure(funcs, sccs)
        self.assertEqual(pure, {0x100, 0x200})
        self.assertEqual(closed, {0x100, 0x200, 0x300})
        self.assertNotIn(0x400, closed)

    def test_classify_target_fail_closed_rules(self) -> None:
        pure = {0x1000}
        closed = {0x1000, 0x2000}

        # Must NEVER promote on NULL-guard early return alone (RRFFFF)
        self.assertEqual(dag.classify_target(0x1000, "RRFFFF", False, False, pure, closed), ("D", "REPLAY_PARTIAL"))
        # Must NEVER promote if unbound import or ABI violation occurred
        self.assertEqual(dag.classify_target(0x1000, "RRRRUR", False, True, pure, closed), ("L", "NONE"))
        self.assertEqual(dag.classify_target(0x1000, "RRRRVR", False, False, pure, closed), ("L", "NONE"))
        # Valid promotions
        self.assertEqual(dag.classify_target(0x1000, "RRRRRR", False, False, pure, closed), ("S", "DAG_PURE"))
        self.assertEqual(dag.classify_target(0x2000, "FRRRRR", True, False, pure, closed), ("S", "DAG_CLOSED"))
        self.assertEqual(dag.classify_target(0x3000, "FFFRRR", True, False, pure, closed), ("S", "STATEFUL_REPLAY"))


class LedgerAndReceiptIntegrityTests(unittest.TestCase):
    def test_dag_ledger_and_receipt_pins(self) -> None:
        idx_path = dag.MAP_DIR / dag.DAG_INDEX_NAME
        self.assertTrue(idx_path.exists(), f"missing {idx_path}")
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        self.assertEqual(idx["evidence"], "E9658")
        self.assertGreater(idx["exports_promoted_spec_ready"], 0)
        self.assertGreater(idx["m9r_total_spec_ready_promoted"], 0)

        total_rows = 0
        spec_ready_rows = 0
        valid_classes = {"DAG_PURE", "DAG_CLOSED", "STATEFUL_REPLAY"}
        for part in idx["parts"]:
            p_path = dag.MAP_DIR / part["file"]
            self.assertTrue(p_path.exists(), f"missing {p_path}")
            raw = p_path.read_bytes()
            self.assertLess(len(raw), dag.MAX_PART_BYTES)
            self.assertEqual(len(raw), part["bytes"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), part["sha256"])
            lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), part["rows"])
            total_rows += len(lines)
            for ln in lines:
                row = json.loads(ln)
                state, proof_cls, outcomes = row[1], row[2], row[8]
                self.assertNotIn("U", outcomes)
                self.assertNotIn("V", outcomes)
                if state == "S":
                    spec_ready_rows += 1
                    self.assertIn(proof_cls, valid_classes)

        self.assertEqual(spec_ready_rows, idx["m9r_total_spec_ready_promoted"])
        self.assertEqual(total_rows, idx["m9r_total_spec_ready_promoted"] + idx["m9r_located_to_decompiled"])

        if dag.RECEIPT_PATH.exists():
            receipt = json.loads(dag.RECEIPT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(receipt["exports_promoted_spec_ready"], len(receipt["exports_promoted"]))
            self.assertEqual(receipt["m9r_total_spec_ready_promoted"], idx["m9r_total_spec_ready_promoted"])


class LiveUnicornDagReplayTests(unittest.TestCase):
    def test_sample_promoted_functions_in_unicorn(self) -> None:
        try:
            tree = dag.resolve_firmware_tree()
        except FileNotFoundError:
            self.skipTest("unpacked firmware tree not present")

        image = linked.LinkedImage(tree, "libmpr.so")
        vtables, _ = dag._scan_vtables_and_ctors(image.target.path)
        if not dag.RECEIPT_PATH.exists():
            self.skipTest("local git-ignored symbolic_dag_receipt.json not present")
        mach = dag.StatefulDagMachine(image, vtables)

        receipt = json.loads(dag.RECEIPT_PATH.read_text(encoding="utf-8"))
        sample_exports = receipt["exports_promoted"][:3]
        self.assertTrue(sample_exports)
        for ex in sample_exports:
            va = int(ex["vaddr"], 16)
            codes = [mach.run_profile(va, p)[0] for p in dag.PROFILES]
            self.assertEqual("".join(codes), ex["outcomes"])
            self.assertEqual(codes[3], "R")
            self.assertEqual(codes[4], "R")
            self.assertEqual(codes[5], "R")


if __name__ == "__main__":
    unittest.main()
