"""E1300008 hermetic controls. No camera, Sony image, external index or tools required."""
from collections import Counter
from dataclasses import replace
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.research import avcam_ee_commands as commands
from tools.research import avcam_ee_history as history
from tools.research import _avcam_ee_trace as finder_log
from tools.research import _avcam_ee_timing as timing
from tools.research import avcam_still_ee as ee
from tools.research import _avcam_still_ee_vm as vm


class Expectations(unittest.TestCase):
    def test_independent_inputs(self):
        for quality, key in ((0, 1), (1, 3)):
            for rate, hint, shutter in ((0, 2, 2), (1, 0, 1)):
                p = ee.predict(ee.Case(quality, rate))
                self.assertEqual((p.key, p.hint, p.active, p.pending, p.shutter),
                                 (key, hint, shutter, shutter, shutter))
                self.assertEqual(p.stop, ee.LOCK)

    def test_two_inhibitors_have_different_effects(self):
        normal = ee.Case(0, 0)
        q = ee.predict(replace(normal, policy=0))
        self.assertEqual((q.key, q.hint, q.shutter), (3, 2, 2))
        for kw in (dict(inhibit=1), dict(evf=1), dict(flags=8), dict(stage=0)):
            p = ee.predict(replace(normal, **kw))
            self.assertEqual((p.key, p.rate_read, p.shutter), (1, False, 1))

    def test_different_inputs_can_feed_the_two_clamps(self):
        for flags, scene, prior, expected in (
            (2, 1, 0, (2, 1, 2)), (10, 0, 0, (1, 2, 1)), (10, 1, 4, (2, 4, 2)),
            (11, 1, 0, (1, 2, 1)), (8, 1, 0, (1, 1, 1)),
        ):
            p = ee.predict(ee.Case(1, 0, flags=flags, scene=scene, prior=prior))
            self.assertEqual((p.active, p.pending, p.shutter), expected)

    def test_heat_hysteresis_changes_the_key(self):
        for held, threshold in ((0, 4000), (1, 3800)):
            for temp, key in ((-500, 3), (threshold - 1, 3), (threshold, 1)):
                p = ee.predict(ee.Case(1, 0, held=held, temperature=temp))
                self.assertEqual((p.key, p.shutter), (key, 2))

    def test_early_boundaries_do_not_predict_a_shutter(self):
        for kw, stop in ((dict(phase=0), ee.CLEAR_FLAG), (dict(evf=1, fast=1), ee.SET_FLAG),
                         (dict(stage=4), ee.SET_FLAG), (dict(force=1), ee.SET_FLAG)):
            p = ee.predict(ee.Case(1, 0, **kw))
            self.assertEqual(p.stop, stop)
            self.assertIsNone(p.shutter)
            self.assertIsNone(p.delay)

    def test_invalid_operands(self):
        for kw in (dict(resolution=2), dict(rate=-1), dict(evf=2), dict(stage=8),
                   dict(flags=16), dict(index=0)):
            with self.assertRaises(ValueError):
                ee.predict(replace(ee.Case(0, 1), **kw))

    def test_matrix_has_no_duplicate_rows(self):
        cases = list(ee.scenarios())
        self.assertEqual(len(cases), 208)
        self.assertEqual(len({c for _, c in cases}), len(cases))
        self.assertEqual(set(Counter(name for name, _ in cases).values()), {4})
        self.assertEqual(Counter(ee.predict(c).stop for _, c in cases),
                         {ee.LOCK: 188, ee.CLEAR_FLAG: 4, ee.SET_FLAG: 16})

    def test_wrong_input_never_starts_a_vm(self):
        directory = vm.PROJECT_ROOT / "artifacts" / "tests"
        directory.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=directory) as tmp, patch.object(ee, "Guest") as create:
            image = Path(tmp) / "fixture"
            with self.assertRaisesRegex(ValueError, "unpack_firmware"):
                ee.verify(image)
            image.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError, "size"):
                ee.verify(image)
            with patch.object(vm, "IMAGE_SIZE", 7), self.assertRaisesRegex(ValueError, "SHA-256"):
                ee.verify(image)
            create.assert_not_called()


