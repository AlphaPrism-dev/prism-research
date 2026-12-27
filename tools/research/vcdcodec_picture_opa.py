"""Follow captured ILCE-6400 2.00 PICTURE slots through original IMOLA code.

Python glue for the existing Unicorn CXD instruction and RTOS harnesses.
The private P62 inputs came from ARM under WBI. There is no live machine,
fabricated completion, pixel memory or video output in this experiment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

import unicorn as uc

from project_paths import PROJECT_ROOT
from tools.research import cxd_mips32_isa as cxd
from tools.research import vcdcodec_avc_geometry as geo
from tools.research import vcdcodec_input_path as ip
from tools.research.vcdcodec_input_path import Mismatch, check, word

ALIAS = 0x20000000
POOL = 0x81F0EA00
HEADER = 0x81D800C0
DOOR = 0x80000000
VCD = ip.DEFAULT_DEV / "nflasha15_unpacked/codec/vcd_firmware.bin"
PINS = {
    "m64-hd": "578a58dfaaf69419bdef14663049fcb8007d8727884350be3b08dbb94e7f171b",
    "m64-30": "fbd695c67c1109f0be7f4e1b3d59bd1574eaafcc81d56396a43c596df92bd801",
}
SITES = {
    "bases": 0x639D35EC, "init_packet": 0x639D2608, "create_packet": 0x639D26C0,
    "system_door": 0x639D3746, "header": 0x63D5A828, "start_packet": 0x639D2D42,
    "doorbell": 0x639D3754, "picnode": 0x639D130C, "param": 0x639D131C,
    "opacopy": 0x639BAA6C, "aftercopy": 0x639BAA70, "issue": 0x639BA702,
    "slot": 0x639D2E1A, "nested": 0x639D2E42, "nested_done": 0x639D2E46,
    "control": 0x639D2E66, "packet": 0x639D2F84,
}


def require(ok, label):
    if not ok:
        raise Mismatch(label)


def patch_word(buf, offset, value):
    """Build a distinct control input. The original bytes remain immutable."""
    return buf[:offset] + struct.pack("<I", value) + buf[offset + 4:]


def pinned(path, digest):
    if not path.is_file():
        raise Mismatch(
            f"Missing private P62 input {path}. Restore the archived pair under --captures with "
            'mkdir -p "$CAPTURES" && cp -R "$P62_ARCHIVE"/m64-{hd,30} "$CAPTURES"/. '
            'A fresh run has a different identity.'
        )
    raw = path.read_bytes()
    check(f"{path.name} SHA-256", hashlib.sha256(raw).hexdigest(), digest)
    return raw


def ensure_ready(vcd: Path, captures: Path):
    """Only these archived ARM receipts and the pinned updater image are inputs."""
    if not vcd.is_file():
        raise Mismatch(f"Missing {vcd}. Extract the stock updater with "
                       "python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe "
                       "or pass --vcd from an existing extraction.")
    raw = ip._pinned(vcd, 5_445_340, ip.VCD_SHA256)
    return raw, {key: load_clip(captures / key, pin) for key, pin in PINS.items()}


def reg(row, index):
    return int(row["regs"][f"r{index}"], 16)


def block(row, length, address, index=0):
    field = row["deref"][index]
    data = bytes.fromhex(field["hex"])
    check(f"{row['id']}[{index}] span", (int(field["addr"], 16), len(data)), (address, length))
    return data


def prefixes(log):
    """Parse only the device model's observed 48-byte command prefixes."""
    out = []
    for line in log.splitlines():
        if b"imola: cmd #" not in line:
            continue
        match = re.search(rb"cmd #(\d+) core=(\d+) op=0x(..) pkt=\[([a-f0-9 ]+)\]", line)
        parts = re.findall(rb"w(\d+)=0x([a-f0-9]+)", line)
        require(match and [int(i) for i, _ in parts] == list(range(10)), "incomplete HLE prefix")
        header = bytes.fromhex(match[4].decode())
        check("HLE ordinal and type", (int(match[1]), len(header), *header[:2]),
              (len(out) + 1, 8, int(match[2]), int(match[3], 16)))
        out.append(header + struct.pack("<10I", *(int(n, 16) for _, n in parts)))
    return out


