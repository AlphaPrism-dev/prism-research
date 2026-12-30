"""Synthetic planes and Exif records for the optional E6400005 observations."""

import struct
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

from project_paths import PROJECT_ROOT
from tools.research import _qemu_vfx_thumbnail as thumb


class Thumbnail(unittest.TestCase):
    def test_require_the_active_movie_and_a_new_preview_resource(self):
        idle = [0xFFFFFF, 0x39, 0xAF]
        before = [[2, 0x37, 0x1E], idle]
        movie = [[0xFFFFFF, 0x37, 0xAF], [5, 0x39, 4]]
        end = [[9, 0x37, 0x1E], idle]
        self.assertTrue(thumb.reacquired("4k24", [before, movie, end]))
        for mode, cut in (
            ("4k30", end),
            ("4k24", before),
            ("4k24", movie),
            ("4k24", [[5, 0x37, 0x1E], idle]),
            ("4k24", [[9, 0x37, 0x1E], [5, 0x39, 4]]),
        ):
            self.assertFalse(thumb.reacquired(mode, [before, movie, cut]))

    def test_engine_identity_and_policy(self):
        nodes = [
            {"type": "child<cxd90045-aif>", "name": f"device[{i}]"} for i in (38, 45)
        ]
        for policy, enabled in (("point", False), ("box8", True)):
            good = [nodes, 0xF30B1000, enabled, 0xF30A1000, enabled]
            thumb.verify_policy(Mock(side_effect=good), policy)
            for replies in (
                [nodes[:1], 0xF30A1000, enabled],
                good[:-1] + [not enabled],
                good[:3] + [0xF30B1000, enabled],
            ):
                with self.assertRaises(ValueError):
                    thumb.verify_policy(Mock(side_effect=replies), policy)

    def test_bad_descriptor_stops_before_reading_planes_and_resumes(self):
        root = PROJECT_ROOT / "artifacts/tests"
        root.mkdir(parents=True, exist_ok=True)
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory(dir=root)))
        calls = []

        def qmp(operation, **kw):
            calls.append(operation)
            if operation == "query-status":
                return {"running": False}
            if operation == "pmemsave":
                Path(kw["filename"]).write_bytes(bytes(kw["size"]))

        with self.assertRaisesRegex(ValueError, "descriptor"):
            thumb.sample(qmp, tmp, "record")
        self.assertEqual(
            calls, ["stop", "query-status", "pmemsave", "pmemsave", "cont"]
        )

    def test_separate_luma_footprints_and_skip_bytes(self):
        # A half-way value in the last row exercises rounding and the full height.
        source = bytearray((bytes(2560) + b"\xff" * 1280) * 720)
        source[719 * 3840 + 2528 : 719 * 3840 + 2532] = bytes((32, 63, 96, 33))
        source[719 * 3840 + 2559] = 128
        band = b"\x80\x10" * 2400
        active = bytes(90 * 320)
        box = active[:-4] + bytes((1, 2, 2, 2))
        self.assertEqual(
            thumb.pixels(source, band + active + band), {"point": 0, "box8": 4}
        )
        self.assertEqual(
            thumb.pixels(source, band + box + band), {"point": 4, "box8": 0}
        )
        with self.assertRaisesRegex(ValueError, "letterbox"):
            thumb.pixels(source, bytes(38400))
        with self.assertRaisesRegex(ValueError, "plane"):
            thumb.pixels(source[:-1], band + active + band)

    def test_embedded_scan_is_in_the_reported_span_and_uses_the_same_tables(self):
        from PIL import Image

        def jpeg(size):
            f = BytesIO()
            Image.new("RGB", size, (50, 90, 110)).save(
                f, "JPEG", quality=91, subsampling=1
            )
            return f.getvalue()

        def segment(tag, body):
            return bytes((255, tag)) + struct.pack(">H", len(body) + 2) + body

        # Coalesce like tables and omit JFIF to get the measured header shape.
        raw = jpeg((160, 120))
        sections = {}
        i = 2
        while raw[i : i + 2] != b"\xff\xda":
            end = i + 2 + int.from_bytes(raw[i + 2 : i + 4], "big")
            sections.setdefault(raw[i + 1], bytearray()).extend(raw[i + 4 : end])
            i = end
        tiny = (
            b"\xff\xd8"
            + b"".join(segment(t, sections[t]) for t in (0xDB, 0xC0, 0xC4))
            + raw[i:]
        )
        self.assertEqual(tiny.index(b"\xff\xda"), 575)
        length = len(tiny) + 11
        base = b"II*\0" + struct.pack("<IHIH", 8, 0, 14, 3)
        for tag, value in ((0x103, 6), (0x201, 56), (0x202, length)):
            base += struct.pack("<HHII", tag, 4, 1, value)
        app = segment(0xE1, b"Exif\0\0" + base + bytes(4) + tiny + bytes(11))
        outer = b"\xff\xd8" + app + jpeg((1280, 720))[2:]
        dqt = tiny[7:71] + tiny[72:136]
        desc = bytes(128) + b"".join(dqt[p : p + 4][::-1] for p in range(0, 128, 4))
        scan = tiny[508:].ljust(0x2800, b"\xa5")
        used = len(tiny) - 508
        got = thumb.check_jpeg(outer, desc, scan, used)
        self.assertEqual((got["ifd1_bytes"], got["ecs_bytes"]), (length, used - 81))
        for n in (0, used - 1, used + 1, len(scan) + 1):
            with self.assertRaises(ValueError):
                thumb.check_jpeg(outer, desc, scan, n)
        with self.assertRaisesRegex(ValueError, "tables"):
            thumb.check_jpeg(outer, bytes(256), scan, used)
        with self.assertRaisesRegex(ValueError, "guest scan"):
            thumb.check_jpeg(outer, desc, bytes(len(scan)), used)
