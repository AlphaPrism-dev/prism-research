#!/usr/bin/env python3
"""E2E Unicorn 2.1.4 3-mod MlBusApi ("BUS1") coexistence suite across ilce_6400 & a7c_203.

Executes real ARM Thumb-2 core.bin (CTX_VERSION 7, "BUS1") compiled from
tools/native_camera/mlv2/{mlv2.h,core.c} with 3 simultaneous bus mods:
  - Mod A (FilmSimulations-style): EV (-10) + RENDER (BEFORE/AFTER) + PPF + TOUCH (-10)
  - Mod B (ArrivederciLive-style): EV (+10) + RENDER (BEFORE +10)
  - Mod C (MenuTouchFull-style):   in-memory TOUCH dispatcher (+ fallback TOUCH +20)

Proves across both ilce_6400 and a7c_203:
  1. Simultaneous enable of all 3 mods -> 0 tgl_err (zero hook collision);
  2. Priority ordering, PASS vs SWALLOW, and unswallowable H01 KEY_POWER_OFF (0x15010012)
     broadcast to ALL subscribers + guaranteed forward to original EventManager::push;
  3. In-memory touch_dispatch priority routing with zero /tmp_bt/mods/.live_touch_cb file;
  4. Arbitrary unload/reload (A on, B on, A off, B off + reload A): detours stay live
     while refcnt > 0, owner slots auto-clean, exact 12 original bytes restored at refcnt == 0;
  5. Native widget ABI (static 4-arg get_widget with &err_out, set_label_text, set_widget_mode)
     for FS_BADGE_LABEL (0x53460002) on viewStlrec & viewmovierecpatch.
"""
from __future__ import annotations

from pathlib import Path
import struct
import tempfile
import unittest

from tests.test_mlv2_bus_unicorn import (
    BUS_API_MAGIC,
    CAP_ALL,
    EVT_PASS,
    EVT_SWALLOW,
    KEY_MENU_EVENT,
    KEY_POWER_OFF,
    ORIG_EV,
    ORIG_PPF,
    ORIG_RENDER,
    RENDER_AFTER,
    RENDER_BEFORE,
    SMOD_V2_FLAG_BUS,
    BusHarness,
    _build_target,
    _find_arm_gcc_runner,
    _pack_smod_v2_bus_mod,
)


