"""Replay the ILCE-6400 v2.00 CC paths from color records to CPU stores, offline.

Python orchestrates the project's Unicorn ARM/Thumb harness and its observation hooks.
Run with python -m tools.research.avcam_cc_replay [av-cam.bin [E8146_RUN60 [E2000008_DIR]]].
No code patches, service implementations, device reads or live transports are provided.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, replace
import gc
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research._avcam_cc_oracle import (
    CORRECTION, GAINS, PRESETS, PREVIOUS, SPECIAL, Case, Tables, blend, calibrated_chroma, planes, predict, record,
)
from tools.research.avcam_image import ORIL_BASE, parse_header


DEFAULT_IMAGE = (PROJECT_ROOT / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked"
                 / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin")
MANIFEST = PROJECT_ROOT / "docs/avcam-map/denominators.json"
PARAM, TUNING, ADJUST, POINTS = 0x643349B8, 0x6442D768, 0x6442FB48, 0x64439E64
REFS = (0x64490025, 0x64490659, 0x64490CF9)
SAVED, FIRST, SECOND = 0x64407C40, 0x64350F04, 0x64354FE4
FIRST_DESC, SECOND_DESC, QUEUED = 0x6434CA54, 0x6434CC3C, 0x643B4B0C
INDEX, SLOTS, STRIDE = 0x644997D9, 0x643AE684, 0x11F0
SAMPLE, STATE, VALID = 0x643B4BFC, 0x643B4C68, 0x643B0C4C
MIRROR, REPORT_FLAG = 0x643B4800, 0x643B63D9
STAGE_TABLE, CHROMA_STAGE, LUT_STAGE = 0x6440A244, 0x6445189C, 0x6440A21C
# Private fixture addresses. Each nominal device base has only two write-only pages.
STACK, SP, RETURN = 0x17300000, 0x17307000, 0x40000000
RAM, DEV, REQUEST, WORKER, OBJECT = 0x18000000, 0x18080000, 0x18090000, 0x180A0000, 0x180A1000
BASES = (0x180B0000, 0x180D0000)
BANK, SIZE = 0x18100000, 0x654
PORT = 0xF30317E0
LANES = (0x156A4, 0x156B8, 0x156A8, 0x156B4, 0x156AC, 0x156C0, 0x156B0, 0x156BC)
LANE_PCS = (0x63CC7562, 0x63CC75EA, 0x63CC757E, 0x63CC75CE,
            0x63CC7598, 0x63CC761E, 0x63CC75B2, 0x63CC7604)
WINDOWS = ((0x17000, 300), (0x17200, 240), (0x17300, 240), (0x17400, 192),
           (0x17500, 200), (0x17600, 160), (0x17700, 160), (0x17800, 128))
REGISTER_WORDS = frozenset((0x608, 0x60C, 0x638, 0x63C, 0x644, 0x648, 0x64C, 0x658, 0x65C,
                            *range(0x680, 0x6D4, 4), *range(0xD00, 0xD48, 4)))
LUT_WORDS = frozenset(start - 0x17000 + i for start, size in WINDOWS for i in range(0, size, 4))
REGS = tuple(getattr(arm, f"UC_ARM_REG_R{i}") for i in range(13))
PC, LR, SP_REG = arm.UC_ARM_REG_PC, arm.UC_ARM_REG_LR, arm.UC_ARM_REG_SP
SENTINEL = 0xA7
# Read-only flat image by default, RX text, RW guest state. No executable fixture pages.
STATE_RANGES = (
    (0x6416F000, 0x64171000), (0x641E2000, 0x641E3000), (0x6434C000, 0x6435A000),
    (0x643AE000, 0x643B7000), (0x643CD000, 0x643D1000), (0x64407000, 0x6440C000),
    (0x64430000, 0x64431000), (0x64439000, 0x6443A000), (0x64451000, 0x64452000),
    (0x64499000, 0x6449B000), (0x644D1000, 0x644D2000), (0x645A2000, 0x645A3000),
)


def ensure_ready(path: Path = DEFAULT_IMAGE) -> bytes:
    """Authenticate the updater image. The replay needs no local index or cache."""
    if not path.is_file():
        raise FileNotFoundError(
            f"Missing ILCE-6400 2.00 av-cam.bin at {path}. Run "
            "python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe "
            f"and use {DEFAULT_IMAGE.relative_to(PROJECT_ROOT)}")
    meta = json.loads(MANIFEST.read_text(encoding="utf-8"))["meta"]
    if path.stat().st_size != int(meta["image_size"]):
        raise ValueError("Wrong ILCE-6400 updater image size")
    image = path.read_bytes()
    if sha256(image).hexdigest() != meta["image_sha256"]:
        raise ValueError("Wrong ILCE-6400 updater SHA-256")
    if parse_header(image).base != ORIL_BASE or int(meta["oril_base"], 0) != ORIL_BASE:
        raise ValueError("Wrong ORIL load base")
    return image


def check(label: str, actual, expected) -> None:
    if actual != expected:
        if isinstance(actual, bytes) and isinstance(expected, bytes):
            offset = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                          min(len(actual), len(expected)))
            raise ValueError(f"{label} differs at byte {offset:#x}")
        raise ValueError(f"{label} got {str(actual)[:160]}, expected {str(expected)[:160]}")


def pack(fmt: str, *values: int) -> bytes:
    return struct.pack("<" + fmt, *values)


def word(image: bytes, address: int) -> int:
    return struct.unpack_from("<I", image, address - ORIL_BASE)[0]


def grid_stores(tables: Tables, bank: bytes, start: int):
    """Expected Thumb stores in loop order, including both partial words."""
    for column in range(81):
        for y in range(5):
            offset = 4 * tables.permutation[81 * y + column]
            value = struct.unpack_from("<I", bank, offset)[0]
            for pc, mask in ((0x63AD04FA, 255), (0x63AD0508, 65535), (0x63AD0516, 0xFFFFFF)):
                yield pc, start + offset, 4, value & mask


def check_sources(image: bytes) -> None:
    """Check stock pointer provenance and the distinction between BSS and packaged data."""
    for slot, pointer in ((0x645A6D1C, TUNING), (0x645A7124, ADJUST), (0x645A7F58, POINTS),
                          (0x645A3CB4, PARAM), (0x645A4D64, REFS[0]), (0x645A9CD8, REFS[1]),
                          (0x645A6BA8, REFS[2]), (0x64560A98, 0x63D8F4E7), (0x64560A68, 0x63ACEC0D)):
        check(f"pointer {slot:#x}", word(image, slot), pointer)
    for address, size in ((TUNING + 0x900, 30 * 48), (0x63E696A4, 48),
                          (ADJUST + 0x30, 8), *((a, 1215) for a in REFS)):
        offset = address - ORIL_BASE
        check(f"packaged extent {address:#x}", image[offset:offset + size], bytes(size))


class WriteOnly:
    """CPU stores have an observer-owned copy. Never expose that copy to the guest."""

    def __init__(self, vm: uc.Uc, page: int, allowed: frozenset[int]):
        self.allowed = allowed
        self.data = bytearray([SENTINEL]) * 4096
        self.denied = None
        self.writes = []
        vm.mmio_map(page, 4096, self.reject, page, self.write, page)

    def reject(self, vm, offset, width, page):
        self.denied = f"Unsupported {width}-byte read at {page + offset:#x}"
        vm.emu_stop()
        # ctypes requires an integer even after emu_stop. This run cannot resume or pass.
        return 0xDEADBEEF

    def write(self, vm, offset, width, value, page):
        if width != 4 or offset not in self.allowed:
            raise ValueError(f"Unexpected {width}-byte store at {page + offset:#x}")
        self.writes.append((page + offset, value))
        struct.pack_into("<I", self.data, offset, value)


def advance(vm: uc.Uc, start: int, end: int, budget: int, sinks=()) -> None:
    """Unicorn can exhaust the count or time limit without raising UcError."""
    if not 0 < budget <= 250000:
        raise ValueError("Invalid instruction budget")
    try:
        vm.emu_start(start | 1, end, timeout=5_000_000, count=budget)
    except uc.UcError as error:
        raise ValueError(f"window {start:#x} faulted at {vm.reg_read(PC):#x}: {error}") from error
    for sink in sinks:
        if sink.denied:
            raise ValueError(sink.denied)
    check(f"endpoint from {start:#x}", vm.reg_read(PC), end)
    check("Thumb continuation", vm.reg_read(arm.UC_ARM_REG_CPSR) & 32, 32)


class Replay:
    """The control has no instruction or memory observation hooks. Both runs use the same sinks."""

    def __init__(self, image: bytes, case: Case, observed: bool):
        self.case = case
        self.observed = observed
        self.steps = 0
        self.stores: list[tuple[int, int, int, int]] = []
        self.visits: Counter[int] = Counter()
        self.digest = sha256()
        self.windows = 0
        self.longest = 0
        self.frames: list[dict] = []
        self.phase = 0
        self.valid = case.develop
        self.counter = case.counter
        self.vm = vm = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        vm.mem_map(ORIL_BASE, (len(image) + 4095) & ~4095, uc.UC_PROT_READ)
        vm.mem_write(ORIL_BASE, image)
        vm.mem_protect(ORIL_BASE, 0x810000, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        for start, end in STATE_RANGES:
            vm.mem_protect(start, end - start, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        for start, size in ((STACK, 0x8000), (RAM, 0xB0000), (BANK, 0x2000)):
            vm.mem_map(start, size, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        pages = {}
        for base in BASES:
            pages[base + 0x15000] = REGISTER_WORDS
            pages[base + 0x17000] = LUT_WORDS
        if not case.develop:
            pages[PORT & ~4095] = frozenset((PORT & 4095,))
        self.sinks = {page: WriteOnly(vm, page, words) for page, words in pages.items()}
        vm.mem_write(BANK, bytes([SENTINEL]) * 0x2000)
        vm.mem_write(STACK, b"\x95" * 0x8000)
        vm.reg_write(arm.UC_ARM_REG_CPSR, 0x33)
        vm.reg_write(arm.UC_ARM_REG_C1_C0_2, 0xF << 20)
        vm.reg_write(arm.UC_ARM_REG_FPEXC, 1 << 30)
        self.calibration()
        self.hooks = []
        if observed:
            self.hooks = [vm.hook_add(uc.UC_HOOK_CODE, self.instruction),
                          vm.hook_add(uc.UC_HOOK_MEM_WRITE, self.store)]

    def put(self, address: int, fmt: str, *values: int) -> None:
        self.vm.mem_write(address, pack(fmt, *values))

    def read(self, address: int, size: int) -> bytes:
        sink = self.sinks.get(address & ~4095)
        if sink is not None:
            offset = address & 4095
            return bytes(sink.data[offset:offset + size])
        return bytes(self.vm.mem_read(address, size))

    def get(self, address: int, fmt: str = "I") -> tuple[int, ...]:
        return struct.unpack("<" + fmt, self.read(address, struct.calcsize("<" + fmt)))

    def at(self, address: int) -> int:
        return self.get(address)[0]

    def reg(self, number: int) -> int:
        return self.vm.reg_read(REGS[number])

    def calibration(self) -> None:
        case = self.case
        self.put(PARAM + 0x326, "H", case.delay)
        self.put(PARAM + 0x400, "10H", 8000, 22000, 22000, 10000, 20000, 14000, 18000, 1500, 2000, 100)
        self.put(PARAM + 0x606, "H", 16000)
        self.put(PARAM + 0x630, "2H", 16384, 16384)
        self.put(PARAM + 0x420, "B", 11)
        self.put(PARAM + 0x428, "2B", *case.rates)
        # A separate quadratic calibration uses +0xc58 as its divisor.
        self.put(PARAM + 0xC54, "4H", 7000, 8000, 10000, 2000)
        self.put(TUNING + 0x8C, "2B", 13, 17)
        self.put(TUNING + 0x150, "18B", *case.lut_bytes)
        self.put(TUNING + 0x1010, "2h", case.q6, 117)
        self.put(TUNING + 0x1028, "8h", *GAINS, *SPECIAL)
        self.put(TUNING + 0x1040, "16h", *PRESETS[4], *PRESETS[5])
        self.put(ADJUST + 0x30, "4B4b", *CORRECTION[4:], *CORRECTION[:4])
        for row in range(30):
            self.put(TUNING + 0x900 + 48 * row, "24h", *record(row, case.bump))
        for row in range(15):
            self.put(TUNING + 0x200 + 18 * row, "9h", 1024 + row, -row - 1, 1, -7, 1040, -9, 2, 3, 1019)
        for index, address in enumerate(REFS):
            self.put(address, "1215b", *planes(index))
        if case.mirror_flag is not None:
            self.put(REPORT_FLAG, "B", case.mirror_flag)
            self.put(MIRROR + 0x6A, "8h", *PREVIOUS)
        self.put(STATE + 0x24, "2B", 255, 255)
        self.put(STATE + 0x6B8, "I", BANK)

    def objects(self, address: int) -> None:
        case = self.case
        self.put(address + 0x7C8, "B", case.alternate)
        for index, base in zip((0, 2), BASES, strict=True):
            self.put(address + 0x478 + 12 * index, "I", base if case.chroma_object else 0)
            self.put(address + 0x358 + 12 * index, "I", base if case.grid_object else 0)

    def run(self, start: int, end: int, registers: dict[int, int], budget: int = 20000) -> None:
        """Each window has a fresh caller frame. All guest records survive between windows."""
        vm = self.vm
        for index, reg in enumerate(REGS):
            vm.reg_write(reg, registers.get(index, 0x87000000 + 4 * index))
        vm.reg_write(SP_REG, SP)
        vm.reg_write(LR, RETURN | 1)
        before = self.steps
        advance(vm, start, end, budget, self.sinks.values())
        if end == RETURN:
            check("return SP", vm.reg_read(SP_REG), SP)
            for i in range(4, 12):
                check(f"preserved r{i}", self.reg(i), registers.get(i, 0x87000000 + 4 * i))
        self.longest = max(self.longest, self.steps - before)
        self.windows += 1
        self.digest.update(pack("17I", *(vm.reg_read(r) for r in (*REGS, SP_REG, LR, PC, arm.UC_ARM_REG_CPSR))))

    def store(self, vm, access, address, width, value, data) -> None:
        if not STACK <= address < STACK + 0x8000:
            event = vm.reg_read(PC), address, width, value & ((1 << (8 * width)) - 1)
            if address >= 0xF0000000:
                check("observed port store", event, (0x63B2DFC8, PORT, 4, 0x643B2C18))
            if address < POINTS + 24 and POINTS < address + width:
                raise ValueError("Coordinate input modified")
            self.stores.append(event)

    def instruction(self, vm, pc, width, data) -> None:
        self.steps += 1
        self.visits[pc] += 1
        if pc == 0x63D8FEC6:
            root, bundle = self.reg(0), self.reg(1)
            flags, history = self.get(root, "2I")
            check("mode object", history, self.history)
            check("mirror record", self.at(bundle + 8), MIRROR)
            check("record alias", self.at(bundle + 12), history + 0x14)
            check("working state", self.at(bundle + 16), STATE)
            if self.case.held:
                check("carried terms", self.get(history + 0x4A, "8h"), PREVIOUS)
            check("selector input", self.get(flags + 0x28, "8B"),
                  (self.case.color_code, self.case.strength, self.case.saturation & 255,
                   self.case.pp_saturation & 255, self.case.hue & 255,
                   self.case.contrast & 255, self.case.still_space, self.case.movie_space))
            check("path", self.read(flags + 1, 1), bytes([self.case.develop]))
            check("scene input", self.get(flags + 0x17, "B"), (self.case.scene,))
            check("profile override", self.get(flags + 0xB8, "B"),
                  (self.case.pp - 11 if 12 <= self.case.pp <= 20 else 0,))
            check("report flag", self.get(flags + 3, "B"), (self.case.mirror_flag or 0,))
            check("hold predicate", self.read(flags + 0x42, 1), bytes([self.case.held]))
            check("bank input", self.read(flags + 0x222, 1), bytes([self.case.bank]))
        elif pc == 0x63AD232E:
            check("calculator selector", self.reg(0), self.expected.header[1])
            check("packed xy", self.reg(1), self.expected.xy[0] | self.expected.xy[1] << 16)
            self.temporary = self.reg(2)
        elif pc == 0x63AD54DA:
            row = self.expected.header[1]
            check("selected record", self.reg(5), 0x63E696A4 if row == 30 else TUNING + 0x900 + 48 * row)
        elif pc == 0x63AD2332:
            check("calculator result", self.get(self.temporary, "8h"), self.expected.calculated)
            check("returned cross factor", self.reg(0), self.expected.factors[-1])
        elif pc == 0x63AD25E2:
            check("after mode", self.get(self.temporary, "8h"), self.expected.adjusted)
        elif pc == 0x63D8FED8:
            check("consumer result", self.get(self.history + 0x4A, "8h"), self.expected.published)
        elif pc == 0x63AE9004:
            check("compact source", self.reg(1), self.history + 2 * (self.visits[pc] - 1))
        elif pc == 0x63D9302C:
            check("stage source", self.reg(2), self.compact + 2 * (self.visits[pc] - 1))
        elif pc == 0x63CC778E:
            check("writer input", self.reg(1), self.chroma)
        elif pc == 0x63BEA654:
            check("grid stage input", self.reg(3), self.lut)
        elif pc == 0x63CC5CD4:
            check("grid transfer pointer", self.at(self.reg(1) + 4), BANK + self.case.bank * SIZE)
        elif pc == 0x63CC5B84:
            i = self.visits[pc] - 1
            check("fragment base", self.reg(0), BASES[bool(self.case.alternate)])
            check("fragment index", self.reg(1), i)
            check("fragment source", self.reg(2), BANK + self.case.bank * SIZE + sum(n for _, n in WINDOWS[:i]))
        elif pc in (0x63AD6A94, 0x6393FF0C, 0x63C01DEE):
            raise ValueError(f"Unexpected diagnostic at {pc:#x}, LR={vm.reg_read(LR):#x}")

    def inputs(self, *, fresh: bool = False) -> None:
        """Set up the input records, optionally leaving both slots and coordinates empty."""
        c = self.case
        if not fresh:
            self.put(SAVED + 0x10C, "I", 1)
            self.put(POINTS, "12H", *c.xy, 12123, 12789, 15234, 16543, 21234, 19876, 16001, 16002, 16587, 16172)
            prior = SLOTS + STRIDE * c.start_slot + 0x234 + 0xC8
            self.put(prior, "B", 4)
            self.put(prior + 0x4A, "8h", *PREVIOUS)
        self.put(INDEX, "B", c.start_slot)
        self.put(SAMPLE + 0xE62, "B", c.counter)
        self.put(FIRST + 0x2D44, "B", c.tag)
        self.put(FIRST + 0x3EF4, "8I", *(RAM + 0x10000 * i for i in range(8)))
        self.put(WORKER + 0x5A4, "3I", WORKER + 0x800, OBJECT, OBJECT + 0x1000)
        self.put(WORKER + 0x820, "I", 1)
        self.objects(OBJECT)
        self.settings()
        self.run(0x63D3D11E, RETURN, {0: FIRST, 1: FIRST_DESC})
        self.run(0x63BEAA94, RETURN, {})
        check("chroma stage pointer", self.at(STAGE_TABLE + 12), CHROMA_STAGE)
        check("LUT stage pointer", self.at(STAGE_TABLE + 20), LUT_STAGE)

    def settings(self, stl_mov_select: int = 0) -> None:
        """Run registered handlers and copy the saved settings into the first snapshot."""
        c = self.case
        self.put(SAVED + 6, "H", c.frame)
        commands = (
            (0x401D, 0x64577518, {8: c.scene, 9: stl_mov_select}),
            (0x4039, 0x64577718, {8: c.color}),
            (0x403A, 0x64577728, {8: c.contrast}),
            (0x403B, 0x64577738, {8: c.saturation}),
            (0x404E, 0x645777D8, {8: c.movie_space}),
            (0x4051, 0x64577808, {8: c.still_space}),
            (0x4066, 0x64577968, {8: c.pp, 9: c.level, 0x15: c.pp_saturation, 0x16: c.hue}),
        )
        for i, (command, slot, fields) in enumerate(commands):
            request = REQUEST + 0x100 * i
            for offset, value in fields.items():
                self.put(request + offset, "B", value & 255)
            check("command id", self.at(slot), command)
            handler = self.at(slot + 4)
            check("Thumb handler", handler & 1, 1)
            self.run(handler & ~1, RETURN, {0: request})
            check("setter return", self.reg(0), 1)
        self.run(0x639220A0, 0x639220C8, {})
        check("first snapshot", self.read(FIRST, 0x948), self.read(SAVED, 0x948))

    def bind_slot(self, slot: int) -> None:
        self.run(0x63925B5C, 0x63925B84, {})
        check("current slot", self.at(FIRST + 0x3F00), slot)
        check("descriptor compact record", self.at(FIRST_DESC + 0x98), slot + 0x234)

    def callback(self, iteration: int, *, before_report: bool = False) -> None:
        """One callback and the separate VD and SetDevPrm consumer windows in the same VM."""
        current = self.case.start_slot ^ (iteration & 1)
        self.bind_slot(SLOTS + STRIDE * current)
        self.run(0x639295B8, 0x639295DA, {})
        check("second snapshot", self.read(SECOND, 0x948), self.read(FIRST, 0x948))
        self.run(0x63929692, 0x63ACE5BA, {})
        check("descriptor transfer", self.read(QUEUED, 188), self.read(SECOND_DESC, 188))
        check("descriptor input", self.at(QUEUED), SECOND)
        entry = self.reg(1)
        check("callback pointer", entry, 0x63ACE525)
        slot = SLOTS + STRIDE * (current ^ 1)
        self.compact = slot + 0x234
        self.history = self.compact + 0xC8
        self.chroma, self.lut = CHROMA_STAGE, LUT_STAGE
        if before_report:
            self.run(entry & ~1, 0x63AEA094, {}, 250000)
            return
        if self.case.mirror_flag is not None:
            self.run(entry & ~1, 0x63D8FED8, {}, 250000)
            return
        # The callback runs uninterrupted, stopping before its final external continuation.
        self.run(entry & ~1, 0x63ACE55A, {}, 250000)
        check("callback SP", self.vm.reg_read(SP_REG), SP)
        check("slot flip", self.read(INDEX, 1), bytes([current ^ 1]))
        self.bind_slot(slot)
        self.run(0x63925DEE, 0x63925E10, {})
        check("stage descriptor", self.reg(5), FIRST_DESC)
        self.run(0x63903666, 0x63903672, {5: FIRST_DESC, 7: WORKER})

    def directories(self, source: int) -> None:
        """Construct two local IFD inputs. Payload extents are fixture capacities."""
        self.put(source + 0x65F8, "I", RAM + 0x73000)
        for directory, slot, tags in (
            (RAM + 0x20000, 0x6600, (0x9408, 0x9409, 0x9410, 0x2010, 0xB051, 0xB054)),
            (RAM + 0x50000, 0x65FC, (0x2000, 0xB020, 0xB029, 0x2005, 0xB021, 0xB022,
                                     0x112, 0x115, 0x2014, 0x2026, 0x202B)),
        ):
            self.put(source + slot, "I", directory)
            self.put(directory, "I", len(tags))
            for i, tag in enumerate(tags):
                if tag in (0x9408, 0x9409, 0x9410, 0x2010):
                    count = 0x2000
                elif tag == 0xB020:
                    count = 16
                else:
                    count = 2 if tag in (0x2014, 0x2026) else 1
                offset = 0x1000 + i * 0x2000 if count > 1 else 0
                self.put(directory + 4 + 12 * i, "HHII", tag, 7 if count > 2 else 4, count, offset)
        self.put(0x643B0A64 + 0x32DC + 0x3E8, "B", 1)

    def develop(self) -> None:
        """One continuous original caller prefix, including preparation and both submitters."""
        c = self.case
        source = DEV + 0x20
        self.compact = DEV + 0x4030 + 0x290
        self.history = self.compact + 0xC4
        self.chroma = DEV + 0x4030 + 0x190 + 0x98
        self.lut = DEV + 0x4030 + 0x190 + 0xD0
        self.put(source, "H", c.frame)
        self.put(source + 0xA4, "I", c.scene)
        self.put(source + 0xEC, "Ibb", c.color, c.contrast, c.saturation)
        self.put(source + 0xF8, "2I", c.movie_space, c.still_space)
        self.put(source + 0x134, "IB", c.pp, c.level)
        self.put(source + 0x14A, "bb", c.pp_saturation, c.hue)
        # Activate only coordinate contributor 9 with a nonzero weight of 16.
        self.put(self.history + 0x244, "H", 1)
        self.put(PARAM + 0x6C2, "H", 255)
        self.put(PARAM + 0x6F8, "HHBBBBHH", 100, 200, 128, 128, 255, 4, *c.xy)
        self.directories(source)
        self.objects(source + 0x9B0)
        if c.mirror_flag is not None:
            # Separate argument window after SetDevelopParam's optional entry log.
            self.run(0x63ACD2DE, 0x63D8FED8, {5: source, 6: DEV + 0x4030, 7: 0, 8: 0}, 250000)
            return
        self.run(0x63D36E48, 0x63D36EAC, {0: DEV, 1: c.bank_flag}, 250000)
        check("develop caller SP", self.vm.reg_read(SP_REG), SP - 0x50)
        check("coordinate contributions", self.get(RAM + 0x21000 + 0x23C, "12I"),
              tuple(16 if i == 9 else 0 for i in range(12)))
        check("develop coordinates", self.get(self.history + 0x29C, "2H"), c.xy)

    def check_stores(self, built: bool, submitted: bool, bank: bytes, converted: int, tables: Tables) -> None:
        """Check dynamic call sites, the ordered copies, and every bank word."""
        c = self.case
        for pc in (0x63D8FEC6, 0x63AD4418, 0x63AD2178, 0x63AD232E, 0x63AD2332,
                   0x63AD25E2, 0x63D8FED8, 0x63AD2E3C, 0x63AD0FC8, 0x63AD136C, 0x63D90122,
                   0x63AD380C, 0x63AE8FD8, 0x63D93020, 0x63D9307C, 0x63BED060, 0x63BEA654):
            check(f"visits to {pc:#x}", self.visits[pc], 1)
        check("vector source count", self.visits[0x63AD54DA], 1 + self.expected.expanded)
        check("single Q6", self.visits[0x63AD3B1C], int(c.scene == 23))
        check("four Q6", self.visits[0x63AD3B44], int(c.scene == 27))
        check("mode 3 calibration", self.visits[0x63AD3BB0], int(self.expected.expanded))
        if c.scene == 26 and not c.develop:
            for pc, address in ((0x63AF07A0, 0x643B5A8A), (0x63AEE366, self.history + 0x248)):
                check("mode 3 gate", [s for s in self.stores if s[0] == pc],
                      [(pc, address, 2, 256 * self.expected.expanded)])
        check("primary copy", self.visits[0x63AD2C76], int(not c.held))
        check("secondary copy", self.visits[0x63AD2CE2], 0)
        check("compact source loads", self.visits[0x63AE9004], 8)
        check("stage source loads", self.visits[0x63D9302C], 8)
        check("coefficient writer", self.visits[0x63CC778E], int(c.chroma_object))
        check("builder", self.visits[0x63AD0930], int(built))
        check("packer", self.visits[0x63AD04DC], 405 * int(built))
        check("expansion", self.visits[0x63AD049C], 2 * converted * int(built))
        check("compression", self.visits[0x63AD0460], 2 * converted * int(built))
        check("bank transfer", self.visits[0x63CC5CD4], int(submitted))
        check("fragment calls", self.visits[0x63CC5B84], 8 * int(submitted))

        def writes(start, end):
            return [s for s in self.stores if s[1] < end and start < s[1] + s[2]]

        lanes = self.expected.published
        # The callback first copies the previous slot, including the old vector.
        primary = self.history + 0x4A
        copied = writes(primary, primary + 16)
        if not c.develop:
            # Five aligned words overlap this unaligned 16-byte history slice.
            check("previous slot copy", [(pc, a - primary, n) for pc, a, n, _ in copied[:5]],
                  [(0x63AB80CC if i < 2 else 0x63AB80D4, 4 * i - 2, 4) for i in range(5)])
            copied = copied[5:]
        check("ordered effective values", copied, [] if c.held else [
            (0x63D8FB90 + 4 * i, primary + 2 * i, 2, n & 65535) for i, n in enumerate(lanes)])
        for address, pc in ((self.compact + 0x2E, 0x63AE900A), (self.chroma, 0x63D9302E)):
            check(f"ordered publication at {pc:#x}", [s for s in self.stores if s[0] == pc],
                  [(pc, address + 2 * i, 2, n & 65535) for i, n in enumerate(lanes)])
        base = BASES[bool(c.alternate)]
        check("ordered signed stores", writes(base + 0x156A4, base + 0x156C4),
              [(pc, base + off, 4, n & 0xFFFFFFFF)
               for pc, off, n in zip(LANE_PCS, LANES, lanes, strict=True)] if c.chroma_object else [])
        start = BANK + c.bank * SIZE
        expected = list(grid_stores(tables, bank, start)) if built else []
        check("ordered grid assembly", writes(BANK, BANK + 0x2000), expected)
        expected = []
        if c.grid_object:
            expected.append((0x63CC5B64, base + 0x15D40, 4, 0))
        if submitted:
            expected.append((0x63CC5B64, base + 0x15D40, 4, 1))
            source = iter(struct.unpack("<405I", bank))
            for offset, length in WINDOWS:
                for i in range(0, length, 4):
                    expected.append((base + offset + i, 4, next(source)))
            expected.append((0x63CC5B64, base + 0x15D40, 4, 0))
        transfers = [(pc, address, width, value) if address == base + 0x15D40 else (address, width, value)
                     for pc, address, width, value in self.stores
                     if address == base + 0x15D40 or base + 0x17000 <= address < base + 0x18000]
        check("ordered transfer", transfers, expected)

    def verify_frame(self, iteration: int, tables: Tables) -> None:
        c, pred = self.case, self.expected
        out = self.history + 0x14
        check("path mode", self.read(self.history + 3, 1), bytes([2 if c.develop else 1]))
        check("CC header", self.get(out, "5B"), pred.header)
        check("weights", self.get(out + 0x46, "5H"), pred.factors)
        check("effective terms", self.get(out + 0x36, "8h"), pred.published)
        check("compact terms", self.get(self.compact + 0x2E, "8h"), pred.published)
        check("stage terms", self.get(self.chroma, "8h"), pred.published)
        check("reference", self.at(out + 0x64), REFS[c.lut_mode & 15])
        check("type and ConvSD", self.get(out + 0x68, "2B"), (1, int(c.convert)))
        if not c.develop:
            check("Q16 history", self.get(STATE + 4, "8i"), pred.history)
            match = c.tag == self.counter and self.counter != 255
            self.counter = self.counter + 1 if self.counter < 254 else 0
            check("counter and comparison", self.get(SAMPLE + 0xE62, "2B"), (self.counter, int(match)))
            if self.phase == 2 and match:
                self.phase = 3
                self.valid = True
            elif self.phase < 2:
                self.phase += 1
            check("LUT phase", self.get(STATE + 0x27, "B"), (self.phase,))
        check("bank valid", self.get(VALID, "4B"), tuple(int(i == c.bank and self.valid) for i in range(4)))
        check("LUT enable", self.get(out + 12, "B"), (int(self.valid),))
        built = c.develop or iteration == 1
        request = c.develop or self.phase == 2
        submitted = request and c.grid_object
        pointer = BANK + c.bank * SIZE if request else 0
        for address, offset in ((out, 0x14), (self.compact, 0xAC), (self.lut, 0x14)):
            check(f"LUT pointer and request at {address:#x}", self.get(address + offset, "IB"),
                  (pointer, int(request)))
        bank, converted = tables.bank(c)
        blank = bytes([SENTINEL]) * 4096
        expected = bytearray(blank * 2)
        if c.develop or iteration >= 1:
            expected[c.bank * SIZE:(c.bank + 1) * SIZE] = bank
        check("four banks and guards", self.read(BANK, len(expected)), bytes(expected))
        base = BASES[bool(c.alternate)]
        for offset, value in zip(LANES, pred.published, strict=True):
            check(f"shadow +{offset:#x}", self.read(base + offset, 4),
                  pack("i", value) if c.chroma_object else blank[:4])
        other = BASES[not c.alternate]
        for offset in (0x15000, 0x17000):
            check("inactive object", self.read(other + offset, 4096), blank)
        fragments = bytearray(blank)
        if c.grid_object and (c.develop or iteration >= 1):
            start = 0
            for offset, length in WINDOWS:
                pos = offset - 0x17000
                fragments[pos:pos + length] = bank[start:start + length]
                start += length
        check("eight windows and gaps", self.read(base + 0x17000, 4096), bytes(fragments))
        if self.observed:
            self.check_stores(built, submitted, bank, converted, tables)
        self.frames.append(dict(terms=self.get(self.chroma, "8h"), header=self.get(out, "5B"),
                                factors=self.get(out + 0x46, "5H"), matrix=self.get(out + 0x50, "9h"),
                                output=hex(out), phase=self.phase, enable=self.valid, request=request,
                                bank=c.bank, built=built, submitted=submitted,
                                converted=converted if built else 0,
                                grid_sha256=sha256(self.read(pointer, SIZE)).hexdigest() if built else None))
        if c.scene == 26:
            gate, = self.get(self.history + 0x248, "H")
            check("mode 3 input", gate, 256 * pred.expanded)
            self.frames[-1]["gate"] = gate
            if not c.develop:
                self.frames[-1]["history"] = self.get(STATE + 4, "8i")

    def verify_mirror(self) -> None:
        """Stop at the consumer return, before any subsequent matrix or LUT work."""
        copied = self.case.develop and bool(self.case.mirror_flag)
        lanes = self.expected.published
        check("primary terms", self.get(self.history + 0x4A, "8h"), lanes)
        mirror = self.get(MIRROR + 0x6A, "8h")
        check("secondary terms", mirror, lanes if copied else PREVIOUS)
        if self.observed:
            check("secondary BL", self.visits[0x63AD2CE2], int(copied))
            check("secondary stores", [s for s in self.stores if MIRROR + 0x6A <= s[1] < MIRROR + 0x7A],
                  [(0x63D8FB90 + 4 * i, MIRROR + 0x6A + 2 * i, 2, n & 65535)
                   for i, n in enumerate(lanes)] if copied else [])
        self.frames.append(dict(endpoint=hex(self.vm.reg_read(PC)), copied=copied, mirror=mirror))

    def snapshot(self, *, port_writes: int | None = None) -> None:
        for lo, hi in STATE_RANGES:
            self.digest.update(self.read(lo, hi - lo))
        base = BASES[bool(self.case.alternate)]
        for start, length in ((RAM, 0xB0000), (STACK, 0x8000), (BANK, 0x2000),
                              (base + 0x15000, 4096), (base + 0x17000, 4096)):
            self.digest.update(self.read(start, length))
        for sink in self.sinks.values():
            self.digest.update(pack("I", len(sink.writes)))
            for address, value in sink.writes:
                self.digest.update(pack("2I", address, value))
        if not self.case.develop:
            count = len(self.frames) if port_writes is None else port_writes
            check("port writes", self.sinks[PORT & ~4095].writes, [(PORT, 0x643B2C18)] * count)

    def execute(self, tables: Tables) -> tuple[list[dict], str]:
        try:
            if not self.case.develop:
                self.inputs()
            for iteration in range(self.case.passes):
                self.expected = predict(self.case, iteration)
                self.visits.clear()
                self.stores.clear()
                if self.case.develop:
                    self.develop()
                else:
                    self.callback(iteration)
                if self.observed:
                    check("write-only port", [s for s in self.stores if s[1] >= 0xF0000000],
                          [] if self.case.develop else [(0x63B2DFC8, PORT, 4, 0x643B2C18)])
                if self.case.mirror_flag is None:
                    self.verify_frame(iteration, tables)
                else:
                    self.verify_mirror()
                self.snapshot()
            return self.frames, self.digest.hexdigest()
        finally:
            for hook in self.hooks:
                self.vm.hook_del(hook)


def replay(image: bytes, tables: Tables, case: Case) -> dict:
    observed = Replay(image, case, True)
    frames, digest = observed.execute(tables)
    control = Replay(image, case, False)
    check("hook-free windows", control.execute(tables), (frames, digest))
    return dict(case=asdict(case), frames=frames, state_sha256=digest, windows=observed.windows,
                instructions=observed.steps, longest_window=observed.longest)


def cases():
    """Directed contrasts. Only the repeated callbacks share a VM within a case."""
    for develop in (False, True):
        route = "develop" if develop else "callback"
        base = Case(develop=develop)
        for color in range(28):
            yield f"{route}/color/{color}", replace(base, color=color)
        for pp in range(1, 23):
            yield f"{route}/profile/{pp}", replace(base, color=0, pp=pp, level=3)
        for frame in (0x40B, 0x40C, 0x40D, 0x40E):
            yield f"{route}/frame/{frame:x}", replace(base, frame=frame)
        for scene in (23, 26, 27):
            yield f"{route}/scene/{scene}", replace(base, scene=scene)
        for q6 in (0, -73):
            yield f"{route}/gain/{q6}", replace(base, scene=23, q6=q6)
        for x, y in ((17300, 8000), (18311, 9999), (19400, 12500), (19200, 14264),
                     (16384, 16000), (18000, 17000), (13000, 19000), (15000, 19500),
                     (16000, 21976), (16000, 21977), (16000, 22000)):
            yield f"{route}/xy/{x}/{y}", replace(base, xy=(x, y))
        built = replace(base, passes=1 if develop else 2)
        for name, changes in (
            ("controls", dict(saturation=2, pp_saturation=4, hue=-2, contrast=-1)),
            ("negative", dict(saturation=-3, pp_saturation=-7, hue=3, contrast=3)),
            ("clip", dict(saturation=7, pp_saturation=26, hue=-24, contrast=-3)),
            ("still-space", dict(still_space=1)), ("still-other", dict(still_space=2)),
            ("movie-space", dict(movie_space=1)),
            ("override", dict(pp=12, level=3, hue=2)), ("held", dict(frame=0x40D, hue=2)),
            ("alternate", dict(alternate=1)), ("alternate-other", dict(alternate=2)),
            ("no-chroma", dict(chroma_object=False)), ("no-grid", dict(grid_object=False)),
        ):
            yield f"{route}/{name}", replace(built, **changes)
        point = replace(built, xy=(19400, 12500))
        yield f"{route}/term/reference", point
        for term in range(24):
            yield f"{route}/term/{term}", replace(point, bump=term)
        for level in (*range(10), 255):
            for lut in (2, 0x12):
                yield f"{route}/grid/{level}/{lut}", replace(built, pp=3, level=level, lut=lut)
    for slot in (0, 1):
        for tag in (0, 2, 3, 255):
            yield f"callback/tags/{slot}/{tag}", Case(start_slot=slot, tag=tag, passes=4)
    for counter, tag in ((253, 0), (254, 1), (255, 255)):
        yield f"callback/wrap/{counter}", Case(counter=counter, tag=tag, passes=3)
    for delay, passes in ((0, 2), (1, 3), (2, 13), (3, 5)):
        yield f"callback/delay/{delay}", Case(scene=26, delay=delay, passes=passes)
    for rates in ((0, 0), (30, 30), (60, 120)):
        yield f"callback/rates/{rates[0]}", Case(scene=26, delay=1, rates=rates, passes=3)
    for flag in (1, 2):
        yield f"develop/bank/{flag}", Case(develop=True, bank_flag=flag)
    for path in ("callback", "develop"):
        for flag in (0, 1, 2, 255):
            yield f"{path}/mirror/{flag}", Case(develop=path == "develop", mirror_flag=flag)


def contrasts(results: dict) -> dict:
    """Require the single-input experiments to distinguish the committed hypotheses."""
    def last(name):
        return results[name]["frames"][-1]

    changes = {}
    for path in ("callback", "develop"):
        baseline = last(f"{path}/term/reference")
        differences = []
        for i in range(24):
            probe = last(f"{path}/term/{i}")
            for key in ("header", "matrix", "factors", "grid_sha256"):
                check(f"{path} term {i} {key}", probe[key], baseline[key])
            delta = [v - b for v, b in zip(probe["terms"], baseline["terms"], strict=True)]
            check(f"{path} term {i} response", [j for j, d in enumerate(delta) if d], [i % 8])
            differences.append(delta[i % 8])
        changes[path] = differences
    check("matched chroma responses", changes["callback"], changes["develop"])
    for level in (*range(10), 255):
        plain = last(f"callback/grid/{level}/2")["grid_sha256"]
        for lut in (2, 18):
            check("matched plain grid", last(f"develop/grid/{level}/{lut}")["grid_sha256"], plain)
        if last(f"callback/grid/{level}/18")["grid_sha256"] == plain:
            raise ValueError(f"Conversion control at level {level} did not distinguish the banks")
    return changes


def verify(path: Path) -> dict:
    image = ensure_ready(path)
    check_sources(image)
    tables = Tables.from_image(image)
    results = {}
    for name, case in cases():
        try:
            results[name] = replay(image, tables, case)
        except ValueError as error:
            raise ValueError(f"{name} {error}") from error
        # ctypes callbacks hold cycles until Python collects them. Bound native VM retention.
        if len(results) % 8 == 0:
            gc.collect()
    frames = [frame for result in results.values() for frame in result["frames"] if "built" in frame]
    check("source after replay", ensure_ready(path), image)
    return dict(image_sha256=sha256(image).hexdigest(), cases=len(results), frames=len(frames),
                windows=sum(r["windows"] for r in results.values()),
                longest_window=max(r["longest_window"] for r in results.values()),
                built=sum(f["built"] for f in frames), submitted=sum(f["submitted"] for f in frames),
                converted=sum(f["converted"] for f in frames), term_deltas=contrasts(results), results=results)


# Optional E8146 experiment. Only these data fields and scalar settings enter a
# fresh updater VM. Neither the VM nor the numerical model receives a RAM image.
CAPTURES = {
    "preview60": "5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6",
    "rec60a": "98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1",
    "rec60b": "ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d",
}
FRAME_CACHE, COORD_HISTORY = 0x643B45A0, 0x643B61F4
CALIBRATION_FIELDS = (
    *((PARAM + off, size) for off, size in (
        (0, 1), (5, 4), (0xA, 5), (0xF, 1), (0x10, 4), (0x290, 4), (0x30A, 2), (0x400, 20), (0x420, 1),
        (0x428, 2), (0x431, 1), (0x448, 4), (0x604, 4), (0x630, 4), (0x690, 1), (0x694, 4),
        (0x6A1, 3), (0x6A7, 1), (0x6B0, 24), (0x6D0, 8), (0x6EF, 1), (0x6F8, 8), (0x700, 4),
        (0x740, 16), (0x76F, 1), (0x900, 11), (0x910, 9), (0x920, 2), (0x980, 12), (0xC54, 8))),
    *((TUNING + off, size) for off, size in (
        (0x8C, 2), (0x100, 4), (0x108, 1), (0x10D, 1), (0x115, 1), (0x11A, 1),
        (0x140, 2), (0x150, 18), (0x1E0, 1), (0x1E2, 1), (0x1E4, 2), (0x200, 15 * 18),
        (0x481, 1), (0x560, 6), (0x578, 6), (0x660, 2), (0x668, 2), (0x700, 16),
        (0x720, 16), (0x7C0, 16), (0x7E0, 16), (0x900, 30 * 48))),
    (ADJUST + 0x30, 8), *((a, 1215) for a in REFS),
)
# Both slots, independent of the sampled index and the three descriptor pointers.
MEASUREMENTS = (
    (STATE, 52), (COORD_HISTORY, 64), (VALID, 4), (LUT_STAGE, 18), (LUT_STAGE + 0x14, 5),
    (CHROMA_STAGE, 16),
    *((c + off, n) for c in (SLOTS + 0x234, SLOTS + STRIDE + 0x234) for off, n in (
        (0x2E, 16), (0x99, 18), (0xAC, 5), (0xC8, 0x84), (0xC8 + 0x244, 12),
        (0xC8 + 0x29C, 0x44), (0xC8 + 0x510 + 0x23C, 84))),
)
# A separate follow-up after the 829-byte comparison. Keep the original ranges fixed.
COUNTDOWN_FIELDS = ((COORD_HISTORY + 0xE6, 3),
                    *((slot + 0x2FC + 0x2E0, 3) for slot in (SLOTS, SLOTS + STRIDE)))


def read_capture(directory: Path, name: str) -> bytes:
    path = directory / f"{name}.bin"
    if not path.is_file():
        raise FileNotFoundError(f"Missing E8146 capture at {path}. Supply the archived run60 directory "
                                "as the second argument. These historical snapshots cannot be regenerated.")
    check(f"{name} capture size", path.stat().st_size, 24 << 20)
    data = path.read_bytes()
    check(f"{name} SHA-256", sha256(data).hexdigest(), CAPTURES[name])
    return data


def field(data: bytes, address: int, size: int) -> bytes:
    start = address - ORIL_BASE
    if start < 0 or size < 0 or start + size > len(data):
        raise ValueError(f"Out-of-range capture field at {address:#x}")
    return data[start:start + size]


def capture_settings(data: bytes) -> tuple[Case, int]:
    """Cross-check the saved commands against both snapshots, before any emulation."""
    def setting(offset, fmt="I"):
        source = field(data, SAVED + offset, struct.calcsize("<" + fmt))
        for base in (FIRST, SECOND):
            check(f"setting +{offset:#x}", field(data, base + offset, len(source)), source)
        return struct.unpack("<" + fmt, source)[0]

    frame, = struct.unpack("<H", field(data, SECOND + 6, 2))
    check("snapshot frame code", field(data, FIRST + 6, 2), pack("H", frame))
    check("steady frame cache", field(data, FRAME_CACHE, 2), pack("H", frame))
    case = Case(frame=frame, color=setting(0x634), scene=setting(0x13C), pp=setting(0x19C),
                level=setting(0x1A0, "B"), contrast=setting(0x638, "b"), saturation=setting(0x639, "b"),
                pp_saturation=setting(0x1B2, "b"), hue=setting(0x1B3, "b"),
                still_space=setting(0x644), movie_space=setting(0x640))
    check("E8146 ordinary path", (case.color, case.scene, case.pp, case.level, case.contrast,
          case.saturation, case.pp_saturation, case.hue, case.still_space, setting(0x10C), setting(0x24)),
          (0, 0, 0, 8, 0, 0, 0, 0, 0, 0, 0))
    return case, setting(0x140)


@dataclass(frozen=True)
class Prediction:
    records: bytes
    terms: bytes
    bank: bytes
    row: int
    reference: int
    countdown: bytes

    def changes(self, other: Prediction) -> tuple[int, int, int]:
        def count(a, b, size):
            check("comparison size", len(a), len(b))
            return sum(a[i:i + size] != b[i:i + size] for i in range(0, len(a), size))

        return (count(self.records, other.records, 1), count(self.terms, other.terms, 2),
                count(self.bank, other.bank, 4))


class CaptureReplay(Replay):
    """Cold preview startup, then a separate steady input with the same generated history."""

    def __init__(self, image: bytes, fields: dict[int, bytes], preview: Case,
                 recording: tuple[Case, int], observed: bool):
        self.fields, self.recording = fields, recording
        self.instructions: set[tuple[int, int]] = set()
        self.select = 0
        super().__init__(image, preview, observed)

    def calibration(self) -> None:
        for address, size in MEASUREMENTS + COUNTDOWN_FIELDS:
            check(f"empty target {address:#x}", self.read(address, size), bytes(size))
        for address, size in CALIBRATION_FIELDS:
            data = self.fields[address]
            check("calibration size", len(data), size)
            self.vm.mem_write(address, data)
        self.put(STATE + 0x6B8, "I", BANK)

    def instruction(self, vm, pc, width, data) -> None:
        super().instruction(vm, pc, width, data)
        self.instructions.add((pc, width))
        if pc == 0x63D8FEC6:
            check("stl_mov_select", self.read(self.at(self.reg(0)) + 0x18, 1), bytes([self.select]))
            check("callback mode", self.read(self.history + 3, 1), bytes([1 - self.select]))
            check("input tag", self.read(self.at(self.reg(0)) + 0x218, 1), self.read(FIRST + 0x2D44, 1))
        elif pc == 0x63AF209C:
            check("initializer calibration", self.reg(6), PARAM)
        elif pc == 0x63AF2AB2:
            check("fallback base", self.at(self.reg(6) + 12), self.history + 0x29C)
        elif pc == 0x63AD22EA:
            check("coordinate base", self.reg(7), self.history)
        elif pc == 0x63AD55D0:
            check("matrix source", self.reg(9), TUNING + 0x200 + 18 * self.expected.header[0])
        elif pc in (0x63AD3992, 0x63AD39A4):
            check("LutMode source", self.reg(3), TUNING)
        elif pc == 0x63AE97D8:
            raise ValueError("Unexpected frame-change report")

    def predictions(self, tables: Tables) -> tuple[bytes, int]:
        fields = self.fields
        lut = fields[TUNING + 0x150][8 * self.select]
        self.case = replace(self.case, lut=lut)
        self.expected = calibrated_chroma(self.select, lut, fields[PARAM + 0x604], fields[PARAM + 0x400],
                                          fields[TUNING + 0x900], fields[ADJUST + 0x30])
        # Test uniqueness after selecting the row independently from the command.
        adj = struct.unpack("<4B4b", fields[ADJUST + 0x30])
        candidates = struct.iter_unpack("<24h", fields[TUNING + 0x900])
        check("unique calculated vector", [i for i, row in enumerate(candidates)
              if blend(row, adj[4:] + adj[:4], self.expected.factors) == self.expected.calculated],
              [self.expected.header[1]])
        matrices = list(struct.iter_unpack("<9h", fields[TUNING + 0x200]))
        check("unique input matrix", matrices.count(matrices[self.expected.header[0]]), 1)
        return tables.bank(self.case, struct.unpack("<1215b", fields[REFS[lut & 15]]))

    def verify_pass(self, number: int, phase: int, bank: bytes, converted: int,
                    tables: Tables, prefix: bool) -> None:
        h, o, pred = self.history, self.history + 0x14, self.expected
        compact = number > 2 or (number == 2 and bool(self.fields[PARAM + 0xF][0] & 0x20))
        point = pack("2H", *pred.xy)
        check("coordinate histories", self.read(COORD_HISTORY, 64), pack("2I", *(x << 16 for x in pred.xy)) * 8)
        check("fallback point", self.read(h + 0x2C4, 4), point)
        check("snapshot selector", self.at(SECOND + 0x140), self.select)
        if self.observed:
            check("initializer", self.visits[0x63AF209C], int(number == 1))
            check("color dispatch", self.visits[0x63D8FEC6], int(number > 1))
            check("compact copy", self.visits[0x63AE900A], 8 * compact)
            if number == 2:
                check("startup copy gate", self.visits[0x63AE9F76], 1)
                check("startup compact BL", self.visits[0x63AE9FA4], int(compact))
        if number > 1:
            match = number >= 3 and self.read(FIRST + 0x2D44, 1)[0] == number - 3
            check("tag counter and match", self.get(SAMPLE + 0xE62, "2B"), (number - 2, int(match)))
            check("fresh coordinate contributions", self.read(h + 0x510 + 0x23C, 12 * 4), bytes(48))
            for offset in (0x2C8, 0x2D4):
                check("fallback and total weight", self.at(h + offset), self.fields[PARAM + 0x6A1][0] << 4)
            for offset in (0x29C, 0x2A0, 0x2B0):
                check("effective coordinate", self.read(h + offset, 4), point)
            check("header", self.get(o, "5B"), pred.header)
            check("weights", self.get(o + 0x46, "5H"), pred.factors)
            check("published", self.get(o + 0x36, "8h"), pred.published)
            check("Q16", self.get(STATE + 4, "8i"), pred.history)
            offset = 18 * pred.header[0]
            check("matrix", self.read(o + 0x50, 18), self.fields[TUNING + 0x200][offset:offset + 18])
            check("reference", self.at(o + 0x64), REFS[self.case.lut & 15])
            check("type and ConvSD", self.get(o + 0x68, "2B"), (1, int(self.case.convert)))
            check("grid route", self.read(o + 0xF, 1), bytes([self.select]))
            if self.observed:
                check("ordered Q16 stores", [s for s in self.stores if STATE + 4 <= s[1] < STATE + 36],
                      [(0x63AD2696 + i * 4, STATE + 4 + i * 4, 4, v & 0xFFFFFFFF)
                       for i, v in enumerate(pred.history)])
                for pc in (0x63AE7748, 0x63ACFE46, 0x63AD007E, 0x63AF2AB2, 0x63AF2B50,
                           0x63AD22EA, 0x63AD3AE0, 0x63AD55D0,
                           0x63AD3992 if self.select else 0x63AD39A4):
                    check(f"source witness {pc:#x}", self.visits[pc], 1)
        terms = pack("8h", *pred.published) if compact else bytes(16)
        check("compact chroma", self.read(self.compact + 0x2E, 16), terms)
        route = bytes([1 - self.select if compact else 0])
        check("inverted compact grid route", self.read(self.compact + 0xA7, 1), route)
        if prefix:
            check("prior grid stage at report", self.read(LUT_STAGE + 0xE, 1), b"\x01")
            check("new frame at report", self.get(self.reg(8) + 0x14, "H"), (0x404,))
            check("prior frame cache", self.get(FRAME_CACHE, "H"), (0x405,))
            check("unflipped slot", self.get(INDEX, "B"), (1,))
            return
        built = number == 3 or (number == 9 and self.select == 1)
        requested = phase == 2
        check("chroma stage", self.read(CHROMA_STAGE, 16), terms)
        check("grid stage route", self.read(LUT_STAGE + 0xE, 1), route)
        check("grid phase", self.get(STATE + 0x27, "B"), (phase,))
        check("valid banks", self.get(VALID, "4B"), (int(number >= 5), 0, 0, 0))
        check("enable", self.get(o + 12, "B"), (int(number >= 5),))
        for address in (o + 0x14, self.compact + 0xAC, LUT_STAGE + 0x14):
            check("grid staging", self.get(address, "IB"), (BANK if requested else 0, int(requested)))
        if built:
            check("packed bank", self.read(BANK, SIZE), bank)
        if self.observed and compact:
            self.check_stores(built, requested, bank, converted, tables)

    def verify_countdown(self, number: int) -> None:
        # The first comparison sees the initialized pair versus an empty filtered
        # pair on call 2 and reloads its counter. The other two start decrementing.
        xy_limits = self.fields[PARAM + 0x740]
        delays = (xy_limits[12], xy_limits[14], self.fields[PARAM + 0x76F][0])
        ages = (max(0, number - 2), number - 1, number - 1)
        remaining = bytes(max(0, d - a) for d, a in zip(delays, ages, strict=True))
        flags = bytes(a > d for d, a in zip(delays, ages, strict=True))
        check("coordinate countdown", self.read(COORD_HISTORY + 0xE6, 3), remaining)
        check("coordinate flags", self.read(self.history + 0x2E0, 3), flags)
        if number == 1:
            check("empty filtered pair", self.at(self.history + 0x2A0), 0)
        if self.observed and number > 1:
            check("first counter reload", self.visits[0x63AF3518], int(number == 2))
            for pc in (0x63AF351E, 0x63AF35AC, 0x63AF3612):
                check(f"coordinate flag store {pc:#x}", self.visits[pc], 1)

    def experiment(self, tables: Tables, control: str) -> tuple[list[Prediction], str]:
        self.inputs(fresh=True)
        bank, converted = self.predictions(tables)
        # Constructed tag schedule. The first match enables the bank, the next
        # one reopens the comparator. A steady input then keeps phase zero.
        phases = [0, 1, 2, 2, 3, 0, 0]
        if control == "fixed_tag":
            phases[5:] = [3, 3]
        else:
            phases.extend([0] * 5 if control in ("frame_only", "neither") else [1, 2, 3, 0, 0])
        if control == "paired":
            phases.extend([0] * (53 - len(phases)))  # Let both slots receive the final flag.
        predictions = []
        written = set()
        for number, phase in enumerate(phases, 1):
            prefix = number == 8 and control == "frame_change"
            if number == 8:
                self.case, self.select = self.recording
                if control in ("frame_only", "neither"):
                    self.select = 0
                if control in ("selector_only", "neither"):
                    self.case = replace(self.case, frame=0x405)
                self.settings(self.select)
                if not prefix:
                    # The steady recording case starts with the measured frame cache.
                    self.put(FRAME_CACHE, "H", self.case.frame)
                bank, converted = self.predictions(tables)
            if number in (6, 10, 11) and control != "fixed_tag":
                self.put(FIRST + 0x2D44, "B", number - 3)
            self.visits.clear()
            self.stores.clear()
            self.callback(number - 1, before_report=prefix)
            self.verify_pass(number, phase, bank, converted, tables, prefix)
            if control == "paired":
                self.verify_countdown(number)
                if self.observed:
                    for _, address, size, _ in self.stores:
                        written.update(range(address, address + size))
            self.snapshot(port_writes=number + 1)
            if number == 8:
                check("prior bank before rebuild", self.read(BANK, SIZE), predictions[0].bank)
            if prefix:
                check("unchanged stage before report", self.read(CHROMA_STAGE, 16), predictions[0].terms)
                break
            if number in (7, 12, 53):
                if control == "paired" and self.observed:
                    untouched = {a + i for a, n in MEASUREMENTS for i in range(n)} - written
                    check("unchanged zero bytes", untouched, {STATE + 2, STATE + 3, VALID + 1, VALID + 2, VALID + 3})
                predictions.append(Prediction(b"".join(self.read(a, n) for a, n in MEASUREMENTS),
                                              self.read(CHROMA_STAGE, 16), self.read(BANK, SIZE),
                                              self.expected.header[1], self.case.lut & 15,
                                              b"".join(self.read(a, n) for a, n in COUNTDOWN_FIELDS)))
        return predictions, self.digest.hexdigest()


def capture_trial(image, tables, calibration, preview, recording, control):
    fields = calibration.copy()
    if control in ("initializer", "contributor"):
        address = PARAM + (0x604 if control == "initializer" else 0x700)
        x, y = struct.unpack("<2H", fields[address])
        fields[address] = pack("2H", x - 1024, y)
    elif control == "delayed_copy":
        fields[PARAM + 0xF] = bytes([fields[PARAM + 0xF][0] & ~0x20])
    elif control == "convert":
        modes = fields[TUNING + 0x150]
        fields[TUNING + 0x150] = bytes([modes[0] | 16]) + modes[1:]

    def run(observed):
        trial = CaptureReplay(image, fields, preview, recording, observed)
        try:
            result = trial.experiment(tables, control)
            return result, trial.windows, trial.longest, trial.instructions
        finally:
            for hook in trial.hooks:
                trial.vm.hook_del(hook)

    (predictions, digest), windows, longest, instructions = run(True)
    (plain, plain_digest), plain_windows, _, _ = run(False)
    check("hook-free windows", (plain_windows, plain_digest), (windows, digest))
    if plain != predictions:
        raise ValueError(f"{control} differs without observation hooks")
    return predictions, dict(state_sha256=digest, windows=windows, longest_window=longest), instructions


# E2000008. Six fixed QMP extents in capture order. No guest address is followed.
GRID_SAMPLE = struct.Struct(f"<300s132s132s25sI{4 * SIZE}s")
GRID_PA, GRID_VA, CAMPIG = 0x16C8AB20, 0x76C8AB20, 0xF3000000
GRID_RUNS = ("control1", "control2", "pc1", "watch1", "flow1")
GRID_ROLES = {"preview": "preview60", "previewB": "preview60", "recA": "rec60a", "recB": "rec60b"}
GRID_SAMPLE_SHA = "3cddf728685f9fb0744266ac17fa9bbd7222fbbb78c620a4da038f6862f9ceed"
GRID_TRACE_SHA = "8f63c91043680b2a9429e2e531c1a37eab2340911d144d91d3bc160eb9acd1b0"


def check_grid_sample(packet: bytes, capture: bytes, prediction: Prediction) -> None:
    """Compare both producers and the shared stage against the already verified E8146 state."""
    check("QMP sample size", len(packet), GRID_SAMPLE.size)
    resources, first, second, stage, pointer, banks = GRID_SAMPLE.unpack(packet)
    for offset in (0, 0x120):
        check("acquisition state", resources[offset:offset + 12], field(capture, 0x641E395C + offset, 12))
    for slot, data in enumerate((first, second)):
        check(f"color slot {slot}", data, field(capture, SLOTS + slot * STRIDE + 0x2FC, 132))
    check("grid stage", stage, field(capture, LUT_STAGE, 25))
    check("allocation pointer", pointer, GRID_VA)
    check("packed grid", banks[:SIZE], prediction.bank)
    check("other three banks", banks[SIZE:], bytes(3 * SIZE))


def compare_grid_layers(tables: Tables, preview: bytes, recording: bytes) -> dict:
    """Post hoc relation between the two packed grids, independent of any pixel model."""
    check("grid lengths", (len(preview), len(recording)), (SIZE, SIZE))
    for offset in (0, 1, 3):
        check("non-Y byte", preview[offset::4], recording[offset::4])

    def luma(bank):
        return [((bank[4 * p + 2] & 127) ^ 64) - 64 for p in tables.permutation]

    a, b = luma(preview), luma(recording)
    check("lowest layer", a[:81], b[:81])
    delta = [y - x for x, y in zip(a[81:162], b[81:162], strict=True)]
    raw = [v - delta[i % 81] for i, v in enumerate(b[162:])]
    check("upper three layers", a[162:], [max(-64, v) for v in raw])
    return dict(changed_columns=81 - delta.count(0), delta_range=[min(delta), max(delta)],
                clipped=sum(v < -64 for v in raw))


def check_grid_traffic(events, tables: Tables, calibration: dict[int, bytes],
                       before: Prediction, after: Prediction) -> dict:
    """Compare the pinned v7 trace by stream. Poll coalescing can delay a CPU's last event."""
    sources, stores, copies, ports = [], [], [], []
    loaded = {REFS[p.reference]: bytearray() for p in (before, after)}
    path, builders = [], []
    for event in events:
        if event["type"] == "probe_hit":
            # Use the configured instruction VA. regs.pc can be the translation block start.
            site = int(event["va"], 16)
            if site == 0x63ACFAE8:
                path = [int(event["regs"][reg], 16) for reg in ("r6", "r3")]
            elif site in (0x63D8FEC6, 0x63AD0FC8, 0x63AD0930):
                path.append(int(event["regs"]["lr"], 16))
                if site == 0x63AD0930:
                    builders.append(tuple(path))
            continue
        check("trace record type", event["type"], "mem")
        pc, va, pa, value = (int(event[k], 16) for k in ("pc", "va", "pa", "val"))
        access = (event["rw"], event["size"], event["repeat"], event["dev"])
        if GRID_PA <= pa < GRID_PA + 4 * SIZE:
            check("DMM mapping", va - pa, GRID_VA - GRID_PA)
            check("DMM word", access[1:], (4, 1, "RAM"))
            if access[0] == "W":
                stores.append((pc, va, 4, value))
            else:
                check("DMM copy direction", access[0], "R")
                copies.append((va, value))
        elif (ref := next((a for a in loaded if a <= va < a + 1215), None)) is not None:
            check("reference mapping", (va - pa, *access[2:]), (0x60000000, 1, "RAM"))
            if access[0] == "R":
                check("reference load width", access[1], 1)
                sources.append((pc, va, value))
            else:
                i = len(loaded[ref])
                writer = (0x60258C70, 0x60258C74, 0x60258C7C)[i] if i < 3 else 0x60258E74
                check("reference copy", (access[0], va, pc, access[1]), ("W", ref + i, writer, 1 if i < 3 else 4))
                loaded[ref].extend(value.to_bytes(access[1], "little"))
        elif va >= CAMPIG:
            check("CamPig access", (va, *access), (pa, "W", 4, 1, "cxd90045.campig"))
            ports.append((va - CAMPIG, value))

    check("grid builder callers", builders, [(2, 0x63D8F5A3, 0x63D8F5E9, 0x63D8FEE9, 0x63AD10AF),
                                            (5, 0x63D8F4E7, 0x63D8F539, 0x63D8FEE9, 0x63AD10AF)])
    loads, assembly, reads, writes = [], [], [], []
    # Counts in watch1, including startup. Only the first issue of each vector uploads a grid.
    for pred, count in ((before, 84), (after, 173)):
        ref = REFS[pred.reference]
        check("reference written during boot", bytes(loaded[ref]), calibration[ref])
        for column in range(81):
            for y in range(5):
                for plane, pc in enumerate((0x63AD0E66, 0x63AD0E76, 0x63AD0E7E)):
                    i = 405 * plane + 81 * y + column
                    loads.append((pc, ref + i, calibration[ref][i]))
        assembly.extend(grid_stores(tables, pred.bank, GRID_VA))
        words = struct.unpack("<405I", pred.bank)
        reads.extend((GRID_VA + 4 * i, word) for i, word in enumerate(words))
        setup = [(a, v & 0xFFFFFFFF) for a, v in zip(LANES, struct.unpack("<8h", pred.terms), strict=True)]
        setup.append((0x15D40, 0))
        writes.extend(setup)
        writes.append((0x15D40, 1))
        source = iter(words)
        for start, size in WINDOWS:
            writes.extend((start + i, next(source)) for i in range(0, size, 4))
        writes.append((0x15D40, 0))
        writes.extend(setup * (count - 1))
    check("reference loads", sources, loads)
    check("ordered DMM stores", stores, assembly)
    check("DMM copy reads", copies, reads)
    check("chroma and grid writes", ports, writes)
    return dict(reference_loads=len(sources), bank_stores=len(stores), copy_reads=len(copies),
                campig_writes=len(ports))


