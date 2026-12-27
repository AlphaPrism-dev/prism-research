"""Hermetic SA1 checks using constructed input records and instruction units."""

import hashlib
import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace

from tools.research import vcdcodec_sa_zoom as zoom


class ZoomInputTests(unittest.TestCase):
    def test_require_the_original_audio_files_before_interpreting(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            name, (size, _) = next(iter(zoom.PINS.items()))
            with self.assertRaisesRegex(zoom.Mismatch, "unpack_firmware"):
                zoom.ensure_ready(root)
            path = root / name
            path.write_bytes(b"short")
            with self.assertRaisesRegex(zoom.Mismatch, "size"):
                zoom.ensure_ready(root)
            path.write_bytes(bytes(size))
            with self.assertRaisesRegex(zoom.Mismatch, "SHA-256"):
                zoom.ensure_ready(root)

    def test_change_only_the_specified_input_word(self):
        original = zoom.fixture()
        self.assertEqual(len(original.share), 512)
        self.assertEqual(zoom.word(original.share, 0x1F8), 2)
        for offset in (0x1C4, 0x1C8, 0x1E0, 0x1F8):
            alternate = original.change(offset, 0xABCD1234)
            expected = original.share[:offset] + b"\x34\x12\xcd\xab" + original.share[offset + 4:]
            self.assertEqual(alternate.share, expected)
            self.assertEqual(alternate.table, original.table)
        self.assertEqual(zoom.word(original.share, 0x1F8), 2)

    def test_capture_requires_both_flags(self):
        for args in (["--capture", "capture.json"], ["--capture-sha256", "x"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                zoom.main(args)
            self.assertEqual(error.exception.code, 2)

    def test_capture_manifest_and_all_six_windows_are_pinned(self):
        fixture = zoom.fixture().change(4, zoom.PARAM_PA).change(0x1C4, 9)
        images = SimpleNamespace(startup=b"S" * 2692, first=b"A", zoom=b"B")
        windows = {zoom.BOOT: images.startup, zoom.TABLE: fixture.table.ljust(128, b"\xff"),
                   zoom.SHARE_PA: fixture.share, zoom.PARAM_PA: bytes(16384),
                   0x3E000200: bytes(98304), 0x3E2CB880: b"B" * 98304}
        hashes = {hex(pa): hashlib.sha256(data).hexdigest() for pa, data in windows.items()}
        record = {"exit": 0, "finished": "fixture", "samples": [{"tag": "c1c", "hashes": hashes}]}
        with tempfile.TemporaryDirectory() as folder:
            manifest = Path(folder) / "capture.json"
            manifest.write_text(json.dumps(record), encoding="utf-8")
            digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
            with self.assertRaisesRegex(zoom.Mismatch, "SHA-256"):
                zoom.captured(manifest, "0" * 64, images)
            for pa, data in windows.items():
                (manifest.parent / f"c1c-{pa:x}.bin").write_bytes(data)
            inputs, candidates = zoom.captured(manifest, digest, images)
            self.assertEqual(inputs.share, fixture.share)
            self.assertEqual(candidates["0x3e000200"],
                             {"all_zero": True, "bytes_compared": 1, "matches_prefix": False})
            self.assertEqual(candidates["0x3e2cb880"],
                             {"all_zero": False, "bytes_compared": 1, "matches_prefix": True})
            for pa, data in windows.items():
                path = manifest.parent / f"c1c-{pa:x}.bin"
                path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
                with self.assertRaisesRegex(zoom.Mismatch, "SHA-256"):
                    zoom.captured(manifest, digest, images)
                path.write_bytes(data)
            # A manifest can correctly describe a sample of the wrong program.
            wrong = bytes(zoom.PINS["sa_integenc.bin"][0])
            (manifest.parent / "c1c-fe000000.bin").write_bytes(wrong)
            hashes["0xfe000000"] = hashlib.sha256(wrong).hexdigest()
            manifest.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(zoom.Mismatch, "complete sa_integenc.bin"):
                zoom.captured(manifest, hashlib.sha256(manifest.read_bytes()).hexdigest(), images)


class ZoomBoundaryTests(unittest.TestCase):
    def test_share_delta_preserves_order_old_values_and_same_value_stores(self):
        before = bytes(512)
        after = bytearray(before)
        after[12] = 9
        events = [(16, 12, 4, 0), (18, 12, 4, 0), (30, 12, 9, 2)]
        self.assertEqual(zoom.share_delta(before, after, events), [
            ("0x10", "0xc", 0, 4, 0), ("0x12", "0xc", 4, 4, 0), ("0x1e", "0xc", 4, 9, 2),
        ])
        for i in range(512):
            after[i] ^= 1
            with self.assertRaisesRegex(zoom.Mismatch, "unaccounted"):
                zoom.share_delta(before, after, events)
            after[i] ^= 1
        for offset in (-4, 7, 512):
            with self.assertRaisesRegex(zoom.Mismatch, "offset"):
                zoom.share_delta(before, after, [(16, offset, 9, 2)])

    def test_unobserved_store_width_cannot_silently_change_the_share(self):
        cpu = zoom.Observed(())
        cpu.map_region(zoom.SHARE, 512)
        for method, addr in ((cpu.write_u8, zoom.SHARE), (cpu.write_u16, zoom.SHARE),
                             (cpu.write_u32, zoom.SHARE + 2)):
            with self.assertRaisesRegex(zoom.Mismatch, "alignment"):
                method(addr, 17)
        self.assertEqual(cpu.read_bytes(zoom.SHARE, 512), bytes(512))

    def test_reject_overlapping_views_even_if_one_is_read_only(self):
        cpu = zoom.Observed(())
        cpu.map_region(0x16800, 0x1058)
        cpu.map_region(0x17800, 0x200, writable=False)
        with self.assertRaisesRegex(zoom.Mismatch, "overlap"):
            zoom.check_regions(cpu)

    def test_allow_only_observed_scalar_instructions_in_the_selected_ranges(self):
        cpu = zoom.Observed(((0, 4),))
        # Constructed WAIT, inferred SETT, WAIT outside the allowed range.
        cpu.map_region(0, 6, struct.pack("<3H", 4, 2, 4), writable=False)
        self.assertEqual(cpu.pause(), 0)
        self.assertEqual(cpu.pc, 2)
        with self.assertRaisesRegex(zoom.Mismatch, "instruction at"):
            cpu.step()
        with self.assertRaisesRegex(zoom.Mismatch, "instruction range"):
            cpu.run(4, max_steps=1)

    def test_unknown_register_read_is_not_ready(self):
        cpu = zoom.Observed(())
        with self.assertRaises(zoom.zima.ZimaFault) as error:
            cpu.read_u32(0x481C0)
        self.assertEqual(error.exception.reason, "unmapped_read")

    def test_stereo_control_separates_skip_read_and_write(self):
        self.assertEqual(zoom.pcm_words(2047), ([], []))
        reads, writes = zoom.pcm_words(2048)
        self.assertEqual((len(reads), len(writes)), (512, 256))
        self.assertEqual(writes, reads[:256])
        self.assertEqual(reads[2], (2, 0xECA70002))
        reads, writes = zoom.pcm_words(6144)
        self.assertEqual((reads[0][0], reads[-1][0]), (256, 1535))
        self.assertEqual(writes[:256], [(i, 0) for i in range(256)])
        self.assertEqual(writes[256:], reads[:1024])
        with self.assertRaises(zoom.Mismatch):
            zoom.pcm_words(4096)


if __name__ == "__main__":
    unittest.main()
