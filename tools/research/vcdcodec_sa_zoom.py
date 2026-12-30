"""Replay the ILCE-6400 SA1 Zoom NR control word and the two scalar programs.

Python orchestration for the existing ZIMA scalar interpreter. The caller
provides address views and schedules WAIT boundaries. Only the original
programs write the request to the worker, its reply and the shared result.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import zima_dsp_isa as zima

SABIN = (PROJECT_ROOT / "firmware/extracted_ILCE6400V200/firmware.tar_unpacked"
         / "0700_part_image/dev/nflasha15_unpacked/sabin")
PINS = {
    "sa_zima_startup_minna1.bin": (3204, "05799cab8f2c231d267bfb8bfa4d46da0146f5b4363bf9caeb48da0ba512601c"),
    "sa_integenc.bin": (380804, "be96d41105adf2e6eec8fcb61c0e6422e55ba634b1514918f0e5552bb36a6f67"),
    "sa_bd_lpcmenc.bin": (65284, "e57fa76b48843790ca90ab2c4beed12d46dad877c18f3f83031a19ca4f28a450"),
    "sa_zoom_nr.bin": (94212, "0fb1cba28f5b84e366ebf8fefa7bf9e6991cad71f0db290042c9b8b3fd61b735"),
}
BOOT, TABLE = 0x23FEA200, 0x23FE8180
SHARE_PA, PARAM_PA = 0x3E978400, 0x3E974400
RING_PA, CAPACITY = 0x3E842400, 0x10E000
START, FIRST, SECOND = 0x5FF00000, 0x7FF20000, 0x5FF20000
CTRL, SHARE, PARAM = 0x5DE00000, 0x7E020000, 0x5E030000
RING = 0x9B000000
COMMAND, RESULT = 0x16000, 0x16004
HD_FILES = {0xFE000000: "sa_integenc.bin", 0xFE2CB680: "sa_zoom_nr.bin", 0x23FEA000: "sa_zima_startup_minna1.bin"}
# Command -> controller WAIT, worker result store.
EXCHANGE = {1: (0x1974, 0xC04), 2: (0x189C, 0xBDC), 3: (0xDB4, 0xBB4),
            4: (0xCC8, 0xB8C), 5: (0xCE0, 0xB60), 6: (0xCF4, 0xB38)}


class Mismatch(ValueError):
    """The input, execution path or measurement differs from the stated contract."""


def check(label, actual, expected):
    if actual != expected:
        raise Mismatch(f"{label}: got {actual!r}, expected {expected!r}")


def word(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def pinned(path, size, digest):
    data = path.read_bytes()
    if size is not None:
        check(f"{path.name} size", len(data), size)
    check(f"{path.name} SHA-256", hashlib.sha256(data).hexdigest(), digest)
    return data


@dataclass(frozen=True)
class Programs:
    startup: bytes
    first: bytes
    first_name: str
    zoom: bytes
    controller: bytes
    worker: bytes
    tables: tuple[bytes, bytes]


def ensure_ready(directory: Path = SABIN, *, lpcm_first=False) -> Programs:
    """Require the three unmodified audio files from the same public updater."""
    images = {}
    first_name = "sa_bd_lpcmenc.bin" if lpcm_first else "sa_integenc.bin"
    for name in ("sa_zima_startup_minna1.bin", first_name, "sa_zoom_nr.bin"):
        size, digest = PINS[name]
        path = directory / name
        if not path.is_file():
            raise Mismatch(f"Missing {path}. Run python -m tools.research.unpack_firmware "
                           "firmware/ILCE6400V200.exe or specify --sabin-dir.")
        raw = pinned(path, size, digest)
        sub, = zima.parse_sabin_container(raw, name).sub_images
        check("sub-image origin", sub.file_offset, 0x200)
        images[name] = raw[sub.file_offset:], sub
    startup, _ = images["sa_zima_startup_minna1.bin"]
    program, _ = images[first_name]
    zoom, sub = images["sa_zoom_nr.bin"]
    check("program masks", [word(s, 4) >> 16 for s in (startup, program, zoom)], [1, 2, 5])
    check("entry words", [word(startup, 0x40), word(program, 0x40), word(zoom, 0x40), word(zoom, 0x44)],
          [START, 0x5FE00000, 0, CTRL])
    first, last = struct.unpack_from("<II", zoom, 0x30)
    check("controller extent", (first, last), (0x280, 0x1027F))
    # The existing scalar extractor selects the first compact segment.
    # This container also has a separately mapped 64 KiB controller.
    check("compact segments", [(s.dst_addr, s.size) for s in sub.segments if s.form == "sram_compact"],
          [(0, 0x27F0), (0x1600, 0x4000), (0x2600, 0x330)])
    segments = []
    for segment in sub.segments[:3]:
        start = sub.payload_offset + segment.src_offset
        segments.append(zoom[start:start + segment.size])
    worker, coefficients, constants = segments
    return Programs(startup, program, first_name, zoom, zoom[first:last + 1], worker, (coefficients, constants))


@dataclass(frozen=True)
class Inputs:
    table: bytes
    share: bytes
    params: bytes | None = None

    def change(self, offset, value):
        data = bytearray(self.share)
        struct.pack_into("<I", data, offset, value)
        return replace(self, share=bytes(data))


def fixture():
    """Controlled layout. Mode 0x28 allows processing without a private parameter block."""
    table = bytearray(56)
    struct.pack_into("<II", table, 44, 0xFE000200, 0xFE2CB880)
    data = bytearray(512)
    struct.pack_into("<III", data, 0x1C4, 0x28, 1, 0)
    struct.pack_into("<I", data, 0x194, 5)
    struct.pack_into("<11I", data, 0x1D0, RING_PA, CAPACITY, RING_PA, RING_PA,
                     RING_PA + 2048, RING_PA + 2600, RING_PA, CAPACITY, RING_PA, RING_PA, 2)
    return Inputs(bytes(table), bytes(data))


def captured(manifest, digest, images):
    """Read only the named audio windows of a finished c1c checkpoint."""
    record = json.loads(pinned(manifest, None, digest))
    if not isinstance(record, dict):
        raise Mismatch("expected one capture object")
    check("capture finished", (bool(record.get("finished")), record.get("exit")), (True, 0))
    sample, = [s for s in record["samples"] if s["tag"] == "c1c"]

    def window(pa, length):
        return pinned(manifest.parent / f"c1c-{pa:x}.bin", length, sample["hashes"][hex(pa)])

    check("startup identity", window(BOOT, 2692) == images.startup, True)
    table, data, params = window(TABLE, 128), window(SHARE_PA, 512), window(PARAM_PA, 16384)
    check("program tokens", struct.unpack_from("<II", table, 44), (0xFE000200, 0xFE2CB880))
    check("parameter address", word(data, 4), PARAM_PA)
    check("mode, start, lane", struct.unpack_from("<III", data, 0x1C4), (9, 1, 0))
    check("request", word(data, 0x1F8), 2)
    check("ring ranges", [struct.unpack_from("<II", data, k) for k in (0x1D0, 0x1E8)],
          [(RING_PA, CAPACITY)] * 2)
    # Verify the sampled files independently of the first program chosen
    # for the CPU experiment. The earlier capture had only masked guesses.
    programs = {}
    if any(hex(pa) in sample["hashes"] for pa in HD_FILES):
        for pa, name in HD_FILES.items():
            length, sha = PINS[name]
            check(f"complete {name}", hashlib.sha256(window(pa, length)).hexdigest(), sha)
            programs[hex(pa)] = {"complete": name, "bytes_compared": length}
    if "0x3e000200" in sample["hashes"] or "0x3e2cb880" in sample["hashes"]:
        for pa, program in ((0x3E000200, images.first), (0x3E2CB880, images.zoom)):
            span = window(pa, 98304)
            expected = program[:len(span)]
            programs[hex(pa)] = {"all_zero": not any(span), "bytes_compared": len(expected),
                                 "matches_prefix": span.startswith(expected)}
    return Inputs(table, data, params), programs


class Observed(zima.ZimaScalarEmulator):
    """Observe the stock interpreter without changing instruction or I/O semantics."""

    def __init__(self, ranges):
        super().__init__()
        self.ranges = ranges
        self.path = []
        self.checked = set()
        self.waits = []
        self.loads = []
        self.stores = []

    def step(self):
        if self.pc not in self.checked:
            check("instruction range", any(lo <= self.pc < hi for lo, hi in self.ranges), True)
            ins = zima.decode_insn(self.read_u16(self.pc), self.pc)
            check(f"instruction at {self.pc:#x}", ins.confidence, "O")
            self.checked.add(self.pc)
        self.path.append(self.pc)
        return super().step()

    def read_u32(self, addr):
        value = super().read_u32(addr)
        if addr in (COMMAND, RESULT) or SHARE <= addr < SHARE + 512 or RING <= addr < RING + CAPACITY:
            self.loads.append((self.pc, addr, value))
        return value

    def _find_region(self, addr, size, write):
        if write and SHARE <= addr < SHARE + 512:
            check("share write width and alignment", (size, addr % 4), (4, 0))
        return super()._find_region(addr, size, write)

    def write_u32(self, addr, value):
        super().write_u32(addr, value)
        if (addr in (COMMAND, RESULT) or SHARE <= addr < SHARE + 512 or RING <= addr < RING + CAPACITY
                or PARAM <= addr < PARAM + 0x4000):
            self.stores.append((self.pc, addr, value))

    def pause(self):
        check("guest stop", self.run(self.pc, max_steps=100_000), "wait")
        check("WAIT PC", self.pc, self.path[-1] + 2)
        self.waits.append(self.path[-1])
        return self.path[-1]

    def via(self, *addresses):
        path = iter(self.path)
        for pc in addresses:
            check(f"path through {pc:#x}", pc in path, True)


def check_regions(cpu):
    regions = sorted(cpu.regions, key=lambda r: r.base)
    for left, right in pairwise(regions):
        check(f"memory overlap at {right.base:#x}", left.end <= right.base, True)


def add_pcm(c):
    # Startup supplies translation entry 0. Entries 1 through 11 are inactive.
    c.map_region(0x49E10, 0xB0, writable=False)
    stereo = b"".join(struct.pack("<HH", i, i ^ 0xECA5) for i in range(1536))
    c.map_region(RING, len(stereo), stereo)
    check_regions(c)


def pair(images, inputs, *, pcm=False, fill=0xA5):
    """Provide explicit views of stock bytes without implementing DMA or an IRQ source."""
    c = Observed(((BOOT, BOOT + 0x1A0), (START, START + 0x800),
                  (SECOND, SECOND + 0x210), (CTRL, CTRL + 0x1F94)))
    w = Observed(((0, len(images.worker)),))
    # Caller inputs. The setup words are arbitrary masks, not measured port values.
    # No extra descriptor table. Keep the 0x48170 probe nonzero for the full loop.
    c.mmio_reads.update({0x48000: 0x77777777, 0x48004: 0x11223346,
                         0x48020: 0x22222222, 0x48024: 0xA55ACCCC,
                         0x49D24: BOOT, 0x49D2C: BOOT, 0x481D0: TABLE, 0x481C0: SHARE_PA,
                         0x481C4: 0, 0x48100: CTRL, 0x48170: fill})
    c.map_region(BOOT, len(images.startup), images.startup, False)
    c.map_region(START, 0x800, images.startup[0x200:0xA00], False)
    c.map_region(0xF000, 0x1000, bytes([fill]) * 0x1000)
    c.map_region(START + 0x10000, 56, inputs.table[:56], False)
    c.map_region(FIRST, len(images.first), images.first, False)
    c.map_region(SECOND, len(images.zoom), images.zoom, False)
    c.map_region(CTRL, 0x1FE0, images.controller[:0x1FE0], False)
    c.map_region(CTRL + 0x1FE0, 0xE020, images.controller[0x1FE0:])
    c.regions.append(zima.MemoryRegion(CTRL + 0x20001FE0, c.regions[-1].data, True))
    c.map_region(CTRL & 0x3FFFFFFF, 0x2000, images.controller[:0x2000], False)
    c.map_region(SHARE, 512, inputs.share)
    if inputs.params is not None:
        c.map_region(PARAM, len(inputs.params), inputs.params)
    if pcm:
        add_pcm(c)

    w.map_region(0, len(images.worker), images.worker, False)
    w.map_region(0x5800, 0x4000, images.tables[0], False)
    w.map_region(0x9800, 0x330, images.tables[1])
    w.map_region(0x9B30, 0x15000 - 0x9B30, bytes([fill]) * (0x15000 - 0x9B30))
    # Descriptor scratch at 0x17800 is reused by the last 88 bytes of the
    # coefficient copy. Both processors must see the same storage there.
    c.map_region(0x15000, 0x2A00, bytes([fill]) * 0x2A00)
    w.regions.append(c.regions[-1])
    check_regions(c)
    check_regions(w)
    c.pc = BOOT
    return c, w


def boot(c, w):
    waits = [c.pause() for _ in range(6)]
    check("loader WAITs", waits, [BOOT + 0x104, BOOT + 0x188, START + 0x33C, START + 0x438,
                                  SECOND + 0x148, SECOND + 0x1F8])
    check("jump to second scalar image", c.run(c.pc, stop_pc=CTRL, max_steps=32), "stop_pc")
    c.via(BOOT + 0x19C, START, START + 0x116, START + 0x16A, START + 0x268,
          START + 0x1AA, SECOND, SECOND + 0x15C, SECOND + 0x1BE, SECOND + 0x20C)
    check("loader argument", c.regs[4], SHARE_PA)
    first_end = 0x5FE00000 + c.read_u32(FIRST + 0x3C) - c.read_u32(FIRST + 0x38)
    check("first payload address", (0x48238, 4, SECOND + c.read_u32(FIRST + 0x10)) in c.mmio_writes, True)
    for address, expected in (
        (0x49E00, (1, 0x5FF10000, 0x5FF10037, TABLE)),
        (0x49D10, (1, 0x5FE00000, first_end, 0xFE000280)),
        (0x49D00, (1, CTRL, CTRL + 0xFFFF, 0xBE2CBB00)),
        (0x48104, (0x5FE00000, 0)),
    ):
        check(f"loader writes {address:#x}", tuple(c.mmio_reads[address + i * 4] for i in range(len(expected))),
              expected)
    check("controller WAIT", c.pause(), CTRL + 0x3EC)
    check("worker WAIT", w.pause(), 0xC5C)
    check("share window", tuple(c.mmio_reads[k] for k in range(0x49F20, 0x49F30, 4)),
          (1, 0x5E020000, 0x5E0201FF, SHARE_PA))
    check("bound share", c.read_u32(CTRL + 0x2038), SHARE)
    check("initial state", c.read_bytes(CTRL + 0x1FE4, 8), bytes(8))
    check("no early share writes", c.stores, [])


def routing(c, w):
    """Keep the original handoff sites and register writes in the receipt."""
    windows = (0x49D00, 0x49D10, 0x49E00, 0x49EC0, 0x49ED0, 0x49F20, 0x49F30)
    return {
        "controller_waits": [hex(pc) for pc in c.waits],
        "worker_waits": [hex(pc) for pc in w.waits],
        "worker_result_stores": [hex(pc) for pc, addr, _ in w.stores if addr == RESULT],
        "window_words": {
            hex(lo): [hex(c.mmio_reads[k]) for k in range(lo, lo + 16, 4)]
            for lo in windows if lo in c.mmio_reads
        },
        "checked_pcs": [len(c.checked), len(w.checked)],
        "instructions": [c.steps, w.steps],
    }


def share_delta(before, after, events):
    """Reconcile the observed word stores with all 512 bytes, including unchanged stores."""
    words = list(struct.unpack("<128I", before))
    changes = []
    for pc, offset, value, replies in events:
        check("aligned share offset", 0 <= offset < 512 and offset % 4 == 0, True)
        index = offset // 4
        changes.append((hex(pc), hex(offset), words[index], value, replies))
        words[index] = value
    check("unaccounted share change", tuple(words) == struct.unpack("<128I", after), True)
    return changes


def tick(c, w):
    """Schedule one control iteration. Refuse unrecognized waits and incomplete handoffs."""
    first_pc, first_store, first_load = len(c.path), len(c.stores), len(c.loads)
    before_share = c.read_bytes(SHARE, 512)
    commands, events = [], []
    for _ in range(7):
        mark = len(c.stores)
        stop = c.pause()
        events.extend((pc, a - SHARE, v, len(commands)) for pc, a, v in c.stores[mark:]
                      if SHARE <= a < SHARE + 512)
        if stop == CTRL + 0x3EC:
            break
        request = c.stores[-1][2]
        check("known command", request in EXCHANGE, True)
        wait, writer = EXCHANGE[request]
        check("request WAIT", stop, CTRL + wait)
        check("worker request", [(addr, v) for _, addr, v in c.stores[-2:]], [(RESULT, 1), (COMMAND, request)])
        check("controller signalling", c.mmio_writes[-2:], [(0x48218, 4, 4), (0x48208, 4, 4)])
        before, read = len(w.stores), len(w.loads)
        reader = {0xC5E: 0xC66, 0xC82: 0xC8A}[w.pc]
        check("worker dispatch", w.pause(), 0xC80)
        check("worker command read", w.loads[read:], [(reader, COMMAND, request)])
        check("worker reply", w.stores[before:], [(writer, RESULT, 0)])
        check("worker signalling", w.mmio_writes[-2:], [(0x48218, 4, 1), (0x48208, 4, 1)])
        commands.append(request)
    else:
        raise Mismatch("too many commands in one tick")

    path = c.path[first_pc:]
    stores, loads = c.stores[first_store:], c.loads[first_load:]
    check("consumed worker replies", [v for _, addr, v in loads if addr == RESULT], [0] * len(commands))
    check("active flag", c.read_u32(CTRL + 0x1FE4) in (0, 1), True)
    share = c.read_bytes(SHARE, 512)
    return {
        "commands": commands,
        "active": c.read_u32(CTRL + 0x1FE4),
        "word": word(share, 0x1F8),
        "error": word(share, 0x1FC),
        "helper": CTRL + 0xC94 in path,
        "processing": CTRL + 0x1B0 in path,
        "parameter_writes": sum(PARAM <= a < PARAM + 0x4000 for _, a, _ in stores),
        "producer": [hex(a - SHARE) for pc, a, _ in loads if pc == CTRL + 0x14AA],
        "share_stores": share_delta(before_share, share, events),
        "changed_bytes": sum(a != b for a, b in zip(before_share, share, strict=True)),
        "ring_reads": sum(RING <= a < RING + CAPACITY for _, a, _ in loads),
        "ring_writes": sum(RING <= a < RING + CAPACITY for _, a, _ in stores),
    }


def pcm_words(queued):
    """Word indices and stereo values expected in the three synthetic PCM controls."""
    if queued < 2048:
        return [], []
    if queued not in (2048, 6144):
        raise Mismatch("unexpected PCM control")
    source = [(k, k | ((k ^ 0xECA5) << 16)) for k in range(queued // 4)]
    if queued == 2048:
        return source, source[:256]
    return source[256:], [(k, 0) for k in range(256)] + source[256:-256]


def pcm_check(c, queued, lane=0):
    """Check every controller word address and value, including any leading zero fill."""
    reads, writes = pcm_words(queued)
    for accesses, expected in ((c.loads, reads), (c.stores, writes)):
        actual = [(a - RING, v) for _, a, v in accesses if RING <= a < RING + CAPACITY]
        check("PCM words", actual == [(4 * k, v) for k, v in expected], True)
    consumed = queued if reads else 0
    check("input cursor", c.read_u32(SHARE + 0x1D8 + lane * 4), RING_PA + consumed)
    check("output cursor", c.read_u32(SHARE + 0x1F0 + lane * 4), RING_PA + 4 * len(writes))


def trial(images, inputs, *, pcm=False, fill=0xA5):
    c, w = pair(images, inputs, pcm=pcm, fill=fill)
    boot(c, w)
    result = tick(c, w)
    supplied = inputs.share
    start, request, mode = (word(supplied, k) for k in (0x1C8, 0x1F8, 0x1C4))
    queued = word(supplied, 0x1E0) - RING_PA
    check("observed toggle", result["share_stores"][0], ("0x5de00bf2", "0x1cc", 0, 1, 0))
    commands = []
    if start == 1:
        commands = [1]
        if inputs.params is not None:
            commands += [3, 2]
            check("parameter view", tuple(c.mmio_reads[k] for k in range(0x49F30, 0x49F40, 4)),
                  (1, PARAM, PARAM + 0x3FFF, PARAM_PA))
            check("guest parameter copy", w.read_bytes(0x16800, 0x1058) == inputs.params[8:0x1060], True)
            check("configuration result", c.read_u32(SHARE + 0x18C), 0)
        check("guest start clear", result["share_stores"][1], ("0x5de00c22", "0x1c8", 1, 0, 0))
        c.via(CTRL + 0xC0A, CTRL + 0xC22, CTRL + 0x98C, CTRL + 0x147C, CTRL + 0x14B4, CTRL + 0x434)
        check("sampled request", [(a, v) for pc, a, v in c.loads if pc == CTRL + 0x14B4],
              [(SHARE + 0x1F8, request)])
        check("producer selector", result["producer"], ["0x1e0"])
    valid = start == 1 and 0 <= queued < CAPACITY
    release = valid and request in (1, 2)
    if release:
        c.via(CTRL + 0xC50, CTRL + 0x198, CTRL + 0x19E, CTRL + 0x1A0, CTRL + 0xC6A)
    if valid and request == 2 and mode == 0x19:
        commands += [4, 5, 6]
        c.via(CTRL + 0xC94, CTRL + 0xCC8, CTRL + 0xCE0, CTRL + 0xCF4, CTRL + 0x1C50, CTRL + 0x198)
        check("parameter writeback", c.read_bytes(PARAM, len(inputs.params)) == inputs.params, True)
    check("command order", result["commands"], commands)
    check("writeback length", result["parameter_writes"], 1046 if 6 in commands else 0)
    check("terminate helper", result["helper"], valid and request == 2)
    check("processing arm", result["processing"], valid and request == 0)
    check("new active state", result["active"], int(start == 1 and not release))
    check("result word", result["word"], 3 if release else request)
    check("actual acknowledgement store", [s for s in result["share_stores"] if s[1] == "0x1f8"],
          [("0x5de00c6a", "0x1f8", request, 3, len(commands))] if release else [])
    if start != 1:
        error = int(start != 0)
    elif not valid:
        error = 0x200000
    else:
        error = 2 if request > 2 else 0
    check("diagnostic", result["error"], error)
    if pcm:
        pcm_check(c, queued)
    else:
        check("no cursor publication", c.read_bytes(SHARE + 0x1D0, 40) == supplied[0x1D0:0x1F8], True)
    return c, w, result


def rearm(c, w, commands, *, at_end):
    """Keep both processors and all guest state from the first observed completion."""
    check("published index and idle state", (c.read_u32(SHARE + 0x1CC), c.read_u32(CTRL + 0x1FE4)), (1, 0))
    # Caller inputs only. Do not write the published index or either processor's state.
    for offset, value in ((0x1C8, 1), (0x1E4, RING_PA + (CAPACITY if at_end else 0x8800)), (0x1F8, 2)):
        c.write_bytes(SHARE + offset, struct.pack("<I", value))
    before = c.read_bytes(SHARE, 512)
    result = tick(c, w)
    check("alternate slot", result["producer"], ["0x1e4"])
    check("worker restart", result["commands"], commands)
    check("terminal state", (result["word"], result["active"], result["error"]),
          (2, 1, 0x200000) if at_end else (3, 0, 0))
    check("re-arm writes", result["share_stores"], [
        ("0x5de00bf2", "0x1cc", 1, 0, 0),
        ("0x5de00c22", "0x1c8", 1, 0, 0),
        ("0x5de00c86", "0x1fc", 0, 0x200000, len(commands)) if at_end else
        ("0x5de00c6a", "0x1f8", 2, 3, len(commands)),
    ])
    return result, before


def cold_copy(images, inputs, share):
    """Distinguish a published index from the controller's own state."""
    c, w = pair(images, replace(inputs, share=share))
    boot(c, w)
    check("identical share before tick", c.read_bytes(SHARE, 512) == share, True)
    result = tick(c, w)
    start = word(share, 0x1C8)
    check("published index", result["share_stores"][0], ("0x5de00bf2", "0x1cc", 1, 1, 0))
    check("cold producer", result["producer"], ["0x1e0"] if start else [])
    check("cold result", (result["word"], result["changed_bytes"]), (3, 2) if start else (2, 0))
    check("cold exchanges", result["commands"], ([1, 3, 2] if inputs.params else [1]) if start else [])
    return result


