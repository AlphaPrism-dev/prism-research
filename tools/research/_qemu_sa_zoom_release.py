"""Observe the optional SA1 Zoom NR release in the ILCE-6400 menu experiment.

Python shares the authenticated QMP session with qemu_gop_capture. The input
addresses below are fixed QEMU RAM windows. No guest address is followed.
"""

import json
import struct
from pathlib import Path

from tools.research.libmpr_stock_media_files import require, sha256

# Three full program identities from E3600028, in ARM physical memory.
PROGRAMS = {
    0xFE000000: (
        380804,
        "be96d41105adf2e6eec8fcb61c0e6422e55ba634b1514918f0e5552bb36a6f67",
    ),
    0xFE2CB680: (
        94212,
        "0fb1cba28f5b84e366ebf8fefa7bf9e6991cad71f0db290042c9b8b3fd61b735",
    ),
    0x23FEA000: (
        3204,
        "05799cab8f2c231d267bfb8bfa4d46da0146f5b4363bf9caeb48da0ba512601c",
    ),
}
DRIVER, ADF, SEQ = 0x0438D338, 0x041801CC, 0x0417F7CC
TABLE, START, PRESET, SHARE = 0x23FE8180, 0x23FEA200, 0x3E974400, 0x3E978400
WINDOWS = {
    DRIVER: 16,
    ADF: 4,
    SEQ: 4,
    SHARE: 512,
    TABLE: 128,
    START: 2692,
    PRESET: 16384,
    **{pa: size for pa, (size, _) in PROGRAMS.items()},
}
PRESET_PIN = "7c0863a9acb35523c9574763096e140d8f1ecea3180cf9ce02ba81c3c79de913"
TABLE_PIN = "1a28d3ef91bc76c03f57bdf5b690bce00c110a95ebb6b5af0d2b9d40b0451a93"


def verify_policy(cmd, selection, *, interior=False):
    """Check the device index, address and the real QOM Booleans before pressing a key."""
    require(selection in ("on", "off"), "Expected on or off for the Zoom NR release")
    owner = "/machine/unattached"
    matches = []
    for item in cmd("qom-list", path=owner):
        if item["type"] == "child<cxd90014-sa>":
            path = owner + "/" + item["name"]
            if cmd("qom-get", path=path, property="index") == 3:
                matches.append(path)
    require(len(matches) == 1, "Expected exactly one SA1")
    path = matches[0]
    require(
        cmd("qom-get", path=path, property="base") == 0xF35C0000, "Unexpected SA1 base"
    )
    require(
        cmd("qom-get", path=path, property="movie-codec-hle") is True,
        "Missing movie codec model",
    )
    require(
        cmd("qom-get", path=path, property="zoom-nr-release") is (selection == "on"),
        "SA1 release option mismatch",
    )
    if interior:
        require(
            interior is True
            and selection == "on"
            and cmd("qom-get", path=path, property="zoom-nr-interior-start") is True,
            "SA1 interior start option mismatch",
        )


def tag(number, stage):
    require(type(number) is int and 1 <= number <= 5, "Invalid SA1 attempt")
    require(stage in ("record", "end"), "Invalid SA1 stage")
    return f"c{number}" + ("record" if stage == "record" else "c")


def sample(cmd, folder, number, stage):
    """Keep both successful and incomplete cuts. Include the startup payload for DSP replay."""
    name = tag(number, stage)
    require(folder.is_dir() and not folder.is_symlink(), "Invalid SA1 output folder")
    hashes = {}
    cmd("stop")
    try:
        require(cmd("query-status")["running"] is False, "Unstable SA1 cut")
        for pa, size in WINDOWS.items():
            dest = folder / f"{name}-{pa:x}.bin"
            require(not dest.exists() and not dest.is_symlink(), "Duplicate SA1 cut")
            cmd("pmemsave", val=pa, size=size, filename=str(dest))
            require(
                dest.is_file()
                and not dest.is_symlink()
                and dest.stat().st_size == size,
                "Incomplete SA1 cut",
            )
            hashes[hex(pa)] = sha256(dest.read_bytes())
        require(cmd("query-status")["running"] is False, "SA1 cut crossed a resume")
    finally:
        cmd("cont")
    return {"tag": name, "hashes": hashes}


