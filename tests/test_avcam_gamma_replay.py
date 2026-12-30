"""Hermetic EC gamma tests. No updater, real table bytes or camera inputs."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest

from project_paths import PROJECT_ROOT
from tools.research import avcam_gamma_replay as replay
from tools.research._avcam_gamma_oracle import (
    ADJUST, EFFECT, MIDDLE, Case, Record, Tables, endpoints, interpolate, inverse, quantize, tone_result,
)
from tools.research._avcam_gamma_vm import BSS, PRIVATE, REQUEST, RETURN, TEXT, Machine, pages


EXPONENTS = (2, 2, 3, 4, 4, 4, 4, 3, 3)
ARTIFACTS = PROJECT_ROOT / "artifacts/tests"


class GammaNumbers(unittest.TestCase):
    def test_right_endpoints_and_last_saturation(self):
        points = endpoints(EXPONENTS)
        self.assertEqual(len(points), 96)
        self.assertEqual(points[:9], (8, 16, 24, 32, 40, 48, 56, 64, 72))
        self.assertEqual(points[-3:], (7168, 7680, 8191))
        self.assertEqual(len(set(points)), 96)
        for bad in ((3,) * 9, (6,) + EXPONENTS[1:], EXPONENTS[:-1], (-1,) * 9):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                endpoints(bad)

    def test_first_pair_cannot_be_distinguished_by_symmetric_exponents(self):
        symmetric = Record(0, (), EXPONENTS, endpoints(EXPONENTS))
        self.assertEqual(symmetric.exponents[:2], symmetric.metadata[:2])
        exponents = (4, 3, 3, 4, 3, 3, 3, 4, 3)
        asymmetric = Record(0, (), exponents, endpoints(exponents))
        self.assertEqual(asymmetric.metadata[:2], (3, 4))
        other = endpoints(asymmetric.metadata[:2] + exponents[2:])
        self.assertEqual(asymmetric.positions[0], 2)
        self.assertEqual(other[0], 4)
        self.assertEqual(sum(a != b for a, b in zip(asymmetric.positions, other)), 23)

    def test_value_domain_above_8191_and_two_roundings(self):
        curve = (0,) * 128 + (31,) + (32,) * 895 + (65535,)
        self.assertEqual(interpolate(8191, curve), 31)
        self.assertEqual(interpolate(8192 + 31, curve), 31)
        self.assertEqual(interpolate(8192 + 32, curve), 32)
        self.assertEqual(quantize(interpolate(8192 + 32, curve)), 1)
        self.assertEqual((32 * 31 + 32 * 32 + 2048) // 4096, 0)
        self.assertEqual(interpolate(65535, curve), (32 + 63 * 65535 + 32) // 64)
        self.assertEqual([quantize(v) for v in (31, 32, 65439, 65440, 65504, 65535)],
                         [0, 1, 1022, 1023, 1023, 1023])
        for x, knots in ((-1, curve), (65536, curve), (5, curve[:129])):
            with self.assertRaises(ValueError):
                interpolate(x, knots)

    def test_inverse_has_a_separate_first_band_and_rightmost_equality(self):
        codes = tuple(4 * i + 1 for i in range(96))
        self.assertEqual(inverse(codes, EXPONENTS, 3), (3, 1, 5, 6, 12, 2))
        self.assertEqual(inverse(codes, EXPONENTS, 17), (17, 17, 21, 32, 40, 8))
        plateau = (1, 5, 5, 5) + codes[4:]
        self.assertEqual(inverse(plateau, EXPONENTS, 5), (5, 5, 17, 24, 30, 6))
        self.assertEqual(inverse(codes, EXPONENTS, 0)[0], 2)
        self.assertEqual(inverse(codes, EXPONENTS, 65535)[0], codes[-1] - 1)
        self.assertEqual(inverse((42,) * 96, EXPONENTS, 10), ())

    def test_tone_identity_at_powers_of_two(self):
        codes = tuple(8 * i for i in range(1, 97))
        args = (codes, endpoints(EXPONENTS))
        self.assertEqual(tone_result(*args, 8, (0,) * 129, (0,) * 65, (MIDDLE, MIDDLE)), (16, 4096, 4096, 16, 8))
        with self.assertRaises(ValueError):
            tone_result(*args, codes[-1] + 1, (0,) * 129, (0,) * 65, (MIDDLE, MIDDLE))

    def test_separate_native_middle_shapes(self):
        tables = Tables.__new__(Tables)
        tables.log = (0,) * 129
        tables.levels = tuple(range(28))
        tables.deltas = [(0, 1, 2) + (0,) * 25] * 3
        self.assertEqual(MIDDLE[:3], (0, 493, 986))
        self.assertEqual(MIDDLE[-1], 13312)
        self.assertEqual(tables.middle(31, 1), (MIDDLE, MIDDLE))
        self.assertEqual(tables.middle(32, 0), (MIDDLE, MIDDLE))
        for prior in (32, 33, 34):
            x, y = tables.middle(prior, 1)
            self.assertEqual(x[:3], (0, 0, 1024))
            self.assertEqual(y[:3], (0, 1024, 2048))
        x, y = tables.middle(35, 1)
        self.assertEqual(x, y)
        self.assertNotEqual(x, MIDDLE)

    def test_ordered_stores_and_full_precision_isolation(self):
        record = Record(0, (32, 65535) + (0,) * 94, EXPONENTS, endpoints(EXPONENTS))
        self.assertEqual(record.metadata, (2, 2, 4, 3, 4, 4, 3, 4, 3))
        low = replay.builder_writes(record, record.values, 0, False, True)
        self.assertEqual(low[:3], [(0x1A4, 1, 2), (0x180, 4, 2), (0x330, 4, 8)])
        self.assertEqual([w for w in low if w[0] < 8], [(0, 4, 0), (0, 4, 1), (4, 4, 1023)])
        self.assertEqual(low[-1], (0x1A0, 4, 3))
        high = replay.builder_writes(record, record.values, 1, False, True)
        self.assertEqual(len(high), 192)
        self.assertEqual(high[0], (0x4B0, 4, 8))
        self.assertEqual(high[96:98], [(0x1B0, 4, 32), (0x1B4, 4, 65535)])

    def test_lane_precedence_and_exact_words(self):
        tables = Tables.__new__(Tables)
        tables.primary = (1, 2) * 13
        tables.alternate = (3, 4) * 13
        tables.profile = (5, 6) * 17
        for marker in (0, 1, 4, 255):
            lane = int(marker in (1, 255))
            self.assertEqual(tables.pair(Case(marker=marker)), (1 + lane, 1))
            self.assertEqual(tables.pair(Case(marker=marker, alternate=7)), (3 + lane, 3))
            self.assertEqual(tables.pair(Case(marker=marker, alternate=7, profile=10)), (5 + lane, 5))
        self.assertEqual(Case(cap_mode=17).capture_index, 1)
        self.assertEqual(Case(secondary=2).capture_index, 1)
        self.assertEqual(Case(cap_mode=273, secondary=258).capture_index, 0)
        self.assertEqual(Case(adjust=-2).correction, (ADJUST, 1))
        self.assertEqual(Case(adjust=-2, effect=4).correction, (EFFECT, 4))
        with self.assertRaises(ValueError):
            tables.pair(Case(primary=3, alternate=1))

    def test_resampler_reads_both_neighbors_at_exact_and_high_indices(self):
        # Even a constant correction would return identical samples if one
        # of the two reads went missing. The evidence requires both reads.
        record = Record(0x63E3C9D8, (0, 64, 65535) * 32, EXPONENTS, endpoints(EXPONENTS))
        correction = (EFFECT, 1)
        knots = 0x63E75CE4
        tables = SimpleNamespace(records={1: record}, curves={correction: (knots, (0,) * 1025)})
        reads = [(replay.DIRECTORY + 4, 4)] * 10
        reads.extend((record.address + 384 + 4 * i, 1) for i in range(9))
        for i in range(96):
            reads.append((record.address + 4 * i, 2))
            start = knots + (0, 2, 2046)[i % 3]
            reads.extend(((start, 2), (start + 2, 2)))
        vm = SimpleNamespace(observe=True, reads=reads, blocks={replay.RESAMPLE: 1})
        replay.verify_reads(vm, tables, 1, 1, correction)
        for index in (21, -1):
            saved = reads[index]
            reads[index] = (saved[0] - 2, 2)
            with self.assertRaisesRegex(ValueError, "correction reads"):
                replay.verify_reads(vm, tables, 1, 1, correction)
            reads[index] = saved
        reads[19] = (record.address, 4)
        with self.assertRaisesRegex(ValueError, "record reads"):
            replay.verify_reads(vm, tables, 1, 1, correction)

    def test_wrong_table_shape_or_alias_fails_closed(self):
        size = replay.DIRECTORY + 72 * 4 - replay.ORIL_BASE
        fixture = bytearray(size)
        # Fill just enough data to pass record, curve and anchor validation.
        for i in range(36):
            address = 0x63E3C9D8 + 436 * i
            struct.pack_into("<I", fixture, replay.DIRECTORY + 8 * i - replay.ORIL_BASE, address)
            exponents = EXPONENTS[i % 5:] + EXPONENTS[:i % 5]
            struct.pack_into("<105I", fixture, address - replay.ORIL_BASE, *range(96), *exponents)
        # Leave the word between the two pointer arrays uninitialized.
        for bank, count in ((EFFECT, 14), (ADJUST, 7)):
            for i in range(count):
                address = 0x63E75CE4 + 2050 * i
                struct.pack_into("<I", fixture, bank + 4 * i - replay.ORIL_BASE, address)
                struct.pack_into("<H", fixture, address + 2048 - replay.ORIL_BASE, 65535)
        tables = Tables(bytes(fixture))
        self.assertEqual(len(tables.records), 36)
        struct.pack_into("<I", fixture, replay.DIRECTORY + 8 - replay.ORIL_BASE, 0x63E3C9D8)
        with self.assertRaisesRegex(ValueError, "geometry"):
            Tables(bytes(fixture))
        with self.assertRaisesRegex(ValueError, "Outside"):
            Tables(b"short")

    def test_case_matrix_has_matched_controls(self):
        cases = replay.pipeline_cases()
        self.assertEqual(len(cases), 496)
        self.assertEqual(len(set(cases)), len(cases))
        for pp in range(17):
            for bank in (0, 1):
                for mode in (0, 17):
                    self.assertIn(Case(profile=pp, cap_mode=mode, bank=bank), cases)
        self.assertEqual(len(list(replay.trials())), 26)


class GammaBoundaries(unittest.TestCase):
    def test_missing_truncated_and_wrong_identity(self):
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ARTIFACTS, prefix="gamma-") as root:
            path = Path(root) / "constructed"
            with self.assertRaisesRegex(FileNotFoundError, "unpack_firmware"):
                replay.ensure_ready(path)
            path.write_bytes(b"synthetic")
            with self.assertRaisesRegex(ValueError, "size"):
                replay.replay(path)
            meta = json.loads(replay.MANIFEST.read_text(encoding="utf-8"))["meta"]
            with path.open("ab") as fp:
                fp.truncate(int(meta["image_size"]))
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                replay.ensure_ready(path)
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                self.assertEqual(replay.main([str(path)]), 1)
            self.assertEqual(stdout.getvalue(), "")
            self.assertIn("SHA-256", stderr.getvalue())

    @staticmethod
    def machine(observe=True):
        # Construct tiny Thumb routines in a blank allocation. No Sony bytes are used.
        fixture = bytearray(0x1000000)
        start = replay.BUILDER - replay.ORIL_BASE
        for index, words in enumerate(((0x6001, 0x4770),   # store r1 and return
                                       (0x2401, 0x4770),   # clobber r4
                                       (0xE7FE,),          # branch to self
                                       (0xB500, 0x4770),   # leak one stack word
                                       (0x6801, 0x4770))):  # load r1 and return
            struct.pack_into(f"<{len(words)}H", fixture, start + 8 * index, *words)
        return Machine(bytes(fixture), observe)

    def test_no_executable_fixture_and_exact_stores(self):
        self.assertFalse(pages(TEXT) & pages(BSS + PRIVATE))
        for observe in (True, False):
            vm = self.machine(observe)
            vm.run("store", replay.BUILDER, RETURN, {0: REQUEST, 1: 42}, ((REQUEST, REQUEST + 4),))
            self.assertEqual(vm.get(REQUEST), 42)
            self.assertEqual(vm.stores(REQUEST, 4), [(0, 4, 42)] if observe else [])
            with self.assertRaisesRegex(ValueError, "Invalid fixture"):
                vm.put(replay.BUILDER, 1)

    def test_initialized_data_slot_cannot_be_seeded_or_written_by_another_window(self):
        vm = self.machine(observe=False)
        with self.assertRaisesRegex(ValueError, "Invalid fixture"):
            vm.put(replay.CALLBACK, 0)
        with self.assertRaisesRegex(ValueError, "fault"):
            vm.run("store", replay.BUILDER, RETURN, {0: replay.CALLBACK, 1: 42})

    def test_rejects_stray_write_bad_return_and_budget_overrun(self):
        vm = self.machine()
        for index, reason in enumerate(("unexpected write", "callee-saved", "PC", "stack")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                vm.run("bad", replay.BUILDER + 8 * index, RETURN, {0: REQUEST}, limit=12)
        with self.assertRaisesRegex(ValueError, "instruction budget"):
            vm.run("limit", replay.BUILDER, RETURN, {}, limit=0)

    def test_rejects_unexpected_block_and_out_of_contract_reads(self):
        vm = self.machine()
        with self.assertRaisesRegex(ValueError, "unexpected block"):
            vm.run("unlisted", replay.BUILDER - 2, RETURN, {}, limit=4)
        with self.assertRaisesRegex(ValueError, "unexpected data read"):
            vm.run("outside", replay.BUILDER + 32, RETURN, {0: replay.OBJECT - 4})
        with self.assertRaisesRegex(ValueError, "fault"):
            vm.run("unmapped", replay.BUILDER + 32, RETURN, {0: 0x21000000})


if __name__ == "__main__":
    unittest.main()
