"""Tests for OpenGate7M3.mod (ILCE-7M3 4.04, mods/opengate_7m3): the av-cam /dev/mem writer and the libmpr writer.

Two harnesses:
  * Host simulator (main coverage): opengate_7m3.c compiled natively with -DOG_HOST_SIM=1 against
    mods/opengate_7m3/hosttest/og_host_sim.c, driven with ctypes. /dev/mem is a malloc'd image of physical memory
    (av-cam.bin at PA 0x035C6000 + the boot-built rows seeded from the plan), libmpr.so a malloc'd copy of the 4.04
    file. Covers the stock check, page split, store widths, rollback (readback mismatch, mmap failure, libmpr
    failure), restore (including foreign changes), refusal paths, TV system, adoption and the O_SYNC build.
  * Unicorn (shipped ARM build, build/opengate-v27/mods/opengate_7m3/OpenGate7M3.mod): packaging, and Mode A2 / A3p /
    Mode B apply + restore through emulated mmap2/munmap pages, and the v21 RC fit byte (Auto / Stock 16:9). Store widths are checked in the host simulator
    only: a Unicorn 2.1 UC_HOOK_MEM_WRITE inside a Thumb IT block corrupts the IT state (skips the next load).
Needs the Kit 2 v17 header (OG_KIT_HEADER) and the extracted 4.04 firmware (A7M3_FW_DEV); skips without them.
Nothing here touches a camera, QEMU, USB or the host's /dev/mem.
"""
from __future__ import annotations

import ctypes
import functools
import hashlib
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import opengate_7m3_plan as plan

try:
    import unicorn as uc
    from unicorn import arm_const as A
except ImportError:  # pragma: no cover
    uc = None

KIT_HEADER = Path(os.environ.get(
    "OG_KIT_HEADER", "/tmp/a7iii-open-gate-test/windows/tools/camera_tests/K2_open_gate/helper/m3og_design.h"))
FW_DEV = Path(os.environ.get(
    "A7M3_FW_DEV",
    PROJECT_ROOT.parent / "bionz-x-research/firmware/extracted_a7iii_v4.04/firmware.tar_unpacked/0700_part_image/dev"))
AVCAM = FW_DEV / "nflasha3_unpacked/av-cam.bin"
LIBMPR = FW_DEV / "nflasha15_unpacked/lib/libmpr.so"
REL_MOD = Path(os.environ.get("OPENGATE_7M3_MOD",
                              PROJECT_ROOT / "build/opengate-v27/mods/opengate_7m3/OpenGate7M3.mod"))
# Host builds go off the synced project folder by default (Google Drive conflict copies of the .dSYM made the
# native link fail intermittently): a per-user directory under the system temp dir; OG_HOST_DIR overrides it.
HOST_DIR = Path(os.environ.get("OG_HOST_DIR", Path(tempfile.gettempdir()) / "opengate_7m3_hosttest"))
HAVE_INPUTS = KIT_HEADER.is_file() and AVCAM.is_file() and LIBMPR.is_file()

PA0 = 0x035C6000
MEM_LEN = 0x048C6000 - PA0
MODE = {"A2": 1, "A3": 2, "B": 3, "A3p": 4, "P": 5}
# DFE log menu order "Off|Every start|Mode change": index 0 (the menu default) is Off, passive (no DFE byte).
# Most flag tests below select Mode change explicitly (MC) because they exercise the 0x6404D242 byte path.
DFE = {"off": 0, "every": 1, "modechg": 2}
MC = DFE["modechg"]
PROT_READ, PROT_RW = 1, 3
BIT = {"A2": 1, "A3": 2, "B": 4, "A3p": 8, "A3rL17": 0x800, "R739": 0x2000, "R731": 0x4000, "R726": 0x8000}
V27_PROBE_INDEX = 4                 # v27 menu: R726 | R731 | R739 | A3rL17 | Probe read-only
NTSC, PAL = 1, 2
O_SYNC = 0x101000
# v21 RC fit menu item (cfg[4], bss + 8): 0 Auto (default, writes the CalcRC tbb[0] byte), 1 Stock 16:9 (skips it)
RC_AUTO, RC_STOCK = 0, 1
RC_PA = 0x035D6432                 # CalcRC aspect switch tbb[0] (VA 0x635D6432), stock 0x14 = case 16:9
RC_TARGET = {"A2": 0x0E, "A3": 0x33, "A3p": 0x33}


@functools.lru_cache(maxsize=1)
def inputs():
    avcam = AVCAM.read_bytes()
    libmpr = LIBMPR.read_bytes()
    assert hashlib.sha256(avcam).hexdigest() == plan.AVCAM_SHA256
    assert hashlib.sha256(libmpr).hexdigest() == plan.LIBMPR_SHA256
    parsed = plan.parse_header(KIT_HEADER.read_text(encoding="ascii"))
    tables = plan.writer_tables(parsed, avcam)
    mpr_sites = plan.mpr_sites(parsed, libmpr)
    return avcam, libmpr, tables, mpr_sites


@functools.lru_cache(maxsize=1)
def text_relocs() -> dict[int, int]:
    """libmpr.so 4.04 is linked with DT_TEXTREL: the words ld.so rewrites in the r-x mapping at load time."""
    return plan.libmpr_text_relocs(inputs()[1])


def relocated(file_view: bytes, base: int) -> bytes:
    """libmpr text (file view) as the body has it mapped at ``base`` (v17 step 0: 0x0744e000)."""
    return plan.relocate_text(file_view, base & 0xFFFFFFFF, text_relocs())


def stock_image(sys: int = NTSC) -> bytearray:
    """Physical memory as the writer finds it after boot: the av-cam file image plus the boot-built rows."""
    avcam, _l, t, _m = inputs()
    img = bytearray(MEM_LEN)
    img[:len(avcam)] = avcam

    def put(pa, b):
        img[pa - PA0:pa - PA0 + len(b)] = b

    put(t["tv"]["hmax28_pa"], struct.pack("<I", 525 if sys == NTSC else 1))
    put(t["tv"]["hmax27_pa"], struct.pack("<I", 1 if sys == NTSC else 525))
    for s in t["segments"]:
        if s["runtime"] and s["sys"] in (0, sys):
            put(s["pa"], bytes.fromhex(s["stock_hex"]))
    return img


def units_of(mode: str, sys: int, rc: bool = True) -> list[dict]:
    """Units of a mode in table (write) order; ``rc=False`` leaves out the class-5 CalcRC unit (RC fit = Stock)."""
    t = inputs()[2]
    return [u for u in t["units"] if u["modes"] & BIT[mode] and u["sys"] in (0, sys)
            and (rc or u["cls"] != plan.CLS_RCFIT)]


def expected_image(mode: str, sys: int = NTSC, guard: bool = True, dfelog: bool | str = True,
                   rc: bool = True) -> bytearray:
    t = inputs()[2]
    img = stock_image(sys)
    for u in units_of(mode, sys, rc):
        o = u["pa"] - PA0
        assert img[o:o + u["width"]] == u["stock"].to_bytes(u["width"], "little")
        img[o:o + u["width"]] = u["target"].to_bytes(u["width"], "little")
    if guard:
        img[t["guard"]["pa"] - PA0] |= t["guard"]["bits"]
    if dfelog is True or dfelog == "modechg":
        img[t["dfelog"]["pa"] - PA0] |= t["dfelog"]["bits"]
    elif dfelog == "every":
        img[t["dfelog_every"]["pa"] - PA0] |= t["dfelog_every"]["bits"]
    return img


def qemu_r3_units() -> list[dict]:
    """Mode B units from QEMU round 3 (B-A6 APL rows, B-A9 strip width imm, B-A10 T180 strip heights)."""
    return [u for u in inputs()[2]["units"] if u["src"].startswith("qemu-r3")]


def mpr_image(sites: list[dict], key: str) -> bytes:
    _a, libmpr, _t, _m = inputs()
    b = bytearray(libmpr[:plan.LIBMPR_TEXT_LEN])
    for s in sites:
        b[s["off"]:s["off"] + len(s[key])] = s[key]
    return bytes(b)


# ------------------------------------------------------------------------------------------------ host simulator
class Stats(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int32) for n in (
        "open_devmem", "open_flags", "read_devmem", "mmaps", "munmaps", "max_live", "bad_munmap", "mmap_refused",
        "stores", "stores_w1", "stores_w2", "stores_w4", "unaligned", "outside_map", "mprotects", "max_live_now",
        "mmaps_ro", "mmaps_rw", "stores_ro")]


def prism_mods_dir() -> Path:
    """Mod sources live in AlphaPrism-dev/prism-mods. Use PRISM_MODS_DIR (its mods/ folder), a legacy in-repo
    mods/ folder, or a sibling prism-mods checkout, in that order."""
    env = os.environ.get("PRISM_MODS_DIR")
    for c in ([Path(env)] if env else []) + [PROJECT_ROOT / "mods", PROJECT_ROOT.parent / "prism-mods" / "mods"]:
        if (c / "opengate_7m3").is_dir():
            return c
    return PROJECT_ROOT.parent / "prism-mods" / "mods"


MOD_SRC = prism_mods_dir() / "opengate_7m3"
HAVE_SRC = (MOD_SRC / "opengate_7m3.c").is_file()
NO_SRC = f"opengate_7m3 source not found (set PRISM_MODS_DIR to a prism-mods mods/ folder; tried {MOD_SRC})"
# v27 menu: Mode index -> internal mode (opengate_7m3.c menu_mode()); see docs/opengate-7m3/README.md.
V27_MENU_MAP = "static const uint8_t map[5] = {OG_MODE_R726, OG_MODE_R731, OG_MODE_R739, OG_MODE_A3RL17, OG_MODE_PROBE};"
MENU_MODE_IDENTITY = ("static int menu_mode(uint8_t sel) {\n"
                      "    return sel < OG_N_MODES ? sel : OG_MODE_OFF;   /* TEST SEAM: identity (host sim only) */\n")


def host_source_with_identity_menu(dst: Path) -> Path:
    """Copy the writer source to ``dst`` with menu_mode() replaced by the identity.

    Since v24 the menu exposes only a subset of the internal modes (v27: R726, R731, R739, A3rL17, Probe), but the
    host-simulator tests exercise every internal mode (A2, A3, B, A3p, ...) by its enum value. This is the same
    test seam the v24-v27 lab runs used (scratch mirror ``mkmirror.sh``). The mod source itself is never changed;
    ``TestV27Menu`` pins the real menu map."""
    dst.mkdir(parents=True, exist_ok=True)
    for f in MOD_SRC.glob("*.h"):
        shutil.copyfile(f, dst / f.name)
    s = (MOD_SRC / "opengate_7m3.c").read_text(encoding="utf-8")
    i = s.index("static int menu_mode(uint8_t sel) {")
    j = s.index("\n}\n", i) + 1
    (dst / "opengate_7m3.c").write_text(s[:i] + MENU_MODE_IDENTITY + s[j:], encoding="utf-8")
    return dst / "opengate_7m3.c"


def build_host(name: str, *flags: str) -> Path:
    """Compile the host simulator (flags as ``hosttest/build_host_sim.sh``) from the identity-menu copy."""
    out = HOST_DIR / name
    src = host_source_with_identity_menu(HOST_DIR / f"{name}.src")
    subprocess.run([os.environ.get("HOST_CC", "cc"), "-shared", "-fPIC", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-function", "-DOG_HOST_SIM=1", *flags, "-I", str(src.parent), str(src),
                    str(MOD_SRC / "hosttest/og_host_sim.c"), "-o", str(out)],
                   check=True, cwd=PROJECT_ROOT, capture_output=True)
    return out


@unittest.skipUnless(HAVE_SRC, NO_SRC)
class TestV27Menu(unittest.TestCase):
    """The real (packaged) menu map; the host simulator uses the identity seam above."""

    def test_menu_mode_maps_the_v27_mode_list(self):
        s = (MOD_SRC / "opengate_7m3.c").read_text(encoding="utf-8")
        i = s.index("static int menu_mode(uint8_t sel) {")
        body = s[i:s.index("\n}\n", i)]
        self.assertIn(V27_MENU_MAP, body)
        self.assertIn("return sel < sizeof map ? map[sel] : OG_MODE_OFF;", body)
        self.assertNotIn("TEST SEAM", s)


