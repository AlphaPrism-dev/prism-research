"""Reproduce the two ILCE-6400 exposure records upstream of the EC post reader.

Python extends the existing av-cam Unicorn workflow with bounded caller windows.
Run as python -m tools.research.avcam_ec_writers IMAGE RUN60.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import struct

import unicorn as uc
from unicorn import arm_const as arm

from tools.research._avcam_ec_state import (
    BASE, BSS, BSS_END, FIELDS, IMAGE_SHA256, OUTPUT_PAGES, PINS, TEXT_PAGES, ensure_ready, require,
)


GOT, CALLBACK = 0x645A21E4, 0x64565134
CONTROL, RECORD, CONFIG = 0x643F0F38, 0x643F07BC, 0x6442F728
METER = 0x643E89F4
OBJECT, SETTINGS = 0x643E7204, 0x64354FE4
TAG, LAST = 0x6449DF12, CONTROL + 0x7F8
FIRST, SECOND, MIRROR = RECORD + 0x178, 0x645909C8, CONTROL + 0xDA
QUERIES = (METER + 0x13E, METER + 0x142, METER + 0x144)
HISTORY = ((FIRST, 8), (SECOND, 8), (MIRROR, 32)) + tuple((a, 2) for a in QUERIES)
ROWS = RECORD + 0x1A0
TARGETS = tuple(RECORD + x for x in (0x204, 0x20C, 0x284, 0x28C))
TABLES = (0x6443F07C, 0x6443F86E, 0x6443F57A, 0x6443F772)
SP = 0x10010000
REGS = tuple(getattr(arm, f"UC_ARM_REG_R{i}") for i in range(13)) + (
    arm.UC_ARM_REG_SP, arm.UC_ARM_REG_LR, arm.UC_ARM_REG_PC,
)
# PC -> register numbers before the original instruction. Record both destination
# bases and the two words carrying the four halfwords of interest.
WATCH = {
    0x63B8CE9C: (7,), 0x63B8CF78: (3,),
    0x63DB8092: (0,), 0x63DB80D2: (4, 0), 0x63B63AC6: (4, 3), 0x63DB8316: (4, 0),
    0x63B63B7C: (4, 3), 0x63B63BA6: (4, 0), 0x63B63C2A: (4, 3), 0x63B63CC4: (4, 0),
    0x63BB3B80: (), 0x63B5A504: (), 0x63B5916C: (), 0x63DBDCEC: (),
    0x63B55C1E: (6,), 0x63B5D2D8: (4, 2), 0x63B54F4C: (0, 2, 3),
    0x63B5513E: (1, 3), 0x63B5A456: (4, 11),
    0x63B5B5CE: (14, 1, 3), 0x63B59220: (7, 1, 3),
}
# One perturbation per control. Each starts in a fresh guest.
CHANGES = {
    "first": (FIRST + 4, 0x15E8, 2), "second": (SECOND + 4, 0x15E8, 2),
    "mirror": (MIRROR + 4, 0x15E8, 2), "scene": (SETTINGS + 0x140, 0, 4),
    "predicate": (CONTROL + 0x488, 1, 4), "fourth": (CONTROL + 0x190, 1, 1),
    "keep": (CONTROL + 0x7A6, 1, 1), "one": (CONFIG + 0xCA, 0, 1),
    "neither": (CONTROL + 0x238, 1, 1),
}
# The query producer only runs on an update. A hold can reuse its outputs.
QUERY_CHANGES = {
    "primary": (METER + 0x134, 0x3EE8, 2), "edge": (METER + 0x134, 0x3CE9, 2),
    "offset": (METER + 0x58, 0x400, 2), "third_row": (METER + 0x132, 0x3EE8, 2),
}


def at(data, address, size):
    offset = address - BASE
    require(0 <= offset < offset + size <= len(data), f"Invalid ORIL range at {address:#x}")
    return data[offset:offset + size]


def queries(get):
    """Two subtractions and the signed offset with a 0x100 dead band on these paths."""
    first = (get(METER + 0x134, 2) - get(METER + 0x3A4, 2)) & 0xFFFF
    delta = (get(METER + 0x58, 2) ^ 0x8000) - 0x8000
    second = first
    if abs(delta) > 0x100:
        second = (get(METER + 0x38, 2) + delta - (0x100 if delta > 0 else -0x100)) & 0xFFFF
    third = (get(METER + 0x132, 2) - get(METER + 0x3A8, 2)) & 0xFFFF
    return first, second, third


def preview_point(q):
    """Only the measured transition of the two preview tables for entries 0 and 2."""
    require(0x3CE7 <= q <= 0x3EE9, "Outside the preview interval")
    return struct.pack("<4H", 0x1000, 0x1000, min(0x15E8, max(0x13E8, q - 0x2900)),
                       0x900 + int(q > 0x3EE8))


def predict(rec, change, update):
    """Independent 8 x 32 byte prediction for just the admitted numeric contexts."""
    require(change in CHANGES or change in QUERY_CHANGES or change in ("base", "unprimed", "cold"),
            f"Unknown EC case {change!r}")
    base, tail = (0x14E8, 0xA00) if rec else (0x13E8, 0x900)

    def word(code):
        return struct.pack("<4H", 0x1000, 0x1000, code, tail)

    seed = word({"scene": 0x13E8, "predicate": 0x15E8}.get(change, base))
    a = preview_point(QUERY_CHANGES[change][1]) if change in ("primary", "edge") else seed
    b = word({"fourth": 0x16E8 if rec else 0x16A5, "offset": 0x16E8}.get(change, 0x14E8))
    c = preview_point(QUERY_CHANGES[change][1]) if change == "third_row" else seed
    x = a if update else word(0x15E8 if change == "first" else base)
    y = c if update else word(0x15E8 if change == "second" else base)
    if change == "unprimed":
        x = y = struct.pack("<4H", *([0x1000] * 4))
    raw = a + b + c + a
    prior = x + b + y + a
    selected = prior if change == "keep" else x + y + y + a
    return raw + prior + selected * 2 + raw * 4


class Guest:
    def __init__(self, image, state, observe, update, *, wide=False):
        self.cpu = cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        cpu.mem_map(BASE, (len(image) + 4095) & ~4095, uc.UC_PROT_READ)
        cpu.mem_write(BASE, image)
        self.fill = b"\xA5" if observe else b"\x5A"
        rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
        rx = uc.UC_PROT_READ | uc.UC_PROT_EXEC
        self.initialized = set()
        self.writes = set()
        self.trace = []
        self.visits = defaultdict(list)
        self.exit_pc = None
        if wide:
            # Separate longer controls. BSS is data only. Clear the output and
            # both saved copies, query inputs and outputs, and generated tables.
            cpu.mem_protect(BASE, 0x810000, rx)
            cpu.mem_protect(BSS, BSS_END - BSS, rw)
            cpu.mem_write(BSS, at(state, BSS, BSS_END - BSS))
            for a, size in ((ROWS, 256), (0x643E089C, 0x330), (0x643F3D04, 0x330),
                            (METER + 0x38, 2), (METER + 0x12C, 2), (METER + 0x132, 4),
                            (QUERIES[0], 2), (QUERIES[1], 4)):
                cpu.mem_write(a, self.fill * size)
            for a in (*TABLES, 0x6443F676):
                cpu.mem_write(a, self.fill * 0xFC)
        else:
            for page in TEXT_PAGES:
                cpu.mem_protect(BASE + (page << 12), 4096, rx)
            cpu.mem_protect(BSS, BSS_END - BSS, uc.UC_PROT_NONE)
            for page in {a & ~4095 for a, _ in FIELDS} | set(OUTPUT_PAGES):
                if BSS <= page < BSS_END:
                    cpu.mem_protect(page, 4096, uc.UC_PROT_READ)
                    cpu.mem_write(page, self.fill * 4096)
            for a, size in FIELDS:
                self.seed(a, at(state, a, size))
        for page in OUTPUT_PAGES:
            cpu.mem_protect(page, 4096, rw)
        cpu.mem_map(SP - 8192, 12288, rw)
        cpu.mem_write(SP - 8192, self.fill * 12288)
        self.seed(0x6453964C, at(state, 0x6453964C, 4))
        require((self.get(GOT + 0x7688), self.get(CALLBACK), self.get(0x6453964C)) ==
                (RECORD, 0x64565150, 1), "Wrong GOT, callback or initialized setting")
        require((self.get(0x641F3B2C), self.get(0x642FDB9C)) ==
                (0x64350F04, 0x63E18438), "Wrong settings or numeric table pointer")
        if observe:
            cpu.hook_add(uc.UC_HOOK_CODE, self.instruction)
            if wide:
                def check_code(_cpu, pc, n, _):
                    require(at(image, pc, n) == at(state, pc, n), f"Code mismatch at {pc:#x}")
                cpu.hook_add(uc.UC_HOOK_BLOCK, check_code)
            # On changed tags Unicorn 2.1.4's memory instrumentation changes
            # conditional execution. Use instruction witnesses and a hook-free twin.
            if not update:
                cpu.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self.memory)

    def seed(self, a, data):
        self.cpu.mem_write(a, data)
        self.initialized.update(range(a, a + len(data)))

    def read(self, a, size):
        return bytes(self.cpu.mem_read(a, size))

    def get(self, a, size=4):
        return int.from_bytes(self.read(a, size), "little")

    def reg(self, i):
        return self.cpu.reg_read(REGS[i])

    def instruction(self, cpu, pc, size, _):
        if pc in WATCH:
            if pc in (0x63B5A504, 0x63B5916C):
                require(self.get(self.reg(13) + 4) == RECORD, f"Wrong stack argument at {pc:#x}")
            self.visits[pc].append(tuple(self.reg(i) for i in WATCH[pc]))

    def memory(self, cpu, kind, a, size, value, _):
        write = kind == uc.UC_MEM_WRITE
        if BSS <= a < BSS_END or a < BASE:
            if write:
                self.initialized.update(range(a, a + size))
            elif not self.initialized.issuperset(range(a, a + size)):
                raise ValueError(f"Uninitialized read at {a:#x} from {self.reg(15):#x}")
        if a < BASE:
            return
        if write:
            if a >= BSS_END:
                require(any(lo <= a < a + size <= lo + n for lo, n in
                            ((CALLBACK, 4), (0x64563B6C, 4), (0x645909AA, 8))),
                        f"Unexpected initialized-data store at {a:#x}")
            self.writes.update(range(a, a + size))
        if BSS <= a:
            self.trace.append((self.reg(15), a, size, write, value if write else self.get(a, size)))

    def window(self, start, end, regs=None, *, limit=40_000):
        # A previously translated return block can run past a new stop PC.
        if self.exit_pc != end:
            self.cpu.ctl_flush_tb()
            self.exit_pc = end
        if regs is not None:
            for i in range(15):
                initial = SP if i == 13 else 0xAB010000 + 0x100 * i
                self.cpu.reg_write(REGS[i], regs.get(i, initial))
        self.cpu.emu_start(start | 1, end, count=limit)
        require(self.reg(15) == end, f"Window {start:#x} ended at {self.reg(15):#x}")

    def setup(self, update, cold=False):
        mode = self.get(CONTROL, 2)
        require(mode in (0x302, 0x308), f"Unexpected EC context {mode:#x}")
        if mode == 0x308 and not cold:
            self.seed(CONTROL, (0x302).to_bytes(2, "little"))
            self.window(0x63B8CF08, 0x63B8CF0E, {5: CONTROL})
            self.seed(CONTROL, mode.to_bytes(2, "little"))
        tag = self.get(TAG, 1)
        require(tag == self.get(LAST, 1), "Expected an equal saved tag")
        if update:
            self.seed(LAST, bytes([(tag - 1) & 255]))
        self.window(0x63D3CFA0, 0x63D3D026, {0: SETTINGS, 1: OBJECT})
        self.window(0x63B8CE5C, 0x63B91502, {0: OBJECT, 1: 0x643E72D8})
        frame = self.reg(13)
        require((self.reg(4), self.reg(5), self.reg(8)) == (CONTROL, OBJECT, RECORD),
                "Unexpected EC reload arguments")
        # Save the real r4..r11 and caller SP before any independent setup windows.
        caller = {i: self.get(frame + 0xAC + 4 * (i - 4)) for i in range(4, 12)}
        caller[13] = frame + 0xD0
        self.window(0x63B92D88, 0x63B92DF2, {3: self.get(OBJECT), 4: CONTROL, 5: OBJECT, 6: GOT})
        self.window(0x63B95ABA, 0x63B95AC4, {4: CONTROL, 13: frame})
        require((self.get(LAST, 1), self.get(CONTROL + 11, 1)) == (tag, int(update)),
                "Wrong tag decision")
        return caller

    def execute(self, update, change, history):
        neutral = self.read(SECOND, 8)
        require(neutral == b"\x00\x10" * 4, "Unexpected updater history")
        if update:
            history = (neutral, neutral, neutral * 4)
        elif change == "unprimed":
            history = (neutral, neutral, neutral * 4) + history[3:]
        for (addr, size), data in zip(HISTORY[:3] if update else HISTORY, history, strict=True):
            require(len(data) == size, "Wrong history span")
            self.seed(addr, data)
        edit = CHANGES.get(change) or (QUERY_CHANGES.get(change) if update else None)
        if edit:
            addr, value, size = edit
            self.seed(addr, value.to_bytes(size, "little"))
        caller = self.setup(update, change == "cold")
        if update:
            # Keep the actual caller frame across independent query and writer windows.
            self.window(0x63B8CF08, 0x63BB3BF8, caller)
            self.window(0x63BB3C42, 0x63BB3C4E)
            saved = {i: self.reg(i) for i in (*range(4, 12), 13)}
            self.window(0x63BB3D14, 0x63B63962)
            require(tuple(self.reg(i) for i in range(4, 9)) ==
                    (METER, CONTROL, 0x64177A10, GOT, 0x643F05C0), "Wrong query arguments")
            source = queries(self.get)
            self.window(0x63B63B6A, 0x63B63CDC)
            require(tuple(self.get(a, 2) for a in QUERIES) == source, "Wrong generated queries")
            self.window(0x63BB3DB6, 0x63BB3E08, saved)
            self.window(0x63B95560, 0x63B9557E, {4: CONTROL, 6: GOT, 8: RECORD})
        else:
            self.window(0x63B8CF08, 0x63B8CF7C, caller)
        return tuple(self.read(a, n) for a, n in HISTORY)


def verify_trace(vm, expected, length, update, change):
    """Distinguish equality from actually writing each word, including its high half."""
    visits = vm.visits
    require(visits[0x63B8CE9C] == visits[0x63B8CF78] == [(RECORD,)], "Wrong EC record argument")
    if not update:
        require((0x63B8CE9A, GOT + 0x7688, 4, False, RECORD) in vm.trace, "Missing EC GOT load")
    obj, entry = (0x64565150, 0x63DBDCEC) if change == "cold" else (0x64565138, 0x63BB3B80)
    require(vm.get(CALLBACK) == obj and vm.get(obj + 12) == entry + 1 and len(visits[entry]) == 1,
            "Wrong callback")
    for end, worker, pc in ((128, 0x63B5A504, 0x63B5B5CE), (256, 0x63B5916C, 0x63B59220)):
        offset = end - 32
        args = [(ROWS + offset, *struct.unpack_from("<I4xI", expected, offset + 4))]
        require(visits[pc] == (args if length >= end else []) and
                len(visits[worker]) == int(length >= end), f"Wrong writer at {pc:#x}")
    if not update:
        touched = vm.writes.intersection(range(ROWS, ROWS + 256))
        require(touched == set(range(ROWS, ROWS + length)), "Wrong record write coverage")
    if not length:
        return
    codes = struct.unpack_from("<4xH6xH6xH6xH", expected)
    seeds = list(codes)
    if change in QUERY_CHANGES:
        seeds = [0x13E8, 0x14E8, 0x13E8, 0x13E8]
    require(visits[0x63B55C1E] == [(seeds[0],)], "Wrong primary numeric choice")
    order = (0, 3, 1, 2)
    require(visits[0x63B5D2D8] == [(TABLES[i], seeds[i]) for i in order], "Wrong table seeds")
    a, b, c = (vm.get(addr, 2) for addr in QUERIES)
    if update:
        for pc, value in zip((0x63B63B7C, 0x63B63BA6, 0x63B63C2A, 0x63B63CC4), (a, b, c, c)):
            require(visits[pc] == [(METER, value)], f"Wrong query store at {pc:#x}")
    inputs = (a, b, max(0x3500, c), a)
    require([call for call in visits[0x63B54F4C] if call[1] in TABLES] ==
            [(inputs[i], TABLES[i], ROWS + 8 * i) for i in order], "Wrong interpolation arguments")
    require([(a, v) for a, v in visits[0x63B5513E] if ROWS <= a < ROWS + 32] ==
            [(ROWS + i * 8, codes[i]) for i in order], "Wrong interpolator stores")
    require(visits[0x63B5A456] == ([(SECOND - 16, codes[0]), (SECOND, codes[2])] if update else []),
            "Wrong retained-value updates")
    if update:
        return
    # The actual data flow must include the same word at each hop in order.
    def chain(offset, *steps):
        value = struct.unpack_from("<I", expected, offset)[0]
        events = iter(vm.trace)
        for pc, addr, write in steps:
            require((pc, addr, 4, write, value) in events, f"Missing access {pc:#x} -> {addr:#x}")

    chain(0x64, (0x63B5AC96, FIRST + 4, False), (0x63B5AC9A, ROWS + 0x24, True),
          (0x63B5B4B2, ROWS + 0x44, True), (0x63B5B5CA, ROWS + 0x44, False),
          (0x63B5B5CE, TARGETS[0], True))
    if change != "keep":
        chain(0x6C, (0x63AB811C, SECOND + 4, False), (0x63AB8120, ROWS + 0x34, True),
              (0x63B5B4BA, ROWS + 0x54, True), (0x63B5B584, ROWS + 0x54, False),
              (0x63B5B588, ROWS + 0x4C, True), (0x63B5B5CA, ROWS + 0x4C, False),
              (0x63B5B5CE, TARGETS[1], True))
    else:
        require(not any(pc == 0x63B5B588 for pc, *_ in vm.trace), "Unexpected replacement")
    if length == 256:
        for i, pc in enumerate((0x63B55188, 0x63B55198)):
            j = 4 + 8 * i
            chain(j, (pc, ROWS + 0x80 + j, True), (0x63B591FA, ROWS + 0xA0 + j, True),
                  (0x63B5920E, ROWS + 0xC0 + j, True), (0x63B5921E, ROWS + 0xC0 + j, False),
                  (0x63B59220, TARGETS[i + 2], True))


def preview_sweep(vm):
    """After comparison, reuse the two guest-built tables and genuine caller links."""
    for i, end in ((0, 0x63B572BA), (2, 0x63B57AD2)):
        dst = ROWS + i * 8
        results = bytearray()
        for q in range(0x3CE7, 0x3EEA):
            vm.seed(dst, vm.fill * 8)
            vm.window(0x63B54F4C, end, {0: q, 1: CONTROL, 2: TABLES[i], 3: dst, 14: end | 1}, limit=1000)
            point = vm.read(dst, 8)
            require(point == preview_point(q), f"Table {TABLES[i]:#x} differs at {q:#x}")
            results.extend(point)
        yield sha256(results).hexdigest()


def replay(image, state, rec, change, update, history=None):
    """Repeat without observers, with different unused stack and BSS contents."""
    expected = predict(rec, change, update)
    length = {"neither": 0, "cold": 0, "one": 128}.get(change, 256)
    observed = Guest(image, state, True, update)
    result = observed.execute(update, change, history)
    verify_trace(observed, expected, length, update, change)
    quiet = Guest(image, state, False, update)
    require(quiet.execute(update, change, history) == result, "History depends on observers or padding")
    for vm in (observed, quiet):
        require(vm.read(ROWS, 256) == expected[:length] + vm.fill * (256 - length),
                f"Wrong 256-byte record set in {change}")
        require(vm.get(CONTROL + 0x2D8) == int(rec and change != "scene"), "Wrong scene normalization")
    row = {"halfwords": [f"{observed.get(t, 2):04x}" if t < ROWS + length else None for t in TARGETS],
           "queries": [f"{observed.get(a, 2):04x}" for a in QUERIES]}
    if not update:
        addresses = sorted(observed.writes)
        final = bytes(observed.get(a, 1) for a in addresses)
        require(bytes(quiet.get(a, 1) for a in addresses) == final, "Observer-dependent writes")
        if change == "base":
            require(len(addresses) == 2406 and final == bytes(state[a - BASE] for a in addresses),
                    "Saved state differs at a guest-written byte")
            row["matched_bytes"] = len(addresses)
            row["address_value_sha256"] = sha256(b"".join(
                struct.pack("<IB", a, value) for a, value in zip(addresses, final))).hexdigest()
    if change == "base":
        require(at(state, ROWS, 256) == expected and
                result == tuple(at(state, a, n) for a, n in HISTORY), "Wrong saved records or histories")
        row["records_sha256"] = sha256(expected).hexdigest()
        if update and not rec:
            digests = set(preview_sweep(observed)) | set(preview_sweep(quiet))
            require(len(digests) == 1, "Preview sweep disagreement")
            row["sweep_sha256"] = digests.pop()
    return row, result


def no_response(image, state, changed_preview=False):
    """Separate, unhooked tests of the first unset service. Never resume the fault."""
    vm = Guest(image, state, False, False, wide=True)
    if changed_preview:
        regs = vm.setup(True)
        start, slot, link = 0x63B8CF08, 0x635C63B8, 0x635DD847
    else:
        regs = {0: OBJECT, 1: 0x643E72D8}
        start, slot, link = 0x63B8CE5C, 0x635C6138, 0x635DCED3
    require(vm.get(slot) == 0, "Unexpected service pointer in updater")
    try:
        vm.window(start, 0x63B8CF7C, regs)
    except uc.UcError as exc:
        require((exc.errno, vm.reg(15), vm.reg(14)) == (uc.UC_ERR_FETCH_UNMAPPED, 0, link),
                f"Unexpected fault at {vm.reg(15):#x} with link {vm.reg(14):#x}")
        require(vm.read(ROWS, 256) == vm.fill * 256, "Record changed before the service fault")
        return {"unset_slot": hex(slot), "link": hex(link), "unmapped_fetch": 0}
    raise ValueError(f"Expected first fault from {slot:#x}")


def linked(image, state, rec):
    """Keep the original jobs from the five-slot lookup through both stores."""
    tag = at(state, TAG, 1)[0]
    slots = [METER + 0x158 + 40 * i for i in range(5)]
    selected, = [a for a in slots if at(state, a + 20, 1)[0] == tag]
    other = slots[(slots.index(selected) + 1) % 5]
    report = {"slot": hex(selected), "tag": tag}
    for label, probe in (("saved", None), ("selected", selected), ("neighbor", other)):
        for observe in (True, False):
            vm = Guest(image, state, observe, True, wide=True)
            vm.seed(FIRST, vm.read(SECOND, 8))
            vm.seed(MIRROR, vm.read(SECOND, 8) * 4)
            if probe is not None:
                vm.seed(probe + 4, (vm.get(probe + 4, 2) + 256).to_bytes(2, "little"))
            total = sum(struct.unpack("<4H", vm.read(selected, 8)))
            caller = vm.setup(True)
            if rec:
                vm.window(0x63B8CF08, 0x63BB3E08, caller, limit=80_000)
            else:
                vm.window(0x63B8CF08, 0x63BB3BF8, caller)
                vm.window(0x63BB3C42, 0x63BB3C4E)
                vm.window(0x63BB3D14, 0x63BB3E08, limit=80_000)
            got = tuple(vm.get(a, 2) for a in QUERIES)
            source = (0x3CE8 if rec else 0x3AE8, (0x3384 if rec else 0x3091) + 256 * (probe == selected),
                      total - 0x800)
            require(got == source and vm.read(ROWS, 256) == at(state, ROWS, 256),
                    f"Wrong linked records with {label} input")
            if observe:
                for pc, values in ((0x63DB8092, (selected,)), (0x63DB80D2, (METER, total)),
                                   (0x63B63AC6, (METER, source[2])), (0x63DB8316, (METER, source[0]))):
                    require(vm.visits[pc] == [values], f"Wrong upstream calculation at {pc:#x}")
                verify_trace(vm, predict(rec, "base", True), 256, True, "base")
        report[label] = [f"{v:04x}" for v in (total, *got)]
    return report


def verify(image_path: Path, run60: Path) -> dict:
    image, states = ensure_ready(image_path, run60)
    left, right = states["rec60a"], states["rec60b"]
    differing = {i for a, n in FIELDS for i in range(a, a + n) if left[i - BASE] != right[i - BASE]}
    require(differing == {TAG, LAST}, "Unexpected difference between the two REC inputs")
    report = {}
    for name, state in states.items():
        rec = name != "preview60"
        require(all(at(state, a, 0x330) == at(state, RECORD, 0x330) for a in (0x643E089C, 0x643F3D04)),
                f"Different saved EC copies in {name}")
        rows = {"first_fault": no_response(image, state)}
        if not rec:
            rows["changed_preview_fault"] = no_response(image, state, True)
        rows["linked"] = linked(image, state, rec)
        rows["update"], history = replay(image, state, rec, "base", True)
        rows["hold"], _ = replay(image, state, rec, "base", False, history)
        if name != "rec60b":
            cases = ["first", "second", "mirror", "fourth", "one", "neither", "unprimed"]
            cases += ["predicate", "scene", "cold"] if rec else ["keep"]
            for change in cases:
                rows[change], _ = replay(image, state, rec, change, False, history)
            if rec:
                for change in ("predicate", "scene"):
                    rows["update_" + change], _ = replay(image, state, rec, change, True)
            else:
                for change in ("edge", "offset", "third_row", "primary"):
                    rows["update_" + change], generated = replay(image, state, rec, change, True)
                    if change == "primary":
                        # Same held history, only the newly calculated queries differ.
                        rows["hold_primary"], _ = replay(image, state, rec, change, False,
                                                         history[:3] + generated[3:])
        report[name] = rows
    require(report["rec60a"]["hold"] == report["rec60b"]["hold"], "Different REC results")
    return {"image_sha256": IMAGE_SHA256, "capture_sha256": PINS,
            "halfword_addresses": list(map(hex, TARGETS)), "query_addresses": list(map(hex, QUERIES)),
            "observations": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("run60", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.image, args.run60)
    except (OSError, ValueError, uc.UcError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
