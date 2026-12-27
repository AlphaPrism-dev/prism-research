"""Constructed accounting records and static dispatch fields. No guest or firmware."""

from dataclasses import replace
from pathlib import Path
import struct
import tempfile
import unittest

from tools.research import vcdcodec_mbp_lengths as lengths


class MbpLengthTests(unittest.TestCase):
    def test_bad_input_fails_before_constructing_runners(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing"
            with self.assertRaisesRegex(lengths.Mismatch, "unpack_firmware"):
                lengths.ensure_ready(missing, missing)
            missing.write_bytes(b"fixture")
            with self.assertRaisesRegex(lengths.Mismatch, "bytes"):
                lengths.ensure_ready(missing, missing)
            self.assertEqual(missing.read_bytes(), b"fixture")

    def test_operand_staging_cannot_supply_a_result_or_a_cursor(self):
        blank = bytes([0xA5]) * lengths.JOB_SIZE
        terms = lengths.Counters(1, 2, 3, 4, 5, 6, 7)
        data = terms.stage(blank)
        expected = bytearray(blank)
        for marker, address in enumerate((0xE94, 0xE5C, 0xE60, 0xE88, 0xE8C, 0xEF0, 0xEE8), 1):
            struct.pack_into("<I", expected, address, marker)
        self.assertEqual(data, expected)
        for address in (0xB28, 0xB98, 0xCF8, 0xD18, 0xD1C, 0xD4C, 0xD7C, 0xD80, 0xD84, 0xD88, 0xE98, 0xEF4):
            self.assertEqual(data[address:address + 4], b"\xA5" * 4)

    def test_truncate_the_two_bit_counts_individually(self):
        for a in range(8):
            for b in range(8):
                terms = lengths.Counters(101, 16 + a, 24 + b, 9, 7, 19, 5)
                self.assertEqual(terms.expected(0), (115, 115, 134, 12))
                self.assertEqual(terms.expected(1), (115, 122, 134, 12))
        self.assertEqual(replace(terms, part_b=32).expected(1), (116, 123, 135, 12))

    def test_second_slot_and_suffix_have_different_consumers(self):
        terms = lengths.Counters(10, 8, 24, 3, 2, 20, 7)
        self.assertEqual(terms.expected(1), (17, 19, 37, 9))
        self.assertEqual(replace(terms, other_total=0).expected(1), (17, 19, 17, 9))
        self.assertEqual(replace(terms, other_suffix=0).expected(1), (17, 19, 37, 2))
        self.assertEqual(replace(terms, suffix=0).expected(1), (17, 17, 37, 7))

    def test_ring_threshold_is_discriminating(self):
        for prefix, total, advance in ((0, 1020, 4096), (1, 1027, 5120)):
            _, slot, combined, _ = lengths.CROSS.expected(prefix)
            self.assertEqual(slot, total)
            self.assertEqual(3072 + lengths.up(slot, 1024), advance)
            self.assertEqual((combined + 14) * 8, 8424)

    def test_bank_control_distinguishes_the_first_length_from_both_totals(self):
        self.assertEqual(lengths.LIMIT, replace(lengths.CROSS, prior=2034))
        for prefix, need in ((0, 5120), (1, 6144)):
            total, slot, combined, _ = lengths.LIMIT.expected(prefix)
            self.assertEqual((total, combined), (2048, 2067))
            self.assertEqual(3072 + lengths.up(slot, 1024), need)

    def test_equal_slot_lengths_do_not_imply_equal_header_inputs(self):
        counts = []
        for _, row, shape, terms in lengths.SAME_LENGTHS:
            self.assertEqual((row, shape), (0, (3240, 2160)))
            _, first, combined, suffix = terms.expected(1)
            self.assertEqual((first, terms.other_total + terms.other_suffix), (1027, 55))
            counts.append((combined, suffix))
        self.assertEqual(counts, [(1070, 12), (1039, 43)])

    def test_paired_jobs_reject_a_second_variable(self):
        first = (b"packet", b"size", bytes(12), bytes(lengths.JOB_SIZE))
        alternate = bytearray(first[3])
        alternate[0x98A] = 1
        second = (first[0], first[1], bytes(range(11)) + b"\0", bytes(alternate))
        lengths.compare_jobs(first, second)
        for offset in (0, 0x98A, 0xE98, len(alternate) - 1):
            alternate[offset] ^= 2
            with self.assertRaises(lengths.Mismatch):
                lengths.compare_jobs(first, (*second[:3], bytes(alternate)))
            alternate[offset] ^= 2

    def test_static_dispatch_rejects_wrong_channel_or_callback(self):
        table = bytearray(0x52DE58)
        fields = {0x52DE34: 0x804E4480, 0x52DE54: 0x804E4274,
                  0x4E38B8: 32, 0x4E42F4: 48, 0x71CC: 32, 0x71A0: 48,
                  0x7350: 21, 0x735C: 0x234, 0x7420: 21, 0x742C: 0x236,
                  0x19432C: 0x801062F8, 0x194334: 0x801063C0,
                  0x1062F8: 0x0C041C82, 0x1063C0: 0x0C041CFB}
        for address, value in fields.items():
            struct.pack_into("<I", table, address, value)
        lengths.check_dispatch(table)
        for address in fields:
            table[address] ^= 1
            with self.assertRaises(lengths.Mismatch):
                lengths.check_dispatch(table)
            table[address] ^= 1


if __name__ == "__main__":
    unittest.main()
