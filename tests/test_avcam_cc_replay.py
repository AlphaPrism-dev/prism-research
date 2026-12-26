"""Constructed numerical, image-identity and Thumb boundary controls. No Sony image is needed."""
from __future__ import annotations

from contextlib import redirect_stderr
from dataclasses import replace
from hashlib import sha256
from io import StringIO
import json
from math import isqrt
from pathlib import Path
import struct
import unittest
from unittest.mock import MagicMock, Mock, patch

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import avcam_cc_replay as replay
from tools.research._avcam_cc_oracle import (
    Case, CORRECTION, FIXED, PREVIOUS, Tables, calibrated_chroma, lookup, planes, predict, weights,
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

    def test_explicit_planes_replace_the_fixture_and_must_be_complete(self):
        source = [0] * 1215
        source[0::405] = [-1, 2, -3]
        bank, count = self.tables.bank(Case(lut=2), tuple(source))
        self.assertEqual((count, bank), (0, bytes(1616) + bytes([125, 2, 127, 0])))
        with self.assertRaisesRegex(ValueError, "complete"):
            self.tables.bank(Case(lut=2), tuple(source[:-1]))

    def test_packed_layer_contrast_uses_logical_columns_and_signed_floor(self):
        preview, recording = bytearray(1620), bytearray(1620)
        for layer in range(1, 5):
            offset = 4 * self.tables.permutation[81 * layer + 7] + 2
            recording[offset] = (-60 if layer == 3 else 0) & 127
            preview[offset] = (-64 if layer == 3 else -5) & 127
        self.assertEqual(replay.compare_grid_layers(self.tables, preview, recording),
                         dict(changed_columns=1, delta_range=[0, 5], clipped=1))
        preview[offset] ^= 1
        with self.assertRaisesRegex(ValueError, "upper three layers"):
            replay.compare_grid_layers(self.tables, preview, recording)
        recording[1] = 1
        with self.assertRaisesRegex(ValueError, "non-Y"):
            replay.compare_grid_layers(self.tables, preview, recording)


class CaptureTests(unittest.TestCase):
    def test_calibrated_rows_signed_adjustments_and_distance(self):
        limits = struct.pack("<10H", 14000, 16000, 25500, 18000, 24080, 20000, 22080, 2400, 1280, 256)
        records = bytearray(30 * 48)
        for i in (0, 4):
            struct.pack_into("<24h", records, 48 * i, *([1 + i] * 8 + [5] * 8 + [-4] * 8))
        adjustment = struct.pack("<4B4b", 200, 201, 202, 203, -9, -8, -7, -6)

        def result(select, x):
            point = struct.pack("<2H", x, 23080)
            return calibrated_chroma(select, 2, point, limits, bytes(records), adjustment)

        base = result(0, 12548)
        self.assertEqual(base.header[:2], (0, 0))
        self.assertEqual(base.factors, (256, 0, 128, 128, 0))
        self.assertEqual(base.published, (-3, -2, -1, 0, 206, 207, 208, 209))
        self.assertEqual(result(1, 12548).published, tuple(v + 4 for v in base.published))
        shifted = result(0, 11780)
        self.assertEqual(shifted.factors[-1], 128)
        self.assertEqual(shifted.history, tuple((v - 3) << 16 for v in base.published))
        for select, x in ((2, 12548), (0, 12549)):
            with self.assertRaisesRegex(ValueError, "domain"):
                result(select, x)

    def test_captures_are_required_and_pinned_by_role(self):
        directory = MagicMock(spec=Path)
        path = directory.__truediv__.return_value
        path.is_file.return_value = False
        with self.assertRaisesRegex(FileNotFoundError, "archived run60"):
            replay.read_capture(directory, "preview60")
        path.is_file.return_value = True
        path.stat.return_value.st_size = 100
        with self.assertRaisesRegex(ValueError, "capture size"):
            replay.read_capture(directory, "preview60")
        path.read_bytes.assert_not_called()
        path.stat.return_value.st_size = 24 << 20
        data = bytes(24 << 20)
        path.read_bytes.return_value = data
        with patch.dict(replay.CAPTURES, preview60=sha256(data).hexdigest()):
            self.assertIs(replay.read_capture(directory, "preview60"), data)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                replay.read_capture(directory, "rec60a")

    def test_grid_packet_binds_both_slots_stage_and_all_four_banks(self):
        capture = bytes(replay.LUT_STAGE - replay.ORIL_BASE + 25)
        bank = bytes([0x42]) * replay.SIZE
        pred = Mock(bank=bank)
        packet = replay.GRID_SAMPLE.pack(bytes(300), bytes(132), bytes(132), bytes(25),
                                         replay.GRID_VA, bank + bytes(3 * replay.SIZE))
        self.assertEqual(len(packet), 7073)
        replay.check_grid_sample(packet, capture, pred)
        for offset, label in ((0, "acquisition"), (0x120, "acquisition"), (300, "color slot 0"),
                              (432, "color slot 1"), (564, "grid stage"), (589, "allocation pointer"),
                              (593, "packed grid"), (2212, "packed grid"), (-1, "other three banks")):
            altered = bytearray(packet)
            altered[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, label):
                replay.check_grid_sample(altered, capture, pred)
        with self.assertRaisesRegex(ValueError, "sample size"):
            replay.check_grid_sample(packet[:-1], capture, pred)

    def test_grid_archive_rejects_unpinned_data_before_comparison(self):
        directory = MagicMock(spec=Path)
        packet = directory.__truediv__.return_value.__truediv__.return_value
        packet.is_file.return_value = True
        packet.stat.return_value.st_size = replay.GRID_SAMPLE.size
        packet.read_bytes.return_value = bytes(replay.GRID_SAMPLE.size)
        with patch.object(replay, "check_grid_sample") as compare:
            with self.assertRaisesRegex(ValueError, "QMP samples SHA-256"):
                replay.verify_grids(directory, {}, None, {}, None, None)
            compare.assert_not_called()
        packet.is_file.return_value = False
        with self.assertRaisesRegex(FileNotFoundError, "archived E2000008"):
            replay.verify_grids(directory, {}, None, {}, None, None)

    def test_grid_store_order_and_trace_guards(self):
        bank = struct.pack("<405I", *([0x123456] * 405))
        base = replay.GRID_VA
        stores = list(replay.grid_stores(GridTests.tables, bank, base))
        self.assertEqual(len(stores), 1215)
        self.assertEqual(stores[:3], [(0x63AD04FA, base + 1616, 4, 0x56),
                                     (0x63AD0508, base + 1616, 4, 0x3456),
                                     (0x63AD0516, base + 1616, 4, 0x123456)])
        self.assertEqual(stores[3][1], base + 4 * (404 - 81))
        row = dict(type="mem", pc="0x63ad04fa", va=hex(base), pa=hex(replay.GRID_PA),
                   size=4, val="0", rw="W", repeat=1, dev="RAM")
        for change, label in ((dict(va=hex(base + 4)), "DMM mapping"), (dict(repeat=2), "DMM word"),
                              (dict(size=2), "DMM word"), (dict(dev="other"), "DMM word"),
                              (dict(va="0x64490026", pa="0x04490026", size=1), "reference copy"),
                              (dict(va="0x64490cf9", pa="0x04490cf9", rw="R"), "reference load width"),
                              (dict(va="0xf3017000", pa="0xf3017000", rw="R"), "CamPig access"),
                              ({}, "builder callers")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, label):
                replay.check_grid_traffic([row | change], GridTests.tables, {}, Mock(reference=2), Mock(reference=0))

    def test_only_calibration_fields_enter_guest_memory(self):
        def addresses(ranges):
            return {a + i for a, n in ranges for i in range(n)}

        targets = addresses(replay.MEASUREMENTS)
        self.assertEqual(len(targets), 829)
        targets.update(addresses(replay.COUNTDOWN_FIELDS))
        self.assertEqual(len(targets), 838)
        inputs = addresses(replay.CALIBRATION_FIELDS)
        self.assertTrue(targets.isdisjoint(inputs))
        self.assertEqual(len(inputs), 5648)
        self.assertFalse({replay.ORIL_BASE, replay.INDEX, replay.STATE + 0x6B8} & inputs)
        guest = Mock()
        guest.read.side_effect = lambda a, n: bytes(n)
        guest.fields = {a: bytes(n) for a, n in replay.CALIBRATION_FIELDS}
        for a in (replay.ORIL_BASE, replay.INDEX, replay.STATE + 0x6B8, replay.CHROMA_STAGE):
            guest.fields[a] = b"excluded"
        replay.CaptureReplay.calibration(guest)
        self.assertEqual([(a, len(data)) for (a, data), _ in guest.vm.mem_write.call_args_list],
                         list(replay.CALIBRATION_FIELDS))
        guest.put.assert_called_once_with(replay.STATE + 0x6B8, "I", replay.BANK)
        guest.read.side_effect = lambda a, n: b"x" * n
        with self.assertRaisesRegex(ValueError, "empty target"):
            replay.CaptureReplay.calibration(guest)

    def test_coordinate_flags_wait_one_call_after_the_counter_reaches_zero(self):
        trial = Mock(observed=False, history=0x10000)
        trial.fields = {replay.PARAM + 0x740: bytes(12) + bytes([1, 0, 2, 0]),
                        replay.PARAM + 0x76F: bytes([1])}
        trial.read.side_effect = [bytes([1, 1, 0]), bytes([0, 0, 0]),
                                  bytes([0, 0, 0]), bytes([0, 0, 1]),
                                  bytes([0, 0, 0]), bytes([1, 1, 1])]
        for number in (2, 3, 4):
            replay.CaptureReplay.verify_countdown(trial, number)
        trial.read.side_effect = [bytes(3), bytes([1, 1, 1])]
        with self.assertRaisesRegex(ValueError, "coordinate flags"):
            replay.CaptureReplay.verify_countdown(trial, 3)

    def test_input_selector_must_agree_across_records(self):
        data = bytearray(replay.SAVED + 0x700 - replay.ORIL_BASE)
        for base in (replay.SAVED, replay.FIRST, replay.SECOND):
            data[base + 0x1A0 - replay.ORIL_BASE] = 8
            data[base + 0x140 - replay.ORIL_BASE] = 1
        self.assertEqual(replay.capture_settings(data)[1], 1)
        data[replay.SECOND + 0x140 - replay.ORIL_BASE] = 0
        with self.assertRaisesRegex(ValueError, "setting .*140"):
            replay.capture_settings(data)

    def test_capture_cli_redacts_failed_vector_comparisons(self):
        output = StringIO()
        with patch.object(replay, "verify_captures", side_effect=ValueError("weights got private data")), \
                redirect_stderr(output):
            self.assertEqual(replay.main(["image", "captures"]), 1)
        self.assertEqual(output.getvalue(), "weights\n")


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
