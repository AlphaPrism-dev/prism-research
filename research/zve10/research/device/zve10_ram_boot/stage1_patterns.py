"""W0 spatial model for the ten measured ZV-E10 2.03 CamHead profiles."""
import argparse
import csv
from functools import lru_cache
import hashlib
import json
import re
from pathlib import Path
import struct
import sys

if __package__:
    from .check_stage1_tpg import check
    from .stage1_gain import gain_sample
else:
    from check_stage1_tpg import check
    from stage1_gain import gain_sample


def pattern(mode, x, y, color, regs):
    """Pattern contribution in 12-bit units at CamHead coordinates."""
    if mode == 0:
        return 0 if x & (8, 16, 4)[color] else 4095
    if mode == 6:
        return 0 if y & (2, 4, 1)[color] else 4095
    if mode in (1, 2, 3, 7, 8):
        # 330c/3308 hold horizontal/vertical start and span.
        # 3310 contains the last X group origin and last Y coordinate.
        dx = x % ((regs[4] >> 16) + 4) - (regs[3] & 0x1fff)
        dy = y % ((regs[4] & 0x1fff) + 1) - (regs[2] & 0x1fff)
        h = 0 <= dx < (regs[3] >> 16)
        v = 0 <= dy < (regs[2] >> 16)
        if mode == 1:
            return dx * regs[8] if h else 0
        if mode == 7:
            return dy * regs[8] if v else 0
        if mode == 3:
            if color == 0 and h:
                return dx * regs[8]
            if color == 2 and v:
                return dy * regs[8]
            return 0
        return 4095 * ((h and v) if regs[1] & 0x10000 else (h or v))
    if mode == 4:
        return 4095 if x % 4 == 0 else 0
    if mode in (5, 9):
        axis, coord, stride = (16, x, 4) if mode == 5 else (0, y, 1)
        limit = (regs[4] >> axis) & 0x1fff
        pos = coord + ((regs[10] >> axis) & 0x1fff)
        if limit:
            quadrant, phase = divmod(pos, limit + stride)
            ramp = max(0, limit - phase) if quadrant & 1 else phase
            if quadrant & 2:
                ramp = -ramp
        else:
            ramp = pos
        return ((regs[9] + ramp) << 4) >> (regs[1] & 15)
    raise ValueError(f"unknown profile {mode}")


def advance(seed, steps):
    """Move a 25-bit dither phase by a signed number of four-pixel groups."""
    def step(v):
        if steps < 0:
            return (v >> 1) | (((v ^ (v >> 3)) & 1) << 24)
        return ((v << 1) & 0x1ffffff) | (((v >> 24) ^ (v >> 2)) & 1)

    def apply(columns, v):
        z = 0
        while v:
            bit = v & -v
            z ^= columns[bit.bit_length()-1]
            v ^= bit
        return z

    power = [step(1 << k) for k in range(25)]
    n = abs(steps)
    while n:
        if n & 1:
            seed = apply(power, seed)
        power = [apply(power, v) for v in power]
        n >>= 1
    return seed


def timed_seed(log):
    """Resolve phase before accessing pixels. Verified preview geometry only."""
    if "S1T_CURRENT " not in log and "S1T_FIRST " not in log:
        return None
    if not re.search(r"^S1T_GEOMETRY [345] 0208048d$", log, re.M):
        raise ValueError("unexpected preview geometry")
    starts = re.findall(r"^S1T_FIRST (\d+) (\d+) (\d+) (\d+) (\d+)$", log, re.M)
    ends = re.findall(r"^S1T_CURRENT (\d+)$", log, re.M)
    if len(starts) != 1 or len(ends) != 1:
        raise ValueError("missing or ambiguous preview timing")
    first, armed, _, elapsed, gap = map(int, starts[0])
    current = int(ends[0])
    if (first - armed) % 256 != 1 or elapsed == 0 or gap >= 26000:
        raise ValueError("initial preview edge not confirmed")
    frames = (current - first) & 255
    if max(first, current) > 255 or not 1 <= frames < 150:
        raise ValueError("invalid preview frame interval")
    # Calibrated first visible group at 0438=0001001c relative to state 1.
    return advance(1, 15721 + frames * (521 * 1166 + 6))