def verify_grids(directory: Path, captured, tables, calibration, before, after) -> dict:
    """Keep the new samples on the comparison side of the original replay."""
    def read(path, size):
        if not path.is_file():
            raise FileNotFoundError(f"Missing {path}. Supply the archived E2000008 directory as argument three.")
        check(f"{path.name} size", path.stat().st_size, size)
        return path.read_bytes()

    packets = {(run, role): read(directory / run / f"{role}.bin", GRID_SAMPLE.size)
               for run in GRID_RUNS for role in GRID_ROLES}
    check("QMP samples SHA-256", sha256(b"".join(packets.values())).hexdigest(), GRID_SAMPLE_SHA)
    trace = read(directory / "watch1/tcg.jsonl", 10_354_094)
    check("TCG trace SHA-256", sha256(trace).hexdigest(), GRID_TRACE_SHA)
    for (_, role), packet in packets.items():
        name = GRID_ROLES[role]
        check_grid_sample(packet, captured[name], before if name == "preview60" else after)
    traffic = check_grid_traffic(map(json.loads, trace.splitlines()), tables, calibration, before, after)
    return dict(samples=len(packets), samples_sha256=GRID_SAMPLE_SHA, trace_sha256=GRID_TRACE_SHA,
                matched_bank_bytes=len(packets) * SIZE, **traffic,
                layers=compare_grid_layers(tables, before.bank, after.bank))


