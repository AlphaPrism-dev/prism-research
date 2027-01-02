"""E9453 removable SD slot of the AP: the controller is always there, the slot is empty without a card image.

Real-QEMU receipts over qtest (A6700_QEMU_TESTS=1, QBIN with the default-on sd-slot); no guest code runs.
Checked: Clock Control 0x2C of the SDHCI at 0xF10D2000 reports internal-clock-stable after the enable
(the bit mmc_drv.ko wait_internal_clock_stable polls, mmc_drv.ko 0x29470), Present State 0x24 bit 16
(card inserted) and the SCU media word 0xF1388F44 bit 24 (active low, mcmn_drv.ko) for an empty slot, and
for a small blank image on IF_SD index 1; sd-slot=off leaves the controller out.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.research.a6700_run import QBIN

SDHCI = 0xF10D2000
CLKCON = SDHCI + 0x2C
PRNSTS = SDHCI + 0x24
SCU_MEDIA = 0xF1388F44
CARD_INSERTED = 1 << 16


class Qtest:
    def __init__(self, extra_args, machine_opts, stderr_path):
        self.err = open(stderr_path, "w")
        self.p = subprocess.Popen(
            [str(QBIN), "-M", machine_opts, "-accel", "qtest", "-qtest", "stdio",
             "-display", "none", "-serial", "null", "-monitor", "none", "-no-reboot", *extra_args],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err, text=True)

    def cmd(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        while True:
            out = self.p.stdout.readline()
            if not out:
                raise RuntimeError(f"qtest ended on {line!r}")
            out = out.strip()
            if out.startswith("OK") or out.startswith("FAIL"):
                return out

    def r32(self, addr):
        return int(self.cmd(f"readl 0x{addr:x}").split()[1], 16)

    def r16(self, addr):
        return int(self.cmd(f"readw 0x{addr:x}").split()[1], 16)

    def w16(self, addr, val):
        resp = self.cmd(f"writew 0x{addr:x} 0x{val & 0xFFFF:x}")
        if not resp.startswith("OK"):
            raise AssertionError(resp)

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=10)
        except Exception:  # pragma: no cover - teardown only
            self.p.kill()
        self.err.close()


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class SdSlotQtest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def open(self, opts="sony-a6700", sd_image=None):
        kernel = Path(self.tmp.name) / "kernel.bin"      # the machine requires -kernel; no guest code runs
        kernel.write_bytes(bytes(4096))
        extra = ["-kernel", str(kernel)]
        if sd_image:
            extra += ["-drive", f"if=sd,index=1,format=raw,file={sd_image}"]
        q = Qtest(extra, opts, Path(self.tmp.name) / "stderr.log")
        self.addCleanup(q.close)
        return q

    def test_empty_slot_clock_stable_and_no_card(self):
        q = self.open()
        q.w16(CLKCON, 0x0001)                       # internal clock enable
        self.assertTrue(q.r16(CLKCON) & 0x2)        # internal clock stable
        self.assertEqual(q.r32(PRNSTS) & CARD_INSERTED, 0)
        self.assertEqual((q.r32(SCU_MEDIA) >> 24) & 1, 1)   # raw 1 = no media

    def test_blank_image_is_detected(self):
        img = Path(self.tmp.name) / "blank.raw"
        with open(img, "wb") as f:
            f.truncate(4 * 1024 * 1024)
        q = self.open(sd_image=img)
        q.w16(CLKCON, 0x0001)
        self.assertTrue(q.r16(CLKCON) & 0x2)
        self.assertEqual(q.r32(PRNSTS) & CARD_INSERTED, CARD_INSERTED)
        self.assertEqual((q.r32(SCU_MEDIA) >> 24) & 1, 0)   # raw 0 = SD inserted

    def test_slot_off_control_has_no_controller(self):
        q = self.open("sony-a6700,sd-slot=off")
        q.w16(CLKCON, 0x0001)
        self.assertFalse(q.r16(CLKCON) & 0x2)


if __name__ == "__main__":
    unittest.main()
