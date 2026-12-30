"""E1600013: six D2B units whose owner the earlier call-site scans missed.

The E1600011 audit left 167 units with no proven ILCE-6400 owner. The earlier scans read the
unit from an immediate or literal written to the argument register just before the call. These
six reach DMM another way:

* ``0x273`` (av-cam): one arm of an IT block (``0x2de`` / ``0x273``) before ``0x63a7d834``.
* ``0x2c5`` / ``0x3de`` (av-cam): chosen by an IT block into ``r8``, passed to ``0x637038a0``.
* ``0x206`` (av-cam): ``0x63618d6c`` writes the whole request on its own stack.
* ``0x1dc`` (libObj.so): passed inside a small struct to ``0x2aea40``, then ``0x2ac198``.
* ``0x3a2`` (libmpr.so): passed to ``0x719174``, a builder no earlier record lists.

libmpr ``0x712eec`` also requests every unit in ``0x1e7..0x201``, but it is a console memory
test. ``test_console_sweep_is_not_an_owner`` records why those units are not promoted.

Replays send each owner's field values from av-cam to the original ``dmm.ko`` (E2800's
message-equivalent send). libObj's and libmpr's own code is read, not executed.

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
from tests import test_idtdmm_d2b_avcam_sync_allocnew_more_grants as e2795
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800
from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799

D2B = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
QUEUE_DMM = 0x0061003C
RECORD = "E1600013"

# (function, size, [(address, mnemonic, op_str)]); None checks that the literal load gives QUEUE_DMM
AVCAM = {
    "0x273 at 0x63a84fac": (0x63A84F7C, 0x40, [
        (0x63A84F94, "cmp.w", "r3, #0x400"), (0x63A84F98, "ite", "hi"), (0x63A84F9A, "movwhi", "r8, #0x2de"),
        (0x63A84F9E, "movwls", "r8, #0x273"), (0x63A84FA4, "mov", "r0, r8"), (0x63A84FA6, "movs", "r1, #0"),
        (0x63A84FAC, "bl", "#0x63a7d834")]),
    "0x273 at 0x63a8525a": (0x63A85114, 0x150, [
        (0x63A85222, "cmp.w", "r3, #0x400"), (0x63A85232, "it", "hi"), (0x63A85234, "movwhi", "r0, #0x2de"),
        (0x63A8523C, "it", "ls"), (0x63A8523E, "movwls", "r0, #0x273"), (0x63A85246, "movs", "r1, #0"),
        (0x63A8525A, "bl", "#0x63a7d834")]),
    "0x2c5 / 0x3de": (0x63723A6E, 0xCC, [
        (0x63723A80, "movw", "r8, #0x2c5"), (0x63723A84, "movw", "r3, #0x3de"), (0x63723A8C, "cmp", "r0, #2"),
        (0x63723A90, "it", "eq"), (0x63723A92, "moveq", "r8, r3"), (0x63723ABA, "mov", "r0, r8"),
        (0x63723ABC, "movs", "r1, #0"), (0x63723AC0, "movs", "r3, #0x10"), (0x63723AC2, "bl", "#0x637038a0"),
        (0x63723B2E, "blo", "#0x63723aba")]),
    "0x206": (0x63618D6C, 0x92, [
        (0x63618D74, "movs", "r7, #0x18"), (0x63618D76, "movs", "r3, #1"), (0x63618D78, "ldr", None),
        (0x63618D7A, "add", "r2, sp, #0x290"), (0x63618D7C, "strh.w", "r3, [sp, #0x290]"),
        (0x63618D80, "movw", "r3, #0x206"), (0x63618D84, "str", "r3, [sp, #0x294]"),
        (0x63618D86, "mov.w", "r3, #-1"), (0x63618D8A, "str", "r3, [sp, #0x29c]"), (0x63618D8C, "movs", "r3, #1"),
        (0x63618D8E, "strh.w", "r3, [sp, #0x2a6]"), (0x63618D92, "add", "r3, sp, #0x278"),
        (0x63618D94, "str", "r3, [sp]"), (0x63618D98, "movs", "r6, #0"), (0x63618D9C, "str", "r6, [sp, #0x298]"),
        (0x63618D9E, "strh.w", "r6, [sp, #0x2a4]"), (0x63618DA4, "bl", "#0x63618cd0"),
        # the reply at sp+0x278: its extent size (+0x14) must equal 0x240
        (0x63618DF2, "ldr", "r6, [sp, #0x28c]"), (0x63618DFA, "cmp.w", "r6, #0x240")]),
}
LIBS = {
    "libObj.so": [
        # caller: struct {unit; handle halfword; done byte at +6}
        (0x2AEB3C, 0x16, [(0x2AEB40, "movs", "r3, #0"), (0x2AEB44, "strb", "r3, [r1, #6]"),
                          (0x2AEB46, "mov.w", "r3, #0x1dc"), (0x2AEB4A, "str", "r3, [r1]"),
                          (0x2AEB4E, "bl", "#0x2aea40")]),
        (0x2AEA40, 0x34, [(0x2AEA44, "mov", "r4, r1"), (0x2AEA48, "ldrb", "r1, [r1, #6]"),
                          (0x2AEA4A, "cbz", "r1, #0x2aea5a"), (0x2AEA5A, "mov", "r2, r1"),
                          (0x2AEA5C, "ldr", "r0, [r4]"), (0x2AEA5E, "mov", "r3, r7"),
                          (0x2AEA60, "bl", "#0x2ac198"), (0x2AEA68, "ldrh", "r3, [r7, #4]"),
                          (0x2AEA6C, "strh", "r3, [r4, #4]")]),
        # builder(unit, mode, field_0xc, out)
        (0x2AC198, 0x9E, [(0x2AC1A2, "mov", "r8, r2"), (0x2AC1A6, "mov", "r6, r1"), (0x2AC1B0, "mov", "r5, r0"),
                          (0x2AC1DE, "ldr", None), (0x2AC1EA, "mov", "sl, r0"), (0x2AC1EC, "cbz", "r0, #0x2ac208"),
                          (0x2AC212, "movs", "r3, #1"), (0x2AC214, "ldr", None), (0x2AC218, "str.w", "r8, [r4, #0xc]"),
                          (0x2AC220, "strh", "r3, [r4]"), (0x2AC224, "str", "r5, [r4, #4]"),
                          (0x2AC226, "str.w", "sl, [r4, #8]"), (0x2AC22E, "strh", "r6, [r4, #0x16]"),
                          (0x2AC230, "strh", "r2, [r4, #0x14]"), (0x2AC232, "blx", "osal_snd_sync_msg")]),
    ],
    "libmpr.so": [
        (0x71972E, 0x20, [(0x719736, "cmp", "r2, r3"), (0x719738, "bne", "#0x7197b8"),
                          (0x71973E, "mov.w", "r1, #-1"), (0x719746, "movw", "r0, #0x3a2"),
                          (0x71974A, "bl", "#0x719174")]),
        (0x719174, 0x38, [(0x71917A, "mov", "r5, r1"), (0x71917E, "mov", "r6, r0"), (0x719192, "movs", "r1, #1"),
                          (0x719194, "mov", "r0, r7"), (0x719198, "movs", "r3, #0"), (0x71919A, "strh", "r1, [r7]"),
                          (0x71919C, "str", "r3, [r7, #8]"), (0x71919E, "strh", "r3, [r7, #0x14]"),
                          (0x7191A0, "movs", "r3, #0x11"), (0x7191A2, "str", "r6, [r7, #4]"),
                          (0x7191A4, "str", "r5, [r7, #0xc]"), (0x7191A6, "strh", "r3, [r7, #0x16]"),
                          (0x7191A8, "bl", "#0x718db0")]),
        (0x718DB0, 0x4A, [(0x718DB8, "mov", "r4, r0"), (0x718DD4, "ldr", None), (0x718DD8, "movs", "r2, #0x18"),
                          (0x718DDC, "blx", "osal_valloc_msg_wait"), (0x718DF0, "mov", "r1, r4"),
                          (0x718DF2, "movs", "r2, #0x18"), (0x718DF4, "ldr", "r0, [r7]")]),
        (0x718E82, 0xE, [(0x718E82, "ldm.w", "r7, {r1, r3}"), (0x718E86, "ldr", None),
                         (0x718E8C, "blx", "osal_snd_msg")]),
    ],
}
# The console test: r4 runs from 0x1e7 while it differs from 0x202, and requests each unit.
SWEEP = [(0x712EEC, 0x10A, [(0x712EF0, "movw", "r4, #0x1e7"), (0x712F0C, "mov", "r0, r4"),
                            (0x712F14, "bl", "#0x716538"), (0x712FD6, "ldrh", "r0, [r7, #0xe]"),
                            (0x712FD8, "bl", "#0x7164ec"), (0x712FE2, "adds", "r4, #1"),
                            (0x712FE4, "movw", "r3, #0x202"), (0x712FE8, "cmp", "r4, r3"),
                            (0x712FEA, "bne", "#0x712ef6")])]
SWEEP_AUDITED = range(0x1E7, 0x200)

# unit -> (message fields that differ from av-cam's 0x63a7d834 message, grant (PA, size))
MODE1 = {0x273: ({}, (0x14000000, 0x1A9000)), 0x206: ({}, (0x10B1B900, 0x240)),
         0x3A2: ({0x16: ("<H", 0x11)}, (0x16E0D000, 0x1000))}
REG = {0x2C5: (0x1857AE00, 0x96000), 0x3DE: (0xFE138700, 0x96000)}   # through 0x637038a0, r3 = 0x10
MODE0 = {0x1DC: ({0xC: ("<I", 0), 0x14: ("<H", 1), 0x16: ("<H", 0)}, (0x10A42000, 0xE220))}
OWNERS = {**{u: "av-cam" for u in (0x273, 0x2C5, 0x3DE, 0x206)}, 0x1DC: "libObj.so", 0x3A2: "libmpr.so"}


def _register_send(unit: int) -> dict:
    (mu, call_fn, _f, stub_hits, _s, _r), _rev, _dmm = e2783._build_vm()
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x40)
    stub_hits.clear()
    ret = call_fn(e2795.C | 1, unit, 0, out, 0x10)
    got, _handle, n, _pad, pa, size = struct.unpack_from("<IHHIII", bytes(mu.mem_read(out, 0x14)))
    return {"ret": ret, "unit": got, "n": n, "extent": (pa, size), "stub_hits": list(stub_hits)}


def _mode0_send_and_open(unit: int, patches: dict) -> dict:
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R1

    (mu, call_fn, _f, stub_hits, _s, _r), _rev, _dmm = e2783._build_vm()
    sent = []

    def at_send(u, *_):
        if not sent:
            sent.append(u.reg_read(UC_ARM_REG_R1))
            for offset, (fmt, value) in patches.items():
                u.mem_write(sent[0] + offset, struct.pack(fmt, value))

    mu.hook_add(UC_HOOK_CODE, at_send, begin=e2800.SEND, end=e2800.SEND)
    out, opened = s2d.SCRATCH + 0x1E000, s2d.SCRATCH + 0x1C000
    mu.mem_write(out, b"\0" * 0x40)
    mu.mem_write(opened, b"\0" * 0x40)
    stub_hits.clear()
    ret = call_fn(e2800.A | 1, unit, 0, out)
    reply = bytes(mu.mem_read(sent[0], 0x18))
    handle = struct.unpack_from("<H", reply, 4)[0]
    open_ret = call_fn(e2795.OPEN | 1, handle, 0, 0xFFFFFFFF, opened, stack4=5)
    raw = bytes(mu.mem_read(opened, 0x18))
    return {"ret": ret, "status": struct.unpack_from("<2H", reply, 0), "unit": struct.unpack_from("<I", reply, 0xC)[0],
            "n": struct.unpack_from("<H", reply, 8)[0], "open_ret": open_ret,
            "open": (struct.unpack_from("<H", raw, 0)[0], struct.unpack_from("<H", raw, 8)[0],
                     struct.unpack_from("<2I", raw, 0x10)), "stub_hits": list(stub_hits)}


class TestIdtdmmD2bRegisterAndStructUnitOwnerGrants(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not s2d.HAVE_RUNTIME:
            raise unittest.SkipTest("Unicorn / pyelftools not installed")
        try:
            import capstone  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Capstone not installed") from None
        if s2d._find_extracted_tar_root() is None:
            raise unittest.SkipTest("Local extracted ILCE-6400 2.00 firmware not present")
        cls.img = (s2d._find_extracted_tar_root() / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin").read_bytes()
        cls.libs = {lib: e2799._info(lib) for lib in LIBS}

    def _literal(self, raw: bytes, base: int, addr: int, op_str: str) -> int:
        lit = ((addr + 4) & ~3) + int(op_str.split("#")[1].rstrip("]"), 16)
        return struct.unpack_from("<I", raw, lit - base)[0]

    def _check_lib(self, lib: str, blocks) -> None:
        info = self.libs[lib]
        for start, size, keys in blocks:
            found = e2799._thumb(info, start, size)
            for addr, mnemonic, op_str in keys:
                got_m, got_o = found[addr]
                key = (lib, hex(addr))
                self.assertEqual(got_m, mnemonic, key)
                if op_str is None:
                    self.assertEqual(self._literal(info["raw"], info["base"], addr, got_o), QUEUE_DMM, key)
                elif op_str.startswith("osal_"):
                    self.assertEqual(info["plt"][int(got_o.split("#")[1], 16)], op_str, key)
                else:
                    self.assertEqual(got_o, op_str, key)

    def test_avcam_owners(self):
        for name, (fn, size, keys) in AVCAM.items():
            by_addr = {i.address: i for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                insn = by_addr[addr]
                self.assertEqual(insn.mnemonic, mnemonic, (name, hex(addr)))
                if op_str is None:
                    self.assertEqual(self._literal(self.img, s2d.ORIL_BASE, addr, insn.op_str), QUEUE_DMM, name)
                else:
                    self.assertEqual(insn.op_str, op_str, (name, hex(addr)))

    def test_selected_unit_reaches_the_call(self):
        # 0x273: nothing rewrites r0/r1 between the selection and either call, and no branch lands in between.
        for fn, size, lo, site, regs, setters in (
                (0x63A84F7C, 0x40, 0x63A84F98, 0x63A84FAC, ("r0", "r1", "r8"), {0x63A84F9E, 0x63A84FA4, 0x63A84FA6}),
                (0x63A85114, 0x150, 0x63A85232, 0x63A8525A, ("r0", "r1"), {0x63A8523E, 0x63A85246})):
            insns = e2780._insns(self.img, fn, size)
            self.assertEqual(e2780._entries(insns, lo, site), set(), hex(site))
            self.assertEqual(e2785._unexpected_writers(insns, lo, site, regs, setters), [], hex(site))
        # 0x2c5 / 0x3de: r8 has exactly two writers in the whole function, both before the loop.
        writers = [i.address for i in e2780._insns(self.img, 0x63723A6E, 0xCC)
                   if i.mnemonic not in e2785.NON_WRITERS and not i.mnemonic.startswith("str")
                   and i.op_str.split(",")[0].strip() == "r8"]
        self.assertEqual(writers, [0x63723A80, 0x63723A92])

    def test_library_owners(self):
        for lib, blocks in LIBS.items():
            self._check_lib(lib, blocks)

    def test_console_sweep_is_not_an_owner(self):
        self._check_lib("libmpr.so", SWEEP)
        info = self.libs["libmpr.so"]
        # Its only reference is one data word (the console command table); no direct call targets it.
        self.assertEqual(info["raw"].count(struct.pack("<I", 0x712EED)), 1)
        items = {int(x["unit"], 16): x for x in json.loads(D2B.read_text(encoding="utf-8"))["items"]}
        for unit in SWEEP_AUDITED:
            self.assertNotIn(RECORD, items[unit]["evidence"], hex(unit))

    def test_mode_1_grants(self):
        for unit, (patches, extent) in MODE1.items():
            run = e2800._send(unit, patches)
            self.assertEqual((run["ret"], run["status"], run["unit"], run["extents"]), (0, 0x8001, unit, [extent]), hex(unit))
            self.assertEqual(run["stub_hits"], [], hex(unit))
        for unit, extent in REG.items():
            run = _register_send(unit)
            self.assertEqual((run["ret"], run["unit"], run["n"], run["extent"]), (0, unit, 1, extent), hex(unit))
            self.assertEqual(run["stub_hits"], [], hex(unit))

    def test_mode_0_grant_is_placed_at_open(self):
        for unit, (patches, extent) in MODE0.items():
            run = _mode0_send_and_open(unit, patches)
            self.assertEqual((run["ret"], run["status"], run["unit"], run["n"]), (0, (0x8001, 0), unit, 0), hex(unit))
            self.assertEqual((run["open_ret"], run["open"]), (0, (0x8005, 1, extent)), hex(unit))
            self.assertEqual(run["stub_hits"], [], hex(unit))

    def test_shard_items(self):
        items = {int(x["unit"], 16): x for x in json.loads(D2B.read_text(encoding="utf-8"))["items"]}
        for unit, owner in OWNERS.items():
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))
            self.assertIn(f"{RECORD}: owner {owner}", items[unit]["note"], hex(unit))


if __name__ == "__main__":
    unittest.main()
