"""Fixture-only tests for the menu route and closed-card observation."""

import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from project_paths import PROJECT_ROOT
from tools.research import qemu_gop_capture as capture


class GopCapture(unittest.TestCase):
    def setUp(self):
        work = PROJECT_ROOT / "artifacts/tests"
        work.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=work)))

    def test_wrong_profile_or_two_clocks_are_rejected_before_launch(self):
        fixed = [
            "--updater",
            "fw",
            "--data-dir",
            "data",
            "--qemu-dir",
            "q",
            "--out",
            "private",
            "--system-sha256",
            "0" * 64,
            "--mode",
        ]
        for args in (
            ["hd", "--uhd-clock"],
            ["4k24", "--uhd-clock"],
            ["4k30", "--hd-clock"],
            ["hd", "--hd-clock", "--uhd-clock"],
            ["4k30", "--hold", "50"],
        ):
            with self.subTest(args=args), patch.object(capture, "acquire") as run:
                with patch("sys.stderr"), self.assertRaises(SystemExit) as result:
                    capture.main(fixed + args)
                self.assertEqual(result.exception.code, 2)
                run.assert_not_called()
        with (
            patch.object(capture, "acquire") as run,
            patch.object(capture.signal, "alarm", create=True),
            patch.object(capture.signal, "SIGALRM", 1, create=True),
            patch.object(capture.signal, "signal"),
        ):
            capture.main(fixed + ["4k30", "--uhd-clock", "--hold", "50"])
            args = run.call_args.args[0]
            self.assertTrue(args.uhd_clock)
            self.assertFalse(args.hd_clock)
            self.assertEqual(args.hold, 50)

    def test_native_key_routes_share_the_highlight(self):
        hd, p24, p30 = [capture.sequence(mode) for mode in ("hd", "4k24", "4k30")]
        self.assertEqual(hd, ["m2", "urd2", "dd1", "c1", "u1", "m4"])
        self.assertEqual(p24, hd[:5] + ["c4"])
        self.assertEqual(p30, p24 + ["d1", "c2", "uuu1", "c4"])
        with self.assertRaises(ValueError):
            capture.sequence("custom")

    def test_a_wrong_selection_cannot_start_recording(self):
        session = Mock()
        session.screendump.side_effect = lambda name: (name, 12)
        result = {"menu": []}
        with (
            patch.object(capture.time, "sleep"),
            patch.object(capture, "digest") as digest,
        ):
            digest.side_effect = lambda name: (
                capture.HIGHLIGHT if name == "page5" else "unexpected"
            )
            with self.assertRaisesRegex(ValueError, "page6"):
                capture.observe(session, "4k24", 15, 28, result)
        edges = [
            c.kwargs["events"][0]["data"] for c in session.qmp.command.call_args_list
        ]
        self.assertNotIn("r", [e["key"]["data"] for e in edges])
        self.assertEqual([e["down"] for e in edges], [True, False] * (len(edges) // 2))
        session.eject_sd.assert_not_called()

    def test_only_the_requested_qmp_session_gets_iif1(self):
        params = {
            "run_dir": self.root,
            "sd_image": self.root / "media",
            "sd_sha256": "0" * 64,
            "qmp_sock": self.root / "qmp",
            "ser_sock": self.root / "ser",
            "data_dir": self.root,
        }
        with patch.dict(capture.os.environ, {"F01_IIF1_MODEL": "1"}, clear=True):
            normal = capture.flow.build_wbi_env(**params)
            special = capture.flow.build_wbi_env(
                **params, extra_env={"F01_IIF1_MODEL": "1"}
            )
        self.assertNotIn("iif1-model", normal["QEMU_EXTRA"])
        self.assertIn(f"-qmp unix:{params['qmp_sock']}", normal["QEMU_EXTRA"])
        self.assertEqual(
            special["QEMU_EXTRA"],
            normal["QEMU_EXTRA"] + " -net none -global cxd90045-campig.iif1-model=on",
        )

    def test_uhd_requires_the_board_and_the_single_imola_clock(self):
        node = {"type": "child<cxd90045-imola>", "name": "device[78]"}
        cmd = Mock(side_effect=[True, [{"type": "child<other>"}, node], True])
        capture.verify_clock(cmd, True)
        cmd.assert_called_with(
            "qom-get",
            path="/machine/unattached/device[78]",
            property="movie-4k30-clock",
        )
        for replies in (
            [False],
            [True, []],
            [True, [node, node]],
            [True, [node], False],
        ):
            with self.subTest(replies=replies), self.assertRaises(ValueError):
                capture.verify_clock(Mock(side_effect=replies), True)
        hd = Mock(return_value=True)
        capture.verify_clock(hd, False)
        hd.assert_called_once_with(
            "qom-get", path="/machine", property="movie-60p-clock"
        )

    def test_no_export_on_wrong_partition(self):
        with (
            patch.object(capture.flow, "_mbr_part1_offset", return_value=512),
            patch.object(capture.subprocess, "check_output") as listing,
        ):
            with self.assertRaisesRegex(ValueError, "partition"):
                capture.export(self.root / "sd", self.root)
            listing.assert_not_called()

    def test_empty_entry_differs_from_absence(self):
        listing = b"::/PRIVATE/M4ROOT/CLIP/C0001.MP4\n::/PRIVATE/M4ROOT/MEDIAPRO.XML\n"
        with (
            patch.object(capture.flow, "_mbr_part1_offset", return_value=4194304),
            patch.object(capture.subprocess, "check_output", return_value=listing),
            patch.object(capture.subprocess, "run") as copy,
        ):
            result = capture.export(self.root / "sd", self.root)
        self.assertEqual(copy.call_count, 2)
        self.assertEqual(
            result["CLIP/C0001.MP4"], {"size": 0, "sha256": capture.sha256(b"")}
        )
        self.assertIsNone(result["CLIP/C0001M01.XML"])
        self.assertFalse((self.root / "C0001M01.XML").exists())

    def test_rejects_an_existing_output_or_a_path_outside_the_private_tree(self):
        for path in (PROJECT_ROOT / "artifacts/analysis", self.root / "not-analysis"):
            with self.assertRaisesRegex(ValueError, "artifacts/analysis"):
                capture.ensure_ready(self.root, self.root, self.root, path, "0" * 64)

    def test_a_ring_address_is_never_taken_from_an_unverified_pointer(self):
        def qmp(command, **kwargs):
            if command == "query-status":
                return {"running": False}
            if command == "pmemsave":
                self.assertEqual((kwargs["val"], kwargs["size"]), (0x040D769C, 0x220))
                data = bytearray(0x220)
                data[0x1A0:0x1AC] = struct.pack("<III", 0x1000, 0x2000, 0x3000)
                Path(kwargs["filename"]).write_bytes(data)

        session = Mock()
        session.qmp.command.side_effect = qmp
        with self.assertRaisesRegex(ValueError, "bounds"):
            capture.read_audio_cut(session, self.root)
        self.assertEqual(session.qmp.command.call_args.args[0], "cont")
        self.assertFalse((self.root / "ring.bin").exists())
