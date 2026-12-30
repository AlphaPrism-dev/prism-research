"""Follow the ILCE-6400 v2.00 movie REC pin through SFMC and IMOLA.

Python harness glue for the existing SPICA Unicorn machine and saved WBI inputs.
No transport, IRQ, lock, diagnostic or allocation service is answered here.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import struct
from collections import deque
from functools import partial
from importlib.metadata import version
from pathlib import Path

import unicorn as uc

from project_paths import PROJECT_ROOT
from tools.research.spica_frame_replay import MODE, QUEUE, SUB, Saved, queue_members
from tools.research.spica_stripe_replay import site_summary
from tools.research.spica_tap_replay import (
    CODE_END,
    DIAGNOSTICS,
    FLAGS,
    FRAME,
    GOT,
    IMAGE_SHA256,
    ORIL_BASE,
    PARAM,
    PRIMARY,
    SP,
    TASK,
    Mismatch,
    check,
    sha256,
)
from tools.research.spica_tap_replay import (
    ensure_ready as read_image,
)

CUTS = {
    "gop/p4-hd/preview": "4ebae93d7a0b98042cc827e1f4a765be9987d444d8fb23f915bcb9ace672e955",
    "gop/p4-hd/recA": "4290b9a54b981e68d8e5588e67675850656f80d32993df0551f32567e1609fd0",
    "gop/p4-hd/recB": "e197ec5a958e998e2a7e7a2cbf6a0db1db7b3ca987544f0231f4c5b2526c8380",
    "clockstudy/a4-ORIGINAL/recB": "5c13c84b79242ddce8a2d8a16cb5753d83ccaf1c987f6696dc743e85a58511fc",
    "clockstudy/a5-L1AUTO/recB": "e2ad34daac34b1b92dca447755cba98093751aa9ee27f6657258918025b240e4",
}
TRACES = PROJECT_ROOT / "docs/evidence/3000005-spica-movie-yc-handoff/pins.csv"
DETAIL, READY, ROW, TIME = FRAME+0x994, 0x643599FC, 0x64359A44, 0x64359654
BANK, HD, UHD, NARROW = 0x64330A94, 0x64330B4C, 0x64330B28, 0x64330BDC
SETTINGS, SEQ = 0x64407C40, 0x64330600
OUTPUT, NORMAL, IMOLA = 0x640B6420, 0x6419B508, 0x640D60E0
DISPATCH, INSTANCE, CLOCK = 0x6411E678, 0x6411E980, 0x641B08F4
MESSAGE, CTX = DISPATCH+0x120, INSTANCE+0x18
LIST, COUNT, DRIVER = CTX+0x2008, 0x6412D74C, 0x643778F4
# The saved state machines point outside the ORIL capture. Reconstruct the
# object graph at the addresses they reference with the guest constructor.
ROOT = 0x71771638
TIMING, YC, VIDEO, AUDIO, META = (ROOT+x for x in (0x588, 0x9B8, 0x2F58, 0x3358, 0x97D8))
PACKET, INFO, SLOT = TASK+0x2000, TASK+0x3000, SP+0x4C4


def ensure_ready(image_path: Path, capture: Path):
    image = read_image(image_path)
    cuts = {}
    for name, digest in CUTS.items():
        path = capture / (name + ".bin")
        if not path.is_file():
            raise Mismatch(f"Missing {path}. Restore the private E3000005 {name} cut.")
        check(path.stat().st_size, 24 << 20, name + " size")
        data = path.read_bytes()
        check(sha256(data), digest, name + " SHA-256")
        # Exclude the changed boot page. The run below rejects execution there.
        check(data[4096:CODE_END-ORIL_BASE] == image[4096:CODE_END-ORIL_BASE], True, name + " text")
        cuts[name] = data
    return image, cuts


def geometry(row):
    """Keep the profile, canvas, valid rectangle and target fields distinct."""
    check(len(row), 60, "YC row length")
    return struct.unpack_from("<12H", row, 0x14)


def later_cut(image, ram):
    """Join only active links in the independent second cut, without executing it."""
    m = Saved(image, ram, False, {})
    check(tuple(m.word(a) for a in (CLOCK, OUTPUT+4, NORMAL+4, IMOLA+4, COUNT)),
          (452, 12, 8, 6, 14), "later cut")
    head = m.word(LIST)
    item = m.word(head+0x2C)
    check((item, m.word(head+0x28), m.words(item+0x28, 2)),
          (0x64120C48, item, (head, head)), "later picture links")
    check(m.words(item+8, 5), (13, 0, 0x277E9000, 0, 1), "later picture")
    check(m.words(ROW, 3), (1, 0x295, 0x731), "later REC")
    owners = [m.word(t) for t in queue_members(m) if m.word(t+16) == 0x63913405
              and m.words(m.word(t)+0x20, 2) == (m.word(ROW+4), m.word(item+0x10))]
    check(owners, [0x643401E8], "unique active task with matching unit and address")
    check(m.word(owners[0]+0x1C) & 0xFFFF, m.word(ROW+8), "later REC handle")


def ready_cut(m, invert=False):
    """Two independent HD observations retain the populated share record."""
    cache = 0x64359224
    check(m.word(READY), 2, "ready before replay")
    task, = [t for t in queue_members(m) if m.byte(t+0x23) == 3 and m.word(t+16) == 0x63913405]
    p = m.word(task)
    handle = m.word(p+0x1C) & 0xFFFF
    check((m.word(cache) & 0xFFFF, m.word(cache+4), m.word(cache+8)),
          (handle, 0x295, 0), "cached handle without image address")
    check(m.words(ROW, 3), (1, 0x295, handle), "ready owner")
    original = m.words(ROW, 15), m.words(TIME, 7)
    m.run(0x63915830, 0x6391585A, {4: p, 5: PRIMARY, 7: FLAGS, 9: m.word(FRAME+0x948)})
    m.run(0x63915900, 0x63915AAC, m.preserved())
    for offset, size in ((0, 1), (4, 6), (12, 4), (0x14, 24)):
        m.put(ROW+offset, b"\xA5"*size, fmt=f"{size}s")
    m.put(TIME, b"\xA5"*16, fmt="16s")
    m.tracked += (cache,)
    m.run(0x6392A73A, 0x6392ACB8, {4: SP+0x4C, 5: 1})
    check((m.words(ROW, 15), m.words(TIME, 7)), original, "independent REC rows")
    if m.observed:
        check([(pc, a, n) for pc, a, n, v in m.accesses if cache <= a < cache+8 and v is None],
              [(0x6392A7A6, cache, 2), (0x6392A7AA, cache+4, 4)], "owner sources")
    # A separate VD_Pre control after testing the untouched saved rows.
    check(m.word(DETAIL+0x634), 0x04380780, "retained HD size")
    m.put(DETAIL+0x634, 3240, 2160, fmt="HH")
    if invert:
        m.put(FRAME+0xEC0, m.word(FRAME+0xEC0) ^ 1)
    m.run(0x639289E2, 0x63928A0A, {5: m.word(GOT+0xA628)})
    refresh_pair(m, HD)
    return {"handle": handle, "address": m.word(p+0x24), "refreshed": m.byte(FRAME+0xECD),
                "pair": struct.unpack("<HH", m.data(DETAIL+0x634, 4))}


class Movie(Saved):
    watched_pcs = frozenset({0x638F79FC, 0x63D3B4B4, 0x6392A6C0, 0x6375523C, 0x637552BA,
                   0x63D3A036, 0x63920028, 0x6392014E, 0x639201FA, 0x63915986, 0x6391906E,
                   0x63C165B2, 0x63D86C6E, 0x639281B8, 0x639281DE, 0x6392330C,
                   0x63BDB108, 0x63BDB138, 0x638F794C, 0x6392C3B4, 0x63D3AD5A,
                   0x6392776C, 0x63BE0738, 0x63BDB15C,
                   0x6363A5D0, 0x63C3A61C, 0x63C3A726, 0x63693B30, 0x63C51CB4,
                   0x639E2DA4, 0x639CC9E8, 0x639D1AAC, 0x63D4EDEC, 0x63D5690C,
                   0x6367B14A, 0x63D5B228, 0x63D5B238, 0x639D1040, 0x63D568C8,
                   0x639CE7D0, 0x63C3CD3C, 0x63C3B808})

    def __init__(self, image, ram, observed, starts):
        super().__init__(image, ram, False, starts)
        self.observed = observed
        if observed:
            # A read hook on the first load under ITE at 0x6392c32a induces
            # UC_ERR_INSN_INVALID at 0x638f4f56 in Unicorn 2.1.4. Exclude that
            # one word from read observation only. Retain all writes and PCs.
            self.vm.hook_add(uc.UC_HOOK_CODE, self._visit)
            self.vm.hook_add(uc.UC_HOOK_MEM_WRITE, self._access)
            self.vm.hook_add(uc.UC_HOOK_MEM_READ, self._access, begin=1, end=FRAME+0x983)
            self.vm.hook_add(uc.UC_HOOK_MEM_READ, self._access, begin=FRAME+0x988, end=0xFFFFFFFF)
        for word in (DIAGNOSTICS, GOT):
            self.vm.mem_protect(word & ~4095, 4096, uc.UC_PROT_READ)
        self.ram.append((SUB+0x5AC, 16))  # include the parent's excluded tap copy

    def construct(self):
        heap = (ROOT & ~4095, 0xCE000)
        self.vm.mem_map(*heap, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        self.ram.append(heap)
        self.tracked += (DETAIL+0x634, META+0x174, SP-0x2B4)
        check((self.word(CLOCK), self.word(COUNT), self.words(ROW, 3)), (436, 0, (1, 0x295, 0x6D0)),
              "earlier cut")
        check(self.states(), (9, 7, 5), "entry states")
        self.put(TASK, 0, 0, 0x5700F9)  # component arguments, no installed function pointers
        self.run(0x6363C16C, regs={0: ROOT, 1: TASK, 2: TASK+0x40}, limit=400_000)
        self.run(0x63686A80, regs={0: META})
        check(self.states(), (9, 7, 5), "constructor preserves saved states")
        check((self.word(OUTPUT), self.word(NORMAL), self.word(IMOLA)),
              (META-0x88, ROOT+0x40, INSTANCE+8), "saved owners")
        check((self.word(VIDEO+0x3E0), self.word(AUDIO+8)), (ROOT+0x9740,)*2, "callbacks")
        check(self.words(CTX+0x778, 2), (META, 20), "saved metadata array")

    def states(self):
        return tuple(self.word(obj+4) for obj in (OUTPUT, NORMAL, IMOLA))

    def visit(self, pc, expected, n):
        if self.observed:
            check([r[:n] for r in self.visits[pc]], expected, f"calls at {pc:#x}")

    def data(self, ptr, size):
        return bytes(self.vm.mem_read(ptr, size))


def build_profiles(m):
    """Rebuild the bank after poisoning each profile's second dimension pair."""
    saved = m.data(BANK+0x70, 21*0x24)
    for i in range(21):
        m.put(BANK+0x7A+0x24*i, 0xA5A5A5A5)
    m.put(SP+0x2C, GOT, m.word(BANK+0x24))
    m.run(0x638EE430, 0x638EE914, {4: BANK})
    check(m.data(BANK+0x70, len(saved)) == saved, True, "all 21 saved profile records")
    widths = {struct.unpack_from("<H", saved, i*36+off)[0] for i in range(21) for off in (0, 10)}
    check(widths & {3240, 3264}, set(), "control widths in initialized profiles")
    if m.observed:
        check(sorted(r[0] for r in m.visits[0x63D3A036]),
              list(range(BANK+0x70, BANK+0x364, 36)), "profile destinations")


