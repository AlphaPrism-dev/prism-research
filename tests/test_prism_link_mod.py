"""Unit and Unicorn tests for Prism Link (Dev) (`PrismLink.mod` and `tools.research.prism_link`)."""
from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT
from src.a6400.mod_manager.smod import parse_smod
from tools.research.pack_mod_v2 import FLAG_AUTO_ON, FLAG_BUS, FLAG_SUBMENU, FLAG_TARGETS
from tools.research.prism_link import check_warm_reboot, encode_ptp_pair, format_diff, frame_cmd, senser_path

MOD_PATHS = (
    PROJECT_ROOT / "mods" / "prism_link" / "PrismLink.mod",
    PROJECT_ROOT / "mods" / "ilce_7c_203" / "PrismLink.mod",
    PROJECT_ROOT / "mods" / "ilce_6400_8257" / "PrismLink.mod",
)
A7C_LIB = PROJECT_ROOT / "artifacts" / "ilce7c-203" / "libInfraRemote.so"
A64_LIB = (
    PROJECT_ROOT
    / "firmware"
    / "extracted_a6400"
    / "firmware.tar_unpacked"
    / "0700_part_image"
    / "dev"
    / "nflasha15_unpacked"
    / "lib"
    / "libInfraRemote.so"
)


class TestPrismLinkModPackaging(unittest.TestCase):
    def test_packaged_mod_copies_match_and_respect_constraints(self) -> None:
        blobs = [p.read_bytes() for p in MOD_PATHS]
        self.assertEqual(blobs[0], blobs[1])
        self.assertEqual(blobs[0], blobs[2])
        raw = blobs[0]
        self.assertLess(len(raw), 24576)

        magic, ver, flags, name, csz, _fnv, bss, on_off, off_off, nh = struct.unpack_from("<III32s6I", raw)
        self.assertEqual(magic, 0x444F4D53)
        self.assertEqual(ver, 2)
        self.assertEqual(name.split(b"\0", 1)[0], b"Prism Link (Dev)")
        self.assertEqual(flags, FLAG_TARGETS | FLAG_BUS)
        self.assertEqual(flags & FLAG_AUTO_ON, 0)
        self.assertEqual(flags & FLAG_SUBMENU, 0)
        self.assertEqual(nh, 0)
        self.assertEqual(bss, 16384)
        self.assertTrue(on_off & 1 and on_off < csz)
        self.assertTrue(off_off & 1 and off_off < csz)

        info = parse_smod(raw, filename="PrismLink.mod")
        self.assertEqual(info.name, "Prism Link (Dev)")
        self.assertEqual(len(info.target_orils), 6)
        self.assertEqual(info.target_orils[0], (0x64588400, 0x000CA5C4, 0))
        self.assertEqual(info.target_orils[1], (0x644F1000, 0x000D0798, 0xFA005A12))
        self.assertEqual(info.target_orils[2], (0x644D3380, 0x000CEE64, 0))
        self.assertEqual(info.target_orils[3], (0x64696C80, 0x000BCC34, 0))
        self.assertEqual(info.target_orils[4], (0x644F5B80, 0x000D079C, 0))
        self.assertEqual(info.target_orils[5], (0x645B1A00, 0x000C8B1C, 0))

    def test_stock_bytes_match_local_libraries_when_present(self) -> None:
        raw = MOD_PATHS[0].read_bytes()
        csz = struct.unpack_from("<I", raw, 44)[0]
        pos = 68 + csz + 16
        # Entry 0: ILCE-7C 2.03
        _b8, _bc, hc0, pc0, _ = struct.unpack_from("<IIBBH", raw, pos)
        pos += 12
        hooks0 = []
        for _ in range(hc0):
            lib, loff, psz, fix, _, orig, _tmpl = struct.unpack_from("<24sIBBH16s16s", raw, pos)
            pos += 64
            hooks0.append((lib.split(b"\0", 1)[0].decode(), loff, psz, fix, orig[:psz]))
        pos += pc0 * 32
        self.assertEqual([h[1] for h in hooks0], [0x81AE68, 0x81AE70, 0x691D8C, 0x6930BE])
        if A7C_LIB.is_file():
            a7c = A7C_LIB.read_bytes()
            for lib, loff, psz, _fix, orig in hooks0:
                self.assertEqual(lib, "libInfraRemote.so")
                self.assertEqual(orig, a7c[loff : loff + psz], hex(loff))

        # Entry 1: ILCE-6400 8.2.6.0
        _b8, _bc, hc1, _pc1, _ = struct.unpack_from("<IIBBH", raw, pos)
        pos += 12
        hooks1 = []
        for _ in range(hc1):
            lib, loff, psz, fix, _, orig, _tmpl = struct.unpack_from("<24sIBBH16s16s", raw, pos)
            pos += 64
            hooks1.append((lib.split(b"\0", 1)[0].decode(), loff, psz, fix, orig[:psz]))
        self.assertEqual([h[1] for h in hooks1], [0x11110, 0xD23E, 0xB522, 0xD28C])
        if A64_LIB.is_file():
            a64 = A64_LIB.read_bytes()
            for lib, loff, psz, _fix, orig in hooks1:
                self.assertEqual(lib, "libInfraRemote.so")
                self.assertEqual(orig, a64[loff : loff + psz], hex(loff))


