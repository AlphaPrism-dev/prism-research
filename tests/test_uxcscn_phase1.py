"""Unit and live-Unicorn verification tests for #uxcscn Phase-1 (E3500003)."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import unittest

from tools.research import uxcscn_dashboard as dashboard
from tools.research import uxcscn_phase1_verify as p1

ROOT = Path(__file__).resolve().parents[1]
MAP_DIR = ROOT / "docs" / "uxcscn-map"


def _build_mode0_container(magic: bytes, records: list[bytes | None], *, outer_flags: int = 0) -> bytes:
    cnt = len(records)
    # 2-byte offset entries, pad table to 4-byte multiple
    tbl = bytearray()
    payload = bytearray()
    for rec in records:
        if rec is None:
            tbl += struct.pack("<H", 0xFFFF)
        else:
            assert (len(payload) & 3) == 0
            tbl += struct.pack("<H", len(payload) >> 2)
            payload += rec
            while len(payload) & 3:
                payload += b"\x00"
    while len(tbl) & 3:
        tbl += b"\x00"
    b0 = 8 | 0  # header_size=8, table_mode=0
    w1 = (len(tbl) << 11) | cnt
    return magic + struct.pack("<I", outer_flags) + bytes([b0, 0, 0, 0]) + struct.pack("<I", w1) + bytes(tbl) + bytes(payload)


def _build_mode3_container(records: list[bytes | None], split_idx: int) -> bytes:
    cnt = len(records)
    tbl = bytearray()
    payload = bytearray()
    for idx, rec in enumerate(records):
        if idx <= split_idx:
            if rec is None:
                tbl += struct.pack("<H", 0xFFFF)
            else:
                q = len(payload) >> 2
                assert q < 0x8000
                tbl += struct.pack("<H", q)
                payload += rec
                while len(payload) & 3:
                    payload += b"\x00"
        else:
            if rec is None:
                tbl += struct.pack("<HH", 0xFFFF, 0xFFFF)
            else:
                q = len(payload) >> 2
                hi = 0x8000 | ((q >> 16) & 0x7FFF)
                lo = q & 0xFFFF
                tbl += struct.pack("<HH", hi, lo)
                payload += rec
                while len(payload) & 3:
                    payload += b"\x00"
    while len(tbl) & 3:
        tbl += b"\x00"
    b0 = 12 | 3  # header_size=12, table_mode=3
    w1 = (len(tbl) << 11) | cnt
    inner = bytes([b0, 0, 0, 0]) + struct.pack("<I", w1) + struct.pack("<HH", split_idx, 0)
    return b"uxc\x07" + struct.pack("<I", 0) + inner + bytes(tbl) + bytes(payload)


class TestUxcscnPhase1Parsers(unittest.TestCase):
    """Fail-closed synthetic parser tests (firmware-independent, CI-safe)."""

    def test_header_rejects_bad_magic_and_flags(self) -> None:
        buf = _build_mode0_container(b"uxc\x07", [struct.pack("<II", 0x3A094000, 0xFF00FF00)])
        with self.assertRaises(p1.ParseError):
            p1.parse_container_header(b"BAD!" + buf[4:])
        with self.assertRaises(p1.ParseError):
            p1.parse_container_header(b"uxc\x07" + struct.pack("<I", 0x2000_0000) + buf[8:])
        with self.assertRaises(p1.ParseError):
            p1.parse_container_header(b"uxc\x07" + struct.pack("<I", 0x1000_0000) + buf[8:])

    def test_mode3_lookup_matches_libobj_encoding(self) -> None:
        recs = [
            struct.pack("<I", 0x1E04E000) + b"alpha\x00",
            None,
            struct.pack("<I", 0x1E04E002) + b"beta\x00",
            struct.pack("<I", 0x1E04E003) + b"gamma\x00",
        ]
        buf = _build_mode3_container(recs, split_idx=1)
        stats = p1.decode_string_table_stats(buf)
        self.assertEqual(stats["table_mode"], 3)
        self.assertEqual(stats["mode3_threshold"], 1)
        self.assertEqual(stats["entry_count"], 4)
        self.assertEqual(stats["valid_entries"], 3)
        self.assertEqual(stats["sparse_entries"], 1)
        # Ensure no raw string text is stored in stats
        serialized = json.dumps(stats)
        for forbidden in ("alpha", "beta", "gamma"):
            self.assertNotIn(forbidden, serialized)

    def test_string_table_rejects_invalid_utf8(self) -> None:
        bad = _build_mode0_container(b"uxc\x07", [struct.pack("<I", 0x1E04E000) + b"\xff\xfe\x00"])
        with self.assertRaises(p1.ParseError):
            p1.decode_string_table_stats(bad)

    def test_color_table_decode_and_tamper(self) -> None:
        buf = _build_mode0_container(
            b"uxc\x07",
            [
                struct.pack("<IBBBB", 0x3A094000, 10, 20, 30, 255),
                None,
                struct.pack("<IBBBB", 0x3A094002, 1, 2, 3, 4),
            ],
        )
        dec = p1.decode_color_table(buf)
        self.assertEqual(dec["valid_entries"], 2)
        self.assertEqual(dec["sparse_entries"], 1)
        self.assertEqual(dec["records"][0]["rgba"], [10, 20, 30, 255])

        bad = _build_mode0_container(b"uxc\x07", [struct.pack("<II", 0x1E094000, 0)])
        with self.assertRaises(p1.ParseError):
            p1.decode_color_table(bad)

    def test_lang_table_mixed_0x36_and_0x26(self) -> None:
        r0 = struct.pack("<I", 0x36066000) + b"FONT_UNIVERS\x00"
        r1 = struct.pack("<IHHI", 0x26066001, 0x0001, 0, 0x02066000) + b"\x00" * 8
        r2 = struct.pack("<IHHI", 0x26066002, 0x0100, 0, 0) + b"\x00" * 8
        buf = _build_mode0_container(b"uxc\x07", [r0, r1, r2])
        dec = p1.decode_lang_table(buf)
        self.assertEqual(dec["font_name_count"], 1)
        self.assertEqual(dec["font_attr_count"], 2)
        self.assertEqual(dec["unique_fonts"], ["FONT_UNIVERS"])
        self.assertEqual(dec["attr_records"][0]["font_id"], 0x02066000)

        bad_mask = struct.pack("<IHHI", 0x26066000, 0x00FF, 0, 0) + b"\x00" * 8
        with self.assertRaises(p1.ParseError):
            p1.decode_lang_table(_build_mode0_container(b"uxc\x07", [bad_mask]))

    def test_style_table_mask_0x0006_and_0x0008(self) -> None:
        r0 = struct.pack("<IHBBIIII", 0x2607A000, 0x0006, 20, 20, 0, 0xFFFFFFFF, 0x00010000, 0x00020002)
        r1 = struct.pack("<IHBBIIIIIII", 0x2607A001, 0x0008, 0, 0, 0, 0xFF112233, 0x00040000, 1, 0, 3, 0xFF000000)
        buf = _build_mode0_container(b"uxc\x07", [r0, r1])
        dec = p1.decode_style_table(buf)
        self.assertEqual(dec["valid_entries"], 2)
        self.assertEqual(dec["presence_mask_counts"], {"0x0006": 1, "0x0008": 1})
        self.assertEqual(dec["records"][0]["font_size"], 20)
        self.assertEqual(dec["records"][1]["fore_color_rgba"], [0x33, 0x22, 0x11, 0xFF])

        # Wrong length for mask 0x0008 must fail closed
        bad = struct.pack("<IHBBIIII", 0x2607A000, 0x0008, 0, 0, 0, 0, 0, 0)
        with self.assertRaises(p1.ParseError):
            p1.decode_style_table(_build_mode0_container(b"uxc\x07", [bad]))

    def test_uxd_odirect_raw_and_alignment_guard(self) -> None:
        # Build minimal 512-byte aligned O_DIRECT uxd\x07 with one 4x4 raw frame (32 bytes)
        # Header = 16 B, table = 4 B -> data_base = 20, desc at 24 -> payload at 512 => doff = 512 - 24 = 488
        doff = 512 - 24
        desc = struct.pack("<IIHHII", 0x1A000000, 0x80000000, 4, 4, 32, doff)
        prefix = _build_mode0_container(b"uxd\x07", [desc], outer_flags=0x0400_0000)
        pad = b"\x00" * (512 - len(prefix))
        buf = prefix + pad + (b"\xAA\x55" * 16)
        dec = p1.decode_uxd_image_atlas(buf)
        self.assertTrue(dec["o_direct"])
        self.assertEqual(dec["raw_verified"], 1)

        # Removing outer_flags bit 26 must fail closed
        no_odir = buf[:4] + struct.pack("<I", 0) + buf[8:]
        with self.assertRaises(p1.ParseError):
            p1.decode_uxd_image_atlas(no_odir)

    def test_phase1_shards_and_dashboard_consistency(self) -> None:
        denominators = dashboard.load_denominators(MAP_DIR)
        shards = dashboard.load_shards(MAP_DIR)
        dashboard.validate(denominators, shards)
        score = dashboard.compute(denominators, shards)
        self.assertEqual(score["shards"]["X1B_string_color_tables"]["maturity"], 1.0)
        self.assertEqual(score["shards"]["X1C_image_icon_atlases"]["maturity"], 1.0)
        self.assertEqual(score["shards"]["X1A_container_header_parser"]["states"]["LOCATED"], 0)
        self.assertGreaterEqual(score["shards"]["X1A_container_header_parser"]["states"]["SPEC_READY"], 3)
        self.assertGreaterEqual(round(score["overall"]["maturity"], 6), 0.68)


class TestUxcscnPhase1LiveUnicorn(unittest.TestCase):
    """Live Unicorn 2.1.4 spot-checks against unmodified ILCE-6400 2.00 firmware."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.fw = p1.resolve_nflasha15_root(ROOT)
            cls.libobj = cls.fw / "lib" / "libObj.so"
            cls.viewu2 = cls.fw / "lib" / "viewUnified2.so"
            cls.app_dir = cls.fw / "share" / "app"
            cls.available = cls.libobj.is_file() and cls.viewu2.is_file() and cls.app_dir.is_dir()
        except Exception:
            cls.available = False

    def test_x1a_live_unicorn_anchors(self) -> None:
        if not self.available:
            self.skipTest("unpacked ILCE-6400 2.00 firmware not available")
        lo = p1.ElfUnicornRunner(self.libobj, p1.LIBOBJ_SHA256)
        vu = p1.ElfUnicornRunner(
            self.viewu2,
            p1.VIEWUNIFIED2_SHA256,
            got_hooks={p1.VIEWU2_GOT_MALLOC: p1._got_malloc},
        )
        res = p1.verify_x1a_live(lo, vu, self.app_dir)
        self.assertTrue(res["offset_table_parser_live_ok"])
        self.assertTrue(res["magic_branch_live_ok"])
        self.assertTrue(res["view_setting_menu_factory_live_ok"])
        self.assertEqual(res["view_root_powersw_group_hash"], "0xfb002cb9")
        self.assertEqual(len(res["view_setting_menu_rtti_classes"]), 19)
        self.assertEqual(len(res["view_root_powersw_rtti_classes"]), 10)

    def test_x1b_and_x1c_live_representative_containers(self) -> None:
        if not self.available:
            self.skipTest("unpacked ILCE-6400 2.00 firmware not available")
        lo = p1.ElfUnicornRunner(self.libobj, p1.LIBOBJ_SHA256)

        # X1B representative check: color, lang, style, mode-0 string, mode-3 string
        c_dec = p1.decode_color_table((self.app_dir / "color_cmn.uxc").read_bytes())
        self.assertEqual((c_dec["valid_entries"], c_dec["entry_count"]), (28, 35))
        l_dec = p1.decode_lang_table((self.app_dir / "lang_cmn.uxc").read_bytes())
        self.assertEqual((l_dec["font_name_count"], l_dec["font_attr_count"]), (5, 42))
        s_dec = p1.decode_style_table((self.app_dir / "style_cmn.uxc").read_bytes())
        self.assertEqual(s_dec["presence_mask_counts"], {"0x0006": 33, "0x0008": 26})

        for fname, exp_mode in (("string_canadianfrench.uxc", 0), ("string_english.uxc", 3)):
            buf = (self.app_dir / fname).read_bytes()
            stats = p1.decode_string_table_stats(buf)
            self.assertEqual(stats["table_mode"], exp_mode)
            addr = lo.write_data(0, buf)
            hdr = p1.parse_container_header(buf)
            for idx in (0, 1, 500, hdr.entry_count - 1, hdr.entry_count):
                got = lo.call_thumb(p1.LIBOBJ_FN_ENTRY_PTR, addr + 8, idx)
                off = p1.lookup_entry_file_offset(buf, hdr, idx)
                self.assertEqual(got, (addr + off) if off is not None else 0)

        # X1C representative check: O_DIRECT + LDEC + 9-patch (0xe8000000)
        odir = p1.decode_uxd_image_atlas((self.app_dir / "image_cmn_o_direct_169.uxc").read_bytes())
        self.assertTrue(odir["o_direct"])
        self.assertEqual(odir["raw_verified"], 2)

        entry = p1.decode_uxd_image_atlas((self.app_dir / "image_DSC_Entry_Only_169.uxc").read_bytes())
        self.assertEqual(entry["valid_entries"], entry["ldec_verified"])
        self.assertEqual(entry["ninepatch_verified"], 2)


if __name__ == "__main__":
    unittest.main()