def set_format(m, size, rate, aspect, size_h, *, reject=False, prefix=False):
    """Local validation and stores only. No dispatcher or completion result."""
    msg = INFO+0x600
    check(m.words(0x645773C8, 4), (0x4000, 0x63BDFD41, 0, 0x63BD6735), "movie setter")
    check(m.words(SETTINGS+0x24, 11), (0, 0, 60, 0, 1, 0, 1, 2, 0, 0, 0), "initial settings")
    m.put(msg, 0x40000000, 0)
    m.put(msg+8, size, rate, aspect, 0, 0, size_h, 0, 1, 2, 0, 0, 0, 0, 0, 0, fmt="15B")
    if prefix:
        m.run(0x63BDFD40, 0x635DD4BC, {0: msg})
        check((m.reg(0), m.reg(2), m.reg(3)), (0x8F013A, 44, 0), "unbound setter prefix")
        m.visit(0x63BDB108, [], 2)
        return
    m.tracked += (SETTINGS+0x24, SETTINGS+0x34)
    m.run(0x63BDFDEE, 0x63BDFEC8 if reject else 0x63BDFF02, {4: msg, 5: GOT})
    m.visit(0x63BDB108, [(msg+8, msg+9)], 2)
    if reject:
        m.visit(0x63BDB138, [(msg+8, msg+13)] if rate else [], 2)
        check((m.reg(0), m.words(SETTINGS+0x24, 5)), (0x63F84EAF, (0, 0, 60, 0, 1)), "invalid inputs")
        return
    m.visit(0x63BDB138, [(msg+8, msg+13)], 2)
    resolved = size_h or (6 if size == 4 else 2)
    m.visit(0x63BDB15C, [(resolved, msg+13)] if not size_h else [], 2)
    check((m.byte(msg+13), m.words(SETTINGS+0x24, 5)),
          (resolved, (size, rate, 60, aspect, resolved)), "SizeH and saved settings")
    if m.observed and not m.byte(FLAGS+0x10):
        check([pc for pc, a, n, v in m.accesses if a-SETTINGS in (0x24, 0x28, 0x30, 0x34) and v is not None],
              [0x63BDFF44, 0x63BDFF4C, 0x63BDFF4E, 0x63BDFF5A], "setter stores")


