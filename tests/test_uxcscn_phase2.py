"""Unit and live-Unicorn verification tests for #uxcscn Phase-2 (E3500004)."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import unittest

from tools.research import uxcscn_dashboard as dashboard
from tools.research import uxcscn_phase1_verify as p1
from tools.research import uxcscn_phase2_verify as p2

ROOT = Path(__file__).resolve().parents[1]
MAP_DIR = ROOT / "docs" / "uxcscn-map"


def _make_scene_record(
    res_id: int,
    nodes_raw: list[bytes],
    sec2_groups_raw: list[bytes],
) -> bytes:
    # Section 1
    sec1 = bytearray(struct.pack("<IB", 0, len(nodes_raw)))
    if nodes_raw:
        tb = 2 * len(nodes_raw) + 1
        sec1 += bytes([tb, 0])
        cur = tb
        for nb in nodes_raw[:-1]:
            cur += len(nb)
            sec1 += struct.pack("<H", cur)
        for nb in nodes_raw:
            sec1 += nb

    # Section 2
    sec2 = bytearray([len(sec2_groups_raw)])
    if sec2_groups_raw:
        cur = 1 + 2 * len(sec2_groups_raw)
        for gb in sec2_groups_raw:
            sec2 += struct.pack("<H", cur)
            cur += len(gb)
        for gb in sec2_groups_raw:
            sec2 += gb

    sec2_rel = (0x38 + len(sec1)) - 4
    sec2_end_rel = sec2_rel + len(sec2)
    sec2_end = 4 + sec2_end_rel
    sec3_len = 4 - (sec2_end % 4)
    hdr = struct.pack(
        "<14I",
        res_id, 0, 0, 2, 0, 9, 0, 0x38, sec2_rel, sec2_end_rel, sec2_end_rel, 0, 0, 0,
    )
    return hdr + bytes(sec1) + bytes(sec2) + (b"\x00" * sec3_len)


class TestUxcscnPhase2Parsers(unittest.TestCase):
    """Fail-closed synthetic scene-record & round-trip tests (CI-safe)."""

    def test_empty_scene_roundtrip(self) -> None:
        rec = _make_scene_record(0x7E010000, [], [])
        parsed = p2.decode_scene_record_exact(rec, expected_slot=0)
        self.assertEqual(parsed["node_count"], 0)
        self.assertEqual(parsed["sec2_group_count"], 0)
        self.assertEqual(p2.encode_scene_record_exact(parsed), rec)

    def test_full_scene_with_nodes_refs_str_digest_and_sec2_roundtrip(self) -> None:
        # Node 0: Position (vec2 of Q16.16) + Size (2x Q16.16) + tag 0x0b string + tag 0x90 ref
        prop_pos = struct.pack("<IBBBiBi", p2.PROP_POSITION, 1, 0x0E, 0x08, 10 << 16, 0x08, 20 << 16)
        prop_sz = struct.pack("<IBBiBi", p2.PROP_SIZE, 2, 0x08, 320 << 16, 0x08, 240 << 16)
        prop_str = struct.pack("<IBBH", 0x11223344, 1, 0x0B, 6) + b"SECRET"
        prop_ref = struct.pack("<IBBH", 0x55667788, 1, 0x90, 42)
        node0 = struct.pack("<IIIBB", 0xAAAA0001, 0xBBBB0001, 0xCCCC0001, 0, 4) + prop_pos + prop_sz + prop_str + prop_ref

        # Section 2 group 0 with 1 target widget and 1 bool override property
        ov_prop = struct.pack("<IBBB", 0x50D2DA33, 1, 0x11, 1)
        tgt0 = struct.pack("<IB", 0xBBBB0001, 1) + ov_prop
        grp0 = struct.pack("<IB", 0xD10C3927, 1) + tgt0

        rec = _make_scene_record(0x7E020003, [node0], [grp0])
        parsed = p2.decode_scene_record_exact(rec, expected_slot=3)
        self.assertEqual(parsed["node_count"], 1)
        self.assertEqual(parsed["rects"], [{"x": 10.0, "y": 20.0, "w": 320.0, "h": 240.0}])
        self.assertEqual(parsed["sec2_group_count"], 1)
        self.assertEqual(parsed["sec2_groups"][0]["targets"][0]["prop_count"], 1)
        self.assertEqual(p2.encode_scene_record_exact(parsed), rec)

        # Ensure raw 0x0b string text is NEVER stored in parsed metadata (only byte_len + sha256)
        str_arg = parsed["nodes"][0]["props"][2]["args"][0]
        self.assertEqual(str_arg["kind"], "str_digest")
        self.assertEqual(str_arg["byte_len"], 6)
        self.assertNotIn("SECRET", json.dumps({k: v for k, v in str_arg.items() if k != "raw"}))

    def test_tamper_rejection(self) -> None:
        ov_prop = struct.pack("<IBBB", 0x50D2DA33, 1, 0x11, 1)
        grp0 = struct.pack("<IB", 0xD10C3927, 1) + struct.pack("<IB", 0x12345678, 1) + ov_prop
        node0 = struct.pack("<IIIBB", 0x1, 0x2, 0x3, 0, 1) + ov_prop
        rec = _make_scene_record(0x7E000000, [node0], [grp0])

        # Bad namespace
        with self.assertRaises(p2.SceneParseError):
            p2.decode_scene_record_exact(struct.pack("<I", 0x1E000000) + rec[4:])
        # Bad fixed header constant (+0x0c != 2)
        bad_hdr = bytearray(rec)
        struct.pack_into("<I", bad_hdr, 0x0C, 99)
        with self.assertRaises(p2.SceneParseError):
            p2.decode_scene_record_exact(bytes(bad_hdr))
        # Non-zero byte in Section-3 tail padding
        bad_pad = bytearray(rec)
        bad_pad[-1] = 0x7F
        with self.assertRaises(p2.SceneParseError):
            p2.decode_scene_record_exact(bytes(bad_pad))
        # Extra unparsed byte inside node
        bad_node = _make_scene_record(0x7E000000, [node0 + b"\x00"], [])
        with self.assertRaises(p2.SceneParseError):
            p2.decode_scene_record_exact(bad_node)

    def test_phase2_shards_and_dashboard_consistency(self) -> None:
        denominators = dashboard.load_denominators(MAP_DIR)
        shards = dashboard.load_shards(MAP_DIR)
        dashboard.validate(denominators, shards)
        score = dashboard.compute(denominators, shards)
        for sid in (
            "X1B_string_color_tables",
            "X1C_image_icon_atlases",
            "X2A_root_power_boot_scenes",
            "X2B_menu_fn_caution_layouts",
            "X2C_shooting_rec_playback_scenes",
            "X9R_residue",
        ):
            self.assertEqual(score["shards"][sid]["maturity"], 1.0, sid)
        self.assertGreaterEqual(score["shards"]["X1A_container_header_parser"]["states"]["SPEC_READY"], 4)
        self.assertLessEqual(score["shards"]["X1A_container_header_parser"]["states"]["DECOMPILED"], 8)
        self.assertGreaterEqual(round(score["overall"]["maturity"], 6), 0.986666)


class TestUxcscnPhase2LiveUnicorn(unittest.TestCase):
    """Live Unicorn 2.1.4 spot-checks on unmodified ILCE-6400 2.00 libObj.so & viewUnified*.so."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.fw = p1.resolve_nflasha15_root(ROOT)
            cls.libobj = cls.fw / "lib" / "libObj.so"
            cls.app_dir = cls.fw / "share" / "app"
            cls.lib_dir = cls.fw / "lib"
            cls.available = cls.libobj.is_file() and cls.app_dir.is_dir() and cls.lib_dir.is_dir()
        except Exception:
            cls.available = False

    def test_x1a_widget_layouter_sys_initialize_live(self) -> None:
        if not self.available:
            self.skipTest("unpacked ILCE-6400 2.00 firmware not available")
        lo = p2.LibObjPhase2Runner(self.libobj, p2.LIBOBJ_SHA256)
        res = p2.verify_x1a_phase2_live(lo)
        self.assertTrue(res["widget_layouter_sys_initialize_live_ok"])
        self.assertEqual((res["first_call_ret"], res["second_call_ret"]), (1, 0))

    def test_representative_scenes_live_unicorn_and_roundtrip(self) -> None:
        if not self.available:
            self.skipTest("unpacked ILCE-6400 2.00 firmware not available")
        lo = p2.LibObjPhase2Runner(self.libobj, p2.LIBOBJ_SHA256)
        out_len = lo.alloc(4)
        q16_ptr = lo.alloc(4)

        for fname in ("viewRootPowerSw.uxc", "viewSettingMenu.uxc", "master_browser.uxc", "viewAccessPoint.uxc"):
            buf = (self.app_dir / fname).read_bytes()
            hdr = p1.parse_container_header(buf)
            base = lo.write_data(0, buf)
            self.assertEqual(lo.call_thumb(p1.LIBOBJ_FN_CHECK_UXC, base), 1)
            valid = []
            for idx in range(hdr.entry_count + 1):
                got = lo.call_thumb(p1.LIBOBJ_FN_ENTRY_PTR, base + 8, idx)
                off = p1.lookup_entry_file_offset(buf, hdr, idx)
                self.assertEqual(got, (base + off) if off is not None else 0)
                if off is not None:
                    valid.append((idx, off))
            for i, (slot, fp) in enumerate(valid):
                nxt = valid[i + 1][1] if i + 1 < len(valid) else len(buf)
                rec = buf[fp:nxt]
                parsed = p2.decode_scene_record_exact(rec, expected_slot=slot)
                self.assertEqual(p2.encode_scene_record_exact(parsed), rec)
                for node in parsed["nodes"][:1]:
                    for prop in node["props"]:
                        if not prop["has_ref"]:
                            lo.uc.mem_write(out_len, struct.pack("<I", 0))
                            ret = lo.call_thumb(
                                p2.LIBOBJ_FN_PARSE_PROP,
                                0, base + fp + prop["rec_offset"], 0, 0,
                                stack_args=(out_len, 0, 1),
                            )
                            self.assertEqual(ret, 1)
                            self.assertEqual(struct.unpack("<I", lo.uc.mem_read(out_len, 4))[0], prop["byte_len"])
                            break
                for grp in parsed["sec2_groups"][:1]:
                    for tgt in grp["targets"]:
                        if not tgt["has_ref"]:
                            lo.uc.mem_write(out_len, struct.pack("<I", 0))
                            ret = lo.call_thumb(
                                p2.LIBOBJ_FN_PARSE_SEC2_TARGET,
                                0, (tgt["instance_hash"] ^ 1) & 0xFFFFFFFF, 0, base + fp + tgt["rec_offset"],
                                stack_args=(0, out_len),
                            )
                            self.assertEqual(ret, 0)
                            self.assertEqual(struct.unpack("<I", lo.uc.mem_read(out_len, 4))[0], tgt["byte_len"])
                            break

        # Live Q16.16->f32 check
        lo.uc.mem_write(q16_ptr, struct.pack("<i", 640 << 16))
        bits = lo.call_thumb(p2.LIBOBJ_FN_Q16_TO_F32, q16_ptr)
        self.assertEqual(struct.unpack("<f", struct.pack("<I", bits))[0], 640.0)

        # Full 183/183 LG_*::MyLayoutGroupConverter RTTI coverage across viewUnified2..8.so
        shards = dashboard.load_shards(MAP_DIR)
        all_scenes = {
            item["name"]
            for sid in p2.SCENE_SHARD_IDS
            for item in shards[sid]["items"]["containers"]
        }
        rtti = p2.scan_view_unified_rtti(self.lib_dir, all_scenes)
        self.assertEqual(rtti["matched_count"], 183)


if __name__ == "__main__":
    unittest.main()
