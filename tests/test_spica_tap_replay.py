"""Constructed Thumb, register and memory fixtures for the SPICA replay."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest

from project_paths import PROJECT_ROOT
from tools.research import spica_tap_replay as tap


class InputAndWindowTests(unittest.TestCase):
    def test_refuse_missing_short_and_same_size_foreign_input(self):
        root = PROJECT_ROOT / "artifacts" / "tests"
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as folder:
            path = Path(folder) / "constructed"
            with self.assertRaisesRegex(tap.Mismatch, "unpack_firmware"):
                tap.verify(path)
            path.write_bytes(b"fixture")
            with self.assertRaisesRegex(tap.Mismatch, "size"):
                tap.verify(path)
            with path.open("wb") as stream:
                stream.truncate(tap.IMAGE_SIZE)
            with self.assertRaisesRegex(tap.Mismatch, "SHA-256"):
                tap.verify(path)

    def test_stops_writes_and_observer_equivalence(self):
        # Construct MOVS r0,#42 / STR r0,[r1] / BX LR, followed by B .
        code = struct.pack("<4H", 0x202A, 0x6008, 0x4770, 0xE7FE)
        image = code.ljust(tap.IMAGE_SIZE, b"\0")
        states = []
        address = tap.FRAME + 0xF40
        for observed in (False, True):
            m = tap.Machine(image, tap.Case(), observed)
            m.run(tap.ORIL_BASE, regs={1: address})
            self.assertEqual(m.word(address), 42)
            self.assertEqual(m.accesses, [(tap.ORIL_BASE+2, address, 4, 42)] if observed else [])
            self.assertEqual(len(m.starts), 3 if observed else 0)
            states.append(m.digest())
            with self.assertRaisesRegex(tap.Mismatch, "outside mutable data"):
                m.put(tap.ORIL_BASE, 0)
            with self.assertRaisesRegex(tap.Mismatch, "faulted"):
                m.run(tap.ORIL_BASE, regs={1: tap.ORIL_BASE})
            with self.assertRaisesRegex(tap.Mismatch, "stop"):
                m.run(tap.ORIL_BASE+6)
        self.assertEqual(states[0], states[1])


class ProvenanceTests(unittest.TestCase):
    @staticmethod
    def audit(middle):
        # Both call sites use Thumb BL with positive displacement < 4 MiB.
        base = tap.ORIL_BASE
        def bl(offset):
            delta = 0x6392D794 - (base + offset + 4)
            return 0xF000 | (delta >> 12), 0xF800 | (delta >> 1 & 0x7FF)

        # MOV r4,r0 / MOV r5,r0 / variable / BL elsewhere / BL / BL / BX LR
        image = struct.pack("<10H", 0x4604, 0x4605, middle, 0xF000, 0xF800,
                            *bl(10), *bl(14), 0x4770)
        caller = tap.Caller(base, base+len(image), base, base+2, base+10, base+4,
                            (base+4, base+4), (base+10, base+14), (0, 4))
        return tap.audit_caller(image, caller)

    def test_vector_definition_and_stage_dominance(self):
        self.assertEqual(self.audit(0xBF00)["on_paths"], 6)  # NOP
        with self.assertRaisesRegex(tap.Mismatch, "definitions of r5"):
            self.audit(0x2501)  # MOVS r5,#1
        with self.assertRaisesRegex(tap.Mismatch, "bypass"):
            self.audit(0xB108)  # CBZ r0 over the staging call
        with self.assertRaisesRegex(tap.Mismatch, "unresolved"):
            self.audit(0x4710)  # BX r2 without a bounded table

    def test_snapshot_is_never_the_selected_record(self):
        for route, expected in (("primary", 0x64351E44), ("alias", 0x64351E44),
                                ("copy", 0x6434DCE4)):
            case = tap.Case(route=route, control="next_buffers")
            record = tap.TAPS if route == "copy" else tap.NEXT_TAPS
            events = list(tap.descriptor_events(case, tap.TAPS, record))
            self.assertEqual([a for _, a, _, _ in events[-4:]], list(range(expected, expected+16, 4)))
            self.assertEqual(sum(a == 0x64355F24 and v is not None for _, a, _, v in events), 2)
            self.assertEqual(sum(a == 0x6434DCE4 and v is not None for _, a, _, v in events),
                             int(route == "copy"))
        events = list(tap.descriptor_events(tap.Case(), tap.EMPTY, tap.EMPTY))
        self.assertEqual(events[-1], (0x6392D7B2, 0x6434DCE4, 4, None))


class TapContractTests(unittest.TestCase):
    def test_matrix_has_every_route_at_each_caller_and_both_split_positions(self):
        cases = list(tap.cases())
        self.assertEqual(len(set(cases)), len(cases))
        for caller in tap.CALLERS:
            for site in caller.sites:
                matrix = {(case.unit, case.route, case.refresh, case.right) for case in cases
                          if case.site == site and case.control == "normal"}
                self.assertEqual(matrix, {
                    (unit, route, refresh, right)
                    for unit in (0, 1)
                    for route in ("primary", "alias", "copy")
                    for refresh in (False, True)
                    for right in ((False, True) if caller == tap.SPLIT else (False,))
                })

    def test_truncation_equality_and_latched_mode(self):
        below = tap.Case(ratio=(95, 64))
        equal = tap.Case(ratio=(96, 64))
        fractional = tap.Case(ratio=(193, 128))
        above = tap.Case(ratio=(97, 64))
        self.assertEqual([case.pair for case in (below, equal, fractional, above)], [0, 0, 0, 1])
        self.assertEqual(replace(above, refresh=True).pair, 0)
        self.assertEqual(tap.expected_config(fractional), tap.expected_config(equal))
        self.assertEqual(tap.expected_config(above)[1], 64)
        self.assertEqual(tap.expected_config(equal)[1:10],
                         (2048, 2048, 2048, 550, 550, 147, 550, 147, 39))

    def test_aif_alignment_precedes_channel_busy(self):
        self.assertEqual(tap.aif_result(0x20000000, 88000, 0, 0), 0)
        self.assertEqual(tap.aif_result(0x20000004, 88000, 0, 1), -8)
        self.assertEqual(tap.aif_result(0x20000004, 88000, 0x4000, 1), -3)
        self.assertEqual(tap.aif_result(0x20000000, 88004, 0, 0), -8)
        self.assertEqual(tap.aif_result(0x20000000, 88004, 0x4000, 0), 0)
        self.assertEqual(tap.aif_result(0x20000000, 88001, 0x4000, 0), -8)

    def test_reject_swapped_stores_wrong_lane_and_writes_on_failure(self):
        writes = [(0x639AFA3C, 12, 4, 0), (0x639AFA78, 36, 4, 88000),
                  (0x639AFA88, 32, 4, 0x21100000), (0x639AFA8C, 0, 4, 2)]
        writes.extend((0, offset, 4, 0) for offset in (*range(40, 72, 4), *range(80, 96, 4)))
        tap.check_channel(writes, 0x21100000, 88000, False)
        tap.check_channel([], 0x21100000, 88000, True)
        with self.assertRaisesRegex(tap.Mismatch, "rejected"):
            tap.check_channel(writes, 0x21100000, 88000, True)
        with self.assertRaisesRegex(tap.Mismatch, "order"):
            tap.check_channel(writes, 0x21200000, 88000, False)
        with self.assertRaisesRegex(tap.Mismatch, "tail"):
            tap.check_channel(writes[:-1], 0x21100000, 88000, False)
        writes[1], writes[2] = writes[2], writes[1]
        with self.assertRaisesRegex(tap.Mismatch, "order"):
            tap.check_channel(writes, 0x21100000, 88000, False)

    def test_kick_does_not_prove_tap_acceptance(self):
        core = 0xF3910000
        busy = [(0xFFFFFFFD,)]
        trace = SimpleNamespace(core=core,
                                visits={0x63A1B3BA: busy, 0x63A1B356: busy, 0x63D70B84: [(0,)]},
                                accesses=[(0x639AFC3C, core+0x1300, 4, 1),
                                          (0x63D70B84, core+0x20, 4, 1)])
        tap.check_busy_kick(trace, -8)
        with self.assertRaisesRegex(tap.Mismatch, "enable and kick"):
            tap.check_busy_kick(trace, 0)
        trace.visits[0x63A1B356] = [(0,)]
        with self.assertRaisesRegex(tap.Mismatch, "busy image channel"):
            tap.check_busy_kick(trace, -8)


if __name__ == "__main__":
    unittest.main()
