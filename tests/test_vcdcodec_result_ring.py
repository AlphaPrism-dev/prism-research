"""Independent byte-layout checks for E3600034. No updater or private captures are read."""

import csv
import hashlib
import struct
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import vcdcodec_result_ring as ring

LEDGER = PROJECT_ROOT / "docs/evidence/manifests/3600034-vcdcodec-result-ring.tsv"


class RingTests(unittest.TestCase):
    def test_require_the_four_stock_images(self):
        with tempfile.TemporaryDirectory() as temporary:
            missing = Path(temporary)
            with self.assertRaisesRegex(ring.Mismatch, "unpack_firmware"):
                ring.ensure_ready(missing, missing)

    def test_interrupt_lane_and_word_are_checked_before_delivery(self):
        writer = object.__new__(ring.ResultWriter)
        for group in (-1, 2, 4, True):
            with self.assertRaises(ring.Mismatch):
                ring.notice_io(group, 0)
        for lane, value in (
            (-1, 0x80000000),
            (2, 0x80000000),
            (6, 0x80000000),
            (0, 0x80000001),
            (4, 0),
            (5, 0x80000100),
        ):
            with self.assertRaises(ring.Mismatch):
                writer.mailbox_irq(lane, value)
        self.assertEqual(ring.notice_io(1, 256), (0x800E17CC, 0xBF044034, True, 0x20000000))

    def test_result_index_and_phase_each_wrap(self):
        for count, values in (
            (0, (255, 0)),
            (1, (0, 1)),
            (256, (255, 1)),
            (257, (0, 0)),
            (302, (45, 0)),
            (513, (0, 1)),
        ):
            self.assertEqual(ring.cursor(count), values)
        for n in (-1, True, 0.5):
            with self.assertRaises(ring.Mismatch):
                ring.cursor(n)

    def test_ring_pointers_describe_only_live_slots(self):
        self.assertEqual(ring.descriptor(0x10000, 256, 255), (0x10000, 0x4000, 0x14000, 0x10000, 0x13FC0))
        self.assertEqual(ring.descriptor(0x10000, 302, 302)[-2:], (0x10B80, 0x10B80))
        for pair in ((7, 8), (8, -1), (257, 1)):
            with self.assertRaises(ring.Mismatch):
                ring.descriptor(0x10000, *pair)
        self.assertEqual(ring.batch_lengths(1, True), [1])
        self.assertEqual(ring.batch_lengths(151, True), [1, 150])
        self.assertEqual(ring.batch_lengths(3, False), [1, 1, 1])
        for count in (0, -1, 256, True):
            with self.assertRaises(ring.Mismatch):
                ring.batch_lengths(count, True)

    def test_repeated_picture_keeps_a_distinct_serial(self):
        request = struct.pack("<BB2xBBH56x", 1, 31, 1, 0, 104)
        result = struct.pack("<III52x", 0x01010101, 0x01002000, 104 << 16)
        entry = ring.Diagnostic(256, request, result)
        self.assertEqual(entry.verify(1), struct.pack("<III52x", 0x01010101, 0x01002000, 104))
        for index in (0, 1, 2, 3, 4, 6, 7, 10, 63):
            changed = bytearray(result)
            changed[index] ^= 1
            with self.assertRaises(ring.Mismatch):
                replace(entry, record=bytes(changed)).verify(1)
        for bad in (
            replace(entry, ordinal=0),
            replace(entry, packet=request[:-1]),
            replace(entry, record=result[1:]),
            replace(entry, packet=request[:1] + b"\x23" + request[2:]),
        ):
            with self.assertRaises(ring.Mismatch):
                bad.verify(1)
        with self.assertRaises(ring.Mismatch):
            entry.verify(0)

    def test_result_batch_cannot_drop_or_reorder_positions(self):
        reader = object.__new__(ring.ResultReader)
        reader.group = 0
        first = ring.Diagnostic(0, b"", b"")
        for group in (
            [],
            [first, first],
            [first, replace(first, ordinal=2)],
            [replace(first, ordinal=1), first],
        ):
            with self.assertRaises(ring.Mismatch):
                reader.drain(0x20000000, group)
        with self.assertRaisesRegex(ring.Mismatch, "announced slot"):
            reader.drain(0x20000001, [first])

    def test_ledger_reconstructs_both_notification_schedules(self):
        with LEDGER.open(encoding="ascii", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        self.assertCountEqual([row["capture"] for row in rows], [*ring.opa.COLD_PINS, "repeat_m73_hd_off"])
        for row in rows:
            repeated = row["capture"] == "repeat_m73_hd_off"
            name = "m73-hd-off" if repeated else row["capture"]
            _, group, pictures, _, _ = ring.opa.CHANNEL_INPUTS[name]
            count = pictures + 1
            total = (2 if repeated else 1) * count
            self.assertEqual(
                [int(row[k]) for k in ("group", "rounds", "messages", "last_slot", "phase")],
                [group, total // count, total, (total - 1) & 255, int(total <= 256)],
            )
            records, requests = hashlib.sha256(), hashlib.sha256()
            for ordinal in range(total):
                command = ordinal % count
                picture = max(command - 1, 0)
                head = struct.pack("<BBBBHH", group, group, int(command > 0), 1, 0x2000, ordinal)
                records.update(head + struct.pack("<2xH52x", picture))
                preamble = struct.pack("<III", 0x05000000, 76, (group << 24) | 256)
                requests.update(preamble + head + struct.pack("<H54x", picture))
            self.assertEqual(records.hexdigest(), row["ring_sha256"])
            self.assertEqual(requests.hexdigest(), row["requests_sha256"])
            for name in ("immediate", "deferred"):
                positions = (
                    range(total)
                    if name == "immediate"
                    else [n for n in range(total) if n % count in (0, count - 1)]
                )
                signals = hashlib.sha256()
                for n in positions:
                    signals.update(struct.pack("<II", 0x20000000 + (n & 255), 0x80000000 + (n & 255)))
                self.assertEqual(len(positions), int(row[name]))
                self.assertEqual(signals.hexdigest(), row[name + "_sha256"])
