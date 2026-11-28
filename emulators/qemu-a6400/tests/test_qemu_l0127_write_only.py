#!/usr/bin/env python3
"""L0127 static check: ZERO rows for 0xF2006000 and 0xF29320C8.

The baseline boot log shows two write-only addresses: 0xF2006000 (one
write, value 0x40) and 0xF29320C8 (one write, value 0).  Each gets one
CXD90045_F292_ZERO row at +0x000 in its own 4-byte window, so its write
pair retires with the same final state.

In the 0xF2932000 page the guest also reads +0x0C0 (0xF29320C0) 341 times
with an uncaptured value.  That offset is out of scope: it must have no
row and no window may cover it, so it still logs as unmodelled.

Static checks only (no QEMU boot):
  S.table_rows              one ZERO row at +0x000 in each table
  S.window_created_once     one create call per base, size 0x4, own table
  S.window_priority         the helper still maps rule windows at -600
  S.no_window_covers_c0     no create window covers 0xF29320C0

Run from the repository root:
  python3 -m unittest emulators/qemu-a6400/tests/test_qemu_l0127_write_only.py -q
"""
import re
import unittest
from pathlib import Path

SOURCE = Path("emulators/qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c")

WINDOW_PRIORITY = -600
OUT_OF_SCOPE = 0xF29320C0

WINDOWS = {
    "f2006": {"base": 0xF2006000, "size": 0x4},
    "f2932c8": {"base": 0xF29320C8, "size": 0x4},
}


def table_rows(name):
    text = SOURCE.read_text(errors="replace")
    marker = f"static const Cxd90045F292Rule cxd90045_{name}_rules[]"
    start = text.index(marker)
    body = text[start:text.index("};", start)]
    rows = re.findall(r"\{\s*(0x[0-9a-fA-F]+),\s*(CXD90045_F292_\w+),", body)
    return [(int(off, 16), kind) for off, kind in rows]


def all_create_calls():
    text = SOURCE.read_text(errors="replace")
    pattern = (r"cxd90045_f292_create\(sysmem,\s*(0x[0-9A-Fa-f]+)(?:ULL)?,\s*"
               r"(0x[0-9A-Fa-f]+)(?:ULL)?,\s*\"(cxd90045\.\w+)\",\s*"
               r"(cxd90045_\w+_rules),\s*ARRAY_SIZE\(\w+\)\)")
    return [(int(b, 16), int(s, 16), name, table)
            for b, s, name, table in re.findall(pattern, text)]


def helper_priority():
    text = SOURCE.read_text(errors="replace")
    start = text.index("static void cxd90045_f292_create(")
    body = text[start:text.index("\n}", start)]
    match = re.search(r"memory_region_add_subregion_overlap\(sysmem,\s*base,\s*"
                      r"&s->mmio,\s*(-?\d+)\)", body)
    return int(match.group(1)) if match else None


class L0127StaticTest(unittest.TestCase):
    def test_table_rows(self):
        for name in WINDOWS:
            with self.subTest(table=name):
                rows = table_rows(name)
                self.assertEqual(rows, [(0x000, "CXD90045_F292_ZERO")])

    def test_window_created_once(self):
        for name, spec in WINDOWS.items():
            with self.subTest(window=name):
                matches = [c for c in all_create_calls()
                           if c[0] == spec["base"]]
                self.assertEqual(len(matches), 1)
                _, size, win_name, table = matches[0]
                self.assertEqual(size, spec["size"])
                self.assertEqual(win_name, f"cxd90045.{name}")
                self.assertEqual(table, f"cxd90045_{name}_rules")

    def test_window_priority(self):
        self.assertEqual(helper_priority(), WINDOW_PRIORITY)

    def test_no_window_covers_c0(self):
        for base, size, name, _ in all_create_calls():
            with self.subTest(window=name):
                self.assertFalse(base <= OUT_OF_SCOPE < base + size,
                                 f"{name} covers 0xF29320C0")


if __name__ == "__main__":
    unittest.main()
