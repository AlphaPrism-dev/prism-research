"""Hermetic E1300016 controls. No model, source tree, capture or USB access is required."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest

from tools.research import _avcam_ec_next_frame as flow, _avcam_ec_next_machine as machine
from tools.research import _avcam_ec_witness as w
from tools.research._avcam_ec_kernel import FRAME, SOURCE, TIMING, AUX, WRITABLE
from tools.research._avcam_ec_ports import Pins, Ports


def event(name, **regs):
    return dict(id=name, type="probe_hit", va=hex(w.SITES[name]), regs={k: hex(v) for k, v in regs.items()})


def mem(address, *words):
    return dict(addr=hex(address), hex=pack(f"<{len(words)}I", *words).hex())


def fixture():
    # Construct two records with distinct words so that swapping lookup
    # sources cannot pass by virtue of the usual repeated values.
    rows = [
        event("arm", r0=800), event("vdpre", r0=101), event("countdown", r6=FRAME),
        event("putA", r0=4, r6=FRAME), event("putB", r0=2, r8=FRAME), event("putC", r0=4, r1=1, r3=FRAME),
        event("shutter", r3=FRAME),
        event("ecvd"), event("issue", r0=0x6434CC3C, r1=0x1000, r2=4),
        event("submit", r0=w.QUEUE_JOB, r1=0x2000), event("submitted", r0=1),
        event("job", r3=w.TASK[2]), event("wrapper", r0=0x643E7204, r1=0x643E7E58, r2=1),
        event("work", r0=0x643E7204, r1=0x643E7E58), event("inputTag"), event("tag", r2=42, r3=42, r7=0x643F0F38),
        event("hold"), event("dispatch", r3=SOURCE),
        event("first", r0=0, r1=11, r2=0, r3=22, r4=SOURCE), event("doneA", r0=0, r1=1, r2=2, r3=3, r4=SOURCE),
        event("second", r0=0, r1=33, r2=0, r3=44, r4=SOURCE), event("doneB", r0=4, r1=5, r2=6, r3=7, r4=SOURCE),
        event("toggle", r3=1), event("release", r0=w.COMPLETE, r1=4, r3=1),
        event("callback", r0=4, r1=4, r2=0, r3=w.HANDOFF[2]), event("post", r0=12800, r3=0x6392542D),
        event("down", r0=101, r1=101, r3=0x63921AD5),
        *(event("lookup", r0=i, r1=0, r2=0) for i in (11, 33, 44, 22)), event("converted", r5=AUX),
    ]
    by_name = {r["id"]: r for r in rows}
    by_name["countdown"]["deref"] = [mem(FRAME + 0xEC0, 3)]
    by_name["shutter"]["deref"] = [
        mem(FRAME + 0xA44, 4, 0, 0, 2), mem(FRAME + 0xED0, 4), mem(TIMING, 101, 101, 800, 1),
        mem(AUX, 0, 4, 0, 0, 0, 4, 2, 0, 2), {}, dict(addr=hex(FRAME + 0xECD), hex="01"),
        mem(FRAME + 0xED8, 7),
    ]
    by_name["putC"]["deref"] = [dict(x) for x in by_name["shutter"]["deref"][2:4]]
    by_name["issue"]["deref"] = [{}, mem(0x1000, *w.HANDOFF)]
    by_name["submit"]["deref"] = [mem(0x2000, *w.TASK)]
    by_name["release"]["deref"] = [mem(w.COMPLETE, *w.HANDOFF)]
    by_name["tag"]["deref"] = [{}, dict(addr="0x643f1730", hex="2a")]
    by_name["inputTag"]["deref"] = [dict(addr="0x6449df12", hex="2a01")]
    by_name["dispatch"]["deref"] = [mem(SOURCE + j, 0, 0, 0, 0) for j in (0x200, 0x280)]
    for name, key, offset in (("first", "lr", 0x200), ("doneA", "lr", 0x210),
                              ("second", "r7", 0x280), ("doneB", "r7", 0x290)):
        by_name[name]["regs"][key] = hex(SOURCE + offset)
    by_name["doneA"]["deref"] = [mem(SOURCE + 0x200, 0, 11, 0, 22, 0, 1, 2, 3)]
    by_name["doneB"]["deref"] = [mem(SOURCE + 0x280, 0, 33, 0, 44, 4, 5, 6, 7)]
    by_name["converted"]["deref"] = [mem(AUX, 0, 2, 0, 0, 0, 2, 2, 0, 2)]
    return rows


def line(e):
    return json.dumps(e).encode() + b"\n"


class ObservationControls(unittest.TestCase):
    def test_skip_only_incomplete_prior_interval(self):
        prefix = line(event("arm")) + line(event("work"))
        raw = prefix + line(event("tag")) + b"".join(map(line, fixture()))
        with self.assertRaises(ValueError):
            w.interval(raw, len(prefix))
        raw += line(event("arm"))
        phase, rows = w.interval(raw, len(prefix))
        self.assertEqual(phase, "work")
        observed = w.witness(rows, 101)
        self.assertEqual((observed.inputs, observed.outputs), ((4, 0, 4, 2, 0, 2), (2, 0, 2, 2, 0, 2)))
        self.assertEqual(observed.lookups, (11, 33, 44, 22))
        self.assertEqual(observed.gate, (3, 1, 7))
        for offset in (0, len(prefix) - 1, len(prefix) + 1, len(raw)):
            with self.assertRaises(ValueError):
                w.interval(raw, offset)

    def test_out_of_order_or_absent_meter_work(self):
        rows = fixture()
        names = {r["id"]: r for r in rows}
        names["tag"]["regs"]["r3"] = "0x2b"
        with self.assertRaises(ValueError):
            w.witness(rows, 101)
        rows.remove(names["hold"])
        names["inputTag"]["deref"][0]["hex"] = "2b01"
        q = event("query", r4=w.METER)
        q["deref"] = [mem(w.METER + 0x130, *range(10))]
        rows.insert(rows.index(names["first"]), q)
        self.assertEqual(len(w.witness(rows, 101).query), 40)
        wrong = rows.copy()
        wrong.insert(wrong.index(q), event("grid"))
        with self.assertRaises(ValueError):
            w.witness(wrong, 101)
        for where in ("dispatch", "doneA", "post"):
            wrong = rows.copy()
            wrong.remove(q)
            wrong.insert(wrong.index(names[where]), q)
            with self.subTest(where=where), self.assertRaises(ValueError):
                w.witness(wrong, 101)

    def test_trace_binds_both_store_groups_to_the_result(self):
        for name in ("first", "doneA", "second", "doneB"):
            for reg in ("r0", "r1", "r2", "r3", "r4", "lr" if name in ("first", "doneA") else "r7"):
                rows = fixture()
                next(r for r in rows if r["id"] == name)["regs"][reg] = "0x5678"
                with self.subTest(name=name, reg=reg), self.assertRaises(ValueError):
                    w.witness(rows, 101)
        for name, i in (("inputTag", 0), ("putC", 0), ("putC", 1), ("doneA", 0), ("doneB", 0)):
            rows = fixture()
            item = next(r for r in rows if r["id"] == name)["deref"][i]
            item["hex"] = "ff" + item["hex"][2:]
            with self.subTest(name=name, i=i), self.assertRaises(ValueError):
                w.witness(rows, 101)

    def test_wrong_site_duplicate_or_mixed_frame(self):
        prefix = line(event("callback"))
        rows = fixture()
        rows[0]["va"] = "0x63924a3a"
        with self.assertRaises(ValueError):
            w.interval(prefix + b"".join(map(line, rows)), len(prefix))
        rows = fixture()
        with self.assertRaises(ValueError):
            w.witness(rows, 102)
        with self.assertRaises(ValueError):
            w.witness([rows[0], *rows], 101)
        for i in range(len(rows)):
            with self.subTest(i=i), self.assertRaises(ValueError):
                w.witness(rows[:i] + rows[i + 1:], 101)

    def test_callback_and_record_pointers_are_checked(self):
        for name, reg in (("putA", "r6"), ("putB", "r8"), ("putC", "r3"),
                          ("job", "r3"), ("release", "r1"), ("wrapper", "r1"),
                          ("callback", "r0"), ("callback", "r3"), ("issue", "r1"),
                          ("tag", "r2"), ("work", "r0"), ("lookup", "r1"), ("lookup", "r0")):
            rows = fixture()
            next(r for r in rows if r["id"] == name)["regs"][reg] = "0x1234"
            with self.subTest(name=name, reg=reg), self.assertRaises(ValueError):
                w.witness(rows, 101)
        for name in ("submit", "doneA", "doneB", "shutter", "release", "converted"):
            rows = fixture()
            target = next(r for r in rows if r["id"] == name)["deref"][0]
            target["addr"] = hex(int(target["addr"], 16) + 4)
            with self.subTest(name=name), self.assertRaises(ValueError):
                w.witness(rows, 101)

    def test_equal_scalar_codes_cannot_hide_a_torn_record(self):
        expected = w.witness(fixture(), 101)
        result = {k: getattr(expected, k) for k in ("counts", "gate", "inputs", "pair", "slot", "outputs")}
        flow.compare(result, expected.records, (), None, expected)
        for bank in range(2):
            for byte in range(32):
                bad = list(expected.records)
                word = bytearray(bad[bank])
                word[byte] ^= 0x80
                bad[bank] = bytes(word)
                with self.assertRaises(ValueError):
                    flow.compare(result, tuple(bad), (), None, expected)

    def test_unknown_pin_and_manifest_paths(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "capture.json"
            path.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "Unknown capture"):
                w.load(root, b"")
            with self.assertRaisesRegex(ValueError, "manifest SHA-256"):
                w.load(root, b"", "0" * 64)
            data = dict(schema="A6ECF004", pins=w.PIN_SET, samples=[{"role": f} for f in w.ROLES])
            data["samples"][3]["role"] = "../recA"
            raw = json.dumps(data).encode()
            path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "complete roles"):
                w.load(root, b"", sha256(raw).hexdigest())


class MachineControls(unittest.TestCase):
    def test_phase_chooses_only_the_preceding_work(self):
        for n in range(3):
            self.assertEqual(flow.schedule(flow.e.POST, n, "callback"), (True, 2 - n))
        for n in range(3, 8):
            self.assertEqual(flow.schedule(flow.e.NORMAL, n, "main"), (False, 0))
        for case in ((flow.e.NORMAL, 2, "main"), (flow.e.POST, 3, "main"),
                     (flow.e.POST, 0, "converted"), (0, 1, "work")):
            with self.assertRaises(ValueError):
                flow.schedule(*case)

    def test_sparse_reads_require_exact_pc_width_and_order(self):
        self.assertEqual(machine.external_access(0x63860BC0, machine.SHARED, 1, 0), "shared")
        for i in range(1320):
            self.assertEqual(machine.external_access(0x63BABE12, w.PLANE + 2 * i, 2, i), "sample")
        for case in ((0x63BABE12, w.PLANE + 2, 2, 0), (0x63BABE12, w.PLANE + 2640, 2, 1320),
                     (0x63BABE12, w.PLANE, 4, 0), (0x63BABE14, w.PLANE, 2, 0),
                     (0x63860BC0, machine.SHARED + 1, 1, 0)):
            with self.assertRaises(ValueError):
                machine.external_access(*case)

    def test_observed_reads_are_not_the_default_policy(self):
        current = machine.NextPorts(Pins(), 1, 2)
        previous = Ports(Pins(), 1, 2)
        self.assertEqual(len(machine.DFE), 32)
        for pc, address in machine.ZERO_WORDS.items():
            self.assertEqual(current.transfer(pc, address, 4, None), 0)
            with self.assertRaises(ValueError):
                previous.transfer(pc, address, 4, None)
            for args in ((pc, address + 4, 4, None), (pc, address, 2, None), (pc, address, 4, 0)):
                with self.assertRaises(ValueError):
                    current.transfer(*args)
        for (pc, address), values in machine.STORES.items():
            for value in values:
                current.transfer(pc, address, 4, value)
            with self.assertRaises(ValueError):
                current.transfer(pc, address, 4, 0xFFFFFFFF)

    def test_extra_permissions_do_not_include_code_or_got(self):
        pages = machine.EXTRA_PAGES
        self.assertEqual(len(set(pages)), len(pages))
        self.assertFalse(set(WRITABLE) & set(pages))
        for page in pages:
            self.assertLess(page, w.GOT >> 12)
            self.assertGreaterEqual(page, w.DATA >> 12)
        g = object.__new__(machine.NextMachine)
        self.assertEqual(g.max_instructions(machine.RECEIVE, (w.QUEUE_JOB,), machine.EXIT), 650000)
        self.assertEqual(g.max_instructions(machine.RECEIVE, (w.QUEUE_JOB,), None), 200000)
        self.assertEqual(g.max_instructions(machine.RECEIVE, (0,), machine.EXIT), 200000)

    def test_negative_service_results_must_not_turn_into_success(self):
        audit = object.__new__(flow.Statuses)
        audit.pending, audit.jumps = {}, 1
        audit.results = Counter({
            (0x635DCF68, 33, 0x2000000, 0xFFFFFFCE): 1,
            (0x635DCF68, 33, 0x4000000, 0xFFFFFFCE): 1,
            (0x635DD43C, 0xE0218, 0, 0xFFFFFC02): 4,
            (0x635DD404, 0x1504CF, 1, 0xFFFFFC04): 1,
            (0x635DD404, 0x720018, 1, 0): 1,
        })
        self.assertEqual(audit.report((0, 0, 0))["sync_1504cf_minus1020"], 1)
        audit.results[(0x635DD404, 0x1504CF, 1, 0)] = audit.results.pop((0x635DD404, 0x1504CF, 1, 0xFFFFFC04))
        with self.assertRaises(ValueError):
            audit.report((0, 0, 0))

    def test_only_the_expected_omission_can_count_as_a_negative(self):
        initial = dict(counts=(2,) * 3, outputs=(2, 0, 2, 2, 0, 2), slot=0,
                       pair=(242, 243), selector=2, records=(0x14E8,) * 4)
        for name, diff in (("restart", dict(slot=1)), ("publication", dict(pair=(242, 242))),
                           ("high_speed", dict(selector=1, records=(0x150F, 0x14E8) * 2))):
            flow.compare_omission(name, initial | diff, initial)
            with self.assertRaises(ValueError):
                flow.compare_omission(name, initial.copy(), initial)
            with self.assertRaises(ValueError):
                flow.compare_omission(name, initial | diff | dict(counts=(2, 4, 2)), initial)
