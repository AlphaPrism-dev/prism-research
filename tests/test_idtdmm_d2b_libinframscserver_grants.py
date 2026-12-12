"""D2B: libInfraMscServer.so's own AllocUnitNew builder and unit 0x190800 (E2808).

``MassStorageServer::UsbSyncAllocPhysBuffer(id, unit, ...)`` (``0x76e8``, exported) builds a 0x18-byte
AllocUnitNew message in an ``osal_valloc_msg_wait`` buffer: opcode 1 at ``+0``, the unit (``r1``) at
``+4``, 0 at ``+8``, -1 at ``+0xc``, a 0 halfword at ``+0x14`` and mode 1 at ``+0x16``. It sends it
with ``osal_snd_msg`` to the queue word at ``0x77f8`` (``0x0061003c``, ``dmm.ko``'s queue) and waits in
``osal_rcv_msg_tmo``. E2771's builder list does not include it. Two call sites through the PLT
(``0x6c14``, ``0x6c92``) load the unit ``0x190800`` from a literal into ``r1``.

Replay: av-cam ``0x63a7d834`` sends the unit, once as av-cam builds the message and once with the
library's fields written into it just before the send; both grant the same extent. The library's
code is not executed (a message-equivalent replay, as E2800 and E2805).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800

LIB, BUILDER, PLT = "libInfraMscServer.so", 0x76E8, 0x3CEC
EXPORT = "_ZN17MassStorageServer22UsbSyncAllocPhysBufferEtjPtPjS1_"
BUILDER_KEYS = [(0x76F8, "mov", "r8, r1"), (0x7716, "ldr", "r0, [pc, #0xe0]"), (0x771E, "blx", "#0x3d1c"),
                (0x772A, "movs", "r3, #1"), (0x772E, "mov.w", "fp, #-1"), (0x7732, "strh", "r3, [r0]"),
                (0x7734, "str.w", "r8, [r0, #4]"), (0x773A, "str.w", "sb, [r0, #8]"), (0x773E, "strh.w", "sb, [r0, #0x14]"),
                (0x7742, "strh", "r3, [r0, #0x16]"), (0x7744, "str.w", "fp, [r0, #0xc]"), (0x774C, "ldr", "r0, [pc, #0xa8]"),
                (0x7750, "blx", "#0x3d9c"), (0x7772, "blx", "#0x3cac")]
# sb is 0 at the stores: osal_valloc_msg_wait's result, checked by the cmp/bne before them
ZERO_KEYS = [(0x7722, "mov", "sb, r0"), (0x7724, "cmp", "r0, #0"), (0x7726, "bne", "#0x77e0")]
IMPORTS = {0x3D1C: "osal_valloc_msg_wait", 0x3D9C: "osal_snd_msg", 0x3CAC: "osal_rcv_msg_tmo", PLT: EXPORT}
QUEUE_LOADS = (0x7716, 0x774C)
QUEUE = 0x0061003C
UNIT = 0x190800
SITES = {0x6C14: (0x6C10, "ldr", "r1, [pc, #0x298]"), 0x6C92: (0x6C8A, "ldr", "r1, [pc, #0x220]")}
FIELDS = {0x8: ("<I", 0), 0xC: ("<I", 0xFFFFFFFF), 0x14: ("<H", 0), 0x16: ("<H", 1)}
GRANT = (0x1A000000, 0x80000)


class TestIdtdmmD2bLibInfraMscServerGrants(unittest.TestCase):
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
        cls.lib = e2799._info(LIB)
        cls.runs = [e2800._send(UNIT, {}), e2800._send(UNIT, FIELDS)]

    def _word(self, va: int) -> int:
        return struct.unpack_from("<I", self.lib["raw"], va - self.lib["base"])[0]

    def _lit(self, addr: int, op_str: str) -> int:
        return self._word(((addr + 4) & ~3) + int(op_str.split("#")[1].rstrip("]"), 16))

    def test_builder(self):
        self.assertEqual(self.lib["exports"][BUILDER], EXPORT)
        found = e2799._thumb(self.lib, BUILDER, 0x90)
        for addr, mnemonic, op_str in BUILDER_KEYS + ZERO_KEYS:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        for addr in QUEUE_LOADS:
            self.assertEqual(self._lit(addr, found[addr][1]), QUEUE, hex(addr))
        for target, name in IMPORTS.items():
            self.assertEqual(self.lib["plt"][target], name, hex(target))

    def test_call_sites(self):
        for site, (addr, mnemonic, op_str) in SITES.items():
            found = e2799._thumb(self.lib, addr, site + 4 - addr)
            self.assertEqual(found[site], ("blx", f"#{PLT:#x}"), hex(site))
            self.assertEqual(found[addr], (mnemonic, op_str), hex(site))
            self.assertEqual(self._lit(addr, op_str), UNIT, hex(site))
            for a, (m, o) in found.items():
                if addr < a < site:
                    self.assertFalse(o.startswith("r1,") and not m.startswith(("str", "cmp")), (hex(site), hex(a)))

    def test_grant_does_not_depend_on_the_library_fields(self):
        for run in self.runs:
            self.assertEqual((run["ret"], run["status"], run["unit"], run["extents"]), (0, 0x8001, UNIT, [GRANT]))
            self.assertEqual(run["stub_hits"], [])


if __name__ == "__main__":
    unittest.main()
