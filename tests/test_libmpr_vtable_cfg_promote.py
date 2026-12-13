#!/usr/bin/env python3
"""Tests for E9661 recursive-descent CFG + full im.elf snapshot + 2-level vtable promoter."""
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
from tools.research import libmpr_qemu_live_promote as qprom
from tools.research import libmpr_qemu_ipc_trace as ipc_mod
from tools.research import libmpr_vtable_cfg_promote as vprom

MAP_DIR = ROOT / "docs" / "libmpr-map"
SHARDS_DIR = MAP_DIR / "shards"


class VtableCfgPromoteUnitTests(unittest.TestCase):
    def test_classify_v2_target_fail_closed(self) -> None:
        rec_dag = {0x3000}
        # Never promote on NULL-guard early return alone (RRFFFF)
        self.assertEqual(vprom.classify_v2_target(0x2000, "RRFFFF", False, False, rec_dag), ("D", "LIVE_VTABLE_PARTIAL"))
        # Never promote on unbound import or ABI violation
        self.assertEqual(vprom.classify_v2_target(0x2000, "RRRRUR", False, True, rec_dag), ("L", "NONE"))
        self.assertEqual(vprom.classify_v2_target(0x2000, "RRRRVR", False, False, rec_dag), ("L", "NONE"))
        self.assertEqual(vprom.classify_v2_target(0x3000, "RRRRUR", False, True, rec_dag), ("L", "NONE"))
        # Never promote on disallowed syscall / unsupported ioctl ("S")
        self.assertEqual(vprom.classify_v2_target(0x2000, "FFSRRR", False, False, rec_dag), ("L", "NONE"))
        self.assertEqual(vprom.classify_v2_target(0x2000, "RRSSSS", False, False, rec_dag), ("L", "NONE"))
        self.assertEqual(vprom.classify_v2_target(0x3000, "SSSSSS", False, False, rec_dag), ("L", "NONE"))
        self.assertEqual(vprom.classify_v2_target(0x3000, "SSFFFF", False, False, rec_dag), ("L", "NONE"))
        # POSIX/device/thread I/O PLT filter
        self.assertTrue(vprom.has_blocked_posix_io_plt(("open", "close")))
        self.assertTrue(vprom.has_blocked_posix_io_plt(("lseek64",)))
        self.assertTrue(vprom.has_blocked_posix_io_plt(("pthread_create",)))
        self.assertFalse(vprom.has_blocked_posix_io_plt(("memcpy", "memset", "_Znwj", "_ZdlPv")))
        # Valid LIVE_VTABLE_REPLAY across non-trivial 2-level vtable/stateful profiles
        self.assertEqual(vprom.classify_v2_target(0x2000, "FFFRRR", False, False, set()), ("S", "LIVE_VTABLE_REPLAY"))
        self.assertEqual(vprom.classify_v2_target(0x2000, "RFFRFR", False, False, set()), ("S", "LIVE_VTABLE_REPLAY"))
        # Valid REC_DAG_CLOSED when in strict Tarjan SCC closure
        self.assertEqual(vprom.classify_v2_target(0x3000, "FFFFFF", False, False, rec_dag), ("S", "REC_DAG_CLOSED"))

    def test_parse_libmpr_rw_and_bss(self) -> None:
        entries = [
            {"start": 0x06DB7000, "end": 0x079B7000, "perms": "r-xp", "offset": 0, "path": "/usr/lib/libmpr.so"},
            {"start": 0x079B7000, "end": 0x079BE000, "perms": "---p", "offset": 0xC00000, "path": "/usr/lib/libmpr.so"},
            {"start": 0x079BE000, "end": 0x079E6000, "perms": "rw-p", "offset": 0xBFF000, "path": "/usr/lib/libmpr.so"},
            {"start": 0x079E6000, "end": 0x07AB1000, "perms": "rw-p", "offset": 0, "path": ""},
        ]
        rw, bss = vprom.parse_libmpr_rw_and_bss(entries)
        self.assertEqual(rw, 0x079BE000)
        self.assertEqual(bss, 0x079E6000)

    def test_sync_domain_function_counts_from_exports(self) -> None:
        shard = {
            "domain": "M2B",
            "exports": [
                {"vaddr": "0x00100000", "state": "SPEC_READY"},
                {"vaddr": "0x00100000", "state": "DECOMPILED"},  # alias of same VA -> SPEC_READY wins
                {"vaddr": "0x00100020", "state": "DECOMPILED"},
            ],
            "functions": {"total": 2, "unmapped": 0, "located": 0, "decompiled": 2, "spec_ready": 0},
        }
        delta = vprom.sync_domain_function_counts_from_exports(shard)
        self.assertEqual(delta, {"unmapped": 0, "located": 0, "decompiled": -1, "spec_ready": 1})
        self.assertEqual(shard["functions"]["spec_ready"], 1)
        self.assertEqual(shard["functions"]["decompiled"], 1)
        # Fail-closed on total mismatch
        bad = {
            "domain": "M2B",
            "exports": [{"vaddr": "0x00100000", "state": "SPEC_READY"}],
            "functions": {"total": 2, "unmapped": 0, "located": 0, "decompiled": 2, "spec_ready": 0},
        }
        with self.assertRaises(RuntimeError):
            vprom.sync_domain_function_counts_from_exports(bad)


