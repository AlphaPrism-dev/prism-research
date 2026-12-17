"""Regress the live path with edge pairs retained separately from scene data."""
from collections import Counter
import csv
from hashlib import sha256
from pathlib import Path
import unittest

from research.device.zve10_ram_boot import stage1_live as model


def read_rows(name):
    with Path(model.__file__).with_name(name).open(encoding="ascii") as source:
        return list(csv.DictReader(source))


class Stage1Live(unittest.TestCase):
    def test_edge_samples(self):
        totals = Counter()
        for row in read_rows("stage1_pairs.csv"):
            case = row["case"]
            regs = list(model.FRONT.get(case, model.DEFAULT_FRONT))
            if case in model.PROBES:
                offset, value = model.PROBES[case]
                regs[(offset - 0x3000)//4] = value
            x = 2002 + int(row["x_parity"])
            y = int(row["y_parity"])
            actual = model.live_sample(int(row["reference"]), x, y, regs, model.CASES[case])
            self.assertEqual(actual, int(row["output"]), row)
            totals[case] += int(row["count"])
        self.assertEqual(len(totals), 18)
        self.assertEqual(set(totals.values()), {2244})

    def test_live_zero_gain_frames(self):
        rows = read_rows("stage1_live.csv")
        self.assertEqual(len(rows), 29)
        self.assertEqual(sum(int(r["scene_independent_samples"]) for r in rows), 29812338)
        for case in ("zero", "dither"):
            row, = (r for r in rows if r["case"] == case)
            seed = int(row["seed"]) if row["seed"] else None
            frame = model.live_frame(bytes(2016*1122), model.DEFAULT_FRONT, model.CASES[case], seed)
            self.assertEqual(sha256(frame).hexdigest(), row["raw_sha256"])

    def test_window_and_gain_order(self):
        def sample(x, y):
            return model.live_sample(556, x, y, model.CHAIN, model.CASES["chain"])
        self.assertEqual([sample(x,y) for y in range(2) for x in range(2)], [396,540,540,1588])
        self.assertEqual(sample(2002,0), 396)
        self.assertEqual(sample(2004,0), model.gain_sample(139, 129))
