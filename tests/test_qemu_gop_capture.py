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
            ["hd", "--wait-encoder"],
            ["hd", "--zoom-nr-interior-start"],
            [
                "4k30",
                "--uhd-clock",
                "--zoom-nr-release",
                "off",
                "--zoom-nr-interior-start",
            ],
            ["hd", "--cold-channel", "on", "--hd-clock", "--gop-fidelity"],
            [
                "hd",
                "--cold-channel",
                "off",
                "--hd-clock",
                "--thumbnail",
                "box8",
                "--second",
                "on",
            ],
            ["hd", "--imola-static-luma", "--hd-clock"],
            ["4k30", "--imola-static-luma", "--gop-fidelity"],
            ["hd", "--uhd-clock"],
            ["4k24", "--uhd-clock"],
            ["4k30", "--hd-clock"],
            ["hd", "--hd-clock", "--uhd-clock"],
            ["4k30", "--hold", "50"],
            ["hd", "--field-clock", "odd"],
            ["hd", "--hd-clock", "--vph-cadence"],
            ["4k24", "--vph-cadence"],
            ["4k30", "--uhd-clock", "--vph-cadence"],
            ["4k24", "--thumbnail", "point"],
            ["4k24", "--second", "on", "--field-clock", "even"],
            ["4k30", "--thumbnail", "box8", "--second", "off"],
            ["hd", "--recordings", "5"],
            [
                "hd",
                "--hd-clock",
                "--thumbnail",
                "box8",
                "--second",
                "off",
                "--recordings",
                "3",
            ],
            [
                "4k24",
                "--field-clock",
                "even",
                "--thumbnail",
                "box8",
                "--second",
                "on",
                "--recordings",
                "5",
            ],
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
            self.assertFalse(args.vph_cadence)
            self.assertFalse(args.wait_encoder)
            for mode in ("4k24", "4k24-100"):
                capture.main(
                    fixed
                    + [
                        mode,
                        "--field-clock",
                        "even",
                        "--wait-encoder",
                        "--vph-cadence",
                        "--thumbnail",
                        "box8",
                        "--second",
                        "on",
                        "--recordings",
                        "5",
                    ]
                )
                args = run.call_args.args[0]
                self.assertTrue(args.vph_cadence)
                self.assertTrue(args.wait_encoder)
                self.assertEqual(args.recordings, 5)

    def test_native_key_routes_share_the_highlight(self):
        hd, p24, p30 = [capture.sequence(mode) for mode in ("hd", "4k24", "4k30")]
        self.assertEqual(hd, ["m2", "urd2", "dd1", "c1", "u1", "m4"])
        self.assertEqual(p24, hd[:5] + ["c4"])
        self.assertEqual(p30, p24 + ["d1", "c2", "uuu1", "c4"])
        self.assertEqual(
            capture.sequence("4k24-100"), p24 + ["d1", "c2", "u1", "c4", "u2"]
        )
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
            area = capture.flow.build_wbi_env(
                **params, extra_env={"F01_IIF1_MODEL": "1", "F01_VFX_BOX8": "1"}
            )
            mono = capture.flow.build_wbi_env(
                **params, extra_env={"F01_IIF1_MODEL": "1", "F01_STATIC_LUMA": "1"}
            )
            unselected = capture.flow.build_wbi_env(
                **params, extra_env={"F01_STATIC_LUMA": "1"}
            )
        self.assertNotIn("imola-static-luma", unselected["QEMU_EXTRA"])
        self.assertEqual(
            mono["QEMU_EXTRA"],
            special["QEMU_EXTRA"] + " -M ccnr-movie-stripes=on -M imola-static-luma=on",
        )
        self.assertEqual(
            area["QEMU_EXTRA"],
            special["QEMU_EXTRA"] + " -global cxd90045-aif.vfx-box8=on",
        )
        self.assertNotIn("iif1-model", normal["QEMU_EXTRA"])
        self.assertIn(f"-qmp unix:{params['qmp_sock']}", normal["QEMU_EXTRA"])
        self.assertEqual(
            special["QEMU_EXTRA"],
            normal["QEMU_EXTRA"] + " -net none -global cxd90045-campig.iif1-model=on",
        )
        field = {"F01_IIF1_MODEL": "1", "F01_SYSV_FIELD": "odd"}
        option = {"F01_VPH_24P_CADENCE": "1"}
        with patch.dict(capture.os.environ, option, clear=True):
            original = capture.flow.build_wbi_env(**params, extra_env=field)
            enabled = capture.flow.build_wbi_env(**params, extra_env=field | option)
            unrelated = capture.flow.build_wbi_env(**params, extra_env=option)
        self.assertNotIn("movie-24p-cadence", original["QEMU_EXTRA"])
        self.assertNotIn("movie-24p-cadence", unrelated["QEMU_EXTRA"])
        policy = {"F01_IIF1_MODEL": "1", "F01_MOVIE_RESTART": "1", "GOP_FIDELITY": "1"}
        with patch.dict(capture.os.environ, {"F01_COLD_CHANNEL": "on"}, clear=True):
            ordinary = capture.flow.build_wbi_env(**params, extra_env=policy)
            self.assertNotIn("cold-channel", ordinary["QEMU_EXTRA"])
            for mode in ("on", "off"):
                selected = capture.flow.build_wbi_env(
                    **params, extra_env=policy | {"F01_COLD_CHANNEL": mode}
                )
                self.assertEqual(
                    selected["QEMU_EXTRA"],
                    ordinary["QEMU_EXTRA"]
                    + f" -global cxd90045-imola.cold-channel={mode}",
                )
            with self.assertRaisesRegex(ValueError, "Cold channel"):
                capture.flow.build_wbi_env(
                    **params, extra_env=policy | {"F01_COLD_CHANNEL": "yes"}
                )
        self.assertEqual(
            enabled["QEMU_EXTRA"],
            original["QEMU_EXTRA"] + " -global cxd90014-vph.movie-24p-cadence=on",
        )

    def progress_reader(self, samples):
        batches = iter(samples)
        cuts = []

        def qmp(name, **args):
            if name == "stop":
                cuts.append(
                    dict(
                        zip(
                            (0x0419B50C, 0x040D6B94, 0x0412D74C),
                            next(batches),
                            strict=True,
                        )
                    )
                )
            elif name == "pmemsave":
                self.assertEqual(args["size"], 4)
                dest = Path(args["filename"])
                self.assertEqual(dest.parent, self.root)
                dest.write_bytes(struct.pack("<I", cuts[-1].pop(args["val"])))
            elif name == "query-status":
                return {"running": False}
            else:
                self.assertEqual(name, "cont")

        return Mock(side_effect=qmp)

    def test_stop_waits_for_two_consecutive_active_and_advancing_cuts(self):
        cuts = [
            (0, 0, 30),
            (8, 5, 0),
            (8, 5, 4),
            (8, 5, 4),
            (8, 5, 1),
            (8, 6, 2),
            (8, 5, 3),
            (0, 5, 4),
            (8, 5, 5),
            (8, 5, 6),
        ]
        cmd = self.progress_reader(cuts)
        with patch.object(capture.time, "sleep") as pause:
            samples = capture.video_progress(cmd, self.root)
        self.assertEqual(pause.call_count, len(cuts) - 1)
        self.assertEqual(
            [tuple(row[k] for k in ("encoder", "state", "input")) for row in samples],
            cuts,
        )
        self.assertEqual(len(list(self.root.glob("progress-*.bin"))), 3 * len(cuts))
        self.assertEqual(
            [c.args[0] for c in cmd.call_args_list],
            [
                "stop",
                "query-status",
                "pmemsave",
                "pmemsave",
                "pmemsave",
                "query-status",
                "cont",
            ]
            * len(cuts),
        )

    def test_stalled_encoder_and_stale_file_keep_evidence_and_resume(self):
        cmd = self.progress_reader([(8, 5, 8)] * 32)
        with (
            patch.object(capture.time, "sleep") as pause,
            self.assertRaisesRegex(ValueError, "31 cuts"),
        ):
            capture.video_progress(cmd, self.root)
        self.assertEqual(pause.call_count, 30)
        self.assertEqual(cmd.call_args.args, ("cont",))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            capture.video_progress(cmd, self.root)
        self.assertEqual(cmd.call_args.args, ("cont",))
        self.assertEqual(
            (self.root / "progress-30-input.bin").read_bytes(), struct.pack("<I", 8)
        )

    def test_progress_cut_rejects_bad_size_and_crossing_resume(self):
        for index, bad in enumerate(("short", "running", "missing")):
            folder = self.root / str(index)
            folder.mkdir()
            status = iter((False, bad == "running"))

            def sample(name, *, bad=bad, status=status, **args):
                if name == "query-status":
                    return {"running": next(status)}
                if name == "pmemsave" and bad != "missing":
                    Path(args["filename"]).write_bytes(
                        bytes(3 if bad == "short" else 4)
                    )

            cmd = Mock(side_effect=sample)
            with (
                self.subTest(bad=bad),
                self.assertRaisesRegex(ValueError, "progress cut|crossed"),
            ):
                capture.video_progress(cmd, folder)
            self.assertEqual(cmd.call_args.args, ("cont",))

    def test_qom_options_require_boolean_true(self):
        opts = {"ccnr-movie-stripes": True, "imola-static-luma": True}

        def qom(name, **args):
            self.assertEqual((name, args["path"]), ("qom-get", "/machine"))
            return opts[args["property"]]

        capture.verify_luma_policy(qom)
        for key in opts:
            for value in (1, "on", False):
                opts[key] = value
                with self.assertRaisesRegex(ValueError, key):
                    capture.verify_luma_policy(qom)
            opts[key] = True

    def test_luma_plane_length_pause_and_no_overwrite(self):
        calls = []

        def qmp(name, **args):
            calls.append(name)
            if name == "query-status":
                return {"running": False}
            if name == "pmemsave":
                self.assertEqual(args["val"], 0x27000000)
                Path(args["filename"]).write_bytes(b"\x80" * args["size"])

        for mode, size in (("hd", 1920 * 1080), ("4k24", 3840 * 2160)):
            folder = self.root / mode
            folder.mkdir()
            result = capture.read_luma_cut(qmp, folder, mode)
            self.assertEqual(
                calls[-5:], ["stop", "query-status", "pmemsave", "query-status", "cont"]
            )
            self.assertEqual(
                result, {"size": size, "sha256": capture.sha256(b"\x80" * size)}
            )
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                capture.read_luma_cut(qmp, folder, mode)

    def test_truncated_luma_releases_the_pause(self):
        calls = []

        def qmp(name, **args):
            calls.append(name)
            if name == "pmemsave":
                Path(args["filename"]).write_bytes(b"short")
            return {"running": False}

        with self.assertRaisesRegex(ValueError, "Incomplete"):
            capture.read_luma_cut(qmp, self.root, "hd")
        self.assertEqual(calls[-1], "cont")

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

    def test_cold_channel_requires_an_explicit_matching_boolean(self):
        nodes = [{"type": "child<cxd90045-imola>", "name": "device[39]"}]
        for mode, value in (("on", True), ("off", False)):
            cmd = Mock(side_effect=[True, nodes, True, value])
            capture.verify_clock(cmd, False, second="on", cold=mode)
            cmd.assert_called_with(
                "qom-get",
                path="/machine/unattached/device[39]",
                property="cold-channel",
            )
            for wrong in (not value, int(value), mode, None):
                with self.assertRaisesRegex(ValueError, "cold channel"):
                    capture.verify_clock(
                        Mock(side_effect=[True, nodes, True, wrong]),
                        False,
                        second="on",
                        cold=mode,
                    )

    def test_field_and_restart_properties_are_independent(self):
        nodes = [{"type": "child<cxd90045-imola>", "name": "device[39]"}]
        cmd = Mock(side_effect=[True, nodes, True, False, 2])
        capture.verify_clock(cmd, False, "odd", "off")
        cmd.assert_called_with(
            "qom-get", path="/machine/peripheral/vph", property="sysv-field-phase"
        )
        for result in (
            [True, nodes, True, True, 2],
            [True, nodes, True, False, True],
            [True, nodes, True, False, 1],
            [True, nodes, False],
        ):
            with self.assertRaises(ValueError):
                capture.verify_clock(Mock(side_effect=result), False, "odd", "off")

    def test_cadence_checks_the_qom_boolean_in_addition_to_the_field(self):
        nodes = [{"type": "child<cxd90045-imola>", "name": "device[39]"}]
        base = [True, nodes, True, True, 1]
        cmd = Mock(side_effect=base + [True])
        capture.verify_clock(cmd, False, "even", "on", vph_cadence=True)
        cmd.assert_called_with(
            "qom-get", path="/machine/peripheral/vph", property="movie-24p-cadence"
        )
        for reply in (False, 1, None):
            with self.subTest(reply=reply), self.assertRaisesRegex(ValueError, "VPH"):
                capture.verify_clock(
                    Mock(side_effect=base + [reply]),
                    False,
                    "even",
                    "on",
                    vph_cadence=True,
                )

    def test_second_report_split_checks_channel_and_complete_format_before_writing(
        self,
    ):
        from tests.test_qemu_codec_timeline import lines, report
        from tools.research import _qemu_codec_timeline as audit

        full = self.root / "all.jsonl"
        a = report(audit.UHD24, 24, True)
        a[0]["ch"] = 1
        b = report(audit.UHD24, 36, True)
        b[0]["ch"] = 2
        other = report(audit.UHD24_HIGH, 36, True)
        other[0]["ch"] = 2
        unknown = report(audit.UHD24, 36, True)
        unknown[0]["ch"] = 4
        for rows in (a, a + b[:2], a + unknown, a + other, b + a):
            full.write_bytes(lines(rows))
            with self.assertRaises(ValueError):
                capture.split_sessions(full, self.root)
            self.assertFalse((self.root / "C0001.jsonl").exists())
        raw = lines(a + b)
        full.write_bytes(raw)
        pins = capture.split_sessions(full, self.root)
        files = [self.root / name for name in ("C0001.jsonl", "C0002.jsonl")]
        self.assertEqual(pins, [capture.digest(f) for f in files])
        self.assertEqual(b"".join(f.read_bytes() for f in files), raw)
        self.assertEqual(full.read_bytes(), raw)
        reused = self.root / "cold"
        reused.mkdir()
        b[0]["ch"] = 1
        full.write_bytes(lines(a + b))
        capture.split_sessions(full, reused)
        self.assertEqual((reused / "C0002.jsonl").read_bytes(), lines(b))

    def test_only_the_requested_cold_allocator_can_reuse_zero(self):
        from tests.test_qemu_codec_timeline import lines, report
        from tools.research import _qemu_codec_timeline as audit

        full = self.root / "all.jsonl"

        def records(indices):
            rows = []
            for index in indices:
                segment = report(audit.HD, 30, True)
                segment[0]["ch"] = index
                rows.extend(segment)
            return lines(rows)

        for policy, channels in (
            (None, [0, 0]),
            ("off", [0, 0]),
            ("off", [1, 1]),
            ("on", [1, 2]),
            ("on", [0, 1]),
            ("on", [False, 0]),
            ("on", [0, 0, 0, 0, 1]),
            ("unknown", [1, 2]),
        ):
            full.write_bytes(records(channels))
            with (
                self.subTest(policy=policy, channels=channels),
                self.assertRaises(ValueError),
            ):
                capture.split_sessions(full, self.root, len(channels), cold=policy)
            self.assertFalse((self.root / "C0001.jsonl").exists())
        raw = records([0] * 5)
        full.write_bytes(raw)
        capture.split_sessions(full, self.root, 5, cold="on")
        self.assertEqual(
            b"".join((self.root / f"C{i:04d}.jsonl").read_bytes() for i in range(1, 6)),
            raw,
        )

    def test_five_recordings_wrap_after_the_three_data_slots(self):
        from tests.test_qemu_codec_timeline import lines, report
        from tools.research import _qemu_codec_timeline as audit

        source = self.root / "all.jsonl"
        rows = []
        for ch in (1, 2, 3, 1, 2):
            part = report(audit.UHD, 45, True)
            part[0]["ch"] = ch
            rows.extend(part)
        for invalid in (4, 0, True):
            rows[9]["ch"] = invalid
            source.write_bytes(lines(rows))
            with self.assertRaisesRegex(ValueError, "channel"):
                capture.split_sessions(source, self.root, 5)
        rows[9]["ch"] = 1
        source.write_bytes(lines(rows))
        capture.split_sessions(source, self.root, 5)
        self.assertEqual(
            b"".join((self.root / f"C{i:04d}.jsonl").read_bytes() for i in range(1, 6)),
            source.read_bytes(),
        )
        self.assertEqual(capture.media_files(5)[2], "THMBNL/C0005T01.JPG")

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
