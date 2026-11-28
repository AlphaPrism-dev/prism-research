#!/usr/bin/env python3
"""L0170 static check: exact-offset captured-register rules.

Registers captured from an ILCE-6100 are modelled one word per
offset at the listed addresses only.  Each window is the smallest range that
holds the listed words, the read path still logs an unlisted offset, and the
whole block is behind the default-on captured-regs machine property.

Static checks only (no QEMU boot):
  S.enum_kinds            CONST and RFI exist and are documented
  S.read_path             CONST returns the row value; RFI is read-back
  S.rfi_initialized       an RFI row starts at its captured value
  S.table_rows            each table has the expected offset/kind/value
  S.windows               each base is created once with the expected size
  S.no_i2c_overlay        the 0xF2401xxx I2C page is left to its own model
  S.emmc_124_unmodelled   +0x124 has no rule or window and stays counted
  S.property_default_on   captured-regs defaults on and is a startup option
  S.unlisted_read_logs    an unlisted offset is still logged

Run from the repository root:
  python3 -m unittest emulators/qemu-a6400/tests/test_qemu_l0170_captured_regs.py -q
"""
import re
import unittest
from pathlib import Path

SOURCE = Path("emulators/qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c")

# table name -> [(offset, kind, value), ...]
TABLES = {
    "cxd90045_l0170_lens_rules": [
        (0x00, "CXD90045_F292_CONST", 0xFFFFFFFF),
        (0x04, "CXD90045_F292_CONST", 0xFFFFFFFF),
        (0x08, "CXD90045_F292_CONST", 0xFFFFFFFF),
        (0x0C, "CXD90045_F292_CONST", 0xFFFFFFFF),
        (0x10, "CXD90045_F292_CONST", 0xFFFFFFFF),
    ],
    "cxd90045_l0170_emmc_100_rules": [
        (0x00, "CXD90045_F292_RFI", 0x00000007),
        (0x08, "CXD90045_F292_RFI", 0x0E010000),
        (0x0C, "CXD90045_F292_CONST", 0x008000F7),
    ],
    "cxd90045_l0170_emmc_158_rules": [
        (0x00, "CXD90045_F292_RFI", 0x00000340),
    ],
    "cxd90045_l0170_emmc_204_rules": [
        (0x00, "CXD90045_F292_RFI", 0x00010033),
        (0x04, "CXD90045_F292_RFI", 0x00000007),
    ],
    "cxd90045_l0170_emmc_244_rules": [
        (0x00, "CXD90045_F292_RFI", 0x00008770),
    ],
    "cxd90045_l0170_emmc_4fc_rules": [
        (0x00, "CXD90045_F292_RFI", 0x00000000),
    ],
    "cxd90045_l0170_tpu_410_rules": [
        (0x00, "CXD90045_F292_CONST", 0x00000000),
    ],
    "cxd90045_l0170_tpu_4110_rules": [
        (0x00, "CXD90045_F292_CONST", 0x00000000),
    ],
    "cxd90045_l0170_tpu_4210_rules": [
        (0x00, "CXD90045_F292_CONST", 0x00000001),
    ],
    "cxd90045_l0170_pcie_rules": [
        (0x00, "CXD90045_F292_CONST", 0x008E56FC),
    ],
    "cxd90045_l0170_avcam_status_rules": [
        (0x00, "CXD90045_F292_CONST", 0x00000000),
    ],
    "cxd90045_l0170_sircs_rules": [
        (0x00, "CXD90045_F292_RFI", 0x0000654C),
    ],
    "cxd90045_l0170_audioip_rules": [
        (0x00, "CXD90045_F292_RFI", 0x00001000),
    ],
}

# base, size, window name, table, priority (-600 or -500)
WINDOWS = {
    0xF6000000: (0x14, "cxd90045.l0170-lens",
                 "cxd90045_l0170_lens_rules", -600),
    0xF0304100: (0x10, "cxd90045.l0170-emmc-100",
                 "cxd90045_l0170_emmc_100_rules", -600),
    0xF0304158: (0x04, "cxd90045.l0170-emmc-158",
                 "cxd90045_l0170_emmc_158_rules", -600),
    0xF0304204: (0x08, "cxd90045.l0170-emmc-204",
                 "cxd90045_l0170_emmc_204_rules", -600),
    0xF0304244: (0x04, "cxd90045.l0170-emmc-244",
                 "cxd90045_l0170_emmc_244_rules", -600),
    0xF03044FC: (0x04, "cxd90045.l0170-emmc-4fc",
                 "cxd90045_l0170_emmc_4fc_rules", -600),
    0xF2404010: (0x04, "cxd90045.l0170-tpu-410",
                 "cxd90045_l0170_tpu_410_rules", -500),
    0xF2404110: (0x04, "cxd90045.l0170-tpu-4110",
                 "cxd90045_l0170_tpu_4110_rules", -500),
    0xF2404210: (0x04, "cxd90045.l0170-tpu-4210",
                 "cxd90045_l0170_tpu_4210_rules", -500),
    0xF2900030: (0x04, "cxd90045.l0170-pcie",
                 "cxd90045_l0170_pcie_rules", -500),
    0xF29320C0: (0x04, "cxd90045.l0170-avcam-status",
                 "cxd90045_l0170_avcam_status_rules", -600),
    0xF2400000: (0x04, "cxd90045.l0170-sircs",
                 "cxd90045_l0170_sircs_rules", -600),
    0xF3428000: (0x04, "cxd90045.l0170-audioip",
                 "cxd90045_l0170_audioip_rules", -600),
}


