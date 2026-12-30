"""VPH checks with constructed inputs. The stock ARM and board runs are opt-in."""
from __future__ import annotations

import hashlib
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from project_paths import PROJECT_ROOT
from tools.research import avcam_vph_transition as vph


class SamplingTests(unittest.TestCase):
    def test_extract_from_the_corresponding_load(self):
        word = 0x0B0D0917
        self.assertEqual(vph.fields([word] * 5), (11, 13, 9, 1, 7))
        self.assertEqual(vph.fields([0x0B000000, 0x000D0000, 0x900, 0x10, 7]),
                         (11, 13, 9, 1, 7))
        self.assertEqual(vph.fields([~word & 0xFFFFFFFF] * 5), (4, 2, 6, 0, 0))

    def test_bad_samples_do_not_turn_into_zero(self):
        for words in ((0,) * 4, (0,) * 6, (0, 0, -1, 0, 7), (0, 0, 0, 0, 1 << 32)):
            with self.subTest(words=words), self.assertRaises(ValueError):
                vph.fields(words)

    def test_virtual_clock_joint_period_and_splits(self):
        self.assertEqual([i for i in range(81) if vph.cadence(i) == 0x907], [39, 79])
        window = tuple(map(vph.cadence, range(27, 32)))
        self.assertNotIn(0x907, window)
        self.assertEqual(vph.fields(window), (0, 0, 9, 0, 7))
        self.assertEqual(vph.fields(window[::-1]), (0, 0, 9, 0, 3))

    def test_write_receipt_binds_pc_address_width_value_and_order(self):
        first = (0x1234, 0xF3440108, 4, 17)
        last = (0x1234, 0xF3440108, 4, 16)
        raw = struct.pack("<8I", *first, *last)
        expected = hashlib.sha256(raw).hexdigest()
        self.assertEqual(vph.write_digest([first, last]), expected)
        self.assertNotEqual(vph.write_digest([last, first]), expected)
        for i in range(4):
            altered = list(first)
            altered[i] ^= 1
            self.assertNotEqual(vph.write_digest([altered, last]), expected)

    def test_wrong_order_and_wrong_site_are_distinct_from_a_status_miss(self):
        words = [0x907] * 5
        observed = list(zip(vph.STATUS_PCS, words, strict=True))
        self.assertEqual(vph.verify_reads(observed), (0, 0, 9, 0, 7))
        for wrong in (observed[:-1], observed[::-1], observed + observed[:1],
                      [(0x1234, 0x907), *observed[1:]]):
            with self.assertRaises(ValueError):
                vph.verify_reads(wrong)

    def test_reject_incomplete_qemu_configuration(self):
        with patch.object(vph, "digest", side_effect=AssertionError("unexpected file access")):
            self.assertIsNone(vph.board_binary(None, None))
            for root, pin in ((None, "0" * 64), (Path("board"), None), (Path("board"), "abc")):
                with self.subTest(root=root), self.assertRaises(ValueError):
                    vph.board_binary(root, pin)

    def test_check_pins_before_cpu_execution(self):
        work = PROJECT_ROOT / "artifacts" / "tests"
        work.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work) as d, patch.object(vph.uc, "Uc") as cpu:
            path = Path(d) / "av-cam.bin"
            with self.assertRaisesRegex(ValueError, "unpack_firmware"):
                vph.ensure_ready(path)
            path.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError, "indexed av-cam"):
                vph.ensure_ready(path)
            fake = vph.qemu_runtime.qemu_binary(Path(d))
            fake.parent.mkdir(parents=True, exist_ok=True)
            fake.write_bytes(b"test only")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                vph.board_binary(Path(d), "0" * 64)
            cpu.assert_not_called()


