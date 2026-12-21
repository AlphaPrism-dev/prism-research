"""Compare IIF0 right padding predictions against live ISP0 AIF3 pixels."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from struct import pack, unpack
import sys

from stage1_live import CASES, live_sample, verify_state
from stage2_iif0 import PREVIEW_TAIL_START, preview_tail, right_padding_source

STRIDE = 2016 * 2
HEIGHT = 1122
WINDOW_PROBES = {
    "iif-x": "0000001c 01f70489",
    "iif-y": "00010018 01f80485",
}
WORD_PROBES = {
    "iif-46c": (0x046c, 0x01f801f5, 0x01f801f1),
    "iif-484": (0x0484, 0x000001f5, 0x000001f1),
    "iif-edge-plus": (0x046c, 0x01f801f5, 0x01f801f7),
    "iif-edge-minus": (0x046c, 0x01f801f5, 0x01f801ed),
    "iif-bh": (0x046c, 0x01f801f5, 0x01f801ed),
    "iif-off": (0x0468, 1, 0),
    "iif-tail": (0x046c, 0x01f801f5, 0x01f801f6),
    "iif-mid": (0x046c, 0x01f801f5, 0x01f80101),
    "iif-wide": (0x046c, 0x01f801f5, 0x01f80009),
}


def measure(folder):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    log = report["runs"]["stage1-tpg"].splitlines()
    mode = report["live_gain"]
    downstream = "offsets" if mode == "iif-bh" else "unity"
    _, regs, left, right, _, _ = verify_state({**report, "live_gain": downstream})
    end_group = 501
    if mode in WINDOW_PROBES:
        pair = WINDOW_PROBES[mode]
        required = [f"IIF0_IN_TRANSFER {pair}",
                    f"S1T_SHIFT f3120438 {pair} 0001001c 01f80489"]
    elif mode in WORD_PROBES:
        off, original, value = WORD_PROBES[mode]
        required = [f"IIF0_PROBE {0xf3120000+off:08x} {value:08x}",
                    f"S1T_PROBE {off:08x} {original:08x} {value:08x} {value:08x} {original:08x}"]
        if off == 0x046c:
            end_group = value & 0x3fff
    elif mode == "unity":
        required = []
    else:
        raise ValueError(f"unsupported capture {mode}")
    if any(line not in log for line in required):
        raise ValueError(f"{folder}: IIF0 setting or restoration unconfirmed")
    start = right_padding_source(end_group) if mode != "iif-off" else None
    known_tail = mode == "iif-off" or end_group > 501
    raw = (folder / "live_gain.raw").read_bytes()
    if len(raw) != STRIDE * HEIGHT:
        raise ValueError(f"{folder}: incomplete raster")
    distinct_previous = 0
    copies = (2016 - start - 2) // 2 if start is not None else 0
    for y in range(HEIGHT):
        row = raw[y*STRIDE:(y+1)*STRIDE]
        if known_tail:
            expected_tail = preview_tail(y, end_group if start is not None else None)
            if row[2*PREVIEW_TAIL_START:] != pack("<12H", *expected_tail):
                raise ValueError(f"{folder}: independent tail prediction differs at row {y}")
        if start is None:
            continue
        if downstream == "offsets":
            # The last pair bypasses the offset bank. Infer the value of the
            # IIF0 source pair from it and predict every copy through CamHead.
            reference = unpack("<2H", row[-4:])
            words = [live_sample(reference[x & 1], x, y, regs, CASES[downstream],
                                 start=left, end=right) for x in range(start, 2016)]
            if row[2*start:] != pack(f"<{len(words)}H", *words):
                raise ValueError(f"{folder}: corrected copies differ at row {y}")
        else:
            pair = row[2*start:2*start+4]
            if row[2*start+4:] != pair * copies:
                raise ValueError(f"{folder}: predicted copies differ at row {y}")
        distinct_previous += row[2*start-4:2*start] != row[2*start:2*start+4]
    if start is not None and not distinct_previous:
        raise ValueError(f"{folder}: preceding pair never differs from the border")
    return (folder.name, start, copies * 2 * HEIGHT, 12 * HEIGHT if known_tail else 0,
            distinct_previous, sha256(raw).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", nargs="+", type=Path)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("capture", "source_x", "copied_samples", "known_tail_samples", "rows_with_distinct_preceding_pair",
                     "raw_sha256"))
    for directory in parser.parse_args().captures:
        writer.writerow(measure(directory))
