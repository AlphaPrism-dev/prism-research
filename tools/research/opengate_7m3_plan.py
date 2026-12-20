"""Offline ILCE-7M3 4.04 Open Gate site plan and writer tables from a third-party Kit 2 design header
(v17; re-checked against v19; writer modes of Open Gate v20, plus the v21 CalcRC aspect byte).

The header (``m3og_design.h`` in ArcaneLantern/a7iii-open-gate-test, commit 79214aa = v17;
fd0f5f8 = v19) is read as text only: nothing
from that kit is imported, compiled or executed. Its tables are byte arrays ``A<n>[]``, a triplet pool
``PATCHES[]`` and block records::

    {"name", VA, len, A<k>, {poff[27]}, {npatch[27]}}

For test ``t`` (1-based) block bytes are ``stock`` with ``npatch[t-1]`` triplets ``{off_lo, off_hi, value}``
from ``PATCHES[poff[t-1]:]`` applied (the same rule the kit's ``take_block`` documents in its comments).

This module:
  * parses the header and expands the per-test target bytes of every block;
  * maps the kit tests to the analysis modes (A = test 24, B = test 25, C = test 22) and builds the v20 writer modes:
    A2 = kit test 24 (the hardware-run "A1") + the 0xFC0A1524 lead fix (59.94 Hz only), A3 (period 823, +148 rows,
    59.94 Hz only, derived from test 24 by rule; the rule must first reproduce test 24 byte for byte, otherwise A3 is
    emitted as disabled), B = kit test 25 (unchanged from v19) and A3p (period 801, +244 rows + the 0x1524 lead fix,
    59.94 Hz only; same rule). A2 and A3p are SYNTHESIS (sesion-29) Appendix B and Appendix A: their changed bytes
    are pinned by digest and their key rows (section 4.1 / 4.2) are re-checked here;
  * adds the Mode B sites outside the kit: the boot-built 4K descriptor halves (av-cam RAM), the QEMU round-3 av-cam
    sites B-A6/B-A9/B-A10 (source ``qemu-r3``, [E] in emulation only) and the libmpr.so FULL25 gate set
    (r2-mpr-gates REPORT + VERIFY, ROUND2_PLAN 3.1), every byte derived from the firmware by rule;
  * v21: adds one CalcRC unit per row mode (A2, A3, A3p): the case-0 (16:9) byte of the CalcRC aspect switch
    table (tbb at 0x635D642E, table 0x635D6432) set to the stock byte of the 3:2 case (A2) or the 15:9 case (A3,
    A3p), class 5 (written last, restored first; the mod skips it with the menu option RC fit = Stock 16:9). The
    switch code and the whole table are re-read and decoded from av-cam.bin; B gets no unit there;
  * checks every stock byte against local 4.04 files (av-cam.bin: file offset = VA - 0x635C6000;
    libmpr.so: file offset = VA) and labels runtime-only blocks (zero in the file, built at boot) as such;
  * writes a JSON plan, the C header ``mods/opengate_7m3/og_libmpr_sites.h`` (libmpr sites) and the C header
    ``mods/opengate_7m3/og_avcam_sites.h`` (per-mode av-cam store units and page segments for the writer).

It reads firmware only. It writes only to the paths given on the command line. Output is deterministic.

    python -m tools.research.opengate_7m3_plan --header <m3og_design.h> --fw-dev <.../0700_part_image/dev> \
        --json build/opengate-v17/opengate_7m3_plan.json [--c-header mods/opengate_7m3/og_libmpr_sites.h] \
        [--avcam-header mods/opengate_7m3/og_avcam_sites.h]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

AVCAM_VA0 = 0x635C6000          # av-cam.bin file offset 0 (ORIL image), PA = VA - 0x60000000
PHYS_DELTA = 0x60000000
AVCAM_SHA256 = "e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7"
LIBMPR_SHA256 = "16b0260a33748838ba05fdb79e11392e7562052f79ed072123b1bf991bab966d"
LIBMPR_TEXT_LEN = 0x00BCA000
N_TESTS = 27
PAGE = 0x1000
MEMRSV_PA = (0x02E68000, 0x048C6000)   # cmdline memrsv=0x1A5E000@0x02E68000 (r3-coherent-write VERIFY)

MODES = {
    "A": {"test": 24, "label": "Full frame squeezed into 3840x2160"},
    "B": {"test": 25, "label": "Full frame recorded at 3456x2304"},
    "C": {"test": 22, "label": "1.185x crop squeezed into 3840x2160"},
}
EXCLUDED_TESTS = {26: "needs dmm.ko .bss (kernel memory)", 27: "needs dmm.ko .bss (kernel memory)"}

# Writer modes. "menu" = v27 SMNU Mode index (None: not in the menu; v27 menu R726 0 (default) | R731 1 | R739 2 |
# A3rL17 3 | Probe 4, no Off option: Mod Status is the on/off switch). "bit" is the mode
# mask bit in og_avcam_sites.h (u16 since v23; bit 7 = 0x80 is the mod's OG_BIT_RCFIT run flag and never a mode bit).
# v20: Mode C (kit test 22, no frames on hardware) and Mode A1 (kit test 24, truncated at ~69 % of the rows on
# hardware) are gone; A2 = A1 + the 0x1524 lead fix, A3p = +244 rows at period 801 + the lead fix.
WRITER_MODES = {
    "A2": {"menu": None, "bit": 1, "label": "kit test 24 + 0xFC0A1524 lead 635 -> 506 (59.94 Hz only)"},
    "A3": {"menu": None, "bit": 2, "label": "test 24 rule at period 823, +148 rows (59.94 Hz only)"},
    "B": {"menu": None, "bit": 4, "label": "kit test 25 + 4K descriptor + libmpr FULL25 (3456x2304)"},
    "A3p": {"menu": None, "bit": 8, "label": "test 24 rule at period 801, +244 rows + 0x1524 lead 635 -> 600 "
                                         "(59.94 Hz only)"},
    # v22 (sesion-29 lines/VERIFY 2 + 4): the SMNU Mode item holds at most 6 options, so the v22 menu is
    # Off | A3 | A3r | A3s | Probe and the mod maps it to these modes (A2, B, A3p stay in the tables, not in the menu)
    "A3r": {"menu": None, "bit": 16, "label": "A3 with the sensor block triple of the stock rule for first row 299 "
                                           "(0x002C/0x002E/0x0012 = 2/19/25; 59.94 Hz only)"},
    "A3s": {"menu": None, "bit": 32, "label": "test 24 rule at +88 rows (first row 329, stock triple 4/17/23), period "
                                              "by the occupancy rule (59.94 Hz only)"},
    # v23 (sesion-29 v23/DESIGN.md 2 + VERIFY.md): menu Off | A3r | A3rL | D1 | D2 | Probe. A3 and A3s leave the
    # menu (A3s is the base of D1 / D2). Bits 8-10 (bit 6 stays free, bit 7 is OG_BIT_RCFIT in the mod).
    "A3rL": {"menu": None, "bit": 0x100, "label": "A3r + DFE row-mask origin 0xFC0A1D14/0xFC0A2D14 324 -> 246 "
                                               "(S = 78; 59.94 Hz only)"},
    "D1": {"menu": None, "bit": 0x200, "label": "A3s + A2 transfer pace (period 707, lead 506, H2 707, derived 0x20; "
                                            "59.94 Hz only; diagnostic)"},
    # v26: D2 (camera-tested in v23) leaves the tables; its bit 10 goes to T2 (v23_modes still builds and checks D2).
    # v24 (sesion-29 v24/DESIGN.md): menu Off | A3r | A3rL | A3rL17 | Probe. D1 / D2 leave the menu (camera-tested
    # in v23; their units stay in the tables like A3 / A3s). Bit 11.
    "A3rL17": {"menu": 3, "bit": 0x800, "label": "A3rL + CalcRC 15:9 case immediates 15/9 -> 17/10 (two av-cam code "
                                                 "bytes, I-cache not maintained; 59.94 Hz only)"},
    # v25 (sesion-29 v25/DESIGN.md): the Mode item keeps the v24 options (the SMNU item holds at most 6); a fourth
    # submenu item (cfg[3], page 1) holds the pace modes ("pace" = its option index, 0 = Off). Bits 12-15 and the free
    # bit 6 (0x40; bit 7 = 0x80 stays OG_BIT_RCFIT).
    # v26 (sesion-29 v26/DESIGN.md, route R1 of alt_routes/ALTERNATIVES.md): the v25 P / T modes leave the tables
    # (camera-tested with v25 before v26 is loaded); the same item, renamed "Full height", holds the R1 full-width
    # pace rungs on the same bits. R739m = R739 with the alternative c = 0 mask-origin term (bracket).
    # v27 (sesion-29 v27/DESIGN.md, daily-use menu after the 2026-12-19 camera test of v26): the Full height item,
    # R750, R739m (wrong mask origin on the camera: PD row lines) and T2 (wrong list) leave the menu AND the tables;
    # R739 / R731 / R726 move to the Mode item and keep their v26 bits and units byte for byte (no new value, no new
    # site). Bits 0x1000 / 0x400 / 0x40 are free.
    "R739": {"menu": 2, "bit": 0x2000, "label": "A3rL rule at +556 rows, period 739, lead 635, D14 origin "
                                                "38 (c = 0, term 8), CalcRC 3:2 (59.94 Hz only)"},
    "R731": {"menu": 1, "bit": 0x4000, "label": "A3rL rule at +600 rows, period 731, lead 635, D14 origin "
                                                "16 (c = 0, term 8), CalcRC 3:2 (59.94 Hz only)"},
    "R726": {"menu": 0, "bit": 0x8000, "label": "A3rL rule at +624 rows (kit test 24 window), period 726, "
                                                "lead 635, D14 origin 4 (c = 0, term 8), CalcRC 3:2 "
                                                "(59.94 Hz only)"},
}
V27_DROPPED = ("R750", "T2", "R739m")     # v26 modes not in the v27 tables (checked in writer_tables)
RCFIT_BIT_RESERVED = 0x80                 # OG_BIT_RCFIT of the mod: no writer mode may use it

# Flags the kit's tests 9-27 set in av-cam RAM besides the blocks (m3og.c TEST_SETS_FLAGS, design header
# GUARD_VA / DFELOG_VA). Addresses and bits are re-read from the header defines by writer_tables().
KIT_FLAG_WRITES = [
    {"name": "guard_noforce", "va": 0x6433CD5E, "set_bits": 0x40,
     "note": "skips the forced exception of the S-Ele refresh loop (A1 report); hides a fault, does not fix it"},
    {"name": "dfelog", "va": 0x6404D242, "set_bits": 0x0F, "note": "front-end status print on drive change"},
]

_ARR_RE = re.compile(r"static const u8 (\w+)\[(\d+)\]\s*=\s*\{(.*?)\};", re.S)
_BLOCK_RE = re.compile(
    r'\{"(\w+)",\s*(0x[0-9a-fA-F]+)u?,\s*(\d+),\s*(\w+),\s*\{([^}]*)\},\s*\{([^}]*)\}\}'
)
_TABLE_RE = re.compile(r"static const struct block (\w+)(\[[^\]]*\])*\s*=\s*\{(.*?)\n\};", re.S)
_DEF_RE = re.compile(r"^#define\s+(\w+)\s+(0x[0-9a-fA-F]+|\d+)u?\b", re.M)


@dataclass
class Block:
    group: str
    name: str
    va: int
    length: int
    stock: bytes
    poff: list[int]
    npatch: list[int]
    targets: dict[int, bytes] = field(default_factory=dict)

    def target(self, test: int) -> bytes:
        return self.targets[test]

    def diffs(self, test: int) -> list[tuple[int, int, int]]:
        t = self.targets[test]
        return [(i, self.stock[i], t[i]) for i in range(self.length) if t[i] != self.stock[i]]


def _ints(s: str) -> list[int]:
    return [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", s)]


def parse_header(text: str) -> dict:
    arrays: dict[str, bytes] = {}
    for m in _ARR_RE.finditer(text):
        vals = _ints(m.group(3))
        if len(vals) != int(m.group(2)):
            raise ValueError(f"array {m.group(1)}: {len(vals)} values, declared {m.group(2)}")
        arrays[m.group(1)] = bytes(vals)
    if "PATCHES" not in arrays:
        raise ValueError("PATCHES pool not found")
    pool = arrays["PATCHES"]
    blocks: list[Block] = []
    for tm in _TABLE_RE.finditer(text):
        group = tm.group(1)
        body = tm.group(3)
        for part_i, part in enumerate(re.split(r"\n\s*\},\s*\n\s*\{", body)) if group == "BLK_SYS" else [(0, body)]:
            for bm in _BLOCK_RE.finditer(part):
                name, va, ln, arr, poff, npatch = bm.groups()
                poff_l, np_l = _ints(poff), _ints(npatch)
                if len(poff_l) != N_TESTS or len(np_l) != N_TESTS:
                    raise ValueError(f"block {name}: expected {N_TESTS} poff/npatch entries")
                stock = arrays[arr]
                ln_i = int(ln)
                if len(stock) != ln_i:
                    raise ValueError(f"block {name}: stock array {arr} has {len(stock)} bytes, block {ln_i}")
                g = f"{group}[{part_i}]" if group == "BLK_SYS" else group
                b = Block(g, name, int(va, 16), ln_i, stock, poff_l, np_l)
                for t in range(1, N_TESTS + 1):
                    buf = bytearray(stock)
                    base = poff_l[t - 1]
                    for k in range(np_l[t - 1]):
                        lo, hi, v = pool[base + 3 * k: base + 3 * k + 3]
                        off = lo | hi << 8
                        if off >= ln_i:
                            raise ValueError(f"block {name} test {t}: triplet offset {off:#x} outside block")
                        buf[off] = v
                    b.targets[t] = bytes(buf)
                blocks.append(b)
    if not blocks:
        raise ValueError("no block tables found")
    defines = {m.group(1): int(m.group(2), 0) for m in _DEF_RE.finditer(text)}
    return {"arrays": arrays, "blocks": blocks, "defines": defines}


def classify(block: Block) -> str:
    """Memory region of a block (from its group and VA)."""
    if block.group == "BLK_MPR":
        return "libmpr"
    if block.group == "BLK_KDM":
        return "dmm_bss"
    if AVCAM_VA0 <= block.va < 0x70000000:
        return "avcam"
    raise ValueError(f"unknown region for {block.name}")


ACCESS = {
    "avcam": {
        "process": "none (av-cam is the camera-core image in DRAM, not mapped in any Linux process)",
        "path": "/dev/mem O_RDWR (no O_SYNC by default) single 4 KiB mmap2 MAP_SHARED page write from im.elf",
        "allowed": True,
        "why": "owner authorization for the Open Gate mod: single-page mmap2, stock check, readback, full restore; "
               "no read()/pread()/pwrite(), no scans, no page-table walks",
    },
    "libmpr": {
        "process": "im.elf (libmpr.so is in the ILCE-7M3 im.elf reference layout, 0x075EF000-0x081B9000)",
        "path": "in-process mprotect + store + cacheflush (the Mod Loader v2 core's own hook path)",
        "allowed": True,
        "why": "same mechanism the loader core uses to install camera-tested mod hooks",
    },
    "dmm_bss": {
        "process": "kernel module memory",
        "path": "/dev/mem write after a kernel page-table walk",
        "allowed": False,
        "why": "kernel memory and page-table walks are excluded",
    },
}


def verify(blocks: list[Block], avcam: bytes | None, libmpr: bytes | None) -> dict[str, str]:
    """Per block: 'match', 'mismatch', 'runtime' (zero in the file), or 'unchecked'."""
    out = {}
    for b in blocks:
        key = f"{b.group}:{b.name}"
        region = classify(b)
        if region == "avcam" and avcam is not None:
            off = b.va - AVCAM_VA0
            if off + b.length > len(avcam):
                out[key] = "runtime"          # .bss beyond the file image
                continue
            got = avcam[off: off + b.length]
            if got == b.stock:
                out[key] = "match"
            elif not any(got):
                out[key] = "runtime"
            else:
                out[key] = "mismatch"
        elif region == "libmpr" and libmpr is not None:
            got = libmpr[b.va: b.va + b.length]
            out[key] = "match" if got == b.stock else "mismatch"
        else:
            out[key] = "unchecked"
    return out


def fnv1a(data: bytes) -> int:
    h = 0x811C9DC5
    for c in data:
        h ^= c
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def build_plan(parsed: dict, status: dict[str, str]) -> dict:
    blocks: list[Block] = parsed["blocks"]
    plan = {"modes": {}, "excluded_tests": {str(k): v for k, v in EXCLUDED_TESTS.items()},
            "kit_flag_writes": [dict(f, va=hex(f["va"])) for f in KIT_FLAG_WRITES], "access": ACCESS}
    for mode, info in MODES.items():
        t = info["test"]
        sites, totals = [], {"avcam": 0, "libmpr": 0, "dmm_bss": 0}
        for b in blocks:
            d = b.diffs(t)
            if not d:
                continue
            region = classify(b)
            totals[region] += len(d)
            sites.append({
                "group": b.group, "block": b.name, "region": region, "va": hex(b.va),
                "pa": hex(b.va - PHYS_DELTA) if region == "avcam" else None,
                "length": b.length, "changed": len(d), "stock_status": status.get(f"{b.group}:{b.name}"),
                "stock_hex": b.stock.hex(), "target_hex": b.target(t).hex(),
            })
        sys_split = {g: sum(s["changed"] for s in sites if s["group"] == g) for g in ("BLK_SYS[0]", "BLK_SYS[1]")}
        plan["modes"][mode] = {
            "kit_test": t, "label": info["label"], "changed_bytes": totals,
            "changed_bytes_one_tv_system": {"ntsc": totals["avcam"] - sys_split["BLK_SYS[1]"] + totals["libmpr"],
                                            "pal": totals["avcam"] - sys_split["BLK_SYS[0]"] + totals["libmpr"]},
            "implementable_under_rules": all(ACCESS[s["region"]]["allowed"] for s in sites),
            "sites": sites,
        }
    return plan


# ---------------------------------------------------------------------------------------------- libmpr FULL25
# Mode B libmpr sites beyond the kit's four blocks (ROUND2_PLAN 3.1 B-L7..B-L20, r2-mpr-gates REPORT + VERIFY).
# Only the address and the field kind are listed here; stock bytes are re-read from libmpr.so and the new bytes are
# computed from the 3840x2160 -> 3456x2304 rule. 0x7BE746 is left out (hvcC path, VERIFY 2: unneeded).
# kind: "imm" = Thumb-2 modified immediate (address = imm8 byte, instruction at address - 2);
#       "wh"  = u16 width, u16 height literal; "u32" = one u32 width or height.
MPR_NEW25 = (
    (0x94F884, "wh", "", "mpr_g1_row0"),
    (0x94F890, "wh", "", "mpr_g1_row1"),
    (0x7BBF14, "imm", "w", "mpr_cnmr_w"),
    (0x8D8064, "wh", "", "mpr_dbglobal"),
    (0x7B1052, "imm", "h", "mpr_aspect_h"),
    (0x7B1058, "imm", "w", "mpr_aspect_w"),
    (0x3DB3BE, "imm", "w", "mpr_mrec_w"),
    (0x3DB3C2, "imm", "h", "mpr_mrec_h"),
    (0x608882, "imm", "h", "mpr_xavcw_h"),
    (0x27A036, "imm", "w", "mpr_multiview_w"),
    (0x7BD31C, "imm", "w", "mpr_avcc_msnv"),
    (0x7BD234, "imm", "w", "mpr_avcc_xavc"),
    (0xA41128, "u32", "w", "mpr_metamgr_w"),
    (0xA4112C, "u32", "h", "mpr_metamgr_h"),
)
STOCK_WH = (3840, 2160)
MODE_B_WH = (3456, 2304)


def thumb_expand_imm(i: int, imm3: int, imm8: int) -> int:
    imm12 = (i << 11) | (imm3 << 8) | imm8
    if imm12 >> 10 == 0:
        t = (imm12 >> 8) & 3
        return [imm8, imm8 << 16 | imm8, imm8 << 24 | imm8 << 8, imm8 * 0x01010101][t]
    un, rot = 0x80 | (imm12 & 0x7F), (imm12 >> 7) & 0x1F
    return ((un >> rot) | (un << (32 - rot))) & 0xFFFFFFFF


def mpr_rule_site(libmpr: bytes, va: int, kind: str, fld: str) -> tuple[bytes, bytes]:
    """(stock, new) bytes of one FULL25 site, re-read from libmpr.so; raises if the stock is not as expected."""
    if kind == "imm":
        hw1, hw2 = struct.unpack_from("<HH", libmpr, va - 2)
        if (hw1 & 0xFA00) != 0xF000 or hw2 & 0x8000:
            raise ValueError(f"{va:#x}: not a Thumb-2 modified-immediate instruction")
        i, imm3, imm8 = (hw1 >> 10) & 1, (hw2 >> 12) & 7, hw2 & 0xFF
        old = STOCK_WH[0 if fld == "w" else 1]
        new = MODE_B_WH[0 if fld == "w" else 1]
        if thumb_expand_imm(i, imm3, imm8) != old:
            raise ValueError(f"{va:#x}: immediate is not {old:#x}")
        cand = [k for k in range(256) if thumb_expand_imm(i, imm3, k) == new]
        if len(cand) != 1:
            raise ValueError(f"{va:#x}: {new:#x} not encodable with the same rotation")
        return bytes([imm8]), bytes([cand[0]])
    if kind == "wh":
        if struct.unpack_from("<HH", libmpr, va) != STOCK_WH:
            raise ValueError(f"{va:#x}: literal is not 3840x2160")
        return libmpr[va:va + 4], struct.pack("<HH", *MODE_B_WH)
    if kind == "u32":
        idx = 0 if fld == "w" else 1
        if struct.unpack_from("<I", libmpr, va)[0] != STOCK_WH[idx]:
            raise ValueError(f"{va:#x}: u32 is not {STOCK_WH[idx]}")
        return libmpr[va:va + 4], struct.pack("<I", MODE_B_WH[idx])
    raise ValueError(kind)


# Kit 2 v19 added two libmpr blocks to test 25 (the XAVC size table rows at 0x94F884/0x94F890 and the movie resource
# width compare at 0x7BBF12). Both were already FULL25 rule sites here. With a rule set, such a kit block is a
# cross-check only: every byte it changes must be covered by rule sites with the same stock and target byte, and it
# adds no site of its own. Without rule sites it is used as a site (as the other kit blocks are).
MPR_KIT_CROSSCHECK = ("mpr_sizetable", "mpr_resource_w")


def mpr_kit_crosscheck(block_name: str, off: int, stock: bytes, want: bytes, rule_sites: list[dict]) -> list[str]:
    """Names of the rule sites that cover every changed byte of a kit block; raises on any uncovered or different byte."""
    used = []
    for k, (s0, w0) in enumerate(zip(stock, want)):
        if s0 == w0:
            continue
        a = off + k
        hit = [r for r in rule_sites if r["off"] <= a < r["off"] + len(r["stock"])]
        if len(hit) != 1:
            raise ValueError(f"{block_name}: kit byte {a:#x} is covered by {len(hit)} rule sites")
        r = hit[0]
        if r["stock"][a - r["off"]] != s0 or r["want"][a - r["off"]] != w0:
            raise ValueError(f"{block_name}: kit byte {a:#x} {s0:#04x}->{w0:#04x} differs from rule site {r['name']}")
        if r["name"] not in used:
            used.append(r["name"])
    return used


def mpr_sites(parsed: dict, libmpr: bytes | None, test: int = MODES["B"]["test"], rules: bool = True,
              crosschecks: list | None = None) -> list[dict]:
    """Kit test-25 libmpr blocks (from the header) followed by the FULL25 rule sites (from libmpr.so; only with
    ``rules`` and a libmpr image). Kit v19 blocks in MPR_KIT_CROSSCHECK are verified against the rule sites instead of
    being added (``crosschecks`` receives one record per verified block)."""
    out, rule_out, deferred = [], [], []
    for b in parsed["blocks"]:
        if b.group == "BLK_MPR":
            site = {"name": b.name, "off": b.va, "stock": b.stock, "want": b.target(test), "src": "kit test 25"}
            if b.name in MPR_KIT_CROSSCHECK and libmpr is not None and rules:
                deferred.append(site)
            else:
                out.append(site)
    if libmpr is not None and rules:
        for va, kind, fld, name in MPR_NEW25:
            st, nw = mpr_rule_site(libmpr, va, kind, fld)
            rule_out.append({"name": name, "off": va, "stock": st, "want": nw, "src": f"rule {kind} {fld}".strip()})
        for d in deferred:
            if libmpr[d["off"]:d["off"] + len(d["stock"])] != d["stock"]:
                raise ValueError(f"{d['name']}: stock bytes differ from libmpr.so")
            covered = mpr_kit_crosscheck(d["name"], d["off"], d["stock"], d["want"], rule_out)
            if not covered:
                raise ValueError(f"{d['name']}: kit test {test} changes no byte of this block")
            if crosschecks is not None:
                crosschecks.append({"kit_block": d["name"], "off": d["off"], "len": len(d["stock"]),
                                    "changed": sum(x != y for x, y in zip(d["stock"], d["want"])),
                                    "covered_by": covered})
        out.extend(rule_out)
    for s in out:
        if libmpr is not None and libmpr[s["off"]:s["off"] + len(s["stock"])] != s["stock"]:
            raise ValueError(f"{s['name']}: stock bytes differ from libmpr.so")
    spans = sorted((s["off"], s["off"] + len(s["stock"])) for s in out)
    for (a0, a1), (b0, _b1) in zip(spans, spans[1:]):
        if b0 < a1:
            raise ValueError(f"libmpr sites overlap at {b0:#x}")
    return out


R_ARM_ABS32, R_ARM_RELATIVE = 2, 23
IDREL_ABS = 0x8000


def libmpr_text_relocs(libmpr: bytes) -> dict[int, int]:
    """{file offset: reloc type} of every dynamic relocation inside the first (r-x) PT_LOAD of libmpr.so.

    The library is built with DT_TEXTREL: ld.so patches these words in the text mapping at load time, so the live
    bytes there differ from the file (R_ARM_RELATIVE: word + load base; R_ARM_ABS32: symbol value + word). Only
    those two types are expected inside text; anything else raises. Plain ELF32 LE parsing, no dependency."""
    if libmpr[:4] != b"\x7fELF" or libmpr[4] != 1 or libmpr[5] != 1:
        raise ValueError("libmpr.so: not ELF32 little-endian")
    phoff, shoff = struct.unpack_from("<II", libmpr, 0x1C)
    phentsize, phnum, shentsize, shnum = struct.unpack_from("<HHHH", libmpr, 0x2A)
    text = None
    for i in range(phnum):
        p_type, p_off, p_va, _pa, p_filesz, _ms, p_flags, _al = struct.unpack_from("<8I", libmpr, phoff + i * phentsize)
        if p_type == 1:
            if p_off != 0 or p_va != 0 or not p_flags & 1:
                raise ValueError("libmpr.so: first PT_LOAD is not the r-x segment at offset 0 / VA 0")
            text = p_filesz
            break
    if text is None:
        raise ValueError("libmpr.so: no PT_LOAD")
    out: dict[int, int] = {}
    for i in range(shnum):
        _n, sh_type, _f, _a, sh_off, sh_size, _l, _i, _al, sh_ent = struct.unpack_from("<10I", libmpr,
                                                                                        shoff + i * shentsize)
        if sh_type == 4:
            raise ValueError("libmpr.so: SHT_RELA not expected on ARM")
        if sh_type != 9:
            continue
        for o in range(sh_off, sh_off + sh_size, sh_ent or 8):
            r_off, r_info = struct.unpack_from("<II", libmpr, o)
            if r_off >= text:
                continue
            t = r_info & 0xFF
            if t not in (R_ARM_ABS32, R_ARM_RELATIVE) or r_off & 3:
                raise ValueError(f"libmpr.so: unexpected text reloc type {t} at {r_off:#x}")
            out[r_off] = t
    return out


def mpr_ident_windows(libmpr: bytes, sites: list[dict]) -> list[tuple[str, int, int, list[int]]]:
    """Identity windows (name, off, len, idrel words): the ELF header and every 4 KiB page that holds a site.
    Raises if a site overlaps a relocated word (its stock bytes could not be checked against the file)."""
    rel = libmpr_text_relocs(libmpr)
    for s in sites:
        for a in range(s["off"] & ~3, s["off"] + len(s["stock"]), 4):
            if a in rel:
                raise ValueError(f"{s['name']}: site overlaps a load-time relocation at {a:#x}")
    out = []
    for name, off, ln in [("elf_header", 0, 0x34)] + [(f"page_{p:06x}", p, PAGE)
                                                      for p in sorted({s["off"] & ~0xFFF for s in sites})]:
        rl = []
        for a in range(off, off + ln, 4):
            if a in rel:
                if a + 4 > off + ln:
                    raise ValueError(f"reloc word {a:#x} crosses the end of window {name}")
                rl.append((a - off) | (IDREL_ABS if rel[a] == R_ARM_ABS32 else 0))
        out.append((name, off, ln, rl))
    return out


def ident_fnv(libmpr: bytes, off: int, ln: int, idrel: list[int]) -> int:
    """FNV-1a of a window as the mod computes it on the live mapping: RELATIVE words un-relocated (= file word),
    ABS32 words as zero. Site bytes are stock in the file already."""
    b = bytearray(libmpr[off:off + ln])
    for r in idrel:
        if r & IDREL_ABS:
            o = r & 0xFFF
            b[o:o + 4] = bytes(4)
    return fnv1a(bytes(b))


def relocate_text(text: bytes, base: int, relocs: dict[int, int], abs_value: int = 0x5A5A0000) -> bytes:
    """The r-x mapping as ld.so leaves it at load base ``base`` (TEXTREL applied) for file-view bytes ``text``
    (``relocs`` from ``libmpr_text_relocs``): RELATIVE word += base, ABS32 word += a symbol value (``abs_value`` +
    offset: arbitrary, not the file). For tests and diagnostics."""
    img = bytearray(text[:LIBMPR_TEXT_LEN].ljust(LIBMPR_TEXT_LEN, b"\0"))
    for a, t in relocs.items():
        w = struct.unpack_from("<I", img, a)[0]
        struct.pack_into("<I", img, a, (w + (base if t == R_ARM_RELATIVE else abs_value + a)) & 0xFFFFFFFF)
    return bytes(img)


def unrelocate_text(live: bytes, base: int, relocs: dict[int, int], abs_value: int = 0x5A5A0000) -> bytes:
    """Inverse of ``relocate_text`` (same ``abs_value``): the live mapping back in file view."""
    img = bytearray(live)
    for a, t in relocs.items():
        if a + 4 <= len(img):
            w = struct.unpack_from("<I", img, a)[0]
            struct.pack_into("<I", img, a, (w - (base if t == R_ARM_RELATIVE else abs_value + a)) & 0xFFFFFFFF)
    return bytes(img)


def c_header(parsed: dict, libmpr: bytes | None, test: int = MODES["B"]["test"], rules: bool = True) -> str:
    sites = mpr_sites(parsed, libmpr, test, rules)
    lines = [
        "/* Generated by tools/research/opengate_7m3_plan.py from the Kit 2 design header (data only) and the",
        f" * ILCE-7M3 4.04 libmpr.so (sha256 {LIBMPR_SHA256[:16]}...): Mode B (3456x2304) sites = kit test {test}",
        " * blocks + the FULL25 gate set (rule 3840x2160 -> 3456x2304, stock re-read from libmpr.so).",
        " * Offsets are libmpr.so file offsets = offsets from the r-xp mapping base. Do not edit by hand. */",
        "#ifndef OG_LIBMPR_SITES_H",
        "#define OG_LIBMPR_SITES_H",
        f"#define OG_MPR_TEXT_LEN 0x{LIBMPR_TEXT_LEN:08x}u",
        f"#define OG_MPR_N_SITES {len(sites)}u",
        "typedef struct { uint32_t off; uint8_t len; uint8_t stock[7]; uint8_t want[7]; } og_mpr_site_t;",
        "static const og_mpr_site_t OG_MPR_SITES[OG_MPR_N_SITES] = {",
    ]
    for s in sites:
        if len(s["stock"]) > 7:
            raise ValueError(f"{s['name']}: longer than the 7-byte C slot")
        st = ", ".join(f"0x{x:02x}" for x in s["stock"])
        tg = ", ".join(f"0x{x:02x}" for x in s["want"])
        lines.append(f"    {{0x{s['off']:08x}u, {len(s['stock'])}u, {{{st}}}, {{{tg}}}}}, /* {s['name']} */")
    lines.append("};")
    if libmpr is not None:
        idents = mpr_ident_windows(libmpr, sites)
        relw = [r for _n, _o, _l, rl in idents for r in rl]
        lines.append(f"#define OG_MPR_N_IDENT {len(idents)}u")
        lines.append(f"#define OG_MPR_N_IDREL {len(relw)}u")
        lines.append("/* libmpr.so has DT_TEXTREL: ld.so rewrites R_ARM_RELATIVE words (+load base) and R_ARM_ABS32 words")
        lines.append(" * (symbol value) inside the r-x segment, so the live text is not the file. A window is hashed with every")
        lines.append(" * RELATIVE word read back as (live - base), every ABS32 word as 0 and every site as its stock bytes.")
        lines.append(" * idrel: bits 0-11 = word offset inside the window, bit 15 = ABS32 (else RELATIVE). */")
        lines.append("typedef struct { uint32_t off; uint32_t len; uint32_t fnv; uint16_t r_first; uint16_t r_count; }"
                     " og_mpr_ident_t;")
        lines.append("/* FNV-1a 32 of the stock 4.04 bytes as described above. */")
        lines.append("static const og_mpr_ident_t OG_MPR_IDENT[OG_MPR_N_IDENT] = {")
        first = 0
        for name, off, ln, rl in idents:
            lines.append(f"    {{0x{off:08x}u, 0x{ln:x}u, 0x{ident_fnv(libmpr, off, ln, rl):08x}u, {first}u, "
                         f"{len(rl)}u}}, /* {name} */")
            first += len(rl)
        lines.append("};")
        lines.append("static const uint16_t OG_MPR_IDREL[OG_MPR_N_IDREL ? OG_MPR_N_IDREL : 1] = {")
        for k in range(0, len(relw), 12):
            lines.append("    " + ", ".join(f"0x{r:04x}" for r in relw[k:k + 12]) + ",")
        lines.append("};")
    lines.append("#endif")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------- Mode A3 rule
class RuleError(ValueError):
    pass


# Firmware constants of the 4K 24p drive (r3-dfe-timing REPORT 1/3/5 + VERIFY R2); every one is asserted against
# the stock bytes and the kit's test-24 bytes before it is used.
LINES_FIELD = 3436        # transfer list lines field (V-1) and DFE line counts
FE_STEP_OFF = 0x20E       # FE record vertical step (u16, 4096 = 1.0)
FE_STEP_STOCK = 5818
OF0_TOTAL_OFF = 0x94      # dfe_of0 u32 = 95 * (LINES_FIELD + 1 + D) - 1
MUX_TOTAL_OFF = 0x1C      # dfe_mux0 u32 = 760 * (3426 + D)
TRS_LINES_OFFS = (0x1C, 0x96)
TRS_PERIOD_OFF = 0x1E     # transfer list period field = P - 1
REGLIST_WINDOW = ((0x646F13CA, 0x646F13E2, 373, -1), (0x646F13FA, 0x646F1412, 1706, +1))  # lo, hi, stock, sign
A3_PARAMS = {"rows": 148, "period": {"ntsc": 823}}
A1_PARAMS = {"rows": 624, "period": {"ntsc": 707, "pal": 696}}
A3P_PARAMS = {"rows": 244, "period": {"ntsc": 801}}
# Transfer list lead word (0xFC0A1524) inside the dfe_trs blocks: stock 635 = period 836 - 201 (the period-201 rule
# held by 6 of 7 non-PAL lists, SYNTHESIS sesion-29 section 3). Kit test 24 leaves it at 635 (A1's stale lead).
TRS_LEAD_OFF = 0x24
TRS_LEAD_GAP = 201

# v22: sensor "block triple" of reglist column 14 (byte = reglist row + 4 + 14; sesion-29 lines/VERIFY 2). In every
# stock column with a window, 0x002C = 2 * floor(first / 164), 0x002E = 21 - 0x002C, 0x0012 = 27 - 0x002C (minus 1
# where 0x0717 > 2; column 14 has 0x0717 = 2). Stock 4K (first row 373) = 4/17/23; kit test 24 (first row 61) and
# v21 A3 = 0/21/27; kit test 17 (first row 281) = 2/19/25; kit test 16 (first row 329) = stock 4/17/23.
TRIPLE_VA = {0x0012: 0x646F04E2, 0x002C: 0x646F0662, 0x002E: 0x646F067A}


def block_triple(first: int) -> dict[int, int]:
    """{sensor register: column-14 value} of the block triple for window first row ``first`` (stock rule)."""
    c = 2 * (first // 164)
    return {0x0012: 27 - c, 0x002C: c, 0x002E: 21 - c}


# v22: transfer period by occupancy (sesion-29 lines/VERIFY 4, A3s): the largest period with period x lines
# <= 98.3 % of the 23.976 frame (525 x 5720 clk), never above the stock period 836. It reproduces every rule-built
# variant (+148 -> 823 = A3, +244 -> 801 = A3p, +252 -> 800, +312 -> 787; r3-fe-timing variants*.py) and stock 836 at
# +0; any cap in [0.98275, 0.98307) gives the same periods. Checked by occupancy_period_check().
OCC_FRAME_CLK = 525 * 5720
OCC_CAP = 0.983
TRS_PERIOD_STOCK = 836


def occupancy_period(rows: int) -> int:
    return min(TRS_PERIOD_STOCK, int(OCC_CAP * OCC_FRAME_CLK // (LINES_FIELD + 1 + rows)))


def occupancy_period_check() -> None:
    for rows, p in ((0, TRS_PERIOD_STOCK), (A3_PARAMS["rows"], A3_PARAMS["period"]["ntsc"]),
                    (A3P_PARAMS["rows"], A3P_PARAMS["period"]["ntsc"]), (252, 800), (312, 787)):
        if occupancy_period(rows) != p:
            raise RuleError(f"occupancy rule gives {occupancy_period(rows)} for +{rows} rows, not {p}")


A3R_PARAMS = {"rows": A3_PARAMS["rows"], "period": dict(A3_PARAMS["period"]), "triple": "rule"}
A3S_PARAMS = {"rows": 88, "period": {"ntsc": occupancy_period(88)}, "triple": "rule"}


def _sys_of(b: Block) -> str | None:
    return {"BLK_SYS[0]": "ntsc", "BLK_SYS[1]": "pal"}.get(b.group)


def rule_targets(parsed: dict, rows: int, periods: dict[str, int], kit_test: int = 24,
                 triple: str = "kit") -> dict[str, bytes]:
    """Target bytes of every av-cam block that kit test ``kit_test`` changes, rebuilt by rule for ``rows`` extra
    sensor rows and the given transfer periods (r3-dfe-timing 5). Blocks of a TV system that is not in ``periods``
    keep their stock bytes. Raises RuleError for any changed word the rule does not explain.
    ``triple``: "kit" copies the kit's reglist block triple (v21 A3, A3p, A2); "rule" sets it by block_triple() for
    the new window first row (v22 A3r, A3s)."""
    if triple not in ("kit", "rule"):
        raise RuleError(f"triple {triple!r}")
    if rows % 4:
        raise RuleError("rows must be a multiple of 4")
    hmax = parsed["defines"].get("HMAX_4K", 525)
    out: dict[str, bytes] = {}
    for b in parsed["blocks"]:
        if classify(b) != "avcam":
            continue
        diffs = b.diffs(kit_test)
        if not diffs:
            continue
        sysname = _sys_of(b)
        t = bytearray(b.stock)
        out[f"{b.group}:{b.name}"] = bytes(t)
        if sysname is not None and sysname not in periods:
            continue
        P = periods.get(sysname) if sysname else None
        done: set[int] = set()

        def u16(buf, o):
            return struct.unpack_from("<H", buf, o)[0]

        def u32(buf, o):
            return struct.unpack_from("<I", buf, o)[0]

        def put16(o, v):
            struct.pack_into("<H", t, o, v)
            done.update((o, o + 1))

        def put32(o, v):
            struct.pack_into("<I", t, o, v)
            done.update(range(o, o + 4))

        kit = b.target(kit_test)
        if b.name.startswith("timing_rom") or b.name.startswith("timing_rt"):
            if (u32(b.stock, 4), u32(kit, 4)) != (LINES_FIELD // 2, (LINES_FIELD + 624) // 2):
                raise RuleError(f"{b.name}: pair-2 lines not {LINES_FIELD // 2}")
            put32(0, P)
            put32(4, (LINES_FIELD + rows) // 2)
        elif b.name.startswith("timing_derived"):
            rom = next(x for x in parsed["blocks"] if x.name == f"timing_rom_{sysname}")
            p_stock, p_kit = u32(rom.stock, 0), A1_PARAMS["period"][sysname]
            if (b.stock[0], kit[0]) != (int(24 * p_stock / hmax + 0.5), int(24 * p_kit / hmax + 0.5)):
                raise RuleError("derived byte does not follow roundf(24 * H2 / HMAX)")
            t[0] = int(24 * P / hmax + 0.5)
            done.add(0)
        elif b.name.startswith("dfe_trs"):
            for o in TRS_LINES_OFFS:
                if (u16(b.stock, o), u16(kit, o)) != (LINES_FIELD, LINES_FIELD + 624):
                    raise RuleError(f"{b.name}+{o:#x}: not a lines field")
                put16(o, LINES_FIELD + rows)
            if u16(kit, TRS_PERIOD_OFF) != A1_PARAMS["period"][sysname] - 1:
                raise RuleError(f"{b.name}: period field does not follow P-1")
            put16(TRS_PERIOD_OFF, P - 1)
        elif b.name == "reglist":
            for lo, hi, st, sign in REGLIST_WINDOW:
                lo_o, hi_o = lo - b.va, hi - b.va
                if b.stock[lo_o] | b.stock[hi_o] << 8 != st or kit[lo_o] | kit[hi_o] << 8 != st + sign * 312:
                    raise RuleError(f"reglist window {lo:#x}: not {st}")
                v = st + sign * (rows // 2)
                t[lo_o], t[hi_o] = v & 0xFF, v >> 8
                done.update((lo_o, hi_o))
            first = REGLIST_WINDOW[0][2] - rows // 2
            tri_o = {r: va - b.va for r, va in TRIPLE_VA.items()}
            if {o for o, _s, _v in diffs if o not in done} != set(tri_o.values()):
                raise RuleError("reglist: kit changes other bytes than the window and the block triple")
            for r, o in tri_o.items():
                if b.stock[o] != block_triple(REGLIST_WINDOW[0][2])[r] or kit[o] != block_triple(REGLIST_WINDOW[0][2] - A1_PARAMS["rows"] // 2)[r]:
                    raise RuleError(f"reglist {b.va + o:#x}: block triple not by the stock rule")
                if triple == "rule":
                    t[o] = block_triple(first)[r]
                    done.add(o)
            for o, _s, v in diffs:         # register values the kit changes in every enlarged window: kept
                if o not in done:
                    t[o] = v
                    done.add(o)
        else:
            if b.name == "dfe_of0":
                if (u32(b.stock, OF0_TOTAL_OFF), u32(kit, OF0_TOTAL_OFF)) != (95 * (LINES_FIELD + 1) - 1,
                                                                              95 * (LINES_FIELD + 625) - 1):
                    raise RuleError("dfe_of0 total")
                put32(OF0_TOTAL_OFF, 95 * (LINES_FIELD + 1 + rows) - 1)
            if b.name == "dfe_mux0":
                if (u32(b.stock, MUX_TOTAL_OFF), u32(kit, MUX_TOTAL_OFF)) != (760 * 3426, 760 * (3426 + 624)):
                    raise RuleError("dfe_mux0 total")
                put32(MUX_TOTAL_OFF, 760 * (3426 + rows))
            for o in sorted({(o & ~1) for o, _s, _t in diffs}):
                if o in done:
                    continue
                if o + 2 > b.length:
                    raise RuleError(f"{b.name}+{o:#x}: word outside block")
                s16, k16 = u16(b.stock, o), u16(kit, o)
                if b.name.startswith("fe_rec") and o == FE_STEP_OFF:
                    if (s16, k16) != (FE_STEP_STOCK, FE_STEP_STOCK + 1070):
                        raise RuleError(f"{b.name}: step")
                    # linear interpolation of the step between stock and test 24 (r3-fe-timing variants.py);
                    # floor(4096 * (3392 + rows) / 2388) is the other candidate (VERIFY: [I], +-1)
                    put16(o, round(FE_STEP_STOCK + 1070 * rows / 624))
                    continue
                scale = {624: rows, 312: rows // 2, 156: rows // 4}.get(k16 - s16)
                if scale is None:
                    raise RuleError(f"{b.name}+{o:#x}: delta {k16 - s16} not explained")
                put16(o, s16 + scale)
        for o, _s, _v in diffs:
            if o not in done:
                raise RuleError(f"{b.name}+{o:#x}: changed byte not covered by the rule")
        out[f"{b.group}:{b.name}"] = bytes(t)
    return out


def a3_status(parsed: dict) -> tuple[bool, str, dict[str, bytes] | None]:
    """(enabled, reason, targets). A3 is enabled only when the rule reproduces kit test 24 byte for byte."""
    try:
        a1 = rule_targets(parsed, A1_PARAMS["rows"], A1_PARAMS["period"])
        for b in parsed["blocks"]:
            k = f"{b.group}:{b.name}"
            if k in a1 and a1[k] != b.target(24):
                return False, f"rule does not reproduce kit test 24 in {b.name}", None
        a3 = rule_targets(parsed, A3_PARAMS["rows"], A3_PARAMS["period"])
    except RuleError as e:
        return False, f"rule error: {e}", None
    return True, "rule reproduces kit test 24 (all blocks); 0x1524 kept at stock 635 (r3-dfe-timing VERIFY R4)", a3


# ---------------------------------------------------------------------------------------------- v20 modes A2 / A3p
TRS_LEAD_STOCK = 635


def lead_fix(parsed: dict, targets: dict[str, bytes], periods: dict[str, int]) -> dict[str, bytes]:
    """The 0xFC0A1524 lead word of every dfe_trs block whose TV system is in ``periods`` set to P - 201
    (SYNTHESIS sesion-29 4.1 / 4.2). Checks: stock lead 635 in both lists, the 59.94 Hz list follows the
    period-201 rule at stock (836 - 201), kit test 24 leaves the lead stock, and the target period field is P - 1.
    Returns a new dict; raises RuleError otherwise."""
    out = dict(targets)
    for b in parsed["blocks"]:
        sysname = _sys_of(b)
        if not b.name.startswith("dfe_trs") or sysname not in periods:
            continue
        key = f"{b.group}:{b.name}"
        t = bytearray(out.get(key, b.stock))
        lead = struct.unpack_from("<I", b.stock, TRS_LEAD_OFF)[0]
        p_stock = struct.unpack_from("<H", b.stock, TRS_PERIOD_OFF)[0] + 1
        if lead != TRS_LEAD_STOCK:
            raise RuleError(f"{b.name}: lead word is {lead}, not {TRS_LEAD_STOCK}")
        if sysname == "ntsc" and p_stock - TRS_LEAD_GAP != lead:
            raise RuleError(f"{b.name}: stock lead does not follow period - {TRS_LEAD_GAP}")
        if struct.unpack_from("<I", b.target(24), TRS_LEAD_OFF)[0] != lead:
            raise RuleError(f"{b.name}: kit test 24 changes the lead word")
        P = periods[sysname]
        if struct.unpack_from("<H", t, TRS_PERIOD_OFF)[0] != P - 1:
            raise RuleError(f"{b.name}: target period field is not {P} - 1")
        struct.pack_into("<I", t, TRS_LEAD_OFF, P - TRS_LEAD_GAP)
        out[key] = bytes(t)
    return out


def a3p_targets(parsed: dict) -> dict[str, bytes]:
    """Mode A3p: the test-24 rule at +244 rows, period 801 (59.94 Hz only) plus the lead fix 635 -> 600."""
    ok, reason, _a3 = a3_status(parsed)
    if not ok:
        raise RuleError(f"A3p needs the test-24 rule: {reason}")
    t = rule_targets(parsed, A3P_PARAMS["rows"], A3P_PARAMS["period"])
    return lead_fix(parsed, t, A3P_PARAMS["period"])


def v22_modes(parsed: dict, a3: dict[str, bytes]) -> dict:
    """v22 A3r and A3s (sesion-29 lines/VERIFY 4): the test-24 rule with the block triple set by the stock rule.
    Fail closed: the triple rule must reproduce kit test 24 byte for byte, the occupancy rule must reproduce the A3 /
    A3p periods, A3r must differ from A3 in exactly the three triple bytes (2/19/25), and A3s must leave the triple
    stock (4/17/23 at first row 329), keep the stock period and lead and set FE step 5969."""
    occupancy_period_check()
    a1 = rule_targets(parsed, A1_PARAMS["rows"], A1_PARAMS["period"], triple="rule")
    for b in parsed["blocks"]:
        k = f"{b.group}:{b.name}"
        if k in a1 and a1[k] != b.target(24):
            raise RuleError(f"triple rule does not reproduce kit test 24 in {b.name}")
    out = {}
    for m, prm in (("A3r", A3R_PARAMS), ("A3s", A3S_PARAMS)):
        out[m] = rule_targets(parsed, prm["rows"], prm["period"], triple=prm["triple"])
    d3, dr = changed_map(parsed, a3), changed_map(parsed, out["A3r"])
    want = {va: (block_triple(373)[r], block_triple(373 - A3R_PARAMS["rows"] // 2)[r]) for r, va in TRIPLE_VA.items()}
    if set(d3) != set(dr) or {va for va in dr if dr[va] != d3[va]} != set(want) or any(dr[va] != want[va]
                                                                                        for va in want):
        raise RuleError("A3r is not A3 with the rule triple")
    ds = changed_map(parsed, out["A3s"])
    if any(va in ds for va in TRIPLE_VA.values()) or block_triple(373 - A3S_PARAMS["rows"] // 2) != block_triple(373):
        raise RuleError("A3s touches the block triple")
    blk = {b.name: (b, out["A3s"].get(f"{b.group}:{b.name}")) for b in parsed["blocks"]}
    rl, t = blk["reglist"]
    lo, hi = REGLIST_WINDOW
    if (t[lo[0] - rl.va] | t[lo[1] - rl.va] << 8, t[hi[0] - rl.va] | t[hi[1] - rl.va] << 8) != (329, 1750):
        raise RuleError("A3s window is not 329 / 1750")
    for name, (b, t) in blk.items():
        if t is None:
            continue
        if name.startswith("fe_rec") and struct.unpack_from("<H", t, FE_STEP_OFF)[0] != 5969:
            raise RuleError(f"A3s {name}: FE step is not 5969")
        if name.startswith("dfe_trs") and _sys_of(b) == "ntsc":
            if (struct.unpack_from("<H", t, TRS_PERIOD_OFF)[0] + 1, struct.unpack_from("<I", t, TRS_LEAD_OFF)[0]) \
                    != (TRS_PERIOD_STOCK, TRS_LEAD_STOCK):
                raise RuleError("A3s transfer period / lead is not stock 836 / 635")
    return out


# v23 (sesion-29 v23/DESIGN.md 2.2-2.4, corrections of v23/VERIFY.md). Every word is re-checked against the stock
# bytes of its block before it is used.
# A3rL: the DFE row-mask origin (high half of the value word of 0xFC0A1D14 / 0xFC0A2D14 in the static DFE lists
# dfe_img0 / dfe_img1; the register word sits at +0xB0, the value at +0xB4). Stock 0x01440101 (origin 324). The
# target is (324 - S) << 16 | 0x0101 with S = 78 fitted exactly from the A3r vanished line sites
# (v23/design_work/shift_fit.py); an explicit A3r-geometry constant, not derived from a rule.
D14_REG = {"dfe_img0": 0xFC0A1D14, "dfe_img1": 0xFC0A2D14}
D14_REG_OFF = 0xB0
D14_OFF = 0xB4
D14_STOCK = 0x01440101
D14_A3R_SHIFT = 78
D14_A3RL = ((324 - D14_A3R_SHIFT) << 16) | 0x0101
# D1: A3s with the A2 transfer pace (period 707: transfer period field 706, lead 707 - 201 = 506, timing pair word 0
# 707, derived byte round(24 * 707 / 525) = 32); lines stay A3s (3524).
D1_PERIOD = {"ntsc": A1_PARAMS["period"]["ntsc"]}
# D2: A3s with the A2 FE vertical step 6888 (= FE_STEP_STOCK + 1070 = kit test 24) in every FE record A3s changes.
D2_FE_STEP = FE_STEP_STOCK + 1070


def v23_modes(parsed: dict, v22: dict) -> dict:
    """v23 A3rL, D1 and D2. Fail closed: A3rL = A3r + exactly the two D14 words (4 bytes); D1 = A3s + exactly the
    pace words (period / lead / H2 rom + boot-built / derived byte) with the A2 values; D2 = A3s + exactly the FE
    step halfword of fe_rec_0a and fe_rec_19 set to the kit test-24 step 6888."""
    blk = {b.name: b for b in parsed["blocks"]}

    def key(b):
        return f"{b.group}:{b.name}"

    def u16(buf, o):
        return struct.unpack_from("<H", buf, o)[0]

    def u32(buf, o):
        return struct.unpack_from("<I", buf, o)[0]

    out = {}
    # ---- A3rL
    a3rl = dict(v22["A3r"])
    for name, reg in D14_REG.items():
        b = blk[name]
        t = bytearray(a3rl.get(key(b), b.stock))
        if u32(b.stock, D14_REG_OFF) != reg or u32(b.stock, D14_OFF) != D14_STOCK:
            raise RuleError(f"{name}: D14 entry is not {{{reg:#x}, {D14_STOCK:#010x}}}")
        if u32(t, D14_OFF) != D14_STOCK or any(D14_OFF <= o < D14_OFF + 4 for o, _s, _v in b.diffs(24)):
            raise RuleError(f"{name}: A3r or kit test 24 already changes the D14 word")
        struct.pack_into("<I", t, D14_OFF, D14_A3RL)
        a3rl[key(b)] = bytes(t)
    want = {blk[n].va + D14_OFF + i for n in D14_REG for i in range(4)
            if (D14_STOCK >> 8 * i) & 0xFF != (D14_A3RL >> 8 * i) & 0xFF}
    dr, dl = changed_map(parsed, v22["A3r"]), changed_map(parsed, a3rl)
    if {va for va in dl if dl.get(va) != dr.get(va)} | (set(dr) - set(dl)) != want or len(want) != 4:
        raise RuleError("A3rL is not A3r + the two D14 words")
    out["A3rL"] = a3rl
    # ---- D1
    d1 = lead_fix(parsed, rule_targets(parsed, A3S_PARAMS["rows"], D1_PERIOD, triple="rule"), D1_PERIOD)
    P = D1_PERIOD["ntsc"]
    want_d1 = {
        "dfe_trs_ntsc": {TRS_PERIOD_OFF: (u16, P - 1), TRS_LEAD_OFF: (u32, P - TRS_LEAD_GAP)},
        "timing_rom_ntsc": {0: (u32, P)},
        "timing_rt_ntsc": {0: (u32, P)},
    }
    s3, sd = v22["A3s"], d1
    for b in parsed["blocks"]:
        k = key(b)
        a, d = s3.get(k, b.stock), sd.get(k, b.stock)
        diff = {i for i in range(len(b.stock)) if a[i] != d[i]}
        if b.name == "timing_derived_ntsc":
            if d[0] != int(24 * P / parsed["defines"].get("HMAX_4K", 525) + 0.5) or diff - {0}:
                raise RuleError("D1 derived byte")
            continue
        exp = want_d1.get(b.name, {})
        allowed = set()
        for o, (rd, v) in exp.items():
            if rd(d, o) != v:
                raise RuleError(f"D1 {b.name}+{o:#x} is {rd(d, o)}, not {v}")
            allowed |= set(range(o, o + (2 if rd is u16 else 4)))
        if diff - allowed:
            raise RuleError(f"D1 differs from A3s outside the pace words in {b.name}")
    if u16(d1[key(blk["dfe_trs_ntsc"])], TRS_LINES_OFFS[0]) != LINES_FIELD + A3S_PARAMS["rows"]:
        raise RuleError("D1 lines field is not A3s")
    out["D1"] = d1
    # ---- D2
    d2 = dict(v22["A3s"])
    steps = []
    for b in parsed["blocks"]:
        k = key(b)
        if not b.name.startswith("fe_rec") or k not in d2:
            continue
        t = bytearray(d2[k])
        if u16(t, FE_STEP_OFF) == u16(b.stock, FE_STEP_OFF):
            continue
        if u16(t, FE_STEP_OFF) != 5969 or u16(b.target(24), FE_STEP_OFF) != D2_FE_STEP:
            raise RuleError(f"D2 {b.name}: A3s step / kit test-24 step not 5969 / {D2_FE_STEP}")
        struct.pack_into("<H", t, FE_STEP_OFF, D2_FE_STEP)
        d2[k] = bytes(t)
        steps.append((b.name, b.va + FE_STEP_OFF - 2))
    if [n for n, _va in steps] != ["fe_rec_0a", "fe_rec_19"] or [va for _n, va in steps] != [0x63E0D9A4,
                                                                                            0x63E12DA4]:
        raise RuleError(f"D2 FE step words are {steps}, not fe_rec_0a / fe_rec_19 at 0x63E0D9A4 / 0x63E12DA4")
    out["D2"] = d2
    return out


# v25 (sesion-29 v25/DESIGN.md): transfer-pace floor modes on the A3rL base. Each is rule_targets(rows, period,
# triple="rule") (the A3r/A3rL rule, lead kept at stock 635 as in A3r/A3rL) + the D14 row-mask origin
# (324 - S) << 16 | 0x0101 with S = rows/2 + 4: the A3rL shift S = 78 at +148 is rows/2 + 2 * (4 - c) with the
# block-triple c = 0x002C = 2 (measured on hardware); every v25 window keeps first row >= 164 (c = 2), so the
# uncertain c = 0 term is never used (fail closed below).
# v26 (sesion-29 v26/DESIGN.md, route R1): the same construction at full width, carried past the c = 2 range. The
# window first row 373 - rows/2 drops below 164 (block triple c = 0, the kit test 24 / A2 triple 0/21/27 that ran on
# hardware), where the mask-origin term is not measured: S = rows/2 + 8 continues the 2 * (4 - c) rule (term 8, the
# a6400 full-gate value 0x00040101 at +624 agrees with it), S = rows/2 + 12 is the A3-fit alternative (term 12).
# Rows per period by the occupancy rule (largest multiple of 4 under OCC_CAP); +624 (first row 61) is the largest
# window ever run on the camera (kit test 24 / A2), so no mode goes beyond it.
# v27: R750 (+496 / 750 / term 8) and R739m (+556 / 739 / term 12) are no longer built (V27_DROPPED).
V25_MODES = {"R739": {"rows": 556, "period": 739, "term": 8},
             "R731": {"rows": 600, "period": 731, "term": 8}, "R726": {"rows": 624, "period": 726, "term": 8}}
D14_C0_TERMS = (8, 12)


def d14_origin(rows: int, term: int | None = None) -> int:
    """D14 value word for a rule window of ``rows`` extra rows: (324 - S) << 16 | 0x0101, S = rows/2 + term.
    c = 2 (first row in [164, 328)): term 2 * (4 - c) = 4 (measured, A3rL anchor rows 148 -> 0x00F60101); ``term``
    must be None or 4. c = 0 (first row in [61, 164)): ``term`` must be given, 8 or 12 (v26 bracket). Anything
    else raises."""
    first = REGLIST_WINDOW[0][2] - rows // 2
    c = block_triple(first)[0x002C]
    if REGLIST_WINDOW[0][2] - A3R_PARAMS["rows"] // 2 != 299 or A3R_PARAMS["rows"] // 2 + 4 != D14_A3R_SHIFT:
        raise RuleError("D14 rule does not reproduce the A3rL anchor S = 78")
    if c == 2 and term in (None, 4):
        s = rows // 2 + 4
    elif c == 0 and term in D14_C0_TERMS and first >= REGLIST_WINDOW[0][2] - A1_PARAMS["rows"] // 2:
        s = rows // 2 + term
    else:
        raise RuleError(f"+{rows} rows: window first row {first} gives triple c = {c}; no mask-origin rule for "
                        f"term {term}")
    if not 0 <= 324 - s < 324:
        raise RuleError(f"+{rows} rows: mask origin {324 - s} out of range")
    return ((324 - s) << 16) | 0x0101


def v25_modes(parsed: dict, v23: dict) -> dict:
    """v25 P800 / P780 / P760. Fail closed: each mode is the A3r rule at its rows / period + the two D14 words; the
    occupancy (period x lines) stays under OCC_CAP; at +148 rows / 823 the same construction reproduces A3rL byte for
    byte; against A3rL every mode changes no word outside A3rL's words except the three expected ones (derived byte,
    reglist window high bytes)."""
    blk = {b.name: b for b in parsed["blocks"]}

    def build(rows: int, period: int, term: int | None = None) -> dict[str, bytes]:
        t = dict(rule_targets(parsed, rows, {"ntsc": period}, triple="rule"))
        w = d14_origin(rows, term)
        for name, reg in D14_REG.items():
            b = blk[name]
            k = f"{b.group}:{b.name}"
            x = bytearray(t.get(k, b.stock))
            if struct.unpack_from("<I", b.stock, D14_REG_OFF)[0] != reg or \
                    struct.unpack_from("<I", x, D14_OFF)[0] != D14_STOCK:
                raise RuleError(f"{name}: D14 entry not stock before the origin store")
            struct.pack_into("<I", x, D14_OFF, w)
            t[k] = bytes(x)
        return t

    ref = build(A3R_PARAMS["rows"], A3R_PARAMS["period"]["ntsc"])
    if changed_map(parsed, ref) != changed_map(parsed, v23["A3rL"]):
        raise RuleError("the v25 construction does not reproduce A3rL at +148 / 823")
    a3rl = {va & ~3 for va in changed_map(parsed, v23["A3rL"])}       # aligned u32 words A3rL changes
    extra_ok = {0x64201B6C, 0x646F13E0, 0x646F1410}                    # derived byte, reglist window high bytes
    out = {}
    for m, prm in V25_MODES.items():
        rows, per = prm["rows"], prm["period"]
        if per * (LINES_FIELD + 1 + rows) > OCC_CAP * OCC_FRAME_CLK or per >= A3R_PARAMS["period"]["ntsc"]:
            raise RuleError(f"{m}: period {per} x {LINES_FIELD + 1 + rows} lines above the occupancy cap")
        if rows > A1_PARAMS["rows"]:
            raise RuleError(f"{m}: +{rows} rows beyond the kit test 24 window")
        t = build(rows, per, prm.get("term"))
        cm = {va & ~3 for va in changed_map(parsed, t)}
        if cm - a3rl != extra_ok:
            raise RuleError(f"{m}: words outside the A3rL words are {sorted(hex(v) for v in cm - a3rl)}, not the "
                            "derived byte and the two reglist window high bytes")
        trs = t[f"{blk['dfe_trs_ntsc'].group}:dfe_trs_ntsc"]
        if (struct.unpack_from("<H", trs, TRS_PERIOD_OFF)[0], struct.unpack_from("<I", trs, TRS_LEAD_OFF)[0]) != \
                (per - 1, TRS_LEAD_STOCK):
            raise RuleError(f"{m}: transfer period / lead not {per - 1} / {TRS_LEAD_STOCK}")
        out[m] = t
    return out


# v25 T1 / T1b (sesion-29 research_fullheight/FINDINGS.md 3.2): the stock 4K 29.97p crop drive (record 0x646EFC18,
# transfer list 0x63E1E620, NTSC timing ROM row 26 = {440, 2730, 0, 800, 1427, 0} at 0x63E211C8) with ONLY its
# transfer period shortened: the 0xFC0A1520 word (period-1 / lines-1), the 0xFC0A1524 lead (stock 599 = 800 - 201,
# so the P - 201 rule), the row-26 H2 in the ROM, its boot-built T14 twin and the boot-built derived byte
# round(24 * H2 / HMAX26). No 4K 23.976 word, no row, mask, FE or RC word. The boot-built addresses and their stock
# values were read in QEMU (v25/QEMU_V25_RESULTS.md, run p33_dev4k30); the writer re-checks them on the camera.
T1_TRS_VA = 0x63E1E620                    # list base; record 0x646EFC18 +0x4C points here (the only reference)
T1_TRS_REC_PTR = 0x646EFC64
T1_ROM_ROW_VA = 0x63E211C8
T1_ROM_ROW_STOCK = (440, 2730, 0, 800, 1427, 0)
T1_RT_H2_VA = 0x64200C98                  # T14 row 26 (0x64200000 + 26 * 0x78) + 0x68, as row 28 -> 0x64200D88
T1_RT_STOCK = (800, 1427)                 # boot-built pair, QEMU
T1_DERIVED_VA = 0x64201B0C                # derived-byte table: row 28 0x64201B6C, row 26 = -2 * 0x30 (QEMU)
T1_PERIODS: dict[str, int] = {}     # v26: T1 / T1b left the tables (v25 only); t1_blocks() kept for v25


def t1_blocks(avcam: bytes) -> dict[str, list[tuple[str, int, bytes, bytes, int, int, bool]]]:
    """Per T1 mode: (name, va, stock, target, cls, max_width, runtime) blocks. Every file byte is re-read from
    av-cam.bin and checked (fail closed): list layout, lines and lead rule, the record's list pointer, the ROM row,
    and that no other av-cam word points at the list."""
    def u32(va):
        return struct.unpack_from("<I", avcam, va - AVCAM_VA0)[0]
    lst = [u32(T1_TRS_VA + 4 * i) for i in range(10)]
    if lst[:10:2] != [0xFC0A1508, 0xFC0A150C, 0xFC0A151C, 0xFC0A1520, 0xFC0A1524]:
        raise ValueError("C30 transfer list registers not as expected")
    trs, lead = lst[7], lst[9]
    p_stock, lines = (trs >> 16) + 1, (trs & 0xFFFF) + 1
    if (p_stock, lines, lead) != (800, 2855, 800 - TRS_LEAD_GAP):
        raise ValueError(f"C30 transfer {trs:#x} / lead {lead} not 800 / 2855 lines / 599")
    if u32(T1_TRS_REC_PTR) != T1_TRS_VA:
        raise ValueError("record 0x646EFC18 +0x4C does not point at the C30 list")
    pat = struct.pack("<I", T1_TRS_VA)
    if avcam.count(pat) != 1:
        raise ValueError("the C30 transfer list is referenced more than once")
    row = tuple(u32(T1_ROM_ROW_VA + 4 * i) for i in range(6))
    if row != T1_ROM_ROW_STOCK or row[4] * 2 != lines - 1:
        raise ValueError(f"timing ROM row 26 is {row}")
    for va in (T1_RT_H2_VA, T1_DERIVED_VA):
        if any(avcam[va - AVCAM_VA0: va - AVCAM_VA0 + 4]):
            raise ValueError(f"{va:#x} is not zero in the file (expected boot-built)")
    hmax = row[0]
    d_stock = int(24 * row[3] / hmax + 0.5)
    out = {}
    for m, per in T1_PERIODS.items():
        if not 600 <= per < p_stock:
            raise ValueError(f"{m}: period {per}")
        st = avcam[T1_TRS_VA + 0x1C - AVCAM_VA0: T1_TRS_VA + 0x28 - AVCAM_VA0]    # 0x1520 word .. 0x1524 value
        tg = bytearray(st)
        struct.pack_into("<I", tg, 0, ((per - 1) << 16) | (lines - 1))
        struct.pack_into("<I", tg, 8, per - TRS_LEAD_GAP)
        rs = avcam[T1_ROM_ROW_VA + 0xC - AVCAM_VA0: T1_ROM_ROW_VA + 0x10 - AVCAM_VA0]
        out[m] = [
            ("c30_trs_ntsc", T1_TRS_VA + 0x1C, bytes(st), bytes(tg), CLS_STATIC, 4, False),
            ("c30_timing_rom_ntsc", T1_ROM_ROW_VA + 0xC, rs, struct.pack("<I", per), CLS_STATIC, 4, False),
            ("c30_timing_rt_ntsc", T1_RT_H2_VA, struct.pack("<I", T1_RT_STOCK[0]), struct.pack("<I", per),
             CLS_T14, 4, True),
            ("c30_timing_derived_ntsc", T1_DERIVED_VA, bytes([d_stock]), bytes([int(24 * per / hmax + 0.5)]),
             CLS_DERIVED, 1, True),
        ]
    return out


# v26 T2 (sesion-29 limit_model/LIMIT_MODEL.md 7.6, v26/DESIGN.md): the stock FHD 23.976p / 29.97p drive (the only
# 0xFC0A1520 list with period 880, 2219 lines; record 0x646EF5B0 +0x4C points at it, the only reference) with only its
# transfer pace shortened, the T1 template. Timing ROM rows 24 (HD 30p) and 25 (HD 24p) share H 455 / H2 880 / 1109
# and the list, so both rows move together. The boot-built twins (T14 rows 24 / 25 + 0x68) and derived bytes (row 28
# byte 0x64201B6C - 0x30 per row) were read in QEMU (v26/QEMU_V26_RESULTS.md: pm_pre_rt of p33_P760 = 880 / 0x2E);
# the writer re-checks them on the camera (segment FNV against the QEMU stock image).
T2_TRS_VA = 0x63E1ED74
T2_TRS_REC_PTR = 0x646EF5FC
T2_ROM_ROWS = {24: (0x63E21198, (455, 2640, 0, 880, 1109, 0)), 25: (0x63E211B0, (455, 3300, 0, 880, 1109, 0))}
T2_RT_H2_VA = {24: 0x64200BA8, 25: 0x64200C20}            # T14 row r: 0x64200000 + r * 0x78 + 0x68
T2_RT_STOCK = (880, 1109)                                 # boot-built pair, QEMU
T2_DERIVED_VA = {24: 0x64201AAC, 25: 0x64201ADC}          # 0x64201B6C - (28 - r) * 0x30 (QEMU)
T2_DERIVED_STOCK = 0x2E                                   # round(24 * 880 / 455), QEMU
T2_PERIOD = 580


def t2_blocks(avcam: bytes) -> list[tuple[str, int, bytes, bytes, int, int, bool]]:
    """T2 (name, va, stock, target, cls, max_width, runtime) blocks. Every file byte is re-read from av-cam.bin and
    checked (fail closed): list layout, lines and lead rule, the record's list pointer, the only P880 list, both ROM
    rows, the derived-byte formula, and that the boot-built sites are zero in the file."""
    def u32(va):
        return struct.unpack_from("<I", avcam, va - AVCAM_VA0)[0]
    lst = [u32(T2_TRS_VA + 4 * i) for i in range(10)]
    if lst[:10:2] != [0xFC0A1508, 0xFC0A150C, 0xFC0A151C, 0xFC0A1520, 0xFC0A1524]:
        raise ValueError("FHD transfer list registers not as expected")
    trs, lead = lst[7], lst[9]
    p_stock, lines = (trs >> 16) + 1, (trs & 0xFFFF) + 1
    if (trs, p_stock, lines, lead) != (0x036F08AA, 880, 2219, 880 - TRS_LEAD_GAP):
        raise ValueError(f"FHD transfer {trs:#x} / lead {lead} not 880 / 2219 lines / 679")
    if u32(T2_TRS_REC_PTR) != T2_TRS_VA or avcam.count(struct.pack("<I", T2_TRS_VA)) != 1:
        raise ValueError("the FHD transfer list is not referenced exactly once, by record 0x646EF5B0 +0x4C")
    reg = struct.pack("<I", 0xFC0A1520)
    p880 = [i for i in range(0, len(avcam) - 8, 4) if avcam[i:i + 4] == reg and avcam[i + 6:i + 8] == b"\x6f\x03"]
    if [AVCAM_VA0 + i + 4 for i in p880] != [T2_TRS_VA + 0x1C]:
        raise ValueError("the FHD list is not the only 0xFC0A1520 list with period 880")
    hmax = None
    for r, (va, want) in T2_ROM_ROWS.items():
        row = tuple(u32(va + 4 * i) for i in range(6))
        if row != want or row[3] != p_stock or row[4] * 2 + 1 != lines:
            raise ValueError(f"timing ROM row {r} is {row}")
        hmax = row[0]
    for va in list(T2_RT_H2_VA.values()) + list(T2_DERIVED_VA.values()):
        if any(avcam[va - AVCAM_VA0: va - AVCAM_VA0 + 4]):
            raise ValueError(f"{va:#x} is not zero in the file (expected boot-built)")
    if int(24 * p_stock / hmax + 0.5) != T2_DERIVED_STOCK or not 500 <= T2_PERIOD < p_stock:
        raise ValueError("T2 derived byte / period")
    st = avcam[T2_TRS_VA + 0x1C - AVCAM_VA0: T2_TRS_VA + 0x28 - AVCAM_VA0]
    tg = bytearray(st)
    struct.pack_into("<I", tg, 0, ((T2_PERIOD - 1) << 16) | (lines - 1))
    struct.pack_into("<I", tg, 8, T2_PERIOD - TRS_LEAD_GAP)
    out = [("fhd_trs_ntsc", T2_TRS_VA + 0x1C, bytes(st), bytes(tg), CLS_STATIC, 4, False)]
    for r, (va, _w) in T2_ROM_ROWS.items():
        out.append((f"fhd_timing_rom_r{r}", va + 0xC, avcam[va + 0xC - AVCAM_VA0: va + 0x10 - AVCAM_VA0],
                    struct.pack("<I", T2_PERIOD), CLS_STATIC, 4, False))
    for r, va in T2_RT_H2_VA.items():
        out.append((f"fhd_timing_rt_r{r}", va, struct.pack("<I", T2_RT_STOCK[0]), struct.pack("<I", T2_PERIOD),
                    CLS_T14, 4, True))
    for r, va in T2_DERIVED_VA.items():
        out.append((f"fhd_timing_derived_r{r}", va, bytes([T2_DERIVED_STOCK]),
                    bytes([int(24 * T2_PERIOD / hmax + 0.5)]), CLS_DERIVED, 1, True))
    return out


def a2_targets(parsed: dict, systems: tuple[str, ...] = ("ntsc",)) -> dict[str, bytes]:
    """Mode A2: kit test 24 exact (the hardware-run A1) plus the lead fix (635 -> 506 at 59.94 Hz, 635 -> 495 at
    50 Hz). The writer uses 59.94 Hz only (SYNTHESIS 4: NTSC 23.976 only); blocks of other TV systems stay stock.
    ``systems=("ntsc", "pal")`` gives the full SYNTHESIS Appendix B set (for the digest)."""
    out: dict[str, bytes] = {}
    for b in parsed["blocks"]:
        if classify(b) != "avcam" or not b.diffs(24):
            continue
        sysname = _sys_of(b)
        out[f"{b.group}:{b.name}"] = b.target(24) if sysname is None or sysname in systems else b.stock
    return lead_fix(parsed, out, {k: v for k, v in A1_PARAMS["period"].items() if k in systems})


def changed_map(parsed: dict, targets: dict[str, bytes]) -> dict[int, tuple[int, int]]:
    """{VA: (stock byte, target byte)} of every byte a target set changes."""
    out = {}
    for b in parsed["blocks"]:
        t = targets.get(f"{b.group}:{b.name}")
        if t is None:
            continue
        for i, (x, y) in enumerate(zip(b.stock, t)):
            if x != y:
                out[b.va + i] = (x, y)
    return out


def changed_digest(m: dict[int, tuple[int, int]]) -> str:
    """sha256 of the changed bytes as sorted (u32 VA, stock, target) records."""
    return hashlib.sha256(b"".join(struct.pack("<IBB", va, *m[va]) for va in sorted(m))).hexdigest()


# Pins: the changed bytes of SYNTHESIS (sesion-29) Appendix A (A3p_801_plus244.csv sha256 85c4a2bd04445449 + the
# added row 0x63E19CEC; 208 rows, 422 B) and Appendix B (A2_test24_plus1524.csv sha256 b40c709f6cd75435; 217 rows,
# 449 B, both TV systems). tests/test_opengate_7m3_plan.py recomputes both from the CSVs when they are present.
SPEC_DIGEST = {
    "A3p": "29741a8c19769ebc68dbd1160f27a29d1743dbf26bc9fdd6726d2cdebebe6a3f",
    "A2_both_systems": "917037c4324232bdad92babf5e8dfe4005988a4af47010c297a8424a79ca2fcd",
}
SPEC_CHANGED_BYTES = {"A3p": 402, "A2_both_systems": 423}

# SYNTHESIS 4.1 / 4.2 key rows: (VA, stock LE hex, target LE hex). Rows at 0x642xxxxx are boot-built RAM (zero in
# av-cam.bin): their stock is the kit's boot value, checked against the block stock instead of the file.
SPEC_KEY_ROWS = {
    "A3p": (
        (0x646F04E2, "17", "1b"), (0x646F0662, "04", "00"), (0x646F067A, "11", "15"),
        (0x646F13CA, "75", "fb"), (0x646F13E2, "01", "00"), (0x646F13FA, "aa", "24"), (0x646F1412, "06", "07"),
        (0x63E19CE4, "6c0d", "600e"), (0x63E19CE6, "4303", "2003"), (0x63E19CEC, "7b020000", "58020000"),
        (0x63E19D5E, "6c0d", "600e"), (0x63E21204, "44030000", "21030000"), (0x63E21208, "b6060000", "30070000"),
        (0x64200D88, "44030000", "21030000"), (0x64200D8C, "b6060000", "30070000"), (0x64201B6C, "26", "25"),
    ),
    "A2": (
        (0x63E19CEC, "7b020000", "fa010000"),
        (0x646F04E2, "17", "1b"), (0x646F0662, "04", "00"), (0x646F067A, "11", "15"),
        (0x646F13CA, "75", "3d"), (0x646F13E2, "01", "00"), (0x646F13FA, "aa", "e2"), (0x646F1412, "06", "07"),
        (0x63E19CE4, "6c0d", "dc0f"), (0x63E19CE6, "4303", "c202"), (0x63E21204, "44030000", "c3020000"),
        (0x63E21208, "b6060000", "ee070000"), (0x64200D88, "44030000", "c3020000"),
        (0x64200D8C, "b6060000", "ee070000"), (0x64201B6C, "26", "20"),
    ),
    "A2_pal": ((0x63E16D8C, "7b020000", "ef010000"),),
}


def spec_check(parsed: dict, avcam: bytes | None, targets: dict[str, bytes], rows: tuple) -> int:
    """Every key row: block stock and target as SYNTHESIS lists them; file-backed rows also equal av-cam.bin, boot-
    built rows are zero in the file. Returns the number of rows checked; raises ValueError on any difference."""
    for va, st_hex, tg_hex in rows:
        st, tg = bytes.fromhex(st_hex), bytes.fromhex(tg_hex)
        b = next((x for x in parsed["blocks"] if classify(x) == "avcam" and x.va <= va and va + len(st) <= x.va
                  + x.length), None)
        if b is None:
            raise ValueError(f"spec row {va:#x}: no block")
        o = va - b.va
        t = targets.get(f"{b.group}:{b.name}", b.stock)
        if b.stock[o:o + len(st)] != st or t[o:o + len(tg)] != tg:
            raise ValueError(f"spec row {va:#x}: {b.stock[o:o + len(st)].hex()} -> {t[o:o + len(tg)].hex()}, "
                             f"SYNTHESIS {st_hex} -> {tg_hex}")
        if avcam is not None:
            f = avcam[va - AVCAM_VA0: va - AVCAM_VA0 + len(st)]
            runtime = _wblock_meta(b)[3]
            if (runtime and any(f)) or (not runtime and f != st):
                raise ValueError(f"spec row {va:#x}: av-cam.bin holds {f.hex()}")
    return len(rows)


def v20_modes(parsed: dict, avcam: bytes | None) -> dict:
    """A2 and A3p targets after the digest pins and the key-row checks (fail closed: raises on any difference)."""
    a3p = a3p_targets(parsed)
    a2 = a2_targets(parsed)
    a2_both = a2_targets(parsed, ("ntsc", "pal"))
    for name, t in (("A3p", a3p), ("A2_both_systems", a2_both)):
        m = changed_map(parsed, t)
        if changed_digest(m) != SPEC_DIGEST[name] or len(m) != SPEC_CHANGED_BYTES[name]:
            raise ValueError(f"{name}: changed bytes differ from the SYNTHESIS appendix pin")
    n = spec_check(parsed, avcam, a3p, SPEC_KEY_ROWS["A3p"])
    n += spec_check(parsed, avcam, a2, SPEC_KEY_ROWS["A2"])
    n += spec_check(parsed, avcam, a2_both, SPEC_KEY_ROWS["A2_pal"])
    for b in parsed["blocks"]:
        k = f"{b.group}:{b.name}"
        if _sys_of(b) == "pal" and (a2.get(k, b.stock) != b.stock or a3p.get(k, b.stock) != b.stock):
            raise ValueError(f"A2/A3p writer set touches the 50 Hz block {b.name}")
    return {"A3p": a3p, "A2": a2, "spec_rows_checked": n,
            "digests": {k: SPEC_DIGEST[k] for k in SPEC_DIGEST}}


# ---------------------------------------------------------------------------------------------- av-cam writer
CLS_STATIC, CLS_DATA, CLS_T14, CLS_DERIVED, CLS_DESC = range(5)
SYS_ANY, SYS_NTSC, SYS_PAL = 0, 1, 2


@dataclass
class WBlock:
    """One av-cam block as the writer sees it: stock (file or boot-built) and the target of one mode."""
    name: str
    va: int
    stock: bytes
    target: bytes
    sys: int
    cls: int
    max_width: int
    runtime: bool
    note: str = ""
    src: str = ""


def _wblock_meta(b: Block) -> tuple[int, int, int, bool]:
    sysv = {"BLK_SYS[0]": SYS_NTSC, "BLK_SYS[1]": SYS_PAL}.get(b.group, SYS_ANY)
    if b.name.startswith("timing_rt"):
        return sysv, CLS_T14, 4, True
    if b.name.startswith("timing_derived"):
        return sysv, CLS_DERIVED, 1, True
    if b.va >= 0x64696000:                # initialised .data (reglist); r3-coherent-write 5
        return sysv, CLS_DATA, 4, False
    return sysv, CLS_STATIC, 4, False


def descriptor_blocks(parsed: dict, avcam: bytes) -> list[tuple[str, int, bytes, bytes]]:
    """Mode B 4K descriptor halves (ROUND2_PLAN 3.2 B-A5): two {u16 w, u16 h} pairs at 0x6433A378 and
    0x6433A382, boot-built. Stock = the 4.04 is-4K literal at 0x6368631C (3840x2160), target = the kit test-25
    size word of the AVC rows (3456x2304)."""
    lit = avcam[0x6368631C - AVCAM_VA0: 0x6368631C - AVCAM_VA0 + 4]
    if struct.unpack("<HH", lit) != STOCK_WH:
        raise ValueError("is-4K literal 0x6368631C is not 3840x2160")
    rows = next(b for b in parsed["blocks"] if b.name == "enc_avc_rows_a")
    if rows.stock[:4] != lit or struct.unpack("<HH", rows.target(25)[:4]) != MODE_B_WH:
        raise ValueError("kit test-25 AVC row size word is not 3840x2160 -> 3456x2304")
    for va in (0x6433A378, 0x6433A382):
        if any(avcam[va - AVCAM_VA0: va - AVCAM_VA0 + 4]):
            raise ValueError(f"descriptor {va:#x} is not zero in the file (expected boot-built)")
    return [("desc_4k_a", 0x6433A378, lit, rows.target(25)[:4]),
            ("desc_4k_b", 0x6433A382, lit, rows.target(25)[:4])]


# Kit blocks that are av-cam Thumb code, not data (disassembly of the 4.04 av-cam.bin, checked by
# tests/test_opengate_7m3_plan.py with capstone): fmt_4k_size 0x6392A912 "mov.w r1,#0xf00" / 0x6392A91A
# "mov.w r2,#0x870"; enc_ch_size 0x639F4564 "mov.w r3,#0xf00" / 0x639F456A "mov.w r3,#0x870". A store through the
# /dev/mem data alias cannot maintain the av-cam core's I-cache, so a readback proves only the data side.
CODE_BLOCKS = ("fmt_4k_size", "enc_ch_size")
# Kit blocks a writer mode leaves out although the kit test changes them (with the reason).
MODE_SKIP = {
    "B": {"fmt_4k_size": "boot-only code: writing it after boot changes nothing (ROUND2_PLAN 3.2 B-A5 / 5, "
                         "r3-modeB-yc 4); replaced by the 4K descriptor halves desc_4k_a/b"},
}


# Mode B av-cam sites found in QEMU round 3 (artifacts/opengate-v17/round3/qemu/q2_REPORT.md + VERIFY.json, campaign
# q-modeB-yc/tools/modeb_extra.cmd). Evidence is [E] in emulation only (MOVIE_CODEC_HLE, REC timer at 0:00): without
# B-A6 the APL lookup misses (ret=1 idx=-1) and the strip stage reads its tables at index -1. Only the address and
# the field kind are listed; the stock bytes are re-read from av-cam.bin and the new bytes follow the
# 3840x2160 -> 3456x2304 rule:
#   "wh"  = u16 width, u16 height pair (APL movie table rows idx 0 / idx 19);
#   "imm" = Thumb-2 modified immediate (address = imm8 byte, instruction at address - 2): av-cam CODE, written through
#           the data alias without I-cache maintenance (same caveat as enc_ch_size);
#   "hq"  = u16 strip height = frame height / 4 (strip table T180 = 0x63E4C224 + idx * 8, height at +4).
QEMU_R3_B = (
    ("B-A6", "apl_row0", 0x63E08B3C, "wh", ""),
    ("B-A6", "apl_row19", 0x63E08B4C, "wh", ""),
    ("B-A9", "strip_w_imm", 0x63777784, "imm", "w"),
    ("B-A10", "t180_row0_h", 0x63E4C228, "hq", ""),
    ("B-A10", "t180_row19_h", 0x63E4C2C0, "hq", ""),
)
QEMU_R3_SRC = "qemu-r3"


def qemu_r3_blocks(parsed: dict, avcam: bytes) -> list[dict]:
    """Mode B QEMU round-3 sites as blocks: name, id, va (block start), stock, target, code flag. A code site is the
    whole 4-byte instruction (its unit is the aligned second halfword, which holds imm8)."""
    out = []
    for sid, name, va, kind, fld in QEMU_R3_B:
        off = va - AVCAM_VA0
        if kind == "imm":
            st, nw = mpr_rule_site(avcam, off, kind, fld)        # same ThumbExpandImm rule as the libmpr sites
            ins = avcam[off - 2: off + 2]
            tgt = ins[:2] + nw + ins[3:]
            out.append({"id": sid, "name": name, "va": va - 2, "stock": ins, "target": tgt, "kind": kind,
                        "code": True})
            continue
        if kind == "wh":
            st, nw = mpr_rule_site(avcam, off, kind, fld)
        elif kind == "hq":
            if STOCK_WH[1] % 4 or MODE_B_WH[1] % 4:
                raise ValueError("heights not divisible by 4")
            if struct.unpack_from("<H", avcam, off)[0] != STOCK_WH[1] // 4:
                raise ValueError(f"{va:#x}: strip height is not {STOCK_WH[1] // 4}")
            st, nw = avcam[off:off + 2], struct.pack("<H", MODE_B_WH[1] // 4)
        else:
            raise ValueError(kind)
        out.append({"id": sid, "name": name, "va": va, "stock": st, "target": nw, "kind": kind, "code": False})
    taken = [(b.va, b.va + b.length, b.name) for b in parsed["blocks"] if classify(b) == "avcam"]
    taken += [(va, va + len(st), n) for n, va, st, _t in descriptor_blocks(parsed, avcam)]
    spans = sorted([(q["va"], q["va"] + len(q["stock"]), q["name"]) for q in out] + taken)
    for (a0, a1, an), (b0, _b1, bn) in zip(spans, spans[1:]):
        if b0 < a1:
            raise ValueError(f"av-cam site {bn} overlaps {an}")
    for q in out:
        if (q["va"] & ~0xFFF) != ((q["va"] + len(q["stock"]) - 1) & ~0xFFF):
            raise ValueError(f"{q['name']} crosses a page")
    return out


# ---------------------------------------------------------------------------------------------- v21 CalcRC fit
# CalcRC aspect switch (av-cam). The sensor read-out size does reach the CalcRC input (QEMU, FitAspect 0x63D4537A,
# Q12 half-sensor units: stock 3000.7 x 1688.4, A3 3000.7 x 1762.4), but the switch on the record aspect inscribes
# 16:9 again for the 4K movie (case 0), so the extra rows were cropped away (hardware A3 clip: SIFT sx = sy = 1.000).
#   0x635D642A  cmp r3,#6 ; bhi 0x635D643A ; tbb [pc, r3]      table at 0x635D6432 (= pc of the tbb), 7 cases + pad
#   case: 0 16:9 0x14, 1 4:3 0x1B, 2 3:2 0x0E, 3 16:6 0x24, 4 1:1 0x2D, 5 15:9 0x33, 6 17:9 0x3C
# v21 points case 0 at the branch of another case: A2 -> 3:2 (case 2), A3 / A3p -> 15:9 (case 5); B has no unit
# here. The table is read by tbb as data (a D-side load), so the store is a data write through the /dev/mem alias
# (not an OG_AV_CODE patch: no I-cache caveat). Hardware precedent: a third-party dev build wrote u16 at PA
# 0x035D6432 0x1B14 -> 0x1B0E and recorded a coherent 3:2 crop. The writer stores one byte (tbb[0]) only.
CLS_RCFIT = 5
RCFIT_VA = 0x635D642A                                   # block = the three instructions + the table (16 bytes)
RCFIT_CODE = bytes.fromhex("062b05d8dfe803f0")          # cmp r3,#6 ; bhi.n 0x635D643A ; tbb [pc, r3]
RCFIT_TABLE_VA = 0x635D6432
RCFIT_TABLE_STOCK = bytes.fromhex("141b0e242d333c00")   # re-checked against av-cam.bin, never used as a source
RCFIT_CASES = ("16:9", "4:3", "3:2", "16:6", "1:1", "15:9", "17:9")
RCFIT_ASPECT = {"16:9": 16 / 9, "4:3": 4 / 3, "3:2": 3 / 2, "16:6": 16 / 6, "1:1": 1.0, "15:9": 15 / 9,
                "17:9": 17 / 9}
RCFIT_MODE_CASE = {"A2": 2, "A3": 5, "A3p": 5, "A3r": 5, "A3s": 5,      # v22: A3r / A3s take 15:9 like A3
                   "A3rL": 5, "D1": 5,                                  # v23: like A3r / A3s (tbb=14->33)
                   "A3rL17": 5,                                         # v24: the 15:9 body, immediates 17/10
                   "R739": 2, "R731": 2, "R726": 2}                     # v26: 3:2 table byte (A2 precedent)
RCFIT_MODE_ROWS = {"A2": A1_PARAMS["rows"], "A3": A3_PARAMS["rows"], "A3p": A3P_PARAMS["rows"],
                   "A3r": A3R_PARAMS["rows"], "A3s": A3S_PARAMS["rows"], "A3rL": A3R_PARAMS["rows"],
                   "D1": A3S_PARAMS["rows"], "D2": A3S_PARAMS["rows"], "A3rL17": A3R_PARAMS["rows"],
                   "R739": 556, "R731": 600, "R726": 624}
RCFIT_A3_RULE = ("A3", "A3r", "A3s", "A3rL", "D1", "A3rL17", "R739", "R731", "R726")
                                             # modes that exist only when the A3 rule is enabled
RCFIT_RC_IN_STOCK = (3000.7, 1688.4)                    # QEMU FitAspect input, stock 4K 24p (Q12 half-sensor units)
RCFIT_RC_IN_A3_QEMU = (3000.7, 1762.4)                  # QEMU FitAspect input with A3

# v24 A3rL17 (sesion-29 lines/SYNTHESIS 4.2 "exact 17:10", static_resizer 7 (i), v24/DESIGN.md). The 15:9 case body
# of the same switch (tbb case 5 = stock table byte 0x33 -> 0x635D6498, the body the A3 family already selects
# through tbb[0] = 0x33) loads num:den as two Thumb-1 immediates:
#   635d6498 0623 movs r3,#6 ; 635d649a 0f27 movs r7,#0xf ; 635d649c 0921 movs r1,#9 ; 635d649e 1393 str r3,[sp,#0x4c]
#   635d64a0 adf89c70 strh.w r7,[sp,#0x9c] ; 635d64a4 adf89e10 strh.w r1,[sp,#0x9e] ; 635d64a8 07e0 b 0x635d64ba
# A3rL17 changes only the imm8 bytes (the low byte of each halfword, 0x635D649A 0x0F -> 0x11 and 0x635D649C
# 0x09 -> 0x0A): opcode and register byte stay, so every mix of old and new bytes decodes to the same two
# movs with another positive immediate (15:9, 17:9, 15:10 or 17:10). These are av-cam CODE bytes: the writer stores
# them through the data alias and does not maintain the av-cam I-cache (OG_AV_CODE; log "icache=unverified").
# Class 6 (CLS_RCCODE): after the class-5 tbb byte in table order (written last, restored first), skipped with
# RC fit = Stock 16:9 like class 5. FitAspect keeps the full height when H * num / den <= W (QEMU Q12 values).
CLS_RCCODE = 6
RCBODY_VA = 0x635D6498
RCBODY_STOCK = bytes.fromhex("06230f2709211393adf89c70adf89e1007e0")   # re-checked against av-cam.bin
RCBODY_CASE = 5
RCBODY_NUM_OFF, RCBODY_DEN_OFF = 2, 4                     # imm8 bytes at 0x635D649A / 0x635D649C
RCBODY_RATIO = {"A3rL17": (17, 10)}                       # v27: R750 20:13 gone with R750
RCFIT_MODE_ASPECT = {"A3rL17": 17 / 10}                   # rcfit_predict override (table: 15:9)
RCBODY_QEMU_A3R_Q12 = (0x00BB8AA4, 0x006E26C1)            # FitAspect input W x H, A3r/A3rL QEMU (3000.67 x 1762.42)
# v25: FitAspect input height grows 0.5 half-unit (0x800 in Q12) per extra sensor row (QEMU: stock 1688.4, A3s
# 1732.3, A3r 1762.42); the P-mode immediates must keep the full height at this model height with >= 0.5 % margin,
# widen the rectangle beyond 3:2, and every byte mix reachable in the store order (num first on apply, den first on
# restore: (num_new, den_old)) must stay inside the stock FitAspect range [1:1, 16:6].
RCBODY_ROWS = {"A3rL17": 148}
RCBODY_MARGIN = 0.005


def rcfit_blocks(parsed: dict, avcam: bytes) -> dict[str, dict]:
    """Per row mode: the CalcRC block (16 bytes at RCFIT_VA) with tbb[0] set to the stock table byte of the mode's
    case. Every byte is re-read from av-cam.bin and the switch is decoded; raises on anything unexpected."""
    o = RCFIT_VA - AVCAM_VA0
    blk = avcam[o:o + 16]
    if blk[:8] != RCFIT_CODE:
        raise ValueError(f"CalcRC switch code at {RCFIT_VA:#x} is {blk[:8].hex()}, not {RCFIT_CODE.hex()}")
    hw = struct.unpack_from("<4H", blk, 0)
    if hw[0] != 0x2B06 or (hw[1] & 0xFF00) != 0xD800 or hw[2:] != (0xE8DF, 0xF003):
        raise ValueError("CalcRC switch is not cmp r3,#6 ; bhi ; tbb [pc, r3]")
    pc = RCFIT_VA + 4 + 4                                # pc of the tbb (at +4) = its address + 4 = the table
    bhi_to = RCFIT_VA + 2 + 4 + 2 * (hw[1] & 0xFF)
    table = blk[8:16]
    if pc != RCFIT_TABLE_VA or bhi_to != RCFIT_TABLE_VA + 8:
        raise ValueError("CalcRC table / bhi target not where expected")
    if table != RCFIT_TABLE_STOCK:
        raise ValueError(f"CalcRC tbb table is {table.hex()}, not {RCFIT_TABLE_STOCK.hex()}")
    for k in range(len(RCFIT_CASES)):
        if pc + 2 * table[k] < RCFIT_TABLE_VA + 8:
            raise ValueError(f"CalcRC case {k} branches into its own table")
    spans = [(b.va, b.va + b.length) for b in parsed["blocks"] if classify(b) == "avcam"]
    spans += [(q["va"], q["va"] + len(q["stock"])) for q in qemu_r3_blocks(parsed, avcam)]
    if any(a < RCFIT_VA + 16 and RCFIT_VA < e for a, e in spans):
        raise ValueError("CalcRC block overlaps another writer block")
    out = {}
    for m, case in RCFIT_MODE_CASE.items():
        tgt = bytearray(blk)
        tgt[8] = table[case]
        if tgt[8] == table[0]:
            raise ValueError(f"{m}: case {case} is the stock case")
        out[m] = {"stock": bytes(blk), "target": bytes(tgt), "case": case, "aspect": RCFIT_CASES[case]}
    return out


def rcbody_blocks(avcam: bytes) -> dict[str, dict]:
    """v24: per mode of RCBODY_RATIO, the 18-byte 15:9 case body with its two imm8 bytes set to num / den. Every
    byte is re-read and decoded from av-cam.bin; raises on anything unexpected (fail closed)."""
    o = RCBODY_VA - AVCAM_VA0
    blk = avcam[o:o + len(RCBODY_STOCK)]
    if blk != RCBODY_STOCK:
        raise ValueError(f"CalcRC 15:9 body at {RCBODY_VA:#x} is {blk.hex()}, not {RCBODY_STOCK.hex()}")
    hw = struct.unpack_from("<3H", blk, 0)
    if hw != (0x2306, 0x270F, 0x2109):                   # movs r3,#6 ; movs r7,#15 ; movs r1,#9 (T1 MOVS imm8)
        raise ValueError("CalcRC 15:9 body is not movs r3,#6 ; movs r7,#15 ; movs r1,#9")
    tbl = avcam[RCFIT_TABLE_VA - AVCAM_VA0: RCFIT_TABLE_VA - AVCAM_VA0 + 8]
    if tbl != RCFIT_TABLE_STOCK or RCFIT_TABLE_VA + 2 * tbl[RCBODY_CASE] != RCBODY_VA:
        raise ValueError("CalcRC case 5 (15:9) does not branch to the body")
    inside = [k for k in range(len(RCFIT_CASES))
              if RCBODY_VA < RCFIT_TABLE_VA + 2 * tbl[k] < RCBODY_VA + len(RCBODY_STOCK)]
    if inside or RCFIT_TABLE_STOCK[RCBODY_CASE] != RCFIT_TABLE_STOCK[RCFIT_MODE_CASE["A3rL"]]:
        raise ValueError("a CalcRC case enters the 15:9 body after its first instruction")
    w, h0 = RCBODY_QEMU_A3R_Q12
    out = {}
    for m, (num, den) in RCBODY_RATIO.items():
        if not (0 < num < 0x80 and 0 < den < 0x80):
            raise ValueError(f"{m}: immediates must be 1..127 (movs flags N = Z = 0 as stock)")
        h = h0 + 0x800 * (RCBODY_ROWS[m] - A3R_PARAMS["rows"])
        if m == "A3rL17":
            if not h * 15 // 9 < h * num // den <= w:
                raise ValueError(f"{m}: {num}:{den} does not keep the full A3r height and widen the 15:9 rectangle")
        else:
            if not (h * 15 // 9 > w and h * 3 // 2 < h * num // den <= w * (1 - RCBODY_MARGIN)):
                raise ValueError(f"{m}: {num}:{den} must keep the full height (15:9 would not) with margin and "
                                 "be wider than 3:2")
            torn = num / RCBODY_STOCK[RCBODY_DEN_OFF]
            if not 1.0 <= torn <= 16 / 6:
                raise ValueError(f"{m}: torn mix {num}:{RCBODY_STOCK[RCBODY_DEN_OFF]} outside the stock aspect range")
        tgt = bytearray(blk)
        tgt[RCBODY_NUM_OFF], tgt[RCBODY_DEN_OFF] = num, den
        th = struct.unpack_from("<3H", tgt, 0)
        if th[0] != hw[0] or (th[1] & 0xFF00, th[2] & 0xFF00) != (hw[1] & 0xFF00, hw[2] & 0xFF00) or \
                sum(1 for i in range(len(blk)) if blk[i] != tgt[i]) != 2:
            raise ValueError(f"{m}: the 15:9 body target differs outside the two imm8 bytes")
        out[m] = {"stock": bytes(blk), "target": bytes(tgt), "num": num, "den": den,
                  "fit_q12": [h * num // den, h], "fit": [round(h * num // den / 4096, 3), round(h / 4096, 3)]}   # FitAspect floors (QEMU)
    return out


def rcfit_predict(mode: str) -> dict:
    """Model estimate of the CalcRC fit (inscribe the aspect in the input), input height scaled by the sensor lines
    (LINES_FIELD + rows) / LINES_FIELD from the QEMU stock input. Not a measurement."""
    w, h0 = RCFIT_RC_IN_STOCK
    h = h0 * (LINES_FIELD + RCFIT_MODE_ROWS[mode]) / LINES_FIELD
    a = RCFIT_MODE_ASPECT.get(mode, RCFIT_ASPECT[RCFIT_CASES[RCFIT_MODE_CASE[mode]]])
    ow, oh = (h * a, h) if w / h > a else (w, w / a)
    sw, sh = (h * 16 / 9, h) if w / h > 16 / 9 else (w, w * 9 / 16)
    return {"rc_in": [round(w, 1), round(h, 1)], "rc_out": [round(ow, 1), round(oh, 1)],
            "rc_out_stock_case": [round(sw, 1), round(sh, 1)], "vertical_gain": round(oh / h0 - 1, 4)}


def writer_blocks(parsed: dict, avcam: bytes, a3: dict[str, bytes] | None,
                  v20: dict | None = None, v22: dict | None = None,
                  v23: dict | None = None, v25: dict | None = None) -> dict[str, list[WBlock]]:
    out: dict[str, list[WBlock]] = {m: [] for m in WRITER_MODES}
    kit = {"B": 25}
    rules = {"A3": (a3, "rule A3")}
    if v20 is not None:
        rules["A2"] = (v20["A2"], "kit test 24 + lead")
        rules["A3p"] = (v20["A3p"], "rule A3p + lead")
    if v22 is not None:
        rules["A3r"] = (v22["A3r"], "rule A3r (rule triple)")
        rules["A3s"] = (v22["A3s"], "rule A3s (+88, stock triple)")
    if v23 is not None:
        rules["A3rL"] = (v23["A3rL"], "rule A3r + D14 origin 246")
        rules["D1"] = (v23["D1"], "rule A3s + pace 707")
        rules["D2"] = (v23["D2"], "rule A3s + FE step 6888")
        rules["A3rL17"] = (v23["A3rL"], "rule A3rL (v24 A3rL17 = A3rL + 15:9 body 17:10)")
    if v25 is not None:
        for m, prm in V25_MODES.items():
            rules[m] = (v25[m], f"rule A3rL at +{prm['rows']} / {prm['period']} + D14 term {prm['term']} (v26 R1)")
    for b in parsed["blocks"]:
        if classify(b) != "avcam":
            continue
        sysv, cls, mw, rt = _wblock_meta(b)
        for m, t in kit.items():
            if b.diffs(t) and b.name not in MODE_SKIP.get(m, {}):
                note = "av-cam code (executed at every OPEN): I-cache not maintained, readback is data side only" \
                    if b.name in CODE_BLOCKS else ""
                out[m].append(WBlock(b.name, b.va, b.stock, b.target(t), sysv, cls, mw, rt, note, f"kit test {t}"))
        key = f"{b.group}:{b.name}"
        for m, (tg, src) in rules.items():
            if m in WRITER_MODES and tg is not None and key in tg and tg[key] != b.stock:
                out[m].append(WBlock(b.name, b.va, b.stock, tg[key], sysv, cls, mw, rt, "", src))
    for name, va, st, tg in descriptor_blocks(parsed, avcam):
        out["B"].append(WBlock(name, va, st, tg, SYS_ANY, CLS_DESC, 2, True, "two u16 stores (VERIFY 4)",
                               "rule B-A5"))
    for q in qemu_r3_blocks(parsed, avcam):
        note = ("av-cam code (mov.w immediate): I-cache not maintained, readback is data side only" if q["code"]
                else "")
        out["B"].append(WBlock(q["name"], q["va"], q["stock"], q["target"], SYS_ANY, CLS_STATIC, 4, False, note,
                               f"{QEMU_R3_SRC} {q['id']}"))
    for m, r in rcfit_blocks(parsed, avcam).items():
        if m == "A3" and a3 is None:
            continue
        if m in ("A2", "A3p") and v20 is None:
            continue
        if m in ("A3r", "A3s") and v22 is None:
            continue
        if m in ("A3rL", "D1", "D2", "A3rL17") and v23 is None:
            continue
        if m in V25_MODES and v25 is None:
            continue
        out[m].append(WBlock("rcfit_tbb", RCFIT_VA, r["stock"], r["target"], SYS_ANY, CLS_RCFIT, 1, False,
                             "CalcRC tbb table byte (data load); skipped with RC fit = Stock 16:9",
                             f"rule rcfit {r['aspect']}"))
    if v23 is not None:
        for m, r in rcbody_blocks(avcam).items():
            if m in V25_MODES and v25 is None:
                continue
            out[m].append(WBlock("rcfit_body_15_9", RCBODY_VA, r["stock"], r["target"], SYS_ANY, CLS_RCCODE, 1,
                                 False, "av-cam code (CalcRC 15:9 immediates): I-cache not maintained, readback is "
                                 "data side only; skipped with RC fit = Stock 16:9", f"rule rcbody {r['num']}:{r['den']}"))
    # v27: T2 (t2_blocks) is no longer a writer mode (V27_DROPPED)
    for m, bl in t1_blocks(avcam).items():
        for name, va, st, tg, cls, mw, rt in bl:
            out[m].append(WBlock(name, va, st, tg, SYS_NTSC, cls, mw, rt,
                                 "v25 T1: 4K 29.97p crop pace only" + (" (boot-built, QEMU stock)" if rt else ""),
                                 f"rule t1 P{T1_PERIODS[m]}"))
    return out


def store_units(w: WBlock) -> list[tuple[int, int, int, int]]:
    """(va, width, stock, target) store units of one block: an aligned u32 where the word lies inside the block,
    else an aligned u16, else a byte; never wider than the block's max width. Units never cross a page."""
    n = len(w.stock)
    changed = [i for i in range(n) if w.stock[i] != w.target[i]]
    covered: set[int] = set()
    units = []
    for i in changed:
        if i in covered:
            continue
        a = w.va + i
        for width in (4, 2, 1):
            if width > w.max_width:
                continue
            base = a & ~(width - 1)
            if base >= w.va and base + width <= w.va + n:
                break
        o = base - w.va
        st = int.from_bytes(w.stock[o:o + width], "little")
        tg = int.from_bytes(w.target[o:o + width], "little")
        units.append((base, width, st, tg))
        covered.update(range(o, o + width))
    for va, width, _s, _t in units:
        assert va % width == 0 and (va & ~0xFFF) == ((va + width - 1) & ~0xFFF)
    return units


