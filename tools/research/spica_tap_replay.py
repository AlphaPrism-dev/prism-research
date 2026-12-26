"""Follow the ILCE-6400 v2.00 movie tap record into the SPICA AIF registers.

Python harness glue joins the existing avcam_image and spica_indexer inputs
to Capstone and Unicorn. Run as a module with a local av-cam.bin. Each trial
uses bounded instruction windows over shared guest RAM. The MMIO pages are
passive storage. There are no service, file or callee-return stubs.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import hashlib
from importlib.metadata import version
from itertools import product
import json
from pathlib import Path
import platform
import struct

import capstone as cs
from capstone import arm
import unicorn as uc
from unicorn import arm_const as cpu

from project_paths import PROJECT_ROOT
from tools.research.avcam_image import ORIL_BASE, sha256
from tools.research.elf32_lite import thumb_bl_target
from tools.research.spica_indexer import IMAGE_SHA256, IMAGE_SIZE

DEFAULT_IMAGE = PROJECT_ROOT / (
    "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/"
    "0700_part_image/dev/nflasha3_unpacked/av-cam.bin"
)
CODE_END = 0x63DD6000
FRAME, COPY, SNAPSHOT = 0x64350F04, 0x6434CDA4, 0x64354FE4
PRIMARY, SECONDARY, PUBLISHED = 0x6434CA54, 0x6434C998, 0x6434CC3C
MANAGER, FACTORY = 0x6434C400, 0x64393A14
TABLE, FLAGS, TRACE = 0x6441F928, 0x643334E8, 0x6442EC68
GOT = 0x645A21E4
PARAM, TASK, ROW = 0x21001000, 0x21000000, 0x21003000
SP, RETURN = 0x21010000, 0x2FFF0000
REGISTERS = (*range(cpu.UC_ARM_REG_R0, cpu.UC_ARM_REG_R12 + 1),
             cpu.UC_ARM_REG_SP, cpu.UC_ARM_REG_LR, cpu.UC_ARM_REG_PC)
TAPS = (0x24100000, 88000, 0x24300000, 88000)
NEXT_TAPS = (0x25100000, 88000, 0x25300000, 88000)
FALLBACK = (0x27000000, 88000) * 2
EMPTY = (0,) * 4
DIAGNOSTICS = 0x64556594


class Mismatch(ValueError):
    """The input, execution boundary or observed contract differs."""


def check(actual, expected, what: str) -> None:
    if actual != expected:
        raise Mismatch(f"{what}: expected {expected!r}, got {actual!r}")


def ensure_ready(path: Path = DEFAULT_IMAGE) -> bytes:
    if not path.is_file():
        raise Mismatch(
            f"Missing ILCE-6400 v2.00 av-cam.bin at {path}. Supply the extracted file "
            "or run python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe"
        )
    check(path.stat().st_size, IMAGE_SIZE, "av-cam.bin size")
    image = path.read_bytes()
    check(sha256(image), IMAGE_SHA256, "av-cam.bin SHA-256")
    return image


@dataclass(frozen=True)
class Caller:
    entry: int
    end: int
    r4_def: int
    r5_def: int
    staged: int                  # after BL to 0x63d3df54
    dispatch: int
    rc_calls: tuple[int, int]    # before the independent SPICA call windows
    sites: tuple[int, int]
    buffers: tuple[int, int]     # two image operands in this caller's stack frame


CALLERS = (
    Caller(0x63913404, 0x63917060, 0x6391341C, 0x63913436, 0x63914426, 0x63915AEE,
           (0x63915C4A, 0x63915CA0), (0x63915C6E, 0x63915CC0), (0x4B0, 0x4BC)),
    Caller(0x63917084, 0x6391A4F0, 0x6391709A, 0x639170B4, 0x63918042, 0x63919206,
           (0x63919418, 0x6391948A), (0x63919434, 0x639194BA), (0x57C, 0x594)),
    Caller(0x6391AE64, 0x6391D7D4, 0x6391AE78, 0x6391AE92, 0x6391BCCA, 0x6391D18A,
           (0x6391D2EC, 0x6391D350), (0x6391D30C, 0x6391D36C), (0x2F4, 0x2E8)),
)
SPLIT = CALLERS[1]

# The initial BX tables contain odd displacements from ADR, unlike the
# subsequent TBB/TBH tables of unsigned halfword counts. Bounds are from CMP.
BX_TABLES = {0x639135D4: (0x639135D8, 5), 0x639171BE: (0x639171C0, 4),
             0x6391AF9E: (0x6391AFA0, 4)}
TABLE_COUNTS = {0x63913E5A: 4, 0x639146C2: 5, 0x63915AFC: 5, 0x63918210: 5,
                0x639192A0: 5, 0x6391BE54: 5, 0x6391D19C: 5}


def check_call_sites(image: bytes):
    """Cross-check the indexed candidates independently of Capstone alignment."""
    expected = {
        0x6392D794: [pc for caller in CALLERS for pc in caller.sites],
        0x63D3DF54: [caller.staged-4 for caller in CALLERS],
        0x63D3D7BE: [0x63926CA4, 0x639295CE],
        0x63D3D2BE: [0x63D3D7EC],
        0x63A19AC8: [0x6392D7DE],
        0x63A19E50: [0x63A19AF6],
        0x63A1B2D0: [0x63D70B42],
    }
    found = {target | 1: [] for target in expected}
    for pos in range(0, CODE_END - ORIL_BASE - 2, 2):
        if image[pos+1] & 0xF8 == 0xF0:
            target = thumb_bl_target(image, pos, ORIL_BASE)
            if target in found:
                found[target].append(ORIL_BASE + pos)
    for target, sites in expected.items():
        check(found[target | 1], sites, f"raw Thumb BL candidates for {target:#x}")


def reachable(edges, roots, omit=None):
    seen = set()
    todo = list(roots)
    while todo:
        pc = todo.pop()
        if pc not in seen and pc != omit:
            seen.add(pc)
            todo.extend(edges.get(pc, ()))
    return seen


def audit_caller(image: bytes, caller: Caller) -> dict:
    """Check intraprocedural provenance, assuming AAPCS-preserving callees."""
    md = cs.Cs(cs.CS_ARCH_ARM, cs.CS_MODE_THUMB)
    md.detail = True
    graph, parents = defaultdict(set), defaultdict(set)
    writes = defaultdict(set)
    pending = [caller.entry]
    seen, sites, conditional = set(), set(), set()
    while pending:
        pc = pending.pop()
        if pc in seen:
            continue
        if not caller.entry <= pc < caller.end or pc & 1:
            raise Mismatch(f"caller edge outside extent at {pc:#x}")
        seen.add(pc)
        offset = pc - ORIL_BASE
        ins = next(md.disasm(image[offset:offset+4], pc, count=1), None)
        if ins is None:
            raise Mismatch(f"undecoded instruction at {pc:#x}")
        if ins.id == arm.ARM_INS_IT:
            conditional.update(i.address for i in md.disasm(
                image[offset+2:offset+18], pc+2, count=len(ins.mnemonic)-1))
        modified = ins.regs_access()[1]
        for reg in modified:
            writes[reg].add(pc)
        targets = graph[pc]
        fallthrough = True
        if ins.id == arm.ARM_INS_B:
            targets.add(ins.operands[0].imm)
            fallthrough = ins.cc != arm.ARM_CC_AL
        elif ins.id in (arm.ARM_INS_CBZ, arm.ARM_INS_CBNZ):
            targets.add(ins.operands[-1].imm)
        elif ins.id in (arm.ARM_INS_BL, arm.ARM_INS_BLX):
            if ins.id == arm.ARM_INS_BL and ins.operands[0].imm == 0x6392D794:
                sites.add(pc)
        elif pc in BX_TABLES:
            check(ins.id, arm.ARM_INS_BX, "initial dispatch")
            table, count = BX_TABLES[pc]
            for i in range(count):
                delta, = struct.unpack_from("<I", image, table - ORIL_BASE + 4*i)
                targets.add((table + delta) & ~1)
            fallthrough = False
        elif ins.id in (arm.ARM_INS_TBB, arm.ARM_INS_TBH):
            width = 1 if ins.id == arm.ARM_INS_TBB else 2
            for i in range(TABLE_COUNTS[pc]):
                start = offset + 4 + width*i
                targets.add(pc + 4 + 2*int.from_bytes(image[start:start+width], "little"))
            fallthrough = False
        elif ins.id == arm.ARM_INS_BX or arm.ARM_REG_PC in modified:
            if ins.id != arm.ARM_INS_POP and not (ins.id == arm.ARM_INS_BX and ins.op_str == "lr"):
                raise Mismatch(f"unresolved control transfer at {pc:#x}")
            fallthrough = False
        if fallthrough or pc in conditional:
            targets.add(pc + ins.size)
        for target in targets:
            parents[target].add(pc)
            pending.append(target)
    check(tuple(sorted(sites)), caller.sites, "Sequence_Movie calls")
    paths = reachable(parents, sites)
    for reg, definition in ((arm.ARM_REG_R4, caller.r4_def), (arm.ARM_REG_R5, caller.r5_def)):
        check(writes[reg] & paths, {definition}, f"definitions of {md.reg_name(reg)}")
    for required in (caller.r4_def, caller.r5_def, caller.staged-4):
        check(reachable(graph, [caller.entry], required) & sites, set(), f"bypass of {required:#x}")
    return {"entry": hex(caller.entry), "reachable": len(seen), "on_paths": len(paths),
            "calls": list(map(hex, caller.sites))}


@dataclass(frozen=True)
class Case:
    caller: Caller = SPLIT
    job: int = 4
    unit: int = 0
    route: str = "copy"
    refresh: bool = False
    right: bool = False
    ratio: tuple[int, int] = (97, 64)
    threshold: int = 96
    control: str = "normal"
    record: tuple[int, int, int, int] | None = None

    @property
    def source(self):
        return (COPY if self.route == "copy" else FRAME) + 0xF40

    @property
    def core(self):
        return 0xF3810000 + self.unit * 0x100000

    @property
    def slot(self):
        return FACTORY + 0xB4 * self.unit

    @property
    def pair(self):
        return int(not self.refresh and self.zoom > self.threshold)

    @property
    def zoom(self):
        n, d = self.ratio
        return (((n << 6) & 0xFFFFFFFF) // d) & 0xFFFF

    @property
    def site(self):
        return self.caller.sites[self.job-4]


def cases():
    for caller, job, unit, route, refresh in product(
            CALLERS, (4, 5), (0, 1), ("primary", "alias", "copy"), (False, True)):
        case = Case(caller, job, unit, route, refresh)
        yield case
        if caller == SPLIT:
            yield replace(case, right=True)
    for ratio in ((95, 64), (96, 64), (193, 128), (3, 2), (64, 64), (128, 64)):
        yield Case(ratio=ratio)
    for threshold in (95, 97):
        yield Case(threshold=threshold)
    for control in ("loading", "empty", "alternate_gate", "disabled", "factory_busy",
                    "stale_handle", "aif_busy", "default_log", "publish", "bit8_clear",
                    "alternate_names"):
        yield Case(control=control)
    for route in ("primary", "copy", "alias"):
        yield Case(route=route, control="decoys")
        for refresh in (False, True):
            yield Case(route=route, control="next_buffers", refresh=refresh)
    for word in range(4):
        for value in (0, (0x25100000, 88008, 0x25300000, 88016)[word]):
            record = (*TAPS[:word], value, *TAPS[word+1:])
            for refresh in (False, True):
                yield Case(record=record, refresh=refresh, control=f"word{word}")
    for word in (2, 3):
        for control in ("align8", "align2"):
            record = list(TAPS)
            record[word] += 4
            yield Case(record=tuple(record), control=control)
    for unit, job in product((0, 1), (4, 5)):
        case = Case(unit=unit, job=job, refresh=job == 4, right=job == 5, control="image_busy")
        yield case
        record = list(TAPS)
        record[case.pair*2+1] += 4
        yield replace(case, record=tuple(record))


def polynomial(x: int, y: int) -> tuple[int, ...]:
    """The nine expected register words for one 12-bit coordinate pair."""
    def mul(a, b):
        return ((a*b) >> 11) & 0xFFF
    xx, yy = mul(x, x), mul(y, y)
    return x, xx, mul(x, xx), mul(y, xx), mul(x, y), mul(x, yy), y, yy, mul(y, yy)


def expected_config(case: Case):
    # Two-point x interpolation. The y rows below are sampled halfway
    # between their second and third knots.
    low, high = (case.threshold, 128) if case.pair else (64, case.threshold)
    span = high - low
    x = max(0, min(2048, ((case.zoom-low)*2048 + span//2)//span))
    return (3, *polynomial(x, 550), *polynomial(x, 375))


# Each row starts after a separate event-service call. Six prefixes copy
# the published 0xbc-byte vector. One only stores its address.
PUBLISHERS = (
    (0x639295EE, 0x63B8C8A2, 0x643E7204),
    (0x6392961E, 0x637B4C16, 0x641F3640),
    (0x63929652, 0x63BCC0A2, 0x64407684),
    (0x63929686, 0x63ACE5B4, 0x643B4B0C),
    (0x639296BA, 0x639A2B80, 0x64363114),
    (0x639296EE, 0x63BF9682, 0x6441022C),
    (0x63929724, 0x63BE41B8, 0x64409D24),
)
# All other image pages stay read-only. In particular the service table,
# Thumb and ARM code, literals, GOT and AIF table cannot be written.
DATA = (
    (0x6434C000, 0xE000), (0x64368000, 0x1000), (0x6436A000, 0x1000),
    (0x6438D000, 0x1000), (0x64393000, 0x1000), (0x643AA000, 0x1000),
    (0x64493000, 0x1000), (0x64495000, 0x1000), (0x64556000, 0x1000),
    (0x6455E000, 0x1000),
)
WATCH = {
    0x6391FF12, 0x63D3CB1E, 0x63D3D5DA, 0x6392D794, 0x63A19E50,
    0x6398E880, 0x63D709C4, 0x63C01D7C, 0x63A1B2F2, 0x639B1198,
    0x63A1B2FE, 0x6392D84C, 0x63A1BE30, 0x6392D7E2, 0x6392D7DE,
    0x6398E8A8, 0x63A1B3BA, 0x63A1B356, 0x63D70B84,
}


class Machine:
    """One bounded run. Only the observed profile installs read-only hooks."""

    watched_pcs = WATCH

    def __init__(self, image: bytes, case: Case, observed: bool, starts=None):
        self.observed = observed
        self.windows = []
        self.starts = starts if starts is not None else {}
        self.visits = defaultdict(list)
        self.accesses = []
        self.control = case.slot + 0xC
        self.core = case.core
        self.tracked = (FRAME+0xF40, COPY+0xF40, SNAPSHOT+0xF40, self.control+0x98)
        self.vm = vm = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        vm.ctl_set_cpu_model(cpu.UC_CPU_ARM_CORTEX_A9)
        vm.reg_write(cpu.UC_ARM_REG_C1_C0_2, 0xF00000)
        vm.reg_write(cpu.UC_ARM_REG_FPEXC, 1 << 30)
        vm.mem_map(ORIL_BASE, (len(image)+4095) & ~4095, uc.UC_PROT_READ)
        vm.mem_write(ORIL_BASE, image)
        vm.mem_protect(ORIL_BASE, CODE_END - ORIL_BASE, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        data = list(DATA)
        if case.control == "publish":
            data.extend((dst & ~4095, 4096) for _, _, dst in PUBLISHERS)
        rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
        for address, size in data:
            vm.mem_protect(address, size, rw)
        scratch = [(TASK, 0x6000), (SP-0x2000, 0x3000), (0xF3400000, 4096),
                   (0xF3402000, 4096), (self.core, 0x2000)]
        if case.control == "image_busy":
            scratch.append((self.core+0x7000, 4096))
        for address, size in scratch:
            vm.mem_map(address, size, rw)
        self.scratch = scratch
        self.ram = data + scratch
        if observed:
            vm.hook_add(uc.UC_HOOK_CODE, self._visit)
            vm.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self._access)

    def reg(self, index):
        return self.vm.reg_read(REGISTERS[index])

    def _visit(self, vm, pc, size, data):
        if pc not in self.starts:
            thumb = vm.reg_read(cpu.UC_ARM_REG_CPSR) & 0x20
            self.starts[pc] = ("thumb" if thumb else "arm", size)
        if pc in self.watched_pcs:
            self.visits[pc].append(tuple(self.reg(i) for i in (*range(7), 14)))

    def _access(self, vm, op, address, size, value, data):
        if address >= 0xF0000000 or any(address < a+16 and address+size > a for a in self.tracked):
            self.accesses.append((self.reg(15), address, size, value if op == uc.UC_MEM_WRITE else None))

    def put(self, address, *values, fmt=None):
        data = struct.pack("<" + (fmt or "I"*len(values)), *values)
        # Host writes through Unicorn's API bypass guest page permissions.
        # Allow fixtures only in guest RAM, the logging level and passive MMIO.
        if not (0x64046000 <= address and address+len(data) <= 0x644C6000
                or address == DIAGNOSTICS and len(data) == 4
                or any(a <= address and address+len(data) <= a+n for a, n in self.scratch)):
            raise Mismatch(f"fixture outside mutable data at {address:#x}")
        self.vm.mem_write(address, data)

    def words(self, address, count=1):
        return struct.unpack("<" + "I"*count, self.vm.mem_read(address, 4*count))

    def word(self, address):
        return self.words(address)[0]

    def run(self, start: int, stop: int = RETURN, regs=None, *, limit=40000):
        # Treat every window as a fresh entry. Poison unspecified GPRs,
        # including volatile registers at each gap in the sequence.
        initial = {13: SP, 14: RETURN | 1, **(regs or {})}
        for i in range(15):
            self.vm.reg_write(REGISTERS[i], initial.get(i, 0xD0000000 + (i << 16)))
        if limit <= 0:
            raise Mismatch("instruction limit must be positive")
        try:
            self.vm.emu_start(start | 1, stop, count=limit)
        except uc.UcError as exc:
            raise Mismatch(f"window {start:#x} faulted at {self.reg(15):#x}: {exc}") from exc
        check(hex(self.reg(15)), hex(stop), f"window {start:#x} stop")
        if stop == RETURN:
            check(self.reg(13), initial[13], f"window {start:#x} stack")
        self.windows.append((start, *map(self.vm.reg_read, REGISTERS),
                             self.vm.reg_read(cpu.UC_ARM_REG_CPSR)))

    def digest(self):
        state = hashlib.sha256(json.dumps(self.windows).encode())
        for address, size in self.ram:
            state.update(self.vm.mem_read(address, size))
        return state.hexdigest()

    def preserved(self):
        """Only AAPCS-preserved live-ins for a separate, bounded window."""
        return {i: self.reg(i) for i in (*range(4, 12), 13)}


def initialize(m: Machine, case: Case):
    # Frame-vector initializer, with an auxiliary object at index zero.
    m.put(0x644073C0, TASK+0x4000)
    m.run(0x639220A0, 0x6392237E, {0: PARAM, 1: 1, 2: 0x5C})
    check(m.words(PRIMARY, 3), (FRAME, FRAME+0x948, FRAME+0x994), "primary vector")
    if case.control == "publish":
        m.run(0x63927134, 0x635DCF5C, {0: m.word(FRAME+0x948)})
        check((m.reg(0), m.reg(3)), (0x14, 0), "VD_Pre event service boundary")
    # Constructors set their own guards. Stop before destructor registration.
    m.run(0x63920DF8, 0x63920E22)
    m.run(0x63A1B750, 0x63A1B77A)
    m.run(0x63D7095E, regs={0: FACTORY})
    check(m.word(case.slot+0x78), 0xF3817000 + case.unit*0x100000, "unit auxiliary window")
    check(m.word(DIAGNOSTICS), 3, "initial diagnostic level")
    m.put(DIAGNOSTICS, 0)  # runtime filter fixture for the pre-IRQ window
    # Resource-table cases 16/17 build the open parameters. Allocation and
    # IRQ installation are separate boundaries, never redirected or answered.
    m.run(0x638F4240, 0x638F492C, {6: 0x10+case.unit, 7: 0x6433DBD0})
    check(m.words(m.reg(0), 7), (0, 3, 1, 1, 1, 1, 1), "open parameters")
    m.run(0x63A1A014, 0x63A1BAF6, {0: m.control, 1: m.reg(0)})
    check(m.word(m.control+0x68), case.core, "unit register base")
    check(m.word(m.control+0x4C), 0x34+3*case.unit, "tap channel")
    check(m.word(0x63E2374C + (0x34+3*case.unit)*12 + 4), case.core+0x1300, "AIF table")


def stage_frame(m: Machine, case: Case):
    sub = FRAME+0x994
    # VD_Pre sync-setting windows. The first latches a previous 1. In
    # the second, the file selector changes to 4 even if the latch holds.
    m.put(sub+0x684, 0x40, fmt="B")
    m.put(FRAME+0x948+0x38, 101)
    m.put(sub+0x1C, 101)
    m.put(FRAME+0x948+0x34, 19, fmt="B")
    m.put(sub+0x18, 19, fmt="B")
    for mode, refresh in ((1, 1), (4, int(case.refresh))):
        m.put(FRAME+0x24, mode)
        m.put(FRAME+0x948+0x44, refresh)
        m.run(0x63927DEE, 0x639282FE, {4: GOT, 10: FLAGS})
        check(m.word(sub+0x28), mode, "file selector")
        check(m.word(sub+0x74), mode if refresh else 1, "latched selector")
    m.put(sub+0xB0, int(case.route == "primary"))
    m.put(sub+0x5CC, case.job)
    m.put(sub+0x634, 3840, 2160, fmt="HH")
    m.put(sub+0x686, 10 << 2, fmt="B")
    m.put(sub+0x688, 0x80, fmt="H")
    m.put(TRACE+0x2D, 1, fmt="B")
    m.put(sub+0xD0, 1)
    if case.control == "bit8_clear":
        m.put(TABLE+2, 1, fmt="B")
        m.put(sub+0x6D2, 1, fmt="B")
    m.put(FRAME+0xC, 0x708)
    m.put(FRAME+0x948, 8)
    m.put(0x6434CB64, 5 if case.control == "alternate_gate" else 0)
    m.put(0x64350EB4, 0 if case.control in ("empty", "alternate_gate") else 4)
    m.put(FLAGS+0xED, int(case.control == "disabled"), fmt="B")


def produce(m: Machine, case: Case):
    # Warm-cache fixture. The native constructor linked the four entries
    # and paired their backing objects. No tap file was read.
    active = case.control not in ("empty", "disabled")
    paths = []
    for i, (step, plane) in enumerate(product((1, 2), "yc")):
        entry = MANAGER + 0x88 + 0xF8*i
        owner = MANAGER + 0x18 + 0x38*(i//2)
        check(m.word(MANAGER+4+4*i), entry, "manager entry")
        check(m.word(entry+0xDC), owner, "paired owner")
        path = f"/usr/sabin/spica_musashi_mov_4k_{plane}_tap_step{step}.bin".encode() + b"\0"
        paths.append(path)
        if active:
            m.put(owner+0xC, TAPS[2*(i//2)])
            m.put(owner+0x2C, 2, fmt="H")
            m.put(entry+4, entry+0x10, 48000*(i%2), (48000, 40000)[i%2])
            m.put(entry+0x10, path, fmt=f"{len(path)}s")
            m.put(entry+0xE0, owner+4)
    if case.control == "loading":
        m.put(MANAGER+0x16, 1, fmt="H")
    m.run(0x639294B2, 0x639295DA, {5: TRACE, 6: FLAGS})
    if active:
        for i, path in enumerate(paths):
            slot = SP + 0xCC + 0xC8*(i//2) + 0x60*(i%2)
            check(bytes(m.vm.mem_read(slot, len(path))), path, "native tap path")
        for offset in (0x18C, 0x254):
            check(m.words(SP+offset, 2), (48000, 40000), "native tap sizes")
    record = TAPS if active and case.control != "loading" else EMPTY
    check(m.words(FRAME+0xF40, 4), record, "VD_Pre record")
    check(m.words(SNAPSHOT+0xF40, 4), record, "VD_Pre snapshot")
    check(m.word(PUBLISHED+8), SNAPSHOT+0x994, "published subobject")
    if m.observed:
        check(len(m.visits[0x6398E8A8]), int(active), "loader gate")
        check([r[0] for r in m.visits[0x6391FF12]], [] if case.control == "loading" else [0]*4,
              "per-slot action codes")
        check(len(m.visits[0x63D3CB1E]), 0 if case.control == "loading" else 4, "enumerations")
    if case.control == "publish":
        for start, stop, dst in PUBLISHERS:
            m.run(start, stop, {7: PUBLISHED})
            if dst == 0x64407684:
                check(m.word(dst), PUBLISHED, "retained vector pointer")
            else:
                check(m.words(dst, 47), m.words(PUBLISHED, 47), "published pointer vector")
    if case.route != "primary":
        index = 2 if case.route == "copy" else 1
        m.put(FRAME+0x3269, index, fmt="B")
        m.put(FRAME+0x3270, 0, fmt="B")
        m.run(0x63926104, 0x635DCF5C, {0: 0x800+index})
        check((m.reg(4), m.reg(3)), (index, 0), "HS entry and unresolved service")
        m.run(0x63926ADA, 0x63926CB2 if index == 2 else 0x63926F16, {4: index})
        check(m.word(SECONDARY+8)+0x5AC, case.source, "HS vector")
        if index == 2:
            check(m.words(COPY+0xF40, 4), record, "HS copy")
    if case.control == "decoys":
        for i, frame in enumerate((FRAME, COPY, SNAPSHOT)):
            if frame+0xF40 != case.source:
                m.put(frame+0xF40, 0x28000000+i*0x100000, 8000, 0x29000000+i*0x100000, 16000)
    if case.control == "next_buffers":
        # Change only the two backing objects. A second native VD_Pre
        # window updates FRAME and SNAPSHOT without recopying the HS frame.
        m.put(MANAGER+0x24, NEXT_TAPS[0])
        m.put(MANAGER+0x5C, NEXT_TAPS[2])
        m.run(0x639294B2, 0x639295DA, {5: TRACE, 6: FLAGS})
        for frame in (FRAME, SNAPSHOT):
            check(m.words(frame+0xF40, 4), NEXT_TAPS, "second native store and copy")
        if case.route != "copy":
            record = NEXT_TAPS
    if case.record is not None:
        m.put(case.source, *case.record)  # independent field perturbation
        return case.record
    check(m.words(case.source, 4), record, "record at selected address")
    return record


def compare_selectors(m: Machine, case: Case):
    """Run the distinct dual-recording TapStep prefix on the same numeric inputs."""
    m.put(TASK+0x768, *case.ratio)
    m.put(0x6441DC48+0x11C, case.threshold, fmt="B")
    m.run(0x63992540, 0x639925BE, {0: TASK, 1: ROW})
    step = m.word(ROW) & 255
    n, d = case.ratio
    # All tested operands are small with exactly representable binary ratios.
    check(step, 1 if n*64 < case.threshold*d else 2, "diagnostic TapStep")
    if case.control == "alternate_names":
        for interlace in (0, 1):
            m.put(TASK+0x500, interlace, 1)
            m.put(TABLE+2, interlace, fmt="B")
            m.run(0x63D46830, regs={0: TASK+0x500, 1: TASK+0x600})
            for i, (number, plane) in enumerate(product((1, 2), "yc")):
                prefix = "mov_interlace" if interlace and number == 1 else "mov"
                name = f"/usr/sabin/spica_musashi_{prefix}_{plane}_tap_step{number}.bin".encode()
                slot = TASK+0x600 + (i//2)*0xC8 + (i%2)*0x60
                check(bytes(m.vm.mem_read(slot, len(name)+1)), name+b"\0", "alternate tap path")
    return step


def stage_movie(m: Machine, case: Case):
    # ImageParam_Sync chooses row 1 (stride 0x2c). Row 0 has a different ratio.
    m.put(0x6434BA0C+0x60, ROW-0x2C)
    m.put(0x6434BA0C+0x68, 1)
    m.put(ROW-0x2C+0x1C, 1, 1)
    m.put(ROW+0x1C, *case.ratio)
    m.put(ROW+0x16, 125, fmt="H")
    m.run(0x638F79FC, regs={0: PARAM})
    check(m.word(PARAM+0xE94) & 255, int(case.route != "primary"), "vector selector")
    check(m.word(PARAM+0xE58), case.job, "sequence type")
    check(m.word(PARAM+0x14E), 3840 | (2160 << 16), "frame geometry")
    check(m.words(PARAM+0xD04, 2), case.ratio, "parameter ratio")

    # Fixture for an already allocated handle. The stock generation helper
    # supplies its value. No claim about the lock or the allocator returning.
    m.run(0x63D70992, regs={0: FACTORY, 1: case.unit})
    handle = m.word(case.slot+4)
    check(handle, (case.unit << 28) + 1, "handle generation")
    m.put(case.slot+8, 2 if case.control == "factory_busy" else 1)
    m.put(PARAM+0xE08+4*case.right, handle + int(case.control == "stale_handle"))
    m.put(PARAM+0x24, FALLBACK[0])
    m.put(TASK, PARAM)
    m.put(TASK+0x23, 2, fmt="B")
    m.put(TABLE, case.threshold, fmt="B")
    for offset, row in ((6, (10, 100, 150, 260)), (0x86, (10, 100, 150, 260)),
                        (0x3A6, (100, 300, 800, 1024)), (0x426, (200, 350, 400, 4095))):
        m.put(TABLE+offset, *row, fmt="4H")

    caller = case.caller
    m.run(caller.entry, caller.staged, {0: TASK})
    vector = PRIMARY if case.route == "primary" else SECONDARY
    check((m.reg(4), m.reg(5)), (PARAM, vector), "caller parameter and vector")
    check(m.words(MANAGER+0x468, 2), case.ratio, "SpcMgr ratio")
    check(m.word(MANAGER+0x470) & 0xFFFF, 125, "SpcMgr interpolation key")

    # Independent late dispatch window. The intervening job setup, frames
    # and RC service are outside the claim. Supply distinct image operands.
    sp = m.reg(13)
    for offset, address in zip(caller.buffers, (0x25400000, 0x25200000), strict=True):
        m.put(sp+offset, address)
        if caller == SPLIT:
            m.put(sp+offset+4, address+0x100000)
    live = {4: m.reg(4), 5: m.reg(5), 10: m.word(vector+4), 11: m.word(vector+4), 13: sp}
    rc = caller.rc_calls[case.job-4]
    if case.right:
        m.run(caller.dispatch, 0x63919270, live)
        # Separate loop-latch fixture. The first job was never completed.
        m.run(0x63919514, rc, m.preserved())
    else:
        m.run(caller.dispatch, rc, live)
    if caller == SPLIT:
        check((m.reg(6), m.reg(7)), (PARAM+0xD64+4*case.right, 1984), "stripe handle and width")
    check((m.reg(4), m.reg(5)), (PARAM, vector), "pre-RC live-ins")
    return rc+4, m.preserved()


def descriptor_events(case: Case, producer, record):
    """Expected word-level traffic in all three frame records, in order."""
    def transfer(pc, frame, values=(None,)*4):
        for i, value in enumerate(values):
            yield pc, frame+0xF40+4*i, 4, value

    def snapshot(values):
        yield from transfer(0x639295A0, FRAME, values)
        yield from transfer(0x63D3D5DA, FRAME)
        yield from transfer(0x63D3D5DC, SNAPSHOT, values)

    yield from snapshot(producer)
    if case.route == "copy":
        yield from transfer(0x63D3D5DA, FRAME)
        yield from transfer(0x63D3D5DC, COPY, producer)
    if case.control == "next_buffers":
        yield from snapshot(NEXT_TAPS)
    yield 0x6392D7B2, case.source, 4, None
    if record[0]:
        for i, pc in enumerate((0x6392D7BC, 0x6392D7C2, 0x6392D7C6), 1):
            yield pc, case.source+4*i, 4, None


def aif_result(address: int, length: int, alignment_word: int, control_word: int) -> int:
    """Predict only the alignment and busy gates of the tap submission."""
    mask = 1 if alignment_word & 0x4000 else 7
    if (address | length) & mask:
        return -8
    return -3 if control_word & 1 else 0


def check_channel(writes, address: int, length: int, rejected: bool):
    """Keep control, extent and start distinct from the trailing setup words."""
    if rejected:
        check(writes, [], "rejected tap writes")
        return
    check(writes[:4], [(0x639AFA3C, 0x0C, 4, 0), (0x639AFA78, 0x24, 4, length),
                       (0x639AFA88, 0x20, 4, address), (0x639AFA8C, 0, 4, 2)], "AIF write order")
    offsets = (*range(0x28, 0x48, 4), *range(0x50, 0x60, 4))
    check([w[1:] for w in writes[4:]], [(offset, 4, 0) for offset in offsets], "AIF tail")


def check_busy_kick(m: Machine, status: int):
    """Negative control. The kick can occur even after failed submissions."""
    for pc in (0x63A1B3BA, 0x63A1B356):
        check([r[0] for r in m.visits[pc]], [0xFFFFFFFD], "busy image channel")
    writes = [event for event in m.accesses if event[1] >= m.core and event[3] is not None]
    check(writes[-2:], [(0x639AFC3C, m.core+0x1300, 4, 1 if status else 3),
                        (0x63D70B84, m.core+0x20, 4, 1)], "enable and kick after image rejection")
    check(len(m.visits[0x63D70B84]), 1, "kick count")


def verify_trace(m: Machine, case: Case, producer, record, error, status):
    def at(pc):
        return [(a, size, value) for site, a, size, value in m.accesses if site == pc]

    def four(address, values=(None,)*4):
        return [(address+i*4, 4, v) for i, v in enumerate(values)]

    # Filter out the control object and MMIO, retaining *all* accesses
    # overlapping a tap slot, including reads by unexpected instructions.
    traffic = [e for e in m.accesses if e[1] < m.control]
    check(traffic, list(descriptor_events(case, producer, record)), "ordered record traffic")
    copies = [SNAPSHOT] + ([COPY] if case.route == "copy" else [])
    if case.control == "next_buffers":
        copies.append(SNAPSHOT)
    check([r[4:7] for r in m.visits[0x63D3D5DA]],
          [(f+0x994, FRAME+0x994, f+0xF40) for f in copies], "copy bases")
    check([r[-1] for r in m.visits[0x6392D794]], [case.site+5], "movie return address")
    check([r[2] for r in m.visits[0x6392D794]],
          [PRIMARY if case.route == "primary" else SECONDARY], "movie r2")
    check([r[0] for r in m.visits[0x6392D7E2]],
          [] if error else [0], "SetTaneKeisuu result")
    saved = record if record[0] else FALLBACK
    check(len(m.visits[0x6392D7DE]), 1, "setter call count")
    check(m.words(m.visits[0x6392D7DE][0][1], 4), saved, "stack request")
    stores = sum((at(pc) for pc in (0x63A19E94, 0x63A19E98, 0x63A19E9C, 0x63A19EA0)), [])
    check(stores, [] if error else four(m.control+0x98, saved), "setter stores")
    pair = 2*case.pair
    address, length = saved[pair:pair+2]
    channel = case.core + 0x1300
    writes = [(pc, a-channel, size, value) for pc, a, size, value in m.accesses
              if channel <= a < channel+0x80 and value is not None]
    if case.control == "image_busy":
        check_busy_kick(m, status)
        writes.pop()  # the independently checked enable follows the submission
    check_channel(writes, address, length, bool(error or status))
    if error:
        check(m.visits[0x63D709C4], [], "expand on rejected input")
        return
    check([r[0] for r in m.visits[0x63A19E50]], [m.control], "selected control")
    check([r[:2] for r in m.visits[0x6398E880]],
          [(case.zoom, case.source-0x5AC)], "selector operands")
    check(at(0x63A1A154) + at(0x63A1A158), four(m.control+0x98)[pair:pair+2], "pair loads")
    check([r[2:4] for r in m.visits[0x63D709C4]], [(address, length)], "programmer operands")
    check([r[:3] for r in m.visits[0x63C01D7C]], [(address, 0x10, 1)], "translation inputs")
    check([r[0] for r in m.visits[0x63A1B2F2]], [address], "translation result")
    channels = [0x34+3*case.unit]
    if case.caller == SPLIT:
        channels.append(0x35+3*case.unit)
    if case.control == "image_busy":
        channels.append(0x33+3*case.unit)
    check([r[0] for r in m.visits[0x639B1198]], channels, "AIF channels")
    check([r[0] for r in m.visits[0x63A1B2FE]], [status & 0xFFFFFFFF], "AIF return")
    if case.caller == SPLIT:
        check([r[0] for r in m.visits[0x6392D84C]], [0], "expand return")
        check(len(m.visits[0x63A1BE30]), 1, "distinct image submission")


def run_case(image: bytes, case: Case, observed: bool, starts=None):
    m = Machine(image, case, observed, starts)
    initialize(m, case)
    stage_frame(m, case)
    record = produce(m, case)
    producer = EMPTY if case.control in ("loading", "empty", "disabled") else TAPS
    start, registers = stage_movie(m, case)
    saved = record if record[0] else FALLBACK
    address, length = saved[case.pair*2:case.pair*2+2]
    channel = case.core + 0x1300
    m.put(channel+0x20, 0xBAADF000, 0xFEED0000)
    if case.control == "aif_busy":
        m.put(channel, 1)
    if case.control == "align2":
        m.put(channel+0x1C, 0x4000)
    if case.control == "image_busy":
        # Exercise the actual enable routine for the two image channels.
        # Their rejected jobs form a negative control for the kick signal.
        for ch in (0x33+3*case.unit, 0x35+3*case.unit):
            m.run(0x63D4DFC6, regs={0: ch})
            check(m.reg(0), 0, "pre-enable image channel")
    error = 0
    if case.control == "default_log":
        m.put(DIAGNOSTICS, 3)
        error, stop = "logging", 0x635DD4BC
    elif case.control in ("factory_busy", "stale_handle") or 0 in saved:
        error = 3 if case.control in ("factory_busy", "stale_handle") else 6
        stop = 0x6392D7E2
    elif case.control == "image_busy":
        stop = case.site+4
    else:
        stop = 0x635DD200 if case.caller == SPLIT else 0x6392D84C
    status = aif_result(address, length, m.word(channel+0x1C), m.word(channel))
    m.run(start, stop, registers)
    if error == "logging":
        check(m.reg(3), 0, "missing logging service")
    elif error:
        check(m.reg(0), error, "setter error")
        check(m.words(m.control+0x98, 4), (1,)*4, "unchanged open parameters")
    else:
        check(m.words(m.control+0x98, 4), saved, "retained pairs")
        check(m.words(case.core+0x100, 19), expected_config(case), "Q11 configuration")
        flags = case.pair if case.control == "bit8_clear" else 0x101*case.pair
        check(m.word(case.core+0x38), flags, "SPICA selector bits")
        if case.control == "image_busy":
            check((m.reg(0), m.reg(13)), (0, registers[13]), "movie return on image rejection")
            check(m.word(case.core+0x20), 1, "kick on image rejection")
            check(m.word(channel), 1 if status else 3, "tap enable on image rejection")
        elif case.caller == SPLIT:
            check((m.reg(3), m.reg(4), m.reg(14)), (0, 0x35+case.unit*3, 0x639B1225),
                  "unresolved get_tid on the separate image channel")
            check(m.words(case.core+0x12A0, 2), (0xFF000000, 2*1984*2160), "image extent")
        else:
            check(m.reg(0), 0, "expand return")
    stored = m.words(channel+0x20, 2)
    if error or status:
        check(stored, (0xBAADF000, 0xFEED0000), "unchanged tap registers")
    else:
        check(stored, (address, length), "tap registers")
        if case.control != "image_busy":
            check(m.word(channel), 2, "tap control")
    if observed:
        verify_trace(m, case, producer, record, error, status)
    diagnostic_step = compare_selectors(m, case)
    return {"site": hex(case.site), "source": hex(case.source), "unit": case.unit,
            "route": case.route, "right": case.right, "refresh": case.refresh,
            "ratio": case.ratio, "threshold": case.threshold, "control": case.control,
            "record": record, "pair": None if error else case.pair, "stop": hex(stop),
            "tap_step_report": diagnostic_step, "core_38": m.word(case.core+0x38),
            "tap_control": m.word(channel), "kick": m.word(case.core+0x20),
            "setter_error": error, "aif_status": None if error else status,
            "address_size": stored, "windows": len(m.windows), "state_sha256": m.digest()}


def verify(path: Path):
    image = ensure_ready(path)
    check_call_sites(image)
    callers = [audit_caller(image, caller) for caller in CALLERS]
    results = []
    starts = {}
    for case in cases():
        try:
            observation = run_case(image, case, True, starts)
            control = run_case(image, case, False)
            check(observation, control, "observer-free comparison")
        except Mismatch as exc:
            raise Mismatch(f"{case}: {exc}") from exc
        results.append(observation)
    check(sha256(path.read_bytes()), IMAGE_SHA256, "post-run image")
    widths = Counter(f"{mode}{8*size}" for mode, size in starts.values())
    return {"image_sha256": IMAGE_SHA256, "python": platform.python_version(),
            "capstone": version("capstone"), "capstone_binding": cs.__version__, "unicorn": uc.__version__,
            "callers": callers, "trials_per_profile": len(results),
            "observed_starts": dict(widths),
            "starts_sha256": sha256(json.dumps(sorted(starts.items())).encode()),
            "windows_per_profile": sum(r["windows"] for r in results),
            "stops": dict(Counter(r["stop"] for r in results)),
            "trials_sha256": sha256(json.dumps(results, sort_keys=True).encode()), "trials": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=DEFAULT_IMAGE)
    args = parser.parse_args()
    try:
        report = verify(args.image)
    except (OSError, Mismatch) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
