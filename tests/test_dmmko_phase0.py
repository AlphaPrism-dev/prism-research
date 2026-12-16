"""Unit tests for the ``dmm.ko`` kernel module Phase 0 pipeline."""
from __future__ import annotations

from pathlib import Path
import struct
import tempfile
import unittest

from tools.research import dmmko_dashboard as dashboard
from tools.research import dmmko_domains as domains
from tools.research import dmmko_indexer as indexer
from tools.research import dmmko_shards as shards
from tools.research import render_dmmko_status as renderer

ROOT = Path(__file__).resolve().parents[1]
TRACKED_MAP = ROOT / "docs" / "dmmko-map"
TRACKED_SVG = ROOT / "docs" / "images" / "dmmko-status.svg"


def _synthetic_ko() -> bytes:
    buf = bytearray(0x1000)
    text_off, text_sz = 0x100, 0x40
    ro_off = 0x200
    ro_bytes = b"DmmConfig\x00/setting/DmmConfigExtra.bin\x00"
    buf[ro_off:ro_off + len(ro_bytes)] = ro_bytes

    ksym_off = 0x280
    ksym_bytes = b"dmm_direct_call\x00"
    buf[ksym_off:ksym_off + len(ksym_bytes)] = ksym_bytes

    strtab_off = 0x300
    strtab_bytes = b"\x00dmm_ext_tbl_Init\x00dmm_ctrl_Reserve\x00udif_dmm\x00osal_wai_sem_tmo\x00"
    buf[strtab_off:strtab_off + len(strtab_bytes)] = strtab_bytes

    symtab_off = 0x400
    # sym 0: null
    # sym 1: dmm_ext_tbl_Init (FUNC, global, shndx 1)
    struct.pack_into("<IIIBBH", buf, symtab_off + 16, 1, 0x0, 16, (1 << 4) | 2, 0, 1)
    # sym 2: dmm_ctrl_Reserve (FUNC, global, shndx 1)
    struct.pack_into("<IIIBBH", buf, symtab_off + 32, 18, 0x10, 24, (1 << 4) | 2, 0, 1)
    # sym 3: udif_dmm (OBJECT, global, shndx 1, size 32)
    struct.pack_into("<IIIBBH", buf, symtab_off + 48, 35, 0x0, 32, (1 << 4) | 1, 0, 1)
    # sym 4: osal_wai_sem_tmo (UND)
    struct.pack_into("<IIIBBH", buf, symtab_off + 64, 44, 0, 0, (1 << 4) | 2, 0, 0)

    shstr_off = 0x600
    names = ["", ".text", ".rodata.str1.1", "__ksymtab_strings", ".strtab", ".symtab", ".shstrtab"]
    offs = {}
    cur = 0
    for nm in names:
        offs[nm] = cur
        enc = nm.encode("ascii") + b"\x00"
        buf[shstr_off + cur:shstr_off + cur + len(enc)] = enc
        cur += len(enc)

    sh_off = 0x700
    secs = [
        ("", 0, 0, 0, 0, 0, 0, 0),
        (".text", 1, 0, text_off, text_sz, 0, 0, 0),
        (".rodata.str1.1", 1, 0, ro_off, len(ro_bytes), 0, 0, 0),
        ("__ksymtab_strings", 1, 0, ksym_off, len(ksym_bytes), 0, 0, 0),
        (".strtab", 3, 0, strtab_off, len(strtab_bytes), 0, 0, 0),
        (".symtab", 2, 0, symtab_off, 80, 4, 0, 16),
        (".shstrtab", 3, 0, shstr_off, cur, 0, 0, 0),
    ]
    for idx, (nm, typ, addr, off, sz, lnk, inf, es) in enumerate(secs):
        struct.pack_into("<10I", buf, sh_off + idx * 40, offs[nm], typ, 0, addr, off, sz, lnk, inf, 4, es)

    struct.pack_into("<4sBBBBB7xHHIIIIIHHHHHH", buf, 0,
                     b"\x7fELF", 1, 1, 1, 0, 0, 1, 40, 1, 0, 0, sh_off, 0, 52, 0, 0, 40, len(secs), 6)
    return bytes(buf)


class TestDmmKoPhase0(unittest.TestCase):
    def test_domains_and_contracts(self) -> None:
        self.assertEqual(len({c[0] for c in domains.CONTRACTS}), len(domains.CONTRACTS))
        for cid, dom, _ in domains.CONTRACTS:
            self.assertIn(dom, domains.DOMAIN_IDS, cid)
        self.assertEqual(domains.classify_function("dmm_ext_tbl_Init"), "K1B")
        self.assertEqual(domains.classify_function("dmm_unit_tbl_Init"), "K1C")
        self.assertEqual(domains.classify_function("dmm_ctrl_Reserve"), "K2A")
        self.assertEqual(domains.classify_function("dmm_udm_procfs_ReadExtents"), "K2D")

    def test_synthetic_pipeline_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            ko = td_path / "dmm.ko"
            ko.write_bytes(_synthetic_ko())
            out_idx = td_path / "idx"
            out_map = td_path / "map"
            db = indexer.build_index(ko, out_idx)
            counts = shards.build_shards(db, out_map)
            self.assertEqual(counts["functions"], 2)
            self.assertEqual(counts["objects"], 2)
            self.assertEqual(counts["imports"], 1)
            self.assertEqual(counts["strings"], 2)
            summary = dashboard.write(out_map)
            self.assertEqual(summary["overall_pct"], 0.0)
            svg = renderer.render_svg(out_map)
            self.assertIn("<svg", svg)
            self.assertIn("dmm.ko", svg)

    def test_tracked_map_and_svg_are_valid(self) -> None:
        if not (TRACKED_MAP / "denominators.json").exists():
            self.skipTest("tracked dmmko-map not generated yet")
        summary = dashboard.compute_summary(TRACKED_MAP)
        self.assertGreaterEqual(summary["overall_pct"], 0.0)
        self.assertTrue(TRACKED_SVG.exists())
        self.assertEqual(TRACKED_SVG.read_text(encoding="utf-8"), renderer.render_svg(TRACKED_MAP))


if __name__ == "__main__":
    unittest.main()
