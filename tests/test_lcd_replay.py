"""Constructed protocol checks for the ILCE-6400 panel replay. No firmware or devices."""
from hashlib import sha256
from pathlib import Path
from struct import pack
import unittest
from unittest.mock import patch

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