def settings_copy(m):
    """Test the actual VD_Pre import in independent windows around the lock and events."""
    check(m.words(PRIMARY, 3), (FRAME, FRAME+0x948, DETAIL), "frame vector")
    m.run(0x639276C4, 0x63BE0724)
    check((m.reg(0), m.reg(1), m.reg(4)), (0x17, 0, FRAME), "before settings lock")
    outer = {**m.preserved(), 4: GOT, 10: FLAGS, 13: SP}
    m.run(0x63BE072A, 0x63BE0754, m.preserved())
    m.visit(0x63BE0738, [(FRAME, SETTINGS, 0x948)], 3)
    check(m.data(FRAME, 0x948) == m.data(SETTINGS, 0x948), True, "settings block")
    m.run(0x639276E4, 0x6392869C, outer)
    cmd = m.word(SEQ+0x18) & 0xFFFF
    m.visit(0x6392776C, [(cmd, DETAIL+0x684)], 2)
    check(m.data(DETAIL+0x684, 12), m.data(0x63E1F978+12*(cmd & 0xFF), 12), "command flags")


def prepare(m, rate, aspect, size_h, count=1):
    """Exercise one stock sequencer request before its first wait. Never answer it."""
    set_format(m, 4 if rate else 0, rate, aspect, size_h)
    if rate:
        # E3000003 late30:6768 / late24:6276. Separate inputs, no clock transition.
        m.put(FRAME+0x980, rate)
        m.put(FRAME+0x98C, count)
    m.run(0x63D3813E, regs={0: SEQ, 1: 2, 2: 8})
    check((m.reg(0), m.words(SEQ+0xC, 3), m.word(SEQ+0x18) & 0xFFFF),
          (1, (0x63E7FC98, 15, 12), 0x107), "preparation targets")
    check(m.word(0x63E7FC98+24) & 0xFFFF, 0x8004, "first wait")
    m.tracked += (DETAIL+0x28, DETAIL+0x74)
    settings_copy(m)
    check((m.byte(FRAME+0xA61), m.byte(DETAIL+0x689)), (1, 0x40), "preparation command")
    if rate:
        m.visit(0x639281B8, [(rate, FRAME+0x948, DETAIL, 1, GOT, count, 0, 0x6392802F)], 8)
    if count == 1:
        check((m.word(DETAIL+0x74), m.word(DETAIL+0x78), m.byte(DETAIL+0x7C), m.word(DETAIL+0x80)),
              (m.word(FRAME+0x24), m.word(FRAME+0x34), int(size_h == 1), aspect), "VD settings")
        if m.observed:
            check([pc for pc, a, n, v in m.accesses
                   if v is not None and a-DETAIL in (0x28, 0x30, 0x74, 0x7C)],
                  [0x63927F66, 0x63928066, 0x639281DE, 0x63928206], "latch stores")


def refresh_pair(m, profile):
    """Check both the initial copy and any later replacement in SyncRCCalc."""
    m.tracked += (profile, DETAIL+0x630)
    old, active = m.word(DETAIL+0x634), m.word(profile+10)
    gate = m.byte(FRAME+0xECD)
    check(gate, int(m.word(FRAME+0xEC0) == 0), "refresh gate")
    override = profile == UHD and m.byte(FLAGS+0x10) == 2
    cut = len(m.accesses)
    m.run(0x63928DB8, 0x63928F32)
    m.visit(0x63920028, [(PRIMARY, FRAME+0xF70, FRAME+0x3280)] if gate else [], 3)
    m.visit(0x6392014E if profile == UHD else 0x639201FA,
            [(DETAIL+0x634, profile+10, 4)] if gate else [], 3)
    expected = 0x04380780 if override else active
    check(m.word(DETAIL+0x634), expected if gate else old, "VD_Pre active size")
    if m.observed:
        events = [e for e in m.accesses[cut:] if e[1] in (profile+8, profile+12, DETAIL+0x634, DETAIL+0x636)]
        copy = [(0x63AB8184, profile+8, 4, None), (0x63AB8250, profile+12, 4, None),
                (0x63AB8258, DETAIL+0x634, 4, active)]
        if override:
            copy.extend([(0x63920162, DETAIL+0x634, 2, 1920), (0x63920166, DETAIL+0x636, 2, 1080)])
        check(events, copy if gate else [], "unaligned size copy")


def new_task(m, profile, width=None, primary=False, *, rate=2, aspect=0, override=False):
    """Latch the frame inputs and let VD_Sequence construct a task. Stop before enqueue."""
    build_profiles(m)
    if primary:
        m.put(profile, 3240, fmt="H")
    elif width in (3240, 3264):
        m.put(profile+10, width, fmt="H")
    update = profile == UHD
    old_mode = m.word(MODE)
    if override:
        m.put(FLAGS+0x10, 2, fmt="B")
    if width is None:
        settings_copy(m)  # unmodified REC cut retains the existing latched fields
        check((m.byte(FRAME+0xA61), m.byte(DETAIL+0x689)), (0, 0x58), "record command")
        m.visit(0x639281DE, [], 1)
    else:
        prepare(m, rate if update else 0, aspect, int(profile == HD))
    # Separate windows around event operations and the remainder of UpdateModeState.
    m.run(0x639286A0, 0x639233FC if update else 0x639289C0, m.preserved())
    m.run(0x639289C4, 0x63928D9A if update else 0x63928DB8, {4: GOT, 5: m.word(GOT+0xA628), 10: FLAGS})
    if update:
        m.visit(0x6392330C, [(0, 0, 0xA93 if old_mode == 3 else 0xA85)], 3)
        check(tuple(m.reg(i) for i in range(4)), (4, 0x203D, old_mode, 19 if rate == 2 else 31),
              "mode notification")
    refresh_pair(m, profile)
    callback = 0x63917085 if update else 0x63913405
    check((m.word(SP+0x2B8+0x24), m.word(MODE+0x24), m.word(MODE+12)),
          (callback, callback, (1 if override else 2) if update else 0), "candidate vs active")
    check(m.words(MODE+0x34, 3), (0x63D3AD53, 0, 0x638F79FD), "callback record")
    # Saved free lists and the two independent lock-bounded pairs from E3000002.
    dest, task = m.word(0x643401DC), m.word(0x6431D7D0)
    m.tracked += (dest+0x1C, dest+0x168)
    cut = len(m.accesses)
    m.run(0x63923984, 0x63D3BCAC, {4: GOT})
    for start, stop in ((0x63D3BCB0, 0x63D3BCC0), (0x63D3BCC4, 0x63D2039E),
                        (0x63D203A2, 0x63D203B2), (0x63D203B6, 0x63D208B6)):
        m.run(start, stop, m.preserved())
    check(m.words(task, 5), (dest, QUEUE, 0x63D26151, 0, callback), "new task")
    check((m.reg(0), m.reg(1), m.reg(5), m.word(m.reg(4))),
          (0x1B, 0xFFFFFFFF, QUEUE, task), "enqueue boundary")
    check((m.byte(task+0x23), m.word(dest+0x1C), m.word(dest+0xE58)), (0, 0xFFFF, 4), "unbound stage 0")
    nominal = 0x04380780 if override else 0x043805A0 if profile == NARROW else m.word(profile)
    check((m.word(dest+0x14E), m.word(dest+0x168), m.word(dest+0x13C), m.word(dest+0x164)),
          (m.word(DETAIL+0x634), nominal, m.word(profile+0x10), aspect), "active, nominal, unit and Asp")
    check(m.word(dest+0x160), rate if update else 0, "task rate")
    m.visit(0x63D3AD5A, [(dest, 0, 0, 0x638F79FD)], 4)
    m.visit(0x638F79FC, [(dest,)], 1)
    m.visit(0x63D3B4B4, [(dest, profile)], 2)
    if m.observed:
        check([pc for pc, a, n, v in m.accesses[cut:] if a == dest+0x1C and v is not None],
              [0x63CD1F26], "owner initialization")
        reads = [(pc, a) for pc, a, n, v in m.accesses[cut:]
                 if DETAIL+0x634 <= a < DETAIL+0x638 and v is None]
        check(reads, list(zip((0x63AB8158, 0x63AB8160, 0x63AB8134, 0x63AB813C),
                             range(DETAIL+0x634, DETAIL+0x638))), "active pair reads")
        extra = [0x638F7F20, 0x638F7F24] if override else [0x638F7FFE] if profile == NARROW else []
        if profile == NARROW:
            m.visit(0x638F794C, [(2,)], 1)
        check([pc for pc, a, n, v in m.accesses[cut:] if dest+0x168 <= a < dest+0x16C and v is not None],
              [0x63D3B4FE]+extra, "nominal size stores")
    return dest


