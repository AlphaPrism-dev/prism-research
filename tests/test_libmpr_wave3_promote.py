#!/usr/bin/env python3
"""Tests for E9892 (Wave 3) 3-hop ConStream + zero-member/1-level split-vtable +
3-level Fea-MMgr chain + 2/3-level real mp4lib callback-table promoter."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import libmpr_image as img_scan
from tools.research import libmpr_qemu_ipc_trace as ipc_mod
from tools.research import libmpr_symbolic_dag as dag
from tools.research import libmpr_vtable_cfg_promote as vprom
from tools.research import libmpr_wave2_promote as w2
from tools.research import libmpr_wave3_promote as w3

MAP_DIR = ROOT / "docs" / "libmpr-map"
SHARDS_DIR = MAP_DIR / "shards"


class Wave3PromoteUnitTests(unittest.TestCase):
    def test_classify_v4_target_fail_closed(self) -> None:
        rec_dag = {0x3000}
        # Never promote on NULL-guard / zero-object baselines alone (indices 0..2)
        self.assertEqual(
            w3.classify_v4_target(0x2000, "RRR" + "F" * 22, False, False, set()),
            ("D", "LIVE_VTABLE_V4_PARTIAL"),
        )
        # Never promote with only 1 non-trivial R even if baselines return R
        self.assertEqual(
            w3.classify_v4_target(0x2000, "RRRF" + "R" + "F" * 20, False, False, set()),
            ("D", "LIVE_VTABLE_V4_PARTIAL"),
        )
        # Never promote on U, V, S, hit_unbound, or POSIX_IO_BLOCKED_PLT
        self.assertEqual(w3.classify_v4_target(0x2000, "R" * 23 + "UR", False, True, rec_dag), ("L", "NONE"))
        self.assertEqual(w3.classify_v4_target(0x2000, "R" * 23 + "VR", False, False, rec_dag), ("L", "NONE"))
        self.assertEqual(w3.classify_v4_target(0x2000, "R" * 23 + "SR", False, False, rec_dag), ("L", "NONE"))
        self.assertEqual(w3.classify_v4_target(0x3000, "F" * 25, False, True, rec_dag), ("L", "NONE"))
        self.assertEqual(
            w3.classify_v4_target(0x4A9DA4, "R" * 25, False, False, rec_dag, has_blocked_plt=True),
            ("L", "NONE"),
        )
        # Valid LIVE_VTABLE_V4_REPLAY: >= 3 total R AND >= 2 non-trivial R (outs[3:])
        self.assertEqual(
            w3.classify_v4_target(0x2000, "F" * 14 + "RFRR" + "F" * 7, False, False, set()),
            ("S", "LIVE_VTABLE_V4_REPLAY"),
        )
        # Valid REC_DAG_CLOSED_V4 when in strict Tarjan SCC closure without U/V/S/POSIX-I/O
        self.assertEqual(
            w3.classify_v4_target(0x3000, "F" * 25, False, False, rec_dag),
            ("S", "REC_DAG_CLOSED_V4"),
        )


class Wave3LedgerIntegrityTests(unittest.TestCase):
    def test_wave3_ledger_pins_disjointness_lf_and_exact_m9r_counts(self) -> None:
        idx_path = MAP_DIR / w3.WAVE3_INDEX_NAME
        self.assertTrue(idx_path.exists(), f"missing {idx_path}")
        self.assertNotIn(b"\r\n", idx_path.read_bytes(), "index must use LF")
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        self.assertEqual(idx["evidence"], "E9892")
        self.assertEqual(idx["library"], "libmpr")
        self.assertEqual(idx["image_sha256"], "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12")
        self.assertEqual(idx["total_functions_cfg"], 37576)
        self.assertEqual(len(idx["profiles"]), len(w3.PROFILES_V4))

        valid_classes = {"LIVE_VTABLE_V4_REPLAY", "REC_DAG_CLOSED_V4"}
        vas: list[int] = []
        spec_rows = 0
        dec_rows = 0
        for part in idx["parts"]:
            p_path = MAP_DIR / part["file"]
            self.assertTrue(p_path.exists(), f"missing {p_path}")
            raw = p_path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{p_path.name} must use LF")
            self.assertLess(len(raw), w3.MAX_PART_BYTES)
            self.assertEqual(len(raw), part["bytes"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), part["sha256"])
            lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), part["rows"])
            for ln in lines:
                row = json.loads(ln)
                va, state, proof_cls, outcomes = int(row[0], 16), row[1], row[2], row[8]
                vas.append(va)
                self.assertEqual(len(outcomes), len(w3.PROFILES_V4))
                self.assertNotIn("U", outcomes)
                self.assertNotIn("V", outcomes)
                self.assertNotIn("S", outcomes)
                if state == "S":
                    spec_rows += 1
                    self.assertIn(proof_cls, valid_classes)
                    if proof_cls == "LIVE_VTABLE_V4_REPLAY":
                        self.assertGreaterEqual(outcomes.count("R"), 3)
                        self.assertGreaterEqual(outcomes[3:].count("R"), 2)
                else:
                    self.assertEqual(state, "D")
                    self.assertEqual(proof_cls, "LIVE_VTABLE_V4_PARTIAL")
                    self.assertGreaterEqual(outcomes.count("R"), 2)
                    dec_rows += 1

        self.assertEqual(vas, sorted(vas))
        self.assertEqual(len(vas), len(set(vas)))
        self.assertEqual(spec_rows, idx["m9r_total_spec_ready_promoted"])
        self.assertEqual(dec_rows, idx["m9r_located_to_decompiled"])
        self.assertNotIn(0x004A9DA4, set(vas))

        # Disjoint from all prior SPEC_READY ledgers (E2745..E9669 + upstream contracts)
        prior_spec: set[int] = set()
        for r in specs.internal_rows_of(MAP_DIR):
            if r.get("state") == "SPEC_READY":
                prior_spec.add(int(r["va"], 16))
        for pat in (
            "linked-internal-M9R-*.jsonl",
            "linked-internal-dag-*.jsonl",
            "linked-internal-qemu-*.jsonl",
            "linked-internal-vtable-*.jsonl",
            "linked-internal-wave2-*.jsonl",
        ):
            for p in MAP_DIR.glob(pat):
                for ln in p.read_text(encoding="utf-8").splitlines():
                    if ln.strip():
                        row = json.loads(ln)
                        if row[1] == "S":
                            prior_spec.add(int(row[0], 16))
        self.assertEqual(set(vas) & prior_spec, set())

        # Exact VA-by-VA M9R shard parity + M1A..M2F export sync parity
        m9r_shard = json.loads((SHARDS_DIR / "M9R_residue.json").read_text(encoding="utf-8"))
        exp_loc, exp_dec, exp_spec = w3.compute_exact_m9r_function_counts(MAP_DIR, m9r_shard)
        self.assertEqual(m9r_shard["functions"]["located"], exp_loc)
        self.assertEqual(m9r_shard["functions"]["decompiled"], exp_dec)
        self.assertEqual(m9r_shard["functions"]["spec_ready"], exp_spec)

        for sp in sorted(SHARDS_DIR.glob("*.json")):
            sd = json.loads(sp.read_text(encoding="utf-8"))
            if sd["domain"] == "M9R":
                continue
            by_va: dict[str, str] = {}
            for ex in sd["exports"]:
                prev = by_va.get(ex["vaddr"])
                if prev is None or vprom.STATE_RANK[ex["state"]] > vprom.STATE_RANK[prev]:
                    by_va[ex["vaddr"]] = ex["state"]
            self.assertEqual(sd["functions"]["spec_ready"], sum(1 for v in by_va.values() if v == "SPEC_READY"))
            self.assertEqual(sd["functions"]["decompiled"], sum(1 for v in by_va.values() if v == "DECOMPILED"))

        # Receipt pin check
        if w3.DEFAULT_RECEIPT_PATH.exists():
            self.assertNotIn(b"\r\n", w3.DEFAULT_RECEIPT_PATH.read_bytes(), "receipt must use LF")
            rec = json.loads(w3.DEFAULT_RECEIPT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(rec["evidence"], "E9892")
            self.assertEqual(rec["m9r_total_spec_ready_promoted"], idx["m9r_total_spec_ready_promoted"])
            self.assertEqual(rec["exports_promoted_spec_ready"], len(rec["exports_promoted"]))
            exp_states: dict[tuple[str, str], tuple[str, list[str]]] = {}
            for sp in sorted(SHARDS_DIR.glob("*.json")):
                sd = json.loads(sp.read_text(encoding="utf-8"))
                for ex in sd.get("exports", []):
                    exp_states[(sp.name, ex["vaddr"])] = (ex["state"], list(ex.get("evidence", [])))
            for exp_row in rec["exports_promoted"]:
                outs = exp_row["outcomes"]
                self.assertEqual(len(outs), len(w3.PROFILES_V4))
                self.assertNotIn("U", outs)
                self.assertNotIn("V", outs)
                self.assertNotIn("S", outs)
                if exp_row["proof_class"] == "LIVE_VTABLE_V4_REPLAY":
                    self.assertGreaterEqual(outs.count("R"), 3)
                    self.assertGreaterEqual(outs[3:].count("R"), 2)
                st, ev = exp_states[(exp_row["shard_file"], exp_row["vaddr"])]
                self.assertEqual(st, "SPEC_READY")
                self.assertIn("E9892", ev)


class LiveUnicornWave3SpotCheckTests(unittest.TestCase):
    def test_3hop_constream_and_live_unicorn_spot_check(self) -> None:
        try:
            fw_dev_dir = ipc_mod.resolve_firmware_root(ROOT) / "0700_part_image" / "dev"
            snap_dir = vprom.resolve_snapshot_dir(None)
        except FileNotFoundError:
            self.skipTest("ILCE-6400 2.00 firmware tree or im_snapshot not present")

        mpr_path = fw_dev_dir / "nflasha15_unpacked" / "lib" / "libmpr.so"
        mpr_data = mpr_path.read_bytes()
        secs = img_scan.parse_sections(mpr_data)
        text_start, text_end = secs[".text"].addr, secs[".text"].addr + secs[".text"].size
        exidx_vas = img_scan.decode_exidx_functions(mpr_data, secs)
        init_ctors = img_scan.scan_init_array(mpr_data, secs)
        image = linked.LinkedImage(fw_dev_dir, "libmpr.so")

        inits_2hop = w2.find_constream_init_functions_2hop(mpr_data, exidx_vas, text_start, text_end)
        inits_3hop = w3.find_constream_init_functions_3hop(mpr_data, exidx_vas, text_start, text_end)
        self.assertGreater(len(inits_3hop), len(inits_2hop))

        mach = w3.LiveSnapshotMachineV4(fw_dev_dir, snap_dir, inits_3hop, init_ctors)
        self.assertEqual(mach.warmup_status["console_init_outcome"], "R")
        self.assertEqual(mach.warmup_status["console_global_init_outcome"], "R")
        self.assertGreaterEqual(mach.warmup_status["constream_inits_ok"], 150)
        self.assertEqual(mach.warmup_status["init_array_ok"], len(init_ctors))
        self.assertEqual(mach.warmup_status["init_array_failed"], 0)

        idx = json.loads((MAP_DIR / w3.WAVE3_INDEX_NAME).read_text(encoding="utf-8"))
        sample_rows = []
        for ln in (MAP_DIR / idx["parts"][0]["file"]).read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            row = json.loads(ln)
            if row[1] == "S" and row[2] == "LIVE_VTABLE_V4_REPLAY":
                sample_rows.append(row)
                if len(sample_rows) >= 10:
                    break
        self.assertEqual(len(sample_rows), 10)

        _, _, _, export_by_va = w3.load_post_wave2_states(MAP_DIR, SHARDS_DIR)
        method_to_vt, class_to_vt, _, _ = vprom.scan_real_vtables_and_classes(
            mpr_path, image, text_start, text_end, export_by_va
        )
        for row in sample_rows:
            va = int(row[0], 16)
            mode = row[5]
            vt_va = method_to_vt.get(va)
            outs = []
            any_u = False
            for prof in w3.PROFILES_V4:
                c, _sv, unb = mach.run_profile_v4(va, prof, mode=mode, vtable_va=vt_va)
                outs.append(c)
                any_u = any_u or unb
            out_str = "".join(outs)
            self.assertFalse(any_u)
            self.assertEqual(out_str, row[8], f"M9R VA 0x{va:08x} outcomes drifted")
            st, pcls = w3.classify_v4_target(va, out_str, False, any_u, set())
            self.assertEqual((st, pcls), ("S", "LIVE_VTABLE_V4_REPLAY"))

        # Spot-check 5 representative Wave 3 promoted exports
        spot_exports = [0x003CB9E4, 0x004CA02E, 0x004D5B2C, 0x00542A4C, 0x0054F0C4, 0x007B38FC]
        for va in spot_exports:
            vt_va = method_to_vt.get(va)
            sym = export_by_va.get(va)
            if vt_va is None and sym:
                cls = dag.parse_cpp_class_name(sym)
                if cls:
                    vt_va = class_to_vt.get(cls)
            outs = []
            any_u = False
            for prof in w3.PROFILES_V4:
                c, _sv, unb = mach.run_profile_v4(va, prof, mode="T", vtable_va=vt_va)
                outs.append(c)
                any_u = any_u or unb
            out_str = "".join(outs)
            self.assertFalse(any_u)
            st, pcls = w3.classify_v4_target(va, out_str, False, any_u, set())
            self.assertEqual((st, pcls), ("S", "LIVE_VTABLE_V4_REPLAY"), f"export 0x{va:08x} got {out_str}")


if __name__ == "__main__":
    unittest.main()
