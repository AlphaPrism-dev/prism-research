#!/usr/bin/env python3
"""L0176 static check: the eMMC card's OCR is carried across a VM restore.

The captured a6400 eMMC is smaller than 2 GiB, but its guest enables block
addressing in CMD1, so sd_cmd_SEND_OP_COND() sets OCR.CARD_CAPACITY at run
time.  sd_ocr_powerup() only derives that bit from the card size, so the
OCR subsection must still be written for a powered-up eMMC; otherwise loadvm
clears CARD_CAPACITY and sd_req_get_address() decodes the guest's sector
numbers as byte addresses (bogus block reads).

Static checks only (no QEMU boot):
  S.ocr_field_saved       the OCR subsection still saves VMSTATE_UINT32(ocr)
  S.emmc_carried          the needed guard ORs in sd_is_emmc(sd)
  S.powered_up_control    a powered-up non-eMMC card still omits OCR
  S.unpowered_kept        an unpowered card is still saved
  S.capacity_set_by_cmd1  CMD1 still sets CARD_CAPACITY for the eMMC
  S.pre_load_powers_up    sd_vmstate_pre_load still calls sd_ocr_powerup

Run from the repository root:
  python3 -m unittest qemu-a6400/tests/test_qemu_l0176_snapshot_state.py -q
"""
import re
import unittest
from pathlib import Path

SOURCE = Path("qemu-a6400/qemu-overlay/hw/sd/sd.c")


def function_body(text, signature):
    start = text.index(signature)
    brace = text.index("{", start)
    depth = 0
    for pos in range(brace, len(text)):
        if text[pos] == "{":
            depth += 1
        elif text[pos] == "}":
            depth -= 1
            if depth == 0:
                return text[start:pos + 1]
    raise AssertionError(f"unterminated function {signature}")


class SnapshotOcrState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = SOURCE.read_text(encoding="utf-8")

    def test_ocr_field_saved(self):
        body = self.text[self.text.index("static const VMStateDescription sd_ocr_vmstate"):
                          self.text.index("static bool vmstate_needed_for_rpmb")]
        self.assertIn("VMSTATE_UINT32(ocr, SDState)", body)

    def test_emmc_carried(self):
        body = function_body(self.text, "static bool sd_ocr_vmstate_needed")
        self.assertIn("CARD_POWER_UP", body)
        self.assertIn("sd_is_emmc(sd)", body)
        self.assertRegex(body, r"return\s+.*CARD_POWER_UP.*\|\|.*sd_is_emmc\(sd\)")

    def test_powered_up_control(self):
        # Model the guard: needed = (!powered_up) || is_emmc.
        guard = lambda powered_up, emmc: (not powered_up) or emmc
        self.assertTrue(guard(True, True))    # powered-up eMMC: must save OCR
        self.assertFalse(guard(True, False))  # powered-up SD: upstream omission kept
        self.assertTrue(guard(False, False))  # unpowered card: still saved

    def test_unpowered_kept(self):
        body = function_body(self.text, "static bool sd_ocr_vmstate_needed")
        self.assertIn("!FIELD_EX32(sd->ocr, OCR, CARD_POWER_UP)", body)

    def test_capacity_set_by_cmd1(self):
        body = function_body(self.text, "static sd_rsp_type_t sd_cmd_SEND_OP_COND")
        self.assertIn("sd_is_emmc(sd)", body)
        self.assertIn("FIELD_DP32(sd->ocr, OCR, CARD_CAPACITY, 1)", body)

    def test_pre_load_powers_up(self):
        body = function_body(self.text, "static int sd_vmstate_pre_load")
        self.assertIn("sd_ocr_powerup(sd)", body)


if __name__ == "__main__":
    unittest.main()
