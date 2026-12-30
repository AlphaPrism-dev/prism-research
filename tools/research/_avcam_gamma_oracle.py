"""Integer reference for the ILCE-6400 EC gamma Unicorn harness.

Python keeps the input model separate from Unicorn registers, hooks and output buffers.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import struct

from tools.research.avcam_image import ORIL_BASE


DIRECTORY = 0x64564EC8
ADJUST = 0x64564EAC
EFFECT = 0x64564E70
PRIMARY = 0x63F7B439
ALTERNATE = 0x63F7B411
PROFILE = 0x63F7B3EF
PERMUTATION = (1, 0, 3, 2, 5, 4, 7, 6, 8)
# The default ten-anchor expansion covers 0 to 13 * 1024 in 27 intervals.
MIDDLE = tuple(i * 13312 // 27 for i in range(28))
LEVELS, DELTAS, LEVEL_LOG = 0x63E7EC02, 0x63E7EB5A, 0x63E7EA58
Words = tuple[int, ...]


def endpoints(exponents: Words) -> Words:
    """Right endpoints of nine dyadic bands, in 13-bit position units."""
    bounds = (0, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192)
    if len(exponents) != 9 or any(not 0 <= e <= 6 for e in exponents):
        raise ValueError("Invalid EC subdivision exponents")
    result = []
    for lo, hi, e in zip(bounds, bounds[1:], exponents):
        n = 1 << e
        if (hi - lo) % n:
            raise ValueError("Nonintegral EC spacing")
        result.extend(min(8191, lo + j * (hi - lo) // n) for j in range(1, n + 1))
    if len(result) != 96:
        raise ValueError("Expected 96 positions")
    return tuple(result)


def interpolate(value: int, curve: Words) -> int:
    """Piecewise linear correction in the record's 16-bit value domain."""
    if len(curve) != 1025 or not 0 <= value <= 65535:
        raise ValueError("Expected 1025 knots and a 16-bit input")
    k, f = divmod(value, 64)
    return ((64 - f) * curve[k] + f * curve[k + 1] + 32) // 64


