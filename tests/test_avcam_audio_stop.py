"""Hermetic E1300022 checks. The stock replay runs separately with the owner's image."""
import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from project_paths import PROJECT_ROOT
from tools.research import avcam_audio_stop as stop


class ReplayGuards(unittest.TestCase):
    def test_bad_image_never_creates_a_guest(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as work, patch.object(stop.uc, "Uc") as guest:
            path = Path(work) / "fixture"
            with self.assertRaisesRegex(FileNotFoundError, "tools.research.unpack_firmware"):
                stop.replay(path)
            path.write_bytes(b"truncated")
            with self.assertRaisesRegex(ValueError, "16674456"):
                stop.replay(path)
            with path.open("r+b") as output:
                output.truncate(stop.stock.IMAGE_SIZE)
            with self.assertRaisesRegex(ValueError, "not the indexed av-cam"):
                stop.replay(path)
            with patch.object(stop.uc, "__version__", "unknown"), self.assertRaisesRegex(RuntimeError, "2.1.4"):
                stop.replay(path)
            guest.assert_not_called()

    def test_invalid_batch_rejected_before_io(self):
        for counts in ((), (0,), (-1,), (True,), (1.5,), (5, 10_001)):
            with self.subTest(counts=counts), self.assertRaisesRegex(ValueError, "event counts"):
                stop.replay(Path("unused"), counts)


class StopRequestTests(unittest.TestCase):
    def test_two_distinct_truncations(self):
        # Two events convert exactly to ticks, then 1601.6 samples truncate to 1601.
        two = stop.Observation(2, 3003, 800, 1601, 0x43, 16)
        # At five events, removing the intermediate truncation gives 4004.
        five = stop.Observation(5, 7507, 3203, 4003, 0x43, 16)
        for row in (two, five, stop.Observation(1805, 2710207, 1444643, 1445443, 0x43, 16)):
            stop._verify(row)
            with self.assertRaisesRegex(ValueError, "48 kHz"):
                stop._verify(row._replace(stop_sample=row.stop_sample + 1))
        with self.assertRaisesRegex(ValueError, "90 kHz"):
            stop._verify(five._replace(ticks_90k=7508))

    def test_prior_is_distinct_and_command_is_typed(self):
        row = stop.Observation(60, 90090, 47246, 48048, 0x43, 16)
        stop._verify(row)
        with self.assertRaisesRegex(ValueError, "previous codec"):
            stop._verify(row._replace(prior_codec=row.stop_sample))
        for wrong in (row._replace(command_id=0x41), row._replace(command_bytes=24)):
            with self.assertRaisesRegex(ValueError, "SA command"):
                stop._verify(wrong)

    def test_saved_observations_keep_their_evidence_boundaries(self):
        manifest = PROJECT_ROOT / "docs/evidence/manifests/1300022-audio-stop.csv"
        with manifest.open(encoding="ascii", newline="") as source:
            rows = list(csv.DictReader(source))
        self.assertEqual(len(rows), 21)
        self.assertEqual(len({r["capture_sha256"] for r in rows}), 21)
        empty = {r["run"] for r in rows if r["mp4_bytes"] == "0"}
        self.assertEqual(empty, {"a3-L0R48", "a3-L1R48", "a4-ORIGINAL"})
        for r in rows:
            with self.subTest(run=r["run"]):
                n = int(r["imola_after"])
                self.assertEqual(r["imola_after"], r["imola_settled"])
                self.assertEqual(int(r["replay_ticks_90k"]), n * 3003 // 2)
                self.assertEqual(int(r["replay_codec_prior"]), ((n - 1) * 3003 // 2) * 8 // 15)
                self.assertEqual(int(r["replay_stop"]), (n * 3003 // 2) * 8 // 15)
                self.assertEqual(r["replay_stop"], r["retained_stop"])
                if r["trace"] == "none":
                    self.assertEqual((r["observed_stop"], r["observed_before"], r["observed_final"]), ("", "", ""))
                else:
                    self.assertEqual(r["observed_stop"], r["retained_stop"])
                    self.assertNotEqual(r["observed_before"], r["observed_stop"])
                if r["run"] in empty:
                    self.assertEqual((r["video_stsz"], r["audio_stsz"], r["mp4_sha256"]), ("", "", ""))
                else:
                    self.assertEqual(int(r["video_stsz"]), n)
                    self.assertEqual(int(r["es_offset_bytes"]), 4 * int(r["audio_stsz"]) % 0x480000)
                    if r["observed_final"]:
                        self.assertEqual(r["audio_stsz"], r["observed_final"])