def rearm_pcm(images, inputs):
    """Run ordinary processing on the alternate lane, then stop from active state."""
    c, w, first = trial(images, inputs)
    add_pcm(c)
    for offset, value in ((0x1C8, 1), (0x1E4, RING_PA + 2048), (0x1F8, 0)):
        c.write_bytes(SHARE + offset, struct.pack("<I", value))
    processing = tick(c, w)
    check("reopened lane", (processing["commands"], processing["producer"], processing["active"]),
          (first["commands"], ["0x1e4"], 1))
    pcm_check(c, 2048, lane=1)
    c.write_bytes(SHARE + 0x1F8, struct.pack("<I", 2))
    stop = tick(c, w)
    check("active stop", (stop["commands"], stop["producer"], stop["active"], stop["word"],
                          stop["ring_reads"], stop["ring_writes"]), ([], ["0x1e0"], 0, 3, 0, 0))
    check("active stop stores", stop["share_stores"],
          [("0x5de00bf2", "0x1cc", 0, 1, 0), ("0x5de00c6a", "0x1f8", 2, 3, 0)])
    return processing, stop


def setup_checks(images, source):
    """Move one cursor at a time to the exclusive end. Stop at the setup return."""
    results = {}
    for offset in (0x1D8, 0x1DC, 0x1E0, 0x1E4, 0x1F0, 0x1F4):
        c, w = pair(images, source.change(offset, RING_PA + CAPACITY))
        boot(c, w)
        check("setup return", c.run(c.pc, stop_pc=CTRL + 0x19CA, max_steps=5000), "stop_pc")
        c.via(CTRL + 0xC22, CTRL + 0x98C)
        check("setup result", c.regs[0], 0x200000 if offset in (0x1DC, 0x1E4, 0x1F4) else 0)
        results[hex(offset)] = hex(c.regs[0])
    return results


