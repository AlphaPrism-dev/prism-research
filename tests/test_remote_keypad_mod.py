"""Offline tests for the Remote Keypad v3 guard (mods/remote_keypad, ILCE-6400 FW 2.00 8.2.5.7, E0825).

v3 replaced v2 (E0820) in place: no remote index, heap table or ``tbh`` edit. The new
``CtrlCode2InputKey`` body posts the body input to InfraInput itself, and two 4-byte patches in
``MakeSupportedCodeList`` advertise the 13 new codes in 0x9202.

Covers:
1. The tables in ``ctrl2key3.S`` against the pinned assembled body (274 B, our code only): the
   0xD2C0-0xD2D9 byte table and the five range rows equal the stock mapping, and the 13 keypad codes
   0xD2F1-0xD2FD post the body inputs ``verify_c2k3.KP`` expects (always runs).
2. ``gen_patch3``: the ``bl adv_hook`` encoding round-trips, the allocation grows by exactly 13 slots,
   and a library with another hash is refused (always runs).
3. The assembler and linker output equals the pinned body (skipped unless ``arm-linux-gnueabi-as``
   and ``-ld`` exist).
4. Real library (skipped unless the retail ``libInfraRemote.so`` is unpacked under
   ``firmware/extracted_a6400/`` or named by ``BIONZ_LIBINFRAREMOTE``): the generated header has the
   pinned hash, and Unicorn runs Sony's ``CtrlCode2InputKey`` and the v3 body for the 65,523 other
   codes x 6 values (identical results, no calls), the 13 keypad codes x 256 values (only the expected
   InfraInput messages, r4-r11 and sp kept) and ``adv_hook``; a mutated body fails.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT

MOD_DIR = PROJECT_ROOT / "mods/remote_keypad"
LIB_PATH = Path(os.environ.get("BIONZ_LIBINFRAREMOTE") or (
    PROJECT_ROOT
    / "firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libInfraRemote.so"
))
LIB_SHA = "5e4685fb86497a25eaa13e4427a81a1de6c2bd4c5c3088c33166db641ff1662b"
# as -mcpu=cortex-a5 -mthumb ctrl2key3.S; ld -Ttext=0xb520 (PLT defsyms); objcopy -O binary -j .text;
# minus the 2-byte filler (GNU binutils 2.46, E0825). 272 B of code and tables + 2 B of section padding.
C2K_NEW = bytes.fromhex(
    "80b2a0f55242f13a0c2a16d912f13103192b02d82ca2d05c70470ff2c20232f8043b43b18342fad112f8020c0029c8bf"
    "12f8010c704700207047f8b52ea333f81240012501260b2a09d344f08054182500290ed001dc6d4249420e4601e00129"
    "07d12f4600f007f8002700f004f8013ef7d10020f8bd01b56946104810220123fdf730ed58b9009900220c604a608f60"
    "ca600b4b41f8043c0948fdf784ed01bd10b500eb0204fdf722ed4df2f1220d2324f8022b0132013bfad110bd00002000"
    "7a0071846a01000d0e0102000000140500202021222324252728000000000029075008091050030400d206070dd20f10"
    "1ed20a0b0000ab0195706600f801ac01f701030030001500af01f9011600170000bf"
)
C2K_NEW_SHA = "2f6d9e3671ecdae0aff6216b0210f9510a3282e3f62659b38b3624f6dd8714c9"
KP3_PATCH_H_SHA = "defa0d665b0b4ce4d8e0bcf341b7aa3d5da64de9689cbd3404431e3d974de9ee"
ADV_AT = 0xB5C2
# The stock CtrlCode2InputKey mapping (also what v2 kept): 0xD2C0 + i -> index, and range rows.
STOCK_BYTETAB = bytes([0x00, 0x0D, 0x0E, 0x01, 0x02, 0x00, 0x00, 0x00, 0x14, 0x05, 0x00, 0x20, 0x20,
                       0x21, 0x22, 0x23, 0x24, 0x25, 0x27, 0x28, 0x00, 0x00, 0x00, 0x00, 0x00, 0x29])
STOCK_ROWS = [(0x5007, 0x08, 0x09), (0x5010, 0x03, 0x04), (0xD200, 0x06, 0x07), (0xD20D, 0x0F, 0x10),
              (0xD21E, 0x0A, 0x0B)]
KEY_REMOTE_FORMAT = 0x2E
NEW_CODES = {0xD2F1: "MENU", 0xD2F2: "Fn", 0xD2F3: "C1", 0xD2F4: "C2", 0xD2F5: "Enter", 0xD2F6: "Play",
             0xD2F7: "Up", 0xD2F8: "Down", 0xD2F9: "Left", 0xD2FA: "Right", 0xD2FB: "DISP",
             0xD2FC: "control wheel", 0xD2FD: "control dial"}
HWORD_RE = re.compile(r"^\s*\.hword\s+0x([0-9A-Fa-f]+)\s*@\s*D2([0-9A-F]{2})\b", re.M)
ROW_RE = re.compile(r"\.hword\s+0x([0-9A-Fa-f]+);\s*\.byte\s+0x([0-9A-Fa-f]+),\s*0x([0-9A-Fa-f]+)")
BYTES_RE = re.compile(r"^\s*\.byte\s+(0x[0-9A-Fa-f]{2}(?:\s*,\s*0x[0-9A-Fa-f]{2})*)", re.M)


def _load(name):
    spec = importlib.util.spec_from_file_location(f"remote_keypad_{name}", MOD_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _source():
    return (MOD_DIR / "ctrl2key3.S").read_text()


def source_phys():
    """{code: body input} from the `phys:` table of ctrl2key3.S."""
    return {0xD200 + int(lo, 16): int(v, 16) for v, lo in HWORD_RE.findall(_source())}


def source_bytetab():
    text = _source().split("bytetab:", 1)[1].split("stock:", 1)[0]
    return bytes(int(x, 16) for line in BYTES_RE.findall(text) for x in line.split(","))


def body_tables(body):
    """Decode the three tables at the end of the body: bytetab, range rows (to the 0 code), phys."""
    nkp = len(NEW_CODES)
    phys_at = len(body) - 2 - 2 * nkp                      # 2 B of section padding after `end`
    rows_at = phys_at - 4 * len(STOCK_ROWS) - 2
    tab_at = rows_at - len(STOCK_BYTETAB)
    phys = [int.from_bytes(body[phys_at + 2 * i:phys_at + 2 * i + 2], "little") for i in range(nkp)]
    rows = [(int.from_bytes(body[rows_at + 4 * i:rows_at + 4 * i + 2], "little"),
             body[rows_at + 4 * i + 2], body[rows_at + 4 * i + 3]) for i in range(len(STOCK_ROWS))]
    terminator = body[rows_at + 4 * len(STOCK_ROWS):phys_at]
    return body[tab_at:rows_at], rows, terminator, phys


class TableTests(unittest.TestCase):
    def test_pinned_body_hash_and_size(self):
        self.assertEqual(hashlib.sha256(C2K_NEW).hexdigest(), C2K_NEW_SHA)
        gen = _load("gen_patch3")
        self.assertEqual(len(C2K_NEW), gen.C2K_SIZE)  # exactly fills the stock body, nothing of Sony's left
        self.assertEqual(C2K_NEW[ADV_AT - gen.C2K_AT:ADV_AT - gen.C2K_AT + 2], bytes.fromhex("10b5"))  # push {r4, lr}

    def test_stock_mapping_kept_in_source_and_body(self):
        tab, rows, terminator, _ = body_tables(C2K_NEW)
        self.assertEqual(source_bytetab(), STOCK_BYTETAB)
        self.assertEqual(tab, STOCK_BYTETAB)
        self.assertEqual([tuple(int(x, 16) for x in r) for r in ROW_RE.findall(_source())], STOCK_ROWS)
        self.assertEqual(rows, STOCK_ROWS)
        self.assertEqual(terminator, b"\x00\x00")
        self.assertNotIn(KEY_REMOTE_FORMAT, STOCK_BYTETAB)

    def test_keypad_codes_post_the_expected_body_inputs(self):
        verify = _load("verify_c2k3")
        _, _, _, phys = body_tables(C2K_NEW)
        self.assertEqual(set(verify.KP), set(NEW_CODES))
        self.assertEqual(source_phys(), {c: v & 0xFFFF for c, v in verify.KP.items()})
        self.assertEqual(phys, [verify.KP[c] & 0xFFFF for c in sorted(verify.KP)])
        wheels = {c for c, v in verify.KP.items() if v >> 28 == 1}
        self.assertEqual(wheels, {0xD2FC, 0xD2FD})  # the last two codes, signed detents
        self.assertEqual(verify.KP[0xD2FC], 0x10000016)  # traced physical control wheel (E0825)
        self.assertEqual(verify.KP[0xD2F4], 0x1F8)  # C2 / Delete (was unmapped in v2)
        self.assertEqual(verify.expected_posts(0xD2FC, -2), [(0x10000016, 0, -24, 0), (0x10000016, 0, 0, 0)] * 2)
        self.assertEqual(verify.expected_posts(0xD2F1, 2), [])  # value 2 does nothing (libgphoto2 2, 1)
        self.assertEqual(verify.expected_posts(0xD2F1, 1), [(0x1AB, 0, 1, 0), (0x1AB, 0, 0, 0)])


class GenPatchTests(unittest.TestCase):
    def test_bl_adv_hook_round_trips(self):
        gen = _load("gen_patch3")
        insn = gen.thumb_bl(gen.HOOK_AT, ADV_AT)
        self.assertEqual(insn, bytes.fromhex("fef799f9"))
        self.assertEqual(gen.bl_target(gen.HOOK_AT, insn), ADV_AT)
        for dst in (0x9010, 0xb522, 0xd290, 0x1fffe):
            self.assertEqual(gen.bl_target(gen.HOOK_AT, gen.thumb_bl(gen.HOOK_AT, dst)), dst)

    def test_allocation_grows_by_the_keypad_count(self):
        gen = _load("gen_patch3")
        self.assertEqual(gen.NKP, len(NEW_CODES))
        self.assertEqual(gen.ALLOC_STOCK[:2], gen.ALLOC_NEW[:2])
        self.assertEqual(gen.ALLOC_STOCK[2] + gen.NKP, gen.ALLOC_NEW[2])
        self.assertEqual(gen.ALLOC_NEW, bytes.fromhex("0bf10e0a"))  # add.w sl, fp, #14

    def test_other_library_refused(self):
        gen = _load("gen_patch3")
        with self.assertRaises(AssertionError):
            gen.check_inputs(bytes(0x10000), C2K_NEW, ADV_AT)


@unittest.skipUnless(all(shutil.which(f"arm-linux-gnueabi-{t}") for t in ("as", "ld", "objcopy")),
                     "arm-linux-gnueabi binutils not installed")
class AssemblerTests(unittest.TestCase):
    def test_assembled_body_equals_pinned(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj, elf, raw = Path(tmp) / "c2k3.o", Path(tmp) / "c2k3.elf", Path(tmp) / "c2k3.raw"
            subprocess.run(["arm-linux-gnueabi-as", "-mcpu=cortex-a5", "-mthumb",
                            str(MOD_DIR / "ctrl2key3.S"), "-o", str(obj)], check=True)
            subprocess.run(["arm-linux-gnueabi-ld", "-Ttext=0xb520", "--defsym=osal_valloc_msg_wait=0x9004",
                            "--defsym=osal_snd_msg=0x90c8", "--defsym=memcpy=0x9010", "-e", "ctrl2key",
                            str(obj), "-o", str(elf)], check=True)
            subprocess.run(["arm-linux-gnueabi-objcopy", "-O", "binary", "-j", ".text",
                            str(elf), str(raw)], check=True)
            self.assertEqual(raw.read_bytes()[2:], C2K_NEW)


@unittest.skipUnless(LIB_PATH.is_file(), "retail libInfraRemote.so not unpacked")
class RealLibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = LIB_PATH.read_bytes()
        if hashlib.sha256(cls.lib).hexdigest() != LIB_SHA:
            raise unittest.SkipTest("libInfraRemote.so is not the ILCE-6400 2.00 (8.2.5.7) build")

    def test_header_matches_pinned_build(self):
        header = _load("gen_patch3").render_header(self.lib, C2K_NEW, ADV_AT)
        self.assertEqual(hashlib.sha256(header.encode()).hexdigest(), KP3_PATCH_H_SHA)

    def test_unicorn_every_other_code_and_value(self):
        verify = _load("verify_c2k3")
        nonzero, diffs = verify.compare_stock(self.lib, C2K_NEW)
        self.assertEqual(nonzero, 21 * len(verify.VALUES))
        self.assertEqual(diffs, [])

    def test_unicorn_keypad_codes_every_value(self):
        self.assertEqual(_load("verify_c2k3").check_keypad(self.lib, C2K_NEW), [])

    def test_unicorn_adv_hook_appends_the_codes(self):
        out, ok = _load("verify_c2k3").check_adv(self.lib, C2K_NEW, ADV_AT)
        self.assertTrue(ok)
        self.assertEqual(out[5:18], tuple(range(0xD2F1, 0xD2FE)))

    def test_mutated_body_fails(self):
        verify = _load("verify_c2k3")
        tab_at = len(C2K_NEW) - 2 - 2 * len(NEW_CODES) - 4 * len(STOCK_ROWS) - 2 - len(STOCK_BYTETAB)
        bad = bytearray(C2K_NEW)
        bad[tab_at + 1] ^= 0x01  # S1 0xD2C1 index 0x0D -> 0x0C
        _, diffs = verify.compare_stock(self.lib, bytes(bad))
        self.assertTrue(diffs)
        self.assertEqual({d[0] for d in diffs}, {0xD2C1})
        wheel = bytearray(C2K_NEW)
        wheel[len(C2K_NEW) - 2 - 4] ^= 0x01  # D2FC 0x16 -> 0x17
        self.assertTrue(verify.check_keypad(self.lib, bytes(wheel)))


if __name__ == "__main__":
    unittest.main()