def quantize(value: int) -> int:
    return min(1023, (value + 32) // 64)


def inverse(codes: Words, exponents: Words, query: int) -> Words:
    """Return all six report fields, with the distinct E2407 inverse axis."""
    if codes[-1] - codes[0] <= 1:
        return ()
    query = max(codes[0] + 1, min(codes[-1] - 1, query))
    i = bisect_right(codes, query) - 1
    left, right = codes[i:i + 2]
    for band, power in enumerate(exponents):
        count = 1 << power
        if i < count:
            width = 32 << max(0, band - 1)
            step = width // (count + int(band == 0))
            low = (width + i * step) if band else (i + 1) * step
            high = low + step
            span = right - left
            scaled = ((right - query) * low + (query - left) * high + span // 2) // span
            return query, left, right, low, high, scaled // 4
        i -= count
    raise ValueError("Incomplete inverse axis")


def logarithm(value: int, lookup: Words) -> int:
    if value == 0:
        return 0
    power = value.bit_length() - 1
    k, f = divmod((value << (11 - power)) - 2048, 16)
    return 1024 * power + ((16 - f) * lookup[k] + f * lookup[k + 1] + 8) // 16


def tone_result(codes: Words, positions: Words, query: int, log: Words, exp: Words,
                middle: tuple[Words, Words]) -> Words:
    """E2317 with clipping enabled and the result retained."""
    def sample(x, left, right, a, b):
        if left == right:
            return a
        return ((right - x) * a + (x - left) * b) // (right - left)

    def sixteenths(table, value):
        k, f = divmod(value, 16)
        return ((16 - f) * table[k] + f * table[k + 1] + 8) // 16

    if not 0 <= query <= codes[-1]:
        raise ValueError("Tone query outside the admitted code range")
    i = bisect_right(codes[:-1], query)
    first = sample(query, codes[i - 1] if i else 0, codes[i],
                   positions[i], positions[min(95, i + 1)])
    first = min(first, 4095)
    log_code = logarithm(first, log)
    level = min(log_code, 12287)
    xs, ys = middle
    j = bisect_right(xs[1:-1], level)
    adjusted = sample(level, xs[j], xs[j + 1], ys[j], ys[j + 1])
    exponent, fraction = divmod(adjusted, 1024)
    mantissa = 2048 + sixteenths(exp, fraction)
    shift = 11 - exponent
    target = (mantissa + ((1 << shift) // 2)) >> shift
    i = bisect_right(positions[1:], target)
    result = sample(target, positions[i], positions[min(95, i + 1)],
                    codes[i - 1] if i else 0, codes[i])
    return first, log_code, adjusted, target, result


@dataclass(frozen=True)
class Record:
    address: int
    values: Words
    exponents: Words
    positions: Words

    @property
    def metadata(self) -> Words:
        return tuple(self.exponents[i] for i in PERMUTATION)

    def corrected(self, curve: Words | None) -> Words:
        if curve is None:
            return self.values
        return tuple(interpolate(x, curve) for x in self.values)


@dataclass(frozen=True)
class Case:
    """Inputs chosen before execution. Mode numbers do not imply a menu setting."""
    profile: int = 0
    marker: int = 1
    primary: int = 0
    alternate: int = 0
    cap_mode: int = 0
    secondary: int = 0
    adjust: int = 0
    effect: int = 0
    override: int = 0
    replacement: int = 0
    bank: int = 0
    query: int = 500

    @property
    def lane(self) -> int:
        return int(self.marker not in (0, 4))

    @property
    def capture_index(self) -> int:
        return int(self.cap_mode == 17 or self.secondary == 2)

    @property
    def correction(self) -> tuple[int, int] | None:
        if self.effect:
            return EFFECT, self.effect
        if self.adjust:
            return ADJUST, self.adjust + 3
        return None


class Tables:
    """Read the identity-checked image directly, independently of the VM's memory."""

    def __init__(self, data: bytes):
        def read(addr: int, fmt: str) -> Words:
            if addr < ORIL_BASE or addr + struct.calcsize("<" + fmt) > ORIL_BASE + len(data):
                raise ValueError(f"Outside the updater image at {addr:#x}")
            return struct.unpack_from("<" + fmt, data, addr - ORIL_BASE)

        self.primary = read(PRIMARY, "26B")
        self.alternate = read(ALTERNATE, "26B")
        self.profile = read(PROFILE, "34B")
        self.log = read(0x63E75AFE, "129H")
        self.exp = read(0x63E75A7C, "65H")
        if read(LEVEL_LOG, "129H") != self.log:
            raise ValueError("The two log tables differ")
        self.levels = read(LEVELS, "28H")
        self.deltas = [read(DELTAS + 56 * i, "28h") for i in range(3)]
        self.records = {}
        for slot, addr in enumerate(read(DIRECTORY, "72I")):
            if not addr:
                continue
            values = read(addr, "96I")
            exponents = read(addr + 384, "9I")
            if values[-1] > 65535 or sorted(values) != list(values):
                raise ValueError(f"Invalid record in slot {slot}")
            self.records[slot] = Record(addr, values, exponents, endpoints(exponents))
        self.curves = {}
        for bank, size in ((ADJUST, 7), (EFFECT, 14)):
            for idx, addr in enumerate(read(bank, f"{size}I")):
                curve = read(addr, "1025H")
                if curve[0] or curve[-1] != 65535 or sorted(curve) != list(curve):
                    raise ValueError(f"Invalid correction table at {addr:#x}")
                self.curves[bank, idx] = (addr, curve)
        addresses = sorted({a for a, _ in self.curves.values()})
        if (len({r.address for r in self.records.values()}) != 36 or len(self.records) != 36
                or len({r.positions for r in self.records.values()}) != 5
                or len(addresses) != 14 or any(b - a < 2050 for a, b in zip(addresses, addresses[1:]))):
            raise ValueError("Unexpected EC bank geometry")
        self.replacements = {}
        for mode, addr in ((1, 0x64564CF0), (2, 0x64564B4C)):
            meta = read(addr - 36, "9I")
            self.replacements[mode] = read(addr, "96I") + tuple(meta[i] for i in PERMUTATION)

    def middle(self, row: int, gate: int) -> tuple[Words, Words]:
        if not gate or not 32 <= row <= 35:
            return MIDDLE, MIDDLE
        offsets = self.deltas[row - 32] if row != 35 else (0,) * 28
        xs = tuple(logarithm(x, self.log) for x in self.levels)
        ys = tuple(logarithm(x + delta, self.log) for x, delta in zip(self.levels, offsets))
        return xs, ys

    def pair(self, case: Case) -> tuple[int, int]:
        """Predict the two selector bytes for the bounded ordinary and PP routes."""
        if case.profile:
            return self.profile[2 * case.profile + case.lane], self.profile[2 * case.profile]
        if case.alternate:
            if case.primary > 2:
                raise ValueError("Alternate selector outside the tested primary domain")
            table, row = self.alternate, case.alternate
        else:
            table, row = self.primary, case.primary
        return table[2 * row + case.lane], table[2 * row]

    def packet(self, row: int, case: Case, column: int = 1) -> Words:
        record = self.records[2 * row + column]
        curve = self.curves[case.correction][1] if case.correction else None
        return tuple(map(quantize, record.corrected(curve))) + record.metadata