# DrvSgc0Start log gate FUN_637A35BC (round-2 r2-sele VERIFY 3.1, re-checked statically for the 3-way DFE log
# toggle). r3 = literal + pc is the GOT, r5 = [GOT + 0x98A4] is the debug-flag object 0x6404D240.
#   [r5+3] (0x6404D243): bit 0x01 printf "[DrvSgc0Start]mode..." (0x6396ABC0), bits 0x02/0x04/0x08 call the HV
#            counter dump helpers 0x637A2B50/0x637A2D5C/0x637A2FD4, on EVERY call (before the mode compare);
#   [r5+2] (0x6404D242): the same four actions, only when [r4] != last mode [0x646EE8C4] (the kit's DFELOG_VA).
# The dump helpers strobe DFE latch registers before reading them (e.g. 0x63CE9080: str 1 to regbase+0xA1114 via
# 0x637AB694), so the every-start option sets only bit 0x01 (print, no register access).
DRVSGC0 = {
    "fn": 0x637A35BC,
    "got_add_pc": 0x637A35C8,                  # value of pc at "add r3, pc" (0x637A35C4 + 4)
    "lit_got": 0x637A3670, "lit_slot": 0x637A3674,
    "gate_every": (0x637A35CC, bytes.fromhex("eb7813f0010f")),   # ldrb r3,[r5,#3]; tst.w r3,#1
    "gate_change": (0x637A3620, bytes.fromhex("ab7813f0010f")),  # ldrb r3,[r5,#2]; tst.w r3,#1
    "printf_call": (0x637A35E6, bytes.fromhex("c7f1ebfa")),      # bl 0x6396ABC0 (av-cam logger)
    "every_bits": 0x01,
}


