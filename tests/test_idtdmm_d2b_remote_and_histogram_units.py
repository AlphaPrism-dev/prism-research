"""E1600027: four D2B units: PC Remote's first buffer, the two playback histogram buffers, and one video buffer.

* ``0x289``: ``PTPT_open_remote`` in ``libInfraPtpControl.so`` passes it to ``usbg_stillimage.ko``. Seen live.
* ``0x1dd`` and ``0x32f``: ``libObj.so``'s ObjRenderer picks one of them for the histogram display. ``0x1dd`` seen live.
* ``0x14b``: av-cam asks for it in mode 0 (E2784) and gets the memory when the handle is opened.

Declared, opt-in assumptions, all from earlier records: the receive loop of E2788 and E1600019 for ``0x289``, the
message-equivalent send of E2800 for the libObj units, and E2791's Open arguments for ``0x14b``. libObj and
libInfraPtpControl are read, not run. Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import io
import json
import struct
import unittest
from pathlib import Path

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_mode0_open_grants as e2791
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_avcam_wrapper_grants as e2784
from tests import test_idtdmm_d2b_kernel_and_library_owner_grants as e1600019
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800

RECORD = "E1600027"
ROOT = Path(__file__).resolve().parents[1]
SHARD = ROOT / "docs/idtdmm-map/shards/D2B_dmm_opengate_budgets.json"
LIVE = json.loads((ROOT / "docs/idtdmm-map/e1600027-live-remote-and-histogram.json").read_text(encoding="utf-8"))["requests"]
LIB = "0700_part_image/dev/nflasha15_unpacked/lib"
BIG = e1600019.BIG
GRANTS = {0x289: (0x15F15000, 0x200000), 0x1DD: (0x162DAF00, 0x96000), 0x32F: (0x3C000000, 0x3FC000),
          0x14B: (0x84000000, 0x2FFC00)}

# library -> [(start, size, [(address, mnemonic, operands)])]
KEYS = {
    "libInfraPtpControl.so": [(0x3928, 0x1C, [(0x3932, "movw", "r3, #0x289"), (0x393A, "str", "r3, [r7, #0x1c]")]),
                              (0x39A6, 0x10, [(0x39A6, "add.w", "r2, r7, #0x1c")])],
    "libObj.so": [(0x24C7B4, 0x14, [(0x24C7B4, "ldr.w", "r3, [r5, #0xb8]"), (0x24C7B8, "cmp", "r3, #1"),
                                    (0x24C7BA, "bne", "#0x24c7de"), (0x24C7BC, "movw", "r3, #0x32f"),
                                    (0x24C7C0, "str.w", "r3, [r5, #0x61c]")]),
                  (0x24C7DE, 0x8, [(0x24C7DE, "movw", "r3, #0x1dd"), (0x24C7E2, "str.w", "r3, [r5, #0x61c]")]),
                  # the field's address goes into the command object that makes the request
                  (0x24C858, 0x2E, [(0x24C858, "add.w", "sb, r5, #0x610"), (0x24C85C, "add.w", "r4, r5, #0x324"),
                                    (0x24C860, "add.w", "sb, sb, #0xc"), (0x24C87E, "mov", "r1, sb"),
                                    (0x24C880, "mov", "r0, r4"), (0x24C882, "bl", "#0x24b9ea")])],
}
LITERALS = {("libInfraPtpControl.so", 0x39AC): 0xC00CE602}
LOG_NAMES = {0x24C7CC: b"[ALLOC STL_YC_1920P_HISTOGRAM]", 0x24C7EE: b"[ALLOC STL_YC_HISTOGRAM]"}
ADD_PC = {0x24C7CC: 0x24C7D4, 0x24C7EE: 0x24C7F6}


class TestRecords(unittest.TestCase):
    def test_promoted_units(self) -> None:
        items = {int(x["unit"], 16): x for x in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}
        for unit in GRANTS:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))

    def test_live_grants_equal_the_replay(self) -> None:
        self.assertEqual({r["unit"] for r in LIVE}, {"0x289", "0x1dd"})
        for row in LIVE:
            unit = int(row["unit"], 16)
            self.assertEqual((int(row["pa"], 16), int(row["size"], 16)), GRANTS[unit])
            raw = bytes.fromhex(row["message"])
            self.assertEqual((struct.unpack_from("<H", raw)[0], struct.unpack_from("<I", raw, 4)[0], raw[0x16]), (1, unit, 1))


class TestOwners(unittest.TestCase):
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
        cls.raw = {name: (root / LIB / name).read_bytes() for name in KEYS}

    def _text(self, lib: str, addr: int, size: int) -> bytes:
        from elftools.elf.elffile import ELFFile

        for seg in ELFFile(io.BytesIO(self.raw[lib])).iter_segments():
            if seg["p_type"] == "PT_LOAD" and seg["p_vaddr"] <= addr < seg["p_vaddr"] + seg["p_filesz"]:
                at = addr - seg["p_vaddr"] + seg["p_offset"]
                return self.raw[lib][at:at + size]
        raise AssertionError(hex(addr))

    def _literal(self, lib: str, addr: int) -> int:
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

        insn = next(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(self._text(lib, addr, 4), addr))
        at = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
        return struct.unpack("<I", self._text(lib, at, 4))[0]

    def test_library_code(self) -> None:
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        for lib, blocks in KEYS.items():
            for start, size, keys in blocks:
                found = {i.address: (i.mnemonic, i.op_str) for i in md.disasm(self._text(lib, start, size), start)}
                for addr, mnemonic, op_str in keys:
                    self.assertEqual(found.get(addr), (mnemonic, op_str), (lib, hex(addr)))
        for (lib, addr), want in LITERALS.items():
            self.assertEqual(self._literal(lib, addr), want)

    def test_sony_names_the_histogram_buffers(self) -> None:
        for load, name in LOG_NAMES.items():
            text = self._text("libObj.so", ADD_PC[load] + 4 + self._literal("libObj.so", load), 0x60)
            self.assertTrue(text.split(b"\0")[0].endswith(name), name)

    def test_usb_driver_allocates_0x289(self) -> None:
        run = e1600019._allocate("usbg_stillimage.ko", 0xEB, 0x289, BIG, BIG + 4, stack4=BIG + 8)
        self.assertEqual((run["ret"], run["words"]), (0, (0x0403, *GRANTS[0x289], 0)))
        self.assertEqual((run["opcodes"], run["units"], run["waits"], run["stub_hits"]), ([1], [0x289], 1, []))

    def test_histogram_messages(self) -> None:
        # the fields ObjRenderer's live message sets; the order number at +0x14 varies
        for unit in (0x1DD, 0x32F):
            for order in (0xD, 0xF):
                run = e2800._send(unit, {0x8: ("<I", 0), 0xC: ("<I", 0xC8), 0x14: ("<H", order), 0x16: ("<H", 1)})
                self.assertEqual((run["status"], run["unit"], run["extents"], run["stub_hits"]), (0x8001, unit, [GRANTS[unit]], []), hex(unit))

    def test_0x14b_gets_its_memory_at_open(self) -> None:
        captured, original = {}, e2783._build_vm

        def keep():
            captured["vm"] = original()
            return captured["vm"]

        e2783._build_vm = keep
        try:
            first = e2784._replay(0x14B, 0, 0, 5, None)          # E2784's arguments at 0x638f5e9e
        finally:
            e2783._build_vm = original
        self.assertEqual((first["ret"], first["handle"], first["n"], first["stub_hits"]), (0, 0x0403, 0, []))
        mu, call_fn, stub_hits = captured["vm"][0][0], captured["vm"][0][1], captured["vm"][0][3]
        out = s2d.SCRATCH + 0x1C000
        mu.mem_write(out, b"\0" * 0x80)
        self.assertEqual(call_fn(e2791.OPEN | 1, first["handle"], 0, 0xFFFFFFFF, out, stack4=5), 0)
        raw = bytes(mu.mem_read(out, 0x30))
        self.assertEqual((struct.unpack_from("<H", raw, 8)[0], struct.unpack_from("<2I", raw, 0x10)), (1, GRANTS[0x14B]))
        self.assertEqual(list(stub_hits), [])


if __name__ == "__main__":
    unittest.main()
