"""Unit and live unmodified binary replay tests for E9893 ZIMA Audio/Video-Codec PE ISA."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import unittest

from tools.research import zima_codec_pe as zcp
from tools.research import zima_dsp_isa as zima

REPO_ROOT = Path(__file__).resolve().parents[1]
SABIN_DIR = zcp.discover_canonical_sabin_dir(REPO_ROOT)
HAS_CANONICAL_SABIN = SABIN_DIR is not None and (SABIN_DIR / "sa_aaclcdec.bin").is_file()

PINNED_RECEIPT_SIZE = 15865
PINNED_RECEIPT_SHA256 = "055b45cec36833cc86f01b12ed0eb3a8372dc70d463eab0c8323b374b397311e"


def _make_bundle(
    *,
    ctrl: int = 0xB,
    alu_lanes: tuple[int, ...] = (zima.PE_LANE_NOP,) * 6,
    m0: int = zima.PE_M_NOP,
    m1: int = zima.PE_M_NOP,
    m0_mode: int = 0xF,
    m1_mode: int = 0xF,
    m0_wsrc: int = 0,
    lmem_wr: int = zima.PE_LMEM_WR_NOP,
    lmem_rd: int = zima.PE_LMEM_RD_NOP,
    lmem_wsrc: int = 0,
    xbar16: tuple[int, ...] = (zima.PE_XBAR_NOP,) * 16,
) -> zima.PeVliwBundle:
    w = 0
    for li, lv in enumerate(alu_lanes):
        w |= (lv & 0x1FFF) << (13 * li)
    w |= (m0 & 0x3FF) << 78
    w |= (m1 & 0x3FF) << 88
    p1_hi = (
        ((lmem_rd & 0x3F) << 34)
        | ((m0_mode & 0xF) << 40)
        | ((m0_wsrc & 0x7) << 44)
        | ((m1_mode & 0xF) << 47)
        | ((lmem_wr & 0x3F) << 51)
        | ((lmem_wsrc & 0x7) << 57)
        | ((xbar16[0] & 0xF) << 60)
    )
    w |= (p1_hi >> 34) << 98
    for i in range(15):
        w |= (xbar16[i + 1] & 0xF) << (128 + 4 * i)
    w |= (ctrl & 0xF) << 188
    p0 = w & 0xFFFFFFFFFFFFFFFF
    p1 = (w >> 64) & 0xFFFFFFFFFFFFFFFF
    p2 = (w >> 128) & 0xFFFFFFFFFFFFFFFF
    return zima.decode_pe_vliw_bundle(p0, p1, p2, index=2)


class TestZimaCodecPeDecoderAndFailClosed(unittest.TestCase):
    def test_alu_decoder_strictness_and_e9893_corrections(self) -> None:
        # L4/L5 opD -> mul [O]; L0..L3 opD remain and [O]
        w_opd = (0xD << 9) | (7 << 5) | 0x19
        op_l4, k_l4 = zcp.classify_codec_alu_lane(4, w_opd)
        self.assertEqual((op_l4.mnemonic, op_l4.confidence, k_l4), ("mul", "O", ("ALU", 4, 0xD, "mul")))
        op_l5, k_l5 = zcp.classify_codec_alu_lane(5, w_opd)
        self.assertEqual((op_l5.mnemonic, op_l5.confidence, k_l5), ("mul", "O", ("ALU", 5, 0xD, "mul")))
        op_l0, k_l0 = zcp.classify_codec_alu_lane(0, w_opd)
        self.assertEqual((op_l0.mnemonic, op_l0.confidence, k_l0), ("and", "O", None))

        # L5 opA -> sel_t0 [O]
        op_sel, k_sel = zcp.classify_codec_alu_lane(5, (0xA << 9) | (1 << 5) | 6)
        self.assertEqual((op_sel.mnemonic, op_sel.confidence, k_sel), ("sel_t0", "O", ("ALU", 5, 0xA, "sel_t0")))

        # sb=0x16 only [O] on L4 mov; remains [U] on other lanes
        w_sb16 = (0x0 << 9) | (0xF << 5) | 0x16
        op_sb16_ok, k_sb16_ok = zcp.classify_codec_alu_lane(4, w_sb16)
        self.assertEqual((op_sb16_ok.mnemonic, op_sb16_ok.confidence, k_sb16_ok), ("mov", "O", ("ALU", 4, 0x0, "mov_sb16")))
        op_sb16_u, k_sb16_u = zcp.classify_codec_alu_lane(1, w_sb16)
        self.assertEqual((op_sb16_u.confidence, k_sb16_u), ("U", None))

        # Unproven op6 remains [U] fail-closed across lanes
        op_unk6, k_unk6 = zcp.classify_codec_alu_lane(2, (0x6 << 9) | (1 << 5) | 2)
        self.assertEqual((op_unk6.confidence, k_unk6), ("U", None))
        op_unk6_l3, k_unk6_l3 = zcp.classify_codec_alu_lane(3, (0x6 << 9) | (1 << 5) | 2)
        self.assertEqual((op_unk6_l3.confidence, k_unk6_l3), ("U", None))

        # L3 opB (asr) & L3 opE (sub) are promoted [O] in base zima_dsp_isa.py by E9890 (k=None)
        op_l3_asr, k_l3_asr = zcp.classify_codec_alu_lane(3, (0xB << 9) | (1 << 5) | 2)
        self.assertEqual((op_l3_asr.confidence, k_l3_asr), ("O", None))
        op_l3_sub, k_l3_sub = zcp.classify_codec_alu_lane(3, (0xE << 9) | (1 << 5) | 2)
        self.assertEqual((op_l3_sub.confidence, k_l3_sub), ("O", None))

    def test_xbar_and_ctrl_unproven_stay_non_o(self) -> None:
        # XBAR 0xB remains [I] (never executed in codec kernels)
        b_xbar_i = _make_bundle(xbar16=(0xB,) + (zima.PE_XBAR_NOP,) * 15)
        dec_i, _ = zcp.disassemble_codec_pe_bundle(b_xbar_i)
        self.assertEqual(dec_i.confidence, "I")

        # CTRL=0xF remains [U] (H.264 decoder avcd boundary)
        b_ctrl_u = _make_bundle(ctrl=0xF)
        dec_u, _ = zcp.disassemble_codec_pe_bundle(b_ctrl_u)
        self.assertEqual(dec_u.confidence, "U")

    def test_simulator_fail_closed_faults(self) -> None:
        slot0 = zima.decode_pe_vliw_bundle(
            *(int.from_bytes(p, "little") for p in zima.PE_SLOT0_PLANES), index=0
        )
        slot1 = zima.decode_pe_vliw_bundle(
            *(int.from_bytes(p, "little") for p in zima.PE_SLOT1_NOP_PLANES), index=1
        )
        b_unk = _make_bundle(ctrl=0xF)
        mem_rd, mem_wr = zcp._make_memory_bus([(0x00100000, bytearray(0x100), False)])

        # 1. Unproven [U] bundle faults before execution
        sim = zcp.ZimaCodecPeSimulator()
        stream_unk = struct.pack("<I", (2 << 24))
        with self.assertRaises(zima.ZimaFault) as ctx:
            sim.run(stream_unk, 0x50000000, 0x50000000, (slot0, slot1, b_unk), mem_rd, mem_wr)
        self.assertEqual(ctx.exception.reason, "unproven_pe_bundle")

        # 2. OOB template index faults
        stream_oob_idx = struct.pack("<I", (99 << 24))
        with self.assertRaises(zima.ZimaFault) as ctx:
            sim.run(stream_oob_idx, 0x50000000, 0x50000000, (slot0, slot1), mem_rd, mem_wr)
        self.assertEqual(ctx.exception.reason, "pe_template_oob")

        # 3. OOB stream PC faults
        with self.assertRaises(zima.ZimaFault) as ctx:
            sim.run(stream_unk, 0x50000000, 0x50000100, (slot0, slot1), mem_rd, mem_wr)
        self.assertEqual(ctx.exception.reason, "pe_pc_oob")

        # 4. Write to read-only memory faults
        b_st = _make_bundle(m1=0x007, m1_mode=0x9, lmem_wr=0x38)
        sim_ro = zcp.ZimaCodecPeSimulator()
        sim_ro.regs[0] = 0x00100000
        with self.assertRaises(zima.ZimaFault) as ctx:
            sim_ro.run(struct.pack("<I", 2 << 24), 0x50000000, 0x50000000, (slot0, slot1, b_st), mem_rd, mem_wr)
        self.assertEqual(ctx.exception.reason, "pe_write_readonly")

        # 5. Unmapped read faults
        b_ld = _make_bundle(m0=0x037, m0_mode=0x0)
        sim_unm = zcp.ZimaCodecPeSimulator()
        sim_unm.regs[6] = 0xDEADBEEF
        with self.assertRaises(zima.ZimaFault) as ctx:
            sim_unm.run(struct.pack("<I", 2 << 24), 0x50000000, 0x50000000, (slot0, slot1, b_ld), mem_rd, mem_wr)
        self.assertEqual(ctx.exception.reason, "pe_unmapped_read")

        # 6. Cycle budget exhaustion faults
        stream_nop = struct.pack("<4I", 0x01000000, 0x01000000, 0x01000000, 0x01000000)
        with self.assertRaises(zima.ZimaFault) as ctx:
            zcp.ZimaCodecPeSimulator().run(stream_nop, 0x50000000, 0x50000000, (slot0, slot1), mem_rd, mem_wr, max_cycles=2)
        self.assertEqual(ctx.exception.reason, "pe_cycle_budget_exceeded")

        # 7. Unsupported ISA class faults
        with self.assertRaises(zima.ZimaFault) as ctx:
            zcp.ZimaCodecPeSimulator().run(stream_nop, 0x50000000, 0x50000000, (slot0, slot1), mem_rd, mem_wr, isa_class=0x1234)
        self.assertEqual(ctx.exception.reason, "unsupported_isa_class")


class TestZimaCodecPeShardIsolation(unittest.TestCase):
    def test_shards_annotate_11_codec_containers_and_honestly_retain_all_13_decompiled(self) -> None:
        shards_dir = REPO_ROOT / "docs" / "vcdcodec-map" / "shards"
        e9893_annotated: set[str] = set()
        codec_states: dict[str, tuple[str, list[str]]] = {}
        for p in sorted(shards_dir.glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            for item in data.get("items", {}).get("containers", []):
                cid = item["id"]
                ev = item.get("evidence", [])
                if "E9893" in ev:
                    self.assertIn(p.name, ("C2A_avce_encoder_limits.json", "C2D_codec_containers_adaptors.json"))
                    self.assertEqual(item["state"], "DECOMPILED")
                    e9893_annotated.add(cid)
                if cid in zcp.CODEC_13_CONTAINERS:
                    codec_states[cid] = (item["state"], list(ev))

        self.assertEqual(e9893_annotated, set(zcp.REPLAYED_11_CONTAINERS))
        for cid in zcp.CODEC_13_CONTAINERS:
            state, ev = codec_states[cid]
            self.assertEqual(state, "DECOMPILED")
            if cid in zcp.RETAINED_AVCD_CONTAINERS:
                self.assertNotIn("E9893", ev)


@unittest.skipUnless(HAS_CANONICAL_SABIN, "canonical ILCE-6400 2.00 sabin/ binaries not present")
class TestZimaCodecPeLiveBinaryReplays(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        assert SABIN_DIR is not None
        cls.report = zcp.run_all_codec_pe_replays(SABIN_DIR)

    def test_all_15_live_replays_and_4_scalar_pe_cosims_pass(self) -> None:
        r = self.report
        self.assertTrue(r["all_replays_passed"])
        self.assertEqual(r["replay_count"], 15)
        self.assertEqual(r["promoted_spec_ready_count"], 0)
        self.assertEqual(r["replayed_container_count"], 11)
        self.assertEqual(r["retained_decompiled_count"], 13)
        self.assertEqual(r["codec_containers_audited"], 13)
        self.assertEqual(r["entry_reachable_scalar_cfg_insns_13"], 155835)
        self.assertEqual(r["entry_reachable_scalar_cfg_non_O_outside_trampoline_13"], 0)
        self.assertEqual(r["codec_13_bundles_total"], 13767)
        self.assertEqual(r["codec_13_bundles_base_O"], 3718)
        self.assertEqual(r["codec_13_bundles_e9893_O"], 6192)

        for key in ("sa_aaclcdec_f32_i16", "sa_aaclcenc_mse", "sa_ac3dec_imdct", "sa_avce_perf_argmin"):
            self.assertIsNotNone(r["replays"][key]["scalar_pe_cosim"], f"missing scalar+PE co-sim on {key}")

    def test_e9893_every_codec_O_signature_is_live_executed(self) -> None:
        r = self.report
        self.assertEqual(r["declared_e9893_O_keys_count"], 60)
        self.assertEqual(r["live_executed_e9893_O_keys_count"], 60)
        self.assertEqual(r["unexecuted_declared_e9893_O_keys"], [])
        self.assertEqual(r["unexecuted_corpus_e9893_O_keys"], [])

    def test_deterministic_lf_receipt_matches_pinned_sha256(self) -> None:
        raw = (json.dumps(self.report, indent=2, sort_keys=True) + "\n").encode("utf-8")
        self.assertNotIn(b"\r", raw)
        self.assertEqual(len(raw), PINNED_RECEIPT_SIZE)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), PINNED_RECEIPT_SHA256)
        receipt_path = REPO_ROOT / zcp.DEFAULT_RECEIPT_REL
        if receipt_path.is_file():
            disk_raw = receipt_path.read_bytes()
            self.assertEqual(disk_raw, raw)


if __name__ == "__main__":
    unittest.main()
