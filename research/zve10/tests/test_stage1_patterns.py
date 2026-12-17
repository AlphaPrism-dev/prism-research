"""Full W0 spatial regressions using the saved register words and raw hashes."""
import csv
from hashlib import sha256
from pathlib import Path
import unittest

from research.device.zve10_ram_boot import stage1_patterns as model


class Stage1Patterns(unittest.TestCase):
    def test_all_measured_profiles(self):
        for filename, count in (("stage1_patterns.csv", 43), ("stage1_tpg_profiles.csv", 10)):
            with Path(model.__file__).with_name(filename).open(encoding="utf-8-sig") as source:
                rows = list(csv.DictReader(source))
            self.assertEqual(len(rows), count)
            self.assertEqual({int(row["profile"]) for row in rows}, set(range(10)))
            for row in rows:
                with self.subTest(run=row["run"]):
                    regs = [int(row[f"reg{off:04x}"], 16) for off in range(0x3300, 0x332c, 4)]
                    origin = int(row.get("reg0438", "1001c"), 16)
                    gains = tuple(map(int, row["coefficients"].split())) if "coefficients" in row else (256,)*6
                    seed = int(row["seed"]) if row.get("seed") else None
                    raw = model.frame(int(row["profile"]), regs, gains, origin=origin, seed=seed)
                    if seed:
                        self.assertEqual(model.identify_phase(raw[:200], int(row["profile"]), regs, list(gains)), seed)
                    self.assertEqual(len(raw), 4523904)
                    self.assertEqual(sha256(raw).hexdigest(), row["raw_sha256"])

    def test_sweep_code_coverage(self):
        coverage = [set() for _ in range(4)]
        with Path(model.__file__).with_name("stage1_patterns.csv").open() as source:
            for row in csv.DictReader(source):
                if not row["run"].startswith("stage1-sweep-"):
                    continue
                self.assertEqual(row["coefficients"], "129 255 257 511 256 256")
                regs = [int(row[f"reg{off:04x}"], 16) for off in range(0x3300, 0x332c, 4)]
                self.assertEqual(regs[0], 0x1000f1)
                self.assertEqual(row["reg0438"], "0001001c")
                for lane in range(4):
                    color = lane // 2 + lane % 2
                    word = regs[5 + color]
                    for x in range(lane // 2, 2016, 2):
                        ramp = model.pattern(1, x + 4, 28 + lane % 2, color, regs)
                        coverage[lane].add(min(word >> 16, (word & 4095) + ramp))
        for codes in coverage:
            self.assertEqual(codes, set(range(4096)))
