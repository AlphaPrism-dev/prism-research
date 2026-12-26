"""Constructed fixtures for the E3000002 saved-frame verifier."""
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest

from project_paths import PROJECT_ROOT
from tools.research import spica_frame_replay as frame
from tools.research import spica_tap_replay as tap


class FrameInputTests(unittest.TestCase):
    def test_require_the_named_capture_and_exact_digest(self):
        root = PROJECT_ROOT / "artifacts" / "tests"
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as folder:
            path = Path(folder) / "rec60a.bin"
            digest = frame.sha256(b"first")
            with self.assertRaisesRegex(frame.Mismatch, "E8146"):
                frame.pinned(path, 5, digest)
            path.write_bytes(b"first")
            self.assertEqual(frame.pinned(path, 5, digest), b"first")
            for data, reason in ((b"first!", "size"), (b"other", "SHA-256")):
                path.write_bytes(data)
                with self.assertRaisesRegex(frame.Mismatch, reason):
                    frame.pinned(path, 5, digest)

    def test_use_original_code_and_got_with_saved_data_only(self):
        # Construct MOVS r0,#42 / STR r0,[r1] / BX LR. The synthetic RAM
        # disagrees with all three instruction words and the first GOT slot.
        code = struct.pack("<3H", 0x202A, 0x6008, 0x4770)
        image = code.ljust(tap.IMAGE_SIZE, b"\0")
        ram = b"\x51" * tap.IMAGE_SIZE
        m = frame.Saved(image, ram, True, {})
        self.assertEqual(m.word(tap.GOT), 0)
        self.assertEqual(m.word(tap.FRAME), 0x51515151)
        self.assertEqual(m.word(tap.SP), 0xA5A5A5A5)
        with self.assertRaisesRegex(frame.Mismatch, "positive"):
            m.run(tap.ORIL_BASE, limit=0)
        with self.assertRaisesRegex(frame.Mismatch, "stop"):
            m.run(tap.ORIL_BASE, regs={1: tap.FRAME}, limit=1)
        m.run(tap.ORIL_BASE, regs={1: tap.FRAME})
        self.assertEqual(m.word(tap.FRAME), 42)
        with self.assertRaisesRegex(frame.Mismatch, "GOT"):
            m.run(tap.ORIL_BASE, regs={1: tap.GOT})

    def test_decoy_comparison_excludes_exactly_the_four_reported_words(self):
        image = bytes(tap.IMAGE_SIZE)
        m = frame.Saved(image, image, False, {})
        original = m.digest()
        m.put(frame.SUB+0x5AC, *frame.DECOY)
        self.assertEqual(m.digest(), original)
        for offset in (0x5AB, 0x5BC):
            m.put(frame.SUB+offset, 1, fmt="B")
            self.assertNotEqual(m.digest(), original)
            m.put(frame.SUB+offset, 0, fmt="B")


class FrameTrafficTests(unittest.TestCase):
    def test_header_read_set_rejects_a_hole_a_write_or_one_byte_of_payload(self):
        base = 0xF0000000
        reads = [(1, base+i, 1, None) for i in range(64)]
        reads += [(2, base+i, 2, None) for i in range(64, 144, 2)]
        frame.check_file_reads(reads, base)
        frame.check_file_reads([], 0)
        for bad in (reads[:-1], reads[:-1]+[reads[-2]], reads[:-1]+[(2, base+142, 2, 0)],
                    reads[:-1]+[(2, base+142, 3, None)]):
            with self.assertRaises(frame.Mismatch):
                frame.check_file_reads(bad, base)

    def test_count_overlaps_on_either_edge_of_the_tap_slot(self):
        events = [(1, 96, 4, None), (2, 99, 2, None), (3, 115, 2, 1), (4, 116, 4, 1)]
        self.assertEqual(frame.overlaps(events, 100, 16), events[1:3])

    def test_descriptor_preserves_written_fields_and_tracks_untouched_bytes(self):
        saved = bytes(range(92))
        result = frame.descriptor(saved, 19, 2, 0x12345679, 0xA5)
        self.assertEqual(struct.unpack_from("<I", result, 0x24), (0x12345679,))
        self.assertEqual(result[:8], b"\x13\0\0\0\x04\x05\xa5\xa5")
        self.assertEqual(result[12:16], b"\x02\0\0\0")
        self.assertEqual(result[0x1B], 0xA5)
        self.assertEqual(result[0x28:], saved[0x28:])

    def test_only_a_changed_frame_key_rotates_the_previous_row(self):
        key = [(0x63D3CD98, frame.FRAME_KEY, 4, None), (0x63D3CD9A, frame.FRAME_KEY, 4, 99)]
        shift = [(0x63D3CDD8, frame.CURRENT, 4, None), (0x63D3CDDA, frame.PREVIOUS, 4, 97)]
        new = [(0x63D3CDEA, frame.CURRENT, 4, 16), (0x6392D7FA, frame.CURRENT, 4, None)]
        submit = [(0x639AFA88, 0xF3811320, 4, 0x21000000)]
        read = [(0x63920FD0, frame.PREVIOUS, 4, None)]
        for repeated in (True, False):
            prefix = key + ([] if repeated else shift) + new
            events = prefix + submit + key + read
            frame.check_history(events, 99, (97, 64), (16, 16), repeated, 0x21000000)
            for wrong in (events[:-1], events[:-1]+shift+read, events+shift, prefix+key+read+submit):
                with self.assertRaisesRegex(frame.Mismatch, "rotation"):
                    frame.check_history(wrong, 99, (97, 64), (16, 16), repeated, 0x21000000)
            with self.assertRaisesRegex(frame.Mismatch, "rotation"):
                frame.check_history(events, 99, (97, 64), (16, 16), not repeated, 0x21000000)


class QueueTests(unittest.TestCase):
    def setUp(self):
        head, pool = frame.QUEUE+4, 0x1000
        self.first, self.last = pool+12, pool+24
        self.nodes = {head: (self.first, self.last, 2, pool), self.first: (self.last, head, 0x2000),
                      self.last: (head, self.first, 0x3000), pool+36: (0, 0, 0x4000)}
        self.words = {pool+4: 16, 0x2004: frame.QUEUE, 0x3004: frame.QUEUE}
        self.m = SimpleNamespace(words=lambda a, n: self.nodes[a][:n], word=self.words.__getitem__,
                                 byte=lambda a: 1)

    def test_follow_links_and_ignore_unlinked_storage(self):
        self.assertEqual(frame.queue_members(self.m), [0x2000, 0x3000])

    def test_reject_stale_duplicate_broken_and_cyclic_members(self):
        head = frame.QUEUE+4
        for row in ((head, self.first, 0x2000), (head, head, 0x3000),
                    (self.first, self.first, 0x3000)):
            self.nodes[self.last] = row
            with self.assertRaises(frame.Mismatch):
                frame.queue_members(self.m)
        self.nodes[self.last] = (head, self.first, 0x3000)
        self.words[0x3004] = frame.QUEUE+4
        with self.assertRaisesRegex(frame.Mismatch, "queued task"):
            frame.queue_members(self.m)


if __name__ == "__main__":
    unittest.main()
