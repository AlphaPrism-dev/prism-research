"""E1600017: six D2B units that av-cam picks in one function and requests in another.

* ``0x638f79fc`` stores ``0x341`` or ``0x2f0`` at ``+0x13c`` and ``0x2d7`` at ``+0x134`` of a task object. The task
  functions request ``+0x13c`` through ``0x63940c50`` (AllocUnitRendezvous, E2803) and ``+0x134`` through ``0x638f29e0``.
* ``0x638aede0`` picks a unit and maps it with ``0x638b6f8c`` to ``0x31e``, ``0x31f`` or ``0x320``. Its caller requests the
  result through ``0x638b6b28`` (AllocNewWait).

Replay: the original av-cam functions run on the seven-binary VM against the original ``dmm.ko``. Only the
AllocNewWait path needs a declared, opt-in assumption: E2788's receive loop, at E2788's own wait site.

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
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783

RECORD = "E1600017"
SHARD = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
OUT = s2d.SCRATCH + 0x1E000

SETTER, SLOT_REQUEST, MAP_UNIT, PREALLOC = 0x638F79FC, 0x638F29E0, 0x638B6F8C, 0x638B6B28
RENDEZVOUS_GRANTS = {0x2F0: (0x1A000000, 0x184200), 0x341: (0x14E90000, 0x85200)}
SLOT_GRANTS = {0x2D7: (0x1A000000, 0x8DD800)}
PREALLOC_GRANTS = {0x31E: (0x0, 0x177C900), 0x31F: (0x0, 0xBBE480), 0x320: (0x0, 0x2EF9200)}
PREALLOC_CONTROL = {0x347: (0x0A000000, 0x3000000)}
REFUSED = (0x229, 0x254)
# 0x638b6f8c: input unit -> unit to request
UNIT_MAP = {0x125: 0x31E, 0x254: 0x31E, 0x2B3: 0x31E, 0x3A8: 0x31E, 0x50505: 0x31E,
            0x229: 0x31F, 0x50504: 0x31F, 0x347: 0x320, 0x5056E: 0x320}
PROMOTED = {*RENDEZVOUS_GRANTS, *SLOT_GRANTS, *PREALLOC_GRANTS}

KEYS = {
    0x638F7E1A: (0x12, [(0x638F7E1A, "ldrb.w", "r3, [r3, #0x5d9]"), (0x638F7E20, "beq.w", "#0x638f81b8"),
                        (0x638F7E24, "movw", "r3, #0x341"), (0x638F7E28, "str.w", "r3, [r4, #0x13c]")]),
    0x638F816A: (0x8, [(0x638F816A, "mov.w", "r3, #0x2f0"), (0x638F816E, "str.w", "r3, [r4, #0x13c]")]),
    0x638F81AA: (0x8, [(0x638F81AA, "movw", "r3, #0x2d7"), (0x638F81AE, "str.w", "r3, [r4, #0x134]")]),
    0x638F79FC: (0x26, [(0x638F7A00, "mov", "r4, r0"), (0x638F7A1E, "ldrb.w", "r0, [r4, #0xe94]")]),
    0x638FD140: (0x1E, [(0x638FD14A, "bl", "#0x63d261be"), (0x638FD154, "mov", "r4, r0"), (0x638FD156, "ldrb.w", "r0, [r0, #0xe94]")]),
    0x638FD840: (0xE, [(0x638FD840, "ldr.w", "r1, [r4, #0x13c]"), (0x638FD84A, "bl", "#0x63940c50")]),
    0x638FD87C: (0xC, [(0x638FD87C, "ldr.w", "r1, [r4, #0x134]"), (0x638FD884, "bl", "#0x638f29e0")]),
    0x638F68EE: (0xC, [(0x638F68F0, "add.w", "r0, r4, #0x34"), (0x638F68F4, "ldr", "r1, [r5, r3]"), (0x638F68F6, "bl", "#0x63d3adf8")]),
    0x638F29F4: (0x2, [(0x638F29F4, "mov", "r7, r1")]),
    0x638F2A5C: (0x1C, [(0x638F2A60, "moveq.w", "sl, #0x11"), (0x638F2A64, "movne.w", "sl, #1"), (0x638F2A6A, "mov", "r0, r7"),
                        (0x638F2A74, "bl", "#0x63940284")]),
    0x638AEF56: (0xC, [(0x638AEF58, "mov", "r0, r4"), (0x638AEF5E, "b.w", "#0x638b6f8c")]),
    0x638AF028: (0x22, [(0x638AF028, "bl", "#0x638aede0"), (0x638AF02C, "mov", "r5, r0"), (0x638AF03C, "mov", "r1, r5"),
                        (0x638AF046, "bl", "#0x638b6b28")]),
}
GOT_SETTER_SLOT = 0x645AC1E0            # the word that 0x638f68f4 loads (GOT + 0x9ffc)


def _run(entry: int, *args: int, service: bool = True) -> dict:
    """Call an av-cam function on a fresh VM and log dmm.ko's AllocUnitNew requests."""
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_SP

    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, dmm = e2783._build_vm()
    rec, st = {"requests": [], "waits": []}, {"busy": False, "receives": 0}
    handler, rcv = dmm["dmm_ctrl_AllocUnitNewHdlr"] & ~1, dmm["dmm_uipc_RcvMsg"] & ~1

    def on_request(u, *_):
        raw = bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0), 0x28))   # 0x0c-byte header, then the message
        rec["requests"].append((struct.unpack_from("<H", raw, 0xC)[0], struct.unpack_from("<I", raw, 0x10)[0]))

    def on_dmm_receive(u, *_):
        if st["busy"]:
            st["receives"] += 1
            if st["receives"] == 2:   # back at the top of its loop, waiting for the next message
                u.emu_stop()

    def on_wait(u, *_):
        if st["busy"]:
            return
        rec["waits"].append(u.reg_read(UC_ARM_REG_LR) & ~1)
        if not service or rec["waits"][-1] != e2788.WAIT_RECEIVE_RETURN:
            return
        st["busy"], st["receives"] = True, 0
        ctx = u.context_save()
        try:
            u.reg_write(UC_ARM_REG_SP, e2788.DMM_THREAD_BLOCK + 0x1F00)
            u.reg_write(UC_ARM_REG_LR, e2788.SENTINEL)
            u.reg_write(UC_ARM_REG_CPSR, u.reg_read(UC_ARM_REG_CPSR) & ~(0x20 | (3 << 25) | (0x3F << 10)))   # ARM state
            u.emu_start(dmm["dmm_ctrl_Main"], e2788.SENTINEL, count=20_000_000)
        finally:
            u.context_restore(ctx)
            st["busy"] = False

    mu.mem_map(e2788.SENTINEL, 0x1000)
    mu.hook_add(UC_HOOK_CODE, on_request, begin=handler, end=handler)
    mu.hook_add(UC_HOOK_CODE, on_dmm_receive, begin=rcv, end=rcv)
    mu.hook_add(UC_HOOK_CODE, on_wait, begin=e2788.ORIL_RECEIVE, end=e2788.ORIL_RECEIVE)
    mu.mem_write(OUT, b"\0" * 0x80)
    stub_hits.clear()
    ret = call_fn(entry | 1, *args)
    return {"ret": ret, "out": struct.unpack("<4I", mu.mem_read(OUT, 16)), **rec, "stub_hits": list(stub_hits)}


