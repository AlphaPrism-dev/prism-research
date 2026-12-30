"""Hermetic input, numerical and memory controls for the EC writer harness."""

from hashlib import sha256
from pathlib import Path
import struct
import tempfile
import unittest

import unicorn as uc

from tools.research import _avcam_ec_state as state
from tools.research import avcam_ec_writers as ec


class InputTests(unittest.TestCase):
    def test_role_digest_size_and_missing_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture"
            digest = sha256(b"role").hexdigest()
            with self.assertRaisesRegex(ValueError, "restore fixture"):
                state.checked(path, 4, digest, "restore fixture")
            path.write_bytes(b"role")
            self.assertEqual(state.checked(path, 4, digest, ""), b"role")
            with self.assertRaisesRegex(ValueError, "size"):
                state.checked(path, 5, digest, "")
            path.write_bytes(b"swap")
            with self.assertRaisesRegex(ValueError, "identity"):
                state.checked(path, 4, digest, "")

    def test_no_capture_inputs_in_generated_regions(self):
        inputs = {i for a, n in state.FIELDS for i in range(a, a + n)}
        self.assertEqual(len(inputs), sum(n for _, n in state.FIELDS))
        self.assertTrue(all(state.BSS <= a < state.BSS_END for a in inputs))
        for a, n in (*ec.HISTORY, (ec.ROWS, 256), (ec.OBJECT, 0xBC), (ec.CONTROL + 0x2D8, 4)):
            self.assertTrue(inputs.isdisjoint(range(a, a + n)), hex(a))
        for table in (*ec.TABLES, 0x6443F676):
            self.assertTrue(inputs.isdisjoint(range(table, table + 0xFC)))
        self.assertTrue(set(state.OUTPUT_PAGES).isdisjoint(ec.BASE + 4096 * p for p in state.TEXT_PAGES))

    def test_oril_slice_rejects_negative_offset_or_truncation(self):
        self.assertEqual(ec.at(b"abcd", ec.BASE + 1, 3), b"bcd")
        for start, n in ((-1, 1), (3, 2), (1, 0)):
            with self.assertRaises(ValueError):
                ec.at(b"abcd", ec.BASE + start, n)


class NumericTests(unittest.TestCase):
    def test_preview_transition_and_companion(self):
        for q, low, high in ((0x3CE7, 0x13E8, 0x900), (0x3CE9, 0x13E9, 0x900),
                             (0x3EE8, 0x15E8, 0x900), (0x3EE9, 0x15E8, 0x901)):
            self.assertEqual(struct.unpack("<4H", ec.preview_point(q)), (0x1000, 0x1000, low, high))
        for q in (0x3CE6, 0x3EEA):
            with self.assertRaises(ValueError):
                ec.preview_point(q)

    def test_signed_offset_dead_band_and_halfword_wrap(self):
        values = {0x134: 3, 0x3A4: 5, 0x38: 0x500, 0x132: 0x1234, 0x3A8: 0x1200}
        for delta, middle in ((-257, 0x4FF), (-256, 0xFFFE), (0, 0xFFFE),
                              (256, 0xFFFE), (257, 0x501)):
            values[0x58] = delta & 0xFFFF
            result = ec.queries(lambda addr, size: values[addr - ec.METER])
            self.assertEqual(result, (0xFFFE, middle, 0x34))

    def test_selection_and_history_are_separate(self):
        for name, update, values in (
            ("base", False, (0x13E8, 0x13E8, 0x13E8, 0x14E8)),
            ("unprimed", False, (0x1000, 0x1000, 0x13E8, 0x14E8)),
            ("primary", True, (0x15E8, 0x13E8, 0x15E8, 0x14E8)),
            ("primary", False, (0x13E8, 0x13E8, 0x15E8, 0x14E8)),
            ("third_row", True, (0x13E8, 0x15E8, 0x13E8, 0x14E8)),
        ):
            rows = ec.predict(False, name, update)
            self.assertEqual(len(rows), 256)
            self.assertEqual(tuple(struct.unpack_from("<H", rows, a - ec.ROWS)[0]
                                   for a in ec.TARGETS), values)
        with self.assertRaises(ValueError):
            ec.predict(True, "typo", False)


class WindowTests(unittest.TestCase):
    def setUp(self):
        # A constructed Thumb load/store pair. The data fixture deliberately
        # disagrees with the program and contains a marker in the output.
        image = bytearray(16_674_456)
        data = bytearray(len(image))
        self.pc = ec.BASE + 4096 * state.TEXT_PAGES[0]
        struct.pack_into("<HH", image, self.pc - ec.BASE, 0x8808, 0x8010)
        for a, value in ((ec.GOT + 0x7688, ec.RECORD), (ec.CALLBACK, 0x64565150)):
            struct.pack_into("<I", image, a - ec.BASE, value)
        for a, value in ((0x6453964C, 1), (0x641F3B2C, 0x64350F04),
                         (0x642FDB9C, 0x63E18438), (ec.ROWS, 0xDEADBEEF)):
            struct.pack_into("<I", data, a - ec.BASE, value)
        self.vm = ec.Guest(bytes(image), bytes(data), True, False)

    def test_executes_only_program_and_tracks_both_store_bytes(self):
        self.assertEqual(self.vm.read(ec.ROWS, 4), b"\xA5" * 4)
        self.vm.seed(ec.FIRST, b"\xAB\xCD")
        self.vm.window(self.pc, self.pc + 4, {1: ec.FIRST, 2: ec.ROWS})
        self.assertEqual(self.vm.read(ec.ROWS, 4), b"\xAB\xCD\xA5\xA5")
        self.assertEqual(self.vm.writes, {ec.ROWS, ec.ROWS + 1})

    def test_uninitialized_halfword_is_not_a_zero_reply(self):
        self.vm.seed(ec.FIRST, b"\x00")
        with self.assertRaisesRegex(ValueError, "Uninitialized"):
            self.vm.window(self.pc, self.pc + 4, {1: ec.FIRST, 2: ec.ROWS})

    def test_bss_cannot_supply_instructions(self):
        with self.assertRaises(uc.UcError) as fault:
            self.vm.window(ec.ROWS, ec.ROWS + 4, {})
        self.assertEqual(fault.exception.errno, uc.UC_ERR_FETCH_PROT)

    def test_budget_is_not_an_exit(self):
        self.vm.seed(ec.FIRST, b"\x00\x00")
        with self.assertRaisesRegex(ValueError, "ended at"):
            self.vm.window(self.pc, self.pc + 4, {1: ec.FIRST, 2: ec.ROWS}, limit=1)

    def test_new_exit_stops_before_a_previously_translated_store(self):
        self.vm.seed(ec.FIRST, b"\x01\x02")
        self.vm.window(self.pc, self.pc + 4, {1: ec.FIRST, 2: ec.ROWS})
        self.vm.seed(ec.FIRST, b"\x03\x04")
        self.vm.window(self.pc, self.pc + 2, {1: ec.FIRST, 2: ec.ROWS})
        self.assertEqual((self.vm.reg(0), self.vm.get(ec.ROWS, 2)), (0x0403, 0x0201))
