"""Synthetic, fixed-size guest windows for the 24p display experiment."""

import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from project_paths import PROJECT_ROOT
from tools.research import _qemu_vph_cadence as cadence
from tools.research import qemu_gop_capture as capture


def windows(stage):
    movie = stage == "record"
    rate = 3 if movie else 0
    data = {k: bytearray(size) for k, (_, size) in cadence.WINDOWS.items()}
    for key in ("current", "requested"):
        struct.pack_into("<I", data[key], 0, 0x1F if movie else 3)
    struct.pack_into("<I", data["output"], 0, 6 if movie else 4)
    struct.pack_into(
        "<I", data["clock"], 0, {"before": 120, "record": 210, "end": 320}[stage]
    )
    for off in (0x14, 0x38):
        struct.pack_into("<I", data["clock"], off, rate)
    if stage == "end":
        data["manager"][0x25] = 23
        data["manager"][0x0F] = 9
        data["manager"][0x11] = 7
    if movie:
        data["manager"][0x25] = 8
    handle = {"before": 5, "record": 7, "end": 10}[stage]
    preview = (0xFFFFFF, 0x37, 0xAF) if movie else (handle, 0x37, 30)
    active = (handle, 0x39, 4) if movie else (0xFFFFFF, 0x39, 0xAF)
    struct.pack_into("<III", data["resources"], 0, *preview)
    struct.pack_into("<III", data["resources"], 0x120, *active)
    return data


