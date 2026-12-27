"""Measure ILCE-6400 AVC accounting and the caller of the 0x8322 header method.

Python orchestration of the existing E3600024 ARM and CXD Unicorn runners.
The measurement windows are independent. There is no device model, UCP
input, fabricated reply or host-enqueued message.
"""

from __future__ import annotations

import argparse
import json
import struct
from dataclasses import astuple, dataclass, replace
from pathlib import Path

from tools.research import vcdcodec_avc_geometry as geo
from tools.research import vcdcodec_input_path as ip
from tools.research.vcdcodec_input_path import Mismatch, check, cxd, up, word

JOB = 0x82210000
JOB_SIZE = 0x1200
ARGS = 0x82220000
SEQ = 0x82270000
REQUEST = 0x82271000
BANK_OUT = 0x82280000
GP = cxd.REAL_GP2
# The two paths selected by the measured jobs. Do not assign a meaning
# to other selectors or initialize any of the on-chip interfaces.
COD = {
    0: (0x804EA2CC, 0x804EA390, 0x7470, 0x804EC640, 0x8052E578),
    1: (0x804ED4A0, 0x804ED55C, 0x72D4, 0x804EF244, 0x8052E7EC),
}


@dataclass(frozen=True)
class Counters:
    """Numeric operands of the isolated IMG2 arithmetic, never sampled pixels."""

    prior: int
    part_a: int
    part_b: int
    additional: int
    suffix: int
    other_total: int
    other_suffix: int

    def stage(self, job):
        data = bytearray(job)
        terms = {0x54: self.prior, 0x1C: self.part_a, 0x20: self.part_b,
                 0x48: self.additional, 0x4C: self.suffix,
                 0x5C + 0x54: self.other_total, 0x5C + 0x4C: self.other_suffix}
        for offset, value in terms.items():
            struct.pack_into("<I", data, 0xE40 + offset, value)
        return bytes(data)

    def expected(self, prefix):
        total = self.prior + self.additional + (self.part_a >> 3) + (self.part_b >> 3)
        return (total, total + (self.suffix if prefix else 0),
                total + self.other_total, self.suffix + self.other_suffix)


ZERO = Counters(0, 0, 0, 0, 0, 0, 0)
SPLIT = Counters(101, 17, 31, 9, 7, 19, 5)
CROSS = Counters(1006, 17, 31, 9, 7, 19, 5)
LIMIT = Counters(2034, 17, 31, 9, 7, 19, 5)
CASES = (
    ("uhd-length", 0, (3840, 2160), SPLIT),
    ("uhd-annex", 37, (3840, 2160), SPLIT),
    ("3240-length", 0, (3240, 2160), CROSS),
    ("3240-annex", 37, (3240, 2160), CROSS),
    ("1620-length", 6, (1620, 1080), SPLIT),
    ("1620-annex", 43, (1620, 1080), SPLIT),
    ("1080-zero", 84, (1080, 720), ZERO),
    ("3240-zero", 37, (3240, 2160), ZERO),
)
# Add 31 to either second-slot operand. Both final lengths stay identical across the pair.
SAME_LENGTHS = (
    ("second-total", 0, (3240, 2160), replace(CROSS, other_total=50)),
    ("second-suffix", 0, (3240, 2160), replace(CROSS, other_suffix=36)),
)


def compare_jobs(first, second):
    """Keep the original row pair only when its job isolates the framing bit."""
    for label, left, right in zip(("CREATE", "baseband"), first[:2], second[:2], strict=True):
        check(f"paired {label}", left == right, True)
    check("stream differences", sum(a != b for a, b in zip(first[2], second[2], strict=True)), 10)
    check("job sizes", (len(first[3]), len(second[3])), (JOB_SIZE, JOB_SIZE))
    changed = [(i, a ^ b) for i, (a, b) in enumerate(zip(first[3], second[3])) if a != b]
    check("only job +0x988 bit 16 differs", changed, [(0x98A, 1)])