class TestMlBusCoexistenceE2E(unittest.TestCase):
    """End-to-end 3-mod BUS1 coexistence proofs on real compiled ilce_6400 & a7c_203 cores."""

    _tmp: tempfile.TemporaryDirectory[str] | None = None
    _builds: dict[str, Path] = {}

    @classmethod
    def setUpClass(cls) -> None:
        runner = _find_arm_gcc_runner()
        if runner is None:
            raise unittest.SkipTest("arm-linux-gnueabi-gcc not available natively or via WSL")
        cls._tmp = tempfile.TemporaryDirectory(prefix="mlv2_bus_coex_")
        root = Path(cls._tmp.name)
        for tgt in ("ilce_6400", "a7c_203"):
            cls._builds[tgt] = _build_target(runner, tgt, root / tgt)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _run_three_mod_coexistence(self, target: str) -> None:
        mod_a_v1 = _pack_smod_v2_bus_mod("A_FilmSims", b"\x70\x47\x00\xbf\x70\x47\x00\xbf", flags=SMOD_V2_FLAG_BUS)
        mod_a_v2 = _pack_smod_v2_bus_mod("A_FilmSims", b"\x70\x47\x00\xbf\x00\xbf\x00\xbf\x70\x47\x00\xbf", flags=SMOD_V2_FLAG_BUS)
        mod_b = _pack_smod_v2_bus_mod("B_Arrivederci", b"\x70\x47\x00\xbf\x70\x47\x00\xbf", flags=SMOD_V2_FLAG_BUS)
        mod_c = _pack_smod_v2_bus_mod("C_MenuTouch", b"\x70\x47\x00\xbf\x70\x47\x00\xbf", flags=0)

        h = BusHarness(
            self._builds[target],
            target,
            files={
                "/tmp_bt/mods/A_FilmSims.mod": mod_a_v1,
                "/tmp_bt/mods/B_Arrivederci.mod": mod_b,
                "/tmp_bt/mods/C_MenuTouch.mod": mod_c,
            },
        )
        h.open_menu()
        self.assertEqual(h.u32(h.shim_state_addr() + 0x34), BUS_API_MAGIC)
        self.assertEqual(h.u32(h.bus_api_addr() + 0x08), CAP_ALL)

        # 1. Enable all 3 mods simultaneously -> 0 tgl_err!
        h.log.clear()
        h.press_item(0)
        h.press_item(1)
        h.press_item(2)
        tgl_errs = [l for l in h.log if l.startswith("tgl_err")]
        self.assertEqual(tgl_errs, [], f"{target}: unexpected tgl_err: {tgl_errs}")
        mod_ons = [l for l in h.log if l.startswith("mod_on ")]
        self.assertEqual(len(mod_ons), 3)
        owner_a = int(mod_ons[0].split()[1], 16)
        owner_b = int(mod_ons[1].split()[1], 16)
        owner_c = int(mod_ons[2].split()[1], 16)
        self.assertEqual(len({owner_a, owner_b, owner_c}), 3)

        # Subscribe Mod A (FilmSims: EV -10, RENDER BEFORE 0 + AFTER 0, PPF 0, TOUCH -10)
        # Subscribe Mod B (Arrivederci: EV +10, RENDER BEFORE +10)
        # Subscribe Mod C (MenuTouch: fallback TOUCH +20, acts as touch_dispatch caller)
        ev_trace: list[tuple[str, int]] = []
        render_trace: list[str] = []
        ppf_trace: list[int] = []
        touch_trace: list[tuple[str, int, int]] = []
        swallow_key_a = [False]
        swallow_touch_a = [False]

        def cb_ev_a(ev_id: int, _mgr: int, _ev: int, _notify: int, _user: int, _s1: int) -> int:
            ev_trace.append(("A", ev_id))
            return EVT_SWALLOW if swallow_key_a[0] else EVT_PASS

        def cb_ev_b(ev_id: int, _mgr: int, _ev: int, _notify: int, _user: int, _s1: int) -> int:
            ev_trace.append(("B", ev_id))
            return EVT_PASS

        def cb_ren_a_pre(_cmd: int, _recs: int, _cnt: int, _phase: int, _user: int, _s1: int) -> int:
            render_trace.append("A_PRE")
            return 0

        def cb_ren_b_pre(_cmd: int, _recs: int, _cnt: int, _phase: int, _user: int, _s1: int) -> int:
            render_trace.append("B_PRE")
            return 0

        def cb_ren_a_post(_cmd: int, _recs: int, _cnt: int, _phase: int, _user: int, _s1: int) -> int:
            render_trace.append("A_POST")
            return 0

        def cb_ppf_a(job: int, _user: int, *_: int) -> int:
            ppf_trace.append(job)
            return 0

        def cb_touch_a(kind: int, px: int, py: int, _rx: int, _ry: int, _user: int) -> int:
            touch_trace.append(("A", px, py))
            return EVT_SWALLOW if swallow_touch_a[0] else EVT_PASS

        def cb_touch_c(kind: int, px: int, py: int, _rx: int, _ry: int, _user: int) -> int:
            touch_trace.append(("C", px, py))
            return EVT_PASS

        self.assertGreater(h.i32(h.bus_call("ev_subscribe", owner_a, -10 & 0xFF, h.register_cb(cb_ev_a), 0)), 0)
        self.assertGreater(h.i32(h.bus_call("ev_subscribe", owner_b, 10, h.register_cb(cb_ev_b), 0)), 0)
        self.assertGreater(h.i32(h.bus_call("render_subscribe", owner_a, RENDER_BEFORE, 0, h.register_cb(cb_ren_a_pre), 0)), 0)
        self.assertGreater(h.i32(h.bus_call("render_subscribe", owner_b, RENDER_BEFORE, 10, h.register_cb(cb_ren_b_pre), 0)), 0)
        self.assertGreater(h.i32(h.bus_call("render_subscribe", owner_a, RENDER_AFTER, 0, h.register_cb(cb_ren_a_post), 0)), 0)
        self.assertGreater(h.i32(h.bus_call("ppf_subscribe", owner_a, 0, h.register_cb(cb_ppf_a), 0)), 0)
        self.assertGreater(h.i32(h.bus_call("touch_subscribe", owner_a, -10 & 0xFF, h.register_cb(cb_touch_a), 0)), 0)
        self.assertGreater(h.i32(h.bus_call("touch_subscribe", owner_c, 20, h.register_cb(cb_touch_c), 0)), 0)

        # All 3 hardware detours must now be patched
        self.assertNotEqual(bytes(h.m.mem_read(h.ev_va, 12)), ORIG_EV)
        self.assertNotEqual(bytes(h.m.mem_read(h.render_va, 12)), ORIG_RENDER)
        self.assertNotEqual(bytes(h.m.mem_read(h.ppf_va, 12)), ORIG_PPF)

        # 2. Event priority, PASS vs SWALLOW, and unswallowable H01 KEY_POWER_OFF (0x15010012)
        ev_obj = h.DATA + 0x7000
        mgr_ptr = h.DATA + 0x7040
        h.m.mem_write(ev_obj, struct.pack("<4I", 0, KEY_MENU_EVENT, 4, 1))
        h.fw_ev_calls.clear()
        ev_trace.clear()
        swallow_key_a[0] = False
        rc = h.call_at(h.ev_va, mgr_ptr, ev_obj, 1)
        self.assertEqual(ev_trace, [("A", KEY_MENU_EVENT), ("B", KEY_MENU_EVENT)])
        self.assertEqual(h.fw_ev_calls, [(mgr_ptr, ev_obj, 1)])
        self.assertEqual(rc, h.fw_ev_ret)

        # Mod A swallows normal key -> Mod B skipped, original EventManager::push NOT called
        h.fw_ev_calls.clear()
        ev_trace.clear()
        swallow_key_a[0] = True
        rc = h.call_at(h.ev_va, mgr_ptr, ev_obj, 1)
        self.assertEqual(ev_trace, [("A", KEY_MENU_EVENT)])
        self.assertEqual(h.fw_ev_calls, [])
        self.assertEqual(rc, 0)

        # H01 KEY_POWER_OFF (0x15010012): even with Mod A returning SWALLOW, BOTH A & B see it AND orig runs!
        h.m.mem_write(ev_obj, struct.pack("<4I", 0, KEY_POWER_OFF, 4, 1))
        h.fw_ev_calls.clear()
        ev_trace.clear()
        swallow_key_a[0] = True
        rc = h.call_at(h.ev_va, mgr_ptr, ev_obj, 1)
        self.assertEqual(ev_trace, [("A", KEY_POWER_OFF), ("B", KEY_POWER_OFF)])
        self.assertEqual(h.fw_ev_calls, [(mgr_ptr, ev_obj, 1)])
        self.assertEqual(rc, h.fw_ev_ret)

        # Render BEFORE/AFTER + PPF dispatch
        render_trace.clear()
        h.fw_render_calls.clear()
        h.call_at(h.render_va, 0x36000100, 0x36000200, 3)
        self.assertEqual(render_trace, ["A_PRE", "B_PRE", "A_POST"])
        self.assertEqual(h.fw_render_calls, [(0x36000100, 0x36000200, 3)])

        ppf_trace.clear()
        h.fw_ppf_calls.clear()
        job_ptr = h.DATA + 0x7080
        h.call_at(h.ppf_va, job_ptr)
        self.assertEqual(ppf_trace, [job_ptr])
        self.assertEqual(h.fw_ppf_calls, [job_ptr])

        # 3. In-memory touch_dispatch routing with ZERO filesystem .live_touch_cb
        self.assertNotIn("/tmp_bt/mods/.live_touch_cb", h.files)
        touch_trace.clear()
        swallow_touch_a[0] = False
        rc_pass = h.i32(h.bus_call("touch_dispatch", 1, 120, 440, 120, 440))
        self.assertEqual(rc_pass, EVT_PASS)
        self.assertEqual(touch_trace, [("A", 120, 440), ("C", 120, 440)])

        touch_trace.clear()
        swallow_touch_a[0] = True
        rc_swal = h.i32(h.bus_call("touch_dispatch", 1, 140, 440, 140, 440))
        self.assertEqual(rc_swal, EVT_SWALLOW)
        self.assertEqual(touch_trace, [("A", 140, 440)])
        self.assertNotIn("/tmp_bt/mods/.live_touch_cb", h.files)

        # 4. Arbitrary unload/reload: A off (B stays live, PPF reverts!), B off (EV & RENDER revert!), reload A
        h.log.clear()
        h.press_item(0)  # Turn Mod A OFF
        self.assertIn("bus_cleanup 00000005", h.log)
        # PPF had only Mod A -> immediately reverted to exact 12 original bytes
        self.assertEqual(bytes(h.m.mem_read(h.ppf_va, 12)), ORIG_PPF)
        # EV and RENDER still have Mod B -> MUST stay patched and dispatch to B!
        self.assertNotEqual(bytes(h.m.mem_read(h.ev_va, 12)), ORIG_EV)
        self.assertNotEqual(bytes(h.m.mem_read(h.render_va, 12)), ORIG_RENDER)
        ev_trace.clear()
        render_trace.clear()
        h.m.mem_write(ev_obj, struct.pack("<4I", 0, KEY_MENU_EVENT, 4, 1))
        h.call_at(h.ev_va, mgr_ptr, ev_obj, 1)
        h.call_at(h.render_va, 0x36000100, 0x36000200, 3)
        self.assertEqual(ev_trace, [("B", KEY_MENU_EVENT)])
        self.assertEqual(render_trace, ["B_PRE"])

        # Turn Mod B OFF -> EV and RENDER refcnt hit 0 -> exact 12 original bytes restored!
        h.log.clear()
        h.press_item(1)
        self.assertIn("bus_cleanup 00000002", h.log)
        self.assertEqual(bytes(h.m.mem_read(h.ev_va, 12)), ORIG_EV)
        self.assertEqual(bytes(h.m.mem_read(h.render_va, 12)), ORIG_RENDER)

        # Re-enable Mod A, subscribe EV, trigger reload A -> auto-cleans old owner & restores ORIG_EV!
        h.log.clear()
        h.press_item(0)
        owner_a2 = int([l for l in h.log if l.startswith("mod_on ")][0].split()[1], 16)
        self.assertGreater(h.i32(h.bus_call("ev_subscribe", owner_a2, -10 & 0xFF, h.register_cb(cb_ev_a), 0)), 0)
        self.assertNotEqual(bytes(h.m.mem_read(h.ev_va, 12)), ORIG_EV)
        h.files["/tmp_bt/mods/A_FilmSims.mod"] = mod_a_v2
        h.files["/tmp_bt/mlv2/reload"] = b"A_FilmSims.mod" + bytes([10])
        h.log.clear()
        h.open_menu()
        self.assertIn("bus_cleanup 00000001", h.log)
        self.assertTrue(any(l.startswith("reload_ok ") for l in h.log))
        self.assertEqual(bytes(h.m.mem_read(h.ev_va, 12)), ORIG_EV)

        # 5. Native widget ABI: static 4-arg get_widget(&err_out), set_label_text, set_widget_mode
        err_buf = h.DATA + 0x7100
        h.m.mem_write(err_buf, struct.pack("<I", 0xDEADBEEF))
        w_stl = h.bus_call("get_widget", 0x0004, 0x7E008000, 0x53460002, err_buf)
        self.assertEqual(w_stl, h.widget_ret)
        self.assertEqual(h.u32(err_buf), 0)
        self.assertEqual(h.widget_lookups[-1], (0x0004, 0x7E008000, 0x53460002))

        w_mov = h.bus_call("get_widget", 0x001D, 0x7E03A006, 0x53460002, err_buf)
        self.assertEqual(w_mov, h.widget_ret)
        self.assertEqual(h.widget_lookups[-1], (0x001D, 0x7E03A006, 0x53460002))

        txt_buf = h.DATA + 0x7200
        h.m.mem_write(txt_buf, b"Acros\0")
        h.texts.clear()
        self.assertEqual(h.i32(h.bus_call("set_label_text", w_stl, txt_buf)), 0)
        self.assertEqual(h.texts, [(w_stl, "Acros")])

        h.mode_calls.clear()
        self.assertEqual(h.i32(h.bus_call("set_widget_mode", w_stl, 0)), 0)
        self.assertEqual(h.i32(h.bus_call("set_widget_mode", w_stl, 3)), 0)
        self.assertEqual(h.mode_calls, [(w_stl, 0), (w_stl, 3)])

    def test_three_mod_coexistence_ilce_6400(self) -> None:
        self._run_three_mod_coexistence("ilce_6400")

    def test_three_mod_coexistence_a7c_203(self) -> None:
        self._run_three_mod_coexistence("a7c_203")

    def test_shipped_mods_zero_hook_collision(self) -> None:
        """Audit real shipped FilmSimulations, ArrivederciLive, and MenuTouchFull .mod binaries."""
        from src.a6400.mod_manager.smod import parse_smod

        root = Path(__file__).resolve().parents[1]
        v2_hdr = struct.Struct("<III32s6I")
        v2_hook = struct.Struct("<IBB2s16s16s")
        tgt_hdr = struct.Struct("<IHHII")
        tgt_entry = struct.Struct("<IIBBH")
        tgt_hook = struct.Struct("<24sIBBH16s16s")

        def extract_direct_hooks(data: bytes) -> list[tuple[str, int]]:
            magic, ver, flags, _, code_size, _, _, _, _, hook_count = v2_hdr.unpack_from(data, 0)
            self.assertEqual(magic, 0x444F4D53)
            self.assertEqual(ver, 2)
            hooks: list[tuple[str, int]] = []
            pos = v2_hdr.size
            for _ in range(hook_count):
                t_addr = v2_hook.unpack_from(data, pos)[0]
                hooks.append(("abs", t_addr))
                pos += v2_hook.size
            pos += code_size
            if flags & 4:
                _, nlib, nrel = struct.unpack_from("<IHH", data, pos)
                pos += 8 + nlib * 32 + nrel * 4 + 4
            if flags & 32:
                _, nitems, _, _, _ = struct.unpack_from("<IBBHI", data, pos)
                pos += 12 + nitems * 136 + 4
            if flags & 64:
                t_magic, t_cnt, _, _, _ = tgt_hdr.unpack_from(data, pos)
                self.assertEqual(t_magic, 0x31544754)
                pos += tgt_hdr.size
                for _ in range(t_cnt):
                    oril_b8, oril_bc, hc, pc, _ = tgt_entry.unpack_from(data, pos)
                    pos += tgt_entry.size
                    for _ in range(hc):
                        lib_raw, lib_off = tgt_hook.unpack_from(data, pos)[:2]
                        lib_name = lib_raw.split(b"\x00", 1)[0].decode("ascii", errors="replace")
                        hooks.append((f"tgt:{oril_b8:08x}:{oril_bc:08x}:{lib_name}", lib_off))
                        pos += tgt_hook.size
                    pos += pc * 32
            return hooks

        bus_zero_hook_mods = [
            "mods/film_sims/FilmSimulations.mod",
            "mods/ilce_7c_203/FilmSimulations.mod",
            "mods/ilce_7m3/FilmSimulations.mod",
            "mods/arri_isp/arrivederci/ArrivederciLive.mod",
        ]
        mtf_variants = [
            "mods/menu_touch_full/MenuTouchFull.mod",
            "mods/ilce_6400_8257/MenuTouchFull.mod",
            "mods/ilce_6400a/MenuTouchFull.mod",
            "mods/ilce_6100/MenuTouchFull.mod",
            "mods/ilce_7c_203/MenuTouchFull.mod",
            "mods/ilce_7m3/MenuTouchFull.mod",
        ]

        bus_hooks_union: set[tuple[str, int]] = set()
        for rel in bus_zero_hook_mods:
            mp = root / rel
            self.assertTrue(mp.is_file(), f"Missing shipped mod: {rel}")
            raw = mp.read_bytes()
            info = parse_smod(raw, filename=mp.name)
            self.assertTrue(info.has_bus, f"{rel} must set SMOD_V2_FLAG_BUS")
            self.assertEqual(info.hook_count, 0, f"{rel} must have 0 header hooks")
            direct = extract_direct_hooks(raw)
            self.assertEqual(direct, [], f"{rel} must have 0 direct/TGT1 firmware hooks")
            bus_hooks_union.update(direct)

        for rel in mtf_variants:
            mp = root / rel
            self.assertTrue(mp.is_file(), f"Missing MenuTouchFull variant: {rel}")
            raw = mp.read_bytes()
            info = parse_smod(raw, filename=mp.name)
            self.assertFalse(info.has_bus, f"{rel} must keep build-6 compatibility (has_bus=False)")
            mtf_hooks = set(extract_direct_hooks(raw))
            self.assertGreater(len(mtf_hooks), 0, f"{rel} should carry its touch hooks")
            self.assertEqual(
                mtf_hooks & bus_hooks_union,
                set(),
                f"{rel} shares a direct firmware hook with BUS1 mods",
            )


if __name__ == "__main__":
    unittest.main()
