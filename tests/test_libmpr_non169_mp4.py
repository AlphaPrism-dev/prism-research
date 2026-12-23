import os
import struct
import unittest

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP

LIBMPR_A6400 = os.path.join(
    "firmware",
    "extracted_Update_ILCE6400V200",
    "firmware.tar_unpacked",
    "0700_part_image",
    "dev",
    "nflasha15_unpacked",
    "lib",
    "libmpr.so",
)


@unittest.skipUnless(os.path.exists(LIBMPR_A6400), "ILCE-6400 2.00 libmpr.so not present")
class LibMprNon169Mp4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(LIBMPR_A6400, "rb") as f:
            cls.mpr = f.read()

    def test_gate_a_accepts_known_enum_and_rejects_oob(self):
        def run_gate_a(enum_val: int):
            uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
            uc.mem_map(0x00000000, 0x00D00000)
            uc.mem_write(0x00000000, self.mpr)
            uc.mem_map(0x20000000, 0x00010000)
            uc.reg_write(UC_ARM_REG_SP, 0x20008000)
            uc.reg_write(UC_ARM_REG_R0, enum_val)
            uc.reg_write(UC_ARM_REG_R1, 0x20001000)
            uc.reg_write(UC_ARM_REG_R2, 0x20001004)
            uc.reg_write(UC_ARM_REG_LR, 0x2000F001)
            uc.emu_start(0x87F6AC | 1, 0x2000F000, count=60)
            w = struct.unpack("<H", uc.mem_read(0x20001000, 2))[0]
            h = struct.unpack("<H", uc.mem_read(0x20001004, 2))[0]
            return uc.reg_read(UC_ARM_REG_R0), w, h

        self.assertEqual(run_gate_a(5), (1, 720, 480))
        self.assertEqual(run_gate_a(13), (0, 0, 0))

    def test_avc1_box_serializes_3240x2160_and_1620x1080(self):
        for w, h in [(3240, 2160), (1620, 1080)]:
            uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
            uc.mem_map(0x00000000, 0x00D00000)
            uc.mem_write(0x00000000, self.mpr)
            uc.mem_map(0x20000000, 0x00010000)
            uc.reg_write(UC_ARM_REG_SP, 0x20008000)
            st = bytearray(0x48)
            struct.pack_into("<hh", st, 0x10, w, h)
            uc.mem_write(0x20001000, bytes(st))
            out = bytearray()

            def hook_code(uc_obj, address, size, user_data):
                if address in (0x85CD60, 0x85CD82):
                    out.extend(struct.pack(">H", uc_obj.reg_read(UC_ARM_REG_R0) & 0xFFFF))
                    uc_obj.reg_write(UC_ARM_REG_R0, 0)
                    uc_obj.reg_write(UC_ARM_REG_PC, uc_obj.reg_read(UC_ARM_REG_LR))
                elif address in (0x85CD1C, 0x85CD3E):
                    out.extend(struct.pack(">I", uc_obj.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF))
                    uc_obj.reg_write(UC_ARM_REG_R0, 0)
                    uc_obj.reg_write(UC_ARM_REG_PC, uc_obj.reg_read(UC_ARM_REG_LR))

            uc.hook_add(UC_HOOK_CODE, hook_code, begin=0x85CD00, end=0x85CE00)
            uc.reg_write(UC_ARM_REG_R0, 0x20001000)
            uc.reg_write(UC_ARM_REG_R1, 0x20002000)
            uc.reg_write(UC_ARM_REG_LR, 0x2000F001)
            uc.emu_start(0x86F1EC | 1, 0x2000F000, count=200)
            self.assertEqual(len(out), 34)
            bw, bh = struct.unpack(">HH", out[16:20])
            self.assertEqual((bw, bh), (w, h))


if __name__ == "__main__":
    unittest.main()