class Sender(geo.Codec):
    """Use only the original guest setup calls needed by these units."""

    def initialize_contract(self):
        # The base runner has initialized the heap and message library.
        self.failures = {}
        self.call(0x800F6B08, end=0x800F6BC8)  # diagnostic pool constructors
        for pool in (0x25, 0x26, 0x27):
            self.call(0x800F7000, pool)  # guest log freeze, no timer input
        self.put(0x80660000, ip.BUS)
        self.put(0x80660008, ip.bus(0x82010000))
        check("dynamic pool BSS", any(self.raw[0x19E740:0x1A9000]), False)
        self.uc.mem_protect(0x19F000, 0xA000, geo.uc.UC_PROT_READ | geo.uc.UC_PROT_WRITE)
        self.call(0x800F456C)
        self.call(0x800F3394)
        self.call(0x801628F0, geo.ADAPTOR)
        init = bytearray(64)
        init[1], init[0x1C] = 0xD, 1
        struct.pack_into("<4I", init, 4, 0x13000000, 0x1000000, 3840 * 2160, 1920 * 1080)
        self.put(geo.INIT, bytes(init))
        check("INIT arguments", self.call(0x800E3900, geo.CHECKER, geo.INIT), 0)
        check("static pools", self.call(0x800E06CC, ip.MANAGER), 0)
        check("allocator", self.call(0x800E08B4, ip.MANAGER, geo.INIT), 0)
        self.call(0x800ED7F4, geo.ADAPTOR, geo.INIT)
        self.message(4, 0x8350, 0)
        self.call(0x800063F4, 4, end=ip.PROXY_NEXT, via=(0x80043B28, 0x80041FD8, 0x8011B9E4))
        self.proxy = self.reg(18)

    def submit(self, packet, blocks):
        """Pass the arguments to the checkers and producers separately from driver INIT."""
        self.restore_pages(self.initial)
        start, frame = ip.commands(blocks)
        start = start[:4] + packet[4:5] + start[5:]  # channel zero throughout
        for addr, data in ((geo.OPEN, packet), (ip.START, start), (ip.BASEBAND, blocks.baseband),
                           (ip.STREAM, blocks.stream)):
            self.put(addr, data)
        check("CREATE check", self.call(0x800E3900, geo.CHECKER, geo.OPEN, via=(0x80118AAC,)), 0)
        check("allocation", self.call(0x800E09CC, ip.MANAGER, geo.OPEN, via=(0x8010B8BC,)), 0)
        self.call(0x800ED7F4, geo.ADAPTOR, geo.OPEN)
        self.pump(0x8340, 0x20, 0x80042594)
        check("START check", self.call(0x800E3900, geo.CHECKER, ip.START, via=(0x80118C98,)), 0)
        self.call(0x800EEDC4, geo.ADAPTOR, ip.START + 4, via=(0x800EF088, 0x800EF094))
        body = self.read(geo.ADAPTOR + 4, 0xA8)
        prefix = blocks.stream[1]
        check("AVC mode", (body[0x15], body[0x3F]), (0, prefix * 2))
        self.call(0x800EDBB0, geo.ADAPTOR, 0)
        self.pump(0x8342, 0xA8, 0x80043100)
        self.task(10, [(0x8340, 32), (0x8342, 168)],
                  (0x8003DE5C, 0x8003E07C, 0x8003CB64, 0x8003E1E4, 0x8003E2D8,
                   0x8007D54C, 0x800992F8, 0x8009C658, 0x8009C6F0, 0x8009C704))
        env = self.u32(self.observed[0x8004193C][-1][0] + 12)
        ctrl = self.ctrl = self.u32(env + 0x8EA0)
        check("controller format", self.u32(ctrl + 0x4770 + 0x360C), body[0x3F])
        # Copy the template and its separate 44-byte environment block.
        # There is no RX completion, GOP attachment or slice data here.
        self.put(JOB, self.read(self.u32(ctrl + 0x4770), JOB_SIZE))
        self.put(JOB + 0xAF4, self.read(env + 0x942C, 44))
        check("job mode", (self.u32(JOB + 0x988) >> 13) & 15, prefix << 3)
        check("channel zero", self.u32(JOB + 0x988) & 15, 0)
        check("lane count", self.read(JOB + 0xAF6, 2), bytes([8, body[0x14]]))
        check("first bank", self.u32(JOB + 0xB1C) & 0x20, 0)
        # Plain caller data and a reference to the job. The original sender
        # constructs the queue-12 message. Stop before sender bookkeeping.
        self.put(ARGS, bytes(4) + frame[0x24:0x2C] + bytes(12))
        self.put(ARGS + 0x130, ARGS + 0x300)
        self.put(ARGS + 0x304, JOB - cxd.IMAGE_BASE)
        self.call(0x80037368, ctrl, ARGS + 0x100, ARGS, end=0x80037444, via=(0x80125408,))
        check("queue 12 job", self.u32(self.message(12, 0x8307, 24, 2) + 20), JOB)
        self.task(12, [(0x8340, 0), (0x8342, 168), (0x8307, 24)],
                  (0x80027E70, 0x80025DE0, 0x80027FE0, 0x800281D8, 0x80025F08,
                   0x80024CB0, 0x80024C2C, 0x80024EBC))
        self.owner = self.reg(18)
        self.proxy12 = self.u32(self.owner + 0x1E70)
        check("queue 12 vtable", self.u32(self.proxy12), 0x8019674C)
        self.driver_job = self.message(21, 0x8307, 24)
        self.header_job = self.message(14, 0x8321, 24, 2)
        check("same descriptor", self.read(self.driver_job, 24), self.read(self.header_job, 24))
        check("queued pointer", self.u32(self.driver_job + 20), JOB)
        check("no manager state grant", self.u32(ip.MANAGER), 0)
        return self.read(JOB, JOB_SIZE)

    def bank(self, result, terms):
        """Independent ES consumer. No header address is supplied to pass its final comparison."""
        self.put(JOB + 0xCC0, result[0xCC0:0xEF8])
        es = self.u32(self.ctrl + 0x4620)
        table = self.u32(es)
        acquire, consume, plan = (self.u32(table + k) for k in (0xC, 0x18, 0x1C))
        check("installed ES methods", (acquire, consume, plan), (0x8014B708, 0x8014BF58, 0x8014C948))
        self.call(plan, es, JOB + 0xB20, 0x2000000)
        check("planned ES bank", struct.unpack("<5I", self.read(JOB + 0xB20, 20)),
              (*geo.BANKS[2], geo.BANKS[2][0], 3072, 0x400000))
        check("unprovided destination", self.u32(JOB + 0xD4C), 0)
        length = self.u32(JOB + 0xD7C)
        args = (es, BANK_OUT, JOB, self.u32(self.ctrl + 0x269C))
        if terms == CROSS:
            before = self._ram()
            self.call(consume, *args, end=0x8011B5AC, via=(0x800F62C0, 0x8011B528))
            check("no reservation", (self.reg(31), self.reg(7)), (0x800F6320, 0))
            self.restore_pages(before)
        check("guest reservation", self.call(acquire, es, JOB, via=(0x80090F14,)), 1)
        self.call(consume, *args, end=ip.ASSERT, via=(0x8014C0A4, 0x8014C0D4))
        need, allocated = self.reg(20), self.u32(self.reg(29) + 0x54)
        check("ES bank sizes", (need, allocated), (3072 + up(length, 1024), 5120))
        if need > allocated:
            check("size guard", (self.reg(31), self.reg(6)), (0x8014C868, 0x11A))
        else:
            check("address guard", (self.reg(31), self.reg(6), self.reg(2)), (0x8014C274, 0x12E, 0x25080C00))
        check("untouched output", self.read(BANK_OUT, 0x100), bytes(0x100))
        return {"prior": terms.prior, "slot_length": length, "result_total": self.u32(JOB + 0xD18),
                "need": need, "allocated": allocated, "assert_line": self.reg(6)}

    def depth(self):
        return tuple(self.u32(SEQ + k) for k in (0xD0, 0x1A0, 0x1B8))

    def pending(self):
        check("queued, no header report", (self.count(12), self.count(14), self.count(21)), (0, 3, 1))
        check("pending header log", self.u32(self.proxy12 + 0xAA0), 1)

    def driver_controls(self):
        """Neither the real driver nor the interrupt handler gets a reply."""
        before = self._ram()
        self.call(0x80006114, 21, end=ip.ASSERT, via=(0x80108A3C, 0x80109E90))
        check("cold driver", (self.reg(31), self.reg(6)), (0x80109ED8, 0xDE))
        self.failures["cold_driver"] = hex(self.reg(6))
        self.pending()
        self.restore_pages(before)
        self.call(0x80007128, end=0x80007154)
        check("interrupt status address", self.reg(2) + 0x2010, 0xBF072010)
        self.restore_pages(before)

    def sequence(self, *, controls=False):
        # Independent sequencer request made from the queued job and sender.
        # Never pass a synthetic 0x234, 0x236, 0x30b, 0x30c or 0x8322.
        self.call(0x80105B6C, SEQ, 21)
        sender = geo.pair(self.read(self.driver_job - 12))[1]
        check("original sender", sender, 12)
        self.put(REQUEST, struct.pack("<5IH", 0, self.u32(self.driver_job + 20), 0, 0, 0, sender))
        if controls:
            before = self._ram()
            self.call(0x80106460, SEQ, REQUEST, end=0x80106770)
            check("unfrozen diagnostic timer", self.reg(2) + 0xAC, 0xBE0000AC)
            self.restore_pages(before)
        self.call(0x800F7000, 0x2D)
        self.call(0x80106460, SEQ, REQUEST, end=0x8010B204, via=(0x801066F0, 0x8010B2D8, 0x8010B1E4))
        check("command before port read", (self.reg(16), self.reg(17), self.reg(2) + 0x2010),
              (0x20, JOB, 0xBF072010))
        check("COD only", self.depth(), (1, 0, 0))
        self.pending()
        if controls:
            before = self._ram()
            self.call(0x801073EC, SEQ, end=ip.ASSERT)
            check("CBE before COD", (self.reg(31), self.reg(6)), (0x801075C4, 0x10B))
            self.failures["cbe_before_cod"] = hex(self.reg(6))
            self.pending()
            self.restore_pages(before)

    def callbacks(self, *, missing_weights=False):
        """Enter each parameterless event method separately, with only its real 'this'."""
        self.call(0x80107208, SEQ, via=(0x80105A28, 0x80124894, 0x8016FB38))
        check("COD to CBE", self.depth(), (0, 1, 0))
        self.message(12, 0x30B, 0)
        self.call(0x80028A40, self.owner, end=ip.ASSERT if missing_weights else geo.TASK_END[12],
                  via=(0x8002842C, 0x80026158))
        if missing_weights:
            check("sum_isatd", (self.reg(31), self.reg(6)), (0x800263BC, 0x264))
            check("no header on failure", (self.count(14), self.u32(JOB + 0xCF8)), (3, 0))
            self.failures["no_cod_weights"] = hex(self.reg(6))
            return
        self.pending()
        check("before CBE copy", self.u32(JOB + 0xB98), 0)
        check("COD distribution", struct.unpack("<8I", self.read(self.proxy12 + 0x1C60, 32)),
              (12,) * 7 + (16,))
        self.call(0x801073EC, SEQ, via=(0x80105A28, 0x80124894, 0x8016FBF0))
        check("CBE to BSIO", self.depth(), (0, 0, 1))
        self.message(12, 0x30C, 0)
        self.call(0x80028A40, self.owner, end=geo.TASK_END[12],
                  via=(0x8002847C, 0x80026468, 0x80024D34, 0x80125AA0, 0x8011B9E4))
        check("released header log", self.u32(self.proxy12 + 0xAA0), 0)
        check("queue depths", (self.count(12), self.count(14), self.count(21)), (0, 4, 1))
        note = self.message(14, 0x8322, 20, 3)
        check("descriptor prefix including alignment", self.read(note, 20), self.read(self.header_job, 20))
        for k in (0x58, 0x5C, 0x68, 0x78, 0x7C):
            check(f"result +{k:#x}", self.u32(JOB + 0xB40 + k), self.u32(JOB + 0xCC0 + k))
        return [struct.unpack("<H4xH", self.read(addr - 12, 8)) for addr in (self.header_job, note)]

    def header(self, prefix):
        """Observe the genuine queue-14 dispatch, ending before the first copy."""
        end = 0x8007ABA4 if prefix else 0x8007A934
        self.run_task(14, (0x80022980, 0x8002312C, 0x8002342C, 0x80079230, 0x80024228,
                           0x800237F0, 0x80023910, 0x800792A8), end=end)
        ctrl, manager = self.reg(4), self.reg(5)
        ring = self.u32(manager + 12)
        check("retained job", (self.reg(6), self.u32(self.u32(ring + 0x64))), (JOB, JOB))
        check("no header destination", self.u32(JOB + 0xD4C), 0)
        tags = [row[2] for row in self.observed[0x80074250]]
        check("template units", tags, [8, 9] if prefix else [9, 8])
        sizes = [self.u32(manager + k) for k in (0x1AE4, 0x1AE8, 0x1AF0, 0x1B14)]
        check("template sizes", sizes, [14, 0, 0, 14])
        # Standalone first accounting call with the original writer's arguments.
        self.call(0x80074080, ctrl, manager, JOB, end=0x80074120)
        check("first bit count", (self.reg(5), self.reg(6)), (0, 8 * (self.u32(JOB + 0xB98) + sum(sizes[:2]))))
        return {"nal_types": tags, "header_bytes": sizes[0], "first_bits": self.reg(6)}


