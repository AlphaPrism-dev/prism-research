"""CamHead register traces without a firmware dump or camera."""
from struct import pack_into
import unittest

from research.device.zve10_ram_boot.stage1_windows import LOAD_ORDER, window_writes


class Stage1Windows(unittest.TestCase):
    def setUp(self):
        self.obj = bytearray(0x180)
        self.cfg = bytearray(0x660)
        self.sensor = bytearray(0x50)
        # S1T_WINDOWS, stage1-map-0-win01. Other config fields are synthetic.
        values = [
            0, 0x01f80489, 0x0001001c, 0x01f80489, 0x0001001c, 0x01f80489,
            0x0001001c, 0x01f60489, 0x0001001c, 0x01f60489, 0x01c3048b,
            0x0201048d, 0x0001001c, 0x01f50489,
        ]
        for i, value in enumerate(values):
            index = LOAD_ORDER.index(0x428 + 4*i)
            pack_into("<I", self.cfg, 0x88 + 4*index, value)

    def changes(self, status=0x10000):
        return window_writes(self.obj, self.cfg, self.sensor, status)[21:]

    def test_inclusive_span(self):
        self.obj[0x150] = 1
        pack_into("<II", self.obj, 0xdc, 2016, 1134)
        self.assertEqual(self.changes(), [(0x438, 0x1001c), (0x43c, 0x1f80489)])
        pack_into("<iiII", self.obj, 0xd4, -3, -100, 2015, 1122)
        self.assertEqual(self.changes(), [(0x438, 0x10000), (0x43c, 0x1f70461)])

    def test_independent_clamps(self):
        pack_into("<ii", self.obj, 0x148, 9, -32)
        pack_into("<ii", self.obj, 0x154, -8, 4)
        self.assertEqual(self.changes(), [
            (0x438, 0x10000), (0x43c, 0x1f8046d),
            (0x440, 0x30000), (0x444, 0x1f8046d),
            (0x448, 0x30000), (0x44c, 0x1f8046d),
            (0x458, 28), (0x45c, 0x1f40489),
        ])

    def test_status_gate(self):
        self.assertEqual(self.changes(), [])
        self.assertEqual(self.changes(0), [(0x100, 0x1d5), (0x104, 0)])
        self.obj[0x16c] = 0xff
        self.assertEqual(self.changes(0), [(0x100, 0x1d4), (0x104, 1)])
