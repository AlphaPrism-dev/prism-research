"""Hermetic checks for the E3000003 QMP recorder. No guest or real input files."""
from hashlib import sha256
import io
import signal
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.research import spica_qemu_capture as capture


class Qmp:
    def __init__(self):
        self.calls = []

    def command(self, name, **args):
        self.calls.append(name)
        if name == "pmemsave":
            Path(args["filename"]).write_bytes(bytes(args["size"]))
        elif name == "query-status":
            return {"running": False}


class MovieCapture(unittest.TestCase):
    def test_frame_pacing_rejects_timeout_or_reverse_and_accepts_wrap(self):
        def counter(*values):
            seq = iter(values)

            def read(address, size):
                self.assertEqual((address, size), (0x0435184C, 4))
                return struct.pack("<I", next(seq))

            return read

        with patch.object(capture.time, "sleep") as delay:
            capture.pace(counter(0xFFFFFFFE, 1, 3), 5, 5)
            self.assertEqual(delay.call_count, 2)
            with self.assertRaisesRegex(ValueError, "reversed"):
                capture.pace(counter(100, 99), 5, 5)
            with patch.object(capture.time, "monotonic", side_effect=[100, 104, 105]):
                with self.assertRaisesRegex(TimeoutError, "Only 4 of 5"):
                    capture.pace(counter(98, 102), 5, 5)

    @unittest.skipUnless(hasattr(signal, "SIGALRM"), "POSIX capture lock")
    def test_refuse_a_second_capture_before_allocating_an_output(self):
        import fcntl
        folder = capture.PROJECT_ROOT / "artifacts/tests"
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp, patch.object(capture, "PROJECT_ROOT", Path(temp)):
            work = Path(temp) / "artifacts/analysis"
            work.mkdir(parents=True)
            args = ["--updater", temp, "--qemu-dir", temp, "--data-dir", temp, "--out", str(work / "run"),
                    "--mode", "4k24", "--profile", "flow"]
            with (work / ".spica-wbi.lock").open("a") as busy, patch.object(capture, "capture") as start:
                fcntl.flock(busy, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with patch("sys.stderr", new_callable=io.StringIO) as stderr, self.assertRaises(SystemExit) as exc:
                    capture.main(args)
                self.assertEqual(exc.exception.code, 2)
                self.assertIn("Another SPICA capture", stderr.getvalue())
                start.assert_not_called()
                self.assertFalse((work / "run").exists())

    def test_select_and_cancel_have_one_key_difference(self):
        for profile in capture.PROFILES:
            cancel = capture.sequence("hd", profile)
            select = capture.sequence("4k24", profile)
            self.assertEqual(len(cancel), len(select))
            self.assertEqual([(a, b) for a, b in zip(cancel, select) if a != b], [("m4", "c4")])
            self.assertEqual(capture.sequence("4k30", profile)[6:10], ["d1", "c2", "uuu1", "c4"])
            self.assertEqual(select[-4:], ["v12", "3", "2", "v3"])
            self.assertEqual(len(capture.sites(profile)), capture.PROFILES[profile][1])

    def test_zoom_controls_are_panel_events(self):
        for zoom in ("2x", "sweep"):
            hd = capture.sequence("hd", "flow", zoom)
            wide = capture.sequence("4k24", "flow", zoom)
            self.assertEqual(hd[:5] + hd[6:], wide[:5] + wide[6:])
            self.assertEqual(hd[6:10], ["rrrr2", "dc1", "dd1", "c2"])
        self.assertEqual(hd[-6:], ["v11", "c2", "in", "out", "c1", "v3"])
        self.assertEqual(hd[14:17], ["llllll0", "llllll1", "l1"])

    def test_require_the_zoom_page_before_navigating_the_submenu(self):
        for mode, selected in (("hd", 6), ("4k24", 6), ("4k30", 10)):
            self.assertEqual(set(capture.menu_checks(mode, "off")), {5, selected})
            for zoom in ("2x", "sweep"):
                groups = capture.sequence(mode, "tasks", zoom)
                expected = capture.menu_checks(mode, zoom)
                self.assertEqual(groups[selected], "rrrr2")
                self.assertEqual(expected[selected + 1], (capture.ZOOM_PAGE[1],))
                self.assertEqual(groups[selected + 1], "dc1")
                self.assertIn(selected + 3, expected)
                self.assertIn(selected + 4, expected)
                self.assertTrue(all(i <= groups.index("v11" if zoom == "sweep" else "v12")
                                    for i in expected))
                if zoom == "sweep":
                    self.assertIn(selected + 11, expected)
                    self.assertIn(selected + 12, expected)
                else:
                    self.assertEqual(expected[selected + 6], capture.ZOOM_2X)
                    self.assertEqual(len(set(capture.ZOOM_2X)), 2)
                    self.assertNotIn("f251968c45541ecc1640f9184bee45ae609762ec3372e0beb52b80c3dc39ee42",
                                     capture.ZOOM_2X)  # black x1.0 screen

    def test_refuse_non_ram_crossing_short_and_stale(self):
        base = capture.PROJECT_ROOT / "artifacts/tests"
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            path = Path(tmp) / "word"
            qmp = Qmp()
            for address, size in ((0xF3811320, 4), (0x04351E44, 4097), (0x04351E44, 4),
                                  (0x035C6000, 4096), (0x0434C401, 4), (0x001BF0C4, 8),
                                  (capture.BASES[0]+87998, 4), (0x04351E44, 0)):
                with self.assertRaises(ValueError):
                    capture.read_ram(qmp, path, address, size)
            path.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                capture.read_ram(qmp, path, 0x0435184C, 4)
            self.assertEqual(path.read_bytes(), b"keep")
            self.assertFalse(qmp.calls)
            path.unlink()
            self.assertEqual(capture.read_ram(qmp, path, 0x0435184C, 4), bytes(4))
            self.assertFalse(path.exists())
            qmp.command = lambda *a, **k: path.write_bytes(b"x")
            with self.assertRaisesRegex(ValueError, "Short"):
                capture.read_ram(qmp, path, 0x0435184C, 4)
            self.assertFalse(path.exists())

    def test_does_not_follow_guest_pointers(self):
        def read(pa, size):
            self.assertLess(pa, 0x04600000)
            # Even a record with the right lengths cannot move the sampling window.
            if pa == 0x04351E44:
                return bytes.fromhex("001381f3 c0570100 001391f3 c0570100")
            return bytes(size)

        self.assertEqual(capture.fields(read)["payloads"], [])

    def test_only_the_two_bounded_buffers_are_fingerprinted(self):
        requests = []

        def read(pa, size):
            self.assertIn((pa, size), capture.SAMPLES)
            if pa == 0x04351E44:
                return struct.pack("<4I", *capture.RECORD)
            data = bytearray(size)
            if pa == 0x0434C400:
                for off, value in zip((0x24, 0x5C), capture.BASES):
                    struct.pack_into("<I", data, off, value)
            if pa >= capture.BASES[0]:
                requests.append((pa, size))
            return bytes(data)

        self.assertEqual(capture.fields(read)["payloads"], [sha256(bytes(88000)).hexdigest()] * 2)
        self.assertEqual(requests, [(base+off, min(4096, 88000-off)) for base in capture.BASES
                                    for off in range(0, 88000, 4096)])

    def test_pause_cleanup(self):
        qmp = Qmp()
        with self.assertRaises(TimeoutError):
            with capture.paused(qmp):
                raise TimeoutError
        self.assertEqual(qmp.calls, ["stop", "query-status", "cont"])

    def test_shutdown_waits_for_the_second_stripe(self):
        first = b'{"id":"movie","regs":{"r1":"0x00000001"}}\n'
        second = b'{"id":"movie","regs":{"r1":"0x10000001"}}\n'
        ret = b'{"id":"splitpost"}\n'
        self.assertTrue(capture.complete_boundary(first + b'{"id":"singlepost"}\n', "flow", "hd"))
        for profile in ("flow", "ram", "late"):
            self.assertFalse(capture.complete_boundary(first + ret, profile, "4k24"))
            self.assertFalse(capture.complete_boundary(first + ret + second, profile, "4k30"))
            self.assertTrue(capture.complete_boundary(first + ret + second + ret, profile, "4k30"))
            self.assertFalse(capture.complete_boundary(first + ret + second + ret + first,
                                                       profile, "4k30"))

    def test_stripe_profile_waits_past_spica_for_apl(self):
        left = b'{"id":"movie","regs":{"r1":"0x00000001"}}\n'
        right = b'{"id":"movie","regs":{"r1":"0x10000001"}}\n'
        end = b'{"id":"end4"}\n'
        self.assertFalse(capture.complete_boundary(left + end, "stripe", "4k24"))
        self.assertFalse(capture.complete_boundary(left + right + b'{"id":"splitpost"}\n',
                                                   "stripe", "4k30"))
        self.assertTrue(capture.complete_boundary(left + right + end, "stripe", "4k24"))
        self.assertFalse(capture.complete_boundary(left + right + end + left, "stripe", "4k30"))
        start = b'{"id":"share","regs":{"lr":"0x63918dd7"}}\n'
        other = b'{"id":"share","regs":{"lr":"0x638fd84f"}}\n'
        self.assertFalse(capture.complete_boundary(left + right + end + start, "stripe", "4k30"))
        self.assertTrue(capture.complete_boundary(left + right + end + other, "stripe", "4k30"))
        self.assertFalse(capture.complete_boundary(left + b'{"id":"singlepost"}\n', "stripe", "hd"))
        self.assertTrue(capture.complete_boundary(left + b'{"id":"endHd"}\n', "stripe", "hd"))

    @patch.object(capture.time, "sleep", return_value=None)
    def test_shutdown_requires_a_return_after_the_last_job(self, delay):
        base = capture.PROJECT_ROOT / "artifacts/tests"
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            path = Path(tmp) / "trace.jsonl"
            original = b'{"id":"done"}\n{"id":"job"}\n{"id":"splitpost"}\n'
            path.write_bytes(original)
            qmp = Qmp()
            with self.assertRaises(TimeoutError):
                capture.finish_dispatch(qmp, path)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(delay.call_count, 24)

            def finish(_):
                with path.open("ab") as f:
                    f.write(b'{"id":"done"}\n')

            delay.side_effect = finish
            qmp = Qmp()
            capture.finish_dispatch(qmp, path)
            self.assertEqual(qmp.calls, ["stop", "query-status", "cont", "stop", "query-status"])
            self.assertTrue(path.read_bytes().startswith(original))
