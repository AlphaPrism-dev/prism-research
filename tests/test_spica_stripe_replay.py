"""Constructed records and MMIO events only. No Sony image or device is used."""
import hashlib
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.research import spica_stripe_replay as stripe
from tools.research.spica_tap_replay import IMAGE_SIZE, ORIL_BASE, Mismatch


class OutputChecks(unittest.TestCase):
    def test_step_repair_needs_the_initial_zero_and_both_later_writes(self):
        events = [(0x638FC954, 0x6434BDB0, 4, 0), (0x638FCA34, 0x6434BDB4, 4, 3530),
                  (0x638FCA4E, 0x6434BDB4, 4, 4096), (0x638FCA52, 0x6434BDB0, 4, 4096)]
        stripe.check_step_stores(events, 0, 3530)
        for i in range(len(events)):
            with self.assertRaisesRegex(Mismatch, "step writes"):
                stripe.check_step_stores(events[:i] + events[i+1:], 0, 3530)
        with self.assertRaisesRegex(Mismatch, "step writes"):
            stripe.check_step_stores(events, 4096, 4096)

    def test_guest_can_write_rc_data_but_not_diagnostic_level(self):
        # Construct MOVS r0,#42 / STR r0,[r1] / BX LR.
        image = struct.pack("<3H", 0x202A, 0x6008, 0x4770).ljust(IMAGE_SIZE, b"\0")
        machine = stripe.StripeMachine(image, True)
        machine.run(ORIL_BASE, regs={1: 0x6434BFCC})
        self.assertEqual(machine.word(0x6434BFCC), 42)
        with self.assertRaisesRegex(Mismatch, "faulted"):
            machine.run(ORIL_BASE, regs={1: stripe.DIAGNOSTICS})
        self.assertEqual(machine.word(stripe.DIAGNOSTICS), 0)

    def test_isolated_link_delta_includes_repeated_stores(self):
        first = (0x639AFA8C, 0xF3811200, 4, 0x10802)
        changed = (0x639AFA8C, 0xF3811200, 4, 0x30802)
        other = (0x639AFA8C, 0xF3811280, 4, 0x50802)
        stripe.check_link_delta([first, other], [changed, other])
        for bad in ([first, other], [other, changed], [changed], [changed, changed]):
            with self.assertRaisesRegex(Mismatch, "link control"):
                stripe.check_link_delta([first, other], bad)

    def test_instruction_summary_is_sorted_and_preserves_width(self):
        observed = {0x204: ("arm", 4), 0x100: ("thumb", 2), 0x102: ("thumb", 4)}
        result = stripe.site_summary(observed)
        self.assertEqual(result["modes"], {"thumb": 2, "arm": 1})
        canonical = b"00000100:2\n00000102:4\n00000204:4\n"
        self.assertEqual(result["pc_length_sha256"], hashlib.sha256(canonical).hexdigest())

    def test_record_offers_do_not_establish_a_receiver(self):
        args = [(0, stripe.SP+0x68), (3, stripe.SP+0x170)]
        gates = {0x643599F8: 0, 0x64359A04: 0}
        visits = {0x6392AD94: args, 0x6392A6D6: args, 0x6392A6DC: []}
        m = SimpleNamespace(observed=True, run=Mock(), word=gates.__getitem__, visits=visits)
        stripe.offer_records(m, True)
        visits[0x6392A6D6] = args[::-1]
        with self.assertRaisesRegex(Mismatch, "record arguments"):
            stripe.offer_records(m, True)
        visits[0x6392A6D6] = args
        visits[0x6392A6DC] = [args[1]]
        with self.assertRaisesRegex(Mismatch, "no receiver"):
            stripe.offer_records(m, True)
        gates[0x64359A04] = 1
        m.run.reset_mock()
        with self.assertRaisesRegex(Mismatch, "inactive receiver"):
            stripe.offer_records(m, True)
        m.run.assert_not_called()

    def test_owner_and_all_three_rectangles(self):
        class Record:
            owner = 0x4010
            dimensions = (3840, 540, 0, 0, 3840, 540, 0, 0, 3840, 540)

            def word(self, address):
                return {0x1010: self.owner}[address]

            def half(self, address, count):
                return {(0x1024, 10): self.dimensions}[address, count]

        record = Record()
        stripe.verify_record(record, 0x1000, 0x4010, 3840, 540)
        with self.assertRaisesRegex(Mismatch, "record owner"):
            stripe.verify_record(record, 0x1000, 0x4050, 3840, 540)
        for i in range(10):
            changed = list(Record.dimensions)
            changed[i] ^= 1
            record.dimensions = tuple(changed)
            with self.subTest(field=i), self.assertRaisesRegex(Mismatch, "record geometry"):
                stripe.verify_record(record, 0x1000, 0x4010, 3840, 540)

    def test_different_size_banks_and_address_roles(self):
        base = 0xF3950000
        stores = [
            (0x6375011A, base+0x400, 4, 0xFF060000),
            (0x637501E2, base+0x420, 4, 0x20000780),
            (0x6375025A, base+0x42C, 4, 0x20000700),
            (0x6375058A, base+0x4A4, 4, 0x30000780),
            (0x639F0170, base+0x2028, 4, 1920),
            (0x639F0174, base+0x202C, 4, 540),
            (0x639F0170, base+0x3028, 4, 1920),
            (0x639F0174, base+0x302C, 4, 2160),
        ]

        def verify(events):
            stripe.check_apl_stores(events, base, 1920, 540, 2160, 6,
                                    0x20000780, 0x20000700, 0x30000780)

        verify(stores + [(1, base+0x420, 4, None), (1, base-0x100000+0x420, 4, 0)])
        for i, event in enumerate(stores):
            for field in range(4):
                changed = list(event)
                changed[field] ^= 2
                with self.subTest(store=i, field=field), self.assertRaisesRegex(Mismatch, "sequence"):
                    verify(stores[:i] + [tuple(changed)] + stores[i+1:])
        for bad in [stores[:-1], list(reversed(stores)), stores + [stores[-1]],
                    stores + [(1, base+0x41F, 2, 0)]]:
            with self.assertRaisesRegex(Mismatch, "sequence"):
                verify(bad)

    def test_no_fixture_substitution_for_missing_stock_image(self):
        with self.assertRaisesRegex(Mismatch, "unpack_firmware"):
            stripe.verify(Path(__file__) / "absent")
