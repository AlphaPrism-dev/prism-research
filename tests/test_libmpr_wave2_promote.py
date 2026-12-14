#!/usr/bin/env python3
"""Tests for E9669 (Wave 2) 2-hop ConStream + .init_array warmup, acyclic split-vtable
& 3-level Fea-MMgr chain + real mp4lib callback-table C++ object-graph promoter."""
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

MAP_DIR = ROOT / "docs" / "libmpr-map"
SHARDS_DIR = MAP_DIR / "shards"


class Wave2PromoteUnitTests(unittest.TestCase):
    def test_classify_v3_target_fail_closed(self) -> None:
        rec_dag = {0x3000}
        # Never promote on NULL-guard / zero-object baselines alone (indices 0..2)
        self.assertEqual(
            w2.classify_v3_target(0x2000, "RRRFFFFFFFFFFFFF", False, False, set()),
            ("D", "LIVE_VTABLE_V3_PARTIAL"),
        )
        self.assertEqual(
            w2.classify_v3_target(0x2000, "RRFFFFFFFFFFFFFF", False, False, set()),
            ("D", "LIVE_VTABLE_V3_PARTIAL"),
        )
        # Never promote with only 1 non-trivial R even if baselines return R
        self.assertEqual(
            w2.classify_v3_target(0x2000, "RRRFRFFFFFFFFFFF", False, False, set()),
            ("D", "LIVE_VTABLE_V3_PARTIAL"),
        )
        # Never promote on unbound import ("U"), ABI violation ("V"), or disallowed syscall ("S")
        self.assertEqual(w2.classify_v3_target(0x2000, "RRRRRRRRRRRRRRUR", False, True, rec_dag), ("L", "NONE"))
        self.assertEqual(w2.classify_v3_target(0x2000, "RRRRRRRRRRRRRRVR", False, False, rec_dag), ("L", "NONE"))
        self.assertEqual(w2.classify_v3_target(0x2000, "RRRRRRRRRRRRRRSR", False, False, rec_dag), ("L", "NONE"))
        self.assertEqual(w2.classify_v3_target(0x3000, "FFFSSSFFFFFFFFFF", False, False, rec_dag), ("L", "NONE"))
        self.assertEqual(w2.classify_v3_target(0x3000, "FFFFFFFFFFFFFFFF", False, True, rec_dag), ("L", "NONE"))
        # Never promote on statically detected POSIX_IO_BLOCKED_PLT even if all 16 profiles return R (e.g. 0x004a9da4)
        self.assertEqual(
            w2.classify_v3_target(0x4A9DA4, "RRRRRRRRRRRRRRRR", False, False, rec_dag, has_blocked_plt=True),
            ("L", "NONE"),
        )
        self.assertEqual(
            w2.classify_v3_target(0x3000, "FFFFFFFFFFFFFFFF", False, False, rec_dag, has_blocked_plt=True),
            ("L", "NONE"),
        )
        # Valid LIVE_VTABLE_V3_REPLAY: >= 3 total R AND >= 2 non-trivial R (outs[3:])
        self.assertEqual(
            w2.classify_v3_target(0x2000, "FFFFFFFFFFFRRRFF", False, False, set()),
            ("S", "LIVE_VTABLE_V3_REPLAY"),
        )
        self.assertEqual(
            w2.classify_v3_target(0x2000, "RFFFRFRFFFFFFFFF", False, False, set()),
            ("S", "LIVE_VTABLE_V3_REPLAY"),
        )
        # Valid REC_DAG_CLOSED_V3 when strictly in Tarjan SCC closure without U/V/S
        self.assertEqual(
            w2.classify_v3_target(0x3000, "FFFFFFFFFFFFFFFF", False, False, rec_dag),
            ("S", "REC_DAG_CLOSED_V3"),
        )


