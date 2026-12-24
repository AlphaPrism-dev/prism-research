"""Tests for E9895 Wave 4 SPU boot-warmup concolic replay, REC_DAG_V3, and curated strings."""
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
from tools.research import vcdcodec_e9895_promote as e9895  # noqa: E402
from tools.research import vcdcodec_mips_replay as vr  # noqa: E402
from tests.test_vcdcodec_e9668_promote import ARTIFACTS, SYN_SHA, _make_synthetic_map  # noqa: E402


class SyntheticStringCurationTests(unittest.TestCase):
    def setUp(self) -> None:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        self.dir = ARTIFACTS / f"vcdcodec-e9895-{uuid.uuid4().hex[:8]}"
        self.dir.mkdir()
        self.shards, self.base, self.fn_cur = _make_synthetic_map(self.dir)
        # Synthetic map has 4 strings: 3 SPEC_READY, 1 LOCATED, 0 UNMAPPED
        # Exclude 1 unreferenced duplicate header literal (1 LOCATED) -> 3 active strings (3/3 = 100%)
        str_rows = [["0x80180000", "unreferenced_duplicate_header_literal", "dup_of=0x80170000"]]
        str_text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in str_rows)
        str_blob = str_text.encode("utf-8")
        (self.dir / "curation-e9895-strings.jsonl").write_bytes(str_blob)
        self.str_cur = {
            "schema_version": 1,
            "evidence": "E9895",
            "image_sha256": SYN_SHA,
            "image_bytes": 64,
            "raw_strings": 4,
            "active_strings": 3,
            "excluded_strings_total": 1,
            "excluded_strings_by_category": {
                "unreferenced_duplicate_header_literal": 1,
                "in_text_instruction_coincidence": 0,
            },
            "excluded_strings_by_state": {
                "unmapped": 0,
                "located": 1,
                "decompiled": 0,
                "spec_ready": 0,
            },
            "excluded_ledger": {
                "file": "curation-e9895-strings.jsonl",
                "rows": 1,
                "bytes": len(str_blob),
                "sha256": hashlib.sha256(str_blob).hexdigest(),
            },
        }
        (self.dir / dashboard.STRING_CURATION_FILENAME).write_text(
            json.dumps(self.str_cur, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_valid_string_curation_arithmetic_and_renderer(self) -> None:
        res = dashboard.compute(self.shards, curation=self.fn_cur, string_curation=self.str_cur)
        self.assertAlmostEqual(res["metrics"]["strings"]["score"], 3.25 / 4.0, places=6)
        self.assertAlmostEqual(res["curated_metrics"]["strings"]["score"], 1.0, places=6)
        self.assertEqual(res["curated_metrics"]["strings"]["active_total"], 3)
        self.assertEqual(res["curated_metrics"]["strings"]["excluded"], 1)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = dashboard.main(["--check", "--out", str(self.dir)])
        self.assertEqual(code, 0, buf.getvalue())
        self.assertIn("3 strings [-1 per E9895]", buf.getvalue())

        doc = self.dir / "MAP.md"
        doc.write_text(
            f"# Head\n\n{renderer.BEGIN_MARKER}\nplaceholder\n{renderer.END_MARKER}\n",
            encoding="utf-8",
            newline="\n",
        )
        self.assertTrue(renderer.write(doc, self.dir))
        self.assertTrue(renderer.check(doc, self.dir))
        rendered = doc.read_text(encoding="utf-8")
        self.assertIn("Curated active denominator (E9668 + E9895):", rendered)

    def test_rejects_excluding_spec_ready_string_or_tampered_sha(self) -> None:
        bad = json.loads(json.dumps(self.str_cur))
        bad["excluded_strings_by_state"] = {"unmapped": 0, "located": 0, "decompiled": 0, "spec_ready": 1}
        with self.assertRaises(dashboard.DashboardError):
            dashboard.validate_string_curation(bad, self.base, self.shards, self.dir)

        p = self.dir / "curation-e9895-strings.jsonl"
        p.write_text(p.read_text(encoding="utf-8") + "\n", encoding="utf-8", newline="\n")
        with self.assertRaises(dashboard.DashboardError):
            dashboard.validate_string_curation(self.str_cur, self.base, self.shards, self.dir)


class SyntheticRecDagV3Tests(unittest.TestCase):
    def test_accepts_shrinkwrapped_s1_and_live_assert_s2_only_when_live_pooled(self) -> None:
        # fn1 (0x80000000..0x80000030): shrink-wrapped early exit before addiu $sp,-0x10 (Tier S1)
        #   0x00: beqz $a0, +9 (0x28)
        #   0x04: move $v0, $zero
        #   0x08: addiu $sp, $sp, -0x10
        #   0x0c: sw $ra, 0($sp)
        #   0x10: jal 0x80000030 (fn2 seed)
        #   0x14: nop
        #   0x18: lw $ra, 0($sp)
        #   0x1c: jr $ra
        #   0x20: addiu $sp, $sp, 0x10
        #   0x24: nop
        #   0x28: jr $ra
        #   0x2c: nop
        # fn2 (0x80000030..0x80000038): jr $ra; nop (seed)
        # fn3 (0x80000038..0x80000058): calls cold assert 0x80006cec + break 7 (Tier S2)
        words = (
            0x10800009,  # 0x00: beqz $a0, 0x28
            0x00001021,  # 0x04: move $v0, $zero
            0x27BDFFF0,  # 0x08: addiu $sp, $sp, -0x10
            0xAFBF0000,  # 0x0c: sw $ra, 0($sp)
            0x0C00000C,  # 0x10: jal 0x80000030
            0x00000000,  # 0x14: nop
            0x8FBF0000,  # 0x18: lw $ra, 0($sp)
            0x03E00008,  # 0x1c: jr $ra
            0x27BD0010,  # 0x20: addiu $sp, $sp, 0x10
            0x00000000,  # 0x24: nop
            0x03E00008,  # 0x28: jr $ra
            0x00000000,  # 0x2c: nop
            0x03E00008,  # 0x30: jr $ra (fn2)
            0x00000000,  # 0x34: nop
            0x27BDFFF0,  # 0x38: addiu $sp, $sp, -0x10 (fn3)
            0xAFBF0000,  # 0x3c: sw $ra, 0($sp)
            0x0C001B3B,  # 0x40: jal 0x80006cec (cold assert)
            0x00000000,  # 0x44: nop
            0x0007000D,  # 0x48: break 7 (GCC div0 trap)
            0x8FBF0000,  # 0x4c: lw $ra, 0($sp)
            0x03E00008,  # 0x50: jr $ra
            0x27BD0010,  # 0x54: addiu $sp, $sp, 0x10
        )
        starts = [0x80000000, 0x80000030, 0x80000038]
        ends = {0x80000000: 0x80000030, 0x80000030: 0x80000038, 0x80000038: 0x80000058}
        # Without fn3 in live_verified_pure_pool: fn1 closes (S1), fn3 MUST NOT close!
        closed_no_live, meta1 = e9895.compute_strict_rec_dag_v3(starts, ends, words, {0x80000030}, set())
        self.assertIn(0x80000000, closed_no_live)
        self.assertEqual(meta1[0x80000000]["tier"], "S1")
        self.assertNotIn(0x80000038, closed_no_live)

        # With fn3 in live_verified_pure_pool: fn3 closes as Tier S2!
        closed_with_live, meta2 = e9895.compute_strict_rec_dag_v3(starts, ends, words, {0x80000030}, {0x80000038})
        self.assertIn(0x80000038, closed_with_live)
        self.assertEqual(meta2[0x80000038]["tier"], "S2")


class CommittedE9895OfflineTests(unittest.TestCase):
    def test_committed_e9895_ledgers_curation_and_dashboard_verify(self) -> None:
        map_dir = ROOT / "docs" / "vcdcodec-map"
        summary = e9895.check_e9895_artifacts(map_dir)
        self.assertEqual(summary["fn_artifact_overlap"], 0)
        self.assertEqual(summary["str_curation_overlap"], 0)
        self.assertGreater(summary["fn_rows"], 300)
        self.assertGreater(summary["str_new_rows"], 10)
        self.assertGreater(summary["curated_str_pct"], 97.0)
        self.assertGreater(summary["curated_fn_pct"], 75.0)
        self.assertTrue(renderer.check(ROOT / "docs" / "VCDCODEC_RESEARCH_MAP.md", map_dir))
        vr.verify_shards_agree(map_dir)
        self.assertEqual(dashboard.main(["--check", "--out", str(map_dir)]), 0)
        self.assertEqual(dashboard.main(["--curated", "--out", str(map_dir)]), 0)


class LiveUnicornE9895SpotTests(unittest.TestCase):
    def test_full_span_spec_ready_opcode_audit_and_live_unicorn_replays(self) -> None:
        try:
            vcd_path = e9668.resolve_vcd_path()
        except FileNotFoundError:
            self.skipTest("vcd_firmware.bin not present on host")
        raw = vcd_path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), cxd.VCD_SHA256)
        raw_len = len(raw)
        words = struct.unpack(f"<{raw_len // 4}I", raw[: (raw_len // 4) * 4])

        map_dir = ROOT / "docs" / "vcdcodec-map"
        _idx, fn_rows = e9895.read_e9895_fn_ledger(map_dir)
        base_writes, _ = e9895.build_wave4_mem_writes(raw, words, raw_len)
        ucp_ready, _idle, _ = e9668.build_ucp_hardware_banks(words)
        runner = cxd.UnicornCxdMipsRunner(raw)

        # 1. Full-span opcode audit on EVERY E9895 SPEC_READY row: 0 disallowed ops!
        spec_checked = 0
        for row in fn_rows:
            if row[1] != "S":
                continue
            va = int(row[0], 16)
            sz = int(row[3])
            method = row[4]
            off = va - cxd.IMAGE_BASE
            for i in range(sz // 4):
                w = words[(off >> 2) + i]
                op = (w >> 26) & 0x3F
                rs = (w >> 21) & 0x1F
                fn = w & 0x3F
                imm = w & 0xFFFF
                self.assertNotIn(op, (0x10, 0x1A, 0x2C), f"disallowed op at 0x{va + i*4:08x}")
                self.assertNotIn(w, (0x70000000, 0x7000003F), f"halt/sdbbp at 0x{va + i*4:08x}")
                self.assertFalse(op == 0x0F and 0xB000 <= imm < 0xC000, f"mmio lui at 0x{va + i*4:08x}")
                if op == 0:
                    self.assertNotIn(fn, (0x09, 0x0C), f"jalr/syscall at 0x{va + i*4:08x}")
                    if fn == 0x0D:
                        self.assertIn("LIVE_ASSERT", method, f"break in non-S2 row at 0x{va + i*4:08x}")
                        self.assertEqual(w, e9895.GCC_DIV0_BREAK7_WORD, f"non-break7 at 0x{va + i*4:08x}")
                    if fn == 0x08:
                        self.assertEqual(rs, 31, f"indirect jr at 0x{va + i*4:08x}")
                if op == 0x1C:
                    self.assertNotIn(fn, (0x24, 0x26), f"mtic/mfic at 0x{va + i*4:08x}")
            spec_checked += 1
        self.assertGreater(spec_checked, 200)

        # 2. Live Unicorn 2.1.4 spot-check up to 3 rows per live Wave 4 method
        by_method: dict[str, list[list]] = {}
        for row in fn_rows:
            if row[6] and isinstance(row[6][0], list):
                by_method.setdefault(row[4], []).append(row)
        live_checked = 0
        for m, rows in sorted(by_method.items()):
            for row in rows[:3]:
                va = int(row[0], 16)
                for (arg_hex, patch_pairs), exp_v0 in zip(row[6], row[7]):
                    a0, a1, a2, a3 = (int(x, 16) for x in arg_hex)
                    mw = base_writes + tuple(
                        (int(a, 16), struct.pack("<I", int(v, 16))) for a, v in patch_pairs
                    )
                    py_res = cxd.run_cxd_mips_py(
                        words, raw_len, va, a0, a1, a2, a3, 0, 0, 0,
                        max_steps=8000, ucp_regs=ucp_ready, ucp_strict=True, mem_writes=mw,
                        ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS, cp0_unicorn_parity=True,
                    )
                    uc_ok, uc_v0, uc_st = runner.run(
                        va, a0, a1, a2, a3, 0, 0, 0,
                        max_steps=8000, mem_writes=mw, ucp_regs=ucp_ready, ucp_strict=True,
                        ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS,
                    )
                    self.assertEqual(py_res["status"], "OK", f"{m} @ 0x{va:08x}")
                    self.assertTrue(uc_ok, f"Unicorn failed {m} @ 0x{va:08x}")
                    self.assertEqual(uc_v0, py_res["v0"])
                    self.assertEqual(uc_st.ic, 1)
                    self.assertEqual(hex(uc_v0), exp_v0)
                    live_checked += 1
        self.assertGreater(live_checked, 0)

        # 3. Verify STRIDE16_TABLE_CALL strings in strings-e9895-01.jsonl
        _sidx, srows = e9895.read_e9895_str_ledger(map_dir)
        stride_rows = [r for r in srows if r[1] == "STRIDE16_TABLE_CALL"]
        self.assertEqual(len(stride_rows), 15)

        # 4. Exhaustive w<=4096 zero-ref check on ALL curation-e9895-strings.jsonl VAs
        cur_vas = {
            int(json.loads(ln)[0], 16)
            for ln in (map_dir / e9895.STR_CURATION_LEDGER_NAME).read_text(encoding="utf-8").splitlines()
            if ln.strip()
        }
        self.assertTrue(cur_vas.isdisjoint(set(words)))
        for a, b in e9895.EXEC_TEXT_RANGES:
            last_lui: dict[int, tuple[int, int]] = {}
            for i in range(a >> 2, b >> 2):
                w = words[i]
                op = (w >> 26) & 0x3F
                rs = (w >> 21) & 0x1F
                rt = (w >> 16) & 0x1F
                imm = w & 0xFFFF
                if op == 0x0F:
                    last_lui[rt] = (i, imm << 16)
                elif op in (0x09, 0x20, 0x24, 0x23) and rs in last_lui and i - last_lui[rs][0] <= 4096:
                    tgt = (last_lui[rs][1] + cxd._s16(imm)) & cxd.MASK
                    self.assertNotIn(tgt, cur_vas, f"referenced string 0x{tgt:08x} excluded!")
                elif op == 0x0D and rs in last_lui and i - last_lui[rs][0] <= 4096:
                    tgt = (last_lui[rs][1] | imm) & cxd.MASK
                    self.assertNotIn(tgt, cur_vas, f"referenced string 0x{tgt:08x} excluded!")


if __name__ == "__main__":
    unittest.main()
