"""Offline tests for the LVQ+ live-view quality guard (mods/liveview_quality, ILCE-6400 FW 2.00 8.2.5.7, E0826).

Covers:
1. ``lvqguard.c`` targets: av-cam's PC Remote JPEG object at PA 0x043A6C8C, the ratio byte (+0x2B in
   the word at +0x28) and the max quality index (+0x244); stock ratio 5 / max 40, LVQ+ ratio 6 / max 80
   (always runs).
2. The guard's own ``classify`` (the read-only preflight) and the two patch-word expressions, cut out of
   ``lvqguard.c`` and compiled for the host: only an all-stock or an all-LVQ+ object is accepted; any
   other ratio/max mix, vtable, width, explicit height, size limit or min index is refused; install
   and remove change only the ratio byte and the max halfword (skipped unless a host C compiler exists).
3. The rate-controller arithmetic the README quotes: with LVQ+ the climb stops at 108/128 T and the
   step down starts at 121/128 T, both below the encoder's 256,000-byte extent at 1024x680 (always runs).
4. ``jpeginfo``: DQT, SOF, DRI and the IJG-quality fit on a synthetic header, with and without a Sony
   GetObject header (always runs); a real decode when Pillow is installed.
"""
from __future__ import annotations

import importlib.util
import io
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT

MOD_DIR = PROJECT_ROOT / "mods/liveview_quality"
SOURCE = (MOD_DIR / "lvqguard.c").read_text()
CC = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
EXTENT = 256_000          # encoder output extent (E0826)
W, H = 1024, 680          # PC Remote live view at width 1024 (monitor plane 1024x684, 3:2 aspect)

STOCK = dict(vt=0x64500638, w28=0x05001e00, w2c=0x00000400, w30=0x100, w244=0x00050028)
LVQ = dict(STOCK, w28=0x06001e00, w244=0x00050050)


def _defines():
    return {k: int(v, 16) if v.startswith("0x") else int(v.rstrip("u"))
            for k, v in re.findall(r"^#define\s+(\w+)\s+(0x[0-9A-Fa-f]+|\d+)u?\b", SOURCE, re.M)}


