"""E1600015: nine D2B units that av-cam's codec diagnostic requests from Backup tables.

``0x6362e238`` (decoder) and ``0x6362e7dc`` (encoder) read a unit table, a size table and a share
table from Backup group ``0x0126``, and request every unit through ``0x6362e974``.

Replay: the original constructor and table function run on the seven-binary VM. ``backup.ko`` serves
the tables from the updater's Backup file, av-cam builds the requests, and the original ``dmm.ko``
answers them. For a unit with share flag 1, av-cam then frees the unit again (opcode 4). The only declared, opt-in assumption is E2788's receive loop: when av-cam blocks on the
reply queue, ``dmm.ko``'s own thread function ``dmm_ctrl_Main`` runs once. The harness writes no reply.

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
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783

RECORD = "E1600015"
SHARD = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"

DEC_CTOR, DEC_TABLES = 0x6362E214, 0x6362E238
ENC_CTOR, ENC_TABLES = 0x6362E530, 0x6362E7DC
CORE0, CORE1 = 0x005700F9, 0x005720F9
SEND, AFTER_SEND, FREE = 0x6362E100, 0x6362E98C, 0x6362E06C
REPLY_RETURN = 0x63A93528          # after ``bl 0x635dd43c`` in 0x63a93500
OBJ = s2d.SCRATCH + 0x18000
UNITS_AT, SIZES_AT, COUNT_AT, RC_AT, AREAS_AT = 0x3A4, 0x368, 0x3E4, 0x418, 4

# Backup items: (units, sizes, share flags)
DEC_ITEMS = (0x0126000E, 0x01260010, 0x01260011)
ENC0_ITEMS = (0x0126000F, 0x01260012, 0x01260013)
ENC1_ITEMS = (0x0126001A, 0x0126001B, 0x0126001C)
DEC_SHARE, ENC_SHARE = bytes([0, 0, 0, 0, 0, 1, 1]), bytes(8)

# (unit, size in av-cam's table, grant (PA, size)), in request order on one VM
DEC = [(0x384, 0x800000, (0x87A00000, 0x800000)), (0x380, 0x80000, (0x1BCB5000, 0x80000)),
       (0x38C, 0xB44, (0x1A163000, 0xA000)), (0x387, 0x7E9000, (0x1D000000, 0xFD2000)),
       (0x38A, 0x24000, (0x1A000000, 0x31800)), (0x369, 0x7E9000, (0x28400000, 0xFD2000)),
       (0x37E, 0x24000, (0x2605C800, 0x24000))]
ENC = [(0x387, 0xFD2000, (0x1A000000, 0xFD2000)), (0x387, 0xFD2000, (0x1AFD2000, 0xFD2000)),
       (0x38A, 0x31800, (0x1D000000, 0x31800)), (0x38C, 0x50, (0x1D163000, 0xA000)),
       (0x384, 0x500000, (0x87A00000, 0x800000)), (0x39F, 0x4000, (0x1D177000, 0x80000)),
       (0x385, 0x500000, (0x87000000, 0x500000)), (0x381, 0x4000, (0x1D063000, 0x80000))]
PROMOTED = {0x384, 0x380, 0x38C, 0x387, 0x38A, 0x369, 0x39F, 0x385, 0x381}   # 0x37e: E2801
SWAPPED_ONLY = {0x91531, 0x6101C, 0x6101D}

KEYS = {
    DEC_TABLES: (0xD0, [(0x6362E250, "bl", "#0x635dd5a8"), (0x6362E278, "movs", "r3, #7"), (0x6362E298, "str.w", "r3, [r5, #0x3a4]"),
                        (0x6362E2A2, "str.w", "r3, [r7, #0x368]"), (0x6362E2AC, "str.w", "r3, [r5, #0x3c4]"),
                        (0x6362E2F6, "bl", "#0x6362ebd0")]),
    ENC_TABLES: (0x12C, [(0x6362E7E4, "bl", "#0x63c142ce"), (0x6362E7F0, "cmp", "r0, r3"), (0x6362E83E, "movs", "r3, #8"),
                         (0x6362E86C, "str.w", "r3, [r5, #0x3a4]"), (0x6362E876, "str.w", "r3, [r7, #0x368]"),
                         (0x6362E8F6, "bl", "#0x6362ebd0")]),
    0x6362EBD0: (0x8C, [(0x6362EC02, "bl", "#0x6362e9dc"), (0x6362EC1E, "ldr.w", "r3, [r7, #0x3c0]"), (0x6362EC22, "cmp", "r3, #1"),
                        (0x6362EC2E, "bl", "#0x6362eacc")]),
    0x6362E9DC: (0x98, [(0x6362EA00, "add.w", "r1, r1, #0xe8"), (0x6362EA0C, "ldr.w", "r1, [r4, r1, lsl #2]"),
                        (0x6362EA12, "bl", "#0x6362e974")]),
    0x6362E1A8: (0x44, [(0x6362E1BC, "movs", "r3, #1"), (0x6362E1BE, "strh.w", "r3, [sp]"), (0x6362E1C4, "ldr", "r3, [r5]"),
                        (0x6362E1C8, "str", "r3, [sp, #4]"), (0x6362E1CC, "str", "r3, [sp, #0xc]"),
                        (0x6362E1D2, "strh.w", "r3, [sp, #0x14]"), (0x6362E1DE, "strh.w", "r0, [sp, #0x16]"),
                        (0x6362E1E4, "bl", "#0x6362e100")]),
    SEND: (0x50, [(0x6362E12A, "bl", "#0x63a93934"), (0x6362E146, "bl", "#0x63a93500")]),
    0x6362C19C: (0x20, [(0x6362C19C, "bl", "#0x6362e530"), (0x6362C1AA, "bl", "#0x6362e530"), (0x6362C1B8, "bl", "#0x6362e214")]),
}
LITERALS = {0x6362C186: CORE0, 0x6362E126: 0x0061003C, 0x6362E1CA: 100000, 0x6362E7E8: CORE1, 0x6362C1A6: CORE1, 0x6362E24C: DEC_ITEMS[0],
            0x6362E272: DEC_ITEMS[1], 0x6362E256: DEC_ITEMS[2], 0x6362E7EA: 0x0126001A, 0x6362E7EE: 0x0126001B,
            0x6362E7EC: 0x0126001C, 0x6362E7F2: 0x01260012}

# E1600010 and E1600012 placed these items by packing them after E0881's item 2.
ODL_ITEMS = {0x00BD0003: (0xADB7C, 0x40), 0x00BD0004: (0xADBBC, 0xA0), 0x00BD0005: (0xADC5C, 0x40), 0x00BD0008: (0xAEFA0, 0x80)}


def _item(raw: bytes, ident: int) -> tuple[int, int]:
    """(file offset, size) of a Backup item, from the file's own directory (sizes below 0xff)."""
    assert raw[12:15] == b"BK4"
    groups, _props = struct.unpack_from("<II", raw, 0x10)
    count, first = struct.unpack_from("<HI", raw, 0x100 + 6 * (ident >> 16))
    assert (ident >> 16) < groups and (ident & 0xFFFF) < count, hex(ident)
    entry = ((0x100 + 6 * groups + 3) & ~3) + 6 * (first + (ident & 0xFFFF))
    assert raw[entry + 3] != 0xFF
    return int.from_bytes(raw[entry:entry + 3], "little"), raw[entry + 3]


