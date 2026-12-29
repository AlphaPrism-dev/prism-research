"""E1600020: nine D2B units requested by the original ILCE-6400 2.00 firmware in full-system QEMU.

A TCG probe at the exit of dmm.ko's two allocation handlers logged each request and its reply while the emulated
camera shot stills, recorded a clip, turned its mode dial and played pictures back. The log is reduced to
``docs/idtdmm-map/e1600020-live-dmm-grants.json`` (unit, granted size, first addresses, scenarios).

Hermetic tests check that receipt against the shard. With Unicorn, Capstone and the extracted updater tree, the test
also replays the nine units through the original ``dmm.ko`` on a fresh VM, and checks the code at each requester.
"""
from __future__ import annotations

import io
import json
import struct
import unittest
from pathlib import Path

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800

RECORD = "E1600020"
MAP = Path(__file__).resolve().parents[1] / "docs/idtdmm-map"
SHARD = MAP / "shards/D2B_dmm_opengate_budgets.json"
RECEIPT = MAP / "e1600020-live-dmm-grants.json"
DEV = "0700_part_image/dev"
QUEUE = 0x0061003C

# unit -> (size, first PA on a fresh VM, message mode)
GRANTS = {0x1C2: (0x3440, 0x10B18280, 1), 0x297: (0x2CD400, 0x18B9C000, 0x11), 0x2AC: (0x42900, 0xFE0F5E00, 0x11),
          0x2AE: (0x15800, 0x11E28C00, 1), 0x91531: (0x10E000, 0x3E842400, 1), 0x17B: (0x100, 0x9916000, 1),
          0x2EF: (0x3FC000, 0x1B800000, 1), 0x1E7: (0x11000, 0x14E90000, 0x11), 0x2F6: (0x20000, 0x14E90000, 0x11)}
# The still encoder's unit is placed elsewhere when the camera is running: other units hold the first range.
LIVE_PA_DIFFERS = {0x2EF: 0x1E800000}

# file -> [(address, mnemonic, operands)]
KEYS = {
    "nflasha3_unpacked/av-cam.bin": [
        (0x63B21022, "mov.w", "r3, #0x1c2"), (0x63B21030, "bl", "#0x63dac4b0"), (0x63DAC4CC, "bl", "#0x63b1c290"),
        (0x63B1C2A8, "bl", "#0x63940284"),
        (0x638EE494, "movw", "r3, #0x297"), (0x638F2A74, "bl", "#0x63940284"),
        (0x6391F3C2, "mov.w", "r1, #0x2ac"), (0x6391F3D8, "bl", "#0x63d3cac8"),
        (0x63920D38, "movw", "r1, #0x2ae"), (0x63920D4A, "bl", "#0x63d3cac8"),
        (0x63D3CB00, "bl", "#0x63940be4"), (0x63940BFA, "bl", "#0x63940284"),
        (0x6360021A, "str", "r3, [r5, #0x20]"), (0x6360F1D8, "bl", "#0x63a936ac")],
    "nflasha15_unpacked/lib/libObj.so": [
        (0x510E42, "ldr", "r3, [r3, #0x50]"), (0x510E44, "blx", "r3"), (0x510E58, "ldr", "r3, [r5]"),
        (0x510E66, "str", "r3, [r7, #8]"), (0x510E7A, "adds", "r2, r7, #4"), (0x510E7E, "bl", "#0x50d2e0")],
    "nflasha15_unpacked/lib/libmpr.so": [
        (0x8E7B70, "movw", "r0, #0x1e7"), (0x8E7B76, "movw", "r0, #0x2f6"), (0x8E7CB0, "bl", "#0x8e79f4"),
        (0x8E7CCC, "str", "r3, [r4, #0x10]"), (0x8E7CF6, "ldr", "r0, [r4, #0x10]"), (0x8E7CFA, "bl", "#0x716538"),
        (0x716560, "bl", "#0x719174"), (0x7191A0, "movs", "r3, #0x11"), (0x7191A2, "str", "r6, [r7, #4]"),
        (0x7191A6, "strh", "r3, [r7, #0x16]"), (0x7191A8, "bl", "#0x718db0")],
}
LITERALS = {("nflasha3_unpacked/av-cam.bin", 0x63600218): 0x91531, ("nflasha3_unpacked/av-cam.bin", 0x6360F1D4): QUEUE,
            ("nflasha15_unpacked/lib/libObj.so", 0x510E78): QUEUE, ("nflasha15_unpacked/lib/libmpr.so", 0x718E86): QUEUE}


def _items() -> dict[int, dict]:
    return {int(x["unit"], 16): x for x in json.loads(SHARD.read_text(encoding="utf-8"))["items"]}


def _live() -> dict[int, dict]:
    return {int(u, 16): row for u, row in json.loads(RECEIPT.read_text(encoding="utf-8"))["units"].items()}


class TestReceipt(unittest.TestCase):
    def test_promoted_units(self) -> None:
        items = _items()
        for unit in GRANTS:
            self.assertEqual(items[unit]["state"], "SPEC_READY", hex(unit))
            self.assertIn(RECORD, items[unit]["evidence"], hex(unit))

    def test_live_rows(self) -> None:
        live = _live()
        self.assertEqual(len(live), 139)
        self.assertLessEqual(set(live), set(_items()))
        granted = {u for u, row in live.items() if int(row["size"], 16)}
        self.assertEqual(len(granted), 116)
        self.assertEqual(len(granted - set(GRANTS)), 107)
        for unit, (size, pa, _mode) in GRANTS.items():
            row = live[unit]
            self.assertEqual((int(row["size"], 16), row["extents"]), (size, 1), hex(unit))
            self.assertIn(hex(LIVE_PA_DIFFERS.get(unit, pa)), row["pa"], hex(unit))
            self.assertTrue(row["in"], hex(unit))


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
        cls.files = {name: (root / DEV / name).read_bytes() for name in KEYS}

    def _text(self, name: str, addr: int, size: int) -> bytes:
        from elftools.elf.elffile import ELFFile

        raw = self.files[name]
        if name.endswith(".bin"):
            return raw[addr - s2d.ORIL_BASE:addr - s2d.ORIL_BASE + size]
        for seg in ELFFile(io.BytesIO(raw)).iter_segments():
            if seg["p_type"] == "PT_LOAD" and seg["p_vaddr"] <= addr < seg["p_vaddr"] + seg["p_filesz"]:
                at = addr - seg["p_vaddr"] + seg["p_offset"]
                return raw[at:at + size]
        raise AssertionError(hex(addr))

    def test_requester_code(self) -> None:
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        for name, keys in KEYS.items():
            for addr, mnemonic, op_str in keys:
                insn = next(md.disasm(self._text(name, addr, 4), addr))
                self.assertEqual((insn.mnemonic, insn.op_str), (mnemonic, op_str), (name, hex(addr)))
        for (name, addr), want in LITERALS.items():
            insn = next(md.disasm(self._text(name, addr, 4), addr))
            at = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 0)
            self.assertEqual(struct.unpack("<I", self._text(name, at, 4))[0], want, (name, hex(addr)))

    def test_replay_agrees_with_the_live_grants(self) -> None:
        for unit, (size, pa, mode) in GRANTS.items():
            run = e2800._send(unit, {0x16: ("<H", mode)})
            self.assertEqual((run["status"], run["unit"], run["extents"], run["stub_hits"]),
                             (0x8001, unit, [(pa, size)], []), hex(unit))


if __name__ == "__main__":
    unittest.main()