class CommandRows(unittest.TestCase):
    def test_mode_three_has_two_distinct_boundaries(self):
        self.assertEqual(commands.first_boundary(3, 0), ee.LOCK)
        self.assertEqual(commands.first_boundary(3, 1), commands.PERIPHERAL)
        for index, rate in ((-1, 0), (96, 0), (3, 2)):
            with self.assertRaises(ValueError):
                commands.first_boundary(index, rate)

    def test_all_stops_are_counted(self):
        counts = Counter(commands.first_boundary(i, r) for i in range(96) for r in (0, 1))
        self.assertEqual(counts, {ee.CLEAR_FLAG: 126, ee.LOCK: 29, ee.LOGGER: 28,
                                  commands.NO_OBJECT: 6, commands.PERIPHERAL: 3})

    def test_missing_comparison_or_stale_second_selector_is_detected(self):
        rows = {f"{i:02x}/{q}/{r}": {} for i in range(96) for q in (0, 1) for r in (0, 1)}
        for index in commands.BOTH + commands.QUALITY + (5, 0x3C):
            for q in (0, 1):
                for r in (0, 1):
                    count = 2 if not r and index not in commands.QUALITY + (5,) else 1
                    key = {5: 1, 0x3C: 3}.get(index, 1 + q * 2)
                    rows[f"{index:02x}/{q}/{r}"].update(key=key, shutter=count, pending=1, zaf=count-1)
        commands.check_contrasts(rows)
        rows["02/0/0"]["pending"] = 2
        with self.assertRaisesRegex(ValueError, "pending control"):
            commands.check_contrasts(rows)
        rows["02/0/0"].clear()
        with self.assertRaisesRegex(ValueError, "Incomplete ZAF"):
            commands.check_contrasts(rows)

    def test_wrong_boundary_is_never_an_empty_reply(self):
        with self.assertRaisesRegex(ValueError, "Unqualified stop"):
            commands.qualify_stop(None, 0, 0)


