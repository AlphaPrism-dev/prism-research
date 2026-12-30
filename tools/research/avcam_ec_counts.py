"""E1300013. Verify the ILCE-6400 EC count and secondary-code conversion.

Python drives the existing ARM Unicorn bindings and compares their output
to an integer model. Only the original image with its packaged mode byte
is admitted. No snapshot, device or hardware model is required.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from struct import iter_unpack, pack, unpack, unpack_from

import unicorn as uc
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research import avcam_linked_v2_specs as stock
from tools.research.avcam_image import ORIL_BASE, parse_header

DEFAULT_DEV = PROJECT_ROOT / "firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev"
IMAGE = "nflasha3_unpacked/av-cam.bin"
GOT = 0x645A21E4
MODE = 0x6441CA6A
ENTRY = 0x63DB5676
LOOKUP = 0x63B4D32C
SECONDARY = 0x63B4D6E0
TABLE = 0x63E6AC2A
TABLE_DIGEST = "7c381f71d185d53308e066b279c05d34f022f67b25bee90c4e1ce9d9c0bf1420"
# Ordered by descending unsigned halfword input. The first flag has
# priority over the second for the lookup and alone selects these cuts.
CUTS = (
    (0x1A3A, 0x19E8, 0x193A, 0x18E8, 0x183B, 0x17E8, 0x16E8),
    (0x19F8, 0x19A5, 0x18F8, 0x18A5, 0x17F8, 0x17A5, 0x16A5),
)
CODES = (7, 4, 6, 3, 5, 2, 1)
RANK = (0, 120, 240, 480, 960, 300, 600, 1200)
RATIOS = ((60000, 1001), (50, 1), (48, 1))
SCRATCH, SP, RETURN = 0x18500000, 0x18502000, 0x18503000
GPRS = tuple(arm.UC_ARM_REG_R0 + i for i in range(13))
SAVED = tuple(0x54C00000 + i for i in range(4, 12))


def check(actual, expected, what: str) -> None:
    if actual != expected:
        raise ValueError(f"{what}: got {str(actual)[:144]}, expected {str(expected)[:144]}")


def ensure_ready(dev: Path = DEFAULT_DEV) -> bytes:
    path = dev / IMAGE
    if not path.is_file():
        raise FileNotFoundError(f"Missing {path}. Run python -m tools.research.unpack_firmware "
                                "firmware/Update_ILCE6400V200.exe and pass its 0700_part_image/dev directory")
    check(path.stat().st_size, 16_674_456, "av-cam.bin size")
    image = path.read_bytes()
    check(sha256(image).hexdigest(), stock.AVCAM_SHA256, "av-cam.bin SHA-256")
    check(parse_header(image).base, ORIL_BASE, "ORIL base")
    return image


def logarithmic_code(num: int, den: int) -> int:
    """Return 4096 + ceil(256 * log2(num / den)) exactly for the tested positive ratios."""
    if num <= 0 or den <= 0:
        raise ValueError("Expected a positive ratio")
    # ceil(log2(a/b)) is the bit length of floor((a-1)/b) for a >= b.
    a, b = num ** 256, den ** 256
    if a >= b:
        return 4096 + ((a - 1) // b).bit_length()
    return 4096 - ((b // a).bit_length() - 1)


@dataclass(frozen=True)
class Thresholds:
    columns: tuple[tuple[int, ...], ...]

    def __post_init__(self):
        if len(self.columns) != 3 or any(len(column) != 64 for column in self.columns):
            raise ValueError("Expected three columns of 64 rows")
        for column in self.columns:
            if not (0 <= column[-1] < column[0] <= 0xFFFF and
                    all(left > right for left, right in zip(column, column[1:]))):
                raise ValueError("Expected strictly descending halfwords")

    @classmethod
    def from_image(cls, image: bytes):
        start = TABLE - ORIL_BASE
        data = image[start:start + 65 * 6]
        check(sha256(data).hexdigest(), TABLE_DIGEST, "count thresholds")
        first, *rows = iter_unpack("<3H", data)
        check(first, (0x17E8, 0x17A5, 0x17A5), "preceding triplet")
        return cls(tuple(zip(*rows, strict=True)))

    def count(self, value: int, first: int, second: int) -> tuple[int, int]:
        if not 0 <= value <= 0xFFFF or first not in (0, 1) or second not in (0, 1):
            raise ValueError("Expected a halfword and two binary flags")
        for limit, tag in zip(CUTS[first], CODES, strict=True):
            if value >= limit:
                return 0, tag
        column = self.columns[1 if first else 2 if second else 0]
        # The guest checks rows 1..63, then returns 64 without fetching a threshold.
        pos = bisect_left(column, -value, hi=63, key=int.__neg__)
        return pos + 1, 0

    def residuals(self):
        return [(index, row, stored - logarithmic_code(num, den * row))
                for index, (num, den) in enumerate(RATIOS)
                for row, stored in enumerate(self.columns[index], 1)
                if stored != logarithmic_code(num, den * row)]

    def edges(self, first: int, second: int) -> list[int]:
        cuts = (*CUTS[first], *self.columns[1 if first else 2 if second else 0])
        return sorted({0, 65535, *(code + shift for code in cuts for shift in (-1, 0, 1))})


class Converter:
    """Run the original routine from entry to return, including both stores."""

    def __init__(self, image: bytes):
        check(sha256(image).hexdigest(), stock.AVCAM_SHA256, "converter image")
        check(unpack_from("<I", image, GOT + 0x25B4 - ORIL_BASE)[0], MODE - 2, "mode object")
        check(image[MODE - ORIL_BASE], 0, "table selection byte")
        self.cpu = cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        cpu.mem_map(ORIL_BASE, (len(image) + 4095) & ~4095, uc.UC_PROT_READ)
        cpu.mem_write(ORIL_BASE, image)
        for page in {ENTRY & ~4095, LOOKUP & ~4095}:
            cpu.mem_protect(page, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        cpu.mem_map(SCRATCH, 0x3000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        cpu.reg_write(arm.UC_ARM_REG_CPSR, 0x10)
        cpu.reg_write(arm.UC_ARM_REG_SP, SP)
        for register, value in zip(GPRS[4:12], SAVED, strict=True):
            cpu.reg_write(register, value)
        cpu.mem_write(SP, pack("<3I", SCRATCH + 4, 0x15E8, 0x3CA))

    def call(self, pc: int, *args: int) -> int:
        cpu = self.cpu
        for index, value in enumerate(args):
            cpu.reg_write(GPRS[index], value)
        cpu.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        try:
            cpu.emu_start(pc | 1, RETURN, count=1024)
        except uc.UcError as error:
            raise ValueError(f"Entry {pc:#x}, args {args}, PC {cpu.reg_read(arm.UC_ARM_REG_PC):#x}: "
                             f"{error}") from error
        if cpu.reg_read(arm.UC_ARM_REG_PC) != RETURN or cpu.reg_read(arm.UC_ARM_REG_SP) != SP:
            raise ValueError(f"Return or stack mismatch at {cpu.reg_read(arm.UC_ARM_REG_PC):#x} "
                             f"from {pc:#x}, args {args}")
        return cpu.reg_read(GPRS[0])

    def convert(self, value: int, first: int, second: int) -> tuple[int, int]:
        self.cpu.mem_write(SCRATCH, b"\xa5" * 8)
        self.call(ENTRY, value, first, second, SCRATCH)
        return unpack("<II", self.cpu.mem_read(SCRATCH, 8))

    def observe_edges(self, table: Thresholds) -> int:
        reads, stores = [], []

        def observe(vm, kind, va, width, value, _):
            if kind == uc.UC_MEM_READ:
                reads.append((vm.reg_read(arm.UC_ARM_REG_PC), va, width))
            else:
                stores.append((va, width, value))

        hooks = [self.cpu.hook_add(uc.UC_HOOK_MEM_READ, observe, begin=TABLE, end=TABLE + 65 * 6 - 1),
                 self.cpu.hook_add(uc.UC_HOOK_MEM_WRITE, observe, begin=SCRATCH, end=SCRATCH + 7)]
        trials = 0
        try:
            for a, b in ((0, 0), (0, 1), (1, 0), (1, 1)):
                for value in table.edges(a, b):
                    reads.clear()
                    stores.clear()
                    count, tag = table.count(value, a, b)
                    check(self.convert(value, a, b), (count, tag), "boundary result")
                    check(stores, [(SCRATCH, 4, count), (SCRATCH + 4, 4, tag)], "ordered result stores")
                    col = 1 if a else 2 * b
                    expected = [(0x63B4D346, TABLE + row * 6 + 2 * col, 2)
                                for row in range(1, min(count, 63) + 1)]
                    check(reads, expected, f"table cells at {value:#x}/{a}/{b}")
                    check(tuple(self.cpu.reg_read(reg) for reg in GPRS[4:12]), SAVED, "saved registers")
                    trials += 1
        finally:
            for hook in hooks:
                self.cpu.hook_del(hook)
        return trials


def verify(dev: Path, *, reverse=False) -> dict:
    image = ensure_ready(dev)
    table = Thresholds.from_image(image)
    residuals = table.residuals()
    check(residuals, [(0, 16, 3), (0, 32, 3), (2, 7, 3)], "logarithmic residuals")
    guest = Converter(image)
    rank = [guest.call(SECONDARY, code) for code in range(9)]
    check(rank, [*RANK, 0], "secondary comparisons")
    edges = guest.observe_edges(table)
    streams = {}
    ordinary = Thresholds(tuple(tuple(logarithmic_code(num, den * row) for row in range(1, 65))
                                for num, den in RATIOS))
    for first, second in ((0, 0), (0, 1), (1, 0), (1, 1)):
        stream = bytearray(2 * 65536)
        differences = []
        for value in reversed(range(65536)) if reverse else range(65536):
            got = guest.convert(value, first, second)
            expected = table.count(value, first, second)
            if got != expected:
                raise ValueError(f"Conversion {value:#x}/{first}/{second}: got {got}, expected {expected}")
            if ordinary.count(value, first, second) != got:
                differences.append(value)
            stream[value * 2:value * 2 + 2] = bytes(got)
        streams[f"{first}{second}"] = dict(sha256=sha256(stream).hexdigest(),
                                           differing_inputs=list(map(hex, sorted(differences))))
    check(streams["10"], streams["11"], "first flag priority")
    check(ensure_ready(dev), image, "updater after verification")
    return dict(image_sha256=stock.AVCAM_SHA256, table_sha256=TABLE_DIGEST, comparisons=262144,
                boundary_trials=edges, residuals=residuals, secondary=rank, streams=streams)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dev", type=Path, help="ILCE-6400 updater's extracted 0700_part_image/dev directory")
    parser.add_argument("--reverse", action="store_true", help="visit the input halfwords in descending order")
    args = parser.parse_args(argv)
    try:
        result = verify(args.dev, reverse=args.reverse)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
