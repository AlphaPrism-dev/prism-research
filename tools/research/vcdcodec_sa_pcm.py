"""Measure ILCE-6400 SA1 request-0 PCM scheduling with stereo counters and isolated impulses.

Python harness glue for the E3600028 paired scalar interpreter and the
existing ZIMA PE interpreters. Only the guest reads and produces PCM in
the measured windows. The host checks a separate expected byte stream.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path

from tools.research import vcdcodec_sa_zoom as zoom
from tools.research import zima_codec_pe as codec
from tools.research import zima_dsp_isa as zima
from tools.research.vcdcodec_sa_zoom import (
    CTRL,
    RING,
    RING_PA,
    SHARE,
    Inputs,
    Mismatch,
    check,
    word,
)

BLOCK = 1024
OUT_PA = 0x3C842400
OUT = 0x9C000000
PARAM_SHA = "7c0863a9acb35523c9574763096e140d8f1ecea3180cf9ce02ba81c3c79de913"
# Cumulative bytes offered by the caller, including a final 1024 bytes with request 2.
PACED = (2048, 5120, 9216, 12288, 16384, 19456, 22528, 23552)
BURST = (2047, 2048, 5123, 9216, 14336, 14336, 15360, 17408, 18432, 22528, 23552)
SIX = (2048, 8192, 12288, 16384, 19456, 22528, 23552)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def ensure_ready(directory: Path = zoom.SABIN):
    """Reuse E3600028's exact Minna1, integrated encoder and Zoom NR pins."""
    return zoom.ensure_ready(directory)


def recording(manifest, pin, attempt=1):
    """Verify a retained recording checkpoint. Never read a captured PCM ring."""
    check("attempt number", type(attempt) is int and 1 <= attempt <= 5, True)
    tag = f"c{attempt}record"
    record = json.loads(zoom.pinned(manifest, None, pin))
    if not isinstance(record, dict):
        raise Mismatch("expected one capture object")
    check("finished capture", (bool(record.get("finished")), type(record["exit"]), record["exit"]),
          (True, int, 0))
    matches = [s for s in record["samples"] if s["tag"] == tag]
    check(f"{tag} checkpoint count", len(matches), 1)
    point = matches[0]

    def read(pa, size):
        return zoom.pinned(manifest.parent / f"{tag}-{pa:x}.bin", size, point["hashes"][hex(pa)])

    for pa, name in zoom.HD_FILES.items():
        size, expected = zoom.PINS[name]
        check(name, digest(read(pa, size)), expected)
    header = read(zoom.TABLE, 128)
    check("program tokens", struct.unpack_from("<II", header, 44), (0xFE000200, 0xFE2CB880))
    params = read(zoom.PARAM_PA, 16384)
    check("audio parameters", digest(params), PARAM_SHA)
    share = read(zoom.SHARE_PA, 512)
    check("captured control fields", tuple(word(share, i) for i in (4, 8, 0x194, 0x198, 0x1C4, 0x1C8, 0x1FC)),
          (zoom.PARAM_PA, 0, 5, 0, 9, 1, 0))
    check("captured selector", word(share, 0x1CC) in (0, 1), True)
    check("captured request", word(share, 0x1F8) in (0, 2), True)
    for off in (0x1D0, 0x1E8):
        check("captured ring", struct.unpack_from("<4I", share, off),
              (RING_PA, zoom.CAPACITY, RING_PA, RING_PA))
    return Inputs(header, share, params)


