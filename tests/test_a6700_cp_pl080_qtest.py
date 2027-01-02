"""Real-QEMU receipt for the CP's shared PL080 (hw/misc/a6700-pl080.c), driven over qtest (no guest code).

Checked with its two clients, the SPI master (request line 4) and the lens UART (line 8): a linked list, the
terminal count of the last item only, raw and masked status, the per-channel interrupt line (GIC pending bit),
IntTCClear of one channel beside the other, and a masked channel that raises nothing.

Run deliberately: A6700_QEMU_TESTS=1, QBIN pointing at a binary with the shared PL080.
"""

import os
import struct
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp
from tests.test_a6700_cpjpeg_qtest import Qtest

PL = 0xF1058000
SSI = 0xF101C000
GICD_ISPENDR = 0xF13A1200
RAM = 0x00100000
I = 1 << 31
SI = 1 << 26
WORDS_TO_16 = 2 << 18 | 1 << 21     # 32-bit source, 16-bit destination
WORDS_TO_8 = 2 << 18                # 32-bit source, 8-bit destination


def config(dest_line, itc=True):
    return 1 | dest_line << 6 | 1 << 11 | 1 << 14 | (1 << 15 if itc else 0)


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class CpPl080Qtest(unittest.TestCase):
    def test_two_clients_linked_list_and_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            q = Qtest(cp.QBIN, f"sony-a6700-cp,cp-image={cp.DEFAULT_IMAGE}", Path(tmp) / "stderr.log")
            try:
                self.drive(q)
            finally:
                q.close()

    def channel(self, q, n, src, dst, lli, control, cfg):
        for i, word in enumerate((src, dst, lli, control, cfg)):
            q.w32(PL + 0x100 + n * 0x20 + 4 * i, word)

    def pending(self, q, n):
        intid = 378 + n
        return q.r32(GICD_ISPENDR + intid // 32 * 4) >> intid % 32 & 1

    def drive(self, q):
        q.w32(PL + 0x30, 1)
        q.w32(SSI + 0x00, 1 << 8)           # transmit only
        q.w32(SSI + 0x4C, 2)
        q.w32(SSI + 0x08, 1)

        # the lens UART on channel 1: its bytes take wire time
        self.channel(q, 1, RAM, 0xF1001000, 0, I | SI | WORDS_TO_8 | 3, config(8))
        # the SPI master on channel 3: two items, the terminal count bit in the second only
        q.write(RAM + 0x100, struct.pack("<4I", RAM + 0x40, SSI + 0x60, 0, I | SI | WORDS_TO_16 | 2))
        self.channel(q, 3, RAM, SSI + 0x60, RAM + 0x100, SI | WORDS_TO_16 | 4, config(4))

        self.assertEqual(q.r32(PL + 0x174), 0)              # channel 3 ran both items: address,
        self.assertEqual(q.r32(PL + 0x160), RAM + 0x48)     # list end and source
        self.assertEqual(q.r32(PL + 0x16C) & 0xFFF, 0)
        self.assertEqual(q.r32(PL + 0x1C), 1 << 1)          # only the lens channel is still enabled
        self.assertEqual((q.r32(PL + 0x14), q.r32(PL + 0x04), q.r32(PL + 0x00)), (8, 8, 8))
        self.assertEqual((self.pending(q, 3), self.pending(q, 1)), (1, 0))

        q.assertok(q.cmd("clock_step 200000"))
        self.assertEqual(q.r32(PL + 0x1C), 0)
        self.assertEqual(q.r32(PL + 0x00), 8 | 2)
        self.assertEqual((self.pending(q, 3), self.pending(q, 1)), (1, 1))
        q.w32(PL + 0x08, 8)                                 # clears channel 3 alone
        self.assertEqual((q.r32(PL + 0x14), q.r32(PL + 0x00)), (2, 2))
        self.assertEqual((self.pending(q, 3), self.pending(q, 1)), (0, 1))
        q.w32(PL + 0x08, 2)

        self.channel(q, 3, RAM, SSI + 0x60, 0, I | SI | WORDS_TO_16 | 4, config(4, itc=False))
        self.assertEqual((q.r32(PL + 0x14), q.r32(PL + 0x04)), (8, 0))
        self.assertEqual(self.pending(q, 3), 0)


if __name__ == "__main__":
    unittest.main()
