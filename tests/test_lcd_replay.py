"""Constructed protocol checks for the ILCE-6400 panel replay. No firmware or devices."""
from hashlib import sha256
from pathlib import Path
from struct import pack
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.research import lcd_avcam as av
from tools.research import lcd_models as models
from tools.research import lcd_replay as panel
from tools.research import lcd_runtime as runtime


class TestPanelInputs(unittest.TestCase):
    def test_incomplete_or_unrecognized_inputs_stop_before_execution(self):
        with self.assertRaisesRegex(ValueError, 'project firmware extraction'):
            panel.ensure_ready(Path('artifacts/tests/0700_part_image/dev'))
        with self.assertRaisesRegex(ValueError, 'updater'):
            av.PanelDispatcher(bytes(20))

    def test_slot_positions_distinguish_zero_keys_from_short_fields(self):
        rows = [(0, runtime.MISSING)] * 298 + [(1, 4)] * 434 + [(2, 8)] * 17 + [(3, 16)] * 10
        rows.insert(718, (0x1071B77, 1))
        widths = bytearray(298) + bytearray([1] * 434 + [2] * 17 + [4] * 10)
        widths.insert(718, 0)
        digest = sha256(b''.join(pack('<I', key) for key, _ in rows)).hexdigest()
        with patch.object(runtime, 'TABLE_SHA', digest):
            self.assertEqual(runtime.check_size_table(rows, widths, 1268)['slots'], 760)
            with self.assertRaisesRegex(ValueError, 'key order'):
                runtime.check_size_table(rows[::-1], widths, 1268)
            with self.assertRaisesRegex(ValueError, 'arithmetic'):
                runtime.check_size_table(rows, widths, 1269)
            # Same sum, different slot widths.
            widths[718], widths[719] = widths[719], widths[718]
            with self.assertRaisesRegex(ValueError, 'arithmetic'):
                runtime.check_size_table(rows, widths, 1268)

    def test_case_matrix_has_independent_high_and_standard_perturbations(self):
        cases = list(panel.cases())
        self.assertEqual(len({case.label for case in cases}), len(cases))
        for quality, pair in ((0, (0x1071489, 0x107147D)), (1, (0x107148A, 0x107147E))):
            selected = [case for case in cases if case.device == 1 and case.quality == quality
                        and case.entry == models.PANEL]
            self.assertEqual([tuple(k for k, _ in case.changes) for case in selected],
                             [(), pair[:1], pair[1:], pair])


class TestPanelContracts(unittest.TestCase):
    def test_backup_reply_includes_the_echoed_key_and_destination(self):
        key, address = 0x1071489, 0x54000100
        reply = [3, 1, 2, runtime.backup.QUEUE, 0, 0, key, address]
        runtime.check_read_reply(reply, key, address, 1)
        for index in range(len(reply)):
            altered = reply.copy()
            altered[index] = 0x107147D if index == 6 else altered[index] ^ 1
            with self.subTest(word=index), self.assertRaisesRegex(ValueError, 'response words'):
                runtime.check_read_reply(altered, key, address, 1)

    def test_delayed_neighbor_damage_is_visible_at_manager_return(self):
        buf = b'\xD3' * 8 + b'\x02' + b'\xD3' * 8
        machine = SimpleNamespace(user=Mock(), key=0x1071489, output=0x54000100, guarded_read=buf,
                                  raw_status=1, reads=[], overrides={})
        machine.user.mem_read.return_value = buf[:9] + b'\x22' + buf[10:]
        with self.assertRaisesRegex(ValueError, 'output guard'):
            runtime.PanelRuntime._manager_result(machine, 0)
        self.assertEqual(machine.reads, [])
        machine.user.mem_write.assert_not_called()

    def test_send_requires_the_fifth_argument_on_the_guest_stack(self):
        stack = runtime.orig.USER_STACK + 0x100
        frame = SimpleNamespace(user=Mock(), words=Mock(return_value=[0]),
                                _registers=lambda: (models.OPAQUE_ENDPOINT, stack + 12, 9, 0))
        frame.user.reg_read.return_value = stack
        frame.user.mem_read.return_value = pack('<HHIB', 5, 0x4033, 0x80000001, 1)
        self.assertEqual(models.check_send_frame(frame), frame.user.mem_read.return_value)
        frame.words.assert_called_once_with(stack, 1)
        frame.words.return_value = [4]
        with self.assertRaisesRegex(ValueError, 'send ABI'):
            models.check_send_frame(frame)

    def test_reapply_reads_two_units_but_issues_only_resolution(self):
        case = panel.Case('fixture', models.REAPPLY, 1, 0)
        reads = [(0x1070C8A, 1, 0, 1, 0), (0x1071489, 1, 0, 2, 2), (0x107147D, 1, 0, 1, 1)]
        resolution = (0x100, 11, 0x1200B01E, 2, None)
        rate = (0x200, 15, 0x1200F05A, None, 1)
        panel.check_posts(case, reads, [resolution])
        with self.assertRaisesRegex(ValueError, 'payload'):
            panel.check_posts(case, reads, [resolution, rate])
        pair = panel.Case('fixture', models.PANEL, 1, 0)
        panel.check_posts(pair, reads, [resolution, rate])
        for invalid in ([rate, resolution], [resolution], [resolution, (0x200, 15, 0x1200F059, None, 1)],
                        [resolution, (0x100, 15, 0x1200F05A, None, 1)]):
            with self.assertRaises(ValueError):
                panel.check_posts(pair, reads, invalid)

    def test_wire_and_object_values_cannot_be_substituted(self):
        for route, value, obj, command, byte in (
                (models.DISPLAY, 1, 0x154, 0x4033, 0), (models.DISPLAY, 2, 0x155, 0x4033, 1),
                (models.STILL, 0, 0x44E, 0x40E1, 1), (models.STILL, 1, 0x44D, 0x40E1, 0)):
            packet = pack('<HHIB', 5, command, 0x80000001, byte)
            models.check_command(route, value, obj, packet)
            with self.assertRaises(ValueError):
                models.check_command(route, value, obj ^ 1, packet)
            for offset in range(9):
                altered = bytearray(packet)
                altered[offset] ^= 1
                with self.subTest(command=command, offset=offset), self.assertRaises(ValueError):
                    models.check_command(route, value, obj, altered)

    def test_only_exact_panel_packets_enter_the_local_dispatcher(self):
        message = pack('<HHIB', 5, 0x4033, 1, 1)
        for packet in (message[:-1], message + b'\0', message[:8] + b'\x02',
                       pack('<HHIB', 5, 0x410D, 1, 1)):
            with self.assertRaises(ValueError):
                av.checked_packet(packet)

    def test_native_preview_sequences_keep_the_two_replay_targets_distinct(self):
        # E3100002. The EVF and still EE values can move together under different commands.
        for command, sequence, value, target in (
                (0x4033, 0x80000181, 1, 0x64407CEC), (0x40E1, 0x80000184, 0, 0x64407CFC),
                (0x40E1, 0x8000019A, 1, 0x64407CFC), (0x4033, 0x800001C0, 0, 0x64407CEC)):
            with self.subTest(command=command, value=value):
                code, setting = av.checked_packet(pack('<HHIB', 5, command, sequence, value))
                self.assertEqual((code, setting.target), (command, target))
        for other in (0x40EC, 0x40EB, 0x410D):
            for value in (0, 1):
                with self.subTest(other=other, value=value), self.assertRaisesRegex(ValueError, 'Undeclared'):
                    av.checked_packet(pack('<HHIB', 5, other, 0x8000019A, value))
