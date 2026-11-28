#!/usr/bin/env python3
"""L0129 static check: reset-0 read-back for 0xF30A0010..0xF30A001C.

F-0125 found 20 accesses to six 0xF30A0000 config offsets in the baseline
boot.  L0126 modelled +0x004 (write 0x303, read) and +0x008 (write 0x715,
read).  L0129 adds +0x010..+0x01C: the guest reads each once before its first
write, so the reset value was never captured on hardware.  They read back the
last write and start at 0 (what the catch-all returned), a DECLARED ASSUMPTION
approved by the human on 2026-11-25.

One cxd90045_f292_create() window at 0xF30A0000, size 0x20, priority -600
(the helper's fixed priority), with table cxd90045_f30a0_rules.  Size 0x20
covers +0x00..+0x1F; +0x000 and +0x00C keep no row (still logged as
unmodelled), and the +0x1280 fill window and the rest of the page are
untouched.

Static checks only (no QEMU boot):
  S.table_rows              exactly six RF rows: +0x004, +0x008, +0x010,
                            +0x014, +0x018, +0x01C
  S.assumed_reset0          the four new rows declare "ASSUMED reset 0"
  S.window_created_once     one create call at 0xF30A0000, size 0x20, own table
  S.window_priority         the helper still maps rule windows at -600
  S.no_row_000_00c          no row for +0x000 or +0x00C
  S.f30a_defines_unchanged  BASE 0xF30A0000, SIZE 0x2000, WIN_OFF 0x1280,
                            WIN_SIZE 0x80
  S.fill_window_untouched   the fill window is still at +0x1280, size 0x80

Run from the repository root:
  python3 -m unittest emulators/qemu-a6400/tests/test_qemu_l0129_f30a0_reset0.py -q
"""
import re
import unittest
from pathlib import Path

SOURCE = Path("emulators/qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c")

WINDOW_NAME = "f30a0"
WINDOW_BASE = 0xF30A0000
WINDOW_SIZE = 0x20
WINDOW_PRIORITY = -600
EXPECTED_ROWS = {0x004, 0x008, 0x010, 0x014, 0x018, 0x01C}
ASSUMED_ROWS = {0x010, 0x014, 0x018, 0x01C}
NO_ROW = {0x000, 0x00C}

EXPECTED_DEFINES = {
    "CXD90045_F30A_BASE": 0xF30A0000,
    "CXD90045_F30A_SIZE": 0x2000,
    "CXD90045_F30A_WIN_OFF": 0x1280,
    "CXD90045_F30A_WIN_SIZE": 0x80,
}


def table_body(name):
    text = SOURCE.read_text(errors="replace")
    marker = f"static const Cxd90045F292Rule cxd90045_{name}_rules[]"
    start = text.index(marker)
    return text[start:text.index("};", start)]


def table_rows(name):
    body = table_body(name)
    rows = re.findall(r"\{\s*(0x[0-9a-fA-F]+),\s*(CXD90045_F292_\w+),", body)
    return [(int(off, 16), kind) for off, kind in rows]


def row_comments(name):
    body = table_body(name)
    return [(int(off, 16), comment) for off, comment in
            re.findall(r"\{\s*(0x[0-9a-fA-F]+),\s*CXD90045_F292_\w+,\s*"
                       r"\"([^\"]*)\"", body)]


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


def define_value(name):
    text = SOURCE.read_text(errors="replace")
    match = re.search(rf"#define\s+{name}\s+(0x[0-9A-Fa-f]+)(?:ULL)?", text)
    return int(match.group(1), 16) if match else None


class L0129StaticTest(unittest.TestCase):
    def test_table_rows(self):
        rows = table_rows(WINDOW_NAME)
        self.assertEqual(len(rows), 6)
        self.assertEqual({off for off, _ in rows}, EXPECTED_ROWS)
        self.assertEqual([kind for _, kind in rows],
                         ["CXD90045_F292_RF"] * 6)

    def test_assumed_reset0(self):
        comments = {off: text for off, text in row_comments(WINDOW_NAME)}
        for off in ASSUMED_ROWS:
            with self.subTest(row=hex(off)):
                self.assertIn(off, comments)
                self.assertIn("ASSUMED reset 0", comments[off])

    def test_window_created_once(self):
        matches = [c for c in all_create_calls() if c[0] == WINDOW_BASE]
        self.assertEqual(len(matches), 1)
        _, size, name, table = matches[0]
        self.assertEqual(size, WINDOW_SIZE)
        self.assertEqual(name, f"cxd90045.{WINDOW_NAME}")
        self.assertEqual(table, f"cxd90045_{WINDOW_NAME}_rules")

    def test_window_priority(self):
        self.assertEqual(helper_priority(), WINDOW_PRIORITY)

    def test_no_row_000_00c(self):
        rows = {off for off, _ in table_rows(WINDOW_NAME)}
        self.assertEqual(rows & NO_ROW, set())

    def test_f30a_defines_unchanged(self):
        for name, value in EXPECTED_DEFINES.items():
            with self.subTest(define=name):
                self.assertEqual(define_value(name), value)

    def test_fill_window_untouched(self):
        fill_start = EXPECTED_DEFINES["CXD90045_F30A_BASE"] + \
            EXPECTED_DEFINES["CXD90045_F30A_WIN_OFF"]
        fill_end = fill_start + EXPECTED_DEFINES["CXD90045_F30A_WIN_SIZE"]
        for base, size, name, _ in all_create_calls():
            with self.subTest(window=name):
                self.assertTrue(base + size <= fill_start or fill_end <= base,
                                f"{name} overlaps the +0x1280 fill window")


if __name__ == "__main__":
    unittest.main()