class Accounting:
    """Drive the E3600024 IMG2 runner with all external ports unavailable."""

    def __init__(self, raw):
        m = self.m = geo.Mbp(raw)
        self.ports = {}
        # Native semaphore definitions, globals, heap, caller spill and ordinary job data.
        m.uc.mem_protect(0x52C000, 0x4000, geo.uc.UC_PROT_READ)
        for pa, length in ((0x530000, 0x32000), (0x2000000, 4096), (JOB - cxd.IMAGE_BASE, 8192)):
            m.uc.mem_protect(pa, length, m.rw)

    def read(self, address, length=4):
        return bytes(self.m.uc.mem_read(address - cxd.IMAGE_BASE, length))

    def u32(self, address):
        return word(self.read(address))

    def snapshot(self):
        # Reuse only guest-written pages, dropping the previous call stack.
        return tuple((pa, self.read(cxd.IMAGE_BASE + pa, 4096)) for pa in sorted(self.m._dirty_pages)
                     if pa not in (0x1FFF000, 0x2000000))

    def call(self, pc, *args, memory=None, end=cxd.SENTINEL, via=(), blocked=None):
        m = self.m
        m.end, m.remaining, m.path, m.exit_pc = end, 1, [], None
        if memory is None:
            memory = self.snapshot()
        returned, value, state = m.run(pc, *args, max_steps=16000, ucp_strict=True, mem_writes=memory)
        check("unconfigured UCP", (state.ucp_regs, state.ucp_fifo_ready_regs), ({}, frozenset()))
        check("no UCP response", (state.ucp_reads, state.ucp_writes, state.ucp_waits), ([], [], []))
        check("MBP exception", state.exception, None)
        if blocked is None:
            check(f"MBP {pc:#x} boundary", (m.exit_pc, returned, m._stop_reason),
                  (end, end == cxd.SENTINEL, None))
        else:
            check("unavailable port", (m.path[-1], state.ucp_blocked_reg, returned, m._stop_reason),
                  (*blocked, False, "UCP_BLOCKED"))
            self.ports[hex(m.path[-1])] = hex(state.ucp_blocked_reg)
        path = iter(m.path)
        for address in via:
            check(f"MBP {pc:#x} through {address:#x}", address in path, True)
        if blocked or returned:
            self.reference(pc, args, memory, value, blocked)
        elif pc == 0x804E4274:
            # Compare the aggregate's return saved by the guest caller.
            self.reference(0x804F308C, (JOB,), memory, self.u32(GP - 0x74DC), None)
        return value

    def reference(self, pc, args, memory, value, blocked):
        """Check full function returns and strict UCP boundaries in the existing second engine."""
        inputs = tuple((pa | cxd.IMAGE_BASE, data) for pa, data in memory)
        regs = args + (0,) * (4 - len(args))
        ref = cxd.run_cxd_mips_py(self.m._words, len(self.m.raw), pc, *regs,
                                  mem_writes=inputs, max_steps=16000, ucp_strict=True)
        check("no reference MMIO", ref["touched_mmio"], False)
        if blocked:
            check("reference port", (ref["status"], ref["ucp_blocked_reg"]), ("UCP_BLOCKED", blocked[1]))
        else:
            check("reference return", (ref["status"], ref["v0"], ref["touched_ucp"]), ("OK", value, False))

    def prepare(self, job, *, semaphore):
        self.call(0x804E0424, memory=((JOB, job),))
        if semaphore:
            self.call(0x8050C5C0, end=0x8050C6B4, via=(0x8050C670, 0x8050C6A8))
        check("semaphore 1", self.u32(0x805339C4), int(semaphore))
        self.call(0x804E39FC, end=0x804E3B48, via=(0x804E3360, 0x804E3B28))
        check("cold cursors", self.read(self.m.CURSORS, 64), bytes(64))
        self.call(0x804E3EFC, JOB, end=0x804E3F78, via=(0x804E3438, 0x804E3438))
        pending = self.snapshot()
        self.call(0x804E4480, end=0x804E44E8, via=(0x804E353C, 0x804E3438))
        for location in (GP - 0x74F0, GP - 0x7508):
            ring = self.u32(location)
            check("guest ring", (self.u32(ring + 12), self.u32(self.u32(ring + 20))), (1, JOB))
        return pending

    def weights(self, selector):
        entry, end, result_gp, method, table = COD[selector]
        self.call(entry, JOB, end=end, via=(0x804E6D74, 0x804E6D14))
        check("COD pointers", (self.u32(GP - 0x6700), self.u32(GP - result_gp)),
              (JOB + 0x980, JOB + 0xCC0))
        check("cold table", self.read(table, 32), bytes(32))
        self.call(method, self.u32(GP - result_gp), via=(0x804E6E18, 0x804E7908, 0x804E78F8))
        check("guest weights", struct.unpack("<8I", self.read(JOB + 0xD5C, 32)), (1,) * 8)
        check("guest sum_isatd", self.u32(JOB + 0xCF8), 8)

    def cursor(self, job, length):
        """Numerical controls with the original cleared cursor, separate from the sender."""
        results = []
        original = self.read(self.m.CURSORS, 64)
        check("guest cursor before independent controls", original, bytes(64))
        for base, capacity in ((0x25080000, 0x6000000), (0, 8192), (0, 4096)):
            data = bytearray(job)
            struct.pack_into("<4I", data, 0xB20, base, capacity, base, 0xC00)
            next_byte = 0xC00 + up(length, 1024)
            error = 0x10B if base else 0x113 if next_byte > capacity else 0
            self.call(0x804E5E70, JOB, memory=((JOB, bytes(data)), (self.m.CURSORS, original)),
                      end=self.m.ASSERT if error else cxd.SENTINEL)
            cursor = self.u32(self.m.CURSORS)
            if error:
                check("ring assertion", self.m.uc.reg_read(self.m.uc_gprs[6]), error)
            check("length load", 0x804E5F20 in self.m.path, not base)
            check("cursor word", cursor, 0 if base or next_byte == capacity else next_byte)
            results.append({"base": base, "capacity": capacity, "cursor": cursor, "assert_line": error})
        return results

    def measure(self, job, terms, prefix, *, semaphore=True, cod=True):
        pending = self.prepare(terms.stage(job), semaphore=semaphore)
        queued = self.snapshot()
        # All three full entries have independent, unanswered device accesses.
        self.call(0x804E3994, JOB, memory=pending, blocked=(0x804E39B4, 0x400))
        self.call(0x804E37E4, JOB, memory=pending, blocked=(0x804E7F00, 0xA00), via=(0x804E7AC8,))
        self.call(0x804E4480, memory=pending, blocked=(0x804F2D2C, 0),
                  via=(0x804F3E34, 0x804F2D0C))
        check("no count at first port", self.u32(JOB + 0xE98), 0)
        final_lane = job[0xAF7] == 1
        check("last lane branch", (0x804E6A04 in self.m.path, self.m.uc.reg_read(self.m.uc_gprs[18])),
              (final_lane, int(final_lane)))
        check("count selector", (word(job, 0x528) >> 13) & 1, 1)
        # Restore the independent pre-dispatch snapshot, never a post-poll result.
        self.call(0x804F3E34, JOB, 0, memory=queued)
        self.call(0x804F2960, 0, end=0x804F29D8)
        check("framing complement", self.u32(GP - 0x7D7C), 1 - prefix)
        if cod:
            self.weights((word(job, 0xB1C) >> 16) & 3)
        self.call(0x804F3E34, JOB, 0)
        check("slot pointer", self.u32(GP - 0x6FFC), JOB + 0xE40)
        operands = self.snapshot()
        # The CXD runner executes the 0x3d9 read in a branch delay slot.
        _, delay = self.m.branch_ds_map[0x804F2D44]
        check("delay-slot read", (delay.va, delay.mnemonic, delay.imm), (0x804F2D48, "ucp_rd", 0x3D9))
        for start, pc, port in ((0x804F2FC0, 0x804F2FC4, 0), (0x804F2FC8, 0x804F2FC8, 0x3C0),
                                (0x804F2D40, 0x804F2D44, 0x3D9), (0x804F2D64, 0x804F2D64, 0x3DA),
                                (0x804F2F48, 0x804F2F48, 0x3DB), (0x804F2EE4, 0x804F2EE4, 0x3DC)):
            self.call(start, memory=operands, blocked=(pc, port))
            check("no unavailable input counted", self.u32(JOB + 0xE98), 0)
        # This arithmetic slice reads all of its operands from the guest globals.
        # It is never resumed from one of the blocked UCP probes above.
        store = 0x804F3088 if prefix else 0x804F3074
        self.call(0x804F2FE0, memory=operands, end=0x804F3078, via=(0x804F3070, store))
        total, length = struct.unpack("<II", self.read(JOB + 0xE94, 8))
        check("slot accounting", (total, length), terms.expected(prefix)[:2])
        self.call(0x804F3E34, JOB, 1)
        check("second slot pointer", self.u32(GP - 0x6FFC), JOB + 0xE9C)
        self.call(0x804F2FE0, end=0x804F3078, via=(0x804F3070, store))
        second = self.u32(JOB + 0xEF4)
        check("second length", second, terms.other_total + prefix * terms.other_suffix)
        check("first length preserved", self.u32(JOB + 0xE98), length)
        check("no CBE aggregate yet", self.read(JOB + 0xD18, 8), bytes(8))
        # A distinct dispatch-table entry consumes the pointer enqueued by IMG2.
        self.call(0x804E4274, end=0x804E2DF0 if semaphore else 0x8050B634,
                  via=(0x804E353C, 0x804F308C, 0x804E7948, 0x804E7950, 0x804F3284, 0x804E7A10,
                       0x804E7A18, 0x804E7A20, 0x804E7A28, 0x804E2DB8, 0x8050B528))
        check("per-slot lengths retained", struct.unpack("<4I", self.read(JOB + 0xD7C, 16)),
              (length, second, total, terms.other_total))
        if semaphore:
            check("outbound pair", tuple(self.m.uc.reg_read(self.m.uc_gprs[k]) for k in (16, 17)), (0x30, 0))
            check("outbound status address", self.m.uc.reg_read(self.m.uc_gprs[9]) + 0x10, 0xBE000010)
        check("semaphore count", self.u32(0x805339C4), 0)
        combined, suffix = struct.unpack("<II", self.read(JOB + 0xD18, 8))
        check("aggregate", (combined, suffix), terms.expected(prefix)[2:])
        actual = self.read(JOB, JOB_SIZE)
        stats = {"slot_total": total, "slot_length": length, "second_length": second, "result_total": combined,
                 "result_suffix": suffix, "length_store": hex(store), "last_lane": final_lane,
                 "cursor_controls": self.cursor(actual, length)}
        return actual, stats


