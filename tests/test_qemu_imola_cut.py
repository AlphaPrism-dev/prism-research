"""Synthetic IMOLA result tables, cursor generations and QMP policy checks."""

import contextlib
import csv
import hashlib
import io
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from project_paths import PROJECT_ROOT
from tests.test_qemu_codec_timeline import lines, report
from tools.research import _qemu_codec_timeline as timeline
from tools.research import _qemu_imola_cut as cut
from tools.research import qemu_codec_report
from tools.research import qemu_gop_capture as capture


def published():
    ledger = PROJECT_ROOT / "docs/evidence/manifests/6400014-imola-result-cuts.csv"
    with ledger.open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


def fixture(channel, pictures):
    area = bytearray(0x10200)
    struct.pack_into("<I", area, 0xD4, 0x01004004)
    area[0xF8] = 1
    for g in range(4):
        base = 0x81D80100 + g * 0x4040
        struct.pack_into("<II", area, 0xD8 + 8 * g, base, base + 64)
    area[256:258] = b"\x00\x11"
    offset = 256 + channel * 0x4040
    if channel:
        area[offset : offset + 2] = bytes([channel, 16])
    area[offset + 4] = channel
    struct.pack_into("<H", area, offset + 6, pictures - 1)
    counts = [0] * 4

    def send(group, kind, number=0):
        index = counts[group] & 255
        place = 0x140 + 0x4040 * group + 64 * index
        struct.pack_into(
            "<BBB7xH16xI32x",
            area,
            place,
            group,
            13 if kind == 14 else group,
            kind,
            number,
            number if kind == 2 else 0,
        )
        counts[group] += 1

    send(0, 14)
    send(channel, 0)
    for i in range(pictures):
        send(channel, 1, i)
        send(channel, 2, i)
    send(channel, 3)
    cursor = bytes((n - 1) & 255 for n in counts)
    phase = struct.pack("<4I", *[len(range(0, n, 256)) % 2 for n in counts])
    return cursor * 2, phase * 2, bytes(area)


def write(folder, parts):
    for (name, _, _), part in zip(cut.WINDOWS, parts, strict=True):
        (folder / name).write_bytes(part)
    return hashlib.sha256(b"".join(parts)).hexdigest()


