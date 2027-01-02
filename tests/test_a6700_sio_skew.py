"""Lockstep "skew" at an SIO cut: a CP frame that ends just before a boundary at which Darwin stops a few ns late.

The real harness (cp_sio_cuts, sio_follow, darwin_boundary, drain_sio) and the CP's real stop rule (the ``sio-cp-stop``
test block of the emulator's a6700-sio.c, on the host compiler) run against a model of the two machines' stop clocks.
Runs en-78 and fc/r37 [O] give the boundaries and Darwin's lateness; the frame's end is inferred [I]. No QEMU.
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from project_paths import emulator_dir
from tools.research import a6700

SETTLE, Q, OFFSET = a6700.SIO_SETTLE_NS, 500_000, 54_000_000

# stdin: "now next end inside" of one CP resume.  stdout: the stop asked for (0 = none), sio_cp_inside, sio_cp_stopped.
HARNESS = r"""
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#define A6700_SIO_SETTLE_NS 64
#define A6700_SIO_DW_GRAIN_NS 32
#define MAX(a, b) ((a) > (b) ? (a) : (b))
static long long next_ns, now_ns, asked;
static bool cut(int64_t ns)
{
    asked = ns;
    return ns > now_ns && ns < next_ns && ns + A6700_SIO_SETTLE_NS < next_ns;
}
static bool (*sio_cut_fn)(int64_t) = cut;
@BLOCK@
int main(void)
{
    long long end;
    int inside;

    while (scanf("%lld %lld %lld %d", &now_ns, &next_ns, &end, &inside) == 4) {
        sio_cp_inside = inside;
        sio_cp_stopped = false;
        asked = 0;
        sio_cp_resume(now_ns, end);
        printf("%lld %d %d\n", asked, sio_cp_inside, sio_cp_stopped);
        fflush(stdout);
    }
    return 0;
}
"""


class Machine:
    """A paused machine's stop clock; the CP counts its own time, Darwin OFFSET more."""

    def __init__(self, link, name, boundary, late=0):
        self.link, self.name, self.late = link, name, late
        self.base = OFFSET if name == "dw" else 0
        self.now, self.next, self.count = boundary - Q + self.base, boundary + self.base, 0
        self.cut = 0

    def epoch(self):
        return self.count

    def vclock_ns(self):
        return self.now

    def status(self):
        return "paused"

    def command(self, *_):
        link, dw = self.link, self.link.dw
        applied = int(dw.now >= link.end + OFFSET)
        pair = {"ap": (0, 0, 0, 0), "cp": (1, 0, 0, 0), "dw": (1, 1, 1 - applied, applied)}[self.name]
        return json.dumps({"sio": dict(zip(("tx", "rx", "queued", "applied"), pair), due=0)})

    def boundary(self):
        self.now, self.next, self.count = self.next + self.late, self.next + Q, self.count + 1


class Darwin(Machine):
    def send_requests(self, *_, **__):
        if self.cut <= self.now:        # dw_sio_vm_change
            self.cut = 0
        if self.cut and self.cut < self.next:
            self.now = self.cut
        else:
            self.boundary()


class Cp(Machine):
    inside = stopped = False

    def start(self, end):
        self.cut = end if end < self.next else 0
        self.inside = bool(self.cut) and end + SETTLE < self.next

    def send_requests(self, *_, **__):
        if not self.stopped:            # sio_vm_change
            self.link.block.stdin.write(f"{self.now} {self.next} {self.link.end} {int(self.inside)}\n")
            self.link.block.stdin.flush()
            asked, inside, stopped = map(int, self.link.block.stdout.readline().split())
            self.inside, self.stopped = bool(inside), bool(stopped)
            if self.now < asked < self.next:
                self.cut = asked
        if self.now < self.cut < self.next:
            self.now = self.cut
        else:
            self.boundary()


class Link:
    def __init__(self, block, boundary, end, late):
        self.block, self.end = block, end
        self.cp = Cp(self, "cp", boundary)
        self.dw = Darwin(self, "dw", boundary, late)
        self.cp.start(end)
        self.dw.cut = end + SETTLE + OFFSET      # at the XFER

    def run(self, epochs=3):
        clients = {"cp": self.cp, "dw": self.dw, "ap": Machine(self, "ap", self.cp.next)}
        gate = {"darwin_epochs_phase1": 0, "darwin_ns_at_ap_power_on": OFFSET}
        result = {"reason": None, "detail": "", "sio_drain_host_s_max": 0.0, "sio_cuts": 0}
        for _ in range(epochs):
            start = self.cp.count
            self.cp.send_requests()
            if not a6700.cp_sio_cuts(clients, dict.fromkeys(clients), gate, result, start):
                break
            a6700.darwin_boundary(clients, dict.fromkeys(clients), gate)
            if self.cp.count != self.dw.count or not a6700.within_stop_grain(
                    {"cp": self.cp.now, "dw": self.dw.now - OFFSET}):
                result["detail"] = f"boundary: cp {self.cp.count} {self.cp.now}, dw {self.dw.count} {self.dw.now}"
                break
        return result["detail"]


@unittest.skipUnless(shutil.which("cc"), "no C compiler")
class SioSkew(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = emulator_dir("qemu-a6700") / "hw/misc/a6700-sio.c"
        if not path.is_file():
            raise unittest.SkipTest("no emulators checkout")
        source = path.read_text(encoding="utf-8")
        block = source[source.index("/* test-block-begin: sio-cp-stop */"):source.index("/* test-block-end: sio-cp-stop */")]
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        (d / "h.c").write_text(HARNESS.replace("@BLOCK@", block), encoding="utf-8")
        subprocess.run([shutil.which("cc"), "-o", str(d / "h"), str(d / "h.c")], check=True)
        cls.block = subprocess.Popen([str(d / "h")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    @classmethod
    def tearDownClass(cls):
        cls.block.communicate()
        cls.tmp.cleanup()

    def follow(self, boundary, end, late):
        with mock.patch.object(a6700, "wait_stop"):
            return Link(self.block, boundary, end, late).run()

    def test_the_two_recorded_stops(self):
        for boundary, late in ((27_514_937_352, 10), (34_772_187_352, 12)):   # en-78, fc/r37
            self.assertEqual(self.follow(boundary, boundary - SETTLE + late - 2, late), "", (boundary, late))

    def test_frame_ends_around_a_late_boundary(self):
        boundary = 1_000_000_000
        for late in (0, 1, 12, 31):
            for gap in (-200, -65, -64, -63, -1, 0, 1, 31, 32, 33, 52, 54, 63, 64, 65, 200):
                end = boundary - SETTLE + gap           # Darwin's own stop lies gap after the boundary
                self.assertEqual(self.follow(boundary, end, late), "", (late, gap))
                end = boundary + gap                    # the CP's stop does
                self.assertEqual(self.follow(boundary, end, late), "", (late, "cp", gap))


if __name__ == "__main__":
    unittest.main()
