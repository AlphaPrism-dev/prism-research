"""Check single-frame live CamHead gain experiments, with TPG off."""
import argparse
from array import array
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__:
    from .check_stage1_probes import BASELINE, OFFSETS
    from .stage1_patterns import dither_offsets, gain_sample, preview_phases, timed_seed
else:
    from check_stage1_probes import BASELINE, OFFSETS
    from stage1_patterns import dither_offsets, gain_sample, preview_phases, timed_seed

DEFAULT_FRONT = (0,)*4 + (1024,)*4 + (0,1023,1023,1023)
CHAIN = (0,)*8 + (300,17,33,65)
FRONT = {
    "offsets": (17,34,51,68) + DEFAULT_FRONT[4:],
    "scales": (0,0,0,0,512,768,1280,1536) + DEFAULT_FRONT[8:],
    "combined": (65,98,131,164,512,768,1280,1536) + DEFAULT_FRONT[8:],
    "3020": DEFAULT_FRONT[:8] + (64,1023,1023,1023),
    "limits": DEFAULT_FRONT[:8] + (0,0,0,0),
    "null": (0,)*8 + DEFAULT_FRONT[8:],
    "fractional": (37,66,115,139,513,985,1201,1777,27,1023,1023,1023),
    "caps": DEFAULT_FRONT[:8] + (0,17,33,65),
    "pedestal": (0,)*8 + (127,1023,1023,1023),
    "negative": (640,700,730,800,1024,1024,1024,1024,128,1023,1023,1023),
    "double": (37,66,115,139,513,985,1201,1777,128,1023,1023,1023),
    "double-caps": CHAIN,
    "floor": (700,701,702,703,513,985,1201,1777,0,1023,1023,1023),
}
SHIFT_ENDS = {"x430":504, "x438":504, "x440":502, "x448":502, "x458":501, "y438":504, "y458":501}
FRONT.update(dict.fromkeys(SHIFT_ENDS, FRONT["null"]))
CHAINS = ("chain", "bypass", "bit3", "bit8", "bit9", "bit10", "bit12", "chain-dither")
CASES = {
    "zero": (0, 0, 0, 0, 256, 256),
    "green": (0, 512, 512, 0, 256, 256),
    "rb": (512, 0, 0, 512, 256, 256),
    "spare": (256, 256, 256, 256, 0, 0),
    "dither": (0, 0, 0, 0, 256, 256),
    **{name: (256,)*6 for name in ("unity", "3000", "3010", "3024", *FRONT)},
    **{name: (129,255,257,511,256,256) for name in CHAINS},
    "double": (512,)*6, "double-caps": (512,)*6,
}
FRONT.update(dict.fromkeys(CHAINS, CHAIN))
PROBES = {"3000": (0x3000, 64), "3010": (0x3010, 0),
          "3024": (0x3024, 512), "dither": (0x3418, 1), "chain-dither": (0x3418, 1),
          "bypass": (0x1c0, 0x7fbc),
          **{f"bit{b}": (0x1c0, 0x68b4 | (1 << b)) for b in (3,8,9,10,12)}}


def front_sample(sample, x, y, regs=DEFAULT_FRONT):
    """From the right-edge reference in W0 units to a 12-bit pre-gain code."""
    lane = 2*(y & 1) + (x & 1)
    color = (y & 1) + (x & 1)
    scaled = ((sample - regs[lane]) * regs[4+lane] + 2048) >> 12
    return min(4*regs[9+color] + 3, max(0, scaled + regs[8]))


def live_sample(sample, x, y, regs, gains, delta=None, start=0, end=2004):
    """Measured 14-bit input units. The margin bypasses the first coefficient bank."""
    code = front_sample(sample, x, y, regs) if start <= x < end else sample >> 2
    return gain_sample(code, gains[2*(x & 1)+(y & 1)], delta)