class Wave2LedgerIntegrityTests(unittest.TestCase):
    def test_wave2_ledger_pins_disjointness_lf_and_shards(self) -> None:
        idx_path = MAP_DIR / w2.WAVE2_INDEX_NAME
        self.assertTrue(idx_path.exists(), f"missing {idx_path}")
        self.assertNotIn(b"\r\n", idx_path.read_bytes(), "index must use LF line endings")
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        self.assertEqual(idx["evidence"], "E9669")
        self.assertEqual(idx["library"], "libmpr")
        self.assertEqual(idx["image_sha256"], "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12")
        self.assertEqual(idx["total_functions_cfg"], 37576)
        self.assertEqual(len(idx["profiles"]), len(w2.PROFILES_V3))

        valid_classes = {"LIVE_VTABLE_V3_REPLAY", "REC_DAG_CLOSED_V3"}
        vas: list[int] = []
        spec_rows = 0
        dec_rows = 0
        for part in idx["parts"]:
            p_path = MAP_DIR / part["file"]
            self.assertTrue(p_path.exists(), f"missing {p_path}")
            raw = p_path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"{p_path.name} must use LF line endings")
            self.assertLess(len(raw), w2.MAX_PART_BYTES)
            self.assertEqual(len(raw), part["bytes"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), part["sha256"])
            lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), part["rows"])
            for ln in lines:
                row = json.loads(ln)
                va, state, proof_cls, outcomes = int(row[0], 16), row[1], row[2], row[8]
                vas.append(va)
                self.assertEqual(len(outcomes), len(w2.PROFILES_V3))
                self.assertNotIn("U", outcomes)
                self.assertNotIn("V", outcomes)
                self.assertNotIn("S", outcomes)
                if state == "S":
                    spec_rows += 1
                    self.assertIn(proof_cls, valid_classes)
                    if proof_cls == "LIVE_VTABLE_V3_REPLAY":
                        self.assertGreaterEqual(outcomes.count("R"), 3)
                        self.assertGreaterEqual(outcomes[3:].count("R"), 2)
                else:
                    self.assertEqual(state, "D")
                    self.assertEqual(proof_cls, "LIVE_VTABLE_V3_PARTIAL")
                    self.assertGreaterEqual(outcomes.count("R"), 2)
                    dec_rows += 1

        self.assertEqual(vas, sorted(vas))
        self.assertEqual(len(vas), len(set(vas)))
        # Ensure statically POSIX-I/O-calling 0x004a9da4 is strictly excluded from the Wave 2 ledger
        self.assertNotIn(0x004A9DA4, set(vas))
        self.assertEqual(spec_rows, idx["m9r_total_spec_ready_promoted"])
        self.assertEqual(dec_rows, idx["m9r_located_to_decompiled"])

        # Disjoint from all prior SPEC_READY ledgers (E2745, E2751, E9658, E9660, E9661)
        prior_spec: set[int] = set()
        for r in specs.internal_rows_of(MAP_DIR):
            if r.get("state") == "SPEC_READY":
                prior_spec.add(int(r["va"], 16))
        for pat in (
            "linked-internal-M9R-*.jsonl",
            "linked-internal-dag-*.jsonl",
            "linked-internal-qemu-*.jsonl",
            "linked-internal-vtable-*.jsonl",
        ):
            for p in MAP_DIR.glob(pat):
                for ln in p.read_text(encoding="utf-8").splitlines():
                    if ln.strip():
                        row = json.loads(ln)
                        if row[1] == "S":
                            prior_spec.add(int(row[0], 16))
        self.assertEqual(set(vas) & prior_spec, set())

        # Verify M1A..M2F shard function counts match unique export vaddr states exactly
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
        if w2.DEFAULT_RECEIPT_PATH.exists():
            self.assertNotIn(b"\r\n", w2.DEFAULT_RECEIPT_PATH.read_bytes(), "receipt must use LF")
            rec = json.loads(w2.DEFAULT_RECEIPT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(rec["evidence"], "E9669")
            self.assertEqual(rec["m9r_total_spec_ready_promoted"], idx["m9r_total_spec_ready_promoted"])
            self.assertEqual(rec["exports_promoted_spec_ready"], len(rec["exports_promoted"]))
            exp_states: dict[tuple[str, str], tuple[str, list[str]]] = {}
            for sp in sorted(SHARDS_DIR.glob("*.json")):
                sd = json.loads(sp.read_text(encoding="utf-8"))
                for ex in sd.get("exports", []):
                    exp_states[(sp.name, ex["vaddr"])] = (ex["state"], list(ex.get("evidence", [])))
            for exp_row in rec["exports_promoted"]:
                outs = exp_row["outcomes"]
                self.assertEqual(len(outs), len(w2.PROFILES_V3))
                self.assertNotIn("U", outs)
                self.assertNotIn("V", outs)
                self.assertNotIn("S", outs)
                if exp_row["proof_class"] == "LIVE_VTABLE_V3_REPLAY":
                    self.assertGreaterEqual(outs.count("R"), 3)
                    self.assertGreaterEqual(outs[3:].count("R"), 2)
                st, ev = exp_states[(exp_row["shard_file"], exp_row["vaddr"])]
                self.assertEqual(st, "SPEC_READY")
                self.assertIn("E9669", ev)


class LiveUnicornWave2SpotCheckTests(unittest.TestCase):
    def test_2hop_constream_init_array_and_live_unicorn_spot_check(self) -> None:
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

        # 1. 2-hop ConStream discovery strictly expands 1-hop discovery
        inits_1hop = vprom.find_constream_init_functions(mpr_data, exidx_vas, text_start, text_end)
        inits_2hop = w2.find_constream_init_functions_2hop(mpr_data, exidx_vas, text_start, text_end)
        self.assertGreater(len(inits_2hop), len(inits_1hop))

        # 2. Live Unicorn 2.1.4 warmup parity
        mach = w2.LiveSnapshotMachineV3(fw_dev_dir, snap_dir, inits_2hop, init_ctors)
        self.assertEqual(mach.warmup_status["console_init_outcome"], "R")
        self.assertEqual(mach.warmup_status["console_global_init_outcome"], "R")
        self.assertGreaterEqual(mach.warmup_status["constream_inits_ok"], 140)
        self.assertEqual(mach.warmup_status["init_array_ok"], len(init_ctors))
        self.assertEqual(mach.warmup_status["init_array_failed"], 0)

        # 3. Spot-check 10 promoted M9R LIVE_VTABLE_V3_REPLAY rows
        idx = json.loads((MAP_DIR / w2.WAVE2_INDEX_NAME).read_text(encoding="utf-8"))
        sample_rows = []
        for ln in (MAP_DIR / idx["parts"][0]["file"]).read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            row = json.loads(ln)
            if row[1] == "S" and row[2] == "LIVE_VTABLE_V3_REPLAY":
                sample_rows.append(row)
                if len(sample_rows) >= 10:
                    break
        self.assertEqual(len(sample_rows), 10)

        _, _, _, export_by_va = w2.load_post_e9661_states(MAP_DIR, SHARDS_DIR)
        method_to_vt, class_to_vt, ctors, _ = vprom.scan_real_vtables_and_classes(
            mpr_path, image, text_start, text_end, export_by_va
        )
        for row in sample_rows:
            va = int(row[0], 16)
            mode = row[5]
            vt_va = method_to_vt.get(va)
            outs = []
            any_u = False
            for prof in w2.PROFILES_V3:
                c, _sv, unb = mach.run_profile_v3(va, prof, mode=mode, vtable_va=vt_va)
                outs.append(c)
                any_u = any_u or unb
            out_str = "".join(outs)
            self.assertFalse(any_u)
            self.assertEqual(out_str, row[8], f"M9R VA 0x{va:08x} outcomes drifted")
            st, pcls = w2.classify_v3_target(va, out_str, False, any_u, set())
            self.assertEqual((st, pcls), ("S", "LIVE_VTABLE_V3_REPLAY"))

        # 4. Spot-check 5 representative Wave 2 promoted exports across distinct mechanisms
        #    (FinDvdMenu acyclic split-vt, PlayStill class-vt, FeaCore + FeaMediaAcsr 3-level chain, AviMMgrIf::NewUsbAviMMgr)
        spot_exports = [0x003916D0, 0x003CAF9C, 0x00522BDC, 0x00541314, 0x007A87E4]
        for va in spot_exports:
            vt_va = method_to_vt.get(va)
            ctor_va = None
            sym = export_by_va.get(va)
            if sym:
                cls = dag.parse_cpp_class_name(sym)
                if cls:
                    if vt_va is None:
                        vt_va = class_to_vt.get(cls)
                    ctor_va = ctors.get(cls)
            outs = []
            any_u = False
            for prof in w2.PROFILES_V3:
                c, _sv, unb = mach.run_profile_v3(va, prof, mode="T", vtable_va=vt_va, ctor_va=ctor_va)
                outs.append(c)
                any_u = any_u or unb
            out_str = "".join(outs)
            self.assertFalse(any_u)
            st, pcls = w2.classify_v3_target(va, out_str, False, any_u, set())
            self.assertEqual((st, pcls), ("S", "LIVE_VTABLE_V3_REPLAY"), f"export 0x{va:08x} got {out_str}")


if __name__ == "__main__":
    unittest.main()