def dither_offsets(seed):
    """3418[0] in the measured mode. Seed holds b[0:25] oldest first."""
    if not 0 < seed < 1 << 25:
        raise ValueError("expected a nonzero 25-bit phase")
    seed = advance(seed, -24)
    while True:
        index = ((seed >> 14) & 4) | ((seed >> 7) & 2) | (seed & 1)
        yield (0, 1, 2, 3, 0, -3, -2, -1)[index]
        seed = ((seed << 1) & 0x1ffffff) | (((seed >> 24) ^ (seed >> 2)) & 1)


def quarter_seed(prefix):
    """First 100 W0 samples of the quarter-gain ramp resolve 25 bits."""
    seed = 0
    for group in range(25):
        words = struct.unpack_from("<4H", prefix, group * 8)
        delta = sum((w >> 2) - 96 - group for w in words)
        if not -3 <= delta <= 3 or any(w & 3 for w in words):
            raise ValueError("invalid quarter-gain ramp")
        seed = (seed << 1) | (delta & 1)
    return seed


@lru_cache(None)
def preview_phases(reference=13305032):
    """Local calibration around quarter-3418-02. No claim about power-on state."""
    step = 607492
    return tuple(advance(reference, k*step) for k in range(-1, 5))


def identify_phase(prefix, mode, regs, gains):
    """Use only 100 samples to select a phase for the tagged or ramp probe."""
    if len(prefix) != 200 or mode not in (0, 1) or regs[0] & 0xf0 != 0xf0:
        raise ValueError("expected a tagged or ramp probe prefix")
    if gains[:4] == [64]*4 and mode == 1:
        return quarter_seed(prefix)
    matches = []
    for seed in preview_phases():
        stream = dither_offsets(seed)
        samples = []
        for x in range(100):
            if x % 4 == 0:
                delta = next(stream)
            c = x & 1
            level = regs[5+c]
            code = min(level >> 16, (level & 4095) + pattern(mode, x+4, 28, c, regs))
            samples.append(gain_sample(code, gains[2*c], delta))
        if struct.pack("<100H", *samples) == prefix:
            matches.append(seed)
    if len(matches) != 1:
        raise ValueError(f"no unique phase in calibrated preview range: {matches}")
    return matches[0]


