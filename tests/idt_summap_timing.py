"""E1600031. Predictions for the selected ILCE-6400 EC profiles, independent of execution."""

from __future__ import annotations

from dataclasses import dataclass
from struct import unpack_from

from tests import idt_summap_meter as grid

# The two geometry constants and two time scales are live-ins. The linked
# experiment compares them to the descriptor passed by the guest on every post.
PITCH = 0x1134
PERIOD = 0x412B56
LAST = 0x3C9
FLOOR = 2
OFFSET = 0x1C94 - 0x144
THRESHOLDS = (0x15E8, 0x14E8, 0x1453, 0x13E8)
MANUAL = ((0x40AC, (1,)),)
METER = ((0x4038, (1, 1, 0)),)


def swap(value, high):
    """Exchange one adjacent pair across the last column of the selected strip."""
    if value not in (42, 334, 420, 484, 528):
        raise ValueError("unmeasured edge")
    a, b = (value, value - 1) if high else (value - 1, value)
    plane = [0] * grid.N
    plane[91:99] = [40] * 3 + [42] * 5 if value == 42 else [value] * 8
    plane[99], plane[99 + grid.WIDTH] = a, b
    return grid.Trial(f"{value}-{int(high)}", tuple(plane), (grid.active(*range(6)),))


def bias(value):
    if value not in (-1, 0, 1):
        raise ValueError("only adjacent signed steps")
    return ((0x4055, (value & 255, 1, 1)),)


def adjustment(mean, reference):
    """First update, nine selected samples, both signs of the difference."""
    distance = abs(mean - reference) * grid.weight(9) // 256
    mag = distance // 2
    tail = max(0, mag - 16)
    sign = 1 if mean <= reference else -1
    return tuple(
        sign * n for n in (distance, min(128, mag), min(8, (tail + 32) // 64), min(72, (tail + 1) // 2))
    )


def rounded(n):
    if not 1 <= n <= 4:
        raise ValueError("outside ordinary four-count window")
    return n if n == 1 else (n + 1) & ~1


def count(code):
    for i, cut in enumerate(THRESHOLDS, 1):
        if code >= cut:
            return i
    raise ValueError("below observed thresholds")


def elapsed(code, table):
    """E1893 default exponent path, using only the indexed low halfwords."""
    if not 0x13E8 <= code <= 0x15E8:
        raise ValueError("outside measured fine code range")
    power, row = divmod(4096 - code, 256)
    factor = 65536 + unpack_from("<H", table, 4 * row)[0]
    return factor * 256_000_000 >> (16 - power)


def avoid(raw):
    """Only the branch with both profile bytes clear."""
    if not 0 <= raw <= 65535:
        raise ValueError("expected an unsigned halfword")
    if raw < 0xEC:
        return 0xEC
    for end in (0x2179, 0x8342, 0xA3CF):
        if end - 406 <= raw < end:
            return end
    return raw


@dataclass(frozen=True)
class Timing:
    whole: int
    line: int
    phase: int
    raw: int
    packed: int


def timing(duration, intervals):
    """Predict the first lane for the captured descriptor and mode 0x302."""
    if intervals not in (2, 4) or not PERIOD < duration < intervals * PERIOD:
        raise ValueError("duration does not fit the tested frame")
    whole, residual = divmod(duration, PERIOD)
    line = max(FLOOR, LAST - max(residual - OFFSET, 0) // PITCH)
    phase = intervals - 1 - whole
    raw = (line * PITCH + (phase & 1) * PERIOD) >> 8
    return Timing(whole, line, phase, raw, avoid(raw))