class Trace:
    """Consume only the selected sites, in trace order, with no index-only joins."""

    def __init__(self, profile, trace):
        profile_sites = {row[2]: int(row[1], 16) for line in profile.decode().splitlines()
                         if len(row := line.split()) >= 3 and row[0] == "av"}
        require(SITES.items() <= profile_sites.items(), "P62 profile sites")
        self.rows = (row for line in trace.splitlines() if (row := json.loads(line)).get("id") in SITES)
        self.hits = Counter()

    def take(self, label):
        row = next(self.rows, None)
        require(row and row["id"] == label, f"expected next P62 site {label}")
        self.hits[label] += 1
        check(label, (row["type"], int(row["va"], 16), row["hit"]),
              ("probe_hit", SITES[label], self.hits[label]))
        return row

    def copy(self, size, source=None):
        before, after = self.take("opacopy"), self.take("aftercopy")
        dest = reg(before, 0)
        check("OPA transfer", (reg(before, 2), reg(after, 8)), (size, dest))
        if source is not None:
            check("OPA source", reg(before, 1), source)
        return dest, block(after, 64, dest)[:size]

    def packet(self, label, slot, prefix):
        pkt = block(self.take(label), 64, slot + ALIAS)
        require(pkt[:48] == prefix, f"{label} vs HLE prefix")
        self.notify(pkt[0], slot)
        return pkt

    def notify(self, group, slot):
        row = self.take("doorbell" if group else "system_door")
        check("doorbell inputs", tuple(reg(row, i) for i in range(4)),
              (group, slot + ALIAS, DOOR, 0xF4004000))


@dataclass(frozen=True)
class Picture:
    packet: bytes
    source: bytes
    meta: bytes = b""
    payload: bytes = b""

    @property
    def image(self):
        return word(self.source)

    @property
    def last(self):
        return bool(self.packet[8] & 1)


@dataclass(frozen=True)
class Clip:
    base: int
    header: bytes
    init: bytes
    create: bytes
    start: bytes
    pool: bytes
    pictures: tuple[Picture, ...]

    @property
    def geometry(self):
        return struct.unpack_from("<3I", self.pool, 12)

    def slot(self, group):
        return word(self.header, 0x18 + 8 * group)


def read_picture(t, clip, previous, index, prefix):
    node, param = t.take("picnode"), t.take("param")
    row = block(node, 40, reg(node, 2))
    src = reg(param, 1)
    args = b"".join(block(param, size, src + 128 * j, j)
                    for j, size in enumerate((128, 128, 128, 128, 12)))
    check("parameter context", reg(param, 0), 0x643778F4)
    aux = reg(param, 5) + 0x808
    nested = bool(args[7] & 1)
    check("node, parameter id", (word(row, 8), word(args), word(row, 16)),
          (index, index << 16, word(args, 12)))
    dest = []
    for offset, size in ((12, 64), (76, 256), (332, 64), (None, 22 if nested else 0),
                         (396, 64), (None, 0), (460, 64)):
        origin = src + offset if offset is not None else (aux if size else 0)
        address, part = t.copy(size, origin)
        dest.append(address)
        if offset is not None:
            require(part == args[offset:offset + min(size, 64)], "OPA copy prefix")
        elif size:
            require(part == block(param, 22, aux, 5), "nested source vs copy")
    issued = t.take("issue")
    staging = block(issued, 56, int(issued["regs"]["sp"], 16))
    check("pre-conversion OPA aliases", struct.unpack_from("<5I", staging, 16),
          tuple(dest[j] for j in (0, 1, 2, 4, 6)))
    slot = clip.slot(1)
    require(block(t.take("header"), 64, HEADER + ALIAS) == clip.header, "picture header")
    require(block(t.take("slot"), 64, slot + ALIAS) == previous, "previous slot contents")
    meta = patch_word(args[332:396], 4, dest[3])
    if nested:
        check("nested source address and size", (word(args, 336), word(args, 340)), (aux, 0x10016))
        require(block(t.take("nested"), 64, dest[2]) == meta, "nested alias")
        meta = patch_word(meta, 4, dest[3] - ALIAS)
        require(block(t.take("nested_done"), 64, dest[2]) == meta, "nested bus address")
    ctrl = t.take("control")
    check("post-conversion aliases", (reg(ctrl, 8), reg(ctrl, 9)), (dest[2], dest[0]))
    require(block(ctrl, 64, dest[2]) == meta, "post-conversion metadata")
    source = block(ctrl, 64, dest[0], 1)
    require(source == args[12:76], "parameter vs P0")
    check("recorded P0 fields", (word(source, 4), word(source, 16), source[20]), (0, 1, 1))
    pkt = t.packet("packet", slot, prefix)
    check("PICTURE envelope", struct.unpack_from("<9I", pkt),
          (0x1F01, (index << 16) | 1, word(args, 4), word(previous, 12) & ~255,
           dest[0] - ALIAS, 0, dest[2] - ALIAS if nested else 0, 0, 0))
    check("four trailing addresses", struct.unpack_from("<4I", pkt, 36),
          tuple(w - ALIAS for w in struct.unpack_from("<4I", staging, 36)))
    require(block(t.take("header"), 64, HEADER + ALIAS) == clip.header, "paired command header")
    t.notify(1, slot)
    return Picture(pkt, source, meta if nested else b"", block(param, 22, aux, 5) if nested else b"")


