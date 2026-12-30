"""Hermetic MP4 table and framehash controls for the ILCE-6400 timeline audit."""

import csv
import hashlib
import json
from pathlib import Path
from struct import pack
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.research import libmpr_stock_media_timeline as timeline


def scratch():
    root = timeline.PROJECT_ROOT / "artifacts/tests"
    root.mkdir(exist_ok=True, parents=True)
    return tempfile.TemporaryDirectory(dir=root)


def box(name, *payload):
    body = b"".join(payload)
    return pack(">I4s", 8 + len(body), name) + body


def track(kind, codec, hz, step, unit, count, chunks, offsets, *, edit=0, duration=None, samples=None):
    ticks = count * step
    length = ticks * 60000 // hz if duration is None else duration
    entry = pack(">Q", 1)
    if kind == b"soun":
        entry += bytes(8) + pack(">HHII", 2, 16, 0, hz << 16)
    sizes = b"" if unit else pack(f">{count}I", *(samples or [3] * count))
    table = box(
        b"stbl",
        box(b"stsd", pack(">II", 0, 1), box(codec, entry)),
        box(b"stts", pack(">4I", 0, 1, count, step)),
        box(b"stsc", pack(">II", 0, len(chunks)), *(
            pack(">III", i, n, 1) for i, n in enumerate(chunks, 1)
        )),
        box(b"stco", pack(">II", 0, len(offsets)), *(pack(">I", p) for p in offsets)),
        box(b"stsz", pack(">III", 0, unit, count), sizes),
    )
    media = box(b"mdia", box(b"mdhd", pack(">5I", 0, 0, 0, hz, ticks)),
                box(b"hdlr", bytes(8), kind), box(b"minf", table))
    return box(b"trak", box(b"tkhd", bytes(20), pack(">I", length)),
               box(b"edts", box(b"elst", pack(">IIIiI", 0, 1, length, edit, 65536))), media)


