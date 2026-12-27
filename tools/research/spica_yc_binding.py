"""Verify retained ILCE-6400 v2.00 REC ownership and SFMC metadata lifetimes.

Python harness glue reuses the SPICA Unicorn machine for trace-driven CPU
windows. No board, live service, DMM implementation or reply generator.
"""
from __future__ import annotations

import argparse
import csv
import json
import struct
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from importlib.metadata import version
from itertools import pairwise
from pathlib import Path

import unicorn as uc

from tools.research.spica_stripe_replay import site_summary
from tools.research.spica_tap_replay import (
    CODE_END,
    DIAGNOSTICS,
    IMAGE_SHA256,
    ORIL_BASE,
    SP,
    TASK,
    Case,
    Machine,
    Mismatch,
    check,
    sha256,
)
from tools.research.spica_tap_replay import ensure_ready as read_image
from tools.research.spica_yc_replay import (
    COUNT,
    CTX,
    INSTANCE,
    MESSAGE,
    META,
    ROW,
    TIME,
    TRACES,
    VIDEO,
    YC,
    geometry,
)

QEMU = "ede67bdb4743560cbb12041f052923110b562051d5a4ee1abc3475672fe595bc"
# Each receipt pins its own trace, probe layout, plugin and paused samples.
CAPTURES = {
    "m57-30": "7ad6133858dc9c565951b5840b86d0f96f66f9cf42f724aff61cd74484ea82b6",
    "m57-hd": "0a90e990c4ec5bb10154d13f5028a351a33110f63afc06f0f30fb92146587baf",
    "m58-hd": "e6a043952f0ddffacae2f57843514180d6008b5dfa8ea72d99a658c27cb12456",
}
REGISTERS = (*[f"r{i}" for i in range(13)], "sp", "lr")
WALK, GATE, STREAM = 0x63C3DA3D, 0x6367AE9F, 0x6367A88B
SLOT_OFFSETS = {WALK: 0x228, GATE: 0x4C4, STREAM: 0x588,
                0x63C3D23B: 8, 0x63C3D2A1: 8, 0x6367A5DF: 0x1C}
POOL = META+0x84844
PENDING = META+0x849FC
STRIDE = 0xB3C


def u32(data, offset=0):
    return struct.unpack_from("<I", data, offset)[0]


def half(data, offset=0):
    return struct.unpack_from("<H", data, offset)[0]


def pinned(path, digest, limit):
    if not path.is_file():
        raise Mismatch(f"Missing {path}. Restore the retained input with SHA-256 {digest} at that path.")
    check(0 < path.stat().st_size <= limit, True, f"size of {path.name}")
    data = path.read_bytes()
    check(sha256(data), digest, f"SHA-256 of {path.name}")
    return data


@dataclass(frozen=True, slots=True)
class Hit:
    line: int
    name: str
    regs: tuple[int, ...]
    data: tuple[bytes, ...]

    def __getitem__(self, number):
        return self.regs[number]

    @property
    def sp(self):
        return self[13]

    @property
    def lr(self):
        return self[14]


def operand(regs, spec):
    expr, length = spec.split(":")
    reg, _, offset = expr.partition("+")
    return regs[REGISTERS.index(reg)] + int(offset or "0", 16), int(length)


def decode(event, line, specs):
    regs = tuple(int(event["regs"][key], 16) for key in REGISTERS)
    check(int(event["regs"]["cpsr"], 16) & 32, 32, f"Thumb state at {line}")
    data = []
    for spec, ref in zip(specs, event.get("deref", []), strict=True):
        raw = bytes.fromhex(ref["hex"])
        check((int(ref["addr"], 16), len(raw)), operand(regs, spec), f"operand at {line}")
        data.append(raw)
    return Hit(line, event["id"], regs, tuple(data))


def ensure_ready(image, directory):
    """Check stock pages at boot, recording and end, then index every hit."""
    return read_profile(image, directory, CAPTURES[directory.name], QEMU)[:2]