def dependencies(images):
    """No register fallbacks. Each missing input gets its own fresh run."""
    missing = {}
    for address, pc in ((0x481C0, BOOT + 0x176), (0x481D0, START + 0x116), (0x481C4, SECOND + 0xAA),
                        (0x48100, CTRL + 0x1B12), (0x48170, CTRL + 0x1B14), (PARAM, CTRL + 0x184E)):
        inputs = fixture()
        if address == PARAM:
            inputs = inputs.change(0x1C4, 9).change(4, PARAM_PA)
        c, w = pair(images, inputs)
        if address != PARAM:
            del c.mmio_reads[address]
        try:
            boot(c, w)
            tick(c, w)
        except zima.ZimaFault as fault:
            check("missing input", (fault.reason, fault.pc, fault.detail.split("=")[-1]),
                  ("unmapped_read", pc, f"0x{address:08x}"))
            check("no acknowledgement", c.read_u32(SHARE + 0x1F8), 2)
            missing[hex(address)] = hex(fault.pc)
        else:
            raise Mismatch(f"unexpected progress without {address:#x}")
    return missing


def address_controls(images):
    """Independent address helper. A token alone does not identify a physical location."""
    observed = {}
    for arg, expected in ((0xA02CB880, 0xFE2CB880), (0xA32CB880, 0xFE2CB880), (0x3E2CB880, 0xFFFFFFFF)):
        cpu = Observed(((CTRL + 0x1F04, CTRL + 0x1F6C),))
        cpu.map_region(CTRL, len(images.controller), images.controller, False)
        cpu.regs[4] = arg
        cpu.lr = 0x44332200
        check("address helper return", cpu.run(CTRL + 0x1F04, stop_pc=cpu.lr, max_steps=64), "stop_pc")
        check("address conversion", cpu.regs[0], expected)
        observed[hex(arg)] = hex(cpu.regs[0])
    return observed


