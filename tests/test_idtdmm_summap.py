"""E1600003. Original ILCE-6400 2.00 FOPD to IDT and sum-map reader.

Set PRISM_SUMMAP_UPDATER to the extracted firmware.tar_unpacked directory.
The seven-binary VM and its input pins come from E2774. All register pages
here are private Unicorn memory. There is no IDT hardware implementation.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import os
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from tests import idt_summap_fragments as fragments
from tests import test_idtdmm_d1b_seven_binary_register as d1b

UPDATER = os.environ.get("PRISM_SUMMAP_UPDATER")
WORK = 0x16796000
SUM = WORK + 0x4390
SHADE = WORK + 0x5000
RAW = 0xFE413E80
ALIAS = 0x60000000
LAYOUT = 0x643D1438
SLOTS = 0x643D19B4
PUBLISHED = 0x643D1B58
CACHE = 0x643F5054
SCRATCH = 0x62C10000
REQUEST = SCRATCH + 0x5000
IDT = 0xF3030000
AIF = 0xF3020280


def _second_plane(value: int, table: bytes) -> int:
    """Independent form of 0x63b4cfa0 on this profile's nonzero products."""
    product = (max(5, value) >> 1) * 113
    exponent = product.bit_length() - 1
    fraction = (product << (31 - exponent)) >> 23 & 255
    return (exponent << 8) + table[fraction]


class SliceTests(unittest.TestCase):
    def test_synthetic_literal_bases_and_branch(self):
        # Constructed halfwords. Two literal widths and a taken comparison.
        code = struct.pack("<8HI", 0x4031, 0x5032, 0x8071, 0xC002, 0, 7, 0, 0, 0xABCD1234)
        p = fragments.Slice(code, 0, len(code))
        p.run(0, 14)
        self.assertEqual(p.reg, {1: 7, 2: 0xABCD1234})

    def test_synthetic_indexed_stores_and_phase(self):
        # A constructed pitch times line pair, then toggle the selector.
        code = struct.pack("<6H", 0x0812, 0x1D22, 0x2232, 0x1624, 0x2656, 0x7164)
        p = fragments.Slice(code, 0, len(code), {0: 8, 1: 0x100, 3: 6, 4: 0x200, 5: 1, 6: 1})
        p.put(0x108, 0x8001, 2)
        p.run(0, len(code))
        self.assertEqual(p.stores, [(6, 0x208, 4, 6 * 0x8001), (10, 0x204, 4, 0)])
        self.assertEqual(p.reg[6], 0)

    def test_no_default_inputs_or_unknown_instructions(self):
        for op, error in ((0x1B21, KeyError), (0x0A21, KeyError), (0x5FF0, ValueError),
                          (0x0004, ValueError), (0xBFFE, ValueError), (0xC000, ValueError)):
            with self.subTest(op=op), self.assertRaises(error):
                p = fragments.Slice(struct.pack("<H", op), 0, 2)
                if op == 0x0A21:
                    p.reg[2] = 0x100
                p.run(0, 2)
        p = fragments.Slice(bytes(4), 0, 4)
        for start, end in ((0, 3), (2, 2), (-2, 0), (0, 6)):
            with self.subTest(start=start, end=end), self.assertRaisesRegex(ValueError, "invalid IDT slice"):
                p.run(start, end)


