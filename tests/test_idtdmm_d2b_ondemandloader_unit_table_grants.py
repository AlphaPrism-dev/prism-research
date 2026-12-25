"""D2B: libOnDemandLoader.so picks its DMM unit from two Backup size tables (E1600010).

``Odl_Backup::Odl_Backup`` (``0x5a80``) reads Backup items into the object with ``Backup_nread``:
``0x00bd0003`` (0x40 B) to ``+0x1970``, ``0x00bd0004`` (0xa0 B, 20 DDR entries) to ``+0x19b0`` and
``0x00bd0005`` (0x40 B, 8 ESRAM entries) to ``+0x1a50``. Each entry is (size, unit type), 8 bytes:
``getDdrUnitSize/Type(i)`` read ``+0x19b0 + 8*i`` and ``+4``; ``getEsramUnitSize/Type(i)`` read
``+0x1a50 + 8*i`` and ``+4``.

``Odl_MemArea::fixMemUnit(size, alc_mem)`` (``0x7e9c``) walks the table (ESRAM for ``alc_mem`` 2 or 5,
DDR otherwise; 3 and 6 take other paths) and keeps the first type whose size is at least the program
size as the primary unit (``+0x10``) and the next type as the secondary unit (``+0x14``).
``allocMemUnit(mode)`` (``0x835c``) then asks ``reqDmmCmdAlcUnitNew`` (``0x82d0``) for the primary
(mode 0) or secondary (mode 1) unit with ``+0x16`` = 0x11, or the primary with a wait (mode 2,
``+0x16`` = 1). ``Odl_MsgManager::SndMsg`` (``0x6770``) sends the 0x18-byte message to
``0x0061003c``.

Inputs: ``libOnDemandLoader.so`` and ``0110_backup/SYSASTRA-DSLR/DX2/CX62600_ALLLANG.bin`` from the
ILCE-6400 2.00 updater. The Backup items are not parsed from a directory: E0881 places
``0x00bd0002`` (0x4b0 B) at file offset ``0xad6cc``, and items 3, 4 and 5 are taken to follow it
with no gap (declared assumption, checked by the table shapes below).

Replay 1 runs the loader's own code in Unicorn (``fixMemUnit``, ``allocMemUnit``,
``reqDmmCmdAlcUnitNew``, ``SndMsg`` and the ``Odl_Backup`` / ``Odl_PrgManager`` / ``Odl_Debug``
methods they call through the PLT). Only these imports are serviced, as declared contracts:
``memset`` and ``memcpy`` (real behaviour), ``osal_valloc_msg_wait`` (returns 0 and a buffer),
``osal_snd_msg`` (recorded, returns 0) and ``osal_snd_sync_direct`` (the time service is not
modelled: returns an error, so the log time stamp stays 0). Any other import stops the run and fails.
``Odl_PrgManager`` is zero-filled (user id 0, timeout 0).

Replay 2 sends each recorded message through av-cam ``0x63a7d834`` with all its fields written in
(E2800's message-equivalent ``_send``) to the original ``dmm.ko``.

Skips without Unicorn, Capstone, pyelftools or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import hashlib
import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800

LIB = "libOnDemandLoader.so"
LIB_SHA = "e570a81fa51724675026bd00328ea5878830203e469efb808f4e67268e6f232e"
BACKUP = "0110_backup/SYSASTRA-DSLR/DX2/CX62600_ALLLANG.bin"
BACKUP_SHA = "04ca34dfe47e205aae570abeaa3302338bc24d35010de17126fa40da24235720"
QUEUE = 0x0061003C
COOKIE = 0x00BD017A

# Backup item -> (file offset, size, Odl_Backup offset); 0x00bd0002 from E0881, the rest packed after it
ITEMS = {0x00BD0002: (0xAD6CC, 0x4B0, 0x0), 0x00BD0003: (0xADB7C, 0x40, 0x1970),
         0x00BD0004: (0xADBBC, 0xA0, 0x19B0), 0x00BD0005: (0xADC5C, 0x40, 0x1A50)}
DDR = [(0x1000, 0x1C3B00), (0x8000, 0x1C3C00), (0x10000, 0x1C3D00), (0x18000, 0x1C3E00), (0x20000, 0x1C3F00),
       (0x30000, 0x1C4000), (0x40000, 0x1C4100), (0x50000, 0x1C4200), (0x80000, 0x1C4300), (0xA0000, 0x1C4400),
       (0x100000, 0x1C4500)]
ESRAM = [(0x60000, 0x39C), (0x80000, 0x801C4300)]

# Odl_Backup::Odl_Backup: Backup_nread(id, this + offset, size) for the three table items
CTOR_KEYS = [(0x5AA8, "mov.w", "r0, #0xbd0000"), (0x5AB0, "add.w", "r1, r4, #0x1940"), (0x5AB4, "adds", "r1, #0x30"),
             (0x5AB6, "movs", "r2, #0x40"), (0x5ABE, "add.w", "r1, r4, #0x1980"), (0x5AC2, "adds", "r1, #0x30"),
             (0x5AC4, "movs", "r2, #0xa0"), (0x5ACC, "add.w", "r1, r4, #0x1a40"), (0x5AD0, "adds", "r1, #0x10"),
             (0x5AD2, "movs", "r2, #0x40")]
CTOR_LOADS = {0x5AB8: 0x00BD0003, 0x5AC6: 0x00BD0004, 0x5AD4: 0x00BD0005, 0x5A8C: 0x00BD0002}
GETTER_KEYS = [(0x5B2A, "add.w", "r1, r1, #0x330"), (0x5B2E, "adds", "r1, #6"), (0x5B34, "ldr.w", "r0, [r0, r1, lsl #3]"),
               (0x5B48, "ldr", "r0, [r1, #4]"), (0x5B4C, "add.w", "r1, r1, #0x348"), (0x5B50, "adds", "r1, #2"),
               (0x5B56, "ldr.w", "r0, [r0, r1, lsl #3]"), (0x5B6A, "ldr", "r0, [r1, #4]")]
# reqDmmCmdAlcUnitNew and SndMsg: the cookie literal and the queue literal
LITERALS = {0x8348: COOKIE, 0x67F0: QUEUE}
EXPORTS = {0x5A80: "_ZN10Odl_BackupC1Ev", 0x7E9C: "_ZN11Odl_MemArea10fixMemUnitEjh",
           0x835C: "_ZN11Odl_MemArea12allocMemUnitENS_16ODL_ALC_MEM_MODEE",
           0x82D0: "_ZN11Odl_MemArea19reqDmmCmdAlcUnitNewEjjt", 0x6770: "_ZN14Odl_MsgManager6SndMsgEPK12dmm_cmd_base"}
SERVICED = {"memset", "memcpy", "osal_valloc_msg_wait", "osal_snd_msg", "osal_snd_sync_direct"}
LOG_QUEUE = 0x008F013A
NO_UNIT = 0xFC00


def _message(unit: int, mode: int) -> bytes:
    return struct.pack("<HHIIIIHH", 1, 0, unit, 0, 0, COOKIE, 0, mode)


class _Loader:
    """The loader's text and data in Unicorn, with Odl_MemArea / Odl_Backup / Odl_Debug objects.

    The object links are the ones the ``associate`` methods store: Odl_MemArea ``+0`` MsgManager,
    ``+4`` PrgManager, ``+8`` Backup, ``+0xc`` Debug; MsgManager ``+8`` Debug; Debug ``+0`` Backup and
    ``+4`` PrgManager (``0x62e2``, ``0x62ea``).
    """

    HEAP, STACK, RET = 0x100000, 0x300000, 0x400000

    def __init__(self, info: dict, path, backup: bytes) -> None:
        from elftools.elf.elffile import ELFFile
        from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc

        self.info, self.mu = info, Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.local = {name: va for va, name in info["exports"].items()}
        raw = info["raw"]
        with open(path, "rb") as handle:
            for seg in ELFFile(handle).iter_segments():
                if seg["p_type"] != "PT_LOAD":
                    continue
                lo, hi = seg["p_vaddr"] & ~0xFFF, (seg["p_vaddr"] + seg["p_memsz"] + 0xFFF) & ~0xFFF
                self.mu.mem_map(lo, hi - lo)
                self.mu.mem_write(seg["p_vaddr"], raw[seg["p_offset"]:seg["p_offset"] + seg["p_filesz"]])
        for base, size in ((self.HEAP, 0x100000), (self.STACK, 0x10000), (self.RET, 0x1000)):
            self.mu.mem_map(base, size)
        h = self.HEAP
        self.area, msg_mgr, prg, self.bko, dbg, self.vbuf = h, h + 0x9000, h + 0x1000, h + 0x4000, h + 0x8000, h + 0xA000
        for addr, value in ((self.area, msg_mgr), (self.area + 4, prg), (self.area + 8, self.bko),
                            (self.area + 0xC, dbg), (msg_mgr + 8, dbg), (dbg, self.bko), (dbg + 4, prg)):
            self.mu.mem_write(addr, struct.pack("<I", value))
        for item, (offset, size, field) in ITEMS.items():
            if item != 0x00BD0002:
                self.mu.mem_write(self.bko + field, backup[offset:offset + size])
        self.sent, self.calls, self.stopped = [], [], []
        self.mu.hook_add(UC_HOOK_CODE, self._plt, begin=min(info["plt"]), end=max(info["plt"]) + 4)

    def _plt(self, mu, addr, _size, _data) -> None:
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2

        name = self.info["plt"].get(addr)
        if name is None:
            return
        self.calls.append(name)
        if name in self.local:
            mu.reg_write(UC_ARM_REG_PC, self.local[name] | 1)
            return
        r0, r1, r2 = (mu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        if name == "memset":
            mu.mem_write(r0, bytes([r1 & 0xFF]) * r2)
            ret = r0
        elif name == "memcpy":
            mu.mem_write(r0, bytes(mu.mem_read(r1, r2)))
            ret = r0
        elif name == "osal_valloc_msg_wait":
            mu.mem_write(r1, struct.pack("<I", self.vbuf))
            self.vbuf += 0x100
            ret = 0
        elif name == "osal_snd_msg":
            self.sent.append((r0, bytes(mu.mem_read(r1, 0x18))))
            ret = 0
        elif name == "osal_snd_sync_direct":
            ret = 0xFFFFFFFF
        else:
            self.stopped.append((name, mu.reg_read(UC_ARM_REG_LR)))
            mu.emu_stop()
            return
        mu.reg_write(UC_ARM_REG_R0, ret)
        mu.reg_write(UC_ARM_REG_PC, mu.reg_read(UC_ARM_REG_LR))

    def call(self, name: str, *args: int) -> int:
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP

        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
            self.mu.reg_write(reg, value)
        self.mu.reg_write(UC_ARM_REG_SP, self.STACK + 0xFF00)
        self.mu.reg_write(UC_ARM_REG_LR, self.RET | 1)
        self.mu.emu_start(self.local[name] | 1, self.RET, count=200_000)
        if self.stopped:
            raise AssertionError(f"unserviced import {self.stopped}")
        return self.mu.reg_read(UC_ARM_REG_R0)

    def select(self, size: int, alc_mem: int) -> dict:
        self.mu.mem_write(self.area + 0x10, b"\0" * 0x10)
        ret = self.call(EXPORTS[0x7E9C], self.area, size, alc_mem)
        primary, secondary = struct.unpack("<2I", bytes(self.mu.mem_read(self.area + 0x10, 8)))
        sends = {}
        if ret == 0:
            for mode in (0, 1, 2):
                self.sent.clear()
                self.vbuf = self.HEAP + 0xA000
                ret_mode = self.call(EXPORTS[0x835C], self.area, mode)
                sends[mode] = (ret_mode, list(self.sent))
        return {"ret": ret, "units": (primary, secondary), "sends": sends}


class TestIdtdmmD2bOnDemandLoaderUnitTableGrants(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not s2d.HAVE_RUNTIME:
            raise unittest.SkipTest("Unicorn / pyelftools not installed")
        try:
            import capstone  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Capstone not installed") from None
        root = s2d._find_extracted_tar_root()
        if root is None or not (root / BACKUP).is_file():
            raise unittest.SkipTest("Local extracted ILCE-6400 2.00 firmware not present")
        cls.info = e2799._info(LIB)
        cls.backup = (root / BACKUP).read_bytes()
        cls.lib_path = root / (e2799.LIB_DIR + LIB)
        cls.loader = _Loader(cls.info, cls.lib_path, cls.backup)

    def test_inputs(self):
        self.assertEqual(hashlib.sha256(self.info["raw"]).hexdigest(), LIB_SHA)
        self.assertEqual(hashlib.sha256(self.backup).hexdigest(), BACKUP_SHA)
        for va, name in EXPORTS.items():
            self.assertEqual(self.info["exports"][va], name, hex(va))

    def test_backup_reader_code(self):
        found = {**e2799._thumb(self.info, 0x5A80, 0x6C), **e2799._thumb(self.info, 0x5B2A, 0x44)}
        for addr, mnemonic, op_str in CTOR_KEYS + GETTER_KEYS:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        for addr, item in CTOR_LOADS.items():
            lit = ((addr + 4) & ~3) + int(found[addr][1].split("#")[1].rstrip("]"), 16)
            self.assertEqual(struct.unpack_from("<I", self.info["raw"], lit)[0], item, hex(addr))
            nread = addr + 2 if addr != 0x5A8C else 0x5A8E
            self.assertEqual(self.info["plt"][int(found[nread][1][1:], 16)], "Backup_nread", hex(addr))
        for addr, value in LITERALS.items():
            self.assertEqual(struct.unpack_from("<I", self.info["raw"], addr)[0], value, hex(addr))

    def test_backup_tables(self):
        offset, size, _ = ITEMS[0x00BD0002]
        # item 2 is 150 8-byte slots; its last slot is (-1, 0x000100ff) and item 3 starts right after it
        self.assertEqual(offset + size, ITEMS[0x00BD0003][0])
        self.assertEqual(struct.unpack_from("<2I", self.backup, offset + size - 8), (0xFFFFFFFF, 0x000100FF))
        for a, b in ((0x00BD0003, 0x00BD0004), (0x00BD0004, 0x00BD0005)):
            self.assertEqual(ITEMS[a][0] + ITEMS[a][1], ITEMS[b][0])
        self.assertEqual(self.backup[ITEMS[0x00BD0003][0] + 0x30], 0)   # checkOdlTestOn: byte != 0xbd, test mode off

        def entries(item):
            off, size, _ = ITEMS[item]
            rows = [struct.unpack_from("<2I", self.backup, off + 8 * i) for i in range(size // 8)]
            return [r for r in rows if r != (0, 0)], rows
        ddr, ddr_rows = entries(0x00BD0004)
        esram, esram_rows = entries(0x00BD0005)
        self.assertEqual(ddr, DDR)
        self.assertEqual(esram, ESRAM)
        self.assertEqual(ddr_rows[len(DDR)], (0, 0))        # the walk stops at the first size 0
        self.assertEqual(esram_rows[len(ESRAM)], (0, 0))
        self.assertEqual([s for s, _t in DDR], sorted(s for s, _t in DDR))

    def test_original_loader_selects_and_sends(self):
        cases = []
        for i, (size, unit) in enumerate(DDR):
            nxt = DDR[i + 1][1] if i + 1 < len(DDR) else unit
            cases.append((size, 0, unit, nxt))
            if i:
                cases.append((DDR[i - 1][0] + 1, 0, unit, nxt))
        cases += [(0x60000, 2, 0x39C, 0x801C4300), (0x60001, 2, 0x801C4300, 0x801C4300),
                  (0x80000, 2, 0x801C4300, 0x801C4300), (0x60000, 5, 0x39C, 0x39C)]
        for size, alc, primary, secondary in cases:
            run = self.loader.select(size, alc)
            self.assertEqual((run["ret"], run["units"]), (0, (primary, secondary)), (hex(size), alc))
            for mode, unit, flag in ((0, primary, 0x11), (1, secondary, 0x11), (2, primary, 1)):
                ret, sent = run["sends"][mode]
                self.assertEqual(ret, 0, (hex(size), alc, mode))
                dmm = [m for q, m in sent if q == QUEUE]
                self.assertEqual(dmm, [_message(unit, flag)], (hex(size), alc, mode))
                self.assertEqual({q for q, _m in sent}, {QUEUE, LOG_QUEUE}, (hex(size), alc, mode))
        self.assertTrue({n for n in self.loader.calls if n not in self.loader.local} <= SERVICED)

    def test_no_unit_beyond_the_tables(self):
        for size, alc in ((DDR[-1][0] + 1, 0), (ESRAM[-1][0] + 1, 2)):
            run = self.loader.select(size, alc)
            self.assertEqual((run["ret"], run["units"]), (NO_UNIT, (0, 0)), (hex(size), alc))

    def test_dmm_grants_the_table_size(self):
        pas = {0x1C3B00: 0x23FE8000, 0x1C3C00: 0x23EE8000, 0x1C3D00: 0x23ED8000, 0x1C3E00: 0x23EC0000,
               0x1C3F00: 0x23E60000, 0x1C4000: 0x23E00000, 0x1C4100: 0x23E00000, 0x1C4200: 0x23F00000,
               0x1C4300: 0x23F00000, 0x1C4400: 0x23F00000, 0x1C4500: 0x23F00000, 0x39C: 0xFE000000,
               0x801C4300: 0xFE3D2000}
        for size, unit in DDR + ESRAM:
            msg = _message(unit, 0x11)
            patches = {o: ("<I", struct.unpack_from("<I", msg, o)[0]) for o in range(0, 0x18, 4)}
            # the same unit as av-cam builds it, and with a non-zero user id and mode-2 timeout
            waited = {**patches, 0xC: ("<I", 1000), 0x14: ("<I", 5 | (1 << 16))}
            for fields in (patches, {}, waited):
                run = e2800._send(unit, fields)
                self.assertEqual((run["ret"], run["status"], run["unit"]), (0, 0x8001, unit), hex(unit))
                self.assertEqual(run["extents"], [(pas[unit], size)], hex(unit))
                self.assertEqual(run["stub_hits"], [], hex(unit))


if __name__ == "__main__":
    unittest.main()
