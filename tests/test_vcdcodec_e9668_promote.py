"""Tests for E9668 curated active-denominator dashboard, ledgers, and live Unicorn replay."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import sys
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import cxd_mips32_isa as cxd  # noqa: E402
from tools.research import render_vcdcodec_status as renderer  # noqa: E402
from tools.research import vcdcodec_dashboard as dashboard  # noqa: E402
from tools.research import vcdcodec_e9668_promote as e9668  # noqa: E402
from tools.research import vcdcodec_indexer as indexer  # noqa: E402

ARTIFACTS = ROOT / "artifacts" / "tests"
SYN_SHA = "a" * 64


def _make_synthetic_map(tmp_dir: Path) -> tuple[dict[str, dict], dict, dict]:
    """Create a minimal valid 9-shard map + valid curation manifest."""
    shards: dict[str, dict] = {}
    for shard_id in indexer.SHARD_IDS:
        sh = indexer.SHARD_BY_ID[shard_id]
        shards[shard_id] = {
            "schema_version": 1,
            "shard": shard_id,
            "title": sh.title,
            "phase": sh.phase,
            "milestone": sh.milestone,
            "owner": "unassigned",
            "status": "UNMAPPED",
            "scope": {"anchors": 0, "containers": 0, "questions": 0},
            "items": {"anchors": [], "containers": [], "questions": []},
            "coverage": {
                "functions": {"total": 0, "unmapped": 0, "located": 0, "decompiled": 0, "spec_ready": 0},
                "strings": {"total": 0, "unmapped": 0, "located": 0, "decompiled": 0, "spec_ready": 0},
            },
            "notes": ["synthetic"],
        }
    shards["C2B"]["items"]["anchors"] = [{
        "id": "a1", "kind": "function", "address": "0x8000e6c0", "state": "SPEC_READY",
        "goal": "g", "note": "n", "source": ["E0815"], "auto": {},
    }]
    shards["C2B"]["items"]["questions"] = [{
        "id": "Q1", "kind": "question", "address": "0x8000e6c0", "state": "SPEC_READY",
        "goal": "g", "note": "n", "source": ["E0815"], "auto": {},
    }]
    shards["C9R"]["items"]["containers"] = [{
        "id": "sa_syn.bin", "kind": "container", "address": "0x62f2c000", "state": "DECOMPILED",
        "goal": "g", "note": "n", "source": ["E0881"], "auto": {},
    }]
    # 10 raw functions: 4 SPEC_READY, 1 DECOMPILED, 3 LOCATED, 2 UNMAPPED
    # 4 artifacts excluded: 2 UNMAPPED + 2 LOCATED -> 6 active functions (4 S, 1 D, 1 L, 0 U)
    shards["C9R"]["coverage"]["functions"] = {
        "total": 10, "unmapped": 2, "located": 3, "decompiled": 1, "spec_ready": 4,
    }
    shards["C9R"]["coverage"]["strings"] = {
        "total": 4, "unmapped": 0, "located": 1, "decompiled": 0, "spec_ready": 3,
    }
    for s in shards.values():
        for k in ("anchors", "containers", "questions"):
            s["scope"][k] = len(s["items"][k])

    base = {
        "schema_version": 1,
        "image": {
            "path": "vcd_firmware.bin", "sha256": SYN_SHA, "size": 64,
            "base": "0x80000000", "format": "MIPS32LE", "version": "SYN",
        },
        "sabin": {"total_files": 1, "magic": 1, "header_valid": 1, "parse_fail": 0, "zma": 0, "sa_avc": 0},
        "denominators": {"anchors": 1, "containers": 1, "questions": 1, "functions": 10, "strings": 4},
        "items": {"anchors": ["a1"], "containers": ["sa_syn.bin"], "questions": ["Q1"]},
        "shards": {
            s.id: {"title": s.title, "phase": s.phase, "milestone": s.milestone}
            for s in indexer.SHARDS
        },
    }

    art_rows = [
        ["0x80001004", "pos_sp_jr_ra_delay_slot", "0x27bd0020", "0x03e00008"],
        ["0x80001024", "pos_sp_jr_ra_delay_slot", "0x27bd0020", "0x03e00008"],
        ["0x80001044", "pos_sp_inline_epilogue", "0x27bd0010", "0x00000000"],
        ["0x80300000", "non_code_data_region", "0x00000000", "0x00000000"],
    ]
    art_text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in art_rows)
    art_blob = art_text.encode("utf-8")
    (tmp_dir / "curation-e9668-artifacts.jsonl").write_text(art_text, encoding="utf-8", newline="\n")

    curation = {
        "schema_version": 1,
        "evidence": "E9668",
        "image_sha256": SYN_SHA,
        "image_bytes": 64,
        "raw_functions": 10,
        "active_functions": 6,
        "excluded_functions_total": 4,
        "excluded_functions_by_category": {
            "pos_sp_jr_ra_delay_slot": 2,
            "pos_sp_inline_epilogue": 1,
            "pos_sp_other_branch_delay_slot": 0,
            "non_code_data_region": 1,
            "embedded_rtos_table": 0,
        },
        "excluded_functions_by_state": {
            "unmapped": 2,
            "located": 2,
            "decompiled": 0,
            "spec_ready": 0,
        },
        "excluded_ledger": {
            "file": "curation-e9668-artifacts.jsonl",
            "rows": 4,
            "bytes": len(art_blob),
            "sha256": hashlib.sha256(art_blob).hexdigest(),
        },
    }

    (tmp_dir / "denominators.json").write_text(json.dumps(base, indent=2) + "\n", encoding="utf-8", newline="\n")
    sdir = tmp_dir / "shards"
    sdir.mkdir(exist_ok=True)
    for sid, payload in shards.items():
        (sdir / indexer.SHARD_BY_ID[sid].file).write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    (tmp_dir / dashboard.CURATION_FILENAME).write_text(
        json.dumps(curation, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return shards, base, curation


class SyntheticCurationTests(unittest.TestCase):
    def setUp(self) -> None:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        self.dir = ARTIFACTS / f"vcdcodec-e9668-{uuid.uuid4().hex[:8]}"
        self.dir.mkdir()
        self.shards, self.base, self.curation = _make_synthetic_map(self.dir)

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_valid_curation_arithmetic_and_renderer_parity(self) -> None:
        res = dashboard.compute(self.shards, curation=self.curation)
        # Raw functions: (4*1.0 + 1*0.6 + 3*0.25 + 2*0.0) / 10 = 5.35 / 10 = 0.535
        self.assertAlmostEqual(res["metrics"]["functions"]["score"], 0.535, places=6)
        # Active functions: (4*1.0 + 1*0.6 + 1*0.25) / 6 = 4.85 / 6
        self.assertAlmostEqual(res["curated_metrics"]["functions"]["score"], 4.85 / 6.0, places=6)
        self.assertEqual(res["curated_metrics"]["functions"]["active_total"], 6)
        self.assertEqual(res["curated_metrics"]["functions"]["excluded"], 4)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = dashboard.main(["--check", "--out", str(self.dir)])
        self.assertEqual(code, 0, buf.getvalue())
        self.assertIn("curated active: 6 functions", buf.getvalue())

        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2), contextlib.redirect_stderr(buf2):
            code2 = dashboard.main(["--curated", "--out", str(self.dir)])
        self.assertEqual(code2, 0, buf2.getvalue())
        self.assertIn("curated active overall:", buf2.getvalue())

        doc = self.dir / "MAP.md"
        doc.write_text(
            f"# Head\n\n{renderer.BEGIN_MARKER}\nplaceholder\n{renderer.END_MARKER}\n",
            encoding="utf-8",
            newline="\n",
        )
        self.assertTrue(renderer.write(doc, self.dir))
        self.assertTrue(renderer.check(doc, self.dir))
        rendered = doc.read_text(encoding="utf-8")
        self.assertIn("raw /", rendered)
        self.assertIn("curated active", rendered)
        self.assertIn("Curated active denominator (E9668):", rendered)

    def test_rejects_excluding_promoted_states(self) -> None:
        bad = json.loads(json.dumps(self.curation))
        bad["excluded_functions_by_state"] = {"unmapped": 2, "located": 1, "decompiled": 1, "spec_ready": 0}
        with self.assertRaises(dashboard.DashboardError):
            dashboard.validate_curation(bad, self.base, self.shards, self.dir)

    def test_rejects_tampered_artifact_ledger_sha(self) -> None:
        p = self.dir / "curation-e9668-artifacts.jsonl"
        p.write_text(p.read_text(encoding="utf-8") + "\n", encoding="utf-8", newline="\n")
        with self.assertRaises(dashboard.DashboardError):
            dashboard.validate_curation(self.curation, self.base, self.shards, self.dir)

    def test_curated_flag_fails_closed_when_manifest_missing(self) -> None:
        (self.dir / dashboard.CURATION_FILENAME).unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = dashboard.main(["--curated", "--out", str(self.dir)])
        self.assertEqual(code, 1)
        # Default --check without --curated still passes cleanly
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2), contextlib.redirect_stderr(buf2):
            code2 = dashboard.main(["--check", "--out", str(self.dir)])
        self.assertEqual(code2, 0, buf2.getvalue())


class CommittedE9668OfflineTests(unittest.TestCase):
    def test_committed_e9668_ledgers_and_curation_verify(self) -> None:
        map_dir = ROOT / "docs" / "vcdcodec-map"
        summary = e9668.check_e9668_artifacts(map_dir)
        self.assertEqual(summary["excluded_artifacts"], 4978)
        self.assertEqual(summary["artifact_promoted_overlap"], 0)
        self.assertGreater(summary["fn_rows"], 0)
        self.assertGreater(summary["str_rows"], 1074)
        self.assertGreater(summary["curated_overall_pct"], summary["raw_overall_pct"])

    def test_dashboard_and_renderer_pass_on_committed_map(self) -> None:
        map_dir = ROOT / "docs" / "vcdcodec-map"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = dashboard.main(["--check", "--out", str(map_dir)])
        self.assertEqual(code, 0, buf.getvalue())
        self.assertTrue(renderer.check(ROOT / "docs" / "VCDCODEC_RESEARCH_MAP.md", map_dir))


class LiveUnicornE9668SpotTests(unittest.TestCase):
    def test_spot_verify_live_functions_and_strings(self) -> None:
        try:
            vcd_path = e9668.resolve_vcd_path()
        except FileNotFoundError:
            self.skipTest("vcd_firmware.bin not present on host")
        raw = vcd_path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), cxd.VCD_SHA256)
        raw_len = len(raw)
        words = struct.unpack(f"<{raw_len // 4}I", raw[: (raw_len // 4) * 4])

        map_dir = ROOT / "docs" / "vcdcodec-map"
        _fn_idx, fn_rows = e9668.read_e9668_fn_ledger(map_dir)
        rtos_writes, _ = e9668.build_rtos_mem_writes(words, raw_len)
        ucp_ready, ucp_idle, _ = e9668.build_ucp_hardware_banks(words)
        runner = cxd.UnicornCxdMipsRunner(raw)

        # Spot-check up to 2 functions per live method for 100% Python == Unicorn agreement
        by_method: dict[str, list[list]] = {}
        for row in fn_rows:
            m = row[4]
            if m != "REC_DAG_CLOSED":
                by_method.setdefault(m, []).append(row)
        checked = 0
        for m, rows in sorted(by_method.items()):
            for row in rows[:2]:
                va = int(row[0], 16)
                for tag, exp_v0_hex in zip(row[6], row[7]):
                    bank = ucp_ready if tag[0] == "R" else ucp_idle
                    prof = e9668.E9668_PROFILES[int(tag[1:])]
                    py_res = cxd.run_cxd_mips_py(
                        words, raw_len, va, *prof,
                        max_steps=3000, ucp_regs=bank, ucp_strict=True, mem_writes=rtos_writes,
                    )
                    uc_ok, uc_v0, _st = runner.run(
                        va, *prof,
                        max_steps=3000, mem_writes=rtos_writes, ucp_regs=bank, ucp_strict=True,
                    )
                    self.assertEqual(py_res["status"], "OK", f"{m} @ 0x{va:08x}")
                    self.assertTrue(uc_ok, f"Unicorn failed {m} @ 0x{va:08x}")
                    self.assertEqual(uc_v0, py_res["v0"])
                    self.assertEqual(hex(uc_v0), exp_v0_hex)
                    checked += 1
        self.assertGreater(checked, 0)

        # Spot-check live Unicorn string ledger entries
        _str_idx, str_rows = e9668.read_e9668_str_ledger(map_dir)
        by_sm: dict[str, list[list]] = {}
        for row in str_rows:
            by_sm.setdefault(row[1], []).append(row)
        self.assertIn("LUI_ADDIU", by_sm)
        self.assertIn("BR_DS_LUI_ADDIU", by_sm)
        self.assertIn("GP_ADDIU", by_sm)


if __name__ == "__main__":
    unittest.main()
