"""Constructed PCM, cursor and missing-operand controls. No camera or firmware."""

import hashlib
import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from tools.research import vcdcodec_sa_pcm as pcm


class PcmChecks(unittest.TestCase):
    def test_incomplete_stereo_words_and_sign_boundaries(self):
        for size in (0, 1, 3, 5):
            with self.assertRaises(pcm.Mismatch):
                pcm.counters(size)
        words = pcm.counters(12)
        self.assertEqual(struct.unpack("<6h", words), (32766, -1, 32767, -4, -32768, -7))
        repeated = pcm.counters(4 * 65536 + 12)
        self.assertEqual(repeated[-12:], words)

    def test_impulses_cross_block_boundary_on_different_channels(self):
        words = pcm.impulses(2048)
        self.assertEqual(struct.unpack_from("<6H", words, 254 * 4),
                         (0, 65535, 32768, 0, 32767, 0))
        self.assertEqual(struct.unpack_from("<HH", words, 257 * 4), (0, 32767))
        self.assertEqual(pcm.impulses(1024), words[:1024])

    def test_prime_once_and_retain_one_block(self):
        for queued, skip, read, emitted in (
            (0, 0, 0, 0), (2047, 0, 0, 0), (2048, 0, 2048, 1024),
            (3071, 0, 2048, 1024), (3072, 0, 3072, 2048),
            (6143, 0, 5120, 4096), (6144, 1024, 5120, 5120),
            (377848, 371712, 5120, 375808),
        ):
            self.assertEqual(pcm.expected(queued, False), pcm.Transfer(skip, read, emitted, 0))
        with self.assertRaises(pcm.Mismatch):
            pcm.expected(-1, False)

    def test_warm_diagnostic_is_independent_of_copy_count(self):
        for count in range(9):
            for residual in (0, 1, 3, 1023):
                n = count * 1024
                self.assertEqual(pcm.expected(n + residual, True),
                                 pcm.Transfer(0, n, n, 0 if count in (3, 4) else 4))

    def test_caller_wrap_preserves_unoffered_bytes(self):
        buf = bytearray(b"01234567")
        pcm.put(buf, 6, b"ABC")
        self.assertEqual(buf, b"C12345AB")
        pcm.put(buf, 5, b"")
        self.assertEqual(buf, b"C12345AB")
        for pos, size in ((-1, 1), (8, 1), (2, 9)):
            with self.assertRaises(pcm.Mismatch):
                pcm.put(buf, pos, bytes(size))

    def test_verify_bus_requires_order_addresses_data_and_extent(self):
        payload = pcm.counters(2048)
        values = struct.unpack("<512I", payload)
        events = [(False, pcm.RING + (i * 4 - 4) % 8192, x) for i, x in enumerate(values)]
        events += [(True, pcm.OUT + (i * 4 - 12) % 5120, x) for i, x in enumerate(values[:256])]

        def verify(log):
            return pcm.verify_bus(log, pcm.expected(2048, False), payload, 0, 0, 8188, 5108, 8192, 5120)

        self.assertEqual(verify(events), payload[:1024])
        for bad in (events[1:], events[:-1], events + [events[0]], [events[1], events[0]] + events[2:]):
            with self.assertRaises(pcm.Mismatch):
                verify(bad)
        for k in (0, 255, 511, 512, 515, 767):
            writing, addr, value = events[k]
            for entry in ((not writing, addr, value), (writing, addr + 4, value), (writing, addr, value ^ 1)):
                with self.assertRaises(pcm.Mismatch):
                    verify(events[:k] + [entry] + events[k + 1:])

    def test_stereo_control_preserves_source_and_uses_separate_rings(self):
        src = pcm.zoom.fixture()
        case = pcm.control(src, read=8188, write=5108, offered=2047)
        self.assertIs(case.params, src.params)
        self.assertEqual(pcm.word(src.share, 0x1F8), 2)
        self.assertEqual(pcm.word(case.share, 0x1F8), 0)
        self.assertEqual(pcm.word(case.share, 0x1E0), pcm.RING_PA + 2043)
        self.assertEqual(pcm.word(case.share, 0x1F4), pcm.OUT_PA + 5108)


class RecordingInputs(unittest.TestCase):
    def test_require_the_manifest_and_its_digest_together(self):
        for args in (["--capture", "capture.json"], ["--capture-sha256", "0" * 64], ["--attempt", "1"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                pcm.main(args)
            self.assertEqual(exc.exception.code, 2)

    def test_select_one_checkpoint_without_reading_another(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = Path(folder) / "capture.json"
            pa, name = next(iter(pcm.zoom.HD_FILES.items()))
            data = bytes(pcm.zoom.PINS[name][0])
            second = {"tag": "c2record", "hashes": {hex(pa): pcm.digest(data)}}
            doc = {"exit": 0, "finished": True, "samples": [{"tag": "c1record"}, second]}
            manifest.write_text(json.dumps(doc), encoding="utf-8")
            (manifest.parent / f"c2record-{pa:x}.bin").write_bytes(data)
            pin = pcm.digest(manifest.read_bytes())
            for attempt in (0, 6, True, "c2record"):
                with self.assertRaisesRegex(pcm.Mismatch, "attempt number"):
                    pcm.recording(manifest, pin, attempt)
            with self.assertRaisesRegex(pcm.Mismatch, "c3record checkpoint count"):
                pcm.recording(manifest, pin, 3)
            with self.assertRaisesRegex(pcm.Mismatch, name):
                pcm.recording(manifest, pin, 2)
            doc["samples"].append(second)
            manifest.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaisesRegex(pcm.Mismatch, "c2record checkpoint count"):
                pcm.recording(manifest, pcm.digest(manifest.read_bytes()), 2)

    def test_manifest_digest_cannot_replace_the_stock_program_pin(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = Path(folder) / "capture.json"
            pa, name = next(iter(pcm.zoom.HD_FILES.items()))
            data = bytes(pcm.zoom.PINS[name][0])
            sample = {"tag": "c1record", "hashes": {hex(pa): hashlib.sha256(data).hexdigest()}}
            record = {"exit": 0, "finished": "fixture", "samples": [sample]}
            manifest.write_text(json.dumps(record), encoding="utf-8")
            (manifest.parent / f"c1record-{pa:x}.bin").write_bytes(data)
            with self.assertRaisesRegex(pcm.Mismatch, "capture.json SHA-256"):
                pcm.recording(manifest, "0" * 64)
            with self.assertRaisesRegex(pcm.Mismatch, name):
                pcm.recording(manifest, pcm.digest(manifest.read_bytes()))

    def test_pe_word_view_never_fills_an_absent_operand(self):
        worker = pcm.zima.ZimaScalarEmulator()
        worker.map_region(0x40008, 12, struct.pack("<3I", 9, 17, 35), writable=False)
        view = pcm.WorkerWords(worker)
        self.assertEqual([view[i] for i in (3, 4, 2)], [17, 35, 9])
        with self.assertRaises(pcm.zima.ZimaFault):
            _ = view[0]
        self.assertEqual(view.indices, [3, 4, 2, 0])


if __name__ == "__main__":
    unittest.main()
