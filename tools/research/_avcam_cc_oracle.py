"""Numerical expectations for the ILCE-6400 color-correction replay.

Python keeps the independent scalar predictions and fixtures in the Unicorn harness.
The optional E8146 case uses QEMU calibration. No physical device is modelled.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import struct

from tools.research.avcam_image import ORIL_BASE


# The two color fields are deliberately independent. Nonzero standalone color wins
# the color lookup, but the PP field still controls level and the late replacement.
PP_CODES = (0, 15, 16, 17, 18, 19, 20, 21, 23, 22, 24, 25, 22, 22, 22, 24, 24, 24, 25, 25, 25, 26, 27)
MATRIX = (0, 1, 7, 2, 3, 26, 8, 9, 10, 3, 0, 11, 0, 26, 26, 6, 6, 14, 5, 4, 0, 6, 17, 4, 20, 23, 24, 25)
VECTOR = (0, 1, 8, 2, 3, 30, 9, 10, 11, 3, 0, 12, 0, 0, 0, 4, 4, 26, 27, 4, 24, 25, 21, 4, 20, 19, 28, 29)
# Offsets in the tuning record. These displace the ordinary path-specific lookup.
LUT_ROWS = {15: 0x15E, 16: 0x15F, 17: 0x15C, 18: 0x15C, 19: 0x15C, 20: 0x15C,
            21: 0x15E, 22: 0x160, 23: 0x15C, 24: 0x160, 25: 0x160, 26: 0x161, 27: 0x161}
CORRECTION = (-3, 5, -7, 11, 0, 17, 19, 23)
PRESETS = {4: (17, -9, -18, 13, 51, -36, 38, -27), 5: (-23, 14, 24, -8, 13, 12, -22, -9)}
SCENES = {23: (0, 0, 1), 27: (0, 0, 2), 26: (13, 18, 3)}
GAINS = (51, 62, 81, 73)
SPECIAL = (-39, 22, 43, -17)
PREVIOUS = (111, -112, 113, -114, 115, 116, 117, 118)
FIXED = (-59, -23, -59, -23, 64, 64, 64, 64)
CALIBRATION = (-41, 28, -24, 13, 61, 93, 25, 117, 35, -13, -19, 47, -38, 19, 43, -30,
               13, -37, 31, -22, 38, -57, 14, -34)


@dataclass(frozen=True)
class Case:
    """Inputs to one bounded experiment. The only paths are callback and SetDevelopParam."""

    develop: bool = False
    color: int = 1
    scene: int = 0
    delay: int = 0
    rates: tuple[int, int] = (3, 7)
    q6: int = 43
    pp: int = 0
    level: int = 8
    frame: int = 0x403
    xy: tuple[int, int] = (20800, 12345)
    saturation: int = 0
    pp_saturation: int = 0
    contrast: int = 0
    hue: int = 0
    lut: int = 0x12
    still_space: int = 0
    movie_space: int = 0
    # Change one term of row 1 without altering any other input.
    bump: int | None = None
    start_slot: int = 0
    bank_flag: int = 0
    tag: int = 2
    counter: int = 0
    passes: int = 1
    # The following controls exercise the final submitter's object selection.
    alternate: int = 0
    chroma_object: bool = True
    grid_object: bool = True
    mirror_flag: int | None = None  # Separate prefix ending at the chroma return.

    @property
    def color_code(self) -> int:
        return self.color or PP_CODES[self.pp]

    @property
    def strength(self) -> int:
        return self.level if self.pp else 8

    @property
    def lut_offset(self) -> int:
        ordinary = (0x154 if self.develop else 0x150) + 2 * (self.still_space == 1)
        return LUT_ROWS.get(self.color_code, ordinary + (self.color_code == 4))

    @property
    def lut_bytes(self) -> tuple[int, ...]:
        # Selected and decoy rows. All are valid three-plane references.
        active = (self.lut, 1, 0x11, 2)
        decoy = (self.lut ^ 0x10, 0, 0x10, 1)
        routes = decoy + active if self.develop else active + decoy
        return routes + (1, 0, 0, 1, 0x11, 0, 0x12, 2, 1, 0x10)

    @property
    def lut_mode(self) -> int:
        return self.lut_bytes[self.lut_offset - 0x150]

    @property
    def convert(self) -> bool:
        # The constructed modes entering 0x63ad08c8 are 1 and 2, respectively.
        return not self.develop and bool(self.lut_mode & 0x10)

    @property
    def held(self) -> bool:
        return not self.develop and self.frame == 0x40D

    @property
    def bank(self) -> int:
        return 2 + int(bool(self.bank_flag)) if self.develop else 0


def record(row: int, bump: int | None) -> tuple[int, ...]:
    if row == 30:
        return (0,) * 24  # The zero record in the image, checked before the replay.
    return tuple(value + row * (i == 0) + 16 * (row == 1 and i == bump)
                 for i, value in enumerate(CALIBRATION))


def clamp(value: int, lower: int, upper: int) -> int:
    return max(lower, min(value, upper))


def weights(x: int, y: int) -> tuple[int, ...]:
    """The E2660 Q8 model for the thresholds supplied by this replay."""
    height = clamp(y, 8000, 22000)
    if height <= 16000:
        nominal = (height - 8000) * 256 // 8000
    else:
        # The upper arm divides two *unsigned* low words.
        nominal = ((height - 22000) * 256 & 0xFFFFFFFF) // ((16000 - 22000) & 0xFFFFFFFF)
    wa = 256 - clamp((y - 10000) * 256 // 4000, 0, 256)
    wb = clamp((y - 18000) * 256 // 2000, 0, 256)
    if y <= 16384:
        center = 16384 + ((16384 - y) * 293 + 128) // 256
    elif y <= 20520:
        center = 16384 - ((y - 16384) * 174 + 128) // 256
    else:
        center = 13568 - ((y - 20520) * 102 + 128) // 256
    limit = 1900 if x <= center else 1400
    distance = 0 if x > center and not 10000 <= y <= 20000 else abs(x - center)
    cross = 256 * clamp(distance - 100, 0, limit) // limit
    return nominal, wa, 256 - wa - wb, wb, cross


@dataclass(frozen=True)
class Chroma:
    xy: tuple[int, int]
    header: tuple[int, ...]
    factors: tuple[int, ...]
    calculated: tuple[int, ...]
    adjusted: tuple[int, ...]
    expanded: bool
    history: tuple[int, ...]
    published: tuple[int, ...]


def adjust(case: Case, row: tuple[int, ...], calculated: tuple[int, ...],
           mode: int, expanded: bool) -> tuple[int, ...]:
    if mode in (1, 2):
        scales = (case.q6 or 64,) * 4 if mode == 1 else GAINS
        products = (v * k + 32 for v, k in zip(calculated[4:], scales, strict=True))
        return calculated[:4] + tuple(p // 64 if p >= 0 else -((-p) // 64) for p in products)
    if expanded:
        # Fresh mode-3 adjustments from the full B vector at weight 256.
        a, b, d, e = SPECIAL
        delta = (0, d, 0, e, a, 0, 0, b)
        return tuple(row[i] + CORRECTION[i] + row[i + 8] + delta[i] for i in range(8))
    step = case.strength if 1 <= case.strength <= 7 else 8
    return tuple(value + step * delta // 8
                 for value, delta in zip(calculated, PRESETS.get(mode, (0,) * 8), strict=True))


def blend(row: tuple[int, ...], corrections: tuple[int, ...], factors: tuple[int, ...]) -> tuple[int, ...]:
    """Keep the separate signed floors of the nominal, regional and cross blends."""
    n, wa, wc, wb, cross = factors
    calculated = []
    for i, correction in enumerate(corrections):
        a = row[i] + correction
        b, c = a + row[i + 8], a + row[i + 16]
        nominal = ((256 - n) * a + n * b) // 256
        region = (wa * a + wc * c + wb * b) // 256
        calculated.append(((256 - cross) * nominal + cross * region) // 256)
    return tuple(calculated)


def calibrated_chroma(select: int, lut_mode: int, point: bytes, thresholds: bytes,
                      records: bytes, adjustment: bytes) -> Chroma:
    """E8146 only. Empty fresh contributions leave the initializer's P+0x604 pair."""
    x, y = struct.unpack("<2H", point)
    low, _, high, start, end, rise, fall, _, left, dead = struct.unpack("<10H", thresholds)
    # y is also the nominal peak P+0x606. Only the falling C-to-B ramp and
    # the left side of this segment of the reference curve occur here.
    center = 13568 - ((y - 20520) * 102 + 128) // 256
    if not (select in (0, 1) and low < y < high and start < rise < fall < y < end
            and 20520 < y <= 25640 and x <= center and dead < left):
        raise ValueError("Outside the E8146 color calibration domain")
    wb = (y - fall) * 256 // (end - fall)
    cross = clamp(center - x - dead, 0, left - dead) * 256 // (left - dead)
    factors = (256, 0, 256 - wb, wb, cross)
    correction = struct.unpack("<4B4b", adjustment)
    row = 4 * select
    values = blend(struct.unpack_from("<24h", records, 48 * row), correction[4:] + correction[:4], factors)
    published = tuple(clamp(v, -256 if i < 4 else 0, 255) for i, v in enumerate(values))
    return Chroma((x, y), (row, row, 255, 255, lut_mode), factors, values, values,
                  False, tuple(v << 16 for v in values), published)