def read_profile(image, directory, digest, build):
    """Read an individually pinned capture and keep its operand layout for CPU replay."""
    receipt = json.loads(pinned(directory/"capture.json", digest, 128 << 10))
    check((receipt["label"], receipt["exit"], receipt["qemu"], receipt["args"]["cold"]),
          (directory.name, 0, build, True), "native run")
    logs = receipt["logs"]
    launch = json.loads(pinned(directory/"launch.json", logs["launch.json"], 8192))
    flags = ("LIVEVIEW_SOURCE", "MOVIE_CODEC_HLE", "MOVIE_4K30_CLOCK", "GOP_FIDELITY", "WORK_DMA")
    check(tuple(launch[key] for key in flags), ("bars", "1", "1", "1", "1"), "emulator configuration")
    check("cxd90014-sa.zoom-nr-release=on" in launch["QEMU_EXTRA"], True, "SA1 release enabled")
    sites, specs = {}, {}
    layout = pinned(directory/"profile.tsv", logs["profile.tsv"], 8192)
    for row in layout.decode("ascii").splitlines():
        arm, addr, name, *refs = row.split()
        check((arm, name in sites), ("av", False), "profile site")
        sites[name], specs[name] = int(addr, 16), refs
    check(sites, receipt["sites"], "recorded sites")
    check([f"{k}:{v}" for k in specs for v in specs[k]], receipt["refs"], "recorded operands")
    check(sorted({pc & ~4095 for pc in sites.values()}), receipt["pages"], "profile pages")
    for tag in ("boot", "c1record", "final"):
        for pc in receipt["pages"]:
            off = pc-ORIL_BASE
            pinned(directory/f"{tag}-{pc-0x60000000:x}.bin", sha256(image[off:off+4096]), 4096)
    raw = pinned(directory/"tcg.jsonl", logs["tcg.jsonl"], 12 << 20)
    check(raw.endswith(b"\n") and raw.count(b"\n") < receipt["cap"] == 95000, True, "trace end")
    hits = defaultdict(list)
    for line, text in enumerate(raw.splitlines(), 1):
        event = json.loads(text)
        key = event["id"]
        check((event["type"], int(event["va"], 16), event["hit"]),
              ("probe_hit", sites[key], len(hits[key])+1), f"profile hit {line}")
        hits[key].append(decode(event, line, specs[key]))
    return hits, sites, specs


def ordered(*hits):
    lines = [h.line for h in hits]
    if any(b <= a for a, b in pairwise(lines)):
        raise Mismatch(f"out of order or duplicated hit at {lines}")


def continuous_clock(hits):
    """The input traces have no missing or repeated ticks in this observed interval."""
    for prior, current in pairwise(hits):
        check(current[1], (prior[1]+1) & 0xFFFFFF, f"clock sample {current.line}")


def groups(t, *keys):
    return zip(*(t[k] for k in keys), strict=True)


@dataclass(frozen=True, slots=True)
class Frame:
    index: int
    row: bytes
    timing: bytes
    address: int
    size: int
    packet: Hit | None

    @property
    def handle(self):
        return half(self.row, 8)


def producers(t, hd, detailed):
    """Use complete 60-byte rows as identities within one run. Exclude preview slots."""
    unit, width, height = (0x295, 1920, 1080) if hd else (0x2D9, 3840, 2160)
    offers = t["offerhd" if hd else "offer4k"]
    names = ["pack", "packtime"]
    if detailed:
        names += ["share", "shared", "cached", "owner", "packed"]
    slots = ([x for x in t[k] if x[5] == 1] for k in names)
    frames = {}
    for i, (offer, pack, timing, *extra) in enumerate(zip(offers, *slots, strict=True)):
        owner, record = offer.data
        row, stamp = pack.data[0], timing.data[0]
        address, size = struct.unpack_from("<II", owner, 8)
        check(0 < half(owner) < 0xFFFF, True, "allocated image handle")
        check((offer[0], offer[1]-offer.sp, u32(record, 16)),
              (1, 0x4C if hd else 0x170, offer[4]+0x1C), "full REC record")
        check((owner[2:4], u32(owner, 4), size), (b"\x01\x01", unit, width*height), "one extent")
        check((pack[1], timing[1], pack.sp), (ROW, TIME, timing.sp), "slot 1 image and time")
        check((u32(row), u32(row, 4), u32(row, 8)), (1, unit, half(owner)), "REC identity")
        check((row[16:18], row[20:44], stamp[8:16], row[47]),
              (record[30:32], record[32:56], record[20:28], record[60]),
              "offer to REC")
        check(geometry(row), (width, height)*2+(0, 0, width, height)*2, "recorded rectangles")
        ordered(offer, pack, timing)
        packet = None
        if detailed:
            share, shared, cache, out, packet = extra
            ordered(offer, share, shared, cache, out, pack, timing, packet)
            check((share[0], share[1], share[2], share[4], share.sp),
                  (0x64359224, offer[4]+0x1C, 0, offer[1], offer.sp-32), "AllocShare arguments")
            check((share.data[0], shared[0], cache[0], out[2]), (owner, 0, share[0], ROW), "share")
            expected = struct.pack("<HBBI32x", half(owner), 0, 1, unit)
            check((shared.data[0], cache.data[0], out.data[0]), (expected, expected, row[:16]), "cache")
            check((packet.sp, packet.data[0][:4], u32(packet.data[0], 12), packet.data[0][64:]),
                  (pack.sp, b"SSYC", 6, row), "SSYC packet at production")
        check(row in frames, False, "ambiguous REC row")
        frames[row] = Frame(i, row, stamp, address, size, packet)
    check(len({x.handle for x in frames.values()}), len(offers), "distinct handles within run")
    check(len({x.row[0x14:0x38] for x in frames.values()}), 1, "stable image fields")
    return frames


