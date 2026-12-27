"""Constructed P62, MP4 and buffer controls. Optional local updater and full-system receipts."""

from __future__ import annotations

import csv
import json
import os
import struct
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from project_paths import PROJECT_ROOT
from tools.research import _avcam_imola_capture as capture
from tools.research import _avcam_imola_media as media
from tools.research import _avcam_imola_results as results
from tools.research import avcam_imola_picture as arm

LEDGER = PROJECT_ROOT / "docs/evidence/manifests/1300028-imola-runs.tsv"
STRIPES = PROJECT_ROOT / "docs/evidence/manifests/1300029-ccnr-runs.tsv"
LUMA = PROJECT_ROOT / "docs/evidence/manifests/1300030-static-luma-runs.tsv"
COLD = PROJECT_ROOT / "docs/evidence/manifests/1300031-imola-create-runs.tsv"
DEV = os.environ.get("PRISM_IMOLA_DEV")
ROOT = os.environ.get("PRISM_IMOLA_P62")


def event(name, hit=1):
    pc, specs = capture.definitions()[name]
    regs = {f"r{i}": "0x00000000" for i in range(13)}
    regs.update(sp="0x61000000", lr="0x01000001", pc="0x635c9000", cpsr="0x00000030")
    reads = [{"addr": f"0x{int(regs[reg], 16) + off:08x}", "hex": "00" * size} for reg, off, size in specs]
    return {
        "type": "probe_hit",
        "id": name,
        "va": f"0x{pc:08x}",
        "cpu": 2,
        "hit": hit,
        "regs": regs,
        "deref": reads,
    }


def parse(*rows):
    return capture.events(b"".join(json.dumps(r).encode() + b"\n" for r in rows))


def box(kind, data):
    return struct.pack(">I4s", 8 + len(data), kind) + data


def movie(position=8):
    # Two four-byte payloads in one chunk. The parser needs only these boxes.
    config = bytes.fromhex("0164002affe100046764002a0100026880")
    entry = box(b"avc1", bytes(78) + box(b"avcC", config))
    table = box(b"stsd", bytes(8) + entry)
    table += box(b"stsz", struct.pack(">5I", 0, 0, 2, 4, 4))
    table += box(b"stsc", struct.pack(">5I", 0, 1, 1, 2, 1))
    table += box(b"stco", struct.pack(">3I", 0, 1, position))
    video = box(b"hdlr", bytes(8) + b"vide") + box(b"minf", box(b"stbl", table))
    return box(b"mdat", b"abcdEFGH") + box(b"moov", box(b"trak", box(b"mdia", video)))


def spans():
    data = movie()
    samples, cfg = media.video(data, 2)
    ring = bytearray(196)
    reports = []
    for i, prefix in enumerate((cfg, bytes.fromhex("000000020950"))):
        a = i * 128
        ring[a : a + len(prefix)] = prefix
        ring[a + 64 : a + 68] = data[8 + 4 * i : 12 + 4 * i]
        rep = bytearray(140)
        struct.pack_into("<H", rep, 6, i)
        struct.pack_into("<II", rep, 12, arm.ES + a, len(prefix))
        struct.pack_into("<II", rep, 76, arm.ES + a + 64, 4)
        reports.append(rep)
    return data, ring, reports, samples, cfg, 30, len(cfg) + 6 + 8