class FinderAndRate(unittest.TestCase):
    def test_deadline_is_relative_to_the_queued_stamp_and_wraps(self):
        self.assertEqual(timing.deadline(682, 0, 0, 0), 685)
        self.assertEqual(timing.deadline(805, 0, 4, 0), 808)
        self.assertEqual(timing.deadline(0xFFFFFE, 1, 4, 0), 0)
        self.assertEqual(timing.deadline(0xFFFFFF, 0, 4, 0), 2)
        self.assertEqual(timing.deadline(0, 0, 2, 1), 13)
        for bad in ((-1, 0, 0, 0), (1, 2, 0, 0), (1, 0, 3, 0), (1, 0, 0, 2)):
            with self.assertRaises(ValueError):
                timing.deadline(*bad)

    def test_clearing_enable_preserves_a_stale_pair(self):
        state = timing.enabled_tuple(4, 0, (0, 0, 0))
        self.assertEqual(state, (3, 0, 1, 1))
        self.assertEqual(timing.enabled_tuple(0, 0, state[:3]), (3, 0, 1, 0))
        self.assertEqual(timing.enabled_tuple(4, 1, state[:3]), (2, 0, 1, 1))
        self.assertEqual(timing.enabled_tuple(5, 1, state[:3]), (5, 0, 2, 1))
        with self.assertRaises(ValueError):
            timing.enabled_tuple(4, 2, state[:3])

    def test_probe_order_accepts_interleaving_and_rejects_repeated_required_hits(self):
        order = ["F", "calc", "dest", "delayEntry"]
        finder_log.check_order(["F", "job", "calc", "dest", "select", "delayEntry"], order)
        for seq in (order[:-1], [*order, "F"], ["F", "dest", "calc", "delayEntry"]):
            with self.assertRaises(ValueError):
                finder_log.check_order(seq, order)
        self.assertEqual(finder_log.profile("stamp")["calc"], "0x63c12eda")
        self.assertEqual(finder_log.profile("timing")["slotEnable"], "0x63b98eae")

    def test_deadline_may_precede_main_but_must_precede_the_consumer(self):
        names = "queued driver early first source calc delta before publish save dest finish".split()
        def verify(order, cpu=2):
            events = [{"id": name, "cpu": cpu if name in names else 0} for name in order]
            finder_log.check_deadline_path(events)
        verify(["arm", "tick", *names, "begin", "F", "delayEntry"])
        verify(["arm", "tick", "begin", "F", *names[:-1], "job", "ecSource", "finish", "delayEntry"], 0)
        for invalid in (["arm", *names, "tick", "delayEntry"],
                        ["arm", "tick", *names[:-1], "delayEntry", "finish"]):
            with self.assertRaises(ValueError):
                verify(invalid)
        with self.assertRaises(ValueError):
            verify(["arm", "tick", *names, "delayEntry"], 4)

    def test_trace_distinguishes_skipped_reads_and_zero_operands(self):
        evf = ["evf0", "evf0Test", "high", "highTest", "evf", "evfTest", "hint"]
        monitor = ["evf0", "evf0Test", "evf", "evfTest", "rate", "rateTest", "auto2", "hint"]
        fast = ["evf0", "evf0Test", "high", "highTest", "gateArg", "gateResult", "fastHint", "hint"]
        for path, state in ((evf, (1, 0)), (monitor, (0, 0)), (monitor, (0, 1)), (fast, (1, 1))):
            finder_log.check_menu_path(path, *state)
            for idx in range(len(path)):
                with self.assertRaises(ValueError):
                    finder_log.check_menu_path(path[:idx] + path[idx + 1:], *state)
        with self.assertRaises(ValueError):
            finder_log.check_menu_path(monitor, 1, 0)

    def test_pinned_probe_and_ram_addresses(self):
        sites = finder_log.profile()
        self.assertEqual((sites["rate"], sites["fallback"]), ("0x63927bba", "0x63ba15ba"))
        raw = {"id": "outN", "deref": [{"addr": "0x64353570", "hex": "04000000"}]}
        self.assertEqual(finder_log.word(finder_log.block(raw, 0, ee.AUX, 4)), 4)
        for va, size in ((ee.AUX + 4, 4), (ee.AUX, 2)):
            with self.assertRaises(ValueError):
                finder_log.block(raw, 0, va, size)
        with self.assertRaises(ValueError):
            finder_log.word(bytes(3))
        with self.assertRaises(ValueError):
            finder_log.verify_trace(Path(__file__))

    def test_retained_control_is_a_separate_source(self):
        for index in range(8):
            flags = tuple((index >> bit) & 1 for bit in range(3))
            for code in (0, 1):
                self.assertEqual(history.retained_pair(flags, 2, code),
                                 (0, code) if index else (4, 0))
                self.assertEqual(history.retained_pair(flags, 4, code), (4, 0))
        with self.assertRaises(ValueError):
            history.retained_pair((0, 1, 0), 3, 1)

    def test_evf_precedes_rate_and_high_speed_requires_both_words(self):
        for eye, high, mask, state, expected in (
                (0, 0, 2, 0, (True, 2)), (0, 1, 2, 0, (True, 2)),
                (1, 0, 2, 0, (False, 0)), (1, 1, 2, 0, (False, 4)),
                (1, 1, 2, 1, (False, 0)), (1, 1, 8, 1, (False, 4))):
            gate = history.Finder(eye, high, mask, state, 0)
            self.assertEqual(gate.request(0), expected)
            self.assertEqual(gate.request(1), (not eye, 0 if not eye else expected[1]))
        for bad in ((2, 0, 2, 0, 0), (0, 2, 2, 0, 0), (1, 1, -1, 1, 1),
                    (1, 1, 2, 2, 0), (1, 1, 2, 1, 2)):
            with self.assertRaises(ValueError):
                history.Finder(*bad)

    def test_held_candidate_and_phase_are_separate(self):
        # A requested STD mode can leave the old key 3 in place.
        gate = history.Finder(1, 1, 2, 0, 0)
        self.assertEqual(gate.keys(0), (1, 3))
        self.assertEqual(replace(gate, code=1).keys(0), (18, 3))
        self.assertEqual(replace(gate, status=1).keys(0), (1, 1))
        self.assertEqual(replace(gate, code=1, status=1).keys(1), (3, 3))
        for count, ordinary in ((0, 1), (1, 1), (2, 2), (3, 4), (4, 4), (129, 128)):
            self.assertEqual(history.phase_count(count, 0), ordinary)
            self.assertEqual(history.phase_count(count, 1), 1)
        with self.assertRaises(ValueError):
            history.phase_count(4, 2)

    def test_finder_matrix_keeps_captured_and_counterfactual_cases(self):
        cases = list(history.finder_cases())
        self.assertEqual(len(cases), 240)
        self.assertEqual(len(set(cases)), len(cases))
        self.assertIn((0, 0, history.HISTORICAL, history.Finder(0, 0, 2, 1, 0)), cases)
        self.assertIn((1, 0, (0, 4, 4), history.Finder(0, 1, 2, 0, 1)), cases)


