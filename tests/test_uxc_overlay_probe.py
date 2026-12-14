#!/usr/bin/env python3
"""Unit and live-firmware contract tests for tools.research.uxc_overlay_probe (E9905)."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import tempfile
import unittest

from tools.research import uxc_overlay_probe as probe

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCAL_A6400_LIBOBJ = (
    REPO_ROOT
    / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked"
    / "0700_part_image/dev/nflasha15_unpacked/lib/libObj.so"
)
LOCAL_A6400_XDB = (
    REPO_ROOT
    / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked"
    / "0700_part_image/dev/nflasha15_unpacked/share/app/global.xdb"
)


def _build_synthetic_elf32(
    symbols: dict[str, int],
    *,
    uxc_lit_va: int,
    uxc_lit_val: int,
    lru_va: int,
    lru_hw0: int,
    lru_hw1: int,
) -> bytes:
    """Build a minimal valid ELF32 LE binary with one PT_LOAD, .dynstr, and .dynsym."""
    # Map a 16 KiB PT_LOAD window at base_va covering both uxc_lit_va and lru_va.
    # For synthetic test, place both inside [0x1000, 0x3000) via compact offsets.
    base_va = min(uxc_lit_va, lru_va) & ~0xFFF
    span = max(uxc_lit_va, lru_va) - base_va + 0x100
    file_off_code = 0x100
    code = bytearray(span)
    struct.pack_into("<I", code, uxc_lit_va - base_va, uxc_lit_val)
    struct.pack_into("<HH", code, lru_va - base_va, lru_hw0, lru_hw1)

    # Build .dynstr and .dynsym
    strtab = bytearray(b"\x00")
    symtab = bytearray(16)  # STN_UNDEF
    for name, val in symbols.items():
        name_off = len(strtab)
        strtab.extend(name.encode("ascii") + b"\x00")
        symtab.extend(struct.pack("<IIIBBH", name_off, val, 16, 0x12, 0, 1))

    dynstr_off = file_off_code + len(code)
    dynsym_off = (dynstr_off + len(strtab) + 3) & ~3
    shoff = (dynsym_off + len(symtab) + 3) & ~3

    buf = bytearray(shoff + 4 * 40)
    # ELF32 header (52 bytes)
    e_ident = b"\x7fELF\x01\x01\x01" + b"\x00" * 9
    struct.pack_into(
        "<16sHHIIIIIHHHHHH",
        buf,
        0,
        e_ident,
        3,       # ET_DYN
        40,      # EM_ARM
        1,       # EV_CURRENT
        0,       # e_entry
        52,      # e_phoff
        shoff,   # e_shoff
        0,       # e_flags
        52,      # e_ehsize
        32,      # e_phentsize
        1,       # e_phnum
        40,      # e_shentsize
        4,       # e_shnum
        0,       # e_shstrndx
    )
    # One PT_LOAD program header at offset 52 (32 bytes)
    struct.pack_into(
        "<IIIIIIII",
        buf,
        52,
        1,              # PT_LOAD
        file_off_code,  # p_offset
        base_va,        # p_vaddr
        base_va,        # p_paddr
        len(code),      # p_filesz
        len(code),      # p_memsz
        5,              # PF_R | PF_X
        0x1000,         # p_align
    )
    buf[file_off_code : file_off_code + len(code)] = code
    buf[dynstr_off : dynstr_off + len(strtab)] = strtab
    buf[dynsym_off : dynsym_off + len(symtab)] = symtab

    # Section headers: 0=NULL, 1=.text, 2=.dynstr (SHT_STRTAB=3), 3=.dynsym (SHT_DYNSYM=11, sh_link=2)
    struct.pack_into("<IIIIIIIIII", buf, shoff + 40, 0, 1, 6, base_va, file_off_code, len(code), 0, 0, 4, 0)
    struct.pack_into("<IIIIIIIIII", buf, shoff + 80, 0, 3, 2, 0, dynstr_off, len(strtab), 0, 0, 1, 0)
    struct.pack_into("<IIIIIIIIII", buf, shoff + 120, 0, 11, 2, 0, dynsym_off, len(symtab), 2, 1, 4, 16)
    return bytes(buf)


def _build_synthetic_xdb(entries: list[tuple[int, str]]) -> bytes:
    """Build a minimal uxa\x07 global.xdb blob."""
    buf = bytearray(b"uxa\x07" + b"\x00" * 12)
    for group_idx, fname in entries:
        buf.extend(struct.pack("<HHII", 0x0009, group_idx, 0x00002001, 0))
        buf.append(0x80)
        buf.extend(fname.encode("ascii") + b"\x00")
    return bytes(buf)


class TestUxcOverlayProbe(unittest.TestCase):
    def test_cross_body_contract_invariants(self) -> None:
        self.assertEqual(
            set(probe.CROSS_BODY_WIDGET_CONTRACTS),
            {"ilce_6400_200", "ilce_7c_203", "ilce_7m3_404"},
        )
        shas = set()
        for body_id, c in probe.CROSS_BODY_WIDGET_CONTRACTS.items():
            self.assertEqual(len(c.libobj_sha256), 64)
            shas.add(c.libobj_sha256)
            # Exported Thumb entry points must have bit 0 set
            for field_name, _ in probe.DYNSYM_FIELDS:
                va = getattr(c, field_name)
                self.assertEqual(va & 1, 1, f"{body_id}.{field_name} missing Thumb bit")
            # Verified cross-body libra relative deltas must hold identically on all 3 bodies
            self.assertEqual(c.libra_open_archive_from_disk - c.libra_parse_xdb, probe.LIBRA_DELTA_OPEN_FROM_DISK)
            self.assertEqual(c.libra_uxc_magic_lit_va - c.libra_parse_xdb, probe.LIBRA_DELTA_UXC_MAGIC_LIT)
            self.assertEqual(c.libra_get_archive - c.libra_parse_xdb, probe.LIBRA_DELTA_GET_ARCHIVE)
            self.assertEqual(c.libra_cache_insert - c.libra_db_setdb, probe.LIBRA_DELTA_CACHE_INSERT)
            self.assertEqual(c.libra_cache_lookup - c.libra_db_setdb, probe.LIBRA_DELTA_CACHE_LOOKUP)
            self.assertEqual(c.libra_cache_release - c.libra_db_setdb, probe.LIBRA_DELTA_CACHE_RELEASE)
            self.assertEqual(c.libra_lru_cmp7_va - c.libra_db_setdb, probe.LIBRA_DELTA_LRU_CMP7)
        self.assertEqual(len(shas), 3)

    def test_uxc_widget_class_and_prop_constants(self) -> None:
        self.assertEqual(probe.UXC_WIDGET_CLASSES["GEN_Panel_Wrapper"]["class_hash"], 0x43C8F9BB)
        self.assertEqual(probe.UXC_WIDGET_CLASSES["GEN_Label_Wrapper"]["class_hash"], 0x76F0B37A)
        self.assertEqual(probe.UXC_WIDGET_CLASSES["GEN_Label_Wrapper"]["embedded_offset"], 0x1D8)
        self.assertEqual(probe.UXC_WIDGET_CLASSES["GEN_Label_Wrapper"]["vtable_set_text_direct"], 0x1AC)
        self.assertEqual(probe.UXC_PROPERTY_IDS["Position"]["prop_id"], 0x0422571B)
        self.assertEqual(probe.UXC_PROPERTY_IDS["Size"]["prop_id"], 0x5580021F)
        self.assertEqual(probe.UXC_PROPERTY_IDS["DispState"]["prop_id"], 0xA7394CC3)
        self.assertEqual(probe.UXC_PROPERTY_IDS["PanelColorResId"]["prop_id"], 0x9234BDC3)
        self.assertEqual(probe.UXC_PROPERTY_IDS["LabelTextResId"]["prop_id"], 0x905A43E0)

    def test_runtime_caching_verdict_fields(self) -> None:
        v = probe.runtime_caching_verdict()
        self.assertEqual(v["lru_cache_slots"], 8)
        self.assertTrue(v["sd_boot_bind_mount_works"])
        self.assertTrue(v["post_boot_bind_mount_works_for_unloaded_views"])
        self.assertFalse(v["post_boot_bind_mount_works_for_cached_views"])
        self.assertTrue(v["mlbus_uxc_override_required_for_hot_reload"])

    def test_parse_global_xdb_groups_and_fail_closed(self) -> None:
        raw = _build_synthetic_xdb([
            (0x0004, "viewStlrec.uxc"),
            (0x001D, "viewmovierecpatch.uxc"),
            (0x004C, "viewSettingMenu.uxc"),
        ])
        groups = probe.parse_global_xdb_groups(raw)
        self.assertEqual(groups["viewStlrec.uxc"], 0x0004)
        self.assertEqual(groups["viewmovierecpatch.uxc"], 0x001D)
        self.assertEqual(groups["viewSettingMenu.uxc"], 0x004C)
        self.assertEqual(0x7E000000 | (groups["viewStlrec.uxc"] << 13), 0x7E008000)
        self.assertEqual(0x7E000000 | (groups["viewmovierecpatch.uxc"] << 13), 0x7E03A000)
        self.assertEqual(0x7E000000 | (groups["viewSettingMenu.uxc"] << 13), 0x7E098000)

        with self.assertRaises(ValueError):
            probe.parse_global_xdb_groups(b"BAD!000000000000")

    def test_synthetic_libobj_verification_pass_and_fail_closed(self) -> None:
        c = probe.CROSS_BODY_WIDGET_CONTRACTS["ilce_6400_200"]
        syms = {mangled: getattr(c, field_name) for field_name, mangled in probe.DYNSYM_FIELDS}
        elf_ok = _build_synthetic_elf32(
            syms,
            uxc_lit_va=c.libra_uxc_magic_lit_va,
            uxc_lit_val=probe.UXC_MAGIC_U32,
            lru_va=c.libra_lru_cmp7_va,
            lru_hw0=0x2B07,
            lru_hw1=0xD90C,
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "libObj.so"
            p.write_bytes(elf_ok)
            # Fail-closed SHA-256 mismatch when check_sha256=True (default)
            with self.assertRaises(ValueError):
                probe.verify_libobj_contract(p, "ilce_6400_200", check_sha256=True)
            # Structural verification passes when check_sha256=False
            res = probe.verify_libobj_contract(p, "ilce_6400_200", check_sha256=False)
            self.assertTrue(res["ok"])
            self.assertTrue(res["libra_checks"]["uxc_magic_lit_ok"])
            self.assertTrue(res["libra_checks"]["lru_cmp7_ok"])

            # Mutated LRU instruction fails closed
            elf_bad_lru = _build_synthetic_elf32(
                syms,
                uxc_lit_va=c.libra_uxc_magic_lit_va,
                uxc_lit_val=probe.UXC_MAGIC_U32,
                lru_va=c.libra_lru_cmp7_va,
                lru_hw0=0x2B0F,  # wrong immediate (#15 instead of #7)
                lru_hw1=0xD90C,
            )
            p.write_bytes(elf_bad_lru)
            res_bad = probe.verify_libobj_contract(p, "ilce_6400_200", check_sha256=False)
            self.assertFalse(res_bad["ok"])
            self.assertFalse(res_bad["libra_checks"]["lru_cmp7_ok"])

    def test_cli_json_output_lf_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            xdb_p = Path(tmp) / "global.xdb"
            xdb_p.write_bytes(
                _build_synthetic_xdb([
                    (0x0004, "viewStlrec.uxc"),
                    (0x001D, "viewmovierecpatch.uxc"),
                    (0x004C, "viewSettingMenu.uxc"),
                ])
            )
            out_p = Path(tmp) / "receipt.json"
            rc = probe.main(["--xdb", str(xdb_p), "--out", str(out_p)])
            self.assertEqual(rc, 0)
            raw = out_p.read_bytes()
            self.assertNotIn(b"\r", raw)
            doc = json.loads(raw.decode("utf-8"))
            self.assertTrue(doc["ok"])
            self.assertEqual(doc["xdb_verification"]["total_entries"], 3)

    @unittest.skipUnless(
        LOCAL_A6400_LIBOBJ.exists() and LOCAL_A6400_XDB.exists(),
        "Local ILCE-6400 firmware not present in this checkout",
    )
    def test_real_a6400_libobj_and_xdb(self) -> None:
        rep = probe.build_probe_report(
            libobj_paths={"ilce_6400_200": LOCAL_A6400_LIBOBJ},
            xdb_path=LOCAL_A6400_XDB,
        )
        self.assertTrue(rep["ok"])
        self.assertTrue(rep["bodies_verified"]["ilce_6400_200"]["sha256_match"])
        self.assertEqual(rep["xdb_verification"]["total_entries"], 189)


if __name__ == "__main__":
    unittest.main()