class SourceInputs(unittest.TestCase):
    def test_static_decode_requires_selected_properties(self):
        with self.assertRaisesRegex(ValueError, "requires --ccnr-movie-stripes"):
            arm.exercise(Path("."), Path("capture.json"), "0" * 64, "off", True)

    def test_explicit_option_and_qmp_only_contract(self):
        opts = {"profile": "none", "unimp": False}
        doc = {
            "args": opts,
            "requested_ccnr": 0,
            "ccnr_stripes": False,
            "samples": [{"trace": 0}],
            "logs": {"codec.jsonl": "a" * 64},
        }
        self.assertFalse(capture.check_policy(doc, "off"))
        with self.assertRaisesRegex(ValueError, "requires a capture"):
            arm.exercise(Path("."), stripes="on")
        for selected in ("on", None):
            with self.assertRaises(ValueError):
                capture.check_policy(doc, selected)
        for alteration in (
            {"ccnr_stripes": 0},
            {"requested_ccnr": False},
            {"logs": {"tcg.jsonl": "7"}},
            {"samples": [{"trace": 75}]},
            {"cap": 95000},
        ):
            with self.assertRaises(ValueError):
                capture.check_policy({**doc, **alteration}, "off")

    def test_require_paired_input_and_pin(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            with self.assertRaisesRegex(ValueError, "unpack_firmware"):
                arm.ensure_ready(folder)
            for path, digest in ((None, "0" * 64), (folder / "missing", None)):
                with self.assertRaisesRegex(ValueError, "together"):
                    arm.exercise(folder, path, digest)

    def test_pin_and_length(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "receipt"
            p.write_bytes(b"test")
            self.assertEqual(arm.pinned(p, arm.sha(b"test"), 4), b"test")
            for h, n in ((arm.sha(b"test"), 3), ("0" * 64, 4)):
                with self.assertRaises(ValueError):
                    arm.pinned(p, h, n)

    def test_probe_layout_and_two_addresses(self):
        profile = capture.definitions()
        self.assertEqual(sum(len(s[1]) for s in profile.values()), 52)
        hits = parse(event("vdpre"), event("param"))
        self.assertEqual(len(hits["param"][0].data), 546)
        # Sampled PC is a block location, not the triggering instruction VA.
        self.assertNotEqual(hits["param"][0].regs["pc"], profile["param"][0])

    def test_refuse_probe_mutations(self):
        for key, value in (
            ("hit", True),
            ("cpu", 4),
            ("id", "other"),
            ("va", "0x635c9000"),
            ("type", "sample"),
            ("deref", []),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "Trace line"):
                parse(event("vdpre"), {**event("param"), key: value})
        for key, value in (("addr", "0x00000001"), ("hex", "00")):
            row = event("param")
            row["deref"][0][key] = value
            with self.assertRaisesRegex(ValueError, "RAM read"):
                parse(event("vdpre"), row)

    def test_incomplete_or_discontinuous(self):
        with self.assertRaisesRegex(ValueError, "Incomplete trace"):
            capture.events(b"{}")
        with self.assertRaisesRegex(ValueError, "Counter gap"):
            parse(event("vdpre"), event("vdpre", 3))
        with self.assertRaisesRegex(ValueError, "VD gap"):
            parse(event("vdpre"), event("vdpre", 2))

    def test_acquisition_ledger_totals(self):
        with LEDGER.open(encoding="ascii") as f:
            entries = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual({row["mode"] for row in entries}, set(capture.FORMATS))
        self.assertEqual(len({row["capture_sha256"] for row in entries}), 4)
        self.assertEqual(sum(int(row["pictures"]) for row in entries), 357)
        self.assertEqual(sum(int(row["sample_bytes"]) for row in entries), 100222209)


class AllocationChecks(unittest.TestCase):
    def test_explicit_cold_policy_and_matching_profile(self):
        for cold, profile in (("on", "p73"), ("off", "p72")):
            doc = {
                "requested_ccnr": 1,
                "ccnr_stripes": True,
                "cold_channel": cold == "on",
                "requested_cold": int(cold == "on"),
                "args": {"profile": profile, "unimp": True},
                "cap": 95000,
            }
            self.assertTrue(capture.check_policy(doc, "on", cold))
            for bad in (
                {"requested_cold": cold == "on"},
                {"cold_channel": int(cold == "on")},
                {"args": {"profile": "p62", "unimp": True}},
            ):
                with self.assertRaises(ValueError):
                    capture.check_policy(doc | bad, "on", cold)
            with self.assertRaisesRegex(ValueError, "Specify --cold-channel"):
                capture.check_policy(doc, "on")
        for bad in (True, False, 2, -1):
            with self.assertRaises(ValueError):
                arm.Route(bad)
        self.assertEqual(arm.Route(0).command, 0xA1D80100)
        self.assertEqual(arm.Route(1).command, 0xA1D84140)

    def test_both_original_lock_calls_have_dedicated_probes(self):
        p62, p72, p73 = capture.definitions(), capture.definitions("off"), capture.definitions("on")
        self.assertEqual([len(x) for x in (p62, p72, p73)], [57, 64, 64])
        self.assertEqual(
            set(p72) - set(p62),
            {
                "create_ack",
                "chosen",
                "create_return",
                "system_read",
                "system_value",
                "channel_read",
                "channel_value",
            },
        )
        self.assertEqual({name for name in p72 if p72[name] != p73[name]}, {"lock", "relock"})
        self.assertEqual([d["lock"][0] for d in (p72, p73)], [0x639D2E0E, 0x639D2DEC])

    def test_cut_has_to_agree_with_the_observed_release(self):
        def hit(line, op=0):
            return capture.Hit(line, {}, bytes([0, op]) + bytes(62))

        raw = b"x\n" * 12
        hits = {
            "report": [hit(4)],
            "packet": [hit(3, 31), hit(10, 31)],
            "slot": [hit(1), hit(9, 35)],
            "system_door": [hit(i) for i in (1, 2, 3, 4, 7)],
        }
        for boundary, opcode in ((8, 31), (12, 31), (14, 35), (18, 35)):

            def read(op, n=boundary):
                return capture.slot_at_cut(raw, n, hits, 1, hit(1, op).data, arm.Route(0))

            self.assertEqual(read(opcode)["opcode"], hex(opcode))
            with self.assertRaises(ValueError):
                read(35 if opcode == 31 else 31)
        for boundary in (0, 1, 2, 7, 9, 20, len(raw), True):
            with self.assertRaises(ValueError):
                capture.slot_at_cut(raw, boundary, hits, 1, hit(1, 31).data, arm.Route(0))

    def test_lap_selection_has_no_synthesized_gap(self):
        entries = [(0, i % 256, 2, arm.BASE + (i % 256) * 64) for i in range(260)]
        blocks = [bytes((0, 0, 2, 0)) + arm.pack(i) + bytes(56) for i in range(260)]
        before = b"".join(blocks[:80]) + bytes(176 * 64)
        after = b"".join(blocks[256:] + blocks[4:256])
        actual, overlap = results.select_slots(entries, 80, before, after)
        self.assertEqual((actual, overlap), (blocks, 76))
        with self.assertRaisesRegex(ValueError, "Unobserved"):
            results.select_slots(entries, 3, before, after)
        for index in (2, 4 * 64 + 11, 79 * 64 + 63):
            changed = bytearray(before)
            changed[index] ^= 1
            with self.subTest(index=index), self.assertRaises(ValueError):
                results.select_slots(entries, 80, changed, after)

    def test_bus_history_rejects_bad_groups_orders_and_ordinals(self):
        def command(op):
            return bytes((0, op)) + bytes(62)

        calls = [
            results.LOG + results.command_line(i, command(op))
            for i, op in enumerate((13, 15, 30, 31, 35, 16, 17), 1)
        ]
        packets = [
            results.LOG
            + f"res_done core=0 idx={i} type=0x{k:02x} slot=0x{arm.BASE + 320 + 64 * i:08x}".encode()
            for i, k in enumerate((14, 0, 1, 2, 3))
        ]
        entries = [
            calls[0],
            packets[0],
            calls[1],
            calls[2],
            packets[1],
            calls[3],
            packets[2],
            packets[3],
            calls[4],
            packets[4],
            calls[5],
            calls[6],
            results.LOG + b"VCD held after END",
        ]
        hits = {
            name: [capture.Hit(i, {}, command(op))]
            for i, (name, op) in enumerate(
                (("init_packet", 13), ("create_packet", 15), ("start_packet", 30), ("packet", 31))
            )
        }
        retired = [command(op) for op in (35, 16, 17)]

        def inspect(events):
            return results.result_entries(b"\n".join(events), hits, retired, arm.Route(0))

        self.assertFalse(inspect(entries)[1])
        early = entries.copy()
        early[8], early[9] = early[9], early[8]
        self.assertTrue(inspect(early)[1])
        for i, bad in (
            (1, b""),
            (3, calls[1]),
            (7, packets[3].replace(b"idx=3", b"idx=2")),
            (9, packets[4].replace(b"core=0", b"core=1")),
            (12, b""),
        ):
            changed = entries.copy()
            changed[i] = bad
            with self.subTest(i=i), self.assertRaises(ValueError):
                inspect(changed)

    def test_published_allocation_totals(self):
        with COLD.open(encoding="ascii") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len(rows), 6)
        for row in rows:
            n = int(row["pictures"])
            self.assertEqual(int(row["responses"]), 2 * n + 3)
            self.assertEqual(int(row["system_reads"]) + int(row["channel_one_reads"]), 2 * n + 5)
            self.assertEqual(int(row["returns"]), 11 * n + 4)
            self.assertEqual(row["readback"], "0x80000000" if row["channel"] == "0" else "0x10000")
            self.assertEqual(
                row["slot"], "0x1f" if int(row["trace_line"]) < int(row["release_line"]) else "0x23"
            )
            for key, value in row.items():
                if key.endswith("_sha256"):
                    self.assertRegex(value, r"^[0-9a-f]{64}$")
        for key, expected in (
            ("pictures", 537),
            ("stereo_frames", 696696),
            ("sample_bytes", 137007625),
            ("arm_windows", 2811),
            ("result_windows", 2208),
            ("overlap", 842),
            ("overwritten", 46),
        ):
            self.assertEqual(sum(int(row[key]) for row in rows), expected)


class MediaChecks(unittest.TestCase):
    def test_both_edit_origins_and_content_are_checked(self):
        plane = bytes(range(16))
        digest = arm.sha(plane + b"\x80" * 8)

        def result(first, value=digest):
            return media.subprocess.CompletedProcess([], 0, f"0,{first},{first},1,24,{value}\n", "")

        def decode(records):
            with (
                patch.object(media.shutil, "which", return_value="ffmpeg"),
                patch.object(media.subprocess, "run", side_effect=records),
            ):
                return media.verify_decode(Path("fixture.mp4"), plane, 1)

        self.assertEqual(decode([result(0), result(1)])["yuv420p_sha256"], digest)
        for bad in (result(1, "0" * 64), result(0), media.subprocess.CompletedProcess([], 0, "", "")):
            with self.assertRaises(ValueError):
                decode([result(0), bad])
        with self.assertRaisesRegex(ValueError, "FFmpeg failed"):
            decode([result(0), media.subprocess.TimeoutExpired("ffmpeg", 120)])

    def test_static_ledger(self):
        with LUMA.open(encoding="ascii") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len(rows), 4)
        self.assertEqual({row["mode"] for row in rows}, set(capture.FORMATS))
        self.assertEqual(sum(int(row["pictures"]) for row in rows), 330)
        self.assertEqual(sum(int(row["sample_bytes"]) for row in rows), 88085309)
        self.assertEqual(sum(int(row["decoded_bytes"]) for row in rows), 2706048000)
        self.assertEqual(len({row["decoded_sha256"] for row in rows}), 2)

    def test_match_both_register_banks_independently(self):
        bases = [0x27000000, 0x277E9000]
        data = {}
        for side, base in enumerate((0xF3850000, 0xF3950000)):
            bank = bytearray(0x510)
            struct.pack_into("<4I", bank, 0x24, 1984, 2160, 1984, 540)
            fields = (
                (0xA0, side),
                (0xF8, 1856 * side),
                (0x46C, 7680),
                (0x4B0, 64 * (1 + side)),
                (0x4A4, bases[1 - side] + 1920 * side),
            )
            for off, val in fields:
                struct.pack_into("<I", bank, off, val)
            data[base] = bank
            data[base + 0x1C00] = arm.pack(1, 2 - side, *([0] * 10), side, 0, 0, 0)
            data[base + 0x2028] = arm.pack(1920, 540)
            data[base + 0x3028] = arm.pack(1920, 2160)

        def window(tag, pa, size):
            self.assertEqual((tag, len(data[pa])), ("c1record", size))
            return data[pa]

        self.assertEqual(media.registers(window, False, bases), [1, 0])
        for pa, off in ((0xF3850000, 0x4A4), (0xF3950000, 0xF8), (0xF3951C00, 4), (0xF3953028, 4)):
            before = data[pa]
            data[pa] = bytearray(before)
            data[pa][off] ^= 1
            with self.assertRaises(ValueError):
                media.registers(window, False, bases)
            data[pa] = before

    def test_separate_delimiter_and_payload(self):
        result = media.spans(*spans())
        self.assertEqual(result["sample_sha256"], arm.sha(b"abcdEFGH"))
        self.assertEqual((result["sample_bytes"], result["sps_pps_pairs"], result["delimiters"]), (8, 1, 1))
        self.assertEqual(result["outside_samples"], 20)

    def test_bounds_and_sample_count(self):
        for data, n in ((movie(4), 2), (movie(9), 2), (movie(), 1)):
            with self.assertRaises(ValueError):
                media.video(data, n)
        for config in (bytes(8), bytes(64), bytes.fromhex("0164002affe100046764002a0100036880")):
            with self.assertRaises(ValueError):
                media.configuration(config)

    def test_last_byte_in_each_region(self):
        for at in (0, 13, 67, 133, 195):
            inputs = spans()
            inputs[1][at] ^= 1
            with self.subTest(at=at), self.assertRaises(ValueError):
                media.spans(*inputs)

    def test_report_and_extent_mismatch(self):
        for at in (6, 12, 16, 76, 80):
            inputs = spans()
            inputs[2][1][at] ^= 1
            with self.subTest(at=at), self.assertRaises(ValueError):
                media.spans(*inputs)
        data, buf, reports, samples, cfg, period, count = spans()
        with self.assertRaisesRegex(ValueError, "Byte total"):
            media.spans(data, buf, reports, samples, cfg, period, count + 1)

    def test_alignment_gaps_are_outside_both_spans(self):
        inputs = spans()
        inputs[1][80] = 9
        altered = media.spans(*inputs)
        original = media.spans(*spans())
        self.assertEqual(altered["sample_sha256"], original["sample_sha256"])
        self.assertNotEqual(altered["es_sha256"], original["es_sha256"])

    def test_luma_bands(self):
        image = media.luma(16, 8)
        self.assertEqual(len(image), 128)
        self.assertEqual(image[0:16:2], bytes([235, 210, 170, 145, 106, 81, 41, 16]))
        self.assertEqual(image[96:112], bytes(range(0, 256, 17)))
        self.assertEqual(image[-16:], bytes([235, 16]) * 8)

    def test_post_close_discontinuity_is_retained(self):
        # A tiny height exercises the HD address formula without a firmware capture.
        def make(i, line):
            return capture.Hit(line, {"r3": 0xF3850400, "r0": 0x27000000 + 1920 * 8 * i}, b"")

        writes = [make(i, i + 1) for i in range(10)] + [make(1, 32)]
        hits = {
            "mbl": writes,
            "release": [make(0, 30)],
            "param": [capture.Hit(11, {}, bytes(12) + arm.pack(0x27000000))],
        }

        def window(tag, base, size):
            return bytes(size) if tag == "c1before" else media.luma(1920, 8)

        result = media.before_and_after(window, hits, 1920, 8)
        self.assertEqual(result["post_close_changes"], [[32, 0, 1]])
        writes[-1] = replace(writes[-1], line=29)
        with self.assertRaisesRegex(ValueError, "during recording"):
            media.before_and_after(window, hits, 1920, 8)