class VtableCfgLedgerIntegrityTests(unittest.TestCase):
    def test_vtable_ledger_pins_disjointness_and_shards(self) -> None:
        idx_path = MAP_DIR / vprom.VTABLE_INDEX_NAME
        self.assertTrue(idx_path.exists(), f"missing {idx_path}")
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        self.assertEqual(idx["evidence"], "E9661")
        self.assertEqual(idx["image_sha256"], "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12")
        self.assertEqual(idx["total_functions_cfg"], 37576)

        valid_classes = {"LIVE_VTABLE_REPLAY", "REC_DAG_CLOSED"}
        vas: list[int] = []
        spec_rows = 0
        dec_rows = 0
        for part in idx["parts"]:
            p_path = MAP_DIR / part["file"]
            self.assertTrue(p_path.exists(), f"missing {p_path}")
            raw = p_path.read_bytes()
            self.assertLess(len(raw), vprom.MAX_PART_BYTES)
            self.assertEqual(len(raw), part["bytes"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), part["sha256"])
            lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), part["rows"])
            for ln in lines:
                row = json.loads(ln)
                va, state, proof_cls, outcomes = int(row[0], 16), row[1], row[2], row[8]
                vas.append(va)
                self.assertNotIn("U", outcomes)
                self.assertNotIn("V", outcomes)
                if state == "S":
                    self.assertNotIn("S", outcomes)
                    spec_rows += 1
                    self.assertIn(proof_cls, valid_classes)
                else:
                    self.assertEqual(state, "D")
                    self.assertEqual(proof_cls, "LIVE_VTABLE_PARTIAL")
                    dec_rows += 1

        self.assertEqual(vas, sorted(vas))
        self.assertEqual(len(vas), len(set(vas)))
        self.assertEqual(spec_rows, idx["m9r_total_spec_ready_promoted"])
        self.assertEqual(dec_rows, idx["m9r_located_to_decompiled"])

        # Disjoint from prior SPEC_READY ledgers (E2745, E2751, E9658, E9660)
        prior_spec: set[int] = set()
        for r in specs.internal_rows_of(MAP_DIR):
            if r.get("state") == "SPEC_READY":
                prior_spec.add(int(r["va"], 16))
        for pat in ("linked-internal-M9R-*.jsonl", "linked-internal-dag-*.jsonl", "linked-internal-qemu-*.jsonl"):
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
        if vprom.DEFAULT_RECEIPT_PATH.exists():
            rec = json.loads(vprom.DEFAULT_RECEIPT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(rec["m9r_total_spec_ready_promoted"], idx["m9r_total_spec_ready_promoted"])
            self.assertEqual(rec["exports_promoted_spec_ready"], len(rec["exports_promoted"]))
            for exp_row in rec["exports_promoted"]:
                self.assertNotIn("U", exp_row["outcomes"])
                self.assertNotIn("V", exp_row["outcomes"])
                self.assertNotIn("S", exp_row["outcomes"])


class LiveUnicornVtableSpotCheckTests(unittest.TestCase):
    def test_cfg_literal_pool_fix_and_live_unicorn_spot_check(self) -> None:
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
        image = linked.LinkedImage(fw_dev_dir, "libmpr.so")

        # 1. Verify 0x0093aaa0 has NO phantom SVC under recursive-descent CFG (was false positive in linear sweep)
        sub_vas = sorted({0x0093AAA0, 0x0093AB54, 0x00715C88, 0x00715DA0})
        cfg = vprom.disassemble_all_functions_cfg(image, sub_vas, text_end)
        self.assertFalse(cfg[0x0093AAA0].has_svc)
        self.assertFalse(cfg[0x0093AAA0].has_indirect_branch)
        self.assertFalse(cfg[0x00715C88].has_indirect_branch)

        # 2. Live Unicorn 2.1.4 warmup + spot-check 10 LIVE_VTABLE_REPLAY rows from linked-internal-vtable-01.jsonl
        constream_inits = vprom.find_constream_init_functions(mpr_data, exidx_vas, text_start, text_end)
        mach = vprom.LiveSnapshotMachineV2(fw_dev_dir, snap_dir, constream_inits)
        self.assertEqual(mach.warmup_status["console_init_outcome"], "R")
        self.assertEqual(mach.warmup_status["console_global_init_outcome"], "R")
        self.assertGreaterEqual(mach.warmup_status["constream_inits_ok"], 90)

        # Verify 10 promoted LIVE_VTABLE_REPLAY rows reproduce cleanly in Unicorn
        idx = json.loads((MAP_DIR / vprom.VTABLE_INDEX_NAME).read_text(encoding="utf-8"))
        sample_rows = []
        for ln in (MAP_DIR / idx["parts"][0]["file"]).read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            row = json.loads(ln)
            if row[1] == "S" and row[2] == "LIVE_VTABLE_REPLAY":
                sample_rows.append(row)
                if len(sample_rows) >= 10:
                    break
        self.assertEqual(len(sample_rows), 10)
        _, _, _, export_by_va = vprom.load_post_e9660_states(MAP_DIR, SHARDS_DIR)
        method_to_vt, class_to_vt, ctors, _ = vprom.scan_real_vtables_and_classes(
            mpr_path, image, text_start, text_end, export_by_va
        )
        for row in sample_rows:
            va = int(row[0], 16)
            mode = row[5]
            vt_va = method_to_vt.get(va)
            outs = []
            any_u = False
            for prof in vprom.PROFILES_V2:
                c, _sv, unb = mach.run_profile(va, prof, mode=mode, vtable_va=vt_va)
                outs.append(c)
                any_u = any_u or unb
            out_str = "".join(outs)
            self.assertFalse(any_u)
            self.assertNotIn("U", out_str)
            self.assertNotIn("V", out_str)
            st, pcls = vprom.classify_v2_target(va, out_str, False, any_u, set())
            self.assertEqual((st, pcls), ("S", "LIVE_VTABLE_REPLAY"), f"VA 0x{va:08x} got {out_str}")


if __name__ == "__main__":
    unittest.main()