@unittest.skipUnless(UPDATER, "set PRISM_SUMMAP_UPDATER for the offline image replay")
class SummapReplay(unittest.TestCase):
    def setUp(self):
        import unicorn as uc
        from unicorn import arm_const as arm

        self.assertTrue(__debug__, "the shared VM checks firmware hashes with assertions")
        root = Path(UPDATER)
        self.image, self.blocks = fragments.read_controller(root)
        self.assertEqual(hashlib.sha256(self.image).hexdigest(), fragments.PINS["boot"]["idt_cam.bin"])
        self.segments = {}
        for slot in (10, 11, 12, 14):
            block = self.blocks[slot]
            segment = block["segments"][0]
            self.assertEqual((block["group_bits"], segment["kind"], segment["attr"]), (2, 1, 0x2000))
            start = block["offset"] + block["header_region"]
            self.segments[slot] = (start, start + segment["size"])
        self.assertEqual(self.segments, {10: (0x9540, 0x9670), 11: (0x9750, 0xAE10),
                                        12: (0xBB50, 0xCBA0), 14: (0x10040, 0x10EA0)})
        # Supply this test's input directory only. Keep the existing linker,
        # service bindings, constructors and guarded return checks intact.
        with patch.object(d1b.s2d, "_find_extracted_tar_root", return_value=root):
            helper, vm, names = d1b._build_vm()
        self.assertEqual(hashlib.sha256(helper.img[0x1000:0x810000]).hexdigest(),
                         fragments.PINS["inputs"]["avcam_code_1000_810000"])
        self.assertEqual(hashlib.sha256(helper.img).hexdigest(), fragments.PINS["boot"]["av-cam.bin"])
        self.mu, self.run_thumb, _, self.stubs, _, _ = vm
        self.imports = Counter()
        self.writes = []
        self.accesses = []
        self.shade = []
        self.checks = []
        self.pages = set()

        def external(mu, pc, *_):
            self.imports[names.get(pc & ~3, hex(pc))] += 1

        def io(mu, access, address, size, value, _):
            self.pages.add(address & ~0xFFF)
            if access == uc.UC_MEM_WRITE:
                self.writes.append((mu.reg_read(arm.UC_ARM_REG_PC), address, size, value))

        def grid(mu, access, address, size, _value, _):
            self.accesses.append((mu.reg_read(arm.UC_ARM_REG_PC), access, address, size))

        def shade(mu, _access, address, size, value, _):
            self.shade.append((mu.reg_read(arm.UC_ARM_REG_PC), address, size, value))

        def status(mu, pc, *_):
            self.checks.append((pc, mu.reg_read(arm.UC_ARM_REG_R0)))

        self.mu.hook_add(uc.UC_HOOK_CODE, external, begin=0x01F80000, end=0x01F81FFF)
        for pc in d1b.FORCED_KERNEL_RETURNS:
            self.mu.hook_add(uc.UC_HOOK_CODE, external, begin=pc, end=pc)
        for pc in (0x63B33DB8, 0x63B37ADA, 0x63BC77DE):
            self.mu.hook_add(uc.UC_HOOK_CODE, status, begin=pc, end=pc)
        rw = uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE
        self.mu.hook_add(rw, io, begin=0xF0000000, end=0xFFFFFFFF)
        self.mu.hook_add(rw, grid, begin=SUM + ALIAS - 16, end=SUM + ALIAS + 0xB47)
        self.mu.hook_add(uc.UC_HOOK_MEM_WRITE, shade, begin=SHADE + ALIAS, end=SHADE + ALIAS + 0x2CFF)

        self.mu.mem_write(0x80152000, self.image)
        self.call(0x63B41184, imports={"rt_down_read": 1, "rt_up_read": 1})
        self.assertIn((0x6377928A, IDT + 0x30, 4, 0x20152000), self.writes)
        self.call(0x63B38FD0, imports={
            "__memzero": 22, "memset": 17, "memcpy": 12, "hwtimer_read_clock_cpu": 11,
            "_raw_spin_lock": 4, "_raw_spin_unlock": 4,
        })
        self.assertEqual(self.words(0x643D16D0, 3), (0x20600, WORK, 0x25800))
        self.assertEqual(self.words(0x643D1028, 3), (0x80020500, RAW, 0x5E000))
        self.assertEqual(self.words(0x643D1340), (0x2F000,))
        self.assertEqual(self.words(0x643D1A50), (RAW + 0x2F000,))
        self.assertEqual(self.words(0x643D17D8), (WORK,))
        self.assertIn((0x63B3AA3E, IDT + 0x17C4, 4, WORK), self.writes)
        self.assertIn((0x63B3AB40, IDT + 0x17C0, 4, RAW), self.writes)
        self.assertIn((0x63B3A8C4, IDT + 0x10B0, 4, 0x167A1D80), self.writes)
        self.assertEqual(self.words(0x767A1D90), (SUM,))
        self.assertEqual(self.words(LAYOUT + 0x38), (SHADE,))
        self.assertEqual(self.words(LAYOUT + 0x3C, 5),
                         (WORK, WORK + 0x2D08, SUM, WORK + 0x4ED8, WORK + 0x4F28))
        self.assertEqual(self.selectors(), (1, 0))

    def check_names(self, stage):
        # Evaluate only the argument setup. Stop before the diagnostic calls.
        from unicorn import arm_const as arm

        for start, base_reg, ptr, fmt, label, expected in (
            (0x63B39B92, arm.UC_ARM_REG_R4, LAYOUT, 0x63F7643F, b"[IDT]: smap:", SUM),
            (0x63B31902, arm.UC_ARM_REG_R5, stage + 0x150, 0x63F751D0, b"[IDT]: summap.adrs", SUM),
            (0x63B318E4, arm.UC_ARM_REG_R4, stage + 0x114, 0x63F7517F, b"[IDT]: shade_map.adrs", SHADE),
        ):
            self.mu.reg_write(base_reg, ptr)
            self.mu.emu_start(start | 1, start + 6, count=4)
            self.assertEqual(self.mu.reg_read(arm.UC_ARM_REG_PC), start + 6)
            self.assertEqual(self.mu.reg_read(arm.UC_ARM_REG_R0), fmt)
            self.assertEqual(self.mu.reg_read(arm.UC_ARM_REG_R1), expected)
            self.assertEqual(self.mu.mem_read(fmt, len(label)), label)

    def words(self, addr, n=1):
        return struct.unpack(f"<{n}I", self.mu.mem_read(addr, 4 * n))

    def selectors(self):
        return tuple(self.mu.mem_read(a, 1)[0] for a in (0x6449A9EF, 0x6449A9F4))

    def call(self, pc, *args, expected=0, imports=None):
        self.writes.clear()
        self.shade.clear()
        result = self.run_thumb(pc | 1, *args, max_insns=1_000_000)
        self.assertEqual(result, expected, hex(pc))
        self.assertEqual(dict(self.imports), imports or {}, hex(pc))
        self.assertEqual(self.stubs, [])
        self.imports.clear()

    def prepare(self, mode, height, y):
        """Construct only caller inputs. Let the firmware select and write its banks."""
        def half(addr, *values):
            self.mu.mem_write(addr, struct.pack(f"<{len(values)}H", *values))

        def word(addr, *values):
            self.mu.mem_write(addr, struct.pack(f"<{len(values)}I", *values))

        # CC/EC result pairs, three upper/lower threshold pairs, two ratios,
        # three CC windows, eight integration windows and five histogram windows.
        cc, ec, cc_sync, ec_sync, ref = (SCRATCH + off for off in
                                        (0x3000, 0x3100, 0x3200, 0x3400, 0x3600))
        word(cc, SCRATCH + 0x3800, SCRATCH + 0x3900)
        word(ec, SCRATCH + 0x3A00, SCRATCH + 0x3B00)
        word(ref + 0x18, SCRATCH + 0x3700)
        half(cc_sync + 4, *([100, 0] * 3))
        half(cc_sync + 0x10, *([100, 0, 0, 100] * 2))
        half(cc_sync + 0x36, *([0, 0, 175, 155] * 3))
        half(ec_sync + 0x0C, *([0, 0, 175, 155] * 13))
        for pc, arg in ((0x63B300E8, cc), (0x63B30150, ec), (0x63B301B8, cc_sync),
                        (0x63B3023C, ec_sync), (0x63B2C730, ref)):
            self.call(pc, arg, expected=1)

        # Use the measured geometry option through its original setter.
        self.call(0x63DB243E, 1, expected=1)
        self.assertEqual(self.mu.mem_read(0x6449A9E1, 1), b"\x01")
        window, active = (1600, 1599) if mode == 1 else (1996, 1994)
        dw, dh = (1024, min(height, 684)) if mode == 1 else (1920, 1080)
        request = REQUEST
        self.mu.mem_write(request + 4, bytes([1, 1, 0, 1]))
        self.mu.mem_write(request + 0x11, bytes([1]))
        self.mu.mem_write(request + 0x26, bytes([2]))
        half(request + 0x34, active, height, 4, y, 2008, height + 2 * y, 640,
             426 if mode == 1 else 360, 1280, 427 if mode == 1 else 720)
        # One request selects the first half, a second selects the other.
        for index in range(mode):
            self.call(0x63B37DC8, request)
            self.assertEqual(self.words(0x643D158C), (RAW + index * 0x2F000,))

        frame = request + 0x100
        word(frame + 8, mode)
        word(frame + 0x10, 3)  # 0x63b3e374..398 supplies both X + 0xb/c enables
        half(frame + 0x14, 128, 128, 128, 128)
        half(frame + 0x1C, 2008, height + 2 * y, 4, y, 1996, height, 4, y, 1996, height)
        half(frame + 0x34, window, height, 0, 0, active, height)
        half(frame + 0x40, dw, dh, 0, 0, dw, dh, active, height)
        word(frame + 0x54, 1 if mode == 1 else 0, request + 0x300)
        half(request + 0x800, 640, 480)
        self.call(0x63B26B4C, request + 0x800, expected=1)
        self.call(0x63B267A0, request + 0xC00, expected=1)
        self.call(0x63B384EC, frame)
        self.assertEqual(self.mu.mem_read(0x643D152C + 0xA, 3), b"\x01\x01\x01")
        self.assertEqual(struct.unpack("<I4H", self.mu.mem_read(0x643D1590, 12)), (0, 1996, height, 4, y))
        w, h, nx, ny, product, shift = struct.unpack("<HHBBHH", self.mu.mem_read(0x6441262C, 10))
        self.assertEqual((w, h, nx, ny), {570: (352, 240, 5, 2), 800: (352, 240, 5, 3),
                                          1122: (384, 208, 4, 4)}[height])
        self.assertEqual((product, shift), (nx * ny, 2))
        self.assertEqual(hashlib.sha256(self.mu.mem_read(0x641E2D34, 44)).hexdigest(),
                         fragments.PINS["geometry"][str(height)])
        self.assertIn((0x63CD4FE6, 0xF3020D44, 4, (ny - 1) << 16 | (nx - 1)), self.writes)
        self.assertIn((0x63CD503A, 0xF3020D68, 4, 4 << 16 | y), self.writes)
        self.assertIn((0x63CD5058, 0xF3020D6C, 4, 1999 << 16 | (height + y - 1)), self.writes)
        self.assertIn((0x63CD5066, 0xF3020D10, 4, 1), self.writes)
        self.assertIn((0x63CD4FC6, 0xF302051C, 4, 1), self.writes)
        return request

    def exercise(self, mode, height, y, raw_width, raw_height, cols, rows):
        request = self.prepare(mode, height, y)
        bank = RAW + (mode - 1) * 0x2F000
        self.assertEqual([x for x in self.writes if x[1] in (AIF, AIF + 32, AIF + 36)], [
            (0x639AFA78, AIF + 36, 4, 2 * raw_width * raw_height),
            (0x639AFA88, AIF + 32, 4, bank),
            (0x639AFA8C, AIF, 4, 2), (0x639AFC3C, AIF, 4, 3),
        ])
        self.assertEqual(self.words(0x643D1930), (bank,))
        self.assertEqual(self.words(0x6441262C), (raw_width | raw_height << 16,))
        self.assertEqual(self.words(IDT + 0x17C8), (raw_width << 16 | raw_height,))

        # The first pair advances setup without posting a job. Then the
        # first active kick flips the slots, the second publishes slot 1.
        self.call(0x63B37978)
        self.call(0x63B392B0, request + 5)
        self.assertEqual(self.selectors(), (1, 0))
        self.assertEqual(self.words(IDT + 0x108C), (0,))
        self.assertEqual(self.words(IDT + 0x0C), (0,))
        shape = cols | (rows << 16)
        for index in (0, 1):
            self.call(0x63B37978)
            self.assertEqual(self.checks, [(0x63B33DB8, 0), (0x63B37ADA, 0)])
            self.assertEqual(self.shade, [(0x63B30434, SHADE + ALIAS + 2 * i, 2, 128)
                                          for i in range(48 * 30)])
            self.checks.clear()
            wire = 0x1679DD80 + 0x180 * index
            self.assertIn((0x63778E0A, IDT + 0x108C, 4, wire), self.writes)
            self.assertEqual(self.words(LAYOUT + 0x0C), (bank,))
            self.assertEqual(self.words(LAYOUT + 0x50), (7,))
            self.assertIn((0x63B3A4AE, IDT + 0x17C8, 4, raw_width << 16 | raw_height), self.writes)
            self.assertEqual(self.words(wire + ALIAS + 0x120, 3),
                             (bank, raw_width, raw_width | raw_height << 16))
            self.assertEqual(self.mu.mem_read(wire + ALIAS + 0x13C, 2), bytes([cols, rows]))
            self.assertEqual(self.words(wire + ALIAS + 0x14C, 6), self.words(LAYOUT + 0x38, 6))
            self.assertEqual(self.words(wire + ALIAS + 0x164), (0,))
            self.assertEqual(self.words(0x767A1D80, 5), (shape, shape, WORK, WORK + 0x2D08, SUM))
            self.assertEqual(self.words(SLOTS + (1 - index) * 0x30, 3), (SUM, shape, shape))
            self.assertEqual(self.words(PUBLISHED), (0,))
            self.call(0x63B392B0, request + 5)
            self.assertEqual(self.selectors(), (index, 1 - index))
            msa = self.words(IDT + 0x1098)[0]
            self.assertEqual(msa, 0x1679E100 + 0x80 * index)
            self.assertEqual(self.words(msa + ALIAS, 4), (mode, WORK, SUM, WORK + 0x2D08))
            self.assertEqual(self.words(IDT + 0x109C), (0x1679E280,))
            self.assertIn((0x63779248, IDT + 0x0C, 4, 2), self.writes)
            descriptor = bytes(self.mu.mem_read(wire + ALIAS, 0x16C))
            msa_record = bytes(self.mu.mem_read(msa + ALIAS, 0x68))
            self.check_slices(wire, descriptor, msa, msa_record, bank, cols, rows)
        self.check_names(0x643D09FC)
        self.compare_checks(descriptor)
        self.assertEqual(self.mu.mem_read(PUBLISHED, 32), self.mu.mem_read(SLOTS + 0x30, 32))
        self.assertEqual(self.words(PUBLISHED, 3), (SUM, shape, shape))
        self.assertEqual(self.accesses, [])
        self.assertEqual(self.pages, {0xF2804000, 0xF2805000, 0xF2806000, 0xF3020000,
                                      0xF3021000, 0xF3030000, 0xF3031000, 0xF3400000, 0xF8001000})
        return self.words(self.words(IDT + 0x108C)[0] + ALIAS + 0x158)[0]

    def check_slices(self, wire, descriptor, msa, msa_record, bank, cols, rows):
        # A conditional scalar interpretation of the *other* image. The
        # CPU-produced bytes are live-ins. No guessed DMA result is supplied.
        p = fragments.Slice(self.image, *self.segments[11])
        fragments.import_job(p, wire)
        self.assertEqual([p.get(0xEFC0 + 4 * i) for i in range(6)],
                         [0x4A030000, 0x102A0, 0x16B0000, 0x16B0000, 2, 0x40000000])
        fragments.bind(p, descriptor)
        self.assertEqual(p.reg[13], 0x102A0 + 0x13C)
        for address, low, high, mapped in ((0x49E60, 0x4A030000, 0x4A03FFFF, wire),
                                           (0x49E70, 0x4A040000, 0x4A07FFFF, bank),
                                           (0x49E80, 0x4A080000, 0x4A08FFFF, SHADE),
                                           (0x49E90, 0x4A000000, 0x4A02FFFF, WORK)):
            self.assertEqual([p.get(address + 4 * i) for i in range(4)], [1, low, high, mapped])
        self.assertEqual([p.get(0x102A0 + 0x150 + 4 * i) for i in range(5)],
                         [0x4A000000 + x - WORK for x in self.words(LAYOUT + 0x3C, 5)])

        self.assertIn((0xA816, 0x102A0 + 0x158, 4, 0x4A004390), p.stores)
        self.check_input_pairs(p, descriptor)
        self.check_row_controls(p, rows)
        self.assertEqual([p.get(0x4028C + i * 4) for i in range(7)],
                         [0x3800, 0xFAA0, 0xFCE0, 0xFFF0, 0x10410, 0x107E0, 0x107F0])
        bound = p
        for y in range(rows):
            for phase in (0, 1):
                p = fragments.Slice(self.image, *self.segments[11], bound.reg.copy(), bound.data.copy())
                fragments.row(p, y + 1, phase)
                local = 0xF980 + 0x800 * phase
                length = (2 * cols - 1) << 16
                self.assertEqual(p.get(0x40288), local)
                self.assertEqual((p.get(0x40280), p.get(0x40284)), (local - 0x180, local + 0x60))
                self.assertIn((0xAA32, p.reg[15] + 0x3C, 4, local), p.stores)
                self.assertEqual(p.get(0x48234), 0xF7C0)
                self.assertEqual(p.get(0xF7C0), 0x4A000000 + 8 * cols * y)
                self.assertEqual(p.get(0xF7D0), 0x4A002D08 + 4 * cols * y)
                self.assertEqual([p.get(0xF7E0 + 4 * i) for i in range(6)],
                                 [0x4A004390 + 2 * cols * y, 0x80000000 | local,
                                  length, length, 2, 0x40000000])
                self.assertEqual(p.get(0x48230), 1)
                self.assertIn((0xABD6, 0xF7E0, 4, 0x4A004390 + 2 * cols * y), p.stores)

        # A non-null decoy changes the uploaded word but the inferred
        # rebasing uses +0x150, replacing +0x158 with its own local alias.
        decoy = bytearray(descriptor)
        struct.pack_into("<I", decoy, 0x158, SUM + 8)
        altered = fragments.Slice(self.image, *self.segments[11])
        fragments.import_job(altered, wire)
        fragments.bind(altered, decoy)
        self.assertEqual(altered.get(0x102A0 + 0x158), 0x4A004390)
        self.assertEqual(altered.get(0x49E9C), WORK)

        # The independently addressed MSA record puts the mode at +0.
        q = fragments.Slice(self.image, *self.segments[12])
        fragments.map_extent(q, msa, msa_record)
        self.assertEqual((q.get(0x49E6C), q.get(0x49E9C)), (msa, WORK))
        self.assertEqual((q.get(0x2F80, 1), q.get(0x2F81, 1)), (cols, rows))
        self.assertEqual((q.reg[4], q.reg[5], q.reg[6], q.reg[1]),
                         (0xE800, 0x4A004390, 2 * cols * rows, 0x2320))
        # 0x2320 is file 0xbe70. Check only its endpoint stores, on the
        # high-bits == 1 path. Leave its rounding and wait semantics open.
        q.run(0xBE70, 0xBE74)
        q.run(0xBE76, 0xBEB0)
        q.run(0xBEB0, 0xBEB2)
        q.run(0xBE7C, 0xBE82)
        q.run(0xBE92, 0xBE94)
        self.assertEqual((q.get(0x2FA8), q.get(0x2FAC)), (0x4A004390, 0xE800))

        rc = fragments.Slice(self.image, *self.segments[14])
        fragments.map_rc(rc, self.words(IDT + 0x10B0)[0], bytes(self.mu.mem_read(0x767A1D80, 28)))
        self.assertEqual((rc.get(0x49E6C), rc.get(0x49E9C)), (0x167A1D80, WORK))
        self.assertEqual(rc.get(rc.reg[0] + 0x10), 0x4A004390)

    def check_row_controls(self, bound, rows):
        # Use the image's own initial words. No acknowledgement or completed
        # row is supplied. The segment after the opaque wait is a separate slice.
        p = fragments.Slice(self.image, *self.segments[11], bound.reg.copy(), bound.data.copy())
        self.assertEqual(p.get(0x102A0 + 0x14C), 0x4A080000)
        self.assertEqual((p.reg[14], p.get(0xFFE0, 2), p.get(0x107F0, 2)), (1, 1, 0))
        p.run(0xAA3A, 0xAC04)
        self.assertFalse(p.stores)
        p.run(0xA82E, 0xA83C)
        p.run(0xA840, 0xA8A4)
        self.assertEqual((p.reg[14], p.get(0xFFE0, 2)), (0, 0))
        self.assertEqual(p.get(0xF7C0), p.get(0xEFD0) + 2 * 96)
        p.stores.clear()
        p.run(0xA82E, 0xA8A4)
        self.assertEqual(p.reg[14], 0)
        # The height comparison also rejects the row after the last.
        p.put(0xFFF0, rows + 1, 2)
        p.run(0xAA42, 0xAC04)
        self.assertFalse(p.stores)

    def check_input_pairs(self, bound, descriptor):
        pitch, width, height = struct.unpack_from("<IHH", descriptor, 0x124)
        self.assertEqual(pitch, width)
        self.assertEqual(bound.get(0x102A0 + 0x120), 0x4A040000)
        length = (4 * pitch - 1) << 16
        self.assertEqual([bound.get(0xEFC0 + 4 * i) for i in range(4)],
                         [0x4A040000, 0xE800, length, length])
        self.assertEqual(bound.get(0x48234), 0xEFC0)
        self.assertIn((0xA290, 0x48230, 4, 1), bound.stores)
        self.assertEqual(bound.get(bound.reg[15] + 0x10), 2 * pitch)
        self.assertEqual(bound.get(bound.reg[15] + 0x1C), height)
        # Restrict the arithmetic to in-image pairs. Carry just the loop
        # increment and phase between slices, without running a vector program.
        p = fragments.Slice(self.image, *self.segments[11], bound.reg.copy(), bound.data.copy())
        for line in range(0, height - 2, 2):
            self.assertEqual(p.reg[11], line)
            fragments.input_pair(p)
            phase = (line // 2) & 1
            src = 0x4A040000 + 2 * pitch * (line + 2)
            self.assertEqual([p.get(0xEFC0 + 4 * i) for i in range(6)],
                             [src, 0xE800 + 0x800 * (phase ^ 1), length, length, 2, 0x40000000])
            self.assertEqual([p.reg[i] for i in (4, 5, 6, 7, 9)],
                             [0x212C, 0xE800 + 0x800 * phase, width, line, 0x24FE])
            self.assertEqual(p.stores[-2], (0xA9BA, 0x48230, 4, 1))
            p.run(0xAC04, 0xAC0A)
        self.assertEqual(p.get(0xEFC0) + 4 * pitch, 0x4A040000 + 2 * width * height)

    def test_candidate_directory_links(self):
        # Supply the known image base, without assuming the physical routing
        # of the IDT-side register or servicing any wait or transfer.
        base = self.words(IDT + 0x30)[0]
        top = fragments.Slice(self.image, 0x280, 0x5B0)
        top.reg[6] = 0
        top.put(0x48160, base)
        top.data.update(enumerate(self.image, base))
        top.run(0x37C, 0x3D4)
        offsets = (0x9480, 0x9680, 0xBA80, 0xD480, None, 0xFF80, 0x10F00)
        self.assertEqual([top.get(0x8500 + 4 * i) for i in range(7)],
                         [base + x if x else 0 for x in offsets])

        # Given the table, which header would each transfer describe?
        for source, dest, start, end in ((0, 10, 0x5FA, 0x634), (10, 11, 0x95AC, 0x95E6),
                                         (11, 14, 0x9D26, 0x9D60), (14, 12, 0x10218, 0x1024E)):
            bounds = self.segments[source] if source else (0x5B0, 0x680)
            p = fragments.Slice(self.image, *bounds, reg={15: 0x3800, 7: 0x3804, 8: 0x3804})
            for i in range(7):
                p.put(0x8500 + 4 * i, top.get(0x8500 + 4 * i))
            p.run(start, end)
            address = p.get(0x48234)
            offset = self.blocks[dest]["offset"]
            self.assertEqual([p.get(address + 4 * i) for i in range(6)],
                             [base + offset, 0x7A00, 0x1FF0000, 0x1FF0000, 2, 0x40000000])
            self.assertEqual(p.get(0x48230), 1)
            # Class B. Check the branch target and the local segment table,
            # source arithmetic and slot/group tag on either side of the wait.
            prefix = fragments.Slice(self.image, offset, offset + 0x200,
                                     reg={4: base + offset, 13: 0x7A04})
            prefix.data.update(enumerate(self.image[offset:offset + 0x200], 0x7A00))
            prefix.run(offset + 2, offset + 0x44)
            prefix.run(offset + 0x44, offset + 0x4E)
            self.assertEqual(prefix.get(0x48234), 0x7A98)
            prefix.run(offset + 0x5C, offset + 0x60)
            self.assertEqual(prefix.reg[0], base + self.segments[dest][0])
            prefix.run(offset + 0x7E, offset + 0x88)
            self.assertEqual((prefix.reg[1], prefix.get(0x4825C)), (0x2000, (dest << 16) | 2))

    def compare_checks(self, descriptor):
        # Validate copies in independent scratch. Never alter a submitted bank.
        tmp = SCRATCH + 0xD000
        reject = 0x04000000

        def check(changes, arm_result, proposed_result):
            record = bytearray(descriptor)
            for offset, fmt, value in changes:
                struct.pack_into(fmt, record, offset, value)
            self.mu.mem_write(tmp, bytes(record))
            self.call(0x63B318A8, tmp + 0x114, tmp + 0x150, expected=arm_result)
            p = fragments.Slice(self.image, *self.segments[11])
            self.assertEqual(fragments.check_fields(p, record), proposed_result, changes)

        check([], 0, 0)
        check([(0x158, "<I", SUM + 8)], 0, 0)
        for offset in (0x120, 0x14C, 0x150, 0x154, 0x158, 0x15C, 0x160):
            check([(offset, "<I", 0)], reject, reject)
        for offset, lo, hi in ((0x13C, 40, 48), (0x13D, 26, 30)):
            for value in range(256):
                expected = 0 if lo <= value <= hi else reject
                check([(offset, "<B", value)], expected, expected)
        # Keep the disagreeing upper limits visible. Both fields must agree.
        for value in range(439, 450):
            check([(0x124, "<I", value), (0x128, "<H", value)],
                  0 if value <= 448 else reject, 0 if value <= 440 else reject)

    def consume(self, control):
        """Run the actual call-site guard, optional BL and continuation boundary."""
        from unicorn import arm_const as arm

        context, state, out, sp = SCRATCH + 0xA000, SCRATCH + 0xC000, SCRATCH + 0x1000, 0x01F1BF00
        self.mu.mem_write(context + 0xAF7, bytes([113]))
        self.mu.mem_write(state + 0x2D8, struct.pack("<I", control))
        self.mu.mem_write(sp + 0x44, struct.pack("<I", out))
        self.mu.reg_write(arm.UC_ARM_REG_R0, state)
        self.mu.reg_write(arm.UC_ARM_REG_R4, context)
        self.mu.reg_write(arm.UC_ARM_REG_SP, sp)
        self.checks.clear()
        self.accesses.clear()
        self.mu.emu_start(0x63BC77DB, 0x63BC77E8, count=300_000)
        self.assertEqual(self.mu.reg_read(arm.UC_ARM_REG_PC), 0x63BC77E8)
        self.assertEqual(self.checks, [(0x63BC77DE, int(1 <= control <= 3))])
        self.assertEqual((self.stubs, dict(self.imports)), ([], {}))
        return out

    def test_preview_zero_and_numeric_fixture(self):
        from unicorn import UC_MEM_READ

        source = self.exercise(1, 800, 2, 352, 240, 44, 30)
        self.assertEqual(source, SUM)
        self.call(0x635DD834, source, expected=SUM + ALIAS)
        n = 44 * 30
        table = bytes(self.mu.mem_read(0x63F7AB7B, 256))
        pattern = [(i * 193) & 0xFFFF for i in range(n)]
        pattern[:10] = [0, 1, 4, 5, 6, 7, 8, 0x7FFF, 0x8000, 0xFFFF]
        self.assertEqual(_second_plane(0, table), 2001)
        self.assertEqual(self.mu.mem_read(source + ALIAS, 2 * n), bytes(2 * n))
        for values in ([0] * n, pattern):
            # Supply synthetic samples for the preceding upload. Let another
            # complete set/kick pair publish that slot before the reader runs.
            if any(values):
                self.assertEqual(self.words(IDT + 0x108C), (0x1679DF00,))
                self.mu.mem_write(source + ALIAS, struct.pack(f"<{n}H", *values))
                self.accesses.clear()
                self.checks.clear()
                self.call(0x63B37978)
                self.call(0x63B392B0, REQUEST + 5)
                self.assertEqual(self.checks, [(0x63B33DB8, 0), (0x63B37ADA, 0)])
                self.assertEqual(self.accesses, [])
                self.assertEqual(self.words(IDT + 0x108C), (0x1679DD80,))
                self.assertEqual(self.selectors(), (0, 1))
                self.assertEqual(self.mu.mem_read(PUBLISHED, 32), self.mu.mem_read(SLOTS, 32))
            out = self.consume(0)
            self.assertEqual(self.accesses, [(0x63BABE12, UC_MEM_READ, SUM + ALIAS + i * 2, 2)
                                             for i in range(n)])
            self.assertEqual(self.mu.mem_read(CACHE, 32), self.mu.mem_read(PUBLISHED, 32))
            self.assertEqual(struct.unpack(f"<{n}H", self.mu.mem_read(out, 2 * n)),
                             tuple(max(5, v) for v in values))
            self.assertEqual(struct.unpack(f"<{n}H", self.mu.mem_read(out + 0xB40, 2 * n)),
                             tuple(_second_plane(v, table) for v in values))

    def test_movie_publishes_but_guard_skips_reader(self):
        self.assertEqual(self.exercise(2, 1122, 6, 384, 208, 48, 26), SUM)
        before = self.mu.mem_read(CACHE, 32)
        self.consume(1)
        self.assertEqual(self.accesses, [])
        self.assertEqual(self.mu.mem_read(CACHE, 32), before)

    def test_early_preview_input(self):
        self.prepare(1, 570, 2)
        self.assertEqual(self.words(AIF + 0x20, 2), (RAW, 0x29400))


@unittest.skipUnless(UPDATER, "set PRISM_SUMMAP_UPDATER for the IDT controller image")
class CommandTable(unittest.TestCase):
    def test_candidate_command_operands(self):
        # Compare the word tables ahead of the scalar helper, independently
        # of any assumed vector arithmetic or packing in the second segment.
        image, blocks = fragments.read_controller(Path(UPDATER))
        for slot, start, end in ((11, 0x9784, 0x9C4C), (12, 0xBB84, 0xBD60)):
            payload = blocks[slot]["segments"][1]
            self.assertEqual((payload["kind"], payload["size"] % 24), (2, 0))
            keys = {image[pos + 3] & 127 for pos in range(start, end, 4)}
            self.assertEqual(keys, set(range(payload["size"] // 24)))
        # The low-byte convention predicts the three row pointers, two
        # status pointers and row index set up by the slot-11 scalar slices.
        refs = {pos: 0x40000 + image[pos] * 4 for pos in range(0x996C, 0x9BA0, 4)
                if image[pos] in (0xA0, 0xA1, 0xA2, 0xA6, 0xA8, 0xA9)}
        self.assertEqual(refs, {0x9AFC: 0x40284, 0x9B00: 0x40280, 0x9B14: 0x40288,
                                0x9B40: 0x402A0, 0x9B44: 0x402A4, 0x9B48: 0x40298})
        self.assertEqual(struct.unpack_from("<I", image, 0x9B14)[0], 0x640B07A2)
        # A different group has identical command and kind-2 regions.
        self.assertEqual(image[0x9784:0x9C4C], image[0x15C84:0x1614C])
        self.assertEqual(image[0xAE10:0xBA10], image[0x17240:0x17E40])
