"""Real-QEMU receipts for the CP image processing register space (cp-isp), driven over qtest (no guest code).

The windows are plain storage: writes read back, nothing completes by itself. With cp-isp=off the first
access of the CP boot (RcHwAccess interrupt-enable clear at 0xF4340004, run cf-slvs2) is unmapped again.

Run deliberately: A6700_QEMU_TESTS=1, QBIN pointing at a binary with cp-isp.
"""

import os
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp
from tests.test_a6700_cpjpeg_qtest import Qtest

# one word per family: core unit 3 resizer, core 6 sub-block C, a front resizer unit, an F348 page
SAMPLES = (0xF4340004, 0xF46C0100, 0xF3E90000, 0xF3486000, 0xF3C1C000, 0xFF000000, 0xFF0DFFFC)


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class CpIspQtest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.err = Path(self.tmp.name) / "stderr.log"

    def q(self, extra=""):
        return Qtest(cp.QBIN, f"sony-a6700-cp,cp-image={cp.DEFAULT_IMAGE}{extra}", self.err)

    def test_windows_store_and_nothing_completes(self):
        q = self.q()
        try:
            for addr in SAMPLES:
                self.assertEqual(q.r32(addr), 0)
                q.w32(addr, 0x303)
                self.assertEqual(q.r32(addr), 0x303)
            q.assertok(q.cmd("clock_step 100000000"))
            self.assertEqual(q.r32(0xF4341010), 0)      # no status appears by itself
        finally:
            q.close()

    def test_port_stop_clears_active_and_zpd_table_stores(self):
        q = self.q()
        try:
            q.w32(0xF35A0110, 1)
            q.w32(0xF35A0100, 1)
            self.assertEqual(q.r32(0xF35A0110), 1)      # only the stop write of 0 clears it
            q.w32(0xF35A0100, 0)
            self.assertEqual(q.r32(0xF35A0110), 0)
            q.w32(0xF35A0004, 0xF)                      # write-1-clear status, nothing sets it
            self.assertEqual(q.r32(0xF35A0004), 0)
            q.w32(0xF580FFE0, 0xFFFFFFFF)
            self.assertEqual(q.r32(0xF580FFE0), 0xFFFFFFFF)
        finally:
            q.close()

    def test_containers_follow_their_models(self):
        for opt, cmd, line in (
                (",cp-camcore=off", "writel 0xf3410158 0x1", "UNMAPPED write addr=0xf3410158"),
                (",cp-aif-window=off", "readl 0xf3411008", "UNMAPPED read addr=0xf3411008")):
            q = self.q(opt)
            try:
                q.cmd(cmd)                  # the fail-closed rule may end the process
            except RuntimeError:
                pass
            finally:
                q.close()
            self.assertIn(line, self.err.read_text())

    def test_off_is_unmapped(self):
        q = self.q(",cp-isp=off")
        try:
            q.cmd("readl 0xf4340004")       # the fail-closed rule may end the process
        except RuntimeError:
            pass
        finally:
            q.close()
        self.assertIn("UNMAPPED read addr=0xf4340004", self.err.read_text())


if __name__ == "__main__":
    unittest.main()