class Replay(Machine):
    """Run original instructions from recorded entries, counting only CPU work."""
    def __init__(self, image, observed, starts, sites):
        super().__init__(image, Case(), observed, starts)
        self.vm.mem_protect(DIAGNOSTICS & ~4095, 4096, uc.UC_PROT_READ)
        self.pool_sites = {sites[k]: k for k in POOL_HITS if k in sites}
        self.expected = deque()
        self.reply = None
        self.path = []
        self.packet = None
        # Observed SFMC stacks, read-only SSYC windows and the SFMC heap.
        for addr, length in ((0x60AB4000, 0x3000), (0x60AD4000, 0x3000), (0x60B00000, 0x3000),
                             (0x7096C000, 0x8000), (0x71771000, 0x8F000)):
            perm = uc.UC_PROT_READ if addr == 0x7096C000 else uc.UC_PROT_READ | uc.UC_PROT_WRITE
            self.vm.mem_map(addr, length, perm)
            self.scratch.append((addr, length))
            self.ram.append((addr, length))

    def put_bytes(self, addr, data):
        self.put(addr, data, fmt=f"{len(data)}s")

    def get(self, addr, n):
        return bytes(self.vm.mem_read(addr, n))

    def _access(self, vm, op, addr, size, value, data):
        if addr >= 0xF0000000:
            raise Mismatch(f"unexpected MMIO at {addr:#x}")
        if 0x7096C000 <= addr < 0x70974000:
            check(self.packet <= addr and addr+size <= self.packet+124, True, "uncaptured packet byte")
        if self.reply is not None:
            pc = self.reg(15)
            if self.reply <= addr < self.reply+112 or pc in (0x63C1624A, 0x63C1624E, 0x63C1672C, 0x63C1672E):
                self.path.append((pc, addr, size, None if op == uc.UC_MEM_READ else value))

    def _visit(self, vm, pc, size, data):
        super()._visit(vm, pc, size, data)
        if pc not in self.pool_sites:
            return
        hit = self.expected.popleft()
        check((self.pool_sites[pc], self.reg(0)), (hit.name, hit[0]), f"pool event {hit.line}")
        if hit.name in NODE_HITS:
            check(self.get(hit[0], 6), hit.data[0][:6], f"index and flags at {hit.line}")
        if hit.name == "assigned":
            check((self.word(hit[5]), self.word(hit[7])), tuple(map(u32, hit.data)), "slot and record")
        if hit.name in ("both", "giveback", "queue"):
            check(self.reg(1), hit[1], "pool argument")

    def call(self, pc, hit):
        self.run(pc, hit.lr-1, dict(enumerate(hit.regs)))

    def open_image(self, frame, bind, opener, decoded, before, request, response, after, extent, bound):
        """Re-enter at the captured post-call state. Never supply an inferred service result."""
        slot = opener[1]
        self.packet = frame.packet[7]
        self.put_bytes(self.packet, frame.packet.data[0])
        self.put_bytes(opener.sp-0x800, b"\xA5"*0x1000)
        self.run(0x636309D8, regs={0: slot, 13: opener.sp})
        self.put_bytes(bind[1], bind.data[0])
        self.run(0x6367A38A, 0x6367A38E, dict(enumerate(bind.regs)))
        check(self.get(slot, 64), opener.data[0], "reader before image open")
        # A valid SSYC packet alone supplies no image. Use a separate output word.
        self.put(TASK, 0xA5A5A5A5)
        self.run(0x63C1668C, regs={0: slot, 1: TASK})
        check((self.reg(0), self.word(TASK)), (0, 0), "getter before image open")
        self.run(0x6367A3AC, 0x6367A3E6, dict(enumerate(opener.regs)))
        check(self.get(decoded.sp+0x88, 60), frame.row, "stock type-0 parser")
        check(self.get(before[0], 100), before.data[0], "initial open object")
        # Exclude the component lookup, then the service itself.
        self.run(0x6367A3F6, 0x63C16236, dict(enumerate(before.regs)))
        check(tuple(self.reg(k) for k in range(15)), request.regs, "open call registers")
        check(self.get(request[0], 24), request.data[0], "request prefix")
        self.reply = response.sp
        self.path.clear()
        self.put_bytes(self.reply, response.data[0])
        self.run(0x63C1623A, 0x6367A466, dict(enumerate(response.regs)))
        self.reply = None
        if self.observed:
            check(self.path, [(0x63C1623C, response.sp+8, 2, None),
                              (0x63C16246, response.sp+16, 4, None),
                              (0x63C1624A, before[0]+4, 4, frame.address),
                              (0x63C1624C, response.sp+20, 4, None),
                              (0x63C1624E, before[0]+52, 4, frame.size),
                              (0x63C1672C, before[0]+4, 4, None),
                              (0x63C1672E, slot+60, 4, frame.address)], "reply to reader")
        check(self.get(after.sp+0x24, 100), after.data[0], "decoded extent array")
        check(self.get(extent[1], 16), extent.data[1], "setter source")
        check(self.get(slot, 64), bound.data[0], "post-open reader")
        return self.word(slot+0x3C)


