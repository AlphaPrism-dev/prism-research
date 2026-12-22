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
from tools.research.prism_link import (
    _close_senser_bounded,
    check_warm_reboot,
    decode_plsh_rgba4444,
    encode_ptp_cmd_write,
    encode_ptp_pair,
    encode_ptp_seek,
    encode_ptp_upload_chunk,
    encode_rgba_png,
    format_diff,
    frame_cmd,
    parse_ptp_read_packet,
    senser_path,
)

MOD_PATHS = (
    PROJECT_ROOT / "mods" / "prism_link" / "PrismLink.mod",
    PROJECT_ROOT / "mods" / "ilce_7c_203" / "PrismLink.mod",
    PROJECT_ROOT / "mods" / "ilce_6400_8257" / "PrismLink.mod",
    PROJECT_ROOT / "mods" / "ilce_7m3" / "PrismLink.mod",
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
A7M3_LIB = (
    PROJECT_ROOT
    / "firmware"
    / "extracted_a7m3_404"
    / "firmware.tar_unpacked"
    / "0700_part_image"
    / "dev"
    / "nflasha15_unpacked"
    / "lib"
    / "libInfraRemote.so"
)
ZVE10_LIB = (
    PROJECT_ROOT
    / "artifacts"
    / "tests"
    / "qemu-cp12"
    / "payload"
    / "extract"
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
        for b in blobs[1:]:
            self.assertEqual(blobs[0], b)
        raw = blobs[0]
        self.assertLess(len(raw), 32768)

        magic, ver, flags, name, csz, _fnv, bss, on_off, off_off, nh = struct.unpack_from("<III32s6I", raw)
        self.assertEqual(magic, 0x444F4D53)
        self.assertEqual(ver, 2)
        self.assertEqual(csz % 8, 0, "code_size must be 8-byte aligned for Cortex-A5 STRD")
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
        self.assertEqual(len(info.target_orils), 7)
        self.assertEqual(info.target_orils[0], (0x64588400, 0x000CA5C4, 0))
        self.assertEqual(info.target_orils[1], (0x644F1000, 0x000D0798, 0xFA005A12))
        self.assertEqual(info.target_orils[2], (0x644D3380, 0x000CEE64, 0))
        self.assertEqual(info.target_orils[3], (0x64696C80, 0x000BCC34, 0xFA0072F6))
        self.assertEqual(info.target_orils[4], (0x644F5B80, 0x000D079C, 0))
        self.assertEqual(info.target_orils[5], (0x645B1A00, 0x000C8B1C, 0))
        self.assertEqual(info.target_orils[6], (0x64560700, 0x000D7A20, 0xFA006288))

    def test_stock_bytes_match_local_libraries_when_present(self) -> None:
        raw = MOD_PATHS[0].read_bytes()
        csz = struct.unpack_from("<I", raw, 44)[0]
        _tmagic, tcount = struct.unpack_from("<IH", raw, 68 + csz)
        pos = 68 + csz + 16
        entries = []
        for _ in range(tcount):
            _b8, _bc, hc, pc, _ = struct.unpack_from("<IIBBH", raw, pos)
            pos += 12
            hooks = []
            for _ in range(hc):
                lib, loff, psz, fix, _, orig, _tmpl = struct.unpack_from("<24sIBBH16s16s", raw, pos)
                pos += 64
                hooks.append((lib.split(b"\0", 1)[0].decode(), loff, psz, fix, orig[:psz]))
            pos += pc * 32
            entries.append(hooks)

        expected_checks = (
            (0, [0x81AE68, 0x81AE70, 0x691D8C, 0x6930BE, 0x81AE78, 0x81AE80, 0x6AF990, 0x6B1FB8], A7C_LIB),
            (1, [0x11110, 0xD23E, 0xB522, 0xD28C, 0x11118, 0x11120, 0xFE46, 0xFC3C], A64_LIB),
            (3, [0x110EC, 0xD212, 0xB4FE, 0xD230, 0x110F4, 0x110FC, 0xFE22, 0xFC18], A7M3_LIB),
            (6, [0x81E394, 0x81E39C, 0x694794, 0x695ACE, 0x81E3A4, 0x81E3AC, 0x6B2378, 0x6B4A2C], ZVE10_LIB),
        )
        for idx, offs, lib_path in expected_checks:
            hooks = entries[idx]
            self.assertEqual([h[1] for h in hooks], offs)
            if lib_path.is_file():
                blob = lib_path.read_bytes()
                for lib, loff, psz, _fix, orig in hooks:
                    self.assertEqual(lib, "libInfraRemote.so")
                    self.assertEqual(orig, blob[loff : loff + psz], f"tgt={idx} off={loff:#x}")


class TestPrismLinkHostCliHelpers(unittest.TestCase):
    def test_encode_ptp_pair(self) -> None:
        self.assertEqual(encode_ptp_pair(0x0A, 0x43), ((0xD2FF, 0x43), (0xD2FE, 0x0A)))
        self.assertEqual(encode_ptp_pair(0x09, 0x01), ((0xD2FF, 0x01), (0xD2FE, 0x09)))
        self.assertEqual(encode_ptp_pair(0x07, 0x04), ((0xD2FF, 0x04), (0xD2FE, 0x07)))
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

    def test_plsh_rgba4444_and_ptp_wire_helpers(self) -> None:
        blob = struct.pack("<IIIIHH", 0x48534C50, 2, 1, 1, 0xF00F, 0x00F8)
        w, h, rgba = decode_plsh_rgba4444(blob)
        self.assertEqual((w, h), (2, 1))
        self.assertEqual(rgba, bytes([0xFF, 0x00, 0x00, 0xFF, 0x00, 0x00, 0xFF, 0x88]))
        png = encode_rgba_png(w, h, rgba)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(encode_ptp_seek(8, 128), struct.pack("<III", 0x30534C50, 8, 128))
        self.assertEqual(encode_ptp_cmd_write(["status"], seq=7), struct.pack("<I", 0x30574C50) + b"@7 status\n@end\n")
        pkt = struct.pack("<IIII", 0x30524C50, 4, 0, 4) + b"OK!\n"
        self.assertEqual(parse_ptp_read_packet(pkt), (4, 0, b"OK!\n"))
        up = encode_ptp_upload_chunk("Foo.mod", 0, b"XYZ", final=True)
        self.assertEqual(up, struct.pack("<III", 0x30554C50, 1, 0) + b"Foo.mod\x00XYZ")
        with self.assertRaises(ValueError):
            encode_ptp_upload_chunk("../bad.mod", 0, b"x")

    def test_senser_path(self) -> None:
        self.assertEqual(senser_path("/tmp_bt/prism/status.json"), "/tmp/jiritsu/../../tmp_bt/prism/status.json")
        self.assertEqual(senser_path("/tmp/jiritsu/../../tmp_bt/x"), "/tmp/jiritsu/../../tmp_bt/x")
        with self.assertRaises(ValueError):
            senser_path("/dev/mem")

    def test_close_senser_bounded(self) -> None:
        import threading

        class FastSess:
            def __init__(self) -> None:
                self.closed = False

            def close(self) -> None:
                self.closed = True

        fast = FastSess()
        self.assertTrue(_close_senser_bounded(fast, timeout_s=0.5))
        self.assertTrue(fast.closed)

        gate = threading.Event()

        class HungSess:
            def close(self) -> None:
                gate.wait(timeout=2.0)

        self.assertFalse(_close_senser_bounded(HungSess(), timeout_s=0.05))
        gate.set()

    def test_ptp_ui_cmd_silent_first_and_cli_parity(self) -> None:
        from unittest import mock
        from tools.research import prism_link

        # 1. Silent-first ui_cmd: if results.txt clears queued_ui quickly, NO pulse_menu!
        sess = prism_link.PtpLinkSession.__new__(prism_link.PtpLinkSession)
        sess.client = None
        pulses = []
        sess.pulse_menu = lambda hold_s=0.85: pulses.append(hold_s)
        sess.cmd = lambda lines, wait_s=1.0: "123 OK queued_ui\n"
        sess.read_channel = lambda chan: b"123 OK mods\n"
        self.assertEqual(sess.ui_cmd("mods", auto_menu=True, silent_wait_s=0.2), "123 OK mods\n")
        self.assertEqual(pulses, [])

        # 2. Fallback: if still queued_ui after silent_wait_s and auto_menu=True, pulse_menu runs!
        state = {"n": 0}
        def fake_read(chan):
            state["n"] += 1
            return b"123 OK queued_ui\n" if not pulses else b"123 OK mods\n"
        sess.read_channel = fake_read
        self.assertEqual(sess.ui_cmd("mods", auto_menu=True, silent_wait_s=0.08), "123 OK mods\n")
        self.assertEqual(len(pulses), 1)

        # 3. Full PC Remote CLI parity: maps, widget, emit, tap, gfx-off, dump, prepare-off, hud, debugger, reload, unload-all, usb
        cmds_seen = []

        class FakePtp:
            def __init__(self, pid=None):
                pass
            def close(self):
                pass
            def cmd(self, lines, wait_s=1.0):
                cmds_seen.append(("cmd", lines[0]))
                return "1 OK\n"
            def ui_cmd(self, line, auto_menu=True, wait_s=1.0, silent_wait_s=0.6):
                cmds_seen.append(("ui", line))
                return "1 OK\n"
            def read_channel(self, chan):
                if chan == prism_link.PL_CH_MAPS:
                    return b"0400c000-0400e000 r-xp /usr/lib/libtestcmd.so\n"
                if chan == prism_link.PL_CH_STATUS:
                    return json.dumps({"pid": 162, "uptime_ms": 1000}).encode()
                return b""

        with mock.patch.object(prism_link, "PtpLinkSession", FakePtp):
            for argv in (
                ["--ptp", "maps"],
                ["--ptp", "widget", "1", "2", "3"],
                ["--ptp", "emit", "0x15010102", "1", "0"],
                ["--ptp", "tap", "100", "200"],
                ["--ptp", "gfx-off", "0x1234"],
                ["--ptp", "dump"],
                ["--ptp", "prepare-off"],
                ["--ptp", "hud", "full"],
                ["--ptp", "keypad", "on"],
                ["--ptp", "breadcrumbs", "off"],
                ["--ptp", "debugger", "off"],
                ["--ptp", "reload", "FilmSims.mod"],
                ["--ptp", "unload-all"],
                ["--ptp", "usb", "pcremote", "--apply", "--no-wait"],
                ["--ptp", "usb", "msc", "--apply", "--debugger", "--no-wait"],
            ):
                self.assertEqual(prism_link.main(argv), 0, argv)
        self.assertIn(("cmd", "maps"), cmds_seen)
        self.assertIn(("ui", "widget 1 2 3"), cmds_seen)
        self.assertIn(("ui", "emit 0x15010102 1 0"), cmds_seen)
        self.assertIn(("ui", "tap 100 200"), cmds_seen)
        self.assertIn(("cmd", "gfx-off 0x1234"), cmds_seen)
        self.assertIn(("cmd", "dump"), cmds_seen)
        self.assertIn(("ui", "prepare-off"), cmds_seen)
        self.assertIn(("cmd", "hud full"), cmds_seen)
        self.assertIn(("cmd", "keypad on"), cmds_seen)
        self.assertIn(("cmd", "breadcrumbs off"), cmds_seen)
        self.assertIn(("cmd", "debugger off"), cmds_seen)
        self.assertIn(("ui", "reload FilmSims.mod"), cmds_seen)
        self.assertIn(("ui", "unload-all"), cmds_seen)
        self.assertIn(("cmd", "usb pcremote apply"), cmds_seen)
        self.assertIn(("cmd", "usb msc apply dbg"), cmds_seen)

    def test_stage_touchless_cold_boot_and_warm_core_upgrade(self) -> None:
        from unittest import mock
        from tools.research import prism_link

        def make_fake_senser(files: dict[str, bytes], writes: dict[str, bytes]):
            class FakeSenser:
                def j_write(self, path: str, data: bytes) -> None:
                    raw = bytes(data)
                    writes[path] = raw
                    norm = path.replace("/tmp/jiritsu/../../", "/")
                    files[norm] = raw
                    if norm == prism_link.PL_CMD:
                        files[prism_link.PL_RESULTS] = b"1 OK\n"

                def j_read(self, path: str) -> tuple[int, bytes]:
                    norm = path.replace("/tmp/jiritsu/../../", "/")
                    if norm in files:
                        return 0, files[norm]
                    return 0x10000006, b""

                def j_delete(self, path: str) -> int:
                    norm = path.replace("/tmp/jiritsu/../../", "/")
                    files.pop(norm, None)
                    return 0

                def close(self) -> None:
                    pass

            return FakeSenser()

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            core_p = td_p / "core.bin"
            mod_p = td_p / "PrismLink.mod"
            sw_p = td_p / "usb_pc_remote_arm"
            core_p.write_bytes(b"CORE_NEW")
            mod_p.write_bytes(b"MOD0" + b"\x00" * 16)
            sw_p.write_bytes(b"USB_SW_ARM")

            # 1. Cold boot with A7M3_RAM_WATCH_READY + usb_pc_remote_arm -> touchless a2 auto_boot!
            files1 = {"/tmp_bt/mlv2/receipt": b"A7M3_RAM_INSTALLED\nA7M3_RAM_WATCH_READY\n"}
            writes1: dict[str, bytes] = {}
            pulses1: list[float] = []

            class FakePtp1:
                def __init__(self, pid=None):
                    pass

                def close(self):
                    pass

                def cmd(self, lines, wait_s=1.0):
                    return "1 OK\n"

                def pulse_menu(self, hold_s=0.85):
                    pulses1.append(hold_s)

                def read_channel(self, chan):
                    if chan == prism_link.PL_CH_STATUS:
                        return json.dumps({"pid": 162, "uptime_ms": 2000, "bus_caps": 0x7F}).encode()
                    return b""

            with (
                mock.patch.object(prism_link, "_open_senser", return_value=make_fake_senser(files1, writes1)),
                mock.patch.object(prism_link, "_wait_for_usb_mode", return_value=0x0D2B),
                mock.patch.object(prism_link, "PtpLinkSession", FakePtp1),
                mock.patch.object(prism_link.time, "sleep", return_value=None),
            ):
                rc = prism_link.main([
                    "--msc-pid", "0x0D29",
                    "stage",
                    "--core", str(core_p),
                    "--mod", str(mod_p),
                    "--usb-switch-bin", str(sw_p),
                ])
            self.assertEqual(rc, 0)
            self.assertEqual(writes1[prism_link.senser_path("/tmp_bt/mlv2/core.bin")], b"CORE_NEW")
            staged_mod = writes1[prism_link.senser_path("/tmp_bt/mods/PrismLink.mod")]
            self.assertEqual(struct.unpack_from("<I", staged_mod, 8)[0] & 8, 8)
            self.assertEqual(writes1[prism_link.senser_path("/tmp_bt/mlv2/usb_pc_remote_bin")], b"USB_SW_ARM")
            self.assertEqual(writes1[prism_link.senser_path("/tmp_bt/mlv2/usb_switch_req")], b"a2 2\n")
            self.assertEqual(pulses1, [])

            # 2. Cold boot with --manual-menu -> does NOT write usb_switch_req!
            files2 = {
                "/tmp_bt/mlv2/receipt": b"A7M3_RAM_WATCH_READY\n",
                prism_link.PL_STATUS: b"{}",  # bypass manual wait loop on first check? No, test cold boot wait!
            }
            files2_cold = {"/tmp_bt/mlv2/receipt": b"A7M3_RAM_WATCH_READY\n"}
            writes2: dict[str, bytes] = {}
            poll_n = {"n": 0}
            orig_read = prism_link._senser_read_bytes

            def fake_senser_read(sess, remote):
                if remote == prism_link.PL_STATUS:
                    poll_n["n"] += 1
                    if poll_n["n"] == 1:
                        return 0x10000006, b""
                    return 0, b"{}"
                return orig_read(sess, remote)

            with (
                mock.patch.object(prism_link, "_open_senser", return_value=make_fake_senser(files2_cold, writes2)),
                mock.patch.object(prism_link, "_senser_read_bytes", side_effect=fake_senser_read),
                mock.patch.object(prism_link, "_wait_for_usb_mode", return_value=0x0D2B),
                mock.patch.object(prism_link, "PtpLinkSession", FakePtp1),
                mock.patch.object(prism_link.time, "sleep", return_value=None),
            ):
                rc = prism_link.main([
                    "--msc-pid", "0x0D29",
                    "stage",
                    "--core", str(core_p),
                    "--mod", str(mod_p),
                    "--usb-switch-bin", str(sw_p),
                    "--manual-menu",
                ])
            self.assertEqual(rc, 0)
            self.assertNotIn(prism_link.senser_path("/tmp_bt/mlv2/usb_switch_req"), writes2)

            # 3. Warm boot with changed core.bin -> pulses MENU once over PTP to activate upgraded core!
            files3 = {
                "/tmp_bt/mlv2/core.bin": b"CORE_OLD",
                prism_link.PL_STATUS: json.dumps({"pid": 162, "uptime_ms": 1000}).encode(),
            }
            writes3: dict[str, bytes] = {}
            pulses3: list[float] = []

            class FakePtp3(FakePtp1):
                def pulse_menu(self, hold_s=0.85):
                    pulses3.append(hold_s)

            with (
                mock.patch.object(prism_link, "_open_senser", return_value=make_fake_senser(files3, writes3)),
                mock.patch.object(prism_link, "_wait_for_usb_mode", return_value=0x0D2B),
                mock.patch.object(prism_link, "PtpLinkSession", FakePtp3),
                mock.patch.object(prism_link.time, "sleep", return_value=None),
            ):
                rc = prism_link.main([
                    "--msc-pid", "0x0D29",
                    "stage",
                    "--core", str(core_p),
                    "--mod", str(mod_p),
                ])
            self.assertEqual(rc, 0)
            self.assertEqual(len(pulses3), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
