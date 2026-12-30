"""E1600029. Check the IDT scalar dispatch hypothesis against stock ARM uploads."""

from __future__ import annotations

import struct
import unittest
from copy import deepcopy
from pathlib import Path

from tests import test_idtdmm_summap as arm
from tests import test_idtdmm_summap_traces as traces
from tests.idt_summap_dispatch import Control, command_tables
from tests.idt_summap_fragments import read_controller

JOB = 0x102A0
BANK = 0x1679DD80


class ControlTests(unittest.TestCase):
    def test_bounds_and_unknowns(self):
        for ins, error in (
            (0x0004, ValueError),
            (0x0009, ValueError),
            (0x000A, ValueError),
            (0x00B1, KeyError),
            (0xC000, ValueError),
            (0xBFFE, ValueError),
            (0x3012, ValueError),
            (0xFFFF, ValueError),
        ):
            with self.subTest(ins=ins), self.assertRaises(error):
                p = Control(struct.pack("<HH", ins, 0), 0, 4)
                p.reg[2] = 0x80000000
                if ins == 0x3012:
                    p.reg[1] = 0
                p.walk(0, 2, budget=8)

    def test_nested_link_and_return(self):
        # Constructed local program. A call saves its link across another call.
        code = struct.pack("<8H", 0x00B1, 0x0004, 0x00DF, 0x00B2, 0x00CF, 3, 0x9070, 3)
        p = Control(code, 0, len(code), {1: 0x2004, 2: 0x200C, 15: 0x3800})
        self.assertEqual(p.walk(0, 2), 2)
        self.assertEqual((p.reg[0], p.reg[15], p.reg[16]), (7, 0x3800, 0x2002))
        p.reg[1] = 0x2010
        with self.assertRaisesRegex(ValueError, "outside"):
            p.walk(0, 2)