@unittest.skipUnless(DEV, "Set PRISM_IMOLA_DEV to the pinned updater dev directory")
class LocalWindows(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("PRISM_IMOLA_CREATE"), "Set PRISM_IMOLA_CREATE to the P72/P73 archive"
    )
    def test_allocation_and_result_ring_replays(self):
        root = Path(os.environ["PRISM_IMOLA_CREATE"])
        with COLD.open(encoding="ascii") as f:
            entries = list(csv.DictReader(f, delimiter="\t"))
        for row in entries:
            with self.subTest(run=row["run"]):
                source = root / row["run"] / "capture.json"
                result = arm.exercise(Path(DEV), source, row["capture_sha256"], "on", True, row["cold"])
                raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
                self.assertEqual(arm.sha(raw), row["report_sha256"])

    def test_original_retry_and_error_branches_and_channel_controls(self):
        images = arm.ensure_ready(Path(DEV))
        for index in (0, 1):
            route = arm.Route(index)
            cpu = arm.Encoder(images, watched=True, fill=0xA5, route=route)
            for observed, expected in (
                (0, None),
                (0x80003901, 255),
                (0x80FF2000, 255),
                (0x10000, 1),
                (0x80000000, 0),
            ):
                self.assertEqual(cpu.decode_create(observed), expected)
            post = cpu.send(bytes(524), bytes(64))
            self.assertEqual(post.command[:2], bytes([index, 0x1F]))
            self.assertEqual(arm.word(post.command, 16), route.first + 4096 - arm.ALIAS)
            changed = bytearray(post.command)
            changed[37] ^= 1
            with self.assertRaisesRegex(ValueError, "Stale packet"):
                cpu.retire(0x23, bytes(changed))
            release = cpu.retire(0x23, post.command)
            self.assertEqual(release[1], 0x23)
            self.assertEqual(release[2:], post.command[2:])

    @unittest.skipUnless(os.environ.get("PRISM_LUMA_CAPTURES"), "Set PRISM_LUMA_CAPTURES for E1300030")
    def test_movie_scene_replays(self):
        root = Path(os.environ["PRISM_LUMA_CAPTURES"])
        with LUMA.open(encoding="ascii") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                with self.subTest(run=row["run"]):
                    source = root / row["run"] / "capture.json"
                    result = arm.exercise(Path(DEV), source, row["capture_sha256"], "on", True)
                    raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
                    self.assertEqual(arm.sha(raw), row["report_sha256"])

    @unittest.skipUnless(os.environ.get("PRISM_CCNR_CAPTURES"), "Set PRISM_CCNR_CAPTURES for E1300029")
    def test_stripe_replays_and_neutral_encodings(self):
        root = Path(os.environ["PRISM_CCNR_CAPTURES"])
        controls = {}
        with STRIPES.open(encoding="ascii") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                with self.subTest(run=row["run"]):
                    source = root / row["run"] / "capture.json"
                    result = arm.exercise(Path(DEV), source, row["capture_sha256"], row["stripes"])
                    raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
                    self.assertEqual(arm.sha(raw), row["report_sha256"])
                    if row["profile"] == "none":
                        controls[row["stripes"]] = result["capture"]
        self.assertEqual(controls["on"]["media"]["sample_sha256"], controls["off"]["media"]["sample_sha256"])
        self.assertNotEqual(controls["on"]["ccnr"]["plane_sha256"], controls["off"]["ccnr"]["plane_sha256"])

    def test_controls(self):
        result = arm.exercise(Path(DEV))["controls"]
        self.assertEqual(result["windows"], 77)
        self.assertEqual(result["first_opa"], "0x81f0fa00")
        self.assertEqual(result["preserved_offsets"], [2, 3, 13, 14, 15, *range(56, 64)])

    @unittest.skipUnless(ROOT, "Set PRISM_IMOLA_P62 to the directory containing the four boot receipts")
    def test_private_replays(self):
        with LEDGER.open(encoding="ascii") as f:
            entries = list(csv.DictReader(f, delimiter="\t"))
        for row in entries:
            manifest = Path(ROOT) / row["run"] / "capture.json"
            with self.subTest(mode=row["mode"]):
                result = arm.exercise(Path(DEV), manifest, row["capture_sha256"])
                raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
                self.assertEqual(arm.sha(raw), row["report_sha256"])

    @unittest.skipUnless(ROOT, "Set PRISM_IMOLA_P62 to the directory containing the four boot receipts")
    def test_throw_out_a_replaced_picture_or_result(self):
        with LEDGER.open(encoding="ascii") as f:
            row = next(csv.DictReader(f, delimiter="\t"))
        log = Path(ROOT) / row["run"] / "tcg.jsonl"
        events = capture.events(arm.pinned(log, row["trace_sha256"], 96 << 20))
        images = arm.ensure_ready(Path(DEV))
        for label in ("picnode", "prior", "packet", "vcl", "report", "release"):
            target = "slot" if label == "prior" else label
            original = events[target][0]
            offset = {"picnode": 16, "prior": 13, "vcl": 4}.get(label, 6)
            data = bytearray(original.data)
            data[offset] ^= 1
            events[target][0] = replace(original, data=bytes(data))
            cpu = arm.Encoder(images, watched=True, fill=0x5A)
            with self.subTest(label=label), self.assertRaises(ValueError):
                capture.picture(events, 0, cpu)
            events[target][0] = original
