"""Replay ILCE-6400 picture submission and response windows (E1300028, E1300031).

Python uses the existing Unicorn ARM bindings and MP4/TCG readers. The
updater-only controls end before any response. Optional captured inputs
are the only source of a device result. There is no live transport.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import struct
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import unicorn as uc
from elftools.elf.elffile import ELFFile
from unicorn import arm_const as arm

from tools.research.avcam_linked_specs import AVCAM_SHA256, LIRO_KO_SHA256

AV, KERNEL = 0x635C6000, 0x60108000
DRIVER, POOL, AUX = 0x643778F4, 0x64371B28, 0x6411F1A0
FIRST, COUNT, SIZE = 0xA1F0EA00, 512, 1024
ALIAS = 0x20000000
COMMAND, HEADER, BASE = 0xA1D84140, 0xA1D800C0, 0x81D80000
ES, CAPACITY = 0xB3800000, 0x06400000
SCRATCH, STACK, END = 0x61F00000, 0x61F0C000, 0x4F000000
PARAM, OUTPUT, RESPONSE = STACK + 0x1000, STACK + 0x2000, STACK + 0x3000
KERNEL_SHA = "12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707"
LIMITS = (0x14000000, 0x80000000, 0x74000000, 0xA0000000)
SERVICES = {
    0x2E0: ("arch_phys_to_noncache", 0x6011F130),
    0x2E8: ("arch_va_to_phys", 0x6011F410),
}
REG = tuple(getattr(arm, f"UC_ARM_REG_R{i}") for i in range(13))
RETURN_ORDER = (0, 1, 2, 3, 4, 5, 6, 7, 9, 8, 10)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pinned(path: Path, expected: str, bound: int):
    check(not path.is_symlink() and path.is_file(), f"Missing regular file {path}")
    check(0 < path.stat().st_size <= bound, f"Unexpected size for {path.name}")
    with path.open("rb") as stream:
        data = stream.read(bound + 1)
    check(len(data) <= bound and sha(data) == expected, f"SHA-256 mismatch for {path.name}")
    return data


def word(data, offset=0):
    return struct.unpack_from("<I", data, offset)[0]


def pack(*values):
    return struct.pack(f"<{len(values)}I", *values)


def ensure_ready(dev: Path):
    """Authenticate unmodified updater images and both kernel service relocations."""
    core = dev / "nflasha3_unpacked"
    paths = (core / "av-cam.bin", core / "vmlinux.bin", dev / "nflasha15_unpacked/kmod/liro.ko")
    for path in paths:
        check(
            path.is_file(),
            f"Missing {path}. Run python -m tools.research.unpack_firmware "
            "firmware/ILCE6400V200.exe and pass --dev PATH/TO/0700_part_image/dev",
        )
    av = pinned(paths[0], AVCAM_SHA256, 16674456)
    kernel = pinned(paths[1], KERNEL_SHA, 4085888)
    elf = ELFFile(io.BytesIO(pinned(paths[2], LIRO_KO_SHA256, 65276)))
    symbols = elf.get_section_by_name(".symtab")
    names = [
        (r["r_offset"], r["r_info_type"], symbols.get_symbol(r["r_info_sym"]).name)
        for r in elf.get_section_by_name(".rel.init.data").iter_relocations()
        if r["r_offset"] in SERVICES
    ]
    check(sorted(names) == [(off, 2, val[0]) for off, val in SERVICES.items()], "Unexpected LIRO services")
    return av, kernel


@dataclass(frozen=True)
class Route:
    """The two measured cold-start bindings of the same ARM encoder driver."""

    channel: int

    def __post_init__(self):
        check(type(self.channel) is int and self.channel in (0, 1), "Unsupported first channel")

    @property
    def first(self):
        return FIRST - (1 - self.channel) * 0x80000

    @property
    def pool(self):
        return POOL - (1 - self.channel) * 0x1014

    @property
    def command(self):
        return COMMAND - (1 - self.channel) * 0x4040

    @property
    def doorbell(self):
        return 0xF4004000 + 4 * self.channel

    @property
    def lock(self):
        return 0x6805E7 + self.channel


DEFAULT_ROUTE = Route(1)


@dataclass(frozen=True)
class Submission:
    command: bytes
    blocks: tuple[int, ...]
    parameter: bytes
    operands: bytes
    first: bytes
    third: bytes


class Encoder:
    """One ARM instance. Retain the guest trees, quota and pool across pictures."""

    def __init__(self, images, *, watched, fill, route=DEFAULT_ROUTE):
        self.route = route
        self.bell_site = 0x639D3754 if route.channel else 0x639D3746
        self.cpu = cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        self.windows = 0
        self.watched = watched
        self.visits = Counter()
        rw, rx = uc.UC_PROT_READ | uc.UC_PROT_WRITE, uc.UC_PROT_READ | uc.UC_PROT_EXEC
        for address, raw in zip((AV, KERNEL), images, strict=True):
            cpu.mem_map(address, (len(raw) + 4095) & ~4095, rx)
            cpu.mem_write(address, raw)
        # Bind only the two verified addresses. No kernel service is stubbed.
        check(self.get(AV + 0x14) == AV + 0xB4, "ORIL header")
        for off, (_, address) in SERVICES.items():
            slot = AV + 0xD8 + off
            check(self.get(slot) == 0, "Pre-bound ORIL slot")
            self.put(slot, address)
        self.put(0x604D8CA0, *LIMITS)
        cpu.mem_map(0x604F7000, 4096, uc.UC_PROT_READ)
        self.put(0x604F77E8, 0)
        # Only the sampled controller and pool pages are writable in av-cam.
        cpu.mem_protect(route.pool & ~4095, 0x6437D000 - (route.pool & ~4095), rw)
        cpu.mem_protect(0x644D1000, 4096, rw)
        cpu.mem_map(SCRATCH, 0x10000, rw)
        cpu.mem_map(END, 4096, rx)
        cpu.mem_map(route.first & ~4095, 0x81000, rw)
        # Channel zero shares the first page with the slot table.
        if route.channel:
            cpu.mem_map(HEADER & ~4095, 4096, uc.UC_PROT_READ)
        cpu.mem_map(route.command & ~4095, 4096, rw)
        cpu.mem_map(0xF4000000, 4096, rw)
        cpu.mem_map(0xF4005000, 4096, uc.UC_PROT_WRITE)
        cpu.mem_map(0xF4004000, 4096, uc.UC_PROT_WRITE)
        cpu.mem_write(SCRATCH, bytes([fill]) * 0x10000)
        cpu.mem_write(route.first, bytes([fill]) * (COUNT * SIZE))
        self.put(HEADER + 0x18, Route(0).command - ALIAS)
        self.put(HEADER + 0x18 + 8 * route.channel, route.command - ALIAS)
        self.put(HEADER + 0x38, 1)
        self.original_table = self.data(HEADER, 64)
        cpu.reg_write(arm.UC_ARM_REG_SP, STACK)
        cpu.reg_write(arm.UC_ARM_REG_LR, END | 1)
        self.start = cpu.context_save()
        if watched:
            for site in (
                0x639BAA6C,
                0x639BAB02,
                0x63D4F12C,
                0x63D4F154,
                0x639BAB1C,
                0x6011F130,
                0x6011F410,
                self.bell_site,
                0x63D4E602,
            ):
                cpu.hook_add(uc.UC_HOOK_CODE, self._visit, begin=site, end=site)
        self.run(0x639D35EC, r0=0x81000000, r1=BASE, r2=0x68)
        check((self.get(0x644D1A40), self.get(0x644D1A3C)) == (0xF4000000, 0xF4004000), "MMIO bases")
        check(
            (self.get(0xF4000084), self.get(0xF4000088), self.get(0xF4000090), self.get(0xF4005000))
            == (0x81000000, 0x81000000, BASE, 0x68),
            "Boot register operands",
        )
        cpu.mem_protect(0xF4000000, 4096, uc.UC_PROT_READ)
        self.run(0x63D4EF20, r0=DRIVER)
        self.run(0x63D4E5E6, r0=DRIVER + 0x4BBC, r1=24)
        self.put(DRIVER + 8, route.channel)
        self.put(DRIVER + 0x14, route.pool)
        self.put(DRIVER + 0x4BA8, 1)
        self.put(DRIVER + 0x4BB0, 1, ES, CAPACITY)
        self.run(0x639BB278, 0x639BB298, r6=route.first, r9=route.pool, r10=route.first + COUNT * SIZE)
        check(self.state() == (512, 0, 0), "Initial pool")
        check(
            self.data(route.pool + 12, 4096)
            == b"".join(pack(route.first + i * SIZE, SIZE) for i in range(COUNT)),
            "Original pool population",
        )
        if watched:
            check(self.visits[0x63D4F154] == COUNT, "Pool insertion count")
        # Four initial arguments belong to the separate ENC_START command.
        for _ in range(4):
            self.run(0x63D4F12C, r0=route.pool)
        check(self.state() == (508, 0, 4), "After four start reservations")

    def _visit(self, cpu, pc, width, _):
        self.visits[pc] += 1

    def put(self, address, *values):
        self.cpu.mem_write(address, pack(*values))

    def data(self, address, count):
        return bytes(self.cpu.mem_read(address, count))

    def get(self, address):
        return word(self.data(address, 4))

    def state(self):
        return struct.unpack("<III", self.data(self.route.pool, 12))

    def run(self, start, end=END, *, retained=False, **registers):
        cpu = self.cpu
        if not retained:
            cpu.context_restore(self.start)
        for key, value in registers.items():
            cpu.reg_write(REG[int(key[1:])], value)
        self.visits.clear()
        # The counterexamples stop at interior instructions in the same blocks.
        cpu.ctl_flush_tb()
        try:
            cpu.emu_start(start | 1, end, count=100_000)
        except uc.UcError as e:
            raise ValueError(f"Unbound ARM access at {cpu.reg_read(arm.UC_ARM_REG_PC):#x}: {e}") from e
        check(cpu.reg_read(arm.UC_ARM_REG_PC) == end, f"Expected ARM endpoint {end:#x}")
        self.windows += 1
        return cpu.reg_read(REG[0])

    def decode_create(self, observed):
        """Check the observed word through the two original branches before both unmodeled calls."""
        check(type(observed) is int and 0 <= observed <= 0xFFFFFFFF, "Bad CREATE word")
        if not observed:
            self.run(0x639D380E, 0x639D37D6, r6=observed)
            return None
        self.run(0x639D380E, 0x639D381C, r6=observed, r5=0)
        self.run(0x639D26CA, 0x639D26D0, r0=observed)
        return self.cpu.reg_read(REG[4])

    def retire(self, opcode, prior, sequence=0):
        """Replay a release, channel close or END up to the register poll, on both sides of the lock."""
        route = Route(0) if opcode == 0x11 else self.route
        before, after = {
            0x23: (0x639D3078, 0x639D30AE if route.channel else 0x639D308C),
            0x10: (0x639D26EC, 0x639D2720 if route.channel else 0x639D26FE),
            0x11: (0x639D27A8, 0x639D27B0),
        }[opcode]
        end = {0x23: 0x639D30D2, 0x10: 0x639D2742, 0x11: 0x639D27CE}[opcode]
        check(len(prior) == 64 and self.data(route.command, 64) == prior, "Stale packet to retire")
        if opcode == 0x11 and self.route.channel:
            self.cpu.mem_protect(HEADER & ~4095, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        self.put(0xF4004000, 0xA5A5A5A5, 0xA5A5A5A5)
        owner = self.run(before, after, r0=route.channel, r1=sequence)
        check(owner == route.lock and self.cpu.reg_read(REG[1]) == 0xFFFFFFFF, "Retirement lock request")
        self.run(after + 4, end, retained=True)
        check(
            self.get(route.doorbell) == 0x80000000 and self.get(route.doorbell ^ 4) == 0xA5A5A5A5,
            "Retirement doorbell",
        )
        check(self.data(HEADER, 64) == self.original_table, "Retirement changed mailbox table")
        actual = self.data(route.command, 64)
        expected = bytearray(prior)
        expected[1] = opcode
        if opcode == 0x23:
            expected[5] = sequence
        check(actual == expected, "Unexpected retirement command stores")
        if opcode == 0x11 and self.route.channel:
            self.cpu.mem_protect(HEADER & ~4095, 4096, uc.UC_PROT_READ)
        return actual

    def send(self, parameter, prior, auxiliary=b""):
        check(len(parameter) == 524 and len(prior) == 64, "Picture input size")
        check(
            (word(parameter, 0x150), word(parameter, 0x154), len(auxiliary))
            in ((0, 0, 0), (AUX, 0x10016, 22)),
            "Auxiliary input",
        )
        if auxiliary:
            self.cpu.mem_write(AUX, auxiliary)
        self.cpu.mem_write(PARAM, parameter)
        route = self.route
        self.cpu.mem_write(route.command, prior)
        self.put(0xF4004000, 0xA5A5A5A5, 0xA5A5A5A5)
        available, tail, head = self.state()
        check(available == 508 and self.get(DRIVER + 0x4BC0) == 0, "Unreleased command")
        blocks = tuple(self.get(route.pool + 12 + 8 * ((head + i) % COUNT)) for i in range(11))
        check(
            len(set(blocks)) == 11
            and all(
                route.first <= a < route.first + COUNT * SIZE and (a - route.first) % SIZE == 0
                for a in blocks
            ),
            "Pool block range",
        )
        before, after = (0x639D2E0E, 0x639D2E12) if route.channel else (0x639D2DEC, 0x639D2DF0)
        owner = self.run(0x639B95F0, before, r0=DRIVER, r1=PARAM)
        check(owner == route.lock and self.cpu.reg_read(REG[1]) == 0xFFFFFFFF, "Lock request")
        check(self.cpu.reg_read(REG[4]) == route.channel, "Channel choice")
        if self.watched:
            check(
                [self.visits[x] for x in (0x639BAA6C, 0x639BAB02, 0x63D4F12C)] == [7, 4, 11],
                "Allocation calls",
            )
        sp = self.cpu.reg_read(arm.UC_ARM_REG_SP)
        operands = self.data(sp + 0x50, 52)
        check(self.state() == (497, tail, (head + 11) % COUNT), "Reservation count")
        check(self.get(DRIVER + 0x4BC0) == 1, "Command quota")
        # The two original post-lock instructions set r6 by different routes.
        self.run(after, 0x639D2F88, retained=True)
        check(self.get(route.doorbell) == 0x80000000, "Selected doorbell")
        check(self.get(route.doorbell ^ 4) == 0xA5A5A5A5, "Opposite doorbell changed")
        check(self.data(HEADER, 64) == self.original_table, "Changed mailbox table")
        if self.watched:
            check(
                self.visits[self.bell_site] == 1 and self.visits[0x6011F410] >= 5, "Doorbell and translations"
            )
        return Submission(
            self.data(route.command, 64),
            blocks,
            self.data(DRIVER + 0x4BC8, 524),
            operands,
            self.data(blocks[0], 64),
            self.data(blocks[2], 64),
        )

    def accept(self, post, result, nonvcl, vcl, prior):
        """Independent callback window with observed arguments. No ACK, IRQ or fabricated device output."""
        check(len(result) == len(nonvcl) == len(vcl) == 64 and len(prior) == 140, "Result input size")
        check(
            (word(result), word(result, 8))
            == (0x20000 | 0x101 * self.route.channel, word(post.command, 4) >> 16),
            "Wrong picture result",
        )
        check((word(result, 12), word(result, 16)) == post.blocks[7:9], "Result addresses")
        self.cpu.mem_write(RESPONSE, result)
        self.cpu.mem_write(OUTPUT, prior)
        for address, value in zip(post.blocks[7:9], (nonvcl, vcl), strict=True):
            self.cpu.mem_write(address, value)
        _, tail, head = self.state()
        exit_code = self.run(0x639B6194, r0=DRIVER, r1=OUTPUT, r2=RESPONSE)
        check(exit_code == 0 and self.get(DRIVER + 0x4BC0) == 0, "Return and quota")
        check(self.state() == (508, (tail + 11) % COUNT, head), "Returned blocks")
        for i, index in enumerate(RETURN_ORDER):
            check(
                self.data(self.route.pool + 12 + 8 * ((tail + i) % COUNT), 8)
                == pack(post.blocks[index], SIZE),
                "Return order",
            )
        if self.watched:
            check(
                [self.visits[x] for x in (0x63D4F154, 0x639BAB1C, 0x63D4E602)] == [11, 11, 1], "Release calls"
            )
        return self.data(OUTPUT, 140)


def controls(images, watched):
    """Construct parameters only. None of these trials consumes a response."""
    rows = {}
    endpoints = {}
    windows = 0
    for case in ("first", "image", "shifted", "nested", "final", "quota", "empty", "small"):
        fill = 0x5A if watched else 0xA5
        machine = Encoder(images, watched=watched, fill=fill)
        parameter = bytearray(524)
        parameter[12:16] = pack(0x271FA400 if case == "image" else 0x27000000)
        parameter[28:36] = pack(1, 1)
        if case in ("quota", "empty", "small"):
            address, value, stop = {
                "quota": (DRIVER + 0x4BC0, 24, 0x639B9608),
                "empty": (POOL, 0, 0x639BAA7E),
                "small": (POOL + 12 + 4 * 8 + 4, 63, 0x639BAA34),
            }[case]
            machine.put(address, value)
            machine.cpu.mem_write(PARAM, bytes(parameter))
            machine.run(0x639B95F0, stop, r0=DRIVER, r1=PARAM)
            check(machine.get(POOL + 8) == 4, "Unexpected reservation")
            endpoints[case] = hex(stop)
        else:
            auxiliary = b""
            if case == "nested":
                parameter[7] = 1
                parameter[336:344] = pack(AUX, 0x10016)
                auxiliary = bytes(range(22))
            if case == "final":
                parameter[4] = 1
            if case == "shifted":
                # Vary only the initial slot. A complete address is never stored at +12.
                fill ^= 255
            rows[case] = machine.send(bytes(parameter), bytes([fill]) * 64, auxiliary)
            item = rows[case]
            check(item.command[:2] == b"\x01\x1f" and item.command[12] == 0, "Picture header")
            check(word(item.command, 16) == FIRST + 4 * SIZE - ALIAS, "First OPA address")
            check(item.first == parameter[12:76], "Image descriptor copy")
            check(item.parameter == parameter, "Retained parameter")
            if auxiliary:
                check(machine.data(item.blocks[3], 22) == auxiliary, "Auxiliary copy")
        windows += machine.windows
    plain = rows["first"]
    changed = rows["image"]
    check(
        plain.command == changed.command
        and plain.first[4:] == changed.first[4:]
        and word(plain.first) != word(changed.first),
        "Image and mailbox pointer alias",
    )
    check(
        word(plain.command, 24) == 0
        and word(rows["nested"].command, 24) == 0x81F10200
        and word(rows["nested"].third, 4) == 0x81F10600,
        "Nested conversion",
    )
    check(rows["final"].command[8] == 1 and plain.command[8] == 0, "Final flag")
    residue = [
        i for i, (x, y) in enumerate(zip(plain.command, rows["shifted"].command, strict=True)) if x != y
    ]
    check(residue == [2, 3, 13, 14, 15, *range(56, 64)], "Unwritten slot bytes")
    return {
        "guard_endpoints": endpoints,
        "preserved_offsets": residue,
        "windows": windows,
        "first_opa": hex(word(plain.command, 16)),
        "nested_opa": hex(word(rows["nested"].command, 24)),
        "image_control": [hex(word(item.first)) for item in (plain, changed)],
    }


def exercise(dev, capture=None, capture_sha256=None, stripes=None, static_luma=False, cold=None):
    if (capture is None) != (capture_sha256 is None):
        raise ValueError("Pass --capture and --capture-sha256 together")
    if stripes is not None:
        check(capture is not None and stripes in ("on", "off"), "--ccnr-movie-stripes requires a capture")
    if static_luma:
        check(stripes == "on", "--imola-static-luma requires --ccnr-movie-stripes on")
    if cold is not None:
        check(cold in ("on", "off") and static_luma, "--cold-channel requires --imola-static-luma")
    images = ensure_ready(dev)
    plain = controls(images, False)
    check(controls(images, True) == plain, "Controls changed with hooks")
    output = {"controls": plain}
    if capture is not None:
        from tools.research._avcam_imola_capture import compare

        output["capture"] = compare(images, capture, capture_sha256, stripes, static_luma, cold)
    return output


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dev", type=Path, required=True, help="ILCE-6400 v2.00 0700_part_image/dev")
    cli.add_argument("--capture", type=Path, help="optional P62, P72, P73 or E1300029 QMP recording manifest")
    cli.add_argument("--capture-sha256", help="expected capture manifest digest")
    cli.add_argument(
        "--ccnr-movie-stripes",
        choices=("on", "off"),
        help="verify the selected CCNR mode and both register banks on E1300029 captures",
    )
    cli.add_argument(
        "--imola-static-luma",
        action="store_true",
        help="verify the static IMOLA input and decode every video picture with FFmpeg",
    )
    cli.add_argument(
        "--cold-channel",
        choices=("on", "off"),
        help="verify CREATE register observations and the first channel on E1300031 captures",
    )
    opts = cli.parse_args(argv)
    try:
        result = exercise(
            opts.dev,
            opts.capture,
            opts.capture_sha256,
            opts.ccnr_movie_stripes,
            opts.imola_static_luma,
            opts.cold_channel,
        )
    except (OSError, KeyError, ValueError, TypeError, struct.error) as error:
        cli.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