def load_clip(folder, pin):
    manifest = json.loads(pinned(folder / "capture.json", pin))
    require(manifest["finished"] and manifest["exit"] == 0, "unfinished capture")
    samples = {s["tag"]: s["hashes"] for s in manifest["samples"]}

    def log(name):
        return pinned(folder / name, manifest["logs"][name])

    def sample(tag, addr):
        return pinned(folder / f"{tag}-{addr:x}.bin", samples[tag][hex(addr)])

    t = Trace(log("profile.tsv"), log("tcg.jsonl"))
    commands = prefixes(log("unimp.log"))
    count = (len(commands) - 5) // 2
    check("command order", [r[1] for r in commands], [13, 15, 30] + [31, 35] * count + [16, 17])
    bases = t.take("bases")
    base = reg(bases, 0)
    check("ARM setup operands", (base, reg(bases, 1), reg(bases, 2)), (0x81000000, HEADER - 192, 0x68))
    table = sample("c1record", HEADER - 192)
    require(not any(table[:192]), "unexpected model boot area")
    header = table[192:256]
    check("group count and layout", (header[20], header[56]), (4, 1))
    system, slot = word(header, 24), word(header, 32)
    init = t.packet("init_packet", system, commands[0])
    create = t.packet("create_packet", system, commands[1])
    ctx = sample("c1record", 0x043778F4)
    require(create[24:56] == b"".join(ctx[i:i + 8] for i in (32, 56, 44, 24)), "CREATE vs context banks")
    check("OPA base and stride", struct.unpack_from("<II", ctx, 120), (POOL + ALIAS, 1024))
    pool = sample("c1record", POOL)
    check("late pool size", len(pool), 524288)
    for tag in ("c1a", "c1c"):
        require(sample(tag, POOL)[:4096] == pool[:4096], "unstable START blocks")
    for j, size in enumerate((128, 448, 64, 768)):
        address, part = t.copy(size)
        check("start alias", address, POOL + ALIAS + j * 1024)
        require(part == pool[j * 1024:j * 1024 + 64], "START prefix vs pool")
    require(block(t.take("header"), 64, HEADER + ALIAS) == header, "START header vs sample")
    start = t.packet("start_packet", slot, commands[2])
    check("START pointers", struct.unpack_from("<2I", start, 12), (POOL, POOL + 1024))
    clip = Clip(base, header, init, create, start, pool, ())
    previous = start
    pictures = []
    for i in range(count):
        pic = read_picture(t, clip, previous, i, commands[3 + 2 * i])
        pictures.append(pic)
        previous = pic.packet[:1] + b"\x23" + pic.packet[2:]
        require(previous[:48] == commands[4 + 2 * i], "paired prefix")
    require(block(t.take("header"), 64, HEADER + ALIAS) == header, "final header")
    t.notify(1, slot)
    t.notify(0, system)
    require(next(t.rows, None) is None, "trailing P62 event")
    return replace(clip, pictures=tuple(pictures))


# Each task runs only when the original producer has queued its input.
RELEASED = 0x800DAC18
MBP_POLL, VBB_POLL = 0x8010B204, 0x800089D8
MBP_SETUP = [(0x8010B43C, 0xBF048020, True, 34), (0x8010B440, 0xBF073600, True, 2),
             (0x8010B444, 0xBF073604, True, 2), (0x8010B44C, 0xBF073608, True, 2)]
VBB_SETUP = [(0x80008970, 0xBF07302C, True, 0xFFFFFFFF), (0x80008978, 0xBF073028, True, 388),
             (0x8000E204, 0xBF07600C, True, 771), (0x8000E20C, 0xBF076008, True, 1028)]


def init_io(mask):
    """The IRQ mask is a read/modify/write input, never a ready indication."""
    result = []
    for group in range(4):
        new = mask | 1 << (8 + group)
        result.extend([(0x800E0CCC, 0xBF044010 + group * 4, True, 0),
                       (0x80007DF0, 0xBE0000C4, False, mask),
                       (0x80007E00, 0xBE0000C4, True, new)])
        mask = new
    return result + [(0x800E71F8, 0xBF048004, True, 0x3F5),
                     (0x800E7408, 0xBF047004, True, 0x1010101), (0x800DC834, ip.ACK, True, DOOR)]


