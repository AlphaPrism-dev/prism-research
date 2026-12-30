"""Constructed MIPS windows, missing object fields and read-only Wave 4b audit contracts."""
from __future__ import annotations

from contextlib import redirect_stderr
from dataclasses import replace
from io import StringIO
import os
from pathlib import Path
import struct
import unittest
from unittest.mock import Mock, patch

from tools.research import _vcdcodec_string_replay as probe
from tools.research import _vcdcodec_wave4b_controls as controls
from tools.research import cxd_mips32_isa as cxd
from tools.research import vcdcodec_e9900_promote as wave

BASE = cxd.IMAGE_BASE


def execute(words, *args, window=None, budget=64):
    return cxd.run_cxd_mips_py(words, 4 * len(words), BASE, *(args or (0, 0, 0, 0)),
                               window=window, max_steps=budget)


class WindowTests(unittest.TestCase):
    def test_incoming_saved_register_and_delay_slot_before_stop(self):
        # beq zero,zero,+2 / addiu a0,s1,7 / addiu a0,zero,8 / addiu a0,zero,9
        program = (0x10000002, 0x26240007, 0x24040008, 0x24040009)
        window = cxd.MipsWindow(frozenset({BASE + 12}), 0x83000000, ((17, 100),))
        result = execute(program, window=window)
        self.assertEqual((result["status"], result["pc"], result["steps"]), ("STOP_BEFORE", BASE + 12, 2))
        self.assertEqual(result["registers"][4], 107)
        self.assertEqual(result["registers"][29], window.sp)
        self.assertEqual(execute(program, window=window, budget=2)["status"], "TIMEOUT")

    def test_abi_return_and_out_of_image_target_do_not_count_as_hits(self):
        program = (0x03E00008, 0)  # jr ra / nop
        normal = execute(program)
        self.assertEqual(normal["status"], "OK")
        self.assertNotIn("registers", normal)
        window = cxd.MipsWindow(frozenset({BASE + 8}))
        self.assertEqual(execute(program, window=window)["status"], "RETURN_BEFORE_STOP")
        self.assertEqual(execute((0, 0), window=window)["status"], "FETCH_FAIL")

    def test_caller_state_is_bounded(self):
        for stop in (BASE - 4, BASE + 1, 0x80600000, cxd.SENTINEL):
            with self.subTest(stop=stop), self.assertRaises(ValueError):
                cxd.MipsWindow(frozenset({stop}))
        with self.assertRaises(ValueError):
            cxd.MipsWindow(frozenset())
        for saved in (((4, 1),), ((29, 1),), ((16, 1), (16, 2)), ((17, -1),)):
            with self.subTest(saved=saved), self.assertRaises(ValueError):
                replace(probe.ENTRY, saved=saved)
        with self.assertRaises(ValueError):
            replace(probe.ENTRY, sp=0x80000004)

    def test_unresolved_load_reports_signed_offset_without_returning_zero(self):
        program = (0x8C82FFFC, 0)  # lw v0,-4(a0)
        result = execute(program, 0x24, 0, 0, 0, window=cxd.MipsWindow(frozenset({BASE + 4})))
        self.assertEqual(result["status"], "RD_FAIL")
        self.assertEqual(probe.fault_address(program, result), 0x20)

    def test_logger_does_not_hide_the_terminal_assert(self):
        reader = Mock()
        reader.reference.side_effect = [
            {"status": "STOP_BEFORE", "pc": 0x8011B528},
            {"status": "STOP_BEFORE", "pc": 0x80006CEC},
        ]
        case = probe.Case(BASE, (1, 0, 0, 0), ())
        visits = list(probe.diagnostics(reader, case, wave.FN_ENTRY_ASSERT_HOOKS))
        self.assertEqual(len(visits), 2)
        self.assertNotIn(0x8011B528, visits[-1][0].window.stops)
        self.assertIn(0x80006CEC, visits[-1][0].window.stops)

    def test_stale_destination_after_fault_or_wrong_pc_is_not_a_witness(self):
        reader = Mock()
        case = probe.signal((), 1, 0, materialize=True)
        for status, pc in (("TIMEOUT", probe.SIGNAL_END), ("STOP_BEFORE", 0x80006CEC)):
            reader.reference.return_value = {"status": status, "pc": pc, "registers": (0x80170144,) * 32}
            self.assertFalse(probe.materialized(reader, case, probe.SIGNAL_END - 4, 4, 0x80170144))
        reader.verify.assert_not_called()


