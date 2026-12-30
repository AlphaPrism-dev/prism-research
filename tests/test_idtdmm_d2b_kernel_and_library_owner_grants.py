"""E1600019: nine D2B units requested outside av-cam, by kernel modules and user-space libraries.

* ``backup.ko`` ``backup_senser_malloc`` requests ``0x1a3917``; ``usbg_stillimage.ko`` requests ``0x2c3`` itself, and
  ``0x27e`` for ``libInfraPtpControl.so``, which passes it by ``ioctl``.
* ``libInfraMtpServer.so`` requests ``0x252``, ``libsencore.so`` ``0x192`` and ``libInfraKikiLogGenerator.so`` ``0x3d2``.
* ``libJiritsu.so`` picks ``0x304``, ``0x3c8`` or ``0x288`` from a size and requests it.

Replay: the two kernel modules' own allocators run on the seven-binary VM, linked to the original
``osal_uipc.ko``, and the original ``dmm.ko`` answers. Declared, opt-in assumption: E2788's receive loop, entered at
the module's own wait for the reply. Library requests are message-equivalent (E2800).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import io
import json
import struct
import unittest
from pathlib import Path

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_allocnewwait_grants as e2788
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_avcam_size_checked_owner_grants as e1600016
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800

RECORD = "E1600019"
SHARD = Path(__file__).resolve().parents[1] / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
DEV = "0700_part_image/dev/nflasha15_unpacked"
BIG = e1600016.BIG
MODULE_BASE = 0x01500000            # free VM memory within branch range of the other modules
QUEUE = 0x0061003C

GRANTS = {0x1A3917: (0x1C800000, 0x200000), 0x2C3: (0x10994000, 0x400), 0x27E: (0x15F05000, 0x10000),
          0x252: (0x1A600000, 0x400000), 0x3D2: (0x3EAFD000, 0x100000), 0x192: None, 0x304: None, 0x3C8: None, 0x288: None}
SIZES = {0x192: 0x1400000, 0x304: 0x500000, 0x3C8: 0xF00000, 0x288: 0x3200000}

ALLOCATORS = {"backup.ko": "backup_senser_malloc", "usbg_stillimage.ko": "usb_sync_alloc_phys_buffer"}

# library -> (start, size, [(address, mnemonic, operands)])
LIB_KEYS = {
    "libInfraMtpServer.so": (0x10360, 0x2C, [(0x10362, "movw", "r3, #0x252"), (0x10368, "str", "r3, [r0, #4]"),
                                           (0x1036A, "str.w", "sb, [r0, #8]"), (0x1036E, "strh.w", "sb, [r0, #0x14]"),
                                           (0x10372, "strh", "r6, [r0]"), (0x10374, "str.w", "fp, [r0, #0xc]"),
                                           (0x10378, "strh", "r6, [r0, #0x16]")]),
    "libsencore.so": (0x132A2, 0x28, [(0x132A2, "movw", "sb, #0x2710"), (0x132AE, "movs", "r2, #1"),
                                      (0x132B0, "mov.w", "r3, #0x192"), (0x132B6, "strh", "r2, [r1]"),
                                      (0x132B8, "str", "r3, [r1, #4]"), (0x132BA, "str.w", "sb, [r1, #0xc]"),
                                      (0x132BE, "strh", "r2, [r1, #0x16]")]),
    "libJiritsu.so": (0x8090, 0x16, [(0x8090, "movs", "r2, #1"), (0x8092, "strh", "r2, [r3]"),
                                     (0x8094, "movw", "r2, #0x3a98"), (0x8098, "str", "r0, [r3, #8]"),
                                     (0x809A, "str", "r2, [r3, #0xc]"), (0x809E, "strh", "r0, [r3, #0x14]"),
                                     (0x80A0, "str", "r6, [r3, #4]"), (0x80A2, "strh", "r2, [r3, #0x16]")]),
    "libInfraKikiLogGenerator.so": (0xEEC, 0x1E, [(0xEEC, "movs", "r3, #1"), (0xEEE, "mov.w", "r6, #-1"), (0xEF2, "strh", "r3, [r1]"),
                                                  (0xEF4, "movw", "r3, #0x3d2"), (0xEF8, "str", "r3, [r1, #4]"), (0xEFA, "movs", "r3, #4"),
                                                  (0xEFC, "strh", "r3, [r1, #0x16]"), (0xF04, "str", "r6, [r1, #0xc]")]),
    "libInfraPtpControl.so": (0x384E, 0x52, [(0x384E, "movw", "r3, #0x27e"), (0x3856, "str", "r3, [r7, #4]"),
                                             (0x389A, "adds", "r2, r7, #4")]),
}
LIB_LITERALS = {("libInfraMtpServer.so", 0x10384): QUEUE, ("libsencore.so", 0x132B4): QUEUE, ("libJiritsu.so", 0x80AA): QUEUE,
                ("libInfraKikiLogGenerator.so", 0xF0A): QUEUE,
                ("libInfraPtpControl.so", 0x389C): 0xC00CE602}
# message fields each library writes, in E2800's patch format
MESSAGES = {0x252: {0x8: ("<I", 0), 0xC: ("<I", 0xFFFFFFFF), 0x14: ("<H", 0), 0x16: ("<H", 1)},
            0x3D2: {0xC: ("<I", 0xFFFFFFFF), 0x14: ("<H", 0), 0x16: ("<H", 4)},
            0x192: {0x8: ("<I", 0), 0xC: ("<I", 0x2710), 0x14: ("<H", 0), 0x16: ("<H", 1)},
            **{u: {0x8: ("<I", 0), 0xC: ("<I", 0x3A98), 0x14: ("<H", 0), 0x16: ("<H", 1)} for u in (0x304, 0x3C8, 0x288)}}

CHECK_UNIT_TYPE = "_ZN6DmmMgr13CheckUnitTypeEj"
UNIT_BY_SIZE = {0: 0x304, 0x4FFFFF: 0x304, 0x500000: 0x3C8, 0xEFFFFF: 0x3C8, 0xF00000: 0x288, 0x31FFFFF: 0x288,
                0x3200000: 0x307, 0x63FFFFF: 0x307, 0x6400000: 0xFFFFFFFF}


def _elf(raw: bytes):
    from elftools.elf.elffile import ELFFile

    return ELFFile(io.BytesIO(raw))


def _module(name: str) -> bytes:
    return (s2d._find_extracted_tar_root() / DEV / "kmod" / name).read_bytes()


def _calls(raw: bytes, function: str) -> list[tuple[int, str]]:
    """(offset in the function, imported name) of each relocated call."""
    elf = _elf(raw)
    symtab = elf.get_section_by_name(".symtab")
    sym = symtab.get_symbol_by_name(function)[0]
    lo, hi = sym["st_value"], sym["st_value"] + sym["st_size"]
    return [(r["r_offset"] - lo, symtab.get_symbol(r["r_info_sym"]).name)
            for r in elf.get_section_by_name(".rel.text").iter_relocations() if lo <= r["r_offset"] < hi]


def _constants(raw: bytes, function: str, before: str) -> list[list[int]]:
    """For each call to ``before`` in ``function``: the immediates loaded in the 6 instructions ahead of it."""
    from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs

    elf = _elf(raw)
    symtab, text = elf.get_section_by_name(".symtab"), elf.get_section_by_name(".text").data()
    start = symtab.get_symbol_by_name(function)[0]["st_value"]
    out = []
    for offset, name in _calls(raw, function):
        if name == before:
            at = start + offset
            out.append([int(i.op_str.split("#")[1], 0) for i in Cs(CS_ARCH_ARM, CS_MODE_ARM).disasm(text[at - 24:at], at - 24)
                        if i.mnemonic in ("mov", "movw") and "#" in i.op_str])
    return out


def _allocate(module: str, *args: int, stack4: int = 0, service: bool = True) -> dict:
    """Load a copy of ``module`` linked to osal_uipc.ko and call its DMM allocator on a fresh VM."""
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_SP

    harness = s2d.s1b_harness.OriginalFirmwareS1bLiroBackupCommandReplayTests
    original, build = harness.__dict__["_load_ko"], e2783._build_vm
    links, built = {}, {}

    def spy(mu, raw, base, ext_base, ext_dict, ext_rev):
        links.update(base=ext_base, names=ext_dict, rev=ext_rev)
        return original.__func__(mu, raw, base, ext_base, ext_dict, ext_rev)

    def keep():
        result = build()
        built["dmm"] = result[2]
        return result

    harness._load_ko, e2783._build_vm = staticmethod(spy), keep
    try:
        vm = e1600016._Vm()
    finally:
        harness._load_ko, e2783._build_vm = original, build
    raw, dmm = _module(module), built["dmm"]
    assert not any(vm.mu.mem_read(MODULE_BASE, 0x40000))
    functions, _s, _e = original.__func__(vm.mu, raw, MODULE_BASE, links["base"], links["names"], links["rev"])
    entry = functions[ALLOCATORS[module]]
    receive = entry + next(offset for offset, name in _calls(raw, ALLOCATORS[module]) if name == "osal_rcv_msg_tmo")
    st, rcv = {"busy": False, "receives": 0, "waits": 0}, dmm["dmm_uipc_RcvMsg"] & ~1

    def on_dmm_receive(u, *_):
        if st["busy"]:
            st["receives"] += 1
            if st["receives"] == 2:   # back at the top of its loop, waiting for the next message
                u.emu_stop()

    def on_wait(u, *_):
        st["waits"] += 1
        if not service:
            return
        st["busy"], st["receives"] = True, 0
        ctx = u.context_save()
        try:
            u.reg_write(UC_ARM_REG_SP, e2788.DMM_THREAD_BLOCK + 0x1F00)
            u.reg_write(UC_ARM_REG_LR, e2788.SENTINEL)
            u.emu_start(dmm["dmm_ctrl_Main"], e2788.SENTINEL, count=20_000_000)
        finally:
            u.context_restore(ctx)
            st["busy"] = False

    vm.mu.mem_map(e2788.SENTINEL, 0x1000)
    vm.mu.hook_add(UC_HOOK_CODE, on_dmm_receive, begin=rcv, end=rcv)
    vm.mu.hook_add(UC_HOOK_CODE, on_wait, begin=receive, end=receive)
    ret = vm.call(entry, *args, stack4=stack4)
    return {"ret": ret, "words": vm.words(BIG, 4), "units": [struct.unpack_from("<I", r, 0x10)[0] for r in vm.requests],
            "opcodes": [struct.unpack_from("<H", r, 0xC)[0] for r in vm.requests], "waits": st["waits"],
            "stub_hits": list(vm.stubs)}


class TestShard(unittest.TestCase):
    def test_promoted_units(self) -> None:
        items = {int(x["unit"], 16): x for x in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}
        for unit in GRANTS:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))


class TestKernelAndLibraryOwners(unittest.TestCase):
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
        cls.libs = {name: (s2d._find_extracted_tar_root() / DEV / "lib" / name).read_bytes() for name in LIB_KEYS}

    def _text(self, lib: str, addr: int, size: int) -> bytes:
        for seg in _elf(self.libs[lib]).iter_segments():
            if seg["p_type"] == "PT_LOAD" and seg["p_vaddr"] <= addr < seg["p_vaddr"] + seg["p_filesz"]:
                at = addr - seg["p_vaddr"] + seg["p_offset"]
                return self.libs[lib][at:at + size]
        raise AssertionError(hex(addr))

    def test_backup_allocator(self) -> None:
        """The size its callers pass is accepted; one byte more fails the function's own size check."""
        pa, size = GRANTS[0x1A3917]
        run = _allocate("backup.ko", BIG, size)
        self.assertEqual((run["ret"], run["words"]), (pa, (pa, 0x1A3917, 0x0403, 1)))
        self.assertEqual((run["opcodes"], run["units"], run["waits"], run["stub_hits"]), ([1], [0x1A3917], 1, []))
        run = _allocate("backup.ko", BIG, size + 1)
        self.assertEqual((run["ret"], run["units"], run["words"][0]), (0, [0x1A3917], 0))

    def test_backup_callers_ask_for_the_grant_size(self) -> None:
        raw = _module("backup.ko")
        self.assertIn(struct.pack("<I", 0x1A3917), _elf(raw).get_section_by_name(".text").data())
        symtab = _elf(raw).get_section_by_name(".symtab")
        sizes = [c for s in symtab.iter_symbols() if s["st_info"]["type"] == "STT_FUNC" and s["st_size"]
                 for c in _constants(raw, s.name, "backup_senser_malloc")]
        self.assertGreaterEqual(sum(0x200000 in c for c in sizes), 4)

    def test_usb_still_image_allocator(self) -> None:
        for unit in (0x2C3, 0x27E):
            run = _allocate("usbg_stillimage.ko", 0xEB, unit, BIG, BIG + 4, stack4=BIG + 8)
            pa, size = GRANTS[unit]
            self.assertEqual((run["ret"], run["words"]), (0, (0x0403, pa, size, 0)), hex(unit))
            self.assertEqual((run["opcodes"], run["units"], run["waits"], run["stub_hits"]), ([1], [unit], 1, []), hex(unit))
        raw = _module("usbg_stillimage.ko")
        calls = _constants(raw, "sicd_data_ioctl", "usb_sync_alloc_phys_buffer")
        self.assertEqual([0x2C3 in c for c in calls], [False, True])   # the first call takes its unit from the ioctl

    def test_receive_contract_is_needed(self) -> None:
        run = _allocate("backup.ko", BIG, 0x200000, service=False)
        self.assertEqual((run["ret"], run["units"], run["waits"]), (0, [], 1))

    def test_library_code(self) -> None:
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        for lib, (start, size, keys) in LIB_KEYS.items():
            found = {i.address: (i.mnemonic, i.op_str) for i in md.disasm(self._text(lib, start, size), start)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(found[addr], (mnemonic, op_str), (lib, hex(addr)))
        for (lib, addr), want in LIB_LITERALS.items():
            insn = next(md.disasm(self._text(lib, addr, 4), addr))
            lit = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
            self.assertEqual(struct.unpack("<I", self._text(lib, lit, 4))[0], want, (lib, hex(addr)))

    def test_library_messages(self) -> None:
        for unit, patches in MESSAGES.items():
            run = e2800._send(unit, patches)
            self.assertEqual((run["status"], run["unit"], len(run["extents"]), run["stub_hits"]), (0x8001, unit, 1, []), hex(unit))
            self.assertEqual(run["extents"][0][1], (GRANTS[unit] or (0, SIZES.get(unit)))[1], hex(unit))
            if GRANTS[unit]:
                self.assertEqual(run["extents"][0], GRANTS[unit])

    def test_jiritsu_unit_by_size(self) -> None:
        """Run DmmMgr::CheckUnitType: every unit covers all sizes the function assigns to it."""
        from unicorn import UC_ARCH_ARM, UC_MODE_THUMB, Uc
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_SP

        sym = _elf(self.libs["libJiritsu.so"]).get_section_by_name(".dynsym").get_symbol_by_name(CHECK_UNIT_TYPE)[0]
        entry = sym["st_value"] & ~1
        mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(0, 0x40000)
        mu.mem_write(entry, self._text("libJiritsu.so", entry, sym["st_size"]))
        for size, unit in UNIT_BY_SIZE.items():
            for reg, value in ((UC_ARM_REG_R0, size), (UC_ARM_REG_SP, 0x3F000), (UC_ARM_REG_LR, 0x3E001)):
                mu.reg_write(reg, value)
            mu.emu_start(entry | 1, 0x3E000, count=100)
            self.assertEqual(mu.reg_read(UC_ARM_REG_R0), unit, hex(size))
            if unit in SIZES:
                self.assertLessEqual(size, SIZES[unit])


if __name__ == "__main__":
    unittest.main()