def service_pairs(t):
    """Distinguish SSYC from the image and from unrelated Open calls in the same trace."""
    packets, images = [], []
    for req, ret in groups(t, "request", "response"):
        ordered(req, ret)
        handle = half(req.data[0], 2)
        check((req.sp, req[0], req[1], req[4], req[7], req[8]),
              (ret.sp, req.sp+112, req.sp, req.sp+284, handle, req[2]),
              "request stack")
        check(req.data[0], struct.pack("<HH16xHH", 5, handle, 0x1111, 0), "Open header")
        check((ret[0], ret[4], ret[7], ret.data[0][:16]),
              (0, req[4], handle, struct.pack("<4HI4x", 0x8005, 0, handle, 0x1111, 1)), "Open reply")
        size = u32(ret.data[0], 20)
        if req[2] == 0x5700F9 and size != 0x180:
            (packets if size == 4096 else images).append((req, ret))
    return packets, images


def openings(m, t, frames, detailed):
    """Anchor a pair of opens to each caller, then join the reader to a unique REC row."""
    readers = defaultdict(list)
    roles = defaultdict(list)
    info_handles = defaultdict(set)
    getters = {row.data[0][4:]: get for row, get in
               zip(events(t, ("firstmeta", "nextmeta")), t["getaddr"], strict=True)}
    pins = iter(t["pin"])
    keys = ("bind", "opener", "decoded", "bound")
    if detailed:
        packets, images = service_pairs(t)
        extra = zip(packets, images, t["open"], t["opened"], t["extent"], strict=True)
    else:
        extra = [None] * len(t["bind"])
    for (bind, opener, decoded, bound), calls in zip(groups(t, *keys), extra, strict=True):
        frame = frames[decoded.data[0]]
        slot, header = opener[1], opener.data[0]
        ordered(bind, opener, decoded, bound)
        check((opener[0], slot-opener.sp, decoded[0], decoded[4], bound[4]),
              (YC, SLOT_OFFSETS[opener.lr], 1, slot, slot), "reader and caller")
        check((bind[0], bind.sp+176, decoded.sp+216, bound.sp, bound[1], bound[0]),
              (slot, opener.sp, opener.sp, decoded.sp, decoded.sp+40, 1), "reader stack")
        info = bind.data[0]
        check((header[40:60], u32(header, 28), u32(header, 32), u32(header, 36), u32(header, 60)),
              (info, bind[2], 0, 4096, 0), "initial SSYC reader")
        check((u32(info), u32(info, 8), u32(info, 12), u32(info, 16)),
              (0xE0B00, bind[2], 0, 4096), "metadata extent")
        check(bound.data[0], header[:60]+struct.pack("<I", frame.address), "image extent at +0x3c")
        if opener.lr not in (WALK, 0x63C3D2A1):
            pin = next(pins)
            ordered(bound, pin)
            check((pin[4], pin[5], pin.data), (YC, slot, (frame.row, frame.timing)), "parsed image and time")
        info_handles[frame.index].add(half(info, 4))
        roles[frame.index].append(opener.lr)
        if calls is not None:
            (mr, mp), (req, rsp), before, after, extent = calls
            ordered(frame.packet, mr, mp, bind, opener, decoded, before, req, rsp, after, extent, bound)
            check((mr.sp, mr[4], mr[7], u32(mp.data[0], 16)+0x60000000),
                  (bind.sp-0xF8, bind.sp+0x24, half(info, 4), frame.packet[7]), "metadata Open")
            check((bind[2], decoded.data[1], extent.data[0]), (frame.packet[7], header, header), "same reader")
            check((before.sp, after.sp, extent.sp, before[0], req.sp, req[4], req[7]),
                  (decoded.sp, decoded.sp, decoded.sp, decoded.sp+36, decoded.sp-0xF8, before[0], frame.handle),
                  "image Open")
            check((u32(rsp.data[0], 16), u32(rsp.data[0], 20)), (frame.address, frame.size), "first extent")
            check(before.data[0], struct.pack("<I96x", frame.handle), "empty extent list")
            check(after.data[0], struct.pack("<II44xI44x", frame.handle, frame.address, frame.size),
                  "address and length arrays")
            check((after[0], extent[0], extent[1], extent.data[1]),
                  (0, slot, after.sp+40, after.data[0][4:20]), "setter operands")
            addr = m.open_image(frame, bind, opener, decoded, before, req, rsp, after, extent, bound)
            check(addr, frame.address, "original reader store")
            if opener.lr != WALK and frame.row in getters:
                # Keep the actual setter output in place through the getter.
                get = getters.pop(frame.row)
                ordered(bound, get)
                check((get[0], get.data), (slot, bound.data), "getter input")
                m.call(0x63C1668C, get)
                check((m.reg(0), m.word(get[1])), (1, frame.address), "getter after image open")
        readers[opener.lr].append((frame, bound))
    check(next(pins, None), None, "unassociated pin")
    if detailed:
        check(len(getters), 0, "unassociated address getter")
    check(len(info_handles), len(frames), "all rows opened")
    handles = {h for owners in info_handles.values() for h in owners}
    check(len(handles), len(frames), "distinct packet handles")
    check(handles.isdisjoint(f.handle for f in frames.values()), True, "separate image handles")
    for idx, paths in roles.items():
        check(len(info_handles[idx]), 1, "same packet handle on repeated opens")
        check(paths[:-1] in ([WALK], [WALK, WALK]) and paths[-1] != WALK, True, "open paths")
    return readers