def _load_jpeginfo():
    spec = importlib.util.spec_from_file_location("lvq_jpeginfo", MOD_DIR / "jpeginfo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TargetTests(unittest.TestCase):
    def test_object_fields_and_values(self):
        d = _defines()
        self.assertEqual(d["OBJ_PA"], 0x043A6C8C)
        self.assertEqual(d["AVCAM_PHYS_BASE"], 0x035C6000)
        self.assertEqual((d["ORIL_DATA_VA_EXP"], d["ORIL_DATA_SZ_EXP"]), (0x644D3380, 0x000CEE64))
        self.assertEqual((d["RATIO_STOCK"], d["RATIO_LVQ"]), (5, 6))
        self.assertEqual((d["MAXQ_STOCK"], d["MAXQ_LVQ"]), (40, 80))
        self.assertEqual(d["MINQ_STOCK"], 5)
        self.assertEqual(d["OBJ_VTBL_EXP"], STOCK["vt"])
        self.assertIn("#define W28_PA            (OBJ_PA + 0x28u)", SOURCE)
        self.assertIn("#define W244_PA           (OBJ_PA + 0x244u)", SOURCE)

    def test_only_two_words_are_written(self):
        writes = re.findall(r"\bwr\((\w+),", SOURCE)
        self.assertEqual(sorted(set(writes)), ["W244_PA", "W28_PA"])
        self.assertNotIn("ptrace", SOURCE)  # data-only: no code loaded into im.elf, no ptrace


class RateControllerTests(unittest.TestCase):
    def test_lvq_targets_stay_below_the_extent(self):
        t_stock, t_lvq = W * H * 2 // 5, W * H * 2 // 6
        # T = w*h*2/ratio; the controller climbs below 108/128 T and steps down above 121/128 T
        self.assertEqual([round(t * 108 / 128 / 1000) for t in (t_stock, t_lvq)], [235, 196])
        self.assertEqual([round(t * 121 / 128 / 1000) for t in (t_stock, t_lvq)], [263, 219])
        self.assertLess(t_lvq * 121 // 128, EXTENT)
        self.assertGreater(t_stock * 121 // 128, EXTENT)


@unittest.skipUnless(CC, "no host C compiler")
class PreflightTests(unittest.TestCase):
    """Compile the guard's classify() and patch expressions as they are in lvqguard.c."""

    @classmethod
    def setUpClass(cls):
        defines = "\n".join(l for l in SOURCE.splitlines()
                            if re.match(r"#define\s+(AVCAM|ORIL|OBJ|W\d|RATIO|MAXQ|MINQ)", l))
        struct_st = re.search(r"^struct st \{[^}]*\};", SOURCE, re.M).group(0)
        classify = re.search(r"^static int classify\(.*?^\}", SOURCE, re.M | re.S).group(0)
        n28 = re.search(r"uint32_t n28 = (.*?);", SOURCE).group(1)
        n244 = re.search(r"uint32_t n244 = (.*?);", SOURCE).group(1)
        harness = f"""#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
{defines}
{struct_st}
{classify}
int main(int argc, char **argv) {{
    struct st s = {{(uint32_t)strtoul(argv[1], 0, 0), (uint32_t)strtoul(argv[2], 0, 0),
                    (uint32_t)strtoul(argv[3], 0, 0), (uint32_t)strtoul(argv[4], 0, 0),
                    (uint32_t)strtoul(argv[5], 0, 0)}};
    int want = atoi(argv[6]);
    uint32_t n28 = {n28};
    uint32_t n244 = {n244};
    printf("%d 0x%08x 0x%08x\\n", classify(&s), n28, n244);
    return argc != 7;
}}
"""
        cls.tmp = tempfile.TemporaryDirectory()
        src, exe = Path(cls.tmp.name) / "h.c", Path(cls.tmp.name) / "h"
        src.write_text(harness)
        subprocess.run([CC, "-std=c99", "-Wall", "-Werror", "-o", str(exe), str(src)], check=True)
        cls.exe = exe

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_guard(self, st, want=1):
        out = subprocess.run([str(self.exe)] + [hex(st[k]) for k in ("vt", "w28", "w2c", "w30", "w244")]
                             + [str(want)], check=True, capture_output=True, text=True).stdout.split()
        return int(out[0]), int(out[1], 16), int(out[2], 16)

    def test_stock_and_lvq_are_accepted(self):
        self.assertEqual(self.run_guard(STOCK)[0], 0)
        self.assertEqual(self.run_guard(LVQ)[0], 1)

    def test_anything_else_is_refused(self):
        cases = {
            "ratio 6, max 40": dict(STOCK, w28=0x06001e00),
            "ratio 5, max 80": dict(STOCK, w244=0x00050050),
            "max 60": dict(STOCK, w244=0x0005003c),
            "other vtable": dict(STOCK, vt=0x64500640),
            "width 1280": dict(STOCK, w2c=0x00000500),
            "width 1920": dict(STOCK, w2c=0x00000780),
            "explicit height": dict(STOCK, w2c=0x02a80400),
            "size limit 300 KiB": dict(STOCK, w30=0x12c),
            "min index 10": dict(STOCK, w244=0x000a0028),
            "zeroed object": dict(vt=0, w28=0, w2c=0, w30=0, w244=0),
        }
        for name, st in cases.items():
            with self.subTest(name):
                self.assertEqual(self.run_guard(st)[0], -1)

    def test_install_and_remove_change_only_the_two_fields(self):
        _, n28, n244 = self.run_guard(STOCK, want=1)
        self.assertEqual((n28, n244), (LVQ["w28"], LVQ["w244"]))
        _, r28, r244 = self.run_guard(LVQ, want=0)
        self.assertEqual((r28, r244), (STOCK["w28"], STOCK["w244"]))
        odd = dict(STOCK, w28=0x05a1b2c3)                # other bytes of the word are kept as found
        self.assertEqual(self.run_guard(odd, want=1)[1], 0x06a1b2c3)


def _segment(marker, payload):
    return bytes([0xFF, marker]) + struct.pack(">H", len(payload) + 2) + payload


def synthetic_jpeg(info, q_luma, q_chroma, *, w=W, h=H, dri=64):
    """SOI, two DQT tables at IJG qualities, SOF0 4:2:2, DRI, SOS header, EOI: a header-only JPEG."""
    def dqt(tq, nat):
        zz = [0] * 64
        for i, pos in enumerate(info.ZZ):
            zz[i] = nat[pos]
        return bytes([tq]) + bytes(zz)
    sof = struct.pack(">BHHB", 8, h, w, 3) + bytes([1, 0x21, 0, 2, 0x11, 1, 3, 0x11, 1])
    return (b"\xff\xd8" + _segment(0xDB, dqt(0, info.ijg_table(info.K_LUMA, q_luma)))
            + _segment(0xDB, dqt(1, info.ijg_table(info.K_CHROMA, q_chroma)))
            + _segment(0xC0, sof) + _segment(0xDD, struct.pack(">H", dri))
            + _segment(0xDA, bytes([3, 1, 0, 2, 0x11, 3, 0x11, 0, 63, 0])) + b"\x00" * 16 + b"\xff\xd9")


class JpegInfoTests(unittest.TestCase):
    def test_ijg_fit_recovers_the_quality(self):
        info = _load_jpeginfo()
        for q in (40, 75, 90, 93):
            self.assertEqual(info.ijg_quality(info.ijg_table(info.K_LUMA, q), info.K_LUMA), (q, 0))

    def test_header_fields(self):
        info = _load_jpeginfo()
        r = info.parse(synthetic_jpeg(info, 93, 87), decode=False)
        self.assertEqual((r["sof"]["w"], r["sof"]["h"]), (W, H))
        self.assertEqual([(c["H"], c["V"]) for c in r["sof"]["comps"]], [(2, 1), (1, 1), (1, 1)])  # 4:2:2
        self.assertEqual((r["dqt"][0]["ijg_q"], r["dqt"][1]["ijg_q"]), (93, 87))
        self.assertEqual(r["dri"], 64)
        self.assertEqual(r["soi_at"], 0)
        self.assertNotIn("sony_hdr", r)
        self.assertNotIn("decodes", r)

    def test_sony_getobject_header(self):
        info = _load_jpeginfo()
        jpeg = synthetic_jpeg(info, 90, 81)
        raw = struct.pack("<II", 16, len(jpeg)) + b"\x00" * 8 + jpeg + b"\x00" * 32
        r = info.parse(raw, decode=False)
        self.assertEqual(r["sony_hdr"], {"jpeg_off": 16, "jpeg_size": len(jpeg)})
        self.assertEqual(r["jpeg_bytes"], len(jpeg))
        self.assertEqual(r["dqt"][0]["ijg_q"], 90)

    def test_real_decode_with_pillow(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        info = _load_jpeginfo()
        buf = io.BytesIO()
        Image.new("RGB", (64, 48), (90, 120, 150)).save(
            buf, "JPEG", qtables=[info.ijg_table(info.K_LUMA, 93), info.ijg_table(info.K_CHROMA, 87)],
            subsampling=1)
        r = info.parse(buf.getvalue())
        self.assertTrue(r["decodes"])
        self.assertEqual(r["decoded"], [64, 48])
        self.assertEqual(r["dqt"][0]["ijg_q"], 93)
        self.assertFalse(info.parse(buf.getvalue()[:200])["decodes"])  # truncated images are refused


if __name__ == "__main__":
    unittest.main()
