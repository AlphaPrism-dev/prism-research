"""Constructed channel tables, message fields and AVC syntax. No firmware or devices."""

from __future__ import annotations

from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest

from tools.research import vcdcodec_avc_geometry as geo


def open_row(w, h, *, stream=4, rec=7, rate=2, scan=0, quality=11):
    return struct.pack("<IHH4I", stream, w, h, rec, rate, scan, quality) + bytes(76)


def channel_row(avc):
    stream, _, rec, rate, scan, quality = struct.unpack_from("<6I", avc)
    return struct.pack("<6I", stream, rec, rate, scan, quality, 123) + avc[4:8] + bytes(12)


def constructed_sps(*, field=False, chroma=1, crop=(0, 6, 0, 4), sar=None, vui=True, main=False):
    """Synthesize a small SPS prefix from syntax elements, including nonzero origins."""
    def ue(number):
        value = f"{number + 1:b}"
        return "0" * (len(value) - 1) + value

    profile, depth = (100, 0) if chroma == 1 else (122, 2)
    bits = f"{77 if main else profile:08b}" + "00000000" + f"{41:08b}" + ue(0)
    if not main:
        bits += ue(chroma) + ue(depth) * 2 + "00"
    bits += ue(0) * 3 + ue(1) + "0" + ue(101) + ue(33 if field else 67)
    bits += ("00" if field else "1") + "1"
    bits += ("1" + "".join(map(ue, crop))) if any(crop) else "0"
    bits += "1" if vui else "0"
    if vui:
        bits += "0" if sar is None else "111111111" + f"{sar[0]:016b}{sar[1]:016b}"
    bits += "1"
    bits += "0" * (-len(bits) % 8)
    nal = bytearray([0x67])
    for i in range(0, len(bits), 8):
        value = int(bits[i:i+8], 2)
        if nal[-2:] == b"\0\0" and value <= 3:
            nal.append(3)
        nal.append(value)
    return bytes(nal)