@unittest.skipUnless(arm.UPDATER, "set PRISM_SUMMAP_UPDATER for stock IDT and ARM")
class SummapDispatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image, cls.blocks = read_controller(Path(arm.UPDATER))

    def test_command_boundaries(self):
        tables = list(command_tables(self.image, self.blocks))
        self.assertEqual(len(tables), 17)
        self.assertEqual(sum(len(t.words) for t in tables), 2058)
        self.assertEqual(sum(len(t.entries) for t in tables), 43)
        self.assertEqual(sum(len(t.references) for t in tables), 54)
        self.assertEqual(sum(t.keys for t in tables), 1238)
        for t in tables:
            self.assertEqual(set(t.references), set(t.entries), t.slot)
        # Compare all four low-seven-bit fields and the entire high byte.
        matches = [
            sum({(word >> shift) & mask for word in t.words} == set(range(t.keys)) for t in tables)
            for shift, mask in ((0, 127), (8, 127), (16, 127), (24, 127), (24, 255))
        ]
        self.assertEqual(matches, [0, 0, 0, 17, 4])
        for slot, base in ((11, 0x2000), (53, 0x4000)):
            table = next(t for t in tables if t.slot == slot)
            self.assertEqual([x - base for x in table.entries], [0x34, 0x12C, 0x1B4, 0x21C, 0x450])

    def test_second_segment_organization(self):
        # Test all equally wide partitions of 24 bytes per key. A split
        # is interesting if both common terminal keys agree across slots.
        programs = {}
        for t in command_tables(self.image, self.blocks):
            block = self.blocks[t.slot]
            start = block["offset"] + block["header_region"] + block["segments"][-1]["start"]
            programs[t.slot] = self.image[start : start + 24 * t.keys]
        self.assertEqual(len(set(programs.values())), 13)

        def entry(program, width, key):
            stride = len(program) // 24 * width
            return tuple(
                program[offset + key * width : offset + (key + 1) * width]
                for offset in range(0, len(program), stride)
            )

        counts = {
            w: tuple(len({entry(prog, w, k) for prog in programs.values()}) for k in (0, 1))
            for w in range(1, 25)
            if 24 % w == 0
        }
        self.assertEqual([w for w, pair in counts.items() if pair == (1, 1)], [8])
        self.assertEqual(counts[24], (6, 11))
        self.assertEqual(len({entry(prog, 8, 2) for prog in programs.values()}), 10)
        key = self.image[0x9B14 + 3] & 127
        self.assertEqual(key, 100)
        candidate = entry(programs[11], 8, key)
        matches = [
            (s, i)
            for s, prog in programs.items()
            for i in range(len(prog) // 24)
            if entry(prog, 8, i) == candidate
        ]
        self.assertEqual(matches, [(11, 100), (53, 100)])

    def test_slot_10_before_and_after_wait(self):
        offset = self.blocks[11]["offset"]
        for selector in range(256):
            p = Control(self.image, 0x9540, 0x9670)
            p.put(0x50080, selector)
            p.walk(p.lo, 0x959C)
            self.assertEqual(p.get(0x48180), {1: 15, 2: 2}.get(selector & 15, 0))
            self.assertEqual((p.get(0x50080), p.get(0x48208)), (0, 1 << 29))
            # The next slice is conditional on resumption. No event is supplied.
            p.put(0x8504, 0x20152000 + offset)
            p.walk(0x95A0, 0x95EC)
            d = p.get(0x48234)
            self.assertEqual(
                (p.get(d), p.get(d + 4), p.get(0x48208)), (0x20152000 + offset, 0x7A00, 1 << 16)
            )

    def start_job(self, bank, record, *, rejected=False):
        # Distinct register sentinels for the stack saves on entry.
        p = Control(self.image, 0x9750, 0xAE10, {i: 0xA000 + i for i in range(8, 15)})
        p.put(0x5008C, bank)
        p.walk(p.lo, 0x9CD0)
        self.assertEqual(p.get(0x49E6C), bank)
        self.assertEqual((p.get(0xEFC4), p.get(0xEFC8), len(record)), (JOB, 0x16B0000, 0x16C))
        p.data.update(enumerate(record, JOB))
        dest = p.walk(0x9CD4, 0x9D1C, 0xA7CC)
        if rejected:
            self.assertEqual((dest, p.get(0x50088)), (0x9D1C, 1))
            self.assertNotIn(0x402A4, p.data)
            return p
        self.assertEqual(dest, 0xA7CC)
        self.assertEqual((p.reg[4], p.reg[0]), (0x2034, 0x24FC))
        self.assertEqual(p.walk(dest, 0x9C4C), 0x9C4C)
        cols, rows = record[0x13C:0x13E]
        self.assertEqual((p.get(0x40160), p.get(0x40174)), (cols, rows))
        # Two independent clear loops. One extra word at W=48 would touch
        # the next region (0xfce0 and 0xffe0 respectively).
        for pc, start, factor in ((0xA106, 0xFAA0, 3), (0xA0E4, 0xFCE0, 4)):
            self.assertEqual(
                [(a, n, v) for site, a, n, v in p.stores if site == pc],
                [(start + 4 * i, 4, 0) for i in range(factor * cols)],
            )
        return p

    def first_pair(self, p, selector=0):
        # New slices after the opaque operation and waits. Keep only the
        # saved registers and declared inputs, with no supplied vector result.
        for reg in range(8):
            p.reg.pop(reg, None)
        p.walk(0xA7CE, 0xA83C)
        p.walk(0xA840, 0xA8AC)
        p.walk(0xA8B0, 0xA9C4)
        for site, entry in ((0xA9C4, 0x212C), (0xA9CE, 0x21B4)):
            if site == 0xA9CE:
                p.walk(0xA9C6, site)
            self.assertEqual((p.reg[5], p.reg[7]), (0xE800, 0))
            call = deepcopy(p)
            call.walk(site, 0x9C62)
            self.assertEqual(call.reg[0], entry)
        p.put(0x50080, selector)
        stop = p.walk(0xA9D0, 0xA9E4, 0xAA38, 0xAA3A)
        if stop == 0xAA38:
            call = deepcopy(p)
            call.walk(stop, 0x9C62)
            self.assertEqual(
                (call.reg[0], p.get(0x40288), p.get(p.reg[15] + 0x3C)), (0x221C, 0xF980, 0xF980)
            )
        return stop

    def test_arm_clears_flag_and_copies_limit(self):
        import unicorn as uc
        from unicorn.arm_const import UC_ARM_REG_PC

        for mode, height, y in ((1, 800, 2), (2, 1122, 6)):
            vm = arm.SummapReplay()
            vm.setUp()
            request = vm.prepare(mode, height, y)
            vm.call(0x63B37978)
            vm.call(0x63B392B0, request + 5)
            vm.call(0x63DB2100, 0, expected=0x1000000)
            writes = []

            def observe(cpu, _op, address, size, val, _data, writes=writes):
                writes.append((cpu.reg_read(UC_ARM_REG_PC), address, size, val))

            for i in (0, 1):
                tail = 0x643D0890 + i * 0x16C + 0x168
                vm.mu.mem_write(tail, struct.pack("<BBH", 1, 0x5A, 0x8000 + i))
                vm.mu.hook_add(uc.UC_HOOK_MEM_WRITE, observe, begin=tail, end=tail + 3)
                vm.call(0x63B37978)
                self.assertEqual(vm.checks, [(0x63B33DB8, 0), (0x63B37ADA, 0)])
                vm.checks.clear()
                self.assertEqual(writes, [(0x63DB2104, tail, 1, 0)])
                writes.clear()
                bank = BANK + i * 0x180
                self.assertEqual(vm.words(arm.IDT + 0x108C), (bank,))
                job = bytes(vm.mu.mem_read(bank + arm.ALIAS, 0x16C))
                self.assertEqual(struct.unpack_from("<BBH", job, 0x168), (0, 0x5A, 0x8000 + i))
                self.assertEqual(self.first_pair(self.start_job(bank, job)), 0xAA38)
                self.check_limits(bank, job)
                vm.call(0x63B392B0, request + 5)
            self.check_line_gates(vm, bank, job)
            del vm

    def check_line_gates(self, vm, bank, job):
        from unicorn import arm_const as a

        # A second read of the selector with low nibble 1 takes the
        # alternate exit. Supply its status as a separate ARM diagnostic
        # input, with sentinels in the other two register words.
        abort = self.start_job(bank, job)
        self.assertEqual(self.first_pair(abort, 0x51), 0xA9E4)
        abort.walk(0xA9E8, 0x9D1C)
        for status in (abort.get(0x50094), 0xAB):
            vm.mu.mem_write(arm.IDT + 0x1090, struct.pack("<II", 0x1234BB57, status))
            vm.mu.mem_write(arm.IDT + 0x220, struct.pack("<I", 0x2468))
            vm.mu.reg_write(a.UC_ARM_REG_R0, 0x22)
            vm.mu.reg_write(a.UC_ARM_REG_SP, 0x01F1BF00)
            vm.mu.emu_start(0x63B3F0B9, 0x63B3F122, count=128)
            self.assertEqual(vm.mu.reg_read(a.UC_ARM_REG_PC), 0x63B3F122)
            self.assertEqual(
                tuple(vm.mu.reg_read(a.UC_ARM_REG_R0 + i) for i in range(4)),
                (1, 0xB5, 0x22, status << 24 | 0x572468),
            )

        pitch, _, height = struct.unpack_from("<IHH", job, 0x124)
        tmp = arm.SCRATCH + 0xD000
        # k is the scalar line index. Re-enter only the loop's control
        # slices. No assumption about when a vector result becomes ready.
        for field, value, skipped in (
            (0x13A, 0, []),
            (0x13A, 2, [0]),
            (0x140, 16, []),
            (0x144, 16, list(range(14, height, 16))),
        ):
            rec = bytearray(job)
            struct.pack_into("<H", rec, field, value)
            vm.mu.mem_write(tmp, bytes(rec))
            vm.call(0x63B318A8, tmp + 0x114, tmp + 0x150)
            p = self.start_job(bank, rec)
            p.put(0x50080, 0)
            p.walk(0xA7CE, 0xA83C)
            missed = []
            for k in range(0, height, 2):
                p.walk(0xA8A4, 0xA8AC)
                p.walk(0xA8B0, 0xA9C4)
                self.assertEqual((p.reg[7], p.reg[10], p.reg[11]), (k, k + 2, k))
                self.assertEqual(p.get(0xEFC0), 0x4A040000 + 2 * pitch * (k + 2))
                if p.walk(0xA9D0, 0xAA38, 0xAA3A) == 0xAA3A:
                    missed.append(k)
                end = p.walk(0xAC04, 0xA82E, 0xAC10)
                self.assertEqual(end, 0xAC10 if k + 2 == height else 0xA82E)
            self.assertEqual(missed, skipped)
            self.assertEqual(p.get(0xEFC0), 0x4A040000 + 2 * pitch * height)
            self.assertEqual(p.get(0xEFC8), (4 * pitch - 1) << 16)
            self.assertLessEqual(2 * pitch * (height + 2), 0x2F000)
            p.walk(0xAC10, 0x9C62)
            self.assertEqual(p.reg[0], 0x2450)

    def check_limits(self, bank, job):
        width = job[0x13C]
        samples = ([0xFFFF, 1, 0x7FFF, 0x8000, 0x8001, 0x8002, 0] * 7)[:width]
        for flag in (0, 1, 2, 255):
            rec = bytearray(job)
            rec[0x168] = flag
            p = self.start_job(bank, rec)
            self.assertEqual(p.get(JOB + 0x164), (1 << 28) if flag > 1 else 0)
            self.assertEqual(p.get(JOB + 0x168, 1), int(flag == 1))
            self.assertEqual(self.first_pair(p), 0xAA38)
            # 0x107f0 is still zero. It does not initiate a row transfer.
            idle = deepcopy(p)
            idle.walk(0xAA3A, 0xAC04)
            self.assertEqual(idle.stores, p.stores)
            # Separate conditional slice after the readiness test. Inject
            # local halfwords only, with no completion or DMA implementation.
            p.put(0xFFF0, 1, 2)
            p.walk(0xAA42, 0xAA58)
            addr = p.get(0x40288)
            for i, x in enumerate(samples):
                p.put(addr + 2 * i, x, 2)
            p.walk(0xAA5C, 0xAC04)
            limit = p.get(JOB + 0x16A, 2)
            expected = [min(x, limit) if flag == 1 else x for x in samples]
            self.assertEqual([p.get(addr + 2 * i, 2) for i in range(width)], expected)
            self.assertEqual(
                [(a, n, v) for site, a, n, v in p.stores if site == 0xAB3E],
                [(addr + 2 * i, 2, limit) for i, x in enumerate(samples) if x > expected[i]],
            )
            self.assertEqual((p.get(0xF7E0), p.get(0xF7E4)), (0x4A004390, addr | 1 << 31))
        for mask in (1 << 25, 1 << 26):
            rec = bytearray(job)
            struct.pack_into("<I", rec, 0x164, mask)
            self.start_job(bank, rec, rejected=True)

    @unittest.skipUnless(traces.RUNS, "also set PRISM_SUMMAP_RUNS")
    def test_dispatch_from_40_retained_uploads(self):
        for run in traces.PINS["runs"]:
            jobs, _ = traces.Captures().samples(run)
            self.assertEqual(len(jobs), 10)
            for bank, job in jobs:
                self.assertEqual(job[0x168:], bytes(4))
                p = self.start_job(bank, job)
                abort = deepcopy(p)
                self.assertEqual(self.first_pair(abort, 1), 0xA9E4)
                abort.walk(0xA9E8, 0x9D1C)
                self.assertEqual(
                    (abort.get(0x50094), abort.get(0x50088), abort.get(JOB + 0x164)), (16, 1, 16)
                )
                self.assertEqual(self.first_pair(p), 0xAA38)
