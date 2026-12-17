"""Replay W0 dither from preview timing without fitting the phase to pixels."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__:
    from . import stage1_patterns as tpg, stage1_live as live
else:
    import stage1_patterns as tpg
    import stage1_live as live


def timing_log(row):
    return (f"S1T_GEOMETRY {row['edges']} 0208048d\n"
            f"S1T_FIRST {row['first']} {row['armed']} {row['arm_ticks']} "
            f"{row['busy_ticks']} {row['max_gap']}\nS1T_CURRENT {row['current']}\n")


def visible(data, width):
    return b"".join(data[p:p+2*width] for p in range(0, len(data), 4032))


def predict(row):
    seed = tpg.timed_seed(timing_log(row))
    gains = tuple(map(int, row["gains"].split()))
    if row["source"] == "live":
        regs = tuple(map(int, row["regs"].split()))
        if gains[:4] == (0,)*4:
            return live.gain_frame(bytes(2016*1122), gains, seed)
        if any(regs[4:8]):
            raise ValueError("scene-dependent live input")
        return live.live_frame(bytes(2016*1122), regs, gains, seed)
    regs = tuple(map(int, row["regs"].split()))
    return tpg.frame(int(row["source"]), regs, gains, seed=seed)


def measure(folder):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    log = report["runs"]["stage1-tpg"]
    seed = tpg.timed_seed(log)
    if seed is None:
        raise ValueError(f"{folder}: missing clock reference")
    first = re.search(r"^S1T_FIRST (.+)$", log, re.M)[1].split()
    current = re.search(r"^S1T_CURRENT (\d+)$", log, re.M)[1]
    edges = re.search(r"^S1T_GEOMETRY (\d+) ", log, re.M)[1]
    width = 2016
    if "live_gain" in report:
        case, regs, left, right, top, bottom = live.verify_state(report)
        if (left, right, top, bottom) != (0,2004,0,1122) or case not in ("dither","chain-dither"):
            raise ValueError("unsupported live timing probe")
        if case == "chain-dither":
            width = right
        source, gains, filename = "live", live.CASES[case], "live_gain.raw"
    else:
        source = str(report["tpg_profile"])
        regs = [int(w,16) for w in re.search(r"^S1T_ACTIVE (.+)$", log, re.M)[1].split()]
        gains = [int(w,16) for w in re.search(r"^S1T_PROCESS (.+)$", log, re.M)[1].split()[14:20]]
        filename = "tpg.raw"
    row = dict(zip(FIELDS, [folder.name, source, edges, *first, current, seed, width,
                            " ".join(map(str, regs)), " ".join(map(str, gains))]))
    expected = predict(row)
    raw = (folder / filename).read_bytes()
    if len(raw) != 4523904 or visible(raw, width) != visible(expected, width):
        raise ValueError(f"{folder}: prediction failed at phase {seed}")
    if source != "live":
        tpg.read_run(folder, seed)
    row["visible_sha256"] = hashlib.sha256(visible(raw, width)).hexdigest()
    return row


FIELDS = ("run", "source", "edges", "first", "armed", "arm_ticks", "busy_ticks",
          "max_gap", "current", "seed", "width", "regs", "gains", "visible_sha256")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    writer = csv.DictWriter(sys.stdout, FIELDS, lineterminator="\n")
    writer.writeheader()
    for path in parser.parse_args().folders:
        writer.writerow(measure(path))
