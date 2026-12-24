"""Unicorn & SMOD v2 TGT1 verification for all universal utility mods."""
from __future__ import annotations

import struct
import unittest

import unicorn as uc
from unicorn import arm_const as A

from project_paths import PROJECT_ROOT
from src.a6400.mod_manager.smod import parse_smod

_V2_HDR = struct.Struct("<III32s6I")
_TGT_HDR = struct.Struct("<IHHII")
_TGT_ENTRY = struct.Struct("<IIBBH")
_TGT_HOOK = struct.Struct("<24sIBBH16s16s")
_TGT_WORD = struct.Struct("<I24sI")

ORIG_REL = bytes.fromhex("2de9f04788b04ff014080122")
ORIG_PRS = bytes.fromhex("2de9f04788b04ff014090122")
ORIG_TP = bytes.fromhex("2de9f04190b004af06460d46")


def _extract_tgt1(mod: bytes) -> tuple[int, list[dict[str, object]], bytearray, int, int, int, int]:
    magic, ver, flags, _, code_size, _, bss_size, on_off, off_off, hook_count = _V2_HDR.unpack_from(mod, 0)
    assert magic == 0x444F4D53 and ver == 2
    assert (flags & 64) != 0 and hook_count == 0
    pos = 68 + code_size
    code = bytearray(mod[68:pos])
    if flags & 4:  # skip RLC1 if ever present
        _, nlib, nrel = struct.unpack_from("<IHH", mod, pos)
        pos += 8 + nlib * 32 + nrel * 4 + 4
    if flags & 32:  # skip SMNU
        _, nitems, _, _, _ = struct.unpack_from("<IBBHI", mod, pos)
        pos += 12 + nitems * 136 + 4
    t_magic, t_cnt, _, bss_idx_off, _ = _TGT_HDR.unpack_from(mod, pos)
    assert t_magic == 0x31544754
    pos += _TGT_HDR.size
    targets = []
    for _ in range(t_cnt):
        ob8, obc, nh, nw, _ = _TGT_ENTRY.unpack_from(mod, pos)
        pos += _TGT_ENTRY.size
        hooks = []
        for _ in range(nh):
            lraw, loff, plen, foff, _, orig_b, tmpl_b = _TGT_HOOK.unpack_from(mod, pos)
            pos += _TGT_HOOK.size
            hooks.append((lraw.rstrip(b"\0").decode(), loff, plen, foff, orig_b[:plen], tmpl_b[:plen]))
        words = []
        for _ in range(nw):
            coff, lraw, val = _TGT_WORD.unpack_from(mod, pos)
            pos += _TGT_WORD.size
            words.append((coff, lraw.rstrip(b"\0").decode(), val))
        targets.append({"oril_b8": ob8, "oril_bc": obc, "hooks": hooks, "words": words})
    return bss_idx_off, targets, code, bss_size, on_off, off_off, flags


