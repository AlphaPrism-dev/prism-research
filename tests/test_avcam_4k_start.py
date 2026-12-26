"""E1300024 input guards, observation boundaries and published measurements."""
import csv
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.research import avcam_4k_capture as capture, avcam_4k_start as start


class ImageChecks(unittest.TestCase):
    def test_reject_input_before_creating_a_guest(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp, patch.object(start.uc, "Uc") as guest:
            path = Path(tmp) / "fixture"
            with self.assertRaisesRegex(FileNotFoundError, "tools.research.unpack_firmware"):
                start.replay(path)
            path.write_bytes(b"short")
            with self.assertRaisesRegex(ValueError, "16674456"):
                start.replay(path)
            with path.open("r+b") as output:
                output.truncate(start.stock.IMAGE_SIZE)
            with self.assertRaisesRegex(ValueError, "not the indexed av-cam"):
                start.replay(path)
            with patch.object(start.uc, "__version__", "unknown"), self.assertRaisesRegex(RuntimeError, "2.1.4"):
                start.replay(path)
            guest.assert_not_called()


class ObserverChecks(unittest.TestCase):
    def test_explicit_clock_and_field_identity(self):
        for name, value in (("off", 0), ("even", 1), ("odd", 2)):
            query = Mock(side_effect=(True, value))
            capture.verify_field(query, name)
            query.assert_called_with("qom-get", path="/machine/peripheral/vph",
                                     property="sysv-field-phase")
        for replies in ((False,), (True, 0), (True, True), (True, 2)):
            with self.assertRaises(ValueError):
                capture.verify_field(Mock(side_effect=replies), "even")

    def test_field_experiments_require_an_independent_binary_pin(self):
        base = ["24-60", "plain", "fw", "data", "qemu", "out"]
        for extra in (["--system-sha256", "0" * 64], ["--sysv-field", "odd"]):
            with patch.object(capture, "capture") as run, patch("sys.stderr"), self.assertRaises(SystemExit):
                capture.main(base + extra)
            run.assert_not_called()

    def test_held_out_operands_come_from_the_trace_ledger(self):
        path = capture.SITES.with_name("1300025-field-counter.csv")
        with path.open(encoding="ascii") as f:
            rows = {r["run"]: r for r in csv.DictReader(f)}
        self.assertEqual(len(start.FIELD_RUNS), 7)
        for name, (profile, rate, byte, flag, initial, target, number) in start.FIELD_RUNS.items():
            row = rows[name]
            with self.subTest(name=name):
                fields = ("current", "raw_pin", "add1", "add2", "transport",
                          "fifo_rate", "timecode", "top", "start", "planned", "tests")
                self.assertEqual((*profile[1:], rate, byte, flag, initial, target, number),
                                 tuple(int(row[key], 0) for key in fields))
                self.assertEqual(profile.pin + number * 2, target)
                self.assertEqual(int(row["matches"]), 1)
                self.assertEqual(row["requests"], row["dispatches"])
                self.assertEqual(row["pending"], "1" if rate == 30 else "0")

    def test_profile_covers_the_field_and_both_inputs(self):
        pcs, reads = capture.sites()
        self.assertEqual(len(set(pcs.values())), 64)
        self.assertEqual(pcs["committer"], 0x63C85156)
        self.assertEqual(pcs["commit"], start.COMMIT_CALL)
        self.assertEqual(pcs["setyc"], 0x63C3CE7C)
        self.assertEqual(pcs["storeaudio"], 0x63C3B8B0)
        self.assertIn("tcfield:sp+6:2", reads)
        self.assertIn("committer:r1:10", reads)
        self.assertIn("cmp:r0+0x24:8", reads)

    def test_missing_frame_wrong_pc_duplicate_hit_and_truncation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            path = Path(tmp) / "trace"
            pcs = {"vd": 0x639295A0}
            frame = dict(type="probe_hit", id="vd", va=hex(pcs["vd"]), hit=1)

            def read(*items):
                path.write_text("".join(json.dumps(item) + "\n" for item in items), encoding="ascii")
                return capture.trace_counts(path, pcs)

            self.assertEqual(read(frame), {"vd": 1})
            with self.assertRaisesRegex(ValueError, "No frame"):
                read()
            for item in (dict(frame, va="0x1"), dict(frame, type="other"), dict(frame, hit=2)):
                with self.assertRaisesRegex(ValueError, "Bad event"):
                    read(item)
            with self.assertRaisesRegex(ValueError, "Bad event"):
                read(frame, frame)
            with patch.object(capture, "MAX_EVENTS", 2), self.assertRaisesRegex(ValueError, "event limit"):
                read(frame, dict(frame, hit=2))
            path.write_text('{"type":', encoding="ascii")
            with self.assertRaises(json.JSONDecodeError):
                capture.trace_counts(path, pcs)

    def test_distinct_menu_identities_and_private_output(self):
        self.assertEqual(len({h for _, h in capture.MODES.values()}), 3)
        self.assertNotIn(capture.HIGHLIGHT, {h for _, h in capture.MODES.values()})
        with self.assertRaisesRegex(ValueError, "fresh artifacts"):
            capture.capture(SimpleNamespace(out=Path("outside")))


class Measurements(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with capture.SITES.with_suffix(".csv").open(encoding="ascii", newline="") as stream:
            cls.rows = list(csv.DictReader(stream))

    def test_no_host_placeholder_counted_as_a_clip(self):
        self.assertEqual(len({row["receipt_sha256"] for row in self.rows}), len(self.rows))
        for row in self.rows:
            with self.subTest(run=row["run"]):
                self.assertEqual(row["menu_sha256"], capture.MODES[row["mode"]][1])
                self.assertEqual(row["mtype_rc"] == "0", row["clip_entry"] == "1")
                self.assertEqual(bool(row["mp4_bytes"]), row["clip_entry"] == "1")
                if not row["trace_sha256"]:
                    self.assertFalse(row["requests"])
                    self.assertFalse(row["matches"])
        data = {row["run"]: row for row in self.rows}
        self.assertEqual((data["g3-30"]["stop_frames"], data["g3-30"]["clip_entry"]), ("75", "0"))
        self.assertEqual((data["g4b-30"]["stop_frames"], data["g4b-30"]["clip_entry"]), ("120", "0"))

    def test_replay_fixtures_come_from_distinct_measured_starts(self):
        data = {row["run"]: row for row in self.rows}
        for name, profile in start.PROFILES.items():
            row = data[name]
            with self.subTest(run=name):
                self.assertEqual(profile.current, int(row["current"], 16))
                self.assertEqual(profile.raw_pin, int(row["raw_pin"], 16))
                self.assertEqual((profile.add1, profile.add2), (int(row["add1"]), int(row["add2"])))
                self.assertEqual(profile.transport, int(row["transport"], 16))
                self.assertEqual(profile.pin, int(row["pin"], 16))
                self.assertEqual(int(row["transfer"], 16) - int(row["main"], 16),
                                 profile.transport - profile.pin)
                self.assertEqual(row["requested"], str(profile.movie))
                self.assertEqual((row["applied"], row["tcub_rate"], row["abcd"]), ("30", "30", "4"))
                self.assertEqual(row["commit_calls"], "0")
                self.assertEqual(row["main"], row["audio"])
                self.assertEqual(int(row["first"], 16), profile.pin + 2)
                self.assertEqual(int(row["last"], 16), profile.pin + 2 * int(row["judge_calls"]))
                self.assertLess(int(row["events"]), capture.MAX_EVENTS)
                if profile.movie == 24:
                    self.assertGreater(int(row["try_24"]), 0)
                    self.assertEqual((row["pending"], row["start"], row["main"]), ("1", "0xffffff", "0x0"))
                    self.assertEqual((row["matches"], row["requests"]), ("0", "0"))
                else:
                    self.assertEqual((row["pending"], row["matches"]), ("0", "1"))
                    self.assertEqual(row["last"], row["main"])
                    self.assertEqual((row["requests"], row["stop_frames"]), ("45", "45"))

    def test_no_plugin_controls_preserve_the_divergence(self):
        data = {row["run"]: row for row in self.rows}
        for mode in ("24", "30"):
            plain, traced = data["plain" + mode], data["p" + mode]
            self.assertEqual(plain["profile"], "plain")
            self.assertEqual(traced["profile"], "sysv")
            for key in ("qemu_sha256", "menu_sha256", "target_bps", "applied", "requested", "pending",
                        "count_after", "sa_count_after", "sa_bytes_after", "clip_entry"):
                with self.subTest(mode=mode, key=key):
                    self.assertTrue(plain[key])
                    self.assertEqual(plain[key], traced[key])