def check_offer(m, dest, split, enabled):
    check((m.word(SEQ+0x18) & 0xFFFF, m.byte(DETAIL+0x689)),
          (0x109, 0x58) if enabled else (0x107, 0x40), "preparation vs recording")
    m.run(0x638F8C3C, regs={0: PRIMARY+8})
    check(m.word(READY), int(enabled), "REC enable")
    check(m.byte(dest+0x309), 1, "initial offer")
    gate = (0x63917FA6, 0x63917FAE) if split else (0x63914382, 0x6391438A)
    m.run(*gate, {4: dest, 5: PRIMARY})
    check((m.byte(dest+0x309), m.word(dest+0xE74)), (int(enabled), 0), "REC gate")
    if not enabled:
        start, end = (0x639195CA, 0x639195E2) if split else (0x63915DA0, 0x63915E4E)
        m.run(start, end, {4: dest})
        m.visit(0x6392A6C0, [], 2)


def movie_record(m, width=1920, prepared=None, primary=False):
    """Keep the saved stage-3 task separate from the independent parameter controls."""
    split = width > 1920
    if prepared is None:
        dest = new_task(m, HD)
        check_offer(m, dest, False, True)
        entries = [t for t in queue_members(m) if m.byte(t+0x23) == 3]
        check(entries, [0x6431D8DC], "stage 3")
        p = m.word(entries[0])
        check((p, m.word(entries[0]+16), m.word(p+0xE58)), (0x64343C88, 0x63913405, 4), "HD task")
        for off, size in ((0x13C, 6), (0x14E, 4), (0x164, 8), (0x309, 1), (0xE74, 4)):
            check(m.data(dest+off, size), m.data(p+off, size), f"new vs queued +{off:#x}")
        check(m.words(p+0x1C, 4), (0x106D0, 0x295, 0x281CC400, 0x1FA400), "queued DMM")
    else:
        p = PARAM
        check(len(prepared), 0xEA8, "one parameter slot")
        m.put(p, prepared, fmt="3752s")
        check_offer(m, p, split, True)
    before = m.data(ROW, 60), m.data(TIME, 28)
    share = (0x63918F20, 0x63918F4A) if split else (0x63915830, 0x6391585A)
    make = (0x63918FE8, 0x639191C8) if split else (0x63915900, 0x63915AAC)
    m.run(*share, {4: p, 5: PRIMARY, 7: FLAGS, 9: m.word(FRAME+0x948)})
    check((m.reg(0), m.reg(1)), (p+0x1C, 0x2D9 if split else 0x295), "unit request")
    m.run(*make, m.preserved())
    m.visit(0x6391906E if split else 0x63915986, [(width,)], 1)
    record = SP+(0x170 if split else 0x4C)
    check(m.word(record+0x10), p+0x1C, "full owner")
    # Independent of the RC and APL runs. Preserve the observed HD owner prefix.
    m.put(ROW+0x14, b"\xA5"*24, fmt="24s")
    m.put(ROW+0x2F, 0xA5, fmt="B")
    m.put(TIME, b"\xA5"*16, fmt="16s")
    if prepared is not None:
        offer = (0x639195CA, 0x639195E2) if split else (0x63915DA0, 0x63915DBA)
        m.run(*offer, {4: p})
        check(m.words(ROW, 4), (0, 0, 0xFFFF, 0), "absent image")
    else:
        m.run(0x63915DA0, 0x635DD780, {4: p})
        check(m.words(m.reg(0), 3), (0x50000, 0x06D00002, 0x295), "DMM share request")
        m.run(0x6392A7B2, 0x6392ACB8, {4: record, 5: 1})
        check((m.data(ROW, 60), m.data(TIME, 28)), before, "saved image and timing")
    m.visit(0x6392A6C0, [(1, record)], 2)
    check(m.word(READY), 2, "row ready")
    row = m.data(ROW, 60)
    nominal = (3240 if primary else 3840, 2160) if split else (width, 1080)
    h = 920 if width == 1440 else nominal[1]
    pitch = (width+63) & ~63  # for these particular widths only
    check(geometry(row), (*nominal, pitch, h, 0, 0, width, h, 0, 0, width, h),
          "nominal, pitch and rectangles")
    check((m.word(record+0x38), row[0x2E], row[0x2F]),
          (m.word(p+0x164), (2, 0, 1, 6, 3, 4)[m.word(p+0x164)], 1), "Asp mapping and compression")
    return p, record