def frame(mode, regs, gains=(256,)*6, origin=0x1001c, seed=None):
    """Measured 2016 x 1122 W0 path, firmware presets and 0438 origin."""
    x0, y0 = ((origin >> 16) & 0x3fff) * 4, origin & 0x3fff
    lower = [word & 4095 for word in regs[5:8]]
    upper = [(word >> 16) & 4095 for word in regs[5:8]]

    @lru_cache(None)
    def row(parity, phase, dither=None):
        pixels = []
        width = 4 if mode in (6, 7, 9) else 2016
        for x in range(width):
            color = parity + (x & 1)
            code = min(upper[color], lower[color] + pattern(mode, x+x0, phase, color, regs))
            if not regs[0] & (128 >> (x & 3)):
                code = 0
            pixels.append(gain_sample(code, gains[2*(x & 1)+parity], dither))
        return struct.pack(f"<{width}H", *pixels) * (2016 // width)

    def key(y):
        if mode in (2, 3, 7, 8):
            start = regs[2] & 0x1fff
            phase = y % ((regs[4] & 0x1fff) + 1)
            if not start <= phase < start + (regs[2] >> 16):
                return 0
            if mode == 3:
                return phase if y & 1 else 0
            if mode == 7:
                return phase
            return start
        if mode == 6:
            return y % 8
        if mode == 9:
            limit = regs[4] & 0x1fff
            return y % (4 * (limit + 1)) if limit else y
        return 0

    if seed is None:
        return b"".join(row(y & 1, key(y)) for y in range(y0, y0 + 1122))
    offsets = dither_offsets(seed)
    output = bytearray()
    for y in range(y0, y0 + 1122):
        rows = [row(y & 1, key(y), d) for d in range(-3, 4)]
        for i in range(0, 4032, 8):
            output.extend(rows[next(offsets) + 3][i:i+8])
        for _ in range(17):
            next(offsets)
    return bytes(output)


def read_run(folder, seed=None):
    result = check(folder)
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    mode = result[1]
    regs = [int(v, 16) for v in result[2:13]]
    log = report["runs"]["stage1-tpg"]
    windows = re.search(r"^S1T_WINDOWS((?: [0-9a-f]{8}){14})$", log, re.M)
    if not windows:
        raise ValueError(f"{folder}: missing window sample")
    words = [int(w, 16) for w in windows[1].split()]
    if "tpg_window" in report:
        window = report["tpg_window"]
        off = int(window.lstrip("x"), 16)
        displacement = 0x10000 if window == "x438" else 2
        i = (off - 0x428) // 4
        shift = re.search(r"^S1T_SHIFT (.+)$", log, re.M)
        end = {0x430: 504, 0x438: 504, 0x440: 502, 0x448: 502, 0x458: 501}[off] << 16 | 1161
        expected = [0xf3000000 + off, *words[i:i+2], 0x1001c, end]
        if (words[i:i+2] != [0x1001c - displacement, end - displacement] or not shift or
                [int(w, 16) for w in shift[1].split()] != expected):
            raise ValueError(f"{folder}: window change or restoration unconfirmed")
    process = re.search(r"^S1T_PROCESS((?: [0-9a-f]{8}){21})$", log, re.M)
    if not process:
        raise ValueError(f"{folder}: missing processing sample")
    state = [int(w, 16) for w in process[1].split()]
    gains = state[14:20]
    phase = timed_seed(log)
    if phase is not None:
        if words[4] != 0x1001c or seed not in (None, phase):
            raise ValueError(f"{folder}: phase or origin disagrees with timing")
        seed = phase
    raw = (folder / "tpg.raw").read_bytes()
    if state[20] == 1 and seed is None:
        if words[4] != 0x1001c:
            raise ValueError(f"{folder}: uncalibrated origin")
        seed = identify_phase(raw[:200], mode, regs, gains)
    if state[20] != int(seed is not None):
        raise ValueError(f"{folder}: unsupported 3418 flags")
    if seed is not None and "S1T_PROBE 00003418 00000000 00000001 00000001 00000000" not in log:
        raise ValueError(f"{folder}: missing 3418 readback or restoration")
    if "tpg_sweep" in report or (seed is not None and mode == 1):
        expected = ([64]*4 if report.get("tpg_quarter") else [129, 255, 257, 511]) + [256]*2
        trace = " ".join(f"{v}/{v}/{v}/256" for v in expected)
        if gains != expected or f"S1T_GAIN {trace} flags=000068b4/{state[20]:08x}" not in log:
            raise ValueError(f"{folder}: gain change or restoration unconfirmed")
    elif gains != [256]*6:
        raise ValueError(f"{folder}: unexpected gain")
    predicted = frame(mode, regs, gains, origin=words[4], seed=seed)
    if report.get("tpg_quarter") and quarter_seed(raw[:200]) != seed:
        raise ValueError(f"{folder}: incorrect phase")
    if raw != predicted:
        diffs = [i for i, (a, b) in enumerate(zip(memoryview(raw).cast("H"),
                                                memoryview(predicted).cast("H"))) if a != b]
        i = diffs[0]
        raise ValueError(f"{folder}: {len(diffs)} differences, first at x={i%2016} y={i//2016}")
    return [*result[:13], f"{words[4]:08x}", " ".join(map(str, gains)), seed, hashlib.sha256(raw).hexdigest()]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--phases", type=Path, help="CSV with run and seed columns")
    args = parser.parse_args()
    phases = {}
    if args.phases:
        with args.phases.open(encoding="utf-8-sig") as source:
            phases = {r["run"]: int(r["seed"]) for r in csv.DictReader(source) if r["seed"]}
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["run", "profile", *(f"reg{v:04x}" for v in range(0x3300, 0x332c, 4)),
                  "reg0438", "coefficients", "seed", "raw_sha256"])
    for directory in args.folders:
        out.writerow(read_run(directory, phases.get(directory.name)))
