"""Small constructed inputs for the ARM service and the two MIPS interfaces."""

import struct
import tempfile
import unittest
from pathlib import Path

import unicorn as uc
from unicorn import mips_const as mc

from tools.research import cxd_mips32_isa as cxd
from tools.research import vcdcodec_activation as activation
from tools.research import vcdcodec_picture_opa as opa


def device_log():
    return b"fixture-model\n" + b"".join(f"{i} {i:04x}0000 {i:04x}0000\n".encode() for i in range(1, 5))


def ucp_cpu():
    # Use the actual ISA executor with only a register file. No camera image.
    cpu = activation.Mbp.__new__(activation.Mbp)
    cpu.uc = uc.Uc(uc.UC_ARCH_MIPS, uc.UC_MODE_MIPS32 | uc.UC_MODE_LITTLE_ENDIAN)
    cpu.mc = mc
    cpu.uc_gprs = tuple(mc.UC_MIPS_REG_ZERO + i for i in range(32))
    cpu.state = cxd.CxdCpuState(ucp_strict=True)
    cpu.output = True
    return cpu


def transfer(op, port):
    return cxd.decode_cxd_insn((op << 26) | (7 << 21) | (5 << 16) | port, 0x804E4000)


class ActivationTests(unittest.TestCase):
    def test_setup_stops_at_missing_image(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as empty:
            with self.assertRaisesRegex(activation.Mismatch, "unpack_firmware"):
                activation.ensure_ready(Path(empty), Path(empty))

    def test_model_identity_order_and_readback(self):
        log = device_log()
        self.assertEqual(activation.model_words(log, "fixture-model"), [i << 16 for i in range(1, 5)])
        for wrong in (log.replace(b"fixture", b"other"), log.replace(b"2 ", b"3 "),
                      log.replace(b"00030000\n", b"00020000\n"), log.replace(b"0004", b"8004"),
                      b"\n".join(log.splitlines()[:-1])):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                activation.model_words(wrong, "fixture-model")

    def test_start_reconstruction_preserves_fields_and_skips_pool_padding(self):
        pool = b"".join(bytes([i + 1]) * 1024 for i in range(4))
        start = bytes(range(64))
        clip = opa.Clip(0, b"", b"", b"", start, pool, ())
        first = activation.start_input(clip, 42)
        second = activation.start_input(clip, 43)
        self.assertEqual(len(first), 0x588)
        self.assertEqual(first[:5], bytes([5, 7, 8, 9, 10]))
        self.assertEqual(first[5:8], b"***")
        self.assertEqual(first[8:], second[8:])
        self.assertEqual(first[8:], b"\1" * 128 + b"\2" * 448 + b"\3" * 64 + b"\4" * 768)

    def test_immediate_search_is_scoped_to_text_and_operand_classes(self):
        buf = bytearray(cxd.IMG2_TEXT_RANGE[1] - cxd.IMAGE_BASE)
        start = cxd.IMG1_TEXT_RANGE[0]
        other = cxd.IMG2_TEXT_RANGE[0]
        for pc, op, immediate in ((start - 4, 35, 0x2010), (start, 35, 0x2010), (start + 4, 35, 0x2014),
                                  (start + 8, 43, 0x2010), (start + 12, 4, 0x2010), (other, 13, 0x2010)):
            struct.pack_into("<I", buf, pc - cxd.IMAGE_BASE, op << 26 | immediate)
        self.assertEqual(activation.direct_sites(buf), [start, start + 8, other])

    def test_unmapped_control_uses_signed_offset_and_no_device_value(self):
        page = bytearray(4096)
        struct.pack_into("<II", page, 0x40, (15 << 26) | (8 << 16) | 0xBF05,
                         (35 << 26) | (8 << 21) | (9 << 16) | 0xFFF0)
        activation.unmapped_load(bytes(page), 0x80000044, 0xBF04FFF0)
        with self.assertRaisesRegex(activation.Mismatch, "hook-free"):
            activation.unmapped_load(bytes(page), 0x80000044, 0xBF05FFF0)

    def test_written_ucp_value_is_never_available_to_read_or_wait(self):
        for operation in (transfer(0x1A, 16), cxd.decode_cxd_insn((0x1A << 26) | 0x6010, 0x804E4000)):
            cpu = ucp_cpu()
            cpu.uc.reg_write(cpu.uc_gprs[5], 0x12345678)
            self.assertTrue(cpu._exec_custom(transfer(0x2C, 16)))
            self.assertEqual(cpu.state.ucp_writes, [(16, 0x12345678)])
            self.assertFalse(cpu.state.ucp_regs)
            self.assertFalse(cpu._exec_custom(operation))
            self.assertEqual(cpu.state.ucp_blocked_reg, 16)
            self.assertEqual((cpu.state.ucp_reads, cpu.state.ucp_waits), ([], []))

    def test_unlisted_and_strict_stores_fail_closed(self):
        cpu = ucp_cpu()
        with self.assertRaisesRegex(activation.Mismatch, "destination"):
            cpu._exec_custom(transfer(0x2C, 19))
        cpu.output = False
        self.assertFalse(cpu._exec_custom(transfer(0x2C, 17)))
        self.assertEqual(cpu.state.ucp_blocked_reg, 17)
        self.assertFalse(cpu.state.ucp_writes)
        self.assertFalse(cpu.state.ucp_regs)