def packet(m, absent):
    """Use a private serialization buffer. Neither SDS acquisition nor DMM open is emulated."""
    m.run(0x6392ADD4, 0x6392B5E0, {0: PRIMARY})
    check(m.reg(5), 1, "selected REC")
    m.put(m.reg(13)+0x63C, 4096)
    m.run(0x6392B610, 0x6392B866, {**m.preserved(), 0: PACKET})
    check((m.data(PACKET, 4), m.word(PACKET+12), m.data(PACKET+64, 60)),
          (b"SSYC", 6, m.data(ROW, 60)), "six-entry REC packet")
    off = 0x20
    for kind, payload in ((0, 0x40), (1, 0xA0), (2, 0xE0), (6, 0x120), (4, 0x220), (5, 0x340)):
        check(m.words(PACKET+off, 4), (0x59525445, kind, 0, payload), "SSYC entry")
        off = m.word(PACKET+off+0x14)
    check((off, m.data(PACKET+0xE0, 28)), (0, m.data(TIME, 28)), "last link and timing")
    m.put(INFO, 0, 0, PACKET, 0, 4096)
    m.run(0x636309D8, regs={0: SLOT})
    m.run(0x63C163BE, regs={0: SLOT, 1: INFO})
    if absent:
        m.run(0x6367A3AC, regs={0: YC, 1: SLOT})
        m.visit(0x6363A5D0, [], 1)
        check(m.word(SLOT+0x3C), 0, "no image address")
    else:
        m.run(0x6367A3AC, 0x6363A5D0, {0: YC, 1: SLOT})
        check(m.word(m.reg(0)), 0x06D00005, "image open request")


def baseband(m, source, expected):
    """Run the SFMC image argument and IMOLA baseband windows independently."""
    m.put(INFO+0x100, 0, INFO+0x140)
    m.put(SP-0x70, b"\xA5"*32, fmt="32s")
    m.run(0x6367644C, 0x63673FCA, {0: VIDEO, 1: INFO+0x100, 2: 0, 3: source})
    check(m.reg(4), SP-0x70, "SFMC fields")
    check(m.words(SP-0x90, 2), (META, 20), "picture-info array")
    if expected == (1920, 1080, 1920):
        check(m.data(SP-0x70, 32), m.data(CTX+0x798, 32), "independent saved start fields")
    # Keep the HD open context and transfer only the guest's 32 image bytes
    # into a copy of the saved request. No transport or 4K start is inferred.
    m.put(INFO+0x400, *m.words(CTX+0x76C, 29))
    m.put(INFO+0x42C, *m.words(SP-0x70, 8))
    m.run(0x63D56170, regs={0: CTX, 1: INFO+0x400})
    m.run(0x639C7F3C, 0x639C803E, {0: CTX, 1: INFO+0x200})
    result = m.words(INFO+0x214, 3)
    check((result, m.byte(INFO+0x250)), (expected, 3), "IMOLA start")
    return result


def image_start(m, expected=(1920, 1080, 1920)):
    m.run(0x6367AE9E, 0x6367AED4, {4: YC})
    m.run(0x6369FD38, 0x6369FD4C, {4: TIMING})
    check((m.reg(0), m.data(SP+0x2C, 60)), (1, m.data(ROW, 60)), "timing getter")
    # Separate copy window. The constructor alone has no audio pin.
    m.run(0x6369FE08, 0x6369FE50)
    check(m.data(SP+0x10C, 60), m.data(ROW, 60), "timing argument +0x14")
    return baseband(m, SP+0x2C, expected)


def picture(m, p, *, bound=True, index=0):
    # Allocate preceding metadata records with the same stock allocator.
    for i in range(index):
        m.run(0x63686F88, regs={0: META, 1: INFO+0x500, 2: INFO+0x504})
        check((m.reg(0), m.words(INFO+0x500, 2)), (1, (i, META+i*0xB3C)), "reservation")
    selected = META+index*0xB3C
    # The image-open service is outside the experiment. Exercise the original
    # address setter separately on the saved first extent, or leave it unset.
    if bound:
        m.run(0x63C1672C, regs={0: SLOT, 1: p+0x24})
    m.run(0x6367AFFA, 0x63677428, {4: YC})
    address = m.word(p+0x24) if bound else 0
    check(m.words(SP+0x57C, 2), (selected, index), "allocated metadata pointer and index")
    check((m.data(selected+4, 60), m.data(selected+0x16C, 28)),
          (m.data(ROW, 60), m.data(TIME, 28)), "picture metadata")
    m.visit(0x6367B14A, [(int(bound),)], 1)
    if m.observed:
        # This packet ends at the original six entries. No later type-10 insertion.
        check([(r[0], r[4], r[5]) for r in m.visits[0x63C165B2]],
              [(0xFFFFFFF2, dst, SLOT) for dst in (YC+0xD4, selected+0x3D0)], "type 10 absent")
        check([(r[1]-PACKET, r[6]) for r in m.visits[0x63D86C6E][-6:]],
              [(off, PACKET) for off in (0x40, 0xA0, 0xE0, 0x340, 0x220, 0x120)], "metadata reads")
    m.visit(0x63C3A61C, [(VIDEO-8, index, address, 0x6D0)], 4)
    check((m.reg(4), m.reg(8)), (VIDEO, 1), "first-picture flag")
    message = m.reg(13)+0x130
    check(m.data(message, 48), m.data(m.reg(13)+0x44, 48), "staged message copy")
    check(m.words(message, 3), (0x1032103, 48, 0), "picture header")
    check((m.words(message+16, 3), m.byte(message+28), m.word(message+32)),
          ((0, 0, address), 0, index), "ordinal, image address, final byte and index")
    return message


def dispatch(m, source, wrong_instance=False):
    """Transfer the guest's complete message into an independent receive window."""
    m.put(MESSAGE, *m.words(source, 12))
    if wrong_instance:
        m.put(MESSAGE+8, 1)
    m.put(SP+0x44, 0x5700F9)
    head = m.word(LIST)
    check(m.words(head+0x28, 2), (head, head), "empty picture list")
    m.run(0x639E2D8A, 0x639E2DA6 if wrong_instance else 0x639CAA02, {4: DISPATCH})
    m.visit(0x639E2DA4, [(INSTANCE, MESSAGE, 0x5700F9, 0x639C7CED)], 4)
    if wrong_instance:
        check((m.word(COUNT), m.word(head+0x2C), m.states()), (0, head, (9, 7, 5)), "other instance")
        return
    check(m.words(m.reg(13)+0x14, 3), (0x63F4673C, 0x63EB5815, 0x63EB582F), "IMOLA transition")
    m.run(0x639CAA06, 0x639E2DA6, m.preserved())  # after diagnostic, no result supplied
    m.visit(0x639CC9E8, [(IMOLA, MESSAGE+8, 5, 6)], 4)
    item = m.word(head+0x2C)
    check((m.word(COUNT), m.states(), item, m.word(head+0x28), m.words(item+0x28, 2)),
          (1, (9, 7, 6), 0x641209D8, item, (head, head)), "one queued picture")
    check(m.data(item, 40), m.data(MESSAGE+8, 40), "complete linked payload")