class Cadence(unittest.TestCase):
    def setUp(self):
        work = PROJECT_ROOT / "artifacts/tests"
        work.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=work)))

    def take(self, folder, stage, changed=None):
        data = windows("record" if stage.startswith("record-") else stage)
        if changed:
            name, offset, value = changed
            data[name][offset] = value
        read = {va: data[k] for k, (va, _) in cadence.WINDOWS.items()}
        commands = []

        def qmp(op, **args):
            commands.append(op)
            if op == "query-status":
                return {"running": False}
            if op == "pmemsave":
                buf = read[args["val"]]
                self.assertEqual(len(buf), args["size"])
                Path(args["filename"]).write_bytes(buf)

        result = cadence.sample(qmp, folder, stage)
        self.assertEqual(commands[:2], ["stop", "query-status"])
        self.assertEqual(commands[-2:], ["query-status", "cont"])
        return result

    def test_24p_needs_a_real_movie_handle_and_both_return_paths(self):
        for i, change in enumerate(
            (
                None,
                ("before", "resources", 0, 4),
                ("record", "resources", 0x120, 5),
                ("record", "references", 8, 1),
                ("record", "manager", 0x25, 23),
                ("record", "clock", 0x38, 0),
                ("record", "requested", 0, 3),
                ("end", "clock", 0x44, 255),
                ("end", "output", 0, 6),
                ("end", "manager", 5, 1),
                ("end", "manager", 0x0F, 0),
                ("end", "manager", 0x11, 0),
                ("end", "manager", 0x25, 8),
                ("end", "references", 8, 1),
                ("end", "resources", 0, 7),
            )
        ):
            with self.subTest(change=change):
                folder = self.root / str(i)
                folder.mkdir()
                cuts = {}
                for stage in ("before", "record", "end"):
                    delta = None
                    if change and change[0] == stage:
                        delta = change[1:]
                    cuts[stage] = self.take(folder, stage, delta)
                result = cadence.cycle(folder, cuts, 5)
                self.assertEqual(result["complete"], change is None)

    def test_only_a_transient_release_can_be_followed_by_an_active_sample(self):
        gap = windows("record")
        struct.pack_into("<III", gap["resources"], 0x120, 0xFFFFFF, 0x39, 0xAF)
        pins = {}
        for stage in ("before", "record", "record-1", "end"):
            if stage != "record":
                pins[stage] = self.take(self.root, stage)
                continue
            struct.pack_into("<I", gap["clock"], 0, 204)
            cuts = {}
            for name, buf in gap.items():
                (self.root / f"vph-record-{name}.bin").write_bytes(buf)
                cuts[name] = cadence.sha256(buf)
            pins[stage] = cuts
        self.assertTrue(cadence.cycle(self.root, pins, 5)["complete"])
        self.assertFalse(cadence.cycle(self.root, pins, 4)["complete"])
        self.assertFalse(
            cadence.cycle(
                self.root,
                {key: value for key, value in pins.items() if key != "record-1"},
                5,
            )["complete"]
        )
        gap["manager"][6] = 1
        (self.root / "vph-record-manager.bin").write_bytes(gap["manager"])
        with self.assertRaisesRegex(ValueError, "Changed"):
            cadence.cycle(self.root, pins, 5)
        pins["record"]["manager"] = cadence.sha256(gap["manager"])
        self.assertFalse(cadence.cycle(self.root, pins, 5)["complete"])

    def test_record_observations_are_bounded_and_retain_every_attempt(self):
        with (
            patch.object(cadence.time, "sleep") as pause,
            patch.object(cadence, "sample", return_value={}),
            patch.object(cadence, "decode"),
            patch.object(cadence, "between_handles") as transient,
        ):
            for gap, expected in ((True, cadence.RECORD_STAGES), (False, ("record",))):
                pause.reset_mock()
                transient.return_value = gap
                cuts = {}
                cadence.observe_movie(Mock(), self.root, cuts)
                self.assertEqual(tuple(cuts), expected)
                self.assertEqual(pause.call_count, len(expected) - 1)

    def test_cut_integrity_and_resume_after_a_short_read(self):
        pins = self.take(self.root, "before")
        status = self.root / "vph-before-clock.bin"
        status.write_bytes(bytes(status.stat().st_size))
        with self.assertRaisesRegex(ValueError, "Changed"):
            cadence.decode(self.root, "before", pins)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.take(self.root, "before")

        def short(op, **args):
            if op == "query-status":
                return {"running": False}
            if op == "pmemsave":
                Path(args["filename"]).write_bytes(b"")

        cmd = Mock(side_effect=short)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            cadence.sample(cmd, self.root, "record")
        cmd.assert_called_with("cont")

    def test_one_pause_covers_two_independent_end_reads(self):
        data = windows("end")
        buffers = {va: data[k] for k, (va, _) in cadence.WINDOWS.items()}
        for mutate in (False, True):
            folder = self.root / str(int(mutate))
            folder.mkdir()
            commands, paths = [], []

            def qmp(op, change=mutate, log=commands, records=paths, **args):
                log.append(op)
                if op == "query-status":
                    return {"running": False}
                if op == "pmemsave":
                    buf = bytearray(buffers[args["val"]])
                    self.assertEqual(len(buf), args["size"])
                    if args["val"] == cadence.RESOURCE[0]:
                        if records and change:
                            buf[0x2C] ^= 3
                        records.append(args["filename"])
                    Path(args["filename"]).write_bytes(buf)
                return None

            if mutate:
                with self.assertRaisesRegex(ValueError, "changed while paused"):
                    cadence.paired_end(qmp, folder)
            else:
                image, display = cadence.paired_end(qmp, folder)
                self.assertEqual(image["resource"], display["resources"])
            self.assertEqual(len(set(paths)), 2)
            self.assertEqual(commands.count("stop"), 1)
            self.assertEqual(commands.count("cont"), 1)
            self.assertEqual(commands[-1], "cont")

    def test_preview_with_a_stale_vdf_reference_cannot_start_the_next_clip(self):
        session = Mock()
        session.screendump.side_effect = lambda name: (name, 12)
        result = {"menu": [], "vph_cadence": [], "thumbnail": {}}
        keys = []

        def command(op, **args):
            if op == "input-send-event":
                edge = args["events"][0]["data"]
                if edge["down"]:
                    keys.append(edge["key"]["data"])

        session.qmp.command.side_effect = command
        with (
            patch.object(capture.time, "sleep"),
            patch.object(
                capture,
                "digest",
                side_effect=lambda name: {
                    "page5": capture.HIGHLIGHT,
                    "page6": capture.SELECTION["4k24"],
                }.get(name, ""),
            ),
            patch.object(capture.thumb, "sample"),
            patch.object(capture.thumb, "resources"),
            patch.object(capture.thumb, "reacquired", return_value=True),
            patch.object(capture, "read_audio_cut"),
            patch.object(cadence, "sample"),
            patch.object(cadence, "paired_end", return_value=({}, {})),
            patch.object(cadence, "decode"),
            patch.object(cadence, "ready", return_value=True),
            patch.object(
                cadence,
                "cycle",
                return_value={"end": {"preview": [5, 0x37, 30]}, "complete": False},
            ),
        ):
            capture.observe(
                session,
                "4k24",
                23,
                28,
                result,
                audio_out=self.root,
                thumb_out=self.root,
                recordings=5,
            )
        self.assertEqual(result["missing_preview_before"], 2)
        self.assertEqual(keys.count("r"), 2)
        session.eject_sd.assert_called_once()
