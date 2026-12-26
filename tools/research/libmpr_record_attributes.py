"""E2300043. Trace ILCE-6400 v2.00 recording attributes, MP4 inputs and XAVC metadata.

Python glues the existing libmpr ELF reader, Unicorn harness and host SPS parser.
Every entry is a separate, bounded experiment. No PLT call or diagnostic error is
answered. The host can supply an earlier observation as the next fixture's input.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import shutil
from struct import pack, pack_into, unpack, unpack_from
import subprocess

from project_paths import PROJECT_ROOT
from tools.research import libmpr_abi_replay as abi
from tools.research import libmpr_process_scope as scope
from tools.research.qemu_opengate_runner import parse_h264_sps

SUBPATH, DIGEST = scope.FILES["libmpr"]
IMAGE = PROJECT_ROOT / "firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev" / SUBPATH
SIZE = 12_740_352
BASES = (0x02000000, 0x06000000)
MATRIX_SHA256 = "692078ee6d74ee92692f612ff651710856cba8bed3d05142f7c554edb5dd4701"
THREE_TWO_SHA256 = "347f52d645026806c3e45765bf614ea4c1be0cb5aafb50207ca0e8c623c2e26d"
# ELF VAs. The two memcpy entries are the Thumb veneer and the ARM PLT slot.
COPY, COPY_ARM, FILL = 0x19240C, 0x192410, 0x192E0C
MP4_ERROR, IFO_ERROR = 0x7E1F74, 0x93AAA0
INVALID, STATE = 0xB0810001, 0xB0100006
XAVC = 0x58415643
# Non-overlapping guest fixtures. The two frame cuts never borrow a caller's stack.
LOG, MEDIA, REC, ATTR = 0x10001000, 0x10002000, 0x10003000, 0x10006000
FRAME, CORE, FEA, REQUEST = 0x10007000, 0x10008000, 0x1000A000, 0x1000A100
MEDIA_IF, AVI, INTERFACE, OWNER = 0x1000A200, 0x1000A300, 0x1000A400, 0x1000B000
LINES, LINE, MANAGER, FILTER = OWNER + 0x3938, 0x10011000, 0x10012000, 0x10013000
IFO, SEQUENCE, LIB, COMMON = 0x10015000, 0x10015100, 0x10015500, 0x10015600
GLOBAL, WRAPPER, MP4, FILE = 0x10015A00, 0x10015B00, 0x10015C00, 0x10015D00
MOVIE, TRACK, REFERENCE, IO = 0x10015E00, 0x10016000, 0x10016200, 0x10016300
DB, DB_SEQ, NRT, PARSER, VIDEO = 0x10016400, 0x10016500, 0x10016600, 0x10016700, 0x10016800
SPS, BUFFER, TEMPLATE = 0x10017000, 0x10018000, 0x10019000
MULTI, BNI = 0x1001A000, 0x10020000
SP, RETURN = 0x20010000, 0x30000000
# In MovieRecorder::ConvMovieRecParam switch order. GetPictureSize has fewer cases.
SIZES = ((1280, 720), (1440, 1080), (1920, 1080), (3840, 2160), (4096, 2160),
         (720, 480), (720, 576), (640, 480), (800, 480), (640, 360), (720, 512),
         (720, 608), (480, 270))
PAIRS = tuple(SIZES[i] for i in (0, 1, 2, 3, 7, 8, 9, 12))
XAVC_WIDTHS = frozenset((480, 640, 800, 1280, 1440, 1920, 3840))
THREE_TWO = ((1920, 1280), (3840, 2560), (1620, 1080), (3240, 2160))
MODES = (*range(0x10, 0x19), 0x20, *range(0x30, 0x37), 0x38, 0x3A, 0x3E, 0x3F,
         *range(0xB3, 0xC6))
# frameRate -> (captureFrameRate, hundredths in the progressive video record)
RATES = {0: (24, 2398), 2: (25, 2500), 3: (30, 2997), 4: (50, 5000), 5: (60, 5994),
         6: (100, 10000), 7: (120, 11988), 8: (200, 20000), 9: (240, 23976)}


def check(got, expected, what):
    if got != expected:
        if isinstance(got, bytes):
            raise ValueError(f"{what}: byte mismatch ({len(got)} vs {len(expected)} bytes)")
        raise ValueError(f"{what}: got {got!r}, expected {expected!r}")


def ensure_ready(path: Path) -> abi.Lib:
    if not path.is_file():
        raise ValueError(f"Missing ILCE-6400 2.00 updater {SUBPATH}. Supply your extracted copy with "
                         f"python -m tools.research.libmpr_record_attributes --image PATH/TO/{SUBPATH}")
    check(path.stat().st_size, SIZE, "libmpr.so size")
    check(sha256(path.read_bytes()).hexdigest(), DIGEST, "libmpr.so SHA-256")
    lib = abi.load_lib(path)
    check(lib.sha256, DIGEST, "parsed libmpr.so SHA-256")
    check([lib.plt[va] for va in (COPY, COPY_ARM, FILL)], ["memcpy", "memcpy", "memset"], "PLT")
    return lib


class Replay:
    """Map only the pinned image and data fixtures. All external calls are terminal."""

    def __init__(self, lib, base, *, observe=True):
        import unicorn as uc
        from unicorn import arm_const as arm

        self.base, self.arm = base, arm
        self.observe = observe
        self.cpu = cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        self.cpsr = cpu.reg_read(arm.UC_ARM_REG_CPSR)
        self.poison = b"\xa7" if base == BASES[0] else b"\x6b"
        for va, off, size, memsz, flags in lib.segments:
            image = bytearray(lib.data[off:off + size])
            for slot, (kind, _) in lib.relocs.items():
                if kind == abi.R_ARM_RELATIVE and va <= slot < va + size:
                    pack_into("<I", image, slot - va, (base + lib.u32(slot)) & 0xFFFFFFFF)
            start = va & ~4095
            end = (va + memsz + 4095) & ~4095
            cpu.mem_map(base + start, end - start, uc.UC_PROT_READ | (uc.UC_PROT_EXEC if flags & 1 else 0))
            cpu.mem_write(base + va, bytes(image))
        cpu.mem_map(0x10000000, 0x22000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        cpu.mem_map(SP - 0x10000, 0x11000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        cpu.mem_map(RETURN, 4096, uc.UC_PROT_EXEC)
        plt, _, size = lib.sections[".plt"]
        cpu.hook_add(uc.UC_HOOK_CODE, self._stop, begin=base + plt, end=base + plt + size - 1)
        for pc in (MP4_ERROR, IFO_ERROR):
            cpu.hook_add(uc.UC_HOOK_CODE, self._stop, begin=base + pc, end=base + pc)
        self.hits = []
        self.stores = []
        self.loads = []
        if not observe:
            return
        cpu.hook_add(uc.UC_HOOK_MEM_WRITE, self._store, begin=REC + 0x64, end=REC + 0x6B)
        for pc in (0x7DAD82, 0x7DA570):
            cpu.hook_add(uc.UC_HOOK_CODE, self._sps_load, begin=base + pc, end=base + pc)
        for pc in (0x531E56, 0x531E5A, 0x531E70, 0x532D00, 0x532D08, 0x532D24,
                   0x75E796, 0x75E79C, 0x3DB644, 0x3DB70A, 0x3E87C8, 0x3E866C, 0x936978,
                   0x942E38, 0x921A58, 0x928CD0, 0x7E357C, 0x7D86EC, 0x7D8D04, 0x7D8C60, 0x7D8C64,
                   0x7F47E6, 0x7EAA1C, 0x7F481C, 0x7EABC4, 0x7F52D4, 0x837F2A, 0x7CE798,
                   0x8FAFB0, 0x8FB0B0, 0x919160, 0x90D6C4, 0x912E74, 0x921468, 0x7DAD3C,
                   0x7DA608, 0x7DA57C, 0x7DA708):
            cpu.hook_add(uc.UC_HOOK_CODE, self._observe, begin=base + pc, end=base + pc)

    def _stop(self, cpu, pc, _size, _user):
        # The original zero-status reporter path runs and returns by itself.
        if pc - self.base not in (MP4_ERROR, IFO_ERROR) or self.reg(2):
            cpu.emu_stop()

    def _observe(self, _cpu, pc, _size, _user):
        self.hits.append(pc - self.base)

    def _store(self, cpu, _access, addr, size, value, _user):
        self.stores.append((cpu.reg_read(self.arm.UC_ARM_REG_PC) - self.base, addr - REC, size, value))

    def _sps_load(self, _cpu, pc, _size, _user):
        # Observe the two ldrb operands without a global memory-read hook.
        pc -= self.base
        base, index = (5, 9) if pc == 0x7DAD82 else (1, 3)
        self.loads.append((pc, self.reg(base) + self.reg(index) - SPS))

    def reg(self, n):
        return self.cpu.reg_read(self.arm.UC_ARM_REG_R0 + n)

    def read(self, addr, size):
        return bytes(self.cpu.mem_read(addr, size))

    def words(self, addr, count=1):
        return unpack(f"<{count}I", self.read(addr, count * 4))

    def write(self, addr, data):
        self.cpu.mem_write(addr, data)

    def put(self, addr, *values):
        self.write(addr, pack(f"<{len(values)}I", *values))

    def run(self, start, end, regs, *, lr=None, hits=None, stack=(), saved_frame=None):
        """Run to one declared PC, import, error report or caller return."""
        a, cpu = self.arm, self.cpu
        self.hits.clear()
        cpu.reg_write(a.UC_ARM_REG_CPSR, self.cpsr)
        cpu.reg_write(a.UC_ARM_REG_SP, SP if saved_frame is None else saved_frame[0])
        cpu.reg_write(a.UC_ARM_REG_LR, RETURN | 1)
        for n in range(13):
            cpu.reg_write(a.UC_ARM_REG_R0 + n, regs.get(n, 0xD1500000 + n))
        if stack:
            self.put(SP, *stack)
        target = RETURN if end in (None, MP4_ERROR, IFO_ERROR, COPY, COPY_ARM, FILL) else self.base + end
        cpu.emu_start((self.base + start) | 1, target, count=30_000)
        label = f"{start:#x}"
        check(cpu.reg_read(a.UC_ARM_REG_PC), RETURN if end is None else self.base + end, label + " stop")
        if lr is not None:
            check(cpu.reg_read(a.UC_ARM_REG_LR) - self.base, lr, label + " Thumb LR")
        if hits is not None and self.observe:
            check(self.hits, list(hits), label + " path")
        if end in (None, 0x7E35A4, 0x7E40EE, 0x7E42F8):
            check(cpu.reg_read(a.UC_ARM_REG_SP), SP, label + " SP")
            incoming = regs if saved_frame is None else saved_frame[1]
            for n in range(4, 12):
                check(self.reg(n), incoming.get(n, 0xD1500000 + n), label + f" r{n}")
        return self.reg(0)

    def args(self, *expected):
        check(tuple(self.reg(i) for i in range(len(expected))), expected, "call arguments")

    def initialize(self):
        self.write(LOG + 0x20, b"fixture\0")
        self.run(0x7CB0A4, None, {0: LOG, 1: LOG + 0x20, 2: 0})
        for cell in (0xCED798, 0xCED790, 0xCEDAA4, 0xCF7998, 0xCF79A0, 0xCF79A4, 0xCEF000):
            check(self.words(self.base + cell), (0,), "initial diagnostic slot")
            self.put(self.base + cell, LOG)
        for flag in (0xCEF2DD, 0xCEF360):
            check(self.read(self.base + flag, 1), b"\0", "Fea logging or bypass flag")
        self.put(FEA + 4, CORE)
        self.put(CORE + 4, LOG)
        self.put(CORE + 0x2BC, 3)
        self.put(CORE + 0x15D8, INTERFACE)
        self.put(MEDIA_IF + 0x24, AVI)
        self.put(AVI, self.base + 0xAF3708)
        self.put(INTERFACE + 8, OWNER)
        self.put(INTERFACE + 0x1C, LOG)
        self.put(OWNER, self.base + 0x9D7F08)
        self.put(OWNER + 0x34, MULTI)
        self.put(OWNER + 0x4A4, LOG)
        self.put(MULTI + 0x4C8, LOG)
        self.put(LINE + 0x3A4, LOG)
        self.put(MEDIA + 0x4C8, LOG)
        self.put(LINE + 0x18, MANAGER)
        self.put(FILTER, self.base + 0xA72860)
        self.put(FILTER + 0x240, REQUEST)
        self.put(IFO + 4, SEQUENCE)
        self.put(SEQUENCE, self.base + 0xB80A80, LIB)
        self.put(LIB + 0x10, COMMON)
        self.put(COMMON, self.base + 0xB717D0, GLOBAL)
        self.put(GLOBAL + 0x14, WRAPPER)
        self.put(WRAPPER + 8, REC)
        self.put(MEDIA + 4, MEDIA + 0x20)
        self.put(MEDIA + 0xC, XAVC)
        self.put(REC, MEDIA)
        self.put(REC + 0x1C, MP4, 1)
        self.put(REC + 0x104, 1)
        self.put(MP4 + 8, FILE)
        self.put(FILE, IO)
        self.put(FILE + 0x38, MOVIE)
        self.put(TRACK + 0x18, 1)
        self.put(TRACK + 0xA0, 0x76696465)
        self.put(TRACK + 0xC4, REFERENCE)
        check(self.run(0x7E8B6C, None, {0: IO}), 0, "MP4 callback initialization")
        self.put(GLOBAL + 0xC, DB)
        self.put(DB + 4, DB_SEQ)
        self.put(DB_SEQ + 4, 2)
        self.put(DB_SEQ + 0x48, NRT)
        self.put(NRT + 0x3C, PARSER)
        self.put(PARSER + 0x1C, VIDEO)


def convert(m, index, aspect, enc, position, target):
    """Observe the original Fea setters, media query, virtual converter and first import."""
    slot = CORE + 0x108 * target
    m.put(slot + 0x1728, 1)
    m.put(slot + 0x1664, 0xDEAD, 0xDEAD)
    for entry, offset, value, valid in (
        (0x54A084, 0x1668, index, index < len(SIZES)),
        (0x549FD8, 0x1664, aspect, aspect in (0, 1, 3, 5)),
    ):
        m.put(REQUEST, target, value)
        status = m.run(entry, None, {0: FEA, 1: REQUEST, 2: 1})
        check(status, 0 if valid else 5, "FeaIf setter")
        check(m.words(slot + offset), (value if valid else 0xDEAD,), "target field")
        if not valid:
            return None

    # Quality 12 -> 0x31, 14 -> 0x34, 29 -> 0x3e. A progressive rate fixture.
    quality, mode, rate = {3: (12, 0x31, 3), 12: (29, 0x3E, 3)}.get(index, (14, 0x34, 5))
    m.put(slot + 0x1650, MEDIA_IF)
    m.put(slot + 0x165C, quality, 3)
    m.put(slot + 0x16BC, rate, 1)
    m.write(FRAME, bytes(0x500))
    # The FeaCore loop reads a target ID from the caller's array twice. The
    # first load selects the source slot. The later load selects the line.
    inputs = REQUEST + 0x20
    offset = 4 * position
    ids = list(range(4))
    ids[position], ids[target] = ids[target], ids[position]
    m.put(inputs, *ids)
    if enc:
        m.run(0x532B6E, 0x532B72, {6: inputs, 8: offset})
        selected = m.reg(9)
    else:
        m.put(FRAME + 0x1C, offset)
        m.run(0x531B4E, 0x531B56, {4: CORE, 7: FRAME, 10: inputs})
        selected = m.reg(5)
    check(selected, target, "Fea target from caller array")
    param = FRAME + (8 if enc else 0x24)
    m.run(0x532BBC if enc else 0x531C24, COPY, {1: MEDIA_IF, 4: CORE, 5: selected, 7: FRAME, 9: selected},
          lr=0x532CA3 if enc else 0x531CA3, hits=(0x75E796, 0x75E79C))
    if not enc:
        m.args(param + 0x45, slot + 0x1695, 0x20)
        check(m.words(FRAME + 8), (0x108 * selected,), "RecStart target displacement")
        m.run(0x531CA2, COPY, {4: CORE, 7: FRAME}, lr=0x531D3D)
    m.args(param + 0x97, slot + 0x16CB, 10)
    check(m.words(param + 0x14, 2), (aspect, index), "MovieRecParam aspect/definition")
    check(m.words(param + 0x70, 2), (rate, 1), "frame rate/scan")

    # The two original line arrays have different addresses in the frame.
    line_array = FRAME + (0x17C if enc else 0x198)
    m.write(line_array, m.poison * 16)
    line = selected
    m.put(LINES + 0x394 + 0xFC * line, 6)
    array = OWNER + (0x4C1C if enc else 0x44EC)
    dest = array + line * 0x1CC
    m.write(OWNER + 0x44EC, m.poison * (8 * 0x1CC))
    m.write(dest + 0x20, bytes(0x1CC - 0x20))
    line_sites = (0x532D00, 0x532D08, 0x532D24) if enc else (0x531E56, 0x531E5A, 0x531E70)
    m.run(0x532CF4 if enc else 0x531E30, COPY,
          {4: CORE, 5: selected, 6: inputs, 7: FRAME, 8: offset, 10: inputs},
          lr=0x3DB8FF, hits=(*line_sites, 0x3DB644, 0x3DB70A))
    expected = bytearray(m.poison * 16)
    pack_into("<I", expected, offset, target)
    check(m.read(line_array, 16), bytes(expected), "FeaCore target-to-line projection")
    check(m.words(inputs, 4), tuple(ids), "caller target array")
    m.args(dest + 0x45, param + 0x45, 0x20)
    for other in range(8):
        addr = OWNER + 0x44EC + other * 0x1CC
        if addr != dest:
            check(m.read(addr, 0x1CC), m.poison * 0x1CC, "neighbor line")
    check(m.read(dest, 1), bytes([int(aspect == 5)]), "conversion flag")
    check(m.words(dest + 0xC, 3), (mode, 3, 1), "record mode and audio conversion")
    check(m.read(dest + 0x18, 4), m.poison * 4 if aspect == 5 else pack("<I", aspect), "converted aspect")
    check(m.read(dest + 0x1C, 4), pack("<HH", *SIZES[index]), "converted dimensions")
    check(m.words(dest + 0x74, 2), (rate, 1), "converted rate/scan")
    return dest


def line_inputs(m, dest, line, enc):
    """Observe the two actual block copy requests. Multi to BNI remains a fixture seam."""
    if line == 0:
        m.put(REQUEST + 8, line)
        m.run(0x3DE8E0 if enc else 0x3DE4D0, COPY_ARM, {0: OWNER, 1: REQUEST + 8, 2: 1},
              lr=0x401BC3 if enc else 0x401B13)
        m.args(MULTI + (0x40E0 if enc else 0x39B0), dest, 0x1CC)
    m.put(BNI + 0x100C, line)
    m.put(BNI + 0x520 + 4 * line, LINE)
    src = BNI + 0x8D8 + line * 0x1CC
    m.write(src, m.read(dest, 0x1CC))
    m.run(0x3EC912 if enc else 0x3EDA14, COPY_ARM, {4: BNI, 5: 0},
          lr=0x3F0F7D if enc else 0x3F0F4D)
    m.args(LINE + 0x60, src, 0x1CC)
    m.write(LINE + 0x60, m.read(src, 0x1CC))


def pack_writer(m, dest, line):
    """Provide the observed conversion as a line fixture, then follow real manager dispatch."""
    check(m.run(0x3E7B14, None, {0: MANAGER, 1: MEDIA, 2: 0, 3: 0}, stack=(1, 6, 0)),
          MANAGER, "XAVC constructor")
    check(m.words(MANAGER), (m.base + 0x9DB7F0,), "manager vtable")
    m.put(MANAGER + 0x28, LINES)
    m.put(LINES, 1, line)
    row = LINES + line * 0xFC
    m.put(row + 0x394, 6)
    m.put(row + 0x408, 0, 7, FILTER)
    m.put(row + 0x428, 1, FILTER + 0x1000)
    m.put(LINE + 0x18, MANAGER)
    m.put(FRAME + 0xA4, 0x11112222, 0x33334444, 0x5555)
    m.run(0x3FAFB4, 0x61F52C, {4: LINE, 7: FRAME, 8: 0, 9: 0},
          lr=0x3E88FF, hits=(0x3E87C8, 0x3E866C))
    writer = m.reg(1)
    m.args(FILTER, SP - 0x80)
    mode, audio, channels, aspect, pair = m.words(dest + 0xC, 5)
    rate, picture = m.words(dest + 0x74, 2)
    check(m.words(writer, 8), (mode, 3, picture, aspect, pair & 0xFFFF, pair >> 16, audio, channels),
          "SetWriteAttribute words")
    m.run(0x61F552, COPY, {4: FILTER, 6: writer}, lr=0x61F55F)
    m.args(FILTER + 0x250, writer, 0x58)
    # Seed a separate already-initialized filter with the observed copy source.
    m.write(FILTER + 0x250, m.read(writer, 0x58))
    m.put(REQUEST, IFO)
    check(m.words(m.base + 0xA72880), (m.base + 0x61EC11,), "writer slot +0x20")
    check(m.words(m.base + 0xA728C0), (m.base + 0x61ECE1,), "writer slot +0x60")
    expected = pack("<14I", mode, picture, 3, pair, aspect, audio, channels, 0x11112222,
                    0x33334444, 0x5555, rate, 0, RATES[rate][0], 0)
    for pc, offset, lr in ((0x61EC40, 0x10, 0x61ECAD), (0x61ED1C, 0, 0x61ED87)):
        m.write(FRAME, bytes(0x48))
        m.run(pc, 0x93DA6C, {4: FILTER, 7: FRAME}, lr=lr)
        m.args(IFO, 0, FRAME + offset)
        check(m.read(m.reg(2), 0x38), expected, "writer RecAttr")
    return m.read(m.reg(2), 0x38)


def route(m, data, stream=0, owner=0):
    """Follow XAVC dispatch through both original vtables, up to the timer calls."""
    m.write(ATTR, data)
    m.put(COMMON, m.base + 0xB717D0)
    m.put(COMMON + 0x1A0, owner)
    m.run(0x93DADA, FILL, {4: IFO, 5: stream, 9: ATTR}, lr=0x7259D5, hits=(0x936978, 0x942E38))
    check((m.reg(6), m.reg(5), m.reg(8)), (LIB, stream, ATTR), "XAVC library inputs")
    invalid = m.words(ATTR + 8)[0] not in (3, 15)
    failure = invalid or stream != owner
    path = [0x921A58] + ([] if invalid else [0x928CD0])
    m.run(0x942E5C, IFO_ERROR if failure else FILL, {6: LIB, 5: stream, 8: ATTR},
          lr=None if failure else 0x7259D5, hits=path if failure else path + [0x7E357C])
    if failure:
        m.args(m.base + 0xB6CD82, 0xA7 if invalid else 0xB4, INVALID if invalid else STATE)
    else:
        check((m.reg(6), m.reg(5)), (WRAPPER, ATTR), "MP4 facade inputs")
        check(m.words(COMMON + 0x19C), m.words(ATTR + 8), "saved video type")
    return not failure


def rec_attr(pair, mode=0x34, rate=5, *, video=3, audio=3, aspect=1, picture=1):
    return pack("<IIIHH10I", mode, picture, video, *pair, aspect, audio, 2, 0, 0, 0,
                rate, 0, RATES.get(rate, (60,))[0], 0)


def rejection(data):
    mode, _, video, packed, _, audio, _, _, _, _, rate, *_ = unpack("<14I", data)
    if mode not in MODES:
        return 0x171
    if video not in (3, 15):
        return 0x17D
    if (packed & 0xFFFF, packed >> 16) not in PAIRS:
        return 0x1A0
    if rate not in RATES:
        return 0x1E4
    if audio not in (1, 2, 3):
        return 0x1F1
    return 0


def assign(m, data, *, reset=True):
    """Call the whole setter via the original facade BL after its timing prologue."""
    line = rejection(data)
    m.write(ATTR, data)
    if reset:
        m.write(REC + 0x50, m.poison * 0x70)
        m.put(REC + 0x90, 0x11223344)
        m.put(REC + 0xA0, 0x55667788)
    before = m.read(REC + 0x58, 0x38)
    timing = m.words(REC + 0x90) + m.words(REC + 0xA0)
    m.stores.clear()
    path = [0x7D86EC]
    if line not in (0x171, 0x17D):
        path.append(0x7D8D04)
    if line:
        m.run(0x7E359C, MP4_ERROR, {5: ATTR, 6: WRAPPER}, lr=0x7D8C19, hits=path)
        m.args(m.base + 0xB18712, line, INVALID)
        check(m.read(REC + 0x58, 0x38), before, "rejected before report")
        at_report = m.words(REC + 0x90) + m.words(REC + 0xA0)
        # Independent post-report cut. The first instruction reloads the error
        # literal. No return value from the unexecuted reporter is supplied.
        sp = m.cpu.reg_read(m.arm.UC_ARM_REG_SP)
        check((sp, m.reg(5), m.reg(6)), (SP - 24, REC, ATTR), "error frame")
        m.run(0x7D8C18, 0x7E35A4, {5: REC, 6: ATTR}, hits=(), saved_frame=(sp, {5: ATTR, 6: WRAPPER}))
        check(m.reg(0), INVALID, "post-report error")
        check(m.words(REC + 0x90) + m.words(REC + 0xA0), at_report, "post-report timing")
        if line != 0x1F1:
            check(at_report, timing, "early rejection timing")
        check(m.words(REC + 0x98, 2), m.words(REC + 0x90) * 2, "numerator mirrors")
        check(m.words(REC + 0xA8, 2), m.words(REC + 0xA0) * 2, "denominator mirrors")
    else:
        result = m.run(0x7E359C, 0x7E35A4, {5: ATTR, 6: WRAPPER}, hits=path + [0x7D8C60, 0x7D8C64])
        check(result, 0, "SetRecAttribute")
    check(m.read(REC + 0x50, 0x40), m.poison * 8 + (before if line else data), "recorder")
    pair, aspect = unpack_from("<II", data, 12)
    if m.observe:
        check(m.stores, [] if line else [(0x7D8C60, 0x64, 4, pair), (0x7D8C64, 0x68, 4, aspect)],
              "recorder geometry and aspect stores")
    check(m.read(ATTR, 0x38), data, "source record")
    return line


def later_errors(width, mode, rate):
    """First MP4 reporter lines for a u16 width and the tested XAVC modes/rates."""
    if not 0 <= width <= 0xFFFF or mode not in MODES or rate not in RATES:
        raise ValueError("Outside the XAVC width, mode or rate domain")
    if width not in XAVC_WIDTHS:
        return 0x616, 0x1760
    if width == 480 and mode not in (0x3E, 0x3F, 0xB8, 0xB9):
        return 0x611, 0
    if width == 1280 and mode not in (0x31, 0x33, 0x34, 0x3A, 0xB4, 0xBB):
        return 0x4BB, 0
    if width == 1920 and mode not in (0x10, 0x16, 0x17, 0x18, 0x31, 0x33, 0x34, 0x35, 0x3A, 0xB4, 0xBB):
        return (0x5B3, 0) if rate in (4, 5, 6, 7) else (0x527, 0x17F3)
    if width == 3840 and mode not in (0x30, 0x31, 0x32, 0x33):
        return 0x5F8, 0
    return 0, 0


def track(m, pair, error):
    """Real next-ID query through the first memory callback of AddVideoTrack."""
    m.put(MOVIE + 0x60, 0)  # empty list
    m.write(REC + 0x22E8, m.poison * 0x80)
    m.put(FRAME + 0x24, REC + 0x2310)
    m.put(FRAME + 0x2C, REC + 0x22E8)
    path = [0x7F47E6] + ([] if error else [0x7EAA1C, 0x7F481C, 0x837F2A])
    m.run(0x7D92A2, MP4_ERROR if error else FILL, {4: REC, 6: XAVC, 7: FRAME}, hits=path,
          lr=0x7D9725 if error == 0x616 else None)
    check(m.words(REC + 0x22E8, 2), (1, 0x61766331), "next track ID and avc1")
    check(m.read(REC + 0x2308, 4), pack("<HH", *pair), "coded pair")
    if error:
        m.args(m.base + 0xB18712, error, INVALID)
        check(m.read(REC + 0x2354, 8), m.poison * 8, "display fields before rejection")
        return
    m.args(SP - 0x94, 0, 0x5C)
    w, h = pair
    display = 1920 if w == 1440 else w
    check(m.words(REC + 0x230C), (0x30004 if w == 1440 else 0x10001,), "track ratio words")
    check(m.read(REC + 0x2354, 8), pack("<4H", display, 0, h, 0), "track display halves")
    # Independent profile copy cut, after the omitted track allocation and file calls.
    m.run(0x7D9DA4, 0x7D9DAE, {4: REC, 7: FRAME})
    check(m.read(REC + 0xB8, 0x18), m.read(REC + 0x22E8, 0x18), "video profile prefix")
    check(m.words(REC + 0xD8), ((w << 16) | h,), "profile dimension word")


def sample(m, pair, aspect, error, *, extension=None):
    """The AVC experiment has a pre-existing video track and data reference."""
    m.put(MOVIE + 0x60, TRACK)
    m.write(TEMPLATE, m.poison * 0x30)
    # Ordinary matrix cases enter after the three internal clears. SPS controls
    # enter before them with the captured callee-saved arguments in a new frame.
    r = {4: REC, 5: 1, 6: 0, 7: TEMPLATE, 8: 0, 9: 0, 10: 1}
    if extension is not None:
        r.update(extension)
    path = () if error else (0x7EABC4, 0x7F52D4, 0x837F2A)
    m.run(0x7DA770 if extension is None else 0x7DA72C, MP4_ERROR if error else FILL, r, hits=path,
          lr=0x7DA80F if error == 0x1760 else None)
    vertical = 96 if pair[0] == 1440 or (pair[0] == 640 and pair[1] != 360 and aspect) else 72
    resolution = m.poison * 8 if error == 0x1760 else pack("<4H", 72, 0, vertical, 0)
    expected = pack("<IIHH", 2, 1, *pair) + resolution
    check(m.read(TEMPLATE, 20), expected, "AVC template")
    if error:
        m.args(m.base + 0xB18712, error, INVALID)
        return
    m.args(SP - 0x60, 0, 0x24)
    check(m.read(TEMPLATE + 0x24, 4), m.poison * 4, "unpublished entry index")
    # This projection runs even when the previous call was not made. It does
    # not consume the return or the sample index.
    m.run(0x7DAB42, 0x7DAB60, {4: REC, 7: TEMPLATE})
    check(m.read(REC + 0x227A, 8), expected[12:], "stored resolution words")


def read_attributes(m, data):
    """Check all 56 bytes, including stale fields after a failed request."""
    m.write(FRAME + 0x3A8, m.poison * 0xD8)
    check(m.run(0x7E40E2, 0x7E40EE, {6: WRAPPER, 5: FRAME + 0x47C, 8: FRAME + 0x478,
                                    9: FRAME + 0x3A8}), 0, "GetRecAttribute")
    check(m.read(FRAME + 0x3A8, 0x38), data, "attribute readback")
    check(m.read(FRAME + 0x478, 4), data[0x28:0x2C], "attribute rate readback")


def read_profile(m, data):
    """Use both original getters with the CloseRecFile frame offsets."""
    profile = FRAME + 0x3E0
    read_attributes(m, data)
    check(m.run(0x7E42F0, 0x7E42F8, {6: WRAPPER, 5: profile}, hits=(0x7CE798,)), 0,
          "GetProfileInfoForRec")
    pair = unpack_from("<HH", data, 12)
    aspect, = unpack_from("<I", data, 16)
    check(m.read(profile + 4, 4), data[12:16], "profile dimensions")
    expected = 0 if pair == (640, 480) and aspect == 0 else 1
    check(m.read(profile + 8, 4), m.poison * 4 if pair == (800, 480) else pack("<I", expected),
          "profile aspect")


def close_metadata(m, *, sub=False, error=0):
    """Run the close-time video-format path up to the NRT parser copy request."""
    m.put(COMMON, m.base + (0xB72958 if sub else 0xB717D0))
    m.put(COMMON + 0x1C8, 7)
    m.put(NRT, m.base + (0xB68A80 if sub else 0xB684B8))
    m.put(PARSER, m.base + (0xB68B90 if sub else 0xB685E0))
    m.put(PARSER + 0x1C, VIDEO)
    m.write(VIDEO, m.poison * 32)
    path = [0x8FB0B0 if sub else 0x8FAFB0]
    if not error:
        path.extend((0x919160, 0x90D6C4, 0x912E74))
    elif error == 0xF90:
        path.append(0x919160)
    m.run(0x921E4C, IFO_ERROR if error else COPY, {4: COMMON, 5: 0, 7: FRAME}, hits=path)
    check(m.read(VIDEO, 32), m.poison * 32, "unserved NRT copy")
    if error:
        if error == 0xF90:
            m.args(m.base + 0xB69C9D, error, STATE)
        else:
            m.args(m.base + 0xB5FACC, error, INVALID)
        return None
    m.args(VIDEO, FRAME + 0x410, 32)
    check(m.cpu.reg_read(m.arm.UC_ARM_REG_LR) - m.base, 0x912EA9, "NRT copy site")
    record = m.read(FRAME + 0x410, 32)
    check(record[24:32], m.read(FRAME + 0x3E4, 8), "profile to NRT video fields")
    return unpack("<IIIB3xIB3xHHI", record)


def xml_inputs(m, video):
    """Give the observed record directly to three E9840 consumer cuts."""
    m.put(PARSER + 0x1C, FRAME + 0x410)
    for start, dimension in zip((0x910848, 0x910888), video[6:8], strict=True):
        m.run(start, 0x725F60, {4: PARSER, 7: FRAME})
        m.args(dimension, FRAME + 0x14)
    ptr = m.run(0x9108C8, 0x9108D4, {4: PARSER})
    check(m.read(ptr, 5), b"16:9\0", "XML aspect label")


def matrix(m, reverse):
    """Independent late gates use the very same recorder as the successful setter."""
    cases = list(product(PAIRS, MODES, RATES))
    counts = Counter()
    rows = []
    for pair, mode, rate in reversed(cases) if reverse else cases:
        data = rec_attr(pair, mode, rate)
        check(assign(m, data), 0, "matrix assignment")
        tk, avc = later_errors(pair[0], mode, rate)
        track(m, pair, tk)
        sample(m, pair, 1, avc)
        video = None
        if not tk and not avc:
            read_profile(m, data)
            video = close_metadata(m, error=0 if pair in (SIZES[0], SIZES[2], SIZES[3]) else 0x9C)
            if video:
                fps = RATES[rate][1]
                check(video[:1] + video[2:], (7, fps, 0, fps, 0, *pair, 1), "progressive NRT fields")
        counts[f"{tk:x}/{avc:x}"] += 1
        counts["main_copy"] += int(video is not None)
        rows.append((pair, mode, rate, tk, avc, video))
    check(dict(counts), {"0/0": 1665, "527/17f3": 145, "5b3/0": 116, "611/0": 324,
                         "4bb/0": 306, "5f8/0": 324, "main_copy": 189}, "mode matrix")
    digest = sha256(json.dumps(sorted(rows), separators=(",", ":")).encode()).hexdigest()
    check(digest, MATRIX_SHA256, "matrix rows")
    return {"cases": len(cases), "outcomes": dict(counts), "sha256": digest}


def compare_geometry(setter, isolated, reverse):
    """Compare rejected 3:2 requests with independent, pre-filled recorder fixtures."""
    if setter.cpu is isolated.cpu:
        raise ValueError("The rejected setter and the isolated templates need separate guests")
    counts = Counter()
    rows = []
    cases = list(product(THREE_TWO, MODES, RATES))
    for pair, mode, rate in reversed(cases) if reverse else cases:
        baseline = rec_attr((1920, 1080), mode, rate)
        data = rec_attr(pair, mode, rate)
        check(assign(setter, baseline), 0, "valid prior record")
        check(assign(setter, data, reset=False), 0x1A0, "3:2 setter")
        read_attributes(setter, baseline)

        # A separate valid assignment initializes the second guest's timing
        # fields for this rate. Only its dimension fixture differs.
        check(assign(isolated, baseline), 0, "independent timing setup")
        isolated.write(REC + 0x64, data[12:16])
        tk, avc = later_errors(pair[0], mode, rate)
        track(isolated, pair, tk)
        sample(isolated, pair, 1, avc)
        check(isolated.read(REC + 0x58, 0x38), data, "independent recorder input")
        counts[f"{tk:x}/{avc:x}"] += 1
        rows.append((pair, mode, rate, tk, avc))
    check(dict(counts), {"0/0": 135, "527/17f3": 145, "5b3/0": 116, "5f8/0": 324,
                         "616/1760": 720}, "isolated XAVC templates")
    digest = sha256(json.dumps(sorted(rows), separators=(",", ":")).encode()).hexdigest()
    check(digest, THREE_TWO_SHA256, "3:2 template rows")
    return {"setter_pair_rejections": len(cases), "independent_outcomes": dict(counts), "sha256": digest}


def frame_control(ffmpeg, w, h, chroma=1, depth=8):
    """Generate and decode one black host frame. Only its SPS goes to the guest."""
    pixels = w * h
    channel = pixels // 2 if chroma == 1 else pixels
    fmt = ("yuv420p" if chroma == 1 else "yuv422p") + ("10le" if depth == 10 else "")
    if depth == 8:
        raw = b"\x10" * pixels + b"\x80" * channel
    else:
        raw = pack("<H", 64) * pixels + pack("<H", 512) * channel

    def pipe(data, *args):
        return subprocess.run([ffmpeg, "-nostdin", "-v", "error", *args, "pipe:1"], input=data,
                              capture_output=True, check=True, timeout=30).stdout

    encoded = pipe(raw, "-f", "rawvideo", "-pixel_format", fmt, "-video_size", f"{w}x{h}",
                   "-framerate", "30", "-i", "pipe:0", "-frames:v", "1", "-threads", "1",
                   "-c:v", "libx264", "-f", "h264")
    decoded = pipe(encoded, "-f", "h264", "-i", "pipe:0", "-frames:v", "1", "-threads", "1",
                   "-pix_fmt", fmt, "-f", "rawvideo")
    check(decoded, raw, f"decoded {w}x{h} {fmt}")
    nals = [n for n in re.split(b"\0\0\0?\x01", encoded) if n and n[0] & 31 == 7]
    check(len(nals), 1, "one SPS")
    sps = nals[0]
    check(6 <= len(sps) <= 256, True, "bounded SPS")
    info = parse_h264_sps(sps)
    coded = ((info["pic_width_in_mbs_minus1"] + 1) * 16, (info["pic_height_in_map_units_minus1"] + 1) * 16)
    check(coded, ((w + 15) & ~15, (h + 15) & ~15), "SPS macroblock extent")
    check((info["width"], info["height"], info["frame_mbs_only_flag"]), (w, h, 1), "visible SPS")
    crop = tuple(info["crop_" + edge] for edge in ("left", "right", "top", "bottom"))
    check(crop, (0, (coded[0] - w) // 2, 0, (coded[1] - h) // (2 if chroma == 1 else 1)), "SPS crop")
    check(info["frame_cropping_flag"], int(any(crop)), "SPS crop flag")
    return sps, (chroma, depth - 8, depth - 8), {
        "format": fmt, "visible": (w, h), "coded": coded, "crop": crop,
        "decoded_sha256": sha256(raw).hexdigest(), "sps_sha256": sha256(sps).hexdigest(),
    }


def sps_controls(m, frames):
    """Feed independently encoded NALs to the original first-description caller."""
    data = rec_attr((1920, 1080))
    check(route(m, data), True, "AVC selection")
    check(assign(m, data), 0, "HD assignment")
    track(m, (1920, 1080), 0)
    check(m.words(REC + 0xC0), (0x0164002A,), "HD profile for extension parsing")
    m.put(REC + 0x100, 0, 1, 0, 0)
    for sps, ext, _info in frames:
        m.loads.clear()
        m.write(SPS, sps)
        m.run(0x94328E, 0x7E3A4C, {5: LIB, 6: 0, 8: len(sps), 9: SPS},
              lr=0x921499, hits=(0x921468,))
        m.args(WRAPPER, 0, len(sps), SPS)
        m.run(0x7E3A72, FILL, {6: WRAPPER, 5: 0, 8: len(sps), 9: SPS}, lr=0x7DA72D,
              hits=(0x7DAD3C, 0x7DA608, *(0x7DA57C,) * 4, 0x7DA708))
        m.args(m.reg(7) + 0x14, 0, 16)
        if m.observe:
            check(m.loads[:len(sps)], [(0x7DAD82, i) for i in range(len(sps))], "diagnostic SPS reads")
            payload = m.loads[len(sps):]
            check(bool(payload) and all(pc == 0x7DA570 and i in (4, 5) for pc, i in payload),
                  True, "extension bit reads")
        saved = {n: m.reg(n) for n in (4, 5, 6, 8, 9, 10)}
        check((saved[4], saved[5], saved[6], saved[10], saved[9], saved[8]), (REC, 1, 0, *ext),
              "AddVideoSampleDes arguments")
        sample(m, (1920, 1080), 1, 0, extension=saved)
        check(m.read(TEMPLATE + 0x20, 3), bytes(ext), "AVC extension")
        check(m.read(REC + 0x58, 0x38), data, "attributes after SPS")
        check(m.read(SPS, len(sps)), sps, "SPS bytes")
    control = frames[0][0]
    m.write(SPS, control)
    for selector, length, ptr, line in ((1, len(control), SPS, 0xF99), (0, 0, SPS, 0xF55),
                                        (0, len(control), 0, 0xF55)):
        m.run(0x7E3A72, MP4_ERROR, {6: WRAPPER, 5: selector, 8: length, 9: ptr}, hits=(0x7DAD3C,))
        m.args(m.base + 0xB18712, line, INVALID)


def source_cases(m, reverse):
    """Compare two callers, two independent writer packers and two close-time owners."""
    main = {0: 0, 2: 16, 3: 21}
    sub = {0: 33, 2: 44, 9: 28, 12: 23}
    cases = list(product(range(len(SIZES)), (0, 1, 3), (False, True)))
    counts = Counter()
    for i, aspect, enc in reversed(cases) if reverse else cases:
        pair = SIZES[i]
        line, position = (i + enc) % 4, (i + 2 + enc) % 4
        dest = convert(m, i, aspect, enc, position, line)
        m.write(BUFFER, m.poison * 4)
        defined = i not in (4, 10, 11)
        check(m.run(0x87F6AC, None, {0: i, 1: BUFFER, 2: BUFFER + 2}), int(defined), "GetPictureSize")
        check(m.read(BUFFER, 4), pack("<HH", *pair) if defined else m.poison * 4, "encoder helper")
        line_inputs(m, dest, line, enc)
        data = pack_writer(m, dest, line)
        check(route(m, data), True, "matching XAVC route")
        counts["requests"] += 1
        if assign(m, data):
            counts["rejected_pair"] += 1
            continue
        track(m, pair, 0)
        sample(m, pair, aspect, 0)
        read_profile(m, data)
        counts["assigned"] += 1
        for is_sub, codes, error in ((False, main, 0x9C), (True, sub, 0x12C)):
            video = close_metadata(m, sub=is_sub, error=0 if i in codes else error)
            if video:
                fps = 2997 if i in (3, 12) else 5994
                check(video, (7, codes[i], fps, 0, fps, 0, *pair, 1), "NRT video tuple")
                xml_inputs(m, video)
                counts["sub" if is_sub else "main"] += 1
    for enc in (False, True):
        for index, aspect in ((13, 1), (0xFFFFFFFF, 1), (2, 2), (2, 4), (2, 5), (2, 6)):
            dest = convert(m, index, aspect, enc, 0, 3)
            check(dest is not None, aspect == 5, "invalid or flagged selector")
    check(dict(counts), {"requests": 78, "rejected_pair": 30, "assigned": 48, "main": 18, "sub": 24},
          "request outcomes")
    return dict(counts)


def perturbations(m, reverse):
    """Vary one field at a time and include competing failures in the original order."""
    cases = [rec_attr((1920, 1080), mode=n) for n in (*range(256), 0x80000000, 0xFFFFFFFF)]
    widths = {0, 1620, 3240, 0xFFFF}
    heights = {0, 1280, 2560, 0xFFFF}
    for w, h in SIZES:
        widths.update((w - 1, w, w + 1))
        heights.update((h - 1, h, h + 1))
    for w, h, video in product(sorted(widths), sorted(heights), (3, 15)):
        cases.append(rec_attr((w, h), video=video))
    for name in ("rate", "audio", "video", "aspect"):
        for n in (*range(16), 0xFFFFFFFF):
            cases.append(rec_attr((1920, 1080), **{name: n}))
    cases += [rec_attr((1920, 1280), mode=0, video=0, rate=1, audio=0),
              rec_attr((3840, 2560), video=0, rate=1, audio=0),
              rec_attr((1620, 1080), rate=1, audio=0),
              rec_attr((1920, 1080), rate=1, audio=0)]
    counts = Counter()
    for data in reversed(cases) if reverse else cases:
        counts[f"{assign(m, data):x}"] += 1
    check(dict(counts), {"0": 87, "171": 219, "17d": 16, "1a0": 1907, "1e4": 9, "1f1": 14},
          "setter controls")
    hd = rec_attr((1920, 1080))
    check(route(m, hd, stream=1), False, "wrong stream")
    check(route(m, rec_attr((1920, 1080), video=0), stream=1), False, "video before stream")
    check(route(m, hd, stream=1, owner=1), True, "matching stream")
    check(route(m, hd), True, "main stream")
    check(assign(m, hd), 0, "initial assignment")
    for data, line, numerator in ((rec_attr((1920, 1280), rate=3), 0x1A0, 60000),
                                  (rec_attr((3840, 2160), 0x31, 3, audio=4), 0x1F1, 30000)):
        check(assign(m, data, reset=False), line, "replacement rejected")
        check(m.words(REC + 0x90) + m.words(REC + 0xA0), (numerator, 1001), "timing after error")
        read_attributes(m, hd)
    check(assign(m, hd), 0, "metadata control")
    track(m, SIZES[2], 0)
    sample(m, SIZES[2], 1, 0)
    read_profile(m, hd)
    # Isolated DB inputs. No earlier rejection is changed or continued.
    for w, h in ((1920, 1280), (3840, 2560), (1620, 1080), (3240, 2160)):
        m.write(FRAME + 0x3E4, pack("<HH", w, h))
        close_metadata(m, error=0x9C)
    m.write(FRAME + 0x3E4, hd[12:16])
    m.put(FRAME + 0x3E8, 3)
    close_metadata(m, error=0x1FA)
    m.put(FRAME + 0x3E8, 1)
    m.put(DB_SEQ + 4, 1)
    close_metadata(m, error=0xF90)
    m.put(DB_SEQ + 4, 2)
    m.put(FRAME + 0x3D8, 24)
    check(close_metadata(m), (7, 16, 2398, 0, 5994, 0, 1920, 1080, 1), "capture rate only")
    return {"setter_cases": len(cases), "outcomes": dict(counts)}


def verify(lib, ffmpeg, reverse=False):
    frames = [frame_control(ffmpeg, w, h) for w, h in (
        (1920, 1080), (1920, 1088), (1620, 1080), (1920, 1280), (3840, 2160), (3840, 2560))]
    frames += [frame_control(ffmpeg, 1920, 1080, chroma, depth) for chroma, depth in ((1, 10), (2, 8), (2, 10))]
    reports = []
    for base in reversed(BASES) if reverse else BASES:
        for observe in (False, True):
            m = Replay(lib, base, observe=observe)
            m.initialize()
            report = {"source": source_cases(m, reverse), "controls": perturbations(m, reverse),
                      "matrix": matrix(m, reverse)}
            sps_controls(m, frames[::-1] if reverse else frames)
            isolated = Replay(lib, base, observe=observe)
            isolated.initialize()
            report["three_two"] = compare_geometry(m, isolated, reverse)
            if reports:
                check(report, reports[0], "layout or observer changed the result")
            reports.append(report)
    return {"libmpr_sha256": lib.sha256, "layouts": BASES, "passes": len(reports), **reports[0],
            "host_frames": [dict(info, extension=ext) for _, ext, info in frames]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, default=IMAGE, help="ILCE-6400 v2.00 updater libmpr.so")
    parser.add_argument("--reverse", action="store_true", help="reverse layout and case order")
    args = parser.parse_args(argv)
    try:
        lib = ensure_ready(args.image)
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            parser.error("Install FFmpeg with libx264 (including 10-bit and 4:2:2) and put ffmpeg on PATH")
        report = verify(lib, ffmpeg, args.reverse)
    except subprocess.CalledProcessError as exc:
        parser.error(f"FFmpeg failed: {exc.stderr.decode(errors='replace').strip()}")
    except (ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