def clock(m, delta, address, index):
    """Run the SYS_V consumer after the common service. Exclude both lock calls per clock read."""
    selected = META+index*0xB3C
    if index:
        check(m.words(META+0x174, 2), (0, 0), "unused first time words")
        m.tracked += (selected+0x174,)
    check((m.word(CLOCK), m.word(INSTANCE+8+0xEA54), m.words(selected+0x174, 2)),
          (436, 432, (437, 1)), "clock and timing words")
    if delta:
        m.put(CLOCK, 436+delta)
    start, regs = 0x639CE7DE, {4: INSTANCE+8}
    due = delta == 2
    for _ in range(4 if due else 1):
        m.run(start, 0x636D8A28, regs)
        m.run(0x636D8A2C, 0x636D8A4A, m.preserved())
        start, regs = 0x636D8A4E, m.preserved()
    # The last window has a different end from earlier visits to the clock helper.
    m.vm.ctl_flush_tb()
    m.run(start, 0x639BAA6C if due else 0x639CE7EE, regs)
    m.visit(0x639D1AAC, [(INSTANCE+8,)], 1)
    m.visit(0x63D4EDEC, [(DRIVER,)]*(1+int(due)), 1)
    m.visit(0x63D5B228, [(437, 1)]*(1+int(due)), 2)
    m.visit(0x63D5B238, [(436+delta, 432), (438, 432)] + [(438, 438)]*(2*int(due)), 2)
    if m.observed:
        reads = [(pc, a-selected) for pc, a, n, v in m.accesses
                 if selected+0x174 <= a < selected+0x17C and v is None]
        second = [(0x639D117E, 0x178), (0x639D1182, 0x174)]
        check(reads, [(0x639D108E, 0x178), (0x639D1092, 0x174)] + (second if due else []),
              "metadata time selection")
    check(m.words(DRIVER+0x4BBC, 2), (24, int(due)), "command capacity and use")
    m.visit(0x63D5690C, [(CTX, m.reg(1)-12, 0x641209D8)] if due else [], 3)
    if due:
        check((m.reg(0), m.reg(2)), (0xA1F0FA00, 64), "before OPA copy")
        check(m.words(m.reg(1), 4), (address, 0, 0, 0), "source slots")
        return address
    return None


def callback_pair(m, order):
    """Enter the post-send notification sites independently, without a send result."""
    first = (11 if order[0] == "v" else 10, 7, 5)
    prior = 0x63EB2925 if order[0] == "v" else 0x63EB291A
    for i, kind in enumerate(order):
        video = kind == "v"
        start, end = (0x63677576, 0x6367758A) if video else (0x63672710, 0x6367271A)
        repeated = i and kind == order[0]
        regs = {4: VIDEO, 8: 1} if video else {4: AUDIO}
        m.run(start, 0x6367E3E0 if repeated else 0x6367E4A8, regs)
        event = 0x63EB2B04 if video else 0x63EB2B17
        if repeated:
            check(m.words(m.reg(13)+0x14, 2), (event, prior), "NO_TRANS")
            check(m.states(), first, "duplicate before diagnostic")
            break
        current = 0x63EAE1B4 if i else prior
        check(m.words(m.reg(13)+0x14, 3), (event, prior if i else 0x63EB290E, current), "output transition")
        m.vm.ctl_flush_tb()
        m.run(0x6367E4AC, 0x6368FFEC if i else end, m.preserved())
        if not i:
            check(m.states(), first, "single notification")
            continue
        check(m.words(m.reg(13)+0x14, 3), (0x63EB3C5B, 0x63EB581F, 0x63EB582F), "SFMC transition")
        m.run(0x6368FFF0, 0x63694BCC, m.preserved())
        check(m.states(), (12, 8, 5), "separate from IMOLA")
    m.visit(0x63C3A726, [(ROOT+0x9740, 0x1A if k == "v" else 0x1B) for k in order], 2)
    advanced = order[0] != order[1]
    m.visit(0x63693B30, [(ROOT+0x40, 3)] if advanced else [], 2)
    m.visit(0x63C51CB4, [(NORMAL, 7, 8, 8)] if advanced else [], 4)
    return first, m.states()


def size_control(m, prep, width, primary=False, *, rate=2, aspect=0):
    split = width > 1920
    profile = UHD if split else NARROW if width == 1440 else HD
    param = new_task(prep, profile, width, primary, rate=rate, aspect=aspect)
    prepared = prep.data(param, 0xEA8)
    check_offer(prep, param, split, False)
    # Test the identical unbound parameter on an independent, already recording VM.
    p, record = movie_record(m, width, prepared, primary)
    packet(m, True)
    start = image_start(m, (1440, 920, 1472) if width == 1440 else
                        (width, 2160, (width+63) & ~63) if split else (1920, 1080, 1920))
    ids = []
    expected = {3840: [0, 19], 1920: [3], 1440: [10]}.get(width, [0xFFFFFFFF]*2)
    if aspect in (3, 5):
        expected = [None, None]
    # Independent APL queries from the same parameter, ending at the table lookup.
    cut = len(m.accesses)  # SFMC also uses this stack space.
    for side, value in enumerate(expected):
        section = side+1 if len(expected) == 2 else 0
        m.put(SP, 0, 0, 0, section)
        args = {0: p, 1: 1+(side << 31), 2: PRIMARY, 3: record}
        if value is None:
            m.run(0x6392C48C, 0x6392C3D0, args)
            check(tuple(m.reg(i) for i in range(3)), (0x63EF984D, 0x63F18D06, 0x117), "Asp diagnostic")
            m.visit(0x6375523C, [], 1)
            ids.append(None)
            continue
        m.run(0x6392C48C, 0x637552CE if value == 0xFFFFFFFF else 0x639481EC, args)
        if value != 0xFFFFFFFF:
            check(m.reg(0), 0, "table hit")
        else:
            check((m.reg(0), m.reg(1), m.reg(3), m.word(m.reg(13))),
                  (0x63EE8DD5, side, width, 2160), "table miss diagnostic")
        if m.observed:
            query = m.visits[0x6375523C][side]
            check((query[3], m.visits[0x637552BA][side][6]),
                  (section+1, value), "side and table ID")
        ids.append(m.word(SP-0x2B4))
    check(ids, expected, "APL output")
    m.visit(0x6392C3B4, [(aspect,)]*len(ids), 1)
    if m.observed:
        check([(pc, v) for pc, a, n, v in m.accesses[cut:] if a == SP-0x2B4 and v is not None],
              [(0x637552BA, value) for value in ids if value is not None], "APL stores")
    row = m.data(ROW, 60)
    return {"extents": geometry(row), "apl": ids, "start": start, "fields": sha256(row[0x14:0x38]),
                "aspect": row[0x2E], "other": sha256(row[:0x2E]+row[0x2F:]), "image": sha256(m.data(INFO+0x42C, 32))}


