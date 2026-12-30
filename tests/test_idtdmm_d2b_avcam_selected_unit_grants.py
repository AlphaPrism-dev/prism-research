"""E1600018: five D2B units that av-cam selects by a condition, an index or a getter.

* ``0x2d8``: chosen over ``0x293`` for widths above 0x780, requested through ``0x63940c50`` (E2803).
* ``0x373``: chosen over ``0x370`` in ``0x639be78c``, requested through ``0x639bae00`` (E1600016).
* ``0x37b`` and ``0x37c``: returned by two getters, both requested by ``0x639dc6a8``.
* ``0x207``: entry 0 of a three-unit table, requested by ``0x639ae050`` (AllocNewWait).

Replay: the original av-cam functions run on the seven-binary VM against the original ``dmm.ko``. Only
``0x207`` needs a declared, opt-in assumption: E2788's receive loop, at E2788's own wait site.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import json
import struct
import unittest
from pathlib import Path

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_allocnewwait_grants as e2788
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_rendezvous_grants as e2803
from tests import test_idtdmm_d2b_avcam_size_checked_owner_grants as e1600016
from tests import test_idtdmm_d2b_avcam_task_field_and_prealloc_grants as e1600017

RECORD = "E1600018"
SHARD = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
BIG = e1600016.BIG
GRANTS = {0x207: (0x09916300, 0x18000), 0x2D8: (0x1C7C1180, 0x1FA400), 0x373: (0xA7000000, 0x1900000),
          0x37B: (0x1A000000, 0x1000), 0x37C: (0x1A003000, 0x800)}

GET_37B, GET_37C, REQUEST_PAIR, PAIR_DONE = 0x63D5F496, 0x63D5F4A6, 0x639DC6A8, 0x639DC7AA
TABLE, TABLE_REQUEST, RECORD_AT = 0x63E220DC, 0x639AE050, 0x639AE620
TABLE_UNITS = (0x207, 0x209, 0x26D)

KEYS = {
    0x63918D9E: (0x38, [(0x63918D9E, "ldrh.w", "r3, [r4, #0x14e]"), (0x63918DAA, "cmp.w", "r3, #0x780"),
                        (0x63918DB0, "movhi.w", "r1, #0x2d8"), (0x63918DB4, "movwls", "r1, #0x293"),
                        (0x63918DB8, "str", "r1, [sp, #0x30]"), (0x63918DC0, "ldr", "r1, [sp, #0x30]"),
                        (0x63918DD2, "bl", "#0x63940c50")]),
    0x639BE856: (0x2C, [(0x639BE858, "bl", "#0x63d4f46c"), (0x639BE85E, "movw", "r6, #0x373"), (0x639BE862, "cmp", "r0, #1"),
                        (0x639BE866, "movne", "r6, #0"), (0x639BE878, "mov", "r0, r6"), (0x639BE87E, "bl", "#0x639bae00")]),
    0x639DC6D2: (0x18, [(0x639DC6D4, "bl", "#0x63d5f496"), (0x639DC6DA, "movs", "r2, #1"), (0x639DC6E0, "mov", "r6, r0"),
                        (0x639DC6E4, "mov", "r1, r6"), (0x639DC6E6, "bl", "#0x63c16054")]),
    0x639DC73A: (0x18, [(0x639DC73C, "bl", "#0x63d5f4a6"), (0x639DC74E, "bl", "#0x63c16054")]),
    0x639AE050: (0x22, [(0x639AE05E, "ldr.w", "r0, [r3, r0, lsl #2]"), (0x639AE06E, "bl", "#0x63940dc8")]),
    0x639AE942: (0xC, [(0x639AE942, "bl", "#0x639ae620"), (0x639AE948, "ldr", "r0, [r0]"), (0x639AE94A, "bl", "#0x639ae050")]),
}


class TestShard(unittest.TestCase):
    def test_promoted_units(self) -> None:
        items = {int(x["unit"], 16): x for x in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}
        for unit in GRANTS:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))


class TestAvcamSelectedUnits(unittest.TestCase):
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

    def test_code(self) -> None:
        for fn, (size, keys) in KEYS.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        self.assertEqual(struct.unpack_from("<3I", self.img, TABLE - s2d.ORIL_BASE), TABLE_UNITS)

    def test_0x2d8(self) -> None:
        for variant in e2803.VARIANTS:
            run = e2803._rendezvous(0x2D8, *variant)
            self.assertEqual((run["ret"], run["handle"], run["n"], run["extents"]), (0, 0x0403, 1, [GRANTS[0x2D8]]), variant)
            self.assertEqual(run["dmm"]["dmm_ctrl_AllocUnitRendezvousHdlr"], 1)
            self.assertEqual(run["stub_hits"], [])

    def test_0x373(self) -> None:
        vm = e1600016._Vm()
        self.assertEqual(vm.call(e1600016.WRAP | 1, 0x373, e1600016.REPLY_QUEUE, BIG), 0)
        self.assertEqual(vm.grant(BIG), (GRANTS[0x373], 0x0403))
        self.assertEqual((vm.waits, list(vm.stubs)), ([], []))

    def test_getters(self) -> None:
        for index, want in ((0, (0x37B, 0x37C)), (2, (0x37B, 0x37C)), (3, (0, 0))):
            vm = e1600016._Vm()
            vm.mu.mem_write(BIG + 4, struct.pack("<I", index))
            self.assertEqual((vm.call(GET_37B | 1, BIG), vm.call(GET_37C | 1, BIG)), want, index)

    def test_pair_request(self) -> None:
        """Run 0x639dc6a8 on a zeroed object until both requests are answered and stored."""
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP

        vm = e1600016._Vm()
        vm.call(GET_37B | 1, BIG)   # sets up the VM's task state
        for reg, value in ((UC_ARM_REG_R0, BIG), (UC_ARM_REG_R1, BIG + 0x8000), (UC_ARM_REG_SP, e2803.CALL_SP)):
            vm.mu.reg_write(reg, value)
        vm.mu.emu_start(REQUEST_PAIR | 1, PAIR_DONE, count=20_000_000)
        self.assertEqual([struct.unpack_from("<I", r, 0x10)[0] for r in vm.requests], [0x37B, 0x37C])
        for at, handle, unit in ((0x280, 0x0403, 0x37B), (0x290, 0x0404, 0x37C)):
            self.assertEqual(vm.words(BIG + at, 4), (handle, unit, *GRANTS[unit]))
        self.assertEqual((vm.waits, list(vm.stubs)), ([], []))

    def test_unit_table_request(self) -> None:
        for index, unit in enumerate(TABLE_UNITS):
            run = e1600017._run(TABLE_REQUEST, index, e1600017.OUT)
            self.assertEqual((run["ret"], run["requests"], run["waits"]), (0, [(1, unit)], [e2788.WAIT_RECEIVE_RETURN]))
            self.assertEqual(run["out"][2] & 0xFFFF, 0x0403)
            self.assertEqual(run["stub_hits"], [])
            if unit in GRANTS:
                self.assertEqual(run["out"][:2], GRANTS[unit])

    def test_table_index_source(self) -> None:
        """0x639ae620(n) returns a 0x10-byte record whose first word is the index; record 2 holds 0."""
        for number, index in ((0, 2), (1, 1), (2, 0)):
            vm = e1600016._Vm()
            self.assertEqual(vm.words(vm.call(RECORD_AT | 1, number), 1)[0], index)

    def test_contract_is_needed_for_0x207(self) -> None:
        run = e1600017._run(TABLE_REQUEST, 0, e1600017.OUT, service=False)
        self.assertEqual((run["ret"], run["requests"], run["out"][:2]), (0x201, [], (0, 0)))


if __name__ == "__main__":
    unittest.main()