def verify(images, inputs=None):
    """Run the same control matrix on public fixtures or an optional captured share."""
    source = inputs or fixture()
    other_ring = 0x3C842400
    cases = {
        "stop": source,
        "stop_one": source.change(0x1F8, 1),
        "already_three": source.change(0x1F8, 3),
        "other_word": source.change(0x1F8, 4),
        "idle": source.change(0x1C8, 0),
        "invalid_start": source.change(0x1C8, 2),
        "empty": source.change(0x1E0, RING_PA),
        "last_byte": source.change(0x1E0, RING_PA + CAPACITY - 1),
        "at_end": source.change(0x1E0, RING_PA + CAPACITY),
        "below_base": source.change(0x1E0, RING_PA - 4),
        "distinct_rings": source.change(0x1E8, other_ring).change(0x1EC, 0x8000)
                         .change(0x1F0, other_ring).change(0x1F4, other_ring + 512),
    }
    if inputs:
        for request in (1, 2):
            cases[f"bit4_stop_{request}"] = source.change(0x1C4, 0x19).change(0x1F8, request)
    for count in (2047, 2048, 6144):
        cases[f"pcm_{count}"] = source.change(0x1E0, RING_PA + count).change(0x1F8, 0)

    results, routes = {}, {}
    for name, case in cases.items():
        try:
            c, w, result = trial(images, case, pcm=name.startswith("pcm_"))
            results[name] = result
            if name == "distinct_rings":
                check("second ring origin", c.mmio_reads[0x49EDC], other_ring)
            if name in ("stop", "bit4_stop_2"):
                routes[name] = routing(c, w)
            if name == "stop":
                other, peer, control = trial(images, case, fill=0x3C)
                check("scratch control", control, result)
                check("same route", routing(other, peer), routes[name])
                check("first release size", (len(result["share_stores"]), result["changed_bytes"]), (3, 3))
                results["rearm"], before = rearm(c, w, result["commands"], at_end=False)
                results["cold_rearm"] = cold_copy(images, case, before)
                results["rearm_at_end"], _ = rearm(other, peer, result["commands"], at_end=True)
            if name in ("at_end", "pcm_2048"):
                # The invalid producer leaves the original request outstanding.
                # After the normal PCM tick, the only new caller input is a stop request.
                if name == "pcm_2048":
                    c.write_bytes(SHARE + 0x1F8, struct.pack("<I", 2))
                    results["cold_after_pcm"] = cold_copy(images, case, c.read_bytes(SHARE, 512))
                follow = tick(c, w)
                check("next tick", (follow["commands"], follow["producer"], follow["active"],
                                    follow["ring_reads"], follow["ring_writes"], follow["error"]),
                      ([], ["0x1e4"], 0, 0, 0, result["error"]))
                check("next stores", follow["share_stores"],
                      [("0x5de00bf2", "0x1cc", 1, 0, 0), ("0x5de00c6a", "0x1f8", 2, 3, 0)])
                results[name + "_next"] = follow
        except Mismatch as error:
            raise Mismatch(f"{name}: {error}") from error
    results["rearm_pcm"], results["rearm_pcm_stop"] = rearm_pcm(images, source)
    return {
        "scope": "Offline CPU replay with explicit address views, WAIT scheduling and synthetic PCM controls.",
        "inputs": "c1c audio fields and controls" if inputs else "constructed audio fields",
        "first_program": images.first_name,
        "sha256": {name: PINS[name][1] for name in ("sa_zima_startup_minna1.bin", images.first_name,
                                                   "sa_zoom_nr.bin")},
        "producer_distance": word(source.share, 0x1E0) - RING_PA,
        "routes": routes,
        "setup_at_end": setup_checks(images, source),
        "loader_missing_inputs": dependencies(images),
        "address_controls": address_controls(images),
        "cases": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sabin-dir", type=Path, default=SABIN, help="ILCE-6400 v2.00 extracted sabin directory")
    parser.add_argument("--lpcm-first", action="store_true", help="Use the LPCM first-slot comparison")
    parser.add_argument("--capture", type=Path, help="Optional capture.json with existing c1c audio windows")
    parser.add_argument("--capture-sha256", help="Required digest for --capture")
    args = parser.parse_args(argv)
    if (args.capture is None) != (args.capture_sha256 is None):
        parser.error("--capture and --capture-sha256 must be supplied together")
    try:
        images = ensure_ready(args.sabin_dir, lpcm_first=args.lpcm_first)
        if args.capture:
            inputs, programs = captured(args.capture, args.capture_sha256, images)
            result = verify(images, inputs)
            result["capture_sha256"] = args.capture_sha256
            result["program_windows"] = programs
        else:
            result = verify(images)
    except (OSError, ValueError, KeyError, TypeError, zima.ZimaFault) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