def dfelog_every_site(avcam: bytes, dfelog_va: int) -> dict:
    """The every-start DrvSgc0Start log byte, derived from FUN_637A35BC and checked against the kit's DFELOG_VA."""
    d = DRVSGC0

    def at(va: int, n: int) -> bytes:
        return avcam[va - AVCAM_VA0: va - AVCAM_VA0 + n]

    for va, want in (d["gate_every"], d["gate_change"], d["printf_call"]):
        if at(va, len(want)) != want:
            raise ValueError(f"DrvSgc0Start gate code at {va:#x} is not as expected")
    got = d["got_add_pc"] + struct.unpack("<I", at(d["lit_got"], 4))[0]
    slot = got + struct.unpack("<I", at(d["lit_slot"], 4))[0]
    obj = struct.unpack("<I", at(slot, 4))[0]
    if obj + 2 != dfelog_va:
        raise ValueError(f"DrvSgc0Start flag object {obj:#x} + 2 != kit DFELOG_VA {dfelog_va:#x}")
    if any(at(obj + 2, 2)):
        raise ValueError("DrvSgc0Start flag bytes are not zero in the file (expected runtime RAM)")
    return {"pa": obj + 3 - PHYS_DELTA, "bits": d["every_bits"], "obj_va": obj, "got_slot_va": slot,
            "fn": hex(d["fn"])}