def arm_params(arm, row, wh):
    match, selected, _, _, config = arm.select(row, wh)
    check("ARM table selection", selected, row)
    packet = arm.packet(config)
    w, h = wh
    shape = (w, h, 0, 0, up(w, 64))
    request = arm.sfmc(1, 0, shape)
    blocks = arm.start_picture(arm.avc[row], 3, request, shape, 0, 1)
    stores = [pc for pc, addr, _, _ in arm.writes if addr == arm.START + 0x89]
    check("ARM stream +1 store", stores, [0x639C81B2 if blocks.stream[1] else 0x639C8184])
    return match, packet, blocks


def check_dispatch(raw):
    """Static bridge only. No interrupt value is executed as a stimulus."""
    def at(address):
        return word(raw, address - cxd.IMAGE_BASE)

    check("IMG2 entries", (at(0x8052DE34), at(0x8052DE54)), (0x804E4480, 0x804E4274))
    for arg, event, dest, tag, branch, method in (
        (0x804E38B8, 0x20, 0x80007350, 0x234, 0x801062F8, 0x80107208),
        (0x804E42F4, 0x30, 0x80007420, 0x236, 0x801063C0, 0x801073EC),
    ):
        check("IMG2 mailbox argument", at(arg) & 0xFFFF, event)
        compare = 0x800071CC if event == 0x20 else 0x800071A0
        check("IMG1 event comparison", at(compare) & 0xFFFF, event)
        check("ISR queue and tag", (at(dest) & 0xFFFF, at(dest + 12) & 0xFFFF), (21, tag))
        check("sequencer case", at(0x801942DC + (tag - 0x220) * 4), branch)
        check("sequencer call", at(branch), 0x0C000000 | ((method >> 2) & 0x03FFFFFF))


