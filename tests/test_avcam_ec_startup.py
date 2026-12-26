"""Hermetic controls for the startup sample reader and the extra Unicorn policies."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest

from tests.test_avcam_ec_next_frame import fixture, mem, line
from tools.research import _avcam_ec_next_machine as machine
from tools.research import _avcam_ec_startup as flow, _avcam_ec_startup_log as log
from tools.research import _avcam_ec_startup_machine as boot, _avcam_ec_witness as w
from tools.research._avcam_ec_kernel import DATA, FRAME, GOT, SOURCE, VECTOR, WRITABLE
from tools.research._avcam_ec_ports import Pins


def hit(key, *values, reads=(), **registers):
    regs = {f"r{i}": hex(value) for i, value in enumerate(values)}
    return dict(type="probe_hit", id=key, va=hex(log.SITES[key]),
                regs=regs | {name: hex(v) for name, v in registers.items()}, deref=list(reads))


def payload(address, data):
    return dict(addr=hex(address), hex=data.hex())


def suppressed():
    rows = fixture()
    by_id = {r["id"]: r for r in rows}
    for key in ("first", "doneA", "second", "doneB"):
        rows.remove(by_id[key])
    index = rows.index(by_id["dispatch"])
    flags = b"\x01\x04" + bytes(33)
    rows[index:index] = [
        hit("flags", r4=0x6449D481, reads=[payload(0x6449DEF3, flags)]), hit("skip", r3=1),
    ]
    records = [by_id[key]["deref"][0] for key in ("doneA", "doneB")]
    by_id["dispatch"]["deref"] = [dict(x, hex=x["hex"][:32]) for x in records]
    index = rows.index(by_id["toggle"])
    rows[index:index] = [
        hit("before", r1=log.JOB, reads=[mem(log.JOB + 0x200, 0, 0), mem(log.JOB + 0x238, 256, 0)]),
        hit("gateB", r3=1), hit("recordEnd", r7=SOURCE, reads=records),
    ]
    return rows


def compare_retention(rows):
    result = w.witness(rows, 101, startup=True)
    log.later(rows, result)
    return result


def command_rows():
    address = 0x6888E58C
    packet = payload(address, pack("<HHIBB", 5, 0x402A, 0x80000069, 0, 0))
    return [hit("modeIn", address, 0x20002, reads=[packet]), hit("setAF", address, 0, reads=[dict(packet)]),
            hit("afResult", 0), hit("afWrite", r5=address, reads=[dict(packet)]), hit("afDone")]


class ObservationControls(unittest.TestCase):
    def test_trace_cut_needs_two_arm_markers(self):
        prefix = line(hit("hs", 90 << 8 | 3))
        segment = line(hit("reply3")) + line(hit("arm")) + line(hit("vdpre", 91))
        raw = prefix + segment + line(hit("arm"))
        phase, before, following = log.extract(raw, len(prefix), "l090")
        self.assertEqual((phase, len(before), len(following)), ("hs", 1, 2))
        for data, offset, role in ((raw, len(prefix), "b090"), (raw, len(prefix), "l091"),
                                   (raw, len(prefix) - 1, "l090"), (prefix + segment, len(prefix), "l090"),
                                   (raw.replace(b"0x63926104", b"0x63926106"), len(prefix), "l090")):
            with self.assertRaises(ValueError):
                log.extract(data, offset, role)

    def test_only_the_recorded_setter_can_supply_an_af_message(self):
        rows = command_rows()
        command = log.delivery(rows)
        self.assertEqual((command.address, len(command.packet)), (0x6888E58C, 10))
        self.assertIsNone(log.delivery([]))
        for data in (rows + rows, rows[::-1], rows[:-1], rows[1:], rows[:2] + rows[3:]):
            with self.assertRaises(ValueError):
                log.delivery(data)
        for index, key in ((0, "r0"), (0, "r1"), (1, "r0"), (1, "r1"), (2, "r0"), (3, "r5")):
            bad = deepcopy(rows)
            bad[index]["regs"][key] = "0x1111"
            with self.subTest(index=index, key=key), self.assertRaises(ValueError):
                log.delivery(bad)
        for index in (0, 1, 3):
            bad = deepcopy(rows)
            bad[index]["deref"][0]["hex"] = "05002a40690000800400"
            with self.assertRaises(ValueError):
                log.delivery(bad)

    def test_phase_three_binds_the_response_and_all_thirteen_slots(self):
        bank = log.REPLY_BANKS[0]
        rows = [hit("report"), hit("reportReady", r2=1, r4=3, r5=GOT, reads=[mem(VECTOR + 36, FRAME + 0x3268)]),
                hit("reply3", 3, 0x481, 0, bank, reads=[payload(bank, b"\x81\x04")]), hit("poll"),
                hit("match", log.SEQ, reads=[payload(log.SEQ + offset, bytes(size))
                                           for offset, size in ((0, 24), (24, 26), (50, 26))]),
                hit("assign", log.SEQ, 0x63E80F18, 36, 0x302, 14), hit("reportDone")]
        incoming, snapshot, assignment = log.earlier(rows, 95, "hs")
        self.assertEqual(incoming, ("reply3", 0x481, bank))
        self.assertEqual(len(snapshot[1]), 76)
        self.assertEqual(assignment[-2:], (0x302, 14))
        for i in (0, 1, 2, 3, 4, 6):
            with self.subTest(i=i), self.assertRaises((ValueError, KeyError)):
                log.earlier(rows[:i] + rows[i + 1:], 95, "hs")
        for index, read in ((1, 0), (2, 0), (4, 0), (4, 1), (4, 2)):
            bad = deepcopy(rows)
            bad[index]["deref"][read]["addr"] = "0x1234"
            with self.assertRaises(ValueError):
                log.earlier(bad, 95, "hs")

    def test_a_changed_tag_can_coincide_with_suppression(self):
        rows = suppressed()
        self.assertEqual(compare_retention(rows).pair, (42, 42))
        with self.assertRaises(ValueError):
            w.witness(rows, 101)
        pos = {e["id"]: e for e in rows}
        rows.remove(pos["hold"])
        pos["inputTag"]["deref"][0]["hex"] = "2b01"
        pos["tag"]["regs"]["r3"] = "0x2b"
        got = compare_retention(rows)
        self.assertEqual((got.pair, got.query, got.samples), ((42, 43), None, ()))

    def test_suppression_requires_branch_evidence_and_retained_records(self):
        rows = suppressed()
        for i in range(len(rows)):
            with self.subTest(skip=rows[i]["id"]), self.assertRaises((ValueError, KeyError)):
                compare_retention(rows[:i] + rows[i + 1:])
        for key in ("first", "doneA", "second", "doneB", "accepted", "query", "plane", "skip"):
            bad = rows.copy()
            bad.insert(16, hit(key))
            with self.subTest(extra=key), self.assertRaises((ValueError, KeyError)):
                compare_retention(bad)
        for key, index in (("recordEnd", 0), ("recordEnd", 1), ("before", 1)):
            bad = deepcopy(rows)
            item = next(e for e in bad if e["id"] == key)["deref"][index]
            item["hex"] = "ff" + item["hex"][2:]
            with self.assertRaises(ValueError):
                compare_retention(bad)

    def test_bad_profile_cannot_be_authorized_by_pinning_it(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            raw = json.dumps(dict(schema="A6ECF004", boot_profile=log.PROFILE, pins=w.PIN_SET)).encode()
            (root / "capture.json").write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "startup probes"):
                log.load(root, sha256(raw).hexdigest())
            with self.assertRaisesRegex(ValueError, "unknown startup"):
                log.load(root, None)


class GuestControls(unittest.TestCase):
    def test_flag17_requires_the_same_definition_and_an_empty_wait_list(self):
        pointers = pack("<II", boot.FLAG17 + 20, boot.FLAG17 + 20)
        original = pack("<5I", 17, 1, 0, 2, 0) + pointers + bytes(4)
        captured = original[:16] + pack("<I", 0x26A) + original[20:]
        self.assertEqual(boot.flag_pattern(original, captured), pack("<I", 0x26A))
        for i in (*range(16), *range(20, 32)):
            changed = bytearray(captured)
            changed[i] ^= 1
            with self.subTest(index=i), self.assertRaises(ValueError):
                boot.flag_pattern(original, bytes(changed))
        with self.assertRaises(ValueError):
            boot.flag_pattern(bytes(32), bytes(32))

    def test_omitting_a_report_changes_precisely_two_bytes_in_each_record(self):
        reference = bytearray(32)
        other = bytearray(32)
        for offset in (6, 30):
            reference[offset], other[offset] = 0xE6, 0x12
        flow.check_differences("report", [other] * 2, [reference] * 2)
        for i in range(32):
            changed = bytearray(other)
            changed[i] ^= 1
            with self.subTest(index=i), self.assertRaises(ValueError):
                flow.check_differences("report", [other, changed], [reference] * 2)

    def test_no_new_permissions_in_the_base_machine(self):
        self.assertTrue(set(boot.PAGES).isdisjoint(WRITABLE + machine.EXTRA_PAGES))
        self.assertTrue(all(DATA <= num << 12 < GOT & ~4095 for num in boot.PAGES))
        self.assertEqual(machine.NextMachine.port_type, machine.NextPorts)
        self.assertLess(0x645A20C4, GOT)
        self.assertEqual(boot.SYNC_END - boot.SYNC_BASE, 260)
        self.assertGreater(boot.SYNC_BASE, w.PLANE + 2 * 1320)

    def test_reply_selector_requires_a_valid_bank_and_byte(self):
        for i in (0, 1):
            self.assertTrue(boot.bank_pending(log.REPLY_BANKS[i], i))
            self.assertFalse(boot.bank_pending(log.REPLY_BANKS[i], i ^ 1))
        for ptr, byte in ((0, 1), (log.REPLY_BANKS[0], 2), (log.REPLY_BANKS[1] + 4, 0)):
            with self.assertRaises(ValueError):
                boot.bank_pending(ptr, byte)

    def test_new_mmio_accesses_are_opt_in_and_checked_by_site(self):
        old, selected = machine.NextPorts(Pins(), 1, 0), boot.StartupPorts(Pins(), 1, 0)
        for pc, addr in boot.READ_ZERO.items():
            self.assertEqual(selected.transfer(pc, addr, 4, None), 0)
            for ports, args in ((selected, (pc, addr, 2, None)), (selected, (pc + 2, addr, 4, None)),
                                (old, (pc, addr, 4, None))):
                with self.assertRaises(ValueError):
                    ports.transfer(*args)
        for (pc, addr), accepted in boot.WRITES.items():
            for value in accepted:
                selected.transfer(pc, addr, 4, value)
                with self.assertRaises(ValueError):
                    old.transfer(pc, addr, 4, value)
            with self.assertRaises(ValueError):
                selected.transfer(pc, addr, 4, 0xFFFFFFFF)

    def test_adjacent_qmp_cuts_distinguish_the_word_sources(self):
        common = dict(counts=(2, 2, 2), gate=(0, 1, 7), slot=1, frame=92, records_sha256="two records")
        result = dict(common, pair=(7, 8), inputs=(1, 0, 1, 2, 0, 2), outputs=(2, 0, 2, 2, 0, 2))
        early = dict(common, tag=8, auxiliary=result["inputs"])
        late = dict(common, tag=8, auxiliary=result["outputs"])
        following = dict(inputs=result["outputs"])
        flow.link_frames(result, following, early, late)
        for key in early:
            with self.subTest(key=key), self.assertRaises(ValueError):
                flow.link_frames(result, following, early | {key: None}, late)
            with self.subTest(key=key), self.assertRaises(ValueError):
                flow.link_frames(result, following, early, late | {key: None})
        with self.assertRaises(ValueError):
            flow.link_frames(result, {"inputs": result["inputs"]}, early, late)

    def test_a_change_in_an_unrelated_field_cannot_pass_an_omission(self):
        row = dict(counts=(4, 4, 4), records_sha256="a", records=(0, 0, 0, 0),
                   cursor=(42, 42), slot2=0x302, slot3=0x405, slot4=0x502, af=0,
                   outputs=(3, 0, 3, 4, 0, 2), rotated=False, suppressed=False)
        other = row | dict(suppressed=True, records_sha256="b")
        self.assertTrue(flow.contrast("sync", other, row)["suppressed"])
        for bad in (row, other | dict(outputs=(3, 0, 3, 2, 0, 2)), other | dict(counts=(2, 2, 2))):
            with self.assertRaises(ValueError):
                flow.contrast("sync", bad, row)
