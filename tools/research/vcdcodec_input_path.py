"""Replay the ILCE-6400 2.00 encoder input contract across ARM and the VCD.

Python harness glue for Unicorn and the existing CXD instruction hooks.
The two CPUs run separately. The VCD initializes and operates its own
message queues. No instruction is patched and no video data is mapped.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import struct
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research import cxd_mips32_isa as cxd
from tools.research.vcdcodec_mips_replay import AVCAM_SHA256, VCD_SHA256

DEFAULT_DEV = PROJECT_ROOT / "firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev"
AV_BASE = 0x635C6000
AVC_ROWS = 0x63E24648
ROW_SIZE = 0x64
# (compress, chroma, depth) inputs to the original ARM code, indexed by
# predicted InputFormat. They are fixture choices, not a camera mode list.
SELECTORS = ((2, 0, 0), (2, 0, 1), (3, 0, 1), (1, 0, 0), (0, 1, 0), (0, 1, 1), (0, 0, 0))
ALIGN = (32, 32, 32, 64, 2, 2, 2)
SOURCES = (0x16010000, 0x16120000, 0x16230000, 0x16340000)
POISON = 0xA5C3E187


class Mismatch(ValueError):
    """The input, execution boundary, or measured result violated the contract."""


def check(label, actual, expected):
    if actual != expected:
        raise Mismatch(f"{label}: got {actual!r}, expected {expected!r}")


def _pinned(path: Path, size: int, digest: str) -> bytes:
    if not path.is_file():
        raise Mismatch(
            f"Missing {path}. Extract ILCE6400V200.exe into a fresh firmware tree with "
            "python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe "
            "or specify --avcam and --vcd from an existing extraction."
        )
    data = path.read_bytes()
    check(f"{path.name} bytes", len(data), size)
    check(f"{path.name} SHA-256", hashlib.sha256(data).hexdigest(), digest)
    return data


def ensure_ready(avcam: Path, vcd: Path) -> tuple[bytes, bytes]:
    """Both existing E0887 pins are mandatory before either emulator is built."""
    return _pinned(avcam, 16_674_456, AVCAM_SHA256), _pinned(vcd, 5_445_340, VCD_SHA256)


def up(value, step):
    return ((value + step - 1) // step) * step


def word(data, offset=0):
    return struct.unpack_from("<I", data, offset)[0]


@dataclass(frozen=True)
class Blocks:
    """Only guest-produced bytes or explicitly named control inputs."""

    start: bytes
    picture: bytes

    @property
    def baseband(self):
        return self.start[8:0x88]

    @property
    def stream(self):
        return self.start[0x88:0x248]

    @property
    def params(self):
        return self.picture[0xC:0x4C]

    def control(self, *, base=None, stream=None, slots=None):
        """Vary RAM arguments independently. Never modify the mapped images."""
        start, pic = bytearray(self.start), bytearray(self.picture)
        for offset, value in (base or {}).items():
            start[8 + offset] = value
        for offset, value in (stream or {}).items():
            start[0x88 + offset] = value
        if slots is not None:
            struct.pack_into("<4I", pic, 0xC, *slots)
        return Blocks(bytes(start), bytes(pic))


class ArmProducer:
    """Run the updater's row search and both parameter producers."""

    CTX, KEY, START, PIC, DESC = 0x21000000, 0x21010000, 0x21011000, 0x21012000, 0x21013000
    SP, RETURN = 0x2101FFE0, 0x21017000
    SFMC, ARG, IMAGE, INFO = 0x21020000, 0x21021000, 0x21022000, 0x21024000
    BEFORE_SETTING_READ = 0x639C89CE

    def __init__(self, image):
        self.image = image
        self.cpu = cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        cpu.mem_map(AV_BASE, up(len(image), 4096), uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        cpu.mem_write(AV_BASE, image)
        # Initialized logger singleton flag in BSS. Leave logging masks clear.
        check("logger BSS", word(image, 0x64386FAC - AV_BASE), 0)
        cpu.mem_write(0x64386FAC, struct.pack("<I", 1))
        cpu.mem_map(self.CTX, 0xB0000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        # SFMC object, request and two resource descriptors. All are RAM
        # fixtures. The resource getters and the diagnostic path run normally.
        for address, value in ((self.SFMC, self.SFMC + 0x800), (self.SFMC + 0x800, self.SFMC + 0x850),
                               (self.SFMC + 4, self.INFO), (self.ARG + 4, self.ARG + 0x100),
                               (self.INFO + 0x88 + 0x84830, self.CTX + 0x15000),
                               (self.INFO + 0x88 + 0x8483C, self.CTX + 0x16000)):
            cpu.mem_write(address, struct.pack("<I", value))
        cpu.mem_write(self.SFMC + 0x3E9, b"\x01")
        self.writes = []
        cpu.hook_add(uc.UC_HOOK_MEM_WRITE, self._record, begin=self.START, end=self.PIC + 0x20B)

    def _record(self, cpu, access, addr, size, value, user):
        self.writes.append((cpu.reg_read(arm.UC_ARM_REG_PC), addr, size, value))

    def _call(self, pc, *args, end=RETURN, limit=20_000):
        cpu = self.cpu
        for i in range(13):
            cpu.reg_write(arm.UC_ARM_REG_R0 + i, args[i] if i < len(args) else 0)
        cpu.reg_write(arm.UC_ARM_REG_SP, self.SP)
        cpu.reg_write(arm.UC_ARM_REG_LR, self.RETURN | 1)
        cpu.emu_start(pc | 1, end, count=limit)
        check(f"ARM {pc:#x} exit", cpu.reg_read(arm.UC_ARM_REG_PC), end)
        if end == self.RETURN:
            check("ARM stack", cpu.reg_read(arm.UC_ARM_REG_SP), self.SP)
        return cpu.reg_read(arm.UC_ARM_REG_R0)

    def sfmc(self, comp, depth, geometry):
        """Stop at the real start sender with its 0x74-byte argument in r1."""
        w, h, x, y, pitch = geometry
        cpu = self.cpu
        cpu.mem_write(self.IMAGE + 0x18, struct.pack("<10H", pitch, h + y, x, y, w, h, x, y, w, h))
        cpu.mem_write(self.IMAGE + 0x2F, bytes([comp]))
        cpu.mem_write(self.IMAGE + 0x36, bytes([depth]))
        # Poison the output area so an unchanged zero cannot pass for a store.
        cpu.mem_write(self.SP - 0xC0 + 0x24, b"\xA5" * 0x74)
        self._call(0x6367644C, self.SFMC, self.ARG, 0, self.IMAGE, end=0x636764D4)
        pointer = cpu.reg_read(arm.UC_ARM_REG_R1)
        check("SFMC request pointer", pointer, self.SP - 0xC0 + 0x24)
        request = bytes(cpu.mem_read(pointer, 0x74))
        check("SFMC image parameters", struct.unpack_from("<6H", request, 0x2C),
              (pitch, h + y, x, y, w, h))
        check("SFMC depth, compression and chroma", struct.unpack_from("<3I", request, 0x40),
              (int(depth != 0), comp if comp in (1, 2, 3) else 0, 0))
        return request

    def produce(self, row, fmt, *, geometry=None, selectors=None, coding=None, yc_request=None):
        """Select with the six table keys, never install a row pointer."""
        cpu = self.cpu
        cpu.mem_write(self.CTX, bytes(0x20000))
        self.writes.clear()
        address = AVC_ROWS + row * ROW_SIZE
        record = self.image[address - AV_BASE:address - AV_BASE + ROW_SIZE]
        key = bytearray(0x88)
        for dst, src in ((8, 4), (0x14, 0), (0x18, 8), (0x1C, 16), (0x20, 12), (0x34, 20)):
            key[dst:dst + 4] = record[src:src + 4]
        # CodingStr is a separate open argument, not one of the lookup keys.
        coding = word(record, 16) if coding is None else coding
        struct.pack_into("<I", key, 0x24, coding)
        cpu.mem_write(self.KEY, bytes(key))
        self._call(0x639C8AF8, self.CTX, self.KEY)
        check("lookup", word(cpu.mem_read(self.CTX + 0x7E0, 4)), address)

        w, h = struct.unpack_from("<HH", record, 4)
        w, h, x, y, pitch = geometry or (w, h, 0, 0, up(w, 64))
        if yc_request is not None:
            check("YC request size", len(yc_request), 0x74)
            check("no lower-level overrides", selectors, None)
            request = yc_request
        else:
            comp, chroma, depth = selectors if selectors is not None else SELECTORS[fmt]
            request = self.sfmc(comp, depth, (w, h, x, y, pitch))
            if selectors is not None or chroma != 0:
                # Explicit lower-level parameter controls, including formats
                # 4 and 5. The SFMC caller above never produces chroma one.
                request = request[:0x40] + struct.pack("<3I", depth, comp, chroma) + request[0x4C:]
        return self.start_picture(record, fmt, request, (w, h, x, y, pitch), coding, 1 - word(record, 0x10))

    def copy_request(self, request):
        self.cpu.mem_write(self.KEY, request)
        self._call(0x63D56170, self.CTX, self.KEY)

    def start_picture(self, record, fmt, request, geometry, coding, scan):
        """Continue from an existing guest lookup, including a fallback row."""
        cpu = self.cpu
        w, h, x, y, pitch = geometry
        self.copy_request(request)
        check("start block copy", cpu.mem_read(self.CTX + 0x76C, 0x74) == request, True)
        cpu.mem_write(self.CTX + 0x7F0, struct.pack("<I", 30))  # picture timing fixture
        # The caller clears the output at 0x639cfa66. A valid start stops
        # before the external read. Error arms must return without the store.
        end = self.RETURN if fmt is None else self.BEFORE_SETTING_READ
        result = self._call(0x639C7F3C, self.CTX, self.START, end=end)
        stores = [(pc, size, value) for pc, addr, size, value in self.writes if addr == self.START + 0x50]
        if fmt is None:
            check("ARM rejected selector", (result, stores), (0, []))
            return None
        check("ARM format store", stores, [(0x639C803A, 1, fmt)])
        start = bytes(cpu.mem_read(self.START, 0x248))
        check("ARM geometry", struct.unpack_from("<BBxx5I", start, 8),
              (scan, int(bool(x or y)), x, y, w, h, pitch))
        check("ARM format, type, coding", (start[0x50], start[0x88], start[0x8A]), (fmt, 1, 1 - coding))
        check("AVC profile, level, chroma, depth", start[0x9F:0xA3], record[0x25:0x29])

        # Two distinguishable descriptor tokens, no mapped source pixels.
        for i in range(2):
            cpu.mem_write(self.DESC + i * 0x100 + 8, struct.pack("<QIII", 11 + i, SOURCES[2*i], 0, i))
        self._call(0x63D5690C if scan else 0x63D568C8, self.CTX, self.PIC,
                   self.DESC, 0 if scan else self.DESC + 0x100)
        picture = bytes(cpu.mem_read(self.PIC, 0x20C))
        token_stores = [(pc, addr - self.PIC, size) for pc, addr, size, _ in self.writes
                        if addr < self.PIC + 28 and addr + size > self.PIC + 12]
        check("ARM token stores", token_stores, [(0x63D56934, 12, 4)] if scan else
              [(0x63D56904, 12, 4), (0x63D56908, 20, 4)])
        check("ARM picture slots", struct.unpack_from("<4I", picture, 12),
              (SOURCES[0], 0, 0 if scan else SOURCES[2], 0))
        return Blocks(start, picture)


def recording_width(w, flag):
    """Predict the two u16 width helpers selected before the recording pin."""
    if flag and not ((w + 127) & 0x300):
        return ((w + 895) & 0xFC00) + 128
    return up(w, 64) & 0xFFFF


class RecordingPin(ArmProducer):
    """Follow a recording sequence window through a serialized YC descriptor."""

    SP = 0x21048000
    ROW, READY = 0x64359A44, 0x643599FC  # slot 1
    BSS = (0x64359000, 0x64493000, 0x6434B000, 0x64333000, 0x643CD000, 0x64330000, 0x6442E000)
    PROFILE_OFFSETS = (0x94, 0x70, 0x70, 0x340, 0x28C, 0x28C, 0x31C, 0x70)

    def __init__(self, image):
        super().__init__(image)
        cpu = self.cpu
        for page in self.BSS:
            cpu.mem_protect(page, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        check("packaged YC bank", bytes(cpu.mem_read(self.READY, 4)) + bytes(cpu.mem_read(self.ROW, 60)),
              bytes(64))
        cpu.mem_map(0x21200000, 0xD0000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        cpu.hook_add(uc.UC_HOOK_MEM_WRITE, self._record, begin=self.ROW, end=self.ROW + 59)
        self.pointers = []
        for pc in (0x6369EDAC, 0x63C3A4C6, 0x6367644C, 0x63673F74):
            cpu.hook_add(uc.UC_HOOK_CODE, self._pass, begin=pc, end=pc)
        cpu.hook_add(uc.UC_HOOK_CODE, self._pass, begin=0x63D3B4B4, end=0x63D3B4B4)

    def _pass(self, cpu, pc, size, data):
        reg = arm.UC_ARM_REG_R1 if pc in (0x63D3B4B4, 0x63673F74) else arm.UC_ARM_REG_R3
        self.pointers.append((pc, cpu.reg_read(reg)))

    def select_profile(self, cfg, owner, detail, w, h, mode, key):
        """Run the StaticSetInfo and ImageParam_Sync windows on the same bank."""
        cpu = self.cpu
        got = 0x645A21E4
        bank = word(cpu.mem_read(got + 0x17B4, 4))
        check("YC profile bank", bank, 0x64330A94)
        # Enter after the external setting reads. SP+0x30 is zero.
        cpu.mem_write(self.SP + 0x2C, struct.pack("<I", got))
        cpu.mem_write(0x6442ECA8, bytes([key]))
        for offset in range(0x70, 0x364, 0x24):
            cpu.mem_write(bank + offset + 0x14, b"\xA5")
        self._call(0x638EE430, 0, 0, 0, 0, bank, end=0x638EE914)
        flags = [cpu.mem_read(bank + off + 0x14, 1)[0] for off in range(0x70, 0x364, 0x24)]
        check("all 21 profile flags", flags, [int(key != 2), *([1] * 13), 0, 0, 0, 0, 1, 1, 0])
        cpu.mem_write(owner + 0x10, struct.pack("<I", detail + 0x280))
        cpu.mem_write(owner + 0x48, struct.pack("<I", detail + 0x400))
        cpu.mem_write(detail + 0x634, struct.pack("<HH", w, h))
        cpu.mem_write(detail + 0x685, bytes([mode]))
        cpu.mem_write(detail + 0x74, struct.pack("<I", 4))
        cpu.mem_write(cfg + 0x140, b"\xA5")
        self._call(0x638F7D1A, 0, 0, 0, 0, cfg, owner, got, end=0x638F839E)
        record = bank + self.PROFILE_OFFSETS[mode]
        check("profile passed to setter", self.pointers, [(0x63D3B4B4, record)])
        self.pointers.clear()
        flag = int(mode in (0, 6) or (mode in (1, 2, 7) and key != 2))
        check("profile flag", cpu.mem_read(record + 0x14, 1)[0], flag)
        check("sequence flag", cpu.mem_read(cfg + 0x140, 1)[0], flag)
        sizes = ((1920, 1080), (1024, 684), (640, 480), (640, 480), (1280, 852), (1600, 1066))
        expected = {0x94: (3840, 2160), 0x70: sizes[key], 0x28C: (720, 480)}.get(record - bank, (1920, 1080))
        check("profile extent", cpu.mem_read(record, 4), struct.pack("<HH", *expected))
        check("copied profile extent", cpu.mem_read(cfg + 0x168, 4), cpu.mem_read(record, 4))
        check("input extent", cpu.mem_read(cfg + 0x14E, 4), struct.pack("<HH", w, h))
        return flag

    def request(self, w, h, flag, *, kind=0, prior=0, override=(0, 0), enabled=True, complete=True,
                profile=None):
        cpu = self.cpu
        cfg, owner, detail, handle = 0x21030000, 0x21031000, 0x21032000, 0x21033000
        tags, pins, info, slot = 0x21034000, 0x21035000, 0x21038000, 0x21039000
        timing, link, state = 0x2103A000, 0x2103B000, 0x2103C000
        for page in self.BSS:
            cpu.mem_write(page, self.image[page - AV_BASE:page - AV_BASE + 4096])
        cpu.mem_write(cfg, bytes(0x20000))
        self.writes.clear()
        self.pointers.clear()

        def u32(addr):
            return word(cpu.mem_read(addr, 4))

        # Staged sequence, handle and timing objects. The real writer sees
        # r4 = sequence, r5 = owner, [sp+0x34] = handle, r9 and r10 zero.
        for addr, value in ((owner, cfg), (owner + 4, detail + 0x200), (owner + 8, detail),
                            (owner + 0x4C, detail + 0x300), (detail + 0x6C4, 1024), (handle, 5),
                            (self.SP + 0x34, handle), (cfg + 0x164, kind)):
            cpu.mem_write(addr, struct.pack("<I", value))
        cpu.mem_write(detail + 0x689, b"\x28")
        cpu.mem_write(cfg + 0x309, b"\x01")
        cpu.mem_write(cfg + 0xE70, b"\x01")
        if profile is not None:
            check("no independent sequence flag", flag, None)
            flag = self.select_profile(cfg, owner, detail, w, h, *profile)
        else:
            cpu.mem_write(cfg + 0x140, bytes([flag]))
            cpu.mem_write(cfg + 0x14E, struct.pack("<HH", w, h))
        cpu.mem_write(self.ROW + 0x36, bytes([prior]))
        cpu.mem_write(0x64333582, bytes([override[0]]))
        cpu.mem_write(0x643CD7B0, struct.pack("<HHB", 640, 360, override[1]))
        self._call(0x6392ADAC, 1, int(enabled))
        check("slot enable", u32(self.READY), int(enabled))
        self._call(0x63908D62, 0, 0, 0, 0, cfg, owner, end=0x63908F26)
        check("slot after writer", u32(self.READY), 2 if enabled else 0)
        if not enabled:
            self._call(0x6392ADD4, owner)
            check("disabled recording slot", self.writes, [])
            return None

        pitch = recording_width(w, flag)
        if all(override):
            w, h, pitch, flag = 640, 360, 640, 0
        comp = int(bool(flag))
        row = bytes(cpu.mem_read(self.ROW, 60))
        check("YC geometry", struct.unpack_from("<10H", row, 0x18), (pitch, h, 0, 0, w, h, 0, 0, w, h))
        check("YC selectors", (row[0x2E], row[0x2F], row[0x36]), ((2, 0, 1, 6, 3, 4)[kind], comp, prior))
        self._call(0x6392ADD4, owner, end=0x6392B5E0)
        index = cpu.reg_read(arm.UC_ARM_REG_R5)
        check("selected recording slot", index, 1)
        # Separate packing window, with a scratch SSYC buffer. Do not model
        # the buffer service or supply a return to the preceding call.
        cpu.mem_write(self.SP + 0x63C, struct.pack("<I", 4096))
        self._call(0x6392B610, tags, 0, 0, 0, 0, index, end=0x6392B6C6 if complete else 0x6392B690)
        packet = bytes(cpu.mem_read(tags, 4096))
        check("SSYC header", (packet[:4], word(packet, 12), packet[32:36], word(packet, 44)),
              (b"SSYC", 3 if complete else 2, b"ETRY", 64))
        check("YC payload", packet[64:124], row)
        for offset, pcs in ((0x2F, [0x6392A8D0 if comp else 0x6392A8E0]), (0x36, [])):
            check(f"YC +{offset:#x} writers", [pc for pc, addr, n, _ in self.writes
                  if addr <= self.ROW + offset < addr + n], pcs)

        # New reader object bound to the exact guest-produced metadata.
        self._call(0x636309D8, slot)
        cpu.mem_write(info, struct.pack("<5I", 0, 0, tags, 0, 4096))
        self._call(0x63C163BE, slot, info)
        self._call(0x63C3CF5A, pins + 8, slot)
        check("SSYC unchanged", cpu.mem_read(tags, 4096) == packet, True)
        check("parsed YC object", cpu.mem_read(pins + 0x7C, 60), row)
        check("image and companion", (u32(pins + 0x78), u32(pins + 0xB8)), (1, int(complete)))
        for addr, value in ((timing + 4, self.SFMC), (timing + 8, 0x21200000),
                            (timing + 12, self.SFMC - 8), (timing + 16, pins), (pins + 0x1838, self.SFMC),
                            (self.INFO + 4, detail), (self.INFO + 12, 1), (0x212C2C90, link), (link, state)):
            cpu.mem_write(addr, struct.pack("<I", value))
        self._call(0x63C4137E, state)
        check("initial timing state", u32(state + 4), 0x24)
        self._call(0x636A0D28, timing, self.ARG, 0, end=0x636764D4 if complete else 0x636A0DEC, limit=400_000)
        check("timing transition", u32(state + 4), 0x25)
        if not complete:
            check("missing companion never reaches start", self.pointers, [])
            return None
        src = self.SP - 0x13C
        check("YC argument path", self.pointers, [(pc, src) for pc in
              (0x6369EDAC, 0x63C3A4C6, 0x6367644C, 0x63673F74)])
        check("passed descriptor", cpu.mem_read(src, 60), row)
        request = bytes(cpu.mem_read(cpu.reg_read(arm.UC_ARM_REG_R1), 0x74))
        check("YC extent at send", request[0x2C:0x40], row[0x18:0x2C])
        check("YC selectors at send", struct.unpack_from("<3I", request, 0x40), (int(bool(prior)), comp, 0))
        return request, (w, h, 0, 0, pitch), 3 if comp else 6


# Guest addresses. The three bus tokens in the command envelopes name
# separate copies of the ARM parameter blocks in the staged VCD RAM.
BUS = 0x10000000
START, PICTURE = 0x82012000, 0x82012100
BASEBAND, STREAM, PARAMS = 0x82013000, 0x82014000, 0x82015000
ADAPTOR, CTRL = 0x82016000, 0x82019000
POOLS, HANDLES, BUFFERS = 0x8201E000, 0x8201F000, 0x82050000
LIMITS, MANAGER = 0x82027000, 0x82030000
CHANNEL = 1
STATE = MANAGER + 0x24 + CHANNEL * 0x688
CACHE = 0x802F0A00 + CHANNEL * 16
ENC = ADAPTOR + CHANNEL * 0x188
VENC = ADAPTOR - 0xCC8 + CHANNEL * 0xCC + 4
REQUEST = BUFFERS + 0x1000
INIT = BUFFERS + 0x3000
VBB = 0xBF070000
ACK = 0xBF044020
DISPATCH = 0x800DBC24
ASSERT = 0x80006CEC
REPORT = 0x800DC2A4
DRIVER_WAIT = 0x8000B0EC
PROXY_NEXT, MES_NEXT = 0x80043BD8, 0x80005D48
STOPS = {ASSERT, REPORT, DRIVER_WAIT, PROXY_NEXT, MES_NEXT, cxd.SENTINEL}
GATES = (0x3100, 0x3300, 0x3200, 0x3400)
MSG_BASE = 0x8069A240


def bus(addr):
    return addr - cxd.IMAGE_BASE + BUS


def commands(blocks):
    """Fixture transport only. The block contents come from the ARM side."""
    start, picture = bytearray(64), bytearray(64)
    start[1], picture[1] = 0x1E, 0x1F
    start[4] = picture[4] = CHANNEL
    start[5] = blocks.start[0]
    start[7:11] = blocks.start[1:5]
    struct.pack_into("<II", start, 12, bus(BASEBAND), bus(STREAM))
    picture[5] = blocks.picture[0]
    picture[6:13] = blocks.picture[2:9]
    struct.pack_into("<I", picture, 0x10, bus(PARAMS))
    # Other aligned per-picture buffers, distinct from the input image slots.
    struct.pack_into("<4I", picture, 0x24, *(bus(0x82028000 + i * 0x100) for i in range(4)))
    return bytes(start), bytes(picture)


class Vcd(cxd.UnicornCxdMipsRunner):
    """Keep the original CXD decoder, strict faults and branch-delay handling."""

    step_limit = 20_000
    mailbox_group = 0  # E3600025 fixtures always use group zero.

    def __init__(self, raw):
        super().__init__(raw)
        # Seal code and tables. Only the guest data areas and experiment RAM
        # are writable. No blanket device mapping or ready-value read hook.
        rx = uc.UC_PROT_READ | uc.UC_PROT_EXEC
        self.uc.mem_protect(0, 0x19D000, rx)
        # 0x8019dd00 is the writable semaphore table, sharing a page with
        # the command tables. Verify those tables again after the run.
        self.uc.mem_protect(0x19F000, 0x2EA000 - 0x19F000, uc.UC_PROT_READ)
        self.uc.mem_protect(0x4E0000, 0x52000, rx)
        self.uc.mem_unmap(0x11000000, 0x1000000)
        self.uc.mem_unmap(0x1E000000, 0x2000000)
        for pa, size in ((0x1F044000, 0x1000), (0x1F073000, 0x4000)):
            self.uc.mem_map(pa, size, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        self.call(0x80004368)  # heap
        self.call(0x80007F94)  # MsgLib::initFirst
        self.call(0x800080D8, via=(0x8011D738, 0x800F144C))  # initPerCpu
        self.initialize_contract()
        self.initial = self._ram()

    def initialize_contract(self):
        """E3600025 starts at an already open channel."""
        self.call(0x800EB6AC, ADAPTOR)
        self.call(0x800ED6FC, ADAPTOR - 0xCC8)
        self.call(0x801015F4, CTRL, 6, 7, 8)
        self.call(0x8000B1A4, 7, end=DRIVER_WAIT, via=(0x8000B454, 0x8011F364))
        self.entry = word(self.read(cxd.REAL_GP1 - 0x7ED4))
        self.driver = word(self.read(self.entry + 4))
        self.put(0x8066C9D8, 1)
        self.call(0x8000B49C, self.driver)
        self.call(0x800E2464, STATE)
        self.put(START + 0x200, 0x0F00)
        self.call(0x800E2760, STATE, START + 0x200)
        check("open state", word(self.read(STATE + 8)), 1)

    def _ram(self):
        return tuple((page, self.read(page, 4096)) for page in sorted(self._dirty_pages)
                     if page != (cxd.SP_INIT & 0x1FFFFFFF) - 4096)

    def put(self, va, data):
        if isinstance(data, int):
            data = struct.pack("<I", data)
        pa = va & 0x1FFFFFFF
        if pa < 0x2EC000 or 0x4E0000 <= pa < 0x532000:
            raise Mismatch(f"fixture overlaps image code or tables at {va:#x}")
        self.uc.mem_write(pa, data)
        self._mark_dirty_range(pa, len(data))

    def read(self, va, size=4):
        return bytes(self.uc.mem_read(va & 0x1FFFFFFF, size))

    def reg(self, index):
        return self.uc.reg_read(self.uc_gprs[index])

    def boundary(self, pc):
        return pc in STOPS

    def _hook_code(self, cpu, pc, size, user_data):
        if pc == ASSERT or not cxd.IMG1_TEXT_RANGE[0] <= pc < cxd.IMG1_TEXT_RANGE[1] or self.boundary(pc):
            self.exit_pc = pc
            cpu.emu_stop()
            return
        self.path.append(pc)
        if pc in (0x80116574, 0x80117C80):
            self.validation_returns.append(self.reg(2))
        if pc == 0x800DC828:
            check("mailbox response table", self.reg(2), 0x8018DA48 + 24 * self.mailbox_group)
        if pc in (0x8002D490, 0x8002D4D0):
            check("MES message body", self.reg(18), self.head(9) + 12)
        insn = self._words[(pc - cxd.IMAGE_BASE) // 4]
        # E3600003: use a pre-instruction observer for MIPS delay-slot stores.
        # Check actual memory as well, including the final jr delay slot.
        if insn >> 26 in (35, 43):
            va = (self.reg(insn >> 21 & 31) + ((insn & 0xFFFF) ^ 0x8000) - 0x8000) & 0xFFFFFFFF
            if va >= 0xBE000000:
                writing = insn >> 26 == 43
                value = self.reg(insn >> 16 & 31) if writing else word(self.read(va))
                self.io.append((pc, va, writing, value))
        super()._hook_code(cpu, pc, size, user_data)

    def call(self, entry, *args, end=cxd.SENTINEL, via=()):
        """Re-enter at a real function with fresh registers and a fresh stack."""
        # The base runner resets dirty pages per call. Carry this case's RAM
        # forward, including guest writes, without reusing a previous frame.
        self.path, self.io, self.validation_returns, self.exit_pc = [], [], [], None
        returned, result, state = self.run(entry, *args, mem_writes=self._ram(), max_steps=self.step_limit)
        pc = self.uc.reg_read(self.mc.UC_MIPS_REG_PC)
        check(f"{entry:#x} exit at {pc:#x}", self.exit_pc, end)
        check("guest fault", (state.exception, state.touched_ucp, self._stop_reason), (None, False, None))
        check("ABI return", returned, end == cxd.SENTINEL)
        cursor = iter(self.path)
        for pc in via:
            if pc not in cursor:
                raise Mismatch(f"{entry:#x} did not visit {pc:#x} in order")
        for va, value in {addr: val for _, addr, write, val in self.io if write}.items():
            check(f"memory after {entry:#x} at {va:#x}", word(self.read(va)), value)
        return result

    def restore_pages(self, pages):
        """Start a separate replay from guest data saved by _ram()."""
        self._restore_dirty()
        for page, data in pages:
            self.uc.mem_write(page, data)
            self._dirty_pages.add(page)

    def stage(self, blocks, *, warm=False, gate=None, empty=False):
        self.restore_pages(self.initial)
        start, pic = commands(blocks)
        for address, data in ((START, start), (PICTURE, pic), (BASEBAND, blocks.baseband),
                              (STREAM, blocks.stream), (PARAMS, blocks.params)):
            self.put(address, data)
        self.put(0x80660000, BUS)
        self.put(0x80660008, bus(0x82010000))
        # Diagnostic rings disabled. No timer reads or log service.
        for flag in (0x80666A9C, 0x80666DAC, 0x80667A28, 0x80669830, 0x8066A238,
                     0x8066B868, 0x8066C9D8, 0x8066CB60):
            self.put(flag, 1)
        self.put(MANAGER, 2)
        self.put(MANAGER + 0xC, ADAPTOR - 0xCC8)
        self.put(MANAGER + 0x18, 0x101)
        # Fixture pool capacities, not a budget computed for a real camera.
        self.put(cxd.REAL_GP1 - 0x64D0, LIMITS)
        self.put(LIMITS + 8, 0x08000000)
        self.put(LIMITS + 0x10, 0x08000000)
        for offset, index in ((0x40, 5), (0x44, 6), (0x50, 7), (0x5C, 8)):
            self.put(LIMITS + CHANNEL * 0x2C + offset, index)
        self.put(POOLS + 0x900, 1)
        self.put(0x802EDF1C + 12, 1)  # one uncontended lock token
        for index, size in ((1, 64), (3, 128), (14, 0x800), (16, 0x1C0), (5, 0x400),
                            (6, 0x400), (7, 0x400), (8, 0x08000000)):
            pool, handle = POOLS + index * 64, HANDLES + index * 32
            self.put(0x80304540 + index * 4, pool)
            self.put(pool, 0x8019B84C)  # original BasicPool vtable
            count = 2 if index in (1, 5, 6, 7, 16) else 1
            self.put(pool + 0x10, struct.pack("<II", size * count, count))
            self.put(pool + 0x20, POOLS + 0x900)
            if not (empty and index == 1):
                self.put(pool + 0x28, struct.pack("<II", handle, count))
            backing = BUFFERS + index * 0x1000 - cxd.IMAGE_BASE
            self.put(handle + 4, backing)
            if count == 2:
                self.put(handle, handle + 16)
                self.put(handle + 20, backing + size)
        self.put(REQUEST, b"\xA5" * 128)
        self.put(VBB + 0x51B0, POISON)
        for reg in GATES:
            self.put(VBB + reg, 0 if reg == gate else 0x80000001)

        if warm:
            # Independent same-channel input, never a continuation of a failed call.
            self.put(CTRL + 0xEC, b"\0")
            self.put(self.driver + 4, 1)
            self.put(self.driver + 0x17A4, bytes([CHANNEL]))

    def count(self, queue):
        return struct.unpack("<H", self.read(MSG_BASE + 64 * queue + 0x18, 2))[0]

    def head(self, queue):
        pa, stride, capacity, _, head = struct.unpack("<I4H", self.read(MSG_BASE + 64 * queue + 12, 12))
        check("queue stride", stride, 0x104)
        check("queue head in range", head < capacity, True)
        return cxd.IMAGE_BASE + pa + head * stride

    def receive(self, queue, tag, length):
        """Use Sony's real semaphore, queue and header. No host-enqueued items."""
        check(f"queue {queue} occupied", self.count(queue) > 0, True)
        ptr = self.call(0x8011B678, MSG_BASE + 64 * queue, 0, via=(0x800F185C,))
        check("receive pointer", ptr, self.head(queue))
        check("message", struct.unpack("<H4xH", self.read(ptr, 8)), (tag, length))
        return ptr

    def release(self, queue):
        count = self.count(queue)
        self.call(0x8011B9E4, MSG_BASE + 64 * queue)
        check("released one message", self.count(queue), count - 1)

    def control_message(self, tag, handle, via):
        ptr = self.receive(6, tag, 0x90 if tag == 0x8306 else 0x28)
        if handle is None:
            check("picture update", word(self.read(ptr + 12 + 0x14)), 0x1000)
        else:
            offset = 0x5C if tag == 0x8306 else 0x20
            check("control handle", word(self.read(ptr + 12 + offset)), handle)
        self.call(0x80101468, CTRL - 16, ptr, via=(0x80101400, *via))
        self.release(6)

    def driver_message(self, tag, handle, end, via):
        ptr = self.receive(7, tag, 0x1C)
        check("driver handle", word(self.read(ptr + 12 + 0x18)), handle)
        # 0x8000b110..0x8000b164 selects a method with no this adjustment
        # for these two entries. Use the classifier and the original table.
        index = self.call(0x8000AFEC, self.entry, ptr)
        method, adjust = struct.unpack("<II", self.read(0x8019BA54 + 8 * index, 8))
        check("driver method", (method, adjust), (0x800095C8 if tag == 0x8302 else 0x80009CB8, 0))
        self.call(method, self.entry, ptr, end=end, via=via)
        events = self.io
        if end == cxd.SENTINEL:
            self.release(7)
        return events


def picture_error(fmt, scan, slots):
    """Independent alignment prediction, in the order of the two checkers."""
    active = (True, fmt == 6, scan == 0, scan == 0 and fmt == 6)
    for i, (used, value) in enumerate(zip(active, slots, strict=True)):
        if used and value % 16:
            return 0x3901 + i
    return 0


def rx_words(blocks, pair, *, normalized):
    """The first eleven words in an RX request, before or after 0x8000dd5c."""
    b, stream = blocks.baseband, blocks.stream
    x, y, w, h, pitch = struct.unpack_from("<5I", b, 4)
    fmt = b[0x48]
    internal = 2 * (stream[0x19] - 1) + stream[0x1A]
    in_w, in_h = (w + x, h + y) if b[1] else (w, h)
    if normalized:
        in_w, in_h = up(in_w, ALIGN[fmt]), up(in_h, 2)
        x, y = min(up(x, 2), 8191), min(up(y, 2), 8191)
    first, second = struct.unpack_from("<II", blocks.params, 8 * pair)
    return (fmt, internal, in_w | (in_h << 16), up(w, 16) | (up(h, 16) << 16),
            first, pitch, second, pitch, x | (y << 16), w | (h << 16), b[1])


def venc_fields(blocks):
    """Predict byte fields of the AVC 0x8342 body independently of VBB."""
    b, stream = blocks.baseband, blocks.stream
    w, h = struct.unpack_from("<II", b, 12)
    chroma, depth = stream[0x19:0x1B]
    return {0x22: b[0], 0x23: b[0], 0x2C: stream[0x17], 0x2D: stream[0x18],
            0x2E: up(w, 16) // 16 - 1, 0x2F: up(h, 16) // 16 - 1,
            0x30: chroma - 1, 0x31: depth, 0x39: (-w % 16) // 2,
            0x3B: (-h % 16) // ((2 if chroma == 1 else 1) << (stream[0x14] & 1)),
            0x3D: stream[2]}


def aux_token(value, mode):
    """0x801048b8 scales pool-derived words. Divide before multiplying."""
    if not 0 <= mode < 8:
        raise Mismatch(f"unverified EbcModeCD {mode}")
    multiplier, divisor = ((1, 1), (1, 1), (1, 2), (2, 3), (4, 3), (4, 3), (2, 1), (2, 1))[mode]
    return (value // divisor * multiplier) & 0xFFFFFFFF


def verify_proxy(v, blocks):
    ptr = v.head(4)
    check("VENC queue occupied", v.count(4) > 0, True)
    check("VENC header", struct.unpack("<H4xH", v.read(ptr, 8)), (0x8342, 0xA8))
    body = v.read(ptr + 12, 0xA8)
    for offset, value in venc_fields(blocks).items():
        check(f"VENC +{offset:#x}", body[offset], value)
    v.call(0x800063F4, 4, end=PROXY_NEXT,
           via=(0x80043B28, 0x8011B678, 0x80042E40, 0x80043100, 0x8012C4E0, 0x8011B9E4))
    check("proxy sends", v.path.count(0x8012C4E0), 6)
    for q in (5, 8, 9, 10, 12, 14):
        dst = v.head(q)
        check("forwarded count", v.count(q), 1)
        check("forwarded header", struct.unpack("<HH2xH", v.read(dst, 8)), (0x8342, 4, 0xA8))
        check("forwarded AVC body", v.read(dst + 12, 0xA8) == body, True)

    scan, coding = blocks.baseband[0], blocks.stream[2]
    mismatch = scan != coding
    v.call(0x80005B8C, 9, end=ASSERT if mismatch else MES_NEXT,
           via=(0x8011B678, 0x8002E44C, 0x8002D418, 0x8002D490, 0x8002D4D0))
    if mismatch:
        check("MES assertion", (v.reg(6), v.reg(31)), (0x86, 0x8002D67C) if scan else (0x80, 0x8002D6A8))
    else:
        check("MES consumed", v.count(9), 0)
    return hashlib.sha256(body).hexdigest()


def verify_start(v, blocks):
    b = blocks.baseband
    v.call(DISPATCH, MANAGER, START, end=REPORT,
           via=(0x800E3900, 0x80116378, 0x80118C98, 0x80118DC0, 0x800DC834,
                0x800E54E8, 0x800E4E1C, 0x800E4F54, 0x800EB744, 0x800EC284,
                0x800EC34C, 0x800F01F8, 0x8016BB38, 0x800F4F3C, 0x801673EC,
                0x800ED7F4, 0x800EEDC4, 0x800EE5BC, 0x800EFB80, 0x800EFBBC))
    # 0x80118e48 is an annulled branch-likely slot in this mode. Unicorn
    # can emit a code hook for it. Check the target and the result instead.
    check("encoder +0x49 range check", 0x80118E54 in v.path, False)
    check("baseband helper return", v.validation_returns, [0])
    check("start report", (v.reg(6), v.reg(7)), (0, 0))
    check("start ack", v.io, [(0x800DC834, ACK, True, 0x80000000)])
    check("saved scan and input", v.read(CACHE, 2), bytes((b[0], b[0x48])))
    check("saved geometry", v.read(CACHE + 8, 8), b[12:20])
    check("adaptor", struct.unpack("<7I", v.read(ENC + 0x24, 28)),
          (*rx_words(blocks, 0, normalized=False)[:2], b[1], *struct.unpack_from("<4I", b, 4)))
    check("adaptor width", word(v.read(ENC + 0x40)), word(b, 0x14))
    check("ScanMode in VENC", v.read(VENC + 0x22, 2), bytes((b[0], b[0])))
    check("init", (v.count(6), word(v.read(INIT + 0x64))), (1, b[0x19]))
    v.control_message(0x8306, HANDLES + 3*32, (0x80101E20, 0x8010368C, 0x8011F060, 0x8011DAD8))
    v.driver_message(0x8302, HANDLES + 3*32, cxd.SENTINEL, (0x8000B5BC, 0x8000D2AC, 0x8011F060))
    check("staged down-conversion", word(v.read(v.driver + 0x824 + 0x70 * CHANNEL + 0x64)), b[0x19])


def verify_picture(v, blocks, *, empty=False):
    """Distinguish a primary error, a dependent error and an actual send."""
    b, p = blocks.baseband, blocks.params
    error = picture_error(b[0x48], b[0], struct.unpack_from("<4I", p))
    early = error == 0x3901
    end = ASSERT if empty else REPORT if error and not early else cxd.SENTINEL
    path = (0x800E3900, 0x80116BA4, 0x80119420, 0x800DC834)
    if not early:
        path += (0x800E39A4, 0x800E591C, 0x800E62A0)
    if not error:
        path += (0x800E3974, 0x800EB744, 0x800ECB48, 0x801673EC, 0x800EBC88)
    v.call(DISPATCH, MANAGER, PICTURE, end=end, via=path)
    ack = 0x80000000 | (error if early else 0)
    check("picture ack", v.io, [(0x800DC834, ACK, True, ack)])
    if error:
        if not early:
            check("dependent error", (v.reg(6), v.reg(7)), (1, error))
        check("no rejected request", (v.count(6), 0x800EBC88 in v.path), (0, False))
    elif empty:
        check("exhausted RX pool", (v.reg(6), v.reg(31)), (0x76A, 0x800EC170))
        check("only the update was queued", v.count(6), 1)
    else:
        check("RX sends", v.path.count(0x80167B2C), 2 - b[0])
        check("update + RX count", v.count(6), 3 - b[0])
    return error


def check_rx_io(events, words, selector, initial, failure):
    """Compare ordered guest stores, including present-zero versus absent."""
    fmt, internal = words[:2]
    control = [(0x8000E290, initial)] if initial is not None else []
    if not failure and fmt != 6 and internal < 2:
        control.append((0x8000E7D0 if selector == 2 else 0x8000E7C0, (0, 2, 6, 4)[selector]))
    check("0x51b0 writers", [(pc, val) for pc, addr, wr, val in events if wr and addr == VBB + 0x51B0],
          control)
    offsets = (0x5110, 0x5114, 0x5100, 0x5104, 0x5120, 0x5124, 0x5128, 0x512C,
               0x5130, 0x5134, 0x5138, 0x5010)
    values = (fmt, words[2], internal, *words[3:], 1)
    measured = [(addr - VBB, val) for _, addr, wr, val in events if wr and addr - VBB in offsets]
    check("ordered RX stores", measured, [] if failure else list(zip(offsets, values, strict=True)))
    return [value for _, value in control]


def verify_rx(v, blocks, pair, warm, gate):
    b = blocks.baseband
    address = REQUEST + 64 * pair
    handle = HANDLES + 32 + 16 * pair
    raw = rx_words(blocks, pair, normalized=False)
    check("request before control", struct.unpack("<11I", v.read(address, 44)), raw)
    check("RX handle", word(v.read(handle + 4)), address - cxd.IMAGE_BASE)
    v.control_message(0x8316, handle, (0x801020C8, 0x80103E34, 0x80103EE8, 0x801037C8,
                                      0x801048B8, 0x801038EC, 0x8011DAD8))
    selector = 3 if b[0] else pair + 1
    check("field selector", v.read(address + 0x38, 1)[0], selector)
    check("request after control", struct.unpack("<11I", v.read(address, 44)), raw)
    mode = blocks.stream[0x1C]
    check("EbcModeCD", word(v.read(CTRL + 0x24)), mode)
    tokens = [bus(BUFFERS + index * 0x1000 + pair * 0x400) for index in (5, 6, 7)]
    aux = (aux_token(tokens[0], mode), aux_token(tokens[1], mode), tokens[2])
    check("controller auxiliary words", struct.unpack("<3I", v.read(address + 0x2C, 12)), aux)
    changed = not warm and pair == 0
    bypass = raw[1] >> 1 if b[0x1B] == 2 else b[0x1B]
    initial = b[0x19] if changed and not bypass and gate is None else None
    depth = blocks.stream[0x1A]
    failure = gate is not None or (changed and depth == 0)
    path = (0x8000B654, 0x8000CA24)
    if changed:
        path += (0x8000897C,)
        if gate is None:
            path += (0x8000E268,)
    if not changed or gate is None:
        path += (0x8000DD5C, 0x8000E7F8, 0x80009008)
    if not failure:
        path += (0x8000E6C0, 0x8000E7DC)
    prior = word(v.read(VBB + 0x51B0))
    events = v.driver_message(0x8320, handle, ASSERT if failure else cxd.SENTINEL, path)
    words = rx_words(blocks, pair, normalized=True)
    controls = check_rx_io(events, words, selector, initial, failure)
    if not failure:
        check("driver auxiliary words", [val for _, addr, write, val in events
                                         if write and addr - VBB in (0x3114, 0x330C, 0x3410)], list(aux))
    check("retained control", word(v.read(VBB + 0x51B0)), controls[-1] if controls else prior)
    if changed and gate is None:
        check("depth write then read", [(pc, val) for pc, addr, _, val in events if addr == VBB + 0x3100],
              [(0x800089D8, 0x80000001), (0x80008DB8, depth), (0x8000900C, depth)])
    if failure:
        check("driver assertion", (v.reg(6), v.reg(31)),
              (0x16C, 0x8000CEE8) if changed and gate is not None else (0x17F, 0x8000CD18))
        check("zero gate read", events[-1][1:], (VBB + (gate or 0x3100), False, 0))
    return {"field": selector, "writes_51b0": controls, "submitted": not failure}


def replay(v, blocks, *, warm=False, gate=None):
    v.stage(blocks, warm=warm, gate=gate)
    verify_start(v, blocks)
    error = verify_picture(v, blocks)
    if error:
        return {"error": hex(error)}
    digest = verify_proxy(v, blocks)
    if blocks.baseband[0] != blocks.stream[2]:
        return {"mes_assert": hex(v.reg(6))}
    v.control_message(0x8306, None, ())
    check("no driver message for the update", v.count(7), 0)
    rows = []
    for pair in range(2 - blocks.baseband[0]):
        rows.append(verify_rx(v, blocks, pair, warm, gate))
        if not rows[-1]["submitted"]:
            break
    if rows[-1]["submitted"]:
        check("VBB queues drained", (v.count(6), v.count(7)), (0, 0))
    return {"avc_body_sha256": digest, "requests": rows}


def early_error(v, blocks, expected):
    v.stage(blocks)
    v.call(DISPATCH, MANAGER, START, via=(0x80118C98, 0x800DC834))
    check("primary rejection", v.io, [(0x800DC834, ACK, True, 0x80000000 | expected)])
    check("baseband helper return", v.validation_returns,
          [0x3000 | (expected & 0xFF) if expected < 0x3800 else 0])
    check("no cache or adaptor", (0x800E4E1C in v.path, 0x800EB744 in v.path, v.count(6)), (False, False, 0))


def validation_controls(a, v):
    normalized = Counter()
    for comp, depth in itertools.product(range(256), repeat=2):
        request = a.sfmc(comp, depth, (1922, 1082, 2, 4, 1984))
        normalized[struct.unpack_from("<3I", request, 0x40)] += 1
    check("normalized SFMC combinations", len(normalized), 8)
    rejects = []
    for comp in range(4):
        for chroma in range(3):
            for depth in range(3):
                # Include invalid combinations and deliberately ignored inputs.
                fmt = None
                if comp == 0:
                    if chroma == 0:
                        fmt = 6
                    elif chroma == 1 and depth < 2:
                        fmt = 4 + depth
                elif comp == 1:
                    fmt = 3
                elif comp == 2 and depth < 2:
                    fmt = depth
                elif comp == 3 and depth == 1:
                    fmt = 2
                fields = (comp, chroma, depth)
                if a.produce(43, fmt, selectors=fields) is None:
                    rejects.append(fields)
    a.produce(43, None, selectors=(4, 0, 0))
    rejects.append((4, 0, 0))

    seed = a.produce(43, 3)
    for value in (7, 255):
        early_error(v, seed.control(base={0x48: value}), 0x371E)
    early_error(v, seed.control(base={0x19: 8}), 0x370A)
    early_error(v, seed.control(stream={0x19: 4}), 0x3849)
    early_error(v, seed.control(stream={0x1A: 2}), 0x384A)
    early_error(v, seed.control(stream={0x1B: 0, 0x1C: 3}), 0x384C)
    for value, line in ((0, 0x4A), (3, 0x51)):
        v.stage(seed.control(stream={0x19: value}))
        v.call(DISPATCH, MANAGER, START, end=ASSERT, via=(0x800DC834, 0x800EC284, 0x800F01F8))
        check("chroma assertion", (v.reg(6), v.reg(31)), (line, 0x800F024C))
        check("no init sent", v.count(6), 0)

    # In the decode command, deliberately omit the following config pointer
    # so passing the baseband check advances only as far as error 0x3600.
    decoder = {}
    for value in (0, 2, 3, 4, 5, 6, 7, 255):
        b = seed.control(base={0x49: value})
        v.stage(b)
        check("encode +0x49", v.call(0x800E3900, 0, START, via=(0x8011656C, 0x80118DC0)), 0)
        v.put(START + 0x300, struct.pack("<IBBBBI", 0x2800, 0x80, 0, 0, 1, bus(BASEBAND)))
        v.put(BASEBAND + 0x48, 255 | value << 8)
        code = v.call(0x800E3900, 0, START + 0x300, via=(0x80117C78, 0x80118E54))
        check("decode +0x49", code, 0x3600 if 3 <= value <= 6 else 0x351F)
        check("decode baseband helper", v.validation_returns, [0 if 3 <= value <= 6 else 0x301F])
        decoder[value] = hex(code)

    v.stage(seed, empty=True)
    verify_start(v, seed)
    verify_picture(v, seed, empty=True)
    for gate in GATES:
        for warm in (False, True):
            replay(v, seed, gate=gate, warm=warm)
    return {"sfmc_depth_compress_chroma_count": [[*k, n] for k, n in sorted(normalized.items())],
            "lower_rejected_compress_chroma_depth": rejects, "decode_49": decoder,
            "empty_pool_assert": "0x76a", "zero_gate_permutations": len(GATES) * 2}


def geometry_controls(a, v):
    # Distinguish the numeric buffer field from possible physical line sizes.
    cases = []
    for pitch in (1920, 4800, 65520):
        blocks = a.produce(43, 5, geometry=(1920, 1080, 0, 0, pitch))
        result = replay(v, blocks)
        cases.append((word(v.read(VBB + 0x5124)), word(v.read(VBB + 0x512C)),
                      result["avc_body_sha256"]))
    check("ID 5 buffer width invariance", len({item[2] for item in cases}), 1)
    early_error(v, a.produce(43, 5, geometry=(1920, 1080, 0, 0, 65532)), 0x3708)
    # Beyond the u16 source, supply a direct u32 negative at B+0x14.
    early_error(v, blocks.control(base={0x14: 0, 0x15: 0, 0x16: 1}), 0x3708)
    early_error(v, a.produce(43, 5, geometry=(32, 16, 0, 0, 48)), 0x3708)
    replay(v, a.produce(43, 5, geometry=(32, 16, 0, 0, 64)))
    for x, y, error in ((3, 0, 0x3704), (0, 5, 0x3705)):
        early_error(v, a.produce(43, 5, geometry=(1920, 1080, x, y, 1936)), error)
    disabled = a.produce(43, 5).control(base={4: 3, 8: 5})
    replay(v, disabled)
    check("disabled offsets still normalized", word(v.read(VBB + 0x5130)), 0x00060004)
    check("disabled offsets excluded from extent", word(v.read(VBB + 0x5114)), 0x04380780)
    return {"id5_width_words_and_avc_digest": cases, "crop_off_5130": "0x00060004"}


def format_controls(a, v):
    pitch_rows, plane_rows, overrides = [], [], []
    combined = Counter()
    for fmt in range(7):
        minimum = up(up(1922 + 2, ALIGN[fmt]), 16)
        for pitch in (minimum - 16, minimum + 2):
            early_error(v, a.produce(43, fmt, geometry=(1922, 1082, 2, 4, pitch)), 0x3708)
        blocks = a.produce(43, fmt, geometry=(1922, 1082, 2, 4, minimum))
        replay(v, blocks.control(base={0x49: 255}, slots=SOURCES))
        pitch_rows.append({"format": fmt, "minimum": minimum,
                           "rx_width": word(v.read(VBB + 0x5114)) & 0xFFFF,
                           "buffer_widths": [word(v.read(VBB + k)) for k in (0x5124, 0x512C)]})
        for row in (43, 44):
            b = a.produce(row, fmt)
            # With more than one bad slot, check the first actual rejection.
            # Stop after dispatch here. The single-slot cases below also
            # exercise the receiver if the misaligned word is unchecked.
            for mask, bit in itertools.product(range(16), (1, 2, 4, 8)):
                slots = tuple(s | (bit if mask & (1 << i) else 0) for i, s in enumerate(SOURCES))
                control = b.control(slots=slots)
                v.stage(control)
                verify_start(v, control)
                code = verify_picture(v, control)
                combined[hex(code)] += 1
                if not code:
                    for pair in range(2 - b.baseband[0]):
                        actual = struct.unpack("<I4xI", v.read(REQUEST + pair * 64 + 0x10, 12))
                        check("queued address pair", actual, slots[2*pair:2*pair + 2])
            codes = []
            for slot in range(4):
                slots = list(SOURCES)
                slots[slot] |= 1
                result = replay(v, b.control(slots=slots))
                codes.append(result.get("error", "submitted"))
            plane_rows.append({"format": fmt, "scan": b.baseband[0], "slots": codes})
            for chroma in (1, 2):
                inputs = b.control(base={0x19: 7, 0x1B: 0}, stream={0x19: chroma}, slots=SOURCES)
                r = replay(v, inputs)
                overrides.append({"format": fmt, "scan": b.baseband[0], "chroma": chroma,
                                  "writes_51b0": [x["writes_51b0"] for x in r["requests"]]})

    aux = []
    for mode in range(8):
        row = 10 if mode in (1, 5, 7) else 43
        # Distinguish EbcModeCD from the adjacent EbcModeLD.
        ld = (3, 1, 0, 3, 4, 5, 0, 5)[mode]
        b = a.produce(row, 3).control(stream={0x1B: ld, 0x1C: mode})
        replay(v, b, warm=True)
        aux.append([ld, mode, *[hex(word(v.read(VBB + k))) for k in (0x3114, 0x330C, 0x3410)]])
    for row in (10, 43):
        for chroma in (1, 2):
            replay(v, a.produce(row, 5).control(stream={0x19: chroma}), warm=True)
    mes = [replay(v, a.produce(row, 3, coding=arg))["mes_assert"] for row, arg in ((43, 1), (44, 0))]
    check("combined slot outcomes", dict(combined),
          {"0x0": 308, "0x3901": 448, "0x3902": 32, "0x3903": 104, "0x3904": 4})
    return {"pitch": pitch_rows, "alignment": plane_rows, "combined_masks": dict(combined), "control": overrides,
            "mes_mismatch": mes, "aux_ld_cd_3114_330c_3410": aux}


def recording_controls(a, v):
    """Distinguish the compression byte from adjacent YC and stream fields."""
    pin = RecordingPin(a.image)
    check("slot disabled", pin.request(960, 540, 1, enabled=False), None)
    check("third metadata entry absent", pin.request(960, 540, 1, complete=False), None)

    def send(flag, *, w=960, **options):
        request, geometry, fmt = pin.request(w, 540, flag, **options)
        b = a.produce(127, fmt, geometry=geometry, yc_request=request)
        result = replay(v, b, warm=True)
        check("recording trigger", result["requests"][0]["submitted"], True)
        rx = [word(v.read(VBB + off)) for off in (0x5110, 0x5114, 0x5124, 0x512C)]
        return (*rx, result["avc_body_sha256"])

    outputs = Counter(send(flag) for flag in range(256))
    check("recording flag partition", sorted((row[0], row[2], n) for row, n in outputs.items()),
          [(3, 1152, 255), (6, 960, 1)])
    check("common AVC body", len({row[-1] for row in outputs}), 1)
    profiles = []
    for mode in range(8):
        ids = []
        for key in range(6):
            result = send(None, profile=(mode, key))
            check("profile vs independent flag control", result in outputs, True)
            ids.append(result[0])
        profiles.append([mode, hex(pin.PROFILE_OFFSETS[mode]), ids])
    matching = []
    for mode in (3, 6):
        request, geometry, fmt = pin.request(1920, 1080, None, profile=(mode, 0))
        b = a.produce(43, fmt, geometry=geometry, yc_request=request)
        result = replay(v, b)
        check("1920x1080 profile, new channel", result["requests"][0]["submitted"], True)
        matching.append([mode, word(v.read(VBB + 0x5110)), word(v.read(VBB + 0x5124)),
                         result["avc_body_sha256"]])
    check("matched dimensions", [r[:3] for r in matching], [[3, 6, 1920], [6, 3, 1920]])
    check("same AVC body for matched dimensions", matching[0][-1], matching[1][-1])
    for flag, kind, prior in itertools.product((0, 1), range(6), (0, 0xA5)):
        result = send(flag, kind=kind, prior=prior)
        check("adjacent YC selector and inherited depth", (result in outputs, result[0]),
              (True, 3 if flag else 6))
    overrides = []
    for gates in itertools.product((0, 1), repeat=2):
        fmt, extent, pitch, _, _ = send(1, override=gates)
        check("override result", (fmt, extent, pitch),
              (6, 360 << 16 | 640, 640) if all(gates) else (3, 540 << 16 | 960, 1152))
        overrides.append([*gates, fmt, extent & 65535, extent >> 16, pitch])
    widths = []
    for w in (896, 898, 960, 1024, 1152, 1154, 1920, 1922):
        widths.append([w, send(0, w=w)[2], send(1, w=w)[2]])
    check("YC producer code", pin.cpu.mem_read(AV_BASE, 0x820000) == a.image[:0x820000], True)
    return {"avc_row": 127, "flag_cases_by_rx": [[*row, count] for row, count in sorted(outputs.items())],
            "mode_profile_offset_and_id_by_key": profiles, "row_43_new_channel": matching,
            "kind_and_prior_controls": 24, "override_gates_id_width_height_pitch": overrides,
            "width_and_pitches_flag_0_1": widths, "disabled_slot": "no row",
            "without_third_tag": "0x636a0dec"}


def matrix(a, v):
    """Cross every immutable AVC row with each independently selected input."""
    coverage = Counter()
    results = []
    for row in range(148):
        before = None
        for fmt in range(7):
            blocks = a.produce(row, fmt)
            new = replay(v, blocks)
            same = replay(v, blocks, warm=True)
            stable = (blocks.start[:0x50], blocks.start[0x51:], blocks.picture,
                      new["avc_body_sha256"])
            if before is not None:
                check(f"row {row}: only ARM InputFormat may differ", stable == before, True)
            before = stable
            check("same AVC body", new["avc_body_sha256"], same["avc_body_sha256"])
            for state, result in (("new", new), ("same", same)):
                requests = result["requests"]
                coverage[state + "_cases"] += 1
                coverage[state + "_rx_calls"] += sum(r["submitted"] for r in requests)
                coverage[state + "_assert_17f"] += int(not requests[-1]["submitted"])
            if fmt == 0:
                results.append({"row": row, "scan": blocks.baseband[0],
                                "chroma_depth": list(blocks.stream[0x19:0x1B]),
                                "avc_body_sha256": same["avc_body_sha256"]})
    check("row and field coverage", dict(coverage), {
        "new_cases": 1036, "new_rx_calls": 203, "new_assert_17f": 875,
        "same_cases": 1036, "same_rx_calls": 1120, "same_assert_17f": 0,
    })
    return {"counts": dict(coverage), "rows": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avcam", type=Path, default=DEFAULT_DEV / "nflasha3_unpacked/av-cam.bin")
    parser.add_argument("--vcd", type=Path, default=DEFAULT_DEV / "nflasha15_unpacked/codec/vcd_firmware.bin")
    args = parser.parse_args(argv)
    try:
        avcam, vcd = ensure_ready(args.avcam, args.vcd)
        a, v = ArmProducer(avcam), Vcd(vcd)
        receipt = {"avcam_sha256": AVCAM_SHA256, "vcd_sha256": VCD_SHA256,
                   "unicorn": uc.__version__, "compress_chroma_depth_by_id": SELECTORS,
                   "chroma_one_fixture_only": [4, 5],
                   "scope": "Offline CPU and staged RAM register readback. No pixels or silicon.",
                   "validation": validation_controls(a, v), "limits": geometry_controls(a, v),
                   "controls": format_controls(a, v),
                   "recording_pin": recording_controls(a, v),
                   "matrix": matrix(a, v)}
        check("VCD code and command tables", v.read(cxd.IMAGE_BASE, 0x19DD00) == vcd[:0x19DD00], True)
        check("ORIL code", a.cpu.mem_read(AV_BASE, 0x820000) == avcam[:0x820000], True)
    except (OSError, Mismatch, uc.UcError) as error:
        parser.error(str(error))
    print(json.dumps(receipt, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
