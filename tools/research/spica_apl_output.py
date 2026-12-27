"""Check the ILCE-6400 v2.00 APL output arguments and paired movie stores.

Python harness glue shares the SPICA Unicorn machine and trace reader. No
service is executed, replaced or answered. Device registers are passive RAM.
"""
from __future__ import annotations

import argparse
import json
import struct
from collections import deque
from importlib.metadata import version
from pathlib import Path

import unicorn as uc

from tools.research.spica_stripe_replay import StripeMachine, site_summary
from tools.research.spica_tap_replay import (
    CODE_END,
    GOT,
    IMAGE_SHA256,
    ORIL_BASE,
    PARAM,
    SP,
    TASK,
    check,
    ensure_ready,
    sha256,
)
from tools.research.spica_yc_binding import (
    QEMU,
    events,
    groups,
    half,
    operand,
    ordered,
    pinned,
    read_profile,
    u32,
)

# P63/P64 guest observations followed by two controls without a TCG plugin.
CAPTURES = {
    "m66-30": "03427905759062cb6aece0ade1520bc9883c7306870704db67cc92392a0c6ec2",
    "m66-hd": "d8933261ce080763de2e55e82cdc04496094bc06f76d32c7e364933f3f5aa4d2",
    "m67-60": "4546f6e98f0aa7526db1166a0092b6360c7faffc7c0d4b653c63c2a9be8c88c4",
}
CONTROLS = {
    "m65-30": "772b4cbec2c420e226c4ec72e871fb54ca4b455d1eb0ee256b88efc488b63ac3",
    "m65-hd": "94550b86d4a34044092d3b2ba905d28d421a7e96cc368a1e4aaa8c853a0c0e68",
}
HD_BUILD = "ce14d13cbab65d9cf6451a298841a61808c7d36d30a3f1ac7e723bd99215b42a"
CORE, SIDE, SIZE = 0x641D6324, 0x641D541C, 0x641D5494
ADDR, IDS = 0x641D53AC, 0x641D6484
BANK = (0xF3850000, 0xF3950000)
# Getter, source table, row size, optional installer.
TABLES = ((0x63754FE8, 0x63DFF7A0, 172, 0x63754384), (0x63755004, 0x63DFF308, 52, 0x63754ADC),
          (0x63755088, 0x63DFB92C, 56, 0x63754DE0), (0x63755204, 0x63E4664E, 8, None),
          (0x63755220, 0x63E465A6, 8, None))


def lookup(m, w, h, raw, selector):
    """Stop after the result store, before the failure diagnostic can run."""
    core = int(selector == 3)
    m.put(TASK, w | h << 16, raw, 0xA5A5A5A5)
    m.put(SP, TASK+8)
    m.run(0x6375523C, 0x637552BC, {0: 1 | (core << 31), 1: TASK, 2: TASK+4, 3: selector})
    return m.reg(4), m.word(TASK+8)


def tables(m):
    """Walk every key through the original lookup and the five independent getters."""
    m.slots(2)
    table = 0x63DFF1C8
    check(m.words(table+19*16, 4), (0, 0, 0, 0xFFFFFFFF), "lookup sentinel")
    rows = []
    for n in range(19):
        w, h = m.half(table+n*16, 2)
        flag, selector, index = m.words(table+n*16+4, 3)
        check(lookup(m, w, h, 2 if flag else 1, selector), (0, index), "lookup result")
        right = int(selector == 3)
        slot = 1 | (right << 31)
        check(m.word(0x641D6494+4*right), n, "saved ordinal")
        m.run(0x63754E34, regs={0: slot, 1: m.word(TASK+8)})
        check(m.word(IDS+4*right), index, "active getter ID")
        records = []
        for pc, base, size, setter in TABLES:
            m.run(pc, regs={0: index, 1: TASK+16})
            row = m.get(TASK+16, size)
            check(row, m.get(base+size*index, size), f"getter {pc:#x}")
            if setter:
                m.run(setter, regs={0: slot, 1: TASK+16})
                check(m.reg(0), 0, "row installation")
            records.append(row)
        core, size, side, first, second = records
        aligned = (w+63) & ~63
        span = aligned if selector == 1 else aligned//2
        check((u32(size, 12), half(first, 2), half(second, 2)), (2*aligned, span, span),
              "numeric size relation")
        check((u32(core, 0x14), u32(core, 0x1C)), (w, w) if selector == 1 else (span+64,)*2,
              "local widths")
        check((u32(core, 0x68), u32(core, 0xA8), u32(side, 0x24), u32(size, 0x28)),
              (right, right*(span-64), right, 64 << right), "side fields")
        for ratio in (1, 2, 4):
            m.run(0x63752F40, regs={0: index, 1: 1, 2: ratio})
            check((m.reg(0), u32(core, 0xA8)+u32(size, 40)-64), (right*span,)*2, "numeric offset")
        # Connect the three returned halfwords to their different fields.
        # This is the copy suffix in isolation, including for single-core
        # keys which were never seen on the split caller.
        m.geometry(right, SP+0x168, with_address=False)
        bank = BANK[right]
        small = half(first, 4)
        check((m.words(bank+0x2028, 2), m.words(bank+0x3028, 2), m.word(bank+0x46C)),
              ((span, small), (span, half(second, 4)), 2*aligned), "size bank stores")
        check(m.half(SP+0x168, 3), (aligned, w, small), "buffer, image and first height")
        m.run(0x6392C658, 0x6392C674, {4: PARAM})
        check(m.half(PARAM+0x156, 4), (aligned, small, w, small), "saved dimensions")
        m.put(SP+0x38, PARAM+0x10C)
        m.run(0x6391955A, 0x6391959C, {4: PARAM})
        check(m.half(SP+0x8C, 10), (aligned, small)+(0, 0, w, small)*2, "copy geometry")
        check(m.word(0x641D548C+4*right), int(index not in (12, 16)), "MBL update flag")
        rows.append((index, w, h, selector, u32(core, 0x14), span, half(second, 4), u32(size, 12)))
    for w in (1920, 1984, 3240, 3264):
        for raw in (1, 2):
            for selector in (1, 2, 3):
                check(lookup(m, w, 2160, raw, selector), (1, 0xFFFFFFFF), "absent 2160-line key")
    return rows


