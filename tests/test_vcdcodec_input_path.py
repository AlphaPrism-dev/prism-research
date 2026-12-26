"""Hermetic checks for the ARM/VCD input-path replay. No images are loaded."""

from __future__ import annotations

import hashlib
from pathlib import Path
import struct
import tempfile
import unittest

from tools.research import vcdcodec_input_path as ip


def example():
    start = bytearray(0x248)
    start[:5] = bytes([0, 1, 0, 2, 0])
    struct.pack_into("<BBxx5I", start, 8, 1, 1, 2, 4, 1922, 1082, 1984)
    start[0x50:0x52] = bytes([3, 0xFF])
    start[0x88:0x8B] = bytes([1, 0, 1])
    start[0x9F:0xA3] = bytes([122, 42, 2, 1])
    picture = bytearray(0x20C)
    struct.pack_into("<4I", picture, 12, 0x1000, 0x2000, 0x3000, 0x4000)
    return ip.Blocks(bytes(start), bytes(picture))


class InputPathTests(unittest.TestCase):
    def test_pins_reject_same_size_foreign_input_and_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture"
            pin = hashlib.sha256(b"1234").hexdigest()
            with self.assertRaisesRegex(ip.Mismatch, "unpack_firmware"):
                ip._pinned(path, 4, pin)
            for data in (b"123", b"4321"):
                path.write_bytes(data)
                with self.assertRaises(ip.Mismatch):
                    ip._pinned(path, 4, pin)
                self.assertEqual(path.read_bytes(), data)
            path.write_bytes(b"1234")
            self.assertEqual(ip._pinned(path, 4, pin), b"1234")

    def test_command_pointers_are_distinct_from_the_data(self):
        b = example()
        start, frame = ip.commands(b)
        self.assertEqual((len(start), len(frame)), (64, 64))
        self.assertEqual((start[1], frame[1]), (0x1E, 0x1F))
        self.assertEqual(start[7:11], b.start[1:5])
        self.assertEqual(struct.unpack_from("<II", start, 12), (0x12013000, 0x12014000))
        self.assertEqual(ip.word(frame, 16), 0x12015000)
        self.assertEqual(b.baseband[0x48:0x4A], b"\x03\xff")

    def test_independent_slot_masks_and_precedence(self):
        for fmt in range(7):
            for scan in (0, 1):
                mask = {(False, 1): 1, (True, 1): 3, (False, 0): 5, (True, 0): 15}[fmt == 6, scan]
                for bad in range(16):
                    slots = [0x1000 * (i + 1) + (15 if bad & 1 << i else 0) for i in range(4)]
                    first = (bad & mask) & -(bad & mask)
                    expected = {0: 0, 1: 0x3901, 2: 0x3902, 4: 0x3903, 8: 0x3904}[first]
                    self.assertEqual(ip.picture_error(fmt, scan, slots), expected, (fmt, scan, bad))
        self.assertEqual(ip.picture_error(6, 0, (0, 0, 0, 0)), 0)

    def test_crop_and_buffer_width_do_not_replace_coded_geometry(self):
        original = example()
        for fmt, expected in enumerate((1952, 1952, 1952, 1984, 1924, 1924, 1924)):
            b = original.control(base={0x48: fmt})
            packet = ip.rx_words(b, 0, normalized=True)
            self.assertEqual(packet, (fmt, 3, 1086 << 16 | expected, 1088 << 16 | 1936,
                                      0x1000, 1984, 0x2000, 1984, 4 << 16 | 2, 1082 << 16 | 1922, 1))
            self.assertEqual(ip.rx_words(b, 1, normalized=False)[4:8], (0x3000, 1984, 0x4000, 1984))
        self.assertEqual(original.baseband[0x48], 3)
        off = original.control(base={1: 0, 0x48: 5})
        self.assertEqual(ip.rx_words(off, 0, normalized=False)[2], 1082 << 16 | 1922)

    def test_recording_width_uses_the_flag_before_codec_alignment(self):
        # A 256-wide interval straddling each multiple of 1024 is special.
        for w in range(32, 4097):
            rounded = (w + 63) // 64 * 64
            nearest = (w + 127) // 1024 * 1024
            pad = nearest + 128 if -127 <= w - nearest <= 128 else rounded
            self.assertEqual(ip.recording_width(w, 0), rounded, w)
            self.assertEqual(ip.recording_width(w, 1), pad, w)
            self.assertEqual(ip.recording_width(w, 255), pad, w)
        self.assertEqual([ip.recording_width(960, flag) for flag in (0, 1)], [960, 1152])

    def test_venc_normalization_uses_stream_and_scan_not_input_id(self):
        base = example()
        for chroma, depth, internal, bottom in ((1, 0, 0, 3), (1, 1, 1, 3), (2, 0, 2, 6), (2, 1, 3, 6)):
            b = base.control(stream={0x19: chroma, 0x1A: depth})
            f = ip.venc_fields(b)
            self.assertEqual((f[0x2E], f[0x2F], f[0x39], f[0x3B]), (120, 67, 7, bottom))
            self.assertEqual((f[0x30], f[0x31]), (chroma - 1, depth))
            self.assertEqual(ip.rx_words(b, 0, normalized=True)[1], internal)
            self.assertEqual(ip.venc_fields(b.control(base={0x48: 6, 0x49: 1})), f)
        scan = ip.venc_fields(base.control(base={0: 0}))
        self.assertEqual((scan[0x22], scan[0x23], scan[0x3D]), (0, 0, 1))

    def test_auxiliary_scaling_discards_remainder_before_multiplication(self):
        self.assertEqual([ip.aux_token(17, m) for m in range(8)], [17, 17, 8, 10, 20, 20, 34, 34])
        with self.assertRaises(ip.Mismatch):
            ip.aux_token(17, 8)

    def test_stores_must_be_present_in_order_and_have_the_right_writer(self):
        # A non-zero setup value survives for format 6. An explicit zero store,
        # missing submit or reordered address and width are different outcomes.
        packet = (6, 0, 10, 11, 12, 13, 14, 15, 16, 17, 18)
        offsets = [0x5110, 0x5114, 0x5100, 0x5104, 0x5120, 0x5124, 0x5128, 0x512C,
                   0x5130, 0x5134, 0x5138, 0x5010]
        events = [(0x8000E290, ip.VBB + 0x51B0, True, 7)]
        events += [(0, ip.VBB + offset, True, value)
                   for offset, value in zip(offsets, (6, 10, 0, *range(11, 19), 1), strict=True)]
        self.assertEqual(ip.check_rx_io(events, packet, 3, 7, False), [7])
        for bad in (events[1:], events[:-1], events[:5] + [events[6], events[5]] + events[7:],
                    [(0x8000E7C0, ip.VBB + 0x51B0, True, 7)] + events[1:],
                    events + [(0x8000E7C0, ip.VBB + 0x51B0, True, 0)]):
            with self.assertRaises(ip.Mismatch):
                ip.check_rx_io(bad, packet, 3, 7, False)
        for field, value, pc in ((1, 2, 0x8000E7C0), (2, 6, 0x8000E7D0), (3, 4, 0x8000E7C0)):
            trace = [(pc, ip.VBB + 0x51B0, True, value), (0, ip.VBB + 0x5110, True, 5)] + events[2:]
            self.assertEqual(ip.check_rx_io(trace, (5, *packet[1:]), field, None, False), [value])


if __name__ == "__main__":
    unittest.main()
