"""Real-QEMU receipt for cp-vfxmix (VFXMIX units 0xF5540000 + n * 0x10000), driven over qtest.

GO on an AIC port sets and holds the busy bit until the transfer completes; completion clears GO, sets
bit 0 of the port nibble in the unit status (+0x00, write-1-to-clear) and nothing else; the mixer
registers (+0x1004..) are storage. With =off the page is unmapped. No pixel data is checked: the model
produces none.

Run deliberately: A6700_QEMU_TESTS=1, QBIN pointing at a binary with cp-vfxmix.
"""

import os
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp
from tests.test_a6700_cpjpeg_qtest import Qtest

U0 = 0xF5540000


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class CpVfxmixQtest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.err = Path(self.tmp.name) / "stderr.log"

    def q(self, extra=""):
        return Qtest(cp.QBIN, f"sony-a6700-cp,cp-image={cp.DEFAULT_IMAGE}{extra}", self.err)

    def test_go_busy_done_w1c(self):
        q = self.q(",cp-vfxmix=on")
        try:
            q.w32(U0 + 0x1004, 0x180)                           # the first write of the driver
            self.assertEqual(q.r32(U0 + 0x1004), 0x180)
            q.w32(U0 + 0x1080, 0x130011)                        # a decoded mode and format (see the display test)
            q.w32(U0 + 0x1100, 0x1020016B)
            for port in (0x200, 0x380):                         # one 2-pixel line in CP DRAM, R0 -> W0
                q.w32(U0 + port + 0x20, 0x02000000 if port == 0x200 else 0x02100000)
                q.w32(U0 + port + 0x24, 4)
            q.w32(U0 + 0x200, 1)                                # R0 GO
            q.w32(U0 + 0x380, 1)                                # W0 GO
            self.assertEqual(q.r32(U0 + 0x200) & 1, 1)          # busy
            self.assertEqual(q.r32(U0) & 0x1001, 0)             # no status yet
            q.assertok(q.cmd("clock_step 2000000"))
            self.assertEqual(q.r32(U0 + 0x200) & 1, 0)
            self.assertEqual(q.r32(U0 + 0x380) & 1, 0)
            self.assertEqual(q.r32(U0 + 0x280) & 1, 0)          # R1 never started
            self.assertEqual(q.r32(U0), 0x1001)                 # R0 and W0 nibble bit 0
            q.w32(U0, 0x6000 | 0x7)                             # the ISR: 7 to R0, 6 to W0
            self.assertEqual(q.r32(U0), 0x1000)                 # W0 bit 0 survives the 6
            q.w32(U0, 0x1000)
            self.assertEqual(q.r32(U0), 0)
            q.w32(U0 + 0x380, 1)                                # a stop before completion cancels it
            q.w32(U0 + 0x380, 0)
            q.assertok(q.cmd("clock_step 2000000"))
            self.assertEqual(q.r32(U0), 0)
        finally:
            q.close()

    def test_off_is_unmapped(self):
        q = self.q(",cp-vfxmix=off")
        try:
            try:
                q.cmd(f"readl 0x{U0 + 0x1004:x}")
            except RuntimeError:
                pass
        finally:
            q.close()
        self.assertIn("UNMAPPED", self.err.read_text(errors="replace"))


if __name__ == "__main__":
    unittest.main()
