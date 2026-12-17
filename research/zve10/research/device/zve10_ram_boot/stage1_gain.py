"""Decode and replay one-frame CamHead gain experiments. No USB access."""
import argparse
import csv
import json
from pathlib import Path
import re
import sys

FIELDS = ["run", "control", "levels", "coefficients", "reg01c0", "reg3418",
          "even", "odd", "mismatch_words", "different_from_unity"]


def gain_sample(code, gain, dither=None):
    """12-bit sample, Q8 coefficient, 12-bit saturated result in bits 13:2."""
    bias = 128 if dither is None else 64 * dither
    result = 128 + (((code - 128) * gain + bias) >> 8)
    return min(4095, max(0, result)) << 2


def tile(control, levels, coefficients):
    return tuple(sum(gain_sample(levels[y+x] if control & (128 >> x) else 0,
                                 coefficients[2*x+y]) << (16*x)
                     for x in range(2)) for y in range(2))


def decode(folder):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    log = report["runs"]["stage1-tpg"]
    if (report.get("error") or report["rdcw0_live_exit"] or
            "STAGE1_TPG_DONE stop_ok=1 p2_frames=1" not in log or
            "aif4_rec=3" not in log or
            "DMM free rc=00000000 cmd=00008004 status=00000000" not in log.split("STAGE1_TPG_DONE")[-1]):
        raise ValueError(f"{folder}: incomplete capture or cleanup")
    gain = re.search(r"^S1T_GAIN((?: (?:\d+/){3}\d+){6}) flags=(\w+)/(\w+)$", log, re.M)
    info = re.search(r"^S1T_TILE vector=(\d+) ctrl=(\w+) readback=([\w,]+) even=(\w+) odd=(\w+) "
                     r"mismatch_words=(\d+) bad_pixels=(\d+)$", log, re.M)
    if not gain or not info:
        raise ValueError(f"{folder}: missing gain or pixel readback")
    coefficients = []
    for group in gain[1].split():
        request, active, end, restored = map(int, group.split("/"))
        if not request == active == end or restored != 256:
            raise ValueError(f"{folder}: coefficient not held or restored: {group}")
        coefficients.append(active)
    flags = [int(gain[i], 16) for i in (2, 3)]
    probe = re.search(r"^S1T_PROBE (.+)$", log, re.M)
    expected = [0x68b4, 0]
    if probe:
        off, orig, request, end, restored = [int(v, 16) for v in probe[1].split()]
        index = [0x1c0, 0x3418].index(off)
        if orig != expected[index] or restored != orig or end != request:
            raise ValueError(f"{folder}: control not held or restored")
        expected[index] = request
    if flags != expected:
        raise ValueError(f"{folder}: unexpected control words")
    levels = [int(w, 16) >> 16 for w in info[3].split(",")]
    return dict(zip(FIELDS, [folder.name, info[2], " ".join(map(str, levels)),
                             " ".join(map(str, coefficients)), gain[2], gain[3], *info.groups()[3:]]))


def verify(row):
    levels = list(map(int, row["levels"].split()))
    coeff = list(map(int, row["coefficients"].split()))
    ctrl = int(row["control"], 16)
    if (ctrl >> 4) & 3 != (ctrl >> 6) & 3:
        raise ValueError("expected a repeating two-column mask")
    actual = tuple(int(row[k], 16) for k in ("even", "odd"))
    predicted = tile(ctrl, levels, coeff)
    if actual != predicted or int(row["mismatch_words"]):
        raise ValueError(f"{row['run']}: observed {actual}, predicted {predicted}")
    unity = tile(ctrl, levels, [256]*6)
    count = sum(((a ^ b) & mask) != 0 for a, b in zip(actual, unity)
                for mask in (0xffff, 0xffff0000))
    if count * 565488 != int(row["different_from_unity"]):
        raise ValueError(f"{row['run']}: inconsistent pixel count")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    writer = csv.DictWriter(sys.stdout, FIELDS, lineterminator="\n")
    writer.writeheader()
    for folder in parser.parse_args().folders:
        row = decode(folder)
        verify(row)
        writer.writerow(row)
