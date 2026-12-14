"""Tests for tools.research.cxd_mips32_isa (decoder, lifter, Unicorn hook, and E9663 ledger)."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import cxd_mips32_isa as cxd  # noqa: E402
from tools.research import vcdcodec_dashboard as dashboard  # noqa: E402
from tools.research import vcdcodec_mips_replay as vr  # noqa: E402

MAP_DIR = ROOT / "docs" / "vcdcodec-map"

_HAS_UNICORN = importlib.util.find_spec("unicorn") is not None
_HAS_CAPSTONE = importlib.util.find_spec("capstone") is not None


def _find_vcd_firmware() -> Path | None:
    rel_paths = (
        Path("firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/codec/vcd_firmware.bin"),
        Path("firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/codec/vcd_firmware.bin"),
    )
    candidates: list[Path] = []
    env_p = os.environ.get("VCD_FIRMWARE_BIN")
    if env_p:
        candidates.append(Path(env_p))
    for rp in rel_paths:
        candidates.append(ROOT / rp)
    try:
        common = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--git-common-dir"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        if common:
            main_root = (ROOT / common).resolve().parent
            for rp in rel_paths:
                candidates.append(main_root / rp)
    except Exception:
        pass
    for p in candidates:
        if p.is_file():
            return p
    return None


def _pack_words(*ws: int) -> tuple[bytes, tuple[int, ...]]:
    raw = struct.pack(f"<{len(ws)}I", *ws)
    return raw, tuple(ws)


class DecoderAndLifterTests(unittest.TestCase):
    def test_decode_all_verified_custom_encodings(self) -> None:
        cases = [
            (0x70000026, "mtic", "$zero", "O"),
            (0x70060026, "mtic", "$a2", "O"),
            (0x70020024, "mfic", "$v0", "O"),
            (0x70000000, "halt", "", "O"),
            (0x0062001C, "madd", "$v1, $v0", "O"),
            (0x0088002E, "msub", "$a0, $t0", "O"),
            (0x00A6282C, "max", "$a1, $a1, $a2", "O"),
            (0x00E5282D, "min", "$a1, $a3, $a1", "O"),
            (0x7C0420E0, "wsbw", "$a0, $a0", "O"),
            (0x68E50010, "ucp_rd", "$a1, 0x010", "I"),
            (0xB0E40010, "ucp_wr", "$a0, 0x010", "I"),
            (0x68006901, "ucp_wait", "0x901", "I"),
        ]
        for word, want_mnem, want_ops, want_grade in cases:
            ins = cxd.decode_cxd_insn(word, 0x80001000)
            self.assertIsNotNone(ins, f"failed to decode 0x{word:08x}")
            assert ins is not None
            self.assertEqual(ins.mnemonic, want_mnem)
            self.assertEqual(ins.op_str, want_ops)
            self.assertEqual(ins.grade, want_grade)
            ir = cxd.lift_cxd_insn(ins)
            self.assertEqual(ir["mnemonic"], want_mnem)
            self.assertEqual(ir["grade"], want_grade)
            self.assertTrue(ir["expr"])

    def test_decoder_fails_closed_on_invalid_or_data_words(self) -> None:
        bad_words = [
            0xFFFFFFFF,  # op=0x3f sentinel data word
            0x70200026,  # mtic with reserved rs != 0
            0x70020824,  # mfic with reserved rd != 0
            0x0062081C,  # madd with reserved rd != 0
            0x0062005C,  # madd with reserved sa != 0
            0x00A6286C,  # max with reserved sa != 0
            0x7C2420E0,  # wsbw with reserved rs != 0
            0x68250010,  # op=0x1a with invalid rs=1
            0x68E51010,  # ucp_rd with non-zero high nibble
            0x68016901,  # ucp_wait with non-zero rt
            0xB0040010,  # op=0x2c with invalid rs=0
            0xB0E41010,  # ucp_wr with non-zero high nibble
            0x03E00008,  # standard jr $ra (not custom)
        ]
        for w in bad_words:
            self.assertIsNone(cxd.decode_cxd_insn(w), f"should reject 0x{w:08x}")

    @unittest.skipUnless(_HAS_CAPSTONE, "capstone unavailable")
    def test_disasm_word_halt_priority_and_standard_passthrough(self) -> None:
        self.assertEqual(cxd.disasm_word(0x70000000, 0x80000200), ("halt", "", True))
        self.assertEqual(cxd.disasm_word(0x7C0420E0, 0x80061820), ("wsbw", "$a0, $a0", True))
        mnem, _ops, is_cust = cxd.disasm_word(0x03E00008, 0x80000000)
        self.assertEqual((mnem, is_cust), ("jr", False))
        self.assertEqual(cxd.disasm_word(0xFFFFFFFF, 0x801773B4), (".word", "0xffffffff", False))


@unittest.skipUnless(_HAS_UNICORN, "unicorn unavailable")
class DualEngineSyntheticExecutionTests(unittest.TestCase):
    def _run_both(
        self,
        code_words: tuple[int, ...],
        a0: int = 0,
        a1: int = 0,
        a2: int = 0,
        a3: int = 0,
        ucp_regs: dict[int, int] | None = None,
        ucp_strict: bool = True,
    ) -> tuple[dict, tuple[bool, int, cxd.CxdCpuState]]:
        raw, words = _pack_words(*code_words)
        py_res = cxd.run_cxd_mips_py(
            words, len(raw), cxd.IMAGE_BASE, a0, a1, a2, a3,
            ucp_regs=ucp_regs, ucp_strict=ucp_strict,
        )
        runner = cxd.UnicornCxdMipsRunner(raw)
        uc_res = runner.run(
            cxd.IMAGE_BASE, a0, a1, a2, a3,
            ucp_regs=ucp_regs, ucp_strict=ucp_strict,
        )
        return py_res, uc_res

    def test_signed_max_and_min_clamping(self) -> None:
        # max $v0, $a0, $a1 ; min $v0, $v0, $a2 ; jr $ra ; nop
        prog = (0x0085102C, 0x0046102D, 0x03E00008, 0x00000000)
        for x, lo, hi, want in (
            (-200, -128, 127, -128 & 0xFFFFFFFF),
            (500, -128, 127, 127),
            (42, -128, 127, 42),
            (-1, -10, 10, -1 & 0xFFFFFFFF),
        ):
            py_res, (uc_ok, uc_v0, st) = self._run_both(prog, x & 0xFFFFFFFF, lo & 0xFFFFFFFF, hi & 0xFFFFFFFF)
            self.assertEqual(py_res["status"], "OK")
            self.assertTrue(uc_ok)
            self.assertEqual(py_res["v0"], want)
            self.assertEqual(uc_v0, want)
            self.assertEqual(dict(st.custom_counts), {"max": 1, "min": 1})

    def test_custom_op_in_branch_and_likely_delay_slots(self) -> None:
        # 0x00: j 0x0c          (0x08000003)
        # 0x04: max $v0, $a0, $a1 (0x0085102c)  -- executed in delay slot!
        # 0x08: addiu $v0, $zero, 999           -- skipped!
        # 0x0c: jr $ra          (0x03e00008)
        # 0x10: min $v0, $v0, $a2 (0x0046102d)  -- executed in jr $ra delay slot!
        prog = (0x08000003, 0x0085102C, 0x240203E7, 0x03E00008, 0x0046102D)
        py_res, (uc_ok, uc_v0, st) = self._run_both(prog, 10, 50, 30)
        self.assertEqual(py_res["status"], "OK")
        self.assertTrue(uc_ok)
        self.assertEqual(py_res["v0"], 30)
        self.assertEqual(uc_v0, 30)
        self.assertEqual(dict(st.custom_counts), {"max": 1, "min": 1})

        # Branch-likely not taken must nullify delay-slot custom op:
        # 0x00: move $v0, $a0       (0x00801021)
        # 0x04: beql $a0, $zero, +8 (0x50800002) -- not taken when a0=7
        # 0x08: max $v0, $a0, $a1   (0x0085102c) -- nullified!
        # 0x0c: jr $ra              (0x03e00008)
        # 0x10: nop
        prog_likely = (0x00801021, 0x50800002, 0x0085102C, 0x03E00008, 0x00000000)
        py_r, (uc_ok2, uc_v02, st2) = self._run_both(prog_likely, 7, 99)
        self.assertEqual(py_r["status"], "OK")
        self.assertTrue(uc_ok2)
        self.assertEqual(py_r["v0"], 7)
        self.assertEqual(uc_v02, 7)
        self.assertEqual(dict(st2.custom_counts), {})

    def test_madd_msub_wsbw_and_mfic_mtic(self) -> None:
        # mtlo $a0 ; madd $a1, $a2 ; msub $a3, $a2 ; mflo $v0 ; wsbw $v0, $v0 ; jr $ra ; nop
        # Result: bswap32(a0 + a1*a2 - a3*a2)
        prog = (
            0x00800013,  # mtlo $a0
            0x00A6001C,  # madd $a1, $a2
            0x00E6002E,  # msub $a3, $a2
            0x00001012,  # mflo $v0
            0x7C0210E0,  # wsbw $v0, $v0
            0x03E00008,  # jr $ra
            0x00000000,  # nop
        )
        # 0x11223300 + 10*16 - 5*16 = 0x11223350 -> bswap32 = 0x50332211
        py_res, (uc_ok, uc_v0, st) = self._run_both(prog, 0x11223300, 10, 16, 5)
        self.assertEqual(py_res["status"], "OK")
        self.assertTrue(uc_ok)
        self.assertEqual(py_res["v0"], 0x50332211)
        self.assertEqual(uc_v0, 0x50332211)
        self.assertEqual(dict(st.custom_counts), {"madd": 1, "msub": 1, "wsbw": 1})

        # mfic $v0 ; mtic $zero ; mfic $v1 ; mtic $v0 ; jr $ra ; addu $v0, $v0, $v1
        # Initial IC=1 -> $v0=1, IC=0, $v1=0, IC=1, returns 1+0=1 with final IC=1
        prog_ic = (0x70020024, 0x70000026, 0x70030024, 0x70020026, 0x03E00008, 0x00431021)
        py_ic, (uc_ok_ic, uc_v0_ic, st_ic) = self._run_both(prog_ic)
        self.assertEqual(py_ic["status"], "OK")
        self.assertTrue(uc_ok_ic)
        self.assertEqual((py_ic["v0"], py_ic["ic"]), (1, 1))
        self.assertEqual((uc_v0_ic, st_ic.ic), (1, 1))
        self.assertEqual(dict(st_ic.custom_counts), {"mfic": 2, "mtic": 2})

    def test_ucp_fail_closed_and_configured_roundtrip_plus_halt(self) -> None:
        # ucp_wr $a0, 0x010 ; ucp_wait 0x010 ; ucp_rd $v0, 0x010 ; jr $ra ; nop
        prog = (0xB0E40010, 0x68006010, 0x68E20010, 0x03E00008, 0x00000000)
        py_blk, (uc_ok_blk, _, st_blk) = self._run_both(prog, 0xCAFEBABE, ucp_strict=True)
        self.assertEqual(py_blk["status"], "UCP_BLOCKED")
        self.assertFalse(uc_ok_blk)
        self.assertEqual(st_blk.ucp_blocked_reg, 0x010)

        py_ok, (uc_ok, uc_v0, st_ok) = self._run_both(prog, 0xCAFEBABE, ucp_regs={0x010: 0}, ucp_strict=True)
        self.assertEqual(py_ok["status"], "OK")
        self.assertTrue(uc_ok)
        self.assertEqual(py_ok["v0"], 0xCAFEBABE)
        self.assertEqual(uc_v0, 0xCAFEBABE)
        self.assertEqual(st_ok.ucp_writes, [(0x010, 0xCAFEBABE)])
        self.assertEqual(st_ok.ucp_waits, [0x010])
        self.assertEqual(st_ok.ucp_reads, [(0x010, 0xCAFEBABE)])

        # HALT stops fail-closed
        prog_halt = (0x70000000, 0x03E00008, 0x00000000)
        py_h, (uc_ok_h, _, st_h) = self._run_both(prog_halt)
        self.assertEqual(py_h["status"], "HALT")
        self.assertFalse(uc_ok_h)
        self.assertTrue(st_h.halted)

    def test_delay_slot_store_does_not_corrupt_unicorn_state(self) -> None:
        # Regression test: store in branch delay slot followed by jr $ra must not trigger INTR_20
        # 0x00: beqz $a1, +8      (0x10a00002)
        # 0x04: sw $a0, 0($a2)    (0xacc40000) -- delay-slot store!
        # 0x08: addiu $v0, $zero, 1
        # 0x0c: jr $ra            (0x03e00008)
        # 0x10: lw $v0, 0($a2)    (0x8cc20000)
        prog = (0x10A00002, 0xACC40000, 0x24020001, 0x03E00008, 0x8CC20000)
        raw, words = _pack_words(*prog)
        runner = cxd.UnicornCxdMipsRunner(raw)
        ok1, v0_1, _ = runner.run(cxd.IMAGE_BASE, 0x12345678, 0, cxd.OBJ_BASE)
        self.assertTrue(ok1)
        self.assertEqual(v0_1, 0x12345678)
        # Second run with different value verifies dirty-page isolation
        ok2, v0_2, _ = runner.run(cxd.IMAGE_BASE, 0x99887766, 0, cxd.OBJ_BASE)
        self.assertTrue(ok2)
        self.assertEqual(v0_2, 0x99887766)


class PinnedLedgerAndDashboardTests(unittest.TestCase):
    def test_e9663_ledger_integrity_disjointness_and_dashboard(self) -> None:
        idx, rows = cxd.read_cxd_ledger(MAP_DIR)
        self.assertEqual(idx["evidence"], "E9663")
        self.assertEqual(idx["image_sha256"], cxd.VCD_SHA256)
        self.assertEqual(idx["unicorn_mismatches_excluded"], 0)
        self.assertGreaterEqual(len(rows), 400)
        for part in idx["parts"]:
            self.assertLess((MAP_DIR / part["file"]).stat().st_size, 1_500_000)

        vas = [int(r[0], 16) for r in rows]
        self.assertEqual(vas, sorted(vas))
        self.assertEqual(len(set(vas)), len(vas))

        # Must be strictly disjoint from E0887 and E9656 ledgers
        _r_idx, r_rows = vr.read_ledger(MAP_DIR)
        e0887_vas = {int(r[0], 16) for r in r_rows}
        deep_idx = json.loads((MAP_DIR / "mips-deep-index.json").read_text(encoding="utf-8"))
        e9656_vas = {
            int(json.loads(ln)[0], 16)
            for p in deep_idx["parts"]
            for ln in (MAP_DIR / p["file"]).read_text(encoding="utf-8").splitlines()
            if ln.strip()
        }
        self.assertTrue(set(vas).isdisjoint(e0887_vas))
        self.assertTrue(set(vas).isdisjoint(e9656_vas))

        for row in rows:
            self.assertIn(row[1], ("S", "D"))
            self.assertIn(row[4], ("CXD_DAG", "CXD_REPLAY"))
            self.assertGreaterEqual(len(row[5]), 2)
            self.assertEqual(len(row[5]), len(row[6]))

        vr.verify_shards_agree(MAP_DIR)
        base = dashboard.load_denominators(MAP_DIR)
        shards = dashboard.load_shards(MAP_DIR)
        dashboard.validate(shards, base)

    def test_tampered_e9663_part_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            shutil.copy(MAP_DIR / cxd.CXD_INDEX_NAME, tdir / cxd.CXD_INDEX_NAME)
            idx = json.loads((tdir / cxd.CXD_INDEX_NAME).read_text(encoding="utf-8"))
            for part in idx["parts"]:
                shutil.copy(MAP_DIR / part["file"], tdir / part["file"])
            p1 = tdir / idx["parts"][0]["file"]
            p1.write_bytes(p1.read_bytes() + b"\n")
            with self.assertRaises(SystemExit):
                cxd.read_cxd_ledger(tdir)


_LIVE_VCD = _find_vcd_firmware()


@unittest.skipUnless(
    _LIVE_VCD is not None and _HAS_UNICORN and _HAS_CAPSTONE,
    "vcd_firmware.bin not staged or unicorn/capstone unavailable",
)
class LiveVcdFirmwareCxdIsaTests(unittest.TestCase):
    def test_live_corpus_zero_unknowns_anchors_and_ledger_spot_check(self) -> None:
        assert _LIVE_VCD is not None
        raw = _LIVE_VCD.read_bytes()
        corp = cxd.analyze_corpus(raw)
        self.assertEqual(corp["sha256"], cxd.VCD_SHA256)
        self.assertEqual(corp["remaining_unknown_words"], 0)
        self.assertEqual(corp["cxd_custom_words"], 10017)
        self.assertEqual(corp["op3f_census"]["by_region"].get("IMG1_SPU_CODE", 0), 0)
        self.assertEqual(corp["op3f_census"]["by_region"].get("IMG2_MBP_CODE", 0), 0)

        proofs = cxd.prove_cxd_anchors(raw)
        self.assertEqual(proofs["wsbw_0x80061820"]["le_bytes_ascii"], "IMID")
        self.assertEqual(proofs["madd_0x80114e30"]["v0"], "0x28000")
        self.assertEqual(proofs["msub_0x80158bf8"]["v0"], 600)
        self.assertEqual(proofs["ucp_0x804e1ad0"]["configured_v0"], "0x4")
        self.assertTrue(proofs["halt_0x80000200"]["uc_halted"])

        _idx, rows = cxd.read_cxd_ledger(MAP_DIR)
        runner = cxd.UnicornCxdMipsRunner(raw)
        step = max(1, len(rows) // 25)
        for row in rows[::step][:25]:
            va = int(row[0], 16)
            for pi, want_v0_hex in zip(row[5], row[6]):
                ok, got_v0, _st = runner.run(va, *cxd.CXD_PROFILES[pi], ucp_strict=True)
                self.assertTrue(ok, f"{row[0]} profile {pi} failed in Unicorn")
                self.assertEqual(hex(got_v0), want_v0_hex, f"{row[0]} profile {pi} v0 mismatch")


if __name__ == "__main__":
    unittest.main()