class TestShard(unittest.TestCase):
    def test_states(self) -> None:
        items = {int(x["unit"], 16): x for x in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}
        for unit in PROMOTED:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))
        for unit in REFUSED:
            self.assertEqual(items[unit]["state"], "DECOMPILED", hex(unit))


class TestAvcamTaskFieldAndPreallocGrants(unittest.TestCase):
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
        slot = struct.unpack_from("<I", self.img, GOT_SETTER_SLOT - s2d.ORIL_BASE)[0]
        self.assertEqual(slot, SETTER | 1)

    def test_rendezvous_units(self) -> None:
        for unit, extent in RENDEZVOUS_GRANTS.items():
            for variant in e2803.VARIANTS:
                run = e2803._rendezvous(unit, *variant)
                self.assertEqual((run["ret"], run["handle"], run["n"], run["extents"]), (0, 0x0403, 1, [extent]), (hex(unit), variant))
                self.assertEqual(run["dmm"]["dmm_ctrl_AllocUnitRendezvousHdlr"], 1)
                self.assertEqual(run["stub_hits"], [])

    def test_slot_unit(self) -> None:
        for unit, (pa, size) in SLOT_GRANTS.items():
            for slot in (0, 1):   # slot 0 uses mode 0x11, slot 1 mode 1
                run = _run(SLOT_REQUEST, slot, unit, OUT)
                self.assertEqual((run["ret"], run["requests"]), (1, [(1, unit)]), slot)
                self.assertEqual(run["out"], (unit, 0x0403, pa, size), slot)
                self.assertEqual((run["waits"], run["stub_hits"]), ([], []), slot)

    def test_unit_map(self) -> None:
        for unit, want in UNIT_MAP.items():
            run = _run(MAP_UNIT, unit)
            self.assertEqual((run["ret"], run["requests"]), (want, []), hex(unit))

    def test_prealloc_units(self) -> None:
        for unit, (pa, size) in {**PREALLOC_GRANTS, **PREALLOC_CONTROL}.items():
            run = _run(PREALLOC, OUT, unit, 0, 0)
            self.assertEqual((run["ret"], run["requests"], run["waits"]), (1, [(1, unit)], [e2788.WAIT_RECEIVE_RETURN]), hex(unit))
            self.assertEqual((run["out"][0] & 0xFFFF, run["out"][1:3]), (0x0403, (pa, size)), hex(unit))
            self.assertEqual(run["stub_hits"], [], hex(unit))

    def test_refused_units(self) -> None:
        for unit in REFUSED:
            run = _run(PREALLOC, OUT, unit, 0, 0)
            self.assertEqual((run["ret"], run["requests"], run["out"][:3]), (0, [(1, unit)], (0, 0, 0)), hex(unit))

    def test_contract_is_needed(self) -> None:
        run = _run(PREALLOC, OUT, 0x31E, 0, 0, service=False)
        self.assertEqual((run["ret"], run["requests"], run["out"][:3]), (0, [], (0, 0, 0)))


if __name__ == "__main__":
    unittest.main()