def _bytes(raw: bytes, ident: int) -> bytes:
    offset, size = _item(raw, ident)
    return raw[offset:offset + size]


def _words(data: bytes) -> list[int]:
    return [v for v, in struct.iter_unpack("<I", data)]


def _replay(ctor: int, tables: int, core: int, service: bool = True) -> dict:
    """Construct the object and call the table function on a fresh VM."""
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP

    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, dmm = e2783._build_vm()
    rec = {"requests": [], "rets": [], "frees": [], "free_handler_runs": 0, "waits": set()}
    st = {"on": False, "busy": False, "receives": 0}
    rcv = dmm["dmm_uipc_RcvMsg"] & ~1

    def on_dmm_receive(u, *_):
        if st["busy"]:
            st["receives"] += 1
            if st["receives"] == 2:   # back at the top of its loop, waiting for the next message
                u.emu_stop()

    def on_wait(u, *_):
        if not st["on"] or st["busy"]:
            return
        rec["waits"].add(u.reg_read(UC_ARM_REG_LR) & ~1)
        if not service or (u.reg_read(UC_ARM_REG_LR) & ~1) != REPLY_RETURN:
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
    mu.hook_add(UC_HOOK_CODE, on_dmm_receive, begin=rcv, end=rcv)
    mu.hook_add(UC_HOOK_CODE, on_wait, begin=e2788.ORIL_RECEIVE, end=e2788.ORIL_RECEIVE)
    mu.hook_add(UC_HOOK_CODE, lambda u, *_: rec["requests"].append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1), 0x18))),
                begin=SEND, end=SEND)
    mu.hook_add(UC_HOOK_CODE, lambda u, *_: rec["rets"].append(u.reg_read(UC_ARM_REG_R0)), begin=AFTER_SEND, end=AFTER_SEND)
    mu.hook_add(UC_HOOK_CODE, lambda u, *_: rec["frees"].append(struct.unpack("<HH", bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1), 4)))),
                begin=FREE, end=FREE)
    handler = dmm["dmm_ctrl_FreeUnitHdlr"] & ~1
    mu.hook_add(UC_HOOK_CODE, lambda *_: rec.__setitem__("free_handler_runs", rec["free_handler_runs"] + 1), begin=handler, end=handler)
    mu.mem_write(OBJ, b"\0" * 0x1000)
    stub_hits.clear()
    call_fn(ctor | 1, OBJ, core)
    st["on"] = True
    ret = call_fn(tables | 1, OBJ)
    obj = bytes(mu.mem_read(OBJ, 0x430))
    n = struct.unpack_from("<I", obj, COUNT_AT)[0]
    areas = []
    for i in range(n):
        area = AREAS_AT + 0x6C * i
        areas.append((struct.unpack_from("<H", obj, area + 0x16)[0], struct.unpack_from("<2I", obj, area + 0x1C)))
    return {"ret": ret, "rc": struct.unpack_from("<I", obj, RC_AT)[0], "n": n, "areas": areas,
            "units": _words(obj[UNITS_AT:UNITS_AT + 4 * n]),
            "sizes": [struct.unpack_from("<I", obj, SIZES_AT + 8 * i)[0] for i in range(n)],
            **rec, "stub_hits": list(stub_hits)}


