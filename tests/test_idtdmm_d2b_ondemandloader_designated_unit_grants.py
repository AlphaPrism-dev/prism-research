"""D2B: libOnDemandLoader.so's fixed and designated DMM units (E1600012).

E1600010 covered the two size tables. ``Odl_MemArea::fixMemUnit(size, alc_mem)`` (``0x7e9c``) has two
more branches:

* ``alc_mem`` 3: unit ``0x285`` (``movw`` at ``0x7f06``) for programs up to 0x40000 B.
* ``alc_mem`` 6: ``Odl_Backup::getDesignatedUnitType(client sid, program id)`` (``0x5b6e``) searches the
  16 entries of Backup item ``0x00bd0008`` (read to ``+0x1a90``): u16 sid, u8 program, u32 unit.

In both, the secondary unit equals the primary. ``InfraOnDemandLoader::Main`` (``0x5784``) passes
``fixMemUnit`` the size and ``alc_mem`` that ``Odl_FileCtrl::checkPrgFileSize`` (``0x7450``) returns. When
the request leaves ``alc_mem`` 0, that is ``Odl_FileInfo::getFileAlcMem``: byte 6 of the program's row in
Backup item ``0x00bd0002``.

The replay runs the original ``checkOdlFileInfo``, ``getFileAlcMem``, ``setClientId``, ``setPrgId``,
``fixMemUnit`` and ``allocMemUnit``, with E1600010's serviced imports, and then sends each unit from
av-cam to the original ``dmm.ko``. Declared inputs: the file offset of item ``0x00bd0008`` (cross-checked
against item ``0x00bd0002`` below), and the program size, which is the size of the extracted file
because ``checkPrgFileSize``'s own open/seek is not replayed. File names come from item ``0x00bd0000``,
the list the constructor reads; the alternative list ``0x00bd0006`` is not covered.

Skips without Unicorn, Capstone, pyelftools or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800
from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799
from tests import test_idtdmm_d2b_ondemandloader_unit_table_grants as odl

SABIN = "0700_part_image/dev/nflasha15_unpacked/sabin"
SID = 0x93
PRG_TABLE = odl.ITEMS[0x00BD0002]
NAMES = 0xAC204      # item 0x00bd0000 (E0881): 150 file names of 32 B, the list the constructor reads
DESIGNATED = (0xAEFA0, 0x80, 0x1A90)
FIXED_LIMIT = 0x40000
# program id -> (alc_mem, unit, granted PA, granted size)
PROGRAMS = {0xC4: (3, 0x285, 0xFE800000, 0x40000), 0xDE: (6, 0x325, 0xFE2CB680, 0x20000),
            0x3C: (6, 0x3EF, 0xFE4E6000, 0x25800), 0x3E: (6, 0x3F5, 0xFE4CE080, 0x116680)}
SIZES = {0xC4: 228228, 0xDE: 94212, 0x3C: 86788, 0x3E: 1075588}
FIX_KEYS = [(0x7EFC, "cmp", "r2, #3"), (0x7F00, "cmp.w", "r1, #0x40000"), (0x7F06, "movw", "r3, #0x285"),
            (0x7F0A, "str", "r3, [r0, #0x10]"), (0x7F0C, "str", "r3, [r4, #0x14]"), (0x7F10, "cmp", "r2, #6")]
GET_KEYS = [(0x5B78, "add.w", "r6, r6, #0x1a80"), (0x5B7C, "ldrh", "r5, [r6, #0x10]"),
            (0x5B84, "ldrb", "r5, [r6, #0x12]"), (0x5B8A, "add.w", "r3, r3, #0x350"), (0x5B94, "ldr", "r0, [r3, #4]"),
            (0x5B9C, "cmp", "r3, #0x10")]
CTOR_KEYS = [(0x5ADA, "add.w", "r1, r4, #0x1a80"), (0x5ADE, "adds", "r1, #0x10"), (0x5AE0, "movs", "r2, #0x80")]
# Main and checkPrgFileSize: where alc_mem comes from and where it goes
CALLS = {0x57EE: "_ZN12Odl_FileCtrl16checkPrgFileSizeERjRh", 0x5808: "_ZN11Odl_MemArea10fixMemUnitEjh",
         0x584C: "_ZN11Odl_MemArea12allocMemUnitENS_16ODL_ALC_MEM_MODEE",
         0x75C8: "_ZN12Odl_FileInfo16checkOdlFileInfoEth", 0x7652: "_ZN14Odl_PrgManager16getLoadPrgAlcMemEv",
         0x766A: "_ZN12Odl_FileInfo13getFileAlcMemEv"}


class _Loader(odl._Loader):
    """E1600010's loader objects plus Odl_FileInfo, the current Odl_PrgInfo and items 2 and 8."""

    def __init__(self, info: dict, path, backup: bytes) -> None:
        super().__init__(info, path, backup)
        h = self.HEAP
        prg_mgr, self.prg, self.file = h + 0x1000, h + 0x3800, h + 0x3900
        dbg, = struct.unpack("<I", bytes(self.mu.mem_read(self.area + 0xC, 4)))
        for addr, value in ((prg_mgr + 0x1E00, self.prg), (self.file + 8, self.bko), (self.file + 0xC, dbg)):
            self.mu.mem_write(addr, struct.pack("<I", value))
        for offset, size, field in (PRG_TABLE, DESIGNATED):
            self.mu.mem_write(self.bko + field, backup[offset:offset + size])

    def program(self, sid: int, prg: int) -> int:
        """Make (sid, prg) the current program and return the table's alc_mem."""
        self.call("_ZN11Odl_PrgInfo11setClientIdEj", self.prg, sid << 16)
        self.call("_ZN11Odl_PrgInfo8setPrgIdEh", self.prg, prg)
        if self.call("_ZN12Odl_FileInfo16checkOdlFileInfoEth", self.file, sid, prg) != 1:
            raise AssertionError(f"no program row for {sid:#x}/{prg:#x}")
        return self.call("_ZN12Odl_FileInfo13getFileAlcMemEv", self.file)