class DiagnosticInputs(unittest.TestCase):
    def test_named_fields_only_apply_to_declared_inputs(self):
        for entry in probe.LEGACY_READS:
            args, fill = (probe.PAIR_ARGS, probe.SUB) if entry == probe.PAIR else ((probe.OBJECT, 0, 0, 0), 0)
            raw = probe.frame(entry, args, fill, (), complete=False)
            fixed = probe.frame(entry, args, fill, (), complete=True)
            self.assertNotEqual(raw.profile, fixed.profile)
            self.assertEqual(fixed.writes[:len(raw.writes)], raw.writes)
            self.assertEqual(probe.frame(entry, args, fill + 1, (), complete=True).profile, "wave4b")
            self.assertEqual(probe.frame(entry, (0,) * 4, fill, (), complete=True).profile, "wave4b")
            for address, _ in fixed.writes[len(raw.writes):]:
                self.assertTrue(address >= probe.OBJECT or address in (probe.COUNT1, probe.COUNT2))

    def test_signal_window_starts_before_address_construction(self):
        case = probe.signal((), 0, 1, materialize=True)
        self.assertEqual(case.entry, 0x8011B8A4)
        self.assertIn(probe.SIGNAL_END, case.window.stops)
        self.assertNotIn(controls.SIGNAL_STRING, case.args)
        self.assertEqual(dict(case.writes)[probe.COUNT1], bytes(4))
        self.assertEqual(dict(case.writes)[probe.OBJECT + 4], struct.pack("<I", 1))
        with self.assertRaises(ValueError):
            probe.signal((), 2, 0)

    def test_string_requires_the_exact_index_and_terminator(self):
        raw = b"abc\0"
        self.assertEqual(probe.string_at(raw, BASE), raw)
        for blob, address in ((raw, BASE - 1), (raw, BASE + 4), (b"x" * 256 + b"\0", BASE), (b"\0", BASE)):
            with self.subTest(address=address), self.assertRaises(ValueError):
                probe.string_at(blob, address)
        with self.assertRaisesRegex(ValueError, "index mismatch"):
            wave.check_strings(raw, {BASE: "abd"}, [BASE])

    def test_sealed_rows_reject_reorder_and_substitution(self):
        _, rows = wave.read_e9900_str_ledger(wave.MAP_DIR_DEFAULT)
        controls.check_part(rows)
        for invalid in (rows[::-1], rows[:-1], [rows[1], *rows[1:]]):
            with self.assertRaises(ValueError):
                controls.check_part(invalid)

    def test_wrong_image_does_not_construct_an_engine(self):
        with self.assertRaisesRegex(ValueError, "ILCE-6400"):
            probe.Reader(b"invalid", {}, frozenset())

    def test_missing_explicit_image_never_runs_the_promoter(self):
        absent = str(Path(__file__).with_suffix(".absent.bin"))
        with patch.dict(os.environ, VCD_FIRMWARE_BIN=absent), patch.object(wave, "run_promote") as promote:
            stderr = StringIO()
            with redirect_stderr(stderr), self.assertRaises(SystemExit) as failure:
                wave.main(["--replay-strings", "forward"])
            self.assertEqual(failure.exception.code, 2)
            self.assertIn("unpack_firmware", stderr.getvalue())
            promote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