def counters(size):
    """Little-endian 16-bit labels with distinct slopes and signed-boundary crossings."""
    if size < 4 or size % 4:
        raise Mismatch("counters require complete stereo words")
    cycle = b"".join(struct.pack("<HH", (0x7FFE + k) & 65535, (0xFFFF - 3 * k) & 65535)
                     for k in range(min(size // 4, 65536)))
    return (cycle * (size // len(cycle) + 1))[:size]


def impulses(size):
    data = bytearray(size)
    for frame, lane, value in ((0, 0, 0xFFFF), (1, 1, 0x8000), (254, 1, 0xFFFF), (255, 0, 0x8000),
                               (256, 0, 0x7FFF), (257, 1, 0x7FFF), (1023, 0, 0x8000), (1024, 1, 0x8000),
                               (2303, 0, 0x8000), (2304, 1, 0x8000)):
        if frame * 4 + 4 <= size:
            struct.pack_into("<H", data, frame * 4 + lane * 2, value)
    return bytes(data)


@dataclass(frozen=True)
class Transfer:
    """Expected bytes for an ordinary, enabled iteration. Never used as a CPU input."""

    skipped: int
    read: int
    emitted: int
    diagnostic: int


def expected(available, primed):
    if available < 0:
        raise Mismatch("negative input distance")
    blocks = available // BLOCK
    if primed:
        return Transfer(0, blocks * BLOCK, blocks * BLOCK, 0 if blocks in (3, 4) else 4)
    if blocks < 2:
        return Transfer(0, 0, 0, 0)
    return Transfer(max(0, blocks - 5) * BLOCK, min(blocks, 5) * BLOCK, (blocks - 1) * BLOCK, 0)


class RingTrace(zoom.Observed):
    """Record both PCM address ranges in order. All scalar operations use the existing interpreter."""

    def __init__(self, initial):
        super().__init__(initial.ranges)
        check("fresh controller", initial.steps, 0)
        self.regs, self.lr, self.t_flag = initial.regs, initial.lr, initial.t_flag
        self.pc, self.regions, self.mmio_reads = initial.pc, initial.regions, initial.mmio_reads
        self.bus = []

    def pause(self):
        # The largest recorded producer distance requires a long guest memset.
        check("control WAIT", self.run(self.pc, max_steps=1_000_000), "wait")
        check("after WAIT", self.pc, self.path[-1] + 2)
        self.waits.append(self.path[-1])
        return self.path[-1]

    def _find_region(self, addr, size, write):
        if RING <= addr < OUT + 0x1000000:
            check("stereo word access", (size, addr % 4), (4, 0))
        return super()._find_region(addr, size, write)

    def read_u32(self, addr):
        value = super().read_u32(addr)
        if RING <= addr < OUT + 0x1000000:
            self.bus.append((False, addr, value))
        return value

    def write_u32(self, addr, value):
        super().write_u32(addr, value)
        if RING <= addr < OUT + 0x1000000:
            self.bus.append((True, addr, value))


def control(source, *, capacity=8192, output=5120, read=0, write=0, offered=2048):
    """Create distinct synthetic ring ranges. Keep the recording mode and parameter bytes."""
    words = (RING_PA, capacity, RING_PA + read, RING_PA + read, RING_PA + (read + offered) % capacity,
             RING_PA + (read + 2600) % capacity, OUT_PA, output, OUT_PA + write, OUT_PA + write, 0)
    data = bytearray(source.share)
    struct.pack_into("<I", data, 0x1CC, 0)
    struct.pack_into("<11I", data, 0x1D0, *words)
    return Inputs(source.table, bytes(data), source.params)


def start(images, case, *, fill=0xA5, omit=None, writable=False):
    """Schedule original code up to the first service boundary, with no supplied replies."""
    initial, worker = zoom.pair(images, case, fill=fill)
    c = RingTrace(initial)
    # Entry 0 is programmed by the loader. Supply eleven non-matching
    # address descriptors before the two guest-programmed ring windows.
    unused = b"".join(struct.pack("<4I", 1, 0x54000000 + 256 * i, 0x5400007F + 256 * i, 0x8000000 + 256 * i)
                      for i in range(11))
    c.map_region(0x49E10, len(unused), unused, False)
    capacity = word(case.share, 0x1D4)
    alias = word(case.share, 0x1E8) == RING_PA
    incoming = outgoing = None
    if omit != RING:
        c.map_region(RING, capacity, bytes([fill]) * capacity, writable or alias)
        incoming = c.regions[-1].data
    if alias:
        outgoing = incoming
    elif omit != OUT:
        size = word(case.share, 0x1EC)
        c.map_region(OUT, size, bytes([fill]) * size)
        outgoing = c.regions[-1].data
    zoom.check_regions(c)
    zoom.boot(c, worker)
    return c, worker, incoming, outgoing


def put(data, start_at, payload):
    """Offer bytes to a circular caller buffer without extending it."""
    if not 0 <= start_at < len(data) or len(payload) > len(data):
        raise Mismatch("caller data outside ring")
    n = min(len(payload), len(data) - start_at)
    data[start_at:start_at + n] = payload[:n]
    data[:len(payload) - n] = payload[n:]


def request(c, slot, produced, stop=False):
    c.write_bytes(SHARE + 0x1E0 + 4 * slot, struct.pack("<I", RING_PA + produced))
    if stop:
        c.write_bytes(SHARE + 0x1F8, struct.pack("<I", 2))


def observe(c, w):
    c.bus.clear()
    begin = len(c.path)
    result = zoom.tick(c, w)
    return result, c.path[begin:]


def check_planes(c, tail):
    """The last input pair of blocks remains in two separate 512-halfword arrays."""
    samples = struct.unpack("<1024H", tail)
    for channel in (0, 1):
        packed = struct.pack("<512H", *samples[channel::2])
        check("deinterleaved counter plane", c.read_bytes(0x15000 + channel * BLOCK, BLOCK) == packed, True)
    check("reinterleaved buffer", c.read_bytes(0x15800, BLOCK) == tail[:BLOCK], True)


def verify_bus(events, move, pcm, read_total, out_total, src, dst, capacity, out_size, *, alias=False):
    """Match every access, including leading zero stores and the order across each wrap."""
    log = iter(events)
    payload = bytearray()

    def words(writing, begin, count, blank=False):
        origin = RING if alias or not writing else OUT
        cursor, size = (dst, out_size) if writing else (src, capacity)
        for offset in range(begin, begin + count, 4):
            addr = origin + (cursor + offset) % size
            value = 0 if blank else word(pcm, offset)
            event = next(log, None)
            if event != (writing, addr, value):
                raise Mismatch(f"PCM access at {addr:#x} differs at stream offset {offset}")
            if writing:
                payload.extend(struct.pack("<I", event[2]))

    words(True, out_total, move.skipped, blank=True)
    extra = move.read - (move.emitted - move.skipped)
    for pos in range(move.skipped, move.emitted, BLOCK):
        lead = extra if pos == move.skipped else 0
        words(False, read_total + pos + extra - lead, BLOCK + lead)
        words(True, out_total + pos, BLOCK)
    check("unexpected PCM access", next(log, None) is None, True)
    return bytes(payload)


def check_positions(result, c, lane, move, consumed, emitted, src, dst, capacity, out_size):
    inp = RING_PA + (src + consumed) % capacity
    out = OUT_PA + (dst + emitted) % out_size
    check("internal input pointer", c.read_u32(CTRL + 0x1FF8), inp)
    check("internal output pointers", (c.read_u32(CTRL + 0x2008), c.read_u32(CTRL + 0x200C)), (out, out))
    cursors = [(pc, off, value) for pc, off, _, value, _ in result["share_stores"]
               if 0x1D8 <= int(off, 16) <= 0x1F4]
    check("producer selector", result["producer"], [hex(0x1E0 + lane * 4)])
    # Each skipped span is published once. Every subsequent block has
    # its own pair of publications, even if a ring wraps in this tick.
    expected_stores = []
    deltas = []
    if move.skipped:
        deltas.append((consumed - move.read, emitted - move.emitted + move.skipped))
    for remaining in reversed(range(0, move.emitted - move.skipped, BLOCK)):
        deltas.append((consumed - remaining, emitted - remaining))
    for ri, wi in deltas:
        expected_stores.extend([
            ("0x5de013f4", hex(0x1D8 + lane * 4), RING_PA + (src + ri) % capacity),
            ("0x5de01462", hex(0x1F0 + lane * 4), OUT_PA + (dst + wi) % out_size),
        ])
    check("all cursor publications", cursors, expected_stores)


def commands(case):
    return [1, 3, 2] if case.params is not None else [1]


def schedule(images, source, offers, *, pulse=False):
    """Carry both CPUs, their queues, scratch and ring state through a final stop."""
    capacity, out_size = 8192, 5120
    src, dst = capacity - 4, out_size - 12
    case = control(source, capacity=capacity, output=out_size, read=src, write=dst, offered=offers[0])
    c, w, incoming, outgoing = start(images, case)
    expected_buffer = bytearray(outgoing)
    pcm = (impulses if pulse else counters)(offers[-1])
    offered = consumed = emitted = error = 0
    payloads, rows = [], []
    split = None
    for i, position in enumerate(offers):
        stop, lane = i == len(offers) - 1, i % 2
        check("producer cannot lap input", offered <= position < consumed + capacity, True)
        put(incoming, (src + offered) % capacity, pcm[offered:position])
        request(c, lane, (src + position) % capacity, stop)
        result, path = observe(c, w)
        check("setup only once", result["commands"], commands(case) if not i else [])
        check("request", (result["word"], result["active"]), (3, 0) if stop else (0, 1))
        check("processing", result["processing"], not stop)
        check("worker path", CTRL + 0xAE4 in path, False)
        move = Transfer(0, 0, 0, 0) if stop else expected(position - consumed, consumed > 0)
        error |= move.diagnostic
        check("diagnostic flag", result["error"], error)
        check("diagnostic write", path.count(CTRL + 0x1700), int(bool(move.diagnostic)))
        check("processing calls", path.count(CTRL + 0x1620), (move.emitted - move.skipped) // BLOCK)
        if not consumed and move.read and not move.skipped:
            split = [path.count(CTRL + k) for k in (0x1350, 0x1378, 0x15C6, 0x15E2)]
            check("split input and output words", split, [1, 511, 3, 253])
        payload = verify_bus(c.bus, move, pcm, consumed, emitted, src, dst, capacity, out_size)
        # A warm tick can publish more than an entire output ring.
        for off in range(0, len(payload), BLOCK):
            put(expected_buffer, (dst + emitted + off) % out_size, payload[off:off + BLOCK])
        check("output and guard bytes", outgoing == expected_buffer, True)
        payloads.append(payload)
        consumed += move.read + move.skipped
        emitted += len(payload)
        offered = position
        check("first-block state", c.read_u32(0x160AC), int(not consumed))
        check_positions(result, c, lane, move, consumed, emitted, src, dst, capacity, out_size)
        if consumed:
            check_planes(c, pcm[consumed - 2 * BLOCK:consumed])
        rows.append([position, lane, move.read, len(payload), consumed, emitted, error])
    return {"ticks": rows, "first_split_words": split, "pcm_sha256": digest(b"".join(payloads)),
            "consumed": consumed, "emitted": emitted, "held": consumed - emitted,
            "unread_at_stop": offered - consumed}


def retained(images, case, *, prime_index):
    """Use the unchanged 512-byte recording share with deterministic, private PCM."""
    prior = case
    if prime_index:
        prior = case.change(0x1CC, 0).change(0x1F8, 2)
    c, w, ring, _ = start(images, prior)
    if prime_index:
        released, _ = observe(c, w)
        check("prelude", (released["word"], released["commands"], len(c.bus)), (3, [1, 3, 2], 0))
        for off in (0x1C8, 0x1F8):
            c.write_bytes(SHARE + off, case.share[off:off + 4])
    check("unchanged recording input", c.read_bytes(SHARE, 512) == case.share, True)
    pcm = counters(len(ring))
    ring[:] = pcm
    result, path = observe(c, w)
    lane = int(prime_index)
    distance = word(case.share, 0x1E0 + 4 * lane) - RING_PA
    check("recording distance", 0 <= distance < len(ring), True)
    check("recording producer", result["producer"], [hex(0x1E0 + 4 * lane)])
    check("worker setup", result["commands"], [1, 3, 2])
    stop = word(case.share, 0x1F8) == 2
    check("recording outcome", (result["word"], result["error"]), (3 if stop else 0, 0))
    move = Transfer(0, 0, 0, 0) if stop else expected(distance, False)
    data = verify_bus(c.bus, move, pcm, 0, 0, 0, 0, len(ring), len(ring), alias=True)
    check("in-place output", ring == bytes(move.skipped) + pcm[move.skipped:], True)
    consumed = move.read + move.skipped
    if consumed:
        check_planes(c, pcm[consumed - 2 * BLOCK:consumed])
        check("selected input cursor", c.read_u32(SHARE + 0x1D8 + lane * 4), RING_PA + consumed)
        check("selected output cursor", c.read_u32(SHARE + 0x1F0 + lane * 4), RING_PA + len(data))
    return {"lane": lane, "queued": distance, "input_advance": consumed, "output_advance": len(data),
            "read_bytes": move.read, "zero_prefix": move.skipped, "request": word(case.share, 0x1F8),
            "copies": path.count(CTRL + 0xEF8), "pcm_sha256": digest(data)}


def packing(images, source):
    """Change only the upper byte of the control at share +0x1c4."""
    reports = {}
    stereo = counters(2 * BLOCK)
    low = word(source.share, 0x1C4)
    for high in (0, 1, 0x51, 0x53, 0x61):
        mode = high << 8 | low
        case = control(source).change(0x1C4, mode)
        c, w, incoming, outgoing = start(images, case, writable=True)
        incoming[:len(stereo)] = stereo
        result, path = observe(c, w)
        check("packing commands", result["commands"], commands(source))
        check("packing diagnostic", c.read_u32(SHARE + 0x18C), 16 if high == 0x61 else 0)
        check("input writeback", path.count(CTRL + 0x101A), 256 if high else 0)
        check("channel copy", path.count(CTRL + 0xE40), int(high in (0x51, 0x53)))
        reference = stereo[:BLOCK]
        if high in (0x51, 0x53):
            side = 2 if high == 0x51 else 0
            reference = b"".join(stereo[k:k + 2] * 2 for k in range(side, BLOCK, 4))
        stores = [(a, value) for writing, a, value in c.bus if writing]
        destinations = (RING, OUT) if high else (OUT,)
        check("packed words", stores == [(a + i, word(reference, i))
                                        for a in destinations for i in range(0, BLOCK, 4)], True)
        check("packed output", outgoing[:BLOCK] == reference, True)
        check("upper half preserved", incoming[BLOCK:2 * BLOCK] == stereo[BLOCK:], True)
        reports[hex(mode)] = {"input_stores": len(stores) - 256, "first_word": hex(word(outgoing, 0)),
                              "output_sha256": digest(outgoing[:BLOCK]), "flag": c.read_u32(SHARE + 0x18C)}
    return reports


def capacity_checks(images, source):
    """Distinguish a data store, successful cursor publication and missing PCM memory."""
    reports = {}
    stereo = counters(2048)
    for addr, reason, pc, consumed in ((RING, "unmapped_read", 0x12F8, 0), (OUT, "unmapped_write", 0x1576, 2048)):
        c, w, incoming, _ = start(images, control(source, output=1152), omit=addr)
        if incoming is not None:
            incoming[:len(stereo)] = stereo
        try:
            observe(c, w)
        except zima.ZimaFault as fault:
            check("missing view", (fault.reason, fault.pc, fault.detail),
                  (reason, CTRL + pc, f"u32 addr={addr:#x}"))
            check("no output stores", sum(writing for writing, _, _ in c.bus), 0)
            check("prior reads", 4 * len(c.bus), consumed)
            check("prior input advance", c.read_u32(SHARE + 0x1D8) - RING_PA, consumed)
            check("no output advance", c.read_u32(SHARE + 0x1F0), OUT_PA)
            reports[reason] = {"pc": hex(fault.pc), "address": hex(addr), "consumed": consumed}
        else:
            raise Mismatch(f"unexpected progress without {addr:#x}")
    for size in (1024, 1152):
        c, w, incoming, outgoing = start(images, control(source, output=size))
        incoming[:len(stereo)] = stereo
        result, path = observe(c, w)
        check("data in output", outgoing[:BLOCK] == stereo[:BLOCK], True)
        check("word writes", path.count(CTRL + 0x1576), 256)
        check("size check after stores", path.index(CTRL + 0x0548) > path.index(CTRL + 0x1576), True)
        check("input advance", c.read_u32(SHARE + 0x1D8) - RING_PA, 2048)
        advance = c.read_u32(SHARE + 0x1F0) - OUT_PA
        check("publication", (advance, result["error"]), (0, 0x40000) if size == BLOCK else (BLOCK, 0))
        reports[str(size)] = {"published": advance, "error": hex(result["error"]), "stored": BLOCK}
    return reports


class WorkerWords:
    """Expose the worker's actual local words to the two existing PE interpreters."""

    def __init__(self, worker):
        self.worker = worker
        self.indices = []

    def __len__(self):
        return zima.PE_LMEM_WORDS

    def __getitem__(self, index):
        self.indices.append(index)
        return self.worker.read_u32(codec.LMEM_MMIO_BASE + 4 * index)


class WorkerTrace(zima.ZimaScalarEmulator):
    """Keep the original instruction confidence gate when observing the FPU path."""

    def step(self):
        instruction = zima.decode_insn(self.read_u16(self.pc), self.pc, wave5=True)
        check(f"worker instruction at {self.pc:#x}", instruction.confidence, "O")
        return super().step()


def worker_boundary(images, source, fill):
    """Only share +0x194 changes from 5 to 1. Never acknowledge a PE command on the host."""
    case = control(source).change(0x194, 1)
    c, initial, incoming, _ = start(images, case, fill=fill)
    incoming[:2048] = counters(2048)
    # Carry the worker's WAIT state into the project's scalar FPU path.
    w = WorkerTrace(regs=initial.regs, pc=initial.pc, lr=initial.lr, t_flag=initial.t_flag,
                    regions=initial.regions, mmio_reads=initial.mmio_reads, wave5=True)
    # Only three parameter words and three 38-slot planes are available.
    w.map_region(0x40008, 12, bytes([fill]) * 12)
    planes = (0x44000, 0x44400, 0x44800)
    for address in planes:
        w.map_region(address, 304, bytes([fill]) * 304)
    zoom.check_regions(w)
    requests = []
    for command, wait in ((1, 0x1974), (3, 0xDB4), (2, 0x189C), (9, 0xB10), (10, 0xB28)):
        check("controller request", c.pause(), CTRL + wait)
        requests.append(w.read_u32(zoom.COMMAND))
        check("pending", (requests[-1], w.read_u32(zoom.RESULT)), (command, 1))
        status = w.run(w.pc, stop_pc=0x9E0, max_steps=50_000)
        if command != 10:
            check("worker reply", (status, w.pc, w.read_u32(zoom.RESULT)), ("wait", 0xC82, 0))
            check("worker signal", w.mmio_writes[-2:], [(0x48218, 4, 1), (0x48208, 4, 1)])
    check("before PE sync", (status, w.pc, w.read_u32(zoom.RESULT)), ("stop_pc", 0x9E0, 1))
    check("no output transfer", (len(c.bus), any(x[0] for x in c.bus)), (512, False))
    check("no cursor publication", (c.read_u32(SHARE + 0x1D8), c.read_u32(SHARE + 0x1F0)), (RING_PA, OUT_PA))
    check("PE arguments", w.regs[4:8], [0x50, 0x10000, 0x15000, 0x800])
    check("LMEM arguments", struct.unpack("<3I", w.read_bytes(0x40008, 12)), (0x400, 0x100, 0xF000))
    records = b"".join(w.read_bytes(a, 304) for a in planes)
    check("loaded PE table", records == w.read_bytes(0x6828, len(records)), True)
    (offset, table), = zima.extract_embedded_pe_codebooks(records)
    check("PE table extent", (offset, len(table), table[6].m1), (0, 38, 0x209))

    # Independent decoder probes at the observed stream argument. Neither
    # returns a result to the waiting scalar code. Slot zero is unmapped.
    faults = {}
    for kind in ("codec", "wave5"):
        local = WorkerWords(w)
        try:
            if kind == "codec":
                sim = codec.ZimaCodecPeSimulator(regs=w.regs[:], lmem=local)
                sim.run(images.worker, 0, w.regs[4], table, w.read_bytes, w.write_bytes, isa_class=0x3442)
            else:
                sim = zima.ZimaPeVliwSimulator(regs=w.regs[:], lmem=local, wave5=True)
                sim.run(images.worker, table, w.regs[4], w)
        except zima.ZimaFault as fault:
            check("PE cycles", sim.cycles, 4)
            if kind == "codec":
                check("missing local word", (local.indices, fault.reason, fault.detail),
                      ([3, 4, 2, 0], "unmapped_read", "u32 addr=0x00040000"))
            else:
                check("unimplemented memory operation", (local.indices, fault.reason, fault.pc),
                      ([3, 4, 2], "pe_unknown_m1", 0x60))
            faults[kind] = {"reason": fault.reason, "cycles": sim.cycles, "local_indices": local.indices}
            if kind == "wave5":
                faults[kind].update(stream_pc=hex(fault.pc), m1=hex(table[6].m1))
        else:
            raise Mismatch(f"recheck the {kind} PE boundary")
    return {"commands": requests, "pending": w.read_u32(zoom.RESULT), "sync_pc": hex(w.pc),
            "entry": hex(w.regs[4]), "parameters": list(struct.unpack("<3I", w.read_bytes(0x40008, 12))),
            "bundles": len(table), "faults": faults}


def verify(images, source=None):
    """Compare controlled schedules and optionally the original captured recording share."""
    case = source or zoom.fixture()
    runs = {
        "paced": schedule(images, case, PACED),
        "burst": schedule(images, case, BURST),
        "warm_six": schedule(images, case, SIX),
        "impulses": schedule(images, case, BURST, pulse=True),
        "cold_six": schedule(images, case, (6144, 7168)),
        "split_six": schedule(images, case, (2048, 6144, 7168)),
    }
    for name in ("paced", "burst", "warm_six", "impulses"):
        run = runs[name]
        check("retained block and stop", (run["held"], run["unread_at_stop"]), (BLOCK, BLOCK))
        signal = impulses if name == "impulses" else counters
        check("emitted prefix", run["pcm_sha256"], digest(signal(21504)))
    check("different initial output", runs["cold_six"]["pcm_sha256"] != runs["split_six"]["pcm_sha256"], True)
    check("guest zero prefix", runs["cold_six"]["pcm_sha256"], digest(bytes(BLOCK) + counters(5120)[BLOCK:]))
    check("no startup skip", runs["split_six"]["pcm_sha256"], digest(counters(5120)))
    result = {
        "scope": "Offline CPU replay with explicit address views and scheduled WAITs. PCM is synthetic.",
        "mode": hex(word(case.share, 0x1C4)),
        "commands": commands(case),
        "schedules": runs,
        "packing": packing(images, case),
        "capacity": capacity_checks(images, case),
    }
    if source:
        result["recording"] = retained(images, case, prime_index=bool(word(case.share, 0x1CC)))
        if word(case.share, 0x1CC):
            result["fresh_pair"] = retained(images, case, prime_index=False)
        # Compare the PE selector against a single-word veto at +0x198.
        result["worker_boundary"] = worker_boundary(images, case, 0xA5)
        check("PE scratch sensitivity", worker_boundary(images, case, 0x3C), result["worker_boundary"])
        veto = case.change(0x194, 1).change(0x198, 1)
        check("alternate scalar branch", schedule(images, veto, (2048, 6144, 7168)), runs["split_six"])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sabin-dir", type=Path, default=zoom.SABIN, help="ILCE-6400 v2.00 stock sabin directory")
    parser.add_argument("--capture", type=Path, help="Optional capture.json with recording metadata for mode 9")
    parser.add_argument("--capture-sha256", help="Required digest for --capture")
    parser.add_argument("--attempt", type=int, choices=range(1, 6), help="Recording checkpoint, default 1")
    args = parser.parse_args(argv)
    if (args.capture is None) != (args.capture_sha256 is None):
        parser.error("--capture and --capture-sha256 must be supplied together")
    if args.attempt is not None and args.capture is None:
        parser.error("--attempt requires --capture")
    try:
        images = ensure_ready(args.sabin_dir)
        source = recording(args.capture, args.capture_sha256, args.attempt or 1) if args.capture else None
        result = verify(images, source)
        if args.capture:
            result["capture_sha256"] = args.capture_sha256
            if args.attempt is not None:
                result["attempt"] = args.attempt
    except (OSError, ValueError, KeyError, TypeError, zima.ZimaFault) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
