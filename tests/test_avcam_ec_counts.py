"""E1300013. Constructed thresholds and exact integer rounding only."""
from pathlib import Path
import tempfile
import unittest

from tools.research import avcam_ec_counts as ec


def synthetic():
    return ec.Thresholds(tuple(tuple(base - i * 10 for i in range(64)) for base in (5300, 5290, 5280)))


class CountTable(unittest.TestCase):
    def test_exact_ratio_and_power_of_two_shifts(self):
        for power in range(-9, 10):
            num, den = (1 << power, 1) if power >= 0 else (1, 1 << -power)
            self.assertEqual(ec.logarithmic_code(num, den), 4096 + 256 * power)
        self.assertEqual(ec.logarithmic_code(60000, 1001), 0x15E8)
        self.assertEqual(ec.logarithmic_code(50, 1), 0x15A5)
        self.assertEqual(ec.logarithmic_code(48, 1), 0x1596)
        for args in ((1, 0), (0, 1), (-1, 2)):
            with self.assertRaises(ValueError):
                ec.logarithmic_code(*args)

    def test_equality_and_saturation_at_64(self):
        table = synthetic()
        for index, threshold in enumerate(table.columns[0], 1):
            self.assertEqual(table.count(threshold, 0, 0), (index, 0))
            self.assertEqual(table.count(threshold - 1, 0, 0), (min(index + 1, 64), 0))
        self.assertEqual(table.count(0, 1, 0), (64, 0))

    def test_first_flag_has_priority(self):
        table = synthetic()
        self.assertEqual([table.count(5280, a, b)[0] for a, b in ((0, 0), (0, 1), (1, 0), (1, 1))],
                         [3, 1, 2, 2])

    def test_secondary_code_order_differs_from_numerical_order(self):
        table = synthetic()
        for first in (0, 1):
            for threshold, tag in zip(ec.CUTS[first], (7, 4, 6, 3, 5, 2, 1), strict=True):
                for second in (0, 1):
                    self.assertEqual(table.count(threshold, first, second), (0, tag))
                    self.assertNotEqual(table.count(threshold - 1, first, second), (0, tag))
        self.assertEqual(table.count(65535, 0, 0), (0, 7))

    def test_invalid_shapes_and_non_monotone_columns(self):
        col = synthetic().columns[0]
        for columns in ((col, col), (col[:63], col, col), (col, col[::-1], col),
                        (col, col, col[:-1] + (col[-2],)), (col, col, (65536,) + col[1:])):
            with self.assertRaises(ValueError):
                ec.Thresholds(columns)
        for args in ((-1, 0, 0), (65536, 0, 0), (0, 2, 0), (1, 0, -1)):
            with self.assertRaises(ValueError):
                synthetic().count(*args)

    def test_minimal_change_to_a_threshold(self):
        base = synthetic()
        altered = list(base.columns[2])
        altered[6] += 3
        table = ec.Thresholds((*base.columns[:2], tuple(altered)))
        differences = [n for n in range(5200, 5300) if table.count(n, 0, 1) != base.count(n, 0, 1)]
        self.assertEqual(differences, [5220, 5221, 5222])

    def test_missing_and_short_files_cannot_reach_unicorn(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with self.assertRaisesRegex(FileNotFoundError, "unpack_firmware"):
                ec.ensure_ready(path)
            image = path / ec.IMAGE
            image.parent.mkdir()
            image.write_bytes(b"short")
            with self.assertRaisesRegex(ValueError, "size"):
                ec.ensure_ready(path)
        with self.assertRaisesRegex(ValueError, "converter image"):
            ec.Converter(b"short")
