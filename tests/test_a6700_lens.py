"""Frame layer and start-up replies of the simulator's generic ILCE-6700 lens."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from project_paths import emulator_dir, emulators_location  # noqa: E402

HEADER = emulator_dir("qemu-a6700") / "hw/misc/a6700-lens-proto.h"

# Reads "<hex frame>" lines, prints "<result> <hex reply>".
HARNESS = r"""
#include <stdio.h>
#include <stdlib.h>
#include "a6700-lens-proto.h"

int main(void)
{
    A6700LensProto p = { .av = AV_F2_8, .focus = FOCUS_MID };
    char line[2048];

    while (fgets(line, sizeof(line), stdin)) {
        uint8_t in[1024], out[LENS_FRAME_MAX], unknown;
        unsigned n = 0, v;
        int len;

        while (sscanf(line + 2 * n, "%2x", &v) == 1) {
            in[n++] = v;
        }
        len = a6700_lens_reply(&p, in, n, out, &unknown);
        printf("%d %u ", len, unknown);
        for (int i = 0; i < len; i++) {
            printf("%02x", out[i]);
        }
        printf("\n");
    }
    return 0;
}
"""


def frame(items: bytes, kind: int = 2, seq: int = 7) -> bytes:
    body = bytes([kind, seq]) + items
    size = len(body) + 6
    head = bytes([0xF0]) + size.to_bytes(2, "little") + body
    return head + (sum(head[1:]) & 0xFFFF).to_bytes(2, "little") + b"\x55"


def items_of(reply: bytes) -> bytes:
    assert reply[0] == 0xF0 and reply[-1] == 0x55
    assert int.from_bytes(reply[1:3], "little") == len(reply)
    assert int.from_bytes(reply[-3:-1], "little") == sum(reply[1:-3]) & 0xFFFF
    return reply[5:-3]


class A6700LensTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which("cc") or shutil.which("clang")
        if not compiler:
            raise unittest.SkipTest("no C compiler")
        if not HEADER.is_file():
            raise unittest.SkipTest("the emulators checkout has no generic lens")
        cls.tmp = tempfile.TemporaryDirectory()
        source = Path(cls.tmp.name) / "harness.c"
        source.write_text(HARNESS)
        cls.binary = Path(cls.tmp.name) / "harness"
        subprocess.run(
            [compiler, "-std=gnu11", "-Wall", "-Werror", "-I", str(HEADER.parent),
             str(source), "-o", str(cls.binary)],
            check=True,
        )

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def exchange(self, *frames):
        out = subprocess.run(
            [str(self.binary)], input="".join(f.hex() + "\n" for f in frames),
            capture_output=True, text=True, check=True,
        ).stdout.splitlines()
        return [(int(a), int(b), bytes.fromhex(c)) for a, b, c in (line.split(" ") for line in out)]

    def test_start_up_replies(self):
        # [id][payload] as the CP sends them; reply lengths without the id byte.
        steps = [(0x01, 32, 32), (0x07, 1, 34), (0x0B, 2, 2), (0x08, 8, 201),
                 (0x09, 4, 11), (0x0D, 1, 1), (0x10, 1, 1)]
        replies = self.exchange(*(frame(bytes([i]) + bytes(n)) for i, n, _ in steps))
        for (item, _, size), (length, unknown, reply) in zip(steps, replies):
            with self.subTest(item=hex(item)):
                items = items_of(reply)
                self.assertEqual((length, unknown, items[0]), (size + 9, 0, item))
                self.assertEqual(reply[3:5], bytes([2, 7]))
        capability = items_of(replies[0][2])[1:]
        declared = {i + 1 for i in range(256) if capability[i // 8] >> (i % 8) & 1}
        self.assertTrue({i for i, _, _ in steps} <= declared)

    def test_per_v_blocks_follow_the_mask(self):
        mask = bytearray(16)
        mask[0x41 // 8] |= 1 << (0x41 % 8)
        # the per-V frame carries an item without a reply (0x03)
        replies = self.exchange(frame(b"\x0a" + bytes(mask)), frame(b"\x03" + bytes(20), kind=1))
        self.assertEqual(items_of(replies[0][2]), b"\x0a" + bytes(mask))
        items = items_of(replies[1][2])
        # item 0x05 has no requested block; item 0x06 is the 11 bytes of block 0x41
        self.assertEqual((items[:2], len(items)), (b"\x05\x06", 13))
        # aperture code of F2.8: 0x1000 + 256 * Av
        self.assertEqual(int.from_bytes(items[2:4], "little"), 0x1300)

    def test_aperture_command_moves_the_reported_aperture(self):
        mask = bytearray(16)
        mask[0x41 // 8] |= 1 << (0x41 % 8)
        per_v = frame(b"\x03" + bytes(20), kind=1)
        command = frame(b"\x2f" + (0x1500).to_bytes(2, "little"), kind=1)
        replies = self.exchange(frame(b"\x0a" + bytes(mask)), command, per_v)
        self.assertEqual(int.from_bytes(items_of(replies[2][2])[2:4], "little"), 0x1500)

    def test_bad_frames_and_unknown_items(self):
        good = frame(b"\x0b\x00\x00")
        broken_sum = good[:-3] + bytes([good[-3] ^ 1]) + good[-2:]
        results = self.exchange(broken_sum, good[:-1], frame(b"\x7e\x00"))
        self.assertEqual([r[0] for r in results], [-1, -1, 0])
        self.assertEqual(results[2][1], 0x7E)


if __name__ == "__main__":
    unittest.main()