def predict(case: Case, iteration: int = 0) -> Chroma:
    code = case.color_code
    ordinary = (MATRIX[code], VECTOR[code], {15: 4, 16: 5}.get(code, 255))
    matrix, vector, mode = SCENES.get(case.scene, ordinary)
    header = (matrix, vector, mode, 255, case.lut_mode)
    # Mode byte H+4 = 18 or 19 takes H+0x2e8 instead of the usual pair.
    xy = (0, 16000) if case.scene == 23 else (0, 0) if code == 9 else case.xy
    factors = weights(*xy)
    row = record(vector, case.bump)
    calculated = blend(row, CORRECTION, factors)
    expanded = mode == 3 and not case.develop and iteration >= case.delay
    adjusted = adjust(case, row, calculated, mode, expanded)
    history = tuple(v << 16 for v in adjusted)
    if expanded and case.delay:
        # Constant inputs across calls. Before the transition, history equals calculated.
        ticks = iteration - case.delay + 1
        limits = tuple(ticks * ((v << 16) // 60) for v in case.rates)
        history = tuple(clamp(target, (calculated[i] << 16) - limits[i // 4],
                              (calculated[i] << 16) + limits[i // 4])
                        for i, target in enumerate(history))
    stabilized = tuple((v + 32768) // 65536 for v in history)
    gain = max(0, 256 + case.saturation * 13 + case.pp_saturation * 7)
    fine = 256 - 17 * case.contrast if -3 <= case.contrast <= 3 else 256
    first = tuple(clamp(v + sign * 11 * case.hue, -256, 255)
                  for v, sign in zip(stabilized[:4], (1, -1, 1, -1), strict=True))
    last = tuple(clamp((v * gain * fine + 32768) // 65536, 0, 255) for v in stabilized[4:])
    published = FIXED if 12 <= case.pp <= 20 else first + last
    return Chroma(xy, header, factors, calculated, adjusted, expanded,
                  (0,) * 8 if case.held else history, PREVIOUS if case.held else published)


@lru_cache(maxsize=3)
def planes(reference: int) -> tuple[int, ...]:
    """Three deterministic signed-byte planes with two zero-displacement controls."""
    data = [((17 * i + 37 * reference + 3) % 128) - 64 for i in range(1215)]
    # At full level both displaced chroma coordinates are zero in these nodes.
    for index, triple in [(40, (-11, 0, 0)), (372, (17, -42, 43))]:
        for channel, delta in enumerate(triple):
            data[index + 405 * channel] = delta
    return tuple(data)


def lookup(table: tuple[int, ...], value: int) -> int:
    result = table[min(abs(value), len(table) - 1)]
    return -result if value < 0 else result


@dataclass(frozen=True)
class Tables:
    permutation: tuple[int, ...]
    expand: tuple[int, ...]
    compress: tuple[int, ...]

    @classmethod
    def from_image(cls, image: bytes) -> Tables:
        def read(address: int, fmt: str) -> tuple[int, ...]:
            return struct.unpack_from("<" + fmt, image, address - ORIL_BASE)

        permutation = read(0x63E69238, "405H")
        if (sorted(permutation) != list(range(405)) or read(0x63E69562, "5h") != tuple(range(0, 257, 64))
                or read(0x63E6956C, "9h") != tuple(range(-128, 129, 32))):
            raise ValueError("Unexpected color grid layout")
        return cls(permutation, read(0x63E6957E, "129H"), read(0x63F6BDF7, "513B"))

    def node(self, index: int, deltas: tuple[int, ...], level: int, convert: bool) -> tuple[int, bool]:
        """Return the packed word and whether the two chroma lookups must run."""
        y, rem = divmod(index, 81)
        cb, cr = divmod(rem, 9)
        y, cb, cr = 64 * y, 32 * (cb - 4), 32 * (cr - 4)
        dy, db, dr = (d * level // 8 if 1 <= level <= 7 else d for d in deltas)
        displaced = (cb + 3 * db // 4, cr + 3 * dr // 4)
        converted = convert and any(displaced)
        if converted:
            u, v = (lookup(self.expand, x) for x in displaced)
            y_out = clamp(y + dy, 0, 256) + (0x6EB * u + 0xD17 * v) // 65536
            cb_out = lookup(self.compress, (0x3F45 * u - 0x71E * v) // 16384)
            cr_out = lookup(self.compress, (0x3EF2 * v - 0x4B1 * u) // 16384)
            dy = clamp(clamp(y_out, 0, 256) - y, -64, 63)
            db = clamp((cb_out - cb) * 0x1555 // 4096, -64, 63)
            dr = clamp((cr_out - cr) * 0x1555 // 4096, -64, 63)
        return ((dy & 127) << 16) | ((db & 127) << 8) | (dr & 127), converted

    def bank(self, case: Case, data: tuple[int, ...] | None = None) -> tuple[bytes, int]:
        words = [0] * 405
        count = 0
        if data is None:
            data = planes(case.lut_mode & 15)
        if len(data) != 1215:
            raise ValueError("Expected three complete 405-byte planes")
        for logical, physical in enumerate(self.permutation):
            words[physical], converted = self.node(logical, data[logical::405], case.strength, case.convert)
            count += converted
        return struct.pack("<405I", *words), count