def set_target(m, target):
    """Reproduce just the timer stores using a measured main target as input."""
    m.run(0x63C3CDEE, 0x63C3CE22, {0: YC})
    check((m.words(YC+0x24, 2), m.word(YC+0x50)), ((0xFFFFFFFF, 0), 1), "reset target and threshold")
    m.put(TASK, target)
    m.run(0x63C3CE6A, 0x63C3CE7E, {0: YC, 1: TASK})
    check((m.words(YC+0x24, 2), m.word(YC+0x50)), ((target, 0), 0), "armed target and threshold")


def picture_gate(m, t, frames, readers, detailed):
    # The first use of this SFMC builder is an empty precursor. The second supplies ENC_START.
    empty, start = t["startrow"]
    select, = t["select"]
    check((empty.lr, empty.data[0], start.lr, select.lr),
          (0x63675FC3, bytes(60), 0x636764C9, 0x6369FDEF), "start and timing call sites")
    check(start.data[0] in frames and select.data[0][20:80] in frames, True, "REC rows for start and timing")
    start_frame = frames[start.data[0]]
    timing_frame = frames[select.data[0][20:80]]
    ordered(empty, start, select)
    for probe, frame in ((start, start_frame), (select, timing_frame)):
        prior = next(p for p in reversed(t["pin"]) if p.line < probe.line)
        check(prior.data, (frame.row, frame.timing), "most recent parsed row")
    if detailed:
        blank, image = t["startimg"]
        for src, out in ((empty, blank), (start, image)):
            m.put_bytes(src[1], src.data[0])
            m.put_bytes(src[3], b"\xA5"*32)
            m.run(0x63673F74, 0x63673FCA, dict(enumerate(src.regs)))
            check((m.reg(4), m.get(m.reg(4), 32)), (out[4], out.data[0]), "SFMC image arguments")
        message, = [h for h in t["dispatch"] if u32(h.data[0]) == 0x01022103]
        req, = t["startreq"]
        context, = t["image"]
        ordered(start, image, message, req, context, select)
        check((message[0], message[1], message[3], u32(message.data[0], 4)),
              (INSTANCE, MESSAGE, 0x639C7CED, 124), "start receiver")
        check((req[0], req[1], req.data[0]), (CTX, MESSAGE+8, message.data[0][8:]), "start payload")
        check(req.data[0][12:20], struct.pack("<II", META, 20), "metadata base and count")
        m.put_bytes(TASK, req.data[0])
        m.run(0x63D56170, regs={0: TASK+0x1000, 1: TASK})
        check((m.get(TASK+0x1798, 32), context[0], context.data[0]),
              (image.data[0], CTX, image.data[0]), "start context image projection")

    # The first miss preserves the target. M58 also captures both words at every comparator entry.
    target = t["gate"][0].data[1]
    check(t["gate"][0][0], 0, "observed initial miss")
    set_target(m, u32(target))
    for i, ((frame, bound), gate) in enumerate(zip(readers[GATE], t["gate"], strict=True)):
        ordered(select, bound, gate)
        check((gate[4], gate.data[0]), (YC, frame.timing), "first-picture timing")
        if not detailed:
            adjust, compare = t["adjust"][i], t["match"][i]
            ordered(bound, adjust, compare, gate)
            check((adjust.data, compare.data[0]), ((frame.timing, frame.row), target), "matched inputs")
            check((adjust[1], adjust[2]), (gate.sp+0x540, gate.sp+0x504), "adjustment inputs")
            check((compare[0], compare[1], compare[2]), (YC, gate[5], gate[6]), "actual comparator arguments")
        m.put_bytes(TASK, frame.timing)
        m.put_bytes(TASK+32, frame.row)
        m.run(0x63C16EB4, regs={0: YC+0x14, 1: TASK, 2: TASK+32})
        check((m.reg(0), u32(frame.timing, 4)), (gate[5], gate[6]), "adjusted frame key")
        m.run(0x63C3D2D0, regs={0: YC, 1: gate[5], 2: gate[6]})
        check((m.reg(0), m.get(YC+0x24, 8)), (gate[0], gate.data[1]), "comparison and clear")
        check(gate[0], int(i == len(t["gate"])-1), "first matching row")
    accept, = t["accept"]
    ordered(t["gate"][-1], accept, t["send"][0])
    check([f.index for f, _ in readers[GATE]],
          list(range(timing_frame.index+1, timing_frame.index+1+len(t["gate"]))), "fresh post-timing rows")
    check(m.words(YC+0x24, 2), (0xFFFFFFFF, 0), "consumed target")
    return start_frame, timing_frame, u32(target)


