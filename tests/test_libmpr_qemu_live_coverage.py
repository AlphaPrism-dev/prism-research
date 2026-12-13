#!/usr/bin/env python3
"""Tests for E9660 live QEMU coverage + im.elf snapshot replay + Tarjan SCC promoter."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import libmpr_qemu_live_promote as qprom
from tools.research import libmpr_symbolic_dag as dag


class QemuLivePromoteUnitTests(unittest.TestCase):
    def test_map_rel_pcs_to_exidx(self) -> None:
        exidx = [0x1000, 0x1040, 0x1100]
        text_end = 0x1200
        mapped = qprom.map_rel_pcs_to_exidx(
            {"0x1005": 3, "0x103e": 1, "0x1100": 2, "0x1300": 1, "0x0800": 1},
            exidx,
            text_end,
        )
        self.assertEqual(mapped, {0x1000, 0x1100})

    def test_parse_proc_maps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "im_maps.txt"
            p.write_text(
                "\n".join([
                    "06ddc000-079dc000 r-xp 00000000 b3:01 100 /lib/libmpr.so",
                    "079e3000-07ad6000 rw-p 00c07000 b3:01 100 /lib/libmpr.so",
                    "08100000-08350000 rw-p 00000000 00:00 0          [heap]",
                    "09000000-09020000 r-xp 00000000 b3:01 101 /lib/libosal_uipc.so",
                ]) + "\n",
                encoding="utf-8",
            )
            bases, heap_rng, entries = qprom.parse_proc_maps(p)
            self.assertEqual(bases["libmpr.so"], 0x06DDC000)
            self.assertEqual(bases["libosal_uipc.so"], 0x09000000)
            self.assertEqual(heap_rng, (0x08100000, 0x08350000))
            self.assertEqual(len(entries), 4)

    def test_classify_live_target_fail_closed(self) -> None:
        qemu_live = {0x1000}
        dag_closed = {0x3000}
        # QEMU_LIVE always SPEC_READY
        self.assertEqual(qprom.classify_live_target(0x1000, "QEMU6", False, False, qemu_live, dag_closed), ("S", "QEMU_LIVE"))
        # Never promote on NULL-guard early return alone (RRFFFF)
        self.assertEqual(qprom.classify_live_target(0x2000, "RRFFFF", False, False, qemu_live, dag_closed), ("D", "LIVE_SNAPSHOT_PARTIAL"))
        # Never promote on unbound import or ABI violation
        self.assertEqual(qprom.classify_live_target(0x2000, "RRRRUR", False, True, qemu_live, dag_closed), ("L", "NONE"))
        self.assertEqual(qprom.classify_live_target(0x2000, "RRRRVR", False, False, qemu_live, dag_closed), ("L", "NONE"))
        # Valid LIVE_SNAPSHOT_REPLAY and LIVE_DAG_CLOSED
        self.assertEqual(qprom.classify_live_target(0x2000, "FFFRRR", True, False, qemu_live, dag_closed), ("S", "LIVE_SNAPSHOT_REPLAY"))
        self.assertEqual(qprom.classify_live_target(0x3000, "FFFFFF", False, False, qemu_live, dag_closed), ("S", "LIVE_DAG_CLOSED"))

    def test_compute_live_dag_closure(self) -> None:
        funcs = {
            0x100: dag.StaticFuncInfo(0x100, 4, 2, "T", "a", (), (), (), False, False, False),
            0x200: dag.StaticFuncInfo(0x200, 8, 3, "T", "b", (0x100,), (), (), False, False, False),
            0x300: dag.StaticFuncInfo(0x300, 8, 3, "T", "c", (0x200,), (), ("unbound_sym",), False, False, False),
            0x400: dag.StaticFuncInfo(0x400, 8, 3, "T", "d", (0x200,), (), (), False, True, False),
        }
        sccs = dag.compute_tarjan_sccs(funcs)
        closed = qprom.compute_live_dag_closure(funcs, sccs, seed_spec_ready={0x100}, blocked_vas=set())
        self.assertEqual(closed, {0x200})
        self.assertNotIn(0x300, closed)
        self.assertNotIn(0x400, closed)


class QemuLiveLedgerIntegrityTests(unittest.TestCase):
    def test_qemu_ledger_and_receipt_pins(self) -> None:
        idx_path = qprom.MAP_DIR / qprom.QEMU_INDEX_NAME
        if not idx_path.exists():
            self.skipTest("linked-internal-qemu-index.json not yet generated")

        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        self.assertEqual(idx["evidence"], "E9660")
        valid_classes = {"QEMU_LIVE", "LIVE_SNAPSHOT_REPLAY", "LIVE_DAG_CLOSED"}
        total_rows = 0
        spec_rows = 0
        for part in idx["parts"]:
            p_path = qprom.MAP_DIR / part["file"]
            self.assertTrue(p_path.exists(), f"missing {p_path}")
            raw = p_path.read_bytes()
            self.assertLess(len(raw), qprom.MAX_PART_BYTES)
            self.assertEqual(len(raw), part["bytes"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), part["sha256"])
            lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), part["rows"])
            total_rows += len(lines)
            for ln in lines:
                row = json.loads(ln)
                state, proof_cls, outcomes = row[1], row[2], row[8]
                if proof_cls != "QEMU_LIVE":
                    self.assertNotIn("U", outcomes)
                    self.assertNotIn("V", outcomes)
                if state == "S":
                    spec_rows += 1
                    self.assertIn(proof_cls, valid_classes)

        self.assertEqual(spec_rows, idx["m9r_total_spec_ready_promoted"])
        self.assertEqual(total_rows, idx["m9r_total_spec_ready_promoted"] + idx["m9r_located_to_decompiled"])
        self.assertTrue(qprom.DEFAULT_RECEIPT_PATH.exists())
        receipt = json.loads(qprom.DEFAULT_RECEIPT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(receipt["m9r_total_spec_ready_promoted"], idx["m9r_total_spec_ready_promoted"])
        self.assertEqual(receipt["exports_promoted_spec_ready"], len(receipt["exports_promoted"]))
        self.assertTrue(idx.get("libmpr_bss_live_sha256"))
        self.assertTrue(idx.get("im_extra_pages_sha256"))
        prog = json.loads((qprom.MAP_DIR / "libmpr_progress.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(prog["curated_overall_pct"], 90.0)
        self.assertEqual(prog["curated_metrics"]["imports"]["states"].get("LOCATED"), 18)


if __name__ == "__main__":
    unittest.main()