class TestShard(unittest.TestCase):
    def test_promoted_units(self) -> None:
        items = {int(x["unit"], 16): x for x in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}
        for unit in PROMOTED:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))
        for unit in SWAPPED_ONLY:   # this record does not prove them; E1600020 found 0x91531's owner in live QEMU
            self.assertNotIn(RECORD, items[unit]["evidence"], hex(unit))


class TestCodecDiagBackupTables(unittest.TestCase):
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
        cls.backups = {p.name: p.read_bytes() for p in sorted((root / "0110_backup/SYSASTRA-DSLR/DX2").glob("CX626*.bin"))}
        cls.dec = _replay(DEC_CTOR, DEC_TABLES, 0)
        cls.enc = _replay(ENC_CTOR, ENC_TABLES, CORE0)
        cls.enc1 = _replay(ENC_CTOR, ENC_TABLES, CORE1)
        cls.unserviced = _replay(DEC_CTOR, DEC_TABLES, 0, service=False)

    def test_code(self) -> None:
        for fn, (size, keys) in KEYS.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        for addr, want in LITERALS.items():
            insn = e2780._insns(self.img, addr, 4)[0]
            self.assertIn("[pc", insn.op_str, hex(addr))
            lit = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
            self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], want, hex(addr))

    def test_backup_tables(self) -> None:
        self.assertEqual(len(self.backups), 11)
        for name, raw in self.backups.items():
            for (units, sizes, share), rows, flags in ((DEC_ITEMS, DEC, DEC_SHARE), (ENC0_ITEMS, ENC, ENC_SHARE)):
                self.assertEqual(_words(_bytes(raw, units)), [r[0] for r in rows], name)
                self.assertEqual(_words(_bytes(raw, sizes)), [r[1] for r in rows], name)
                self.assertEqual(_bytes(raw, share), flags, name)

    def test_on_demand_loader_items(self) -> None:
        for name, raw in self.backups.items():
            for ident, where in ODL_ITEMS.items():
                self.assertEqual(_item(raw, ident), where, (name, hex(ident)))

    def test_requests_and_grants(self) -> None:
        for run, rows, flags in ((self.dec, DEC, DEC_SHARE), (self.enc, ENC, ENC_SHARE)):
            self.assertEqual((run["ret"], run["rc"], run["n"]), (0, 0, len(rows)))
            self.assertEqual(run["units"], [r[0] for r in rows])
            self.assertEqual(run["sizes"], [r[1] for r in rows])
            self.assertEqual(run["requests"], [struct.pack("<HHIIIIHH", 1, 0, r[0], 0, 100000, 0, 0x1111, 1) for r in rows])
            self.assertEqual(run["rets"], [0] * len(rows))
            self.assertEqual([a[1] for a in run["areas"]], [r[2] for r in rows])
            handles = [a[0] for a in run["areas"]]
            self.assertEqual(handles, list(range(0x0406, 0x0406 + len(rows))))
            for unit, need, (_pa, size) in rows:
                self.assertGreaterEqual(size, need, hex(unit))
            freed = [(4, handle) for handle, flag in zip(handles, flags) if flag]   # opcode 4 = FreeUnit (E0148)
            self.assertEqual((run["frees"], run["free_handler_runs"]), (freed, len(freed)))
            self.assertEqual(run["waits"], {REPLY_RETURN})
            self.assertEqual(run["stub_hits"], [])

    def test_held_grants_do_not_overlap(self) -> None:
        for rows, flags in ((DEC, DEC_SHARE), (ENC, ENC_SHARE)):
            spans = sorted((pa, pa + size) for (_u, _n, (pa, size)), flag in zip(rows, flags) if not flag)
            for (_a, end), (start, _b) in zip(spans, spans[1:]):
                self.assertLessEqual(end, start)

    def test_contract_is_needed(self) -> None:
        run = self.unserviced
        self.assertEqual((run["ret"], run["rc"]), (3, 3))
        self.assertEqual([a[1] for a in run["areas"]], [(0, 0)] * 7)

    def test_second_encoder_requests_sizes(self) -> None:
        """For core 0x5720f9 the code uses the size table as units, so dmm.ko refuses every request."""
        raw = self.backups["CX62600_UC2.bin"]
        units, sizes, _share = ENC1_ITEMS
        run = self.enc1
        self.assertEqual(run["units"], _words(_bytes(raw, sizes)))
        self.assertEqual(run["sizes"], _words(_bytes(raw, units)))
        self.assertLessEqual(SWAPPED_ONLY, set(run["sizes"]))
        self.assertFalse(SWAPPED_ONLY & {struct.unpack_from("<I", r, 4)[0] for r in run["requests"]})
        self.assertEqual(run["rc"], 3)
        self.assertEqual([a[1] for a in run["areas"]], [(0, 0)] * 8)


if __name__ == "__main__":
    unittest.main()
