"""Validate CamHead single-word and mid-frame experiments, including readbacks."""
import argparse
from array import array
import csv
import json
from pathlib import Path
import re
import sys

if __package__:
    from .check_stage1_tpg import check
    from .stage1_windows import DEFAULTS
else:
    from check_stage1_tpg import check
    from stage1_windows import DEFAULTS

OFFSETS = [0x100, 0x1c0, *range(0x3000, 0x3030, 4), *range(0x3400, 0x341c, 4)]
BASELINE = {**dict(DEFAULTS), 0x100: 0x1d5, 0x1c0: 0x68b4}
PROBES = {0x3010: 0x200, 0x3400: 0x80, 0x1c0: 0x7fbc, 0x3000: 64, 0x3024: 0x200, 0x3418: 1}


def validate(report):
    log = report["runs"]["stage1-tpg"]

    def words(tag, size):
        matches = re.findall(r"^S1T_" + tag + r" (.+)$", log, re.M)
        if len(matches) != 1 or len(matches[0].split()) != size:
            raise ValueError(f"missing or invalid {tag} sample")
        return matches[0].split()

    state = BASELINE.copy()
    if "tpg_probe" in report:
        name = report["tpg_probe"]
        off = int(name, 16)
        orig, test = state[off], PROBES[off]
        if [int(v, 16) for v in words("PROBE", 5)] != [off, orig, test, test, orig]:
            raise ValueError(f"{name} changed before EOF or was not restored")
        state[off] = test
        result = [name, "", "", f"{orig:08x}", f"{test:08x}"]
    else:
        name = report["tpg_step"]
        step = words("STEP", 6)
        before, after = map(int, step[:2])
        if not 561*4032 <= before <= after < 1122*4032:
            raise ValueError("step outside frame")
        ctrl, *levels = [int(w, 16) for w in words("ACTIVE", 11)]
        old = [ctrl, *levels[4:7]]
        new = {"levels": [ctrl, 0xedc0765, 0xba90432, 0x876010f],
               "mask": [ctrl & ~0x50, *old[1:]]}[name]
        if [int(w, 16) for w in step[2:]] != new or old == new:
            raise ValueError("step readback mismatch")
        result = [name, before, after, " ".join(f"{w:08x}" for w in old), " ".join(step[2:])]
    if [int(w, 16) for w in words("PROCESS", len(OFFSETS))] != [state[k] for k in OFFSETS]:
        raise ValueError("processing register mismatch during transfer")
    return result


def compare_3418(folders):
    """Compare two captures with identical observed registers and different output."""
    previous = None
    masks = []
    for folder in folders:
        baseline = check(folder)
        report = json.loads((folder / "report.json").read_text(encoding="utf8"))
        if validate(report)[0] != "3418":
            raise ValueError("expected two 3418 probes")
        log = report["runs"]["stage1-tpg"]
        windows = re.search(r"^S1T_WINDOWS((?: [0-9a-f]{8}){14})$", log, re.M)
        state = baseline[2:13] + windows[1].split()
        if previous is not None and previous != state:
            raise ValueError("TPG or window state changed")
        previous = state
        pixels = array("H", (folder / "tpg.raw").read_bytes())
        if sys.byteorder != "little":
            pixels.byteswap()
        mask = bytearray()
        for i in range(0, len(pixels), 4):
            base = (0x48c, 0x1158) if (i // 2016) % 2 == 0 else (0x1158, 0x1e24)
            diff = base[0] - pixels[i]
            if diff not in (0, 4) or any(base[j % 2] - pixels[i+j] != diff for j in (1, 2, 3)):
                raise ValueError(f"{folder}: unexpected group at {i}")
            mask.append(diff // 4)
        masks.append(mask)
        print(folder.name, "decremented groups", sum(mask), baseline[-1])
    a, b = masks
    print("different samples", 4 * sum(x != y for x, y in zip(a, b)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--compare-3418", action="store_true")
    args = parser.parse_args()
    if args.compare_3418:
        if len(args.runs) != 2:
            parser.error("provide exactly two captures")
        return compare_3418(args.runs)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["run", "profile", "test", "cursor_before", "cursor_after",
                     "initial", "probe", "different_pixels", "first_xy", "raw_sha256"])
    for folder in args.runs:
        row = check(folder)
        data = validate(json.loads((folder / "report.json").read_text(encoding="utf-8")))
        writer.writerow([*row[:2], *data, *row[-3:]])


if __name__ == "__main__":
    main()
