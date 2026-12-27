"""Independent schedule, slot and notification checks for E3600035."""

import csv
import hashlib
import os
import struct
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import vcdcodec_observed_ring as observed

LEDGER = PROJECT_ROOT / "docs/evidence/manifests/3600035-vcdcodec-observed-ring.tsv"


class ObservedRingTests(unittest.TestCase):
    def setUp(self):
        layout = bytearray(64)
        struct.pack_into("<I", layout, 28, 0x81D80140)
        struct.pack_into("<I", layout, 36, 0x81D84180)
        self.layout = bytes(layout)
        self.packets = [bytes((1, 1, k)) + bytes(61) for k in (1, 2, 3)]
        self.returns = [(1, 0x80000000), (1, 0x80000002)]
        self.events = [
            b"res_done core=1 idx=0 type=0x01 slot=0x81d84180",
            b"res_done core=1 idx=1 type=0x02 slot=0x81d841c0",
            b"res_done core=1 idx=2 type=0x03 slot=0x81d84200",
            b"result ack core=1 last=0",
            b"result ack core=1 last=2",
        ]

    def schedule(self, events, returns=None, batch=True):
        log = b"".join(observed.LOG + e + b"\n" for e in events)
        return observed.schedule(
            log, self.layout, self.packets, self.returns if returns is None else returns, batch
        )

    def test_batch_and_independent_source_orders(self):
        self.assertEqual(self.schedule(self.events), (True, True, True, False, False))
        changed = self.events.copy()
        changed.insert(2, changed.pop(3))
        self.assertEqual(self.schedule(changed), (True, True, False, True, False))
        returns = [(1, 0x80000000 | i) for i in range(3)]
        self.assertEqual(self.schedule(self.events[:3], returns, False), (True, False) * 3)
        with self.assertRaises(observed.Mismatch):
            self.schedule(self.events, returns, False)

    def test_drop_duplicate_or_change_a_record(self):
        for i in range(len(self.events)):
            for change in ([], self.events[i : i + 1] * 2):
                with self.assertRaises(observed.Mismatch):
                    self.schedule(self.events[:i] + change + self.events[i + 1 :])
        for index, old, new in (
            (0, b"0x01", b"0x02"),
            (1, b"idx=1", b"idx=0"),
            (2, b"1d84200", b"1d84240"),
            (3, b"core=1", b"core=0"),
            (4, b"last=2", b"last=258"),
        ):
            changed = self.events.copy()
            changed[index] = changed[index].replace(old, new)
            self.assertNotEqual(changed, self.events)
            with self.assertRaises(observed.Mismatch):
                self.schedule(changed)

    def test_actual_return_word_is_mandatory(self):
        for returns in ([], [(1, 0), (1, 2)], self.returns[::-1], self.returns + [(1, 0x80000001)]):
            with self.assertRaises(observed.Mismatch):
                self.schedule(self.events, returns)

    def test_input_identity_precedes_cpu_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with self.assertRaisesRegex(observed.Mismatch, "unpack_firmware"):
                observed.ensure_ready(directory / "missing", directory)
            with self.assertRaisesRegex(observed.Mismatch, "E1300033"):
                observed.load(directory, next(iter(observed.ARCHIVES.values())))
            (directory / "capture.json").write_bytes(b"{}")
            with self.assertRaisesRegex(observed.Mismatch, "SHA-256"):
                observed.load(directory, next(iter(observed.ARCHIVES.values())))

    def test_reconstruct_both_index_streams_without_the_private_archives(self):
        with LEDGER.open(encoding="ascii", newline="") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertCountEqual([row["capture"] for row in rows], observed.ARCHIVES)
        for row in rows:
            group, n, _, batch, _, digest = observed.ARCHIVES[row["capture"]]
            self.assertEqual(
                (row["writer_sha256"], int(row["pictures"]), int(row["channel"])), (digest, n, group)
            )
            counts = [1, 0]
            counts[group] += 2 * n + 2
            self.assertEqual([int(row[k]) for k in ("posted_0", "posted_1")], counts)
            self.assertEqual(int(row["retained"]), sum(min(256, k) for k in counts))
            if max(counts) <= 256:
                self.assertEqual(row["writer_sha256"], row["terminal_sha256"])
            streams = [
                (g, i & 255)
                for g, count in enumerate(counts)
                for i in range(count)
                if not (batch and g == group and i == count - 2)
            ]
            self.assertEqual(len(streams), int(row["notifications"]))
            for mask, key in ((0x20000000, "signals_sha256"), (0x80000000, "returns_sha256")):
                data = b"".join(struct.pack("<II", g, mask | i) for g, i in streams)
                self.assertEqual(hashlib.sha256(data).hexdigest(), row[key])
            states = [
                int(row[k]) for k in ("idle_to_one", "one_to_idle", "one_to_two", "two_to_one", "two_to_two")
            ]
            self.assertEqual(states, [n + 2, n + 2, n, n, 1] if batch else [2 * n + 3, 2 * n + 3, 0, 0, 0])
            self.assertEqual(int(row["peak_unread"]), 3 if batch else 1)


@unittest.skipUnless(
    os.environ.get("PRISM_IMOLA_IRQ") and os.environ.get("PRISM_IMOLA_DEV"),
    "Set PRISM_IMOLA_IRQ and PRISM_IMOLA_DEV to the P75 archive and dev tree",
)
class ArchivedRuns(unittest.TestCase):
    def test_return_paths_at_both_conditional_origins(self):
        dev = Path(os.environ["PRISM_IMOLA_DEV"])
        raw, clips = observed.ensure_ready(
            dev / "nflasha15_unpacked/codec/vcd_firmware.bin", Path(os.environ["PRISM_IMOLA_IRQ"])
        )
        report = observed.verify(raw, clips)
        with LEDGER.open(encoding="ascii", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                run = report[row["capture"]]
                self.assertEqual(run["notifications"], run["returns"])
                for key in ("writer_sha256", "terminal_sha256", "signals_sha256", "returns_sha256"):
                    self.assertEqual(run[key], row[key])
