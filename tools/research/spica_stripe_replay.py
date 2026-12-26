"""Replay the ILCE-6400 v2.00 movie split, SPICA image descriptors and APL outputs.

Python harness glue reuses the bounded Unicorn machine in spica_tap_replay.
Inputs are a pinned, unmodified ORIL image and explicit RAM fixtures.
No hook supplies an OS response, a callee return, a transfer or an interrupt.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, replace
from importlib.metadata import version
import json
from pathlib import Path
import struct

import unicorn as uc

from tools.research.spica_tap_replay import (
    DEFAULT_IMAGE, DIAGNOSTICS, FACTORY, FLAGS, FRAME, IMAGE_SHA256, PARAM, PRIMARY, ROW, SP, TASK,
    Case, Machine, check, ensure_ready, sha256,
)


@dataclass(frozen=True)
class Trial:
    name: str
    width: int
    height: int
    ratio_width: int
    rc_width: int
    rc_height: int
    param160: int
    inputs: tuple[int, ...]
    outputs: tuple[int, ...]
    ids: tuple[int, ...]
    rc_fields: tuple[int, int, int] = (0, 0, 0)  # +0x36, +0x3e, +0x42
    me: int = 0x24800000
    mbl: int = 0x14800000
    mv: int = 0x15800000
    right_mbl_decoy: int | None = None
    alternate_ratio: bool = False

    @property
    def split(self):
        return len(self.ids) == 2


HD = Trial("hd", 1920, 1080, ratio_width=6000, rc_width=1996, rc_height=1122,
           param160=0, inputs=(3,), outputs=(4,), ids=(3,))
UHD = Trial("uhd", 3840, 2160, ratio_width=3912, rc_width=3912, rc_height=2376,
            param160=3, inputs=(1, 4), outputs=(5, 6), ids=(0, 19), rc_fields=(0, 1594, 905))
UHD30 = replace(UHD, name="uhd30", ratio_width=3976, rc_width=3976,
                param160=2, rc_fields=(2, 1909, 4037))
LEFT_LINK = replace(UHD, name="left-link", inputs=(3, 4))
TRIALS = (HD, UHD, UHD30, LEFT_LINK, replace(UHD, name="uhd-param2", param160=2),
          replace(HD, name="alternate-ratio", alternate_ratio=True),
          replace(UHD, name="links", inputs=(3, 8), outputs=(9, 10)),
          replace(UHD, name="me", me=0x25800000),
          replace(UHD, name="mbl", mbl=0x16800000),
          replace(UHD, name="mv", mv=0x17800000),
          replace(UHD, name="right-decoy", right_mbl_decoy=0x18800000),
          replace(UHD, name="table4096", width=4096, ids=(1, 20)))


class StripeMachine(Machine):
    watched_pcs = {0x63755298, 0x63752F40, 0x6375458C, 0x63754650, 0x6375488E,
                   0x637548CE, 0x6392C634, 0x6392C660, 0x6392C668, 0x6392C66C, 0x6391959C,
                   0x6392AD94, 0x6392A6D6, 0x6392A6DC, 0x638FC914, 0x638FC960,
                   0x638FC8EA, 0x638FCA40}

    def __init__(self, image, observed, starts=None):
        super().__init__(image, Case(), observed, starts)
        self.vm.mem_protect(DIAGNOSTICS & ~4095, 4096, uc.UC_PROT_READ)
        self.tracked += (0x641D51AC, 0x641D5234)
        # RC request, APL state, counters and per-bank scratch in original BSS.
        rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
        for address, size in ((0x641D4000, 0x3000), (0x6434B000, 0x1000), (0x6435C000, 0x1000),
                              (0x64412000, 0x1000), (0x6445D000, 0x2000)):
            self.vm.mem_protect(address, size, rw)
            self.ram.append((address, size))
        for address, size in ((0xF3910000, 0x2000), (0xF3850000, 0x5000), (0xF3950000, 0x5000)):
            self.vm.mem_map(address, size, rw)
            self.ram.append((address, size))

    def half(self, address, count):
        return struct.unpack("<" + "H"*count, self.vm.mem_read(address, count*2))

    def live(self):
        return {i: self.reg(i) for i in range(14)}


def prepare(m: StripeMachine, t: Trial):
    m.put(0x644073C0, TASK+0x4000)
    m.run(0x639220A0, 0x6392237E, {0: PARAM, 1: 1, 2: 0x5C})
    check(m.words(PRIMARY, 3), (FRAME, FRAME+0x948, FRAME+0x994), "frame vector")
    m.run(0x63A1B750, 0x63A1B77A)
    m.run(0x63D7095E, regs={0: FACTORY})
    for side in range(len(t.ids)):
        # Use the resource builder's own parameters. Leave both open-time
        # logging calls outside the windows and stop before IRQ installation.
        m.run(0x638F4240, 0x638F492C, {6: 16+side, 7: 0x6433DBD0})
        check(m.words(m.reg(0), 7), (0, 3, 1, 1, 1, 1, 1), "open parameters")
        m.run(0x63A1A014, 0x63A1A024, {0: Case(unit=side).slot+12, 1: m.reg(0)})
        m.run(0x63A1A03E, 0x63A1BAF6, m.preserved())
    check(m.word(DIAGNOSTICS), 3, "stock diagnostic level")
    m.run(0x6375200E, 0x63752048)  # APL reset between service calls
    for side in range(len(t.ids)):
        # Open-slot fixture. Use the original handle generators.
        m.run(0x637520F8, regs={0: 0, 1: 1, 2: side})
        m.run(0x63752068, regs={0: 0, 1: side})
        check(m.reg(0), (side << 31)+1, "APL handle")
        m.put(PARAM+0xD64+4*side, m.reg(0))
        m.run(0x63D70992, regs={0: FACTORY, 1: side})
        m.put(PARAM+0xE08+4*side, m.word(Case(unit=side).slot+4))
    m.put(PARAM+0xE58, 4)
    m.put(PARAM+0x14A, t.rc_width, t.rc_height, t.width, t.height, fmt="4H")
    # Constructed factors and second dimension for the two arithmetic
    # branches. The measured fields are independent of these factors.
    m.put(PARAM+0xCDC, t.ratio_width, 2048, fmt="2H")
    m.put(PARAM+0x838, 16, 16, 4096, 1024, 2048, 2048, 0, 0, t.rc_width, fmt="9H")
    for off, value in zip((0x846, 0x84E, 0x852), t.rc_fields, strict=True):
        m.put(PARAM+off, value, fmt="H")
    m.put(PARAM+0x5C2, int(t.alternate_ratio), fmt="B")
    m.put(PARAM+0x160, t.param160)
    m.put(PARAM+0xCFC, 6, 9)
    m.put(PARAM+0xD04, 16, 16)
    m.put(SP+(0x594 if t.split else 0x4B0), *t.inputs)
    m.put(SP+(0x57C if t.split else 0x4BC), *t.outputs)
    # Opaque operands only. No backing pixels, allocation or share service.
    m.put(0x641D51A0, 0x13800000)
    m.put(PARAM+0x13C, 0x2D9 if t.split else 0x295)
    m.put(PARAM+0x1C, 0x1290, m.word(PARAM+0x13C))
    m.put(PARAM+0x24, t.mbl)
    m.put(PARAM+0x9C, t.mv)
    m.put(PARAM+0x10C, 0x1234, 0x2D8 if t.split else 0x293)
    args = {4: PARAM, 5: PRIMARY, 7: FLAGS, 9: 20}
    share = (0x63918F20, 0x63918F4A) if t.split else (0x63915830, 0x6391585A)
    m.run(*share, args)
    check((m.reg(0), m.reg(1)), (PARAM+0x1C, m.word(PARAM+0x13C)), "full record share")
    record = (0x63918FF8, 0x639191C8) if t.split else (0x63915910, 0x63915AAC)
    m.run(*record, m.preserved())


def verify_record(m, record, owner, w, h):
    check(m.word(record+0x10), owner, "record owner")
    check(m.half(record+0x24, 10), (w, h, 0, 0, w, h, 0, 0, w, h), "record geometry")


def offer_records(m, split):
    """Observe the two arguments and the original empty-slot branch, without a receiver."""
    expected = [(0, SP+0x68), (3, SP+0x170)] if split else [(0, SP+0x4C)]
    for slot, _ in expected:
        check(m.word(0x643599F8+slot*4), 0, "inactive receiver")
    bounds = (0x639195A0, 0x639195CA) if split else (0x63915D84, 0x63915DA0)
    m.run(*bounds, {4: PARAM, 7: FLAGS})
    if m.observed:
        for pc in (0x6392AD94, 0x6392A6D6):
            check([r[:2] for r in m.visits[pc]], expected, "output record arguments")
        check(m.visits[0x6392A6DC], [], "no receiver in replay")


def movie(m: StripeMachine, t: Trial, side):
    w, h = t.width, t.height
    n = w//2+64 if t.split else w
    x = w-n if side else 0
    rc = 0x63919418 if t.split else 0x63915C4A
    if side:
        m.run(0x63919514, rc, m.preserved())
    else:
        m.run(0x63919206 if t.split else 0x63915AEE, rc,
              {0: 1, 4: PARAM, 5: PRIMARY, 8: 1, 9: 1, 10: 22 if t.split else FRAME+0x948})
    live = m.preserved()
    check(m.word(SP), SP+0x55C if t.split else 0, "RC split pointer")
    if t.split:
        check(m.vm.mem_read(SP+0x55C, 1)[0], 1-side, "RC first stripe")
        check(m.words(SP+0x560, 3), (n, w-n, n), "split fields")
    # Keep the caller's saved registers. Do not supply an RC service return.
    m.run(rc, 0x638FC662, m.live())
    m.run(0x638FC67E, 0x638FCAF6, m.preserved())
    # At the handoff the alternate branch has overwritten r11 with
    # the high word of a 16-by-16-bit product. It cannot still be 2.
    expected = ((2048, 1024, 2048*2048, 0) if t.alternate_ratio
                else (t.ratio_width, t.rc_width, 0, 2))
    check(tuple(m.reg(i) for i in range(8, 12)), expected, "RC arithmetic path")
    check((m.reg(1), m.reg(2)), (0x6434BFCC, 0x6434BD9C), "RC handoff pointers")
    if not t.alternate_ratio:
        check(m.word(0x6434BD9C+0x14), (t.ratio_width << 12)//w, "fixture horizontal step")
    check(m.half(0x6434BFCC+0x30, 5), (w, t.rc_height, x, t.rc_fields[0], n), "first RC rectangle")
    check(m.half(0x6434BFCC+0x3E, 3), (t.rc_fields[1], 0, t.rc_fields[2]), "RC fields")
    check(m.half(0x6434BFCC+0x88, 6), (w, h, x, 0, n, h), "second RC rectangle")
    check(m.half(0x6434BFCC+0x2C, 1)[0], 60 if t.split else 56, "RC prefix field")
    m.run(rc+4, 0x6392D7AC, live)
    m.run(0x6392D89A, 0x6392DA0A, m.preserved())  # bypass branch, after tap work
    packet = m.reg(1)
    for off, link in ((0, t.inputs[side]), (0x30, t.outputs[side])):
        check(m.words(packet+off+4, 11), (link, n, h, 0, 0, n, h, 0, 0, n, h), "SPICA surface")
    check(m.reg(0), (side << 28)+1, "SPICA handle")
    check(m.words(packet+0x60, 2), (2, 2), "image types")
    check(m.word(packet+0xF4), 2 if t.split else 1, "height class")

    # Keep the original diagnostic level. The subdivision routine runs
    # up to its unbound service. Neither image window consumes its return.
    hw = Case(unit=side).slot+0x48
    core = 0xF3810000 + side*0x100000
    m.run(0x63A1BE30, 0x63A1BE84, {0: hw, 1: packet, 13: SP-0x800})
    saved = m.preserved()
    m.run(0x63A1BE84, 0x635DD4BC, m.live())
    check((m.reg(4), m.reg(14)), (0, 0x63A1C01F), "unbound diagnostic service")
    for start, channel in ((0x63A1BE88, 0x35), (0x63A1BE94, 0x33)):
        m.run(start, 0x639B1220, saved)
        check(m.reg(4), channel+3*side, "channel before get_tid")
    for off, link in ((0x1200, t.inputs[side]), (0x1280, t.outputs[side])):
        check(m.word(core+off), (link << 16) | 0x802, "AIF control")
        check(m.words(core+off+0x20, 2), (0xFF000000, 2*n*h), "AIF image")
    check(m.words(core+0x40, 3), (0, h, 0), "SPICA core height")
    head = 68 if t.split else 72
    check(m.words(core+0x50, 9), ((n-head)//64+2, 8 if t.split else 16, 4 if t.split else 8,
                                 head, 64, (n-head)%64, 64, 64, 64), "core subdivision")
    return live


def apl(m: StripeMachine, t: Trial, side, live):
    start, end = (0x63919438, 0x63919514) if t.split else (0x63915C72, 0x63915D18)
    if side:
        m.run(start, 0x63919526, live)
    else:
        m.run(start, 0x6375458E, live)
        check((m.reg(0), m.reg(1), m.reg(2)), (m.word(PARAM+0x110), 0x1234, 1), "ME request")
        # Independent post-request window. Only the address field in the
        # response is a fixture. No service is executed or answered.
        m.put(m.reg(3)+0x10, t.me)
        m.run(0x637545A4, end, m.preserved())
    w, h = t.width, t.height
    half = w//2 if t.split else w
    n = half+64 if t.split else w
    small = 540 if t.split else 648
    base = 0xF3850000 + side*0x100000
    check(m.word(0x641D6484+side*4), t.ids[side], "APL row")
    check(m.words(base+0x24, 6), (n, h, n, small, n//4, small//4), "APL core")
    check(m.words(base+0xE8, 1), (n,), "APL repeated width")
    check(m.words(base+0x460, 4), (2*w,)*4, "APL sizes")
    check(m.words(base+0x4B0, 2), (64 << side, 0), "APL source shift")
    check(m.words(base+0x400, 1), (0xFF000000 | (t.outputs[side]<<16),), "APL target")
    me, copy, mbl = t.me+half*side, t.me+(half-128)*side, t.mbl+half*side
    for off, value in ((0x420, me), (0x42C, copy), (0x434, t.mv), (0x4A4, mbl)):
        check(m.word(base+off), value, f"APL +{off:#x}")
    check(m.words(base+0x2028, 2), (half, small), "first size")
    check(m.words(base+0x3028, 2), (half, h), "second size")
    check(m.half(PARAM+0x156, 4), (w, small, w, small), "APL returned dimensions")
    if m.observed:
        check_apl_stores(m.accesses, base, half, small, h, t.outputs[side], me, copy, mbl)
    return dict(apl_id=t.ids[side], rc_x=(w-n if side else 0), rc_height=t.rc_height, width=n, height=h,
                input=t.inputs[side], output=t.outputs[side], me=me, copy=copy, mbl=mbl,
                sizes=[[half, small], [half, h]])


def check_apl_stores(accesses, base, half, small, height, link, me, copy, mbl):
    """Match original writers and order. The size registers use two different tables."""
    expected = [(0x6375011A, 0x400, 0xFF000000 | (link << 16)),
                (0x637501E2, 0x420, me), (0x6375025A, 0x42C, copy),
                (0x6375058A, 0x4A4, mbl),
                (0x639F0170, 0x2028, half), (0x639F0174, 0x202C, small),
                (0x639F0170, 0x3028, half), (0x639F0174, 0x302C, height)]
    offsets = {off for _, off, _ in expected}
    stores = [(pc, a-base, size, value) for pc, a, size, value in accesses
              if value is not None and any(a < base+off+4 and a+size > base+off for off in offsets)]
    check(stores, [(pc, off, 4, v) for pc, off, v in expected], "APL store sequence")


def replay(image, t, observed, starts=None, writes=None):
    m = StripeMachine(image, observed, starts)
    prepare(m, t)
    original = SP+(0x170 if t.split else 0x4C)
    verify_record(m, original, PARAM+0x1C, t.width, t.height)
    rows = []
    for side in range(len(t.ids)):
        live = movie(m, t, side)
        if side and t.right_mbl_decoy is not None:
            # Only the later packet's input changes. The left ring remains intact.
            m.put(PARAM+0x24, t.right_mbl_decoy)
        rows.append(apl(m, t, side, live))
    if t.split:
        m.run(0x63919540, 0x639195A0, {4: PARAM})
        verify_record(m, SP+0x68, PARAM+0x10C, t.width, 540)
    offer_records(m, t.split)
    if t.split:
        # Re-copy with only the second record's handle changed to the invalid sentinel.
        m.put(PARAM+0x10C, 0xFFFF, fmt="H")
        # The next exclusive end was the preceding window's entry. A cached
        # Unicorn translation there can run past emu_start's new stop.
        m.vm.ctl_flush_tb()
        m.run(0x63919540, 0x639195A0, {4: PARAM})
        check(m.words(SP+0x68, 66), m.words(original, 66), "invalid owner must keep original copy")
    verify_record(m, original, PARAM+0x1C, t.width, t.height)
    if observed:
        check(len(m.visits[0x638FC914]), 0 if t.alternate_ratio else len(t.ids), "direct RC branch")
        check(len(m.visits[0x638FC960]), int(t.alternate_ratio), "alternate RC branch")
        check(m.visits[0x638FC8EA]+m.visits[0x638FCA40], [], "no RC fallback")
        check([r[6] for r in m.visits[0x63755298]], list(t.ids), "APL lookup rows")
        second = t.mbl if t.right_mbl_decoy is None else t.right_mbl_decoy
        packets = [t.mbl, second] if t.split else [t.mbl]
        check([r[2] for r in m.visits[0x6392C634]], packets, "APL MBL packet inputs")
        for address, writer, reader, left in ((0x641D51B4, 0x63752B02, 0x63752B2C, t.me),
                                              (0x641D523C, 0x63752F04, 0x63752F32, t.mbl)):
            accesses = [(pc, size, v) for pc, a, size, v in m.accesses if a == address]
            start = [(reader, 4, None)] if address == 0x641D51B4 else []
            end = [(reader, 4, None)] if t.split else []
            check(accesses, start + [(writer, 4, left)] + end, "left APL ring word")
        check([r[:3] for r in m.visits[0x63752F40]], [(t.ids[-1], 1, 4)]*2 if t.split else [],
              "right offset selectors")
        for pc, left in ((0x63754650, t.me), (0x6375488E, t.mbl)):
            check([(r[0], r[3]) for r in m.visits[pc]], [(t.width//2, left)] if t.split else [],
                  "left word at right addition")
        check([r[2] for r in m.visits[0x637548CE]], [t.me+t.width//2] if t.split else [],
              "right copy subtraction")
        for pc, value in ((0x6392C660, t.width), (0x6392C668, 540 if t.split else 648),
                          (0x6392C66C, 540 if t.split else 648)):
            check([(r[0], r[3], r[4]) for r in m.visits[pc]], [(0, value, PARAM)]*len(t.ids),
                  "returned APL dimensions")
        check(len(m.visits[0x6375458C]), 1, "ME request count")
        check(len(m.visits[0x6391959C]), int(t.split), "second record")
        if writes is not None:
            writes.extend(event for event in m.accesses if event[1] >= 0xF0000000 and event[3] is not None)
    check(m.word(DIAGNOSTICS), 3, "diagnostics after replay")
    return dict(name=t.name, rows=rows, windows=len(m.windows), digest=m.digest(),
                rc_widths=[t.ratio_width, t.rc_width], rc_fields=t.rc_fields)


def check_link_delta(original, changed):
    """Compare every passive MMIO store, preserving order and repeated addresses."""
    check(len(changed), len(original), "link control write count")
    delta = [(a, b) for a, b in zip(original, changed, strict=True) if a != b]
    check(delta, [((0x639AFA8C, 0xF3811200, 4, 0x10802),
                   (0x639AFA8C, 0xF3811200, 4, 0x30802))], "link control write delta")


def split_controls(image, observed, starts=None):
    """Stop before the resource loop. These widths and jobs are arithmetic controls only."""
    m = StripeMachine(image, observed, starts)
    for width, job, fields in ((3840, 1, (1920, 1920, 1920)),
                               (3840, 4, (1984, 1856, 1984)),
                               (3860, 4, (2048, 1920, 1940)),
                               (3841, 4, (1984, 1856, 1985))):
        m.put(PARAM+0x14E, width, fmt="H")
        m.put(PARAM+0xE58, job)
        m.run(0x63919206, 0x63919244, {4: PARAM})
        check(m.words(SP+0x560, 3), fields, f"split control {width}, job {job}")
    return m.digest()


def check_step_stores(accesses, horizontal, vertical):
    """Keep the original computed zero separate from the subsequent repair."""
    x, y = 0x6434BDB0, 0x6434BDB4
    expected = [(0x638FC954, x, 4, horizontal), (0x638FCA34, y, 4, vertical)]
    if not horizontal or not vertical:
        expected += [(0x638FCA4E, y, 4, 4096), (0x638FCA52, x, 4, 4096)]
    stores = [e for e in accesses if e[3] is not None and e[1] < y+4 and e[1]+e[2] > x]
    check(stores, expected, "RC step writes")


def step_control(image, observed, side, multiplier, starts=None):
    """Compare the two 2x handoff inputs with identical constructed scale factors."""
    m = StripeMachine(image, observed, starts)
    m.tracked += (0x6434BDB0,)
    t = replace(LEFT_LINK, ratio_width=multiplier, rc_fields=(593, 3661, 2500))
    prepare(m, t)
    live = {0: 1, 4: PARAM, 5: PRIMARY, 8: 1, 9: 1, 10: 22}
    if side:
        # Isolate the loop latch, with the original split fields and index zero.
        m.run(0x63919206, 0x63919270, live)
        m.run(0x63919514, 0x638FC662, m.preserved())
    else:
        m.run(0x63919206, 0x638FC662, live)
    m.run(0x638FC67E, 0x638FCAF6 if multiplier else 0x638FCA58, m.preserved())
    check(tuple(m.reg(i) for i in range(8, 12)), (multiplier, 3912, 0, 2), "RC inputs")
    check(m.half(0x6434BFCC+0x34, 3), (1856*side, 593, 1984), "RC interval")
    computed = ((multiplier << 12)//3840, (2048 << 12)//2376)
    steps = m.words(0x6434BDB0, 2)
    check(steps, computed if multiplier else (4096, 4096), "RC steps")
    if not multiplier:
        check(tuple(m.reg(i) for i in range(3)), (0x63EF984D, 0x63F14213, 625),
              "RCWrapper diagnostic arguments")
    if observed:
        check_step_stores(m.accesses, *computed)
        check(m.visits[0x638FC8EA], [], "no dimension replacement")
        check(len(m.visits[0x638FCA40]), int(not multiplier), "step repair branch")
    return dict(side=side, multiplier=multiplier, steps=steps, digest=m.digest())


def reference_control(image, observed, side, prior, starts=None):
    """Plant one history entry via the native ring writer, without a second job."""
    m = StripeMachine(image, observed, starts)
    m.run(0x6375200E, 0x63752048)
    m.run(0x637520F8, regs={0: 0, 1: 1, 2: side})
    m.run(0x63752068, regs={0: 0, 1: side})
    m.run(0x63754E34, regs={0: m.reg(0), 1: 19*side})
    m.put(ROW, 1, 0x1234, prior, 41, 53)
    m.run(0x63752AE4, regs={0: 1, 1: ROW, 2: side})
    slot = 0x641D53AC + 0x38*side + 0x28
    m.put(slot, 0xDEADBEEF)
    # A too-small right address is cleared before a diagnostic call.
    rejected = side == 1 and prior <= 128
    m.run(0x63754718, 0x63754766 if rejected else 0x63754778, {4: side})
    check(m.word(slot), 0 if rejected else prior-128*side, "reference address")
    return m.digest()


def site_summary(starts):
    """Same sorted PC and length format used for the independent sparse decode."""
    data = "".join(f"{pc:08x}:{size}\n" for pc, (_, size) in sorted(starts.items()))
    return {"modes": dict(Counter(mode for mode, _ in starts.values())),
            "pc_length_sha256": sha256(data.encode("ascii"))}


def verify(path):
    image = ensure_ready(path)
    starts = {}
    controls = split_controls(image, True, starts)
    check(split_controls(image, False), controls, "split without observers")
    steps = []
    for side in (0, 1):
        for multiplier in (3912, 0):
            step = step_control(image, True, side, multiplier, starts)
            check(step_control(image, False, side, multiplier), step, "RC steps without observers")
            steps.append(step)
    history = []
    for side, prior in ((0, 0x24800780), (1, 0x24800780), (1, 128), (1, 129)):
        digest = reference_control(image, True, side, prior, starts)
        check(reference_control(image, False, side, prior), digest, "history without observers")
        history.append(digest)
    results = []
    link_writes = {UHD: [], LEFT_LINK: []}
    for trial in TRIALS:
        result = replay(image, trial, True, starts, link_writes.get(trial))
        check(replay(image, trial, False), result, "without observers")
        results.append(result)
    check_link_delta(link_writes[UHD], link_writes[LEFT_LINK])
    check(sha256(path.read_bytes()), IMAGE_SHA256, "post-run image")
    return {"image": IMAGE_SHA256, "unicorn": version("unicorn"), "sites": site_summary(starts),
            "controls": controls, "history": history, "step_controls": steps,
            "link_control_writes": len(link_writes[UHD]),
            "trials": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=DEFAULT_IMAGE)
    print(json.dumps(verify(parser.parse_args().image), sort_keys=True))


if __name__ == "__main__":
    main()
