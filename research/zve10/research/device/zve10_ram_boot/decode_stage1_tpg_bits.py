"""Recover candidate direct bit routes from seven coded Stage 1 TPG frames."""
import argparse
import csv
import json
from pathlib import Path
import re
import sys

FIELDS = ["run", "plane", "reg3314", "reg3318", "reg331c", "even", "odd",
          "mismatch_words", "bad_pixels"]


def read_run(folder):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    log = report["runs"]["stage1-tpg"]
    if (report.get("error") or report["rdcw0_live_exit"] or
            "STAGE1_TPG_DONE stop_ok=1 p2_frames=1" not in log or
            "aif4_rec=3" not in log or
            "DMM free rc=00000000 cmd=00008004 status=00000000" not in log.split("STAGE1_TPG_DONE")[-1]):
        raise ValueError(f"{folder}: incomplete capture or cleanup")
    tile = re.search(r"^S1T_TILE vector=(\d+) ctrl=000000f1 readback=([0-9a-f]{8}),"
                     r"([0-9a-f]{8}),([0-9a-f]{8}) even=([0-9a-f]{8}) odd=([0-9a-f]{8}) "
                     r"mismatch_words=(\d+) bad_pixels=(\d+)$", log, re.M)
    if not tile:
        raise ValueError(f"{folder}: no constant-mode tile")
    plane = int(tile[1]) - 19
    if report["tpg_vector"] != f"bit{plane}":
        raise ValueError(f"{folder}: unexpected vector")
    return dict(zip(FIELDS, [folder.name, plane, *tile.groups()[1:]]))


def recover(rows):
    rows = sorted(rows, key=lambda row: int(row["plane"]))
    if [int(r["plane"]) for r in rows] != list(range(7)):
        raise ValueError("expected one frame per bit plane 0..6")
    if any(int(r["mismatch_words"]) or int(r["bad_pixels"]) for r in rows):
        raise ValueError("full-frame test failed")

    def signature(key, bit):
        return sum(((int(r[key], 16) >> bit) & 1) << i for i, r in enumerate(rows))

    # Derive input codes from observed register values independently of the C encoder.
    sources = {signature(key, bit): (key, bit) for key in FIELDS[2:5]
               for bit in (*range(12), *range(16, 28))}
    if len(sources) != 72 or 0 in sources or 127 in sources:
        raise ValueError("input bit signatures are ambiguous")
    for y, row in enumerate(("even", "odd")):
        for x in range(2):
            codes = [signature(row, x * 16 + b) for b in range(16)]
            unknown = set(codes) - {0} - sources.keys()
            if unknown:
                raise ValueError(f"unmatched signatures at phase ({x},{y}): {sorted(unknown)}")
            actual = [sources.get(c) for c in codes]
            key = FIELDS[2 + x + y]
            expected = [None] * 2 + [(key, b) for b in range(16, 28)] + [None] * 2
            if actual != expected:
                raise ValueError(f"unexpected phase ({x},{y}): {actual}")
            print(f"({x},{y}) sample[13:2] <- {key}[27:16], outer bits zero", file=sys.stderr)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="*")
    parser.add_argument("--csv", type=Path, help="verify previously extracted evidence")
    args = parser.parse_args()
    if args.csv and args.runs:
        parser.error("pass either directories or --csv")
    if args.csv:
        with args.csv.open(encoding="utf-8-sig", newline="") as stream:
            recover(list(csv.DictReader(stream)))
    else:
        rows = recover([read_run(folder) for folder in args.runs])
        writer = csv.DictWriter(sys.stdout, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
