"""Unit tests for src/a6400/uxc_codec.py (synthetic + 228/228 ILCE-6400 byte-exact round-trip)."""
from __future__ import annotations

import struct
import unittest
from pathlib import Path

from src.a6400 import uxc_codec as uc

ROOT = Path(__file__).resolve().parents[1]


def _synthetic_scene_container() -> bytes:
    scene = {
        "res_id": 0x7E008000,
        "nodes": [
            {
                "class_hash": 0x169A28B3,
                "instance_hash": 0x11223344,
                "style_hash": 0,
                "sub_flags": 0,
                "props": [
                    {"prop_id": uc.PROP_POSITION, "args": [uc.tv_vec2(uc.tv_q16(10.5), uc.tv_q16(20.25))]},
                    {"prop_id": uc.PROP_SIZE, "args": [uc.tv_q16(100.0), uc.tv_q16(40.0)]},
                    {"prop_id": 0xA7394CC3, "args": [uc.tv_u8(1)]},
                ],
            }
        ],
        "sec2_groups": [
            {
                "state_hash": 0xCAFEBABE,
                "targets": [
                    {
                        "instance_hash": 0x11223344,
                        "props": [{"prop_id": 0xA7394CC3, "args": [uc.tv_u8(0)]}],
                    }
                ],
            }
        ],
    }
    rec0 = uc.encode_scene_record(scene)
    c = uc.UxcContainer(
        magic=uc.MAGIC_UXC,
        outer_flags=0,
        o_direct=False,
        is_external=0,
        table_mode=0,
        sub_flags=0,
        container_id=0x0042,
        records=[rec0, None],
    )
    return uc.encode_container(c)


class TestUxcCodec(unittest.TestCase):
    def test_synthetic_modes_0_1_3_round_trip(self) -> None:
        raw0 = _synthetic_scene_container()
        c0 = uc.decode_container(raw0)
        self.assertEqual(uc.encode_container(c0), raw0)
        self.assertEqual(c0.container_id, 0x0042)
        self.assertEqual(len(c0.records), 2)
        self.assertIsNone(c0.records[1])

        dec = uc.decode_scene_record(c0.records[0], expected_slot=0)
        self.assertEqual(dec["node_count"], 1)
        self.assertEqual(dec["sec2_group_count"], 1)
        self.assertEqual(uc.encode_scene_record(dec), c0.records[0])

        # Mode 1
        c1 = uc.UxcContainer(
            magic=uc.MAGIC_UXC, outer_flags=0, o_direct=False, is_external=0,
            table_mode=1, sub_flags=0, container_id=7, records=c0.records,
        )
        raw1 = uc.encode_container(c1)
        self.assertEqual(uc.encode_container(uc.decode_container(raw1)), raw1)

        # Mode 3 with payload > MAX_MODE3_LO_OFFSET
        big = uc.encode_string_record(0x1E000000, "A" * 132_000)
        s2 = uc.encode_string_record(0x1E000002, "hello")
        c3 = uc.UxcContainer(
            magic=uc.MAGIC_UXC, outer_flags=0, o_direct=False, is_external=0,
            table_mode=3, sub_flags=0, container_id=9, records=[big, None, s2],
        )
        raw3 = uc.encode_container(c3)
        c3_dec = uc.decode_container(raw3)
        self.assertEqual(c3_dec.table_mode, 3)
        self.assertEqual(c3_dec.records[0], big)
        self.assertIsNone(c3_dec.records[1])
        self.assertEqual(c3_dec.records[2], s2)
        self.assertEqual(uc.encode_container(c3_dec), raw3)

    def test_auxiliary_record_codecs_and_redaction(self) -> None:
        # 0x1e string never exposes raw text in decode_string_record
        srec = uc.encode_string_record(0x1E000005, "FilmSim")
        sdec = uc.decode_string_record(srec)
        self.assertEqual(sdec["res_id"], 0x1E000005)
        self.assertEqual(sdec["byte_len"], 7)
        self.assertNotIn("text", sdec)

        # 0x3a color
        crec = uc.encode_color_record(0x3A000001, [12, 34, 56, 255])
        cdec = uc.decode_color_record(crec)
        self.assertEqual(cdec["rgba"], [12, 34, 56, 255])
        self.assertEqual(uc.encode_color_record(cdec["res_id"], cdec["rgba"]), crec)

        # 0x26 style
        st_rec = uc.encode_style_record({"res_id": 0x26000002, "presence_mask": 0x0006, "font_size": 24, "font_width": 12})
        st_dec = uc.decode_style_record(st_rec)
        self.assertEqual(st_dec["font_size"], 24)
        self.assertEqual(st_dec["font_width"], 12)
        self.assertEqual(uc.encode_style_record(st_dec), st_rec)

        # 0x36 lang font name
        lrec = uc.encode_lang_record({"res_id": 0x36000000, "kind": "font_name", "font_name": "FONT_UNIVERS"})
        ldec = uc.decode_lang_record(lrec)
        self.assertEqual(ldec["font_name"], "FONT_UNIVERS")
        self.assertEqual(uc.encode_lang_record(ldec), lrec)

    def test_fail_closed_invalid_inputs(self) -> None:
        with self.assertRaises(uc.UxcCodecError):
            uc.decode_container(b"BAD\x00" + b"\x00" * 32)
        with self.assertRaises(uc.UxcCodecError):
            uc.decode_container(b"uxc\x07\x00\x00")
        with self.assertRaises(uc.UxcCodecError):
            uc.decode_scene_record(b"\x00" * 16)
        with self.assertRaises(uc.UxcCodecError):
            uc.decode_typed_value(b"\x99\x00\x00", 0)
        with self.assertRaises(uc.UxcCodecError):
            uc.encode_color_record(0x3A000000, [0, 0, 0, 300])

    def test_corpus_228_byte_exact_round_trip(self) -> None:
        try:
            from tools.research import uxcscn_phase1_verify as p1
            app_dir = p1.resolve_nflasha15_root(ROOT) / "share" / "app"
        except Exception as exc:
            self.skipTest(f"local firmware corpus unavailable in CI: {exc}")
        if not app_dir.is_dir():
            self.skipTest("local firmware share/app directory unavailable in CI")

        files = sorted(list(app_dir.glob("*.uxc")) + list(app_dir.glob("*.uxd")))
        self.assertEqual(len(files), 228)
        scenes = 0
        for fp in files:
            raw = fp.read_bytes()
            c = uc.decode_container(raw)
            self.assertEqual(uc.encode_container(c), raw, f"container round-trip mismatch: {fp.name}")
            for idx, rec in enumerate(c.records):
                if rec is not None and len(rec) >= 4 and rec[3] == 0x7E:
                    dec = uc.decode_scene_record(rec, expected_slot=idx)
                    self.assertEqual(uc.encode_scene_record(dec), rec, f"scene round-trip mismatch: {fp.name}[{idx}]")
                    scenes += 1
        self.assertEqual(scenes, 1539)


if __name__ == "__main__":
    unittest.main()