class MailboxCuts(unittest.TestCase):
    def setUp(self):
        parent = PROJECT_ROOT / "artifacts/tests"
        parent.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=parent)))

    def test_all_groups_and_wraps(self):
        for group in range(4):
            for pictures in (60, 120, 126, 127, 150, 255, 300):
                with self.subTest(group=group, pictures=pictures):
                    digest = write(self.root, fixture(group, pictures))
                    summary = cut.decode(self.root, digest, group, pictures)
                    self.assertEqual(summary["published"], pictures * 2 + 3)
                    self.assertEqual(
                        summary["retained"],
                        min(256 + int(group != 0), pictures * 2 + 3),
                    )
                    self.assertEqual(
                        summary["positions"][group],
                        (pictures * 2 + 1 + int(group == 0)) & 255,
                    )

    def test_hash_and_structure_are_independent(self):
        original = fixture(1, 150)
        for part, index in (
            (0, 1),
            (0, 5),
            (1, 4),
            (1, 20),
            (2, 0xD4),
            (2, 0xD8),
            (2, 0xF8),
            (2, 257),
            (2, 0x4141),
            (2, 0x4146),
            (2, 0x4182 + 45 * 64),
            (2, 0x4180 + 44 * 64 + 10),
            (2, 0x4180 + 44 * 64 + 28),
        ):
            with self.subTest(part=part, index=index):
                parts = list(original)
                piece = bytearray(parts[part])
                piece[index] ^= 1
                parts[part] = piece
                new = write(self.root, parts)
                with self.assertRaisesRegex(ValueError, "digest"):
                    cut.decode(
                        self.root,
                        hashlib.sha256(b"".join(original)).hexdigest(),
                        1,
                        150,
                    )
                with self.assertRaises(ValueError):
                    cut.decode(self.root, new, 1, 150)

    def test_stale_content_outside_the_live_slots_is_not_counted(self):
        cursors, phases, area = fixture(2, 75)
        key = write(self.root, (cursors, phases, area))
        first = cut.decode(self.root, key, 2, 75)
        other = bytearray(area)
        other[0x4141] = 16  # A previous CLOSE in the now inactive group.
        other[0x4182] = 3
        other[0x81C0 + 152 * 64] = 7  # Beyond the last group-two record.
        new = write(self.root, (cursors, phases, bytes(other)))
        second = cut.decode(self.root, new, 2, 75)
        self.assertNotEqual(key, new)
        self.assertEqual(second, first | {"sha256": new})

    def test_published_windows_cover_all_four_groups(self):
        rows = published()
        self.assertEqual([int(x["channel"]) for x in rows], [0] * 5 + [1, 2, 3, 1, 2])
        for row in rows:
            g, n = int(row["channel"]), int(row["pictures"])
            cursors, phases, _ = fixture(g, n)
            self.assertEqual(bytes.fromhex(row["positions"]) * 2, cursors)
            self.assertEqual(bytes.fromhex(row["phases"]) * 2, phases[::4])
            self.assertEqual(int(row["published"]), 2 * n + 3)
            self.assertEqual(int(row["retained"]), min(256 + int(g != 0), 2 * n + 3))
        for key, total in (
            ("published", 2670),
            ("retained", 2075),
            ("overwritten", 595),
            ("pictures", 1320),
            ("stereo_frames", 1369368),
            ("mp4_bytes", 281064629),
        ):
            self.assertEqual(sum(int(row[key]) for row in rows), total)
        self.assertEqual(rows[6]["records_sha256"], rows[9]["records_sha256"])
        self.assertNotEqual(rows[6]["cut_sha256"], rows[9]["cut_sha256"])

    @unittest.skipUnless(
        os.environ.get("PRISM_IMOLA_CUTS"),
        "Set PRISM_IMOLA_CUTS to the E6400014 archive",
    )
    def test_all_ten_private_result_and_media_cuts(self):
        parent = Path(os.environ["PRISM_IMOLA_CUTS"])
        for item in published():
            base = parent / item["run"]
            clip = item["clip"]
            index = int(clip[1:]) - 1
            folder = base if index == 0 else base / capture.LATER[index - 1]
            with self.subTest(run=base.name, clip=clip):
                capture.verify(base / "capture.json", item["capture_sha256"])
                result = timeline.inspect(
                    base / (clip + ".jsonl"),
                    base / (clip + ".MP4"),
                    item["report_sha256"],
                    item["mp4_sha256"],
                    audio_cut=(
                        folder / "driver.bin",
                        item["driver_sha256"],
                        folder / "ring.bin",
                        item["ring_sha256"],
                    ),
                    luma_cut=(folder / "luma.bin", item["luma_sha256"]),
                    result_cut=(folder, item["cut_sha256"]),
                )
                self.assertEqual(
                    result["result_cut"]["records_sha256"], item["records_sha256"]
                )
                self.assertEqual(result["result_cut"]["channel"], int(item["channel"]))
                self.assertEqual(result["coded"], int(item["pictures"]))
                self.assertEqual(result["pcm_frames"], int(item["stereo_frames"]))
                self.assertEqual(result["audio_cut"]["absent_prefix_frames"], 0)

    def test_other_generation_and_bad_extents(self):
        key = write(self.root, fixture(0, 90))
        for channel, n in ((0, 89), (1, 90), (0, 301), (4, 90), (False, 90), (0, True)):
            with self.assertRaises(ValueError):
                cut.decode(self.root, key, channel, n)
        f = self.root / cut.WINDOWS[-1][0]
        f.write_bytes(f.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "extent"):
            cut.decode(self.root, key, 0, 90)
        f.unlink()
        f.symlink_to(self.root / "missing")
        with self.assertRaises(ValueError):
            cut.decode(self.root, key, 0, 90)

    def test_capture_is_one_pause_and_does_not_follow_pointers(self):
        parts = fixture(0, 150)
        expected = iter(zip(cut.WINDOWS, parts, strict=True))
        events = []

        def cmd(label, **kw):
            events.append(label)
            if label == "query-status":
                return {"running": False}
            if label == "pmemsave":
                (name, address, length), data = next(expected)
                self.assertEqual(
                    kw,
                    {"val": address, "size": length, "filename": str(self.root / name)},
                )
                (self.root / name).write_bytes(data)

        key = cut.sample(cmd, self.root)
        self.assertEqual(key, hashlib.sha256(b"".join(parts)).hexdigest())
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            cut.sample(cmd, self.root)
        self.assertEqual(
            events,
            ["stop", "query-status"] + ["pmemsave"] * 3 + ["query-status", "cont"],
        )

    def test_unstable_and_short_cuts_resume(self):
        for resumed in (False, True):
            folder = self.root / str(resumed)
            folder.mkdir()
            calls = []

            def cmd(label, early=resumed, directory=folder, history=calls, **kw):
                history.append(label)
                if label == "query-status":
                    return {"running": early and len(history) > 2}
                if label == "pmemsave":
                    target = Path(kw["filename"])
                    self.assertEqual(target.parent, directory)
                    target.write_bytes(bytes(kw["size"] if early else 1))

            with self.assertRaises(ValueError):
                cut.sample(cmd, folder)
            self.assertEqual(calls[-1], "cont")

    def test_two_recordings_must_keep_their_own_cut(self):
        second = self.root / "second"
        second.mkdir()
        keys = [
            write(folder, fixture(g, n))
            for folder, g, n in ((self.root, 1, 90), (second, 2, 120))
        ]
        rows = []
        for g, n in ((1, 90), (2, 120)):
            events = report(timeline.HD, n, True)
            events[0]["ch"] = g
            rows.extend(events)
        path = self.root / "codec.jsonl"
        path.write_bytes(lines(rows))
        receipt = {"codec": capture.digest(path), "result_cuts": keys}
        checked = capture.check_result_cuts(self.root, receipt, path, 2)
        self.assertEqual([s["channel"] for s in checked], [1, 2])
        for bad in (keys[:1], keys[::-1], [keys[0]] * 2):
            with self.assertRaises(ValueError):
                capture.check_result_cuts(
                    self.root, receipt | {"result_cuts": bad}, path, 2
                )
        path.write_bytes(lines(rows[:-1]))
        with self.assertRaises(ValueError):
            capture.check_result_cuts(self.root, receipt, path, 2)

    def test_only_explicit_settings_reach_the_imola_device(self):
        params = {
            "run_dir": self.root,
            "sd_image": self.root / "sd",
            "sd_sha256": "0" * 64,
            "qmp_sock": self.root / "qmp",
            "ser_sock": self.root / "ser",
            "data_dir": self.root,
        }
        flags = {"F01_BOOT_MAILBOX": "off", "F01_RESULT_BATCHING": "on"}
        for k in flags:
            with self.assertRaises(ValueError):
                capture.flow.build_wbi_env(
                    **params, extra_env={"F01_IIF1_MODEL": "1", k: "invalid"}
                )
        with patch.dict(capture.os.environ, flags, clear=True):
            policy = {"F01_IIF1_MODEL": "1"}
            normal = capture.flow.build_wbi_env(**params, extra_env=policy)[
                "QEMU_EXTRA"
            ]
            requested = capture.flow.build_wbi_env(**params, extra_env=policy | flags)[
                "QEMU_EXTRA"
            ]
            self.assertNotIn("boot-mailbox", normal)
            self.assertNotIn("result-batching", normal)
            self.assertEqual(
                requested,
                normal
                + " -global cxd90045-imola.boot-mailbox=off -global cxd90045-imola.result-batching=on",
            )
        devices = [{"name": "imola", "type": "child<cxd90045-imola>"}]
        for prop in ("boot_mailbox", "result_batching"):
            for value in (True, False):
                args = {prop: "on" if value else "off"}
                cmd = Mock(side_effect=[True, devices, value])
                capture.verify_clock(cmd, False, **args)
                cmd.assert_called_with(
                    "qom-get",
                    path="/machine/unattached/imola",
                    property=prop.replace("_", "-"),
                )
                for wrong in (not value, int(value), None):
                    with self.assertRaises(ValueError):
                        capture.verify_clock(
                            Mock(side_effect=[True, devices, wrong]), False, **args
                        )

    def test_result_cut_requires_a_complete_timeline(self):
        with (
            patch.object(
                sys,
                "argv",
                ["qemu_codec_report", "data", "--result-cut", "x", "0" * 64],
            ),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as exc,
        ):
            qemu_codec_report.main()
        self.assertEqual(exc.exception.code, 2)
