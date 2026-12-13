"""Tests for E9891 Wave 3 concolic Unicorn replay, strict fall-through REC_DAG_V2, and strings."""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import cxd_mips32_isa as cxd  # noqa: E402
from tools.research import render_vcdcodec_status as renderer  # noqa: E402
from tools.research import vcdcodec_dashboard as dashboard  # noqa: E402
from tools.research import vcdcodec_e9668_promote as e9668  # noqa: E402
from tools.research import vcdcodec_e9891_promote as e9891  # noqa: E402
from tools.research import vcdcodec_mips_replay as vr  # noqa: E402


class SyntheticRecDagV2Tests(unittest.TestCase):
    def test_accepts_pure_fallthrough_and_hoisted_prologue(self) -> None:
        # Layout at 0x80000000:
        #   fn1 (0x80000000..0x80000008): lui $v0, 0x1234; addiu $v0, $v0, 0x5678  (falls through to fn2)
        #   fn2 (0x80000008..0x80000024): lui $t0, 0x8000; addiu $sp,$sp,-0x10; sw $ra, 0($sp);
        #                                 jal 0x80000024; nop; lw $ra, 0($sp); jr $ra; addiu $sp,$sp,0x10
        #   fn3 (0x80000024..0x8000002c): jr $ra; nop  (seed live_spec_ready)
        words = (
            0x3C021234,  # 0x80000000: lui $v0, 0x1234
            0x24425678,  # 0x80000004: addiu $v0, $v0, 0x5678
            0x3C088000,  # 0x80000008: lui $t0, 0x8000  (hoisted before addiu $sp)
            0x27BDFFF0,  # 0x8000000c: addiu $sp, $sp, -0x10
            0xAFBF0000,  # 0x80000010: sw $ra, 0($sp)
            0x0C000009,  # 0x80000014: jal 0x80000024
            0x00000000,  # 0x80000018: nop
            0x8FBF0000,  # 0x8000001c: lw $ra, 0($sp)
            0x03E00008,  # 0x80000020: jr $ra
            0x27BD0010,  # 0x80000024: addiu $sp, $sp, 0x10 (delay slot! shift fn3 to 0x80000028)
            0x03E00008,  # 0x80000028: jr $ra
            0x00000000,  # 0x8000002c: nop
        )
        # Fix jal target to 0x80000028 -> (0x00000028 >> 2) = 0xA -> 0x0C00000A
        words = words[:5] + (0x0C00000A,) + words[6:]
        real_starts = [0x80000000, 0x80000008, 0x80000028]
        real_end = {0x80000000: 0x80000008, 0x80000008: 0x80000028, 0x80000028: 0x80000030}
        closed, meta = e9891.compute_strict_rec_dag_v2(real_starts, real_end, words, {0x80000028})
        self.assertIn(0x80000008, closed)
        self.assertIn(0x80000000, closed)
        self.assertEqual(meta[0x80000000]["kind"], "fallthrough")
        self.assertEqual(meta[0x80000008]["frame"], 0x10)

    def test_rejects_fallthrough_that_clobbers_callee_saved_or_uses_mtic(self) -> None:
        # Clobbers $s0 (reg 16) before falling through -> MUST be rejected!
        words_clobber = (
            0x3C101234,  # lui $s0, 0x1234
            0x03E00008,  # fn2: jr $ra
            0x00000000,  # nop
        )
        closed, _ = e9891.compute_strict_rec_dag_v2(
            [0x80000000, 0x80000004],
            {0x80000000: 0x80000004, 0x80000004: 0x8000000C},
            words_clobber,
            {0x80000004},
        )
        self.assertNotIn(0x80000000, closed)

        # Uses mtic (0x70000026) -> MUST be rejected!
        words_mtic = (
            0x70000026,
            0x03E00008,
            0x00000000,
        )
        closed2, _ = e9891.compute_strict_rec_dag_v2(
            [0x80000000], {0x80000000: 0x8000000C}, words_mtic, set()
        )
        self.assertNotIn(0x80000000, closed2)


