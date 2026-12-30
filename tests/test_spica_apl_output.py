"""Constructed register events only. No firmware, service results, board or media."""

import struct
import unittest
from dataclasses import replace

from tools.research import spica_apl_output as apl
from tools.research.spica_tap_replay import Mismatch
from tools.research.spica_yc_binding import Hit


def site(line, r0, *, r1=0, r2=0, r3=0, lr=0, data=()):
    return Hit(line, "fixture", (r0, r1, r2, r3, *([0]*10), lr), data)


def size_events():
    small = (struct.pack("<4H", 0, 1920, 540, 0),)
    full = (struct.pack("<4H", 0, 1920, 2160, 0),)
    return {
        "bank0": [site(2, 2, data=small)],
        "bank1": [site(5, 3, data=full)],
        "bankw": [site(3, 1920, r2=0xF3952000, data=small), site(6, 1920, r2=0xF3953000, data=full)],
        "bankh": [site(4, 540, r2=0xF3952000), site(7, 2160, r2=0xF3953000)],
    }


class Output(unittest.TestCase):
    def test_auxiliary_words_have_different_right_offsets_and_swap_each_task(self):
        left = apl.auxiliary(False, 0, 0)
        right = apl.auxiliary(False, 1, 0)
        self.assertEqual(left, (0xFE07FE00, 0xFE060000, 0xFE0A4000))
        self.assertEqual(tuple(b-a for a, b in zip(left, right, strict=True)), (3584, 3840, 0x28000))
        self.assertEqual(apl.auxiliary(False, 1, 1), (0xFE060E00, 0xFE080D00, 0xFE0CC000))
        self.assertEqual(apl.auxiliary(True, 0, 1), (0xFE060000, 0xFE073B00, 0xFE0A4000))

    def test_equal_widths_still_require_the_right_height_selector_address_and_order(self):
        def verify(t):
            apl.check_dce(t, 0, 1, (540, 2160), site(1, 0), site(8, 0))

        verify(size_events())
        for key, index, changed in (
            ("bank1", 0, site(5, 1)), ("bankw", 1, site(6, 1920, r2=0xF3853000)),
            ("bankh", 1, site(7, 540, r2=0xF3953000)), ("bankh", 0, site(6, 540, r2=0xF3952000)),
        ):
            t = size_events()
            t[key][index] = replace(changed, data=t[key][index].data)
            with self.subTest(key=key, index=index), self.assertRaises(Mismatch):
                verify(t)
        t = size_events()
        t["bankw"][1] = replace(t["bankw"][1], data=t["bankw"][0].data)
        with self.assertRaises(Mismatch):
            verify(t)

    def test_shutdown_zero_cannot_start_a_frame(self):
        zero = site(11, 0, r1=1, r3=0xF3950500, lr=0x63CB9C17)
        one = site(12, 1, r1=1, r3=0xF3950500, lr=0x6375429D)
        apl.check_launch(zero, one, 1)
        for previous in (replace(zero, line=13), site(11, 0, r1=1, r3=0xF3950500, lr=0x63753719),
                         site(11, 0, r1=0, r3=0xF3850500, lr=0x63CB9C17)):
            with self.assertRaises(Mismatch):
                apl.check_launch(previous, one, 1)

    def test_pause_uses_byte_offset_and_latest_writer_per_core(self):
        trace = b"auxiliary\nleft\nright\nlater-left\n"
        stores = [site(2, 32), site(3, 32+1920, r1=1), site(4, 64)]
        end = trace.index(b"later")
        self.assertEqual(apl.paused_addresses(trace, end, stores), {0: 32, 1: 1952})
        self.assertEqual(apl.paused_addresses(trace, len(trace), stores), {0: 64, 1: 1952})
        for limit in (0, end-1, len(trace)+1):
            with self.assertRaises(Mismatch):
                apl.paused_addresses(trace, limit, stores)

    def test_paired_and_single_share_a_bank_width_but_have_distinct_core_records(self):
        left, right, hd = apl.signature(False, 0), apl.signature(False, 1), apl.signature(True, 0)
        self.assertEqual([row[0x3028] for row in (left, right, hd)], [1920]*3)
        self.assertEqual([row[0x2C] for row in (left, right, hd)], [1984, 1984, 1920])
        self.assertEqual([row[0x46C] for row in (left, right, hd)], [7680, 7680, 3840])
        self.assertEqual([row[0xF8] for row in (left, right, hd)], [0, 1856, 0])
        for offset in (0x1C04, 0x1C14, 0x1C24):
            self.assertEqual([row[offset] for row in (left, right, hd)], [2, 1, 0])