def check_constants(pixels, case, regs, gains, start, end, top, bottom, seed):
    """Check outputs independent of the scene, excluding unobserved edge inputs."""
    if seed is None and case in ("dither", "chain-dither"):
        def matches(s):
            stream = dither_offsets(s)
            return all(live_sample(0, x, 0, regs, gains, next(stream)) == pixels[x]
                       for x in range(0, 100, 4))
        seed, = filter(matches, preview_phases())
    if case == "dither":
        if sys.byteorder != "little":
            pixels = array("H", pixels)
            pixels.byteswap()
        if gain_frame(bytes(len(pixels)), gains, seed) != pixels.tobytes():
            raise ValueError("live dither mismatch")
        return seed, len(pixels)
    if case not in CHAINS and case != "limits" and all(regs[4:8]):
        return seed, gains[:4].count(0)*565488
    stream = dither_offsets(seed) if seed else None
    checked = 0
    for y in range(1122):
        if not top <= y < bottom:
            if not any(pixels[2016*y+start:2016*y+end]):
                raise ValueError("expected an uncorrected live row")
            continue
        if stream:
            for x in range(0, 2016, 4):
                delta = next(stream)
                if start <= x < end:
                    for lane in range(4):
                        if live_sample(0, x+lane, y, regs, gains, delta) != pixels[2016*y+x+lane]:
                            raise ValueError(f"dither mismatch at {x+lane},{y}")
                    checked += 4
            for _ in range(17):
                next(stream)
        else:
            for x in (start, start+1):
                if regs[4+2*(y & 1)+(x & 1)] and case != "limits":
                    continue
                expected = live_sample(0, x, y, regs, gains, start=start, end=end)
                if case == "limits":
                    expected = 12  # Observed ceiling throughout this particular exposure.
                values = pixels[2016*y+x:2016*y+end:2]
                if values.count(expected) != len(values):
                    raise ValueError(f"{case}: nonuniform lane on row {y}")
                if case != "limits":
                    checked += len(values)
    return seed, checked


def live_frame(samples, regs, gains, seed=None, window=(0,2004,0,1122)):
    """W0-aligned input, expressed in units of the repeated reference samples."""
    if len(samples) != 2016*1122 or len(regs) != 12:
        raise ValueError("expected a full raster and twelve correction words")
    left, right, top, bottom = window
    codes = array("H")
    for i, sample in enumerate(samples):
        y, x = divmod(i, 2016)
        if not 0 <= sample <= 16380 or sample & 3:
            raise ValueError("input outside measured domain")
        inside = top <= y < bottom and left <= x < right
        codes.append(front_sample(sample, x, y, regs) if inside else sample >> 2)
    return gain_frame(codes, gains, seed)


def gain_frame(codes, gains, seed=None):
    """Apply the measured gain stage to 2016 x 1122 unshifted pre-gain samples."""
    if len(codes) != 2016 * 1122 or len(gains) != 6:
        raise ValueError("expected one frame and six gain words")
    stream = dither_offsets(seed) if seed is not None else None
    result = array("H")
    for y in range(1122):
        for x in range(0, 2016, 4):
            delta = next(stream) if stream else None
            for lane in range(4):
                code = codes[2016*y+x+lane]
                if not 0 <= code <= 4095:
                    raise ValueError("invalid pre-gain code")
                gain = gains[2*(lane & 1) + (y & 1)]
                result.append(gain_sample(code, gain, delta))
        if stream:
            for _ in range(17):
                next(stream)
    if sys.byteorder != "little":
        result.byteswap()
    return result.tobytes()


def verify_state(report):
    case = report["live_gain"]
    log = report["runs"]["stage1-tpg"]
    if (report.get("error") or report["rdcw0_live_exit"] or
            "STAGE1_TPG_DONE stop_ok=1 p2_frames=1" not in log or
            not re.search(r"^S1T_P2_SUM frames=1 .* rw100=0 .* aif4_rec=3 ", log, re.M) or
            "DMM free rc=00000000 cmd=00008004 status=00000000" not in log.split("STAGE1_TPG_DONE")[-1]):
        raise ValueError("incomplete capture or cleanup")

    def words(tag):
        line, = re.findall(r"^S1T_" + tag + r" (.+)$", log, re.M)
        return [int(v, 16) for v in line.split()]

    state = dict(BASELINE)
    state[0x100] = 0x1d4
    gains = CASES[case]
    for k, value in enumerate(gains):
        state[0x3400+4*k] = value
    if case in FRONT:
        expected = FRONT[case]
        for k, value in enumerate(expected):
            state[0x3000+4*k] = value
        pairs = " ".join(f"{end}/{orig}" for end, orig in zip(expected, DEFAULT_FRONT))
        if f"S1T_FRONT {pairs}" not in log:
            raise ValueError("front settings changed or restoration failed")
    if case in PROBES:
        off, value = PROBES[case]
        if words("PROBE") != [off, state[off], value, value, state[off]]:
            raise ValueError("probe changed or restoration failed")
        state[off] = value
    windows = words("WINDOWS")
    if case in SHIFT_ENDS:
        offset = int(case[1:], 16)
        index = (offset - 0x428)//4
        end = SHIFT_ENDS[case] << 16 | 1161
        displacement = {"y458":16, "y438":4}.get(case, 0x10000)
        desired = [0x1001c - displacement, end - displacement]
        if (windows[index:index+2] != desired or
                words("SHIFT") != [0xf3000000+offset, *desired, 0x1001c, end]):
            raise ValueError("window was not held and restored")
    if len(windows) != 14:
        raise ValueError("missing window configuration")
    origin = windows[4] >> 16
    oy = windows[4] & 0x3fff
    top = max(0, (windows[12] & 0x3fff) - oy)
    bottom = min(1122, (windows[13] & 0x3fff) + 1 - oy)
    if (top, bottom) != {"y438": (4,1122), "y458": (0,1118)}.get(case, (0,1122)):
        raise ValueError("unexpected correction rows")
    start = 4 * max(0, (windows[12] >> 16) - origin)
    end = 4 * min(504, (windows[13] >> 16) + 1 - origin)
    if (start, end) != {"x438": (4,2008), "x458": (0,2000)}.get(case, (0,2004)):
        raise ValueError("unexpected correction window")
    if words("ACTIVE") != [0]*11 or words("PROCESS") != [state[k] for k in OFFSETS]:
        raise ValueError("unexpected TPG or processing state")
    trace = " ".join(f"{v}/{v}/{v}/256" for v in gains)
    if f"S1T_GAIN {trace} flags={state[0x1c0]:08x}/{state[0x3418]:08x}" not in log:
        raise ValueError("gain was not held and restored")
    return case, tuple(state[0x3000+4*k] for k in range(12)), start, end, top, bottom


