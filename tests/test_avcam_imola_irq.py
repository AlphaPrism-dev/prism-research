"""P75 event, result and OS message controls. Private replay requires explicit paths."""

import csv
import json
import os
import unittest
from dataclasses import replace
from pathlib import Path

from tools.research import avcam_imola_irq as irq

LEDGER = irq.PROFILE.with_name("1300033-imola-irq-runs.tsv")
Hit = irq.capture.Hit


def runs():
    with LEDGER.open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def trace(words):
    return b"".join(irq.results.LOG + word + b"\n" for word in words)


def osal():
    body = bytes(range(76))
    return [
        Hit(1, {"r0": 0x1004, "sp": 0x1000}, body),
        Hit(2, {"r0": 0x6800F3, "r1": 0xFEC, "r2": 76, "r3": 1, "r4": 0x1004, "sp": 0xFE8}, body),
        Hit(3, {"r0": 0, "sp": 0xFE8}, irq.pack(0x7000)),
        Hit(4, {"r0": 0x6800F3, "r1": 0x7000, "sp": 0xFE8}, body),
        Hit(5, {"r0": 0}, b""),
    ]


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.events = [
            b"boot_done IRQ58 (status=0x00000100 mask=0x000001f0)",
            b"res_done core=0 idx=0 type=0x01 slot=0x81d80140",
            b"result notice core=0 last=0",
            b"res_done core=0 idx=1 type=0x02 slot=0x81d80180",
            b"res_done core=0 idx=2 type=0x03 slot=0x81d801c0",
            b"result ack core=0 last=0",
            b"result notice core=0 last=2",
            b"result ack core=0 last=2",
            b"VCD held after END",
        ]
        self.entries = [(0, i, i + 1, 0x81D80140 + i * 64) for i in range(3)]

    def groups(self, events, boot=True, batch=True):
        return irq.notification_groups(trace(events), self.entries, boot, batch)

    def test_grouped_and_individual_publication(self):
        self.assertEqual(self.groups(self.events), [(0, 1), (1, 3)])
        legacy = [line for line in self.events if not line.startswith(b"result ")]
        legacy[0] = legacy[0].replace(b"00000100", b"00000010")
        self.assertEqual(self.groups(legacy, False, False), [(0, 1), (1, 2), (2, 3)])
        for events, boot, batch in ((legacy, True, False), (legacy, False, True), (self.events, True, False)):
            with self.assertRaises(ValueError):
                self.groups(events, boot, batch)

    def test_a_missing_or_repeated_event_cannot_be_filled(self):
        for i in range(len(self.events)):
            for change in ([], self.events[i : i + 1] * 2):
                with self.subTest(i=i, length=len(change)), self.assertRaises(ValueError):
                    self.groups(self.events[:i] + change + self.events[i + 1 :])

    def test_group_endpoint_and_word_must_match(self):
        for i, old, new in (
            (2, b"core=0", b"core=1"),
            (3, b"80180", b"80140"),
            (5, b"last=0", b"last=1"),
            (6, b"last=2", b"last=1"),
            (7, b"last=2", b"last=258"),
        ):
            changed = list(self.events)
            changed[i] = changed[i].replace(old, new)
            with self.assertRaises(ValueError):
                self.groups(changed)
        first = self.events.copy()
        first[2], first[3] = first[3], first[2]
        with self.assertRaisesRegex(ValueError, "first notification"):
            self.groups(first)

    def test_cpu_and_order_are_part_of_the_irq(self):
        entry = Hit(1, {"r0": 58, "r1": 0x639BABF1}, b"", 1)
        selected = Hit(2, {}, b"", 1)
        events = irq.Interrupts({"entry": [entry], "selected": [replace(selected, cpu=0)]})
        events.take("entry")
        with self.assertRaisesRegex(ValueError, "CPU changed"):
            events.take("selected")
        events = irq.Interrupts({"entry": [entry], "selected": [selected]})
        events.take("entry")
        with self.assertRaisesRegex(ValueError, "Expected IRQ pending"):
            events.take("pending")
        with self.assertRaisesRegex(ValueError, "Wrong interrupt"):
            irq.Interrupts({"entry": [replace(entry, regs=entry.regs | {"r0": 59})]}).take("entry")

    def test_allocation_result_and_all_message_bytes(self):
        self.assertEqual(irq.check_osal(*osal()), 0x7000)
        for i, field, value in (
            (0, "r0", 0x1000),
            (1, "r0", 0x6800F4),
            (1, "r2", 72),
            (2, "r0", 1),
            (3, "sp", 0xFEC),
            (3, "r1", 0x7004),
            (4, "r0", 1),
        ):
            items = osal()
            items[i] = replace(items[i], regs=items[i].regs | {field: value})
            with self.assertRaises(ValueError):
                irq.check_osal(*items)
        for i in (0, 1, 2, 3):
            items = osal()
            items[i] = replace(items[i], data=items[i].data[:-1] + b"\xa5")
            with self.assertRaises(ValueError):
                irq.check_osal(*items)

    def test_wrap_and_boot_cursors(self):
        self.assertEqual(irq.cursor_state([0] * 4, False), (bytes(8), bytes(32)))
        self.assertEqual(irq.cursor_state([0] * 4, True), (b"\xff" * 8, bytes(32)))
        self.assertEqual(
            irq.cursor_state([1, 302, 0, 0], True), (b"\x00\x2d\xff\xff" * 2, irq.pack(1, 0, 0, 0) * 2)
        )
        with self.assertRaises(ValueError):
            irq.cursor_state([1, 0, 0, 0], False)

    def test_ledger_preserves_policy_matrix_and_all_totals(self):
        rows = runs()
        self.assertEqual(len(rows), 9)
        self.assertEqual(len({r["capture_sha256"] for r in rows}), 9)
        matrix = [r for r in rows if r["mode"] == "hd" and r["channel"] == "0"]
        self.assertCountEqual(
            [(r["boot_mailbox"], r["result_batching"]) for r in matrix],
            [(a, b) for a in ("on", "off") for b in ("on", "off")],
        )
        for column in (
            "packets_sha256",
            "raw_sha256",
            "translated_sha256",
            "reports_sha256",
            "sample_sha256",
        ):
            self.assertEqual(len({r[column] for r in matrix}), 1)
        self.assertEqual(len({r["mp4_sha256"] for r in matrix}), 4)
        self.assertEqual(len({r["os_messages_sha256"] for r in matrix}), 2)
        totals = {
            "pictures": 915,
            "commands": 1875,
            "results": 1857,
            "notifications": 1850,
            "interrupts": 1859,
            "messages": 1866,
            "overlap": 1440,
            "overwritten": 46,
            "sample_bytes": 180610982,
            "decoded_bytes": 5505408000,
            "picture_windows": 4701,
            "events": 106613,
        }
        for key, total in totals.items():
            self.assertEqual(sum(int(r[key]) for r in rows), total, key)
        for row in rows:
            n = int(row["pictures"])
            self.assertEqual(int(row["results"]), 2 * n + 3)
            self.assertEqual(int(row["messages"]), 2 * n + 4)
            self.assertEqual(int(row["notifications"]), 2 * n + 3 - int(row["result_batching"] == "on"))
            self.assertEqual(int(row["interrupts"]), int(row["notifications"]) + 1)
        sites = irq.capture.parse_sites(irq.PROFILE.read_text().splitlines(), 64)
        self.assertLessEqual(irq.IRQ_SITES, sites.keys())


@unittest.skipUnless(
    os.environ.get("PRISM_IMOLA_IRQ") and os.environ.get("PRISM_IMOLA_DEV"),
    "Set PRISM_IMOLA_IRQ and PRISM_IMOLA_DEV for the P75 captures",
)
class PrivateRuns(unittest.TestCase):
    def test_all_nine_archives(self):
        images = irq.ensure_ready(Path(os.environ["PRISM_IMOLA_DEV"]))
        base = Path(os.environ["PRISM_IMOLA_IRQ"])
        for row in runs():
            with self.subTest(capture=row["capture"]):
                result = irq.compare(
                    images,
                    base / row["capture"] / "capture.json",
                    row["capture_sha256"],
                    row["channel"] == "0",
                    row["boot_mailbox"] == "on",
                    row["result_batching"] == "on",
                )
                encoded = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
                self.assertEqual(irq.sha(encoded), row["verifier_sha256"])
                self.assertEqual(result["raw_sha256"], row["raw_sha256"])
                self.assertEqual(result["messages"]["messages_sha256"], row["os_messages_sha256"])
                self.assertEqual(result["media"]["sample_sha256"], row["sample_sha256"])
