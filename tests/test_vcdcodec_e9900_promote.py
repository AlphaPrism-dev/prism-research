"""Tests for E9900 Wave 4b MBP boot-warmup Concolic V5, REC_DAG_V4, and live hoisted strings."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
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
from tools.research import vcdcodec_e9900_promote as e9900  # noqa: E402
from tools.research import vcdcodec_mips_replay as vr  # noqa: E402


class SyntheticRecDagV4Tests(unittest.TestCase):
    def test_accepts_div0_break07_and_cold_log_only_when_live_pooled(self) -> None:
        # fn0 (0x80000000..0x80000008): seed jr $ra; nop
        # fn1 (0x80000008..0x80000028): guarded divu + beql + break 0,7 (0x000001cd) -> Tier S2
        # fn2 (0x80000028..0x80000050): cold-block addiu $a1,$zero,7 + jal 0x8011b528 -> Tier S2
        # fn3 (0x80000050..0x80000074): non-cold jal 0x8011b528 ($a1=3, no abort) -> MUST REJECT
        # fn4 (0x80000074..0x80000088): unguarded break 0,7 (no div/branch before) -> MUST REJECT
        words = (
            # fn0: 0x00..0x08
            0x03E00008,  # 0x00: jr $ra
            0x00000000,  # 0x04: nop
            # fn1: 0x08..0x28
            0x0085001B,  # 0x08: divu $a0, $a1
            0x50A00001,  # 0x0c: beql $a1, $zero, 0x14
            0x000001CD,  # 0x10: break 0, 7
            0x00001012,  # 0x14: mflo $v0
            0x03E00008,  # 0x18: jr $ra
            0x00000000,  # 0x1c: nop
            0x00000000,  # 0x20: nop
            0x00000000,  # 0x24: nop
            # fn2: 0x28..0x50
            0x27BDFFF0,  # 0x28: addiu $sp, $sp, -0x10
            0xAFBF0000,  # 0x2c: sw $ra, 0($sp)
            0x24050007,  # 0x30: addiu $a1, $zero, 7 (fatal level 7)
            0x0C046D4A,  # 0x34: jal 0x8011b528
            0x00000000,  # 0x38: nop
            0x8FBF0000,  # 0x3c: lw $ra, 0($sp)
            0x03E00008,  # 0x40: jr $ra
            0x27BD0010,  # 0x44: addiu $sp, $sp, 0x10
            0x00000000,  # 0x48: nop
            0x00000000,  # 0x4c: nop
            # fn3: 0x50..0x74 (non-cold jal 0x8011b528 with $a1=3)
            0x27BDFFF0,  # 0x50: addiu $sp, $sp, -0x10
            0xAFBF0000,  # 0x54: sw $ra, 0($sp)
            0x24050003,  # 0x58: addiu $a1, $zero, 3 (NOT fatal level 7)
            0x0C046D4A,  # 0x5c: jal 0x8011b528
            0x00000000,  # 0x60: nop
            0x8FBF0000,  # 0x64: lw $ra, 0($sp)
            0x03E00008,  # 0x68: jr $ra
            0x27BD0010,  # 0x6c: addiu $sp, $sp, 0x10
            0x00000000,  # 0x70: nop
            # fn4: 0x74..0x88 (unguarded break 0, 7)
            0x00001021,  # 0x74: move $v0, $zero
            0x000001CD,  # 0x78: break 0, 7 (no div/branch!)
            0x03E00008,  # 0x7c: jr $ra
            0x00000000,  # 0x80: nop
            0x00000000,  # 0x84: nop
        )
        starts = [0x80000000, 0x80000008, 0x80000028, 0x80000050, 0x80000074, 0x8011B528]
        ends = {
            0x80000000: 0x80000008,
            0x80000008: 0x80000028,
            0x80000028: 0x80000050,
            0x80000050: 0x80000074,
            0x80000074: 0x80000088,
            0x8011B528: 0x8011B528,
        }
        # Without live pool: NONE of fn1..fn4 may close
        closed_empty, _ = e9900.compute_strict_rec_dag_v4(starts, ends, words, {0x80000000}, set())
        self.assertEqual(closed_empty, set())

        # With live pool: ONLY fn1 (break 0,7) and fn2 (cold level-7 0x8011b528) close as Tier S2!
        # fn3 (non-cold 0x8011b528) and fn4 (unguarded break 0,7) MUST NOT close!
        live_all = {0x80000008, 0x80000028, 0x80000050, 0x80000074}
        closed_live, meta = e9900.compute_strict_rec_dag_v4(starts, ends, words, {0x80000000}, live_all)
        self.assertEqual(closed_live, {0x80000008, 0x80000028})
        self.assertEqual(meta[0x80000008]["tier"], "S2")
        self.assertTrue(meta[0x80000008]["has_break07"])
        self.assertEqual(meta[0x80000028]["tier"], "S2")
        self.assertTrue(meta[0x80000028]["has_cold_log"])


class CommittedE9900OfflineTests(unittest.TestCase):
    def test_committed_e9900_ledgers_and_dashboard_verify(self) -> None:
        map_dir = ROOT / "docs" / "vcdcodec-map"
        summary = e9900.check_e9900_artifacts(map_dir)
        self.assertEqual(summary["fn_artifact_overlap"], 0)
        self.assertEqual(summary["str_curation_overlap"], 0)
        self.assertEqual(summary["str_prior_overlap"], 0)
        self.assertGreater(summary["fn_rows"], 150)
        self.assertGreaterEqual(summary["str_new_rows"], 10)
        self.assertGreater(summary["curated_fn_pct"], 77.0)
        self.assertGreater(summary["curated_str_pct"], 98.0)
        self.assertTrue(renderer.check(ROOT / "docs" / "VCDCODEC_RESEARCH_MAP.md", map_dir))
        vr.verify_shards_agree(map_dir)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            self.assertEqual(dashboard.main(["--check", "--out", str(map_dir)]), 0)
            self.assertEqual(dashboard.main(["--curated", "--out", str(map_dir)]), 0)


class LiveUnicornE9900SpotTests(unittest.TestCase):
    def test_full_span_spec_ready_audit_and_live_unicorn_replays(self) -> None:
        try:
            vcd_path = e9668.resolve_vcd_path()
        except FileNotFoundError:
            self.skipTest("vcd_firmware.bin not present on host")
        raw = vcd_path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), cxd.VCD_SHA256)
        raw_len = len(raw)
        words = struct.unpack(f"<{raw_len // 4}I", raw[: (raw_len // 4) * 4])

        map_dir = ROOT / "docs" / "vcdcodec-map"
        _idx, fn_rows = e9900.read_e9900_fn_ledger(map_dir)
        base_writes, boot_meta = e9900.build_wave4b_mem_writes(raw, words, raw_len)
        self.assertEqual(boot_meta["mbp_boot_warmup_words"], 4)
        ucp_ready_base, ucp_idle_base, _ = e9668.build_ucp_hardware_banks(words)
        ucp_ready = dict(ucp_ready_base)
        ucp_ready[0x370] = 1
        ucp_idle = dict(ucp_idle_base)
        ucp_idle[0x370] = 0
        runner = cxd.UnicornCxdMipsRunner(raw)

        # 1. Full-span opcode audit on EVERY E9900 SPEC_READY row: 0 disallowed ops!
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
                        self.assertIn(w, e9900.GCC_DIV0_BREAK7_WORDS, f"non-break7 at 0x{va + i*4:08x}")
                    if fn == 0x08:
                        self.assertEqual(rs, 31, f"indirect jr at 0x{va + i*4:08x}")
                if op == 0x1C:
                    self.assertNotIn(fn, (0x24, 0x26), f"mtic/mfic at 0x{va + i*4:08x}")
            spec_checked += 1
        self.assertGreater(spec_checked, 80)

        # 2. Live Unicorn 2.1.4 spot-check up to 3 rows per live Wave 4b method
        by_method: dict[str, list[list]] = {}
        for row in fn_rows:
            if row[6] and isinstance(row[6][0], list):
                by_method.setdefault(row[4], []).append(row)
        live_checked = 0
        for m, rows in sorted(by_method.items()):
            use_idle = m.endswith("_UCP_IDLE")
            bank = ucp_idle if use_idle else ucp_ready
            rregs = frozenset() if use_idle else e9900.READY_BIT0_UCP_REGS_V5
            for row in rows[:3]:
                va = int(row[0], 16)
                for (arg_hex, patch_pairs), exp_v0 in zip(row[6], row[7]):
                    a0, a1, a2, a3 = (int(x, 16) for x in arg_hex)
                    mw = base_writes + tuple(
                        (int(a, 16), struct.pack("<I", int(v, 16))) for a, v in patch_pairs
                    )
                    py_res = cxd.run_cxd_mips_py(
                        words, raw_len, va, a0, a1, a2, a3, 0, 0, 0,
                        max_steps=10000, ucp_regs=bank, ucp_strict=True, mem_writes=mw,
                        ucp_fifo_ready_regs=rregs, cp0_unicorn_parity=True,
                    )
                    uc_ok, uc_v0, uc_st = runner.run(
                        va, a0, a1, a2, a3, 0, 0, 0,
                        max_steps=10000, mem_writes=mw, ucp_regs=bank, ucp_strict=True,
                        ucp_fifo_ready_regs=rregs,
                    )
                    self.assertEqual(py_res["status"], "OK", f"{m} @ 0x{va:08x}")
                    self.assertTrue(uc_ok, f"Unicorn failed {m} @ 0x{va:08x}")
                    self.assertEqual(uc_v0, py_res["v0"])
                    self.assertEqual(uc_st.ic, 1)
                    self.assertEqual(hex(uc_v0), exp_v0)
                    live_checked += 1
        self.assertGreater(live_checked, 0)

        # 3. Live Unicorn 2.1.4 spot-check of strings-e9900-01.jsonl rows
        _sidx, srows = e9900.read_e9900_str_ledger(map_dir)
        self.assertGreaterEqual(len(srows), 10)
        from unicorn import UC_ARCH_MIPS, UC_HOOK_CODE, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS32, Uc
        from unicorn.mips_const import (
            UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3,
            UC_MIPS_REG_AT, UC_MIPS_REG_FP, UC_MIPS_REG_GP, UC_MIPS_REG_HI,
            UC_MIPS_REG_LO, UC_MIPS_REG_PC, UC_MIPS_REG_RA, UC_MIPS_REG_S0,
            UC_MIPS_REG_S1, UC_MIPS_REG_S2, UC_MIPS_REG_S3, UC_MIPS_REG_S4,
            UC_MIPS_REG_S5, UC_MIPS_REG_S6, UC_MIPS_REG_S7, UC_MIPS_REG_SP,
            UC_MIPS_REG_T0, UC_MIPS_REG_T1, UC_MIPS_REG_T2, UC_MIPS_REG_T3,
            UC_MIPS_REG_T4, UC_MIPS_REG_T5, UC_MIPS_REG_T6, UC_MIPS_REG_T7,
            UC_MIPS_REG_T8, UC_MIPS_REG_T9, UC_MIPS_REG_V0, UC_MIPS_REG_V1,
        )
        uc_gprs = {
            1: UC_MIPS_REG_AT, 2: UC_MIPS_REG_V0, 3: UC_MIPS_REG_V1,
            4: UC_MIPS_REG_A0, 5: UC_MIPS_REG_A1, 6: UC_MIPS_REG_A2, 7: UC_MIPS_REG_A3,
            8: UC_MIPS_REG_T0, 9: UC_MIPS_REG_T1, 10: UC_MIPS_REG_T2, 11: UC_MIPS_REG_T3,
            12: UC_MIPS_REG_T4, 13: UC_MIPS_REG_T5, 14: UC_MIPS_REG_T6, 15: UC_MIPS_REG_T7,
            16: UC_MIPS_REG_S0, 17: UC_MIPS_REG_S1, 18: UC_MIPS_REG_S2, 19: UC_MIPS_REG_S3,
            20: UC_MIPS_REG_S4, 21: UC_MIPS_REG_S5, 22: UC_MIPS_REG_S6, 23: UC_MIPS_REG_S7,
            24: UC_MIPS_REG_T8, 25: UC_MIPS_REG_T9, 28: UC_MIPS_REG_GP, 29: UC_MIPS_REG_SP,
            30: UC_MIPS_REG_FP, 31: UC_MIPS_REG_RA,
        }
        uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
        uc.mem_map(0x00000000, 0x04000000)
        uc.mem_write(0x00000000, raw)
        uc.mem_map(0x1E000000, 0x02000000)
        uc.mem_map(0x11000000, 0x01000000)
        hit_box = [False, 0]
        st_box = [cxd.CxdCpuState(ic=1, ucp_regs=dict(ucp_ready), ucp_strict=True, ucp_fifo_ready_regs=e9900.READY_BIT0_UCP_REGS_V5)]

        def _hook(u, addr, _sz, _ud):
            if addr in e9900.FN_ENTRY_ASSERT_HOOKS:
                for rid in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3):
                    if (u.reg_read(rid) & cxd.MASK) == hit_box[1]:
                        hit_box[0] = True
                if addr in (0x80006CEC, 0x804E11EC):
                    u.emu_stop()
                    return
            off = addr - cxd.IMAGE_BASE
            if 0 <= off <= raw_len - 4 and (off & 3) == 0:
                cxd_i = cxd.decode_cxd_insn(words[off >> 2], addr)
                if cxd_i is not None:
                    ok_c = cxd.execute_cxd_on_regs(
                        cxd_i,
                        lambda r: 0 if r == 0 else (u.reg_read(uc_gprs[r]) & cxd.MASK),
                        lambda r, v: u.reg_write(uc_gprs[r], v & cxd.MASK) if r in uc_gprs else None,
                        lambda: u.reg_read(UC_MIPS_REG_HI) & cxd.MASK,
                        lambda v: u.reg_write(UC_MIPS_REG_HI, v & cxd.MASK),
                        lambda: u.reg_read(UC_MIPS_REG_LO) & cxd.MASK,
                        lambda v: u.reg_write(UC_MIPS_REG_LO, v & cxd.MASK),
                        st_box[0],
                    )
                    if ok_c:
                        u.reg_write(UC_MIPS_REG_PC, addr + 4)
                    else:
                        u.emu_stop()

        hh = uc.hook_add(UC_HOOK_CODE, _hook)
        fn_str_checked = 0
        for r in srows:
            if r[1] != "FN_ENTRY_ASSERT":
                continue
            str_va = int(r[0], 16)
            fn_va = int(r[2], 16)
            parts = dict(kv.split("=", 1) for kv in r[3].split(";"))
            bfill = int(parts["fill"], 16)
            args_t = [int(x, 16) for x in parts["args"].split(",")]
            bpat = struct.pack("<I", bfill) * 0x1000
            uc.mem_write(0x02000000, bpat)
            uc.mem_write(0x02010000, bpat)
            uc.mem_write(0x02020000, bpat)
            uc.mem_write(0x03FEF000, b"\x00" * 0x2000)
            for addr, blob in base_writes:
                uc.mem_write(addr & 0x1FFFFFFF, blob)
            hit_box[0], hit_box[1] = False, str_va
            st_box[0] = cxd.CxdCpuState(
                ic=1, ucp_regs=dict(ucp_ready), ucp_strict=True, ucp_fifo_ready_regs=e9900.READY_BIT0_UCP_REGS_V5
            )
            uc.reg_write(UC_MIPS_REG_GP, cxd.REAL_GP2 if fn_va >= cxd.IMG2_SPLIT else cxd.REAL_GP1)
            uc.reg_write(UC_MIPS_REG_SP, 0x83FF0000)
            uc.reg_write(UC_MIPS_REG_RA, cxd.SENTINEL)
            uc.reg_write(UC_MIPS_REG_A0, args_t[0])
            uc.reg_write(UC_MIPS_REG_A1, args_t[1])
            uc.reg_write(UC_MIPS_REG_A2, args_t[2])
            uc.reg_write(UC_MIPS_REG_A3, args_t[3])
            try:
                uc.emu_start(fn_va, cxd.SENTINEL, count=6000)
            except Exception:
                pass
            self.assertTrue(hit_box[0], f"FN_ENTRY_ASSERT replay failed for 0x{str_va:08x} via 0x{fn_va:08x}")
            fn_str_checked += 1
        uc.hook_del(hh)
        self.assertGreaterEqual(fn_str_checked, 10)


if __name__ == "__main__":
    unittest.main()
