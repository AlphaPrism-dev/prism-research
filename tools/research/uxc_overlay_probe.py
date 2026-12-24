#!/usr/bin/env python3
"""Cross-body native widget/UXC contract verifier & .uxc runtime caching lifecycle probe (E9905).

Verifies [O] evidence directly against canonical BIONZ X ``libObj.so`` binaries
(ILCE-6400 2.00, ILCE-7C 2.03, ILCE-7M3 4.04) and ``global.xdb`` / ``.uxc`` scene
containers without requiring a live camera:

1. Cross-body ``libObj.so`` native widget API VAs (``WidgetLayouter::getWidget``,
   ``LayoutConverter::getWidget``, ``WidgetSystem::sys_getInstance``,
   ``WidgetSystem::getWidget``, ``GEN_Label::setTextDirect``,
   ``Widget::setMode`` virtual thunk & base implementation, ``Widget::getMode``).
2. Verified ``viewUnified2.so`` layoutable widget ``class_hash`` and ``prop_id``
   contracts (``0x43c8f9bb`` ``GEN_Panel`` wrapper, ``0x76f0b37a`` ``GEN_Label``
   wrapper with embedded ``GEN_Label`` at ``this + 0x1d8`` and ``vtable[+0x1ac]``
   ``setTextDirect`` thunk).
3. ``libra`` ``ResourceManager`` ``.uxc`` runtime loading & 8-slot LRU cache
   lifecycle (``setDatabase`` -> ``getArchive`` -> ``cacheLookup`` ->
   ``openArchiveFromDisk`` -> ``posixOpen`` -> ``cacheRelease`` ``cmp r3, #7``).

Usage::

    python -m tools.research.uxc_overlay_probe \
        --libobj <path/to/libObj.so> --body ilce_6400_200 \
        --xdb <path/to/global.xdb> \
        --out artifacts/analysis/uxcscn/e9905_uxc_overlay_probe.json
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
from typing import Any


@dataclass(frozen=True)
class BodyWidgetContract:
    """Verified [O] libObj.so native widget & libra cache-lifecycle VAs for one body."""

    body_id: str
    display_name: str
    libobj_sha256: str
    # Exported .dynsym Thumb entry points (bit 0 = 1)
    widget_layouter_get_widget: int
    layout_converter_get_widget: int
    widget_system_get_instance: int
    widget_system_get_widget: int
    gen_label_set_text_direct: int
    widget_set_mode_virtual: int
    widget_set_mode_base: int
    widget_get_mode: int
    resmgr_get_instance: int
    resmgr_set_database: int
    # Internal (non-exported) VAs (even code address, Thumb)
    widget_layouter_get_singleton: int
    resmgr_setdb_impl: int
    libra_db_setdb: int
    libra_parse_xdb: int
    libra_open_archive_from_disk: int
    libra_get_archive: int
    libra_cache_lookup: int
    libra_cache_insert: int
    libra_cache_release: int
    libra_uxc_magic_lit_va: int
    libra_lru_cmp7_va: int


# Verified [O] relative deltas within libra archive/cache manager across all 3 bodies:
LIBRA_DELTA_OPEN_FROM_DISK = -0x2B8  # relative to libra_parse_xdb
LIBRA_DELTA_UXC_MAGIC_LIT = 0x310    # relative to libra_parse_xdb
LIBRA_DELTA_GET_ARCHIVE = 0x374      # relative to libra_parse_xdb
LIBRA_DELTA_CACHE_INSERT = 0x76E     # relative to libra_db_setdb
LIBRA_DELTA_CACHE_LOOKUP = 0x78A     # relative to libra_db_setdb
LIBRA_DELTA_CACHE_RELEASE = 0xBB6    # relative to libra_db_setdb
LIBRA_DELTA_LRU_CMP7 = 0xBF0         # relative to libra_db_setdb
LIBRA_LRU_CACHE_CAPACITY = 8         # cmp r3, #7; bls (evict oldest when count > 7)

UXC_MAGIC_U32 = 0x07637875  # b"uxc\x07"
UXD_MAGIC_U32 = 0x07647875  # b"uxd\x07"
UXA_MAGIC_BYTES = b"uxa\x07"

CROSS_BODY_WIDGET_CONTRACTS: dict[str, BodyWidgetContract] = {
    "ilce_6400_200": BodyWidgetContract(
        body_id="ilce_6400_200",
        display_name="ILCE-6400 2.00 (8.2.5.7)",
        libobj_sha256="60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1",
        widget_layouter_get_widget=0x005CA857,
        layout_converter_get_widget=0x005C8F21,
        widget_system_get_instance=0x005F0DA9,
        widget_system_get_widget=0x005F19F9,
        gen_label_set_text_direct=0x003C8947,
        widget_set_mode_virtual=0x005ED9A1,
        widget_set_mode_base=0x005ED545,
        widget_get_mode=0x005ED989,
        resmgr_get_instance=0x005E9FDD,
        resmgr_set_database=0x005EA0DD,
        widget_layouter_get_singleton=0x005CA2A0,
        resmgr_setdb_impl=0x0079EC10,
        libra_db_setdb=0x007A8418,
        libra_parse_xdb=0x0079D980,
        libra_open_archive_from_disk=0x0079D6C8,
        libra_get_archive=0x0079DCF4,
        libra_cache_lookup=0x007A8BA2,
        libra_cache_insert=0x007A8B86,
        libra_cache_release=0x007A8FCE,
        libra_uxc_magic_lit_va=0x0079DC90,
        libra_lru_cmp7_va=0x007A9008,
    ),
    "ilce_7c_203": BodyWidgetContract(
        body_id="ilce_7c_203",
        display_name="ILCE-7C 2.03",
        libobj_sha256="a05b335ef505cc830d1f7fbead792eca4e77dbdb4e642d2225bd9983201ddfa8",
        widget_layouter_get_widget=0x005F05EF,
        layout_converter_get_widget=0x005EECB9,
        widget_system_get_instance=0x00617025,
        widget_system_get_widget=0x00617C79,
        gen_label_set_text_direct=0x0011556F,
        widget_set_mode_virtual=0x00613C1D,
        widget_set_mode_base=0x006137C1,
        widget_get_mode=0x00613C05,
        resmgr_get_instance=0x00610259,
        resmgr_set_database=0x00610359,
        widget_layouter_get_singleton=0x005F0038,
        resmgr_setdb_impl=0x00854908,
        libra_db_setdb=0x0085E110,
        libra_parse_xdb=0x00853678,
        libra_open_archive_from_disk=0x008533C0,
        libra_get_archive=0x008539EC,
        libra_cache_lookup=0x0085E89A,
        libra_cache_insert=0x0085E87E,
        libra_cache_release=0x0085ECC6,
        libra_uxc_magic_lit_va=0x00853988,
        libra_lru_cmp7_va=0x0085ED00,
    ),
    "ilce_7m3_404": BodyWidgetContract(
        body_id="ilce_7m3_404",
        display_name="ILCE-7M3 4.04",
        libobj_sha256="1117453a969c9dedeb9bf6b006514fd9c2644a79085590a797189df109d64d23",
        widget_layouter_get_widget=0x005BC42F,
        layout_converter_get_widget=0x005BAAF9,
        widget_system_get_instance=0x005E5DC1,
        widget_system_get_widget=0x005E6A11,
        gen_label_set_text_direct=0x0010D26B,
        widget_set_mode_virtual=0x005E29B9,
        widget_set_mode_base=0x005E255D,
        widget_get_mode=0x005E29A1,
        resmgr_get_instance=0x005DEFF5,
        resmgr_set_database=0x005DF0F5,
        widget_layouter_get_singleton=0x005BBE78,
        resmgr_setdb_impl=0x008170E8,
        libra_db_setdb=0x008208F0,
        libra_parse_xdb=0x00815E58,
        libra_open_archive_from_disk=0x00815BA0,
        libra_get_archive=0x008161CC,
        libra_cache_lookup=0x0082107A,
        libra_cache_insert=0x0082105E,
        libra_cache_release=0x008214A6,
        libra_uxc_magic_lit_va=0x00816168,
        libra_lru_cmp7_va=0x008214E0,
    ),
}

DYNSYM_FIELDS: tuple[tuple[str, str], ...] = (
    ("widget_layouter_get_widget", "_ZN2ux6wgtlay14WidgetLayouter9getWidgetEjjjRNS0_9ErrorCodeE"),
    ("layout_converter_get_widget", "_ZN2ux6wgtlay15LayoutConverter9getWidgetEj"),
    ("widget_system_get_instance", "_ZN2ux6wgtsys12WidgetSystem15sys_getInstanceEv"),
    ("widget_system_get_widget", "_ZNK2ux6wgtsys12WidgetSystem9getWidgetERKNS_4core2IDE"),
    ("gen_label_set_text_direct", "_ZN9GEN_Label13setTextDirectEPKc"),
    ("widget_set_mode_virtual", "_ZN2ux6wgtsys6Widget7setModeENS1_10WidgetModeE"),
    ("widget_set_mode_base", "_ZN2ux6wgtsys6Widget7setModeENS0_10WidgetModeE"),
    ("widget_get_mode", "_ZNK2ux6wgtsys6Widget7getModeEv"),
    ("resmgr_get_instance", "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv"),
    ("resmgr_set_database", "_ZN2ux6resmgr15ResourceManager11setDatabaseEPKc"),
)

# Verified [O] UXC widget classes from viewUnified2.so (ILCE-6400 2.00) & libObj.so:
UXC_WIDGET_CLASSES: dict[str, dict[str, Any]] = {
    "GEN_Panel_Wrapper": {
        "class_hash": 0x43C8F9BB,
        "style_hash": 0x00000000,
        "sub_flags": 0x00,
        "embedded_widget": "GEN_Panel",
        "embedded_offset": 0x1D8,
        "ctor_va_a6400_vu2": 0x005C65CC,
        "apply_props_va_a6400_vu2": 0x003D8270,
        "vtable_set_mode": 0x18,
        "vtable_set_color": 0x1B0,
    },
    "GEN_Label_Wrapper": {
        "class_hash": 0x76F0B37A,
        "style_hash": 0x00000000,
        "sub_flags": 0x00,
        "embedded_widget": "GEN_Label",
        "embedded_offset": 0x1D8,
        "ctor_va_a6400_vu2": 0x00587874,
        "apply_props_va_a6400_vu2": 0x003DB8B4,
        "vtable_set_mode": 0x18,
        "vtable_set_text_direct": 0x1AC,
        "vtable_set_text_resid": 0x1B0,
        "vtable_set_font_size": 0x1B4,
        "vtable_set_font_style": 0x1B8,
        "vtable_set_halign": 0x1BC,
        "vtable_set_valign": 0x1C0,
    },
    "PAS_Icon": {
        "class_hash": 0x5F07F17D,
        "style_hash": 0x00000000,
        "sub_flags": 0x00,
        "embedded_widget": "PAS_Icon",
    },
    "LayoutRoot_Structural": {
        "class_hash": 0x1A5A41F5,
        "style_hash": 0x00000000,
        "sub_flags": 0x00,
        "owner": "libObj.so",
    },
    "LayoutSlot_Structural": {
        "class_hash": 0x169A28B3,
        "style_hash": 0x00000000,
        "sub_flags": 0x00,
        "owner": "libObj.so",
    },
}

# Verified [O] UXC property IDs from viewUnified2.so 0x3db8b4 & 0x3d8270:
UXC_PROPERTY_IDS: dict[str, dict[str, Any]] = {
    "Position": {"prop_id": 0x0422571B, "argc": 1, "value_type": "vec2(0x0e)[q16,q16]", "setter": "Widget::setLocalPos"},
    "Size": {"prop_id": 0x5580021F, "argc": 2, "value_type": "q16(0x08), q16(0x08)", "setter": "Widget::setSize"},
    "DispState": {"prop_id": 0xA7394CC3, "argc": 1, "value_type": "u8(0x11) 0|1", "setter": "LayoutableWidgetBase::setDispState"},
    "DispLevel": {"prop_id": 0x409B0B1F, "argc": 1, "value_type": "ref(0x90)", "setter": "LayoutableWidgetBaseCustom::setDispLevel"},
    "FilterAlpha": {"prop_id": 0x72DC12E4, "argc": 1, "value_type": "u8", "setter": "Widget::setFilterAlpha"},
    "ViewTypeId": {"prop_id": 0x00ED7599, "argc": 1, "value_type": "enum/u32", "setter": "vtable[+0x198]"},
    "PanelColorResId": {"prop_id": 0x9234BDC3, "argc": 1, "value_type": "ref(0x8d)", "setter": "GEN_Panel::setColor"},
    "LabelTextResId": {"prop_id": 0x905A43E0, "argc": 1, "value_type": "ref(0x8d)", "setter": "GEN_Label::setText"},
    "LabelFontSize": {"prop_id": 0xBFAD4621, "argc": 1, "value_type": "ref(0x8d)", "setter": "GEN_Label::setFontSize"},
    "LabelFontStyle": {"prop_id": 0x410D7649, "argc": 1, "value_type": "ref(0x8d)", "setter": "GEN_Label::setFontStyle"},
    "LabelHAlign": {"prop_id": 0x6C0ACFDB, "argc": 1, "value_type": "ref(0x8d)", "setter": "GEN_Label::setHorizontalAlign"},
    "LabelVAlign": {"prop_id": 0x25CECB0F, "argc": 1, "value_type": "ref(0x90)", "setter": "GEN_Label::setVerticalAlign"},
}

# Verified [O] global.xdb group-index -> 0x7e scene res_id base (0x7e000000 | (group_idx << 13)):
UXC_TARGET_CONTAINERS: dict[str, dict[str, Any]] = {
    "viewStlrec.uxc": {"xdb_group_index": 0x0004, "res_id_base": 0x7E008000, "scene_records_a6400": 24},
    "viewmovierecpatch.uxc": {"xdb_group_index": 0x001D, "res_id_base": 0x7E03A000, "scene_records_a6400": 34},
    "viewSettingMenu.uxc": {"xdb_group_index": 0x004C, "res_id_base": 0x7E098000, "scene_records_a6400": 17},
}


def parse_elf32_dynsym(elf_bytes: bytes) -> dict[str, int]:
    """Minimal stdlib-only ELF32 little-endian .dynsym parser (name -> st_value)."""
    if len(elf_bytes) < 52 or elf_bytes[:4] != b"\x7fELF":
        raise ValueError("Not an ELF binary")
    if elf_bytes[4] != 1 or elf_bytes[5] != 1:
        raise ValueError("Expected ELF32 little-endian")
    e_shoff = struct.unpack_from("<I", elf_bytes, 32)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", elf_bytes, 46)
    if e_shoff == 0 or e_shnum == 0:
        raise ValueError("ELF has no section header table")

    sections: list[tuple[int, int, int, int, int]] = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        sh_name, sh_type, _flags, _addr, sh_offset, sh_size, sh_link = struct.unpack_from(
            "<IIIIIII", elf_bytes, off
        )
        sections.append((sh_name, sh_type, sh_offset, sh_size, sh_link))

    # Locate SHT_DYNSYM (type 11)
    dynsym_sec = None
    for sec in sections:
        if sec[1] == 11:
            dynsym_sec = sec
            break
    if dynsym_sec is None:
        raise ValueError("ELF has no .dynsym section")

    _, _, sym_off, sym_size, str_idx = dynsym_sec
    _, _, str_off, str_size, _ = sections[str_idx]
    strtab = elf_bytes[str_off : str_off + str_size]

    out: dict[str, int] = {}
    for pos in range(sym_off, sym_off + sym_size, 16):
        st_name, st_value, _st_size, _st_info, _st_other, st_shndx = struct.unpack_from(
            "<IIIBBH", elf_bytes, pos
        )
        if st_shndx == 0 or st_value == 0:
            continue
        end = strtab.find(b"\x00", st_name)
        if end < 0:
            continue
        name = strtab[st_name:end].decode("ascii", errors="ignore")
        if name:
            out[name] = st_value
    return out


def va_to_file_offset_elf32(elf_bytes: bytes, va: int) -> int:
    """Translate an ELF32 virtual address to a file offset using PT_LOAD segments."""
    if len(elf_bytes) < 52 or elf_bytes[:4] != b"\x7fELF":
        raise ValueError("Not an ELF binary")
    e_phoff = struct.unpack_from("<I", elf_bytes, 28)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", elf_bytes, 42)
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_offset, p_vaddr, _p_paddr, p_filesz = struct.unpack_from("<IIIII", elf_bytes, off)
        if p_type == 1 and p_vaddr <= va < p_vaddr + p_filesz:
            return va - p_vaddr + p_offset
    raise ValueError(f"VA 0x{va:08x} is not mapped in any PT_LOAD segment")


def parse_global_xdb_groups(xdb_bytes: bytes) -> dict[str, int]:
    """Parse ``uxa\x07`` ``global.xdb`` entries into ``{filename: group_index}``.

    Each entry in ``global.xdb`` has a 13-byte header preceding the NUL-terminated
    ASCII container filename:
      ``[u16 tag=0x0009][u16 group_index][u32 flags=0x00002001][u32 0][u8 0x80]``
      ``[NUL-terminated filename, e.g. 'viewStlrec.uxc\x00']``
    Scene ``0x7e`` resource IDs for a container start at ``0x7e000000 | (group_index << 13)``.
    """
    if len(xdb_bytes) < 16 or xdb_bytes[:4] != UXA_MAGIC_BYTES:
        raise ValueError("Invalid global.xdb magic (expected b'uxa\x07')")
    groups: dict[str, int] = {}
    marker = b"\x01\x20\x00\x00\x00\x00\x00\x00\x80"
    pos = 16
    while True:
        idx = xdb_bytes.find(marker, pos)
        if idx < 0 or idx < 4:
            break
        tag, group_idx = struct.unpack_from("<HH", xdb_bytes, idx - 4)
        if tag == 0x0009:
            name_start = idx + len(marker)
            name_end = xdb_bytes.find(b"\x00", name_start)
            if name_end > name_start:
                raw_name = xdb_bytes[name_start:name_end]
                if all(32 <= b < 127 for b in raw_name):
                    fname = raw_name.decode("ascii")
                    if fname.endswith((".uxc", ".uxd", ".uxb")):
                        groups[fname] = group_idx
        pos = idx + len(marker)
    return groups


def verify_libobj_contract(
    libobj_path: Path,
    body_id: str,
    *,
    check_sha256: bool = True,
) -> dict[str, Any]:
    """Verify all pinned .dynsym VAs and libra 8-slot LRU cache invariants on ``libObj.so``."""
    if body_id not in CROSS_BODY_WIDGET_CONTRACTS:
        raise ValueError(f"Unknown body_id {body_id!r}; expected one of {sorted(CROSS_BODY_WIDGET_CONTRACTS)}")
    contract = CROSS_BODY_WIDGET_CONTRACTS[body_id]
    raw = libobj_path.read_bytes()
    actual_sha = hashlib.sha256(raw).hexdigest()
    if check_sha256 and actual_sha != contract.libobj_sha256:
        raise ValueError(
            f"SHA-256 mismatch for {body_id}: got {actual_sha}, expected {contract.libobj_sha256}"
        )

    dynsym = parse_elf32_dynsym(raw)
    sym_results: dict[str, dict[str, Any]] = {}
    mismatches: list[str] = []
    for field_name, mangled in DYNSYM_FIELDS:
        expected = getattr(contract, field_name)
        actual = dynsym.get(mangled)
        ok = actual == expected
        sym_results[field_name] = {
            "symbol": mangled,
            "expected": f"0x{expected:08x}",
            "actual": f"0x{actual:08x}" if actual is not None else None,
            "match": ok,
        }
        if not ok:
            mismatches.append(f"{field_name}: expected 0x{expected:08x}, got {actual}")

    # Verify libra uxc\x07 literal (0x07637875) at libra_uxc_magic_lit_va
    uxc_lit_off = va_to_file_offset_elf32(raw, contract.libra_uxc_magic_lit_va)
    actual_uxc_lit = struct.unpack_from("<I", raw, uxc_lit_off)[0]
    uxc_lit_ok = actual_uxc_lit == UXC_MAGIC_U32
    if not uxc_lit_ok:
        mismatches.append(
            f"libra_uxc_magic_lit @ 0x{contract.libra_uxc_magic_lit_va:08x}: "
            f"expected 0x{UXC_MAGIC_U32:08x}, got 0x{actual_uxc_lit:08x}"
        )

    # Verify Thumb-16 `cmp r3, #7` (0x2b07) followed by `bls` (0xd9xx) at libra_lru_cmp7_va
    lru_off = va_to_file_offset_elf32(raw, contract.libra_lru_cmp7_va)
    hw_cmp, hw_bls = struct.unpack_from("<HH", raw, lru_off)
    lru_ok = (hw_cmp == 0x2B07) and ((hw_bls & 0xFF00) == 0xD900)
    if not lru_ok:
        mismatches.append(
            f"libra_lru_cmp7 @ 0x{contract.libra_lru_cmp7_va:08x}: "
            f"expected 0x2b07/0xd9xx, got 0x{hw_cmp:04x}/0x{hw_bls:04x}"
        )

    return {
        "body_id": body_id,
        "display_name": contract.display_name,
        "libobj_sha256": actual_sha,
        "sha256_match": actual_sha == contract.libobj_sha256,
        "dynsym_checks": sym_results,
        "libra_checks": {
            "uxc_magic_lit_va": f"0x{contract.libra_uxc_magic_lit_va:08x}",
            "uxc_magic_lit_value": f"0x{actual_uxc_lit:08x}",
            "uxc_magic_lit_ok": uxc_lit_ok,
            "lru_cmp7_va": f"0x{contract.libra_lru_cmp7_va:08x}",
            "lru_cmp7_insns": f"0x{hw_cmp:04x} 0x{hw_bls:04x}",
            "lru_cmp7_ok": lru_ok,
            "lru_cache_capacity": LIBRA_LRU_CACHE_CAPACITY,
        },
        "mismatches": mismatches,
        "ok": len(mismatches) == 0,
    }


def runtime_caching_verdict() -> dict[str, Any]:
    """Return the [O] architectural verdict for .uxc runtime loading & overlay injection."""
    return {
        "evidence_id": "E9905",
        "boot_setdatabase_behavior": (
            "ResourceManager::setDatabase loads only global.xdb (uxa\x07) and records "
            "its base directory at db_obj+0x10; it does not eagerly open .uxc containers."
        ),
        "per_view_load_behavior": (
            "libra getArchive checks the active refcounted list (cache_mgr+0x4a8) and an "
            "8-slot LRU cache (cache_mgr+0x4a0, count at +0x4b0, evicting oldest only when "
            "count > 7 via cmp r3, #7; bls) before calling openArchiveFromDisk -> open(O_RDONLY)."
        ),
        "lru_cache_slots": LIBRA_LRU_CACHE_CAPACITY,
        "sd_boot_bind_mount_works": True,
        "post_boot_bind_mount_works_for_unloaded_views": True,
        "post_boot_bind_mount_works_for_cached_views": False,
        "mlbus_uxc_override_required_for_hot_reload": True,
        "recommended_hot_reload_hook": "libra_get_archive (bypass cacheLookup) or libra_open_archive_from_disk + cache invalidate",
    }


def build_probe_report(
    *,
    libobj_paths: dict[str, Path] | None = None,
    xdb_path: Path | None = None,
) -> dict[str, Any]:
    """Build a complete E9905 probe report across supplied binaries and global.xdb."""
    body_reports: dict[str, Any] = {}
    all_ok = True
    for body_id, path in sorted((libobj_paths or {}).items()):
        res = verify_libobj_contract(path, body_id)
        body_reports[body_id] = res
        if not res["ok"]:
            all_ok = False

    xdb_report: dict[str, Any] | None = None
    if xdb_path is not None:
        groups = parse_global_xdb_groups(xdb_path.read_bytes())
        targets_checked: dict[str, Any] = {}
        for fname, spec in UXC_TARGET_CONTAINERS.items():
            gidx = groups.get(fname)
            expected_gidx = spec["xdb_group_index"]
            computed_base = (0x7E000000 | (gidx << 13)) if gidx is not None else None
            match = (gidx == expected_gidx) and (computed_base == spec["res_id_base"])
            if not match:
                all_ok = False
            targets_checked[fname] = {
                "group_index": gidx,
                "expected_group_index": expected_gidx,
                "res_id_base": f"0x{computed_base:08x}" if computed_base is not None else None,
                "expected_res_id_base": f"0x{spec['res_id_base']:08x}",
                "match": match,
            }
        xdb_report = {
            "total_entries": len(groups),
            "targets": targets_checked,
        }

    return {
        "schema_version": 1,
        "evidence_id": "E9905",
        "ok": all_ok,
        "bodies_verified": body_reports,
        "xdb_verification": xdb_report,
        "uxc_widget_classes": {
            k: {**v, "class_hash": f"0x{v['class_hash']:08x}"} for k, v in UXC_WIDGET_CLASSES.items()
        },
        "uxc_property_ids": {
            k: {**v, "prop_id": f"0x{v['prop_id']:08x}"} for k, v in UXC_PROPERTY_IDS.items()
        },
        "runtime_caching_verdict": runtime_caching_verdict(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E9905 cross-body widget & .uxc runtime lifecycle probe")
    parser.add_argument("--libobj", type=Path, help="Path to libObj.so to verify")
    parser.add_argument(
        "--body",
        choices=sorted(CROSS_BODY_WIDGET_CONTRACTS),
        default="ilce_6400_200",
        help="Target body ID matching --libobj",
    )
    parser.add_argument("--xdb", type=Path, help="Optional path to global.xdb to verify group indices")
    parser.add_argument("--out", type=Path, help="Optional JSON receipt output path (LF-only)")
    args = parser.parse_args(argv)

    libobj_map = {args.body: args.libobj} if args.libobj else {}
    report = build_probe_report(libobj_paths=libobj_map, xdb_path=args.xdb)
    text = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
    else:
        print(text, end="")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
