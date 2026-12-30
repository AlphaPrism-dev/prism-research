"""E1600029. Independent predictions and constructed inputs for one paused EC profile.

No firmware execution here. A point is a caller input to the original
registration routine. A sample is already a sum-map halfword.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product

WIDTH, HEIGHT = 44, 30
N = WIDTH * HEIGHT
CENTRE = 212
KERNEL = tuple(product(range(-2, 3), repeat=2))


@dataclass(frozen=True)
class Points:
    # Triples of ordinal, status word and signed offset. The fixtures with
    # nonzero offsets include a point at zero, fixing the native reference.
    rows: tuple[tuple[int, int, int], ...]
    gates: tuple[int, int] = (1, 1)
    tag_offset: int = 0


def active(*indices):
    return Points(tuple((i, 0x10, 0) for i in indices))


def mask(points):
    """Project the 25 by 17 lattice, then perform a square closing with radius two."""
    centres = set()
    for i, status, delta in points.rows:
        if not 0 <= i < 703:
            raise ValueError("outside point buffer")
        if i >= 425 or not status & 0x30 or status & 0x90CF or abs(delta) >= 18:
            continue
        x, y = 44 + 23 * (i % 25), 29 + 23 * (i // 25)
        centres.add(((43 * 103 * (x - 1) + 32768) >> 16, (29 * 153 * y + 32768) >> 16))
    dilated = {(x + u, y + v) for x, y in centres for u, v in KERNEL}
    return {WIDTH * y + x for x, y in dilated if all((x + u, y + v) in dilated for u, v in KERNEL)}


def bitmap(selected):
    result = bytearray(180)
    for cell in selected:
        result[cell // 8] |= 128 >> (cell % 8)
    return bytes(result)


def log_code(product, table):
    exponent = product.bit_length() - 1
    return 256 * exponent + table[(product << (31 - exponent)) >> 23 & 255]


def weight(n):
    if n > 400:
        return max(0, (500 - n) * 256 // 100)
    return min(256, n * 256 // (N // 40))


def correction(mean, gain, table):
    """G3 preview only. All selected means exceed the reference here."""
    reference = log_code(0x2880, table) - 0x800
    magnitude = (mean - reference) * gain // 256
    scaled = magnitude // 2
    beyond = max(0, scaled - 16)
    return (-magnitude, -min(scaled, 128), -min(8, (beyond + 32) // 64), -min(72, (beyond + 1) // 2))


def area_cases():
    # Prefix of the point lattice, then isolated points on the last row.
    for count, prefix, tail in (
        (32, 21, ()),
        (33, 21, (424,)),
        (34, 22, ()),
        (399, 181, (424,)),
        (400, 182, ()),
        (401, 182, (424,)),
        (499, 227, (424,)),
        (500, 227, (400, 424)),
        (501, 227, (400, 412, 424)),
        (988, 425, ()),
    ):
        yield count, active(*range(prefix), *tail)


@dataclass(frozen=True)
class Trial:
    label: str
    samples: tuple[int, ...]
    records: tuple[Points, ...]
    role: str = "preview"


def trials():
    dark = (0,) * N
    bright = (65535,) * N
    centre = active(CENTRE)
    yield Trial("captured", dark, ())
    yield Trial("without-points", bright, ())
    yield Trial("later-pause", dark, (), "previewB")
    yield Trial("recording", dark, (), "recA")
    yield Trial("recording-bright", bright, (centre,), "recA")
    for value in (0, 4, 5, 6, 7, 21, 22, 0x7FFF, 0x8000, 0xFFFE, 0xFFFF):
        yield Trial(f"uniform-{value}", (value,) * N, (centre,))
    for i in (0, 637, 638, 639, N - 1):
        yield Trial(f"peak-{i}", dark[:i] + (65535,) + dark[i + 1 :], (centre,))
    for count, record in area_cases():
        yield Trial(f"area-{count}", bright, (record,))
    for gates in ((0, 0), (0, 1), (1, 0)):
        yield Trial(f"gates-{gates}", bright, (Points(centre.rows, gates),))
    for status in (0, 0x11, 0x20, 0x30, 0x8010):
        yield Trial(f"status-{status}", bright, (Points(((CENTRE, status, 0),)),))
    for delta in (-18, -17, 17, 18):
        record = Points((*centre.rows, (CENTRE + 1, 0x10, delta)))
        yield Trial(f"offset-{delta}", bright, (record,))
    yield Trial("past-lattice", bright, (active(425, 702),))
    yield Trial("duplicate", bright, (centre, active(0)))
    yield Trial("future", bright, (centre, Points(active(0).rows, tag_offset=256)))
    # Each position on its own. Consecutive rasters sweep every u16 value.
    for i in range(425):
        yield Trial(f"point-{i}", tuple((i * N + j) & 65535 for j in range(N)), (active(i),))


def stripes(role):
    """Move exactly nine equal samples across the edge of a nine-cell mask."""
    row = active(*range(6))
    for value in (0x3FFE, 0xFFFF):
        for inside in range(10):
            # Two adjacent raster rows. The x positions and histogram stay fixed.
            cells = [0] * N
            for i in range(9):
                cells[91 + i + (0 if i < inside else WIDTH)] = value
            yield Trial(f"stripe-{value}-{inside}", tuple(cells), (row,), role)


def startup_trials(role):
    dark = (0,) * N
    yield Trial("original", dark, (), role)
    yield Trial("stale-flag", dark, (), role)
    yield from stripes(role)
    full = tuple(65535 if 91 <= i < 100 else 0 for i in range(N))
    yield Trial("no-record", full, (), role)
    yield Trial("no-weight", full, (Points(active(*range(6)).rows, (1, 0)),), role)
