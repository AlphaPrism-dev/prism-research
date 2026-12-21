"""Verify full preview rasters from the ZV-E10 IFMT pattern source."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from struct import pack, iter_unpack
import sys

from stage1_live import verify_state
from stage2_iif0 import PREVIEW_TAIL_START, preview_row
from verify_stage2_padding import HEIGHT, STRIDE, WINDOW_PROBES

FLATS = {
    "cg0": (4095, 0, 4095),
    "cg1": (0, 4095, 0),
    "cg3": (4095, 0, 0),
    "cg4": (0, 0, 4095),
    "cg5": (4095, 4095, 4095),
}
ENDPOINTS = {"barsmid": 257, "black": 252, "white": 251, "barsoff": None,
             "short": 252, "insert": 252, "small": 252, "check": 252}
INSERT_END = {"short": 502, "insert": 300, "small": 257, "check": 300}
SHIFTS = {"barsx": "iif-x", "barsy": "iif-y"}
BARS = {"bars", "half", *SHIFTS, *ENDPOINTS}


def measure(folder):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    case = report["live_gain"].removeprefix("iif-")
    verify_state({**report, "live_gain": "unity"})
    log = report["runs"]["stage1-tpg"].splitlines()
    required = ["IFMT_PG 002000f1 002000f1 002000f1 00000000"]
    if case in FLATS:
        fields = (1 << 16, 4 << 16, 0x1c001c, *(v * 0x10001 for v in FLATS[case]))
    elif case in BARS:
        width = 512 if case in ("half", "insert", "small") else 1024
        if case == "check":
            width = 768
        fields = (0, width << 16, 0x04000400, *(0xfff0000,)*3)
    else:
        raise ValueError(f"unmodelled input pattern {case}")
    required.append("IFMT_FIELDS 00000000 " + " ".join(f"{v:08x}" for v in fields))
    if case in SHIFTS:
        pair = WINDOW_PROBES[SHIFTS[case]]
        required.extend([f"IIF0_IN_TRANSFER {pair}", f"S1T_SHIFT f3120438 {pair} 0001001c 01f80489"])
    group = ENDPOINTS.get(case, 501)
    end = INSERT_END.get(case, 504)
    if case in ENDPOINTS:
        if group is None:
            off, orig, value = 0x468, 1, 0
        else:
            off, orig, value = 0x46c, 0x01f801f5, (end << 16) | group
        required.extend([f"IIF0_PROBE {0xf3120000+off:08x} {value:08x}",
                         f"S1T_PROBE {off:08x} {orig:08x} {value:08x} {value:08x} {orig:08x}"])
    for line in required:
        if line not in log:
            raise ValueError(f"{folder}: missing {line}")

    expected = bytearray()
    for y in range(2):
        if case in FLATS:
            samples = [FLATS[case][y+(x & 1)] << 2 for x in range(PREVIEW_TAIL_START)]
        else:
            # Phase calibrated on bars-01. No pixels are taken from the test image.
            samples = [16380 if (x+20) % 1028 < width else 0 for x in range(PREVIEW_TAIL_START)]
        expected.extend(pack("<2016H", *preview_row(samples, y, group, end)))
    expected *= HEIGHT // 2
    raw = (folder / "live_gain.raw").read_bytes()
    if len(raw) != STRIDE * HEIGHT:
        raise ValueError(f"{folder}: incomplete frame")
    if raw != expected:
        errors = sum(a != b for a, b in zip(iter_unpack("<H", raw), iter_unpack("<H", expected)))
        raise ValueError(f"{folder}: {errors} differing pixels")
    return folder.name, len(raw)//2, sha256(raw).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", nargs="+", type=Path)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("capture", "matched_samples", "raw_sha256"))
    for directory in parser.parse_args().captures:
        writer.writerow(measure(directory))
