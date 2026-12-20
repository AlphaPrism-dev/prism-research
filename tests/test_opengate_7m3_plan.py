"""Tests for tools/research/opengate_7m3_plan.py (Kit 2 v17 design-header parser and Open Gate site plan).

The constructed fixture mimics the header's table syntax with made-up values. Optional checks against the real
third-party header (env OG_KIT_HEADER, default /tmp/a7iii-open-gate-test/...) and the local 4.04 firmware
(env A7M3_FW_DEV) skip when those files are absent. Nothing from the kit is executed.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

import csv
import hashlib
import struct

from project_paths import PROJECT_ROOT
from tools.research import opengate_7m3_plan as plan


def prism_mods_dir() -> Path:
    """Mod sources live in AlphaPrism-dev/prism-mods. Use PRISM_MODS_DIR (its mods/ folder), a legacy in-repo
    mods/ folder, or a sibling prism-mods checkout, in that order."""
    env = os.environ.get("PRISM_MODS_DIR")
    for c in ([Path(env)] if env else []) + [PROJECT_ROOT / "mods", PROJECT_ROOT.parent / "prism-mods" / "mods"]:
        if (c / "opengate_7m3").is_dir():
            return c
    return PROJECT_ROOT.parent / "prism-mods" / "mods"


MOD_SRC = prism_mods_dir() / "opengate_7m3"

KIT_HEADER = Path(os.environ.get(
    "OG_KIT_HEADER", "/tmp/a7iii-open-gate-test/windows/tools/camera_tests/K2_open_gate/helper/m3og_design.h"))
FW_DEV = Path(os.environ.get(
    "A7M3_FW_DEV",
    PROJECT_ROOT.parent / "bionz-x-research/firmware/extracted_a7iii_v4.04/firmware.tar_unpacked/0700_part_image/dev"))


def _mini_elf(size: int, relocs: dict[int, int]) -> bytearray:
    """ELF32 LE with one r-x PT_LOAD over the whole image (offset 0, VA 0) and one SHT_REL section (``relocs``)."""
    b = bytearray(size)
    b[:16] = b"\x7fELF\x01\x01\x01" + bytes(9)
    rel_off, sh_off = 0x60, 0x60 + 8 * len(relocs)                             # after the program header
    struct.pack_into("<HHIIII", b, 16, 3, 40, 1, 0, 0x34, sh_off)                # e_type ... e_phoff, e_shoff
    struct.pack_into("<IHHHHHH", b, 0x24, 0, 0x34, 0x20, 1, 0x28, 2, 0)        # flags, ehsize, ph*, sh*, shstrndx
    struct.pack_into("<8I", b, 0x34, 1, 0, 0, 0, size, size, 5, 0x1000)       # PT_LOAD r-x
    for i, (a, t) in enumerate(sorted(relocs.items())):
        struct.pack_into("<II", b, rel_off + 8 * i, a, t)
    struct.pack_into("<10I", b, sh_off + 0x28, 0, 9, 2, rel_off, rel_off, 8 * len(relocs), 0, 0, 4, 8)
    for a in relocs:                                                            # some non-zero file words
        struct.pack_into("<I", b, a, 0x00100000 + a)
    return b


def _mod_ident_fnv(live: bytes, base: int, off: int, ln: int, idrel: list[int], sites: list[dict]) -> int:
    """Python model of ident_fnv() in mods/opengate_7m3/opengate_7m3.c (live mapping bytes, file offsets)."""
    h, k, r = 0x811C9DC5, 0, 0
    while k < ln:
        if r < len(idrel) and idrel[r] & 0xFFF == k:
            w = 0 if idrel[r] & 0x8000 else (struct.unpack_from("<I", live, off + k)[0] - base) & 0xFFFFFFFF
            for c in struct.pack("<I", w):
                h = ((h ^ c) * 0x01000193) & 0xFFFFFFFF
            k, r = k + 4, r + 1
            continue
        c, a = live[off + k], off + k
        for s in sites:
            if s["off"] <= a < s["off"] + len(s["stock"]):
                c = s["stock"][a - s["off"]]
        h = ((h ^ c) * 0x01000193) & 0xFFFFFFFF
        k += 1
    return h

Z = ", ".join(["0"] * 27)


def _vec(**at: int) -> str:
    v = [0] * 27
    for k, x in at.items():
        v[int(k[1:]) - 1] = x
    return ", ".join(str(x) for x in v)


# A0: av-cam block (4 bytes at VA 0x63E00010), A1: libmpr block (2 bytes at 0x100), A2: dmm block.
# PATCHES: test 24 -> A0[1]=0xAA, A0[3]=0xBB (2 triplets at 0); test 25 -> same + libmpr A1[0]=0x58 (1 triplet at 6);
# test 22 -> A0[0]=0x01 (1 triplet at 9); test 26 -> dmm A2[0]=0xFF (1 triplet at 12).
FIXTURE = f"""
static const u8 A0[4] = {{
    0x10, 0x20, 0x30, 0x40,
}};
static const u8 A1[2] = {{0x70, 0x08}};
static const u8 A2[1] = {{0x00}};
static const u8 A3[1] = {{0x05}};
static const u8 PATCHES[15] = {{
    0x01, 0x00, 0xaa, 0x03, 0x00, 0xbb, 0x00, 0x00, 0x58, 0x00, 0x00, 0x01, 0x00, 0x00, 0xff,
}};
#define N_MPR 1
static const struct block BLK_MPR[N_MPR] = {{
    {{"mpr_x", 0x00000100u, 2, A1, {{{_vec(t25=6)}}}, {{{_vec(t25=1)}}}}},
}};
static const struct block BLK_KDM[1] = {{
    {{"dmm_x", 0x0013c480u, 1, A2, {{{_vec(t26=12)}}}, {{{_vec(t26=1)}}}}},
}};
static const struct block BLK_COMMON[1] = {{
    {{"fe", 0x63e00010u, 4, A0, {{{_vec(t24=0, t25=0, t22=9)}}}, {{{_vec(t24=2, t25=2, t22=1)}}}}},
}};
static const struct block BLK_SYS[2][1] = {{
  {{
    {{"rt_ntsc", 0x64200d88u, 1, A3, {{{Z}}}, {{{Z}}}}},
  }},
  {{
    {{"rt_pal", 0x64200d10u, 1, A3, {{{Z}}}, {{{Z}}}}},
  }},
}};
"""


class TestPlanFixture(unittest.TestCase):
    def setUp(self):
        self.p = plan.parse_header(FIXTURE)
        self.blocks = {b.name: b for b in self.p["blocks"]}

    def test_parse_and_expand(self):
        self.assertEqual(set(self.blocks), {"mpr_x", "dmm_x", "fe", "rt_ntsc", "rt_pal"})
        fe = self.blocks["fe"]
        self.assertEqual(fe.target(24), bytes([0x10, 0xAA, 0x30, 0xBB]))
        self.assertEqual(fe.target(22), bytes([0x01, 0x20, 0x30, 0x40]))
        self.assertEqual(fe.target(1), fe.stock)
        self.assertEqual(self.blocks["mpr_x"].diffs(25), [(0, 0x70, 0x58)])
        self.assertEqual(self.blocks["rt_ntsc"].group, "BLK_SYS[0]")
        self.assertEqual(self.blocks["rt_pal"].group, "BLK_SYS[1]")

    def test_classify(self):
        self.assertEqual(plan.classify(self.blocks["fe"]), "avcam")
        self.assertEqual(plan.classify(self.blocks["mpr_x"]), "libmpr")
        self.assertEqual(plan.classify(self.blocks["dmm_x"]), "dmm_bss")

    def test_verify(self):
        avcam = bytearray(0x00840000)
        off = 0x63E00010 - plan.AVCAM_VA0
        avcam[off:off + 4] = bytes([0x10, 0x20, 0x30, 0x40])
        libmpr = bytearray(0x200)
        libmpr[0x100:0x102] = b"\x70\x08"
        st = plan.verify(self.p["blocks"], bytes(avcam), bytes(libmpr))
        self.assertEqual(st["BLK_COMMON:fe"], "match")
        self.assertEqual(st["BLK_MPR:mpr_x"], "match")
        self.assertEqual(st["BLK_SYS[0]:rt_ntsc"], "runtime")   # past the end of the file image
        self.assertEqual(st["BLK_KDM:dmm_x"], "unchecked")
        avcam[off] = 0x11
        self.assertEqual(plan.verify(self.p["blocks"], bytes(avcam), None)["BLK_COMMON:fe"], "mismatch")

    def test_plan_marks_avcam_modes_implementable(self):
        pl = plan.build_plan(self.p, {})
        self.assertEqual(pl["modes"]["A"]["changed_bytes"], {"avcam": 2, "libmpr": 0, "dmm_bss": 0})
        self.assertEqual(pl["modes"]["B"]["changed_bytes"], {"avcam": 2, "libmpr": 1, "dmm_bss": 0})
        self.assertEqual(pl["modes"]["C"]["changed_bytes"], {"avcam": 1, "libmpr": 0, "dmm_bss": 0})
        for m in "ABC":
            self.assertTrue(pl["modes"][m]["implementable_under_rules"])   # owner-authorized av-cam page writes
        self.assertTrue(plan.ACCESS["avcam"]["allowed"])
        self.assertNotIn("O_SYNC)", plan.ACCESS["avcam"]["path"].replace("no O_SYNC", ""))
        self.assertTrue(plan.ACCESS["libmpr"]["allowed"])
        self.assertFalse(plan.ACCESS["dmm_bss"]["allowed"])                # dmm.ko (tests 26/27) stays excluded
        self.assertEqual(sorted(plan.EXCLUDED_TESTS), [26, 27])

    def test_c_header_kit_blocks_only(self):
        libmpr = _mini_elf(0x1000, {0x200: plan.R_ARM_RELATIVE, 0x300: plan.R_ARM_ABS32})
        libmpr[0x100:0x102] = b"\x70\x08"
        h = plan.c_header(self.p, bytes(libmpr), rules=False)
        self.assertIn("#define OG_MPR_N_SITES 1u", h)
        self.assertIn("{0x00000100u, 2u, {0x70, 0x08}, {0x58, 0x08}}, /* mpr_x */", h)
        self.assertIn(f"0x{plan.fnv1a(bytes(libmpr[0:0x34])):08x}u, 0u, 0u}}, /* elf_header */", h)
        self.assertIn("#define OG_MPR_N_IDREL 2u", h)
        self.assertIn("0x0200, 0x8300,", h)                         # RELATIVE word, ABS32 word (bit 15)
        libmpr[0x100] = 0x71
        with self.assertRaises(ValueError):
            plan.c_header(self.p, bytes(libmpr), rules=False)

    def test_ident_hash_is_load_base_independent(self):
        """v17 step 0 on the body: mpr=0744e000 id=bad. libmpr.so has DT_TEXTREL, so ld.so rewrites words of the r-x
        mapping; a raw page hash only matched an unrelocated copy. The identity hash must match at any base."""
        libmpr = _mini_elf(0x2000, {0x1200: plan.R_ARM_RELATIVE, 0x1300: plan.R_ARM_ABS32, 0x1ffc: plan.R_ARM_RELATIVE})
        sites = [{"name": "s", "off": 0x1100, "stock": bytes(libmpr[0x1100:0x1102]), "want": b"\x58\x08"}]
        (_n0, _o0, _l0, r0), (name, off, ln, rl) = plan.mpr_ident_windows(bytes(libmpr), sites)
        self.assertEqual((name, off, ln, r0, rl), ("page_001000", 0x1000, 0x1000, [], [0x200, 0x8300, 0xFFC]))
        want = plan.ident_fnv(bytes(libmpr), off, ln, rl)
        rel = plan.libmpr_text_relocs(bytes(libmpr))
        for base in (0, 0x0744E000, 0x075EF000):
            live = plan.relocate_text(bytes(libmpr), base, rel)
            self.assertEqual(_mod_ident_fnv(live, base, off, ln, rl, sites), want, hex(base))
            self.assertEqual(plan.unrelocate_text(live, base, rel)[:len(libmpr)], bytes(libmpr))
            if base:
                self.assertNotEqual(plan.fnv1a(live[off:off + ln]), plan.fnv1a(bytes(libmpr[off:off + ln])))
        bad = bytearray(plan.relocate_text(bytes(libmpr), 0x0744E000, rel))
        bad[0x1400] ^= 1                                           # a non-reloc, non-site byte still counts
        self.assertNotEqual(_mod_ident_fnv(bytes(bad), 0x0744E000, off, ln, rl, sites), want)
        sites_on_reloc = [dict(sites[0], off=0x1201, stock=bytes(libmpr[0x1201:0x1202]))]
        with self.assertRaises(ValueError):
            plan.mpr_ident_windows(bytes(libmpr), sites_on_reloc)

    def test_textrel_parser_rejects_non_elf(self):
        with self.assertRaises(ValueError):
            plan.libmpr_text_relocs(bytes(0x1000))

    def test_thumb_expand_imm(self):
        self.assertEqual(plan.thumb_expand_imm(1, 6, 0x70), 0xF00)     # 0xF0 ror 28 (3840 width field)
        self.assertEqual(plan.thumb_expand_imm(1, 6, 0x58), 0xD80)     # 0xD8 ror 28 (3456)
        self.assertEqual(plan.thumb_expand_imm(0, 0, 0xAB), 0xAB)
        self.assertEqual(plan.thumb_expand_imm(0, 1, 0xAB), 0x00AB00AB)

    def test_bad_triplet_offset_rejected(self):
        bad = FIXTURE.replace("0x03, 0x00, 0xbb", "0x09, 0x00, 0xbb")
        with self.assertRaises(ValueError):
            plan.parse_header(bad)

    def test_fnv1a(self):
        self.assertEqual(plan.fnv1a(b""), 0x811C9DC5)
        self.assertEqual(plan.fnv1a(b"a"), 0xE40C292C)


@unittest.skipUnless(KIT_HEADER.is_file(), "Kit 2 header not present")
class TestPlanKitHeader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = plan.parse_header(KIT_HEADER.read_text(encoding="ascii"))
        # v17 has four libmpr blocks; v19 adds mpr_resource_w (1 byte) and mpr_sizetable (8 of 16 bytes for test 25)
        cls.v19 = sum(b.group == "BLK_MPR" for b in cls.p["blocks"]) == 6

    def test_counts_match_reports(self):
        pl = plan.build_plan(self.p, {})
        a, b, c = (pl["modes"][m] for m in "ABC")
        self.assertEqual(a["changed_bytes"]["avcam"], 419)                  # A1: 419 both systems, 404 per system
        self.assertEqual(a["changed_bytes_one_tv_system"], {"ntsc": 404, "pal": 404})
        self.assertEqual(c["changed_bytes"]["avcam"], 629)
        self.assertEqual(b["changed_bytes"]["avcam"] - a["changed_bytes"]["avcam"], 100)   # A1 recorder: 100 + 9
        self.assertEqual(b["changed_bytes"]["libmpr"], 18 if self.v19 else 9)
        self.assertEqual(len(self.p["blocks"]), 26 + 16 + (6 if self.v19 else 4) + 2)

    @unittest.skipUnless((FW_DEV / "nflasha3_unpacked/av-cam.bin").is_file(), "4.04 firmware not present")
    @unittest.skipUnless((MOD_SRC / "og_libmpr_sites.h").is_file(), "opengate_7m3 source not found (set PRISM_MODS_DIR)")
    def test_stock_bytes_match_local_firmware_and_header_is_current(self):
        avcam = (FW_DEV / "nflasha3_unpacked/av-cam.bin").read_bytes()
        libmpr = (FW_DEV / "nflasha15_unpacked/lib/libmpr.so").read_bytes()
        st = plan.verify(self.p["blocks"], avcam, libmpr)
        counts: dict[str, int] = {}
        for v in st.values():
            counts[v] = counts.get(v, 0) + 1
        self.assertEqual(counts, {"match": 38 if self.v19 else 36, "runtime": 10, "unchecked": 2})
        committed = (MOD_SRC / "og_libmpr_sites.h").read_text()
        self.assertEqual(plan.c_header(self.p, libmpr), committed)

    @unittest.skipUnless((FW_DEV / "nflasha15_unpacked/lib/libmpr.so").is_file(), "4.04 firmware not present")
    def test_v19_recorder_checks_are_covered_by_mode_b_rule_sites(self):
        """Kit 2 v19 adds the XAVC size table rows (0x94F884, 0x94F890) and the resource width compare (0x7BBF12) to
        test 25. Mode B already had them as FULL25 rule sites; they must agree byte for byte and add no site."""
        if not self.v19:
            self.skipTest("v17 header")
        libmpr = (FW_DEV / "nflasha15_unpacked/lib/libmpr.so").read_bytes()
        xc: list = []
        sites = plan.mpr_sites(self.p, libmpr, crosschecks=xc)
        self.assertEqual({c["kit_block"]: c["covered_by"] for c in xc},
                         {"mpr_resource_w": ["mpr_cnmr_w"], "mpr_sizetable": ["mpr_g1_row0", "mpr_g1_row1"]})
        self.assertEqual(len(sites), 18)
        by = {s["name"]: s for s in sites}
        self.assertEqual(by["mpr_g1_row0"]["want"], bytes.fromhex("800d0009"))     # 3456 x 2304
        self.assertEqual(by["mpr_g1_row1"]["want"], bytes.fromhex("800d0009"))
        self.assertEqual(by["mpr_cnmr_w"]["want"], b"\x58")                       # cmp.w r2,#0xd80
        # a kit byte that disagrees with the rule must stop the build
        blk = next(b for b in self.p["blocks"] if b.name == "mpr_sizetable")
        bad = bytearray(blk.target(25)); bad[0] ^= 1
        with self.assertRaises(ValueError):
            plan.mpr_kit_crosscheck("mpr_sizetable", blk.va, blk.stock, bytes(bad),
                                    [s for s in sites if s["src"].startswith("rule")])


AVCAM = FW_DEV / "nflasha3_unpacked/av-cam.bin"
LIBMPR = FW_DEV / "nflasha15_unpacked/lib/libmpr.so"
A3_CSV = PROJECT_ROOT / "artifacts/opengate-v17/round3/r3-fe-timing/A3_823_plus148.csv"
# SYNTHESIS (scripts_locales/sesion-29/static) Appendix A and Appendix B sources
A3P_CSV = PROJECT_ROOT / "artifacts/opengate-v17/camera/analysis/a1a3/kitfind/A3p_801_plus244.csv"
A2_CSV = PROJECT_ROOT / "artifacts/opengate-v17/round3/r3-fe-timing/A2_test24_plus1524.csv"
A3P_ADDED_ROW = {"block": "dfe_trs_ntsc", "group": "common", "va": "0x63e19cec", "width": "4", "orig": "635",
                 "new": "600", "orig_le_hex": "7b020000", "new_le_hex": "58020000"}   # SYNTHESIS 4.1, not in the CSV
# sha256 of the sorted (pa, width, stock, target, sys, cls) unit records of Mode B / A3 in the v19 og_avcam_sites.h
# (OG_AV_TABLE_SHA 178fc9376eedad61, build/opengate-v19): v20 must keep both sets byte-identical.
V19_UNIT_DIGEST = {"B": ("d5ed29206bd192ce06e4e213501f3fc4d5284e4bf47e6a53d53c73fa24863620", 248),
                   "A3": ("970d4d288b93f16666ea467f0e1cb071ccf26863a1113663a5e9c0ba0676acb3", 203)}
# Same records for every mode in the v20 og_avcam_sites.h (OG_AV_TABLE_SHA a6c5c54b721a036b, build/opengate-v20):
# v21 = v20 + the class-5 CalcRC units only (the digests below leave class 5 out).
V20_UNIT_DIGEST = {"A2": ("b3a5718b5b0fe4bead8a2788e3f1095b0137cdf5a47088f29355f12542e669c6", 207),
                   "A3": ("970d4d288b93f16666ea467f0e1cb071ccf26863a1113663a5e9c0ba0676acb3", 203),
                   "B": ("d5ed29206bd192ce06e4e213501f3fc4d5284e4bf47e6a53d53c73fa24863620", 248),
                   "A3p": ("798127f7b03f9e6e4c3a109ac8036dd96c4158656ec0eb29fa25b8313f5ce9bb", 207)}


def _csv_rows(path: Path, extra=()) -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(f)) + list(extra)


def _csv_changed(rows: list[dict]) -> dict[int, tuple[int, int]]:
    out = {}
    for r in rows:
        va, w = int(r["va"], 16), int(r["width"])
        o, n = bytes.fromhex(r["orig_le_hex"]), bytes.fromhex(r["new_le_hex"])
        for i in range(w):
            if o[i] != n[i]:
                out[va + i] = (o[i], n[i])
    return out


@unittest.skipUnless(KIT_HEADER.is_file() and AVCAM.is_file() and LIBMPR.is_file(),
                     "Kit 2 v17 header or 4.04 firmware not present")
class TestWriterTables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = plan.parse_header(KIT_HEADER.read_text(encoding="ascii"))
        cls.avcam = AVCAM.read_bytes()
        cls.libmpr = LIBMPR.read_bytes()
        assert hashlib.sha256(cls.avcam).hexdigest() == plan.AVCAM_SHA256
        cls.t = plan.writer_tables(cls.p, cls.avcam)

    @unittest.skipUnless((MOD_SRC / "og_libmpr_sites.h").is_file(), "opengate_7m3 source not found (set PRISM_MODS_DIR)")
    def test_committed_headers_are_current(self):
        self.assertEqual(plan.avcam_c_header(self.t),
                         (MOD_SRC / "og_avcam_sites.h").read_text())
        self.assertEqual(plan.c_header(self.p, self.libmpr),
                         (MOD_SRC / "og_libmpr_sites.h").read_text())

    def test_deterministic(self):
        t2 = plan.writer_tables(plan.parse_header(KIT_HEADER.read_text(encoding="ascii")), self.avcam)
        self.assertEqual(t2["sha256"], self.t["sha256"])
        self.assertEqual(plan.avcam_c_header(t2), plan.avcam_c_header(self.t))

    def test_a1_rule_reproduces_kit_test_24(self):
        a1 = plan.rule_targets(self.p, plan.A1_PARAMS["rows"], plan.A1_PARAMS["period"])
        n = 0
        for b in self.p["blocks"]:
            k = f"{b.group}:{b.name}"
            if k in a1:
                self.assertEqual(a1[k], b.target(24), b.name)
                n += 1
        self.assertEqual(n, 27)                                          # every av-cam block test 24 changes
        ok, reason, _a3 = plan.a3_status(self.p)
        self.assertTrue(ok, reason)
        self.assertTrue(self.t["a3"]["enabled"])

    def test_rule_rejects_bad_rows(self):
        with self.assertRaises(plan.RuleError):
            plan.rule_targets(self.p, 150, {"ntsc": 823})

    def _mode_bytes(self, bit: int, sys_ok=(0, 1), rc: bool = False) -> dict[int, tuple[int, int]]:
        """Changed bytes of a mode; the v21 CalcRC unit (class 5, not part of the row specs) only with ``rc``."""
        out = {}
        for u in self.t["units"]:
            if u["modes"] & bit and u["sys"] in sys_ok and (rc or u["cls"] != plan.CLS_RCFIT):
                for i in range(u["width"]):
                    s, g = (u["stock"] >> 8 * i) & 0xFF, (u["target"] >> 8 * i) & 0xFF
                    if s != g:
                        out[u["va"] + i] = (s, g)
        return out

    @unittest.skipUnless(A3_CSV.is_file(), "r3-fe-timing A3 CSV not present")
    def test_a3_matches_r3_fe_timing_csv_except_1524(self):
        want = {}
        with A3_CSV.open() as f:
            for r in csv.DictReader(f):
                va, w = int(r["va"], 16), int(r["width"])
                if va == 0x63E19CEC:            # 0x1524 write dropped (r3-dfe-timing VERIFY R4)
                    continue
                o, n = bytes.fromhex(r["orig_le_hex"]), bytes.fromhex(r["new_le_hex"])
                for i in range(w):
                    if o[i] != n[i]:
                        want[va + i] = (o[i], n[i])
        got = self._mode_bytes(plan.WRITER_MODES["A3"]["bit"])
        self.assertEqual(got, want)

    def test_unit_counts_and_layout(self):
        t = self.t
        # v27 tables (writer table 95c68890281ff8ac): every internal mode A2 .. R726; the v21 pins (646 + 5 + 2 units,
        # 39 + 5 + 1 segments, four modes) were superseded by the v22-v27 modes
        self.assertEqual(t["sha256"][:16], "95c68890281ff8ac")
        self.assertEqual(len(t["units"]), 1268)
        self.assertEqual(len(t["segments"]), 46)
        # A2 = A1 (kit test 24, 404 bytes per TV system) + the 59.94 Hz lead word (2 changed bytes) + CalcRC (1)
        self.assertEqual(t["modes"]["A2"]["changed_bytes_one_tv_system"]["ntsc"], 404 + 2 + 1)
        self.assertEqual(t["modes"]["A2"]["changed_bytes"]["pal"], 0)
        self.assertEqual(t["modes"]["A3p"]["changed_bytes_one_tv_system"]["ntsc"], 402 + 1)
        self.assertEqual(t["modes"]["A3p"]["changed_bytes"]["pal"], 0)
        self.assertEqual(t["modes"]["A3"]["changed_bytes_one_tv_system"]["ntsc"], 253 + 1)
        self.assertEqual({m: t["modes"][m]["units"] for m in plan.WRITER_MODES},
                         {"A2": 208, "A3": 204, "B": 248, "A3p": 208, "A3r": 204, "A3s": 199, "A3rL": 206, "D1": 203,
                          "A3rL17": 208, "R739": 209, "R731": 209, "R726": 209})
        # camera-verified v27 log counts (pack LEEME): R726 / R731 / R739 409 bytes, A3rL17 260 bytes
        for m, nb in (("R726", 409), ("R731", 409), ("R739", 409), ("A3rL17", 260)):
            self.assertEqual(t["modes"][m]["changed_bytes_one_tv_system"]["ntsc"], nb, m)
        # kit 512 - fmt_4k_size (2) + QEMU round 3: APL rows 2 x 4, strip imm 1, T180 heights 2 x 1
        self.assertEqual(t["modes"]["B"]["changed_bytes_one_tv_system"]["ntsc"], 510 + 11)
        lo, hi = plan.MEMRSV_PA
        for u in t["units"]:
            self.assertTrue(lo <= u["pa"] < hi)
            self.assertEqual(u["pa"] % u["width"], 0)                       # aligned stores only
            self.assertEqual(u["pa"] >> 12, (u["pa"] + u["width"] - 1) >> 12)
            self.assertNotEqual(u["stock"], u["target"])
        for s in t["segments"]:
            self.assertEqual(s["pa"] >> 12, (s["pa"] + s["len"] - 1) >> 12)   # page-split segments
        for f in ("guard", "dfelog", "dfelog_every"):                     # hot flags: byte OR, never a unit
            self.assertFalse([u for u in t["units"] if u["pa"] == t[f]["pa"]])
        # stock bytes of file-backed units are the file bytes
        for u in t["units"]:
            off = u["va"] - plan.AVCAM_VA0
            seg = next(s for s in t["segments"] if s["pa"] <= u["pa"] < s["pa"] + s["len"])
            if not seg["runtime"]:
                self.assertEqual(int.from_bytes(self.avcam[off:off + u["width"]], "little"), u["stock"])

    def test_dfelog_every_start_byte(self):
        """FUN_637A35BC: [obj+2] gates the four log actions on a mode change, [obj+3] on every start; obj is the
        kit's DFELOG_VA - 2. Every-start uses bit 0x01 only (the printf); bits 0x02..0x08 call dump helpers that
        write DFE latch registers."""
        e, d = self.t["dfelog_every"], self.t["dfelog"]
        self.assertEqual((e["pa"], e["bits"]), (0x0404D243, 0x01))
        self.assertEqual(e["pa"], d["pa"] + 1)
        self.assertEqual(self.avcam[0x6404D242 - plan.AVCAM_VA0:0x6404D244 - plan.AVCAM_VA0], b"\0\0")
        bad = bytearray(self.avcam)
        o = plan.DRVSGC0["fn"] + 0x10 - plan.AVCAM_VA0                    # the every-start gate ldrb
        bad[o] ^= 0xff
        with self.assertRaises(Exception):
            plan.dfelog_every_site(bytes(bad), 0x6404D242)
        self.assertEqual(self.t["t14_rows"], {"ntsc_pa": 0x04200D88, "pal_pa": 0x04200D10})

    def test_descriptor_halves(self):
        desc = [u for u in self.t["units"] if 0x0433A378 <= u["pa"] < 0x0433A386]
        self.assertEqual([(u["pa"], u["width"]) for u in desc],
                         [(0x0433A378, 2), (0x0433A37A, 2), (0x0433A382, 2), (0x0433A384, 2)])
        self.assertTrue(all(u["modes"] == plan.WRITER_MODES["B"]["bit"] for u in desc))
        lit = self.avcam[0x6368631C - plan.AVCAM_VA0:0x6368631C - plan.AVCAM_VA0 + 4]
        self.assertEqual(lit.hex(), "000f7008")                            # 3840 x 2160 is-4K literal
        self.assertEqual([u["stock"] for u in desc], [0x0F00, 0x0870, 0x0F00, 0x0870])
        self.assertEqual([u["target"] for u in desc], [0x0D80, 0x0900, 0x0D80, 0x0900])   # 3456 x 2304

    def test_mode_b_leaves_out_fmt_4k_size(self):
        """fmt_4k_size is boot-only av-cam code (ROUND2_PLAN 3.2 B-A5, r3-modeB-yc 4): no Mode B unit there."""
        b = plan.WRITER_MODES["B"]["bit"]
        fmt = [u for u in self.t["units"] if 0x0392A914 <= u["pa"] < 0x0392A91D]
        self.assertEqual(fmt, [])
        self.assertNotIn("fmt_4k_size", self.t["modes"]["B"]["blocks"])
        self.assertIn("enc_ch_size", self.t["modes"]["B"]["blocks"])
        self.assertEqual(self.t["mode_skip"], {"B": ["fmt_4k_size"]})
        self.assertTrue([u for u in self.t["units"] if u["modes"] & b and u["block"] == "desc_4k_a"])

    def test_code_blocks_are_thumb_code(self):
        """Every OG_AV_CODE range covers the immediate of a mov.w in the 4.04 av-cam.bin, and every writer unit
        inside a code range is reported as a code unit (enc_ch_size, Mode B only)."""
        try:
            import capstone
        except ImportError:
            self.skipTest("capstone not installed")
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        # v24 added rcfit_body_15_9: the CalcRC 15:9 case body, three 16-bit Thumb movs (A3rL17 patches two imm8)
        self.assertEqual({c["block"] for c in self.t["code"]},
                         {"enc_ch_size", "fmt_4k_size", "strip_w_imm", "rcfit_body_15_9"})
        for c in self.t["code"]:
            va = c["pa"] + plan.PHYS_DELTA
            if c["block"] == "rcfit_body_15_9":
                ins = list(md.disasm(self.avcam[va - plan.AVCAM_VA0:va - plan.AVCAM_VA0 + 6], va))
                self.assertEqual([(i.address, i.mnemonic, i.op_str, i.size) for i in ins],
                                 [(0x635D6498, "movs", "r3, #6", 2), (0x635D649A, "movs", "r7, #0xf", 2),
                                  (0x635D649C, "movs", "r1, #9", 2)])
                continue
            if c["block"] == "strip_w_imm":        # QEMU r3 B-A9: the range is exactly one mov.w instruction
                ins = list(md.disasm(self.avcam[va - plan.AVCAM_VA0:va - plan.AVCAM_VA0 + c["len"]], va))
                self.assertEqual([(i.address, i.mnemonic, i.op_str, i.size) for i in ins],
                                 [(0x63777782, "mov.w", "r3, #0xf00", 4)])
                self.assertEqual(c["src"], "qemu-r3")
                continue
            lo = va - 2 - plan.AVCAM_VA0
            insns = list(md.disasm(self.avcam[lo:lo + c["len"] + 6], va - 2))
            movs = [i for i in insns if i.mnemonic == "mov.w" and i.size == 4]
            self.assertGreaterEqual(len(movs), 2, c)
        code_units = [u for u in self.t["units"]
                      if any(c["pa"] <= u["pa"] < c["pa"] + c["len"] for c in self.t["code"])]
        self.assertEqual([(u["pa"], u["block"], u["modes"]) for u in code_units],
                         [(0x03777784, "strip_w_imm", 4), (0x039F4566, "enc_ch_size", 4),
                          (0x039F456C, "enc_ch_size", 4), (0x035D649A, "rcfit_body_15_9", 0x800),
                          (0x035D649C, "rcfit_body_15_9", 0x800)])

    def test_qemu_r3_mode_b_sites(self):
        """B-A6 / B-A9 / B-A10 (QEMU round 3, [E] in emulation only): stock bytes are the 4.04 file bytes in memory
        (little-endian) order, targets follow 3840x2160 -> 3456x2304, Mode B only, aligned, one page each."""
        want = {  # pa: (width, stock, target, block)
            0x03E08B3C: (4, 0x08700F00, 0x09000D80, "apl_row0"),       # u16 3840, u16 2160 -> 3456, 2304
            0x03E08B4C: (4, 0x08700F00, 0x09000D80, "apl_row19"),
            0x03777784: (2, 0x6370, 0x6358, "strip_w_imm"),            # mov.w r3,#0xf00 -> #0xd80 (hw2, imm8 0x70->0x58)
            0x03E4C228: (2, 0x021C, 0x0240, "t180_row0_h"),            # strip height 540 -> 576
            0x03E4C2C0: (2, 0x021C, 0x0240, "t180_row19_h"),
        }
        got = {u["pa"]: u for u in self.t["units"] if u["src"].startswith("qemu-r3")}
        self.assertEqual({pa: (u["width"], u["stock"], u["target"], u["block"]) for pa, u in got.items()}, want)
        for pa, u in got.items():
            self.assertEqual(u["modes"], plan.WRITER_MODES["B"]["bit"])
            self.assertEqual((u["sys"], u["cls"], u["runtime"]), (0, plan.CLS_STATIC, False))
            off = pa + plan.PHYS_DELTA - plan.AVCAM_VA0
            self.assertEqual(int.from_bytes(self.avcam[off:off + u["width"]], "little"), u["stock"])
        # file bytes as the QEMU cmd file lists them (raw memory order)
        raw = {0x63E08B3C: "000f7008", 0x63E08B4C: "000f7008", 0x63777782: "4ff47063",
               0x63E4C228: "1c02", 0x63E4C2C0: "1c02"}
        for va, hx in raw.items():
            o = va - plan.AVCAM_VA0
            self.assertEqual(self.avcam[o:o + len(hx) // 2].hex(), hx)
        segs = [s for s in self.t["segments"] if s["src"].startswith("qemu-r3")]
        self.assertEqual(sorted((s["pa"], s["len"]) for s in segs),
                         [(0x03777782, 4), (0x03E08B3C, 4), (0x03E08B4C, 4), (0x03E4C228, 2), (0x03E4C2C0, 2)])
        self.assertTrue(all(s["modes"] == plan.WRITER_MODES["B"]["bit"] and s["u_count"] == 1 for s in segs))
        self.assertEqual(sorted(x["page_pa"] for x in self.t["qemu_r3"]),
                         ["0x3777000", "0x3e08000", "0x3e08000", "0x3e4c000", "0x3e4c000"])
        for pg in ("0x3777000", "0x3e08000", "0x3e4c000"):
            self.assertIn(pg, self.t["modes"]["B"]["pages"])
        self.assertIn("strip_w_imm", self.t["modes"]["B"]["blocks"])
        for m in ("A2", "A3", "A3p"):
            self.assertNotIn("apl_row0", self.t["modes"][m]["blocks"])

    def test_qemu_r3_stock_is_checked(self):
        """A foreign stock byte at any QEMU r3 site stops the table build (rule check), as for the libmpr sites."""
        for va in (0x63E08B3C, 0x63E08B4F, 0x63777784, 0x63E4C228, 0x63E4C2C0):
            bad = bytearray(self.avcam)
            bad[va - plan.AVCAM_VA0] ^= 0x01
            with self.subTest(va=hex(va)), self.assertRaises(ValueError):
                plan.qemu_r3_blocks(self.p, bytes(bad))

    # ---- v20 modes (SYNTHESIS sesion-29 4.1 / 4.2, Appendix A / B)
    def test_v20_menu_modes(self):
        # v27 menu: R726 0 | R731 1 | R739 2 | A3rL17 3 | Probe 4; every other mode is internal only (menu None).
        # The v20 pins (A2 1, A3 2, B 3, A3p 4) were superseded in v22-v27.
        self.assertEqual({m: (v["menu"], v["bit"]) for m, v in plan.WRITER_MODES.items()},
                         {"A2": (None, 1), "A3": (None, 2), "B": (None, 4), "A3p": (None, 8), "A3r": (None, 0x10),
                          "A3s": (None, 0x20), "A3rL": (None, 0x100), "D1": (None, 0x200), "A3rL17": (3, 0x800),
                          "R739": (2, 0x2000), "R731": (1, 0x4000), "R726": (0, 0x8000)})
        self.assertNotIn("A1", plan.WRITER_MODES)
        self.assertNotIn("C", plan.WRITER_MODES)
        for m in plan.V27_DROPPED:
            self.assertNotIn(m, plan.WRITER_MODES)
        bits = 0
        for v in plan.WRITER_MODES.values():
            bits |= v["bit"]
        self.assertFalse([u for u in self.t["units"] if u["modes"] & ~bits])
        self.assertIn("modes (u16): bit 0 A2, bit 1 A3, bit 2 B, bit 3 A3p, bit 4 A3r,", plan.avcam_c_header(self.t))

    def _unit_digest(self, m: str) -> tuple[str, int]:
        bit = plan.WRITER_MODES[m]["bit"]
        recs = sorted(f"{u['pa']:08x}:{u['width']}:{u['stock']:08x}:{u['target']:08x}:{u['sys']}:{u['cls']}"
                      for u in self.t["units"] if u["modes"] & bit and u["cls"] != plan.CLS_RCFIT)
        return hashlib.sha256("\n".join(recs).encode()).hexdigest(), len(recs)

    def test_b_and_a3_units_identical_to_v19(self):
        for m, (digest, n) in V19_UNIT_DIGEST.items():
            self.assertEqual(self._unit_digest(m), (digest, n), m)

    def test_v21_is_v20_plus_the_calcrc_units(self):
        """Every mode keeps its v20 units byte for byte; the only new units are class 5 (CalcRC); B gets none."""
        for m, (digest, n) in V20_UNIT_DIGEST.items():
            self.assertEqual(self._unit_digest(m), (digest, n), m)
        rc = [u for u in self.t["units"] if u["cls"] == plan.CLS_RCFIT]
        self.assertEqual(len(rc), 2)
        self.assertFalse([u for u in rc if u["modes"] & plan.WRITER_MODES["B"]["bit"]])

    def test_v21_calcrc_unit_and_segment(self):
        """tbb[0] of the CalcRC aspect switch: one byte at PA 0x035D6432, stock 0x14 (case 0 = 16:9). v27: the 3:2
        case byte 0x0E is shared by A2 and the R rungs (R739 / R731 / R726), the 15:9 case byte 0x33 by the A3 family
        (A3, A3p, A3r, A3s, A3rL, D1, A3rL17; A3rL17 also patches the 15:9 body). Check segment = cmp / bhi / tbb +
        the whole table."""
        rc = sorted((u for u in self.t["units"] if u["cls"] == plan.CLS_RCFIT), key=lambda u: u["modes"])
        b = {m: plan.WRITER_MODES[m]["bit"] for m in plan.WRITER_MODES}
        a3_family = b["A3"] | b["A3p"] | b["A3r"] | b["A3s"] | b["A3rL"] | b["D1"] | b["A3rL17"]
        self.assertEqual([(u["pa"], u["va"], u["width"], u["stock"], u["target"], u["sys"], u["modes"]) for u in rc],
                         [(0x035D6432, 0x635D6432, 1, 0x14, 0x33, 0, a3_family),
                          (0x035D6432, 0x635D6432, 1, 0x14, 0x0E, 0, b["A2"] | b["R739"] | b["R731"] | b["R726"])])
        self.assertEqual(self.avcam[0x635D6432 - plan.AVCAM_VA0:0x635D643A - plan.AVCAM_VA0].hex(),
                         "141b0e242d333c00")
        seg = [s for s in self.t["segments"] if s["cls"] == plan.CLS_RCFIT]
        self.assertEqual([(s["pa"], s["len"], s["modes"], s["sys"], s["runtime"]) for s in seg],
                         # v27: every mode with a CalcRC unit, i.e. all but B (v21 pin: A2 | A3 | A3p)
                         [(0x035D642A, 16, a3_family | b["A2"] | b["R739"] | b["R731"] | b["R726"], 0, False)])
        self.assertEqual(seg[0]["stock_hex"], "062b05d8dfe803f0141b0e242d333c00")
        self.assertEqual(seg[0]["fnv"], plan.fnv1a(bytes.fromhex(seg[0]["stock_hex"])))
        # the CalcRC units are last in the table: written last, restored first. v24 appended the two class-6 units
        # of the 15:9 body (A3rL17) after the two class-5 tbb units (v21 pin: the last two were class 5)
        self.assertEqual([u["cls"] for u in self.t["units"][-4:]], [plan.CLS_RCFIT] * 2 + [plan.CLS_RCCODE] * 2)
        # not an OG_AV_CODE range: tbb reads its table as data
        self.assertFalse([c for c in self.t["code"] if c["pa"] <= 0x035D6432 < c["pa"] + c["len"]])
        for m in ("A2", "A3", "A3p"):
            self.assertIn("rcfit_tbb", self.t["modes"][m]["blocks"])
        self.assertNotIn("rcfit_tbb", self.t["modes"]["B"]["blocks"])
        h = plan.avcam_c_header(self.t)
        for d in ("#define OG_CLS_RCFIT 5u", "#define OG_RCFIT_PA 0x035d6432u", "#define OG_RCFIT_STOCK 0x14u"):
            self.assertIn(d, h)
        r = self.t["rcfit"]
        self.assertEqual((r["stock"], r["table_hex"]), (0x14, "141b0e242d333c00"))
        # v27: every mode but B (v21 pin: A2 / A3 / A3p only). A3rL17 selects the 15:9 table case; its 17:10
        # comes from the class-6 body units, not from this byte
        self.assertEqual({m: (v["aspect"], v["target"]) for m, v in r["modes"].items()},
                         {"A2": ("3:2", 0x0E), "A3": ("15:9", 0x33), "A3p": ("15:9", 0x33), "A3r": ("15:9", 0x33),
                          "A3s": ("15:9", 0x33), "A3rL": ("15:9", 0x33), "D1": ("15:9", 0x33),
                          "A3rL17": ("15:9", 0x33), "R739": ("3:2", 0x0E), "R731": ("3:2", 0x0E),
                          "R726": ("3:2", 0x0E)})
        # model estimate (QEMU stock input scaled by the sensor lines): A3 ~2935x1761 (+4.3 %), A3p 3000.7x1800
        # (+6.6 %, full width), A2 ~2993x1995 (full 3:2)
        self.assertEqual(r["modes"]["A3"]["predicted"]["rc_out"], [2935.2, 1761.1])
        self.assertEqual(r["modes"]["A3p"]["predicted"]["rc_out"], [3000.7, 1800.4])
        self.assertAlmostEqual(r["modes"]["A3p"]["predicted"]["vertical_gain"], 0.066, places=3)
        w, hh = r["modes"]["A2"]["predicted"]["rc_out"]
        self.assertAlmostEqual(w / hh, 1.5, places=3)

    def test_v21_calcrc_switch_disassembly(self):
        try:
            import capstone
        except ImportError:
            self.skipTest("capstone not installed")
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        o = plan.RCFIT_VA - plan.AVCAM_VA0
        ins = [(i.address, i.mnemonic, i.op_str) for i in md.disasm(self.avcam[o:o + 8], plan.RCFIT_VA)]
        self.assertEqual(ins, [(0x635D642A, "cmp", "r3, #6"), (0x635D642C, "bhi", "#0x635d643a"),
                               (0x635D642E, "tbb", "[pc, r3]")])
        table = self.avcam[0x635D6432 - plan.AVCAM_VA0:0x635D6439 - plan.AVCAM_VA0]
        targets = [0x635D6432 + 2 * x for x in table]
        self.assertEqual(targets[0], 0x635D645A)                          # case 0 (16:9)
        self.assertEqual(targets[2], 0x635D644E)                          # case 2 (3:2): A2 target
        self.assertEqual(targets[5], 0x635D6498)                          # case 5 (15:9): A3 / A3p target
        self.assertEqual(len(set(targets)), 7)

    def test_v21_calcrc_stock_check_is_fail_closed(self):
        """Any change in the switch code or table of av-cam.bin stops the table build."""
        for va in (0x635D642A, 0x635D642C, 0x635D642F, 0x635D6432, 0x635D6434, 0x635D6437, 0x635D6439):
            bad = bytearray(self.avcam)
            bad[va - plan.AVCAM_VA0] ^= 0x01
            with self.subTest(va=hex(va)), self.assertRaises(ValueError):
                plan.writer_tables(self.p, bytes(bad))

    def test_v20_spec_pins_and_key_rows(self):
        v = plan.v20_modes(self.p, self.avcam)
        self.assertEqual(plan.changed_digest(plan.changed_map(self.p, v["A3p"])), plan.SPEC_DIGEST["A3p"])
        self.assertEqual(len(plan.changed_map(self.p, v["A3p"])), 402)
        both = plan.a2_targets(self.p, ("ntsc", "pal"))
        self.assertEqual(plan.changed_digest(plan.changed_map(self.p, both)), plan.SPEC_DIGEST["A2_both_systems"])
        self.assertEqual(len(plan.changed_map(self.p, both)), 423)
        self.assertEqual(len(plan.changed_map(self.p, v["A2"])), 406)         # writer: 59.94 Hz rows only
        self.assertEqual(v["spec_rows_checked"], 16 + 15 + 1)
        self.assertEqual(self.t["stock_check"]["spec_key_rows"], 32)
        self.assertGreater(self.t["stock_check"]["file_blocks"], 80)
        # a key row that disagrees with SYNTHESIS stops the build
        rows = ((0x63E19CEC, "7b020000", "59020000"),)
        with self.assertRaises(ValueError):
            plan.spec_check(self.p, self.avcam, v["A3p"], rows)

    def test_v20_lead_units(self):
        """0xFC0A1524 lead word (dfe_trs +0x24): A2 506, A3p 600, A3 and B keep stock 635; no 50 Hz lead unit."""
        lead = {m: [u for u in self.t["units"] if u["pa"] == 0x03E19CEC and u["modes"] & plan.WRITER_MODES[m]["bit"]]
                for m in plan.WRITER_MODES}
        self.assertEqual([(u["width"], u["stock"], u["target"], u["sys"]) for u in lead["A2"]], [(4, 635, 506, 1)])
        self.assertEqual([(u["width"], u["stock"], u["target"], u["sys"]) for u in lead["A3p"]], [(4, 635, 600, 1)])
        self.assertEqual(lead["A3"], [])
        self.assertEqual(lead["B"], [])
        self.assertFalse([u for u in self.t["units"] if u["pa"] == 0x03E16D8C])
        self.assertEqual(int.from_bytes(self.avcam[0x63E19CEC - plan.AVCAM_VA0:0x63E19CF0 - plan.AVCAM_VA0], "little"),
                         635)

    def test_v20_writer_bytes_equal_spec_ntsc_rows(self):
        """The writer's A2 / A3p stores, byte for byte, are the SYNTHESIS rows of 59.94 Hz and common blocks."""
        for m, targets in (("A2", plan.a2_targets(self.p)), ("A3p", plan.a3p_targets(self.p))):
            self.assertEqual(self._mode_bytes(plan.WRITER_MODES[m]["bit"], (0, 1, 2)),
                             plan.changed_map(self.p, targets), m)

    def test_v20_stock_check_is_fail_closed(self):
        """A foreign stock byte in av-cam.bin at an A3p-only / A2-only address stops the table build."""
        for va in (0x63E19CEC, 0x646F13CA, 0x63E21208):
            bad = bytearray(self.avcam)
            bad[va - plan.AVCAM_VA0] ^= 0x01
            with self.subTest(va=hex(va)), self.assertRaises(ValueError):
                plan.writer_tables(self.p, bytes(bad))

    def test_lead_fix_rule(self):
        t = plan.lead_fix(self.p, {}, {"ntsc": 836})          # stock period: lead stays 635
        blk = next(b for b in self.p["blocks"] if b.name == "dfe_trs_ntsc")
        self.assertEqual(t["BLK_SYS[0]:dfe_trs_ntsc"], blk.stock)
        with self.assertRaises(plan.RuleError):               # target period field is not P - 1
            plan.lead_fix(self.p, {}, {"ntsc": 801})
        pal = plan.a2_targets(self.p, ("ntsc", "pal"))
        pb = next(b for b in self.p["blocks"] if b.name == "dfe_trs_pal")
        self.assertEqual(struct.unpack_from("<I", pal["BLK_SYS[1]:dfe_trs_pal"], 0x24)[0], 696 - 201)
        self.assertEqual(struct.unpack_from("<I", pb.stock, 0x24)[0], 635)

    @unittest.skipUnless(A3P_CSV.is_file(), "kitfind A3p CSV not present")
    def test_a3p_equals_synthesis_appendix_a(self):
        rows = _csv_rows(A3P_CSV, [A3P_ADDED_ROW])
        self.assertEqual(hashlib.sha256(A3P_CSV.read_bytes()).hexdigest()[:16], "85c4a2bd04445449")
        self.assertEqual((len(rows), sum(int(r["width"]) for r in rows)), (208, 422))
        want = _csv_changed(rows)
        self.assertEqual(plan.changed_map(self.p, plan.a3p_targets(self.p)), want)
        self.assertEqual(plan.changed_digest(want), plan.SPEC_DIGEST["A3p"])
        ram = [r for r in rows if "RAM" in r["group"]]
        self.assertEqual(sorted(int(r["va"], 16) for r in ram), [0x64200D88, 0x64200D8C, 0x64201B6C])
        for r in rows:                                          # every file-resident stock value is the 4.04 file
            va, w = int(r["va"], 16), int(r["width"])
            f = self.avcam[va - plan.AVCAM_VA0:va - plan.AVCAM_VA0 + w]
            self.assertEqual(f.hex(), "00" * w if "RAM" in r["group"] else r["orig_le_hex"], r["va"])

    @unittest.skipUnless(A2_CSV.is_file(), "r3-fe-timing A2 CSV not present")
    def test_a2_equals_synthesis_appendix_b(self):
        rows = _csv_rows(A2_CSV)
        self.assertEqual(hashlib.sha256(A2_CSV.read_bytes()).hexdigest()[:16], "b40c709f6cd75435")
        self.assertEqual((len(rows), sum(int(r["width"]) for r in rows)), (217, 449))
        want = _csv_changed(rows)
        self.assertEqual(plan.changed_map(self.p, plan.a2_targets(self.p, ("ntsc", "pal"))), want)
        self.assertEqual(plan.changed_digest(want), plan.SPEC_DIGEST["A2_both_systems"])
        ntsc = _csv_changed([r for r in rows if not r["block"].endswith("_pal")])
        self.assertEqual(self._mode_bytes(plan.WRITER_MODES["A2"]["bit"], (0, 1, 2)), ntsc)
        ram = sorted(int(r["va"], 16) for r in rows if "RAM" in r["group"])
        self.assertEqual(ram, [0x64200D10, 0x64200D14, 0x64200D88, 0x64200D8C, 0x64201B3C, 0x64201B6C])
        for r in rows:
            va, w = int(r["va"], 16), int(r["width"])
            f = self.avcam[va - plan.AVCAM_VA0:va - plan.AVCAM_VA0 + w]
            self.assertEqual(f.hex(), "00" * w if "RAM" in r["group"] else r["orig_le_hex"], r["va"])

    def test_mpr_full25(self):
        sites = plan.mpr_sites(self.p, self.libmpr)
        self.assertEqual(len(sites), 18)
        self.assertEqual(sum(1 for s in sites if s["src"] == "kit test 25"), 4)
        self.assertNotIn(0x7BE746, [s["off"] for s in sites])
        for s in sites:
            self.assertEqual(self.libmpr[s["off"]:s["off"] + len(s["stock"])], s["stock"])
            self.assertNotEqual(s["stock"], s["want"])

    def test_libmpr_textrel_identity_at_body_base(self):
        """Reproduces v17 step 0 (`mpr=0744e000 id=bad`, the base also in sesion-17 /proc/163/maps): libmpr.so 4.04
        has DT_TEXTREL, 159376 R_ARM_RELATIVE + 1279 R_ARM_ABS32 words in its r-x segment, 10 of the 12 old raw
        identity windows hold some. Raw hashes of the relocated mapping fail; the relocation-aware ones pass at any
        base; no site overlaps a relocated word."""
        rel = plan.libmpr_text_relocs(self.libmpr)
        self.assertEqual(sum(1 for t in rel.values() if t == plan.R_ARM_RELATIVE), 159376)
        self.assertEqual(sum(1 for t in rel.values() if t == plan.R_ARM_ABS32), 1279)
        sites = plan.mpr_sites(self.p, self.libmpr)
        wins = plan.mpr_ident_windows(self.libmpr, sites)
        self.assertEqual(len(wins), 12)
        self.assertEqual(sum(1 for w in wins if w[3]), 10)
        for base in (0x0744E000, 0x075EF000):
            live = plan.relocate_text(self.libmpr, base, rel)
            raw_bad = [n for n, o, ln, _r in wins if plan.fnv1a(live[o:o + ln]) != plan.fnv1a(self.libmpr[o:o + ln])]
            self.assertEqual(len(raw_bad), 10, hex(base))                         # the old check: id=bad
            for n, o, ln, rl in wins:
                self.assertEqual(_mod_ident_fnv(live, base, o, ln, rl, sites), plan.ident_fnv(self.libmpr, o, ln, rl),
                                 f"{n} @ {base:#x}")
            for st in sites:                                                       # sites read stock at run time
                self.assertEqual(live[st["off"]:st["off"] + len(st["stock"])], st["stock"])


if __name__ == "__main__":
    unittest.main()