class TestIdtdmmD2bOnDemandLoaderDesignatedUnitGrants(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        odl.TestIdtdmmD2bOnDemandLoaderUnitTableGrants.setUpClass.__func__(cls)
        cls.root = odl.s2d._find_extracted_tar_root()
        cls.loader = _Loader(cls.info, cls.lib_path, cls.backup)

    def _rows(self) -> list[tuple[int, int, int, int]]:
        offset, size, _ = PRG_TABLE
        rows = [struct.unpack_from("<HHBBBB", self.backup, offset + o) for o in range(0, size, 8)]
        return [(r[0], r[1], r[2], r[4]) for r in rows if r[0] != 0xFFFF]

    def _size(self, prg: int) -> int:
        slot, = [r[0] for r in self._rows() if r[1:3] == (SID, prg)]
        name = self.backup[NAMES + 32 * slot:NAMES + 32 * (slot + 1)].split(b"\0")[0].decode("ascii")
        return (self.root / SABIN / name).stat().st_size

    def test_code(self):
        found = {**e2799._thumb(self.info, 0x5ADA, 0xE), **e2799._thumb(self.info, 0x5B6E, 0x3A),
                 **e2799._thumb(self.info, 0x7E9C, 0x12C), **e2799._thumb(self.info, 0x5784, 0x1E0),
                 **e2799._thumb(self.info, 0x75C2, 0xB0)}
        for addr, mnemonic, op_str in CTOR_KEYS + GET_KEYS + FIX_KEYS:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        for addr, name in CALLS.items():
            self.assertEqual(self.info["plt"][int(found[addr][1][1:], 16)], name, hex(addr))
        lit = ((0x5AE2 + 4) & ~3) + int(found[0x5AE2][1].split("#")[1].rstrip("]"), 16)
        self.assertEqual(struct.unpack_from("<I", self.info["raw"], lit)[0], 0x00BD0008)
        self.assertEqual(self.info["plt"][int(found[0x5AE4][1][1:], 16)], "Backup_nread")

    def test_designated_table_matches_the_program_table(self):
        offset, size, _ = DESIGNATED
        rows = [struct.unpack_from("<HBBI", self.backup, offset + o) for o in range(0, size, 8)]
        used = [r for r in rows if r != (0, 0, 0, 0)]
        self.assertEqual(used, rows[:3])
        self.assertEqual({(s, p): u for s, p, _z, u in used},
                         {(SID, p): v[1] for p, v in PROGRAMS.items() if v[0] == 6})
        # the independent check on the item offset: the programs with alc_mem 6 are exactly its keys
        for mode in (3, 6):
            self.assertEqual({(s, p) for _f, s, p, m in self._rows() if m == mode},
                             {(SID, p) for p, v in PROGRAMS.items() if v[0] == mode})

    def test_original_loader_selects_and_sends(self):
        for prg, (mode, unit, _pa, _size) in PROGRAMS.items():
            self.assertEqual(self.loader.program(SID, prg), mode, hex(prg))
            run = self.loader.select(self._size(prg), mode)
            self.assertEqual((run["ret"], run["units"]), (0, (unit, unit)), hex(prg))
            for alloc_mode, flag in ((0, 0x11), (1, 0x11), (2, 1)):
                ret, sent = run["sends"][alloc_mode]
                self.assertEqual(ret, 0, (hex(prg), alloc_mode))
                self.assertEqual([m for q, m in sent if q == odl.QUEUE], [odl._message(unit, flag)],
                                 (hex(prg), alloc_mode))
        self.assertTrue({n for n in self.loader.calls if n not in self.loader.local} <= odl.SERVICED)

    def test_refusals(self):
        self.assertEqual(self.loader.select(FIXED_LIMIT, 3)["units"], (0x285, 0x285))
        run = self.loader.select(FIXED_LIMIT + 1, 3)
        self.assertEqual((run["ret"], run["units"]), (odl.NO_UNIT, (0, 0)))
        self.assertEqual(self.loader.program(SID, 0xC0), 1)       # a program with no designated unit
        run = self.loader.select(0x1000, 6)
        self.assertEqual((run["ret"], run["units"]), (odl.NO_UNIT, (0, 0)))

    def test_program_sizes(self):
        self.assertEqual({p: self._size(p) for p in PROGRAMS}, SIZES)

    def test_dmm_grants_fit_the_programs(self):
        self.assertEqual(PROGRAMS[0xC4][3], FIXED_LIMIT)
        for prg, (_mode, unit, pa, granted) in PROGRAMS.items():
            for flag in (0x11, 1):
                msg = odl._message(unit, flag)
                run = e2800._send(unit, {o: ("<I", struct.unpack_from("<I", msg, o)[0]) for o in range(0, 0x18, 4)})
                self.assertEqual((run["ret"], run["status"], run["unit"]), (0, 0x8001, unit), hex(unit))
                self.assertEqual(run["extents"], [(pa, granted)], hex(unit))
                self.assertEqual(run["stub_hits"], [], hex(unit))
            self.assertLessEqual(self._size(prg), granted, hex(unit))


if __name__ == "__main__":
    unittest.main()
