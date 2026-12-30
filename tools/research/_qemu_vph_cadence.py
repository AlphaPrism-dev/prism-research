"""Paused QMP observations for the optional ILCE-6400 24p menu experiment.

Python shares the menu collector's authenticated WBI session. Every address
below is guest RAM, including the last status sample copied by the firmware.
"""

import itertools
import struct
import time

from tools.research import _qemu_vfx_thumbnail as thumb
from tools.research._qemu_vfx_thumbnail import RESOURCE
from tools.research.libmpr_stock_media_files import require, sha256

WINDOWS = {
    "clock": (0x0435184C, 0x48),
    "current": (0x0434CB50, 4),
    "requested": (0x04350EA0, 4),
    "output": (0x0439CE88, 4),
    "manager": (0x04496020, 0x28),
    "references": (0x041C5B28, 12),
    "resources": RESOURCE,
}
RECORD_STAGES = ("record", "record-1", "record-2", "record-3")
STAGES = ("before", *RECORD_STAGES, "end")


def sample(cmd, out, stage):
    cmd("stop")
    try:
        return read_paused(cmd, out, stage)
    finally:
        cmd("cont")


def read_paused(cmd, out, stage):
    """Keep the original windows, including unsuccessful transitions."""
    require(stage in STAGES, "Unknown cadence stage")
    hashes = {}
    require(cmd("query-status")["running"] is False, "Unstable cadence cut")
    for name, (pa, size) in WINDOWS.items():
        path = out / f"vph-{stage}-{name}.bin"
        require(not path.exists() and not path.is_symlink(), "Duplicate VPH cut")
        cmd("pmemsave", val=pa, size=size, filename=str(path))
        require(path.stat().st_size == size, "Incomplete VPH cut")
        hashes[name] = sha256(path.read_bytes())
    require(cmd("query-status")["running"] is False, "VPH cut crossed a resume")
    return hashes


def paired_end(cmd, out):
    """Read the same 300-byte resource twice within a single QMP pause."""
    cmd("stop")
    try:
        image = thumb.read_paused(cmd, out, "end")
        display = read_paused(cmd, out, "end")
        require(
            image["resource"] == display["resources"],
            "End resources changed while paused",
        )
        return image, display
    finally:
        cmd("cont")


def decode(out, stage, hashes):
    require(stage in STAGES, "Unknown cadence stage")
    data = {}
    for name, (_, size) in WINDOWS.items():
        path = out / f"vph-{stage}-{name}.bin"
        require(
            not path.is_symlink() and path.is_file() and path.stat().st_size == size,
            "Missing or incomplete VPH cut",
        )
        data[name] = path.read_bytes()
        require(sha256(data[name]) == hashes[name], "Changed VPH cut")

    def words(name, offsets):
        return [struct.unpack_from("<I", data[name], off)[0] for off in offsets]

    manager = data["manager"]
    return {
        "vfc": words("clock", (0,))[0],
        "rate": words("clock", (0x14, 0x38, 0x44)),
        "mode": [words(name, (0,))[0] for name in ("current", "requested", "output")],
        "busy": list(manager[5:7]),
        "step": list(manager[0x24:0x26]),
        "last_pair": [manager[0x0F], manager[0x11]],
        "references": words("references", (0, 4, 8)),
        "preview": words("resources", (0, 4, 8)),
        "movie": words("resources", (0x120, 0x124, 0x128)),
    }


def ready(row, handle):
    """A returned DFE preview alone can coexist with a pending VPH switch."""
    return (
        2 <= handle < 0xFFFFFF
        and row["preview"] == [handle, 0x37, 0x1E]
        and row["movie"] == [0xFFFFFF, 0x39, 0xAF]
        and row["mode"] == [3, 3, 4]
        and row["rate"] == [0, 0, 0]
        and row["busy"] == [0, 0]
        and row["references"] == [0, 0, 0]
    )


def movie_mode(row):
    return (
        row["preview"] == [0xFFFFFF, 0x37, 0xAF]
        and row["mode"] == [0x1F, 0x1F, 6]
        and row["rate"] == [3, 3, 0]
        and row["busy"] == [0, 0]
        and row["references"] == [0, 0, 0]
        and row["step"] == [0, 8]
    )


def between_handles(row):
    return movie_mode(row) and row["movie"] == [0xFFFFFF, 0x39, 0xAF]


def observe_movie(cmd, out, cuts):
    """Keep transient releases. Never retry a stale drive, rate or mode."""
    for stage in RECORD_STAGES:
        if stage != "record":
            time.sleep(0.6)
        cuts[stage] = sample(cmd, out, stage)
        if not between_handles(decode(out, stage, cuts[stage])):
            break


def cycle(out, cuts, previous):
    """Recheck every retained receipt before a subsequent press of Movie."""
    n = len(cuts) - 2
    require(1 <= n <= len(RECORD_STAGES), "Invalid cadence cut count")
    stages = ("before", *RECORD_STAGES[:n], "end")
    require(set(stages) == set(cuts), "Missing cadence cut")
    rows = {stage: decode(out, stage, cuts[stage]) for stage in stages}
    before, record, end = rows["before"], rows[stages[-2]], rows["end"]
    active, returned = record["movie"][0], end["preview"][0]
    stamps = [rows[stage]["vfc"] for stage in stages]
    rows["complete"] = (
        ready(before, previous)
        and all(a < b for a, b in itertools.pairwise(stamps))
        and all(between_handles(rows[stage]) for stage in stages[1:-2])
        and movie_mode(record)
        and record["movie"] == [active, 0x39, 4]
        and previous < active < returned
        and ready(end, returned)
        and end["step"] == [0, 23]
        and end["last_pair"] == [9, 7]
    )
    return rows