def verify_captures(path: Path, directory: Path, grids: Path | None = None) -> dict:
    image = ensure_ready(path)
    check_sources(image)
    tables = Tables.from_image(image)
    captured = {name: read_capture(directory, name) for name in CAPTURES}
    preview, recording, held = map(capture_settings, captured.values())
    check("recording inputs", recording, held)
    check("mode pair", (preview[0].frame, preview[1], recording[0].frame, recording[1]), (0x405, 0, 0x404, 1))
    check("other settings", replace(preview[0], frame=recording[0].frame), recording[0])
    calibration = {a: field(captured["preview60"], a, n) for a, n in CALIBRATION_FIELDS}
    for data in captured.values():
        for address, size in CALIBRATION_FIELDS:
            check(f"shared calibration at {address:#x}", field(data, address, size), calibration[address])
    check("two coordinate candidates", calibration[PARAM + 0x604], calibration[PARAM + 0x700])
    nonzero = [len(calibration[a]) - calibration[a].count(0) for a in (TUNING + 0x900, *REFS)]
    check("nonzero calibration and planes", nonzero, [870, 507, 520, 679])

    predictions, receipts = {}, {}
    instructions = set()
    for control in ("paired", "neither", "selector_only", "frame_only", "frame_change", "fixed_tag",
                    "initializer", "contributor", "delayed_copy", "convert"):
        predictions[control], receipts[control], spans = capture_trial(
            image, tables, calibration, preview[0], recording, control)
        instructions.update(spans)
        gc.collect()
    before, after, settled = predictions["paired"]
    # Each triplet counts differing record bytes, chroma halfwords and packed grid words.
    check("color after coordinate countdown", settled.changes(after), (0, 0, 0))
    check("preview to recording", after.changes(before), (100, 8, 276))
    check("no input change", predictions["neither"][1].changes(before), (0, 0, 0))
    check("selector alone vs recording", predictions["selector_only"][1].changes(after), (4, 0, 0))
    check("frame alone vs recording", predictions["frame_only"][1].changes(after), (96, 8, 276))
    check("phase without second match", predictions["fixed_tag"][0].changes(before), (1, 0, 0))
    check("conversion control", predictions["convert"][0].changes(before), (4, 0, 400))
    for i, reference in enumerate((before, after)):
        check("shift P+0x604", predictions["initializer"][i].changes(reference), (72, 6, 0))
        for control in ("contributor", "delayed_copy"):
            check(control, predictions[control][i].changes(reference), (0, 0, 0))

    samples = {}
    for name, data in captured.items():
        # Host-only comparison after execution. Never map or run captured code.
        for pc, width in instructions:
            check(f"{name} instruction {pc:#x}", field(data, pc, width), field(image, pc, width))
        pred = before if name == "preview60" else after
        measured = b"".join(field(data, a, n) for a, n in MEASUREMENTS)
        check(f"{name} held-out fields", pred.records, measured)
        check(f"{name} settled flags", settled.countdown, b"".join(field(data, a, n) for a, n in COUNTDOWN_FIELDS))
        check("bank pointer outside capture", word(data, STATE + 0x6B8), GRID_VA)
        if pred.bank in data:
            raise ValueError("Unexpected complete bank in capture")
        slots = [SLOTS + 0x234, SLOTS + STRIDE + 0x234]
        samples[name] = dict(capture_sha256=CAPTURES[name], matched_bytes=len(measured),
                             chroma_and_matrix_row=pred.row, grid_reference=pred.reference,
                             records_sha256=sha256(measured).hexdigest(),
                             chroma_sha256=sha256(pred.terms).hexdigest(),
                             replay_bank_sha256=sha256(pred.bank).hexdigest(),
                             index=field(data, INDEX, 1)[0], descriptor_slots=[
                                 slots.index(word(data, a + 0x98)) for a in (FIRST_DESC, SECOND_DESC, QUEUED)])
        check(f"{name} after replay", read_capture(directory, name), data)
    check("updater after replay", ensure_ready(path), image)
    compared = len({pc + i for pc, width in instructions for i in range(width)})
    result = dict(image_sha256=sha256(image).hexdigest(), nonzero_bytes=nonzero,
                  instruction_bytes_compared=compared, samples=samples, trials=receipts)
    if grids is not None:
        result["qemu_grids"] = verify_grids(grids, captured, tables, calibration, before, after)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=DEFAULT_IMAGE)
    parser.add_argument("e8146_run60", nargs="?", type=Path,
                        help="Use the three pinned run60 QEMU captures for the E2000004 comparison")
    parser.add_argument("e2000008_dir", nargs="?", type=Path,
                        help="Also compare the pinned E2000008 RAM samples and CPU trace")
    args = parser.parse_args(argv)
    try:
        result = (verify(args.image) if args.e8146_run60 is None else
                  verify_captures(args.image, args.e8146_run60, args.e2000008_dir))
    except (OSError, ValueError) as error:
        # A failed comparison must not print captured vectors or tables.
        print(error if args.e8146_run60 is None else str(error).partition(" got ")[0], file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
