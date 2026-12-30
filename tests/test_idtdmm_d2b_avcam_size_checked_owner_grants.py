"""E1600016: eight D2B units that av-cam requests through tail calls and object fields.

* ``0x639bb050`` and ``0x639bb0b8`` tail-call ``0x639bae00`` with ``0x36d`` and ``0x36e``;
  ``0x639be78c`` calls it with ``0x372``.
* ``0x639c47a8`` stores ``0x36a`` for frames of up to 1920x1080, and ``0x639c1f50`` requests the stored unit.
* The constructors of ``AedDrv`` and ``DrtDrv`` store two (unit, size) pairs, which the objects' own
  allocate methods pass to a workbuffer manager.

Replay: the original av-cam code runs on the seven-binary VM and the original ``dmm.ko`` answers it
synchronously. There is no replay contract, and the harness writes no unit, size or reply.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import json
import struct
import unittest
from pathlib import Path

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783

RECORD = "E1600016"
SHARD = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
BIG, BIG_SIZE = 0x50000000, 0x60000     # test memory for the objects, unmapped on the VM otherwise
REPLY_QUEUE = 0x006800F3
SIDE = [(1, 0x3A1)] * 3                 # sent by other av-cam code after the first wrapper reply (0x3a1 is already mapped)

WRAP = 0x639BAE00                       # (unit, reply queue, out)
THUNKS = {0x639BB050: (0x36D, 0x6DC4), 0x639BB0B8: (0x36E, 0x6DD0)}   # entry -> (unit, out offset)
SELECT, SELECT_END, SELECT_FAIL = 0x639C4886, 0x639C48D4, 0x639C4920
GET_UNIT, REQUEST_UNIT, UNIT_AT = 0x63D55884, 0x639C1F50, 0x45C00

GRANTS = {0x36D: (0x96000000, 0x3C00000), 0x36E: (0x99C00000, 0xC800000), 0x372: (0xA8900000, 0x9600000),
          0x36A: (0x1A000000, 0x1FA400), 0x3F3: (0x19937800, 0x7D000), 0x3F4: (0xFE4CE000, 0x80),
          0x3D8: (0x23BB0800, 0x80000), 0x3D7: (0xFE52FA80, 0x66400)}
# constructor -> (allocate method, typeinfo name, [(unit, size) in request order])
DRIVERS = {0x6376A67C: (0x63772124, b"N6Camera5Minna3Aed6AedDrvE", [(0x3F4, 0x80), (0x3F3, 0x7D000)]),
           0x6376CE50: (0x6377225C, b"N6Camera5Minna3Drt6DrtDrvE", [(0x3D7, 0x66400), (0x3D8, 0x80000)])}
MANAGER_NAME = b"N6Camera5Minna17WorkbufferManagerE"

KEYS = {
    0x639BB050: (0x10, [(0x639BB058, "movw", "r0, #0x36d"), (0x639BB05C, "b.w", "#0x639bae00")]),
    0x639BB0B8: (0x10, [(0x639BB0C0, "movw", "r0, #0x36e"), (0x639BB0C4, "b.w", "#0x639bae00")]),
    0x639BD7AE: (0x6, [(0x639BD7B0, "bl", "#0x639bb050")]),
    0x639BD7FC: (0x6, [(0x639BD7FE, "bl", "#0x639bb0b8")]),
    0x639BE7B6: (0x24, [(0x639BE7BE, "movw", "r3, #0x372"), (0x639BE7C2, "cmp", "r0, #1"), (0x639BE7C6, "moveq", "r0, r3"),
                        (0x639BE7CA, "b", "#0x639be7d0"), (0x639BE7D4, "bl", "#0x639bae00")]),
    0x639C48A2: (0xA, [(0x639C48A2, "movw", "r2, #0x36a"), (0x639C48AA, "b", "#0x639c48d2")]),
    0x639C48D2: (0x2, [(0x639C48D2, "str", "r2, [r3]")]),
    0x639C1F5C: (0x1E, [(0x639C1F5C, "bl", "#0x63d55884"), (0x639C1F72, "mov", "r1, r7"), (0x639C1F76, "bl", "#0x639c1af8")]),
}


def _name(img: bytes, vtable: int) -> bytes:
    def word(addr: int) -> int:
        return struct.unpack_from("<I", img, addr - s2d.ORIL_BASE)[0]

    at = word(word(vtable - 4) + 4) - s2d.ORIL_BASE
    return img[at:img.index(b"\0", at)]


class _Vm:
    """One fresh seven-binary VM with object memory and a log of dmm.ko's AllocUnitNew requests."""

    def __init__(self) -> None:
        from unicorn import UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0

        (self.mu, self.call, _f, self.stubs, _s, _r), _rev, dmm = e2783._build_vm()
        self.mu.mem_map(BIG, BIG_SIZE)
        self.mu.mem_write(BIG, b"\0" * BIG_SIZE)
        self.requests, self.waits = [], []
        handler = dmm["dmm_ctrl_AllocUnitNewHdlr"] & ~1
        self.mu.hook_add(UC_HOOK_CODE, lambda u, *_: self.requests.append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0), 0x18))),
                         begin=handler, end=handler)
        self.mu.hook_add(UC_HOOK_CODE, lambda u, *_: self.waits.append(u.reg_read(UC_ARM_REG_LR)),
                         begin=0x635DD43C, end=0x635DD43C)
        self.stubs.clear()

    def words(self, addr: int, count: int) -> tuple:
        return struct.unpack(f"<{count}I", self.mu.mem_read(addr, 4 * count))

    def grant(self, addr: int) -> tuple:
        """(pa, size, handle) as 0x639bae00 and 0x639c1af8 store them."""
        pa, size, handle = self.words(addr, 3)
        return (pa, size), handle & 0xFFFF


