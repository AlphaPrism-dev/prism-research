"""Tests for E9665 candidate taxonomy, real-vtable/rich Unicorn replay, and strict REC_DAG_CLOSED."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.research import cxd_mips32_isa as cxd  # noqa: E402
from tools.research import vcdcodec_cxd_dag_promote as dag  # noqa: E402
from tools.research import vcdcodec_dashboard as dashboard  # noqa: E402
from tools.research import vcdcodec_mips_replay as vr  # noqa: E402

MAP_DIR = ROOT / "docs" / "vcdcodec-map"
_HAS_UNICORN = importlib.util.find_spec("unicorn") is not None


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


class SyntheticStrictRecDagTests(unittest.TestCase):
    def _check_single(self, fn_words: tuple[int, ...]) -> bool:
        va = cxd.IMAGE_BASE
        closed, _meta = dag.compute_strict_rec_dag_closed(
            [va], {va: va + len(fn_words) * 4}, fn_words, set()
        )
        return va in closed

    def test_accepts_balanced_pure_cpu_function_with_allegrex_minmax(self) -> None:
        # addiu $sp,-0x10; sw $s0,0($sp); max $s0,$a0,$a1; move $v0,$s0; lw $s0,0($sp); jr $ra; addiu $sp,+0x10
        good = (0x27BDFFF0, 0xAFB00000, 0x0085802C, 0x02001021, 0x8FB00000, 0x03E00008, 0x27BD0010)
        self.assertTrue(self._check_single(good))

    def test_rejects_disallowed_ops_and_unbalanced_abi(self) -> None:
        # 1. Contains jalr $t9
        self.assertFalse(self._check_single((0x0320F809, 0x00000000, 0x03E00008, 0x00000000)))
        # 2. Contains indirect jr $v0 (jump table)
        self.assertFalse(self._check_single((0x00400008, 0x00000000, 0x03E00008, 0x00000000)))
        # 3. Contains break 7 (0x1cd)
        self.assertFalse(self._check_single((0x000001CD, 0x03E00008, 0x00000000)))
        # 4. Contains CP0 mfc0 $v0, $22, 0
        self.assertFalse(self._check_single((0x4002B000, 0x03E00008, 0x00000000)))
        # 5. Contains UCP ucp_rd $v0, 0x010
        self.assertFalse(self._check_single((0x68E20010, 0x03E00008, 0x00000000)))
        # 6. Contains mtic $zero (SPECIAL2)
        self.assertFalse(self._check_single((0x70000026, 0x03E00008, 0x00000000)))
        # 7. Unbalanced stack frame (-0x10 vs +0x20)
        self.assertFalse(self._check_single((0x27BDFFF0, 0x03E00008, 0x27BD0020)))
        # 8. Clobbers callee-saved $s0 without saving/restoring
        self.assertFalse(self._check_single((0x24100001, 0x03E00008, 0x00000000)))


class PinnedE9665LedgerTests(unittest.TestCase):
    def test_e9665_ledger_integrity_taxonomy_disjointness_and_dashboard(self) -> None:
        idx, rows = dag.read_dag_ledger(MAP_DIR)
        self.assertEqual(idx["evidence"], "E9665")
        self.assertEqual(idx["image_sha256"], cxd.VCD_SHA256)
        self.assertEqual(idx["unicorn_mismatches_excluded"], 0)
        self.assertGreaterEqual(len(rows), 700)
        for part in idx["parts"]:
            self.assertLess((MAP_DIR / part["file"]).stat().st_size, 1_500_000)

        tax = idx["taxonomy"]
        self.assertEqual(
            tax["true_executable_functions"] + tax["phase0_scanner_artifacts_total"],
            tax["total_candidates"],
        )
        self.assertEqual(tax["total_candidates"], 11764)
        self.assertEqual(
            sum(tax["artifact_breakdown"].values()),
            tax["phase0_scanner_artifacts_total"],
        )

        vas = [int(r[0], 16) for r in rows]
        self.assertEqual(vas, sorted(vas))
        self.assertEqual(len(set(vas)), len(vas))

        _ri, r_rows = vr.read_ledger(MAP_DIR)
        deep_idx = json.loads((MAP_DIR / "mips-deep-index.json").read_text(encoding="utf-8"))
        d_rows = [
            json.loads(ln)
            for p in deep_idx["parts"]
            for ln in (MAP_DIR / p["file"]).read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        _ci, c_rows = cxd.read_cxd_ledger(MAP_DIR)
        prior_s = {int(r[0], 16) for r in r_rows if r[1] == "S"} | {int(r[0], 16) for r in c_rows if r[1] == "S"}
        prior_d = (
            {int(r[0], 16) for r in r_rows if r[1] == "D"}
            | {int(r[0], 16) for r in d_rows}
            | {int(r[0], 16) for r in c_rows if r[1] == "D"}
        )

        for row in rows:
            va = int(row[0], 16)
            st_ch, _sh, _sz, method, prev = row[1], row[2], row[3], row[4], row[5]
            self.assertIn(st_ch, ("S", "D"))
            self.assertIn(method, ("CXD_RICH_DAG", "CXD_RICH_REPLAY", "CXD_VTABLE_REPLAY", "REC_DAG_CLOSED"))
            self.assertIn(prev, ("L", "D"))
            if prev == "L":
                self.assertNotIn(va, prior_s)
                self.assertNotIn(va, prior_d)
            else:
                self.assertIn(va, prior_d)
                self.assertEqual(st_ch, "S")
                self.assertEqual(method, "REC_DAG_CLOSED")
            if method != "REC_DAG_CLOSED":
                self.assertGreaterEqual(len(row[6]), 2)
                self.assertEqual(len(row[6]), len(row[7]))

        vr.verify_shards_agree(MAP_DIR)
        base = dashboard.load_denominators(MAP_DIR)
        shards = dashboard.load_shards(MAP_DIR)
        dashboard.validate(shards, base)

    def test_tampered_e9665_part_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            shutil.copy(MAP_DIR / dag.DAG_INDEX_NAME, tdir / dag.DAG_INDEX_NAME)
            idx = json.loads((tdir / dag.DAG_INDEX_NAME).read_text(encoding="utf-8"))
            for part in idx["parts"]:
                shutil.copy(MAP_DIR / part["file"], tdir / part["file"])
            p1 = tdir / idx["parts"][0]["file"]
            p1.write_bytes(p1.read_bytes() + b"\n")
            with self.assertRaises(SystemExit):
                dag.read_dag_ledger(tdir)


_LIVE_VCD = _find_vcd_firmware()


@unittest.skipUnless(_LIVE_VCD is not None and _HAS_UNICORN, "vcd_firmware.bin or unicorn unavailable")
class LiveE9665UnicornAuditTests(unittest.TestCase):
    def test_zero_spec_ready_leaks_and_live_unicorn_spot_check(self) -> None:
        assert _LIVE_VCD is not None
        raw = _LIVE_VCD.read_bytes()
        words = struct.unpack(f"<{len(raw) // 4}I", raw[: (len(raw) // 4) * 4])
        _idx, rows = dag.read_dag_ledger(MAP_DIR)

        # 1. Verify every REAL_VTABLE_PROFILES vtable pointer points to >=3 real KSEG0 code entries
        vtables = {p[4] for p in dag.REAL_VTABLE_PROFILES if p[4] < cxd.OBJ_BASE} | {
            p[5] for p in dag.REAL_VTABLE_PROFILES if p[5] < cxd.OBJ_BASE and p[5] >= cxd.IMAGE_BASE
        }
        for vt in vtables:
            off = (vt - cxd.IMAGE_BASE) >> 2
            for k in range(3):
                self.assertTrue(cxd._in_text_range(words[off + k]), f"vtable 0x{vt:08x}[{k}] not code")

        # 2. Full-span zero-leak audit over ALL state=='S' rows in mips-cxd-dag-01.jsonl
        for row in rows:
            if row[1] != "S":
                continue
            va = int(row[0], 16)
            sz = row[3]
            method = row[4]
            off = va - cxd.IMAGE_BASE
            for i in range(sz // 4):
                w = words[(off >> 2) + i]
                op = (w >> 26) & 0x3F
                fn = w & 0x3F
                rs = (w >> 21) & 0x1F
                self.assertNotIn(op, (0x10, 0x1A, 0x2C), f"{row[0]} contains disallowed op 0x{op:02x}")
                self.assertFalse(op == 0 and fn in (0x09, 0x0C, 0x0D), f"{row[0]} contains jalr/syscall/break")
                self.assertNotIn(w, (0x70000000, 0x7000003F), f"{row[0]} contains halt/sdbbp")
                if method == "REC_DAG_CLOSED":
                    self.assertFalse(op == 0 and fn == 0x08 and rs != 31, f"{row[0]} contains indirect jr")
                    self.assertNotEqual(op, 0x1C, f"{row[0]} contains SPECIAL2 in REC_DAG_CLOSED")

        # 3. Live Unicorn 2.1.4 spot-check across CXD_RICH_DAG, CXD_VTABLE_REPLAY, and CXD_RICH_REPLAY
        runner = cxd.UnicornCxdMipsRunner(raw)
        for want_method in ("CXD_RICH_DAG", "CXD_VTABLE_REPLAY", "CXD_RICH_REPLAY"):
            subset = [r for r in rows if r[4] == want_method]
            self.assertGreater(len(subset), 0)
            step = max(1, len(subset) // 10)
            for row in subset[::step][:10]:
                va = int(row[0], 16)
                for pi, want_v0 in zip(row[6], row[7]):
                    ok, got_v0, st = runner.run(va, *dag.ALL_PROFILES[pi], max_steps=2000, ucp_strict=True)
                    self.assertTrue(ok, f"{row[0]} ({want_method}) profile {pi} failed in Unicorn")
                    self.assertEqual(hex(got_v0), want_v0, f"{row[0]} profile {pi} v0 mismatch")
                    if want_method == "CXD_RICH_DAG":
                        self.assertEqual(st.ic, 1, f"{row[0]} left IC={st.ic}")


if __name__ == "__main__":
    unittest.main()
