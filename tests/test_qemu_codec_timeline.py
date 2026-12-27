"""Hermetic clock, NAL and presentation-order tests for E2300045."""

import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from struct import pack
from unittest.mock import patch

from project_paths import PROJECT_ROOT
from tools.research import _qemu_codec_timeline as audit
from tools.research import qemu_codec_report


def report(fmt, count, reordered):
    create = {
        "ev": "create_ch",
        "es_base": 4096,
        "es_size": 1 << 24,
        "max_w": 3840,
        "max_h": 2160,
    }
    start = {
        "ev": "enc_start",
        "valid": True,
        "width": fmt.width,
        "height": fmt.height,
        "slices": fmt.slices,
        "num_units_in_tick": 240000 * 1001 // (fmt.rate * 2),
        "time_scale": 240000,
        "M": 3,
        "N": fmt.n,
        "Nd": 2 * fmt.n,
        "profile_idc": 100,
        "level_idc": fmt.level,
        "chroma": 1,
        "depth": 0,
        "target_bps": fmt.target,
        "au_bytes": fmt.au_bytes,
        "es_base": 4096,
        "es_size": 1 << 24,
    }
    if reordered:
        start["gop_fidelity"] = {"deblock_div2": [-6, -6]}
    period = fmt.n * (2 if reordered else 1)
    stop = {
        "ev": "enc_stop",
        "why": "final_picture",
        "frames": count,
        "idr": len(range(0, count, period)),
        "au_max": fmt.au_bytes,
        "au_dropped": 0,
        "es_wraps": 0,
        "es_bytes": fmt.au_bytes * count,
        "target_bps": fmt.target,
    }
    return [create, start, stop]


def lines(rows):
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


def box(name, data):
    return pack(">I4s", 8 + len(data), name) + data


def table(data):
    return audit.Box(b"stbl", 0, 0, len(data))


