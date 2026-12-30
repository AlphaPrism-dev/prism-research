"""Constructed guards for the linked display-quality experiment. No firmware or devices."""
import unittest
from unittest.mock import Mock

from tools.research import lcd_models as models
from tools.research import lcd_power as power
from tools.research import lcd_quality as quality
from tools.research import lcd_runtime as runtime


class TestDisplayDecision(unittest.TestCase):
    def test_inhibition_and_value_are_independent(self):
        for supply in (None, 0, 1, 2, 3, 4):
            for gate in (0, 1):
                with self.subTest(supply=supply, gate=gate):
                    expected = ((3, 0, 1, quality.HIGH) if supply == 3 else
                                (3 if gate else 1, 1, 2, quality.STANDARD))
                    quality.check_row(supply, gate, *expected)
                    for i in range(len(expected)):
                        wrong = list(expected)
                        wrong[i] ^= 1
                        with self.assertRaises(ValueError):
                            quality.check_row(supply, gate, *wrong)

    def test_matrix_includes_nonempty_neighbors_and_conflicting_power_fields(self):
        cases = list(quality.cases())
        self.assertEqual(len({case.name for case in cases}), len(cases))
        for report in (quality.ALONE, quality.WITH_USB, quality.UNUSED):
            primary = [c.device for c in cases if c.report == report and not c.other_caller
                       and not c.null_context and not c.unavailable and c.factor is None and not c.cold]
            self.assertCountEqual(primary, [0, 1, 2])
        self.assertEqual({c.factor for c in cases if c.report == quality.ALONE and c.factor},
                         {0x1C9, 0x1CA, 0x1CB})
        self.assertIn((2, 2, 0, 3), {c.report for c in cases})
        self.assertIn((1, 1, 0, 1), {c.report for c in cases})

    def test_request_identifiers_and_order_are_checked_even_with_equal_bytes(self):
        pair = [(0x107148A, 1, 0, 1, 1), (0x107147E, 1, 0, 1, 1)]
        display = (0x2100, 11, 0x1200B01E, 1, None)
        still = (0x2200, 15, 0x1200F05A, None, 1)
        quality.check_pair([display, still], pair)
        for events in ([still, display], [display], [display, (0, *still[1:])], [display, (0x2100, *still[1:])],
                       [display, (*still[:3], 1, None)], [(*display[:3], 2, None), still]):
            with self.assertRaises(ValueError):
                quality.check_pair(events, pair)

    def test_failures_of_prior_event_accounting_do_not_reach_model_dispatch(self):
        # Exercise only the host verifier on recorded scalar observations.
        for observations, error in (([0], 'initial queue depth'), ([1, 1, 0x1234], 'prior event order')):
            machine = Mock(probes={})
            machine.execute.side_effect = observations
            with self.assertRaisesRegex(ValueError, error):
                models.capture_requests(machine, 0x800, lambda: None, pending=(0x5678,))
            self.assertFalse(machine.probes)
            machine.words.assert_not_called()


class TestQualityRuntime(unittest.TestCase):
    @staticmethod
    def machine(cls=power.QualityRuntime):
        # No cpu or service is run. The guard checks a constructed memory window.
        m = object.__new__(cls)
        m.user, m.preset = Mock(), Mock()
        m.user.reg_read.return_value = runtime.OBJ + 0x41832B
        m.syscalls, m.reads, m.overrides = [], [], {}
        m.message = m.operation = None
        return m

    def test_extra_keys_and_global_destination_are_experiment_specific(self):
        stack = runtime.orig.USER_STACK + 0x400
        for key in (power.SUBTYPE, power.PROFILE, power.TABLE, 0x1071483):
            with self.assertRaisesRegex(ValueError, 'unexpected Backup read'):
                self.machine(runtime.PanelRuntime)._read(key, stack)
        for key, destination in ((runtime.QUALITY, power.UI_SUBTYPE), (power.SUBTYPE, power.UI_SUBTYPE + 1),
                                 (power.TABLE, runtime.backup.OUTPUT),
                                 (power.TABLE, runtime.orig.USER_STACK + runtime.orig.USER_STACK_SIZE - 1024)):
            with self.assertRaisesRegex(ValueError, 'unexpected Backup output'):
                self.machine()._read(key, destination)
        machine = self.machine()
        machine.user.mem_read.return_value = bytes(17)
        machine.preset.read_unit.return_value = b'\x03'
        machine._read(power.SUBTYPE, power.UI_SUBTYPE)
        self.assertEqual(machine.guarded_read, bytes(8) + b'\x03' + bytes(8))

    def test_full_table_read_and_both_red_zones_are_checked(self):
        width = 1024
        m = self.machine()
        m.user.mem_read.return_value = b'\xD3' * (width + 16)
        m.preset.read_unit.return_value = bytes(range(256)) * 4
        m._read(power.TABLE, runtime.orig.USER_STACK + 8)
        m.raw_status = width
        for index in (0, 7, 8, 519, width + 7, width + 8, width + 15):
            changed = bytearray(m.guarded_read)
            changed[index] ^= 1
            m.user.mem_read.return_value = changed
            with self.assertRaisesRegex(ValueError, 'output guard'):
                m._manager_result(0)
        self.assertEqual(m.reads, [])
        m.user.mem_write.assert_not_called()

    def test_quality_runtime_refuses_the_older_return_byte_perturbation(self):
        machine = self.machine()
        machine.overrides[runtime.QUALITY] = 0
        with self.assertRaisesRegex(ValueError, 'no read substitution'):
            machine._manager_result(0)
        machine.user.mem_write.assert_not_called()

    def test_log_header_must_match_declared_kind_and_allocation_before_send(self):
        for cls, kind, width, size in ((runtime.PanelRuntime, 10, 28, 60), (power.QualityRuntime, 8, 28, 60),
                                       (power.QualityRuntime, 10, 28, 53), (power.QualityRuntime, 9, 16, 48)):
            m = self.machine(cls)
            m.active_message, m.log_size = 0x400, size
            m.words = Mock(return_value=[0x830002, kind, width] + [0] * 6)
            with self.assertRaisesRegex(ValueError, 'event log header'):
                m._log_ioctl({}, runtime.kernel.SEND)
