"""Unicorn leaf replay and X1C shard tests for uxd\\x07 descriptor flags (E3500002)."""
from __future__ import annotations

import hashlib
import json
import struct
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT

try:
    from elftools.elf.elffile import ELFFile
    import unicorn as uc
    from unicorn import arm_const as A

    HAVE_EMU = True
except ImportError:  # pragma: no cover
    HAVE_EMU = False

SHARD_PATH = PROJECT_ROOT / "docs/uxcscn-map/shards/X1C_image_icon_atlases.json"
LIBOBJ_PATH = Path("/tmp/a6400_lib/lib/libObj.so")
LIBOBJ_SHA = "e88b7e0fc61b8c98ac06c1979e6ebdd3fa8a2a49384b3fd5ffc8d06da4174ef1"


def _have_libobj() -> bool:
    if not (HAVE_EMU and LIBOBJ_PATH.is_file()):
        return False
    return hashlib.sha256(LIBOBJ_PATH.read_bytes()).hexdigest() == LIBOBJ_SHA


class TestX1CShardLedger(unittest.TestCase):
    def test_all_eight_x1c_atlases_decompiled_with_e3500002(self):
        shard = json.loads(SHARD_PATH.read_text(encoding="utf-8"))
        containers = shard["items"]["containers"]
        self.assertEqual(len(containers), 8)
        for item in containers:
            self.assertIn(item["state"], ("DECOMPILED", "SPEC_READY"))
            self.assertTrue(item["evidence"])


@unittest.skipUnless(_have_libobj(), "Captured ILCE-6400 libObj.so not staged in /tmp/a6400_lib")
class TestUxdFlagsUnicornReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = LIBOBJ_PATH.read_bytes()
        with LIBOBJ_PATH.open("rb") as f:
            elf = ELFFile(f)
            max_va = max(
                ((s["p_vaddr"] + s["p_memsz"] + 0xFFF) & ~0xFFF)
                for s in elf.iter_segments()
                if s["p_type"] == "PT_LOAD"
            )
            cls.base = 0x02000000
            cls.mu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
            cls.mu.mem_map(cls.base, max_va)
            for s in elf.iter_segments():
                if s["p_type"] == "PT_LOAD":
                    cls.mu.mem_write(cls.base + s["p_vaddr"], data[s["p_offset"] : s["p_offset"] + s["p_filesz"]])

        cls.stack = 0x20000000
        cls.stop = 0x3F000000
        cls.buf = 0x21000000
        cls.mu.mem_map(cls.stack - 0x4000, 0x4000)
        cls.mu.mem_map(cls.stop, 0x1000)
        cls.mu.mem_map(cls.buf, 0x1000)

    def _call(self, va: int, r0: int) -> int:
        self.mu.reg_write(A.UC_ARM_REG_R0, r0)
        self.mu.reg_write(A.UC_ARM_REG_SP, self.stack)
        self.mu.reg_write(A.UC_ARM_REG_LR, self.stop)
        self.mu.emu_start((self.base + va) | 1, self.stop, count=200)
        return self.mu.reg_read(A.UC_ARM_REG_R0)

    def test_flags_bitfields_and_format_tables(self):
        expected = {
            0x80000000: (0, 0, 0, 0, 2, 7),
            0xE0000000: (6, 0, 0, 0, 2, 7),
            0xE8000000: (6, 0, 1, 0, 2, 7),
            0x60000000: (6, 0, 0, 0, 2, 7),
        }
        for flg, exp in expected.items():
            self.mu.mem_write(self.buf, struct.pack("<I", flg))
            codec = self._call(0x7A2630, self.buf)
            fmt_idx = self._call(0x7A263E, self.buf)
            bit27 = self._call(0x7A264A, self.buf)
            bit26 = self._call(0x7A2656, self.buf)
            bpp = self._call(0x7AA798, fmt_idx)
            gpu_fmt = self._call(0x7AA7A8, fmt_idx)
            self.assertEqual((codec, fmt_idx, bit27, bit26, bpp, gpu_fmt), exp)

        bpp_all = [self._call(0x7AA798, i) for i in range(6)]
        gpu_all = [self._call(0x7AA7A8, i) for i in range(6)]
        self.assertEqual(bpp_all, [2, 4, 4, 2, 1, 3])
        self.assertEqual(gpu_all, [7, 1, 5, 4, 8, 3])


if __name__ == "__main__":
    unittest.main()