class Coverage(unittest.TestCase):
    def test_require_exact_profile_and_frame_totals(self):
        for fmt, n, au in (
            (audit.HD, 90, 104271),
            (audit.UHD, 45, 404571),
            (audit.UHD24, 36, 297172),
            (audit.UHD24_HIGH, 36, 505714),
        ):
            self.assertEqual(fmt.au_bytes, au)
            for enabled in (False, True):
                rows = report(fmt, n, enabled)
                self.assertEqual(audit.recording(lines(rows)), (fmt, n, enabled))
        for event, field, value in (
            (0, "max_w", 1920),
            (1, "M", 1),
            (1, "Nd", 15),
            (1, "gop_fidelity", False),
            (1, "valid", False),
            (1, "num_units_in_tick", 5005),
            (1, "slices", 4),
            (2, "why", "restart"),
            (2, "frames", 0),
            (2, "frames", 46),
            (2, "frames", 315),
            (2, "idr", 3),
            (2, "au_dropped", 1),
            (2, "es_wraps", 1),
            (2, "es_bytes", 18205696),
        ):
            rows = report(audit.UHD, 45, True)
            rows[event][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit.recording(lines(rows))
        complete = report(audit.UHD, 45, True)
        for rows in ([], complete[:-1], complete + complete, [None] * 3):
            with self.assertRaises(ValueError):
                audit.recording(lines(rows))

    def test_both_pins_precede_host_decoding(self):
        work = PROJECT_ROOT / "artifacts/tests"
        work.mkdir(parents=True, exist_ok=True)
        with (
            tempfile.TemporaryDirectory(dir=work) as tmp,
            patch.object(audit, "_run") as run,
        ):
            log, clip = Path(tmp) / "report", Path(tmp) / "video"
            for p in (log, clip):
                p.write_bytes(p.name.encode())
            good = [audit.sha256(f.read_bytes()) for f in (log, clip)]
            for pins in (["0" * 64, good[1]], [good[0], "1" * 64]):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    audit.inspect(log, clip, *pins)
            with (
                patch.object(audit.shutil, "which", return_value=None),
                self.assertRaises(FileNotFoundError),
            ):
                audit.ensure_ready(log, clip, *good)
            clip.write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Empty"):
                audit.ensure_ready(log, clip, *good)
            run.assert_not_called()

    def test_requires_clip_and_one_complete_recording(self):
        with (
            contextlib.redirect_stderr(io.StringIO()),
            patch.object(qemu_codec_report, "load_report") as raw,
        ):
            for extra in ([], ["--clip", "video", "--recording", "1"]):
                argv = ["report", "input", "--timeline", "0" * 64, "1" * 64, *extra]
                with (
                    patch.object(sys, "argv", argv),
                    self.assertRaises(SystemExit) as exc,
                ):
                    qemu_codec_report.main()
                self.assertEqual(exc.exception.code, 2)
            raw.assert_not_called()


class Tables(unittest.TestCase):
    def test_off_and_reordered_composition_offsets_are_not_interchangeable(self):
        raw = pack(">6I", 0, 2, 1, 3003, 2, 0)
        t = box(b"ctts", raw)
        self.assertEqual(audit.offsets(t, table(t), 3, True), [3003, 0, 0])
        self.assertEqual(audit.offsets(b"", table(b""), 3, False), [0, 0, 0])
        for damaged, enabled in (
            (b"", True),
            (t, False),
            (t + t, True),
            (box(b"ctts", raw + bytes(4)), True),
            (box(b"ctts", pack(">6I", 1 << 24, 2, 1, 3003, 2, 0)), True),
            (box(b"ctts", pack(">6I", 0, 2, 1, 3002, 2, 0)), True),
            (box(b"ctts", pack(">6I", 0, 2, 2, 3003, 1, 0)), True),
        ):
            with self.assertRaises(ValueError):
                audit.offsets(damaged, table(damaged), 3, enabled)

    def test_two_chunk_runs_and_a_partial_final_audio_chunk(self):
        co = box(b"stco", pack(">5I", 0, 3, 128, 4096, 16384))
        for first, last, size, index in (
            (1, 3, 15, 1),
            (2, 3, 15, 1),
            (1, 1, 15, 1),
            (1, 4, 15, 1),
            (1, 3, 16, 1),
            (1, 3, 15, 2),
        ):
            d = co + box(b"stsc", pack(">8I", 0, 2, first, 20, 1, last, size, index))
            if (first, last, size, index) == (1, 3, 15, 1):
                self.assertEqual(
                    audit._chunks(d, table(d), 55), [(128, 20), (4096, 20), (16384, 15)]
                )
            else:
                with self.assertRaises(ValueError):
                    audit._chunks(d, table(d), 55)


class AudioCut(unittest.TestCase):
    def setUp(self):
        self.state = bytearray(0x220)
        self.ring = bytearray(0x480000)
        self.end = 48048 * 4
        self.ring[: self.end] = b"".join(pack(">I", i) for i in range(48048))
        origin = 0x1D152000
        self.state[0x1A0:0x1AC] = pack(
            "<III", origin, origin + self.end, origin + len(self.ring)
        )
        self.state[0x30:0x40] = pack("<IIQ", 0x43, 16, 48048)

    def test_compare_every_frame_of_the_suffix(self):
        for absent in (0, 2402, 4804):
            payload = self.ring[absent * 4 : self.end]
            row = audit.compare_audio(self.state, self.ring, 60, payload)
            self.assertEqual(row["absent_prefix_frames"], absent)
            self.assertEqual(row["stop"], 48048)
            payload[-5] ^= 1
            with self.assertRaisesRegex(ValueError, "suffix"):
                audit.compare_audio(self.state, self.ring, 60, payload)

    def test_equal_duration_hd_and_uhd_use_different_picture_counts(self):
        pcm = self.ring[: self.end]
        # 30 at 30000/1001 has the same exclusive endpoint as 60 at 60000/1001.
        pair = audit.compare_audio(self.state, self.ring, 30, pcm, fmt=audit.UHD)
        self.assertEqual(
            pair, audit.compare_audio(self.state, self.ring, 24, pcm, fmt=audit.UHD24)
        )
        self.assertEqual(pair["stop"], 48048)
        self.assertEqual(pair["absent_prefix_frames"], 0)
        with self.assertRaisesRegex(ValueError, "STOP"):
            audit.compare_audio(self.state, self.ring, 30, pcm, fmt=audit.HD)
        with self.assertRaisesRegex(ValueError, "shape"):
            audit.compare_audio(self.state, self.ring, 31, pcm, fmt=audit.UHD)

    def test_reject_unmatched_state_and_wrong_end(self):
        pcm = self.ring[9608 : self.end]
        for offset in (0x1C, 0x20, 0x30, 0x34, 0x38, 0x3C, 0x1A0, 0x1A4, 0x1A8):
            broken = self.state.copy()
            broken[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                audit.compare_audio(broken, self.ring, 60, pcm)
        for short in (b"", pcm[1:], self.ring[: self.end + 4], self.ring[: len(pcm)]):
            with self.assertRaises(ValueError):
                audit.compare_audio(self.state, self.ring, 60, short)


class Presentation(unittest.TestCase):
    def test_reordered_origin_tracks_the_edit_and_does_not_drop_the_first_packet(self):
        pictures = [
            (10, 5, 0, 3003, "I", True),
            (15, 5, 1001, 0, "B", False),
            (20, 5, 2002, 0, "B", False),
        ]
        digest = audit.sha256(bytes([128]) * 3110400)
        for ignore in (False, True):
            base = int(ignore) * 1001
            packets = [
                {
                    "pos": str(p),
                    "size": "5",
                    "pts": d + o - 1001 + base,
                    "dts": d - 1001 + base,
                    "duration": 1001,
                    "flags": "K__" if key else "___",
                }
                for p, _, d, o, _, key in pictures
            ]
            frames = [
                {
                    "pkt_pos": str(p),
                    "pts": i * 1001 + base,
                    "pict_type": kind,
                    "key_frame": int(key),
                }
                for i, (p, _, _, _, kind, key) in enumerate(pictures[1:] + pictures[:1])
            ]
            output = "#tb 0: 1001/60000\n" + "".join(
                f"0,{i},{i},1,3110400,{digest}\n"
                for i in range(int(ignore), int(ignore) + 3)
            )

            def read(rows, decoded, hashes, ignore=ignore):
                responses = [
                    json.dumps({"packets": rows}),
                    json.dumps({"frames": decoded}),
                    hashes,
                ]
                with patch.object(audit, "_run", side_effect=responses):
                    return audit.check_host(
                        Path("model.mp4"), audit.HD, pictures, ignore
                    )

            self.assertEqual(read(packets, frames, output)["types"], "BBI")
            for change in ({"pts": 0}, {"flags": "KD_"}, {"pos": "11"}, {"dts": 1}):
                with self.assertRaises(ValueError):
                    read([packets[0] | change] + packets[1:], frames, output)
            with self.assertRaises(ValueError):
                read(packets, frames[::-1], output)
            with self.assertRaises(ValueError):
                read(packets, frames, output.replace(digest, "0" * 64, 1))


class PublicObservations(unittest.TestCase):
    """Reconstruct the LF reports using only published observations."""

    def rows(self, record):
        path = PROJECT_ROOT / "docs/evidence/manifests" / f"{record}.csv"
        with path.open(encoding="ascii", newline="") as f:
            return list(csv.DictReader(f))

    def test_static_series_reconcile_progress_audio_and_video(self):
        runs, clips, cuts = (
            self.rows("6400011-static-luma-" + name)
            for name in ("runs", "clips", "cuts")
        )
        self.assertEqual((len(runs), len(clips), len(cuts)), (4, 20, 20))
        formats = {
            "hd": audit.HD,
            "4k30": audit.UHD,
            "4k24": audit.UHD24,
            "4k24-100": audit.UHD24_HIGH,
        }
        self.assertEqual({row["mode"] for row in runs}, set(formats))
        for row in runs + clips + cuts:
            for key, value in row.items():
                if key.endswith("_sha256"):
                    self.assertRegex(value, r"^[0-9a-f]{64}$")
        totals = {
            "pictures": 1698,
            "stereo_frames": 2426424,
            "mp4_bytes": 532760361,
            "video_bytes": 482718387,
            "decoded_bytes": 14687308800,
        }
        for key, expected in totals.items():
            self.assertEqual(sum(int(row[key]) for row in runs), expected)
        for run in runs:
            fmt = formats[run["mode"]]
            files = [r for r in clips if r["run"] == run["run"]]
            samples = [r for r in cuts if r["run"] == run["run"]]
            self.assertEqual(len(files), int(run["closed"]))
            self.assertEqual([int(r["channel"]) for r in files], [1, 2, 3, 1, 2])
            self.assertEqual(len({r["sa1_token"] for r in samples}), 5)
            for key in totals:
                self.assertEqual(sum(int(r[key]) for r in files), int(run[key]))
            for i, (row, cut) in enumerate(zip(files, samples, strict=True), 1):
                self.assertEqual(row["clip"], f"C{i:04d}")
                self.assertEqual(cut["clip"], row["clip"])
                count = int(row["pictures"])
                self.assertEqual(
                    int(row["stereo_frames"]) * fmt.rate, count * 48000 * 1001
                )
                self.assertEqual(
                    int(row["decoded_bytes"]), fmt.width * fmt.height * 3 * count // 2
                )
                self.assertEqual(
                    (int(cut["width"]), int(cut["height"])), (fmt.width, fmt.height)
                )
                self.assertEqual(int(cut["au_budget"]), fmt.au_bytes)
                self.assertEqual(
                    int(cut["au_peak"]), 156543 if fmt == audit.HD else fmt.au_bytes
                )
                self.assertEqual(cut["signal"], "3")
                if run["wait_encoder"] == "1":
                    self.assertEqual(cut["progress_cuts"], "2")
                    self.assertTrue(
                        0
                        < int(cut["previous_input"])
                        < int(cut["latest_input"])
                        <= count
                    )
                else:
                    self.assertEqual(
                        (
                            cut["progress_cuts"],
                            cut["previous_input"],
                            cut["latest_input"],
                        ),
                        ("0", "", ""),
                    )
        for key in ("luma_sha256", "decoded_sha256"):
            self.assertEqual(len({(r["width"], r[key]) for r in cuts}), 2)

    def test_cold_channel_and_rotating_controls(self):
        runs, clips, cuts = (
            self.rows("6400012-cold-channel-" + name)
            for name in ("runs", "clips", "cuts")
        )
        self.assertEqual((len(runs), len(clips), len(cuts)), (6, 30, 30))
        self.assertEqual(len({r["system_sha256"] for r in runs}), 1)
        self.assertEqual(len({r["capture_sha256"] for r in runs}), 6)
        cold = [r for r in runs if r["cold"] == "on"]
        self.assertEqual({r["mode"] for r in cold}, {"hd", "4k30", "4k24", "4k24-100"})
        self.assertEqual(sum(int(r["pictures"]) for r in cold), 1791)
        self.assertEqual(sum(int(r["stereo_frames"]) for r in cold), 2498496)
        for r in runs:
            parts = [row for row in clips if row["run"] == r["run"]]
            observations = [row for row in cuts if row["run"] == r["run"]]
            expected = [0] * 5 if r["cold"] == "on" else [1, 2, 3, 1, 2]
            self.assertEqual([int(row["channel"]) for row in parts], expected)
            for key in (
                "pictures",
                "stereo_frames",
                "mp4_bytes",
                "decoded_bytes",
                "video_bytes",
            ):
                self.assertEqual(sum(int(row[key]) for row in parts), int(r[key]))
            for i, (part, cut) in enumerate(zip(parts, observations, strict=True), 1):
                self.assertEqual(part["clip"], f"C{i:04d}")
                self.assertEqual(cut["clip"], part["clip"])
                self.assertEqual((cut["signal"], cut["progress_cuts"]), ("3", "2"))
                self.assertTrue(
                    0
                    < int(cut["previous_input"])
                    < int(cut["latest_input"])
                    <= int(part["pictures"])
                )
        pairs = [
            [r for r in clips if r["run"] == tag] for tag in ("nc-30", "nc-30-off")
        ]
        self.assertEqual([len(series) for series in pairs], [5, 5])
        self.assertEqual(
            len({r["video_sha256"] for series in pairs for r in series}), 1
        )
        self.assertEqual(
            [a["pcm_sha256"] == b["pcm_sha256"] for a, b in zip(*pairs, strict=True)],
            [False, False, False, False, True],
        )
        self.assertTrue(
            all(a["mp4_sha256"] != b["mp4_sha256"] for a, b in zip(*pairs, strict=True))
        )

    def test_decoded_order_and_byte_budget(self):
        menu = self.rows("2300045-imola-gop-menu")
        audio = self.rows("2300046-imola-gop-audio")
        self.assertEqual((len(menu), len(audio)), (19, 16))
        self.assertEqual(len({r["receipt_sha256"] for r in menu + audio}), 35)
        total = edited = slices = 0
        for r in menu + audio:
            with self.subTest(run=r["run"]):
                if not r["coded"]:
                    self.assertFalse(
                        any(
                            r[k]
                            for k in (
                                "mp4_sha256",
                                "xml_sha256",
                                "edited",
                                "pcm_frames",
                            )
                        )
                    )
                    self.assertEqual(bool(r["reported_frames"]), r["mode"] == "4k30")
                    continue
                fmt = {"hd": audit.HD, "4k30": audit.UHD}[r["mode"]]
                count, gop = int(r["coded"]), r["gop"] == "1"
                total += count
                edited += int(r["edited"])
                slices += count * int(r["slices_stored"])
                self.assertEqual(r["coded"], r["reported_frames"])
                period = fmt.idr_period if gop else fmt.n
                sync = list(range(1, count + 1, period))
                self.assertEqual(list(map(int, r["sync"].split())), sync)
                config = int(r["parameter_bytes"])
                self.assertEqual(
                    int(r["video_bytes"])
                    + len(sync) * config
                    + (count - len(sync)) * 6,
                    int(r["reported_bytes"]),
                )
                self.assertEqual(r["ctts_rows"], str(count * 2 // 3 if gop else 0))
                display = r["types"]
                if gop:
                    display = "".join(
                        display[i + 1 : i + 3] + display[i] for i in range(0, count, 3)
                    )
                self.assertEqual(r["display_order"], display if gop else display[1:])
                video = count * 1001 * int(r["movie_scale"]) // fmt.rate
                sound, remainder = divmod(
                    int(r["pcm_frames"]) * int(r["movie_scale"]), 48000
                )
                self.assertEqual(
                    (video, sound), (int(r["video_ticks"]), int(r["sound_ticks"]))
                )
                digest = (
                    "dcce5c118e478e0465fce00005b36db6431439d7861f9edeb35b9c5fa388fd82"
                    if fmt == audit.UHD
                    else "00d2ed0a6c04c0d97f3a8085194d956a6892c87f1657ae422307dbd924f68040"
                )

                def decoded(kinds, origin, digest=digest):
                    return {
                        "count": len(kinds),
                        "first_pts": origin,
                        "last_pts": origin + (len(kinds) - 1) * 1001,
                        "types": kinds,
                        "yuv420p_sha256": digest,
                    }

                expected = {
                    "report_sha256": r["codec_sha256"],
                    "mp4_sha256": r["mp4_sha256"],
                    "rate": fmt.rate,
                    "width": fmt.width,
                    "height": fmt.height,
                    "gop_fidelity": gop,
                    "coded": count,
                    "coding_types": r["types"],
                    "sync_samples": sync,
                    "encoder_bytes": count * fmt.au_bytes,
                    "idr_config_bytes": config,
                    "slices": fmt.slices if gop else 1,
                    "ctts_rows": int(r["ctts_rows"]),
                    "video_sha256": r["video_sha256"],
                    "video_bytes": int(r["video_bytes"]),
                    "movie_scale": int(r["movie_scale"]),
                    "movie_ticks": max(video, sound),
                    "video_ticks": video,
                    "metadata_ticks": video,
                    "sound_ticks": sound,
                    "pcm_frames": int(r["pcm_frames"]),
                    "pcm_sha256": r["pcm_sha256"],
                    "pcm_tick_remainder": remainder,
                    "edited": decoded(r["display_order"], 0),
                    "unedited": decoded(display, 1001 if gop else 0),
                }
                if r["stop"]:
                    self.assertEqual(
                        int(r["stop"]) - int(r["pcm_frames"]), int(r["absent_frames"])
                    )
                    expected["audio_cut"] = {
                        "stop": int(r["stop"]),
                        "absent_prefix_frames": int(r["absent_frames"]),
                        "state_sha256": r["state_sha256"],
                        "ring_sha256": r["ring_sha256"],
                        "es_pcm_sha256": r["es_pcm_sha256"],
                    }
                encoded = json.dumps(expected, indent=2, sort_keys=True) + "\n"
                self.assertEqual(audit.sha256(encoded.encode()), r["audit_sha256"])
        self.assertEqual((total, edited, slices), (2115, 2106, 7290))

    def test_same_coded_payload_different_audio_origin(self):
        rows = {r["run"]: r for r in self.rows("2300046-imola-gop-audio")}
        a, b, double, fixed = (rows[f"p{i}-hd"] for i in (1, 2, 4, 5))
        self.assertEqual(a["es_pcm_sha256"], b["es_pcm_sha256"])
        self.assertEqual(a["video_sha256"], double["video_sha256"])
        self.assertEqual(a["video_sha256"], fixed["video_sha256"])
        self.assertEqual(
            [int(row["absent_frames"]) for row in (a, b, double, fixed)],
            [2402, 0, 4804, 0],
        )
        for row in rows.values():
            if row["absent_frames"] == "0":
                self.assertEqual(row["pcm_sha256"], row["es_pcm_sha256"])


def ue(n):
    body = bin(n + 1)[2:]
    return "0" * (len(body) - 1) + body


def nal(header, content):
    return pack(">IB", 1 + len(content), header) + content


class StaticLuma(unittest.TestCase):
    def test_require_the_mode_and_report_together(self):
        rows = report(audit.HD, 60, True)
        with self.assertRaisesRegex(ValueError, "encoder settings"):
            audit.recording(lines(rows), static_luma=True)
        rows[1]["gop_fidelity"] = {
            "static_luma": True,
            "chroma": 128,
            "deblock_disabled": True,
        }
        rows[2]["au_max"] += 53
        actual = audit.recording(lines(rows), static_luma=True)
        self.assertEqual(actual, (audit.HD, 60, True))
        with self.assertRaisesRegex(ValueError, "luma-cut"):
            audit.recording(lines(rows))
        for key, value in (
            ("chroma", 127),
            ("deblock_disabled", 1),
            ("static_luma", False),
        ):
            old = rows[1]["gop_fidelity"][key]
            rows[1]["gop_fidelity"][key] = value
            with self.assertRaisesRegex(ValueError, "encoder settings"):
                audit.recording(lines(rows), static_luma=True)
            rows[1]["gop_fidelity"][key] = old
        for change in ({"au_max": 1}, {"au_max": 1 << 21}, {"es_bytes": 4}):
            with self.assertRaisesRegex(ValueError, "stop totals"):
                audit.recording(lines([*rows[:2], rows[2] | change]), static_luma=True)

    def test_static_input_truncation_or_fingerprint_precedes_host_decode(self):
        with tempfile.TemporaryDirectory() as work, patch.object(audit, "_run") as run:
            root = Path(work)
            rows = report(audit.HD, 30, True)
            rows[1]["gop_fidelity"] = {
                "static_luma": True,
                "chroma": 128,
                "deblock_disabled": True,
            }
            paths = [root / name for name in ("log", "movie", "plane")]
            for path, data in zip(
                paths, (lines(rows), b"movie", b"plane"), strict=True
            ):
                path.write_bytes(data)
            log, clip, plane = paths
            report_sha, clip_sha, plane_sha = (
                audit.sha256(p.read_bytes()) for p in paths
            )
            with patch.object(audit.shutil, "which", return_value="decoder"):
                for pin in (plane_sha, "0" * 64):
                    with self.assertRaisesRegex(ValueError, "Truncated|SHA-256"):
                        audit.inspect(
                            log, clip, report_sha, clip_sha, luma_cut=(plane, pin)
                        )
            run.assert_not_called()

    def test_optional_filler_still_has_an_exact_budget(self):
        fmt = replace(audit.HD, target=64000)
        parts = []
        for first in (0, 2040, 4080, 6120):
            bits = ue(first) + ue(6) + ue(0) + f"{1:04b}{62:06b}"
            bits = bits.ljust((len(bits) + 7) // 8 * 8, "0")
            parts.append(nal(1, int(bits, 2).to_bytes(len(bits) // 8, "big")))
        body = b"".join(parts)
        budget = len(body) + 6
        for amount in (0, budget, budget + 6):
            self.assertEqual(
                audit.picture(body, 1, fmt, (4, 6, 77), True, budget=amount),
                ("B", False),
            )
        with self.assertRaisesRegex(ValueError, "required filler"):
            audit.picture(body, 1, fmt, (4, 6, 77), True, budget=budget + 7)
        filled = body + nal(12, b"\xff\xff\x80")
        self.assertEqual(
            audit.picture(filled, 1, fmt, (4, 6, 77), True, budget=budget + 8),
            ("B", False),
        )
        with self.assertRaisesRegex(ValueError, "filler budget"):
            audit.picture(filled, 1, fmt, (4, 6, 77), True, budget=budget + 7)
        with self.assertRaisesRegex(ValueError, "stored size"):
            audit.picture(body, 1, fmt, (4, 6, 77), True)


class PictureHeaders(unittest.TestCase):
    def test_eight_slices_and_leading_negative_poc(self):
        # A constructed first B after an IDR. Smaller filler makes this fixture cheap.
        fmt = replace(audit.UHD, target=64000)

        def packet(poc=30, reference=1, index=1, damage=0):
            samples = []
            for i, first in enumerate(
                (0, 3840, 7920, 12000, 16080, 20160, 24240, 28320)
            ):
                bits = (
                    ue(first + (damage if i == 6 else 0))
                    + ue(6)
                    + ue(0)
                    + f"{index:04b}{poc:05b}"
                )
                bits = bits.ljust((len(bits) + 7) // 8 * 8, "0")
                samples.append(
                    nal(reference, int(bits, 2).to_bytes(len(bits) // 8, "big"))
                )
            body = b"".join(samples)
            return body + nal(12, b"\xff" * (fmt.au_bytes - len(body) - 12) + b"\x80")

        expected = packet()
        self.assertEqual(
            audit.picture(expected, 1, fmt, (4, 5, 77), True), ("B", False)
        )
        for wrong in (
            packet(poc=31),
            packet(reference=33),
            packet(index=2),
            packet(damage=1),
            expected[:-2] + b"\0\x80",
            expected[:-1],
            expected + b"x",
            b"\x7f" + expected[1:],
        ):
            with self.assertRaises(ValueError):
                audit.picture(wrong, 1, fmt, (4, 5, 77), True)