class Sim:
    """One process-wide instance per dylib (the simulator keeps its state in C globals)."""

    def __init__(self, path: Path):
        lib = self.lib = ctypes.CDLL(str(path))
        lib.og_sim_mem_alloc.restype = ctypes.POINTER(ctypes.c_uint8)
        lib.og_sim_mem_alloc.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        lib.og_sim_mpr_alloc.restype = ctypes.POINTER(ctypes.c_uint8)
        lib.og_sim_mpr_alloc.argtypes = [ctypes.c_size_t]
        lib.og_sim_log.restype = ctypes.c_char_p
        lib.og_sim_stats.restype = ctypes.POINTER(Stats)
        lib.og_sim_rec_pa.restype = ctypes.c_uint32
        lib.og_sim_rec_w.restype = ctypes.c_uint8
        lib.og_sim_corrupt_store.argtypes = [ctypes.c_uint32]
        lib.og_sim_set_mmdbg.argtypes = [ctypes.c_char_p]
        lib.og_sim_poke_at_mmap.argtypes = [ctypes.c_int32, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32]
        self.mem = self.mpr = None

    def load(self, img: bytes, mpr: bytes | None = None, cfg=(1, 0, MC, 0), relocate: bool = True):
        """``mpr`` is libmpr text in file view; with ``relocate`` (default, as on the body) it is placed with the
        load-time TEXTREL relocations applied for the simulated mapping address. ``relocate=False`` places the raw
        file bytes (what the pre-fix tests did, and what hid the step-0 id=bad)."""
        self.lib.og_sim_reset(1)
        self.mem = self.lib.og_sim_mem_alloc(PA0, MEM_LEN)
        ctypes.memmove(self.mem, bytes(img), MEM_LEN)
        self.mpr = None
        self.mpr_reloc = False
        if mpr is not None:
            self.mpr = self.lib.og_sim_mpr_alloc(len(mpr))
            self.mpr_reloc = relocate
            self.put_mpr(mpr)
        else:
            self.lib.og_sim_mpr_alloc(0)
        self.cfg(*cfg)

    @property
    def mpr_base(self) -> int:
        return ctypes.addressof(self.mpr.contents)

    def put_mpr(self, file_view: bytes):
        data = relocated(file_view, self.mpr_base) if self.mpr_reloc else file_view
        ctypes.memmove(self.mpr, data, len(data))

    def cfg(self, mode, guard_off=0, dfelog_sel=MC, pal_allow=0, rcfit=RC_AUTO):
        self.lib.og_sim_set_cfg(mode, guard_off, dfelog_sel, pal_allow, rcfit)

    def new_run(self):
        """Clear counters and the log, keep memory and the mod's BSS."""
        bss = bytes((ctypes.c_uint8 * 1024).in_dll(self.lib, "og_sim_bss"))
        self.lib.og_sim_reset(0)
        ctypes.memmove(ctypes.addressof((ctypes.c_uint8 * 1024).in_dll(self.lib, "og_sim_bss")), bss, 1024)

    def on(self, reason=1) -> str:
        self.lib.og_on(reason)
        return self.log()

    def off(self) -> str:
        self.lib.og_off(0)
        return self.log()

    def menu_cfg(self) -> str:
        """A submenu press (core.c calls og_cfg after every change of a cycling item)."""
        self.lib.og_cfg(2)
        return self.log()

    def zero_bss(self):
        """The mod's BSS is lost (fresh load); simulated memory keeps whatever is there."""
        ctypes.memset(ctypes.addressof((ctypes.c_uint8 * 1024).in_dll(self.lib, "og_sim_bss")), 0, 1024)

    def log(self) -> str:
        return self.lib.og_sim_log().decode()

    def image(self) -> bytes:
        return ctypes.string_at(self.mem, MEM_LEN)

    def mpr_bytes(self) -> bytes:
        """The libmpr mapping in file view (relocations taken back out)."""
        live = ctypes.string_at(self.mpr, plan.LIBMPR_TEXT_LEN)
        return plan.unrelocate_text(live, self.mpr_base & 0xFFFFFFFF, text_relocs()) if self.mpr_reloc else live

    def stats(self) -> Stats:
        return self.lib.og_sim_stats().contents

    def stores(self) -> list[tuple[int, int]]:
        return [(self.lib.og_sim_rec_pa(i), self.lib.og_sim_rec_w(i)) for i in range(self.lib.og_sim_nrec())]

    def poke(self, pa: int, data: bytes):
        ctypes.memmove(ctypes.addressof(self.mem.contents) + pa - PA0, data, len(data))

    def peek(self, pa: int, n: int) -> bytes:
        return ctypes.string_at(ctypes.addressof(self.mem.contents) + pa - PA0, n)


def first_diff(a: bytes, b: bytes) -> str:
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            return f"first difference at PA {PA0 + i:#x}: {a[i]:#04x} != {b[i]:#04x}"
    return "lengths differ" if len(a) != len(b) else "equal"