def writer_tables(parsed: dict, avcam: bytes) -> dict:
    """Deduplicated unit and segment tables of every writer mode, plus the constants the writer needs."""
    d = parsed["defines"]
    a3_ok, a3_reason, a3 = a3_status(parsed)
    v20 = v20_modes(parsed, avcam)
    v22 = v22_modes(parsed, a3) if a3_ok else None
    v23 = v23_modes(parsed, v22) if v22 is not None else None
    v25 = v25_modes(parsed, v23) if v23 is not None else None
    if any(i["bit"] & RCFIT_BIT_RESERVED or i["bit"] >> 16 for i in WRITER_MODES.values()) or \
            len({i["bit"] for i in WRITER_MODES.values()}) != len(WRITER_MODES) or \
            any(i["bit"] & (i["bit"] - 1) for i in WRITER_MODES.values()):
        raise ValueError("writer mode bits must be distinct single bits below 0x10000, never 0x80")
    blocks = writer_blocks(parsed, avcam, a3 if a3_ok else None, v20, v22, v23, v25)
    # every stock byte of every writer block against the 4.04 image: file-backed blocks equal av-cam.bin, boot-built
    # blocks (T14 rows, derived byte, descriptor halves) are zero in the file
    n_file = n_rt = 0
    for m, wbs in blocks.items():
        for w in wbs:
            f = avcam[w.va - AVCAM_VA0: w.va - AVCAM_VA0 + len(w.stock)]
            if w.runtime:
                if any(f):
                    raise ValueError(f"{m} {w.name}: boot-built block is not zero in av-cam.bin")
                n_rt += 1
            else:
                if f != w.stock:
                    raise ValueError(f"{m} {w.name}: stock bytes differ from av-cam.bin")
                n_file += 1
    qemu_r3 = qemu_r3_blocks(parsed, avcam)
    units: dict[tuple, int] = {}
    unit_meta: dict[tuple, dict] = {}
    segs: dict[tuple, dict] = {}
    per_mode: dict[str, dict] = {}
    for m, info in WRITER_MODES.items():
        bit = info["bit"]
        changed = {"common": 0, "ntsc": 0, "pal": 0}
        names = []
        for w in blocks[m]:
            names.append(w.name)
            k = ("common", "ntsc", "pal")[w.sys]
            changed[k] += sum(1 for i in range(len(w.stock)) if w.stock[i] != w.target[i])
            for va, width, st, tg in store_units(w):
                key = (w.cls, va, width, st, tg, w.sys)
                units[key] = units.get(key, 0) | bit
                unit_meta[key] = {"block": w.name, "runtime": w.runtime, "src": w.src}
            a = w.va
            while a < w.va + len(w.stock):
                end = min((a | 0xFFF) + 1, w.va + len(w.stock))
                o = a - w.va
                key = (a, end - a)
                s = segs.setdefault(key, {"va": a, "len": end - a, "sys": w.sys, "cls": w.cls, "modes": 0,
                                          "block": w.name, "runtime": w.runtime, "src": w.src,
                                          "fnv": fnv1a(w.stock[o:o + end - a]), "stock": w.stock[o:o + end - a]})
                if s["stock"] != w.stock[o:o + end - a] or s["sys"] != w.sys:
                    raise ValueError(f"segment {a:#x} has two different stock images")
                s["modes"] |= bit
                a = end
        per_mode[m] = {"blocks": names, "changed_bytes": changed}
    ulist = sorted(units.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[1]))
    seglist = sorted(segs.values(), key=lambda s: s["va"])
    # unit ranges per segment (units of a segment are contiguous: one class per block, sorted by address)
    for s in seglist:
        idx = [i for i, (k, _m) in enumerate(ulist) if s["va"] <= k[1] < s["va"] + s["len"]]
        if idx and idx != list(range(idx[0], idx[-1] + 1)):
            raise ValueError(f"segment {s['va']:#x}: units not contiguous")
        for i in idx:
            k = ulist[i][0]
            if k[1] + k[2] > s["va"] + s["len"] or k[0] != s["cls"]:
                raise ValueError(f"unit {k[1]:#x} straddles segment {s['va']:#x}")
        s["u_first"], s["u_count"] = (idx[0], len(idx)) if idx else (0, 0)
    for k, _m in ulist:
        pa = k[1] - PHYS_DELTA
        if not MEMRSV_PA[0] <= pa < MEMRSV_PA[1]:
            raise ValueError(f"unit {k[1]:#x} outside the av-cam memrsv")
    for m, info in WRITER_MODES.items():
        bit = info["bit"]
        mu = [(k, mm) for k, mm in ulist if mm & bit]
        per_mode[m]["units"] = len(mu)
        per_mode[m]["pages"] = sorted({hex((s["va"] - PHYS_DELTA) & ~0xFFF) for s in seglist if s["modes"] & bit})
        per_mode[m]["changed_bytes_one_tv_system"] = {
            "ntsc": per_mode[m]["changed_bytes"]["common"] + per_mode[m]["changed_bytes"]["ntsc"],
            "pal": per_mode[m]["changed_bytes"]["common"] + per_mode[m]["changed_bytes"]["pal"]}
    t14 = d.get("T14_VA", 0x64200000)
    stride, hoff = d.get("T14_STRIDE", 0x78), d.get("T14_HMAX_OFF", 8)
    hdr = parsed["arrays"].get("LIROHDR")
    if hdr is None or avcam[:16] != hdr:
        raise ValueError("ORIL header of av-cam.bin does not match the kit's LIROHDR")
    tables = {
        "units": [{"pa": k[1] - PHYS_DELTA, "va": k[1], "width": k[2], "stock": k[3], "target": k[4], "sys": k[5],
                   "cls": k[0], "modes": mm, **unit_meta[k]} for k, mm in ulist],
        "segments": [{"pa": s["va"] - PHYS_DELTA, "va": s["va"], "len": s["len"], "sys": s["sys"], "cls": s["cls"],
                      "modes": s["modes"], "fnv": s["fnv"], "u_first": s["u_first"], "u_count": s["u_count"],
                      "block": s["block"], "runtime": s["runtime"], "src": s["src"], "stock_hex": s["stock"].hex(),
                      "file_hex": avcam[s["va"] - AVCAM_VA0: s["va"] - AVCAM_VA0 + s["len"]].hex()
                      if s["runtime"] else None} for s in seglist],
        "modes": per_mode,
        "a3": {"enabled": a3_ok, "reason": a3_reason, "params": A3_PARAMS},
        "a3r": {"params": A3R_PARAMS, "triple": {f"{r:#06x}": v for r, v in block_triple(373 - A3R_PARAMS["rows"] // 2).items()},
                "triple_va": {f"{r:#06x}": hex(va) for r, va in TRIPLE_VA.items()},
                "spec": "sesion-29 lines/VERIFY 2 + 4 (kit test 17 triple)"},
        "a3s": {"params": A3S_PARAMS, "window": [373 - A3S_PARAMS["rows"] // 2, 1706 + A3S_PARAMS["rows"] // 2],
                "fe_step": round(FE_STEP_STOCK + 1070 * A3S_PARAMS["rows"] / 624),
                "occupancy": {"cap": OCC_CAP, "frame_clk": OCC_FRAME_CLK, "period_stock": TRS_PERIOD_STOCK},
                "spec": "sesion-29 lines/VERIFY 4 (kit test 16 geometry, start + count = 2079)"},
        "v23": {"a3rl": {"d14_pa": [hex(next(b.va for b in parsed["blocks"] if b.name == n) + D14_OFF - PHYS_DELTA)
                                    for n in D14_REG],
                         "d14_reg": [hex(r) for r in D14_REG.values()], "stock": hex(D14_STOCK),
                         "target": hex(D14_A3RL), "shift": D14_A3R_SHIFT, "origin": 324 - D14_A3R_SHIFT},
                "d1": {"period": D1_PERIOD, "lead": D1_PERIOD["ntsc"] - TRS_LEAD_GAP,
                       "lines": LINES_FIELD + A3S_PARAMS["rows"]},
                "d2": {"fe_step": D2_FE_STEP},
                "spec": "sesion-29 v23/DESIGN.md 2.2-2.4 + v23/VERIFY.md (G1-G3, B1, C1-C3)"} if v23 else None,
        "v24": {"a3rl17": {"base": "A3rL", "body_va": hex(RCBODY_VA), "body_pa": hex(RCBODY_VA - PHYS_DELTA),
                           "body_hex": RCBODY_STOCK.hex(), "cls": CLS_RCCODE,
                           "units": [{"pa": hex(RCBODY_VA + o - PHYS_DELTA), "stock": RCBODY_STOCK[o],
                                      "target": v} for o, v in ((RCBODY_NUM_OFF, 17), (RCBODY_DEN_OFF, 10))],
                           "ratio": "17:10", "fit": rcbody_blocks(avcam)["A3rL17"]["fit"],
                           "icache": "not maintained (data-alias store; log code_units=2 icache=unverified)"},
                "spec": "sesion-29 v24/DESIGN.md"} if v23 else None,
        "v25": {"p_modes": {m: {"rows": prm["rows"], "period": prm["period"], "lead": TRS_LEAD_STOCK,
                                "d14": hex(d14_origin(prm["rows"], prm["term"])),
                                "origin": d14_origin(prm["rows"], prm["term"]) >> 16, "d14_term": prm["term"],
                                "triple_c": block_triple(373 - prm["rows"] // 2)[0x002C],
                                "window_first": 373 - prm["rows"] // 2,
                                "fe_step": round(FE_STEP_STOCK + 1070 * prm["rows"] / 624),
                                "rc": ("%d:%d" % RCBODY_RATIO[m]) if m in RCBODY_RATIO else
                                RCFIT_CASES[RCFIT_MODE_CASE[m]],
                                "predicted": rcfit_predict(m)} for m, prm in V25_MODES.items()},
                "t1": {m: {"period": per, "lead": per - TRS_LEAD_GAP, "trs_pa": hex(T1_TRS_VA + 0x1C - PHYS_DELTA),
                           "rom_h2_pa": hex(T1_ROM_ROW_VA + 0xC - PHYS_DELTA), "rt_h2_pa": hex(T1_RT_H2_VA - PHYS_DELTA),
                           "derived_pa": hex(T1_DERIVED_VA - PHYS_DELTA),
                           "derived": int(24 * per / T1_ROM_ROW_STOCK[0] + 0.5)} for m, per in T1_PERIODS.items()},
                "spec": "sesion-29 v26/DESIGN.md (route R1; key kept as v25 for the table layout)"} if v25 else None,
        "a3p": {"params": A3P_PARAMS, "lead": A3P_PARAMS["period"]["ntsc"] - TRS_LEAD_GAP,
                "digest": SPEC_DIGEST["A3p"], "spec": "SYNTHESIS sesion-29 4.1 + Appendix A (208 rows, 422 B)"},
        "a2": {"base": "kit test 24", "lead": A1_PARAMS["period"]["ntsc"] - TRS_LEAD_GAP,
               "digest_both_systems": SPEC_DIGEST["A2_both_systems"],
               "spec": "SYNTHESIS sesion-29 4.2 + Appendix B (217 rows, 449 B); writer: 59.94 Hz rows only"},
        "stock_check": {"file_blocks": n_file, "boot_built_blocks": n_rt,
                        "spec_key_rows": v20["spec_rows_checked"]},
        "oril": {"pa": AVCAM_VA0 - PHYS_DELTA, "hdr": avcam[:16].hex(),
                 "b8": struct.unpack_from("<I", avcam, 0xB8)[0], "bc": struct.unpack_from("<I", avcam, 0xBC)[0]},
        "tv": {"hmax28_pa": t14 + 28 * stride + hoff - PHYS_DELTA, "hmax27_pa": t14 + 27 * stride + hoff - PHYS_DELTA,
               "hmax_4k": d.get("HMAX_4K", 525)},
        "guard": {"pa": d["GUARD_VA"] - PHYS_DELTA, "bits": d["GUARD_NOFORCE"]},
        "dfelog": {"pa": d["DFELOG_VA"] - PHYS_DELTA, "bits": d["DFELOG_BITS"]},
        "dfelog_every": dfelog_every_site(avcam, d["DFELOG_VA"]),
        "memrsv": [hex(MEMRSV_PA[0]), hex(MEMRSV_PA[1])],
        "code": [{"block": b.name, "pa": b.va - PHYS_DELTA, "len": b.length, "src": "kit"} for b in parsed["blocks"]
                 if b.name in CODE_BLOCKS and classify(b) == "avcam"]
        + [{"block": q["name"], "pa": q["va"] - PHYS_DELTA, "len": len(q["stock"]), "src": QEMU_R3_SRC}
           for q in qemu_r3 if q["code"]]
        + ([{"block": "rcfit_body_15_9", "pa": RCBODY_VA - PHYS_DELTA, "len": len(RCBODY_STOCK), "src": "rule"}]
           if v23 else []),
        "qemu_r3": [{"id": q["id"], "block": q["name"], "kind": q["kind"], "code": q["code"], "va": hex(q["va"]),
                     "pa": hex(q["va"] - PHYS_DELTA), "page_pa": hex((q["va"] - PHYS_DELTA) & ~0xFFF),
                     "stock_hex": q["stock"].hex(), "target_hex": q["target"].hex(), "modes": "B",
                     "evidence": "[E] QEMU round 3 (emulation only; q2_REPORT.md + VERIFY.json)"} for q in qemu_r3],
        "mode_skip": {m: sorted(v) for m, v in MODE_SKIP.items()},
        "rcfit": {"pa": RCFIT_TABLE_VA - PHYS_DELTA, "va": hex(RCFIT_TABLE_VA), "block_va": hex(RCFIT_VA),
                  "code_hex": RCFIT_CODE.hex(), "table_hex": RCFIT_TABLE_STOCK.hex(),
                  "stock": RCFIT_TABLE_STOCK[0], "cases": list(RCFIT_CASES),
                  "modes": {m: {"case": c, "aspect": RCFIT_CASES[c], "target": RCFIT_TABLE_STOCK[c],
                                "predicted": rcfit_predict(m)} for m, c in RCFIT_MODE_CASE.items()},
                  "qemu_rc_in": {"stock": list(RCFIT_RC_IN_STOCK), "A3": list(RCFIT_RC_IN_A3_QEMU)},
                  "menu": "RC fit: Auto (write the byte) | Stock 16:9 (skip the unit)",
                  "evidence": "QEMU FitAspect input + hardware: third-party dev build u16 0x1B14 -> 0x1B0E at "
                              "PA 0x035D6432 gave a coherent 3:2 crop"},
    }
    rows = {s["block"]: s["pa"] for s in tables["segments"] if s["block"] in ("timing_rt_ntsc", "timing_rt_pal")}
    if sorted(rows) != ["timing_rt_ntsc", "timing_rt_pal"]:
        raise ValueError("boot-built T14 timing rows not found among the segments")
    tables["t14_rows"] = {"ntsc_pa": rows["timing_rt_ntsc"], "pal_pa": rows["timing_rt_pal"]}
    rc = [u for u in tables["units"] if u["cls"] == CLS_RCFIT]
    want_rc = {(WRITER_MODES[m]["bit"], RCFIT_TABLE_STOCK[c]) for m, c in RCFIT_MODE_CASE.items()
               if m not in RCFIT_A3_RULE or a3_ok}
    got_rc: set = set()
    for u in rc:
        if (u["pa"], u["width"], u["stock"], u["sys"]) != (RCFIT_TABLE_VA - PHYS_DELTA, 1, RCFIT_TABLE_STOCK[0], 0):
            raise ValueError(f"CalcRC unit {u['pa']:#x} is not the tbb[0] byte")
        got_rc |= {(i["bit"], u["target"]) for i in WRITER_MODES.values() if u["modes"] & i["bit"]}
    if got_rc != want_rc or [s for s in tables["segments"] if s["cls"] == CLS_RCFIT and s["modes"] & 4]:
        raise ValueError("CalcRC units are not one byte per row mode (A2 3:2, A3/A3p/A3r/A3s 15:9, none for B)")
    rcc = sorted((u["pa"], u["width"], u["stock"], u["target"], u["sys"], u["modes"]) for u in tables["units"]
                 if u["cls"] == CLS_RCCODE)
    want_map: dict = {}
    for m, (num, den) in (RCBODY_RATIO.items() if v23 and a3_ok else ()):
        if m in V25_MODES and v25 is None:
            continue
        for o, v in ((RCBODY_NUM_OFF, num), (RCBODY_DEN_OFF, den)):
            k = (RCBODY_VA + o - PHYS_DELTA, 1, RCBODY_STOCK[o], v, SYS_ANY)
            want_map[k] = want_map.get(k, 0) | WRITER_MODES[m]["bit"]
    want_rcc = sorted(k + (mm,) for k, mm in want_map.items())
    body_bits = 0
    for mm in want_map.values():
        body_bits |= mm
    if rcc != want_rcc or [s for s in tables["segments"] if s["cls"] == CLS_RCCODE and s["modes"] != body_bits]:
        raise ValueError("CalcRC 15:9 body units are not the imm8 bytes of RCBODY_RATIO (A3rL17 17:10)")
    if v23 is not None:
        b17, bl = WRITER_MODES["A3rL17"]["bit"], WRITER_MODES["A3rL"]["bit"]
        k = lambda u: (u["pa"], u["width"], u["stock"], u["target"], u["sys"], u["cls"])
        u17 = {k(u) for u in tables["units"] if u["modes"] & b17}
        ul = {k(u) for u in tables["units"] if u["modes"] & bl}
        if u17 - ul != {k(dict(pa=p, width=w, stock=st, target=tg, sys=sy, cls=CLS_RCCODE))
                        for p, w, st, tg, sy, mm in want_rcc if mm & b17} or ul - u17:
            raise ValueError("A3rL17 is not A3rL + the two 15:9 body bytes")
    if v25 is not None:
        D14_PAS = {next(b.va for b in parsed["blocks"] if b.name == n) + D14_OFF - PHYS_DELTA for n in D14_REG}
        # v25 P modes: per mode exactly its rule words, the tbb byte 0x33 and (P780 / P760) its two body bytes; T1 /
        # T1b: exactly the 4 pace blocks, NTSC, sharing no segment and no page-part with any 4K 23.976 mode
        for m in V25_MODES:
            bm = WRITER_MODES[m]["bit"]
            body = {(p, tg) for p, _w, _s, tg, _sy, mm in want_rcc if mm & bm}
            got = {(u["pa"], u["target"]) for u in tables["units"] if u["modes"] & bm and u["cls"] == CLS_RCCODE}
            if got != body or len(body) != (2 if m in RCBODY_RATIO else 0):
                raise ValueError(f"{m}: CalcRC body units {got} not {body}")
            tb = [u for u in tables["units"] if u["modes"] & bm and u["cls"] == CLS_RCFIT]
            want_tb = RCFIT_TABLE_STOCK[RCFIT_MODE_CASE[m]]
            if [(u["pa"], u["target"]) for u in tb] != [(RCFIT_TABLE_VA - PHYS_DELTA, want_tb)]:
                raise ValueError(f"{m}: CalcRC tbb unit is not 0x14 -> {want_tb:#04x}")
            d14 = {u["target"] for u in tables["units"] if u["modes"] & bm and u["pa"] in D14_PAS}
            if d14 != {d14_origin(V25_MODES[m]["rows"], V25_MODES[m]["term"])}:
                raise ValueError(f"{m}: D14 units {d14} are not the rule origin")
        t1bits = 0
        for m in T1_PERIODS:
            t1bits |= WRITER_MODES[m]["bit"]
        t1pa = {T1_TRS_VA + 0x1C - PHYS_DELTA, T1_TRS_VA + 0x24 - PHYS_DELTA, T1_ROM_ROW_VA + 0xC - PHYS_DELTA,
                T1_RT_H2_VA - PHYS_DELTA, T1_DERIVED_VA - PHYS_DELTA}
        for m in T1_PERIODS:
            bm = WRITER_MODES[m]["bit"]
            us = [u for u in tables["units"] if u["modes"] & bm]
            if {u["pa"] for u in us} != t1pa or any(u["sys"] != SYS_NTSC or u["modes"] & ~t1bits for u in us):
                raise ValueError(f"{m}: units {sorted(hex(u['pa']) for u in us)} are not exactly the 5 pace sites")
        others = [s for s in tables["segments"] if s["modes"] & ~t1bits]
        for s in (tables["segments"] if t1bits else ()):
            if s["modes"] & t1bits:
                if s["modes"] & ~t1bits:
                    raise ValueError(f"T1 segment {s['pa']:#x} shared with a 4K 23.976 mode")
                if any(o["pa"] < s["pa"] + s["len"] and s["pa"] < o["pa"] + o["len"] for o in others):
                    raise ValueError(f"T1 segment {s['pa']:#x} overlaps a 4K 23.976 segment")
    # v27: the dropped v26 modes are gone: no mode name, no unit at the T2 sites, no unit or segment with their free
    # bits; the Mode item is R726 | R731 | R739 | A3rL17 (+ Probe, index 4, no table bit)
    if set(V27_DROPPED) & set(WRITER_MODES) or set(V27_DROPPED) & (set(V25_MODES) | set(RCFIT_MODE_CASE)):
        raise ValueError("v27: a dropped v26 mode is still defined")
    t2pa = {T2_TRS_VA + 0x1C - PHYS_DELTA, T2_TRS_VA + 0x24 - PHYS_DELTA} | \
        {va + 0xC - PHYS_DELTA for va, _w in T2_ROM_ROWS.values()} | \
        {va - PHYS_DELTA for va in T2_RT_H2_VA.values()} | {va - PHYS_DELTA for va in T2_DERIVED_VA.values()}
    if any(u["pa"] in t2pa for u in tables["units"]) or \
            any(u["modes"] & 0x1440 for u in tables["units"]) or \
            any(s["modes"] & 0x1440 for s in tables["segments"]):
        raise ValueError("v27: a unit or segment of a dropped v26 mode (T2 sites, bits 0x1000 / 0x400 / 0x40) remains")
    menu = sorted((i["menu"], m) for m, i in WRITER_MODES.items() if i["menu"] is not None)
    if menu != [(0, "R726"), (1, "R731"), (2, "R739"), (3, "A3rL17")]:
        raise ValueError(f"v27 Mode item {menu}")
    tables["v27"] = {"menu": [m for _i, m in menu] + ["Probe"], "default": "R726", "dropped": list(V27_DROPPED),
                     "free_bits": ["0x1000", "0x400", "0x40"], "spec": "sesion-29 v27/DESIGN.md"}
    for f in (tables["guard"], tables["dfelog"], tables["dfelog_every"]):
        if any(avcam[f["pa"] + PHYS_DELTA - AVCAM_VA0: f["pa"] + PHYS_DELTA - AVCAM_VA0 + 1]):
            raise ValueError("flag byte is not zero in the file (expected runtime RAM)")
    tables["sha256"] = hashlib.sha256(_table_blob(tables)).hexdigest()
    return tables


def _table_blob(t: dict) -> bytes:
    b = bytearray()
    for u in t["units"]:
        b += struct.pack("<IIIBBHB", u["pa"], u["stock"], u["target"], u["width"], u["sys"], u["modes"], u["cls"])
    for s in t["segments"]:
        b += struct.pack("<IIHBHHH", s["pa"], s["fnv"], s["len"], s["sys"], s["modes"], s["u_first"], s["u_count"])
    for c in t["code"]:
        b += struct.pack("<II", c["pa"], c["len"])
    return bytes(b)


def _src_tag(x: dict) -> str:
    """Header comment tag for entries outside the kit and the A3/B-A5 rules (QEMU round-3 sites)."""
    return f" [{x['src']}]" if x.get("src", "").startswith(QEMU_R3_SRC) else ""


def avcam_c_header(t: dict) -> str:
    L = [
        "/* Generated by tools/research/opengate_7m3_plan.py (Kit 2 design header read as data + ILCE-7M3 4.04",
        f" * av-cam.bin sha256 {AVCAM_SHA256[:16]}...). Open Gate av-cam writer tables. Do not edit by hand.",
        " * Units: one aligned store each (u32 where the word lies inside its block, else u16, else u8), sorted by",
        " * class (static tables, .data, T14 rows, derived byte, descriptor) then PA = write order; restore runs in",
        " * reverse; class 5 is the v21 CalcRC aspect byte (tbb[0] at 0x635D6432); class 6 (v24) the two imm8 bytes",
        " * of the CalcRC 15:9 case body (av-cam code, 0x635D649A / 0x635D649C): written last, restored first.",
        " * Segments: one block part inside one 4 KiB page; fnv = FNV-1a 32 of the stock bytes (file bytes, or",
        " * the boot-built values for runtime rows). modes (u16): bit 0 A2, bit 1 A3, bit 2 B, bit 3 A3p, bit 4 A3r,",
        " * bit 5 A3s (v22), bit 8 A3rL, bit 9 D1 (v23), bit 11 A3rL17 (v24; bit 7 = 0x80 is never a mode",
        " * bit), bit 13 R739, bit 14 R731, bit 15 R726 (v26; v27 frees bits 6, 10, 12). sys: 0 any, 1 59.94,",
        " * 2 50. Entries tagged [qemu-r3 B-A*] are Mode B sites from QEMU round 3 ([E] in emulation only). */",
        "#ifndef OG_AVCAM_SITES_H",
        "#define OG_AVCAM_SITES_H",
        f'#define OG_AV_TABLE_SHA "{t["sha256"][:16]}"',
        f"#define OG_AV_MEMRSV_LO 0x{MEMRSV_PA[0]:08x}u",
        f"#define OG_AV_MEMRSV_HI 0x{MEMRSV_PA[1]:08x}u",
        f"#define OG_AV_ORIL_PA 0x{t['oril']['pa']:08x}u",
        f"#define OG_AV_ORIL_B8 0x{t['oril']['b8']:08x}u",
        f"#define OG_AV_ORIL_BC 0x{t['oril']['bc']:08x}u",
        "static const uint8_t OG_AV_ORIL_HDR[16] = {" +
        ", ".join(f"0x{x:02x}" for x in bytes.fromhex(t["oril"]["hdr"])) + "};",
        f"#define OG_T14_HMAX28_PA 0x{t['tv']['hmax28_pa']:08x}u",
        f"#define OG_T14_HMAX27_PA 0x{t['tv']['hmax27_pa']:08x}u",
        f"#define OG_HMAX_4K {t['tv']['hmax_4k']}u",
        f"#define OG_GUARD_PA 0x{t['guard']['pa']:08x}u",
        f"#define OG_GUARD_BITS 0x{t['guard']['bits']:02x}u",
        f"#define OG_DFELOG_PA 0x{t['dfelog']['pa']:08x}u",
        f"#define OG_DFELOG_BITS 0x{t['dfelog']['bits']:02x}u",
        "/* DrvSgc0Start every-start print byte (FUN_637A35BC [r5+3], bit 0x01 = printf only) */",
        f"#define OG_DFELOG_EVERY_PA 0x{t['dfelog_every']['pa']:08x}u",
        f"#define OG_DFELOG_EVERY_BITS 0x{t['dfelog_every']['bits']:02x}u",
        f"#define OG_T14_ROW_NTSC_PA 0x{t['t14_rows']['ntsc_pa']:08x}u",
        f"#define OG_T14_ROW_PAL_PA 0x{t['t14_rows']['pal_pa']:08x}u",
        f"#define OG_A3_ENABLED {1 if t['a3']['enabled'] else 0}",
        "/* CalcRC aspect switch tbb[0] (class 5 units; menu RC fit: Auto writes them, Stock 16:9 skips them) */",
        f"#define OG_CLS_RCFIT {CLS_RCFIT}u",
        f"#define OG_RCFIT_PA 0x{t['rcfit']['pa']:08x}u",
        f"#define OG_RCFIT_STOCK 0x{t['rcfit']['stock']:02x}u",
        "/* CalcRC 15:9 case body imm8 bytes (class 6 units, v24 A3rL17; RC fit Stock 16:9 skips them like class 5) */",
        f"#define OG_CLS_RCCODE {CLS_RCCODE}u",
        f"#define OG_RCCODE_NUM_PA 0x{RCBODY_VA + RCBODY_NUM_OFF - PHYS_DELTA:08x}u",
        f"#define OG_RCCODE_DEN_PA 0x{RCBODY_VA + RCBODY_DEN_OFF - PHYS_DELTA:08x}u",
        f"#define OG_AV_N_UNITS {len(t['units'])}u",
        f"#define OG_AV_N_SEGS {len(t['segments'])}u",
        "typedef struct { uint32_t pa; uint32_t stock; uint32_t target; uint8_t width; uint8_t sys; uint16_t modes;"
        " uint8_t cls; } og_unit_t;",
        "typedef struct { uint32_t pa; uint32_t fnv; uint16_t len; uint8_t sys; uint16_t modes; uint16_t u_first;"
        " uint16_t u_count; } og_seg_t;",
        "static const og_unit_t OG_AV_UNITS[OG_AV_N_UNITS] = {",
    ]
    for u in t["units"]:
        L.append(f"    {{0x{u['pa']:08x}u, 0x{u['stock']:08x}u, 0x{u['target']:08x}u, {u['width']}, {u['sys']}, "
                 f"0x{u['modes']:x}, {u['cls']}}}, /* {u['block']}{_src_tag(u)} */")
    L.append("};")
    L.append("static const og_seg_t OG_AV_SEGS[OG_AV_N_SEGS] = {")
    for s in t["segments"]:
        L.append(f"    {{0x{s['pa']:08x}u, 0x{s['fnv']:08x}u, {s['len']}u, {s['sys']}, 0x{s['modes']:x}, "
                 f"{s['u_first']}u, {s['u_count']}u}}, /* {s['block']}{' (boot-built)' if s['runtime'] else ''}"
                 f"{_src_tag(s)} */")
    L.append("};")
    L.append("/* av-cam Thumb code blocks: units inside them are code patches (I-cache of the av-cam core not")
    L.append(" * maintained by this writer; a readback proves only the data side). */")
    L.append(f"#define OG_AV_N_CODE {len(t['code'])}u")
    L.append("typedef struct { uint32_t pa; uint32_t len; } og_code_t;")
    L.append("static const og_code_t OG_AV_CODE[OG_AV_N_CODE] = {")
    for c in t["code"]:
        L.append(f"    {{0x{c['pa']:08x}u, {c['len']}u}}, /* {c['block']}{_src_tag(c)} */")
    L.append("};")
    L.append("#endif")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--header", type=Path, required=True, help="Kit 2 m3og_design.h, v17 or v19 (read as text)")
    ap.add_argument("--fw-dev", type=Path, help="extracted 4.04 0700_part_image/dev directory (optional)")
    ap.add_argument("--json", type=Path, help="write the plan JSON here")
    ap.add_argument("--c-header", type=Path, help="write the libmpr C header here")
    ap.add_argument("--avcam-header", type=Path, help="write the av-cam writer C header here")
    a = ap.parse_args()

    parsed = parse_header(a.header.read_text(encoding="ascii", errors="strict"))
    avcam = libmpr = None
    if a.fw_dev:
        ap_ = a.fw_dev / "nflasha3_unpacked/av-cam.bin"
        lp = a.fw_dev / "nflasha15_unpacked/lib/libmpr.so"
        if ap_.is_file():
            avcam = ap_.read_bytes()
            if hashlib.sha256(avcam).hexdigest() != AVCAM_SHA256:
                raise SystemExit("av-cam.bin is not the ILCE-7M3 4.04 image")
        if lp.is_file():
            libmpr = lp.read_bytes()
            if hashlib.sha256(libmpr).hexdigest() != LIBMPR_SHA256:
                raise SystemExit("libmpr.so is not the ILCE-7M3 4.04 build")
    status = verify(parsed["blocks"], avcam, libmpr)
    plan = build_plan(parsed, status)
    plan["inputs"] = {"header_sha256": hashlib.sha256(a.header.read_bytes()).hexdigest(),
                      "avcam_sha256": AVCAM_SHA256 if avcam else None,
                      "libmpr_sha256": LIBMPR_SHA256 if libmpr else None}
    plan["stock_check"] = status
    wt = None
    if avcam is not None:
        bad = [k for k, v in status.items() if v == "mismatch"]
        if bad:
            raise SystemExit(f"stock mismatch: {bad}")
        wt = writer_tables(parsed, avcam)
        plan["writer"] = wt
    if libmpr is not None:
        xc: list = []
        plan["libmpr_full25"] = [{"name": s["name"], "off": hex(s["off"]), "stock": s["stock"].hex(),
                                  "want": s["want"].hex(), "src": s["src"]} for s in mpr_sites(parsed, libmpr,
                                                                                            crosschecks=xc)]
        plan["libmpr_kit_crosscheck"] = [dict(c, off=hex(c["off"])) for c in xc]
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(plan, indent=1, sort_keys=True) + "\n")
    if a.c_header:
        if libmpr is None:
            raise SystemExit("--c-header needs --fw-dev with libmpr.so (identity hashes)")
        a.c_header.write_text(c_header(parsed, libmpr))
    if a.avcam_header:
        if wt is None:
            raise SystemExit("--avcam-header needs --fw-dev with av-cam.bin")
        a.avcam_header.write_text(avcam_c_header(wt))
    summary = {m: {"test": v["kit_test"], "changed": v["changed_bytes"],
                   "one_system": v["changed_bytes_one_tv_system"],
                   "implementable_under_rules": v["implementable_under_rules"]} for m, v in plan["modes"].items()}
    counts: dict[str, int] = {}
    for s in status.values():
        counts[s] = counts.get(s, 0) + 1
    out = {"modes": summary, "stock_check": counts}
    if wt is not None:
        out["writer"] = {m: {k: v for k, v in x.items() if k in ("units", "changed_bytes_one_tv_system")}
                         | {"pages": len(x["pages"])} for m, x in wt["modes"].items()}
        out["writer_units"], out["writer_segments"] = len(wt["units"]), len(wt["segments"])
        out["a3"], out["table_sha256"] = wt["a3"], wt["sha256"]
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
