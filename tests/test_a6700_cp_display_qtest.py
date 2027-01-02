"""Real-QEMU receipts for the CP display path, driven over qtest (no guest code runs): the VFXMIX mixer
(cp-vfxmix) computes W0 from R0/R1, and the panel model (cp-panel) scans out the buffer that the CP latched
in VPH OSD port R5 at the VPH_PNL frame sync.

Mixer: planes are 16 bpp R4G4B4A4 in CP DRAM, port geometry as the driver programs it (+0x18 space, +0x20
start, +0x24 bytes per line, +0x28 gap, +0x2c lines - 1), mode registers as observed on the panel unit
(+0x1080 = 0x130011, +0x1100 = 0x1020016B). Checked: alpha over, a single reader copied, the line gap of the
sources (stride), an undecoded mode that writes nothing and sets the W0 error bit, a GO without W0 that stays busy.
Panel: GO latches the buffer (a later register change without GO does not show), the picture is the OSD over
black, an unarmed or stopped port gives a black picture that says so, an unchanged buffer writes no new file.

Run deliberately: A6700_QEMU_TESTS=1, QBIN pointing at a binary with cp-vfxmix and cp-panel.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp
from tests.test_a6700_cpjpeg_qtest import Qtest

U0 = 0xF5540000
PORT = {"R0": 0x200, "R1": 0x280, "W0": 0x380}
SRC0, SRC1, OUT = 0x02000000, 0x02100000, 0x02200000
R4 = 0xF42A1400
R5 = 0xF42A1480
WINDOW = 0xF42AE230
MTG_VPH_PNL = 0xF54109A0


def le16(*px):
    return b"".join(p.to_bytes(2, "little") for p in px)


def regs(port, addr, lb, lines, gap=0, space=0):
    return [(port + 0x18, space << 8), (port + 0x20, addr), (port + 0x24, lb), (port + 0x28, gap & 0xFFFFFFFF),
            (port + 0x2C, lines - 1)]


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class CpDisplayQtest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.err = Path(self.tmp.name) / "stderr.log"
        self.scan = Path(self.tmp.name) / "scanout"
        self.scan.mkdir()

    def q(self, extra=""):
        return Qtest(cp.QBIN, f"sony-a6700-cp,cp-image={cp.DEFAULT_IMAGE},scanout-dir={self.scan}{extra}",
                     self.err)

    def mixer(self, q, ports, fmt=0x130011, mode=0x1020016B):
        q.w32(U0 + 0x1080, fmt)
        q.w32(U0 + 0x1100, mode)
        for name, (addr, lb, lines, gap) in ports.items():
            for off, val in regs(PORT[name], addr, lb, lines, gap):
                q.w32(U0 + off, val)
        for name in ports:
            q.w32(U0 + PORT[name], 1)

    def test_blend_alpha_and_stride(self):
        q = self.q()
        try:
            # R0 (bottom): two lines of two pixels, source pitch 16 bytes (gap 12); R1 (top): contiguous
            q.write(SRC0, le16(0x00FF, 0x00FF) + b"\0" * 12 + le16(0x0F0F, 0x0F0F))
            q.write(SRC1, le16(0xF008, 0xF00F) + le16(0xF000, 0x0000))
            self.mixer(q, {"R0": (SRC0, 4, 2, 12), "R1": (SRC1, 4, 2, 0), "W0": (OUT, 4, 2, 0)})
            self.assertEqual(q.r32(U0 + PORT["W0"]) & 1, 1)             # busy until the transfer ends
            q.assertok(q.cmd("clock_step 2000000"))
            self.assertEqual(q.r32(U0 + PORT["W0"]) & 1, 0)
            self.assertEqual(q.r32(U0) & 0x1000, 0x1000)               # W0 done bit
            out = q.read(OUT, 8)
            self.assertEqual(out[0:2], le16(0x807F))                   # half alpha red over opaque blue
            self.assertEqual(out[2:4], le16(0xF00F))                   # opaque top pixel replaces
            self.assertEqual(out[4:6], le16(0x0F0F))                   # alpha 0 top: the bottom pixel, from pitch 16
            self.assertEqual(out[6:8], le16(0x0F0F))
        finally:
            q.close()

    def test_single_reader_is_copied(self):
        q = self.q()
        try:
            q.write(SRC0, le16(0x1234, 0x5678))
            self.mixer(q, {"R0": (SRC0, 4, 1, 0), "W0": (OUT, 4, 1, 0)})
            q.assertok(q.cmd("clock_step 2000000"))
            self.assertEqual(q.read(OUT, 4), le16(0x1234, 0x5678))
        finally:
            q.close()

    def test_esram_space_decodes_low_24_bits(self):
        # [I] space 3 addresses 0xFE8F2000 and 0x008F2000 are the same eSRAM word
        q = self.q(",cp-loader=on")
        try:
            q.write(SRC0, le16(0x1234, 0x5678))
            q.w32(U0 + 0x1080, 0x130011)
            q.w32(U0 + 0x1100, 0x1020016B)
            for off, val in (regs(PORT["R0"], SRC0, 4, 1) + regs(PORT["W0"], 0xFE8F2000, 4, 1, space=3)):
                q.w32(U0 + off, val)
            q.w32(U0 + PORT["R0"], 1)
            q.w32(U0 + PORT["W0"], 1)
            q.assertok(q.cmd("clock_step 2000000"))
            self.assertEqual(q.read(0xFE8F2000, 4), le16(0x1234, 0x5678))
        finally:
            q.close()

    def test_undecoded_mode_writes_nothing_and_flags_error(self):
        q = self.q()
        try:
            q.write(SRC0, le16(0x1234, 0x5678))
            q.write(OUT, b"\xAA" * 4)
            self.mixer(q, {"R0": (SRC0, 4, 1, 0), "W0": (OUT, 4, 1, 0)}, mode=0x12345678)
            q.assertok(q.cmd("clock_step 2000000"))
            self.assertEqual(q.read(OUT, 4), b"\xAA" * 4)
            self.assertEqual(q.r32(U0 + PORT["W0"]) & 1, 0)            # not busy any more
            self.assertEqual(q.r32(U0) & 0x3000, 0x2000)               # W0 error bit, no done bit
        finally:
            q.close()
        text = self.err.read_text(errors="replace")
        self.assertIn("transfer refused, not decoded: mode register +0x1100 0x12345678", text)

    def test_go_without_writer_stays_busy(self):
        q = self.q()
        try:
            q.write(SRC0, le16(0x1234, 0x5678))
            self.mixer(q, {"R0": (SRC0, 4, 1, 0)})
            q.assertok(q.cmd("clock_step 2000000"))
            self.assertEqual(q.r32(U0 + PORT["R0"]) & 1, 1)
            self.assertEqual(q.r32(U0) & 0xFFFF, 0)
        finally:
            q.close()

    def frames(self):
        return sorted(self.scan.glob("surf0-*.json"))

    def start_sync(self, q):
        q.w32(MTG_VPH_PNL, 0x800DBF23)

    def arm(self, q, addr, lb, lines, gap=0):
        self.arm_vph(q, R5, addr, lb, lines, gap)

    def arm_vph(self, q, port, addr, lb, lines, gap=0):
        # a VPH port splits the address: +0x18 = bits 33:24, +0x20 = bits 23:0
        for off, val in ((0x18, addr >> 24), (0x20, addr & 0xFFFFFF), (0x24, lb), (0x28, gap), (0x2C, lines - 1)):
            q.w32(port + off, val)
        q.w32(port, 1)

    def shown(self):
        meta = json.loads(self.frames()[-1].read_text())
        raw = (self.scan / meta["raw_file"]).read_bytes()
        w = meta["width"]
        return meta, lambda x, y: int.from_bytes(raw[2 * (y * w + x):2 * (y * w + x) + 2], "little")

    def video_setup(self, q):
        # 4 x 2 grey plane above 16 MB (needs both address registers), 8 x 4 window; two bytes per pixel pair,
        # (Y0 << 4 | Cb), (Y1 << 4 | Cr), chroma 8 = neutral
        q.write(SRC1, bytes([0x08, 0xF8, 0x88, 0x48, 0xF8, 0x08, 0x28, 0xC8]))
        q.w32(WINDOW, 4 << 16 | 8)
        self.start_sync(q)

    def test_video_scaled_under_the_osd(self):
        q = self.q()
        try:
            self.video_setup(q)
            self.arm_vph(q, R4, SRC1, 4, 2)
            self.assertEqual(q.r32(R4) & 1, 1)
            q.assertok(q.cmd("clock_step 40000000"))
            self.assertEqual(q.r32(R4) & 1, 0)                          # consumed at the panel frame
            meta, px = self.shown()
            self.assertEqual((meta["width"], meta["height"]), (8, 4))
            self.assertEqual([px(0, 0), px(7, 0), px(0, 3), px(7, 3)],
                             [0x000F, 0x444F, 0xFFFF, 0xCCCF])          # the four corners
            self.assertEqual([px(2, 0), px(3, 1), px(4, 0)], [0xFFFF, 0xFFFF, 0x888F])
            # OSD 2 x 1 over the window: opaque red left, transparent right
            q.write(SRC0, le16(0xF00F, 0x0F00))
            self.arm(q, SRC0, 4, 1)
            q.assertok(q.cmd("clock_step 40000000"))
            meta, px = self.shown()
            self.assertEqual([px(0, 0), px(3, 3), px(4, 0), px(7, 3)], [0xF00F, 0xF00F, 0x888F, 0xCCCF])
        finally:
            q.close()

    def test_video_in_colour(self):
        q = self.q()
        try:
            self.video_setup(q)
            q.write(SRC1, bytes([0x36, 0x3F] * 4))                     # red: Y 3, Cb 6, Cr 15
            self.arm_vph(q, R4, SRC1, 4, 2)
            q.assertok(q.cmd("clock_step 40000000"))
            _, px = self.shown()
            self.assertEqual({px(x, y) for x in range(8) for y in range(4)}, {0xF00F})
        finally:
            q.close()

    def test_video_without_go_leaves_the_picture(self):
        q = self.q()
        try:
            self.video_setup(q)
            self.arm_vph(q, R4, SRC1, 4, 2)
            q.assertok(q.cmd("clock_step 40000000"))
            count = len(self.frames())
            q.write(SRC1, b"\x10" * 8)                                  # changed memory, no new GO
            q.w32(R4 + 0x20, SRC0 & 0xFFFFFF)
            q.assertok(q.cmd("clock_step 40000000"))
            self.assertEqual(len(self.frames()), count)
        finally:
            q.close()

    def test_video_unmapped_address_is_refused(self):
        q = self.q()
        try:
            self.video_setup(q)
            self.arm_vph(q, R4, 0xE0000000, 4, 2)
            q.assertok(q.cmd("clock_step 40000000"))
            self.assertEqual(q.r32(R4) & 1, 1)
            self.assertTrue(self.shown()[0]["no_buffer"])
        finally:
            q.close()
        self.assertIn("R4 keeps GO", self.err.read_text(errors="replace"))

    def test_video_off_leaves_go_set(self):
        q = self.q(",cp-panel-video=off")
        try:
            self.video_setup(q)
            self.arm_vph(q, R4, SRC1, 4, 2)
            q.assertok(q.cmd("clock_step 40000000"))
            self.assertEqual(q.r32(R4) & 1, 1)
            self.assertTrue(self.shown()[0]["no_buffer"])
        finally:
            q.close()

    def test_panel_latch_flip_and_black(self):
        q = self.q()
        try:
            self.start_sync(q)
            q.assertok(q.cmd("clock_step 40000000"))                   # nothing armed
            first = self.frames()
            self.assertEqual(len(first), 1)
            meta = json.loads(first[0].read_text())
            self.assertTrue(meta["no_buffer"])
            self.assertEqual(meta["analysis"]["nonzero_pixels"], 0)
            q.write(SRC0, le16(0xF00F, 0x0F0F))                         # red opaque, green opaque (RGBA4444)
            self.arm(q, SRC0, 4, 1)
            q.assertok(q.cmd("clock_step 40000000"))
            shown = self.frames()
            self.assertEqual(len(shown), 2)
            meta = json.loads(shown[-1].read_text())
            self.assertFalse(meta["no_buffer"])
            self.assertEqual((meta["width"], meta["height"]), (2, 1))
            self.assertEqual(meta["analysis"]["nonzero_pixels"], 2)
            raw = (self.scan / meta["raw_file"]).read_bytes()
            self.assertEqual(raw, le16(0xF00F, 0x0F0F))
            q.assertok(q.cmd("clock_step 40000000"))                    # unchanged: no new picture
            self.assertEqual(len(self.frames()), 2)
            q.write(SRC0, le16(0x00FF, 0x0F0F))                         # buffer content changes: new picture
            q.assertok(q.cmd("clock_step 40000000"))
            self.assertEqual(len(self.frames()), 3)
            q.w32(R5 + 0x20, SRC1)                                      # new address without GO: still the latched one
            q.write(SRC1, le16(0xFFFF, 0xFFFF))
            q.assertok(q.cmd("clock_step 40000000"))
            self.assertEqual(len(self.frames()), 3)
            q.w32(R5, 1)                                                # GO latches the new buffer
            q.assertok(q.cmd("clock_step 40000000"))
            self.assertEqual(len(self.frames()), 4)
            # reversed OSD (selfie): gap = two lines, bit 0 of 0xF42AE208; each line is read from its end
            q.write(SRC1, le16(0xF00F, 0x0F0F))
            q.w32(R5 + 0x28, 8)
            q.w32(0xF42AE208, 1)
            q.assertok(q.cmd("clock_step 40000000"))
            meta = json.loads(self.frames()[-1].read_text())
            self.assertEqual((self.scan / meta["raw_file"]).read_bytes(), le16(0x0F0F, 0xF00F))
            q.w32(0xF1250000 + 0x6C, 0x360015)                          # a sent DSI packet reads back as done
            self.assertEqual(q.r32(0xF1250000 + 0x74) & 5, 1)
            q.w32(R5, 0)                                                # stop: black again, reported as such
            q.assertok(q.cmd("clock_step 40000000"))
            last = json.loads(self.frames()[-1].read_text())
            self.assertTrue(last["no_buffer"])
        finally:
            q.close()

    def test_panel_off_writes_nothing(self):
        q = self.q(",cp-panel=off")
        try:
            self.start_sync(q)
            q.assertok(q.cmd("clock_step 40000000"))
        finally:
            q.close()
        self.assertEqual(self.frames(), [])


if __name__ == "__main__":
    unittest.main()