def decode(folder, row, number, stage, *, interior=False):
    name = tag(number, stage)
    require(
        row["tag"] == name and row["hashes"].keys() == {hex(pa) for pa in WINDOWS},
        "Mismatched SA1 cut",
    )
    data = {}
    for pa, size in WINDOWS.items():
        path = folder / f"{name}-{pa:x}.bin"
        require(
            not path.is_symlink() and path.is_file() and path.stat().st_size == size,
            "Missing SA1 window",
        )
        data[pa] = path.read_bytes()
        require(
            sha256(data[pa]) == row["hashes"][hex(pa)], f"Changed SA1 window at {pa:#x}"
        )
    loaded = (
        all(row["hashes"][hex(pa)] == pin for pa, (_, pin) in PROGRAMS.items())
        and row["hashes"][hex(PRESET)] == PRESET_PIN
        and sha256(data[TABLE][:64]) == TABLE_PIN
        and data[START] == data[0x23FEA000][0x200:]
    )
    share = data[SHARE]
    mode, armed, bank = struct.unpack_from("<3I", share, 0x1C4)
    signal, error = struct.unpack_from("<2I", share, 0x1F8)
    driver, phase, pending, token = struct.unpack("<4I", data[DRIVER])
    base, size, read, start, first, second, base2, size2, read2, start2 = (
        struct.unpack_from("<10I", share, 0x1D0)
    )
    origin_ok = read == start == read2 == start2 == base
    if interior is True and not origin_ok:
        origin_ok = (
            read == start == read2 == start2
            and base < read < base + size
            and not read % 4
            and size == 0x10E000
            and second == base + (read - base + 3200) % size
            and bank == int(stage == "end")
            and all(
                struct.unpack_from("<I", share, off)[0] == 0
                for off in range(8, 0x1C4, 4)
                if off != 0x194
            )
        )
    layout = (
        struct.unpack_from("<2I", share) == (9, PRESET)
        and struct.unpack_from("<I", share, 0x194)[0] == 5
        and base == base2 == 0x3E842400
        and origin_ok
        and size == size2 == 0x10E000
        and all(base <= pos < base + size and pos % 4 == 0 for pos in (first, second))
    )
    return {
        "loaded": loaded,
        **({"origin": read} if interior is True else {}),
        "layout": layout,
        "cursor": [first, second],
        "mode": mode,
        "armed": armed,
        "bank": bank,
        "signal": signal,
        "error": error,
        "driver": driver,
        "phase": phase,
        "pending": pending,
        "token": token,
        "adf": int.from_bytes(data[ADF], "little"),
        "seq": int.from_bytes(data[SEQ], "little"),
    }


def released(live, end):
    """Require the active request and its matching terminal publication in the opted-in series."""
    return (
        all(
            row["loaded"]
            and row["layout"]
            and row["mode"] == 9
            and row["bank"] in (0, 1)
            and not row["error"]
            for row in (live, end)
        )
        and (live["adf"], live["seq"], live["driver"], live["phase"]) == (2, 5, 3, 3)
        and live["pending"] == 1
        and 0 < live["token"] <= 255
        and (live["armed"], live["signal"]) == (1, 0)
        and (end["adf"], end["seq"], end["driver"], end["phase"]) == (0, 0, 0, 0)
        and end["token"] == end["pending"] == 0
        and (end["armed"], end["signal"], end["bank"]) == (0, 3, live["bank"] ^ 1)
        and live.get("origin") == end.get("origin")
        and live["cursor"][end["bank"]] == end["cursor"][end["bank"]]
    )


def finish(folder: Path, selection, samples, exit_code, system, *, interior=False):
    """Write a private receipt after QEMU exits, including partial series for diagnosis."""
    require(
        type(exit_code) is int and exit_code == 0,
        "SA1 receipt requires a clean QEMU exit",
    )
    require(
        selection in ("on", "off") and len(samples) % 2 == 0,
        "Incomplete SA1 sample pair",
    )
    cases = []
    require(
        type(interior) is bool and (not interior or selection == "on"),
        "Interior start requires SA1 release",
    )
    for index in range(0, len(samples), 2):
        number = index // 2 + 1
        live = decode(folder, samples[index], number, "record", interior=interior)
        end = decode(folder, samples[index + 1], number, "end", interior=interior)
        cases.append({"record": live, "end": end, "released": released(live, end)})
    result = {
        "finished": True,
        "exit": exit_code,
        **({"interior_start": True} if interior else {}),
        "policy": selection,
        "samples": samples,
        "qemu_sha256": system,
        "cycles": cases,
    }
    raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("ascii")
    with (folder / "capture.json").open("xb") as target:
        target.write(raw)
    return {"policy": selection, "sha256": sha256(raw), "cycles": cases}
