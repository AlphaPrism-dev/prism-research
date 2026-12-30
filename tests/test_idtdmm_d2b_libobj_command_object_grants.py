"""E1600014: three D2B units that libObj.so requests through command objects.

E1600013 left four libObj.so leads. libObj's sequences do not call DMM directly: they ask a
factory for a command object by selector number, then call its virtual ``Exec`` with a message.
This test follows that path for three units:

* ``0x50b5f`` (``0x168ae4``) and ``0x50d73`` (``0x17b7c6``, ``0x14032a``): ``ObjMsg(0x3900, 1)`` with the unit
  in parameter ``0x1001``, sent to selector 2. Its ``Exec`` is ``0x1950ac``.
* ``0x210b78`` (``0x2223ba``): a 0x18-byte block in parameter ``0xe001``, sent to selector ``0x2d``.
  Its ``Exec`` is ``0x2543c0``.

Both ``Exec`` functions post a 0x18-byte opcode 1 message to DMM's queue ``0x0061003c``. The fourth
lead, ``0x1dd``, is only a label on a handle that arrives in a message; it is not promoted.

libObj's code is read, not executed. The replays send the same field values from av-cam to the
original ``dmm.ko`` (E2800's message-equivalent send).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import io
import json
import struct
import unittest
from pathlib import Path

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800
from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799

D2B = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
RECORD = "E1600014"
QUEUE_DMM = 0x0061003C
MSG = "_ZN3MWF6ObjMsgC1Ejj"
U32 = "_ZN3MWF17ParamStd_TemplateIjLNS_5Param4TypeE8EEC1Ej"
U16 = "_ZN3MWF17ParamStd_TemplateItLNS_5Param4TypeE6EEC1Et"
ADD = "_ZN3MWF6ObjMsg8AddParamEjRKNS_5ParamE"
ADD_P = "_ZN3MWF6ObjMsg8AddParamEjPKNS_5ParamE"
STRUCT = "_ZN3MWF6StructC1EPKvii"
GET_VALUE = "_ZNK3MWF6Struct8GetValueEv"
CONVERT = "_ZN11ObjAvbbcCmn13ConvertCmdMidEtt"
SEND = "_ZN11ObjAvbbcCmn10OsalSndMsgEjPKhj"
REGISTER = "_ZN15SequenceManager20RegistExecCmdFactoryEP15IExecCmdFactory"
NEW = "_Znwj"

# (start, size, [(address, mnemonic, operands)]). Operands: an int is a PC-relative literal's value,
# a name in the import table is a blx through the PLT.
SELECT_2 = lambda a, seq: [(a, "ldr", f"r0, [{seq}, #8]"), (a + 2, "movs", "r1, #2"),  # noqa: E731
                           (a + 4, "ldr", "r3, [r0]"), (a + 6, "ldr", "r3, [r3, #8]"), (a + 8, "blx", "r3")]
REQUESTS = {
    0x50B5F: [(0x168AE4, 0x11C, SELECT_2(0x168AE4, "r4") + [
        (0x168AEE, "mov", "r5, r0"), (0x168B32, "mov.w", "r1, #0x3900"), (0x168B3A, "movs", "r2, #1"),
        (0x168B3C, "blx", MSG), (0x168B66, "ldr", 0x50B5F), (0x168B68, "blx", U32),
        (0x168B70, "movw", "r1, #0x1001"), (0x168B78, "blx", ADD), (0x168B88, "movs", "r1, #0"),
        (0x168B8A, "blx", U32), (0x168B92, "movw", "r1, #0x1002"), (0x168BAA, "mov.w", "r1, #-1"),
        (0x168BAE, "blx", U32), (0x168BB6, "movw", "r1, #0x1003"), (0x168BCE, "movs", "r1, #1"),
        (0x168BD0, "blx", U16), (0x168BD8, "movw", "r1, #0x1004"), (0x168BE0, "blx", ADD),
        (0x168BEC, "ldr", "r3, [r5]"), (0x168BEE, "mov", "r0, r5"), (0x168BF6, "add.w", "r2, r7, #0x23c"),
        (0x168BFA, "ldr", "r6, [r3, #8]"), (0x168BFE, "blx", "r6")])],
    0x50D73: [(0x17B7C6, 0xDA, SELECT_2(0x17B7C6, "r5") + [
        (0x17B7D0, "mov", "r4, r0"), (0x17B7D6, "mov.w", "r1, #0x3900"), (0x17B7DE, "movs", "r2, #1"),
        (0x17B7E0, "blx", MSG), (0x17B80A, "ldr", 0x50D73), (0x17B80C, "blx", U32),
        (0x17B814, "movw", "r1, #0x1001"), (0x17B81C, "blx", ADD), (0x17B82C, "movs", "r1, #0"),
        (0x17B836, "movw", "r1, #0x1002"), (0x17B85A, "movw", "r1, #0x1003"), (0x17B870, "movs", "r1, #1"),
        (0x17B87A, "movw", "r1, #0x1004"), (0x17B88A, "ldr", "r3, [r4]"), (0x17B88C, "mov", "r0, r4"),
        (0x17B894, "add.w", "r2, r7, #0x28"), (0x17B898, "ldr", "r6, [r3, #8]"), (0x17B89C, "blx", "r6")]),
        (0x140298, 0xB2, [
        (0x140298, "mov.w", "r1, #0x3900"), (0x1402A0, "movs", "r2, #1"), (0x1402A2, "blx", MSG),
        (0x1402AA, "ldr", 0x50D73), (0x1402AC, "blx", U32), (0x1402B4, "movw", "r1, #0x1001"),
        (0x1402CC, "movs", "r1, #0"), (0x1402D6, "movw", "r1, #0x1002"), (0x1402EE, "mov.w", "r1, #-1"),
        (0x1402FA, "movw", "r1, #0x1003"), (0x140310, "movs", "r1, #1"), (0x14031A, "movw", "r1, #0x1004"),
        (0x140338, "ldr", "r3, [r0]"), (0x14033E, "add.w", "r2, r7, #0x20"), (0x140342, "ldr", "r6, [r3, #8]"),
        (0x140348, "blx", "r6")] + SELECT_2(0x14032A, "r4"))],
    # Runs when the unit of the previous request, kept at seq+0x70, was 0xe0b00.
    0x210B78: [(0x22235A, 0xE, [(0x22235A, "ldr", "r2, [r4, #0x70]"), (0x22235C, "ldr", 0xE0B00),
                                (0x22235E, "cmp", "r2, r3"), (0x222360, "bne.w", "#0x22250a"),
                                (0x222364, "b", "#0x2223ae")]),
               (0x2223AE, 0x72, [
        (0x2223B0, "movs", "r2, #0x18"), (0x2223B2, "add.w", "r0, r7, #0x84"), (0x2223BA, "ldr", 0x210B78),
        (0x2223C0, "movs", "r2, #0x18"), (0x2223C6, "str.w", "r3, [r7, #0x88]"), (0x2223CA, "mov.w", "r3, #-1"),
        (0x2223CE, "str.w", "r3, [r7, #0x90]"), (0x2223D2, "movs", "r3, #1"),
        (0x2223D4, "strh.w", "r3, [r7, #0x9a]"), (0x2223DA, "blx", STRUCT), (0x2223E6, "blx", MSG),
        (0x2223EE, "movw", "r1, #0xe001"), (0x2223F6, "blx", ADD_P), (0x2223FA, "ldr", 0x210B78),
        (0x2223FC, "movs", "r1, #0x2d"), (0x2223FE, "ldr", "r0, [r4, #8]"), (0x222400, "str", "r3, [r4, #0x70]"),
        (0x222404, "ldr", "r3, [r3, #8]"), (0x222406, "blx", "r3"), (0x222408, "mov", "r5, r0"),
        (0x22240E, "ldr", "r3, [r0]"), (0x222416, "add.w", "r2, r7, #0x108"), (0x22241A, "ldr", "r6, [r3, #8]"),
        (0x22241E, "blx", "r6")])],
}
# selector -> its path from the registered factory's create function to the class's Exec
#   (field, code): the module stores the factory object at +field and registers that object
#   dispatch: (create, subtracted base, tbh table, case address)
CHAINS = {
    2: {"factory": [(0xE2F86C, 0x12, [(0xE2F86E, "blx", NEW), (0xE2F874, "mov", "r4, r0"),
                                      (0xE2F876, "bl", "#0xe2ae84"), (0xE2F87A, "str.w", "r4, [r5, #0xa8]")]),
                    (0xE2B838, 0x22, [(0xE2B838, "ldr.w", "r2, [r0, #0xa8]"), (0xE2B854, "mov", "r1, r2"),
                                      (0xE2B856, "blx", REGISTER)])],
        "factory_class": ((0xE2AE88, 0xE2AE92, 0xE2AE94), 0xE2AB48),
        "dispatch": (0xE2AB4C, 0xE2AB5C, 0xE2AC64),
        "blocks": [(0xE2AC64, 0x14, [(0xE2AC68, "bl", "#0x19b540"), (0xE2AC70, "mov", "r1, r4"),
                                     (0xE2AC72, "bl", "#0x19b4d8")]),
                   (0x19B4D8, 0x20, [(0x19B4D8, "cmp", "r1, #2"), (0x19B4E2, "beq", "#0x19b4ea"),
                                     (0x19B4EC, "blx", NEW), (0x19B4F2, "bl", "#0x19531c")])],
        "command_class": ((0x195320, 0x195328, 0x19532A), 0x1950AC)},
    0x2D: {"factory": [(0x1D8FB6, 0x10, [(0x1D8FB8, "blx", NEW), (0x1D8FBC, "mov", "r5, r0"),
                                         (0x1D8FBE, "bl", "#0x1e1fac"), (0x1D8FC2, "str.w", "r5, [r4, #0x16c]")]),
                       (0x1D4E60, 0x44, [(0x1D4E66, "ldr.w", "r4, [r0, #0x16c]"), (0x1D4E9C, "mov", "r1, r4"),
                                         (0x1D4E9E, "blx", REGISTER)])],
           "factory_class": ((0x1E1FB0, 0x1E1FB8, 0x1E1FBA), 0x1E1BD0),
           "dispatch": (0x1E1BD4, 0x1E1BE4, 0x1E1D42),
           "blocks": [(0x1E1D42, 0x14, [(0x1E1D46, "bl", "#0x25805c"), (0x1E1D4E, "mov", "r1, r4"),
                                        (0x1E1D50, "bl", "#0x257ec4")]),
                      (0x257EC4, 0x1E, [(0x257EC4, "cmp", "r1, #0x35"), (0x257ECE, "beq", "#0x257f86"),
                                        (0x257ED0, "bgt", "#0x257ef2"), (0x257ED2, "cmp", "r1, #0x31"),
                                        (0x257ED4, "beq", "#0x257f4e"), (0x257ED6, "bgt", "#0x257eea"),
                                        (0x257ED8, "cmp", "r1, #0x2f"), (0x257EDA, "beq", "#0x257f32"),
                                        (0x257EDC, "bgt", "#0x257f40"), (0x257EDE, "cmp", "r1, #0x2d"),
                                        (0x257EE0, "beq", "#0x257f16")]),
                      (0x257F16, 0xC, [(0x257F18, "blx", NEW), (0x257F1E, "bl", "#0x2546a4")])],
           "command_class": ((0x2546A8, 0x2546B0, 0x2546B2), 0x2543C0)},
}
# Exec: message object in r2; the DMM message is at r7 (selector 2) or r7+4 (selector 0x2d).
EXECS = [
    (0x1950AC, 0x2A, [(0x1950B2, "mov", "r6, r2")]),
    (0x195116, 0x70, [
        (0x195118, "movs", "r2, #0x18"), (0x19511A, "mov", "r0, r7"),
        (0x195122, "blx", "_ZNK3MWF6ObjMsg12GetMessageIdEv"), (0x195128, "strh", "r0, [r7]"),
        (0x19512A, "cmp", "r0, #1"), (0x19513C, "movs", "r1, #0"), (0x19513E, "strh", "r1, [r7, #2]"),
        (0x195142, "movw", "r1, #0x1001"), (0x195146, "adds", "r2, r7, #4"), (0x195148, "bl", "#0xe31b24"),
        (0x19514E, "movw", "r1, #0x1002"), (0x195152, "add.w", "r2, r7, #8"), (0x195156, "bl", "#0xe31b24"),
        (0x19515C, "movw", "r1, #0x1003"), (0x195160, "add.w", "r2, r7, #0xc"), (0x195164, "bl", "#0xe31b24"),
        (0x19516A, "movw", "r1, #0x1004"), (0x19516E, "add.w", "r2, r7, #0x16"), (0x195172, "bl", "#0xe3197c"),
        (0x195176, "ldrh", "r6, [r7]"), (0x195178, "subs", "r3, r6, #1"), (0x195180, "tbb", "[pc, r3]")]),
    (0x1952B6, 0x16, [(0x1952C0, "ldr", QUEUE_DMM), (0x1952C2, "mov", "r2, r7"), (0x1952C4, "movs", "r3, #0x18"),
                      (0x1952C6, "blx", SEND)]),
    (0x2543C0, 0x10, [(0x2543CA, "mov", "r8, r2")]),
    (0x2544DE, 0x18, [(0x2544E2, "mov", "r0, r8"), (0x2544E6, "movw", "r1, #0xe001"),
                      (0x2544EE, "bl", "#0x1d2d8c")]),
    (0x254566, 0x3E, [
        (0x254568, "blx", GET_VALUE), (0x25456C, "movs", "r2, #0x18"), (0x254570, "mov", "r6, r0"),
        (0x254572, "adds", "r0, r7, #4"), (0x254578, "movs", "r1, #4"), (0x25457A, "movw", "r2, #0x401"),
        (0x254580, "blx", CONVERT), (0x254584, "ldr", "r3, [r6, #0xc]"), (0x254586, "ldr.w", "sl, [r6, #4]"),
        (0x25458A, "ldr.w", "sb, [r6, #8]"), (0x25458E, "str", "r3, [r7, #0x10]"),
        (0x254590, "ldrh", "r3, [r6, #0x14]"), (0x254592, "ldrh", "r6, [r6, #0x16]"),
        (0x254594, "str.w", "sl, [r7, #8]"), (0x254598, "str.w", "sb, [r7, #0xc]"),
        (0x25459C, "strh", "r3, [r7, #0x18]"), (0x25459E, "strh", "r6, [r7, #0x1a]"),
        (0x2545A2, "strh", "r0, [r7, #4]")]),
    (0x2545FA, 0xC, [(0x2545FA, "adds", "r2, r7, #4"), (0x2545FC, "movs", "r3, #0x18"),
                     (0x254600, "ldr", QUEUE_DMM), (0x254602, "blx", SEND)]),
]
# libObj reads the grant out of the reply and records it under the same unit number.
REPLIES = [
    (0x17B9B0, 0x46, [(0x17B9B2, "blx", GET_VALUE), (0x17B9B6, "ldrh", "r6, [r0, #2]"),
                      (0x17B9B8, "ldrh", "r5, [r0, #4]"), (0x17B9BA, "ldr.w", "r8, [r0, #0x10]"),
                      (0x17B9BE, "ldr.w", "sb, [r0, #0x14]"), (0x17B9E8, "ldr", 0x50D73),
                      (0x17B9EA, "strh", "r5, [r4]"), (0x17B9F0, "str", "r3, [r4, #4]")]),
    (0x168CFC, 0x40, [(0x168D0E, "bl", "#0x197a04"), (0x168D26, "ldrh.w", "r3, [r7, #0x4e]"),
                      (0x168D30, "strh", "r3, [r7]"), (0x168D32, "ldr", 0x50B5F), (0x168D34, "str", "r3, [r7, #4]")]),
]
# 0x1dd: libObj only writes it beside a handle taken from an incoming message (r4 = its struct).
LABEL_1DD = [(0x255918, 0xC, [(0x25591A, "blx", GET_VALUE), (0x255922, "mov", "r4, r0")]),
             (0x255C5A, 0x12, [(0x255C5C, "movw", "r1, #0x1dd"), (0x255C66, "ldrh", "r1, [r4, #2]"),
                               (0x255C60, "blx", "_ZN35C_DataflowInfra_Entry_ImageSizeInfo16SetData_UnitTypeEj")])]
GRANTS = {0x50B5F: (0x1A000000, 0x2BF4000), 0x50D73: (0x17B80000, 0x80000), 0x210B78: (0x16244F00, 0x96000)}


class _Elf:
    """Word reads and relocations by virtual address (GOT and vtables sit in the second PT_LOAD)."""

    def __init__(self, raw: bytes):
        from elftools.elf.elffile import ELFFile

        self.raw, self.elf = raw, ELFFile(io.BytesIO(raw))
        self.loads = [s.header for s in self.elf.iter_segments() if s["p_type"] == "PT_LOAD"]
        self.rel = {r["r_offset"]: (r["r_info_type"], r["r_info_sym"])
                    for r in self.elf.get_section_by_name(".rel.dyn").iter_relocations()}

    def read(self, fmt: str, va: int):
        seg = next(s for s in self.loads if s.p_vaddr <= va < s.p_vaddr + s.p_filesz)
        return struct.unpack_from(fmt, self.raw, va - seg.p_vaddr + seg.p_offset)

    def literal(self, addr: int, op_str: str) -> int:
        return self.read("<I", ((addr + 4) & ~3) + int(op_str.split("#")[1].rstrip("]"), 16))[0]


class TestIdtdmmD2bLibObjCommandObjectGrants(unittest.TestCase):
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
        cls.info = e2799._info("libObj.so")
        cls.elf = _Elf(cls.info["raw"])

    def _check(self, blocks) -> None:
        for start, size, keys in blocks:
            found = e2799._thumb(self.info, start, size)
            for addr, mnemonic, want in keys:
                got_m, got_o = found[addr]
                self.assertEqual(got_m, mnemonic, hex(addr))
                if isinstance(want, int):
                    self.assertEqual(self.elf.literal(addr, got_o), want, hex(addr))
                elif want.startswith("_Z"):
                    self.assertEqual(self.info["plt"][int(got_o.split("#")[1], 16)], want, hex(addr))
                else:
                    self.assertEqual(got_o, want, hex(addr))

    def _class_method(self, loads: tuple[int, int, int]) -> int:
        """Third virtual function of the class whose constructor sets its vtable through the GOT."""
        ldr_got, ldr_slot, add_pc = loads
        found = e2799._thumb(self.info, ldr_got, add_pc + 0x10 - ldr_got)
        self.assertRegex(found[add_pc][1], r", pc$", hex(add_pc))
        slot = self.elf.literal(ldr_got, found[ldr_got][1]) + add_pc + 4 + self.elf.literal(ldr_slot, found[ldr_slot][1])
        slot &= 0xFFFFFFFF
        self.assertEqual(self.elf.rel[slot][0], 23, hex(slot))  # R_ARM_RELATIVE
        vtable = self.elf.read("<I", slot)[0]
        method = vtable + 8 + 8
        self.assertEqual(self.elf.rel[method][0], 23, hex(method))
        return self.elf.read("<I", method)[0]

    def test_requests(self):
        for blocks in REQUESTS.values():
            self._check(blocks)

    def test_selector_reaches_the_command_class(self):
        for selector, chain in CHAINS.items():
            self._check(chain["factory"])
            loads, create = chain["factory_class"]
            self.assertEqual(self._class_method(loads), create | 1, hex(selector))
            subs, table, case = chain["dispatch"]
            self.assertEqual(e2799._thumb(self.info, subs, 2)[subs], ("subs", "r3, r1, #1"))
            self.assertEqual(e2799._thumb(self.info, table - 4, 4)[table - 4], ("tbh", "[pc, r3, lsl #1]"))
            self.assertEqual(table + 2 * self.elf.read("<H", table + 2 * (selector - 1))[0], case, hex(selector))
            self._check(chain["blocks"])
            loads, exec_fn = chain["command_class"]
            self.assertEqual(self._class_method(loads), exec_fn | 1, hex(selector))

    def test_exec_posts_the_dmm_message(self):
        self._check(EXECS)
        # Selector 2 switches on the message ID; ID 1 lands on the arm that goes on to the send.
        self.assertEqual(0x195184 + 2 * self.elf.read("<B", 0x195184)[0], 0x19518A)
        self._check([(0x1951AC, 0xA, [(0x1951B4, "b", "#0x1952b6")])])

    def test_opcode_conversion_gives_1(self):
        bizfw = e2799._info("libBizFw.so")
        elf = _Elf(bizfw["raw"])
        convert = next(va for va, name in bizfw["exports"].items() if name == CONVERT)
        # tbh case 4 of ConvertCmdMid(4, id) tail-calls the DMM (Mmgr) table lookup.
        self.assertEqual(e2799._thumb(bizfw, convert + 8, 4)[convert + 8], ("tbh", "[pc, r1, lsl #1]"))
        case = convert + 12 + 2 * elf.read("<H", convert + 12 + 8)[0]
        body = e2799._thumb(bizfw, case, 0xC)
        self.assertEqual(body[case], ("mov", "r1, r2"))
        mnemonic, target = body[case + 6]
        self.assertEqual(mnemonic, "b.w")
        self.assertEqual(bizfw["plt"][int(target[1:], 16)], "_ZN11ObjAvbbcCmn19ConvertCmdMidToMmgrEt")
        table = next(s for s in elf.elf.get_section_by_name(".dynsym").iter_symbols()
                     if s.name == "_ZN16ObjAvbbcCmnTable18midConvTableToMmgrE")["st_value"]
        self.assertEqual(elf.read("<2H", table), (0x401, 1))

    def test_replies_are_recorded_under_the_same_unit(self):
        self._check(REPLIES)

    def test_grants(self):
        # OsalSndMsg may put an order number at +0x14, so replay with it clear and set.
        for unit, extent in GRANTS.items():
            for order in (0, 1):
                run = e2800._send(unit, {0x14: ("<H", order)})
                self.assertEqual((run["ret"], run["status"], run["unit"], run["extents"]), (0, 0x8001, unit, [extent]), hex(unit))
                self.assertEqual(run["stub_hits"], [], hex(unit))

    def test_0x1dd_is_only_a_label(self):
        self._check(LABEL_1DD)

    def test_shard_items(self):
        items = {int(x["unit"], 16): x for x in json.loads(D2B.read_text(encoding="utf-8"))["items"]}
        for unit in GRANTS:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))
            self.assertIn(f"{RECORD}: owner libObj.so", items[unit]["note"], hex(unit))
        self.assertNotIn(RECORD, items[0x1DD]["evidence"])


if __name__ == "__main__":
    unittest.main()
