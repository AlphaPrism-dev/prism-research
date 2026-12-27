"""Inputs, counterexamples and opt-in linked CPU checks for E1300027."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import struct
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import _avcam_sa_position as position
from tools.research import _avcam_sa_trace as trace
from tools.research import avcam_sa_handoff as handoff

RUNS = PROJECT_ROOT / "docs/evidence/manifests/1300027-sa-zoom-runs.tsv"
DEV = os.environ.get("PRISM_ZOOM_DEV")
CAPTURES = os.environ.get("PRISM_ZOOM_P55")
P74 = os.environ.get("PRISM_ZOOM_P74")
TERMINAL = os.environ.get("PRISM_ZOOM_TERMINAL")
POSITIONS = PROJECT_ROOT / "docs/evidence/manifests/1300032-aip-position-runs.tsv"


def stamp(result):
    return hashlib.sha256((json.dumps(result, sort_keys=True, indent=2) + "\n").encode()).hexdigest()


def probe(name, count=1):
    pc, _ = trace.definitions()[name]
    regs = {f"r{i}": "0x00000000" for i in range(13)}
    regs.update(sp="0x61000000", lr="0x01000001", pc=f"0x{pc:08x}", cpsr="0x00000030")
    return {"type": "probe_hit", "id": name, "va": regs["pc"], "cpu": 0, "hit": count, "regs": regs}


def decode(*events):
    return list(trace.events("".join(json.dumps(e) + "\n" for e in events).encode()))


class InputChecks(unittest.TestCase):
    def test_capture_metadata(self):
        opts = {"mode": "hd", "count": 2, "cold": True, "profile": "p55"}
        doc = {"args": opts, "exit": 0, "boot": {"sequencer": {"step": 42}},
               "finished": "2026-12-27T16:07:12+00:00", "arm": 1, "qemu": "f" * 64, "phase": "off",
               "manifest": trace.PACKAGE, "cap": 95_000, "sa_properties": {"3": [True, True, 0xF35C0000]}}
        self.assertIs(trace.check_header(doc), True)
        for field in ({"exit": False}, {"finished": "incomplete"}, {"cap": 100}, {"phase": "odd"},
                      {"qemu": "unverified"}, {"manifest": "e" * 64}, {"arm": True}, {"arm": 0},
                      {"args": dict(opts, mode="4k24")}, {"args": dict(opts, count=True)}):
            with self.subTest(field=field), self.assertRaises(ValueError):
                trace.check_header({**doc, **field})

    def test_exact_conditional_inputs(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            with self.assertRaisesRegex(ValueError, "unpack_firmware"):
                handoff.ensure_ready(folder)
            with self.assertRaisesRegex(ValueError, "together"):
                handoff.exercise(folder, folder / "unused", None)
            with self.assertRaisesRegex(ValueError, "together"):
                handoff.exercise(folder, None, "a" * 64)

    def test_only_the_uncached_boot_arguments(self):
        self.assertEqual(handoff.specs(b"kemco memrsv=2:uc\n* memrsv=3:uc\nx memrsv=4 memrsv=5:uc\n"), [b"5:uc"])

    def test_profile_and_ledger(self):
        definitions = trace.definitions()
        self.assertEqual(len({pc for pc, _ in definitions.values()}), 64)
        self.assertEqual(definitions["stored"][0], 0x63D661A8)
        self.assertEqual(definitions["read_flag"][0], 0x63D661BE)
        self.assertEqual(definitions["stored"][1], [("r0", i, 128) for i in range(0, 512, 128)])
        with RUNS.open(encoding="ascii") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len({r["capture_sha256"] for r in rows}), 6)
        self.assertEqual(sum(int(r["requests"]) for r in rows), 29)
        self.assertEqual(sum(int(r["close_packets"]) for r in rows), 14)

    def test_missing_event_address_and_short_read(self):
        vd = probe("vdpre")
        hit = probe("stored")
        hit["deref"] = [{"addr": f"0x{i:08x}", "hex": "a5" * 128} for i in range(0, 512, 128)]
        self.assertEqual(b"".join(decode(vd, hit)[1].data), b"\xa5" * 512)
        with self.assertRaisesRegex(ValueError, "Trace line"):
            decode(vd, {**hit, "va": "0x63d661ac"})
        with self.assertRaisesRegex(ValueError, "Trace line"):
            decode(vd, {**hit, "deref": hit["deref"][:-1]})
        hit["deref"][0]["addr"] = "0x00000004"
        with self.assertRaisesRegex(ValueError, "Trace line"):
            decode(vd, hit)
        hit["deref"][0].update(addr="0x00000000", hex="00" * 127)
        with self.assertRaisesRegex(ValueError, "Trace line"):
            decode(vd, hit)

    def test_missed_hits_and_frame_gaps(self):
        vd = probe("vdpre")
        with self.assertRaisesRegex(ValueError, "counter"):
            decode(vd, vd)
        with self.assertRaisesRegex(ValueError, "continuous VD"):
            decode(vd, probe("vdpre", 2))
        with self.assertRaisesRegex(ValueError, "event cap"):
            decode(probe("im_start"))
        with self.assertRaisesRegex(ValueError, "complete trace"):
            list(trace.events(json.dumps(vd).encode()))


class PositionChecks(unittest.TestCase):
    def test_positions_profile_keeps_the_older_trace_independent(self):
        sites = trace.definitions(positions=True)
        self.assertEqual(len(sites), 45)
        self.assertEqual(sites["observed"][0], 0x639EF228)
        self.assertEqual(sites["saved_wp"][0], 0x639EF242)
        self.assertEqual(sites["saved_base"][0], 0x639EF286)
        self.assertEqual(len(trace.definitions()), 64)
        self.assertNotIn("saved_wp", trace.definitions())
        for status in (0x1004, 0x1003, 0):
            path = position.request_path(status)
            self.assertEqual(path[:3], ["signal", "request", "get_ap"])
            self.assertTrue(set(path) <= set(sites))
            self.assertEqual(path[-2:], ["reply", "configured"])
            self.assertEqual("wp0" in path, status == 0)
            self.assertEqual("saved_base" in path, status == 0x1003)
        with self.assertRaises(ValueError):
            position.request_path(1)

    def test_interior_and_peer_bounds(self):
        base, length = position.RING, position.SIZE

        def data(offset):
            result = bytearray(512)
            result[:8] = position.pack(9, position.dsp.PARAM_PA)
            result[0x194:0x198] = position.pack(5)
            origin = base + offset
            peer = base + (offset + 3200) % length
            result[0x1C4:] = position.pack(
                9, 1, 0, base, length, origin, origin, base + 64, peer, base, length, origin, origin, 2, 0
            )
            return result

        for offset in (4, 6408, length // 2, length - 4):
            self.assertEqual(position.validate_interior(data(offset)), base + offset)
        for offset in (-4, 0, 2, length, length + 4):
            with self.assertRaises(ValueError):
                position.validate_interior(data(offset))
        for field in (
            0,
            4,
            8,
            0x194,
            0x1C4,
            0x1C8,
            0x1CC,
            0x1D0,
            0x1D4,
            0x1D8,
            0x1DC,
            0x1E4,
            0x1E8,
            0x1EC,
            0x1F0,
            0x1F4,
            0x1F8,
            0x1FC,
        ):
            bad = data(6408)
            bad[field] ^= 4
            with self.subTest(field=hex(field)), self.assertRaises(ValueError):
                position.validate_interior(bad)

    def test_measured_positions_and_status_totals(self):
        with POSITIONS.open(encoding="ascii") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual({row["mode"] for row in rows}, {"hd", "4k30"})
        for row in rows:
            self.assertEqual(
                sum(int(row[k]) for k in ("ordinary", "initial", "inactive")), int(row["requests"])
            )
            self.assertEqual(int(row["control_windows"]), 7 * int(row["starts"]))
            self.assertEqual(len(row["first_advances"].split(",")), 6)
            for k, v in row.items():
                if k.endswith("_sha256"):
                    self.assertRegex(v, r"^[0-9a-f]{64}$")
        for key, total in (
            ("requests", 1289),
            ("ordinary", 1240),
            ("initial", 12),
            ("inactive", 37),
            ("windows", 3817),
            ("events", 44350),
            ("control_windows", 84),
        ):
            self.assertEqual(sum(int(row[key]) for row in rows), total)

    def test_terminal_requires_pinned_positions_input(self):
        for opts in ({"terminal_cycle": 3}, {"positions": True, "terminal_cycle": 3}):
            with self.assertRaisesRegex(ValueError, "terminal-cycle"):
                handoff.exercise(Path("absent"), None, None, **opts)
        for index in (0, 6, True):
            with self.assertRaisesRegex(ValueError, "cycle"):
                position.terminal(None, None, None, index)


@unittest.skipUnless(DEV, "set PRISM_ZOOM_DEV to the ILCE-6400 v2.00 dev tree")
class OriginalImages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev = Path(DEV)
        cls.receiver = handoff.Receiver(cls.dev, watched=True)

    def test_position_controls(self):
        result = handoff.exercise(self.dev, None, None, positions=True)
        self.assertEqual(stamp(result), "a01d31b9dfb67b2fc45a131b54aacb1b2d183d3f23aec09ddf29f5af9cef676c")
        rows = result["positions"]
        self.assertIsNone(rows["2/0/0/4"]["status"])
        self.assertEqual(rows["2/1/0/0"]["producer"], "0x3e842e28")
        self.assertEqual(rows["2/0/1/6408"]["producer"], "0x3e844988")
        self.assertEqual(rows["2/0/1/1105920"]["origin"], "0x3e950400")

    @unittest.skipUnless(P74, "set PRISM_ZOOM_P74 to the retained P74 receipts")
    def test_all_position_queries(self):
        with POSITIONS.open(encoding="ascii") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                manifest = Path(P74) / row["run"] / "capture.json"
                result = handoff.exercise(self.dev, manifest, row["capture_sha256"], positions=True)
                self.assertEqual(stamp(result), row["report_sha256"])

    @unittest.skipUnless(TERMINAL, "set PRISM_ZOOM_TERMINAL to the retained Zoom NR receipt")
    def test_same_rejected_inputs_under_two_original_scalar_programs(self):
        cap = Path(TERMINAL) / "capture.json"
        result = handoff.exercise(
            self.dev,
            cap,
            "05e9ace97aa00fa17ef6f5778e00f01f7c3a6b65709ebf3a9eaaacd81493546f",
            positions=True,
            terminal_cycle=3,
        )
        self.assertEqual(stamp(result), "ca96ed65c7105553811cd5bbcf5b4112c739f37aafb234d67fb34d27b720b0de")
        terminal = result["terminal"]
        self.assertFalse(terminal["originally_released"])
        self.assertEqual(terminal["offset"], 6408)
        self.assertEqual(terminal["terminal"][1], terminal["paired"][6408])
        self.assertEqual(len(terminal["paired"]), 7)
        self.assertEqual(len(terminal["controls"]), 8)

    def test_roundtrip(self):
        result = handoff.exercise(self.dev, None, None)
        self.assertEqual(stamp(result), "1869feb79442d4079c63603126f6a52bda3bb6f37c6f544e1f18092ef4344ed6")
        self.assertEqual(result["windows"], 796)
        self.assertEqual(result["close_accepts"], [3])
        self.assertEqual(result["restart_accepts"], [0, 3])
        self.assertEqual(result["packets"], 256)

    def test_first_and_second_bank_stores(self):
        for bank in (0, 1):
            share = handoff.dsp.fixture().change(0x1CC, bank).share
            after, index, value = self.receiver.cursor(share, 0x3E848000)
            self.assertEqual(index, 0x78 + bank)
            self.assertEqual(value, 0x3E848000)
            self.assertEqual(handoff.word(after, 4 * index), value)
            stack = struct.pack("<4I", 3, 0, 0x3E842400, 100)
            result, other, adjusted = self.receiver.cursor(after, value, arguments=stack)
            self.assertEqual(other, index)
            self.assertEqual(adjusted, value - 600)
            self.assertEqual(handoff.word(result, 4 * index), adjusted)

    def test_wrong_signal_and_token(self):
        for x in (0x103, 0x10003, 0x80000003, 0xFFFFFFFF):
            share = handoff.dsp.fixture().change(0x1F8, x).share
            self.assertEqual(self.receiver.receive(share, 9, closing=True), "pending")
        actual = self.receiver.direct(0xFE)
        self.assertEqual(actual[8:10], bytes([0xFE, 0xB2]))
        self.assertEqual(actual, self.receiver.receive(handoff.dsp.fixture().change(0x1F8, 3).share,
                                                      0xFE, closing=True))

    @unittest.skipUnless(CAPTURES, "set PRISM_ZOOM_P55 to the retained QEMU runs")
    def test_all_retained_input_and_output_digests(self):
        with RUNS.open(encoding="ascii") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                with self.subTest(run=row["run"]):
                    cap = Path(CAPTURES) / row["run"] / "capture.json"
                    result = handoff.exercise(self.dev, cap, row["capture_sha256"])
                    self.assertEqual(stamp(result), row["report_sha256"])
                    ref = result["capture"]
                    self.assertEqual(ref["trace"], row["trace_sha256"])
                    self.assertEqual(ref["events"], int(row["events"]))
                    self.assertEqual(len(ref["sessions"]), int(row["sessions"]))
                    self.assertEqual(sum(len(s["pairs"]) for s in ref["sessions"]), int(row["requests"]))

    @unittest.skipUnless(CAPTURES, "set PRISM_ZOOM_P55 to the retained QEMU runs")
    def test_intervening_producer_and_packet_are_required(self):
        root = Path(CAPTURES) / "m56-60"
        with RUNS.open(encoding="ascii") as f:
            row = next(r for r in csv.DictReader(f, delimiter="\t") if r["run"] == root.name)
        doc = json.loads(handoff.pinned(root / "capture.json", None, row["capture_sha256"]))
        hits = list(trace.events(handoff.pinned(root / "tcg.jsonl", None, row["trace_sha256"])))
        start, end = [i for i, h in enumerate(hits) if h.name == "share"][:2]
        group = hits[start:end]
        hashes = next(s["hashes"] for s in doc["samples"] if s["tag"] == "c1record")

        def window(pa, length):
            return handoff.pinned(root / f"c1record-{pa:x}.bin", length, hashes[hex(pa)])

        post = next(i for i, h in enumerate(group) if h.name == "stored" and h.regs["r5"] == 2)
        for label in ("active_index", "cursor_write", "alternate_args", "alternate_write", "read_flag",
                      "close_send", "sa_close"):
            i = next(i for i, h in enumerate(group) if i > post and h.name == label)
            with self.subTest(removed=label), self.assertRaises(ValueError):
                trace.replay_session(self.receiver, group[:i] + group[i + 1:], window, True)
        i = next(i for i, h in enumerate(group) if i > post and h.name == "read_flag")
        chunks = list(group[i].data)
        chunks[1] = bytes([chunks[1][0] ^ 1]) + chunks[1][1:]
        changed = replace(group[i], data=tuple(chunks))
        with self.assertRaisesRegex(ValueError, "512 bytes"):
            trace.replay_session(self.receiver, group[:i] + [changed] + group[i + 1:], window, True)