def check(folder, evidence=None):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    case, regs, start, end, top, bottom = verify_state(report)
    phase = timed_seed(report["runs"]["stage1-tpg"])
    raw = (folder / "live_gain.raw").read_bytes()
    if len(raw) != 4523904:
        raise ValueError("short frame")
    pixels = array("H", raw)
    if sys.byteorder != "little":
        pixels.byteswap()
    gains = CASES[case]
    seed, independent = check_constants(pixels, case, regs, gains, start, end, top, bottom, phase)
    paired = 0
    if gains[:4] in ((256,)*4, (512,)*4) and case not in SHIFT_ENDS:
        pairs = Counter()
        for y in range(1122):
            row = y * 2016
            for x in (2002, 2003):
                ref = pixels[row+x+2]
                if any(pixels[row+x+2*k] != ref for k in range(1, 7)):
                    raise ValueError(f"reference changed on row {y}")
                if gains[0] == 512:
                    if not 0 < ref < 16380 or ref % 8:
                        raise ValueError("cannot invert clipped or fractional margin")
                    ref = (ref + 512) // 2
                if live_sample(ref, x, y, regs, gains) != pixels[row+x]:
                    raise ValueError(f"{case}: edge mismatch at {x},{y}")
                pairs[(y % 2, x % 2, ref, pixels[row+x])] += 1
                paired += 1
        if evidence:
            for key, count in sorted(pairs.items()):
                evidence.writerow([case, *key, count])
    stats = []
    for y, x in ((0, 0), (0, 1), (1, 0), (1, 1)):
        counts = Counter()
        inside = Counter()
        for j in range(y, 1122, 2):
            base = 2016*j + x
            counts.update(pixels[base:base+2016:2])
            if top <= j < bottom:
                inside.update(pixels[base+start:base+end:2])
        gain = gains[2*x+y]
        allowed = {gain_sample(code, gain) for code in range(4096)}
        if seed is None and not counts.keys() <= allowed:
            raise ValueError(f"invalid output at parity {x},{y}")
        if seed is None:
            reachable = {live_sample(p, start+x, y, regs, gains, start=start, end=end)
                         for p in range(0,16384,4)}
            unknown = inside.keys() - reachable
            if unknown:
                raise ValueError(f"{case} {x},{y}: unreachable values {sorted(unknown)[:12]}")
        stats.extend((len(counts), min(counts), max(counts), counts[512]))
    return [folder.name, case, seed, start, end, top, bottom, independent, paired, *stats, hashlib.sha256(raw).hexdigest()]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--pairs", type=argparse.FileType("w", encoding="ascii"))
    args = parser.parse_args()
    pairs = None
    if args.pairs:
        pairs = csv.writer(args.pairs, lineterminator="\n")
        pairs.writerow(["case", "y_parity", "x_parity", "reference", "output", "count"])
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["run", "case", "seed", "start", "end_exclusive", "top", "bottom_exclusive",
                     "scene_independent_samples", "paired_samples",
                     *(f"{c}_{stat}" for c in ("R", "Gr", "Gb", "B")
                       for stat in ("distinct", "min", "max", "at512")), "raw_sha256"])
    for folder in args.folders:
        writer.writerow(check(folder, pairs))
