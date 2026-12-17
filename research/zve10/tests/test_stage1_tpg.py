"""Offline regression tests using only the small Stage 1 evidence tables."""
import csv
import hashlib
from pathlib import Path
import unittest

from research.device.zve10_ram_boot import check_stage1_tpg, decode_stage1_tpg_bits


def evidence(name):
    path = Path(check_stage1_tpg.__file__).with_name(name)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


class Stage1TPG(unittest.TestCase):
    def test_first_frames(self):
        rows = evidence("stage1_tpg_profiles.csv")
        self.assertEqual([int(r["profile"]) for r in rows], list(range(10)))
        for row in rows:
            regs = [int(row[f"reg{offset:04x}"], 16) for offset in range(0x3300, 0x332c, 4)]
            raw = check_stage1_tpg.expected_tile(regs)
            self.assertEqual(len(raw), 4523904)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), row["raw_sha256"])
            self.assertEqual(int(row["different_pixels"]), 0)

    def test_phase_masks(self):
        for row in evidence("stage1_tpg_evidence.csv"):
            regs = [int(row["control"], 16)] + [0] * 4
            regs.extend(int(row[k], 16) for k in ("reg3314", "reg3318", "reg331c"))
            raw = check_stage1_tpg.expected_tile(regs)
            for key, offset in (("even_word0", 0), ("odd_word0", 4032)):
                self.assertEqual(int.from_bytes(raw[offset:offset+4], "little"), int(row[key], 16))
            self.assertEqual(int(row["bad_pixels"]), 0)

    def test_bit_routes(self):
        rows = evidence("stage1_tpg_bits.csv")
        decode_stage1_tpg_bits.recover(rows[::-1])
        with self.assertRaises(ValueError):
            decode_stage1_tpg_bits.recover(rows[:-1])
        rows[0]["even"] = f"{int(rows[0]['even'], 16) ^ 4:08x}"
        with self.assertRaises(ValueError):
            decode_stage1_tpg_bits.recover(rows)
