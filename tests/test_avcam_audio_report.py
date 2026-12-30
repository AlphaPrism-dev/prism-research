"""Hermetic E1300023 checks using constructed visits and the public evidence tables."""
import csv
from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

from project_paths import PROJECT_ROOT
from tools.research import avcam_audio_report as report


class ReportReaderTests(unittest.TestCase):
    def test_require_the_pinned_image_before_creating_a_guest(self):
        with patch.object(report.uc, "Uc") as cpu:
            with self.assertRaisesRegex(FileNotFoundError, "unpack_firmware"):
                report.replay(Path(__file__).with_suffix(".absent"))
            with self.assertRaisesRegex(ValueError, "16674456"):
                report.replay(Path(__file__))
            cpu.assert_not_called()

    def test_consumed_flag_and_zero_selector_are_distinct(self):
        slot = report.RING + 64
        case = report.Case("stop", 2, 1, 0x44, 0)
        visits = report._Witness(
            selected=[0], codec=[report.STATUS_BRANCH],
            reads=[(0x63D5D5A6, slot, 4), (0x63D5E0BA, slot + 8, 4), (0x63D5D5A6, slot + 32, 4)],
            writes=[(0x63D5D5A2, slot, 4, 0)],
        )
        visits.verify(case)
        wrong = visits.reads.copy()
        wrong[1] = (0x63D5E0BA, slot + 4, 4)
        for key, value in (("reads", wrong), ("writes", []), ("selected", []),
                           ("selected", [0x44]), ("codec", []),
                           ("codec", [report.STATUS_BRANCH, report.STOP_DONE])):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                replace(visits, **{key: value}).verify(case)

    def test_ready_wrap_requires_the_second_read_and_the_codec_branch(self):
        slot = report.RING + 9 * 32
        case = report.Case("wrap", 9, 1, 0x36, 0x44)
        visits = report._Witness(
            selected=[0x44],
            codec=[report.STATUS_BRANCH, report.STOP_DONE],
            reads=[(0x63D5D5A6, slot, 4), (0x63D5E0BA, slot + 8, 4),
                   (0x63D5E0BA, slot + 8, 4), (0x63D5D5A6, report.RING, 4)],
            writes=[(0x63D5D5A2, slot, 4, 0)],
        )
        visits.verify(case)
        with self.assertRaisesRegex(ValueError, "slot reads"):
            replace(visits, reads=visits.reads[:2] + visits.reads[-1:]).verify(case)
        with self.assertRaisesRegex(ValueError, "codec branches"):
            replace(visits, codec=[report.STATUS_BRANCH]).verify(case)

    def test_only_one_is_ready(self):
        visits = report._Witness(reads=[(0x63D5D5A6, report.RING, 4)], codec=[report.STATUS_BRANCH])
        for flag in (0, 2):
            case = report.Case("unavailable", 0, flag, 0x44, 0x44)
            visits.verify(case)
            with self.assertRaisesRegex(ValueError, "selector"):
                replace(visits, selected=[0x44]).verify(case)


class DeliveryEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = PROJECT_ROOT / "docs/evidence/manifests"
        with (root / "1300023-audio-delivery.csv").open(encoding="ascii", newline="") as stream:
            cls.runs = list(csv.DictReader(stream))
        with (root / "1300023-audio-probes.tsv").open(encoding="ascii", newline="") as stream:
            cls.sites = list(csv.DictReader(stream, delimiter="\t"))

    def test_unarmed_sites_are_distinct_from_zero_hits(self):
        self.assertEqual(len({s["pc"] for s in self.sites}), len(self.sites))
        for profile, reads in (("focus", 49), ("post", 64)):
            args = [s[profile].split() for s in self.sites if s[profile] != "-"]
            self.assertEqual(sorted(int(a[0]) for a in args), list(range(1, 65)))
            self.assertEqual(sum(len(a) - 1 for a in args), reads)
            for row in (r for r in self.runs if r["profile"] == profile):
                hits = {}
                for site in self.sites:
                    value = site[row["run"]]
                    self.assertEqual(value == "-", site[profile] == "-")
                    if value != "-":
                        hits[site["site"]] = int(value)
                self.assertEqual(sum(hits.values()), int(row["trace_lines"]))
                self.assertLess(sum(hits.values()), 60000)
                self.assertEqual((hits["slot"], hits["decode"], hits["hit44"]), (3, 3, 0))
                self.assertEqual(hits["status"], hits["codec"])
                self.assertEqual(hits["aaug"], int(row["aus"]))
                self.assertEqual(hits["write_info"], int(row["aus"]) + 1)
                self.assertEqual((hits["stop_rx"], hits["audio_event"], hits["stop_done"]), (1, 1, 0))
                for site in ("timing_final", "inact_send", "inact_rx", "close_out"):
                    self.assertEqual(hits[site], int(row["mp4_bytes"] != "0"))

    def test_control_and_file_boundaries(self):
        self.assertEqual(len(self.runs), 6)
        self.assertEqual(len({r["capture_sha256"] for r in self.runs}), 6)
        self.assertCountEqual([r["profile"] for r in self.runs], ["control", "focus", "post"] * 2)
        for row in self.runs:
            with self.subTest(run=row["run"]):
                self.assertRegex(row["sd_after_sha256"], r"^[0-9a-f]{64}$")
                n = int(row["n"])
                self.assertEqual(int(row["requested"]), n * 3003 // 2 * 8 // 15)
                self.assertEqual(int(row["eos_start"]) + int(row["eos_frames"]), int(row["eos_end"]))
                if row["profile"] == "control":
                    for field in ("selector", "trace_lines", "trace_sha256", "inact_rx_line"):
                        self.assertEqual(row[field], "")
                else:
                    self.assertEqual((row["slot_plus4"], row["slot_plus8"], row["selector"]),
                                     ("0x44", "0", "0"))
                    self.assertLess(int(row["audio_event_line"]), int(row["slot_line"]))
                if row["mp4_bytes"] == "0":
                    self.assertEqual((row["first_cluster"], row["audio_state"]), ("0", "6"))
                    for field in ("mp4_sha256", "video_stsz", "audio_stsz", "inact_send_line"):
                        self.assertEqual(row[field], "")
                else:
                    self.assertEqual((row["video_stsz"], row["audio_stsz"]), (row["n"], row["eos_end"]))
                    self.assertEqual(row["audio_state"], "0")