@unittest.skipUnless(HAVE_INPUTS, "Kit 2 v17 header or 4.04 firmware not present")
@unittest.skipUnless(HAVE_SRC, NO_SRC)
class TestHostSim(unittest.TestCase):
    sim: Sim

    @classmethod
    def setUpClass(cls):
        cls.sim = Sim(build_host("og_host_sim.dylib"))

    def assertImage(self, got: bytes, want: bytes):
        self.assertTrue(got == bytes(want), first_diff(got, bytes(want)))

    def assertClean(self, st: Stats):
        self.assertEqual(st.read_devmem, 0)           # never read()/pread()/pwrite() on /dev/mem
        self.assertEqual(st.mmaps - st.mmap_refused, st.munmaps)
        self.assertEqual(st.bad_munmap, 0)
        self.assertLessEqual(st.max_live, 1)          # one page mapped at a time
        self.assertEqual(st.outside_map, 0)
        self.assertEqual(st.unaligned, 0)

    # ---- apply / restore
    def test_a2_ntsc_apply_restore_exact(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        log = s.on()
        self.assertIn("tv=59.94", log)
        # v27: 15 cross-checked segments of the other modes (v21 pin 14; the v24 CalcRC 15:9 body segment added one)
        self.assertIn("chk segs=27 stock=27 target=0 other=0 xsegs=15 xdirty=0", log)
        self.assertNotIn("icache", log)                  # A2 has no av-cam code unit (the tbb table is data)
        # A1 (206 units, 404 bytes) + the 0x1524 lead + the CalcRC tbb[0] byte (RC fit Auto, the default)
        self.assertIn("final_rb=ok units=208 bytes=407", log)
        self.assertIn("rcfit=auto", log)
        self.assertIn(" tbb=14->0e", log)
        self.assertIn("guard=00+set dfelog=00+set", log)
        self.assertIn(f"tbl={inputs()[2]['sha256'][:16]}", log)
        self.assertIn("NEXT: toggle to stills, then to movie 4K", log)
        self.assertImage(s.image(), expected_image("A2"))
        st = s.stats()
        self.assertClean(st)
        self.assertEqual(st.open_flags & O_SYNC, 0)    # cacheable route by default
        self.assertEqual(st.open_flags & 3, 2)          # O_RDWR
        # every store is exactly one table unit (address and width), plus the two flag bytes as byte stores
        want = [(u["pa"], u["width"]) for u in units_of("A2", NTSC)]
        t = inputs()[2]
        self.assertEqual(s.stores(), want + [(t["guard"]["pa"], 1), (t["dfelog"]["pa"], 1)])
        self.assertGreater(st.stores_w4, 150)
        s.new_run()
        log = s.off()
        self.assertIn("restore mode=A2", log)
        self.assertIn("note: restore only in stills, never in movie mode", log)
        self.assertIn("dfelog=cleared guard=cleared units restored=208 stock=0 skipped=0 err=0", log)
        self.assertImage(s.image(), stock_image())
        self.assertClean(s.stats())

    def test_every_mode_apply_and_restore(self):
        _a, _l, _t, sites = inputs()
        for mode in ("A3", "A3p", "B"):
            with self.subTest(mode=mode):
                s = self.sim
                mpr = mpr_image(sites, "stock") if mode == "B" else None
                s.load(stock_image(), mpr=mpr, cfg=(MODE[mode], 0, MC, 0))
                log = s.on()
                self.assertIn(" st=ok", log)
                self.assertImage(s.image(), expected_image(mode))
                if mode == "B":
                    # enc_ch_size (2) + QEMU r3 strip_w_imm (1): data side only
                    self.assertIn("code_units=3 icache=unverified", log)
                    self.assertIn("mpr=applied", log)
                    self.assertEqual(s.mpr_bytes(), mpr_image(sites, "want"))
                    desc = [r for r in s.stores() if 0x0433A378 <= r[0] < 0x0433A386]   # descriptor: u16 halves
                    self.assertEqual(sorted(desc), [(0x0433A378, 2), (0x0433A37A, 2), (0x0433A382, 2), (0x0433A384, 2)])
                self.assertClean(s.stats())
                s.new_run()
                log = s.off()
                self.assertImage(s.image(), stock_image())
                if mode == "B":
                    self.assertIn("mpr=restored", log)
                    self.assertEqual(s.mpr_bytes(), mpr_image(sites, "stock"))

    def test_a3_bytes(self):
        """A3 keeps the stock 823/635 pairing (no 0x1524 write) and writes period 823 / 1792 line pairs."""
        units = {u["pa"]: u for u in units_of("A3", NTSC)}
        self.assertNotIn(0x63E19CEC - 0x60000000, units)
        self.assertEqual(units[0x03E21204]["target"], 823)
        self.assertEqual(units[0x03E21208]["target"], 1792)
        self.assertEqual(units[0x04200D88]["target"], 823)
        self.assertNotIn(0x04201B6C & ~3, units)   # derived byte stays 38
        self.assertFalse([u for u in inputs()[2]["units"] if u["modes"] & BIT["A3"] and u["sys"] == PAL])

    def test_v20_a2_a3p_bytes(self):
        """A2 = A1 + lead 506 (SYNTHESIS 4.2); A3p = 801/+244 + lead 600 (4.1); both 59.94 Hz only."""
        a2 = {u["pa"]: u for u in units_of("A2", NTSC)}
        a3p = {u["pa"]: u for u in units_of("A3p", NTSC)}
        self.assertEqual((a2[0x03E19CEC]["stock"], a2[0x03E19CEC]["target"]), (635, 506))
        self.assertEqual((a3p[0x03E19CEC]["stock"], a3p[0x03E19CEC]["target"]), (635, 600))
        self.assertEqual((a3p[0x03E21204]["target"], a3p[0x03E21208]["target"]), (801, 1840))
        self.assertEqual((a3p[0x04200D88]["target"], a3p[0x04200D8C]["target"]), (801, 1840))
        self.assertEqual((a2[0x03E21204]["target"], a2[0x03E21208]["target"]), (707, 2030))
        for m in ("A2", "A3p"):
            self.assertFalse([u for u in inputs()[2]["units"] if u["modes"] & BIT[m] and u["sys"] == PAL])

    def test_a2_to_a3p_switch_and_off(self):
        """Mode change A2 -> A3p restores A2 completely before the A3p stock check, then OFF leaves all stock."""
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        self.assertIn(" st=ok", s.on())
        s.new_run()
        s.cfg(MODE["A3p"])
        log = s.on(2)
        self.assertIn("restore mode=A2", log)
        self.assertIn("units restored=208 stock=0 skipped=0 err=0", log)
        self.assertIn("chk segs=27 stock=27 target=0 other=0 xsegs=15 xdirty=0", log)   # v27 (v21 pin: 14)
        self.assertIn("final_rb=ok units=208 bytes=403", log)
        self.assertImage(s.image(), expected_image("A3p"))
        s.new_run()
        log = s.off()
        self.assertIn("restore mode=A3p", log)
        self.assertIn("units restored=208 stock=0 skipped=0 err=0", log)
        self.assertImage(s.image(), stock_image())
        self.assertClean(s.stats())

    def test_guard_and_dfelog_toggles(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 1, DFE["off"], 0))
        log = s.on()
        self.assertNotIn("guard=00", log)
        self.assertImage(s.image(), expected_image("A2", guard=False, dfelog=False))
        s.new_run()
        s.off()
        self.assertImage(s.image(), stock_image())

    def test_flag_bit_already_set_is_kept(self):
        t = inputs()[2]
        img = stock_image()
        img[t["guard"]["pa"] - PA0] = 0x41
        s = self.sim
        s.load(img, cfg=(MODE["A2"], 0, MC, 0))
        log = s.on()
        self.assertIn("guard=41+already", log)
        s.new_run()
        s.off()
        self.assertEqual(s.peek(t["guard"]["pa"], 1), b"\x41")   # not ours: left set
        self.assertImage(s.image(), img)

    def test_same_config_twice_writes_nothing(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A3p"], 0, MC, 0))
        s.on()
        s.new_run()
        log = s.on(2)
        self.assertIn("st=ok_unchanged", log)
        self.assertEqual(s.stats().stores, 0)
        self.assertEqual(s.stats().open_devmem, 0)

    def test_mode_switch_restores_then_applies(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.on()
        s.new_run()
        s.cfg(MODE["A3p"])
        log = s.on(2)
        self.assertIn("restore mode=A2", log)
        self.assertIn("apply mode=A3p", log)
        self.assertImage(s.image(), expected_image("A3p"))
        s.new_run()
        s.cfg(0)
        log = s.on(2)
        self.assertIn("st=off", log)
        self.assertImage(s.image(), stock_image())

    def test_adopt_after_state_loss(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.on()
        applied = s.image()
        s.lib.og_sim_reset(1)                       # the mod's BSS is lost, memory keeps the patch
        s.cfg(MODE["A2"])
        log = s.on()
        self.assertIn("adopted_already_applied", log)
        self.assertEqual(s.stats().stores, 0)
        self.assertImage(s.image(), applied)
        s.new_run()
        log = s.off()
        self.assertIn("units restored=208", log)
        self.assertImage(s.image(), self._stock_plus_flags())    # adopted flags are left as found

    def _stock_plus_flags(self) -> bytearray:
        t = inputs()[2]
        img = stock_image()
        img[t["guard"]["pa"] - PA0] |= t["guard"]["bits"]
        img[t["dfelog"]["pa"] - PA0] |= t["dfelog"]["bits"]
        return img

    # ---- refusals (nothing written)
    def _refused(self, img: bytes, cfg, needle: str, mpr: bytes | None = None):
        s = self.sim
        s.load(img, mpr=mpr, cfg=cfg)
        log = s.on()
        self.assertIn(needle, log)
        self.assertEqual(s.stats().stores, 0, log)
        self.assertImage(s.image(), img)
        self.assertClean(s.stats())
        return log

    def test_foreign_byte_outside_units_refuses(self):
        img = stock_image()
        img[0x03E13010 - PA0] ^= 0x01      # fe_rec_19 spill page: no changed byte there, block check only
        log = self._refused(img, (MODE["A2"], 0, MC, 0), "st=refused_not_stock nothing_written")
        self.assertIn("chk pa=03e13000 not_stock", log)

    def test_page_split_block_checked_on_both_pages(self):
        img = stock_image()
        img[0x03E18FFD - PA0] ^= 0x80      # dfe_lnkw30 first 4 bytes, in the page before its changed bytes
        log = self._refused(img, (MODE["A2"], 0, MC, 0), "st=refused_not_stock")
        self.assertIn("chk pa=03e18ffc not_stock", log)

    def test_partial_target_refuses(self):
        # one unit already at target inside a stock segment: the segment is neither stock nor target
        u = units_of("A2", NTSC)[10]
        img = stock_image()
        img[u["pa"] - PA0:u["pa"] - PA0 + u["width"]] = u["target"].to_bytes(u["width"], "little")
        log = self._refused(img, (MODE["A2"], 0, MC, 0), "st=refused_not_stock")
        self.assertIn("other=1", log)
        # one whole segment at target, the rest stock (e.g. an interrupted earlier run): refused as mixed
        t = inputs()[2]
        seg = next(sg for sg in t["segments"] if sg["modes"] & BIT["A2"] and sg["u_count"] and sg["sys"] == 0)
        img = stock_image()
        for u in t["units"][seg["u_first"]:seg["u_first"] + seg["u_count"]]:
            if u["modes"] & BIT["A2"]:
                img[u["pa"] - PA0:u["pa"] - PA0 + u["width"]] = u["target"].to_bytes(u["width"], "little")
        log = self._refused(img, (MODE["A2"], 0, MC, 0), "st=refused_mixed")
        self.assertIn("target=1 other=0", log)

    def test_t14_not_built_refuses(self):
        img = stock_image()
        img[0x04200D88 - PA0:0x04200D90 - PA0] = bytes(8)
        log = self._refused(img, (MODE["A2"], 0, MC, 0), "st=refused_not_stock")
        self.assertIn("chk pa=04200d88", log)

    def test_unknown_tv_system_refuses(self):
        img = stock_image()
        img[inputs()[2]["tv"]["hmax27_pa"] - PA0] = 7
        self._refused(img, (MODE["A3p"], 0, MC, 0), "st=refused_tv_system")

    def test_oril_mismatch_refuses(self):
        img = stock_image()
        img[0xB8] ^= 1
        self._refused(img, (MODE["A2"], 0, MC, 0), "st=refused_oril")

    def test_pal_body(self):
        """A2, A3 and A3p are 59.94 Hz only: refused on a 50 Hz body even with "PAL B: Allow exp."; B needs it."""
        _a, _l, _t, sites = inputs()
        pal = stock_image(PAL)
        mpr = mpr_image(sites, "stock")
        for mode in ("A2", "A3", "A3p"):
            for allow in (0, 1):
                with self.subTest(mode=mode, allow=allow):
                    self._refused(pal, (MODE[mode], 0, MC, allow), "st=refused_ntsc_only")
        self._refused(pal, (MODE["B"], 0, MC, 0), "st=refused_pal_experimental_off", mpr=mpr)
        for mode in ("A2", "A3p"):                       # the writer tables hold no 50 Hz row of A2 / A3p
            self.assertFalse([u for u in inputs()[2]["units"] if u["modes"] & BIT[mode] and u["sys"] == PAL])
        s = self.sim
        s.load(pal, mpr=mpr, cfg=(MODE["B"], 0, MC, 1))
        log = s.on()
        self.assertIn("tv=50 pal=experimental", log)
        self.assertImage(s.image(), expected_image("B", PAL))
        self.assertEqual(s.peek(0x04200D88, 8), pal[0x04200D88 - PA0:0x04200D90 - PA0])   # NTSC row untouched
        s.new_run()
        s.off()
        self.assertImage(s.image(), pal)
        self.assertEqual(s.mpr_bytes(), mpr)

    def test_mode_b_needs_libmpr(self):
        _a, _l, _t, sites = inputs()
        self._refused(stock_image(), (MODE["B"], 0, MC, 0), "st=refused_mpr_ident")
        mpr = bytearray(mpr_image(sites, "stock"))
        mpr[0x7BBF14] = 0x71                         # one FULL25 site neither stock nor patched
        log = self._refused(stock_image(), (MODE["B"], 0, MC, 0), "st=refused_mpr_not_stock", mpr=bytes(mpr))
        self.assertIn("id=ok", log)
        self.assertEqual(self.sim.stats().mprotects, 0)

    # ---- libmpr identity under load-time relocation (v17 step 0 on the body: mpr=0744e000 id=bad)
    def test_mpr_identity_with_textrel_applied(self):
        """libmpr.so is linked with DT_TEXTREL: ld.so adds the load base to R_ARM_RELATIVE words of the r-x mapping.
        The identity check reads them back as (live - base) and masks R_ARM_ABS32 words, so it holds at the
        simulated mapping address, and Mode B applies and restores on the relocated mapping."""
        _a, _l, _t, sites = inputs()
        s = self.sim
        s.load(stock_image(), mpr=mpr_image(sites, "stock"), cfg=(MODE["P"], 0, 0, 0))
        self.assertNotEqual(ctypes.string_at(s.mpr, plan.LIBMPR_TEXT_LEN), mpr_image(sites, "stock")[:plan.LIBMPR_TEXT_LEN])
        log = s.on()
        self.assertIn("id=ok sites=" + "S" * len(sites), log)
        self.assertNotIn("mpr_id win=", log)
        self.assertIn("B=would_apply", log)
        s.load(stock_image(), mpr=mpr_image(sites, "stock"), cfg=(MODE["B"], 0, MC, 0))
        log = s.on()
        self.assertIn("mpr=applied", log)
        self.assertEqual(s.mpr_bytes(), mpr_image(sites, "want"))
        s.new_run()
        log = s.off()
        self.assertIn("mpr=restored", log)
        self.assertEqual(s.mpr_bytes(), mpr_image(sites, "stock"))

    def test_mpr_identity_failure_is_logged(self):
        """The step-0 failure mode, reproduced: a mapping whose relocated words do not match (here the raw file bytes,
        never relocated, at a non-zero base, which is exactly what a raw page hash expected) gives id=bad and a
        diagnostic line naming the first failing window (index, file offset, live/stock hash, first 16 bytes)."""
        _a, libmpr, _t, sites = inputs()
        s = self.sim
        s.load(stock_image(), mpr=mpr_image(sites, "stock"), cfg=(MODE["P"], 0, 0, 0), relocate=False)
        log = s.on()
        self.assertIn("id=bad sites=" + "-" * len(sites), log)
        self.assertIn(" mpr_id win=1 off=0027a000 fnv=", log)
        self.assertIn(" want=3cf9c198 b=" + libmpr[0x27A000:0x27A010].hex(), log)
        self.assertIn("B=would_refuse(mpr_ident)", log)
        # relocated, but one ordinary code byte (not a site, not a reloc word) changed: same diagnostic, window 7
        mpr = bytearray(mpr_image(sites, "stock"))
        mpr[0x7BD000] ^= 0x01
        s.load(stock_image(), mpr=bytes(mpr), cfg=(MODE["P"], 0, 0, 0))
        log = s.on()
        self.assertIn("id=bad", log)
        self.assertIn(" mpr_id win=7 off=007bd000 ", log)
        self.assertEqual(s.stats().mprotects, 0)

    # ---- rollback
    def test_readback_mismatch_rolls_back_everything(self):
        """A unit that reads back as neither stock nor target is foreign: rollback leaves it, restores the rest,
        and the mode stays held (nothing else can be applied) until a restore completes."""
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.lib.og_sim_corrupt_store(0x04200D88)       # T14 row: late in the write order
        log = s.on()
        self.assertEqual(s.lib.og_sim_corrupt_hits(), 1)
        self.assertIn("rb=MISMATCH", log)
        self.assertIn("rollback skip pa=04200d88", log)
        self.assertIn("rb=ok n=0 foreign=1", log)
        self.assertIn("st=write_err_rollback_incomplete", log)
        self.assertNotIn("guard=", log.split("rollback units")[1])
        corrupt = s.peek(0x04200D88, 4)
        want = stock_image()
        want[0x04200D88 - PA0:0x04200D8C - PA0] = corrupt
        self.assertImage(s.image(), want)
        self.assertClean(s.stats())
        # rollback order: reverse of the write order, without the foreign unit
        st = s.stores()
        n_written = (len(st) + 1) // 2
        self.assertIn((0x04200D88, 4), st[:n_written])
        self.assertEqual([pa for pa, _w in st[n_written:]],
                         [pa for pa, _w in reversed(st[:n_written]) if pa != 0x04200D88])
        # held: a later ON with another mode restores (still incomplete) and applies nothing
        s.new_run()
        s.cfg(MODE["A3p"])
        log = s.on(2)
        self.assertIn("held=A2+incomplete", log)
        self.assertIn("restore skip pa=04200d88", log)
        self.assertIn("st=held_off nothing_applied", log)
        self.assertNotIn("apply mode=A3p", log)
        self.assertImage(s.image(), want)
        # once the foreign value is gone the restore completes and the next ON applies A3p
        s.poke(0x04200D88, bytes(stock_image()[0x04200D88 - PA0:0x04200D8C - PA0]))
        s.new_run()
        log = s.on(2)
        self.assertIn("apply mode=A3p", log)
        self.assertIn(" st=ok", log)
        self.assertImage(s.image(), expected_image("A3p"))

    def test_mmap_failure_mid_write_rolls_back(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.on()
        total = s.stats().mmaps
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        verify_maps = len({u["pa"] >> 12 for u in units_of("A2", NTSC)})   # final pass: one map per page
        s.lib.og_sim_fail_mmap_at(total - verify_maps - 2 - 3)           # before the 2 flag maps: a write batch
        log = s.on()
        self.assertIn("rollback units=", log)
        self.assertIn("wr map_err", log)
        self.assertIn("st=write_err_rolled_back", log)
        self.assertImage(s.image(), stock_image())
        self.assertNotIn(" st=ok", log)

    def test_libmpr_failure_rolls_back_avcam(self):
        _a, _l, _t, sites = inputs()
        s = self.sim
        s.load(stock_image(), mpr=mpr_image(sites, "stock"), cfg=(MODE["B"], 0, MC, 0))
        s.lib.og_sim_fail_mprotect(1)
        log = s.on()
        self.assertIn("mpr=write_err_rb", log)
        self.assertIn("st=failed_rolled_back", log)
        self.assertImage(s.image(), stock_image())
        self.assertEqual(s.mpr_bytes(), mpr_image(sites, "stock"))

    # ---- restore with foreign changes
    def test_restore_skips_foreign_unit(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.on()
        u = units_of("A2", NTSC)[5]
        foreign = (u["target"] ^ 0x1).to_bytes(u["width"], "little")
        s.poke(u["pa"], foreign)
        s.new_run()
        log = s.off()
        self.assertIn(f"restore skip pa={u['pa']:08x}", log)
        self.assertIn("skipped=1", log)
        self.assertIn("held=A2", log)
        self.assertIn("restore=incomplete st=held_off", log)
        want = stock_image()
        want[u["pa"] - PA0:u["pa"] - PA0 + u["width"]] = foreign
        self.assertImage(s.image(), want)
        s.new_run()
        log = s.off()                                 # retried, still incomplete, record kept
        self.assertIn("held=A2+incomplete", log)
        self.assertIn("units restored=0", log)
        self.assertIn("restore=incomplete", log)

    def test_restore_leaves_foreign_flag(self):
        t = inputs()[2]
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.on()
        s.poke(t["guard"]["pa"], b"\x02")           # someone cleared our bit and set another one
        s.new_run()
        log = s.off()
        self.assertIn("guard=skip", log)
        self.assertEqual(s.peek(t["guard"]["pa"], 1), b"\x02")


    # ---- review fixes: held state, leftovers of other modes, menu presses, adopt of B, flags
    def test_incomplete_restore_holds_and_never_applies_on_top(self):
        """Apply B, a foreign value in one descriptor half, select A3p: restore is incomplete, A3p is not applied,
        nothing of A3p is written and B stays recorded as held."""
        _a, _l, _t, sites = inputs()
        s = self.sim
        s.load(stock_image(), mpr=mpr_image(sites, "stock"), cfg=(MODE["B"], 0, MC, 0))
        self.assertIn(" st=ok", s.on())
        s.poke(0x0433A378, b"\x34\x12")
        s.new_run()
        s.cfg(MODE["A3p"])
        log = s.on(2)
        self.assertIn("restore skip pa=0433a378", log)
        self.assertIn("restore=incomplete st=held_off nothing_applied", log)
        self.assertNotIn("apply mode=A3p", log)
        self.assertNotIn("chk segs", log)
        want = stock_image()
        want[0x0433A378 - PA0:0x0433A37A - PA0] = b"\x34\x12"
        self.assertImage(s.image(), want)                   # everything else of B restored, nothing of A3p
        self.assertEqual(s.mpr_bytes(), mpr_image(sites, "stock"))
        s.new_run()
        self.assertIn("held=B+incomplete", s.off())

    def test_leftovers_of_another_mode_refuse_fresh_apply(self):
        """B av-cam bytes left in RAM (mod state lost, libmpr not visible): A2 is refused, nothing written."""
        b_img = expected_image("B", guard=False, dfelog=False)
        log = self._refused(b_img, (MODE["A2"], 0, MC, 0), "st=refused_not_stock nothing_written")
        self.assertIn("not_stock_other_mode", log)
        self.assertNotIn("adopted", log)
        self.assertRegex(log, r"xdirty=[1-9]")
        # a single B-only byte (encoder row) refuses A3p as well
        img = stock_image()
        u = next(u for u in units_of("B", NTSC) if u["block"].startswith("enc_avc_rows"))
        img[u["pa"] - PA0:u["pa"] - PA0 + u["width"]] = u["target"].to_bytes(u["width"], "little")
        self._refused(img, (MODE["A3p"], 0, MC, 0), "xdirty=1 st=refused_not_stock")

    # ---- QEMU round-3 Mode B sites (B-A6 / B-A9 / B-A10)
    def test_mode_b_qemu_r3_units_apply_restore(self):
        _a, _l, _t, sites = inputs()
        qu = qemu_r3_units()
        self.assertEqual(sorted(u["pa"] for u in qu), [0x03777784, 0x03E08B3C, 0x03E08B4C, 0x03E4C228, 0x03E4C2C0])
        s = self.sim
        s.load(stock_image(), mpr=mpr_image(sites, "stock"), cfg=(MODE["B"], 0, MC, 0))
        log = s.on()
        self.assertIn(" st=ok", log)
        # B covers every segment but the CalcRC tbb and (v24) CalcRC 15:9 body ones: both fully stock (xsegs=2)
        self.assertIn("chk segs=40 stock=40 target=0 other=0 xsegs=2 xdirty=0", log)
        self.assertIn("final_rb=ok units=241 bytes=521", log)
        for pg in ("03777000", "03e08000", "03e4c000"):
            self.assertIn(f"wr pg={pg} ", log)
        stores = s.stores()
        for u in qu:
            self.assertIn((u["pa"], u["width"]), stores)                  # one aligned store per unit
            self.assertEqual(s.peek(u["pa"], u["width"]), u["target"].to_bytes(u["width"], "little"))
        self.assertEqual(s.peek(0x03777782, 4).hex(), "4ff45863")          # mov.w r3,#0xd80
        self.assertEqual(s.peek(0x03E08B3C, 4).hex(), "800d0009")          # 3456 x 2304
        self.assertEqual(s.peek(0x03E4C228, 2).hex(), "4002")              # 576
        s.new_run()
        log = s.off()
        self.assertIn("restore mode=B", log)
        self.assertIn("skipped=0 err=0", log)
        for u in qu:
            self.assertEqual(s.peek(u["pa"], u["width"]), u["stock"].to_bytes(u["width"], "little"))
        self.assertImage(s.image(), stock_image())

    def test_mode_b_refuses_foreign_qemu_r3_unit(self):
        """A foreign byte in any QEMU r3 unit (or in the rest of the B-A9 instruction) refuses Mode B."""
        _a, _l, _t, sites = inputs()
        mpr = mpr_image(sites, "stock")
        for pa in (0x03E08B3C, 0x03E08B4F, 0x03777782, 0x03777784, 0x03E4C228, 0x03E4C2C1):
            with self.subTest(pa=hex(pa)):
                img = stock_image()
                img[pa - PA0] ^= 0x01
                log = self._refused(img, (MODE["B"], 0, MC, 0), "st=refused_not_stock nothing_written", mpr=mpr)
                seg = next(sg for sg in inputs()[2]["segments"] if sg["pa"] <= pa < sg["pa"] + sg["len"])
                self.assertIn(f"chk pa={seg['pa']:08x} not_stock", log)
                self.assertIn("other=1", log)
        # one QEMU r3 unit already at target, everything else stock: refused as mixed, nothing written
        u = qemu_r3_units()[0]
        img = stock_image()
        img[u["pa"] - PA0:u["pa"] - PA0 + u["width"]] = u["target"].to_bytes(u["width"], "little")
        self._refused(img, (MODE["B"], 0, MC, 0), "st=refused_mixed", mpr=mpr)

    def test_other_modes_refuse_qemu_r3_leftovers(self):
        """A2 / A3 / A3p check the Mode B QEMU r3 segments as other-mode segments: a leftover refuses them."""
        for u in qemu_r3_units():
            for mode in ("A2", "A3", "A3p"):
                with self.subTest(pa=hex(u["pa"]), mode=mode):
                    img = stock_image()
                    img[u["pa"] - PA0:u["pa"] - PA0 + u["width"]] = u["target"].to_bytes(u["width"], "little")
                    seg = next(sg for sg in inputs()[2]["segments"] if sg["pa"] <= u["pa"] < sg["pa"] + sg["len"])
                    log = self._refused(img, (MODE[mode], 0, MC, 0), "xdirty=1 st=refused_not_stock nothing_written")
                    self.assertIn(f"chk pa={seg['pa']:08x} not_stock_other_mode", log)

    def test_leftovers_of_another_mode_refuse_adopt(self):
        """Apply B, lose the mod's BSS, select A2: neither adopted nor applied; libmpr leftovers refuse first."""
        _a, _l, _t, sites = inputs()
        s = self.sim
        s.load(stock_image(), mpr=mpr_image(sites, "stock"), cfg=(MODE["B"], 0, MC, 0))
        s.on()
        b_img = s.image()
        s.new_run()
        s.zero_bss()
        s.cfg(MODE["A2"])
        log = s.on()
        self.assertIn("st=refused_mpr_not_stock", log)
        self.assertEqual(s.stats().stores, 0)
        self.assertEqual(s.image(), b_img)
        # with the libmpr pages stock again (e.g. im.elf restarted), the av-cam leftovers still refuse
        s.put_mpr(mpr_image(sites, "stock"))
        s.new_run()
        s.zero_bss()
        s.cfg(MODE["A2"])
        log = s.on()
        self.assertIn("st=refused_not_stock nothing_written", log)
        self.assertNotIn("adopted", log)
        self.assertEqual(s.stats().stores, 0)
        self.assertEqual(s.image(), b_img)

    def test_menu_press_writes_nothing(self):
        """og_cfg (every press of a cycling item) only records the selection; the next ON applies it."""
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.on()
        a1 = s.image()
        for mode in ("A3", "B", "A3p"):
            s.new_run()
            s.cfg(MODE[mode])
            log = s.menu_cfg()
            self.assertIn(f"OG_CFG og_test_build rsn=2 selected={mode}", log)
            self.assertIn("held=A2 nothing_written", log)
            self.assertEqual(s.stats().open_devmem, 0)
            self.assertEqual(s.stats().stores, 0)
            self.assertEqual(s.stats().mprotects, 0)
            self.assertEqual(s.image(), a1)
        s.new_run()
        log = s.off()                                    # mod OFF: restore A2
        self.assertIn("restore mode=A2", log)
        self.assertImage(s.image(), stock_image())
        s.new_run()
        log = s.on()                                     # mod ON: A3p, directly
        self.assertNotIn("restore mode", log)
        self.assertIn("apply mode=A3p", log)
        self.assertImage(s.image(), expected_image("A3p"))

    def test_adopt_b_with_failed_libmpr_is_not_reported_applied(self):
        _a, _l, _t, sites = inputs()
        s = self.sim
        s.load(expected_image("B", guard=False, dfelog=False), mpr=mpr_image(sites, "stock"), cfg=(MODE["B"], 0, MC, 0))
        s.lib.og_sim_fail_mprotect(1)
        log = s.on()
        self.assertIn("adopted_already_applied", log)
        self.assertIn("st=adopt_mpr_failed", log)
        self.assertEqual(s.mpr_bytes(), mpr_image(sites, "stock"))
        s.new_run()                                      # mprotect allowed again
        log = s.on(2)
        self.assertNotIn("ok_unchanged", log)
        self.assertIn("restore mode=B", log)
        self.assertIn("apply mode=B", log)
        self.assertIn("mpr=applied", log)
        self.assertIn(" st=ok", log)
        self.assertEqual(s.mpr_bytes(), mpr_image(sites, "want"))
        self.assertImage(s.image(), expected_image("B"))
        s.new_run()
        self.assertIn("st=ok_unchanged", s.on(2))

    def test_final_verify_mismatch_rollback_keeps_foreign_value(self):
        """A unit changed after the write (here: just before the final-verify mapping) is not overwritten by the
        rollback; the rest goes back to stock and the mode stays held."""
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.on()
        total = s.stats().mmaps                          # the last mmap2 is the final-verify page of the last unit
        last = units_of("A2", NTSC)[-1]
        foreign = (last["target"] ^ 0x5A).to_bytes(last["width"], "little")
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.lib.og_sim_poke_at_mmap(total, last["pa"], foreign, last["width"])
        log = s.on()
        self.assertIn("final_rb=MISMATCH", log)
        self.assertIn(f"rollback skip pa={last['pa']:08x}", log)
        self.assertIn("foreign=1", log)
        self.assertIn("st=failed_rollback_incomplete", log)
        want = stock_image()
        want[last["pa"] - PA0:last["pa"] - PA0 + last["width"]] = foreign
        self.assertImage(s.image(), want)                # flags cleared, every other unit stock
        self.assertClean(s.stats())
        s.new_run()
        log = s.off()
        self.assertIn("held=A2+incomplete", log)
        self.assertIn(f"restore skip pa={last['pa']:08x}", log)

    def test_flag_clear_mapping_error_is_retried(self):
        t = inputs()[2]
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.on()
        s.new_run()
        s.lib.og_sim_fail_mmap_at(1)                     # first mapping of the restore: the DFE-log byte
        log = s.off()
        self.assertIn("dfelog=skip_err", log)
        self.assertIn("restore=incomplete", log)
        self.assertEqual(s.peek(t["dfelog"]["pa"], 1)[0] & t["dfelog"]["bits"], t["dfelog"]["bits"])
        s.new_run()
        log = s.off()                                    # the bit is still recorded as ours: cleared now
        self.assertIn("dfelog=cleared", log)
        self.assertIn(" st=off", log)
        self.assertImage(s.image(), stock_image())

    # ---- Probe (read-only step 0)
    def _probe(self, img: bytes, mpr: bytes | None = None, pal_allow: int = 0, dfe: str = "off",
               rcfit: int = RC_AUTO) -> str:
        s = self.sim
        s.load(img, mpr=mpr, cfg=(MODE["P"], 0, DFE[dfe], pal_allow, rcfit))
        mpr_before = s.mpr_bytes() if mpr is not None else None
        log = s.on()
        self.assertProbeReadOnly(img, log)
        if mpr is not None:
            self.assertEqual(s.mpr_bytes(), mpr_before)
        return log

    def assertProbeReadOnly(self, img: bytes, log: str):
        st = self.sim.stats()
        self.assertIn("st=probe_done nothing_written", log)
        self.assertEqual(st.stores, 0, log)                # no store of any kind
        self.assertEqual(st.stores_ro, 0)
        self.assertEqual(st.mmaps_rw, 0)                   # every mapping PROT_READ
        self.assertEqual(st.mmaps_ro, st.mmaps - st.mmap_refused)
        self.assertGreater(st.mmaps_ro, 0)
        self.assertEqual(st.mprotects, 0)                  # no libmpr write either
        self.assertEqual(st.open_devmem, 1)
        self.assertEqual(st.open_flags & 3, 2)             # opened exactly as the writer: O_RDWR|O_CLOEXEC
        self.assertEqual(st.open_flags & O_SYNC, 0)
        self.assertClean(st)
        self.assertImage(self.sim.image(), img)
        self.assertRegex(log, rf"probe maps={st.mmaps_ro} stores=0")

    @staticmethod
    def _verdicts(log: str) -> dict[str, str]:
        line = next(x for x in log.splitlines() if x.startswith(" probe verdict"))
        return dict(kv.split("=", 1) for kv in line.split()[2:])

    def test_probe_stock_body(self):
        _a, _l, _t, sites = inputs()
        log = self._probe(stock_image(), mpr=mpr_image(sites, "stock"))
        self.assertIn("OG_ON og_test_build rsn=1 mode=P ", log)
        self.assertIn(f"probe tbl={inputs()[2]['sha256'][:16]} rcfit=auto route=wb open_flags=00080002 prot=read "
                      "mmdbg=0 fd=ok", log)
        self.assertIn("probe oril=ok w=ea00000a,4c49524f,00000004,635c6044 b8=64696c80 bc=000bcc34", log)
        self.assertIn("probe tv=59.94 h28=0000020d h27=00000001 t14=built row5994=", log)
        self.assertIn(" guard=00 d242=00 d243=00 tbb=14", log)
        n = {m: sum(1 for sg in inputs()[2]["segments"] if sg["modes"] & BIT[m] and sg["sys"] in (0, NTSC))
             for m in BIT}
        for m in ("A3p", "A3", "A2", "B"):
            self.assertIn(f" probe {m} segs={'S' * n[m]} stock={n[m]} target=0 mixed=0 foreign=0 maperr=0", log)
        self.assertNotIn("  seg ", log)
        self.assertEqual(self._verdicts(log), {m: "would_apply" for m in ("A3p", "A3", "A2", "B")})
        self.assertEqual(self.sim.lib.og_sim_live_now(), 0)
        # the probe pages: ORIL page first, then the A3p pass, never a page outside the memrsv
        # v27: the probe checks all 12 internal modes (v21 bound: 4 modes x every segment)
        per_mode = sum(1 for v in plan.WRITER_MODES.values() for sg in inputs()[2]["segments"]
                       if sg["modes"] & v["bit"] and sg["sys"] in (0, NTSC))
        self.assertLessEqual(self.sim.stats().mmaps, 1 + 4 + per_mode)

    def test_probe_page_order(self):
        """ORIL page, TV/T14/flag pages, then the check pages of A3p, A3, A2, B in that order."""
        t = inputs()[2]
        s = self.sim
        s.load(stock_image(), cfg=(MODE["P"], 0, 0, 0))
        s.on()
        total = s.stats().mmaps
        first_c = next(sg["pa"] for sg in t["segments"] if sg["modes"] & BIT["A3p"] and sg["sys"] in (0, NTSC))
        # fail the very first mapping: only the ORIL page was asked for, nothing else is mapped
        s.load(stock_image(), cfg=(MODE["P"], 0, 0, 0))
        s.lib.og_sim_fail_mmap_at(1)
        log = s.on()
        self.assertIn("probe oril=map_err", log)
        self.assertEqual(s.stats().mmaps, 1)                 # only the ORIL page was asked for
        self.assertEqual(self._verdicts(log)["A3p"], "would_refuse(oril)")
        self.assertImage(s.image(), stock_image())
        # a foreign byte in A3p's first page shows as F in A3p's pass and as not stock for every other mode
        img = stock_image()
        img[first_c - PA0] ^= 0x10
        log = self._probe(img)
        self.assertRegex(log, r" probe A3p segs=F")
        self.assertIn(f"  seg A3p pa={first_c:08x} foreign", log)
        self.assertGreater(total, 10)

    def test_probe_verdicts_match_the_writer(self):
        """For every scenario the probe's per-mode verdict equals what og_apply then does on the same RAM."""
        _a, _l, t, sites = inputs()
        mpr_s = mpr_image(sites, "stock")
        bad_mpr = bytearray(mpr_s)
        bad_mpr[0x7BBF14] = 0x71
        one_unit = stock_image()
        u = units_of("A2", NTSC)[10]
        one_unit[u["pa"] - PA0:u["pa"] - PA0 + u["width"]] = u["target"].to_bytes(u["width"], "little")
        seg = next(sg for sg in t["segments"] if sg["modes"] & BIT["A2"] and sg["u_count"] and sg["sys"] == 0)
        one_seg = stock_image()
        for uu in t["units"][seg["u_first"]:seg["u_first"] + seg["u_count"]]:
            if uu["modes"] & BIT["A2"]:
                one_seg[uu["pa"] - PA0:uu["pa"] - PA0 + uu["width"]] = uu["target"].to_bytes(uu["width"], "little")
        foreign = stock_image()
        foreign[0x03E13010 - PA0] ^= 0x01
        t14 = stock_image()
        t14[0x04200D88 - PA0:0x04200D90 - PA0] = bytes(8)
        tv = stock_image()
        tv[t["tv"]["hmax27_pa"] - PA0] = 7
        oril = stock_image()
        oril[0xB8] ^= 1
        qr3 = stock_image()
        q = qemu_r3_units()[0]
        qr3[q["pa"] - PA0:q["pa"] - PA0 + q["width"]] = q["target"].to_bytes(q["width"], "little")
        rc_dev = stock_image()                         # the third-party dev build's 3:2 byte, nothing else
        rc_dev[RC_PA - PA0] = 0x0E
        rc_code = stock_image()                        # the tbb instruction itself changed
        rc_code[RC_PA - 2 - PA0] ^= 0x01
        scenarios = {
            "stock_no_mpr": (stock_image(), None, 0),
            "stock": (stock_image(), mpr_s, 0),
            "a2_applied": (expected_image("A2"), mpr_s, 0),
            "a3p_applied": (expected_image("A3p"), mpr_s, 0),
            "b_leftovers": (expected_image("B", guard=False, dfelog=False), mpr_s, 0),
            "one_unit_target": (one_unit, mpr_s, 0),
            "one_segment_target": (one_seg, mpr_s, 0),
            "foreign_byte": (foreign, mpr_s, 0),
            "t14_not_built": (t14, mpr_s, 0),
            "tv_unknown": (tv, mpr_s, 0),
            "oril_bad": (oril, mpr_s, 0),
            "qemu_r3_leftover": (qr3, mpr_s, 0),
            "mpr_not_stock": (stock_image(), bytes(bad_mpr), 0),
            "pal_refuse": (stock_image(PAL), mpr_s, 0),
            "pal_allow": (stock_image(PAL), mpr_s, 1),
            "rc_dev_byte": (rc_dev, mpr_s, 0),
            "rc_code_changed": (rc_code, mpr_s, 0),
            "a3p_applied_rc_stock": (expected_image("A3p", rc=False), mpr_s, 0, RC_STOCK),
            "a3p_applied_rc_auto_seen_as_stock": (expected_image("A3p"), mpr_s, 0, RC_STOCK),
            "stock_rc_stock": (stock_image(), mpr_s, 0, RC_STOCK),
            "rc_dev_byte_rc_stock": (rc_dev, mpr_s, 0, RC_STOCK),
        }
        st_map = {"refused_not_stock": "not_stock", "refused_mixed": "mixed", "refused_mpr_ident": "mpr_ident",
                  "refused_mpr_not_stock": "mpr_not_stock", "refused_oril": "oril", "refused_tv_system": "tv_system",
                  "refused_ntsc_only": "ntsc_only", "refused_pal_experimental_off": "pal_experimental_off"}
        seen = set()
        for name, (img, mpr, pal, *rc) in scenarios.items():
            rcfit = rc[0] if rc else RC_AUTO
            with self.subTest(scenario=name):
                pv = self._verdicts(self._probe(img, mpr=mpr, pal_allow=pal, rcfit=rcfit))
                for m in ("A3p", "A3", "A2", "B"):
                    s = self.sim
                    s.load(img, mpr=mpr, cfg=(MODE[m], 0, MC, pal, rcfit))
                    log = s.on()
                    if "adopted_already_applied" in log:
                        got = "would_adopt"
                    elif " st=ok" in log:
                        got = "would_apply"
                    else:
                        code = next(w for w in log.split() if w.startswith("st=refused_"))[3:]
                        got = f"would_refuse({st_map[code]})"
                    self.assertEqual(pv[m], got, f"{name} mode {m}: probe {pv[m]} writer {got}\n{log}")
                    seen.add(got)
        self.assertGreaterEqual(len(seen), 10, seen)          # the scenarios cover most verdict kinds

    def test_probe_classifies_mixed_and_target(self):
        _a, _l, t, sites = inputs()
        log = self._probe(expected_image("A2"), mpr=mpr_image(sites, "stock"))
        # A2 segments are all at target; the segments that carry no A2 unit for this TV system stay stock
        self.assertRegex(log, r" probe A2 segs=[TS]+ stock=2 target=25 mixed=0 foreign=0 maperr=0")
        self.assertEqual(self._verdicts(log)["A2"], "would_adopt")
        self.assertIn(" guard=40 d242=0f d243=00 tbb=0e", log)
        # one unit of a segment at target, the rest stock: mixed
        u = units_of("A3p", NTSC)[3]
        img = stock_image()
        img[u["pa"] - PA0:u["pa"] - PA0 + u["width"]] = u["target"].to_bytes(u["width"], "little")
        seg = next(sg for sg in t["segments"] if sg["pa"] <= u["pa"] < sg["pa"] + sg["len"])
        log = self._probe(img)
        self.assertIn(f"  seg A3p pa={seg['pa']:08x} mixed", log)

    def test_probe_never_restores_a_held_mode(self):
        _a, _l, _t, sites = inputs()
        s = self.sim
        s.load(stock_image(), mpr=mpr_image(sites, "stock"), cfg=(MODE["B"], 0, MC, 0))
        self.assertIn(" st=ok", s.on())
        held = s.image()
        mpr_held = s.mpr_bytes()
        s.new_run()
        s.cfg(MODE["P"])
        log = s.on(2)
        self.assertIn("held mode left as is (held=B; verdicts of other modes see its bytes, not_stock expected", log)
        self.assertNotIn("restore mode", log)
        self.assertProbeReadOnly(held, log)
        self.assertEqual(s.mpr_bytes(), mpr_held)
        self.assertEqual(self._verdicts(log)["B"], "would_adopt")
        s.new_run()
        log = s.off()                                    # OFF still restores B
        self.assertIn("restore mode=B", log)
        self.assertImage(s.image(), stock_image())

    # ---- DFE log 3-way
    def test_dfelog_every_start(self):
        t = inputs()[2]
        self.assertEqual((t["dfelog_every"]["pa"], t["dfelog_every"]["bits"]), (0x0404D243, 0x01))
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, DFE["every"], 0))
        log = s.on()
        self.assertIn("dfelog=every", log)
        self.assertIn("guard=00+set dfelog@243=00+set", log)
        self.assertImage(s.image(), expected_image("A2", dfelog="every"))
        self.assertEqual(s.peek(0x0404D242, 2), b"\x00\x01")
        self.assertIn((0x0404D243, 1), s.stores())
        self.assertNotIn((0x0404D242, 1), s.stores())
        s.new_run()
        log = s.off()
        self.assertIn("dfelog@243=cleared guard=cleared", log)
        self.assertImage(s.image(), stock_image())
        # bits already set by someone else are kept on OFF; other bits of the byte are never touched
        img = stock_image()
        img[0x0404D243 - PA0] = 0x0E
        s.load(img, cfg=(MODE["A2"], 0, DFE["every"], 0))
        self.assertIn("dfelog@243=0e+set", s.on())
        self.assertEqual(s.peek(0x0404D243, 1), b"\x0f")
        s.new_run()
        s.off()
        self.assertImage(s.image(), img)

    def test_dfelog_mode_change_and_off(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A3p"], 0, DFE["modechg"], 0))
        log = s.on()
        self.assertIn("dfelog=modechg", log)
        self.assertIn("dfelog=00+set", log)
        self.assertImage(s.image(), expected_image("A3p", dfelog="modechg"))
        s.new_run()
        s.off()
        s.load(stock_image(), cfg=(MODE["A3p"], 0, DFE["off"], 0))
        log = s.on()
        self.assertIn("dfelog=off", log)
        self.assertNotIn("dfelog=00", log)
        self.assertNotIn("dfelog@243", log)
        self.assertImage(s.image(), expected_image("A3p", dfelog=False))

    def test_dfelog_default_is_off_and_passive(self):
        """Menu default (cfg[2] = 0) is Off: no DFE-log byte is mapped for writing, stored or logged as set."""
        t = inputs()[2]
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, 0, 0))
        log = s.on()
        self.assertIn("dfelog=off", log)
        self.assertIn("guard=00+set final_rb=ok", log)
        self.assertNotIn("dfelog=00", log)
        self.assertNotIn("dfelog@243", log)
        self.assertImage(s.image(), expected_image("A2", dfelog=False))
        self.assertEqual(s.peek(0x0404D242, 2), b"\x00\x00")
        for pa in (t["dfelog"]["pa"], t["dfelog_every"]["pa"]):
            self.assertFalse([st for st in s.stores() if st[0] == pa])
        s.new_run()
        log = s.off()
        self.assertNotIn("dfelog", log.split("restore", 1)[-1].split("units", 1)[0])
        self.assertImage(s.image(), stock_image())

    def test_dfelog_change_of_selection_restores_the_held_byte(self):
        """Applied with Mode change, then re-applied with Every start: OFF part clears 0x6404D242 (the byte this
        mod set), the new apply sets 0x6404D243."""
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, DFE["modechg"], 0))
        s.on()
        s.new_run()
        s.cfg(MODE["A2"], 0, DFE["every"], 0)
        log = s.on(2)
        self.assertIn("restore mode=A2 mmdbg=0 dfelog=cleared", log)
        self.assertIn("dfelog@243=00+set", log)
        self.assertImage(s.image(), expected_image("A2", dfelog="every"))
        s.new_run()
        self.assertIn("dfelog@243=cleared", s.off())
        self.assertImage(s.image(), stock_image())

    # ---- v21 RC fit: CalcRC aspect switch tbb[0] (PA 0x035D6432, stock 0x14 = 16:9)
    def test_rcfit_auto_writes_and_restores_the_tbb_byte(self):
        """Auto (default): A2 writes 0x0E (3:2 case), A3 and A3p 0x33 (15:9 case), as one byte store after every
        other unit; OFF restores 0x14 first (reverse order). B has no CalcRC unit."""
        t = inputs()[2]
        rc = [u for u in t["units"] if u["cls"] == plan.CLS_RCFIT]
        # v27: the 0x0E unit is shared by A2 and the R rungs, the 0x33 unit by the whole A3 family (v21 pin: A2 /
        # A3 | A3p only); the membership of A2, A3 and A3p is what this test exercises
        by_target = {u["target"]: u["modes"] for u in rc}
        self.assertEqual(sorted(by_target), [0x0E, 0x33])
        self.assertEqual(by_target[0x0E], BIT["A2"] | BIT["R739"] | BIT["R731"] | BIT["R726"])
        self.assertTrue(by_target[0x33] & BIT["A3"] and by_target[0x33] & BIT["A3p"])
        self.assertFalse(by_target[0x33] & (BIT["A2"] | BIT["B"]))
        self.assertFalse([u for u in units_of("B", NTSC) if u["cls"] == plan.CLS_RCFIT])
        for mode in ("A2", "A3", "A3p"):
            with self.subTest(mode=mode):
                s = self.sim
                s.load(stock_image(), cfg=(MODE[mode], 0, MC, 0, RC_AUTO))
                self.assertEqual(s.peek(RC_PA, 1), b"\x14")
                log = s.on()
                self.assertIn(f"apply mode={mode} tbl=", log)
                self.assertIn(" rcfit=auto", log)
                self.assertIn(f" tbb=14->{RC_TARGET[mode]:02x}", log)
                self.assertIn(" st=ok", log)
                self.assertNotIn("icache", log)
                self.assertEqual(s.peek(RC_PA, 1), bytes([RC_TARGET[mode]]))
                self.assertEqual(s.peek(RC_PA - 8, 8).hex(), "062b05d8dfe803f0")   # cmp / bhi / tbb untouched
                self.assertEqual(s.peek(RC_PA + 1, 7).hex(), "1b0e242d333c00")     # other cases untouched
                st = s.stores()
                self.assertEqual(st.count((RC_PA, 1)), 1)
                av = [x for x in st if x[0] not in (t["guard"]["pa"], t["dfelog"]["pa"])]
                self.assertEqual(av[-1], (RC_PA, 1))                    # written last
                self.assertImage(s.image(), expected_image(mode))
                s.new_run()
                log = s.off()
                self.assertIn("skipped=0 err=0", log)
                self.assertEqual(s.stores()[2:3], [(RC_PA, 1)])           # after the 2 flag bytes: restored first
                self.assertEqual(s.peek(RC_PA, 1), b"\x14")
                self.assertImage(s.image(), stock_image())
                self.assertClean(s.stats())

    def test_rcfit_stock_option_leaves_the_byte_stock(self):
        """Stock 16:9: the v20 unit set (A2 207/406, A3 203/253, A3p 207/402), tbb[0] stays 0x14, no store there."""
        want = {"A2": (207, 406), "A3": (203, 253), "A3p": (207, 402)}
        for mode, (n, nb) in want.items():
            with self.subTest(mode=mode):
                s = self.sim
                s.load(stock_image(), cfg=(MODE[mode], 0, MC, 0, RC_STOCK))
                log = s.on()
                self.assertIn(" rcfit=stock", log)
                self.assertIn(f"final_rb=ok units={n} bytes={nb}", log)
                self.assertNotIn(" tbb=", log)
                self.assertEqual(s.peek(RC_PA, 1), b"\x14")
                self.assertNotIn((RC_PA, 1), s.stores())
                self.assertImage(s.image(), expected_image(mode, rc=False))
                s.new_run()
                log = s.off()
                self.assertIn(f"units restored={n} stock=0 skipped=0 err=0", log)
                self.assertImage(s.image(), stock_image())

    def test_rcfit_change_of_selection_restores_then_applies(self):
        """Same mode, RC fit changed: not ok_unchanged; the held set (with the byte) is restored, then the new
        selection is applied (without it), and back."""
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A3p"], 0, MC, 0, RC_AUTO))
        s.on()
        self.assertEqual(s.peek(RC_PA, 1), b"\x33")
        s.new_run()
        s.cfg(MODE["A3p"], 0, MC, 0, RC_STOCK)
        log = s.on(2)
        self.assertNotIn("ok_unchanged", log)
        self.assertIn("units restored=208 stock=0 skipped=0 err=0", log)
        self.assertIn("final_rb=ok units=207 bytes=402", log)
        self.assertImage(s.image(), expected_image("A3p", rc=False))
        s.new_run()
        self.assertIn("st=ok_unchanged", s.on(2))
        s.new_run()
        s.cfg(MODE["A3p"], 0, MC, 0, RC_AUTO)
        log = s.on(2)
        self.assertIn("units restored=207 stock=0 skipped=0 err=0", log)
        self.assertIn("final_rb=ok units=208 bytes=403", log)
        self.assertImage(s.image(), expected_image("A3p"))

    def test_rcfit_restore_uses_the_selection_of_the_apply(self):
        """Applied with Stock 16:9, then someone else writes the dev-build byte 0x0E: OFF restores the A3 units only
        and leaves that byte alone (it was never this mod's), complete, nothing held. A menu change of RC fit after
        the apply does not change what OFF restores."""
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A3"], 0, MC, 0, RC_STOCK))
        self.assertIn(" st=ok", s.on())
        s.poke(RC_PA, b"\x0e")
        s.new_run()
        s.cfg(MODE["A3"], 0, MC, 0, RC_AUTO)              # menu press only; OFF must still restore the Stock set
        log = s.off()
        self.assertIn("units restored=203 stock=0 skipped=0 err=0", log)
        self.assertIn(" st=off", log)
        self.assertNotIn("restore skip", log)
        want = stock_image()
        want[RC_PA - PA0] = 0x0E
        self.assertImage(s.image(), want)

    def test_rcfit_foreign_bytes_refuse(self):
        """Fail closed: the dev-build byte 0x0E or a changed switch byte refuses every mode (A2 Auto sees a mixed
        state, the others a foreign byte; B checks the CalcRC segment as another mode's); nothing written."""
        rc_dev = stock_image()
        rc_dev[RC_PA - PA0] = 0x0E
        self._refused(rc_dev, (MODE["A2"], 0, MC, 0, RC_AUTO), "st=refused_mixed")
        for mode in ("A3", "A3p"):
            log = self._refused(rc_dev, (MODE[mode], 0, MC, 0, RC_AUTO), "st=refused_not_stock nothing_written")
            self.assertIn("chk pa=035d642a not_stock", log)
        for mode in ("A2", "A3", "A3p"):
            self._refused(rc_dev, (MODE[mode], 0, MC, 0, RC_STOCK), "st=refused_not_stock nothing_written")
        _a, _l, _t, sites = inputs()
        log = self._refused(rc_dev, (MODE["B"], 0, MC, 0, RC_AUTO), "xdirty=1 st=refused_not_stock",
                            mpr=mpr_image(sites, "stock"))
        self.assertIn("chk pa=035d642a not_stock_other_mode", log)
        for off in (-8, -2, 1, 7):                       # cmp, tbb, another case, the pad byte
            img = stock_image()
            img[RC_PA + off - PA0] ^= 0x01
            with self.subTest(off=off):
                self._refused(img, (MODE["A3p"], 0, MC, 0, RC_AUTO), "st=refused_not_stock nothing_written")

    def test_rcfit_adopt_needs_the_same_selection(self):
        """BSS lost after an Auto apply: Stock refuses (the byte is not stock); Auto adopts (byte included)."""
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0, RC_AUTO))
        s.on()
        applied = s.image()
        s.lib.og_sim_reset(1)
        s.cfg(MODE["A2"], 0, MC, 0, RC_STOCK)
        log = s.on()
        self.assertIn("chk pa=035d642a not_stock", log)
        self.assertIn("st=refused_not_stock", log)
        self.assertEqual(s.stats().stores, 0)
        s.lib.og_sim_reset(1)
        s.cfg(MODE["A2"], 0, MC, 0, RC_AUTO)
        log = s.on()
        self.assertIn("adopted_already_applied", log)
        self.assertEqual(s.image(), applied)
        s.new_run()
        self.assertIn("units restored=208", s.off())
        self.assertEqual(s.peek(RC_PA, 1), b"\x14")

    def test_rcfit_probe_reports_the_byte(self):
        _a, _l, _t, sites = inputs()
        log = self._probe(stock_image(), mpr=mpr_image(sites, "stock"))
        self.assertIn(" guard=00 d242=00 d243=00 tbb=14", log)
        self.assertIn(" rcfit=auto route=wb", log)
        for mode, byte in (("A2", "0e"), ("A3p", "33")):
            log = self._probe(expected_image(mode), mpr=mpr_image(sites, "stock"))
            self.assertIn(f" tbb={byte}", log)
            self.assertEqual(self._verdicts(log)[mode], "would_adopt")
        log = self._probe(expected_image("A3p", rc=False), mpr=mpr_image(sites, "stock"), rcfit=RC_STOCK)
        self.assertIn(" rcfit=stock route=wb", log)
        self.assertIn(" tbb=14", log)
        self.assertEqual(self._verdicts(log)["A3p"], "would_adopt")
        s = self.sim                                      # the selection is logged on a menu press as well
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0, RC_STOCK))
        self.assertIn(" rcfit=stock held=0 nothing_written", s.menu_cfg())

