"""Reproduce the ILCE-6400 native menu and XAVC S export experiment (E2300045).

Python drives the existing QMP, packaged WBI and virtual media session helpers.
No guest memory writes, recorder patches, real media or attached camera are used.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import time
from pathlib import Path
from unittest.mock import patch

from project_paths import PROJECT_ROOT
from tools.research import qemu_wbi_media_flows as flow
from tools.research import wbi_logging_trace as wbi
from tools.research.inventory import digest
from tools.research.libmpr_stock_media_files import require, sha256
from tools.research.qemu_runtime import check_qemu_abi, require_qemu_run_script

MANIFEST = "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148"
CARD = "8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2"
REAR_PANEL = "a78ae667bde200636d9ab270bf02ebb173aa1d01c59f84f19789acae4dab959c"
LAUNCHER = "75bcac5470dc3344acb7b133bb75f3f25e7d74476bb2aea53bb023f0d2fc0446"
CLOCK_LAUNCHER = "62e5945bb1762db396c3afeb2e180eb37ad6bf09fd3cad8475a90b55303a737e"
UHD_LAUNCHER = "3a78bd9fd7be91718c0e6a0d07619f270dce27d761f49dd63e869bee85994d8e"
HIGHLIGHT = "310647aff3eaf543acdbf18ffed339d930913179b5ee9cdc4c12f978b7bddce6"
SELECTION = {
    "hd": "73bab2ded8d9243b106c34550b38785be423d735893594e69c83b16e6eb044ed",
    "4k24": "9024ffbb8775aea84a42fe3a5ba88503dbc8c13052357a577d9ce93eb3a16f9b",
    "4k30": "9ec9527c506a17175bd79e0ebd9f85c1a6ff6f8fabd6240a3797478a0f80bd12",
}
KEYS = {"m": "m", "u": "up", "d": "down", "r": "right", "c": "ret", "v": "r"}
FILES = ("CLIP/C0001.MP4", "CLIP/C0001M01.XML", "THMBNL/C0001T01.JPG", "MEDIAPRO.XML")


def verify(path, expected):
    require(
        not path.is_symlink() and path.is_file() and digest(path) == expected,
        f"Missing or mismatched {path}. See E2300045, Inputs and setup.",
    )


def ensure_ready(
    updater, data, tree, out, system_sha256, *, hd_clock=False, uhd_clock=False
):
    """Authenticate the launcher, source extraction, package, build and WBI descriptor."""
    for path in (updater, data, tree, out):
        require(
            re.fullmatch(r"[/a-zA-Z0-9._+-]+", str(path)),
            f"Unsafe QEMU argument: {path}",
        )
    require(
        (PROJECT_ROOT / "artifacts/analysis").resolve() in out.parents
        and not out.exists(),
        "Use a new private directory below artifacts/analysis",
    )
    for src in (updater, data, tree):
        require(
            not out.is_relative_to(src) and not src.is_relative_to(out),
            "Overlapping output",
        )
    for name in ("mdir", "mtype"):
        if not shutil.which(name):
            raise FileNotFoundError(
                f"Missing {name} on PATH. Install mtools as described in E2300045."
            )
    launcher = require_qemu_run_script()
    if uhd_clock:
        verify(launcher, UHD_LAUNCHER)
    elif hd_clock:
        require(
            not launcher.is_symlink()
            and launcher.is_file()
            and digest(launcher) in (CLOCK_LAUNCHER, UHD_LAUNCHER),
            "Use the reviewed split movie clock launcher from E2300046 or E2300048",
        )
    else:
        verify(launcher, LAUNCHER)
    verify(launcher.parent / "tools/rear_panel.py", REAR_PANEL)
    verify(tree / "build/qemu-system-arm", system_sha256)
    require(
        check_qemu_abi(tree, "11.1.3")["ok"],
        "Build all three QEMU 11.1.3 programs as in E2300045",
    )
    require(not (data / "boot-manifest.json").exists(), "Expected an updater build")
    verify(data / "manifest.json", MANIFEST)
    manifest = json.loads((data / "manifest.json").read_bytes())
    for source, field in ((updater, "inputs"), (data, "outputs")):
        for item in manifest[field]:
            verify(source / item["path"], item["sha256"])
    memory = wbi.PackageMemory((updater / "0700_part_image/dev/nflasha5").read_bytes())
    ptr, size, name = struct.unpack("<III", memory.read(wbi.STATE_PHYSICAL, 12))
    require(
        size == 3772
        and memory.read(wbi.cached_physical(name), 20) == b"/setting/ulogio.bin\0",
        "Unexpected WBI logging descriptor",
    )
    logger = memory.read(wbi.cached_physical(ptr), size)
    require(
        sha256(logger)
        == "a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44",
        "Unexpected WBI logging bytes",
    )
    return launcher, logger


def sequence(mode):
    """Cancel the highlight for HD or confirm it for 4K. Select 30p separately."""
    require(mode in SELECTION, "Unknown mode")
    actions = "m2 urd2 dd1 c1 u1 " + ("m4" if mode == "hd" else "c4")
    if mode == "4k30":
        actions += " d1 c2 uuu1 c4"
    return actions.split()


def read_audio_cut(session, out):
    """Fixed QMP reads for the HD60 and 4K30 captures in E2300046 and E2300048."""
    state, ring = out / "driver.bin", out / "ring.bin"
    require(not state.exists() and not ring.exists(), "Duplicate audio cut")
    cmd = session.qmp.command
    cmd("stop")
    try:
        require(cmd("query-status")["running"] is False, "No stable QMP pause")
        cmd("pmemsave", val=0x040D769C, size=0x220, filename=str(state))
        require(state.stat().st_size == 0x220, "Short driver cut")
        data = state.read_bytes()
        base, position, end = struct.unpack_from("<III", data, 0x1A0)
        require(
            (base, end) == (0x1D152000, 0x1D5D2000) and base <= position < end,
            "Unexpected ES bounds. Refusing ring sample.",
        )
        cmd("pmemsave", val=0x1D152000, size=0x480000, filename=str(ring))
        require(ring.stat().st_size == 0x480000, "Short ring cut")
        require(cmd("query-status")["running"] is False, "Audio cut crossed a resume")
    finally:
        cmd("cont")
    return {"state": digest(state), "ring": digest(ring), "es_offset": position - base}


def observe(session, mode, hold, settle, result, *, audio_out=None):
    def press(key):
        for down in (True, False):
            event = {
                "type": "key",
                "data": {"key": {"type": "qcode", "data": KEYS[key]}, "down": down},
            }
            session.qmp.command("input-send-event", events=[event])
            time.sleep(0.42 if down else 1.10)

    def screen(name, expected=None):
        for _ in range(10):
            path, nonblack = session.screendump(name)
            identity = digest(path)
            if expected is None or expected == identity:
                result["menu"].append([name, nonblack, identity])
                return
            time.sleep(0.35)
        raise ValueError(f"Unexpected menu at {name}: {identity}")

    result["boot"] = session.wait_liveview(max_steps=38)
    require(
        session.insert_sd(settle_s=0, wait_mount_s=65), "No simulated SD mount witness"
    )
    result["repair"] = session.wait_model_repair(timeout_s=120)
    time.sleep(8)
    screen("ready")
    groups = sequence(mode)
    for index, group in enumerate(groups, 1):
        for key in group[:-1]:
            press(key)
        time.sleep(int(group[-1]))
        expected = {5: HIGHLIGHT, len(groups): SELECTION[mode]}
        screen(f"page{index}", expected.get(index))
    press("m")
    time.sleep(3)
    screen("before")
    press("v")
    time.sleep(hold)
    screen("record")
    press("v")
    time.sleep(28)
    screen("after")
    if settle > 28:
        time.sleep(settle - 28)
        screen("final")
    if audio_out is not None:
        result["audio_cut"] = read_audio_cut(session, audio_out)
    session.eject_sd()


def export(sd, out):
    """Only inspect the newly created image after clean QEMU exit."""
    require(flow._mbr_part1_offset(sd) == 4194304, "Unexpected virtual card partition")
    opts = ["-i", f"{sd}@@4194304"]
    directory = "::/PRIVATE/M4ROOT/"
    listing = subprocess.check_output(
        ["mdir", "-b", "-a", "-/", *opts, directory], timeout=30
    )
    (out / "directory.txt").write_bytes(listing)
    entries = listing.decode("ascii").splitlines()
    result = {}
    for item in FILES:
        path = directory + item
        if path not in entries:
            result[item] = None
            continue
        require(entries.count(path) == 1, f"Ambiguous directory entry: {path}")
        file = out / Path(item).name
        with file.open("xb") as target:
            subprocess.run(
                ["mtype", *opts, path], stdout=target, check=True, timeout=60
            )
        result[item] = {"size": file.stat().st_size, "sha256": digest(file)}
    return result


def verify_clock(cmd, uhd):
    require(
        cmd("qom-get", path="/machine", property="movie-60p-clock") is True,
        "Movie clock did not reach QEMU",
    )
    if uhd:
        owner = "/machine/unattached"
        devices = [
            child["name"]
            for child in cmd("qom-list", path=owner)
            if child["type"] == "child<cxd90045-imola>"
        ]
        require(len(devices) == 1, "Expected one IMOLA device")
        require(
            cmd("qom-get", path=f"{owner}/{devices[0]}", property="movie-4k30-clock")
            is True,
            "Missing IMOLA 4K30 clock",
        )


def acquire(args):
    out, tree, data = args.out, args.qemu_dir, args.data_dir
    launcher, blob = ensure_ready(
        args.updater,
        data,
        tree,
        out,
        args.system_sha256,
        hd_clock=args.hd_clock,
        uhd_clock=args.uhd_clock,
    )
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report, sd, logger = out / "codec.jsonl", out / "sd.img", out / "ulogio.bin"
    logger.write_bytes(blob)
    flow.create_sdhc_fat32_image(sd, size_gib=4)
    verify(sd, CARD)
    result = {
        "schema": "A6GOP001",
        "mode": args.mode,
        "gop_fidelity": args.gop_fidelity,
        "hd_clock": args.hd_clock,
        "hold": args.hold,
        "settle": args.settle,
        "menu": [],
        "launcher": digest(launcher),
        "card": CARD,
        "manifest": MANIFEST,
        "qemu": {
            name: digest(tree / "build" / name)
            for name in ("qemu-system-arm", "qemu-img", "qemu-io")
        },
    }
    env = {k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ}
    env.update(
        TMPDIR="/tmp",
        A6400_QEMU_DIR=str(tree),
        ALPHAPRISM_EMULATORS=str(launcher.parents[2]),
        LC_ALL="C",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=str(PROJECT_ROOT),
    )
    policy = {
        "CODEC_LIMITS": "1",
        "GOP_FIDELITY": str(int(args.gop_fidelity)),
        "CODEC_REPORT": str(report),
        "F01_IIF1_MODEL": "1",
    }
    if args.uhd_clock:
        policy["MOVIE_4K30_CLOCK"] = "1"
        result["uhd_clock"] = True
    elif args.hd_clock:
        policy["MOVIE_60P_CLOCK"] = "1"
    with (
        patch.dict(os.environ, env, clear=True),
        flow.WbiQemuSession(
            out / "run", sd, CARD, logger, data_dir=data, extra_env=policy
        ) as session,
    ):
        verify(session.out_dir / "qemu-run/av-cam.bin", digest(data / "av-cam.bin"))
        verify(
            session.out_dir / "qemu-run/Backup.bin",
            "241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154",
        )
        if args.hd_clock or args.uhd_clock:
            verify_clock(session.qmp.command, args.uhd_clock)
        observe(
            session,
            args.mode,
            args.hold,
            args.settle,
            result,
            audio_out=out if args.hd_clock or args.uhd_clock else None,
        )
    require(session.proc.returncode == 0, f"QEMU exit {session.proc.returncode}")
    verify(tree / "build/qemu-system-arm", args.system_sha256)
    result["files"] = export(sd, out)
    result["codec"] = digest(report) if report.is_file() else None
    with (out / "capture.json").open("x", encoding="ascii", newline="\n") as f:
        print(json.dumps(result, indent=2, sort_keys=True), file=f)
    print("Capture SHA-256", digest(out / "capture.json"))
    require(
        report.is_file()
        and result["files"][FILES[0]]
        and result["files"][FILES[0]]["size"],
        "No complete movie candidate. Retained the directory listing and observation.",
    )
    print(
        "Report and MP4 for --timeline",
        result["codec"],
        result["files"][FILES[0]]["sha256"],
    )
    if args.hd_clock or args.uhd_clock:
        print(
            "Driver and ring for --audio-cut",
            result["audio_cut"]["state"],
            result["audio_cut"]["ring"],
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("updater", "data-dir", "qemu-dir", "out"):
        parser.add_argument(
            "--" + name, type=lambda s: Path(s).resolve(), required=True
        )
    parser.add_argument(
        "--system-sha256", required=True, help="reviewed qemu-system-arm digest"
    )
    parser.add_argument("--mode", required=True, choices=SELECTION)
    parser.add_argument("--gop-fidelity", action="store_true")
    clock = parser.add_mutually_exclusive_group()
    clock.add_argument(
        "--hd-clock",
        action="store_true",
        help="HD only, require the split movie-clock build and sample its virtual SA ring",
    )
    clock.add_argument(
        "--uhd-clock",
        action="store_true",
        help="stock 4K 30p 100M only, require the E2300048 clock and sample the virtual SA ring",
    )
    parser.add_argument("--hold", type=int, choices=(15, 23, 34, 50), default=15)
    parser.add_argument("--settle", type=int, choices=(28, 85), default=28)
    args = parser.parse_args(argv)
    if args.hd_clock and args.mode != "hd":
        parser.error("--hd-clock is scoped to --mode hd")
    if args.uhd_clock and args.mode != "4k30":
        parser.error("--uhd-clock is scoped to --mode 4k30")
    if args.hold == 50 and not args.uhd_clock:
        parser.error("--hold 50 is scoped to the 4K 30p clock experiment")
    if not hasattr(signal, "SIGALRM"):
        parser.error("Use a POSIX host with QEMU and mtools")

    def limit(*_):
        raise TimeoutError("Capture exceeded 480 host seconds")

    mask = os.umask(0o077)
    previous = signal.signal(signal.SIGALRM, limit)
    signal.alarm(480)
    try:
        acquire(args)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
        os.umask(mask)


if __name__ == "__main__":
    main()
