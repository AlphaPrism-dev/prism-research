#!/usr/bin/env python3
"""L0160 static check: write-only SIRCS rows for +0x008, +0x01C, +0x020.

The static driver contract of kmod_sircs.ko (F-0095, red-team upheld) says
the SIRCS block at 0xF2400000 is written once at +0x008/+0x01C/+0x020 and
never loaded at those offsets.  Each gets one CXD90045_F292_WO row at
+0x000 in its own 4-byte window, so its write pair retires with the same
final state while a read still logs as unmodelled.

The eMMC0 offsets +0x100/+0x208 are NOT modelled: sdhci_emmc_reset stores
them, but sdhci_emmc_dump_reg byte-dumps 0x000..0x1FF and 0x200..0x213 from
the same MMIO base, so they are not write-only and stay unmodelled.

Static checks only (no QEMU boot):
  S.enum_kind               CXD90045_F292_WO exists and is documented
  S.read_logs_wo            the read path logs unlisted for a WO rule
  S.table_rows              one WO row at +0x000 in each SIRCS table
  S.window_created_once     one create call per base, size 0x4, own table
  S.no_window_out_of_scope  no create window covers an out-of-scope offset

Run from the repository root:
  python3 -m unittest emulators/qemu-a6400/tests/test_qemu_l0160_write_only.py -q
"""
import re
import unittest
from pathlib import Path

SOURCE = Path("emulators/qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c")

WINDOWS = {
    "sircs-wo-008": {"base": 0xF2400008, "size": 0x4,
                     "table": "cxd90045_sircs_wo_008_rules"},
    "sircs-wo-01c": {"base": 0xF240001C, "size": 0x4,
                     "table": "cxd90045_sircs_wo_01c_rules"},
    "sircs-wo-020": {"base": 0xF2400020, "size": 0x4,
                     "table": "cxd90045_sircs_wo_020_rules"},
}

# eMMC0 +0x100/+0x208 are dropped (dump loads); the rest is explicitly out
# of scope in the brief, and SIRCS +0x000 is RMW in the ISR.
OUT_OF_SCOPE = [
    0xF0304100, 0xF0304208,
    0xF0304108, 0xF030410C, 0xF0304124, 0xF0304158,
    0xF0304204, 0xF0304244, 0xF03044FC,
    0xF2400000,
]


def source_text():
    return SOURCE.read_text(errors="replace")


def enum_kinds():
    text = source_text()
    start = text.index("typedef enum Cxd90045F292Kind {")
    body = text[start:text.index("} Cxd90045F292Kind;", start)]
    return body


def read_function_body():
    text = source_text()
    start = text.index("static uint64_t cxd90045_f292_read(")
    return text[start:text.index("\n}", start)]


def table_rows(table):
    text = source_text()
    marker = f"static const Cxd90045F292Rule {table}[]"
    start = text.index(marker)
    body = text[start:text.index("};", start)]
    rows = re.findall(r"\{\s*(0x[0-9a-fA-F]+),\s*(CXD90045_F292_\w+),", body)
    return [(int(off, 16), kind) for off, kind in rows]


def all_create_calls():
    text = source_text()
    pattern = (r"cxd90045_f292_create\(sysmem,\s*(0x[0-9A-Fa-f]+)(?:ULL)?,\s*"
               r"(0x[0-9A-Fa-f]+)(?:ULL)?,\s*\"(cxd90045\.[\w.-]+)\",\s*"
               r"(cxd90045_\w+_rules),\s*ARRAY_SIZE\(\w+\)\)")
    return [(int(b, 16), int(s, 16), name, table)
            for b, s, name, table in re.findall(pattern, text)]


class L0160StaticTest(unittest.TestCase):
    def test_enum_kind(self):
        body = enum_kinds()
        self.assertIn("CXD90045_F292_WO,", body)
        self.assertIn("write-only by static driver contract", body)

    def test_read_logs_wo(self):
        body = read_function_body()
        # The WO branch must call the unlisted-read logger and return 0.
        self.assertRegex(
            body,
            r"CXD90045_F292_WO\)\s*\{[^}]*"
            r"cxd90045_f292_log_unlisted\(s,\s*false,\s*off,\s*size,\s*0\)")

    def test_table_rows(self):
        for name, spec in WINDOWS.items():
            with self.subTest(table=name):
                rows = table_rows(spec["table"])
                self.assertEqual(rows, [(0x000, "CXD90045_F292_WO")])

    def test_window_created_once(self):
        for name, spec in WINDOWS.items():
            with self.subTest(window=name):
                matches = [c for c in all_create_calls()
                           if c[0] == spec["base"]]
                self.assertEqual(len(matches), 1)
                _, size, win_name, table = matches[0]
                self.assertEqual(size, spec["size"])
                self.assertEqual(win_name, f"cxd90045.{name}")
                self.assertEqual(table, spec["table"])

    def test_no_window_out_of_scope(self):
        calls = all_create_calls()
        # L0170 later models some of these offsets from captured values, so
        # only its own windows are exempt; every other window is still checked.
        for base, size, name, _ in calls:
            if name.startswith("cxd90045.l0170-"):
                continue
            for addr in OUT_OF_SCOPE:
                with self.subTest(window=name, addr=hex(addr)):
                    self.assertFalse(base <= addr < base + size,
                                     f"{name} covers {addr:#010x}")


if __name__ == "__main__":
    unittest.main()
