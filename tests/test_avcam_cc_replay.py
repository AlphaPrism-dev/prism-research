"""Constructed numerical, image-identity and Thumb boundary controls. No Sony image is needed."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json
from math import isqrt
from pathlib import Path
import struct
import unittest
from unittest.mock import Mock, patch

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import avcam_cc_replay as replay
from tools.research._avcam_cc_oracle import (
    Case, CORRECTION, FIXED, PREVIOUS, Tables, lookup, planes, predict, weights,
)


class ChromaTests(unittest.TestCase):
    def test_signed_rounding_and_unsigned_upper_arm(self):
        middle = predict(Case())
        self.assertEqual(middle.factors, (139, 106, 150, 0, 14))
        self.assertEqual(middle.calculated, (-25, 24, -41, 46, 42, 117, 66, 122))
        self.assertEqual(weights(13000, 19000), (0, 0, 128, 128, 202))
        self.assertEqual([weights(16000, y)[0] for y in (16000, 16001, 21976, 21977, 21999, 22000)],
                         [256, 0, 0, 1, 1, 0])

    def test_all_24_term_impulses(self):
        case = Case(xy=(19400, 12500))
        baseline = predict(case).published
        self.assertEqual(baseline, (-32, 13, -22, 22, 70, 87, 56, 119))
        for i, change in enumerate([16] * 8 + [3, 3, 3, 2, 3, 3, 3, 3] + [7] * 8):
            with self.subTest(term=i):
                expected = list(baseline)
                expected[i % 8] += change
                self.assertEqual(predict(replace(case, bump=i)).published, tuple(expected))
                self.assertEqual(predict(replace(case, bump=i, color=5)).calculated, CORRECTION)

    def test_profile_presets_and_standalone_precedence(self):
        first = Case(color=0, pp=1, level=3)
        second = replace(first, pp=2)
        self.assertEqual(predict(first).header, (6, 4, 4, 255, 18))
        self.assertEqual(predict(second).header, (6, 4, 5, 255, 2))
        self.assertEqual(predict(first).calculated, predict(second).calculated)
        self.assertEqual(predict(first).published, (-16, 20, -48, 50, 61, 103, 80, 111))
        self.assertEqual(predict(second).published, (-31, 29, -32, 43, 46, 121, 57, 118))
        mixed = replace(first, color=2)
        self.assertEqual((mixed.color_code, mixed.strength), (2, 3))
        self.assertEqual(predict(mixed).header[:3], (7, 8, 255))
        self.assertEqual(replace(mixed, pp=0).strength, 8)

    def test_scene_gain_selection_and_signed_q6(self):
        scalar = predict(Case(scene=23))
        self.assertEqual(scalar.header[:3], (0, 0, 1))
        self.assertEqual(scalar.adjusted[4:], (67, 36, 39, 71))
        self.assertEqual(predict(Case(scene=23, q6=0)).adjusted, scalar.calculated)
        negative = predict(Case(scene=23, q6=-73))
        self.assertEqual(negative.adjusted[4:], (-112, -59, -65, -120))
        self.assertEqual(negative.published[4:], (0, 0, 0, 0))
        self.assertEqual(predict(Case(scene=27)).adjusted[4:], (33, 113, 84, 139))

    def test_delayed_mode_three_gate_precedes_rounded_change(self):
        case = Case(scene=26, delay=2)
        steps = [predict(case, i) for i in range(13)]
        self.assertEqual([s.expanded for s in steps], [False] * 2 + [True] * 11)
        self.assertEqual(steps[2].adjusted, (9, 63, -50, 54, -16, 129, 87, 132))
        self.assertEqual(steps[2].history[0], -521012)
        self.assertEqual(steps[2].history[4], 2744867)
        self.assertEqual(steps[5].published, steps[0].published)
        self.assertEqual(steps[6].published, (-8, 24, -41, 46, 41, 118, 67, 123))
        self.assertEqual(steps[12].published, (-7, 25, -42, 47, 41, 118, 67, 123))
        tied = predict(replace(case, rates=(30, 30)), 2)
        self.assertEqual(tied.published, (-7, 25, -41, 47, 42, 118, 67, 123))

    def test_control_scaling_clipping_and_late_overrides(self):
        self.assertEqual(predict(Case(saturation=2, pp_saturation=4, hue=-2, contrast=-1)).published,
                         (-47, 46, -63, 68, 54, 151, 85, 158))
        self.assertEqual(predict(Case(saturation=7, pp_saturation=26, hue=-24, contrast=-3)).published,
                         (-256, 255, -256, 255, 104, 255, 164, 255))
        for pp in range(12, 21):
            self.assertEqual(predict(Case(pp=pp, hue=2)).published, FIXED)
        for pp in (11, 21):
            self.assertNotEqual(predict(Case(pp=pp)).published, FIXED)
        held = Case(frame=0x40D)
        self.assertEqual(predict(held).published, PREVIOUS)
        self.assertEqual(predict(held).calculated, predict(Case()).calculated)
        self.assertNotEqual(predict(replace(held, develop=True)).published, PREVIOUS)

    def test_lut_row_and_conversion_are_separate_decisions(self):
        for develop, normal in ((False, 0x150), (True, 0x154)):
            case = Case(develop=develop)
            self.assertEqual(case.lut_offset, normal)
            self.assertEqual(replace(case, still_space=1).lut_offset, normal + 2)
            self.assertEqual(replace(case, still_space=2).lut_offset, normal)
            self.assertEqual(replace(case, movie_space=1).lut_offset, normal)
            self.assertEqual((case.lut_mode, case.convert), (0x12, not develop))
            self.assertFalse(replace(case, lut=2).convert)


class GridTests(unittest.TestCase):
    # Synthetic nonlinear tables and a reversed permutation detect linear substitutions.
    tables = Tables(tuple(reversed(range(405))), tuple(i * i // 32 for i in range(129)),
                    tuple(isqrt(i * 32) for i in range(513)))

    def test_signed_saturation_and_negative_shifts(self):
        self.assertEqual([lookup((0, 3, 8), x) for x in (-5, -2, -1, 0, 1, 2, 5)], [-8, -8, -3, 0, 3, 8, 8])
        self.assertEqual(self.tables.node(205, (13, 17, -31), 1, False), (0x01027C, False))
        self.assertEqual(self.tables.node(81, (-12, 10, -10), 7, True), (0x4E1307, True))
        self.assertEqual(self.tables.node(205, (13, 17, -31), 9, True), (0x15645E, True))

    def test_zero_displaced_pair_skips_conversion_even_at_luma_endpoint(self):
        self.assertEqual(self.tables.node(40, (-11, 0, 0), 8, True), (0x750000, False))
        self.assertEqual(self.tables.node(372, (17, -42, 43), 8, True), (0x11562B, False))
        self.assertTrue(self.tables.node(372, (17, -42, 42), 8, True)[1])

    def test_plane_order_permutation_and_level_zero(self):
        case = Case(color=1, pp=3, level=0)
        data, count = self.tables.bank(case)
        self.assertEqual(len(data), 1620)
        self.assertEqual(count, 403)
        self.assertEqual(self.tables.bank(replace(case, level=8)), (data, count))
        self.assertNotEqual(self.tables.bank(replace(case, level=7))[0], data)
        self.assertEqual(struct.unpack_from("<I", data, 4 * (404 - 372))[0], 0x11562B)
        unconverted, count = self.tables.bank(replace(case, develop=True))
        self.assertEqual(count, 0)
        self.assertEqual(planes(2)[0::405], (13, -14, -41))
        self.assertEqual(unconverted[-4:], bytes([87, 114, 13, 0]))


class ReplayBoundaryTests(unittest.TestCase):
    def test_missing_truncated_foreign_and_non_oril_inputs(self):
        path = Mock(spec=Path)
        path.is_file.return_value = False
        with self.assertRaisesRegex(FileNotFoundError, "unpack_firmware"):
            replay.ensure_ready(path)
        path.is_file.return_value = True
        path.stat.return_value.st_size = 63
        with self.assertRaisesRegex(ValueError, "image size"):
            replay.ensure_ready(path)
        path.read_bytes.assert_not_called()
        data = bytes(64)
        manifest = {"meta": {"image_size": "64", "image_sha256": sha256(data).hexdigest()}}
        path.stat.return_value.st_size = 64
        with patch.object(replay, "MANIFEST") as source:
            source.read_text.return_value = json.dumps(manifest)
            path.read_bytes.return_value = b"x" * 64
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                replay.ensure_ready(path)
            path.read_bytes.return_value = data
            with self.assertRaisesRegex(ValueError, "ORIL"):
                replay.ensure_ready(path)

    def test_bounded_thumb_return_loop_and_write_only_page(self):
        vm = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        vm.mem_map(0x10000, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        sink = replay.WriteOnly(vm, 0x20000, frozenset({0}))
        # movs r0,#7 / bx lr / b . / str r0,[r1] / bx lr / ldr r0,[r1] / bx lr
        vm.mem_write(0x10000, struct.pack("<7H", 0x2007, 0x4770, 0xE7FE, 0x6008, 0x4770, 0x6808, 0x4770))
        vm.reg_write(arm.UC_ARM_REG_LR, 0x10081)
        vm.reg_write(arm.UC_ARM_REG_R1, 0x20000)
        replay.advance(vm, 0x10000, 0x10080, 8)
        replay.advance(vm, 0x10006, 0x10080, 8)
        self.assertEqual(sink.writes, [(0x20000, 7)])
        self.assertEqual(sink.data[:4], struct.pack("<I", 7))
        with self.assertRaisesRegex(ValueError, "endpoint"):
            replay.advance(vm, 0x10004, 0x10080, 8)
        with self.assertRaisesRegex(ValueError, "budget"):
            replay.advance(vm, 0x10004, 0x10080, 0)
        with self.assertRaisesRegex(ValueError, "Unsupported 4-byte read at 0x20000"):
            replay.advance(vm, 0x1000A, 0x10080, 8, (sink,))

    def test_thumb_store_to_a_gap_is_rejected(self):
        vm = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        vm.mem_map(0x10000, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        vm.mem_write(0x10000, struct.pack("<2H", 0x6008, 0x4770))  # str r0,[r1] / bx lr
        sink = replay.WriteOnly(vm, 0x20000, replay.LUT_WORDS)
        vm.reg_write(arm.UC_ARM_REG_LR, 0x10081)
        vm.reg_write(arm.UC_ARM_REG_R1, 0x2012C)
        with self.assertRaisesRegex(ValueError, "Unexpected 4-byte store at 0x2012c"):
            replay.advance(vm, 0x10000, 0x10080, 8, (sink,))
        self.assertFalse(sink.writes)
