"""Real-QEMU receipts for the CamCore frame events (cp-camcore-events), driven over qtest (no guest code).

With the sensor awake (register 0x019E = 1, sent as a P2S frame), the link start word 0xF34906D0 set, a lane
enabled (0xF3490670, cleared through +0x674 by the stop) and the MTG CAM0_1 camera V running, each frame sets CLV PIG start/end (0xF3Cn0068 bits 26/27, INTID 0x34) and CamLV PIG
start/end (0xF3580794 bits 28/29, INTID 0x6A) where enabled, and clears GO only on a link port (format bit 12).
Without the sensor or with the option off nothing happens. The line levels are read in the GIC pending registers.

Run deliberately: A6700_QEMU_TESTS=1, QBIN pointing at a binary with cp-camcore-events.
"""

import os
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp
from tests.test_a6700_cpjpeg_qtest import Qtest

LINK, P2S, MTG = 0xF3490000, 0xF4800000, 0xF5410000
CLV = (0xF3C10000, 0xF3C20000, 0xF3C30000)
PIG, PIG_EN = 0xF3580794, 0xF3580798
PEND_34 = (0xF13A1204, 1 << (0x34 - 32))
PEND_6A = (0xF13A120C, 1 << (0x6A - 96))
LINK_PORT, DRAM_PORT = 0xF3C22200, 0xF3C11400
FRAME_NS = 40_000_000


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class CpCamcoreEventsQtest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.err = Path(self.tmp.name) / "stderr.log"

    def q(self, extra=""):
        q = Qtest(cp.QBIN, f"sony-a6700-cp,cp-image={cp.DEFAULT_IMAGE}{extra}", self.err)
        self.addCleanup(q.close)
        return q

    def step(self, q, ns):
        q.assertok(q.cmd(f"clock_step {ns}"))

    def wake_sensor(self, q):
        q.w32(P2S + 0x300, 1)
        q.w32(P2S + 0x340, 0x01810481)          # {81 04 81 01}
        q.w32(P2S + 0x344, 0x0000019E)          # {9E 01 00}
        q.w32(P2S + 0x800, 0)
        self.step(q, 1_000_000)

    def arm(self, q):
        for base in CLV:
            q.w32(base + 0x70, 0x0C000000)
        q.w32(PIG_EN, 0x30000000)
        q.w32(LINK_PORT, 0x1803)
        q.w32(DRAM_PORT, 0x50803)
        for head in (CLV[0], CLV[2]):
            q.w32(head + 0x400, 1)              # head run
        q.w32(MTG + 0x888, 0x80000000 | 900899)  # CAM0_1 on, 33.4 ms

    def start_link(self, q):
        q.w32(LINK + 0x670, 1)                  # lane enable set (0x38DDB8), then Link::start
        q.w32(LINK + 0x6D0, 1)

    def test_link_stop_ends_events(self):
        q = self.q()
        self.wake_sensor(q)
        self.start_link(q)
        self.arm(q)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(PIG), 0x30000000)
        q.w32(LINK + 0x674, 1)                  # lane enable clear (0x96FFA0), then Link::stop
        q.w32(LINK + 0x6D0, 1)
        q.w32(PIG, 0x30000000)
        for base in CLV:
            q.w32(base + 0x68, 0x0C000000)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(PIG), 0)
        for base in CLV:
            self.assertEqual(q.r32(base + 0x68), 0)

    def test_port_of_stopped_stage_keeps_go(self):
        q = self.q()
        self.wake_sensor(q)
        self.start_link(q)
        self.arm(q)
        q.w32(CLV[0] + 0x400, 0)                # L0 head not running
        q.w32(CLV[1] + 0x70, 0)                 # L1 frame events off
        q.w32(0xF3C11480, 0x11803)
        q.w32(0xF3C32200, 0x21803)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(0xF3C11480) & 1, 1)
        self.assertEqual(q.r32(LINK_PORT) & 1, 1)
        self.assertEqual(q.r32(0xF3C32200) & 1, 0)      # L2 is started

    def test_frame_events_and_clear(self):
        q = self.q()
        self.wake_sensor(q)
        self.start_link(q)
        self.arm(q)
        self.step(q, 2 * FRAME_NS)
        for base in CLV:
            self.assertEqual(q.r32(base + 0x68), 0x0C000000)
        self.assertEqual(q.r32(PIG), 0x30000000)
        self.assertEqual(q.r32(LINK_PORT) & 1, 0)
        self.assertEqual(q.r32(DRAM_PORT) & 1, 1)       # no data written, so not done
        for reg, bit in (PEND_34, PEND_6A):
            self.assertEqual(q.r32(reg) & bit, bit)
        q.w32(MTG + 0x888, 0)
        for base in CLV:
            q.w32(base + 0x68, 0x0C000000)
            self.assertEqual(q.r32(base + 0x68), 0)
        q.w32(PIG, 0x30000000)
        self.assertEqual(q.r32(PIG), 0)
        for reg, bit in (PEND_34, PEND_6A):
            self.assertEqual(q.r32(reg) & bit, 0)

    def test_head_busy_clears_on_stop(self):
        q = self.q()
        for head in (CLV[0], CLV[2]):
            q.w32(head + 0x410, 1)                      # start
            q.w32(head + 0x400, 1)
            self.assertEqual(q.r32(head + 0x410) & 1, 1)
            q.w32(head + 0x400, 0)                      # stop
            self.assertEqual(q.r32(head + 0x410) & 1, 0)
            self.assertEqual(q.r32(head + 0x400), 0)

    def test_iif_load_request_is_taken(self):
        q = self.q()
        for unit in range(4):
            load = 0xF3481C10 + unit * 0x100            # unit base 0xF3480000 + n * 0x100, +0x1C10
            q.w32(load, 1)                              # 0x76EE90
            self.assertEqual(q.r32(load) & 1, 0)        # 0x76EF36 refuses while it reads 1

    def test_disabled_bits_raise_nothing(self):
        q = self.q()
        self.wake_sensor(q)
        q.w32(LINK + 0x6D0, 1)
        q.w32(MTG + 0x888, 0x80000000 | 900899)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(CLV[0] + 0x68), 0)
        self.assertEqual(q.r32(PIG), 0)

    def test_sensor_asleep_or_link_down(self):
        q = self.q()
        self.arm(q)
        q.w32(LINK + 0x6D0, 1)
        self.step(q, 2 * FRAME_NS)                      # sensor asleep
        self.assertEqual(q.r32(CLV[0] + 0x68), 0)
        q.w32(LINK + 0x6D0, 0)
        self.wake_sensor(q)
        self.step(q, 2 * FRAME_NS)                      # link not started
        self.assertEqual(q.r32(PIG), 0)
        self.assertEqual(q.r32(LINK_PORT) & 1, 1)

    def test_off_is_plain_storage(self):
        q = self.q(",cp-camcore-events=off")
        self.wake_sensor(q)
        q.w32(LINK + 0x6D0, 1)
        self.arm(q)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(CLV[0] + 0x68), 0)
        self.assertEqual(q.r32(LINK_PORT) & 1, 1)
        q.w32(CLV[0] + 0x68, 5)
        self.assertEqual(q.r32(CLV[0] + 0x68), 5)


if __name__ == "__main__":
    unittest.main()