def ensure_ready(avcam: Path, vcd: Path):
    """Reuse the two updater identity checks before any guest executes."""
    image, raw = ip.ensure_ready(avcam, vcd)
    check_dispatch(raw)
    return geo.Channel(image), Sender(raw), Accounting(raw)


def verify(arm, sender, mbp, reverse=False):
    results, pairs, banks = {}, {}, {}
    trials = CASES + SAME_LENGTHS
    for name, row, wh, terms in reversed(trials) if reverse else trials:
        try:
            match, packet, blocks = arm_params(arm, row, wh)
            prefix = blocks.stream[1]
            job = sender.submit(packet, blocks)
            if row in (0, 37) and terms != ZERO:
                inputs = (packet, blocks.baseband, blocks.stream, job)
                check("same original job", pairs.setdefault((wh, row), inputs) == inputs, True)
            sender.pending()
            extra = name == "3240-length"
            if extra:
                sender.driver_controls()
                before = sender._ram()
                bare, _ = mbp.measure(job, terms, prefix, cod=False)
                sender.put(JOB + 0xCC0, bare[0xCC0:0xEF8])
                check("length alone", (sender.u32(JOB + 0xE98), sender.u32(JOB + 0xD18)), (1027, 1039))
                sender.sequence()
                sender.callbacks(missing_weights=True)
                sender.restore_pages(before)
                mbp.measure(job, terms, prefix, semaphore=False)
            result, stats = mbp.measure(job, terms, prefix)
            if terms == CROSS:
                # The two controls differ only in the first running count.
                before = sender._ram()
                banks[name] = [sender.bank(result, terms)]
                sender.restore_pages(before)
                edge, _ = mbp.measure(job, LIMIT, prefix)
                banks[name].append(sender.bank(edge, LIMIT))
                sender.restore_pages(before)
            # Transfer only the guest result and accounting records. The request
            # pointer, queue contents, driver state and guards remain untouched.
            sender.put(JOB + 0xCC0, result[0xCC0:0xEF8])
            sender.pending()
            sender.sequence(controls=extra)
            envelopes = sender.callbacks()
            header = sender.header(prefix)
            results[name] = dict(row=row, key=wh, selection=match, length_prefix=prefix,
                                 slots=job[0xAF7], operands=astuple(terms), header_tag_bytes=envelopes,
                                 **stats, **header)
        except Mismatch as error:
            raise Mismatch(f"{name}: {error}") from error
    for wh in ((3840, 2160), (3240, 2160)):
        compare_jobs(pairs[wh, 0], pairs[wh, 37])
    equal = {name: results.pop(name) for name, *_ in SAME_LENGTHS}
    check("same slot lengths, different header counts",
          [(r["slot_length"], r["second_length"], r["first_bits"]) for r in equal.values()],
          [(1027, 55, 8672), (1027, 55, 8424)])
    check("ARM text", arm.cpu.mem_read(ip.AV_BASE, 0x820000) == arm.image[:0x820000], True)
    check("SPU code and tables", sender.read(cxd.IMAGE_BASE, 0x19DD00) == sender.raw[:0x19DD00], True)
    start, end = cxd.IMG2_TEXT_RANGE
    check("MBP text", mbp.read(start, end - start) == sender.raw[start - cxd.IMAGE_BASE:end - cxd.IMAGE_BASE], True)
    return {"avcam_sha256": ip.AVCAM_SHA256, "vcd_sha256": ip.VCD_SHA256,
            "scope": "Independent CPU windows. No UCP or mailbox response, slice data or physical observation.",
            "strict_port_boundaries": mbp.ports, "assert_lines": sender.failures,
            "bank_controls": banks, "same_length_controls": equal,
            "cases": results, "cases_sha256": geo.digest(results)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avcam", type=Path, default=ip.DEFAULT_DEV / "nflasha3_unpacked/av-cam.bin")
    parser.add_argument("--vcd", type=Path, default=ip.DEFAULT_DEV / "nflasha15_unpacked/codec/vcd_firmware.bin")
    parser.add_argument("--reverse", action="store_true", help="Reverse the case order.")
    args = parser.parse_args(argv)
    try:
        result = verify(*ensure_ready(args.avcam, args.vcd), reverse=args.reverse)
    except (Mismatch, OSError, geo.uc.UcError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