class CommittedE9891OfflineTests(unittest.TestCase):
    def test_committed_e9891_ledgers_and_dashboard_verify(self) -> None:
        map_dir = ROOT / "docs" / "vcdcodec-map"
        summary = e9891.check_e9891_artifacts(map_dir)
        self.assertEqual(summary["artifact_overlap"], 0)
        self.assertGreater(summary["fn_rows"], 600)
        self.assertGreater(summary["curated_fn_pct"], 73.0)
        self.assertTrue(renderer.check(ROOT / "docs" / "VCDCODEC_RESEARCH_MAP.md", map_dir))
        vr.verify_shards_agree(map_dir)
        self.assertEqual(dashboard.main(["--check", "--out", str(map_dir)]), 0)


class LiveUnicornE9891SpotTests(unittest.TestCase):
    def test_spot_verify_concolic_live_rows_and_spec_ready_opcode_audit(self) -> None:
        try:
            vcd_path = e9668.resolve_vcd_path()
        except FileNotFoundError:
            self.skipTest("vcd_firmware.bin not present on host")
        raw = vcd_path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), cxd.VCD_SHA256)
        raw_len = len(raw)
        words = struct.unpack(f"<{raw_len // 4}I", raw[: (raw_len // 4) * 4])

        map_dir = ROOT / "docs" / "vcdcodec-map"
        _idx, fn_rows = e9891.read_e9891_fn_ledger(map_dir)
        base_writes, _ = e9891.build_wave3_mem_writes(words, raw_len)
        ucp_ready, _idle, _ = e9668.build_ucp_hardware_banks(words)
        runner = cxd.UnicornCxdMipsRunner(raw)

        # 1. Full-span opcode audit on EVERY SPEC_READY row in E9891: 0 disallowed ops!
        spec_checked = 0
        for row in fn_rows:
            if row[1] != "S":
                continue
            va = int(row[0], 16)
            sz = int(row[3])
            off = va - cxd.IMAGE_BASE
            for i in range(sz // 4):
                w = words[(off >> 2) + i]
                op = (w >> 26) & 0x3F
                rs = (w >> 21) & 0x1F
                fn = w & 0x3F
                self.assertNotIn(op, (0x10, 0x1A, 0x2C), f"disallowed op at 0x{va + i*4:08x}")
                self.assertNotIn(w, (0x70000000, 0x7000003F), f"halt/sdbbp at 0x{va + i*4:08x}")
                if op == 0:
                    self.assertNotIn(fn, (0x09, 0x0C, 0x0D), f"jalr/sys/brk at 0x{va + i*4:08x}")
                    if fn == 0x08:
                        self.assertEqual(rs, 31, f"indirect jr at 0x{va + i*4:08x}")
                if op == 0x1C:
                    self.assertNotIn(fn, (0x24, 0x26), f"mtic/mfic at 0x{va + i*4:08x}")
            spec_checked += 1
        self.assertGreater(spec_checked, 350)

        # 2. Live Unicorn 2.1.4 spot-check up to 3 rows per concolic live method
        by_method: dict[str, list[list]] = {}
        for row in fn_rows:
            if row[4] != "REC_DAG_V2":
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
                        max_steps=3000, ucp_regs=ucp_ready, ucp_strict=True, mem_writes=mw,
                        ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS,
                    )
                    uc_ok, uc_v0, _st = runner.run(
                        va, a0, a1, a2, a3, 0, 0, 0,
                        max_steps=3000, mem_writes=mw, ucp_regs=ucp_ready, ucp_strict=True,
                        ucp_fifo_ready_regs=e9668.READY_BIT0_UCP_REGS,
                    )
                    self.assertEqual(py_res["status"], "OK", f"{m} @ 0x{va:08x}")
                    self.assertTrue(uc_ok, f"Unicorn failed {m} @ 0x{va:08x}")
                    self.assertEqual(uc_v0, py_res["v0"])
                    self.assertEqual(hex(uc_v0), exp_v0)
                    live_checked += 1
        self.assertGreater(live_checked, 0)


if __name__ == "__main__":
    unittest.main()