def pictures(m, t, readers, detailed):
    """Follow a reader into the matching metadata, sender, queue node and parameter."""
    sent = []
    continuous_clock(t["time"])
    updates = deque(t["time"])
    dispatch = [x for x in t["dispatch"] if u32(x.data[0]) == 0x01032103]
    records = sorted(t["firstmeta"]+t["nextmeta"], key=lambda x: x.line)
    inputs = [readers[GATE][-1], *readers[STREAM]]
    common = groups(t, "metadata", "getaddr", "send", "picnode", "param")
    for n, ((frame, bound), meta, msg, events) in enumerate(zip(inputs, records, dispatch, common, strict=True)):
        write, get, send, node, out = events
        ordered(bound, write, meta, get, send, msg, node, out)
        reader, index = write[1], send[1]
        record = META+STRIDE*index
        check((index < 20, write[0], write[3], meta[6 if n else 5]), (True, YC, record, record),
              "metadata allocation")
        check((write.sp, meta.sp, get.sp), (send.sp,)*3, "sender stack")
        check((write.data, get.data, reader, get[0]), (bound.data, bound.data, bound[4], reader), "reader")
        check((write.lr, get.lr, send.lr, get[1]-send.sp),
              (0x6367AABF, 0x6367AAD1, 0x6367AD61, 0x63C) if n else
              (0x6367B137, 0x6367B14B, 0x6367B1A7, 0x574), "first or later sender")
        check((meta.data[0][4:], meta.data[1]), (frame.row, frame.timing), "record contents")
        if n and detailed:
            later = t["later"][n-1]
            ordered(get, later, send)
            check((later[6], later.data[0]), (record, frame.row), "later handle source")
        check((u32(get.data[0], 60), send[0], send[2], send[3]),
              (frame.address, VIDEO-8, frame.address, frame.handle), "address getter and sender")
        body = msg.data[0][:48]
        check((msg[0], msg[1], msg[2], msg[3]), (INSTANCE, MESSAGE, 0x5700F9, 0x639C7CED), "dispatch")
        check(struct.unpack_from("<3I4xQIB3xI", body),
              (0x01032103, 48, 0, n, frame.address, n == len(inputs)-1, index), "picture fields")
        if detailed:
            stage, count = t["staged"][n], t["count"][n]
            ordered(send, stage, msg, count, node)
            check((stage.data[0], count[2], count[3]), (body, n+1, COUNT), "send prefix and counter")
        checks = 0
        while updates and updates[0].line < node.line:
            time = updates.popleft()
            ordered(msg, time, node)
            check((time[10], time.data), (record, meta.data), "timed metadata")
            # At 0x639d108e r1 still holds the clock word stored by 0x63d5b19c.
            # Replay the store and both distance calculations with a private SP.
            check((time[0]-time.sp, time.lr), (0x2B0, 0x63D5B1D9), "clock return")
            m.run(0x63D5B198, regs={0: SP+0x2B0, 1: time[1], 2: time[2], 3: time[3]})
            m.put_bytes(record+0x16C, time.data[1])
            earlier = bool(updates and updates[0].line < node.line)
            # The stop address alternates on the two arms of the same block.
            m.vm.ctl_flush_tb()
            m.run(0x639D108E, 0x639D1A04 if earlier else 0x639D10BC, {8: time[8], 10: record})
            check(m.reg(0) > m.reg(11), earlier, "unsigned timing test before the next node")
            checks += 1
        check(checks > 0, True, "missing timed record")
        check((node[0], node.data[0], node[1], out[1]), (CTX, body[8:], node.sp+52, node.sp+52),
              "linked picture payload")
        m.put_bytes(TASK, node.data[0])
        m.put(TASK+0x100+12, 0xA5A5A5A5)
        m.run(0x63D56932, 0x63D56936, {4: TASK+0x100, 5: TASK})
        check((m.word(TASK+0x100+12), u32(out.data[0], 12)), (frame.address, frame.address),
              "source word before 0x639d131c")
        sent.append(frame)
    check(len(updates), 0, "unused timing probes")
    if detailed:
        check((len(t["staged"]), len(t["count"]), len(t["later"])),
              (len(sent), len(sent), len(sent)-1), "picture coverage")
    check([f.index for f in sent], list(range(sent[0].index, sent[0].index+len(sent))), "REC span")
    return sent