@unittest.skipUnless(HAVE_INPUTS, "Kit 2 v17 header or 4.04 firmware not present")
@unittest.skipUnless(HAVE_SRC, NO_SRC)
class TestHostSimOsync(unittest.TestCase):
    """-DOG_DEVMEM_OSYNC=1: Cine422-style O_SYNC alias, refused unless mmap.debug reads 0."""

    @classmethod
    def setUpClass(cls):
        cls.sim = Sim(build_host("og_host_sim_osync.dylib", "-DOG_DEVMEM_OSYNC=1"))

    def test_osync_flags_and_mmap_debug_gate(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        log = s.on()
        self.assertIn("route=osync mmdbg=0", log)
        self.assertEqual(s.stats().open_flags & O_SYNC, O_SYNC)
        self.assertTrue(s.image() == bytes(expected_image("A2")))
        s.load(stock_image(), cfg=(MODE["A2"], 0, MC, 0))
        s.lib.og_sim_set_mmdbg(b"2\n")
        log = s.on()
        self.assertIn("st=refused_mmap_debug", log)
        self.assertEqual(s.stats().open_devmem, 0)
        self.assertTrue(s.image() == bytes(stock_image()))

    def test_osync_probe_uses_the_same_gate(self):
        s = self.sim
        s.load(stock_image(), cfg=(MODE["P"], 0, 0, 0))
        log = s.on()
        self.assertIn("route=osync open_flags=00181002 prot=read mmdbg=0 fd=ok", log)
        self.assertEqual(s.stats().open_flags & O_SYNC, O_SYNC)
        self.assertEqual(s.stats().stores, 0)
        self.assertEqual(s.stats().mmaps_rw, 0)
        s.load(stock_image(), cfg=(MODE["P"], 0, 0, 0))
        s.lib.og_sim_set_mmdbg(b"2\n")
        log = s.on()
        self.assertIn("st=probe_refused_mmap_debug nothing_written", log)
        self.assertEqual(s.stats().open_devmem, 0)
        self.assertEqual(s.stats().mmaps, 0)


# ------------------------------------------------------------------------------------------------ Unicorn (ARM build)
MOD_BASE = 0x40AB3000
STACK = 0x20000000
STOP = 0x3F000000
MPR_BASE = 0x075EF000
MAP_BASE = 0x50000000
MAPS = (
    "062c0000-074b6000 r-xp 00000000 fc:0f 26693      /usr/lib/libObj.so\n"
    "075ef000-081b9000 r-xp 00000000 fc:0f 26739      /usr/lib/libmpr.so\n"
    "081c0000-081e7000 rw-p 00bc9000 fc:0f 26739      /usr/lib/libmpr.so\n"
)


def parse_mod(blob: bytes) -> dict:
    magic, ver, _flags, _name, code_sz, _fnv, bss, on_off, off_off, nhooks = struct.unpack_from("<III32s6I", blob, 0)
    assert magic == 0x444F4D53 and ver == 2 and nhooks == 0
    code = blob[68:68 + code_sz]
    sm = blob.find(b"SMNU", 68 + code_sz)
    _m, n_items, bss_off, cfg_off = struct.unpack_from("<IBB2xI", blob, sm)
    items = []
    for i in range(n_items):
        base = sm + 12 + i * (28 + 6 * 18)
        nopts, dflt, lbl = struct.unpack_from("<BB2x24s", blob, base)
        opts = [blob[base + 28 + 18 * k: base + 28 + 18 * (k + 1)].split(b"\0", 1)[0].decode() for k in range(nopts)]
        items.append((lbl.split(b"\0", 1)[0].decode(), dflt, opts))
    return {"code": code, "bss": bss, "on": on_off, "off": off_off, "cfg": cfg_off, "bss_off": bss_off,
            "items": items, "has_reloc": blob.find(b"RLC1", 68 + code_sz) > 0}


class ArmMachine:
    def __init__(self, blob: bytes, img: bytearray, mpr: bytes | None, relocate: bool = True):
        self.m = parse_mod(blob)
        self.img = img
        self.log = b""
        self.fds: dict[int, list] = {}
        self.maps: dict[int, int] = {}       # va -> pa
        self.next_va = MAP_BASE
        self.opened: list[tuple[str, int]] = []
        self.devmem_reads = 0
        self.max_live = 0
        self.prots: list[int] = []
        self.changed_pages: set[int] = set()
        self.write_faults: list[int] = []
        mu = self.mu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        mu.mem_map(MOD_BASE, (len(self.m["code"]) + self.m["bss"] + 0x1FFF) & ~0xFFF)
        mu.mem_write(MOD_BASE, self.m["code"])
        mu.mem_map(STOP, 0x1000)
        mu.mem_map(STACK - 0x10000, 0x20000)
        self.mpr = mpr is not None
        if mpr is not None:                  # file view in, mapped with TEXTREL applied at MPR_BASE (as ld.so)
            mu.mem_map(MPR_BASE, plan.LIBMPR_TEXT_LEN)
            mu.mem_write(MPR_BASE, relocated(mpr, MPR_BASE) if relocate else mpr)
        mu.hook_add(uc.UC_HOOK_INTR, self._svc)
        mu.hook_add(uc.UC_HOOK_MEM_WRITE_PROT, self._wprot)

    def _wprot(self, _mu, _access, addr, _size, _value, _ud):
        self.write_faults.append(addr)
        return False

    def _svc(self, mu, _i, _ud):
        nr = mu.reg_read(A.UC_ARM_REG_R7)
        r = [mu.reg_read(x) for x in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R3,
                                      A.UC_ARM_REG_R4, A.UC_ARM_REG_R5)]
        ret = 0
        if nr == 5:
            path = bytes(mu.mem_read(r[0], 64)).split(b"\0", 1)[0].decode()
            self.opened.append((path, r[1]))
            fd = 3 + len(self.fds)
            data = {"/proc/self/maps": MAPS.encode() if self.mpr else b"",
                    "/sys/module/mmap/parameters/debug": b"0\n"}.get(path)
            if path in ("/dev/mem", "/tmp_bt/mods/opengate_7m3.log") or data is not None:
                self.fds[fd] = [path, data or b"", 0]
                ret = fd
            else:
                ret = -2
        elif nr == 3:
            f = self.fds[r[0]]
            if f[0] == "/dev/mem":
                self.devmem_reads += 1
                ret = -22
            else:
                chunk = f[1][f[2]:f[2] + min(r[2], 100)]
                f[2] += len(chunk)
                mu.mem_write(r[1], chunk)
                ret = len(chunk)
        elif nr == 4:
            if self.fds[r[0]][0] == "/dev/mem":
                self.devmem_reads += 1
            else:
                self.log += bytes(mu.mem_read(r[1], r[2]))
            ret = r[2]
        elif nr == 6:
            self.fds.pop(r[0], None)
        elif nr == 192:
            assert r[1] == 4096 and r[2] in (1, 3) and r[3] == 1 and self.fds[r[4]][0] == "/dev/mem"
            pa = r[5] << 12
            va = self.next_va
            self.next_va += 0x1000
            # PROT_READ maps are read-only in Unicorn too: any store into them stops the run (UC_ERR_WRITE_PROT)
            mu.mem_map(va, 0x1000, uc.UC_PROT_READ if r[2] == 1 else uc.UC_PROT_ALL)
            mu.mem_write(va, bytes(self.img[pa - PA0:pa - PA0 + 0x1000]))
            self.maps[va] = pa
            self.prots.append(r[2])
            self.max_live = max(self.max_live, len(self.maps))
            ret = va
        elif nr == 91:
            pa = self.maps.pop(r[0])
            page = bytes(mu.mem_read(r[0], 0x1000))
            if page != bytes(self.img[pa - PA0:pa - PA0 + 0x1000]):
                self.changed_pages.add(pa)
            self.img[pa - PA0:pa - PA0 + 0x1000] = page
            mu.mem_unmap(r[0], 0x1000)
        elif nr in (125, 241, 242, 0x0F0002):
            ret = 0
        else:
            raise AssertionError(f"unexpected syscall {nr:#x}")
        mu.reg_write(A.UC_ARM_REG_R0, ret & 0xFFFFFFFF)

    def run(self, entry: int, cfg, reason: int = 1) -> str:
        bss = MOD_BASE + len(self.m["code"])
        self.mu.mem_write(bss + 4, bytes(cfg))
        self.mu.reg_write(A.UC_ARM_REG_SP, STACK)
        self.mu.reg_write(A.UC_ARM_REG_LR, STOP | 1)
        self.mu.reg_write(A.UC_ARM_REG_R0, reason)
        self.log = b""
        self.mu.emu_start((MOD_BASE + (entry & ~1)) | 1, STOP, count=400_000_000)
        return self.log.decode()

    def mpr_bytes(self) -> bytes:
        """File view of the mapping (relocations taken back out)."""
        return plan.unrelocate_text(bytes(self.mu.mem_read(MPR_BASE, plan.LIBMPR_TEXT_LEN)), MPR_BASE, text_relocs())


