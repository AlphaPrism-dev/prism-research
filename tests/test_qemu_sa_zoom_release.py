"""Hermetic fixtures for the optional E6400010 QMP movie observations."""

import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from project_paths import PROJECT_ROOT
from tools.research import _qemu_sa_zoom_release as zoom
from tools.research import qemu_gop_capture as capture


def make_windows(*, end=False, bank=0):
    data = {addr: bytes(size) for addr, size in zoom.WINDOWS.items()}
    for pa, (size, _) in zoom.PROGRAMS.items():
        data[pa] = bytes([pa >> 24]) * size
    data[zoom.START] = data[0x23FEA000][0x200:]
    data[zoom.DRIVER] = bytes(16) if end else struct.pack("<4I", 3, 3, 1, 9)
    data[zoom.SEQ] = struct.pack("<I", 0 if end else 5)
    data[zoom.ADF] = struct.pack("<I", 0 if end else 2)
    s = bytearray(512)
    struct.pack_into("<II", s, 0, 9, zoom.PRESET)
    struct.pack_into("<I", s, 0x194, 5)
    base, size = 0x3E842400, 0x10E000
    cursors = [base + 0x1000, base + 0x1800]
    if end:
        cursors[bank] += 0x2000
    struct.pack_into(
        "<15I",
        s,
        0x1C4,
        9,
        int(not end),
        bank ^ int(end),
        base,
        size,
        base,
        base,
        *cursors,
        base,
        size,
        base,
        base,
        3 if end else 0,
        0,
    )
    data[zoom.SHARE] = bytes(s)
    return data