def repeated_reads(m, t, readers):
    """Check the age test that leaves a row for another walk of the same list."""
    branches = sorted(t["retained"]+t["older"], key=lambda h: h.line)
    retry = None
    finished = []
    for (frame, bound), age, cmp, branch in zip(readers[WALK], t["aged"], t["agecmp"], branches, strict=True):
        ordered(bound, age, cmp, branch)
        if retry is not None:
            check(frame.index, retry, "next walk revisits the retained row")
        check((cmp.data, cmp[4], cmp.sp+0x228), (bound.data, YC, bound[4]), "same reader at age test")
        m.put_bytes(TASK, frame.timing)
        m.put_bytes(TASK+32, frame.row)
        m.run(0x63C16EB4, regs={0: YC+0x14, 1: TASK, 2: TASK+32})
        check(m.reg(0), age[1], "age operand")
        m.run(0x63D5B238, regs={0: age[0], 1: age[1]})
        check(m.reg(0), cmp[7], "24-bit age")
        check(branch.name, "retained" if cmp[7] <= cmp[3] else "older", "unsigned branch")
        if branch.name == "retained":
            retry = frame.index
        else:
            finished.append(frame.index)
            retry = None
    check((retry, finished), (None, list(range(len(t["offerhd"])))), "complete walk")
    return len(t["retained"])


POOL_CALLS = {"init": 0x63686A80, "alloc": 0x63686F88, "front": 0x63686594,
              "ack": 0x6368651C, "retire": 0x63686620, "clear": 0x63686A5C}
NODE_HITS = {"candidate", "claim", "pending", "mark4", "mark5", "testpair", "busy", "release"}
POOL_HITS = NODE_HITS | {"assigned", "queue", "head", "both", "giveback", "remove"}


def events(t, names):
    return sorted((hit for key in names for hit in t[key]), key=lambda x: x.line)


def construct_lists(m):
    # Constructor calls at 0x63686d76 and 0x63686d7c. The guest links the nodes.
    m.run(0x63C4A13C, regs={0: POOL})
    m.run(0x63C4A216, regs={0: PENDING})


def replay_pool(m, t):
    """Replay only the observed call order. No host allocation or release decisions."""
    construct_lists(m)
    if m.observed:
        m.expected = deque(events(t, POOL_HITS))
    indices = []
    for call in events(t, POOL_CALLS):
        check(call[0], META, "output object")
        m.call(POOL_CALLS[call.name], call)
        if call.name == "alloc":
            index = m.word(call[1])
            check((m.reg(0), m.word(call[2])), (1, META+STRIDE*index), "allocation")
            indices.append(index)
    check(len(m.expected), 0, "unreplayed pool hits")
    check(indices, [s[1] for s in t["send"]], "all sender indices")
    return Counter(indices)


def check_return(t):
    """Compare the image and timing records at allocation, use and release."""
    meta = events(t, ("firstmeta", "nextmeta"))
    uses = groups(t, "head", "usemeta", "ack", "mark5", "retire", "both", "release", "remove")
    allocs = groups(t, "alloc", "assigned", "queue", "metadata", "send")
    pairs = zip(t["output"][::2], t["output"][1::2], strict=True)
    for i, (row, inputs, outputs, messages) in enumerate(zip(meta, allocs, uses, pairs, strict=True)):
        alloc, assigned, queue, write, send = inputs
        head, use, ack, mark, retire, both, release, remove = outputs
        first, second = messages
        ordered(alloc, assigned, queue, write, row, send, first, second, head, use, ack, mark, retire,
                both, release, remove)
        index, ptr = send[1], write[3]
        check((alloc[1]-alloc.sp, alloc[2]-alloc.sp), (0x644, 0x640) if i else (0x580, 0x57C),
              "allocation destinations")
        check((assigned[5], assigned[7], u32(assigned.data[0]), u32(assigned.data[1])),
              (alloc[1], alloc[2], index, ptr), "output argument stores")
        check(queue.data[0][:6], struct.pack("<I2x", index), "unmarked pending ticket")
        check((first.data[0][:8], second.data[0][:8]),
              (struct.pack("<II", 2*i, index), struct.pack("<II", 2*i+1, index)), "output pair")
        check((head[0], use[1], head.data, use.data), (ptr, ptr, row.data, row.data), "consumed metadata")
        check((ack[1], mark[0], both[1], u32(release.data[0]), u32(remove.data[0])),
              (index, both[3], index, index, both[3]), "release by index")
        check((mark.data[0][4:6], both.data[0][4:6], release.data[0][4], release[3]),
              (b"\x01\x00", b"\x01\x01", 1, 0), "mark and release values")


def omission(m, t, omit):
    """Independent controls omit input calls before the first retire, retaining the actual scan."""
    construct_lists(m)
    indices = []
    for call in events(t, POOL_CALLS):
        if call.name not in omit:
            m.call(POOL_CALLS[call.name], call)
        if call.name == "alloc":
            indices.append(m.word(call[1]))
            if len(indices) == 3:
                break
    check(indices, [0, 1, 2 if omit else 0], "third allocation")
    return indices