def signature(hd, side):
    """Values at the selected program sites. No pixel or stride interpretation."""
    w, h, small = (1920, 1080, 648) if hd else (1984, 2160, 540)
    fields = {0: 0, 0x24: w, 0x28: h, 0x2C: w, 0x30: small, 0xA0: side, 0xE8: w, 0xF8: side*1856,
              0x46C: 3840 if hd else 7680, 0x4B0: 64 << side, 0x1C30: side,
              0x2028: 1920, 0x202C: small, 0x3028: 1920, 0x302C: h}
    for off in (0x1C00, 0x1C10, 0x1C20):
        fields[off] = int(not hd)
        fields[off+4] = 0 if hd else 2-side
    return fields


def auxiliary(hd, side, phase):
    """Expected +0x418, +0x428, +0x4d0. Phase is the task ordinal modulo two."""
    spacing = 0x13B00 if hd else 0x1FE00
    small = 0xFE060000 + side*3840
    return (small+(1-phase)*spacing-side*256, small+phase*spacing,
            0xFE0A4000+side*0x28000)


def paused_addresses(trace, end, stores):
    """Only whole events through the byte offset saved at this pause count."""
    check(0 < end <= len(trace) and trace[end-1] == 10, True, "paused trace boundary")
    lines = trace.count(b"\n", 0, end)
    return {hit[1]: hit[0] for hit in stores if hit.line <= lines}


def paused(directory, digest, hd, stores=None):
    """The control captures sample just the low registers. Never pair frames across runs."""
    m = json.loads(pinned(directory/"capture.json", digest, 128 << 10))
    traced = stores is not None
    check((m["label"], m["qemu"], m["exit"], m["args"]["cold"], m["args"]["profile"],
           bool(m.get("sites")), "tcg.jsonl" in m["logs"]),
          (directory.name, HD_BUILD if hd else QEMU, 0, True, "p63" if traced else "none",
           traced, traced), "cold control")
    samples = {s["tag"]: s for s in m["samples"]}
    spans = [(0, 0x510)]
    if traced:
        spans += [(0x1C00, 64), (0x2028, 8), (0x3028, 8)]
        trace = pinned(directory/"tcg.jsonl", m["logs"]["tcg.jsonl"], 12 << 20)
    addresses = []
    for tag in ("c1before", "c1a", "c1record", "c1c", "c1after"):
        if traced:
            last = paused_addresses(trace, samples[tag]["trace"], stores)
        for side, base in enumerate(BANK):
            values = {}
            for off, length in spans:
                key = base+off
                raw = pinned(directory/f"{tag}-{key:x}.bin", samples[tag]["hashes"][hex(key)], length)
                check(len(raw), length, "register sample")
                values.update((off+i, u32(raw, i)) for i in range(0, length, 4))
            active = tag != "c1before" and not (hd and side)
            for off, value in signature(hd, side).items():
                if off in values:
                    check(values[off], value if active else 0, f"{tag} bank {side} +{off:#x}")
            check(values[0x500], 0, "paused launch word")
            aux = tuple(values[off] for off in (0x418, 0x428, 0x4D0))
            if active:
                check(values[0x4A4] != 0, True, "paused MBL address")
                check(aux in (auxiliary(hd, side, 0), auxiliary(hd, side, 1)), True, "paused eSRAM")
                if side:
                    check(values[0x4A4], addresses[-1]+1920, "paused MBL pair")
                addresses.append(values[0x4A4])
            else:
                check((values[0x4A4], *aux), (0, 0, 0, 0), "inactive addresses")
            if traced:
                check(values[0x4A4], last.get(side, 0), "latest MBL store at pause")
    return addresses


def matching_grants(t, hd):
    """Match the three call sites. Other clients reuse this wrapper and even the same addresses."""
    units = (0x293, 0x20221C, 0x295) if hd else (0x2D8, 0x20221C, 0x2D9)
    callers = (0x6391513F, 0x639151DB, 0x6391585F) if hd else (0x63918DD7, 0x63918E75, 0x63918F4F)
    selected = []
    for i, (pre, post) in enumerate(groups(t, "allocation", "allocated")):
        if pre.lr not in callers:
            continue
        ordered(pre, post)
        check((pre[0], pre[2], pre[3], pre.lr, post[0], post[4], post[5], post.sp),
              (units[len(selected) % 3], 1, 0, callers[len(selected) % 3], 0, pre[4], pre[0], pre.sp),
              "DMM allocation pair")
        selected.append((i, pre, post))
    return zip(selected[::3], selected[1::3], selected[2::3], strict=True)