def sender_prefill(m):
    """Isolate which bytes survive from the sender's stack in the F11 example."""
    for fill in (0xA5, 0x5A):
        m.put(SP-0x58, bytes([fill])*40, fmt="40s")
        m.put(SP, 0, 0, 0, 0, 25, 0, 1)
        m.run(0x63C3A61C, 0x63677428, {0: VIDEO-8, 1: 1, 2: 0x2978D000, 3: 0x839})
        start = m.reg(13)+0x130
        check(m.data(start+12, 4)+m.data(start+29, 3), bytes([fill])*7, "sender prefill")
        check(m.data(start+16, 13), struct.pack("<QIB", 25, 0x2978D000, 0), "neighboring fields")


def trial(m, name):
    if name in ("av", "va", "aa", "vv"):
        return callback_pair(m, name)
    if name == "setter-prefix":
        return set_format(m, 4, 2, 0, 0, prefix=True)
    if name in ("rate-miss", "size-miss"):
        return set_format(m, 4, 0 if name == "rate-miss" else 2, 0, 1, reject=True)
    if name == "already-recording":
        set_format(m, 4, 2, 0, 0)
        settings_copy(m)
        m.visit(0x639281DE, [], 1)
        check((m.word(FRAME+0x24), m.byte(FRAME+0xA61), m.word(DETAIL+0x28), m.word(DETAIL+0x74)),
              (4, 0, 0, 0), "HD retained")
        return None
    if name == "early":
        prepare(m, 2, 0, 0, count=2)
        m.run(0x639286A0, 0x639289C0, m.preserved())
        check((m.word(DETAIL+0x28), m.word(DETAIL+0x74), m.word(0x64350EC4), m.word(MODE+0x24)),
              (4, 0, 0x63917085, 0x63913405), "pending rate")
        return None
    if name == "early-preview":
        prepare(m, 2, 0, 0, count=2)
        m.run(0x639286A0, 0x639233FC, m.preserved())
        m.run(0x639289C4, 0x63928D9A, {4: GOT, 5: m.word(GOT+0xA628), 10: FLAGS})
        refresh_pair(m, HD)
        check((m.word(DETAIL+0x28), m.word(DETAIL+0x74), m.word(MODE+0x24), m.word(FRAME+0xEC0),
               m.word(DETAIL+0x634)), (4, 0, 0x63917085, 1, 0x02AC0400), "old rectangle despite split")
        return None
    if name == "override":
        dest = new_task(m, UHD, 3840, override=True)
        return {"callback": m.word(MODE+0x24), "unit": m.word(dest+0x13C), "nominal": m.word(dest+0x168)}
    if name == "prefill":
        return sender_prefill(m)
    if name == "later-video":
        m.run(0x63677576, 0x6367758A, {4: VIDEO, 8: 0})
        m.visit(0x63C3A726, [], 2)
        check(m.states(), (9, 7, 5), "no repeated notification")
        return None
    if name == "sys-v":
        m.put(SP+0x44, 0xC2019F)
        m.run(0x639E2D8A, 0x635DD3A4, {4: DISPATCH})
        m.visit(0x639CE7D0, [(INSTANCE+8,)], 1)
        check((m.reg(0), m.reg(3)), (0x6805E6, 0), "unbound lock")
        return None
    p, _ = movie_record(m)
    packet(m, False)
    if name == "cold-audio":
        m.run(0x6367AE9E, 0x6367AED4, {4: YC})
        m.run(0x636A0DD8, 0x636A0DEC, {4: TIMING})
        m.visit(0x63C3CD3C, [(YC,)], 1)
        m.visit(0x63C3B808, [(YC+0x1830,)], 1)
        check(m.reg(0), 0, "fresh audio input")
        return None
    image_start(m)
    index = 2 if name == "metadata-2" else 0
    source = picture(m, p, bound=name != "unbound", index=index)
    if name == "wrong-instance":
        dispatch(m, source, wrong_instance=True)
        return None
    address = m.word(source+24)
    dispatch(m, source)
    if name == "no-capacity":
        m.put(DRIVER+0x4BC0, 24)
        m.run(0x639CE7DE, 0x639D0F8A, {4: INSTANCE+8})
        check(m.word(m.reg(13)+0x10), 0x63F48AA3, "no command available")
        m.visit(0x63D5690C, [], 3)
        return None
    if name == "one-field":
        m.put(CTX+0x700, 1)
        m.run(0x639CE7DE, 0x639CE7EE, {4: INSTANCE+8})
        m.visit(0x63D5690C, [], 3)
        m.visit(0x63D568C8, [], 4)
        m.visit(0x639D1040, [(1,)], 1)
        check(m.words(DRIVER+0x4BBC, 2), (24, 0), "one entry on paired path")
        return None
    return clock(m, {"saved": 0, "next": 1, "due": 2, "unbound": 2, "metadata-2": 2}[name],
                 address, index)


def match_picture(sender, msg, ordinal, total, first):
    """Check only the observed 36-byte prefix and the fields the sender assigned."""
    check(len(msg), 36, "dispatch prefix")
    index, address, handle, lr = sender
    check((index, lr), (ordinal % 2, 0x6367AD61 if ordinal else 0x6367B1A7), "YC sender")
    check(0 < handle < 0xFFFF, True, "YC handle")
    ring = range(0x27000000, 0x27000000+6*0x7E9000, 0x7E9000)
    check(first in ring, True, "initial image base")
    check(address, ring[(ring.index(first)+ordinal) % 6], "image base")
    check(struct.unpack("<3I4xQIB3xI", msg),
          (0x1032103, 48, 0, ordinal, address, ordinal == total-1, index), "picture dispatch")
    return any(msg[12:16]+msg[29:32])


def read_trace(root, pin):
    path = root / pin["trace"] / "trace.jsonl"
    if not path.is_file():
        raise Mismatch(f"Missing {path}. Restore the private trace named in {TRACES.name}.")
    check(path.stat().st_size <= 48 << 20, True, "trace size")
    data = path.read_bytes()
    check(sha256(data), pin["sha256"], "trace SHA-256")
    return decode_trace(data, pin)


