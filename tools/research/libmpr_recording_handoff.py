"""Verify the ILCE-6400 v2.00 XAVC recorder handoff on one-movie WBI captures.

Python orchestrates the existing TCG, linked Unicorn, MP4 and FFmpeg harnesses.
Historical replay checks immutable digests. A fresh trace has no historical identity.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import struct
import subprocess
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

from tools.research import _libmpr_recording_media as media
from tools.research import _libmpr_recording_replay as replay
from tools.research import _libmpr_recording_trace as trace
from tools.research import libmpr_record_attributes as ra
from tools.research.libmpr_record_attributes import check
from tools.research.libmpr_stock_media_files import Box, child, require

LEDGER = trace.PROBES.with_name("2300050-recordings.csv")
LEDGER_SHA256 = "c59d5e6d91520e2766456454636344e23b11321578d8d7d88dc9dbf76b72fece"
PROBES_SHA256 = "cb5063afb047e889c44409795891043cb0ceec487b2337ea50c3b66575b2ae2c"
FILES = {"codec": "codec.jsonl", "mp4": "C0001.MP4", "xml": "C0001M01.XML",
         "catalog": "MEDIAPRO.XML", "trace": "tcg.jsonl"}


def pinned(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest(), digest, f"{path.name} SHA-256")
    return data


def ensure_ready(tree):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValueError("Install FFmpeg with the H.264 decoder and framehash muxer on PATH.")
    if not (tree / ra.SUBPATH).is_file() or not (tree / "nflasha3_unpacked/vmlinux.bin").is_file():
        raise ValueError("Supply the extracted ILCE-6400 2.00 dev tree with libmpr.so and vmlinux.bin. "
                         "Run python -m tools.research.libmpr_recording_handoff --tree DEV --root CAPTURES")
    lib = ra.ensure_ready(tree / ra.SUBPATH)
    check(lib.relocs[0x9DBA34], (ra.abi.R_ARM_RELATIVE, None), "BNI relocation")
    check(lib.u32(0x9DBA34), 0x3E8F15, "BNI slot +0x54")
    pinned(trace.PROBES, PROBES_SHA256)
    return lib, ffmpeg


def ledger():
    data = pinned(LEDGER, LEDGER_SHA256)
    return list(csv.DictReader(data.decode("ascii").splitlines()))


def historical(root, row):
    """Authenticate private provenance without requiring a second copy of the SD image."""
    run = root / row["run"]
    meta = json.loads(pinned(run / "capture.json", row["capture_sha256"]))
    traced = row["load_bias"] != "-"
    base = int(row["load_bias"], 16) if traced else None
    check((meta["label"], meta["args"]["mode"], meta["args"]["profile"], meta["exit"]),
          (run.name, row["mode"], "p84" if traced else "none", 0), "capture identity")
    require("incomplete" not in meta and all(meta["configured"].values()), "Incomplete recording or policy")
    args = json.loads(pinned(run / "launch.json", meta["logs"]["launch.json"]))["QEMU_EXTRA"].split()
    check("-plugin" in args, traced, "instrumentation")
    require(not {"-s", "-S", "-singlestep", "-gdb"}.intersection(args), "Unexpected debugger")
    if traced:
        check(meta["map"]["mpr"][0], base, "mapped load bias")
        pinned(run / "profile.tsv", PROBES_SHA256)
    else:
        require(not (run / FILES["trace"]).exists(), "Unexpected control trace")
    check(meta["samples"][-1]["input"], int(row["frames"]), "final input counter")
    check((run / FILES["mp4"]).stat().st_size, int(row["mp4_bytes"]), "clip size")
    return run, base


def codec_report(raw, mode):
    create, start, stop = map(json.loads, raw.splitlines())
    check((create["ev"], start["ev"], stop["ev"], stop["why"], stop["au_dropped"]),
          ("create_ch", "enc_start", "enc_stop", "final_picture", 0), "model events")
    check((create["ch"], create["max_w"], create["max_h"]), (0, 3840, 2160), "CREATE bounds")
    check((start["valid"], start["width"], start["height"], start["slices"], start["target_bps"]),
          (True, *mode.pair, mode.slices, mode.target * 1_000_000), "modeled encoder settings")
    check((start["num_units_in_tick"], start["time_scale"], start["profile_idc"], start["level_idc"]),
          (mode.tick, 240000, 100, mode.level), "modeled timing and profile")
    require(type(stop["frames"]) is int and 0 < stop["frames"] <= 65536, "Expected one bounded recording")
    return start, stop["frames"]


def verify(tree, lib, ffmpeg, run, mode_key, base, *, row=None, reverse=False):
    mode = media.MODES[mode_key]

    def read(key):
        path = run / FILES[key]
        return path.read_bytes() if row is None else pinned(path, row[key + "_sha256"])

    model, count = codec_report(read("codec"), mode)
    if row:
        check(count, int(row["frames"]), "recorded picture count")
    clip = read("xml")
    stamp = media.clip_time(clip, read("catalog"), mode, count)
    result = {"mode": mode_key, "frames": count, "size": mode.pair, "historical": bool(row)}
    sets = None
    if base is not None:
        raw = read("trace")
        hits = trace.load_trace(raw, base, count)
        trace.encoder(hits, mode, count, model)
        attr = trace.request(hits, base, mode)
        sets = trace.recorder(hits, base, mode, attr)
        # Complete every projection before reading the destination movie.
        projections = []
        for bias in reversed(ra.BASES) if reverse else ra.BASES:
            for observe in (False, True):
                replay.setter_controls(lib, bias, observe, attr, mode.video)
            baseline = replay.assemble(tree, bias, attr, *sets, stamp, count)
            for offset, changed in replay.variations(attr):
                if offset == 16:
                    check(replay.assemble(tree, bias, changed, *sets, stamp, count) == baseline,
                          True, "aspect-only change affected native output")
            projections.append(baseline)
        check(projections[0] == projections[1], True, "ELF relocation changed output")
        track, profile, clock, duration, headers, stsd = projections[0]
        check(track, hits["track_call"][0].data[:88], "replayed track arguments")
        check(profile, hits["profile_record"][0].data[:40], "replayed video profile")
        check(clock, mode.clock, "replayed movie time scale")
        result.update(load_bias=hex(base), events=len(raw.splitlines()),
                      headers_sha256=sha256(b"".join(headers + stsd)).hexdigest())

    movie = read("mp4")
    if base is not None:
        moov = child(movie, Box(b"file", 0, 0, len(movie)), b"moov")
        trace.writers(hits, mode, stamp, duration, moov.start)
    file_headers, file_stsd, frames = media.inspect(run / FILES["mp4"], movie, clip, mode, count, stamp, ffmpeg, sets)
    check(sha256(movie).hexdigest(), sha256((run / FILES["mp4"]).read_bytes()).hexdigest(), "stable input")
    if base is not None:
        for index, (actual, expected) in enumerate(zip(headers, file_headers, strict=True), 1):
            check(actual, expected, f"track {index} tkhd")
        for index, (actual, expected) in enumerate(zip(stsd, file_stsd, strict=True), 1):
            check(actual, expected, f"track {index} stsd")
    result.update(movie_sha256=sha256(movie).hexdigest(), frame_list_sha256=frames)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, required=True, help="ILCE-6400 2.00 extraction dev directory")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--root", type=Path, help="private parent directory of the pinned E2300050 recordings")
    source.add_argument("--run", type=Path, help="one fresh directory with the five recording inputs")
    parser.add_argument("--mode", choices=media.MODES)
    parser.add_argument("--load-bias", type=lambda x: int(x, 0), help="mapped updater libmpr.so bias for --run")
    parser.add_argument("--reverse", action="store_true", help="reverse clip and replay layout order")
    args = parser.parse_args(argv)
    if args.run and (not args.mode or not args.load_bias):
        parser.error("--run requires --mode and --load-bias")
    if args.root and (args.mode or args.load_bias is not None):
        parser.error("--root uses the recorded modes and biases")
    try:
        lib, ffmpeg = ensure_ready(args.tree)
        if args.run:
            results = [verify(args.tree, lib, ffmpeg, args.run, args.mode, args.load_bias, reverse=args.reverse)]
        else:
            rows = ledger()
            results = []
            for row in reversed(rows) if args.reverse else rows:
                run, base = historical(args.root, row)
                results.append(verify(args.tree, lib, ffmpeg, run, row["mode"], base, row=row, reverse=args.reverse))
        print(json.dumps(sorted(results, key=lambda x: x["movie_sha256"]), indent=2, sort_keys=True))
    except (ValueError, KeyError, OSError, RuntimeError, struct.error,
            subprocess.SubprocessError, ElementTree.ParseError) as exc:
        parser.error(f"E2300050 verification failed: {exc}")


if __name__ == "__main__":
    main()