def fixture(*, pcm=1600, audio_offsets=(16, 3216), movie_ticks=None, video_edit=1001,
            audio_duration=None, metadata_count=2, sizes=None, extra=b""):
    movie_ticks = max(2002, pcm * 5 // 4) if movie_ticks is None else movie_ticks
    video = track(b"vide", b"avc1", 60000, 1001, 0, 2, (1, 1), (10016, 10019),
                  edit=video_edit, samples=sizes)
    audio = track(b"soun", b"twos", 48000, 1, 4, pcm, (800, pcm - 800), audio_offsets, duration=audio_duration)
    meta = track(b"meta", b"rtmd", 60000, 1001, 1024, metadata_count, (1, 1), (11016, 12040))
    # Extended-size mdat with gaps between the used portions.
    return (pack(">I4sQ", 1, b"mdat", 14016) + bytes(14000)
            + box(b"moov", box(b"mvhd", pack(">5I", 0, 0, 0, 60000, movie_ticks)), video, audio, meta, extra))


class ClockTables(unittest.TestCase):
    def test_signed_gap_in_exact_movie_ticks(self):
        sound_shorter = timeline.track_clocks(fixture())
        self.assertEqual(sound_shorter["movie_ticks"], 2002)
        self.assertEqual(sound_shorter["excess_ticks"], -2)
        self.assertEqual(sound_shorter["pcm_chunks"], [800, 800])
        sound_longer = timeline.track_clocks(fixture(pcm=1604))
        self.assertEqual(sound_longer["movie_ticks"], 2005)
        self.assertEqual(sound_longer["excess_ticks"], 3)

    def test_movie_and_track_headers_must_agree_with_samples(self):
        for options in (dict(movie_ticks=2000), dict(audio_duration=2001), dict(pcm=1601),
                        dict(video_edit=0), dict(metadata_count=3), dict(sizes=[3, 0])):
            with self.subTest(options=options), self.assertRaises(ValueError):
                timeline.track_clocks(fixture(**options))

    def test_disjoint_extents_within_extended_mdat(self):
        for offsets in ((15, 3216), (16, 3215), (16, 10016), (16, 10017), (16, 14016)):
            with self.subTest(offsets=offsets), self.assertRaises(ValueError):
                timeline.track_clocks(fixture(audio_offsets=offsets))

    def test_audio_chunks_are_joined_in_table_order_without_alignment_gaps(self):
        clip = bytearray(fixture(audio_offsets=(4816, 16)))
        clip[16:3216] = b"b" * 3200
        clip[3216:4816] = b"g" * 1600
        clip[4816:8016] = b"a" * 3200
        with patch.object(timeline, "pcm_diagnostics", return_value={"marker": 7}) as audit:
            row = timeline.track_clocks(bytes(clip), inspect_pcm=True)
            self.assertEqual(row["marker"], 7)
            audit.assert_called_once_with(b"a" * 3200 + b"b" * 3200)

    def test_legacy_sample_counts_stay_bounded(self):
        def movie(count):
            payload = box(b"mdat", bytes(count * 3))
            video = track(b"vide", b"avc1", 60000, 1001, 0, count, (count,), (8,), edit=1001)
            return payload + box(b"moov", box(b"mvhd", pack(">5I", 0, 0, 0, 60000, count * 1001)), video)

        with scratch() as temp, patch.object(timeline, "probe", return_value={"packets": []}) as ffprobe:
            path = Path(temp) / "clip.mp4"
            for count, extended in ((120, False), (119, True), (3630, True)):
                path.write_bytes(movie(count))
                with self.assertRaisesRegex(ValueError, "duration"):
                    timeline.stock_timeline(path, extended=extended)
            ffprobe.assert_not_called()
            for count, extended in ((30, False), (90, False), (120, True), (3600, True)):
                path.write_bytes(movie(count))
                with self.assertRaisesRegex(ValueError, "packet count"):
                    timeline.stock_timeline(path, extended=extended)
            self.assertEqual(ffprobe.call_count, 4)

    def test_ambiguous_or_damaged_tables(self):
        audio = track(b"soun", b"twos", 48000, 1, 4, 1600, (1600,), (16,))
        clean = fixture()
        for damaged in (fixture(extra=audio), clean.replace(b"twos", b"mp4a"),
                        clean.replace(b"rtmd", b"avc1"), clean.replace(b"stts", b"ctts"),
                        clean.replace(b"stco", b"co64"), clean[:-1],
                        clean.replace(b"hdlr" + bytes(8), b"hdlr" + pack(">II", 0, 1)),
                        clean.replace(b"avc1" + pack(">Q", 1), b"avc1" + pack(">Q", 2)),
                        clean.replace(b"mdhd" + bytes(4), b"mdhd" + pack(">I", 1 << 24)),
                        clean.replace(b"tkhd" + bytes(4), b"tkhd" + pack(">I", 1 << 24)),
                        clean.replace(pack(">HHII", 2, 16, 0, 48000 << 16),
                                      pack(">HHII", 1, 16, 0, 48000 << 16)),
                        clean.replace(b"stsc" + bytes(4), b"stsc" + pack(">I", 1))):
            with self.assertRaises(ValueError):
                timeline.track_clocks(damaged)

    def test_timeline_checks_media_before_opening_a_decoder(self):
        with scratch() as temp:
            path = Path(temp) / "media.mp4"
            with self.assertRaises(FileNotFoundError):
                timeline.ensure_ready(path, "0" * 64)
            path.write_bytes(fixture())
            with patch.object(timeline.subprocess, "run") as run:
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    timeline.track_report(path, "0" * 64)
                run.assert_not_called()
            with patch.object(timeline.shutil, "which", return_value=None):
                with self.assertRaisesRegex(FileNotFoundError, "ffmpeg"):
                    timeline.ensure_ready(path, timeline.sha256(path.read_bytes()))


class SyntheticPCM(unittest.TestCase):
    def setUp(self):
        # A constructed quadrature counter with a unique 8192-frame cycle.
        self.samples = [(i, 8192 - i) for i in range(8192)]
        self.periods = {label: b"".join(pack(order + "hh", *p) for p in self.samples)
                        for label, order in (("big", ">"), ("little", "<"))}
        pairs = {}
        for label, period in self.periods.items():
            frames = (period[i:i+4] for i in range(0, len(period), 4))
            pairs[timeline.sha256(b"".join(sorted(frames)))] = label
        self.enterContext(patch.object(timeline, "SAMPLE_PAIRS", pairs))
        self.enterContext(patch.object(timeline, "PERIOD_HASH", timeline.sha256(self.periods["big"])))

    def test_ring_rotation_and_silent_tail(self):
        for order, period in self.periods.items():
            rotated = period[564:] + period[:564]
            for zero_tail in (0, 1440):
                result = timeline.pcm_diagnostics(rotated * 2 + rotated[:64] + bytes(4 * zero_tail))
                self.assertEqual(result["pcm_byte_order"], order)
                self.assertEqual(result["initial_phase_frames"], 141)
                self.assertEqual(result["zero_tail_frames"], zero_tail)
                self.assertTrue(result["oscillator_periodic"])

    def test_discontinuous_table_members_are_distinct_from_unknown_data(self):
        period = self.periods["big"]
        row = timeline.pcm_diagnostics(period + period[4:])
        self.assertFalse(row["oscillator_periodic"])
        self.assertIsNone(row["initial_phase_frames"])
        wrong = period[4:8] + period[:4] + period[8:]
        for damaged in (bytes(len(period)), period[:-4], period + bytes(4),
                        period + bytes(1441 * 4), period + b"x", wrong * 2):
            with self.assertRaises(ValueError):
                timeline.pcm_diagnostics(damaged)


class FrameDigest(unittest.TestCase):
    def setUp(self):
        self.header = "#tb 0: 1001/60000\n"
        self.neutral = hashlib.sha256(b"\x80" * (1920 * 1080 * 3 // 2)).hexdigest()
        self.first = f"0, 0, 0, 1, 3110400, {self.neutral}\n"
        self.second = f"0, 1, 1, 1, 3110400, {self.neutral}\n"

    def test_must_match_size_order_duration_and_every_frame(self):
        good = self.header + self.first + self.second
        timeline.decoded_frames(good, 2)
        for bad in (good.replace("60000", "30000"), good.replace("3110400", "2073600"),
                    good.replace("0, 1, 1,", "0, 2, 1,"), good.replace("1, 311", "2, 311"),
                    good.replace(self.neutral, "0" * 64, 1), good + self.second,
                    self.header + self.first, self.header + self.first * 2, self.header + good):
            with self.assertRaises(ValueError):
                timeline.decoded_frames(bad, 2)

    def test_edit_list_pair_and_decoder_error(self):
        data = fixture()
        digest = timeline.sha256(data)
        with scratch() as temp, patch.object(timeline, "ensure_ready", return_value=data), \
                patch.object(timeline, "pcm_diagnostics", return_value={}), \
                patch.object(timeline, "stock_timeline", return_value={"sha256": digest, "video_sample_count": 2}), \
                patch.object(timeline.subprocess, "run") as run:
            path = Path(temp) / "clip.mp4"
            path.write_bytes(data)
            a = subprocess.CompletedProcess([], 0, self.header + self.first, "")
            b = subprocess.CompletedProcess([], 0, self.header + self.first + self.second, "")
            run.side_effect = [a, b]
            row = timeline.track_report(path, digest)
            self.assertEqual((row["displayed"], row["unedited"]), (1, 2))
            commands = [c.args[0] for c in run.call_args_list]
            self.assertEqual([cmd[cmd.index("-ignore_editlist") + 1] for cmd in commands], ["0", "1"])
            run.side_effect = [a, subprocess.CompletedProcess([], 0, b.stdout, "damaged stream")]
            with self.assertRaisesRegex(ValueError, "Decoder"):
                timeline.track_report(path, digest)
            path.write_bytes(data + b"x")
            run.side_effect = [a, b]
            with self.assertRaisesRegex(ValueError, "changed"):
                timeline.track_report(path, digest)


class PublicLedgers(unittest.TestCase):
    """Rebuild the public summaries without media or an installed FFmpeg."""

    def rows(self, label):
        path = timeline.PROJECT_ROOT / "docs/evidence/manifests" / f"2300044-{label}.csv"
        with path.open(encoding="ascii", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_the_sample_arithmetic_reconstructs_each_published_report(self):
        rows = self.rows("tracks")
        self.assertEqual(len(set(r["mp4_sha256"] for r in rows)), len(rows))
        for r in rows:
            with self.subTest(run=r["run"]):
                n = int(r["coded"])
                self.assertEqual(n % 30, 0)
                self.assertEqual(int(r["displayed"]), n - 1)
                picture = n * 1001
                chunks = [30] * (n // 30)
                audio = [24016] * (len(chunks) - 1) + [int(r["final_pcm_chunk"])]
                sound = sum(audio) * 5 // 4
                self.assertEqual(sum(audio), int(r["pcm_frames"]))
                self.assertEqual(sound * 4, sum(audio) * 5)
                self.assertEqual([int(r[k]) for k in ("video_ticks", "sound_ticks", "movie_ticks", "excess_ticks")],
                                 [picture, sound, max(picture, sound), sound - picture])
                self.assertEqual(int(r["zero_tail_frames"]), 0 if sound == picture else 1440)
                self.assertEqual(r["pcm_byte_order"], "little" if r["arm"] == "prior-old" else "big")
                phase = int(r["phase_mod_8192"]) if r["phase_mod_8192"] else None
                self.assertEqual(r["periodic"], str(phase is not None))
                report = dict(
                    sha256=r["mp4_sha256"], video_payload_sha256=r["avc_sha256"],
                    video_sample_count=n, first_video_payload_offset=int(r["first_video_offset"]),
                    video_payload_bytes=int(r["avc_bytes"]), edit_list_offset=int(r["edit_list_offset"]),
                    first_packet_pts=-1001, host_discard_packets=1, sync_sample_count=int(r["sync_samples"]),
                    movie_ticks=max(sound, picture), video_ticks=picture, sound_ticks=sound,
                    excess_ticks=sound - picture, video_chunks=chunks, pcm_chunks=audio,
                    metadata_chunks=chunks, pcm_payload_sha256=r["pcm_sha256"], pcm_byte_order=r["pcm_byte_order"],
                    zero_tail_frames=int(r["zero_tail_frames"]), oscillator_periodic=phase is not None,
                    initial_phase_frames=phase, displayed=n - 1, unedited=n,
                    yuv420p_sha256="00d2ed0a6c04c0d97f3a8085194d956a6892c87f1657ae422307dbd924f68040",
                )
                text = json.dumps(report, sort_keys=True, indent=2) + "\n"
                self.assertEqual(timeline.sha256(text.encode()), r["report_sha256"])

    def test_separate_empty_entries_model_writes_and_complete_files(self):
        tracks = {r["run"]: r for r in self.rows("tracks")}
        clocks = self.rows("clocks")
        self.assertEqual(len(tracks), len(clocks) + 30 - 5)
        empty = {r["run"] for r in clocks if not int(r["mp4_bytes"])}
        self.assertEqual(empty, {"a3-L0R48", "a3-L1R48", "a4-ORIGINAL", "o1-stock", "o2-off"})
        for r in clocks:
            with self.subTest(run=r["run"]):
                if r["observation"] != "wbi":
                    n = int(r["retained_count"])
                    self.assertEqual(int(r["retained_stop"]), (n * 3003 // 2) * 8 // 15)
                if r["observation"] == "logged":
                    end = int(r["emitted"])
                    self.assertEqual(r["retained_stop"], r["requested"])
                    if r["stop_path"] == "precise":
                        gap = end - int(r["position"])
                        self.assertTrue(0 < gap <= 1105920 // 4)
                        self.assertEqual(end, int(r["requested"]))
                        self.assertEqual((gap - 1) % 1440 + 1, int(r["final_au"]))
                    else:
                        self.assertEqual(r["stop_path"], "fallback")
                        self.assertEqual(int(r["position"]) + 1440, end)
                if r["run"] in empty:
                    self.assertNotIn(r["run"], tracks)
                    self.assertEqual((r["xml_bytes"], r["xml_sha256"], r["settled"]), ("0", "", "2 2 2"))
                    self.assertEqual(r["mp4_sha256"], timeline.sha256(b""))
                    continue
                clip = tracks[r["run"]]
                self.assertEqual(clip["acquisition_sha256"], r["capture_sha256"])
                self.assertEqual(clip["mp4_sha256"], r["mp4_sha256"])
                self.assertEqual(clip["coded"], r["xml_duration"])
                if r["retained_count"]:
                    self.assertEqual(clip["coded"], r["retained_count"])
                if r["emitted"]:
                    self.assertEqual(clip["pcm_frames"], r["emitted"])

    def test_measured_spans_distinguish_timer_slip_and_absolute_deadlines(self):
        runs = {r["name"]: r for r in self.rows("periods")}
        self.assertEqual(set(runs), {"a6-L1AUTO", "a7-AA", "a7-AR", "a7-RA", "a7-RR"})
        for name, row in runs.items():
            r = {k: int(v) for k, v in row.items() if k != "name" and v}
            self.assertEqual(round((r["last"] - r["first"]) / r["periods"]), r["mean_frame_ns"])
            self.assertEqual(r["before_pcm"], r["before"] * 1440)
            self.assertEqual(r["requested"], r["pictures"] * 4004 // 5)
            if name.startswith("a7-"):
                self.assertEqual(r["vd_skip"] + r["vd_duplicate"] + r["vd_rebases"] + r["atick_rebases"], 0)
                self.assertEqual(r["vd_span"] + r["last_phase"] - r["first_phase"], r["last"] - r["first"])
                self.assertEqual(r["vd_steps"], r["pictures"] - 1)
                self.assertEqual(r["atick_steps"], r["before"] - 1)
                for kind, prefix, period in zip(name[-2:], ("vd", "atick"), (33367000, 60000000), strict=True):
                    drift = r[prefix + "_span"] - period * r[prefix + "_steps"]
                    if kind == "A":
                        self.assertLess(abs(drift), period)
                    else:
                        self.assertGreater(drift, 700000000)