def source_text():
    return SOURCE.read_text(errors="replace")


def read_function_body():
    text = source_text()
    start = text.index("static uint64_t cxd90045_f292_read(")
    return text[start:text.index("\n}", start)]


def alloc_function_body():
    text = source_text()
    start = text.index("static Cxd90045F292 *cxd90045_f292_alloc(")
    return text[start:text.index("\n}", start)]


def table_rows(table):
    text = source_text()
    marker = f"static const Cxd90045F292Rule {table}[]"
    start = text.index(marker)
    body = text[start:text.index("};", start)]
    pattern = (r"\{\s*(0x[0-9a-fA-F]+),\s*(CXD90045_F292_\w+),\s*"
               r'(?:"(?:[^"\\]|\\.)*"\s*)+,\s*(0x[0-9a-fA-F]+|\d+)\s*\}')
    return [(int(off, 16), kind, int(value, 0))
            for off, kind, value in re.findall(pattern, body, re.DOTALL)]


def create_calls():
    text = source_text()
    pattern = (r"cxd90045_f292_create(?:_prio)?\(sysmem,\s*"
               r"(0x[0-9A-Fa-f]+)(?:ULL)?,\s*(0x[0-9A-Fa-f]+)(?:ULL)?,\s*"
               r'"(cxd90045\.[\w.-]+)",\s*(cxd90045_\w+_rules),\s*'
               r"ARRAY_SIZE\(\w+\)(?:,\s*(-?\d+))?\)")
    calls = []
    for base, size, name, table, prio in re.findall(pattern, text):
        calls.append((int(base, 16), int(size, 16), name, table,
                      int(prio) if prio else -600))
    return calls


class L0170CapturedRegsTest(unittest.TestCase):
    def test_enum_kinds(self):
        text = source_text()
        start = text.index("typedef enum Cxd90045F292Kind {")
        body = text[start:text.index("} Cxd90045F292Kind;", start)]
        self.assertIn("CXD90045_F292_CONST,", body)
        self.assertIn("CXD90045_F292_RFI,", body)
        self.assertIn("captured constant", body)
        self.assertIn("captured post-init value", body)

    def test_read_path(self):
        body = read_function_body()
        self.assertRegex(body, r"CXD90045_F292_CONST\)\s*\{\s*v = r->value;")
        self.assertRegex(
            body,
            r"CXD90045_F292_RF \|\|\s*r->kind == CXD90045_F292_RFI\)\s*"
            r"\{\s*v = s->regs\[w >> 2\];")

    def test_rfi_initialized(self):
        body = alloc_function_body()
        self.assertRegex(
            body,
            r"CXD90045_F292_RFI\)\s*\{\s*"
            r"s->regs\[rules\[i\]\.off >> 2\] = rules\[i\]\.value;")

    def test_table_rows(self):
        for table, expected in TABLES.items():
            with self.subTest(table=table):
                self.assertEqual(table_rows(table), expected)

    def test_windows(self):
        calls = [c for c in create_calls() if "l0170" in c[2]]
        by_base = {c[0]: c for c in calls}
        self.assertEqual(set(by_base), set(WINDOWS))
        for base, (size, name, table, prio) in WINDOWS.items():
            with self.subTest(window=name):
                got = by_base[base]
                self.assertEqual(got[1:], (size, name, table, prio))

    def test_no_i2c_overlay(self):
        for base, size, name in [(b, s, n) for b, s, n, _, _ in create_calls()]:
            with self.subTest(window=name):
                self.assertFalse(base <= 0xF2401000 < base + size,
                                 f"{name} overlays the I2C model page")
                self.assertFalse(base <= 0xF2401010 < base + size,
                                 f"{name} overlays an I2C status read")

    def test_emmc_124_unmodelled(self):
        for base, size, name, _, _ in create_calls():
            with self.subTest(window=name):
                if name.startswith("cxd90045.l0170-"):
                    self.assertFalse(base <= 0xF0304124 < base + size)

    def test_property_default_on(self):
        text = source_text()
        self.assertRegex(
            text, r"static bool sony_a6400_captured_regs\s*=\s*true\s*;")
        self.assertIn('object_class_property_add_bool(OBJECT_CLASS(mc), '
                      '"captured-regs"', text)
        self.assertIn("captured-regs is a startup option", text)

    def test_unlisted_read_logs(self):
        body = read_function_body()
        self.assertRegex(
            body,
            r"if \(!r\) \{\s*cxd90045_f292_log_unlisted\(s,\s*false,"
            r"\s*off,\s*size,\s*0\);")


if __name__ == "__main__":
    unittest.main()