def _select(width: int, height: int) -> int:
    """Run av-cam's own size comparison and return the unit it stores (0 if it stores none)."""
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R7

    vm = _Vm()
    vm.call(GET_UNIT | 1, BIG)
    for reg, value in ((UC_ARM_REG_R4, BIG), (UC_ARM_REG_R5, height), (UC_ARM_REG_R7, width)):
        vm.mu.reg_write(reg, value)
    ends = []
    for end in (SELECT_END, SELECT_FAIL):
        vm.mu.hook_add(UC_HOOK_CODE, lambda u, a, *_: (ends.append(a), u.emu_stop()), begin=end, end=end)
    vm.mu.emu_start(SELECT | 1, SELECT_FAIL + 2, count=5000)
    assert len(ends) == 1
    return vm.words(BIG + UNIT_AT, 1)[0]


class TestShard(unittest.TestCase):
    def test_promoted_units(self) -> None:
        items = {int(x["unit"], 16): x for x in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}
        for unit in GRANTS:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))


class TestAvcamSizeCheckedOwners(unittest.TestCase):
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

    def _assert_clean(self, vm: _Vm) -> None:
        self.assertEqual((vm.waits, list(vm.stubs)), ([], []))

    def test_code(self) -> None:
        for fn, (size, keys) in KEYS.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))

    def _sent(self, vm: _Vm) -> list:
        """(opcode, unit) of each request; dmm.ko's internal copy starts with a 0x0c-byte header."""
        return [tuple(struct.unpack_from(f, r, o)[0] for f, o in (("<H", 0xC), ("<I", 0x10))) for r in vm.requests]

    def test_thunks(self) -> None:
        for entry, (unit, out) in THUNKS.items():
            vm = _Vm()
            self.assertEqual(vm.call(entry | 1, BIG), 0, hex(unit))
            self.assertEqual(vm.grant(BIG + out), (GRANTS[unit], 0x0403), hex(unit))
            self.assertEqual(self._sent(vm), [(1, unit), *SIDE])
            self._assert_clean(vm)

    def test_wrapper_with_0x372(self) -> None:
        vm = _Vm()
        self.assertEqual(vm.call(WRAP | 1, 0x372, REPLY_QUEUE, BIG), 0)
        self.assertEqual(vm.grant(BIG), (GRANTS[0x372], 0x0403))
        self.assertEqual(self._sent(vm), [(1, 0x372), *SIDE])
        self._assert_clean(vm)

    def test_0x36a_selection(self) -> None:
        for size, unit in (((1920, 1080), 0x36A), ((1920, 1081), 0x3D0), ((3840, 2160), 0x369), ((3840, 2161), 0)):
            self.assertEqual(_select(*size), unit, size)
        self.assertEqual(GRANTS[0x36A][1], 1920 * 1080)

    def test_0x36a_request(self) -> None:
        vm = _Vm()
        vm.mu.mem_write(BIG + UNIT_AT, struct.pack("<I", 0x36A))   # what the selection above stores
        self.assertEqual(vm.call(REQUEST_UNIT | 1, BIG, BIG + 0x50000, BIG + 0x50010), 1)
        self.assertEqual(vm.grant(BIG + 0x50000), (GRANTS[0x36A], 0x0403))
        self.assertEqual(self._sent(vm), [(1, 0x36A)])
        self._assert_clean(vm)

    def test_driver_objects(self) -> None:
        for ctor, (allocate, name, pairs) in DRIVERS.items():
            vm = _Vm()
            vm.call(ctor | 1, BIG)
            vtable = vm.words(BIG, 1)[0]
            self.assertEqual(_name(self.img, vtable), name)
            self.assertEqual(vm.words(vtable + 0x1C, 1)[0] & ~1, allocate, name)
            self.assertEqual(vm.words(BIG + 4, 4), (*pairs[1], *pairs[0]), name)
            self.assertEqual(vm.requests, [], name)
            vm.call(allocate | 1, BIG)
            self.assertEqual(self._sent(vm), [(1, unit) for unit, _s in pairs], name)
            for (unit, size), at in zip(pairs, (0xB4, 0xB0)):
                manager = vm.words(BIG + at, 1)[0]
                self.assertEqual(_name(self.img, vm.words(manager, 1)[0]), MANAGER_NAME)
                requested, pa, granted = vm.words(manager + 8, 3)
                self.assertEqual((requested, (pa, granted)), (unit, GRANTS[unit]), name)
                self.assertEqual(granted, size, hex(unit))
            self.assertEqual(list(vm.stubs), [], name)


if __name__ == "__main__":
    unittest.main()