class PriorState(unittest.TestCase):
    def test_equal_or_partial_writes_are_not_a_retained_key(self):
        history.check_stores([(0x100, vm.ACTIVE, 4, None)], False)
        for location, size, value in ((vm.ACTIVE, 4, 3), (vm.FRAME + 0xA65, 1, 0)):
            with self.assertRaisesRegex(ValueError, "active key writes"):
                history.check_stores([(0x100, location, size, value)], False)

    def test_existing_request_and_floor_override_the_rate_hint(self):
        for rate in range(2):
            with self.subTest(rate=rate):
                hint = 0 if rate else 2
                self.assertEqual(history.predict(rate, (4, 4, 4)), (hint, 4, 4, 4, 4))
                self.assertEqual(history.predict(rate, (4, 1, 4)), (hint, 4, 4, 4, 2))
                self.assertEqual(history.predict(rate, (1, 4, 4))[-1], 4)
                self.assertEqual(history.predict(rate, (1, 1, 4))[-1], 1 if rate else 2)

    def test_pending_is_independent_and_large_selectors_round_then_clamp(self):
        self.assertEqual(history.predict(0, (5, 3, 1)), (2, 5, 6, 1, 4))
        self.assertEqual(history.predict(1, (5, 3, 129)), (0, 5, 6, 128, 4))
        for count, result in ((0, 1), (1, 1), (2, 2), (3, 4), (5, 6), (127, 128), (128, 128), (129, 128)):
            self.assertEqual(history.counted(count), result)
        for count in (-1, 130):
            with self.assertRaises(ValueError):
                history.counted(count)

    def test_state_cross_product_includes_the_saved_input_once(self):
        values = history.controls()
        self.assertEqual(len(values), len(set(values)))
        self.assertIn(history.HISTORICAL, values)
        self.assertEqual(len(values), 53)
        for v in values:
            differs = history.predict(0, v)[-1] != history.predict(1, v)[-1]
            self.assertEqual(differs, v[0] <= 1 and v[1] <= 1)

    def test_missing_or_changed_capture_is_rejected_before_use(self):
        fixtures = vm.PROJECT_ROOT / "artifacts" / "tests"
        fixtures.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=fixtures) as temp:
            root = Path(temp)
            with self.assertRaisesRegex(ValueError, "E8146"):
                history.ensure_ready(root, b"")
            directory = root / "run60"
            directory.mkdir()
            capture = directory / "preview60.bin"
            capture.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError, "size"):
                history.ensure_ready(root, b"")
            with capture.open("ab") as stream:
                stream.truncate(24 << 20)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                history.ensure_ready(root, b"")


class SyntheticWindows(unittest.TestCase):
    def guest(self, latch=False):
        g = vm.Guest(bytes(vm.IMAGE_SIZE), ee.LAYOUTS[0], False, latch)
        self.addCleanup(g.close)
        return g

    def test_real_return_required_and_instruction_count_bounded(self):
        g = self.guest()
        start = vm.ORIL_BASE + 0x100
        # movs r0, #7 / bx lr / b .
        g.vm.mem_write(start, pack("<3H", 0x2007, 0x4770, 0xE7FE))
        self.assertEqual(g.run(start, vm.RETURN, budget=3), 7)
        with self.assertRaisesRegex(ValueError, "limit"):
            g.run(start + 4, vm.RETURN, budget=8)
        for limit in (0, 80001):
            with self.assertRaisesRegex(ValueError, "window"):
                g.run(start, vm.RETURN, budget=limit)

    def test_no_return_substitution_or_invalid_stack_argument(self):
        g = self.guest()
        with self.assertRaisesRegex(ValueError, "continuation"):
            g.run(vm.ORIL_BASE, vm.RETURN, {0: 0}, resume=True)
        for offset in (-4, 3, 0x1000):
            with self.assertRaisesRegex(ValueError, "argument"):
                g.run(vm.ORIL_BASE, vm.RETURN, stack={offset: 1})

    def test_host_fixture_and_guest_permissions(self):
        g = self.guest()
        start = vm.ORIL_BASE + 0x100
        g.vm.mem_write(start, pack("<H", 0x6001))  # str r1, [r0]
        for address in (start, vm.GOT, vm.TABLE, vm.DELAY, vm.RETURN):
            with self.assertRaisesRegex(ValueError, "namespace"):
                g.put(address, 1)
            with self.assertRaisesRegex(ValueError, "faulted"):
                g.run(start, start + 2, {0: address, 1: 1})

    def test_integer_delay_latch_is_one_write_then_one_read(self):
        g = self.guest(True)
        start = ee.DELAY_STORE
        # str r1,[r0] / nop / nop / ldr r2,[r0]
        g.vm.mem_write(start, pack("<4H", 0x6001, 0xBF00, 0xBF00, 0x6802))
        g.run(start, start + 8, {0: vm.DELAY, 1: 0x1234ABCD})
        self.assertEqual(g.reg(2), 0x1234ABCD)
        self.assertEqual(g.latch.events, [0x1234ABCD, 0x1234ABCD])
        with self.assertRaisesRegex(ValueError, "unexpected delay"):
            g.run(start, start + 2, {0: vm.DELAY, 1: 42})

    def test_no_initial_hardware_value_or_adjacent_cell(self):
        for pc, op, address in ((ee.DELAY_STORE + 6, 0x6802, vm.DELAY),
                                (ee.DELAY_STORE, 0x6001, vm.DELAY + 4),
                                (ee.DELAY_STORE, 0x7001, vm.DELAY),
                                (ee.DELAY_STORE - 2, 0x6001, vm.DELAY)):
            g = self.guest(True)
            g.vm.mem_write(pc, pack("<H", op))
            with self.assertRaisesRegex(ValueError, "unexpected delay"):
                g.run(pc, pc + 2, {0: address})
            self.assertEqual(g.latch.events, [])


if __name__ == "__main__":
    unittest.main()
