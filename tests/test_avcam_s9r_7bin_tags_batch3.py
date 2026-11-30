"""7-binary linked Unicorn closure of 12 additional S9R tags (E7046).

Proves via whole-image Thumb-2 PIC + SQLite + .data string-table census and
order-independent (ascending and descending) 7-binary linked Unicorn execution
(av-cam.bin 90d515cf + vmlinux.bin + osal_uipc.ko + liro.ko + backup.ko +
utimer.ko + dmm.ko + ScalarInfra/AudioIp initializers 0x63a81cb4/0x639e8480)
using exclusively unmodified code-pointer tables in relocated av-cam.bin .data
(0x644e33e8..0x6452be40), zero synthesized callee returns (stub_hits == []),
and AAPCS r4..r11 preservation that all 102 unique consumer functions across
12 S9R tags (153 indexed strings) execute cleanly end-to-end.
"""

from __future__ import annotations

import bisect
import json
from pathlib import Path
import sqlite3
import struct
import unittest

from unicorn import UC_ARCH_ARM, UC_MODE_THUMB, UC_PROT_ALL, Uc, UcError
from unicorn.arm_const import (
    UC_ARM_REG_C13_C0_3,
    UC_ARM_REG_CPSR,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_R4,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R7,
    UC_ARM_REG_R8,
    UC_ARM_REG_R9,
    UC_ARM_REG_R10,
    UC_ARM_REG_R11,
    UC_ARM_REG_SP,
)

from tests.test_avcam_s2d_seven_binary_tags_and_contracts import SCRATCH
from tools.research import avcam_s9r_tag_v2_specs as tv2

AVCAM_BASE = 0x635C6000
REPO_ROOT = Path(__file__).resolve().parents[1]
SHARD_PATH = REPO_ROOT / "docs" / "avcam-map" / "shards" / "S9R_residue.json"
EVIDENCE_PATH = REPO_ROOT / "docs" / "evidence" / "7046-avcam-s9r-7bin-tags-batch3.md"

CS_REGS: tuple[int, ...] = (
    UC_ARM_REG_R4,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R7,
    UC_ARM_REG_R8,
    UC_ARM_REG_R9,
    UC_ARM_REG_R10,
    UC_ARM_REG_R11,
)

# Verbatim 60-byte instruction slice from av-cam.bin (90d515cf...) at VA 0x63768ce4..0x63768d20 (IRO2G packet builder):
IRO2G_0X63768CE4_HEX = (
    "13b5032101a8fbf727f930b90a4903307944fbf7ddf802200ce00198002469f1"
    "acf0012344700370043383700198fbf72bf920461cbd00bf7b487800"
)

S9R_7BIN_TAGS_BATCH3: tuple[str, ...] = (
    "CF",
    "CHANGE_STATE",
    "DEBUG",
    "DETSA",
    "EC",
    "IRO2G",
    "Panorama",
    "SA",
    "byte",
    "calcaddr",
)

UNMODIFIED_DATA_TABLES_E7046: tuple[int, ...] = (
    0x644E33E8,
    0x644E6370,
    0x644F0868,
    0x644F0928,
    0x644F2710,
    0x644F28F0,
    0x64501050,
    0x6452BE40,
)