def decode_trace(data, pin):
    """Relate both payload reads to each picture in a hash-pinned timing profile."""
    check(data.count(b"\n"), int(pin["lines"]), "complete trace")
    events, padding = [], []
    row = pending = reader = metadata = None
    payloads, packets = deque(maxlen=5), set()
    count, total = 0, int(pin["pictures"])
    keys = (b'"id":"send"', b'"id":"dispatch"', b'"id":"select"', b'"id":"arg10"', b'"id":"payload"')
    for line, raw in enumerate(io.BytesIO(data), 1):
        if not any(key in raw for key in keys):
            continue
        item = json.loads(raw)
        site = int(item["va"], 16)
        regs = {k: int(v, 16) for k, v in item["regs"].items()}
        check(regs["cpsr"] & 32, 32, "Thumb state")
        r0, r1, r2, r3 = (regs[f"r{i}"] for i in range(4))
        if item["id"] == "payload":
            check(site, 0x63D86C6E, "payload copy")
            payloads.append((regs["r6"], r1-regs["r6"], r0))
            continue
        if item["id"] == "arg10":
            # The argument copy follows either the YC parser or the per-picture reader.
            dst = regs["r4"]
            offsets = (0x40, 0xE0, 0x5A0) if dst == YC+0xD4 else (0x40, 0xA0, 0xE0, 0x340, 0x5A0)
            base = r1-0x5FC
            check([(p, off) for p, off, _ in payloads][-len(offsets):],
                  [(base, off) for off in offsets], "SSYC payload sources")
            check((site, r0, payloads[-1][2], metadata), (0x63C165B2, 0, regs["sp"], None), "type 10")
            if dst == YC+0xD4:
                reader = base, regs["r5"]
            else:
                check(reader, (base, regs["r5"]), "same packet and reader")
                metadata = regs["r6"]
                check(dst, metadata+0x3D0, "metadata destination")
                packets.add(base)
                reader = None
            continue
        if item["id"] == "send":
            check((site, r0, pending), (0x63C3A61C, VIDEO-8, None), "sender order")
            check(metadata, META+r1*0xB3C, "sender metadata index")
            check(row is not None and struct.unpack_from("<H", row, 8)[0] != r3, True, "timing handle reuse")
            metadata = None
            pending = r1, r2, r3, regs["lr"]
            continue
        ref, = item["deref"]
        buf = bytes.fromhex(ref["hex"])
        check(int(ref["addr"], 16), r1, "dereference")
        if item["id"] == "select":
            handler = 0x6369BFA1 if pin["setting"].startswith("24-") else 0x6369C555
            check((line, site, r1-regs["sp"], regs["lr"], r3, len(buf), buf[16]),
                  (int(pin["select"]), 0x63C5763C, 0x108, 0x6369FDEF, handler, 128, 1), "timing call")
            row = buf[20:80]
            check(sha256(row), pin["row_sha256"], "callback row")
            check(struct.unpack_from("<II", row), (1, 0x2D9), "present 4K row")
            check(geometry(row), (3840, 2160)*2+(0, 0, 3840, 2160)*2, "observed 4K rectangles")
            events.append("select")
        else:
            family, command, length = struct.unpack_from("<HHI", buf)
            if family != 0x2103 or command not in (0x100, 0x102, 0x103):
                continue
            check((site, r0, r1, r2, r3, len(buf)),
                  (0x639E2DA4, INSTANCE, MESSAGE, 0x5700F9, 0x639C7CED, 36), "IMOLA receiver")
            if command == 0x100:
                check(length, 0x90, "open size")
                check(struct.unpack_from("<HH", buf, 16), (3840, 2160), "open")
                events.append("open")
            elif command == 0x102:
                check(length, 0x7C, "start size")
                check(struct.unpack_from("<II", buf, 20), (META, 20), "metadata array")
                events.append("start")
            else:
                check(pending is not None and row is not None and count < total, True, "unexpected picture")
                if match_picture(pending, buf, count, total, int(pin["first_base"], 16)):
                    padding.append(line)
                count += 1
                pending = None
    check((events, count, pending, metadata), (["open", "start", "select"], total, None, None),
          "trace coverage")
    return row, padding, len(packets)


def verify(image_path, capture, traces=None):
    image, cuts = ensure_ready(image_path, capture)
    starts, results = {}, {}
    later_cut(image, cuts["gop/p4-hd/recB"])

    def paired(name, run, cut="gop/p4-hd/recA", source=None):
        pair = []
        for observed in (True, False):
            m = Movie(image, cuts[cut], observed, starts)
            if cut == "gop/p4-hd/recA":
                m.construct()
            if source:
                prep = Movie(image, cuts[source], observed, starts)
                result = run(m, prep)
                result["preparation"] = prep.digest()
            else:
                result = run(m)
            windows = len(m.windows) + (len(prep.windows) if source else 0)
            pair.append({"result": result, "windows": windows, "digest": m.digest()})
        check(pair[0], pair[1], name + " without observers")
        results[name] = pair[0]

    for cut in ("clockstudy/a4-ORIGINAL/recB", "clockstudy/a5-L1AUTO/recB"):
        paired(cut, ready_cut, cut)
        paired(cut+"-inverted", lambda m: ready_cut(m, invert=True), cut)
    for name in ("saved", "next", "due", "unbound", "metadata-2", "wrong-instance", "no-capacity", "one-field",
                 "va", "av", "aa", "vv", "prefill", "later-video", "sys-v", "cold-audio",
                 "setter-prefix", "rate-miss", "size-miss", "already-recording", "early", "override"):
        paired(name, partial(trial, name=name))
    paired("early-preview", lambda m: trial(m, "early-preview"), "gop/p4-hd/preview")
    for name, width in (("reselect", 1920), ("narrow", 1440), ("primary", 3840), ("rate3", 3840),
                        ("split3840", 3840), ("split3240", 3240), ("split3264", 3264)):
        rate = 3 if name == "rate3" else 2
        paired(name, partial(size_control, width=width, primary=name == "primary", rate=rate),
               source="gop/p4-hd/preview" if width > 1920 else "gop/p4-hd/recA")
    for key in ("rate3", "primary"):
        check(results[key]["result"]["image"], results["split3840"]["result"]["image"], "same image fields")
    for aspect in range(1, 6):
        key = f"asp{aspect}"
        paired(key, partial(size_control, width=3840, aspect=aspect), source="gop/p4-hd/preview")
        for field in ("other", "image"):
            check(results[key]["result"][field], results["split3840"]["result"][field], "Asp isolation")
    trace_results = None
    if traces is not None:
        trace_results = {}
        with TRACES.open(encoding="ascii", newline="") as stream:
            for pin in csv.DictReader(stream):
                row, padding, packet_count = read_trace(traces, pin)
                check(sha256(row[0x14:0x38]), results["split3840"]["result"]["fields"], "4K fields")

                def replay_row(m, current=row):
                    m.put(INFO+0x300, current, fmt="60s")
                    return baseband(m, INFO+0x300, (3840, 2160, 3840))

                paired(pin["trace"], replay_row)
                trace_results[pin["trace"]] = {"pictures": int(pin["pictures"]), "padding": padding,
                                                   "packet_bases": packet_count}
        check(len(trace_results), 14, "trace count")
    check(all(ORIL_BASE+4096 <= pc < CODE_END for pc in starts), True, "executed text")
    check(sha256(image_path.read_bytes()), IMAGE_SHA256, "post-run image")
    return {"image": IMAGE_SHA256, "cuts": CUTS, "unicorn": version("unicorn"),
                "trials": results, "sites": site_summary(starts), "traces": trace_results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image_path", type=Path, help="stock ILCE-6400 v2.00 av-cam.bin")
    parser.add_argument("capture", type=Path, help="private parent of gop/ and clockstudy/")
    parser.add_argument("traces", type=Path, nargs="?", help="optional parent of 4k24/ and field24/")
    print(json.dumps(verify(**vars(parser.parse_args())), sort_keys=True))


if __name__ == "__main__":
    main()