def events():
    """One constructed cycle. Only the movie and its return are replay inputs."""
    for i, mode in enumerate((0, 4, 6, 4), 1):
        yield {"type": "probe_hit", "va": hex(vph.QUEUE), "hit": i, "id": "write_cmd",
               "regs": {"r0": "0x1000"},
               "deref": [{"addr": "0x1000", "hex": mode.to_bytes(4, "little").hex()}]}
        yield {"type": "probe_hit", "va": hex(vph.SERVICE), "hit": i, "id": "manager"}
        if i == 3:
            yield {"type": "probe_hit", "va": "0x63a334d2", "id": "flag_cmp", "hit": 1,
                   "regs": {"r0": "0x1"}}
        if i == 4:
            yield {"type": "probe_hit", "va": "0x63a33038", "id": "return23", "hit": 1}
            for pc in vph.STATUS_PCS:
                yield {"type": "mem", "pc": hex(pc), "rw": "R", "val": "0x907",
                       "pa": "0xf344011c", "va": "0xf344011c", "size": 4, "repeat": 1}
            yield {"type": "probe_hit", "va": "0x63a33052", "id": "sampled", "hit": 1,
                   "deref": [{"addr": "0x6449602d", "hex": "0000090007"}]}
        yield {"type": "mem", "pc": "0x63a28522", "rw": "W", "val": "0x10",
               "pa": "0xf3440108", "va": "0xf3440108", "size": 4, "repeat": 1}
        yield {"type": "probe_hit", "va": hex(vph.PUBLISH), "hit": i, "id": "publish"}


class ObservationTests(unittest.TestCase):
    def test_extract_only_the_requested_cycles(self):
        groups = vph.trace_inputs(events(), 1)
        self.assertEqual([g["mode"] for g in groups], [6, 4])
        self.assertEqual(groups[0]["writes"], [(0x63A28522, 0xF3440108, 4, 16)])
        self.assertEqual(groups[1]["samples"], [[0x907] * 5])
        for count in (0, 2, 33):
            with self.subTest(count=count), self.assertRaises(ValueError):
                vph.trace_inputs(events(), count)

    def test_missing_or_changed_observations(self):
        rows = list(events())
        for name in ("manager", "write_cmd", "flag_cmp", "return23", "sampled", "publish"):
            index = max(i for i, row in enumerate(rows) if row.get("id") == name)
            with self.subTest(removed=name), self.assertRaises(ValueError):
                vph.trace_inputs(rows[:index] + rows[index + 1:], 1)
        for changes in ({"pc": "0"}, {"val": "0"}, {"size": 2}, {"repeat": 2},
                        {"va": "0"}, {"rw": "W"}):
            altered = [{**row, **changes} if row.get("rw") == "R" else row for row in rows]
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                vph.trace_inputs(altered, 1)

    def test_bad_trace_pin_rejected_before_cpu(self):
        with patch.object(vph, "digest", return_value="1" * 64), patch.object(vph, "Replay") as cpu:
            with self.assertRaisesRegex(ValueError, "TCG SHA-256"):
                vph.trace_replay(b"", Path("example"), "2" * 64, 1)
            cpu.assert_not_called()


@unittest.skipUnless(os.environ.get("PRISM_VPH_AVCAM"), "set PRISM_VPH_AVCAM for stock ARM")
class FirmwareTests(unittest.TestCase):
    def test_offline(self):
        result = vph.replay(vph.ensure_ready(Path(os.environ["PRISM_VPH_AVCAM"])))
        self.assertEqual(result["steady"]["passed_gate"], 2)
        self.assertEqual(result["steady"]["trials"], 256)
        self.assertEqual(result["split"]["output_modes"], [4, 6])
        self.assertEqual(result["pending"]["outputs"], [6, 6, 4, 6])

    @unittest.skipUnless(os.environ.get("PRISM_VPH_QEMU_DIR"), "opt in to the local board")
    def test_board(self):
        exe = vph.board_binary(Path(os.environ["PRISM_VPH_QEMU_DIR"]),
                               os.environ.get("PRISM_VPH_QEMU_SHA256"))
        result = vph.board_trials(vph.ensure_ready(Path(os.environ["PRISM_VPH_AVCAM"])), exe)
        self.assertIsNone(result["default"]["return_tick"])
        self.assertEqual(result["opt_in"]["return_ticks"], [39, 79])


if __name__ == "__main__":
    unittest.main()