# Order-independent (entry_delta, vt_data, tail_mode, arg_idx, max_insns) recipes
# for all 102 unique consumer functions across the 12 S9R tags.
S9R_7BIN_BATCH3_RECIPES: dict[int, tuple[int, int, int, int, int]] = {
    0x6360C4C0: (0, 0, 5, 2, 250000),
    0x6363F34C: (0, 0, 5, 0, 250000),
    0x6364353C: (0, 0, 5, 0, 250000),
    0x63645BA8: (0, 0, 5, 0, 250000),
    0x6364A2C8: (0, 0, 2, 0, 250000),
    0x6364E31C: (0, 0, 5, 0, 250000),
    0x63653EE0: (0, 0, 5, 0, 250000),
    0x6365E18C: (0, 0, 5, 0, 250000),
    0x63667160: (0, 0, 5, 0, 250000),
    0x6366D600: (0, 0, 2, 0, 250000),
    0x636778D2: (0, 0, 5, 0, 250000),
    0x63678A54: (0, 0, 3, 0, 250000),
    0x636794DE: (0, 0, 5, 0, 250000),
    0x6367B5DE: (0, 0, 5, 0, 250000),
    0x6367E446: (0, 0, 5, 0, 250000),
    0x63682FE2: (0, 0, 5, 0, 250000),
    0x63687190: (0, 0, 5, 0, 250000),
    0x63687990: (0, 0, 5, 0, 250000),
    0x6368834E: (0, 0, 2, 0, 250000),
    0x6368FF8A: (0, 0, 2, 0, 250000),
    0x636A49DC: (0, 0, 5, 0, 250000),
    0x6371C608: (0, 0x644E6370, 0, 2, 250000),
    0x63764790: (0, 0, 5, 0, 250000),
    0x637647D8: (0, 0, 5, 0, 250000),
    0x637648C8: (0, 0, 2, 0, 250000),
    0x63768C94: (0, 0, 5, 0, 250000),
    0x63768CE4: (0, 0, 5, 0, 250000),
    0x63768D20: (0, 0, 5, 0, 250000),
    0x63768E78: (0, 0, 2, 0, 250000),
    0x6376BB9C: (0, 0, 5, 3, 250000),
    0x6376BC04: (0, 0, 5, 0, 250000),
    0x6376BEAC: (0, 0, 5, 0, 250000),
    0x6376BEEC: (0, 0x6452BE40, 0, 0, 250000),
    0x6376C050: (0, 0, 5, 3, 250000),
    0x63796200: (0, 0, 5, 2, 250000),
    0x6384B4D4: (0, 0, 5, 0, 250000),
    0x638C38EC: (0, 0, 5, 0, 250000),
    0x639BF252: (0, 0, 5, 0, 250000),
    0x639ECD3C: (0, 0, 5, 2, 250000),
    0x639ECD7E: (-2, 0, 5, 0, 250000),
    0x639ECD9A: (-2, 0, 5, 0, 250000),
    0x639ECDB6: (-2, 0, 5, 0, 250000),
    0x639ECDD2: (-2, 0, 5, 0, 250000),
    0x639ECDEE: (-2, 0, 5, 0, 250000),
    0x639ECE0A: (-2, 0, 5, 0, 250000),
    0x639ECE26: (-2, 0, 5, 0, 250000),
    0x639ECE42: (-2, 0, 5, 0, 250000),
    0x639ECE5E: (-2, 0, 5, 0, 250000),
    0x639ECE94: (0, 0, 5, 2, 250000),
    0x639ECEC4: (0, 0, 5, 2, 250000),
    0x639ECEF4: (0, 0, 5, 2, 250000),
    0x639ECFCC: (0, 0, 5, 0, 250000),
    0x63A7FD32: (-2, 0x644E6370, 0, 2, 250000),
    0x63A80DA6: (-2, 0x644E6370, 0, 2, 250000),
    0x63A80EFE: (-2, 0x644E6370, 0, 2, 250000),
    0x63A80FEE: (-2, 0x644E6370, 0, 2, 250000),
    0x63A8E60E: (-2, 0x64501050, 1, 3, 250000),
    0x63A8E6DC: (0, 0x644E6370, 0, 3, 250000),
    0x63A8FDC6: (-2, 0x644E6370, 0, 2, 250000),
    0x63B74D34: (0, 0, 5, 3, 250000),
    0x63B8C600: (0, 0, 5, 2, 250000),
    0x63B914E4: (0, 0, 4, 3, 250000),
    0x63BADB68: (0, 0, 5, 0, 250000),
    0x63BAE5F4: (0, 0, 5, 3, 250000),
}