def check_launch(zero, one, side):
    ordered(zero, one)
    for n, hit in enumerate((zero, one)):
        check((hit[0], hit[1], hit[3], hit.lr),
              (n, side, BANK[side]+0x500, (0x63CB9C17, 0x6375429D)[n]), "APL start edge")


def check_dce(t, i, side, heights, last, result):
    """Both widths agree. Distinguish the two banks by selector, address, payload and order."""
    for j, height in enumerate(heights):
        desc = t[f"bank{j}"][i]
        x, y = t["bankw"][2*i+j], t["bankh"][2*i+j]
        ordered(last, desc, x, y, result)
        check((desc[0], desc.data, x.data, x[0], y[0], x[2], y[2]),
              (2*side+j, (struct.pack("<4H", 0, 1920, height, 0),), desc.data,
               1920, height, BANK[side]+0x2000+4096*j, x[2]), "DCE arguments")
        last = y


def check_program(t, i, hd, detailed):
    side = 0 if hd else i % 2
    slot = 1 | (side << 31)
    row = 3 if hd else 19*side
    selector = 1 if hd else 2+side
    base = BANK[side]
    w, h, small = (1920, 1080, 648) if hd else (3840, 2160, 540)
    a, config, lookup_in, found, selected, core, side_in, size, submit, program, active = (
        t[k][i] for k in ("apl", "configure", "lookup", "found", "select", "coreput", "sideput",
                          "sizeput", "submit", "program", "corerow"))
    target, me, copy, out, out_size, shift, lane, third, result, published = (
        t[k][i] for k in ("target", "me", "copy", "mbl", "mblsize", "shift", "siderow",
                          "third", "result", "published"))
    image, mv, ref, dimensions, args = a.data[:5]
    delta = 1920*side
    address = u32(image, 8)+delta
    start, fire = t["kick"][2*i:2*i+2]
    ordered(a, config, lookup_in, found, selected, core, side_in, size, submit, program, active,
            target, me, copy, out, out_size, shift, lane, third, result, start, fire, published)
    check_launch(start, fire, side)
    check((a[1], a.sp-config.sp, u32(args, 12), u32(dimensions, 2), config[4], config[0]),
          (slot, 0x198, selector-1, w | h << 16, a[0], config.sp+16), "movie caller")
    check((u32(config.data[0]), config.data[0][4:8], u32(config.data[0], 0x34)),
          (slot, dimensions[2:6], selector-1), "configuration fields")
    check((lookup_in[0], lookup_in.data[0], lookup_in[3], int(u32(lookup_in.data[1]) != 1),
           found[1], found[2], found[6], selected[0], selected[1]),
          (slot, dimensions[2:6], selector, 1, side, 4 if hd else side, row, slot, row), "selected row")
    check((core[0], side_in[0], size[0], submit[0], submit[1], program[0], program[2]),
          (slot, slot, slot, slot, config.sp+0x124, slot, config.sp+0x168), "APL handle and stack")
    packet = submit.data[0]
    check((u32(packet), u32(packet, 4), u32(packet, 20), u32(packet, 24), u32(packet, 40),
           u32(packet, 48), u32(packet, 52), u32(packet, 56), packet[60:]),
          (3, u32(args), half(ref), u32(ref, 4), 0, half(image), u32(image, 8), u32(mv, 8), args[4:12]),
          "DMM owners in APL packet")
    split, enabled, remember = (t[name][i] for name in ("splitflag", "enabled", "remember"))
    ordered(submit, split, enabled, remember, program)
    check((split[3], enabled[7], split.data[0][side]), (0x6445DFBA, 1, side), "MBL path")
    check((remember[2], remember.data[0][0], u32(remember.data[0], 4), u32(remember.data[0], 8)),
          (side, 1, half(image), address), "saved MBL entry")
    if detailed:
        # 0x63948216 wrote this word in an earlier stack frame. Only
        # its low byte is replaced with the validity flag.
        check(remember.data[0][1:4], a.data[5][1:4], "reused stack bytes")
    if side:
        prior, offset, add = (t[k][i//2] for k in ("prior", "offset", "addmbl"))
        ordered(t["published"][i-1], a, submit, prior, offset, add, remember)
        check((a[0], a.sp, a.data[:3]), (t["apl"][i-1][0], t["apl"][i-1].sp, t["apl"][i-1].data[:3]),
              "same parameter and owners on both cores")
        check((prior.data, add.data, offset.regs[:3], add[0], add[3]),
              (t["remember"][i-1].data, prior.data, (19, 1, 4), delta, u32(image, 8)), "right ring entry")
    else:
        pos = i if hd else i//2
        req, ret, enc = (t[k][pos] for k in ("meopen", "meopened", "encode"))
        ordered(submit, req, ret, enc, remember)
        check((req.regs[:3], req[3], ret[0], ret.sp, ret.data[0][:24]),
              ((u32(ref, 4), half(ref), 1), req.sp+0x78, 0, req.sp,
               struct.pack("<4HI", 0x8002, 0, half(ref), 0x55, 1)+ref[4:16]), "ME re-open")
        check(enc.data[0], packet[40:48]+image[8:12], "direct image address")
    check((target[0], me[0], copy[0], out[0], out[1], out[3], out.lr),
          (0xFF000000 | u32(args) << 16, u32(ref, 8)+delta, u32(ref, 8)+1792*side,
           address, side, base+0x400, 0x63753BC3), "selected address stores")
    check((target[6], u32(target.data[0], 36), u32(target.data[0], 48), lane.data, out_size.data),
          (ADDR+side*56, u32(mv, 8), address, side_in.data, size.data), "saved APL records")
    prev = i-(1 if hd else 2)
    check(u32(target.data[0], 40), t["copy"][prev][0] if prev >= 0 else 0, "prior ME copy")
    check(tuple(u32(target.data[0], off) for off in (12, 28, 52)),
          auxiliary(hd, side, (i if hd else i//2) % 2), "eSRAM arguments")

    expected = signature(hd, side)
    full = b"".join(active.data)
    for off, source in ((0, 0), (0x24, 0x14), (0x28, 0x18), (0x2C, 0x1C), (0x30, 0x20),
                        (0xA0, 0x68), (0xE8, 0x98), (0xF8, 0xA8)):
        check(u32(full, source), expected[off], f"core input for +{off:#x}")
    for off, source in ((0x1C00, 0), (0x1C04, 4), (0x1C10, 12), (0x1C14, 16),
                        (0x1C20, 24), (0x1C24, 28), (0x1C30, 36)):
        check(u32(lane.data[0], source), expected[off], f"side input for +{off:#x}")
    for name, off in (("corew", 0x24), ("corew2", 0x2C), ("origin", 0xF8), ("mblsize", 0x46C),
                      ("shift", 0x4B0), ("coreh", 0x28), ("coreh2", 0x30), ("right", 0xA0), ("side", 0x1C30)):
        if detailed and name in ("coreh", "coreh2", "right", "side"):
            continue
        hit = t[name][i]
        check((hit[0], hit[1], hit[3]), (expected[off], side, base+(off & ~255)), f"{name} setter")
    check((out_size[6], u32(size.data[0], 12), u32(size.data[0], 40)),
          (SIZE+side*52, out_size[0], shift[0]), "size getter fields")
    first = i < (1 if hd else 2)
    dcd = ((648 if first else 19440) if hd else
           (540 << side) if first else (16740+540*side))
    check((t["corrected"][i][0], third[0], third.data[0]),
          (side*dcd, side, struct.pack("<4H", 0, 64, dcd, 0)), "history-dependent fields")
    check_dce(t, i, side, (small, h), third, result)
    check((result.data[0], published[4], published.data[0]),
          (struct.pack("<3H", w, w, small), a[0], struct.pack("<4H", w, small, w, small)),
          "movie caller result")


def frame_calls(t, hd, detailed):
    """Do not join by repeating parameter, address or ME handle alone."""
    cores = 1 if hd else 2
    frames = list(matching_grants(t, hd))
    count = len(frames)*cores
    keys = ("apl", "configure", "lookup", "found", "select", "submit", "published", "mbl",
            "remember", "result", "bank0", "bank1")
    for key in keys:
        check(len(t[key]), count, key)
    check((len(t["bankw"]), len(t["bankh"]), len(t["kick"]), len(t["fallback"])),
          (2*count, 2*count, 2*count+cores, 0), "complete programs")
    for side, clear in enumerate(t["kick"][2*count:]):
        ordered(t["published"][-1], clear)
        check((clear[0], clear[1], clear[3], clear.lr), (0, side, BANK[side]+0x500, 0x63753719),
              "shutdown clear")
    offers = deque(t["offerhd" if hd else "offer4k"])
    ordinals = []
    sizes = (0x184400, 0x6540, 0x1FA400) if hd else (0x1FA400, 0x6540, 0x7E9000)
    for n, grants in enumerate(frames):
        i = n*cores
        caller = t["apl"][i]
        tail = t["published"][i+cores-1]
        if n:
            ordered(t["published"][i-1], grants[0][1])
        ordered(*(e for _, req, ret in grants for e in (req, ret)), caller)
        for ((num, req, ret), offset, owner, length) in zip(
                grants, (0x10C, 0x94, 0x1C), caller.data[2::-1], sizes, strict=True):
            check((req[4], req.sp, req[1], half(owner, 2), u32(owner, 12)),
                  (caller[0]+offset, caller.sp-0x88, grants[0][1][1], 0x101, length), "owner and key")
            check(ret.data[0][:24], struct.pack("<4HI", 0x800C, 0, half(owner), 0x55, 1)+owner[4:16],
                  "grant extent")
            if not detailed:
                after = t["dmmowner"][num]
                ordered(ret, after, caller)
                check((after[4], after.data[0]), (req[4], owner[:16]), "wrapper output")
        for j in range(cores):
            check_program(t, i+j, hd, detailed)
        if offers and (n+1 == len(frames) or offers[0].line < t["apl"][i+cores].line):
            offer = offers.popleft()
            ordered(tail, offer)
            image, record = offer.data
            w, h = (1920, 1080) if hd else (3840, 2160)
            check((offer[0], offer[4], offer.sp, image, u32(record, 16)),
                  (1, caller[0], caller.sp, caller.data[0], caller[0]+0x1C), "REC owner")
            check((u32(record, 20) << 8, u32(record, 24)), (grants[0][1][1], cores), "REC frame key")
            check(struct.unpack_from("<12H", record, 32), (w, h)*2+(0, 0, w, h)*2, "REC widths")
            ordinals.append(n)
    check(bool(ordinals), True, "missing REC offers")
    check((bool(offers), ordinals), (False, list(range(ordinals[0], ordinals[-1]+1))), "REC span")
    return frames, ordinals


class Output(StripeMachine):
    """Keep the original APL state across tasks. Native stack addresses come from pinned inputs."""

    def __init__(self, image, observed, starts, t=None):
        super().__init__(image, observed, starts)
        self.expected = deque()
        self.sites = {}
        self.specs = {}
        if t:
            stack = (t["apl"][0].sp & ~4095)-0x2000
            flags = uc.UC_PROT_READ | uc.UC_PROT_WRITE
            self.vm.mem_map(stack, 0x4000, flags)
            self.scratch.append((stack, 0x4000))
            self.vm.mem_protect(0x64340000, 0x6000, flags)
            self.ram.extend(((stack, 0x4000), (0x64340000, 0x6000)))
        self.run(0x6375200E, 0x63752048)

    def put_bytes(self, addr, data):
        self.put(addr, data, fmt=f"{len(data)}s")

    def get(self, addr, length):
        return bytes(self.vm.mem_read(addr, length))

    def native(self, pc, end, hit):
        self.run(pc, end, dict(enumerate(hit.regs)))

    def _visit(self, vm, pc, size, data):
        super()._visit(vm, pc, size, data)
        if pc not in self.sites:
            return
        hit = self.expected.popleft()
        check(self.sites[pc], hit.name, f"execution order at {hit.line}")
        regs = tuple(self.reg(n) for n in range(15))
        if hit.name == "coreput":
            # The two-argument call uses r0/r1. The recording leaves the
            # row number in r3 on the right, the isolated run leaves zero.
            check((regs[3], hit[3]), (0, 19 if hit[0] & 0x80000000 else 0), "core setter scratch")
            check(regs[:3]+regs[4:], hit.regs[:3]+hit.regs[4:], "core setter entry")
        else:
            check(regs, hit.regs, f"{hit.name} at {hit.line}")
        for spec, expected in zip(self.specs[hit.name], hit.data, strict=True):
            actual = self.get(*operand(regs, spec))
            if hit.name == "select":
                # Only compare the fields written at 0x6394814a..0x639481e8
                # and the ID returned by the lookup. Stack padding differs.
                for lo, hi in ((0, 22), (24, 29), (32, 36), (40, 41), (44, 50), (52, 61), (64, 80)):
                    check(actual[lo:hi], expected[lo:hi], f"selection +{lo:#x}")
            else:
                check(actual, expected, f"{hit.name} operand at {hit.line}")

    def slots(self, cores):
        """As in E3000004, expose open slots and use the original handle generator."""
        for n in range(cores):
            self.run(0x637520F8, regs={0: 0, 1: 1, 2: n})
            self.run(0x63752068, regs={0: 0, 1: n})
            check(self.reg(0), 1 | (n << 31), "generated slot handle")

    def setup(self, t):
        """Re-enter at each observed eSRAM grant. The calls themselves stay outside."""
        for name, next_name, entry, stop, unit in (
                ("small", "largeget", 0x6375260A, 0x6375267A, 0x80203264),
                ("large", "allocatedaux", 0x6375267E, 0x637526D4, 0x292)):
            pre, = t[name+"get"]
            post, = t[name+"got"]
            after, = t[next_name]
            ordered(pre, post, after)
            check((pre.regs[:4], post.sp, post[0], u32(post.data[0], 12)),
                  ((unit, 17, 0, pre.sp+8), pre.sp, 0, unit), "auxiliary grant")
            self.put_bytes(pre[3], post.data[0])
            self.native(entry, stop, post)
            check(tuple(self.reg(i) for i in range(15)), after.regs, "after auxiliary response")
        check((self.word(0x641D51A0), self.words(0x641D52F0, 2)),
              (0xFE060000, (0xFE0A4000, 0xFE0CC000)), "small and large eSRAM bases")

    def make_owners(self, grants, caller):
        for (_, _, ret), owner in zip(grants, caller.data[2::-1], strict=True):
            self.put_bytes(ret.sp+8, ret.data[0])
            self.native(0x63940C6E, 0x63940CB6, ret)
            check(self.get(ret[4], 16), owner[:16], "guest allocation stores")

    def configure(self, caller, config, fields, side):
        """Keep the caller's width, height and selector. Other inputs are the measured packet."""
        self.put_bytes(caller.sp, caller.data[4])
        if side:
            check(self.get(caller[0]+0x14C, 32), caller.data[3], "left result survives into right call")
        else:
            self.put_bytes(caller[0]+0x14C, caller.data[3])
        self.native(0x6392C48C, 0x6392C4C6, caller)
        self.run(0x6392C4F2, 0x6392C4F4, self.live())
        check((self.reg(13), self.get(config[0], 12)), (config.sp, config.data[0][:12]), "dimensions and Asp")
        # Skip the unavailable P+0x141 byte. None of the observed
        # P+0x160 values takes the sole arm that consumes it (case 1).
        self.run(0x6392C52C, 0x6392C530, self.live())
        check(self.reg(0) in (0, 2, 3), True, "format path")
        self.run(0x6392C534, 0x6392C53E, {0: self.reg(0), 11: self.reg(11), 13: config.sp})
        check(self.get(config[0]+36, 8), config.data[0][36:44], "lookup flag input")
        self.run(0x6392C546, 0x6392C54A, {13: config.sp})
        check(self.word(config[0]+52), u32(config.data[0], 52), "side from fourth stack word")
        if len(config.data) == 1:
            return
        header, tail, primary, before, args = config.data
        check((args, tail[64:72], u32(primary, 8)), (caller.data[4], caller.data[5], fields[3]),
              "frame and zoom inputs")
        self.put_bytes(config[0]+12, header[12:36])
        self.put_bytes(config[0]+44, header[44:52])
        self.put_bytes(config[0]+56, header[56:]+tail[:64])
        self.put_bytes(config[2], primary)
        self.put_bytes(fields[3]+0x598, fields.data[0])
        self.put_bytes(config.sp+0x124, before)
        self.put_bytes(caller[0]+0xD04, caller.data[5])
        # Keep the two original zoom loads and stores. The unrelated
        # P+0xd70 load and store stay outside, with its measured halfword
        # already in the configuration. The next instruction replaces r2.
        self.native(0x6392C5D6, 0x6392C5E0, config)
        self.run(0x6392C5E4, 0x6392C5EA, self.live())

    def program(self, t, i):
        """All calls between the recorded services run in original Thumb and ARM code."""
        regs = self.live() | {14: t["configure"][i].lr}
        if i % 2:
            self.run(0x6392C5EE, 0x6392C680, regs)
        else:
            n = i//2
            req, ret = t["meopen"][n], t["meopened"][n]
            self.run(0x6392C5EE, 0x6375458E, regs)
            check(tuple(self.reg(k) for k in range(15)), req.regs, "ME Open request")
            self.put_bytes(req[3], ret.data[0])
            self.native(0x63754592, 0x63752B7C if n else 0x6392C680, ret)
            if n:
                before, after = t["release"][n-1], t["released"][n-1]
                prior = t["submit"][i-2].data[0]
                ordered(t["result"][i], before, after, t["complete"][i])
                check(tuple(self.reg(k) for k in range(15)), before.regs, "release arguments")
                check((self.get(before.sp+12, 20), after.data, after[0], after.sp),
                      (before.data[0], before.data, 0, before.sp), "prior reference")
                check(before.regs[:4], (u32(prior, 20), u32(prior, 60), 2, u32(prior, 64)),
                      "previous ME handle")
                self.native(0x63752B80, 0x6392C680, after)
        side = i % 2
        base = BANK[side]
        check(self.word(base+0x402C), half(t["third"][i].data[0], 4), "DCD height")
        check(tuple(self.word(base+k) for k in (0x418, 0x428, 0x4D0)),
              auxiliary(False, side, (i//2) % 2), "eSRAM stores")
        if self.observed:
            flag = t["remember"][i][1]
            changes = [(pc, size, v) for pc, a, size, v in self.accesses
                       if v is not None and a <= flag < a+size and pc in (0x63948216, 0x63754820, 0x63754884)]
            check(changes, [(0x63948216, 4, u32(t["apl"][i].data[5])),
                            (0x63754884 if side else 0x63754820, 1, 1)], "flag store width")

    def isolated(self, t, i, side):
        """P63 has no reference release or zoom tail. Replay separate original windows."""
        c, q, selection = (t[x][i] for x in ("configure", "lookup", "select"))
        record = q[4]
        self.put_bytes(record, self.get(c[0], 8))
        self.put(record+0x38, self.word(c[0]+52))
        self.put(record+0x44, self.word(c[0]+36))
        self.run(0x639481C4, 0x639481EC, {4: record, 13: q.sp})
        check((self.word(record+0x48), self.word(record+0x4C), self.reg(0)),
              (selection[1], q[3], 0), "lookup and store")
        self.run(0x63754E34, regs={0: q[0], 1: self.word(record+0x48)})
        if side:
            self.put_bytes(0x6445E00F, t["history"][i//2].data[0])
        for key, entry, stop in (("core", 0x639480BC, 0x6394810C), ("side", 0x639491E8, 0x639491F4),
                                 ("size", 0x63949200, 0x6394920C)):
            hit = t[key+"get"][i]
            row = b"".join(t[key+"put"][i].data)
            check(hit[0], self.word(record+0x48), "getter ID")
            self.native(entry, stop, hit)
            check(self.get(hit[1], len(row)), row, "getter result")
        packet = t["submit"][i]
        # The assembly window does not write these four words. Retain the observed inputs.
        for off in (8, 16, 32, 44):
            self.put_bytes(packet[1]+off, packet.data[0][off:off+4])
        self.native(0x6392C600, 0x6392C638, t["assemble"][i])
        check((self.reg(1), self.get(packet[1], 68)), (packet[1], packet.data[0]), "packet")
        remember = t["remember"][i]
        self.run(0x637547A6, 0x6375489E, {4: side, 5: packet[1], 13: remember.sp})
        check(self.get(remember[1]+4, 8), remember.data[0][4:12], "MBL handle and address")
        self.geometry(side, t["program"][i][2], with_address=True)
        self.run(0x63752EC8, regs={0: side})  # independent MBL cursor advance
        self.run(0x63754294, 0x6375429C, {4: side})
        self.run(0x6392C658, 0x6392C674, {4: c[4], 13: c.sp})

    def geometry(self, side, out, *, with_address):
        """Independent windows over installed records. Only P63 carries an address here."""
        self.run(0x6375397E, 0x63753B0E, {4: side, 5: out})
        if with_address:
            self.run(0x63753BBA, 0x63753BC2, {4: side, 6: ADDR+side*56})
        self.run(0x63753C62, 0x63753CDE, {4: side})
        self.run(0x637540FC, 0x63754178, {4: side})
        self.run(0x637541D0, 0x63754234, {4: side, 5: out, 6: IDS})

    def verify_output(self, t, i, hd, side):
        base = BANK[side]
        check(self.get(t["apl"][i][0]+0x156, 8), t["published"][i].data[0], "published dimensions")
        check((self.word(base+0x4A4), self.word(base+0xA4), self.word(base+0x500)),
              (t["mbl"][i][0], t["corrected"][i][0], 1), "output registers")
        for off, value in signature(hd, side).items():
            check(self.word(base+off), value, f"register +{off:#x}")
        if self.observed:
            writes = [a for a in self.accesses if a[1] >= 0xF0000000 and a[3] is not None]
            check(len(writes), 853 if self.sites else 85, "stores per program window")
            check(writes[-2:], [(0x6375002A, base+0x500, 4, n) for n in (0, 1)], "last two stores")
            offsets = (0x24, 0x28, 0x2C, 0x30, 0xA0, 0xA4, 0xE8, 0xF8, 0x4A4, 0x46C, 0x4B0,
                       0x1C00, 0x1C04, 0x1C30, 0x2028, 0x202C, 0x3028, 0x302C)
            check(tuple(a-base for _, a, _, _ in writes if a-base in offsets), offsets, "program order")


def session(m, t, sites, specs, hd, detailed):
    frames, offers = frame_calls(t, hd, detailed)
    cores = 1 if hd else 2
    m.slots(cores)
    if detailed:
        m.setup(t)
        check((len(t["release"]), len(t["released"]), len(t["alternate"])),
              (len(frames)-1, len(frames)-1, 0), "reference releases")
        if m.observed:
            # Stops before service calls are checked separately. Later zero
            # writes from the shutdown caller fall outside this window.
            skip = {"vdpre", "allocation", "allocated", "smallget", "smallgot", "largeget",
                    "largegot", "allocatedaux", "meopen", "release", "offer4k", "apl"}
            m.specs = specs
            m.sites = {pc: key for key, pc in sites.items() if key not in skip}
            m.expected = deque(h for h in events(t, m.sites.values()) if h.line <= t["published"][-1].line)
    for i, caller in enumerate(t["apl"]):
        side = i % cores
        if not side:
            m.make_owners(frames[i//cores], caller)
        m.accesses.clear()
        if detailed:
            m.tracked = (t["remember"][i][1],)
        m.configure(caller, t["configure"][i], t["fields"][i] if detailed else None, side)
        if detailed:
            m.program(t, i)
        else:
            m.isolated(t, i, side)
        m.verify_output(t, i, hd, side)
    check(len(m.expected), 0, "missing original events")
    m.sites = {}
    return {"sets": len(frames), "programs": len(t["apl"]), "offers": len(offers),
            "offered_span": [offers[0], offers[-1]], "start_writes": len(t["kick"])-cores,
            "first_right_overrides": len(t["adjust"]), "releases": len(t["release"]) if detailed else None}


def control_program(m, slot):
    """Stop after the two size banks and before retiring references or starting hardware."""
    m.put_bytes(SP-4096, b"\xA5"*0x1100)
    m.put(TASK, 0, 0)
    m.accesses.clear()
    m.run(0x63753948, 0x63754234, {0: slot, 1: 0, 2: TASK})
    stores = [(pc, addr-BANK[1], n, v) for pc, addr, n, v in m.accesses
              if addr >= 0xF0000000 and v is not None]
    return stores, m.half(TASK, 3)


def controls(m, t):
    """Vary only one saved data word at a time. Never modify a firmware table."""
    slot = t["program"][-1][0]
    # The preceding native program translated the new exclusive stop.
    m.vm.ctl_flush_tb()
    before, returned = control_program(m, slot)
    check(returned, (3840, 3840, 540), "baseline right result")
    if m.observed:
        check(len(before), 851, "baseline register writes")
    core, side, size = CORE+172, SIDE+56, SIZE+52
    changes = ((core+0x14, 1920, 0x24), (core+0x1C, 1920, 0x2C), (core+0x68, 0, 0xA0),
               (core+0xA8, 0, 0xF8), (size+12, 3840, 0x46C), (size+40, 64, 0x4B0),
               (side+4, 2, 0x1C04), (side+36, 0, 0x1C30),
               (ADDR+56+48, t["mbl"][-2][0], 0x4A4))
    for address, replacement, off in changes:
        prior = m.word(address)
        m.put(address, replacement)
        after, result = control_program(m, slot)
        check((result, m.word(BANK[1]+off)), (returned, replacement), "single-field control")
        if m.observed:
            differences = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
            check(len(differences), 1, "single store delta")
            old, new = differences[0]
            check((old[1:], new), ((off, 4, prior), (old[0], off, 4, replacement)), "changed store")
        m.put(address, prior)
    for index, result, changed in ((20, (4096, 4096, 540), (0x402C, 0x2028, 0x3028)),
                                   (3, (1920, 1984, 648), (0x402C, 0x202C, 0x302C))):
        m.put(IDS+4, index)
        after, actual = control_program(m, slot)
        check(actual, result, "late ID control")
        if m.observed:
            check(tuple(a[1] for a, b in zip(before, after, strict=True) if a != b), changed,
                  "changed bank fields")
    m.put(IDS+4, 19)
    return len(changes)


def negatives(m, t):
    """No earlier left entry, or no direct MBL address. Stop at the next call."""
    m.slots(2)
    for side in range(2):
        slot = t["apl"][side][1]
        m.run(0x63754E34, regs={0: slot, 1: 19*side})
        m.run(0x63754FE8, regs={0: 19*side, 1: TASK})
        m.run(0x63754384, regs={0: slot, 1: TASK})
    data = t["submit"][1].data[0]
    m.put_bytes(TASK, data)
    m.run(0x637547A6, 0x63754840, {4: 1, 5: TASK})
    check((m.reg(0), m.word(ADDR+56+48)), (0x63EE8CDC, 0), "missing prior entry")
    m.put_bytes(TASK, t["submit"][0].data[0])
    m.put(TASK+52, 0)
    m.run(0x637547A6, 0x637547EA, {4: 0, 5: TASK})
    check((m.reg(0), m.reg(3)), (half(data, 48), SP+8), "missing address takes handle lookup")
    # Keep one observed packet fixed. Test a pre-existing, different
    # address against three original single-core records.
    for index in (12, 16, 5):
        m.run(0x63754E34, regs={0: 1, 1: index})
        m.run(0x63754FE8, regs={0: index, 1: TASK})
        m.run(0x63754384, regs={0: 1, 1: TASK})
        check((m.word(CORE), m.word(0x641D548C)), (0, 1) if index == 5 else (7, 0), "mode gate")
        m.put_bytes(TASK, t["submit"][0].data[0])
        m.put(ADDR+48, t["mbl"][2][0])
        m.run(0x637547A6, 0x6375489E, {4: 0, 5: TASK})
        check(m.word(ADDR+48), t["mbl"][0 if index == 5 else 2][0], "MBL refresh")
    # The unmeasured flag byte itself cannot be recovered from r3.
    # Enter the isolated test after its load with two one-bit alternatives.
    arg = t["coreput"][1]
    m.put(arg[5], arg[0])
    m.put(arg[5]+0x48, 19)
    for flag in (0, 2, 64):
        m.run(0x63754FE8, regs={0: 19, 1: arg[1]})
        m.run(0x639480C6, 0x63948108, {3: flag, 5: arg[5], 6: GOT, 13: arg.sp})
        check((m.reg(3), m.get(m.reg(1), 172)), (19 if flag else 0, b"".join(arg.data)),
              "unchanged core argument")
    return [0x63754840, 0x637547EA]


def verify(image_path, archive=None):
    image = ensure_ready(image_path)
    starts, runs = {}, {}

    def paired(name, trial, t=None):
        pair = []
        for observed in (True, False):
            m = Output(image, observed, starts, t)
            result = trial(m)
            pair.append({"summary": result, "windows": len(m.windows), "digest": m.digest()})
        check(pair[0], pair[1], f"{name} without observers")
        runs[name] = pair[0]

    paired("keys", tables)
    if archive is not None:
        for name, digest in CONTROLS.items():
            runs[name] = {"addresses": paused(archive/name, digest, name.endswith("hd"))}
        for name, digest in CAPTURES.items():
            hd, detailed = name.endswith("hd"), name == "m67-60"
            t, sites, specs = read_profile(image, archive/name, digest, HD_BUILD if hd else QEMU)

            def replay(m, t=t, sites=sites, specs=specs, hd=hd, detailed=detailed):
                result = session(m, t, sites, specs, hd, detailed)
                if detailed:
                    result["isolated_stores"] = controls(m, t)
                return result

            paired(name, replay, t)
            if detailed:
                paired("missing", lambda m, t=t: negatives(m, t), t)
            else:
                runs[name]["addresses"] = paused(archive/name, digest, hd, t["mbl"])
    check(all(ORIL_BASE+4096 <= pc < CODE_END for pc in starts), True, "original CPU range")
    check(sha256(image_path.read_bytes()), IMAGE_SHA256, "post-run image")
    return {"image": IMAGE_SHA256, "unicorn": version("unicorn"),
            "captures": CAPTURES | CONTROLS if archive is not None else {},
            "sites": site_summary(starts), "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image_path", type=Path, help="stock ILCE-6400 v2.00 av-cam.bin")
    parser.add_argument("archive", type=Path, nargs="?", help="optional parent of the E3000007 run directories")
    print(json.dumps(verify(**vars(parser.parse_args())), sort_keys=True))


if __name__ == "__main__":
    main()
