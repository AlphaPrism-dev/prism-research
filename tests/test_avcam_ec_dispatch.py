"""E1300014–16. Hermetic checks of the EC replay policies and numeric expectations."""
from dataclasses import replace
from itertools import product
import unittest

from tools.research import _avcam_ec_events as events
from tools.research import _avcam_ec_ports as io
from tools.research import _avcam_ec_selection as select
from tools.research import avcam_ec_dispatch as run
from tools.research.avcam_ec_counts import Thresholds


class PeripheralPolicy(unittest.TestCase):
    def setUp(self):
        self.ports = io.Ports(io.Pins(), 13, 410)

    def test_registers_require_the_correct_pc_size_and_direction(self):
        for access in ((0x63D66A38, io.SYSV + 0x98, 4, 3), (0x63D66A36, io.SYSV + 0x98, 4, None),
                       (0x63D66A38, io.SYSV + 0x98, 2, None), (0x63D66A38, io.SYSV + 0x9C, 4, None),
                       (0x637633DA, io.ALARM, 4, 0), (0x63A5901E, io.ADC, 2, 65536)):
            with self.subTest(access=access), self.assertRaises(ValueError):
                self.ports.transfer(*access)
        self.assertFalse(self.ports.events)
        self.assertEqual(self.ports.transfer(0x63D66A38, io.SYSV + 0x98, 4, None), 13)

    def test_readback_requires_an_earlier_write(self):
        for address, width, store, read in ((io.LATCH, 4, 0x639F04C6, 0x639F04CC),
                                            (io.ADC, 2, 0x63A5901E, 0x63A59024)):
            with self.assertRaises(ValueError):
                self.ports.transfer(read, address, width, None)
            self.ports.transfer(store, address, width, 0xA1)
            self.assertEqual(self.ports.transfer(read, address, width, None), 0xA1)

    def test_write_only_registers_remain_unreadable(self):
        self.ports.transfer(0x63775DFA, io.PAIR + 4, 4, 0x1000100)
        self.assertNotIn(io.PAIR + 4, self.ports.values)
        with self.assertRaises(ValueError):
            self.ports.transfer(0x63775DFA, io.PAIR + 4, 4, None)

    def test_rmw_and_status_are_separate(self):
        self.ports.transfer(0x63AFAC90, io.EC, 4, 0x1284)
        self.assertEqual(self.ports.transfer(0x63AFAC9A, io.EC, 4, None), 0x1284)
        self.assertEqual(self.ports.transfer(0x637634EA, io.STATUS, 4, None), 1)
        self.assertEqual(self.ports.transfer(0x6376319E, io.CLOCK + 0xE0, 4, None), 410)

    def test_bad_values_are_rejected(self):
        for pin in (io.Pins(adc=65536), io.Pins(seed=0xFFFFFFFF), io.Pins(line=-1)):
            with self.assertRaises(ValueError):
                io.Ports(pin, 0, 0)

    def test_receipt_spans_both_receiver_entries(self):
        self.ports.transfer(0x6376319E, io.CLOCK + 0xE0, 4, None)
        self.ports.begin_window()
        self.ports.begin_window()
        self.ports.transfer(0x60123670, io.DISABLED, 4, None)
        self.assertEqual(len(self.ports.events), 1)
        self.assertEqual(self.ports.all_events(), [
            (0x6376319E, "R", io.CLOCK + 0xE0, 4, 410),
            (0x60123670, "R", io.DISABLED, 4, 0),
        ])


class EventContracts(unittest.TestCase):
    def test_slot_timestamp_wraps_but_target_does_not_change(self):
        self.assertEqual(events.alarm(0xFFFFFFFE, events.POST, 5),
                         [0, 3, 0x63D1010F, 0, 0x6392542D, 0, 0])
        with self.assertRaises(ValueError):
            events.alarm(1000, 0x1000, 300)

    def test_callback_and_frame_are_in_separate_payload_fields(self):
        self.assertEqual(events.packet(0x1234), [0x63CFDB61, 0, 0x63921AD5, 0, 0, 0x1234, 0])

    def test_timing_divisions_truncate_independently(self):
        self.assertEqual(events.timing(0), (33367, 8341, 4170))
        self.assertEqual(events.timing(1), (40000, 10000, 5000))
        self.assertEqual(events.timing(2), (41708, 10427, 5213))
        with self.assertRaises(ValueError):
            events.timing(-1)

    def test_coverage_includes_each_input_and_each_ordered_pair(self):
        cases = run.cases()
        for sample in run.CAPTURES:
            for offset in select.RECORDS:
                old = run.BASELINES[sample]
                changed = cases[f"{sample}/only-{offset:x}"].words
                self.assertEqual([o for a, b, o in zip(old, changed, select.RECORDS) if a != b], [offset])
            for quality, rate, field in product((0, 1), repeat=3):
                label = f"{sample}/both/q{quality}-r{rate}-f{field}"
                self.assertEqual(cases[label].request(),
                                 select.Request(sample != "preview60", quality, rate, field))
            self.assertFalse(cases[f"{sample}/miss-400-f0"].request().delivered)
            self.assertFalse(cases[f"{sample}/stale-a5"].registered)

    def test_retained_floors_and_frame_gate(self):
        high = select.Request(False, 1, 0, 0)
        fast = replace(high, rate=1)
        active = (1, 0, 1, 4, 0, 2)
        self.assertEqual(select.predict(high, active), (2, 4, 2))
        self.assertEqual(select.predict(fast, active), (1, 4, 1))
        self.assertEqual(select.predict(replace(fast, field=1), active), (1, 4, 2))
        self.assertEqual(select.predict(fast, (1, 0, 3, 4, 0, 2)), (1, 4, 4))
        self.assertEqual(select.predict(fast, (4, 0, 1, 4, 0, 2)), (4, 4, 2))

    def test_pending_tracks_active_only_on_the_recording_path(self):
        table = Thresholds(tuple(tuple(5600 - 20 * i for i in range(64)) for _ in range(3)))
        source = (5600, 5540, 5580, 5500)
        self.assertEqual(select.auxiliary(table, False, source), (1, 0, 2, 4, 0, 6))
        self.assertEqual(select.auxiliary(table, True, source), (1, 0, 2, 1, 0, 6))

    def test_unmeasured_values_cannot_count_as_success(self):
        with self.assertRaises(ValueError):
            select.Request(False, 2, 0, 0)
        with self.assertRaises(ValueError):
            select.Request(True, 0, 0, 0, column=3)
        for n in (0, 65):
            with self.assertRaises(ValueError):
                select.rounded(n)
        with self.assertRaises(ValueError):
            select.predict(select.Request(False, 1, 0, 0), (4, 1, 2, 2, 0, 0))

    def test_word_three_overrides_the_rate_byte(self):
        first = run.Trial("test", "preview60", run.BASELINES["preview60"], rate_byte=1)
        self.assertEqual(first.request().column, 1)
        self.assertEqual(replace(first, timing_code=3).request().column, 2)

    def test_marker_and_registration_are_independent(self):
        cases = run.cases()
        active = cases["preview60/registered-5a"]
        inactive = cases["preview60/stale-5a"]
        self.assertEqual(replace(active, registered=False, label=inactive.label), inactive)