class ReleaseCapture(unittest.TestCase):
    def setUp(self):
        work = PROJECT_ROOT / "artifacts/tests"
        work.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=work)))

    def fixture_pins(self):
        # Constructed data only. Production identities remain unchanged.
        data = make_windows()
        images = {pa: (len(data[pa]), zoom.sha256(data[pa])) for pa in zoom.PROGRAMS}
        self.enterContext(patch.object(zoom, "PROGRAMS", images))
        self.enterContext(
            patch.object(zoom, "PRESET_PIN", zoom.sha256(data[zoom.PRESET]))
        )
        self.enterContext(
            patch.object(zoom, "TABLE_PIN", zoom.sha256(data[zoom.TABLE][:64]))
        )

    def cut(self, n, data, stage):
        commands = []

        def qmp(command, **args):
            commands.append(command)
            if command == "query-status":
                return {"running": False}
            if command == "pmemsave":
                self.assertIn(args["val"], zoom.WINDOWS)
                self.assertEqual(args["size"], zoom.WINDOWS[args["val"]])
                with Path(args["filename"]).open("xb") as f:
                    f.write(data[args["val"]])
            return None

        try:
            return zoom.sample(qmp, self.root, n, stage)
        finally:
            self.assertEqual(commands[:2], ["stop", "query-status"])
            self.assertEqual(commands[-1], "cont")
            self.assertLessEqual(commands.count("pmemsave"), len(zoom.WINDOWS))
            self.assertLessEqual(
                set(commands), {"stop", "query-status", "pmemsave", "cont"}
            )

    def test_device_identity_and_explicit_boolean(self):
        dev = {"name": "device[30]", "type": "child<cxd90014-sa>"}
        ok = [[dev], 3, 0xF35C0000, True, True]
        cmd = Mock(side_effect=ok)
        zoom.verify_policy(cmd, "on")
        cmd.assert_called_with(
            "qom-get", path="/machine/unattached/device[30]", property="zoom-nr-release"
        )
        zoom.verify_policy(Mock(side_effect=ok[:-1] + [False]), "off")
        for answers in (
            [[]],
            [[dev], 2],
            [[dev, dev], 3, 3],
            [[dev], 3, 0xF34C0000],
            [*ok[:3], False],
            [*ok[:4], 1],
            [*ok[:4], False],
        ):
            with self.subTest(answers=answers), self.assertRaises(ValueError):
                zoom.verify_policy(Mock(side_effect=answers), "on")

    def test_clean_pairs_and_order(self):
        self.fixture_pins()
        samples = []
        for n in (1, 2):
            samples.append(self.cut(n, make_windows(bank=n - 1), "record"))
            samples.append(self.cut(n, make_windows(end=True, bank=n - 1), "end"))
        with self.assertRaises(ValueError):
            zoom.finish(self.root, "on", samples[::-1], 0, "0" * 64)
        with self.assertRaises(ValueError):
            zoom.finish(self.root, "on", samples[:-1], 0, "0" * 64)
        with self.assertRaises(ValueError):
            zoom.finish(self.root, "on", samples, 1, "0" * 64)
        result = zoom.finish(self.root, "on", samples, 0, "0" * 64)
        raw = (self.root / "capture.json").read_bytes()
        self.assertEqual(result["sha256"], zoom.sha256(raw))
        self.assertEqual(json.loads(raw)["samples"], samples)
        self.assertEqual([x["released"] for x in result["cycles"]], [True, True])
        with self.assertRaises(FileExistsError):
            zoom.finish(self.root, "on", samples, 0, "0" * 64)

    def test_no_success_from_fixtures_without_original_images(self):
        a = self.cut(1, make_windows(), "record")
        b = self.cut(1, make_windows(end=True), "end")
        report = zoom.finish(self.root, "off", [a, b], 0, "0" * 64)
        self.assertFalse(report["cycles"][0]["released"])
        self.assertFalse(report["cycles"][0]["record"]["loaded"])

    def test_reject_incomplete_or_reused_cut(self):
        data = make_windows()
        data[zoom.SHARE] = data[zoom.SHARE][:-1]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.cut(1, data, "record")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.cut(1, make_windows(), "record")

    def test_both_status_checks_are_required(self):
        for answers in (
            [{}, {"running": True}, {}],
            [{}, {"running": False}]
            + [{}] * len(zoom.WINDOWS)
            + [{"running": True}, {}],
        ):

            def reply(command, responses=answers, **args):
                if command == "pmemsave":
                    Path(args["filename"]).write_bytes(bytes(args["size"]))
                return responses.pop(0)

            with self.subTest(count=len(answers)), self.assertRaises(ValueError):
                zoom.sample(reply, self.root, 1, "end")
            self.assertFalse(answers)

    def test_every_file_is_rehashed(self):
        row = self.cut(1, make_windows(), "record")
        for pa in zoom.WINDOWS:
            path = self.root / f"c1record-{pa:x}.bin"
            data = path.read_bytes()
            path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            with self.subTest(pa=pa), self.assertRaisesRegex(ValueError, "Changed"):
                zoom.decode(self.root, row, 1, "record")
            path.write_bytes(data)

    def test_stale_bank_user_or_active_controller_is_distinct(self):
        self.fixture_pins()
        a = zoom.decode(self.root, self.cut(1, make_windows(), "record"), 1, "record")
        b = zoom.decode(self.root, self.cut(1, make_windows(end=True), "end"), 1, "end")
        self.assertTrue(zoom.released(a, b))
        for key in (
            "loaded",
            "layout",
            "bank",
            "armed",
            "signal",
            "phase",
            "adf",
            "driver",
            "error",
            "pending",
            "mode",
            "seq",
            "token",
        ):
            with self.subTest(key=key):
                self.assertFalse(zoom.released(a, {**b, key: b[key] ^ 1}))
        self.assertFalse(zoom.released(a, {**b, "cursor": [0, 0]}))
        self.assertFalse(zoom.released({**a, "signal": 2}, b))

    def test_crossed_ring_and_replaced_startup(self):
        self.fixture_pins()
        data = make_windows()
        s = bytearray(data[zoom.SHARE])
        struct.pack_into("<I", s, 0x1E0, 0x3E842400 + 0x10E000)
        data[zoom.SHARE] = bytes(s)
        a = zoom.decode(self.root, self.cut(1, data, "record"), 1, "record")
        self.assertTrue(a["loaded"])
        self.assertFalse(a["layout"])
        data[zoom.START] = bytes(len(data[zoom.START]))
        b = zoom.decode(self.root, self.cut(2, data, "record"), 2, "record")
        self.assertFalse(b["loaded"])

    def test_only_opted_in_wbi_launchers_receive_the_new_option(self):
        paths = {
            "run_dir": self.root,
            "sd_image": self.root / "media",
            "sd_sha256": "0" * 64,
            "qmp_sock": self.root / "qmp",
            "ser_sock": self.root / "serial",
            "data_dir": self.root,
        }
        explicit = {"F01_IIF1_MODEL": "1"}
        key = "F01_ZOOM_NR_RELEASE"
        with patch.dict(capture.os.environ, {key: "on"}, clear=True):
            original = capture.flow.build_wbi_env(**paths, extra_env=explicit)[
                "QEMU_EXTRA"
            ]
            self.assertNotIn("zoom-nr", original)
            for value in ("on", "off"):
                command = capture.flow.build_wbi_env(
                    **paths, extra_env=explicit | {key: value}
                )["QEMU_EXTRA"]
                self.assertEqual(
                    command, f"{original} -global cxd90014-sa.zoom-nr-release={value}"
                )
            with self.assertRaises(ValueError):
                capture.flow.build_wbi_env(**paths, extra_env=explicit | {key: "maybe"})
