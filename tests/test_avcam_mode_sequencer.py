"""Small constructed controls for the ILCE-6400 mode and path experiments."""
from dataclasses import replace
from pathlib import Path
from struct import pack, unpack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from tools.research import avcam_mode_sequencer as modes
from tools.research import _avcam_mode_kernel as kernel
from tools.research import _avcam_mode_paths as history


class ScriptParsing(unittest.TestCase):
    def test_assignment_targets_are_one_based_but_masks_are_zero_based(self):
        step, = modes.parse((0x0105, 0x0D22, 0x9001))
        self.assertEqual(step.cursor, 2)
        self.assertEqual(step.mask, 1 | (1 << 12))
        self.assertEqual(step.targets, (0x105, *modes.INITIAL[1:12], 0xD22))

    def test_unassigned_slots_carry_over_to_later_steps(self):
        first, second = modes.parse((0x0105, 0x0285, 0x8003, 0x0281, 0x8002))
        self.assertEqual((first.targets[:2], second.targets[:2]), ((0x105, 0x285), (0x105, 0x281)))
        self.assertEqual((first.cursor, second.cursor), (2, 4))
        self.assertEqual(first.targets[2:], second.targets[2:])

    def test_zero_wait_and_successive_markers_do_not_assign(self):
        steps = modes.parse((0x8000, 0x8001, 0x8010))
        self.assertEqual([s.mask for s in steps], [0, 1, 16])
        self.assertTrue(all(s.targets == modes.INITIAL for s in steps))

    def test_malformed_scripts_are_not_partial_successes(self):
        for words in ((), (0x0105,), (0x8000, 0x0105), (0x0001, 0x8000), (0x0E01, 0x8000),
                      (0xA000,), (0xC000,), (-1,), (0x10000,), (0x8000,) * 49):
            with self.subTest(words=words), self.assertRaises(ValueError):
                modes.parse(words)

    def test_script_span_is_checked_before_reading(self):
        g = Mock()
        for pointer, size in ((0, 1), (0x63E7EE21, 1), (0x63E81FFE, 2), (0x63E82000, 1)):
            with self.assertRaisesRegex(ValueError, "range"):
                modes.script(g, pointer, size)
        g.read.assert_not_called()

    def test_duplicate_keys_cannot_be_a_complete_directory(self):
        g = Mock()
        g.read.return_value = pack("<8I", 1, 2, 3, 4, 1, 2, 7, 8)
        with self.assertRaisesRegex(ValueError, "unique lookup"):
            modes.directory(g, 0, 2)

    def test_duplicates_by_address_and_content_have_different_counts(self):
        x, y = (0x105, 0x8001), (0x102, 0x8100, 0x8001)
        entries = [(16, x), (16, x), (32, x), (48, y)]
        self.assertEqual(modes.directory_counts(entries), {
            "script_pointers": 3, "distinct_scripts": 2, "waits_by_pointer": 4, "waits_by_content": 3,
        })
        with self.assertRaisesRegex(ValueError, "inconsistent extents"):
            modes.directory_counts([(16, x), (16, y)])


class Responses(unittest.TestCase):
    def test_each_bit_changes_exactly_one_low_byte(self):
        for slot in range(13):
            data = modes.reply_bytes(modes.INITIAL, 1 << slot)
            expected = bytearray(pack("<13H", *modes.INITIAL))
            expected[slot * 2] ^= 1
            self.assertEqual(data, expected)

    def test_reply_width_is_exact(self):
        self.assertEqual(unpack("<13H", modes.reply_bytes(modes.INITIAL, 0)), modes.INITIAL)
        for slots, mask in ((modes.INITIAL[:-1], 0), (modes.INITIAL, 8192), (modes.INITIAL, -1)):
            with self.assertRaisesRegex(ValueError, "13"):
                modes.reply_bytes(slots, mask)

    def test_three_terminal_masks_differ(self):
        for route, expected in ((modes.PREVIEW, 32), (modes.RECORD, 8), (modes.COLD, 128)):
            self.assertEqual(sum(not (bits & route.first_mask) for bits in range(8192)), expected)

    def test_generation_skips_zero(self):
        self.assertEqual(modes.PREVIEW.generation, 4)
        self.assertEqual(modes.RECORD.generation, 6)
        self.assertEqual(replace(modes.PREVIEW, previous=0xFFFFFFFE).generation, 0xFFFFFFFF)
        self.assertEqual(replace(modes.PREVIEW, previous=0xFFFFFFFF).generation, 1)

    def test_retained_word_can_satisfy_a_later_mask_without_a_fresh_report(self):
        first, later = modes.parse((0x105, 0x302, 0x8001, 0x106, 0x8004))
        self.assertEqual(modes.pending(later, first.targets), ())
        held = (first.targets[0],) + (0,) * 12
        self.assertEqual(modes.pending(later, held), (2,))
        with self.assertRaisesRegex(ValueError, "thirteen"):
            modes.pending(later, held[:12])


class Provenance(unittest.TestCase):
    def test_size_and_hash_before_execution(self):
        fixtures = kernel.PROJECT_ROOT / "artifacts" / "tests"
        fixtures.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=fixtures) as temp, patch.object(kernel.stock, "KernelLogger") as boot:
            f = Path(temp) / "fixture"
            with self.assertRaisesRegex(ValueError, "unpack_firmware"):
                kernel.ensure_ready(Path(temp))
            f.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError, "length"):
                kernel.pinned(f, 8, "wrong")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                kernel.pinned(f, 7, "wrong")
            boot.assert_not_called()

    def test_no_code_service_got_or_comparison_target_in_history_import(self):
        intervals = list(history.context_spans())
        self.assertEqual(intervals, sorted(intervals))
        for lo, hi in intervals:
            self.assertTrue(0x64046000 <= lo < hi <= 0x644C6000)
            for address, size in ((kernel.STATE, 124), (kernel.TABLE, kernel.TABLE_COUNT * 16),
                                  (kernel.PATHS, kernel.PATH_COUNT * 16)):
                self.assertTrue(hi <= address or lo >= address + size)
        for address, width in history.FACTORS:
            self.assertTrue(any(lo <= address and address + width <= hi for lo, hi in intervals))

    def test_history_extent_does_not_wrap(self):
        b = kernel.ORIL_BASE
        self.assertEqual(history.part(b"safe", b + 1, 3), b"afe")
        for a, n in ((b - 1, 1), (b + 4, 1), (b, 0), (b + 3, 2)):
            with self.assertRaises(ValueError):
                history.part(b"safe", a, n)

    def test_missing_history_does_not_produce_an_empty_report(self):
        with patch.object(Path, "is_file", return_value=False):
            with self.assertRaisesRegex(ValueError, "E8146"):
                history.capture(Path("absent"), "preview60", Mock())

    def test_unchanged_actor_is_not_a_complete_historical_match(self):
        g = Mock()
        g.read.return_value = b"x" * 124
        with patch.object(history, "part", return_value=b"y" * 124), self.assertRaisesRegex(
                ValueError, "selector, cursor and slots"):
            history.correlate(b"", "preview60", g)


if __name__ == "__main__":
    unittest.main()
