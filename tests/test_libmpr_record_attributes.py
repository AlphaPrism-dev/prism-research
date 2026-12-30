"""Hermetic checks for the E2300043 oracles and bounded original-code harness."""
from pathlib import Path
from struct import pack_into, unpack_from
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from tools.research import libmpr_record_attributes as rec


class RecordOracles(unittest.TestCase):
    def test_packed_geometry_is_separate_from_aspect_and_capture_rate(self):
        data = rec.rec_attr((1920, 1080), rate=5, aspect=3)
        self.assertEqual(len(data), 56)
        self.assertEqual(unpack_from("<HHI", data, 12), (1920, 1080, 3))
        self.assertEqual(unpack_from("<III", data, 40), (5, 0, 60))
        self.assertEqual(rec.rejection(data), 0)

    def test_pairs_are_not_a_cartesian_product_or_a_width_list(self):
        for size in ((640, 360), (640, 480), (1440, 1080), (3840, 2160)):
            self.assertEqual(rec.rejection(rec.rec_attr(size)), 0)
        for size in ((1920, 720), (640, 1080), (720, 480), (1920, 1280), (3840, 2560)):
            for kind in (3, 15):
                self.assertEqual(rec.rejection(rec.rec_attr(size, video=kind)), 0x1A0)

    def test_first_error_in_competing_failures(self):
        bad = (1620, 1080)
        cases = ((bad, 0, 7, 1, 0, 0x171), (bad, 0x34, 7, 1, 0, 0x17D),
                 (bad, 0x34, 3, 1, 0, 0x1A0), ((1920, 1080), 0x34, 3, 1, 0, 0x1E4),
                 ((1920, 1080), 0x34, 3, 5, 0, 0x1F1))
        for pair, mode, video, rate, audio, line in cases:
            self.assertEqual(rec.rejection(rec.rec_attr(pair, mode, rate, video=video, audio=audio)), line)

    def test_later_track_and_sample_decisions_diverge(self):
        self.assertEqual(rec.later_errors(3840, 0x31, 3), (0, 0))
        self.assertEqual(rec.later_errors(3840, 0x34, 3), (0x5F8, 0))
        self.assertEqual(rec.later_errors(1920, 0x12, 3), (0x527, 0x17F3))
        self.assertEqual(rec.later_errors(1920, 0x12, 5), (0x5B3, 0))
        self.assertEqual(rec.later_errors(1280, 0x35, 5), (0x4BB, 0))
        self.assertEqual(rec.later_errors(480, 0x3E, 5), (0, 0))

    def test_isolated_unknown_width_stops_before_mode_and_rate_filters(self):
        for width in (0, 720, 1620, 3240, 4096, 65535):
            for mode, rate in ((0x31, 3), (0x34, 5), (0x12, 3)):
                self.assertEqual(rec.later_errors(width, mode, rate), (0x616, 0x1760))

    def test_isolated_cuts_never_infer_unmeasured_modes_or_rates(self):
        for values in ((1920, 0, 5), (1920, 0x34, 1), (-1, 0x34, 5), (65536, 0x31, 3)):
            with self.assertRaises(ValueError):
                rec.later_errors(*values)

    def test_isolated_templates_cannot_share_the_rejected_recorder(self):
        guest = Mock()
        with self.assertRaisesRegex(ValueError, "separate guests"):
            rec.compare_geometry(guest, Mock(cpu=guest.cpu), False)
        guest.write.assert_not_called()

    def test_three_two_controls_distinguish_width_from_pair_rejection(self):
        self.assertEqual(len(rec.THREE_TWO), 4)
        for w, h in rec.THREE_TWO:
            self.assertEqual(w * 2, h * 3)
            self.assertEqual(rec.rejection(rec.rec_attr((w, h))), 0x1A0)
            expected = (0, 0) if w in (1920, 3840) else (0x616, 0x1760)
            self.assertEqual(rec.later_errors(w, 0x31, 3), expected)


