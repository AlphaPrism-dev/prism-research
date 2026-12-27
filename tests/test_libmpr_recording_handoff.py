"""Synthetic tests for the ILCE-6400 recorder handoff, with no camera or firmware."""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from struct import pack, pack_into, unpack_from

from tools.research import _libmpr_recording_media as media
from tools.research import _libmpr_recording_replay as replay
from tools.research import _libmpr_recording_trace as trace
from tools.research import libmpr_record_attributes as ra
from tools.research import libmpr_recording_handoff as handoff
from tools.research.libmpr_stock_media_files import Box


class JoinTests(unittest.TestCase):
    def test_interventions_change_only_the_declared_field(self):
        for size in ((1920, 1080), (3840, 2160)):
            original = ra.rec_attr(size, audio=1)
            rows = list(replay.variations(original))
            self.assertEqual([offset for offset, _ in rows], [12, 14, 16, 16])
            for offset, changed in rows:
                width, height, aspect = unpack_from("<HHI", changed, 12)
                end = offset + (2 if offset < 16 else 4)
                self.assertEqual(changed[:offset] + changed[end:], original[:offset] + original[end:])
                if offset < 16:
                    self.assertEqual(width * 2, height * 3)
                    self.assertEqual(ra.rejection(changed), 0x1A0)
                else:
                    self.assertEqual((width, height), size)
                    self.assertIn(aspect, (0, 3))
                    self.assertEqual(ra.rejection(changed), 0)

    def test_destination_identity_order_and_tail_are_independent(self):
        record = bytes(trace.BLOCK - 1) + b"x"
        before = trace.Hit(10, {"r0": 1000, "r1": 500, "r2": trace.BLOCK}, record)
        after = trace.Hit(11, {"r0": 1000}, record)

        def copy(row):
            trace.copy_group({"line_in": [before], "line_out": [row]}, "line", 500, 1000, record)

        copy(after)
        for bad in (replace(after, regs={"r0": 1001}), replace(after, position=9),
                    replace(after, data=bytes(trace.BLOCK)), replace(after, data=record[:-1])):
            with self.assertRaises(ValueError):
                copy(bad)

    def test_probe_ordinal_address_and_observed_length(self):
        event = {"id": "arm_create", "type": "probe_hit", "hit": 1, "va": "0x639d26c0",
                 "regs": {"r1": "0x8000"}, "deref": [{"addr": "0x8000", "hex": "00" * 64}]}

        def read(*rows):
            trace.load_trace(b"\n".join(json.dumps(row).encode() for row in rows), 0x10000, 1)

        with self.assertRaisesRegex(ValueError, "recording coverage"):
            read(event)
        with self.assertRaisesRegex(ValueError, "ordinal"):
            read(event, event)
        with self.assertRaisesRegex(ValueError, "address"):
            read({**event, "va": "0x639d26c2"})
        for addr, length in (("0x8001", 64), ("0x8000", 63)):
            with self.assertRaisesRegex(ValueError, "register read"):
                read({**event, "deref": [{"addr": addr, "hex": "00" * length}]})

    def test_create_bounds_do_not_select_recording_geometry(self):
        mode = media.MODES["hd"]
        coding = bytearray(64)
        coding[0x15:0x19] = bytes([4, 1, 100, 42])
        pack_into("<I", coding, 0x24, ((50_000_000 // 64 - 1) << 8))
        pack_into("<HI", coding, 0x36, mode.tick, 240000)
        blocks = bytearray(64) + coding + bytes(64)
        pack_into("<III", blocks, 12, 1920, 1080, 1920)
        regs = {"r0": 0, "r1": 0x1000, "r5": 0x1000, "r9": 0xA1E8EA00, "r8": 0xA1E8EE00}
        observations = {"arm_create": pack("<H6xHH", 0x0F00, 3840, 2160) + bytes(52),
                        "start_blocks": blocks,
                        "arm_start": pack("<H10xII", 0x1E00, 0x81E8EA00, 0x81E8EE00) + bytes(44),
                        "arm_picture": pack("<H4xHB", 0x1F00, 0, 1) + bytes(55),
                        "arm_report": b"", "close": b""}
        hits = {key: [trace.Hit(i, regs, buf)] for i, (key, buf) in enumerate(observations.items())}
        model = {"w2_hex": coding.hex()}
        trace.encoder(hits, mode, 1, model)
        pack_into("<III", blocks, 12, 3840, 2160, 3840)
        with self.assertRaisesRegex(ValueError, "START width"):
            trace.encoder(hits, mode, 1, model)

    def test_missing_final_picture_is_not_a_completed_recording(self):
        events = [{"ev": "create_ch"}, {"ev": "enc_start"},
                  {"ev": "enc_stop", "why": "timeout", "au_dropped": 0}]
        raw = b"\n".join(json.dumps(e).encode() for e in events)
        with self.assertRaisesRegex(ValueError, "model events"):
            handoff.codec_report(raw, media.MODES["4k24"])


class MovieTests(unittest.TestCase):
    @staticmethod
    def unpack_sample(data, slices=1, extents=None):
        box = Box(b"mdat", 0, 8, len(data) + 8)
        return media.annex_b(bytes(8) + data, box, extents or [(8, len(data))], (b"a", b"b"), slices)

    def test_rebuilds_boundaries_without_container_headers(self):
        unit = pack(">I", 2) + b"\x65x"
        result = self.unpack_sample(unit + unit, slices=2)
        start = pack(">I", 1)
        self.assertEqual(result, start + b"a" + start + b"b" + (start + b"\x65x") * 2)

    def test_rejects_bad_lengths_extra_parameter_sets_and_mixed_slices(self):
        unit = pack(">I", 1) + b"\x65"
        for data in (unit[:-1], pack(">I", 0) + b"\x65", pack(">I", 2) + b"\x65",
                     pack(">I", 1) + b"\x67", pack(">I", 1) + b"\xe5"):
            with self.assertRaises(ValueError):
                self.unpack_sample(data)
        with self.assertRaisesRegex(ValueError, "VCL"):
            self.unpack_sample(unit + pack(">I", 1) + b"\x41", 2)
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            self.unpack_sample(unit, extents=[(8, len(unit)), (8, len(unit))])

    def test_frame_count_plane_size_and_geometry_must_agree(self):
        report = b"#dimensions 0: 16x16\n0, 1, 1, 1, 384, " + b"a" * 64 + b"\n"
        self.assertEqual(media.frame_hashes(report, (16, 16), 1), [b"\xaa" * 32])
        for invalid in (report.replace(b"384", b"385"), report.replace(b"16x16", b"16x18"),
                        report.replace(b"aaa", b"ggg"), report.splitlines()[0]):
            with self.assertRaises(ValueError):
                media.frame_hashes(invalid, (16, 16), 1)

    def test_xml_binds_duration_material_and_rate(self):
        clip = (b'<Clip lastUpdate="1904-01-01T00:00:02Z"><TargetMaterial umidRef="' + b"0"*64
                + b'"/><Duration value="10"/><VideoFormat><VideoLayout pixel="1920" numOfVerticalLine="1080" '
                  b'aspectRatio="16:9"/><VideoFrame videoCodec="AVC_1920_1080_HP@L42" captureFps="59.94p" '
                  b'formatFps="59.94p"/></VideoFormat></Clip>')
        catalog = (b'<Root><Material umid="' + b"0"*64 + b'" uri="./CLIP/C0001.MP4" dur="10" aspectRatio="16:9" '
                   b'videoType="AVC_1920_1080_HP@L42" fps="59.94p"/></Root>')
        self.assertEqual(media.clip_time(clip, catalog, media.MODES["hd"], 10), 2)
        for value in (catalog.replace(b"16:9", b"3:2"), catalog.replace(b"59.94", b"29.97"),
                      catalog.replace(b"000000", b"111111"), catalog.replace(b'"10"', b'"11"')):
            with self.assertRaises(ValueError):
                media.clip_time(clip, value, media.MODES["hd"], 10)