class GeometryTests(unittest.TestCase):
    def test_bad_identity_fails_before_emulation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "not-firmware"
            with self.assertRaisesRegex(geo.Mismatch, "unpack_firmware"):
                geo.ensure_ready(p, p)
            p.write_bytes(b"fixture")
            with self.assertRaisesRegex(geo.Mismatch, "bytes"):
                geo.ensure_ready(p, p)
            self.assertEqual(p.read_bytes(), b"fixture")

    def test_lookup_preserves_full_width_precedence_and_height_fallback(self):
        avc = [open_row(1440, 1080), open_row(1920, 1080, rec=0xFFFFFFFF), open_row(1920, 1080)]
        for channel in (True, False):
            table = list(map(channel_row, avc)) if channel else avc
            for key, expected in (
                (geo.key_for(avc[2], (1920, 1080)), [("wildcard", 1), ("fixed", 2)]),
                (geo.key_for(open_row(1920, 1080, rec=8), (1920, 1080)), [("wildcard", 1)]),
                (geo.key_for(open_row(1920, 1080, rate=3), (1920, 1080)), [("size", 1)]),
                (geo.key_for(avc[2], (1620, 1080)), [("height", 0)]),
                (geo.key_for(avc[2], (1920, 1280)), []),
                (geo.key_for(open_row(1920, 1080, stream=17), (1920, 1080)), []),
            ):
                self.assertEqual(geo.select_row(table, key, channel=channel), expected)

    def test_channel_extent_depends_on_key_and_selected_record(self):
        channel = channel_row(open_row(1440, 540))
        for stream, rate, scan, size in (
            (4, 5, 0, (3840, 2160)), (4, 6, 0, (1920, 1080)), (4, 9, 0, (1920, 1080)),
            (4, 10, 0, (3840, 2160)), (5, 6, 0, (1440, 540)), (5, 2, 1, (1440, 1080)),
        ):
            key = geo.key_for(open_row(810, 540, stream=stream, rate=rate, scan=scan), (810, 540))
            self.assertEqual(geo.channel_size(channel, key), size)

    def test_leading_pictures_use_the_secondary_selector(self):
        body = bytearray(168)
        with self.assertRaises(geo.Mismatch):
            geo.leading_pictures(body)
        for n, step, selector, expected in ((15, 3, 0, 2), (60, 2, 0, 1),
                                             (14, 2, 1, 2), (14, 2, 0, 1), (12, 1, 0, 0)):
            struct.pack_into("<HBxB", body, 0x5E, n, step, selector)
            self.assertEqual(geo.leading_pictures(body), expected)

    def test_es_span_floor_and_byte_rounding(self):
        for value, expected in ((0, 2048), (8192, 2048), (10000, 2048), (16384, 2048),
                                (16385, 3072), (0x601893, 0xC0400), (0x2000000, 0x400000)):
            self.assertEqual(geo.es_span(value), expected)

    def test_mes_uses_padded_area_and_distinct_field_thresholds(self):
        self.assertEqual(geo.grid(864, 480, 1), (0x0F1B, 0x1E36))
        self.assertEqual(geo.grid(866, 480, 1), (0x080E, 0x1E37))
        self.assertEqual(geo.grid(1920, 1088, 0), (0x221E, 0x4478))
        self.assertEqual(geo.grid(1920, 1090, 0), (0x121E, 0x4578))
        self.assertEqual(geo.grid(2048, 128, 1), (0x0440, 0x0880))
        self.assertEqual(geo.grid(2050, 128, 1), (0x0421, 0x0881))

    def test_mes_byte_lane_is_distinct_from_sps_minus_one(self):
        self.assertEqual(geo.grid(3240, 2160, 1), (0x2233, 0x87CB))
        self.assertEqual(geo.grid(4080, 2160, 1), (0x2240, 0x87FF))
        self.assertEqual(geo.grid(4082, 2160, 1), (0x2240, 0x8700))
        self.assertEqual(geo.grid(4096, 2160, 1), (0x2240, 0x8700))

    def test_crop_unit_depends_on_chroma_and_field_coding(self):
        for field, chroma, bottom in ((False, 1, 4), (False, 2, 8), (True, 1, 2), (True, 2, 4)):
            nal = constructed_sps(field=field, chroma=chroma, crop=(1, 5, 1, bottom - 1))
            sps = geo.decode_sps(nal)
            self.assertEqual(sps["coded"], (1632, 1088))
            self.assertEqual(sps["visible"], (1620, 1080))
            self.assertEqual(sps["depth"], 8 if chroma == 1 else 10)

    def test_sar_does_not_change_sample_count(self):
        for vui, sar in ((False, None), (True, None), (True, (4, 3)), (True, (17, 19))):
            sps = geo.decode_sps(constructed_sps(vui=vui, sar=sar))
            self.assertEqual(sps["visible"], (1620, 1080))
            self.assertEqual(sps["vui"], int(vui))
            self.assertEqual(sps["extended_sar"], sar)
        self.assertEqual(geo.decode_sps(constructed_sps(crop=(0, 0, 0, 0)))["visible"], (1632, 1088))

    def test_main_syntax_has_no_high_profile_extension(self):
        sps = geo.decode_sps(constructed_sps(main=True))
        self.assertEqual((sps["profile"], sps["chroma"], sps["depth"]), (77, 1, 8))
        self.assertEqual(sps["visible"], (1620, 1080))

    def test_sps_contract_does_not_substitute_pitch_for_active_width(self):
        baseband, stream = bytearray(0x80), bytearray(0x1C0)
        baseband[0] = 1
        struct.pack_into("<5I", baseband, 4, 24, 6, 1620, 1080, 1664)
        stream[0x17:0x1B] = bytes([100, 41, 1, 0])
        stream[0x1F] = stream[0x3D] = 1
        stream[0x3E:0x41] = bytes([255, 17, 19])
        blocks = SimpleNamespace(baseband=baseband, stream=stream)
        nal = constructed_sps(sar=(17, 19))
        self.assertEqual(geo.verify_sps(blocks, nal)["visible"], (1620, 1080))
        struct.pack_into("<I", baseband, 20, 1728)
        self.assertEqual(geo.verify_sps(blocks, nal)["visible"], (1620, 1080))
        for offset in (0x19, 0x1F, 0x3D, 0x3E, 0x3F, 0x40):
            stream[offset] ^= 1
            with self.assertRaises(geo.Mismatch):
                geo.verify_sps(blocks, nal)
            stream[offset] ^= 1
        struct.pack_into("<I", baseband, 12, 1622)
        with self.assertRaises(geo.Mismatch):
            geo.verify_sps(blocks, nal)

    def test_truncation_wrong_type_and_malformed_escapes_fail(self):
        nal = constructed_sps(sar=(4, 3))
        for invalid in (b"", nal[:5], nal[:-2], b"\x68" + nal[1:], b"\xe7" + nal[1:],
                        nal + b"\0\0\3", nal + b"\0\0\3\4", nal + b"\0\0\1"):
            with self.assertRaises(geo.Mismatch):
                geo.decode_sps(invalid)

    def test_independent_splitting_and_nal_index(self):
        parts = (b"\x09\x10", constructed_sps(), b"\x06\x05\x80")
        for lengths in (True, False):
            data = b"".join((len(part) if lengths else 1).to_bytes(4, "big") + part for part in parts)
            headers = geo.unpack_headers(data, lengths)
            self.assertEqual([x[-1] for x in headers], list(parts))
            end = 10 + len(parts[1])
            index = struct.pack("<11I", 3, 0, 9, 0, 6, 7, 0, end, 6, 5, len(data)).ljust(256, b"\xA5")
            geo.verify_index(index, headers, len(data))
            for pos in (0, 4, 8, 16, 36, 40, 100):
                altered = bytearray(index)
                altered[pos] ^= 1
                with self.assertRaises(geo.Mismatch):
                    geo.verify_index(altered, headers, len(data))

    def test_bad_output_extent_rejected_before_decode(self):
        for data in (b"", bytes(4), b"\0\0\0\2\x67", b"\0\0\0\1\x86", b"\0\0\0\1\x06"):
            with self.assertRaises(geo.Mismatch):
                geo.unpack_headers(data, True)

    def test_output_mapping_never_aliases_immutable_text(self):
        entry = SimpleNamespace()
        translate = geo.Codec._translate
        self.assertTrue(translate(None, geo.WINDOW, 17, entry, None))
        self.assertEqual(entry.paddr, geo.OUTPUT_PA)
        self.assertFalse(entry.perms & geo.uc.UC_PROT_EXEC)
        self.assertTrue(translate(None, 0x80000000 + geo.WINDOW, 18, entry, None))
        self.assertEqual(entry.paddr, geo.WINDOW)
        for outside in (0, geo.WINDOW - 4096, geo.WINDOW + 4096, 0xC0000000):
            self.assertFalse(translate(None, outside, 17, entry, None))


if __name__ == "__main__":
    unittest.main()
