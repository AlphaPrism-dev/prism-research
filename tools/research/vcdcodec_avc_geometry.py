"""Follow ILCE-6400 2.00 geometry from the ARM open request to native AVC headers.

Python harness glue for the E3600017 ARM and CXD MIPS Unicorn runners.
The hardware boundaries are separate function inputs. No device, media,
instruction patches, synthesized completions or guest return hooks.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import struct

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import vcdcodec_input_path as ip
from tools.research.vcdcodec_input_path import Mismatch, check, cxd, up, word

CHANNEL_ROWS = 0x63E28FCC
CHANNEL_COUNT = 168
AVC_COUNT = 148
OPEN = 0x82012200
INIT = 0x82140000
CHECKER = 0x82040000
NAL_INDEX = 0x8202A000
ADAPTOR = ip.ADAPTOR - 0xCC8
TASK_TABLE = 0x8019DA98
TASK = 0x82100000
# Independent frame, multi and ES pool ranges. No image data is mapped.
BANKS = ((0x19000000, 0x06000000), (0x1F000000, 0x06000000), (0x25080000, 0x06000000), (0, 0))


def pair(data, offset=0):
    return struct.unpack_from("<HH", data, offset)


def rows(image, address, stride, count):
    pos = address - ip.AV_BASE
    return tuple(image[i:i + stride] for i in range(pos, pos + stride * count, stride))


def key_for(row, dimensions):
    key = bytearray(0x88)
    for dst, src in ((0x14, 0), (0x18, 8), (0x1C, 16), (0x20, 12), (0x24, 16), (0x34, 20)):
        key[dst:dst+4] = row[src:src+4]
    struct.pack_into("<HH", key, 8, *dimensions)
    struct.pack_into("<II", key, 0x80, *BANKS[2])
    return bytes(key)


def select_row(table, key, *, channel):
    """Predict the two independent scans without trusting either returned pointer."""
    stream, rec, scan, rate = struct.unpack_from("<4I", key, 0x14)
    wh = pair(key, 8)
    candidates = {}
    picks = []
    for i, row in enumerate(table):
        if word(row) != stream:
            continue
        size = pair(row, 0x18 if channel else 4)
        if size[1] != wh[1]:
            continue
        candidates.setdefault("height", i)
        if size != wh:
            continue
        candidates.setdefault("size", i)
        fmt, r, s, q = struct.unpack_from("<4I", row, 4 if channel else 8)
        if (r, s, q) != (rate, scan, word(key, 0x34)):
            continue
        if fmt == 0xFFFFFFFF:
            picks.append(("wildcard", i))
        elif fmt == rec:
            return picks + [("fixed", i)]
    if picks:
        return picks
    for kind in ("size", "height"):
        if kind in candidates:
            return [(kind, candidates[kind])]
    return []


def channel_size(record, key):
    if word(key, 0x14) in (5, 6, 7):
        w, h = pair(record, 0x18)
        return w, h * (1 if word(key, 0x1C) == 0 else 2)
    return (1920, 1080) if word(key, 0x20) in range(6, 10) else (3840, 2160)


def grid(w, h, scan):
    """0x801148b4 chooses group sizes from the padded area, before cropping."""
    w, h = up(w, 16), up(h, 16)
    area = w * h
    dx = 32 if area <= 0x65400 and w <= 2048 else 64
    dy = 32 if area <= 0x65400 or (not scan and area <= 0x1FE000) else 64
    tiles = up(w, dx) // dx | (up(h, dy) // dy << 8)
    blocks = (w // 16 & 255) | ((h // 16 & 255) << 8)
    return tiles, blocks


def leading_pictures(body):
    """Predict the first attachment from 0x80070224..0x800702bc."""
    check("GOP step", body[0x60] in (1, 2, 3), True)
    n = struct.unpack_from("<H", body, 0x5E)[0]
    return 2 if body[0x62] == 1 else (n - 1) % body[0x60]


def es_span(value):
    """0x8014c948 uses a 10000 floor before rounding to bytes and then 1 KiB."""
    return up((max(10_000, value) + 7) // 8, 1024)


@dataclass(frozen=True)
class GopInputs:
    gop: int
    fields: int
    controller: int
    pending: int
    count: int
    job: bytes
    times: tuple[bytes, ...]


class Channel(ip.ArmProducer):
    """Enter action_open_command and retain its actual context for START."""

    SP = 0x21048000
    OWNER = ip.ArmProducer.CTX - 16
    SLOT = 0x21018000
    PICKS = {0x639CE3DF: "wildcard", 0x639CE425: "fixed", 0x639CE48D: "size", 0x639CE4ED: "height"}

    def __init__(self, image):
        super().__init__(image)
        self.avc = rows(image, ip.AVC_ROWS, ip.ROW_SIZE, AVC_COUNT)
        self.channels = rows(image, CHANNEL_ROWS, 40, CHANNEL_COUNT)
        self.cpu.mem_map(self.CTX - 4096, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        self.picks = []
        self.cpu.hook_add(uc.UC_HOOK_CODE, self._pick, begin=0x639CE1C8, end=0x639CE1C8)
        self.cpu.mem_write(self.SFMC + 0x3C0, struct.pack("<I", BANKS[2][0]))

    def _pick(self, cpu, pc, size, data):
        self.picks.append((self.PICKS.get(cpu.reg_read(arm.UC_ARM_REG_LR)), cpu.reg_read(arm.UC_ARM_REG_R2)))

    def select(self, seed, size):
        key = key_for(self.avc[seed], size)
        channel = select_row(self.channels, key, channel=True)
        avc = select_row(self.avc, key, channel=False)
        match, index = channel[-1] if channel else ("none", None)
        avc_match, avc_index = avc[-1] if avc else ("none", None)
        cpu = self.cpu
        cpu.mem_write(self.OWNER, bytes(0x20000))
        self.writes.clear()
        self.picks.clear()
        # Owner, event target, common handler, timer and a referenced timer counter.
        for offset, target in ((0, 0xF000), (4, 0xF400), (8, 0xF800), (0xF00C, 0xF100), (0xF104, 0xF200)):
            cpu.mem_write(self.OWNER + offset, struct.pack("<I", self.OWNER + target))
        cpu.mem_write(self.OWNER + 0xF200, struct.pack("<I", 1))
        cpu.mem_write(self.KEY, key)
        cpu.mem_write(self.OWNER + 0xE984, b"\xA5" * 16)
        # Stop at the common create call or after logging the missing match,
        # before the event machinery. No return from either service is supplied.
        end = 0x639CE53C if index is not None else 0x639CE5B6
        self._call(0x639CE2A0, self.OWNER, self.KEY, end=end, limit=90_000)
        check("open request retained", bytes(cpu.mem_read(self.CTX + 0x6E4, 0x88)), key)
        ptr = word(cpu.mem_read(self.CTX + 0x7E0, 4))
        check("AVC lookup", ptr, 0 if avc_index is None else ip.AVC_ROWS + ip.ROW_SIZE * avc_index)
        check("channel lookup", self.picks, channel)
        config = bytes(cpu.mem_read(self.OWNER + 0xE984, 16))
        if index is None:
            check("no channel copy", config, b"\xA5" * 16)
            return avc_match, avc_index, match, index, None
        check("create parameter", cpu.reg_read(arm.UC_ARM_REG_R2), self.OWNER + 0xE974)
        row = self.channels[index]
        expected = struct.pack("<HH", *channel_size(row, key)) + row[28:34] + b"\0" + row[35:38] + bytes(2)
        check("open configuration", config, expected)
        return avc_match, avc_index, match, index, config

    def packet(self, config):
        """Two ARM windows with explicit resource slots and a separate output buffer."""
        cpu = self.cpu
        for offset, bank in zip((0xC0, 0xA8, 0xEC, 0xE4), BANKS, strict=True):
            cpu.mem_write(self.SP + offset, struct.pack("<II", *bank))
        self._call(0x639BE8EE, 0, 0, 0, 0, self.OWNER, self.OWNER + 0xE974, end=0x639D2674)
        sp = cpu.reg_read(arm.UC_ARM_REG_SP)
        args = bytes(cpu.mem_read(sp + 0x20, 0x30))
        check("create packed arguments", args, config + b"".join(struct.pack("<II", *b) for b in BANKS))
        saved = [cpu.reg_read(arm.UC_ARM_REG_R0 + i) for i in range(1, 11)]
        # Separate packer entry with caller-owned storage. Neither the lock
        # nor the actual transport is modeled.
        cpu.mem_write(self.SP + 0x20, args)
        cpu.mem_write(self.SLOT, bytes(64))
        self._call(0x639D267E, self.SLOT, *saved, end=0x639D26C0)
        check("create send pointer", cpu.reg_read(arm.UC_ARM_REG_R1), self.SLOT)
        packet = bytes(cpu.mem_read(self.SLOT, 64))
        check("create packet", packet, b"\0\x0f" + bytes(6) + args + bytes(8))
        return packet

    def copy_request(self, request):
        """Include initialize_enc_es_buff and the real sequence transition."""
        self.cpu.mem_write(self.KEY, request)
        check("initial sequence", self.cpu.mem_read(self.CTX + 0x804, 1)[0], 255)
        dimensions = pair(self.cpu.mem_read(self.CTX + 0x6EC, 4))
        skip = dimensions in ((640, 480), (1280, 720), (1920, 1080))
        self._call(0x639CF756, 0, 0, 0, 0, self.OWNER, self.KEY, self.CTX,
                   end=0x639CF7DA if skip else 0x639CF972)
        check("sequence after ES check", self.cpu.mem_read(self.CTX + 0x804, 1)[0], 0)
        check("skip-slice selector", self.cpu.reg_read(arm.UC_ARM_REG_R10), int(skip))

    def picture_index(self):
        """Check the final argument on the ARM picture path, including an explicit zero store."""
        cpu = self.cpu
        # Nine distinct opaque buffer arguments. The last call argument is separate.
        offsets = (0x174, 0x16C, 0x164, 0x154, 0x144, 0x13C, 0x134, 0x12C, 0x124)
        tokens = [0x21000000 + 0x1000 * (i + 1) for i in range(len(offsets))]
        for offset, token in zip(offsets, tokens, strict=True):
            cpu.mem_write(self.SP + offset, struct.pack("<I", token))
        cpu.mem_write(self.SP + 0x34, b"\xA5" * 4)
        cpu.mem_write(self.SLOT + 8, bytes([ip.CHANNEL]))
        self._call(0x639BA6C2, 0, 0, 0, 0, self.PIC, self.SLOT, end=0x639D2DDE)
        sp = cpu.reg_read(arm.UC_ARM_REG_SP)
        check("last stack argument", sp + 0x84, self.SP + 0x34)
        check("picture buffers", struct.unpack("<10I", cpu.mem_read(sp + 0x60, 40)), (*tokens, 0))
        # Independent final store window. The address conversions of the
        # other arguments and the preceding slot service are not executed.
        cpu.mem_write(self.SP + 0x84, bytes(cpu.mem_read(sp + 0x84, 4)))
        cpu.mem_write(self.SLOT + 0x34, b"\xA5" * 4)
        self._call(0x639D2F6C, 0, 0, 0, 0, ip.CHANNEL, self.SLOT, 0, end=0x639D2F84)
        check("ARM picture +0x34", word(cpu.mem_read(self.SLOT + 0x34, 4)), 0)


# A single low virtual output page, distinct from the MIPS image at the same
# numeric physical offset. All other non-KSEG accesses fail closed.
WINDOW = BANKS[2][0] & 0xFFFFF
OUTPUT_PA = 0x3500000
TASK_END = {5: 0x8011B468, 6: 0x800068CC, 8: 0x80005AA0, 9: ip.MES_NEXT,
            10: 0x8000600C, 11: 0x800307A8, 12: 0x80028AF0, 14: 0x80006308}
WATCH = {0x8004193C, 0x80024188, 0x8001FAFC, 0x80103E34, 0x800EDF74, 0x8007D7A4, 0x8009C28C,
         0x80071C38, 0x80074250, 0x8010B9EC, 0x8010BA00, 0x800702BC, 0x8014C948}


class Mbp(cxd.UnicornCxdMipsRunner):
    """Independent IMG2 windows. Only the job, cursor table and stack are writable."""

    CURSORS = 0x80533D28
    ASSERT = 0x804E11EC

    def __init__(self, raw):
        super().__init__(raw)
        cpu = self.uc
        cpu.mem_unmap(0x11000000, 0x1000000)
        cpu.mem_unmap(0x1E000000, 0x2000000)
        cpu.mem_protect(0, 0x4000000, uc.UC_PROT_NONE)
        start, end = cxd.IMG2_TEXT_RANGE
        cpu.mem_protect(start - cxd.IMAGE_BASE, up(end - start, 4096), uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        # Unicorn must fetch the return PC to reach the pre-instruction stop.
        cpu.mem_protect(cxd.SENTINEL - cxd.IMAGE_BASE, 4096, uc.UC_PROT_EXEC)
        self.rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
        cpu.mem_protect((self.CURSORS - cxd.IMAGE_BASE) & ~4095, 4096, self.rw)
        cpu.mem_protect(cxd.SP_INIT - cxd.IMAGE_BASE - 4096, 4096, self.rw)

    def _hook_code(self, cpu, pc, size, data):
        if pc == self.end:
            self.remaining -= 1
        if self.remaining == 0 or pc == self.ASSERT or not cxd.IMG2_TEXT_RANGE[0] <= pc < cxd.IMG2_TEXT_RANGE[1]:
            self.exit_pc = pc
            cpu.emu_stop()
            return
        self.path.append(pc)
        super()._hook_code(cpu, pc, size, data)

    def window(self, pc, out, job, cursors, *, end=cxd.SENTINEL, visits=1, ready=None, via=()):
        self.end, self.remaining, self.path, self.exit_pc = end, visits, [], None
        ports = {}
        if ready is not None:
            ports = dict.fromkeys((0, *range(0x600, 0x606)), 0xA5A5A5A5)
            ports[0x600] = ready
        memory = ((out, job), (self.CURSORS, cursors))
        returned, _, state = self.run(pc, out, mem_writes=memory, max_steps=500, ucp_regs=ports)
        check(f"MBP {pc:#x} exit", (self.exit_pc, returned), (end, end == cxd.SENTINEL))
        check("MBP fault", (state.exception, state.ucp_blocked_reg, self._stop_reason), (None, None, None))
        check("MBP status reads", state.ucp_reads, [] if ready is None else [(0x600, ready)])
        check("MBP wait", state.ucp_waits, [])
        if ready is None:
            check("MBP unexpected write", state.ucp_writes, [])
        path = iter(self.path)
        check("MBP route", all(addr in path for addr in via), True)
        return tuple(bytes(self.uc.mem_read(a - cxd.IMAGE_BASE, len(b))) for a, b in memory)

    def locate(self, out, job, cursors, *, ready=0xA1, error=0):
        """Stop the second routine immediately after the destination store."""
        mode, flags = word(job, 0x988), word(job, 0xB1C)
        index = 4 * (mode & 15)
        base, size, candidate, reserve, span = struct.unpack_from("<5I", job, 0xB20)
        end = self.ASSERT if error else cxd.SENTINEL
        if not ready & 1:
            end = 0x804E67E4  # before the second poll
        observed, slots = self.window(0x804E67B4, out, job, cursors, ready=ready, end=end,
                                      visits=2 if not ready & 1 else 1)
        check("MBP request unchanged", observed == job, True)
        if not ready & 1:
            check("MBP polling", (self.state.ucp_writes, slots), ([(0, 0)], cursors))
            return None
        writes = [(0, 0), (0x603, flags >> 2 & 1), (0x600, flags & 3)]
        if error:
            check("MBP ring assertion", self.uc.reg_read(self.uc_gprs[6]), error)
            check("no MBP submission", self.state.ucp_writes, writes)
            return None
        cursor = candidate if base <= candidate < base + size else word(cursors, index)
        check("selected cursor in ring", base <= cursor < base + size, True)
        check("room at ring start", reserve + span <= size, True)
        if cursor + reserve + span > base + size:
            cursor = base
        check("MBP cursor", slots, cursors[:index] + struct.pack("<I", cursor) + cursors[index + 4:])
        dest = cursor + reserve
        writes.extend([(0x601, dest), (0x602, span), (0x604, mode >> 16 & 1), (0x605, 1)])
        check("MBP submission", self.state.ucp_writes, writes)
        check("first result bank", flags & 0x20, 0)
        updated, after = self.window(0x804E5E70, out, job, slots, end=0x804E5F18,
                                     via=(0x804E6E80, 0x804E6EA0, 0x804E7998, 0x804E799C))
        check("cursor before length", after, slots)
        check("MBP destination store", updated == job[:0xD4C] + struct.pack("<I", dest) + job[0xD50:], True)
        return updated[0xD4C:0xD50]

    def destination(self, out, job, *, controls=False):
        pa = out - cxd.IMAGE_BASE
        check("MBP job RAM", 0x600000 <= pa and pa + len(job) < 0x1FFF000, True)
        first = pa & ~4095
        size = up(pa + len(job), 4096) - first
        self.uc.mem_protect(first, size, self.rw)
        try:
            initial, zero = self.window(0x804E3B28, out, job, b"\xA5" * 64, end=0x804E3B48)
            check("MBP cursor reset", (initial == job, zero), (True, bytes(64)))
            if controls:
                self.ring_controls(out, job, zero)
            return self.locate(out, job, zero)
        finally:
            self.uc.mem_protect(first, size, uc.UC_PROT_NONE)

    def ring_controls(self, out, job, zero):
        """Isolated argument controls only. None feed the header writer."""
        base, size, _, reserve, span = struct.unpack_from("<5I", job, 0xB20)
        self.locate(out, job, zero, ready=0xA0)
        last = base + size - reserve - span
        for capacity, cursor, prior, expected in (
            (size, last, 0, last + reserve),
            (size, last + 1024, 0, base + reserve),
            (size, base + size, base + 0x4000, base + 0x4000 + reserve),
            (size, base + size, 0, 0x388),
            (size, base - 1, 0, 0x388),
            (reserve + span - 1024, base, 0, 0x38E),
            (reserve + span, base, 0, base + reserve),
        ):
            data, slots = bytearray(job), bytearray(zero)
            struct.pack_into("<II", data, 0xB24, capacity, cursor)
            struct.pack_into("<I", slots, 4 * ip.CHANNEL, prior)
            error = expected if expected < base else 0
            result = self.locate(out, bytes(data), bytes(slots), error=error)
            if not error:
                check("MBP alternate cursor", word(result), expected)


class Codec(ip.Vcd):
    """Run original channel allocation, message dispatch and header writers."""

    step_limit = 180_000

    def initialize_contract(self):
        # Optional interoperability checks can consume the verified NALs
        # in memory. The JSON report contains no bitstream bytes.
        self.emitted_sps = {}
        self.mbp = Mbp(self.raw)
        # Guest dynamic pool records at 0x8019e740 + n * 0x14c0. Only
        # zero-initialized data pages used by the first eight slots are added.
        check("dynamic pool storage", not any(self.raw[0x19E740:0x1A9000]), True)
        rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
        self.uc.mem_protect(0x19F000, 0xA000, rw)
        self.uc.mem_map(0x1E000000, 4096, rw)
        self.uc.hook_add(uc.UC_HOOK_TLB_FILL, self._translate)
        self.put(0x80660000, ip.BUS)
        self.put(0x80660008, ip.bus(0x82010000))
        for flag in (0x80666A9C, 0x80666DAC, 0x80667630, 0x80667A28, 0x80669830, 0x8066A238,
                     0x8066B868, 0x8066C9D8, 0x8066CB60, 0x8066D968, 0x8066E370, 0x8066ED78):
            self.put(flag, 1)  # diagnostics disabled
        self.call(0x800F456C, via=(0x800F4520,))
        self.call(0x800F3394, via=(0x800F144C,))
        self.call(0x801628F0, ADAPTOR, via=(0x800ED6FC, 0x800EB6AC))
        self.call(0x800E2464, ip.STATE)
        # E3600017 manager model. Channel 0 is occupied. No boot/completion
        # handshake is implied. Use the actual allocator for all pool sizes.
        for offset, value in ((0, 2), (0xC, ADAPTOR), (0x10, CHECKER), (0x14, 0x82042000),
                              (0x18, 1), (0x6A8, 1)):
            self.put(ip.MANAGER + offset, value)
        self.put(0x82042000, 1)
        init = bytearray(64)
        init[1], init[0x1C] = 0xD, 1
        struct.pack_into("<4I", init, 4, 0x13000000, 0x1000000, 3840 * 2160, 1920 * 1080)
        self.put(INIT, bytes(init))
        check("INIT arguments", self.call(0x800E3900, CHECKER, INIT, via=(0x80115C24,)), 0)
        check("static pools", self.call(0x800E06CC, ip.MANAGER, via=(0x800F3C18,)), 0)
        check("INIT memory", self.call(0x800E08B4, ip.MANAGER, INIT, via=(0x8010B730,)), 0)
        self.call(0x800ED7F4, ADAPTOR, INIT, via=(0x800ED8D4, 0x80124894))
        self.message(4, 0x8350, 0)
        self.call(0x800063F4, 4, end=ip.PROXY_NEXT, via=(0x80043B28, 0x80041FD8, 0x8011B9E4))
        self.proxy = self.reg(18)

    @staticmethod
    def _translate(cpu, va, access, entry, user):
        if WINDOW <= va < WINDOW + 4096:
            entry.paddr = OUTPUT_PA + (va - WINDOW)
            entry.perms = uc.UC_PROT_READ | uc.UC_PROT_WRITE
        elif 0x80000000 <= va < 0xC0000000:
            entry.paddr = va & 0x1FFFFFFF
            entry.perms = uc.UC_PROT_ALL  # physical image protections remain in force
        else:
            return False
        return True

    def _track_store_page(self, pc):
        super()._track_store_page(pc)
        if WINDOW in self._dirty_pages:
            self._dirty_pages.remove(WINDOW)
            self._dirty_pages.add(OUTPUT_PA)

    def call(self, entry, *args, end=cxd.SENTINEL, via=(), visits=1, stack=None, expected_io=None):
        self.end, self.remaining, self.stack = end, visits, stack
        self.observed = {}
        result = super().call(entry, *args, end=end, via=via)
        if expected_io is not None:
            check(f"device access at {entry:#x}", self.io, expected_io)
        elif entry not in (ip.DISPATCH, 0x800792A8, 0x80005E34):
            check(f"unexpected device access at {entry:#x}", self.io, [])
        return result

    def boundary(self, pc):
        if pc == self.end:
            self.remaining -= 1
            return self.remaining == 0
        return pc in ip.STOPS

    def _hook_code(self, cpu, pc, size, user_data):
        if self.stack is not None and not self.path:
            cpu.reg_write(self.mc.UC_MIPS_REG_SP, self.stack)
        if pc in WATCH:
            args = tuple(self.reg(n) for n in (4, 5, 6, 7, 2))
            self.observed.setdefault(pc, []).append(args)
        super()._hook_code(cpu, pc, size, user_data)

    def u32(self, va):
        return word(self.read(va))

    def message(self, queue, tag, length, offset=0):
        check("queued message", self.count(queue) > offset, True)
        # None of these short traces wrap the ring.
        address = self.head(queue) + offset * 0x104
        check(f"queue {queue} header", struct.unpack("<H4xH", self.read(address, 8)), (tag, length))
        return address + 12

    def pump(self, tag, length, via):
        self.message(4, tag, length)
        count = self.count(4)
        self.call(0x80043B28, self.proxy, end=ip.PROXY_NEXT, via=(0x8011B678, via, 0x8011B9E4))
        check("proxy released", self.count(4), count - 1)

    def task(self, queue, tags, via):
        """One uninterrupted guest loop, ending after its last release."""
        check(f"queue {queue} count", self.count(queue), len(tags))
        for i, (tag, size) in enumerate(tags):
            self.message(queue, tag, size, i)
        self.run_task(queue, (*via, 0x8011B9E4), end=TASK_END[queue], visits=len(tags))
        check("task consumed", (self.count(queue), self.path.count(0x8011B9E4)), (0, len(tags)))

    def run_task(self, queue, via, *, end, visits=1, expected_io=None):
        records = [struct.unpack("<7I", self.read(TASK_TABLE + 28 * i, 28)) for i in range(22)]
        [record] = [r for r in records if r[1] == queue]
        _, _, entry, _, size, base, task = record
        check("RTOS table index", records[task - 1], record)
        self.put(0x802EDDFC, TASK)
        self.put(TASK + 12, bytes([task]))
        self.call(entry, queue, stack=base + size - 32, end=end, visits=visits,
                  via=(0x8011B678, *via), expected_io=expected_io)
        check("task stack", base <= self.reg(29) < base + size, True)
        self.put(0x802EDDFC, 0)

    def create(self, packet, error=0):
        self.restore_pages(self.initial)
        self.put(OPEN, packet)
        self.call(ip.DISPATCH, ip.MANAGER, OPEN, via=(0x800E3900, 0x80115CCC, 0x80118AAC, 0x800DC834))
        ack = 0x80000000 | error if error else 0x80010000
        check("OPEN response", self.io, [(0x800DC834, ip.ACK, True, ack)])
        check("channel opened", (self.u32(ip.STATE + 8), self.count(4), self.count(6)),
              (0, 0, 0) if error else (1, 1, 1))
        if error:
            check("no rejected allocations", 0x800F45AC in self.path, False)
            return
        sizes = tuple(self.observed[pc][0][4] for pc in (0x8010B9EC, 0x8010BA00))
        check("dynamic pools", self.path.count(0x800F45AC), 8)
        check("chosen channel", self.read(OPEN + 4, 1), bytes([ip.CHANNEL]))
        self.pump(0x8340, 0x20, 0x80042594)
        return sizes

    def start(self, blocks, error=0, index=0):
        start, frame = ip.commands(blocks)
        for address, data in ((ip.START, start), (ip.PICTURE, frame), (ip.BASEBAND, blocks.baseband),
                              (ip.STREAM, blocks.stream), (ip.PARAMS, blocks.params)):
            self.put(address, data)
        self.put(ip.PICTURE + 0x34, ip.bus(index) if index else 0)
        self.put(NAL_INDEX, b"\xA5" * 256)
        self.call(ip.DISPATCH, ip.MANAGER, ip.START, end=cxd.SENTINEL if error else ip.REPORT,
                  via=(0x80116378, 0x80118C98, 0x800DC834))
        check("START response", self.io, [(0x800DC834, ip.ACK, True, 0x80000000 | error)])
        check("START primary", self.validation_returns, [error & ~0x700 if error < 0x3800 else 0])
        if error:
            check("no rejected start", (self.count(4), self.count(6), self.u32(ip.STATE + 8)), (0, 1, 1))
            return
        check("START dependent", (self.reg(6), self.reg(7)), (0, 0))
        check("driver geometry", self.read(ip.CACHE + 8, 8), blocks.baseband[12:20])
        check("configuration created", 0x800EEDC4 in self.path, True)
        check("AVC mode lookup", 0x800E77B0 in self.path, True)
        early = blocks.stream[0x35] == 40
        check("configuration timing", (self.count(4), 0x800EDBB0 in self.path), (2 if early else 0, early))
        if index % 64:
            check("index control uses late send", early, False)
            self.call(ip.DISPATCH, ip.MANAGER, ip.PICTURE, via=(0x80116F1C, 0x800DC834))
            check("picture index rejection", self.io, [(0x800DC834, ip.ACK, True, 0x80003F00)])
            check("no rejected picture", (self.count(4), self.count(6)), (0, 2))
            return
        if not early:
            self.call(ip.DISPATCH, ip.MANAGER, ip.PICTURE,
                      via=(0x80119420, 0x800E62A0, 0x800EE434, 0x800EDBB0, 0x800EDC48))
            check("picture response", self.io, [(0x800DC834, ip.ACK, True, 0x80000000)])
        body = self.read(self.message(4, 0x8342, 0xA8), 0xA8)
        check("AVC VUI bytes", body[0x48:0x4B], blocks.stream[0x3E:0x41])
        for offset, value in ip.venc_fields(blocks).items():
            check(f"AVC body +{offset:#x}", body[offset], value)
        self.pump(0x8342, 0xA8, 0x80043100)
        for q in (5, 8, 9, 10, 12, 14):
            check(f"queue {q} AVC body", self.read(self.message(q, 0x8342, 0xA8, 1), 0xA8) == body, True)
        self.pump(0x8345, 0x4C, 0x800433C8)
        return body

    def configure(self, blocks, body, *, advance=True):
        """Use the picture's timing and, separately, additional original clock outputs."""
        self.call(ip.DISPATCH, ip.MANAGER, ip.PICTURE,
                  via=(0x80119420, 0x800E62A0, 0x800EE434, 0x800EDF74))
        check("timing picture", self.io, [(0x800DC834, ip.ACK, True, 0x80000000)])
        fields = 2 - blocks.baseband[0]
        clocks = [args[:2] for args in self.observed[0x800EDF74]]
        check("timing source", clocks, [(ADAPTOR, ip.CHANNEL)] * fields)
        ticks = fields * (1 + leading_pictures(body) if advance else 1)
        times = []
        state = self.read(ip.STATE, 0x688)
        for i in range(ticks):
            if i >= fields:
                # Standalone clock calls. No additional PICTURE dispatch,
                # RX completion, or manager state change is assumed.
                self.call(0x800EDF74, *clocks[0], via=(0x80031938, 0x80169670))
            times.append(self.read(self.message(4, 0x8346, 0x20) + 20, 12))
            self.pump(0x8346, 0x20, 0x80043714)
        check("manager unchanged during clock replay", self.read(ip.STATE, 0x688) == state, True)
        check("increasing clock", all(word(a) < word(b) for a, b in zip(times, times[1:])), True)
        opened = [(0x8340, 0x20), (0x8342, 0xA8)]
        self.task(10, opened, (0x8003DE5C, 0x8003E07C, 0x8007D54C, 0x800992F8))
        env = self.u32(self.observed[0x8004193C][-1][0] + 12)
        self.task(14, opened, (0x80022980, 0x8002312C, 0x8007915C, 0x800739F0))
        header = self.observed[0x80024188][-1][0]
        self.task(8, opened + [(0x8345, 0x98)] + ticks * [(0x8346, 0x2C)],
                  (0x8001B8D4, 0x8006FE78, 0x8006FEF0, 0x80019608, 0x800198D4))
        check("progressive GOP", 0x80070864 in self.path, fields == 1)
        gop = self.observed[0x8001FAFC][-1][0]
        check("GOP timing bound", self.read(self.u32(gop + 0x9B4) + 4, 12), times[-1])
        check("GOP copy", self.read(gop + 0x88, 104) == body[0x2C:0x94], True)

        pictures = 1 if blocks.stream[0x35] == 40 else 2
        picture = [(0x8306, 0x90)] + fields * [(0x8316, 0x28)]
        job = self.message(6, 0x8316, 0x28, 3)
        arg = self.read(job, 0x28)
        self.task(6, [(0x8300, 0x14), (0x8306, 0x90)] + pictures * picture,
                  (0x800FFB48, 0x80101E20, 0x8010368C, 0x801148B4, 0x80104790,
                   0x801020C8, 0x80103E34, 0x801037C8))
        controller, _, ptr, _, _ = self.observed[0x80103E34][0]
        check("VBB argument", ptr, job)
        check("queued RX count", self.count(7), 1 + pictures * fields)
        init = self.dereference(self.u32(self.message(7, 0x8302, 0x1C) + 0x18))
        w, h = struct.unpack_from("<II", blocks.baseband, 12)
        check("VBB macroblocks", pair(self.read(init + 8)), (up(w, 16) // 16, up(h, 16) // 16))
        check("VBB groups", self.u32(init + 12), grid(w, h, blocks.baseband[0])[0])
        driver = self.message(7, 0x8320, 0x1C, 1)
        request = self.dereference(self.u32(driver + 0x18))
        rx = struct.unpack("<11I", self.read(request, 44))
        check("queued geometry", rx, ip.rx_words(blocks, 0, normalized=False))
        pending = self.u32(controller + 0x328)
        check("pending VBB", (self.u32(controller + 0x32C), self.read(pending, 20)),
              (pictures * fields, arg[:20]))
        return env, header, GopInputs(gop, fields, controller, pending, pictures * fields, arg, tuple(times))

    def dereference(self, handle):
        check("guest pool handle", 0x802F0000 <= handle < 0x80310000 or 0x8019E740 <= handle < 0x801A9000, True)
        return cxd.IMAGE_BASE + self.u32(handle + 4)

    def gop_packets(self, inputs, body):
        """Unit replay from the pending VBB descriptor. No RX completion."""
        gop, fields = inputs.gop, inputs.fields
        fifo, state = self.u32(gop + 0x14), self.u32(gop + 0xA0C)
        phases = []
        expected = [3] * (leading_pictures(body) * fields) + [0]
        for i in range(len(expected)):
            descriptor = inputs.pending + i * 24
            if i >= inputs.count:
                # At most one extra first field or frame. Keep the actual
                # descriptor arguments and replace only its clock input.
                check("extra picture", (i, i % fields), (inputs.count, 0))
                descriptor = 0x82110000
                arg = inputs.job[:20] + inputs.times[i] + inputs.job[32:]
                self.put(descriptor, arg[:20] + bytes(12))
                self.put(descriptor + 0x40, arg)
                self.call(0x80103E34, inputs.controller, descriptor, descriptor + 0x40,
                          via=(0x8010407C, 0x8011E844))
            handle = self.u32(descriptor + 0x14)
            pic = self.dereference(handle)
            check("picture time", self.read(pic + 0x60, 12), inputs.times[i])
            check("picture field", (self.u32(pic + 8) >> 16) & 3, 3 if fields == 1 else i % fields + 1)
            check("new picture mask", (self.read(pic + 0x184, 1), self.u32(pic + 0x188)), (b"\0", 0))
            self.call(0x80016410, fifo, descriptor)
            state = self.call(0x80019FD4, state, gop,
                              via=(0x80016974, 0x8001A774 if i % fields else 0x8001A214,
                                   0x800125F0, 0x80013B48, 0x8007002C, 0x80120108))
            if i == 0:
                check("GOP controller", self.observed[0x800702BC][0][0], gop + 0x18)
                check("GOP selectors", self.read(gop + 0x18 + 0x32, 4), body[0x5E:0x61] + body[0x62:0x63])
            packet = self.message(5, 0x8313, 0x18, i + 2)
            check("picture forwarded", self.u32(packet + 0x14), handle)
            check("FIFO consumed", self.u32(fifo + 0x1B0), 0)
            role = (self.u32(pic + 0x28) >> 15) & 7
            phases.append(role)
            attached = self.u32(pic + 0x188)
            check("configuration mask", (self.read(pic + 0x184, 1)[0], bool(attached)), (int(role == 0), role == 0))
            if attached:
                check("GOP roles", phases, expected)
                check("GOP attachment", self.read(self.dereference(attached) + 0x14, 104) == body[0x2C:0x94], True)
                check("attachment writer", 0x80013CD4 in self.path, True)
                return packet, pic, phases
        raise Mismatch(f"no AVC attachment in {phases}")

    def control(self, env, packet, pic, body, header, *, alternate=False):
        # The controller is run independently on the metadata at queue 5.
        # No message is sent to queue 10 by the harness. The actual consumer
        # at 0x8003ec18 uses the same slot and environment fields.
        ctrl = self.u32(env + 0x8EA0)
        method = self.u32(self.u32(ctrl) + 0x10)
        check("controller slot", method, 0x800367E0)
        self.call(method, ctrl, packet, env + 0x942C, self.read(env + 0x9428, 1)[0],
                  via=(0x8007D7A4, 0x8009938C, 0x800999F0, 0x80099C74, 0x8009C28C,
                       0x8009A77C, 0x80038104, 0x80036B4C, 0x80037368, 0x80125408))
        check("other header path", self.path.count(0x80099AC4), int(alternate))
        [(_, out, source, _, _)] = self.observed[0x8007D7A4]
        check("controller picture", source, pic)
        calls = [tuple(body[0x2E:0x30])]
        if alternate:
            calls.append((67, 44))
            check("update order", self.path.index(0x80099C74) < self.path.index(0x80099AC4), True)
        check("geometry unpacked", [args[1:3] for args in self.observed[0x8009C28C]], calls)
        check("per-picture NAL index", self.u32(out + 0xBDC), self.u32(packet + 12))
        [(_, es, value, _, _)] = self.observed[0x8014C948]
        check("ES location", es, out + 0xB20)
        expected = self.u32(out + 0xC70)
        if self.read(out + 0xAF4, 1) == b"\0":
            expected += self.u32(out + 0xF70)
        check("ES span input", value, expected)
        check("ES range and span", struct.unpack("<5I", self.read(es, 20)),
              (*BANKS[2], BANKS[2][0], 0xC00, es_span(value)))
        check("next MBP item", self.u32(self.message(12, 0x8307, 24, 2) + 20), out)
        self.task(12, [(0x8340, 0), (0x8342, 0xA8), (0x8307, 24)],
                  (0x80027E70, 0x80027FE0, 0x800281D8, 0x80024CB0, 0x80024C2C, 0x80024EBC))
        check("queue 21 pointer", self.u32(self.message(21, 0x8307, 24) + 20), out)
        ptr = self.receive(14, 0x8321, 24)
        check("queue 14 pointer", self.u32(ptr + 12 + 20), out)
        self.call(0x80024188, header, ptr, via=(0x8002342C, 0x80023560, 0x80079230, 0x800793A4))
        self.release(14)
        manager = header + 8
        ring = self.u32(manager + 12)
        check("header parameters", (self.u32(ring + 0x68), self.u32(self.u32(ring + 0x64))), (1, out))
        check("no completion supplied", self.count(14), 0)
        check("next header dispatcher", self.u32(0x80172274 + 4), 0x80024228)
        check("next header slot", self.u32(self.u32(self.u32(header + 0x1BB4)) + 0x1C), 0x800237F0)
        return manager, out

    def es_controls(self, env):
        """Repeat the installed ES method without a fresh channel or another picture."""
        es = self.u32(self.u32(env + 0x8EA0) + 0x4620)
        method = self.u32(self.u32(es) + 0x1C)
        check("ES allocation method", method, 0x8014C948)
        check("first cursor consumed", self.read(es + 0x14, 1), b"\0")
        for value in (0, 8192, 9999, 10000, 10001, 16383, 16384, 16385, 0x601893, 0x2000000):
            target = 0x82130000
            self.put(target, b"\xA5" * 24)
            self.call(method, es, target, value, via=(0x8014C980, 0x8014CA34))
            check("subsequent ES arguments", struct.unpack("<6I", self.read(target, 24)),
                  (*BANKS[2], sum(BANKS[2]), 0xC00, es_span(value), 0xA5A5A5A5))

    def mbp_boundaries(self, env, out):
        """Check later ES calls and two driver failures in independent windows."""
        snapshot = self._ram()
        pages = (0x1F048000, 0x1F072000)
        for pa in pages:
            self.uc.mem_map(pa, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        try:
            self.es_controls(env)
            self.restore_pages(snapshot)
            self.run_task(21, (0x80109E90,), end=ip.ASSERT, expected_io=[])
            check("uninitialized driver", (self.reg(31), self.reg(6)), (0x80109ED8, 0xDE))
            check("no result", (self.count(21), self.count(14), self.u32(out + 0xD4C)), (1, 0, 0))

            # Separate INIT adaptor with the same validated arguments and
            # the diagnostic ring at its original base. The port stays zero.
            self.restore_pages(self.initial)
            self.put(0x80671E90, 0x80671E98)
            self.call(0x800EFE98, ADAPTOR + 0x2552, INIT, via=(0x800EFF20,))
            self.message(21, 0x8300, 12)
            setup = [(0x801091E8, 0xBE0000AC, False, 0), (0x8010B43C, 0xBF048020, True, 0x22),
                     (0x8010B440, 0xBF073600, True, 2), (0x8010B444, 0xBF073604, True, 2),
                     (0x8010B44C, 0xBF073608, True, 2)]
            self.run_task(21, (0x80108B94, 0x8010B278, 0x8010B1E4), end=ip.ASSERT,
                          expected_io=setup + [(0x8010B204, 0xBF072010, False, 0)] * 256)
            check("MBP readiness assertion", (self.reg(31), self.reg(6)), (0x8010B270, 0x32))
        finally:
            self.restore_pages(snapshot)
            for pa in pages:
                self.uc.mem_unmap(pa, 4096)

    def write(self, manager, out, *, serialize=True, controls=False):
        """Use the address supplied by the independent IMG2 replay."""
        ctrl = self.u32(manager + 0x1AD8)
        vtable = self.u32(ctrl)
        check("active header vtable", vtable, 0x8019948C)
        method = self.u32(vtable + 16)
        check("active header method", method, 0x800792A8)
        length_prefix = bool(self.u32(out + 0x988) & 0x10000)
        writer, commit = (0x80079E90, 0x8007ABA4) if length_prefix else (0x800793AC, 0x8007A934)
        check("missing output address", self.u32(out + 0xD4C), 0)
        reserve = self.u32(out + 0xB2C)
        check("header reserve", 0 < reserve <= 4096 and reserve % 64 == 0, True)
        if serialize:
            address = self.mbp.destination(out, self.read(out, 0x1140), controls=controls)
            self.put(out + 0xD4C, address)
            destination = word(address)
            bank = (destination - reserve) & ~0xFFFFF
            limit = destination - bank - WINDOW
            check("MBP destination in aperture", reserve <= limit <= 4096, True)
            self.put(OUTPUT_PA, b"\xA5" * 4096)
        # Map only the header writer's low aperture for this call. The other
        # CPU windows retain Unicorn's ordinary MIPS address translation.
        self.uc.ctl_set_tlb_mode(uc.UC_TLB_VIRTUAL)
        self.uc.ctl_flush_tb()
        try:
            self.call(method, ctrl, manager, end=cxd.SENTINEL if serialize else commit,
                      via=(writer, 0x80071C38, 0x80074250))
        finally:
            self.uc.ctl_set_tlb_mode(uc.UC_TLB_CPU)
            self.uc.ctl_flush_tb()
        sps_len = self.u32(manager + 0x1AF0)
        check("SPS size", 5 <= sps_len <= 0x304, True)
        check("VUI dispatch", self.path.count(0x800718F0), (self.u32(out + 0x14) >> 30) & 1)
        sps = self.read(ctrl + 0x70, sps_len - 4)
        check("SPS object", self.observed[0x80071C38][0][:2], (ctrl + 0x6C, out))
        if not serialize:
            check("no output stores", self.io, [])
            return sps, b""
        check("output bank", self.io, [(commit + 0x50, 0xBE000068, True, bank)])
        n = self.u32(manager + 0x1B14)
        check("header length", 0 < n <= reserve, True)
        page = self.read(OUTPUT_PA, 4096)
        check("outside header", page[:limit - n] + page[limit:] == b"\xA5" * (4096 - n), True)
        return sps, page[limit - n:limit]

    def alternate(self, packet, blocks):
        """Test the +0x84 update separately, using the original attachment writer."""
        self.create(packet)
        body = self.start(blocks)
        env, header, inputs = self.configure(blocks, body)
        descriptor, picture, _ = self.gop_packets(inputs, body)
        update = bytearray(60)
        update[0x11:0x14] = bytes([67, 44, 1])
        update[0x31:0x36] = bytes([255, 17, 19, 4, 0])
        struct.pack_into("<HI", update, 0x36, 1001, 60000)
        self.put(0x82220000, bytes(update))
        self.call(0x80014D9C, descriptor, 0x82220000, via=(0x80014E84, 0x80014EE8, 0x800148C4))
        check("extra mask", self.read(picture + 0x184, 1), b"\x0B")
        base = self.dereference(self.u32(picture + 0x188))
        check("alternative payload", self.read(base + 0x84, 60), bytes(update))
        manager, out = self.control(env, descriptor, picture, body, header, alternate=True)
        sps, data = self.write(manager, out)
        [unit] = [u for _, kind, _, u in unpack_headers(data, bool(self.u32(out + 0x988) & 0x10000)) if kind == 7]
        check("alternative serialized SPS", unit == sps, True)
        fields = decode_sps(unit)
        check("alternate update", (fields["visible"], fields["extended_sar"]), ((1080, 720), (17, 19)))
        self.emitted_sps[sha256(unit).hexdigest()] = unit
        return fields

    def mes(self, blocks, phases, *, available=True):
        """Independent MES trace. Stop after the first command or its readiness assertion."""
        tags = [(0x8340, 0x20), (0x8342, 0xA8)] + [(0x8313, 0x18)] * len(phases)
        self.task(5, tags, (0x80059E80, 0x80058F74))
        self.task(9, tags, (0x8002D418, 0x8002DBF4))
        message = self.message(11, 0x8307, 0x44, 1)
        w, h = struct.unpack_from("<II", blocks.baseband, 12)
        tiles, mbs = grid(w, h, blocks.baseband[0])
        check("MES grid", struct.unpack("<2I", self.read(message + 0x18, 8)), (tiles, mbs))
        ready = 0x80000001 if available else 0
        self.put(ip.VBB + 0x3500, ready)
        self.run_task(11, (0x800302B4, 0x800303FC, 0x8002CC90),
                      end=TASK_END[11] if available else ip.ASSERT, visits=2 if available else 1)
        check("MES readiness", self.io[0], (0x8002CCB0, ip.VBB + 0x3500, False, ready))
        if not available:
            check("MES assertion", (self.reg(6), self.reg(31), len(self.io)), (0x73, 0x8002CD70, 1))
            return None
        check("MES writes", self.io[2:4], [(0x8002CCE4, ip.VBB + 0x3504, True, tiles),
                                          (0x8002CCF0, ip.VBB + 0x3508, True, mbs)])
        check("MES destinations", [a - ip.VBB for _, a, wr, _ in self.io if wr],
              [0x3500, 0x3504, 0x3508, 0x350C, 0x3510, 0x3518, 0x3514, 0x351C,
               0x3520, 0x3524, 0x3528, 0x357C])
        return [self.u32(ip.VBB + reg) for reg in (0x3504, 0x3508)]


def unpack_headers(data, length_prefix):
    """Independently split the short output buffer, before looking at its index."""
    result = []
    pos = 0
    while pos < len(data):
        prefix = data[pos:pos + 4]
        if length_prefix:
            end = pos + 4 + int.from_bytes(prefix, "big")
        else:
            check("Annex B prefix", prefix, b"\0\0\0\1")
            following = data.find(prefix, pos + 4)
            end = len(data) if following < 0 else following
        check("NAL extent", pos + 4 < end <= len(data), True)
        unit = data[pos + 4:end]
        check("NAL forbidden bit", unit[0] >> 7, 0)
        kind = unit[0] & 31
        if kind == 6 and len(unit) < 2:
            raise Mismatch("empty SEI")
        result.append((pos, kind, unit[1] if kind == 6 else 0, unit))
        pos = end
    check("NAL count", 0 < len(result) < 16, True)
    return result


def verify_index(index, headers, size):
    expected = bytearray(struct.pack("<I", len(headers)))
    for offset, kind, payload, _ in headers:
        expected += struct.pack("<3I", offset, kind, payload)
    expected += struct.pack("<I", size)
    check("NAL index and unused tail", index == expected.ljust(256, b"\xA5"), True)


def decode_sps(nal):
    """Read only the observed AVC subset, through VUI aspect ratio."""
    check("SPS header", 4 < len(nal) <= 0x300 and nal[0] & 0x9F == 7, True)
    rbsp = bytearray()
    zeros = 0
    for i, value in enumerate(nal[1:], 1):
        if zeros == 2:
            if value == 3:
                check("emulation prevention", i + 1 < len(nal) and nal[i+1] <= 3, True)
                zeros = 0
                continue
            check("unescaped SPS", value > 2, True)
        rbsp.append(value)
        zeros = zeros + 1 if value == 0 else 0
    bits = "".join(f"{value:08b}" for value in rbsp)
    pos = 0

    def read(n=1):
        nonlocal pos
        if pos + n > len(bits):
            raise Mismatch("truncated SPS")
        pos += n
        return int(bits[pos-n:pos], 2)

    def ue():
        count = 0
        while not read():
            count += 1
            if count > 31:
                raise Mismatch("oversized SPS code")
        return (1 << count) - 1 + (read(count) if count else 0)

    profile = read(8)
    check("AVC profile", profile in (77, 100, 122), True)
    read(8)  # constraint flags
    level = read(8)
    ue()  # seq_parameter_set_id
    chroma, depth = 1, 8
    if profile != 77:
        chroma = ue()
        check("chroma_format_idc", chroma in (1, 2), True)
        depth = ue() + 8
        check("matching chroma depth", ue() + 8, depth)
        read()  # qpprime_y_zero_transform_bypass_flag
        check("SPS scaling matrix", read(), 0)
    ue()  # log2_max_frame_num_minus4
    poc = ue()
    if poc == 0:
        ue()
    elif poc != 2:
        raise Mismatch(f"unverified pic_order_cnt_type {poc}")
    ue()  # max_num_ref_frames
    read()  # gaps_in_frame_num_value_allowed_flag
    columns, rows = ue() + 1, ue() + 1
    frame_only = read()
    if not frame_only:
        read()
    read()  # direct_8x8_inference_flag
    crop = tuple(ue() for _ in range(4)) if read() else (0, 0, 0, 0)
    vui = read()
    aspect = read(8) if vui and read() else None
    extended = (read(16), read(16)) if aspect == 255 else None
    scale = 2 - frame_only
    width = 16 * columns - 2 * (crop[0] + crop[1])
    height = scale * (16 * rows - (2 if chroma == 1 else 1) * (crop[2] + crop[3]))
    check("visible extent", min(width, height) > 0, True)
    return {"profile": profile, "level": level, "chroma": chroma, "depth": depth,
            "coded": (16 * columns, 16 * rows * scale), "frame_only": frame_only,
            "crop": crop, "visible": (width, height), "vui": vui, "aspect_idc": aspect,
            "extended_sar": extended}


def verify_sps(blocks, sps):
    fields = decode_sps(sps)
    b, stream = blocks.baseband, blocks.stream
    w, h = struct.unpack_from("<II", b, 12)
    factor = 2 - b[0]
    profile, level, chroma, depth = stream[0x17:0x1B]
    idc = stream[0x3E] if stream[0x1F] and stream[0x3D] & 1 else None
    bottom = (-h % 16) // (2 if chroma == 1 else 1)
    check("decoded SPS", fields, {
        "profile": profile, "level": level, "chroma": chroma, "depth": 8 + 2 * depth,
        "coded": (up(w, 16), factor * up(h, 16)), "frame_only": b[0],
        "crop": (0, (-w % 16) // 2, 0, bottom), "visible": (w, h * factor),
        "vui": stream[0x1F], "aspect_idc": idc,
        "extended_sar": tuple(stream[0x3F:0x41]) if idc == 255 else None,
    })
    return fields


def follow(v, packet, blocks, *, index=0, serialize=True, mes_ready=True, check_mbp=False):
    """Run one complete CPU contract, returning only measurements and digests."""
    sizes = v.create(packet)
    body = v.start(blocks, index=index)
    env, header, inputs = v.configure(blocks, body)
    descriptor, pic, phases = v.gop_packets(inputs, body)
    check("picture side buffer", v.u32(descriptor + 12), ip.bus(index) if index else 0)
    # Neither branch can affect the inputs to the other. The controller
    # replay never resumes the MES task or assumes its operation completed.
    before_mes = v._ram()
    mes = v.mes(blocks, phases, available=mes_ready)
    v.restore_pages(before_mes)
    manager, out = v.control(env, descriptor, pic, body, header)
    if check_mbp:
        v.mbp_boundaries(env, out)
    length_prefix = bool(v.u32(out + 0x988) & 0x10000)
    check("framing", int(length_prefix), blocks.stream[1])
    sps, data = v.write(manager, out, serialize=serialize, controls=check_mbp)
    geometry = verify_sps(blocks, sps)
    nal_offsets = []
    if serialize:
        units = unpack_headers(data, length_prefix)
        nal_offsets = [(pos, kind, subtype) for pos, kind, subtype, _ in units]
        check("reported NALs", [args[2:4] for args in v.observed[0x80074250]],
              [unit[1:3] for unit in units])
        check("serialized SPS", [unit for _, kind, _, unit in units if kind == 7] == [sps], True)
        v.emitted_sps[sha256(sps).hexdigest()] = sps
        check("prefix order", [item[1] for item in units[:3]], [7, 8, 9] if length_prefix else [9, 7, 8])
        if index:
            verify_index(v.read(index, 256), units, len(data))
    if not index:
        check("no side output", v.read(NAL_INDEX, 256) == b"\xA5" * 256, True)
    return {
        "channel": pair(packet, 8), "frame_multi_bytes": sizes,
        "xywh_pitch": struct.unpack_from("<5I", blocks.baseband, 4),
        "input": blocks.baseband[0x48], "stream_35": blocks.stream[0x35],
        "timing_bounds": [word(t) for t in inputs.times], "pending_pictures": inputs.count,
        "es_base_capacity_cursor_reserve_span": struct.unpack("<5I", v.read(out + 0xB20, 20)),
        "mbp_destination": v.u32(out + 0xD4C),
        "gop_roles": phases, "mes_3504_3508": mes, "sps": geometry,
        "avc_body_sha256": sha256(body).hexdigest(),
        "sps_sha256": sha256(sps).hexdigest(), "sps_bytes": len(sps),
        "framing": "length" if length_prefix else "start-code",
        "headers_sha256": sha256(data).hexdigest() if data else None,
        "headers_bytes": len(data), "nal_offset_type_subtype": nal_offsets,
        "index_enabled": bool(index),
    }


class Experiment:
    def __init__(self, avcam, vcd):
        self.arm = Channel(avcam)
        self.yc = ip.RecordingPin(avcam)
        self.yc.cpu.mem_write(self.yc.SFMC + 0x3C0, struct.pack("<I", BANKS[2][0]))
        self.v = Codec(vcd)

    def inputs(self, seed, size, *, active=None, profile=0, sfmc=None):
        """Keep open dimensions, the independent YC request and the pool sizes separate."""
        a = self.arm
        kind, row, ch_kind, ch_row, config = a.select(seed, size)
        check("AVC and channel match stages", kind, ch_kind)
        selection = (kind, row, ch_row)
        if config is None:
            return selection, None, None
        packet = a.packet(config)
        if sfmc is None:
            request, shape, fmt = self.yc.request(*(active or size), None, profile=(profile, 0))
        else:
            shape, fmt = sfmc, 3
            request = a.sfmc(1, 0, shape)
        coding = word(a.avc[seed], 16)
        blocks = a.start_picture(a.avc[row], fmt, request, shape, coding, 1 - coding)
        check("ARM aspect triplet", blocks.stream[0x3E:0x41], a.avc[row][0x56:0x59])
        a.picture_index()
        return selection, packet, blocks

    def verify_images(self):
        for a in (self.arm, self.yc):
            check("ORIL code", a.cpu.mem_read(ip.AV_BASE, 0x820000) == a.image[:0x820000], True)
        v = self.v
        check("VCD code and dispatch tables", v.read(cxd.IMAGE_BASE, 0x19DD00) == v.raw[:0x19DD00], True)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# Cover every AVC table height at 3:2, including the odd width at height 270.
HEIGHTS = (180, 270, 360, 480, 540, 720, 1080, 2160)
DIMENSIONS = ((3840, 2160), (1920, 1080), (1280, 720), (4096, 2160), (2048, 1080), (1440, 1080),
              *((3 * h // 2, h) for h in HEIGHTS),
              (1620, 540), (2160, 720), (3240, 1080),  # full 3:2 frame from two fields
              (1920, 1280), (3840, 2560), (3072, 2048), (1996, 1332), (1998, 1332), (6000, 4000))


def matrix(exp, reverse=False):
    """Replay once per identical packet and ARM block pair. Keep the seed mapping."""
    check("all AVC heights", sorted({pair(row, 4)[1] for row in exp.arm.avc}), list(HEIGHTS))
    seen, rejects, odd, results = {}, set(), set(), {}
    for size in ([None, *DIMENSIONS][::-1] if reverse else [None, *DIMENSIONS]):
        label = "row" if size is None else "%dx%d" % size
        counts, lookup, visible, channels, seeds = Counter(), Counter(), Counter(), Counter(), []
        aspects = Counter()
        for seed in sorted(range(AVC_COUNT), reverse=reverse):
            dims = size or pair(exp.arm.avc[seed], 4)
            try:
                selection, packet, blocks = exp.inputs(seed, dims)
                kind, avc_index, _ = selection
                lookup[kind] += 1
                if packet is not None:
                    channels["%dx%d" % pair(packet, 8)] += 1
                if size is None:
                    check("seed row", avc_index, seed)
                if packet is None:
                    verdict, receipt = "no_row", None
                elif pair(packet, 8)[1] > 2160:
                    if packet not in rejects:
                        exp.v.create(packet, 0x3402)
                        rejects.add(packet)
                    verdict, receipt = "create_3402", None
                elif dims[0] % 2:
                    if (packet, blocks) not in odd:
                        exp.v.create(packet)
                        exp.v.start(blocks, 0x3706)
                        odd.add((packet, blocks))
                    verdict, receipt = "start_3706", None
                else:
                    key = (packet, blocks)
                    if key not in seen:
                        seen[key] = follow(exp.v, packet, blocks)
                        exp.verify_images()
                    receipt = seen[key]
                    verdict = "frame" if blocks.baseband[0] else "fields"
                    sps = receipt["sps"]
                    visible["%dx%d" % sps["visible"]] += 1
                    sar = sps["extended_sar"]
                    aspect = "extended %d:%d" % sar if sar else str(sps["aspect_idc"])
                    aspects[f"{verdict} idc {aspect}"] += 1
                seeds.append((seed, selection, verdict, digest(receipt)))
                counts[verdict] += 1
            except Mismatch as error:
                raise Mismatch(f"{label} seed {seed}: {error}") from error
        results[label] = {"selection": dict(lookup), "outcome": dict(counts), "aspect": dict(aspects),
                          "create_sizes": dict(channels), "sps_visible": dict(visible),
                          "seed_results_sha256": digest(sorted(seeds))}
    return {"by_size": results, "unique_header_inputs": len(seen), "unique_create_errors": len(rejects),
            "unique_start_errors": len(odd),
            "extra_clock": sum(len(r["timing_bounds"]) > 2 - r["sps"]["frame_only"] for r in seen.values()),
            "extra_picture": sum(len(r["gop_roles"]) > r["pending_pictures"] for r in seen.values()),
            "framing": dict(Counter(r["framing"] for r in seen.values())),
            "stream_35": dict(Counter(r["stream_35"] for r in seen.values())),
            "unique_sps": len({r["sps_sha256"] for r in seen.values()})}


def controls(exp):
    v = exp.v
    shape = (3240, 2160)
    _, packet, blocks = exp.inputs(0, shape)
    sizes = {}
    for w, h in ((95, 96), (96, 95), (96, 96), (4096, 2160), (4097, 2160), (3840, 2161),
                 (1620, 1080), (1920, 1280), (1996, 1332), (3072, 2048), (3240, 2160),
                 (3241, 2159), (3840, 2160), (3840, 2560), (6000, 4000)):
        # Change only the two halfwords of a separate CREATE argument.
        data = bytearray(packet)
        struct.pack_into("<HH", data, 8, w, h)
        error = 0x3401 if not 96 <= w <= 4096 else 0x3402 if not 96 <= h <= 2160 else 0
        limits = v.create(bytes(data), error)
        sizes[f"{w}x{h}"] = hex(error) if error else limits
        if not error:
            for i, size in enumerate(limits):
                for delta in (-1, 0):
                    test = bytearray(data)
                    struct.pack_into("<I", test, 0x1C + i * 8, size + delta)
                    observed = v.create(bytes(test), 0xFF6001 + i if delta else 0)
                    if delta == 0:
                        check("exact minimum", observed, limits)
    check("channel cost", sizes["3840x2160"], (68_452_352, 5_373_952))
    check("direct size cost", sizes["3240x2160"], (58_195_968, 4_653_056))
    for dims, error in (((6000, 4000, 0, 0, 6016), 0x3706),
                        ((3241, 2160, 0, 0, 3264), 0x3706), ((3240, 2161, 0, 0, 3264), 0x3707),
                        ((3240, 2160, 0, 0, 3248), 0x3708), ((3240, 2160, 26, 6, 3264), 0x3708)):
        _, command, test = exp.inputs(0, shape, sfmc=dims)
        v.create(command)
        v.start(test, error)
    v.create(packet)
    v.start(blocks.control(stream={1: 2}), 0x3802)
    for offset in range(1, 64):
        v.create(packet)
        v.start(blocks, index=NAL_INDEX + offset)

    # Isolate the actual manager limit and first timing bound.
    v.create(packet)
    body = v.start(blocks)
    _, _, inputs = v.configure(blocks, body, advance=False)
    gop, pending = inputs.gop, inputs.pending
    check("manager in flight", (v.u32(ip.STATE + 0x62C), v.u32(ip.STATE + 0x618)), (2, 0))
    for i, tag in enumerate([0x340, 0x343] * 3):
        v.message(4, tag, 24, i)
    reports = v.read(v.head(4), 6 * 0x104)
    v.call(ip.DISPATCH, ip.MANAGER, ip.PICTURE, via=(0x80119420, 0x800E2CBC, 0x800DE984, 0x800DC834))
    check("queued PICTURE response", v.io, [(0x800DC834, ip.ACK, True, 0x80000000)])
    check("third picture queued", (v.u32(ip.STATE + 0x618), v.count(4), v.count(6)), (1, 6, 0))
    check("pending reports unchanged", v.read(v.head(4), 6 * 0x104) == reports, True)
    check("queued command", v.read(ip.STATE + 12, 64), v.read(ip.PICTURE, 64))
    check("no immediate processing", 0x800E62A0 in v.path, False)
    fifo, state = v.u32(gop + 20), v.u32(gop + 0xA0C)
    timestamps = []
    for i in range(2):
        desc = pending + i * 24
        pic = v.dereference(v.u32(desc + 20))
        timestamps.append(v.u32(pic + 0x60))
        v.call(0x80016410, fifo, desc)
        state = v.call(0x80019FD4, state, gop, via=(0x80016974,))
        check("timing control", (v.u32(fifo + 0x1B0), v.count(5), 0x800125F0 in v.path), (i, 3, i == 0))
    check("picture timestamps", timestamps, [1501, 3003])

    results = {}

    def case(name, seed, requested, *, active=None, profile=0, sfmc=None, stream=None, **options):
        selection, command, source = exp.inputs(seed, requested, active=active, profile=profile, sfmc=sfmc)
        if stream:
            source = source.control(stream=stream)
        measurement = follow(v, command, source, **options)
        exp.verify_images()
        results[name] = dict(seed=seed, requested=requested, selection=selection,
                             stream_controls=stream or {}, **measurement)
        return measurement

    uhd = case("uhd", 0, (3840, 2160))
    baseline = case("3240", 0, shape, check_mbp=True)
    for key, active, original in ((shape, (3840, 2160), uhd), ((3840, 2160), shape, baseline)):
        swapped = case(f"key-{key[0]}-active-{active[0]}", 0, key, active=active)
        check("separate YC size", swapped["headers_sha256"], original["headers_sha256"])
    room = case("uhd-pitch-3968", 0, (3840, 2160), sfmc=(3840, 2160, 0, 0, 3968))
    wider = case("uhd-width-3968", 0, (3840, 2160), sfmc=(3968, 2160, 0, 0, 3968))
    check("UHD pitch", room["headers_sha256"], uhd["headers_sha256"])
    check("UHD active width", wider["sps"]["visible"], (3968, 2160))
    case("3240-index", 0, shape, index=NAL_INDEX)
    case("3240-input6", 0, shape, profile=3)
    case("3240-room", 0, shape, sfmc=(3240, 2160, 0, 0, 3328))
    case("3240-origin24", 0, shape, sfmc=(3240, 2160, 24, 6, 3264))
    case("3240-origin26", 0, shape, sfmc=(3240, 2160, 26, 6, 3328))
    case("3240-no-destination", 0, shape, serialize=False)
    case("3240-mes-clear", 0, shape, mes_ready=False)
    case("3240-start-codes", 0, shape, stream={1: 0}, index=NAL_INDEX)
    case("3240-row37", 37, shape)
    case("3240-ignored-sar", 0, shape, stream={0x3F: 17, 0x40: 19})
    case("3240-extended", 0, shape, stream={0x3E: 255, 0x3F: 17, 0x40: 19})
    case("3240-no-aspect", 0, shape, stream={0x3D: 0})
    case("3240-no-vui", 0, shape, stream={0x1F: 0})
    for name in ("3240-index", "3240-input6", "3240-room", "3240-origin24", "3240-origin26",
                 "3240-mes-clear", "3240-ignored-sar"):
        check(name, results[name]["headers_sha256"], baseline["headers_sha256"])
    for name in ("3240-start-codes", "3240-row37", "3240-no-destination"):
        check(name, results[name]["sps_sha256"], baseline["sps_sha256"])
    for name in ("3240-extended", "3240-no-aspect", "3240-no-vui"):
        check(name, results[name]["sps_sha256"] != baseline["sps_sha256"], True)

    for w in (4080, 4082, 4096):
        case(str(w), 0, (w, 2160))
    for w, h in ((3072, 2048), (3840, 2560), (864, 480), (866, 480), (2048, 128), (2050, 128)):
        case(f"active-{w}x{h}", 0, (3840, 2160), active=(w, h))
    case("hd", 6, (1920, 1080))
    case("active-1920x1280", 6, (1920, 1080), active=(1920, 1280))
    case("1080x720", 84, (1080, 720))
    case("810x540", 127, (810, 540))
    for seed in (6, 43):
        case(f"1620-row{seed}", seed, (1620, 1080))
        case(f"1998-row{seed}", seed, (1920, 1080), active=(1998, 1332))
        pair3 = case(f"1996-row{seed}", seed, (1920, 1080), active=(1996, 1332))
        pair6 = case(f"1996-row{seed}-input6", seed, (1920, 1080), active=(1996, 1332), profile=3)
        check("layout changes pitch", (pair3["xywh_pitch"][4], pair6["xywh_pitch"][4]), (2176, 2048))
        check("layout preserves headers", pair3["headers_sha256"], pair6["headers_sha256"])
    case("fields-420", 68, (1920, 540), active=(1620, 540))
    case("fields-422", 44, (1920, 540), active=(1620, 540))
    case("fields-extended", 76, (1440, 540), active=(1620, 540))
    case("fields-1080", 68, (1620, 1080))
    case("fields-threshold", 44, (1920, 540), active=(1920, 1088))
    case("fields-above", 44, (1920, 540), active=(1920, 1090))
    return {"direct_create": sizes, "index_low_bits_rejected": 63, "gop_timestamps": timestamps,
            "alternate_update": v.alternate(packet, blocks), "examples": results}


def ensure_ready(avcam: Path, vcd: Path) -> Experiment:
    return Experiment(*ip.ensure_ready(avcam, vcd))


def verify(exp, reverse=False):
    results = {"avcam_sha256": ip.AVCAM_SHA256, "vcd_sha256": ip.VCD_SHA256,
               "scope": "Offline ARM, SPU and MBP windows with separate clock and UCP inputs. No pixels or clip.",
               "unicorn": uc.__version__, "controls": controls(exp), "matrix": matrix(exp, reverse)}
    results["emitted_sps"] = {"unique": len(exp.v.emitted_sps), "sha256": digest(sorted(exp.v.emitted_sps))}
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avcam", type=Path, default=ip.DEFAULT_DEV / "nflasha3_unpacked/av-cam.bin")
    parser.add_argument("--vcd", type=Path, default=ip.DEFAULT_DEV / "nflasha15_unpacked/codec/vcd_firmware.bin")
    parser.add_argument("--reverse", action="store_true", help="Run the input matrix in reverse order.")
    args = parser.parse_args(argv)
    try:
        exp = ensure_ready(args.avcam, args.vcd)
        receipt = verify(exp, args.reverse)
    except (Mismatch, OSError, uc.UcError) as error:
        parser.error(str(error))
    print(json.dumps(receipt, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