class Inputs(unittest.TestCase):
    def test_missing_truncated_and_wrong_digest_stop_before_elf_parsing(self):
        fixtures = rec.PROJECT_ROOT / "artifacts" / "tests"
        fixtures.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=fixtures) as tmp, patch.object(rec.abi, "load_lib") as load:
            path = Path(tmp) / "fixture"
            with self.assertRaisesRegex(ValueError, "Missing ILCE-6400"):
                rec.ensure_ready(path)
            path.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError, "size"):
                rec.ensure_ready(path)
            with patch.object(rec, "SIZE", 7), self.assertRaisesRegex(ValueError, "SHA-256"):
                rec.ensure_ready(path)
            load.assert_not_called()

    def test_changed_decode_is_not_a_frame_control(self):
        with patch.object(rec.subprocess, "run", side_effect=[Mock(stdout=b"input"), Mock(stdout=b"bad")]):
            with self.assertRaisesRegex(ValueError, "decoded"):
                rec.frame_control("unused", 16, 16)

    def test_no_sps_and_multiple_sps_fail_closed(self):
        pixels = b"\x10" * 256 + b"\x80" * 128
        for encoded in (b"\x00\x00\x01\x65", b"\x00\x00\x01\x67" * 2):
            outputs = [Mock(stdout=encoded), Mock(stdout=pixels)]
            with patch.object(rec.subprocess, "run", side_effect=outputs):
                with self.assertRaisesRegex(ValueError, "one SPS"):
                    rec.frame_control("unused", 16, 16)


class BoundedReplay(unittest.TestCase):
    @staticmethod
    def machine(base, observe=True):
        # Synthetic Thumb: return 7, a forbidden PLT return, clobber r4 and a self branch.
        body = bytearray(256)
        pack_into("<HH", body, 0, 0x2007, 0x4770)
        pack_into("<HH", body, 0x20, 0x2000, 0x4770)
        pack_into("<HHH", body, 0x30, 0x2401, 0x4770, 0xE7FE)
        pack_into("<I", body, 0x40, 0x81)
        lib = rec.abi.Lib(path=Path("fixture"), data=bytes(body), segments=[(0, 0, 256, 4096, 5)],
                          sections={".plt": (0x20, 0x20, 4)}, dynsym=[], exports={},
                          relocs={0x40: (rec.abi.R_ARM_RELATIVE, None)}, plt={}, veneers=set())
        return rec.Replay(lib, base, observe=observe)

    def test_relocation_and_return_with_and_without_observers(self):
        for base in rec.BASES:
            for observe in (True, False):
                m = self.machine(base, observe)
                self.assertEqual(m.words(base + 0x40), (base + 0x81,))
                self.assertEqual(m.run(0, None, {4: 0x77777777}), 7)

    def test_plt_cannot_silently_return_success(self):
        for observe in (True, False):
            with self.assertRaisesRegex(ValueError, "stop"):
                self.machine(rec.BASES[0], observe).run(0x20, None, {})

    def test_only_zero_status_may_enter_a_reporter(self):
        m = self.machine(rec.BASES[0], observe=False)
        for pc in (rec.MP4_ERROR, rec.IFO_ERROR):
            m.cpu.mem_map((m.base + pc) & ~4095, 4096)
            m.write(m.base + pc, m.read(m.base, 4))
            self.assertEqual(m.run(pc, None, {2: 0}), 7)
            with self.assertRaisesRegex(ValueError, "stop"):
                m.run(pc, None, {2: rec.INVALID})

    def test_wrong_path_or_clobbered_saved_register_fails(self):
        m = self.machine(rec.BASES[0])
        with self.assertRaisesRegex(ValueError, "path"):
            m.run(0, None, {}, hits=(0x7D86EC,))
        with self.assertRaisesRegex(ValueError, "r4"):
            m.run(0x30, None, {})

    def test_instruction_limit_is_not_a_return(self):
        with self.assertRaisesRegex(ValueError, "stop"):
            self.machine(rec.BASES[0]).run(0x34, None, {})