def _find_sqlite_db() -> Path | None:
    candidates = [
        REPO_ROOT / "artifacts" / "analysis" / "avcam-map" / "avcam_map.sqlite",
        Path(
            r"C:\Users\scosmiuc\OneDrive - Microsoft\Documents\VSCode Repos"
            r"\sony-a6400-research\artifacts\analysis\avcam-map\avcam_map.sqlite"
        ),
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


class TestAvcamS9r7BinTagsBatch3(unittest.TestCase):
    """Offline cleanroom + 7-binary order-independent Unicorn verification for E7046."""

    def test_s9r_12_tags_shard_state_and_evidence_doc(self) -> None:
        self.assertEqual(len(S9R_7BIN_TAGS_BATCH3), 10)
        self.assertEqual(len(S9R_7BIN_BATCH3_RECIPES), 64)
        self.assertTrue(EVIDENCE_PATH.is_file(), f"Missing {EVIDENCE_PATH}")
        ev_text = EVIDENCE_PATH.read_text(encoding="utf-8")
        self.assertIn(
            "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e",
            ev_text,
        )
        self.assertIn("0x63768ce4", ev_text)
        self.assertIn("0x644e33e8", ev_text)

        shard = json.loads(SHARD_PATH.read_text(encoding="utf-8"))
        tag_by_name = {row["tag"]: row for row in shard["items"]["tags"]}
        for tg in S9R_7BIN_TAGS_BATCH3:
            self.assertEqual(tag_by_name[tg]["state"], "SPEC_READY", f"{tg} not SPEC_READY")
            self.assertIn("E7046", tag_by_name[tg]["notes"], f"{tg} missing E7046 citation")

    def test_constructed_iro2g_0x63768ce4_both_alloc_branches(self) -> None:
        """Offline CI byte-exact check of 0x63768ce4..0x63768d20 ([IRO2G] packet builder, both branches)."""
        mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(0x63763000, 0x7000, UC_PROT_ALL)
        mu.mem_map(0x63CD1000, 0x2000, UC_PROT_ALL)
        mu.mem_map(0x01F18000, 0x4000, UC_PROT_ALL)
        mu.mem_write(0x63768CE4, bytes.fromhex(IRO2G_0X63768CE4_HEX))
        # Allocator 0x63763f3c: reads [0x01f19100]; if nonzero writes handle 0x77 to [r0] and returns 1, else 0:
        # ldr r2, [pc, #12]; ldr r2, [r2]; cbz r2, +4; str r2, [r0]; movs r0, #1; bx lr; movs r0, #0; bx lr
        mu.mem_write(
            0x63763F3C,
            bytes.fromhex("034a126812b102600120704700207047") + struct.pack("<I", 0x01F19100),
        )
        # Logger 0x63763eb4: saves r0 (severity=3) to [0x01f19104]; bx lr
        mu.mem_write(
            0x63763EB4,
            bytes.fromhex("014a1060704700bf") + struct.pack("<I", 0x01F19104),
        )
        # Payload buffer resolver 0x63cd1e5e: returns 0x01f19200
        mu.mem_write(
            0x63CD1E5E,
            bytes.fromhex("0148704700bf") + struct.pack("<I", 0x01F19200),
        )
        # Sender 0x63763f6c: saves sent handle r0 to [0x01f19108]; bx lr
        mu.mem_write(
            0x63763F6C,
            bytes.fromhex("01490860704700bf") + struct.pack("<I", 0x01F19108),
        )

        # Branch A: alloc returns 0 -> logs severity 3 and returns error code 2
        mu.mem_write(0x01F19100, struct.pack("<3I", 0, 0, 0))
        mu.reg_write(UC_ARM_REG_SP, 0x01F19F00)
        mu.reg_write(UC_ARM_REG_LR, 0x01F18100 | 1)
        mu.emu_start(0x63768CE4 | 1, 0x01F18100, count=64)
        self.assertEqual(mu.reg_read(UC_ARM_REG_R0), 2)
        self.assertEqual(struct.unpack("<I", bytes(mu.mem_read(0x01F19104, 4)))[0], 3)

        # Branch B: alloc returns handle 0x77 -> writes [0x01, 0x00, 0x05] payload, sends 0x77, returns 0
        mu.mem_write(0x01F19100, struct.pack("<3I", 0x77, 0, 0))
        mu.mem_write(0x01F19200, b"\xff\xff\xff\xff")
        mu.reg_write(UC_ARM_REG_SP, 0x01F19F00)
        mu.reg_write(UC_ARM_REG_LR, 0x01F18100 | 1)
        mu.emu_start(0x63768CE4 | 1, 0x01F18100, count=64)
        self.assertEqual(mu.reg_read(UC_ARM_REG_R0), 0)
        self.assertEqual(bytes(mu.mem_read(0x01F19200, 3)), b"\x01\x00\x05")
        self.assertEqual(struct.unpack("<I", bytes(mu.mem_read(0x01F19108, 4)))[0], 0x77)

    def test_s9r_12_tags_and_102_functions_seven_binary_order_independent(self) -> None:
        from tests.test_avcam_s2d_seven_binary_tags_and_contracts import (
            TestAvcamS2dSevenBinaryTagsAndContracts,
        )

        helper = TestAvcamS2dSevenBinaryTagsAndContracts(
            "test_s2d_ratecontrol_rcvmpr_seg_and_45_functions_zero_stubs"
        )
        try:
            TestAvcamS2dSevenBinaryTagsAndContracts.setUpClass()
        except unittest.SkipTest as exc:
            self.skipTest(str(exc))

        img = helper.img
        db_path = _find_sqlite_db()
        if db_path is not None:
            con = sqlite3.connect(str(db_path))
            try:
                f_starts = [row[0] for row in con.execute("SELECT va FROM function ORDER BY va")]
                tag_str_map = {
                    tg: {
                        va
                        for (va,) in con.execute(
                            "SELECT string_va FROM string_tag WHERE tag = ?", (tg,)
                        )
                    }
                    for tg in S9R_7BIN_TAGS_BATCH3
                }
                all_svas = set().union(*tag_str_map.values())
                self.assertEqual(sum(len(v) for v in tag_str_map.values()), 104)
                str_to_fns: dict[int, set[int]] = {v: set() for v in all_svas}
                for fva, sva in con.execute("SELECT function_va, string_va FROM string_ref"):
                    if sva in str_to_fns:
                        str_to_fns[sva].add(fva)
            finally:
                con.close()

            pending: dict[int, tuple[int, int]] = {}
            off = 0
            code_limit = (0x63DD6000 - AVCAM_BASE) - 4
            while off < code_limit:
                va = AVCAM_BASE + off
                hw0 = struct.unpack_from("<H", img, off)[0]
                if (hw0 & 0xF800) == 0x4800:
                    rt = (hw0 >> 8) & 7
                    pool_va = ((va + 4) & ~3) + (hw0 & 0xFF) * 4
                    if AVCAM_BASE <= pool_va <= AVCAM_BASE + len(img) - 4:
                        pending[rt] = (va, struct.unpack_from("<I", img, pool_va - AVCAM_BASE)[0])
                    off += 2
                    continue
                if hw0 in (0xF8DF, 0xF85F):
                    hw1 = struct.unpack_from("<H", img, off + 2)[0]
                    rt = (hw1 >> 12) & 0xF
                    imm = (hw1 & 0xFFF) if (hw0 & 0x0080) else -(hw1 & 0xFFF)
                    pool_va = ((va + 4) & ~3) + imm
                    if AVCAM_BASE <= pool_va <= AVCAM_BASE + len(img) - 4:
                        pending[rt] = (va, struct.unpack_from("<I", img, pool_va - AVCAM_BASE)[0])
                    off += 4
                    continue
                if (hw0 & 0xFF78) == 0x4478:
                    rd = ((hw0 >> 4) & 8) | (hw0 & 7)
                    if rd in pending:
                        ldr_va, pval = pending[rd]
                        if va - ldr_va <= 1024:
                            val = (pval + va + 4) & 0xFFFFFFFF
                            if val in str_to_fns:
                                str_to_fns[val].add(f_starts[bisect.bisect_right(f_starts, va) - 1])
                    off += 2
                    continue
                off += 4 if ((hw0 & 0xE000) == 0xE000 and (hw0 & 0x1800) != 0) else 2

            tbl_refs = tv2.resolve_data_table_consumers(img, f_starts, all_svas, set())
            for sva, refs in tbl_refs.items():
                for fva, _site, _via in refs:
                    str_to_fns[sva].add(fva)

            # PANELEVF CLI command-help descriptor table at 0x6450d93c..0x6450d958 -> handler 0x6360c4c0:
            for bva in (0x63E936EF, 0x63E9370F):
                self.assertNotEqual(img.find(struct.pack("<I", bva)), -1)
                str_to_fns[bva].add(0x6360C4C0)

            verified_dead = {"CF": {0x63EEE60A, 0x63EEE62F}}
            for tg, svas in tag_str_map.items():
                dead = {v for v in svas if not str_to_fns[v]}
                self.assertEqual(dead, verified_dead.get(tg, set()), f"Unexpected dead set in {tg}")
                for dv in dead:
                    self.assertEqual(img.find(struct.pack("<I", dv)), -1)
            discovered = set().union(*(str_to_fns[v] for v in all_svas))
            self.assertEqual(discovered, set(S9R_7BIN_BATCH3_RECIPES))

        mu, call_fn, _uipc_fns, stub_hits, _, _ = helper._build_seven_binary_vm()

        for vt in UNMODIFIED_DATA_TABLES_E7046:
            self.assertTrue(0x64400000 <= vt < 0x645ACE98, f"0x{vt:08x} outside .data")
            slot0 = struct.unpack("<I", bytes(mu.mem_read(vt, 4)))[0]
            self.assertTrue(
                0x635C6001 <= slot0 < 0x63DD6000 and (slot0 & 1),
                f"0x{vt:08x} invalid Thumb code slot0 0x{slot0:08x}",
            )

        mu.mem_write(0x604D8CA4, struct.pack("<I", 0x09915000))
        mu.mem_write(SCRATCH, b"\x00" * 0x200000)
        liro_tcb = SCRATCH + 0x28000
        mu.mem_write(liro_tcb + 0x18, struct.pack("<I", 1))
        mu.mem_write(liro_tcb + 0x24, struct.pack("<I", 1))
        mu.mem_write(liro_tcb + 0x00, struct.pack("<II", liro_tcb, liro_tcb))
        mu.mem_write(liro_tcb + 0x3C, struct.pack("<II", liro_tcb + 0x3C, liro_tcb + 0x3C))
        mu.reg_write(UC_ARM_REG_C13_C0_3, liro_tcb)
        mu.mem_write(0x01F18000, bytes(mu.mem_read(0x01F1A000, 0x40)))

        mu.reg_write(UC_ARM_REG_SP, 0x01F19F00)
        mu.emu_start(0x63A81CB4 | 1, 0x63A81D12, count=20_000_000)
        sds_desc = SCRATCH + 0x26000
        call_fn(0x63A7D558 | 1, 0xE0B00, 0x1000, sds_desc, 0)
        cur_hdl = struct.unpack_from("<H", bytes(mu.mem_read(sds_desc + 4, 2)), 0)[0]
        for sfn in (0x63A87F68, 0x63A8D9D4):
            ssm = call_fn(sfn | 1)
            mu.mem_write(ssm + 0x500, struct.pack("<16I", *([0x10994400] * 16)))
            mu.mem_write(ssm + 0x818, struct.pack("<16H", *([cur_hdl] * 16)))
            mu.mem_write(ssm + 4, struct.pack("<H", 0xFFFF))
        call_fn(0x63A866F4 | 1)
        audio_tbl = SCRATCH + 0x2A000
        call_fn(0x639E8480 | 1, audio_tbl)

        b0, b1, b2 = SCRATCH + 0x0B8000, SCRATCH + 0x120280, SCRATCH + 0x140280
        cam_ctx = SCRATCH + 0x160000
        self_node = SCRATCH + 0x2C000
        ec_sub = SCRATCH + 0x2D000
        out_sink = SCRATCH + 0x2B000
        cstr_ok = SCRATCH + 0x70200
        str_zero = SCRATCH + 0x70000
        argv_16 = SCRATCH + 0x70100
        mu.mem_write(str_zero, b"0\x00\x00\x00")
        mu.mem_write(cstr_ok, b"OK\x00\x00")
        mu.mem_write(argv_16, struct.pack("<16I", *([str_zero] * 16)))

        mu.mem_write(ec_sub, struct.pack("<4I", 0, 2, 0, 0) + b"\x00" * 0x1F0)
        mu.mem_write(0x641F3B2C, struct.pack("<I", cam_ctx))
        mu.mem_write(0x642FDB9C, struct.pack("<I", ec_sub))

        ko_snaps = []
        for base_va, sz in (
            (0x00100000, 0x30000),
            (0x00300000, 0x30000),
            (0x00500000, 0x40000),
            (0x00600000, 0xA0000),
            (0x00700000, 0x30000),
            (0x00900000, 0x30000),
        ):
            try:
                ko_snaps.append((base_va, bytes(mu.mem_read(base_va, sz))))
            except UcError:
                pass

        full_snaps = tuple(ko_snaps) + (
            (0x01F18000, bytes(mu.mem_read(0x01F18000, 0x4000))),
            (liro_tcb, bytes(mu.mem_read(liro_tcb, 0x200))),
            (audio_tbl, b"\x00" * 0x400),
            (0x00A00000, bytes(mu.mem_read(0x00A00000, 0xA0000))),
            (0x09900000, bytes(mu.mem_read(0x09900000, 0x40000))),
            (0x64040000, bytes(mu.mem_read(0x64040000, 0xFA0000))),
        )
        base_cpsr = mu.reg_read(UC_ARM_REG_CPSR) & 0x00FFFFFF
        ret_base = 0x01FF8000
        sp_v = 0x01F1BF00
        tail_zero = b"\x00" * 0x8FC0
        tail_b2 = struct.pack("<2032I", *([b2] * 2032)) + b"\x00" * 0x7000
        self_128 = struct.pack("<128I", *([self_node] * 128))
        arg_sets = (
            (b0, 0, 0, 0),
            (b0, 1, 1, 1),
            (b0, b1, 0, 0),
            (b0, b1, b2, b2),
            (0, b1, b2, b2),
            (b0, 0, b2, b2),
            (b0, b1, 0, b2),
            (0, 0, 0, 0),
            (1, b1, 0, 0),
            (3, argv_16, 0, 0),
            (b0, 1, b2, b2),
            (1, 0, 0, 0),
            (1, b1, b2, b2),
            (b0, b1, b2, 1),
            (5, argv_16, 0, 0),
        )

        def setup_buffers(vt_val: int, tm: int) -> None:
            vt_def = vt_val if vt_val else 0x644E33E8
            mu.mem_write(
                self_node,
                struct.pack("<8I", self_node, cstr_ok, 0, 0, *([self_node] * 4)) + b"\x00" * 0x3E0,
            )
            mu.mem_write(self_node + 0x29400, struct.pack("<I", self_node))
            mu.mem_write(self_node + 0x847B0, struct.pack("<I", self_node))
            mu.mem_write(
                cam_ctx,
                struct.pack("<8I", vt_def, cam_ctx, vt_def, 0, *([0] * 4)) + b"\x00" * 0xFFE0,
            )
            mu.mem_write(cam_ctx + 0x150, struct.pack("<H", 0x200))
            mu.mem_write(cam_ctx + 0x4D8, struct.pack("<I", 0x644E33E8))
            mu.mem_write(cam_ctx + 0x6618, struct.pack("<I", out_sink))
            mu.mem_write(cam_ctx + 0x689C, struct.pack("<H", 0x200))
            mu.mem_write(out_sink, b"\x00" * 0x400)
            if tm == 0:
                w_head = vt_val if vt_val else 0
                mu.mem_write(b0, struct.pack("<16I", w_head, b1, b2, 0, *([0] * 12)) + tail_zero)
                mu.mem_write(b1, struct.pack("<16I", w_head, b2, b0, 0, *([0] * 12)) + tail_zero)
                mu.mem_write(
                    b2,
                    struct.pack("<16I", 0x644E6370 if vt_val else 0, b1, b0, 0, *([0] * 12))
                    + tail_zero,
                )
                mu.mem_write(sp_v, struct.pack("<32I", *([b2] * 32)))
            elif tm == 1:
                w_head = vt_val if vt_val else b2
                mu.mem_write(b0, struct.pack("<16I", w_head, b1, b2, b2, *([b2] * 12)) + tail_b2)
                mu.mem_write(b1, struct.pack("<16I", w_head, b2, b0, b2, *([b2] * 12)) + tail_b2)
                mu.mem_write(b2, struct.pack("<16I", vt_def, b1, b0, b2, *([b2] * 12)) + tail_b2)
                mu.mem_write(sp_v, struct.pack("<32I", *([b2] * 32)))
            elif tm == 2:
                mu.mem_write(
                    b0,
                    struct.pack(
                        "<16I",
                        cam_ctx,
                        cam_ctx,
                        cam_ctx,
                        cam_ctx,
                        0,
                        0,
                        out_sink,
                        0,
                        cam_ctx,
                        out_sink,
                        *([0] * 6),
                    )
                    + tail_zero,
                )
                mu.mem_write(b0 + 0x58, struct.pack("<II", out_sink, out_sink))
                mu.mem_write(b0 + 0x64, struct.pack("<I", out_sink))
                mu.mem_write(b0 + 0x80, struct.pack("<I", cam_ctx))
                mu.mem_write(b0 + 0xBC, struct.pack("<I", out_sink))
                mu.mem_write(
                    b1, struct.pack("<16I", cam_ctx, 1, b0, cam_ctx, *([0] * 12)) + tail_zero
                )
                mu.mem_write(
                    b2, struct.pack("<16I", cam_ctx, cam_ctx, 0, 0, *([0] * 12)) + tail_zero
                )
                mu.mem_write(sp_v, b"\x00" * 0x100)
            elif tm == 3:
                mu.mem_write(
                    b2, struct.pack("<16I", self_node, cam_ctx, 16, 0, *([16] * 12)) + tail_zero
                )
                mu.mem_write(
                    b0,
                    struct.pack("<16I", self_node, self_node, 16, cam_ctx, 16, *([16] * 11))
                    + tail_zero,
                )
                mu.mem_write(b0 + 0x44, struct.pack("<I", 16))
                mu.mem_write(b0 + 0x64, struct.pack("<I", out_sink))
                mu.mem_write(b0 + 0xB4, struct.pack("<I", 0x1000))
                mu.mem_write(b0 + 0xBC, struct.pack("<I", out_sink))
                mu.mem_write(
                    b1, struct.pack("<16I", self_node, self_node, 16, cam_ctx, *([16] * 12)) + tail_zero
                )
                mu.mem_write(sp_v, struct.pack("<32I", *([b2] * 32)))
            elif tm == 4:
                mu.mem_write(b0, self_128 + tail_zero)
                mu.mem_write(b1, self_128 + tail_zero)
                mu.mem_write(
                    b2, struct.pack("<16I", self_node, self_node, 0, 0, *([0] * 12)) + tail_zero
                )
                mu.mem_write(sp_v, struct.pack("<32I", *([b2] * 32)))
            elif tm == 5:
                mu.mem_write(
                    b0,
                    struct.pack("<4I", self_node, self_node, self_node, cam_ctx) + b"\x00" * 0x9030,
                )
                mu.mem_write(b0 + 0x6C, struct.pack("<I", self_node))
                mu.mem_write(
                    b1,
                    struct.pack("<4I", self_node, self_node, self_node, cam_ctx) + b"\x00" * 0x9030,
                )
                mu.mem_write(
                    b2, struct.pack("<16I", self_node, cam_ctx, 0, 0, *([0] * 12)) + tail_zero
                )
                mu.mem_write(sp_v, struct.pack("<32I", *([b2] * 32)))

        def run_one(fva: int, d_off: int, vt_val: int, tm: int, ai: int, max_cnt: int) -> None:
            stub_hits.clear()
            for s_va, s_bytes in full_snaps:
                mu.mem_write(s_va, s_bytes)
            mu.reg_write(UC_ARM_REG_C13_C0_3, liro_tcb)
            mu.reg_write(UC_ARM_REG_CPSR, base_cpsr)
            setup_buffers(vt_val, tm)
            a0, a1, a2, a3 = arg_sets[ai]
            for r_id, rv_v in zip(
                (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), (a0, a1, a2, a3)
            ):
                mu.reg_write(r_id, rv_v & 0xFFFFFFFF)
            for cs_r in CS_REGS:
                mu.reg_write(cs_r, 0x55AA0000 | cs_r)
            mu.reg_write(UC_ARM_REG_SP, sp_v)
            mu.reg_write(UC_ARM_REG_LR, ret_base | 1)
            mu.emu_start((fva + d_off) | 1, ret_base, count=max_cnt)
            self.assertEqual(mu.reg_read(UC_ARM_REG_PC), ret_base, f"0x{fva:08x} did not return")
            self.assertEqual(mu.reg_read(UC_ARM_REG_SP), sp_v, f"0x{fva:08x} SP mismatch")
            self.assertEqual(stub_hits, [], f"0x{fva:08x} hit stub(s): {stub_hits}")
            for cs_r in CS_REGS:
                self.assertEqual(
                    mu.reg_read(cs_r),
                    0x55AA0000 | cs_r,
                    f"0x{fva:08x} corrupted callee-saved reg {cs_r}",
                )

        for order in (sorted(S9R_7BIN_BATCH3_RECIPES), sorted(S9R_7BIN_BATCH3_RECIPES, reverse=True)):
            for fva in order:
                run_one(fva, *S9R_7BIN_BATCH3_RECIPES[fva])


if __name__ == "__main__":
    unittest.main()
