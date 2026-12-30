"""Hermetic E2300047 checks. No camera, virtual machine or updater inputs."""
import csv
from pathlib import Path
import unittest

from project_paths import PROJECT_ROOT
from tools.research import libmpr_xavc_audio_window as window


class FixtureTests(unittest.TestCase):
    def test_require_the_extracted_libraries(self):
        with self.assertRaisesRegex(FileNotFoundError, "unpack_firmware"):
            window.replay(Path(__file__).with_suffix(".absent"))

    def test_distance_pairs_keep_all_records_fixed(self):
        cases = {case.name: case for case in window.CASES}
        for prefix in ("distance", "wrap"):
            a, b = cases[prefix + "_80"], cases[prefix + "_81"]
            self.assertEqual((a.writer - a.reader) % window.SLOTS, 80)
            self.assertEqual((b.writer - b.reader) % window.SLOTS, 81)
            self.assertEqual(a.writer, b.writer)
            self.assertEqual(window._records(a), window._records(b))

    def test_controls_change_only_the_specified_type_byte(self):
        cases = {case.name: case for case in window.CASES}
        original = window._records(cases["t4_indices"])
        self.assertEqual(len(original), 820 * 24)
        self.assertEqual(original[265 * 24:266 * 24], b"\x07" + bytes(23))
        self.assertEqual(original, window._records(cases["before_video_end"]))
        for name, slot in (("earlier_type_7", 195), ("last_type_7", 196)):
            altered = window._records(cases[name])
            changes = [(i, a, b) for i, (a, b) in enumerate(zip(original, altered, strict=True)) if a != b]
            self.assertEqual(changes, [(24 * slot, 5, 7)])

    def test_require_the_observed_byte_at_the_last_visible_slot(self):
        ring = 0x10000
        raw = window._records(window.Case("t4", 116, 265))
        good = [(ring + 196 * 24, 1, 5)]
        self.assertEqual(window._check_read(good, ring, raw, 196, window.DEFER, 80), 5)
        for bad in ([], good * 2, [(ring + 195 * 24, 1, 5)], [(ring + 196 * 24, 4, 5)],
                    [(ring + 196 * 24, 1, 7)], [(ring + 265 * 24, 1, 7)]):
            with self.subTest(reads=bad), self.assertRaisesRegex(ValueError, "terminal audio read"):
                window._check_read(bad, ring, raw, 196, window.DEFER, 80)
        with self.assertRaisesRegex(ValueError, "audio decision"):
            window._check_read(good, ring, raw, 196, window.NEXT_CHECK, 80)
        self.assertIsNone(window._check_read([], ring, raw, None, window.DEFER, 0))
        self.assertIsNone(window._check_read([], ring, raw, None, window.NEXT_CHECK, 80))


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = PROJECT_ROOT / "docs/evidence/manifests"
        with (folder / "2300047-xavc-gate.csv").open(encoding="ascii", newline="") as stream:
            cls.runs = {r["run"]: r for r in csv.DictReader(stream)}
        with (folder / "2300047-xavc-probes.tsv").open(encoding="ascii", newline="") as stream:
            cls.sites = list(csv.DictReader(stream, delimiter="\t"))

    def test_profiles_account_for_every_instruction_probe(self):
        self.assertEqual(set(self.runs), {"short", "long", "watch", "pilot"})
        self.assertEqual(len({s["site"] for s in self.sites}), len(self.sites))
        self.assertEqual(len({(s["module"], s["va"]) for s in self.sites}), len(self.sites))
        for name, run in self.runs.items():
            with self.subTest(run=name):
                profile = run["profile"]
                active = [s for s in self.sites if s[profile] != "-"]
                self.assertEqual(active, [s for s in self.sites if s[name] != "-"])
                self.assertEqual(sorted(int(s[profile].split()[0]) for s in active),
                                 list(range(1, len(active) + 1)))
                self.assertLessEqual(len(active), 64)
                self.assertLessEqual(sum(len(s[profile].split()) - 1 for s in active), 64)
                self.assertEqual(sum(int(s[name]) for s in active), int(run["probe_lines"]))
                self.assertEqual(int(run["mem_lines"]), 790 if name == "watch" else 0)

    def test_reader_updates_and_terminal_decisions(self):
        for name, row in self.runs.items():
            hits = {s["site"]: int(s[name]) for s in self.sites if s[name] != "-"}
            with self.subTest(run=name):
                reader, writer = int(row["reader_at_final_check"]), int(row["writer"])
                visible = min(writer - reader, window.LIMIT)
                self.assertEqual(int(row["visible"]), visible)
                self.assertEqual(int(row["last_visible"]), reader + visible)
                self.assertEqual(writer, int(row["audio_units"]) + 1)
                self.assertEqual(hits["write_info"], writer)
                for track, site in (("video", "v_store"), ("audio", "a_store")):
                    total = sum(map(int, row[track + "_steps"].split()))
                    self.assertEqual(total, hits[site])
                    self.assertEqual(total, int(row["final_" + track + "_read"]))
                if name == "pilot":
                    self.assertEqual((row["terminal_checks"], row["last_type"]), ("", ""))
                    self.assertNotIn("last_test", hits)
                else:
                    self.assertEqual(hits["last_test"], int(row["terminal_checks"]))
                    self.assertEqual(hits["last_test"], hits["grant"] + hits["defer"])
                    self.assertEqual(hits["v_end"], hits["last_test"])
                    self.assertEqual(int(row["last_type"]), 7 if reader + visible == writer else 5)

    def test_close_and_postprocess_are_distinct_observations(self):
        events = ("moov", "close_return", "fea_dispatch", "mpr_send", "obj_send",
                  "enc_postproc", "timing_final", "inact")
        for name in ("short", "pilot", "watch"):
            row = self.runs[name]
            lines = [int(row[event + "_line"]) for event in events]
            self.assertEqual(lines, sorted(set(lines)))
            self.assertGreater(lines[0], int(row["last_audio_store_line"]))
            self.assertEqual(row["writer"], row["final_audio_read"])
            self.assertEqual(int(row["pcm_frames"]), int(row["audio_units"]) * 1440)
            self.assertGreater(int(row["mp4_bytes"]), 0)
        row = self.runs["long"]
        self.assertEqual((row["terminal_checks"], row["mp4_bytes"]), ("183", "0"))
        self.assertEqual((row["final_audio_read"], row["writer"]), ("116", "264"))
        self.assertTrue(all(row[event + "_line"] == "" for event in events))
        self.assertEqual((row["pcm_frames"], row["mp4_sha256"]), ("", ""))
        self.assertLess(int(row["last_audio_store_line"]), int(row["marker_line"]))
        self.assertLess(int(row["marker_line"]), int(row["first_test_line"]))
        self.assertLess(int(row["last_test_line"]), int(row["last_defer_line"]))