class TestUniversalModsUnicorn(unittest.TestCase):
    def test_all_eight_universal_mods_parse_and_have_unique_orils(self) -> None:
        expected = [
            ("mods/menu_touch_full/MenuTouchFull.mod", 6, False, False),
            ("mods/mods_tab_look/ModsTabLook.mod", 6, False, False),
            ("mods/rear_lcd_60fps/RearLcd60fps.mod", 6, False, False),
            ("mods/bitrate_boost/BitrateBoost.mod", 6, True, False),
            ("mods/slog3_ext/SLog3Ext.mod", 6, False, True),
            ("mods/movie_nr/MovieNR.mod", 5, True, False),
            ("mods/cine422/Cine422.mod", 5, True, False),
            ("mods/dcv_soft/DcvSoft.mod", 6, False, False),
        ]
        for rel, n_tgt, want_smnu, want_excl in expected:
            data = (PROJECT_ROOT / rel).read_bytes()
            info = parse_smod(data, filename=rel.rsplit("/", 1)[-1])
            self.assertEqual(info.version, 2, rel)
            self.assertTrue(info.has_targets, rel)
            self.assertEqual(info.hook_count, 0, rel)
            self.assertEqual(bool(info.flags & 32), want_smnu, rel)
            self.assertEqual(info.has_excl, want_excl, rel)
            _bss_off, targets, _, _, _, _, _ = _extract_tgt1(data)
            self.assertEqual(len(targets), n_tgt, rel)
            orils = [(t["oril_b8"], t["oril_bc"]) for t in targets]
            self.assertEqual(len(set(orils)), n_tgt, f"duplicate ORIL in {rel}")
            self.assertNotIn((0, 0), orils, rel)

    def test_menu_touch_full_universal_all_six_targets_in_unicorn(self) -> None:
        mod = (PROJECT_ROOT / "mods/menu_touch_full/MenuTouchFull.mod").read_bytes()
        bss_idx_off, targets, raw_code, bss_size, on_off, off_off, _ = _extract_tgt1(mod)
        self.assertEqual(bss_idx_off, 644)
        self.assertEqual(bss_size, 648)
        self.assertEqual(len(targets), 6)

        lib_bases = {
            "libObj.so": 0x10000000,
            "viewUnified2.so": 0x20000000,
            "CautionConfig.so": 0x30000000,
        }
        MOD_BASE = 0x40000000
        STACK = 0x50000000
        STOP = 0x5F000000

        for tidx, tgt in enumerate(targets):
            code = bytearray(raw_code)
            for coff, lib_name, val in tgt["words"]:
                base = lib_bases[lib_name] if lib_name else 0
                struct.pack_into("<I", code, coff, (base + val) & 0xFFFFFFFF)

            m = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
            m.mem_map(MOD_BASE, (len(code) + bss_size + 0x1FFF) & ~0xFFF)
            m.mem_write(MOD_BASE, bytes(code))
            m.mem_write(MOD_BASE + len(code) + bss_idx_off, struct.pack("<I", tidx))
            m.mem_map(STACK - 0x8000, 0x8000)
            m.mem_map(STOP, 0x1000)

            mapped_pages: set[int] = set()
            for lib_name, loff, _plen, foff, orig_b, tmpl_b in tgt["hooks"]:
                hook_va = lib_bases[lib_name] + loff
                for p_off in (0, 0x1000):
                    pg = (hook_va & ~0xFFF) + p_off
                    if pg not in mapped_pages:
                        m.mem_map(pg, 0x1000)
                        mapped_pages.add(pg)
                # Write firmware continuation after 12-byte prologue
                if orig_b == ORIG_REL or orig_b == ORIG_PRS:
                    ret = 0x5A if orig_b == ORIG_REL else 0x6B
                    m.mem_write(hook_va + 12, bytes([0x08, 0xB0, ret, 0x20, 0xBD, 0xE8, 0xF0, 0x87]))
                else:
                    assert orig_b == ORIG_TP
                    m.mem_write(hook_va + 12, bytes([0x10, 0xB0, 0x7C, 0x20, 0xBD, 0xE8, 0xF0, 0x81]))
                patch = bytearray(tmpl_b)
                if foff != 0xFF:
                    cur = struct.unpack_from("<I", patch, foff)[0]
                    struct.pack_into("<I", patch, foff, (cur + MOD_BASE) & 0xFFFFFFFF)
                m.mem_write(hook_va, bytes(patch))

            def call(addr: int, a0: int = 0, a1: int = 0) -> int:
                m.reg_write(A.UC_ARM_REG_SP, STACK)
                m.reg_write(A.UC_ARM_REG_LR, STOP | 1)
                m.reg_write(A.UC_ARM_REG_R0, a0)
                m.reg_write(A.UC_ARM_REG_R1, a1)
                m.emu_start(addr, STOP, count=50000)
                return int(m.reg_read(A.UC_ARM_REG_R0))

            # Before ON: hooks forward to firmware continuation cleanly
            h0_va = lib_bases[tgt["hooks"][0][0]] + tgt["hooks"][0][1]
            h1_va = lib_bases[tgt["hooks"][1][0]] + tgt["hooks"][1][1]
            self.assertEqual(call(h0_va | 1, 0x1234, 0), 0x5A)
            self.assertEqual(call(h1_va | 1, 0x1234, 0), 0x6B)

            # ON lifecycle: magic/version/enabled published cleanly
            call(MOD_BASE + on_off, 1)
            magic, ver, enabled = struct.unpack_from("<III", bytes(m.mem_read(MOD_BASE + len(code), 12)))
            self.assertEqual(magic, 0x4D544632)  # "MTF2"
            self.assertEqual(ver, 2)
            self.assertEqual(enabled, 2)

            # OFF lifecycle: clears enabled and restores forwarding
            call(MOD_BASE + off_off, 0)
            _, _, enabled_off = struct.unpack_from("<III", bytes(m.mem_read(MOD_BASE + len(code), 12)))
            self.assertEqual(enabled_off, 0)
            self.assertEqual(call(h0_va | 1, 0x1234, 0), 0x5A)


if __name__ == "__main__":
    unittest.main()