class TestPrismLinkHostCliHelpers(unittest.TestCase):
    def test_encode_ptp_pair(self) -> None:
        self.assertEqual(encode_ptp_pair(0x0A, 0x43), ((0xD2FF, 0x43), (0xD2FE, 0x0A)))
        with self.assertRaises(ValueError):
            encode_ptp_pair(0x100, 0)
        with self.assertRaises(ValueError):
            encode_ptp_pair(1, -1)

    def test_frame_cmd(self) -> None:
        self.assertEqual(frame_cmd(["status"], seq=42), b"@42 status\n@end\n")
        self.assertEqual(frame_cmd(["@7 peek 0x1000 4", "maps"], seq=99), b"@7 peek 0x1000 4\nmaps\n@end\n")

    def test_warm_reboot_tracker(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sf = Path(td) / "state.json"
            self.assertFalse(check_warm_reboot({"pid": 162, "uptime_ms": 1000, "body": "ilce_7c_203"}, sf))
            self.assertFalse(check_warm_reboot({"pid": 162, "uptime_ms": 2500, "body": "ilce_7c_203"}, sf))
            # Uptime dropped -> warm reboot!
            self.assertTrue(check_warm_reboot({"pid": 162, "uptime_ms": 500, "body": "ilce_7c_203"}, sf))
            # PID changed -> warm reboot!
            self.assertTrue(check_warm_reboot({"pid": 200, "uptime_ms": 900, "body": "ilce_7c_203"}, sf))
            saved = json.loads(sf.read_text(encoding="utf-8"))
            self.assertTrue(saved["warm_reboot"])

    def test_format_diff(self) -> None:
        a = struct.pack("<3I", 1, 2, 3)
        b = struct.pack("<3I", 1, 0x1234, 3)
        diffs = format_diff(a, b, 0x40001000)
        self.assertEqual(diffs, ["+0x0004 (0x40001004): 0x00000002 -> 0x00001234"])

    def test_senser_path(self) -> None:
        self.assertEqual(senser_path("/tmp_bt/prism/status.json"), "/tmp/jiritsu/../../tmp_bt/prism/status.json")
        self.assertEqual(senser_path("/tmp/jiritsu/../../tmp_bt/x"), "/tmp/jiritsu/../../tmp_bt/x")
        with self.assertRaises(ValueError):
            senser_path("/dev/mem")


if __name__ == "__main__":
    unittest.main(verbosity=2)
