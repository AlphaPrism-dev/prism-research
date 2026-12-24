"""Real-QEMU receipts for the CP image sensor link (cp-slvsec, cp-imager-p2s), driven over qtest (no guest code).

PHY (CetusSlvsecMphy 0x38E3EC): the unit pair 0xF1248000 / 0xF1248100: +0x08 bit 25 follows bit 23 [A]; +0xD0
command groups read 0; a lane RX-valid bit (+0x48 bit 0) does not rise by itself (needs a sensor stream); the link
page 0xF3490000 lock status stays 0. With cp-slvsec=off the pages are unmapped (the stop at 0xF1248008).
Sensor control: a P2S frame {0x81, n, cmd, addr_hi, addr_lo, data} (cmd 0x81 write, 0x82 read) is launched by the
+0x800 write after the TX load, raises the pending status (+0x904 bit 0) after its time and the start bit
self-clears; a read element returns the written value in RX wire byte 3 and 0 for a register never written.

Run deliberately: A6700_QEMU_TESTS=1, QBIN pointing at a binary with cp-slvsec and cp-imager-p2s.
"""

import os
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp
from tests.test_a6700_cpjpeg_qtest import Qtest

PHY0, PHY1, LINK, P2S = 0xF1248000, 0xF1248100, 0xF3490000, 0xF4800000


def words(data: bytes):
    data = data + b"\0" * (-len(data) % 4)
    return [int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4)]


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class CpSlvsecQtest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.err = Path(self.tmp.name) / "stderr.log"

    def q(self, extra=""):
        return Qtest(cp.QBIN, f"sony-a6700-cp,cp-image={cp.DEFAULT_IMAGE}{extra}", self.err)

    def frame(self, q, frame, cfg1):
        q.w32(P2S + 0x308, cfg1)
        q.w32(P2S + 0x800, 3)
        q.w32(P2S + 0x300, 1)
        for i, w in enumerate(words(frame)):
            q.w32(P2S + 0x340 + 4 * i, w)
        q.w32(P2S + 0x800, 0)               # launch (mode 0 write after the load)
        self.assertEqual(q.r32(P2S + 0x904) & 1, 0)             # not done at once
        q.assertok(q.cmd("clock_step 1000000"))
        self.assertEqual(q.r32(P2S + 0x904) & 1, 1)             # pending after the frame time
        self.assertEqual(q.r32(P2S + 0x300) & 1, 0)             # start bit self-cleared
        q.w32(P2S + 0x904, 1)
        self.assertEqual(q.r32(P2S + 0x904) & 1, 0)             # write 1 clears it

    def test_phy_ready_follows_bit23(self):
        q = self.q()
        try:
            for base in (PHY0, PHY1):
                self.assertEqual(q.r32(base + 8) & (1 << 25), 0)
                q.w32(base + 8, 1 << 23)
                self.assertEqual(q.r32(base + 8) & (1 << 25), 1 << 25)
                q.w32(base + 8, 0)
                self.assertEqual(q.r32(base + 8) & (1 << 25), 0)
                q.w32(base + 0xD0, 0xF << 12)
                self.assertEqual(q.r32(base + 0xD0), 0)             # command groups complete
                q.w32(base + 0x48, 0x50000000)
                self.assertEqual(q.r32(base + 0x48) & 1, 0)         # RX valid needs a sensor stream
            q.w32(LINK + 0x6D0, 1)
            self.assertEqual(q.r32(LINK + 0x6F0) & 1, 0)            # no lock without a stream
            self.assertEqual(q.r32(LINK + 0x6E0), 0)
        finally:
            q.close()

    def test_phy_off_is_unmapped(self):
        q = self.q(",cp-slvsec=off")
        try:
            q.cmd(f"readl 0x{PHY0 + 8:x}")      # the fail-closed rule may end the process
        except RuntimeError:
            pass
        finally:
            q.close()
        self.assertIn("UNMAPPED read addr=0xf1248008", self.err.read_text())

    def test_p2s_write_then_readback(self):
        q = self.q()
        try:
            self.frame(q, bytes([0x81, 0x04, 0x81, 0x01, 0x9E, 0xA5, 0x00]), 2)
            self.frame(q, bytes([0x81, 0x07, 0x82, 0x01, 0x9E, 0, 0, 0, 0, 0x00]), 1)
            rx = q.r32(P2S + 0xA00)
            self.assertEqual(rx & 0xFF, 0xA5)                       # wire byte 3 = register 0x019E
            self.assertEqual(q.r32(P2S + 0xA04) >> 24, 0)           # not read
            # two registers: one element, 4 dummy bytes each; values at wire bytes 3 and 4
            self.frame(q, bytes([0x81, 0x0B, 0x82, 0x01, 0x9E]) + bytes(8) + b"\0", 1)
            self.assertEqual(q.r32(P2S + 0xA00) & 0xFF, 0xA5)
            self.assertEqual(q.r32(P2S + 0xA04) >> 24, 0)           # 0x019F never written reads 0 [U]
            self.frame(q, bytes([0x81, 0x05, 0x81, 0x01, 0x9E, 0xA5, 0x5A, 0x00]), 2)
            self.frame(q, bytes([0x81, 0x0B, 0x82, 0x01, 0x9E]) + bytes(8) + b"\0", 1)
            self.assertEqual(q.r32(P2S + 0xA00) & 0xFF, 0xA5)
            self.assertEqual(q.r32(P2S + 0xA04) >> 24, 0x5A)
        finally:
            q.close()
        self.assertIn("SENSOR_REG_0x019f never written", self.err.read_text())
        self.assertIn("read SENSOR_REG_0x019e x2", self.err.read_text())

    def test_p2s_off_is_plain_storage(self):
        q = self.q(",cp-imager-p2s=off")
        try:
            q.w32(P2S + 0x300, 1)
            q.w32(P2S + 0x340, 0x9E018103)
            q.w32(P2S + 0x800, 0)
            q.assertok(q.cmd("clock_step 1000000"))
            self.assertEqual(q.r32(P2S + 0x904), 0)
            self.assertEqual(q.r32(P2S + 0x300) & 1, 1)
        finally:
            q.close()


if __name__ == "__main__":
    unittest.main()