class Receiver(geo.Codec):
    """Execute stock handlers, with separate windows for the unavailable bus links."""

    def initialize_contract(self):
        rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
        require(not any(self.raw[0x19E740:0x1A9000]), "dynamic pool storage")
        self.uc.mem_protect(0x19F000, 0xA000, rw)
        for pa in (0x1E000000, 0x1F047000, 0x1F048000):
            self.uc.mem_map(pa, 4096, rw)
        self.call(0x800F6B08, end=0x800F6BC8)
        # Freeze the diagnostic rings via the original guest operation.
        for ring in (1, 16, 19, *range(21, 30), 33, *range(35, 40), 44):
            self.call(0x800F7000, ring)

    def boundary(self, pc):
        if pc == ip.DRIVER_WAIT and self.end == VBB_POLL:
            require(self.count(7) > 0, "empty driver receive")
            return False
        return super().boundary(pc)

    def _hook_code(self, cpu, pc, size, user_data):
        if pc == ip.DISPATCH:
            self.received = (self.reg(4), self.read(self.reg(5), 64))
        elif pc in (0x800DD1B8, 0x800DD22C, 0x80119420, 0x800EB3E0, 0x800EBC88):
            self.observed.setdefault(pc, []).append(tuple(self.reg(i) for i in range(2, 8)))
        elif pc in (0x8010B1E4, 0x8000897C):
            self.poll_entry = pc, tuple(self.reg(i) for i in (4, 5, 6, 7, 29))
        super()._hook_code(cpu, pc, size, user_data)

    def unmapped_control(self, pc, offset):
        """Replay the plain MIPS prologue without hooks or a mapped device page."""
        entry, regs = self.poll_entry
        check("unsupported load", (self.u32(pc), self.reg(2)), (0x8C420000 | offset, ip.VBB))
        cpu = uc.Uc(uc.UC_ARCH_MIPS, uc.UC_MODE_MIPS32 | uc.UC_MODE_LITTLE_ENDIAN)
        pages = {entry & 0x1FFFF000, (regs[4] - 96) & 0x1FFFF000}
        if pc == VBB_POLL:
            pages.update((regs[0] & 0x1FFFF000, regs[2] & 0x1FFFF000))
        for page in pages:
            cpu.mem_map(page, 4096)
            cpu.mem_write(page, self.read(page, 4096))
        for index, value in zip((4, 5, 6, 7, 29), regs, strict=True):
            cpu.reg_write(self.uc_gprs[index], value)
        try:
            cpu.emu_start(entry, pc + 4)
        except uc.UcError as exc:
            check("unmapped control", (exc.errno, cpu.reg_read(self.mc.UC_MIPS_REG_PC),
                                       cpu.reg_read(self.uc_gprs[2])),
                  (uc.UC_ERR_READ_UNMAPPED, pc, ip.VBB))
        else:
            raise Mismatch("unmapped poll unexpectedly completed")

    def local(self, addr):
        # Only the packet and OPA windows are staged. Never translate image tokens.
        offset = addr - self.base
        require(0xC00000 <= offset < 0x2000000, "outside fixture RAM")
        return cxd.IMAGE_BASE + offset

    def boot(self, clip, base, second):
        self.restore_pages(self.initial)
        self.base, self.clip = base, clip
        self.put(self.local(HEADER), clip.header)
        for addr, value in ((0x60, base), (0x64, second), (0x90, HEADER - 192)):
            self.put(0xBE000000 + addr, value)
        self.call(0x80005254, end=0x80005574 if base == second else ip.ASSERT,
                  via=(0x8000527C, 0x80005284, 0x80005288),
                  expected_io=[(0x80005258, 0xBE000068, True, 0), (0x80005264, 0xBE000060, False, base),
                               (0x8000526C, 0xBE000064, False, second),
                               (0x80005274, 0xBE000090, False, HEADER - 192)])
        check("KSEG1 stores", struct.unpack("<3I", self.read(0x80660000, 12)), (base, 0, HEADER - 192))
        if base != second:
            check("unequal bases", (self.reg(31), self.reg(6)), (0x800052A8, 0xAE))
            return
        check("boot descriptor", struct.unpack("<2I", self.read(self.local(word(clip.header, 8)), 8)),
              (base + 0x660000, 0x3A040))

    def notify(self, packet):
        """Conditional ISR entry. The nesting word, stack and queue are guest-produced."""
        group = self.mailbox_group = packet[0]
        require(group in (0, 1), "unsupported mailbox group")
        self.put(self.local(self.clip.slot(group)), packet)
        port = 0xBF044000 + 4 * group
        check("before IRQ", (self.count(3), self.u32(0x802EC910)), (0, 0))
        self.put(port, DOOR)
        self.call(0x80004B24, end=0x80004B78, via=(0x80004964, 0x80004B70))
        stack = self.reg(29)
        check("IRQ entry", (stack, self.u32(0x802EC910)), (0x802ED89C, 1))
        self.call(0x800078A8 + group * 36, stack=stack, end=0x800078C0 + group * 36,
                  via=(0x800079D0, 0x8011D100, 0x800F1720, 0x80007A5C),
                  expected_io=[(0x800079F8, port, False, DOOR), (0x80007A5C, port, True, 0)])
        self.call(0x80004C88, end=0x80004C9C)
        pa, stride, capacity, _, head = struct.unpack("<I4H", self.read(ip.MSG_BASE + 3 * 64 + 12, 12))
        check("IRQ exit", (self.count(3), self.u32(0x802EC910), stride, head < capacity), (1, 0, 132, True))
        check("queue 3 message", struct.unpack("<H4xH4xI", self.read(pa + head * stride, 16)),
              (0x200 + group, 4, DOOR))

    def replies(self, senders, masks):
        check("INIT senders", [r[3] for r in self.observed[0x800DD1B8]], senders)
        check("INIT comparisons", [r[:2] for r in self.observed[0x800DD22C]], [(30, m) for m in masks])
        check("incomplete INIT", (self.u32(self.manager), self.count(3)), (1, 0))

    def prepare(self, clip, base, mask):
        self.boot(clip, base, base ^ 0x1000000)
        self.boot(clip, base, base)
        self.call(0x800F456C)
        self.call(0x800F3394)
        self.put(0xBE0000C4, mask)
        self.notify(clip.init)
        self.run_task(3, (0x800DACC4, 0x800DB68C, ip.DISPATCH, 0x800E3900, 0x800DDA24,
                          0x800E06CC, 0x800E08B4, 0x800E1A8C, 0x800DC834, 0x800DF534),
                      end=RELEASED, visits=3, expected_io=init_io(mask))
        self.manager, packet = self.received
        require(packet == clip.init and 0x800DBA24 in self.path, "INIT dispatch and manager construction")
        self.adaptor, self.checker = self.u32(self.manager + 12), self.u32(self.manager + 16)
        self.replies([6, 13], [8, 24])
        self.message(4, 0x8350, 0)
        self.run_task(4, (0x80041FD8, 0x8011B9E4), end=ip.PROXY_NEXT)
        self.proxy = self.reg(18)
        for q in (11, 12):
            self.task(q, [(0x8340, 0)], ())
            self.pump(0x345, 0, 0x80041E5C)
        check("proxy reply", self.count(3), 1)
        self.call(0x800DAB90, self.manager - 4, end=RELEASED, via=(0x800DF534, 0x8011B9E4))
        self.replies([10], [28])
        check("task 21 jump table and OR mask",
              (self.u32(0x8018D708 + (21 - 6) * 4), self.u32(0x800DD29C)), (0x800DD294, 0x34420002))
        self.message(21, 0x8300, 12)
        self.message(7, 0x8300, 0)
        before = self._ram()
        self.run_task(21, (0x80108B94, 0x8010B278, 0x8010B1E4), end=MBP_POLL, expected_io=MBP_SETUP)
        self.unmapped_control(MBP_POLL, 0x2010)
        check("no MBP reply", (self.count(21), self.count(3)), (1, 0))
        self.restore_pages(before)
        self.put(self.local(POOL), clip.pool[:4096])
        return self._ram()

    def stage_picture(self, pic):
        self.put(self.local(word(pic.packet, 16)), pic.source)
        if pic.meta:
            self.put(self.local(word(pic.packet, 24)), pic.meta)
            self.put(self.local(word(pic.meta, 4)), pic.payload)

    def receive(self, packet, error=0):
        """Real queue and dispatcher with no manager-state override."""
        self.notify(packet)
        creating = packet[1] == 15
        response = 0x80FF2000 if creating else DOOR | error
        self.call(0x800DAB90, self.manager - 4, end=RELEASED if creating or error else ip.REPORT,
                  via=(0x8011B678, 0x800DACC4, 0x800DB68C, 0x80119908, ip.DISPATCH,
                       0x800E3900, 0x800DC834),
                  expected_io=[(0x800DC834, ip.ACK + 4 * packet[0], True, response)])
        require(self.received == (self.manager, packet), "64-byte mailbox copy")
        check("reported group", self.u32(0x8018DA48 + 24 * packet[0] + 8), ip.ACK + 4 * packet[0])
        check("no admission", (self.u32(self.manager), self.count(6), 0x800E39A4 in self.path), (1, 0, False))
        if not creating and not error:
            check("later manager report", (self.reg(6), self.reg(7), self.reg(31)), (1, 0x2000, 0x800DE8E0))
            if packet[1] == 31:
                check("P0 address", self.observed[0x80119420][0][2], self.local(word(packet, 16)))

    def read_slot(self, pkt, target):
        self.put(self.local(self.clip.slot(pkt[0])), pkt)
        self.call(0x800DB68C, self.manager - 4, 0x200 + pkt[0], target, via=(0x80119908,))
        require(self.read(target, 64) == pkt, "slot reader result")
        return self.call(0x800E3900, self.checker, target)

    def advance(self, target, channel):
        """Independent call sites. Do not write occupancy, manager state or a reply."""
        cmd = self.read(target + 1, 1)[0]
        if cmd != 15:
            for fn, obj in ((0x800E25F0, self.channel), (0x800E39A4, self.checker)):
                error = self.call(fn, obj, target)
                if error:
                    return error
        self.call(0x800E2760, self.manager + 36 + channel * 0x688, target)
        self.call(0x800E3974, self.checker, target)
        mask = self.call(0x800DCBA0, self.manager, cmd, *self.read(self.manager + 24, 2))
        check("adaptor mask", mask, 0x1E if cmd == 15 else 12)
        self.call(0x800E1A8C, self.adaptor, target, mask,
                  via=(0x800EB744, 0x800ECB48, 0x800EBC88, 0x800EE434) if cmd == 31 else ())
        return 0

    def open_channel(self, channel):
        check("CREATE primary", self.read_slot(self.clip.create, geo.OPEN), 0)
        check("fresh allocator", self.call(0x800DCBF0, self.manager, self.clip.create[5]), 0)
        # 0x800ddd48 would store the allocation here. The WBI channel from
        # START is a separate caller input, explicitly contrasted with zero.
        self.put(geo.OPEN + 4, bytes([channel]))
        check("CREATE pools", self.call(0x800E09CC, self.manager, geo.OPEN), 0)
        check("channel mapping", self.call(0x800E1C68, channel), channel)
        self.channel = self.manager + 36 + self.clip.start[4] * 0x688
        check("CREATE distribution", self.advance(geo.OPEN, channel), 0)
        check("channel state", self.u32(self.channel + 8), int(channel == self.clip.start[4]))
        self.pump(0x8340, 32, 0x80042594)

    def start(self, geometry):
        self.put(self.local(POOL) + 12, struct.pack("<3I", *geometry))
        return self.read_slot(self.clip.start, ip.START) or self.advance(ip.START, self.clip.start[4])

    def picture(self, pic, geometry, *, control=False):
        self.stage_picture(pic)
        check("PICTURE primary", self.read_slot(pic.packet, ip.PICTURE), 0)
        result = self.advance(ip.PICTURE, pic.packet[4])
        if result:
            return result
        check("channel state", self.u32(self.channel + 8), 4 if pic.last else 3)
        pair = struct.unpack_from("<2I", pic.source)
        check("adaptor source pair", [r[3:5] for r in self.observed[0x800EBC88]], [pair])
        update = self.message(6, 0x8306, 144, 2)
        check("control mask", self.u32(update + 20), 0x1000)
        metadata = self.dereference(self.u32(update + 0x68)) + 0x658
        if pic.meta:
            address = word(pic.meta, 4)
            check("cache interval", [r[2:4] for r in self.observed[0x800EB3E0]],
                  [(self.local(address) + len(pic.payload), self.local(address))])
            require(self.read(metadata, 8) == pic.meta[4:12], "nested address, length and selector")
        else:
            check("no nested range", (0x800EB3E0 in self.observed, self.u32(metadata)), (False, 0))
        job = self.message(6, 0x8316, 40, 3)
        check("picture id and auxiliary words", struct.unpack("<3I", self.read(job, 12)),
              (word(pic.packet, 4), *struct.unpack_from("<2I", pic.packet, 36)))
        handle = self.u32(job + 32)
        rx = self.dereference(handle)
        expected = rx_fields(geometry, pair)
        require(self.read(rx, 44) == expected, "adaptor RX fields")
        self.pump(0x8342, 168, 0x80043100)
        self.pump(0x8345, 76, 0x800433C8)
        tags = [(0x8300, 20), (0x8306, 144), (0x8306, 144), (0x8316, 40)]
        if pic.last:
            check("last update", self.u32(self.message(6, 0x8306, 144, 4) + 20), 0x800)
            tags.append((0x8306, 144))
        body = self.read(job, 20)
        self.task(6, tags, (0x80103E34, 0x801048B8, 0x801038EC))
        controller = self.observed[0x80103E34][0][0]
        require(self.read(self.u32(controller + 0x328), 20) == body, "pending control tuple")
        self.message(7, 0x8302, 28, 1)
        check("queue 7 handle", self.u32(self.message(7, 0x8320, 28, 2) + 24), handle)
        self.run_task(7, (0x80009590, 0x8000B49C, 0x800095C8, 0x80009CB8, 0x8000B654,
                          0x8000CA24, 0x8000CA9C, 0x8000897C), end=VBB_POLL, expected_io=VBB_SETUP)
        w, h, _ = geometry
        check("driver MB grid", struct.unpack("<HH", self.read(self.reg(6) + 4, 4)),
              (ip.up(w, 16) // 16, ip.up(h, 16) // 16))
        check("driver holds RX", (self.reg(18), self.count(7), self.reg(2)), (rx, 1, ip.VBB))
        require(self.read(rx, 44) == expected, "RX through queue 7")
        check("no manager completion", (self.u32(self.manager), self.count(21)), (1, 1))
        if control:
            self.unmapped_control(VBB_POLL, 0x3100)
        return 0


def rx_fields(geometry, pair):
    w, h, pitch = geometry
    return struct.pack("<II4H5I2HI", 3, 0, w, h, ip.up(w, 16), ip.up(h, 16),
                       pair[0], pitch, pair[1], pitch, 0, w, h, 0)


def capture_metrics(clip):
    width, height, pitch = clip.geometry
    identity = {(1920, 1080): (150, 30, 10), (3840, 2160): (75, 15, 6)}
    count, interval, slots = identity[width, height]
    pictures = clip.pictures
    check("P62 geometry", (len(pictures), pitch, clip.pool[0], clip.pool[72]), (count, width, 1, 3))
    check("stream codec, chroma and depth bytes", (clip.pool[1024], clip.pool[1049], clip.pool[1050]), (1, 1, 0))
    check("last marker", [i for i, p in enumerate(pictures) if p.last], [count - 1])
    nested = [i for i, p in enumerate(pictures) if p.meta]
    check("nested ordinals", nested, list(range(2, count, interval)))
    stride = width * height
    tokens = [p.image for p in pictures]
    start = (tokens[0] - 0x27000000) // stride
    check("image token cycle", tokens,
          [0x27000000 + (start + i) % slots * stride for i in range(count)])
    offsets = [word(pic.packet, 16) - POOL for pic in pictures]
    check("distinct P0 addresses", len(set(offsets)), count)
    retained = [i for i, offset in enumerate(offsets) if clip.pool[offset:offset + 64] == pictures[i].source]
    check("single late sample", (len(retained), 0 in retained), (46, False))
    check("retained span", retained, list(range(retained[0], retained[0] + 46)))
    check("late first P0", word(clip.pool, offsets[0]), 0)
    return {"geometry": clip.geometry, "pictures": count, "nested_ids": nested, "source_slots": slots,
            "token_step": stride, "first_image": hex(tokens[0]), "late_matches": len(retained),
            "late_first_id": retained[0], "late_last_id": retained[-1]}


def controls(v, clip, cold, opened, started):
    """One change per control, always restored from the corresponding guest snapshot."""
    first, second, nested = clip.pictures[:3]
    pkt = first.packet
    rejects = [
        (first, patch_word(pkt, 12, 0x5A5A5A01), 0x3C00),
        (first, patch_word(pkt, 16, word(pkt, 16) + 1), 0x3900),
        (replace(first, source=patch_word(first.source, 0, first.image + 1)), pkt, 0x3901),
        (replace(first, source=patch_word(first.source, 20, 2)), pkt, 0x3906),
        (first, patch_word(pkt, 36, word(pkt, 36) + 1), 0x3D00),
        (first, patch_word(pkt, 52, 1), 0x3F00),
        (replace(nested, meta=patch_word(nested.meta, 8, 0x10000)), nested.packet, 0x3B04),
    ]
    address = word(nested.meta, 4)
    for value in (address + ALIAS, address + 1):
        v.restore_pages(cold)
        v.stage_picture(nested)
        v.put(v.local(word(nested.packet, 24)) + 4, value)
        v.receive(nested.packet, 0x3B03)
    for pic, envelope, code in rejects:
        v.restore_pages(cold)
        v.stage_picture(pic)
        v.receive(envelope, code)

    stale = word(pkt, 16) - POOL
    swaps = pkt[:36] + pkt[40:44] + pkt[36:40] + pkt[44:]
    other_slot = patch_word(pkt, 16, word(second.packet, 16))
    for pic in (replace(first, packet=patch_word(pkt, 12, 0x5A5A5A00)),
                replace(first, packet=other_slot),
                replace(first, packet=other_slot, source=second.source),
                replace(first, source=patch_word(first.source, 0, first.image + 16)),
                replace(first, source=patch_word(first.source, 4, 33)),
                replace(first, packet=swaps), replace(first, source=clip.pool[stale:stale + 64])):
        v.restore_pages(started)
        if pic.packet == other_slot:
            v.stage_picture(first)
        check("separation control", v.picture(pic, clip.geometry), 0)
    v.restore_pages(started)
    altered = replace(first, packet=patch_word(pkt, 40, word(pkt, 40) + 1))
    check("dependent alignment", v.picture(altered, clip.geometry), 0x3D40)
    check("dependent rejection", (v.u32(v.channel + 8), v.count(6)), (2, 2))

    w, h, stride = clip.geometry
    variants = [((w, h, stride + 64), 0), ((w, h, stride + 1), 0x3708)]
    if w == 1920:
        variants.append(((1920, 1280, 1920), 0))
    else:
        variants.extend([((3240, 2160, 3248), 0x3708), ((3240, 2160, 3264), 0), ((3240, 2160, 3840), 0)])
    for geometry, expected in variants:
        v.restore_pages(opened)
        check("geometry primary", v.start(geometry), expected)
        if not expected:
            check("geometry through driver", v.picture(first, geometry, control=True), 0)
    return [{"geometry": g, "start": hex(status)} for g, status in variants]


def verify(v, clip):
    stats = capture_metrics(clip)
    for base, mask in ((clip.base, 0x5A5A8000), (0x80000000, 0xA5A54000)):
        cold = v.prepare(clip, base, mask)
        for packet in (clip.create, clip.start):
            v.restore_pages(cold)
            v.receive(packet)
        v.restore_pages(cold)
        v.open_channel(0)
        check("channel zero vs recorded START", v.start(clip.geometry), 0x2001)
        v.restore_pages(cold)
        v.open_channel(clip.start[4])
        opened = v._ram()
        check("recorded START", v.start(clip.geometry), 0)
        started = v._ram()
        for i, pic in enumerate(clip.pictures):
            # Two independent windows. Never continue from a failed manager call.
            v.restore_pages(cold)
            v.stage_picture(pic)
            v.receive(pic.packet)
            v.restore_pages(started)
            check(f"channel window {i}", v.picture(pic, clip.geometry, control=i == 0), 0)
        if base == clip.base:
            stats["synthetic_geometry"] = controls(v, clip, cold, opened, started)
        require(v.read(cxd.IMAGE_BASE, 0x19DD00) == v.raw[:0x19DD00], "VCD code and dispatch tables")
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vcd", type=Path, default=VCD, help="stock ILCE-6400 2.00 vcd_firmware.bin")
    parser.add_argument("--captures", type=Path, default=PROJECT_ROOT / "artifacts/analysis/vcdcodec-picture",
                        help="private archive containing m64-hd and m64-30")
    args = parser.parse_args()
    try:
        raw, clips = ensure_ready(args.vcd, args.captures)
        v = Receiver(raw)
        results = {name: verify(v, clip) for name, clip in clips.items()}
    except (Mismatch, OSError, KeyError, IndexError, ValueError, struct.error) as error:
        parser.error(str(error))
    print(json.dumps({"captures": results, "vcd_sha256": ip.VCD_SHA256,
                      "conditional_bus_origins": ["0x81000000", "0x80000000"],
                      "init_mask": "0x1c/0x1e", "picture_state_report": "0x2000",
                      "unread_ports": ["0xbf072010", "0xbf073100"],
                      "scope": "Independent MIPS windows. No pixel or hardware result."},
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
