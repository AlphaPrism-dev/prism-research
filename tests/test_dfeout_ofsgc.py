"""E1500001 regression checks using constructed transactions and tiny Thumb programs."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from unicorn import UC_MEM_READ as R, UC_MEM_WRITE as W

from project_paths import PROJECT_ROOT
from tools.research import dfeout_ofsgc as proof
from tools.research import dfeout_replay as runner
from tools.research.dfeout_replay import Access, ReplayError, Trace, Visit


class InputAndGuestTests(unittest.TestCase):
    def test_pins_reject_missing_truncated_and_different_inputs(self):
        tests_dir = PROJECT_ROOT / "artifacts/tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=tests_dir) as folder:
            root = Path(folder)
            with self.assertRaisesRegex(ReplayError, "av-cam.bin.*--dev"):
                runner.ensure_ready(root)
            path = root / "synthetic"
            digest = hashlib.sha256(b"abcd").hexdigest()
            for data, error in ((b"abc", "size"), (b"abce", "SHA-256")):
                path.write_bytes(data)
                with self.assertRaisesRegex(ReplayError, error):
                    runner.pinned(path, 4, digest)
            path.write_bytes(b"abcd")
            self.assertEqual(runner.pinned(path, 4, digest), b"abcd")

    def test_execution_boundaries(self):
        class SyntheticGuest(runner.Guest):
            def _link(self, inputs):
                self._names = {}

            def _task_and_slab(self):
                self.put(0x604B99DC, 1)

        def guest(code):
            inputs = runner.Inputs(bytes.fromhex(code), b"", b"", b"")
            return SyntheticGuest(inputs, ())

        # Constructed Thumb: movs r0,#7 / bx lr. No firmware or service responses.
        self.assertEqual(guest("0720 7047").run(runner.ORIL_BASE).result, 7)
        # A new stop inside an already translated block must take effect.
        bounded = guest("0720 0130 7047")
        self.assertEqual(bounded.run(runner.ORIL_BASE).result, 8)
        self.assertEqual(bounded.run(runner.ORIL_BASE, stop=runner.ORIL_BASE + 2).result, 7)
        for opcode, reason in (
            ("fee7", "stop PC"),                # branch to self
            ("0024 7047", "saved registers"),    # clobber r4
            ("01b0 7047", "stack"),              # unbalanced stack
            ("0068 7047", "0x61100000"),         # read an unresolved address
            ("0047", "0x61100000"),              # execute an unresolved address
        ):
            with self.subTest(opcode=opcode), self.assertRaisesRegex(ReplayError, reason):
                guest(opcode).run(runner.ORIL_BASE, 0x61100000, registers={4: 0x1234})

    def test_matrix_order_is_by_key_and_assignments_matter(self):
        a = {"key": "0x13", "io_sha256": "00" * 32}
        b = {"key": "0xb", "io_sha256": "01" * 32}
        expected = hashlib.sha256(b"\x0b" + b"\x01" * 32 + b"\x13" + bytes(32)).hexdigest()
        self.assertEqual(proof.matrix_digest([a, b]), expected)
        self.assertEqual(proof.matrix_digest([b, a]), expected)
        self.assertNotEqual(proof.matrix_digest([a, a]), expected)
        self.assertEqual(len(proof.modes()), 19)
        self.assertEqual(proof.modes()[0x46], (0x3A, 0x39))


class DiagnosticTests(unittest.TestCase):
    counters = (1, 2, 0xB1F032CA, 4, 5)
    statuses = (0, 0x10000, 1, 0x10001, 0x04000000)

    def sample(self):
        # Independent literal addresses, including both banks on the Mwrap page.
        t = Trace()
        for addr, value in zip((0xFC0AD614, 0xFC0AE614, 0xFC0AF614, 0xFC0A7C14, 0xFC0A7D14),
                               self.counters):
            strobe, read = (0x63CD79AA, 0x63CD79AE) if addr < 0xFC0AD000 else (0x63786170, 0x63786206)
            t.io += [Access(strobe, W, addr, 4, 1), Access(read, R, addr + 4, 4, value)]
        status = (0xFC0AD610, 0xFC0AE610, 0xFC0AF610, 0xFC0A7C10, 0xFC0A7D10)
        for of, out in ((0x637861E6, 0x63CD798E), (0x6378619A, 0x63CD7968)):
            t.io.extend(Access(out if i >= 3 else of, R, address, 4, self.statuses[i])
                        for i, address in enumerate(status))
        t.logs = [
            (0x63EF2876, b"misfire"),
            (0x63EF2573, b"IMG:F00000001 00000002 b1f032ca,U00000004 00000005,P"),
            (0x63EF25E4, b"status,F0 1 0,U1 0,"),
            (0x63EF2629, b"start,F0 0 1,U1 0,"),
        ]
        return t

    def test_rejects_reordering_wrong_width_and_unaccounted_bank_access(self):
        proof._diagnostic(self.sample(), self.counters, self.statuses)
        for defect in ("order", "width", "extra", "selector", "wrong operand", "wrong status"):
            t = self.sample()
            if defect == "order":
                t.io[4], t.io[5] = t.io[5], t.io[4]
            elif defect == "width":
                t.io[4] = t.io[4]._replace(width=2)
            elif defect == "extra":
                t.io.append(Access(0, W, 0xFC0AF620, 4, 0))
            elif defect == "selector":
                t.io.append(Access(0, W, 0xFC0A7D1C, 4, 0))
            elif defect == "wrong operand":
                t.logs[1] = (t.logs[1][0], t.logs[1][1].replace(b"b1f032ca", b"b1f032cb"))
            else:
                t.logs[3] = (t.logs[3][0], t.logs[2][1])
            with self.subTest(defect=defect), self.assertRaises(ReplayError):
                proof._diagnostic(t, self.counters, self.statuses)

    def test_overlapping_access_counts_even_if_it_starts_before_window(self):
        for addr in (0xFC0AE000, 0xFC0A7C00):
            self.assertTrue(proof._restricted(Access(0, R, addr - 1, 2, 0)))
            self.assertFalse(proof._restricted(Access(0, R, addr - 1, 1, 0)))

    def test_only_retained_low_bit_predicts_the_diagnostic_between_store_and_restart(self):
        source = 0xFFF92780
        for previous in (0, 1, 0x10000, 0x10001):
            with self.subTest(previous=previous):
                t = self.sample() if previous & 1 else Trace()
                t.calls = [
                    Visit(0x6377EF40, 0x63D200A1, 0x3000, 1, 0, source),
                    Visit(0x6377EAD4, 0x6377F093, 0, 0x3000, 0, source),
                ]
                if previous & 1:
                    t.calls.extend((Visit(0x6377DF9C, 0x6377EB41, 0, 0, 0, 0),
                                    Visit(0x6377E1A8, 0x6377F093, 0, 0, 0, 0)))
                t.io[:0] = [Access(0x63CD6D04, W, 0xFC0982A0, 4, source),
                            Access(0x63780C32, R, 0xFC099110, 4, previous)]
                t.io.extend((Access(0x63CD6C20, W, 0xFC098280, 4, 3),
                             Access(0x63780C48, W, 0xFC099110, 4, previous | 1)))
                args = (0x3000, 1, source, previous, self.counters, self.statuses)
                proof._check_transfer(t, *args)
                # Keep the transaction and change just the observed predicate.
                t.io[1] = t.io[1]._replace(value=previous ^ 1)
                with self.assertRaises(ReplayError):
                    proof._check_transfer(t, *args)
                with self.assertRaises(ReplayError):
                    proof._check_transfer(t, 0x3000, 1, source, previous ^ 1, self.counters, self.statuses)

    def test_ordinary_ofsgc_selector_is_not_outsgc(self):
        t = Trace(io=[Access(0x63786212, W, 0xFC0AD61C, 4, 1)], calls=[
            Visit(0x63D20042, 0, 0, 0, 0, 0x97), Visit(0x6377D318, 0, 0, 0, 0, 1),
            Visit(0x63CD9B4C, 0, 0x641E3CA0, 0, 0, 0)])
        proof._check_selector(t, 0x97, 1)
        with self.assertRaises(ReplayError):
            proof._check_selector(t, 1, 1)
        t.calls.append(Visit(0x63CD79B6, 0, 0, 0, 0, 0))
        with self.assertRaises(ReplayError):
            proof._check_selector(t, 0x97, 1)


class HistoryTests(unittest.TestCase):
    watch = (b"event start_value n=1 r0=fc098280 r1=80 r2=fff92780 r3=0 r4=641e395c "
             b"r5=641e3e38 r6=0 r7=641e396c r8=fff92780 lr=6377f085\n")
    triple = (b"obs STORE pc=63cd6d04 addr=fc0982a0 val=fff92780\n"
              b"obs STORE pc=63cd6c20 addr=fc098280 val=3\n"
              b"obs STORE pc=63780c48 addr=fc099110 val=1\n")

    def test_previous_logged_value_and_actual_watch_are_separate(self):
        clear = b"obs STORE pc=6378974e addr=fc099110 val=0\n"
        row = proof.audit_trace(self.watch + self.triple * 2 + clear + self.triple)
        self.assertEqual((row["stores"], row["starts"], row["previous_one"]), (10, 3, 1))
        self.assertEqual((row["resource37"], row["resource39"]), (1, 0))

    def test_unmatched_and_unexpected_writers_fail(self):
        for data in (
            self.watch, self.watch + self.watch, self.watch + self.triple.replace(b"fff92780", b"fff60000"),
            self.triple.replace(b"val=3", b"val=2"), self.triple.replace(b"63780c48", b"63780c4a"),
            b"obs STORE malformed\n", b"obs STORE pc=63786170 addr=fc0af614 val=1\n",
            b"obs STORE pc=63cd79b2 addr=fc0a7c1c val=0\n",
        ):
            with self.subTest(data=data), self.assertRaises(ReplayError):
                proof.audit_trace(data)

    def test_partial_or_misaddressed_still_call_is_not_a_match(self):
        start = (b"event start n=1 r0=00000003 r1=70b4323c r2=63d353b3 r4=70b3c580 "
                 b"lr=638cba83 m[70b4323c]=00000001 fff60000\n")
        with self.assertRaisesRegex(ReplayError, "eleven captured"):
            proof.audit_trace(start + self.triple)
        with self.assertRaisesRegex(ReplayError, "still Start operand"):
            proof.audit_trace(start.replace(b"r1=70b4323c", b"r1=70b43240"))
