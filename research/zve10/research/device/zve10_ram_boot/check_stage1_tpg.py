"""Check full-frame Stage 1 TPG captures. No camera or third-party modules required."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import struct
import sys


def expected_tile(regs):
    """Reference prediction from the constant-pattern measurements."""
    ctrl = regs[0]
    levels = [((w >> 16) & 0xfff) << 2 for w in regs[5:8]]
    return b"".join(struct.pack("<4H", *(
        levels[y + (x & 1)] if ctrl & (0x80 >> x) else 0 for x in range(4)
    )) * 504 for y in range(2)) * 561


def check(folder):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    log = report["runs"]["stage1-tpg"]
    if (report.get("error") or report["rdcw0_live_exit"] or
            "STAGE1_TPG_DONE stop_ok=1 p2_frames=1" not in log or
            "aif4_rec=3" not in log or
            "DMM free rc=00000000 cmd=00008004 status=00000000" not in log.split("STAGE1_TPG_DONE")[-1]):
        raise ValueError(f"{folder}: incomplete capture or cleanup")
    active = re.search(r"^S1T_ACTIVE((?: [0-9a-f]{8}){11})$", log, re.M)
    if not active:
        raise ValueError(f"{folder}: missing in-transfer register sample")
    regs = [int(v, 16) for v in active[1].split()]
    raw = (folder / "tpg.raw").read_bytes()
    expected = expected_tile(regs)
    if len(raw) != len(expected):
        raise ValueError(f"{folder}: wrong frame length {len(raw)}")
    bad = 0
    first = ""
    if raw != expected:
        for i, (a, b) in enumerate(zip(struct.iter_unpack("<H", raw), struct.iter_unpack("<H", expected))):
            if a != b:
                if not bad:
                    first = f"{i % 2016}:{i // 2016}"
                bad += 1
    return [folder.name, report["tpg_profile"], *active[1].split(), bad, first,
            hashlib.sha256(raw).hexdigest()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    args = parser.parse_args()
    rows = [check(folder) for folder in args.runs]
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["run", "profile", *(f"reg{v:04x}" for v in range(0x3300, 0x332c, 4)),
                  "different_pixels", "first_xy", "raw_sha256"])
    out.writerows(sorted(rows, key=lambda r: r[1]))


if __name__ == "__main__":
    main()