def legacy(m, directory):
    """Replay the actual compare entries on the older E3000005 traces, which lack Open replies."""
    summary = {}
    tags = (b'"id":"select"', b'"id":"setyc"', b'"id":"pin"', b'"id":"cmp"',
            b'"id":"gate"', b'"id":"accept"', b'"id":"send"')
    with TRACES.open(encoding="ascii", newline="") as stream:
        for record in csv.DictReader(stream):
            name = record["trace"]
            raw = pinned(directory/name/"trace.jsonl", record["sha256"], 48 << 20)
            current = pending = timing_handle = target = None
            checks = matched = accepted = sends = 0
            for line, text in enumerate(raw.splitlines(), 1):
                if not any(key in text for key in tags):
                    continue
                event = json.loads(text)
                key = event["id"]
                if key == "select":
                    row = bytes.fromhex(event["deref"][0]["hex"])[20:80]
                    check((line, sha256(row)), (int(record["select"]), record["row_sha256"]), "timing row")
                    timing_handle = half(row, 8)
                elif timing_handle is None:
                    continue
                elif key == "setyc":
                    regs = event["regs"]
                    check((target, int(event["va"], 16), int(regs["r4"], 16)),
                          (None, 0x63C3CE7C, YC), "target store")
                    target = int(regs["r0"], 16)
                    set_target(m, target)
                elif key == "pin":
                    current = int(event["regs"]["r5"], 16)
                elif key == "cmp":
                    check(int(event["va"], 16), 0x63C3D2D0, "comparison site")
                    cmp = decode(event, line, ("r0+0x24:8",))
                    check((cmp[0], cmp.lr, current, pending), (YC, 0x6367AF03, cmp.sp+0x4C4, None),
                          "new reader after timing")
                    check((m.get(YC+0x24, 8), u32(cmp.data[0])), (cmp.data[0], target), "held target")
                    m.call(0x63C3D2D0, cmp)
                    pending = m.reg(0)
                    current = None
                    checks += 1
                elif key == "gate":
                    check(int(event["regs"]["r0"], 16), pending, "original gate return")
                    matched += pending
                    pending = None
                elif key == "accept":
                    check((matched, sends), (1, 0), "match before first picture")
                    accepted += 1
                elif key == "send":
                    check((accepted, int(event["regs"]["r3"], 16) != timing_handle),
                          (1, True), "picture after match has another handle")
                    sends += 1
            check((sends, accepted, matched, pending), (int(record["pictures"]), int(sends > 0), accepted, None),
                  "legacy stream")
            summary[name] = (target, checks, sends)
    check(len(summary), 14, "legacy series")
    return summary


def verify(image_path, archive, timing=None):
    image = read_image(image_path)
    starts, runs = {}, {}

    def paired(name, run, sites):
        results = []
        for observed in (True, False):
            m = Replay(image, observed, starts, sites)
            values = run(m)
            results.append({"summary": values, "windows": len(m.windows), "digest": m.digest()})
        check(results[0], results[1], f"{name} without observers")
        runs[name] = results[0]

    for name in CAPTURES:
        t, sites = ensure_ready(image, archive/name)
        detailed = name.startswith("m57")
        frames = producers(t, name.endswith("hd"), detailed)

        def session(m, t=t, frames=frames, detailed=detailed):
            readers = openings(m, t, frames, detailed)
            start, timing_row, target = picture_gate(m, t, frames, readers, detailed)
            sent = pictures(m, t, readers, detailed)
            report = {"rows": len(frames), "opens": len(t["opener"]), "target": target,
                      "rec_ordinals": [start.index, timing_row.index, sent[0].index, sent[-1].index],
                      "handles": [start.handle, timing_row.handle, sent[0].handle],
                      "pictures": len(sent), "addresses": len({x.address for x in sent}),
                      "packet_bases": len({x[2] for x in t["bind"]}), "walks": len(readers[WALK]),
                      "indices": Counter(x[1] for x in t["send"]), "candidates": len(readers[GATE]),
                      "projection": sha256(start.row[0x14:0x38])}
            if not detailed:
                report["retained"] = repeated_reads(m, t, readers)
                report["allocations"] = replay_pool(m, t)
                check_return(t)
            return report

        paired(name, session, sites)
        if not detailed:
            for omit in ((), ("front",), ("ack",), ("front", "ack")):
                paired("omit-" + ("-".join(omit) or "none"), lambda m, t=t, omit=omit: omission(m, t, omit), {})
    if timing is not None:
        paired("legacy", lambda m: legacy(m, timing), {})
    check(all(ORIL_BASE+4096 <= pc < CODE_END for pc in starts), True, "stock instruction range")
    check(sha256(image_path.read_bytes()), IMAGE_SHA256, "post-run image")
    return {"image": IMAGE_SHA256, "captures": CAPTURES, "unicorn": version("unicorn"),
            "sites": site_summary(starts), "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image_path", type=Path, help="stock ILCE-6400 v2.00 av-cam.bin")
    parser.add_argument("archive", type=Path, help="parent of m57-30, m57-hd and m58-hd")
    parser.add_argument("timing", type=Path, nargs="?", help="optional parent of E3000005 4k24/ and field24/")
    print(json.dumps(verify(**vars(parser.parse_args())), sort_keys=True))


if __name__ == "__main__":
    main()