@unittest.skipIf(uc is None, "unicorn not installed")
@unittest.skipUnless(REL_MOD.is_file(), f"missing {REL_MOD} (build it first)")
class TestArmRelease(unittest.TestCase):
    """The packaged ARM build (default: the v27 release). Modes are selected by their release menu index
    (plan.WRITER_MODES["menu"]: v27 R726 0, R731 1, R739 2, A3rL17 3, Probe 4). Internal modes that the v27 menu no
    longer exposes (A2, A3, A3p, B, ...) cannot be selected on the release build: those tests skip and the same
    behaviour is covered by TestHostSim through the identity-menu test seam."""

    def rel(self, mode: str) -> int:
        if mode == "P":
            return V27_PROBE_INDEX
        idx = plan.WRITER_MODES[mode]["menu"]
        if idx is None:
            self.skipTest(f"mode {mode} is not in the v27 release menu (internal only; covered by TestHostSim)")
        return idx

    def test_packaging(self):
        m = parse_mod(REL_MOD.read_bytes())
        self.assertEqual(m["bss_off"], 4)
        self.assertEqual(m["items"], [
            # v27 menu (docs/opengate-7m3/CAMERA_USAGE.md); the v21 list (Off | A2 | A3 | B | A3p | Probe) is gone
            ("Mode", 0, ["OpenGate R726 3:2", "R731 3:2", "R739 3:2", "A3rL17 17:10", "Probe read-only"]),
            ("Guard 0x40", 0, ["On", "Off"]),
            ("DFE log", 0, ["Off", "Every start", "Mode change"]),
            ("PAL B", 0, ["Refuse", "Allow exp."]),
            ("RC fit", 0, ["Auto", "Stock 16:9"]),
        ])
        self.assertFalse(m["has_reloc"])
        self.assertNotIn(b"og_test_build", REL_MOD.read_bytes())
        self.assertGreaterEqual(m["bss"], 256)

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 v17 header or 4.04 firmware not present")
    def test_a2_apply_restore_on_emulated_devmem(self):
        img = stock_image()
        vm = ArmMachine(REL_MOD.read_bytes(), img, None)
        log = vm.run(vm.m["on"], (self.rel("A2"), 0, MC, 0))
        self.assertIn("final_rb=ok units=208 bytes=407", log)
        self.assertIn(" tbb=14->0e", log)
        self.assertIn(" st=ok", log)
        self.assertTrue(img == expected_image("A2"), first_diff(bytes(img), bytes(expected_image("A2"))))
        self.assertEqual(vm.devmem_reads, 0)
        self.assertEqual(vm.max_live, 1)
        self.assertEqual(vm.maps, {})
        devmem_flags = [f for p, f in vm.opened if p == "/dev/mem"]
        self.assertTrue(devmem_flags and all(f & O_SYNC == 0 for f in devmem_flags))
        log = vm.run(vm.m["off"], (self.rel("A2"), 0, MC, 0), reason=0)
        self.assertIn("units restored=208 stock=0 skipped=0 err=0", log)
        self.assertTrue(img == stock_image())

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 v17 header or 4.04 firmware not present")
    def test_menu_cfg_writes_nothing_then_on_applies(self):
        img = stock_image()
        vm = ArmMachine(REL_MOD.read_bytes(), img, None)
        vm.run(vm.m["on"], (self.rel("A2"), 0, MC, 0))
        a1 = bytes(img)
        n_open = len(vm.opened)
        log = vm.run(vm.m["cfg"], (self.rel("A3p"), 0, MC, 0), reason=2)
        self.assertIn("OG_CFG rsn=2 selected=A3p", log)
        self.assertIn("held=A2 nothing_written", log)
        self.assertEqual([p for p, _f in vm.opened[n_open:]], ["/tmp_bt/mods/opengate_7m3.log"])
        self.assertEqual(bytes(img), a1)
        vm.run(vm.m["off"], (self.rel("A3p"), 0, MC, 0), reason=0)
        log = vm.run(vm.m["on"], (self.rel("A3p"), 0, MC, 0))
        self.assertIn(" st=ok", log)
        self.assertTrue(img == expected_image("A3p"))

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 v17 header or 4.04 firmware not present")
    def test_probe_read_only_pages(self):
        """Release ARM build, Probe: every /dev/mem page is mapped PROT_READ (UC_PROT_READ in Unicorn, so a store
        would stop the run), no page changes, no libmpr byte changes, verdicts logged."""
        _a, _l, _t, sites = inputs()
        for name, img0, mpr in (("stock", stock_image(), mpr_image(sites, "stock")),
                                ("a2_applied", expected_image("A2"), mpr_image(sites, "stock")),
                                ("no_libmpr", stock_image(), None)):
            with self.subTest(case=name):
                img = bytearray(img0)
                vm = ArmMachine(REL_MOD.read_bytes(), img, mpr)
                log = vm.run(vm.m["on"], (self.rel("P"), 0, 0, 0))
                self.assertIn("route=wb open_flags=00080002 prot=read mmdbg=0 fd=ok", log)
                self.assertIn("probe oril=ok", log)
                self.assertIn("st=probe_done nothing_written", log)
                self.assertEqual(vm.write_faults, [])
                self.assertTrue(vm.prots and set(vm.prots) == {1}, vm.prots)
                self.assertEqual(vm.changed_pages, set())
                self.assertTrue(img == img0)
                self.assertEqual(vm.maps, {})
                self.assertEqual(vm.max_live, 1)
                self.assertEqual(vm.devmem_reads, 0)
                devmem_flags = [f for p, f in vm.opened if p == "/dev/mem"]
                self.assertEqual(len(devmem_flags), 1)
                self.assertEqual(devmem_flags[0] & (3 | O_SYNC), 2)
                if mpr is not None:
                    self.assertEqual(vm.mpr_bytes(), mpr)
                want = {"stock": "A3p=would_apply A3=would_apply A2=would_apply B=would_apply",
                        # A2's lead word (0x03E19CEC) is not a B unit: the B transfer-list segment reads foreign
                        "a2_applied": "A3p=would_refuse(not_stock) A3=would_refuse(not_stock) A2=would_adopt "
                                      "B=would_refuse(not_stock)",
                        "no_libmpr": "A3p=would_apply A3=would_apply A2=would_apply B=would_refuse(mpr_ident)"}[name]
                self.assertIn(" probe verdict " + want, log)

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 v17 header or 4.04 firmware not present")
    def test_probe_mpr_identity_textrel_on_arm(self):
        """Release ARM build: libmpr mapped with TEXTREL applied -> id=ok, B=would_apply; the raw file bytes at the
        same base (what the pre-fix identity expected) -> id=bad with the window diagnostic, B=would_refuse."""
        _a, libmpr, _t, sites = inputs()
        vm = ArmMachine(REL_MOD.read_bytes(), stock_image(), mpr_image(sites, "stock"))
        log = vm.run(vm.m["on"], (self.rel("P"), 0, 0, 0))
        self.assertIn("id=ok sites=" + "S" * len(sites), log)
        self.assertIn("B=would_apply", log)
        vm = ArmMachine(REL_MOD.read_bytes(), stock_image(), mpr_image(sites, "stock"), relocate=False)
        log = vm.run(vm.m["on"], (self.rel("P"), 0, 0, 0))
        self.assertIn("mpr=075ef000 id=bad", log)
        self.assertIn(" mpr_id win=1 off=0027a000 fnv=", log)
        self.assertIn(" want=3cf9c198 b=" + libmpr[0x27A000:0x27A010].hex(), log)
        self.assertIn("B=would_refuse(mpr_ident)", log)

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 v17 header or 4.04 firmware not present")
    def test_dfelog_default_off_on_arm(self):
        """Release ARM build, menu default (cfg[2] = 0): Off, the DFE-log bytes stay untouched."""
        img = stock_image()
        vm = ArmMachine(REL_MOD.read_bytes(), img, None)
        log = vm.run(vm.m["on"], (self.rel("A2"), 0, 0, 0))
        self.assertIn("dfelog=off", log)
        self.assertNotIn("dfelog=00", log)
        self.assertNotIn("dfelog@243", log)
        self.assertTrue(img == expected_image("A2", dfelog=False))
        vm.run(vm.m["off"], (self.rel("A2"), 0, 0, 0), reason=0)
        self.assertTrue(img == stock_image())

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 v17 header or 4.04 firmware not present")
    def test_dfelog_every_start_on_arm(self):
        img = stock_image()
        vm = ArmMachine(REL_MOD.read_bytes(), img, None)
        log = vm.run(vm.m["on"], (self.rel("A2"), 0, DFE["every"], 0))
        self.assertIn("dfelog@243=00+set", log)
        self.assertTrue(img == expected_image("A2", dfelog="every"))
        log = vm.run(vm.m["off"], (self.rel("A2"), 0, DFE["every"], 0), reason=0)
        self.assertIn("dfelog@243=cleared", log)
        self.assertTrue(img == stock_image())

    def _apply_restore_on_arm(self, mode: str, nbytes: int, probe_after: bool = False) -> str:
        """Release ARM build: apply (every unit at target, readback ok) -> restore (every unit and byte stock)."""
        img = stock_image()
        units = units_of(mode, NTSC)
        vm = ArmMachine(REL_MOD.read_bytes(), img, None)
        log = vm.run(vm.m["on"], (self.rel(mode), 0, MC, 0))
        self.assertIn(f"final_rb=ok units={len(units)} bytes={nbytes}", log)
        self.assertNotIn("MISMATCH", log)
        self.assertIn(" st=ok", log)
        for u in units:
            self.assertEqual(bytes(img[u["pa"] - PA0:u["pa"] - PA0 + u["width"]]),
                             u["target"].to_bytes(u["width"], "little"), f"{u['pa']:#x}")
        self.assertTrue(img == expected_image(mode), first_diff(bytes(img), bytes(expected_image(mode))))
        self.assertEqual(vm.devmem_reads, 0)
        self.assertEqual(vm.max_live, 1)
        devmem_flags = [f for p, f in vm.opened if p == "/dev/mem"]
        self.assertTrue(devmem_flags and all(f & O_SYNC == 0 for f in devmem_flags))
        log = vm.run(vm.m["off"], (self.rel(mode), 0, MC, 0), reason=0)
        self.assertIn("note: restore only in stills", log)
        self.assertIn(f"units restored={len(units)} stock=0 skipped=0 err=0", log)
        self.assertIn(" st=off", log)
        for u in units:
            self.assertEqual(bytes(img[u["pa"] - PA0:u["pa"] - PA0 + u["width"]]),
                             u["stock"].to_bytes(u["width"], "little"), f"{u['pa']:#x}")
        self.assertTrue(img == stock_image(), first_diff(bytes(img), bytes(stock_image())))
        self.assertEqual(vm.maps, {})
        if probe_after:                                  # Probe on the restored RAM: all stock, nothing stored
            snap = bytes(img)
            log = vm.run(vm.m["on"], (self.rel("P"), 0, 0, 0))
            self.assertIn(" probe verdict A3p=would_apply A3=would_apply A2=would_apply B=would_refuse(mpr_ident)",
                          log)
            self.assertIn(" stores=0 st=probe_done nothing_written", log)
            self.assertEqual(vm.write_faults, [])
            self.assertEqual(bytes(img), snap)
        return log

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 header or 4.04 firmware not present")
    def test_v27_menu_modes_apply_restore_on_emulated_devmem(self):
        """v27 release: every Mode option applies byte-exact and restores (camera-verified counts in the pack
        LEEME: R726 / R731 / R739 units=209 bytes=409 tbb=14->0e; A3rL17 units=208 bytes=260 tbb=14->33)."""
        for mode, nbytes, tbb in (("R726", 409, "14->0e"), ("R731", 409, "14->0e"), ("R739", 409, "14->0e"),
                                  ("A3rL17", 260, "14->33")):
            with self.subTest(mode=mode):
                self.assertEqual(len(units_of(mode, NTSC)), 208 if mode == "A3rL17" else 209)
                img = stock_image()
                vm = ArmMachine(REL_MOD.read_bytes(), img, None)
                log = vm.run(vm.m["on"], (self.rel(mode), 0, MC, 0))
                self.assertIn(f"apply mode={mode} ", log)
                self.assertIn(f"tbl={inputs()[2]['sha256'][:16]}", log)
                self.assertIn(f" tbb={tbb}", log)
                self.assertEqual("code_units=2 icache=unverified" in log, mode == "A3rL17")
                self._apply_restore_on_arm(mode, nbytes)

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 header or 4.04 firmware not present")
    def test_a3p_apply_restore_on_emulated_devmem(self):
        """A3p (SYNTHESIS 4.1): 207 units, 402 bytes + the CalcRC byte (0x33, 15:9); lead 0x1524 600, transfer list 3680/800, T14 801/1840,
        derived byte 37; then everything stock again and a read-only Probe finds every mode stock."""
        img = stock_image()
        vm = ArmMachine(REL_MOD.read_bytes(), img, None)
        vm.run(vm.m["on"], (self.rel("A3p"), 0, MC, 0))
        rd = lambda pa, n: int.from_bytes(img[pa - PA0:pa - PA0 + n], "little")   # noqa: E731
        self.assertEqual(rd(0x03E19CEC, 4), 600)                       # 0xFC0A1524 = period 801 - 201
        self.assertEqual((rd(0x03E19CE4, 2), rd(0x03E19CE6, 2)), (3680, 800))
        self.assertEqual((rd(0x03E21204, 4), rd(0x03E21208, 4)), (801, 1840))
        self.assertEqual((rd(0x04200D88, 4), rd(0x04200D8C, 4)), (801, 1840))   # boot-built T14 row 28
        self.assertEqual(rd(0x04201B6C, 1), 37)                        # SGC0 +0x24 derived byte
        self.assertEqual(rd(RC_PA, 1), 0x33)                           # CalcRC case 0 -> the 15:9 branch
        self.assertEqual([rd(pa, 1) for pa in (0x046F13CA, 0x046F13E2, 0x046F13FA, 0x046F1412)],
                         [0xFB, 0x00, 0x24, 0x07])                     # window 251 / 1828
        vm.run(vm.m["off"], (self.rel("A3p"), 0, MC, 0), reason=0)
        self.assertTrue(img == stock_image())
        self._apply_restore_on_arm("A3p", 403, probe_after=True)

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 header or 4.04 firmware not present")
    def test_a2_lead_and_restore_on_emulated_devmem(self):
        """A2 (SYNTHESIS 4.2): A1 + 0x1524 lead 506; then everything stock again and Probe stores nothing."""
        img = stock_image()
        vm = ArmMachine(REL_MOD.read_bytes(), img, None)
        vm.run(vm.m["on"], (self.rel("A2"), 0, MC, 0))
        rd = lambda pa, n: int.from_bytes(img[pa - PA0:pa - PA0 + n], "little")   # noqa: E731
        self.assertEqual(rd(0x03E19CEC, 4), 506)                       # 0xFC0A1524 = period 707 - 201
        self.assertEqual(rd(0x03E16D8C, 4), 635)                       # 50 Hz list untouched (59.94 Hz only)
        self.assertEqual((rd(0x03E19CE4, 2), rd(0x03E19CE6, 2)), (4060, 706))
        self.assertEqual((rd(0x04200D88, 4), rd(0x04200D8C, 4)), (707, 2030))
        self.assertEqual(rd(0x04201B6C, 1), 32)
        self.assertEqual(rd(RC_PA, 1), 0x0E)                           # CalcRC case 0 -> the 3:2 branch
        vm.run(vm.m["off"], (self.rel("A2"), 0, MC, 0), reason=0)
        self.assertTrue(img == stock_image())
        self._apply_restore_on_arm("A2", 407, probe_after=True)

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 header or 4.04 firmware not present")
    def test_a3_apply_restore_on_emulated_devmem(self):
        self._apply_restore_on_arm("A3", 254)

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 header or 4.04 firmware not present")
    def test_b_writes_the_kit_v19_recorder_sites(self):
        """Kit 2 v19 test 25: XAVC size table rows 0x94F884/0x94F890 -> 3456x2304, width compare 0x7BBF12 -> #0xd80."""
        _a, _l, _t, sites = inputs()
        img = stock_image()
        vm = ArmMachine(REL_MOD.read_bytes(), img, mpr_image(sites, "stock"))
        log = vm.run(vm.m["on"], (self.rel("B"), 0, MC, 0))
        self.assertIn("mpr=applied", log)
        mpr = vm.mpr_bytes()
        self.assertEqual(mpr[0x94F884:0x94F888], bytes.fromhex("800d0009"))
        self.assertEqual(mpr[0x94F888:0x94F890], _l[0x94F888:0x94F890])          # flag and id untouched
        self.assertEqual(mpr[0x94F890:0x94F894], bytes.fromhex("800d0009"))
        self.assertEqual(mpr[0x7BBF12:0x7BBF16], bytes.fromhex("b2f5586f"))      # cmp.w r2, #0xd80
        vm.run(vm.m["off"], (self.rel("B"), 0, MC, 0), reason=0)
        self.assertEqual(vm.mpr_bytes()[0x7BBF12:0x7BBF16], _l[0x7BBF12:0x7BBF16])

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 v17 header or 4.04 firmware not present")
    def test_b_apply_restore_with_libmpr(self):
        _a, _l, _t, sites = inputs()
        img = stock_image()
        vm = ArmMachine(REL_MOD.read_bytes(), img, mpr_image(sites, "stock"))
        log = vm.run(vm.m["on"], (self.rel("B"), 0, MC, 0))
        self.assertIn("id=ok sites=" + "S" * len(sites), log)
        self.assertIn("mpr=applied", log)
        self.assertIn("code_units=3 icache=unverified", log)
        for u in qemu_r3_units():                                    # QEMU r3 sites written by the ARM build too
            self.assertEqual(bytes(img[u["pa"] - PA0:u["pa"] - PA0 + u["width"]]),
                             u["target"].to_bytes(u["width"], "little"))
        self.assertTrue(img == expected_image("B"))
        self.assertEqual(vm.mpr_bytes(), mpr_image(sites, "want"))
        log = vm.run(vm.m["off"], (self.rel("B"), 0, MC, 0), reason=0)
        self.assertIn("mpr=restored", log)
        self.assertTrue(img == stock_image())
        self.assertEqual(vm.mpr_bytes(), mpr_image(sites, "stock"))

    @unittest.skipUnless(HAVE_INPUTS, "Kit 2 header or 4.04 firmware not present")
    def test_rcfit_auto_and_stock_on_arm(self):
        """Release ARM build, v21 RC fit. Auto: A2 writes tbb[0] 0x14 -> 0x0E, A3p 0x14 -> 0x33, restore returns
        0x14. Stock 16:9 (cfg[4] = 1): the byte stays 0x14 through apply and restore. Probe logs the byte and
        stores nothing."""
        for mode in ("A2", "A3p"):
            with self.subTest(mode=mode, rc="auto"):
                img = stock_image()
                vm = ArmMachine(REL_MOD.read_bytes(), img, None)
                log = vm.run(vm.m["on"], (self.rel(mode), 0, MC, 0, RC_AUTO))
                self.assertIn(" rcfit=auto", log)
                self.assertIn(f" tbb=14->{RC_TARGET[mode]:02x}", log)
                self.assertEqual(img[RC_PA - PA0], RC_TARGET[mode])
                self.assertTrue(img == expected_image(mode))
                log = vm.run(vm.m["on"], (self.rel("P"), 0, MC, 0, RC_AUTO))      # held mode: probe only reads
                self.assertIn(f" tbb={RC_TARGET[mode]:02x}", log)
                self.assertIn(" stores=0 st=probe_done nothing_written", log)
                self.assertEqual(vm.write_faults, [])
                log = vm.run(vm.m["off"], (self.rel(mode), 0, MC, 0, RC_AUTO), reason=0)
                self.assertIn("skipped=0 err=0", log)
                self.assertEqual(img[RC_PA - PA0], 0x14)
                self.assertTrue(img == stock_image())
            with self.subTest(mode=mode, rc="stock"):
                img = stock_image()
                vm = ArmMachine(REL_MOD.read_bytes(), img, None)
                log = vm.run(vm.m["on"], (self.rel(mode), 0, MC, 0, RC_STOCK))
                self.assertIn(" rcfit=stock", log)
                self.assertIn(f"final_rb=ok units=207 bytes={406 if mode == 'A2' else 402}", log)
                self.assertEqual(img[RC_PA - PA0], 0x14)
                self.assertTrue(img == expected_image(mode, rc=False))
                log = vm.run(vm.m["off"], (self.rel(mode), 0, MC, 0, RC_STOCK), reason=0)
                self.assertIn("units restored=207 stock=0 skipped=0 err=0", log)
                self.assertEqual(img[RC_PA - PA0], 0x14)
                self.assertTrue(img == stock_image())
        img = stock_image()
        vm = ArmMachine(REL_MOD.read_bytes(), img, None)
        log = vm.run(vm.m["on"], (self.rel("P"), 0, 0, 0, RC_STOCK))
        self.assertIn(" rcfit=stock route=wb", log)
        self.assertIn(" tbb=14", log)
        self.assertEqual(vm.changed_pages, set())


if __name__ == "__main__":
    unittest.main()
