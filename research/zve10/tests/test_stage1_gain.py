"""Regression tests for the CamHead gain arithmetic and live traces."""
import csv
import hashlib
from pathlib import Path
import struct
import unittest

from research.device.zve10_ram_boot import stage1_gain
from research.device.zve10_ram_boot.stage1_registers import coefficient_3400


def rows(name):
    with Path(stage1_gain.__file__).with_name(name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


class Stage1Gain(unittest.TestCase):
    def test_table_codes(self):
        for exponent, expected in [(-9, 0), (-8, 1), (-1, 128), (0, 256),
                                   (1, 512), (7, 32768), (8, 0), (24, 65535)]:
            self.assertEqual(coefficient_3400(4096 - exponent*256), expected)

    def test_rounding(self):
        f = stage1_gain.gain_sample
        self.assertEqual([f(x, 128) for x in (0, 1, 127, 128, 129, 130)],
                         [256, 260, 512, 512, 516, 516])
        self.assertEqual([f(x, 512) for x in (0, 128, 4095)], [0, 512, 16380])
        self.assertTrue(all(f(x, 256) == x << 2 for x in range(4096)))

    def test_gain_captures(self):
        samples = rows("stage1_gain.csv")
        self.assertTrue(set("0123456789").issubset({r["run"].split("-")[2] for r in samples}))
        for row in samples:
            with self.subTest(run=row["run"]):
                stage1_gain.verify(row)

    def test_full_frame_probes(self):
        probes = rows("stage1_probes.csv")
        self.assertEqual({r["test"] for r in probes},
                         {"mask", "levels", "3000", "3010", "3024", "3400", "01c0"})
        for row in probes:
            gain = [256]*6
            if row["test"] == "3400":
                gain[0] = int(row["probe"], 16)
            tile = stage1_gain.tile(0xf1, [0x123, 0x456, 0x789], gain)
            frame = b"".join(struct.pack("<I", word)*1008 for word in tile)*561
            self.assertEqual(hashlib.sha256(frame).hexdigest(), row["raw_sha256"])
            self.assertEqual(int(row["different_pixels"]), 565488 if gain[0] == 128 else 0)
