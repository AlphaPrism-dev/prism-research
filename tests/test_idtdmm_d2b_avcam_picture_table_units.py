"""E1600026: three D2B units from av-cam's table of video picture buffers.

``0x638ee394`` fills a table of 21 rows of 0x24 bytes. Each row holds a picture size and up to two DMM units.
``0x638f7de4`` picks a row, ``0x63d3b4b4`` copies it into a work object, and later code requests the first unit
through ``0x638f29e0`` (AllocUnitNew) and the second through ``0x63940c50`` (AllocUnitRendezvous, E2803).

* Row 1, 3840x2160: ``0x2d7`` (E1600017) and ``0x2d9``.
* Row 20, 1920x1080: ``0x126`` and ``0x127``.

Replay: the original av-cam functions run on the seven-binary VM against the original ``backup.ko`` and ``dmm.ko``.
No behaviour is supplied. Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import json
import struct
import unittest
from pathlib import Path

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_rendezvous_grants as e2803
from tests import test_idtdmm_d2b_avcam_size_checked_owner_grants as e1600016

RECORD = "E1600026"
SHARD = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
BIG = e1600016.BIG
GRANTS = {0x2D7: (0x1A000000, 0x8DD800), 0x2D9: (0x1A000000, 0x7E9000),
          0x126: (0x24000000, 0x465000), 0x127: (0x1A000000, 0x3F4800)}
PROMOTED = {0x2D9, 0x126, 0x127}

BUILD, CHOOSE, COPY, REQUEST_FIRST = 0x638EE394, 0x638F7DE4, 0x63D3B4B4, 0x638F29E0
GOT = 0xCB3E42 + 0x638EE39E + 4 & 0xFFFFFFFF     # the base 0x638ee39e computes
TABLE_SLOT, FIRST_ROW, ROW_SIZE = 0x17B4, 0x70, 0x24
FIRST_AT, SECOND_AT = 0x134, 0x13C
# row -> (width, height, first unit, stride, lines, second unit)
ROWS = {1: (3840, 2160, 0x2D7, 3840, 2160, 0x2D9), 20: (1920, 1080, 0x126, 1920, 1080, 0x127)}

KEYS = {
    CHOOSE: (0x20, [(0x638F7DE4, "ldrb.w", "r2, [r7, #0x685]"), (0x638F7DE8, "and", "r2, r2, #7"), (0x638F7DEC, "subs", "r2, #1"),
                    (0x638F7DF2, "tbb", "[pc, r2]")]),
    0x638F7E40: (0x8, [(0x638F7E42, "add.w", "r1, r1, #0x340")]),
    0x638F7ED2: (0x8, [(0x638F7ED4, "adds", "r1, #0x94")]),
    COPY: (0x1C, [(0x63D3B4B8, "ldr", "r3, [r1, #4]"), (0x63D3B4BE, "str.w", "r3, [r0, #0x134]"),
                  (0x63D3B4C8, "ldr", "r3, [r1, #0x10]"), (0x63D3B4CA, "str.w", "r3, [r0, #0x13c]")]),
    0x638FD838: (0x54, [(0x638FD840, "ldr.w", "r1, [r4, #0x13c]"), (0x638FD84A, "bl", "#0x63940c50"),
                        (0x638FD87C, "ldr.w", "r1, [r4, #0x134]"), (0x638FD884, "bl", "#0x638f29e0")]),
    0x6391584E: (0x10, [(0x6391584E, "ldr.w", "r1, [r4, #0x13c]"), (0x6391585A, "bl", "#0x63940c50")]),
    0x6391783E: (0xC, [(0x6391783E, "ldr.w", "r1, [r4, #0x134]"), (0x63917844, "bl", "#0x638f29e0")]),
}


class TestShard(unittest.TestCase):
    def test_promoted_units(self) -> None:
        items = {int(x["unit"], 16): x for x in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}
        for unit in PROMOTED:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))


class TestAvcamPictureTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not s2d.HAVE_RUNTIME:
            raise unittest.SkipTest("Unicorn / pyelftools not installed")
        try:
            import capstone  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Capstone not installed") from None
        root = s2d._find_extracted_tar_root()
        if root is None:
            raise unittest.SkipTest("Local extracted ILCE-6400 2.00 firmware not present")
        cls.img = (root / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin").read_bytes()

    def _built(self):
        vm = e1600016._Vm()
        vm.call(BUILD | 1)
        self.assertEqual((list(vm.stubs), vm.waits), ([], []))
        return vm, vm.words(GOT + TABLE_SLOT, 1)[0]

    def test_code(self) -> None:
        for fn, (size, keys) in KEYS.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))

    def test_table_and_copy(self) -> None:
        vm, table = self._built()
        for number, (width, height, first, stride, lines, second) in ROWS.items():
            row = table + FIRST_ROW + number * ROW_SIZE
            raw = bytes(vm.mu.mem_read(row, ROW_SIZE))
            self.assertEqual(struct.unpack_from("<2HI", raw), (width, height, first))
            self.assertEqual(struct.unpack_from("<2H", raw, 0xA) + struct.unpack_from("<I", raw, 0x10), (stride, lines, second))
            vm.call(COPY | 1, BIG, row)
            self.assertEqual((vm.words(BIG + FIRST_AT, 1)[0], vm.words(BIG + SECOND_AT, 1)[0]), (first, second))

    def test_row_choice(self) -> None:
        """Run the original choice up to the copy: setting 3 gives row 20; setting 0 with video size 4 gives row 1."""
        from unicorn import UC_HOOK_CODE
        from unicorn.arm_const import (UC_ARM_REG_R1, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                                       UC_ARM_REG_R8)

        for setting, size, number in ((3, 0, 20), (3, 4, 20), (0, 4, 1)):
            vm, table = self._built()
            config, holder, obj = BIG + 0x8000, BIG + 0x9000, BIG
            vm.mu.mem_write(config + 0x685, bytes([setting]))
            vm.mu.mem_write(config + 0x74, struct.pack("<I", size))
            vm.mu.mem_write(holder, struct.pack("<3I", config, config, config))
            for reg, value in ((UC_ARM_REG_R4, obj), (UC_ARM_REG_R5, holder), (UC_ARM_REG_R6, GOT), (UC_ARM_REG_R7, config),
                               (UC_ARM_REG_R8, 0)):
                vm.mu.reg_write(reg, value)
            chosen = []
            vm.mu.hook_add(UC_HOOK_CODE, lambda u, *_: (chosen.append(u.reg_read(UC_ARM_REG_R1)), u.emu_stop()), begin=COPY, end=COPY)
            vm.mu.emu_start(CHOOSE | 1, COPY + 0x100, count=200)
            self.assertEqual(chosen, [table + FIRST_ROW + number * ROW_SIZE], (setting, size))

    def test_first_unit_request(self) -> None:
        for unit in (0x2D7, 0x126):
            vm = e1600016._Vm()
            vm.call(REQUEST_FIRST | 1, 0, unit, BIG)
            self.assertEqual([(struct.unpack_from("<H", r)[0], struct.unpack_from("<I", r, 0x10)[0]) for r in vm.requests], [(1, unit)])
            self.assertEqual(vm.words(BIG, 4), (unit, 0x0403, *GRANTS[unit]))
            self.assertEqual((list(vm.stubs), vm.waits), ([], []))

    def test_second_unit_request(self) -> None:
        for unit in (0x2D9, 0x127):
            for variant in e2803.VARIANTS:
                run = e2803._rendezvous(unit, *variant)
                self.assertEqual((run["ret"], run["handle"], run["n"], run["extents"]), (0, 0x0403, 1, [GRANTS[unit]]), variant)
                self.assertEqual(run["dmm"]["dmm_ctrl_AllocUnitRendezvousHdlr"], 1)
                self.assertEqual(run["stub_hits"], [])

    def test_grants_hold_the_picture(self) -> None:
        for number, (width, height, first, stride, lines, second) in ROWS.items():
            self.assertGreaterEqual(GRANTS[first][1], stride * lines, number)
            self.assertGreaterEqual(GRANTS[second][1], stride * lines, number)


if __name__ == "__main__":
    unittest.main()
