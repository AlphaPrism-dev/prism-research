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
from tools.research import _qemu_imola_cut as imola_cut
from tools.research import _qemu_sa_zoom_release as zoom
from tools.research import _qemu_vfx_thumbnail as thumb
from tools.research import _qemu_vph_cadence as cadence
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
VFX_LAUNCHER = "44a044bfeb7526006641a43f03595fe32a3b30b11c43305dc34225309bd43341"
HIGHLIGHT = "310647aff3eaf543acdbf18ffed339d930913179b5ee9cdc4c12f978b7bddce6"
SELECTION = {
    "hd": "73bab2ded8d9243b106c34550b38785be423d735893594e69c83b16e6eb044ed",
    "4k24": "9024ffbb8775aea84a42fe3a5ba88503dbc8c13052357a577d9ce93eb3a16f9b",
    "4k24-100": "ad37ac17fe887df46e01a0c6af171898eec2b6b39b138b5570628727e4047239",
    "4k30": "9ec9527c506a17175bd79e0ebd9f85c1a6ff6f8fabd6240a3797478a0f80bd12",
}
KEYS = {"m": "m", "u": "up", "d": "down", "r": "right", "c": "ret", "v": "r"}
FILES = ("CLIP/C0001.MP4", "CLIP/C0001M01.XML", "THMBNL/C0001T01.JPG", "MEDIAPRO.XML")
LATER = ("second", "third", "fourth", "fifth")


def media_files(number):
    require(1 <= number <= 5, "Out of range clip number")
    return tuple(name.replace("C0001", f"C{number:04d}") for name in FILES[:3])


def verify(path, expected):
    require(
        not path.is_symlink() and path.is_file() and digest(path) == expected,
        f"Missing or mismatched {path}. See E2300045, Inputs and setup.",
    )


def ensure_ready(
    updater,
    data,
    tree,
    out,
    system_sha256,
    *,
    hd_clock=False,
    uhd_clock=False,
    thumbnail=None,
):
    """Authenticate the launcher, source extraction, package, build and WBI descriptor."""
    for path in (updater, data, tree, out):
        require(
            re.fullmatch(r"(?:[a-zA-Z]:)?[/a-zA-Z0-9._+-]+", path.as_posix()),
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
    if thumbnail:
        verify(launcher, UHD_LAUNCHER if hd_clock or uhd_clock else VFX_LAUNCHER)
    elif uhd_clock:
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
    elif mode == "4k24-100":
        actions += " d1 c2 u1 c4 u2"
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


def read_luma_cut(cmd, folder, mode):
    """Keep the first fixed emulated movie plane during recording, without following guest pointers."""
    require(folder.is_dir() and not folder.is_symlink(), "Invalid luma output")
    target = folder / "luma.bin"
    require(not target.exists() and not target.is_symlink(), "Duplicate luma cut")
    size = 1920 * 1080 if mode == "hd" else 3840 * 2160
    require(mode in SELECTION, "Unexpected video mode")
    cmd("stop")
    try:
        require(cmd("query-status")["running"] is False, "Unstable luma cut")
        cmd("pmemsave", val=0x27000000, size=size, filename=str(target))
        require(
            not target.is_symlink()
            and target.is_file()
            and target.stat().st_size == size,
            "Incomplete luma plane",
        )
        require(cmd("query-status")["running"] is False, "Luma cut crossed a resume")
    finally:
        cmd("cont")
    return {"size": size, "sha256": digest(target)}


def verify_luma_policy(cmd):
    for prop in ("ccnr-movie-stripes", "imola-static-luma"):
        require(
            cmd("qom-get", path="/machine", property=prop) is True, f"Missing {prop}"
        )


def video_progress(cmd, folder):
    """Wait for two active QMP cuts with distinct guest submissions before the stop input."""
    require(folder.is_dir() and not folder.is_symlink(), "Invalid progress directory")
    samples = []
    for index in range(31):
        if index:
            time.sleep(1)
        current = {}
        cmd("stop")
        try:
            require(cmd("query-status")["running"] is False, "Unstable progress cut")
            for name, address in (
                ("encoder", 0x0419B50C),
                ("state", 0x040D6B94),
                ("input", 0x0412D74C),
            ):
                dest = folder / f"progress-{index:02d}-{name}.bin"
                require(
                    not dest.exists() and not dest.is_symlink(),
                    "Duplicate progress cut",
                )
                cmd("pmemsave", val=address, size=4, filename=str(dest))
                require(
                    not dest.is_symlink()
                    and dest.is_file()
                    and dest.stat().st_size == 4,
                    "Incomplete progress cut",
                )
                current[name] = int.from_bytes(dest.read_bytes(), "little")
            require(
                cmd("query-status")["running"] is False, "Progress cut crossed a resume"
            )
        finally:
            cmd("cont")
        samples.append(current)
        if (
            len(samples) >= 2
            and all((s["encoder"], s["state"]) == (8, 5) for s in samples[-2:])
            and 0 < samples[-2]["input"] < current["input"]
        ):
            return samples
    raise ValueError(
        "No advancing movie input in 31 cuts. Retained all progress files."
    )


def observe(
    session,
    mode,
    hold,
    settle,
    result,
    *,
    audio_out=None,
    thumb_out=None,
    recordings=1,
    zoom_out=None,
):
    cycles = result.get("vph_cadence")
    previous = 2

    def observe_transition(folder, stage, number):
        nonlocal previous
        if "result_cuts" in result and stage == "end":
            result["result_cuts"].append(imola_cut.sample(session.qmp.command, folder))
        if "luma_cuts" in result and stage == "record":
            result["luma_cuts"].append(read_luma_cut(session.qmp.command, folder, mode))
        if zoom_out is not None and stage in ("record", "end"):
            result["zoom_cuts"].append(
                zoom.sample(session.qmp.command, zoom_out, number, stage)
            )
        if cycles is None:
            return True
        if stage == "before":
            cycles.append({"cuts": {}})
        entry = cycles[-1]
        cuts = entry["cuts"]
        if stage == "record":
            cadence.observe_movie(session.qmp.command, folder, cuts)
            return True
        if stage == "end" and thumb_out is not None:
            image, cuts[stage] = cadence.paired_end(session.qmp.command, folder)
            if number == 1:
                result["thumbnail"]["end"] = image
            else:
                result[LATER[number - 2] + "_end"] = image
        else:
            cuts[stage] = cadence.sample(session.qmp.command, folder, stage)
        if stage == "before":
            if not cadence.ready(cadence.decode(folder, stage, cuts[stage]), previous):
                result["missing_preview_before"] = number
                return False
        elif stage == "end":
            entry["observed"] = cadence.cycle(folder, cuts, previous)
            previous = entry["observed"]["end"]["preview"][0]
        return True

    def thumbnail_cut(stage):
        if thumb_out is not None:
            result["thumbnail"][stage] = thumb.sample(
                session.qmp.command, thumb_out, stage
            )

    def press(key):
        for down in (True, False):
            event = {
                "type": "key",
                "data": {"key": {"type": "qcode", "data": KEYS[key]}, "down": down},
            }
            session.qmp.command("input-send-event", events=[event])
            if recordings > 2:
                # The longer series uses the measured Q7 key timings.
                time.sleep(0.64 if down else 1.50)
            else:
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
    thumbnail_cut("before")
    if not observe_transition(audio_out, "before", 1):
        session.eject_sd()
        return
    press("v")
    time.sleep(hold)
    if "progress" in result:
        result["progress"].append(video_progress(session.qmp.command, audio_out))
    screen("record")
    observe_transition(audio_out, "record", 1)
    thumbnail_cut("record")
    press("v")
    time.sleep(28)
    screen("after")
    if settle > 28:
        time.sleep(settle - 28)
        screen("final")
    if cycles is None:
        thumbnail_cut("end")
    if audio_out is not None:
        result["audio_cut"] = read_audio_cut(session, audio_out)
    observe_transition(audio_out, "end", 1)
    for i, label in enumerate(LATER[: recordings - 1], 2):
        # A visible REC or a JPEG alone is insufficient to start another clip.
        if i == 2:
            ready = thumb.reacquired(
                mode, thumb.resources(thumb_out, result["thumbnail"])
            )
        else:
            prev = LATER[i - 3]
            path = audio_out / prev / "thumb-end-resource.bin"
            verify(path, result[prev + "_end"]["resource"])
            require(path.stat().st_size == thumb.RESOURCE[1], "Short resource pair")
            pair = path.read_bytes()
            # A 24p clip can use more than one movie handle before returning.
            expected = previous if cycles is not None else 2 * i
            ready = struct.unpack_from("<III", pair) == (
                expected,
                0x37,
                0x1E,
            ) and struct.unpack_from("<III", pair, 0x120) == (0xFFFFFF, 0x39, 0xAF)
        if not ready or (cycles is not None and not cycles[-1]["observed"]["complete"]):
            result["missing_preview_before"] = i
            break
        folder = audio_out / label
        folder.mkdir(mode=0o700)
        time.sleep(4)
        screen(label + "-before")
        if not observe_transition(folder, "before", i):
            break
        press("v")
        time.sleep(19)
        if "progress" in result:
            result["progress"].append(video_progress(session.qmp.command, folder))
        screen(label + "-record")
        observe_transition(folder, "record", i)
        press("v")
        time.sleep(28)
        screen(label + "-after")
        result[label + "_audio_cut"] = read_audio_cut(session, folder)
        if cycles is None:
            result[label + "_end"] = thumb.sample(session.qmp.command, folder, "end")
        observe_transition(folder, "end", i)
    session.eject_sd()


def export(sd, out, *, recordings=1):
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
    for item in FILES + tuple(
        item for i in range(2, recordings + 1) for item in media_files(i)
    ):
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


def verify_clock(
    cmd,
    uhd,
    field=None,
    second=None,
    *,
    vph_cadence=False,
    cold=None,
    boot_mailbox=None,
    result_batching=None,
):
    require(
        cmd("qom-get", path="/machine", property="movie-60p-clock") is True,
        "Movie clock did not reach QEMU",
    )
    if (
        uhd
        or field
        or any(
            value is not None for value in (second, cold, boot_mailbox, result_batching)
        )
    ):
        owner = "/machine/unattached"
        inventory = cmd("qom-list", path=owner)
        devices = [
            child["name"]
            for child in inventory
            if child["type"] == "child<cxd90045-imola>"
        ]
        require(len(devices) == 1, "Expected one IMOLA device")
        imola = f"{owner}/{devices[0]}"
        if uhd or field:
            prop = "movie-4k30-clock" if uhd else "movie-4k24-clock"
            require(
                cmd("qom-get", path=imola, property=prop) is True, "Missing " + prop
            )
        if second is not None:
            require(
                cmd("qom-get", path=imola, property="movie-restart")
                is (second == "on"),
                "Wrong restart policy",
            )
        if cold is not None:
            require(
                cold in ("on", "off")
                and second == "on"
                and cmd("qom-get", path=imola, property="cold-channel")
                is (cold == "on"),
                "Wrong cold channel policy",
            )
        for prop, chosen in (
            ("boot-mailbox", boot_mailbox),
            ("result-batching", result_batching),
        ):
            if chosen is not None:
                require(
                    chosen in ("on", "off")
                    and cmd("qom-get", path=imola, property=prop) is (chosen == "on"),
                    f"Incorrect IMOLA {prop} policy",
                )
        if field:
            phase = cmd(
                "qom-get", path="/machine/peripheral/vph", property="sysv-field-phase"
            )
            require(
                type(phase) is int and phase == {"even": 1, "odd": 2}[field],
                "Incorrect SYSV field option",
            )
    if vph_cadence:
        require(
            field in ("even", "odd")
            and cmd(
                "qom-get", path="/machine/peripheral/vph", property="movie-24p-cadence"
            )
            is True,
            "Missing 24p VPH cadence",
        )


def split_sessions(report, out, recordings=2, *, static_luma=False, cold=None):
    """Retain the complete original and split only verified channel lifecycles."""
    from tools.research import _qemu_codec_timeline as timeline

    require(
        2 <= recordings <= 5 and report.stat().st_size <= 2 << 20,
        "Unsupported IMOLA report size or count",
    )
    lines = report.read_bytes().splitlines(keepends=True)
    require(len(lines) == 3 * recordings, "Incomplete encoder sequence")
    chunks = [b"".join(lines[i : i + 3]) for i in range(0, len(lines), 3)]
    sessions = [timeline.recording(part, static_luma=static_luma) for part in chunks]
    require(
        len({(fmt, reordered) for fmt, _, reordered in sessions}) == 1,
        "Recording format changed",
    )
    channels = [json.loads(row).get("ch") for row in lines[::3]]
    require(cold in (None, "on", "off"), "Unknown allocation policy")
    expected = [0] * recordings if cold == "on" else [1, 2, 3, 1, 2][:recordings]
    # C7 used a diagnostic build that reset the old allocator after each END.
    historical = cold is None and channels == [1, 1]
    require(
        all(type(ch) is int for ch in channels)
        and (channels == expected or historical),
        "Unknown channel sequence",
    )
    for number, part in enumerate(chunks, 1):
        with (out / f"C{number:04d}.jsonl").open("xb") as target:
            target.write(part)
    return [sha256(part) for part in chunks]


def acquire(args):
    out, tree, data = args.out, args.qemu_dir, args.data_dir
    launcher, blob = ensure_ready(
        args.updater,
        data,
        tree,
        out,
        args.system_sha256,
        hd_clock=args.hd_clock,
        uhd_clock=args.uhd_clock or bool(args.field_clock),
        thumbnail=args.thumbnail,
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
    if args.field_clock:
        policy["MOVIE_60P_CLOCK"] = "1"
        policy["F01_SYSV_FIELD"] = args.field_clock
        result["field_clock"] = args.field_clock
        if args.vph_cadence:
            policy["F01_VPH_24P_CADENCE"] = "1"
            result["vph_cadence"] = []
    elif args.uhd_clock:
        policy["MOVIE_4K30_CLOCK"] = "1"
        result["uhd_clock"] = True
    elif args.hd_clock:
        policy["MOVIE_60P_CLOCK"] = "1"
    if args.thumbnail:
        result["thumbnail"] = {"policy": args.thumbnail}
        policy["F01_VFX_BOX8"] = str(int(args.thumbnail == "box8"))
    if args.second is not None:
        result["restart"] = args.second
        result["recordings"] = args.recordings
        policy["F01_MOVIE_RESTART"] = str(int(args.second == "on"))
    if args.imola_static_luma:
        policy["F01_STATIC_LUMA"] = "1"
        result["luma_cuts"] = []
    if args.cold_channel is not None:
        policy["F01_COLD_CHANNEL"] = args.cold_channel
        result["cold_channel"] = args.cold_channel
    for prop in ("boot_mailbox", "result_batching"):
        value = getattr(args, prop)
        if value is not None:
            policy["F01_" + prop.upper()] = value
            result[prop] = value
            result.setdefault("result_cuts", [])
    if args.wait_encoder:
        result["progress"] = []
    zoom_out = None
    if args.zoom_nr_release is not None:
        policy["F01_ZOOM_NR_RELEASE"] = args.zoom_nr_release
        if args.zoom_nr_interior_start:
            policy["F01_ZOOM_NR_INTERIOR_START"] = "1"
            result["zoom_nr_interior_start"] = True
        zoom_out = out / "zoom-nr"
        zoom_out.mkdir(mode=0o700)
        result["zoom_cuts"] = []
    has_clock = args.hd_clock or args.uhd_clock or args.field_clock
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
        if has_clock:
            verify_clock(
                session.qmp.command,
                args.uhd_clock,
                args.field_clock,
                args.second,
                vph_cadence=args.vph_cadence,
                cold=args.cold_channel,
                boot_mailbox=args.boot_mailbox,
                result_batching=args.result_batching,
            )
        if args.thumbnail:
            thumb.verify_policy(session.qmp.command, args.thumbnail)
        if args.imola_static_luma:
            verify_luma_policy(session.qmp.command)
        if zoom_out is not None:
            zoom.verify_policy(
                session.qmp.command,
                args.zoom_nr_release,
                interior=args.zoom_nr_interior_start,
            )
        observe(
            session,
            args.mode,
            args.hold,
            args.settle,
            result,
            audio_out=out if has_clock else None,
            thumb_out=out if args.thumbnail else None,
            recordings=args.recordings,
            zoom_out=zoom_out,
        )
    require(session.proc.returncode == 0, f"QEMU exit {session.proc.returncode}")
    verify(tree / "build/qemu-system-arm", args.system_sha256)
    if zoom_out is not None:
        result["zoom_nr"] = zoom.finish(
            zoom_out,
            args.zoom_nr_release,
            result.pop("zoom_cuts"),
            session.proc.returncode,
            args.system_sha256,
            interior=args.zoom_nr_interior_start,
        )
    result["files"] = export(sd, out, recordings=args.recordings)
    result["codec"] = digest(report) if report.is_file() else None
    with (out / "capture.json").open("x", encoding="ascii", newline="\n") as f:
        print(json.dumps(result, indent=2, sort_keys=True), file=f)
    print("Capture SHA-256", digest(out / "capture.json"))
    if "missing_preview_before" in result:
        raise ValueError(
            f"No preview before recording {result['missing_preview_before']}. Retained the card and cuts."
        )
    if "result_cuts" in result:
        check_result_cuts(out, result, report, args.recordings)
        print(
            "IMOLA SHA-256 values for --result-cut in recording order",
            *result["result_cuts"],
        )
    if args.imola_static_luma:
        require(
            len(result["luma_cuts"]) == args.recordings,
            "Missing input picture. Retained the card.",
        )
        print(
            "Luma SHA-256 values in recording order",
            *(item["sha256"] for item in result["luma_cuts"]),
        )
    if zoom_out is not None:
        print("Zoom NR receipt SHA-256", result["zoom_nr"]["sha256"])
        if args.zoom_nr_release == "on":
            releases = result["zoom_nr"]["cycles"]
            require(
                len(releases) == args.recordings
                and all(item["released"] for item in releases),
                "Incomplete Zoom NR release. Retained the card and SA1 cuts.",
            )
    if args.vph_cadence:
        cycles = result["vph_cadence"]
        require(
            len(cycles) == args.recordings
            and all(row.get("observed", {}).get("complete") for row in cycles),
            "Incomplete 24p display transition. Retained the card and VPH cuts.",
        )
    if args.thumbnail:
        print(
            json.dumps(
                thumb.report(out, result["thumbnail"], result["files"][FILES[2]]),
                sort_keys=True,
            )
        )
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
    if has_clock:
        print(
            "Driver and ring for --audio-cut",
            result["audio_cut"]["state"],
            result["audio_cut"]["ring"],
        )
    if args.second is not None:
        require(
            all(
                result["files"][name] and result["files"][name]["size"]
                for n in range(1, args.recordings + 1)
                for name in media_files(n)
            ),
            "Incomplete MP4, XML and thumbnail set. Retained the observation.",
        )
        parts = split_sessions(
            report,
            out,
            args.recordings,
            static_luma=args.imola_static_luma,
            cold=args.cold_channel,
        )
        print("Individual report SHA-256 values in recording order", *parts)
        for i, label in enumerate(LATER[: args.recordings - 1], 2):
            cut = result[label + "_audio_cut"]
            print(
                label,
                "MP4, driver and ring SHA-256",
                result["files"][media_files(i)[0]]["sha256"],
                cut["state"],
                cut["ring"],
            )


def check_result_cuts(out, result, report, recordings):
    """Bind the final guest positions to each individual encoder lifetime."""
    from tools.research import _qemu_codec_timeline as timeline

    cuts = result["result_cuts"]
    require(
        len(cuts) == recordings and 1 <= recordings <= 5, "Missing IMOLA result cut"
    )
    verify(report, result["codec"])
    require(report.stat().st_size <= 2 << 20, "Oversized IMOLA report")
    lines = report.read_bytes().splitlines(keepends=True)
    require(len(lines) == 3 * recordings, "Incomplete encoder sequence for IMOLA cuts")
    summaries = []
    for index, key in enumerate(cuts):
        part = b"".join(lines[3 * index : 3 * index + 3])
        _, frames, _ = timeline.recording(part, static_luma="luma_cuts" in result)
        channel = json.loads(lines[3 * index])["ch"]
        folder = out if index == 0 else out / LATER[index - 1]
        summaries.append(imola_cut.decode(folder, key, channel, frames))
    return summaries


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
    parser.add_argument(
        "--boot-mailbox",
        choices=("on", "off"),
        help="check the BOOTED port policy and retain the terminal result slots",
    )
    parser.add_argument(
        "--result-batching",
        choices=("on", "off"),
        help="check the IMOLA notification policy and retain the terminal result slots",
    )
    parser.add_argument(
        "--cold-channel",
        choices=("on", "off"),
        help="verify channel zero or the rotating allocator after each movie restart",
    )
    parser.add_argument(
        "--wait-encoder",
        action="store_true",
        help="after the hold, require an advancing input count in the active encoder state",
    )
    parser.add_argument(
        "--imola-static-luma",
        action="store_true",
        help="read a static test scene through IMOLA and retain a luma cut for each recording",
    )
    parser.add_argument(
        "--thumbnail",
        choices=("point", "box8"),
        help="use the split VFX build, record fixed QMP windows and check the exported JPEG",
    )
    clock = parser.add_mutually_exclusive_group()
    clock.add_argument(
        "--field-clock",
        choices=("even", "odd"),
        help="select the 4K24 SYSV field phase and media clock",
    )
    parser.add_argument(
        "--vph-cadence",
        action="store_true",
        help="enable the experimental 24p display counters and verify every return to preview",
    )
    parser.add_argument(
        "--zoom-nr-release",
        choices=("off", "on"),
        help="observe SA1 in both states and require a verified audio release when enabled",
    )
    parser.add_argument(
        "--zoom-nr-interior-start",
        action="store_true",
        help="also check a common interior position and its retained producer on SA1",
    )
    parser.add_argument(
        "--second",
        choices=("off", "on"),
        help="try a second movie with the restart policy disabled or enabled",
    )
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
    parser.add_argument(
        "--recordings",
        type=int,
        choices=range(2, 6),
        help="number of clips with --second, default two, up to five with restart",
    )
    args = parser.parse_args(argv)
    if args.zoom_nr_interior_start and args.zoom_nr_release != "on":
        parser.error("--zoom-nr-interior-start requires --zoom-nr-release on")
    if args.cold_channel is not None and not (
        args.gop_fidelity and args.second == "on"
    ):
        parser.error("--cold-channel requires --gop-fidelity and --second on")
    if (args.boot_mailbox is not None or args.result_batching is not None) and not (
        args.hd_clock or args.uhd_clock or args.field_clock
    ):
        parser.error("--boot-mailbox and --result-batching require a movie clock")
    if args.wait_encoder and not (args.hd_clock or args.uhd_clock or args.field_clock):
        parser.error("--wait-encoder requires a movie clock")
    if args.imola_static_luma and not (
        args.gop_fidelity and (args.hd_clock or args.uhd_clock or args.field_clock)
    ):
        parser.error("--imola-static-luma requires --gop-fidelity and the movie clock")
    if args.recordings is not None and args.second is None:
        parser.error("--recordings requires --second")
    args.recordings = args.recordings or (2 if args.second is not None else 1)
    if args.recordings > 2 and args.second != "on":
        parser.error("More than two clips requires --second on")
    if args.recordings > 2 and args.mode.startswith("4k24") and not args.vph_cadence:
        parser.error("More than two 4K24 clips requires --vph-cadence")
    if args.vph_cadence and not args.field_clock:
        parser.error("--vph-cadence requires --field-clock")
    if args.field_clock and args.mode not in ("4k24", "4k24-100"):
        parser.error("--field-clock requires a 4K24 mode")
    if args.thumbnail and args.mode.startswith("4k24") and not args.field_clock:
        parser.error("Use --field-clock for the 4K24 thumbnail test")
    if args.second is not None and not (
        args.thumbnail and (args.hd_clock or args.uhd_clock or args.field_clock)
    ):
        parser.error("--second requires --thumbnail and an audio clock for both cuts")
    if args.hd_clock and args.mode != "hd":
        parser.error("--hd-clock is scoped to --mode hd")
    if args.uhd_clock and args.mode != "4k30":
        parser.error("--uhd-clock is scoped to --mode 4k30")
    if args.hold == 50 and not args.uhd_clock:
        parser.error("--hold 50 is scoped to the 4K 30p clock experiment")
    if not hasattr(signal, "SIGALRM"):
        parser.error("Use a POSIX host with QEMU and mtools")

    def limit(*_):
        raise TimeoutError(f"Capture exceeded {budget} host seconds")

    mask = os.umask(0o077)
    previous = signal.signal(signal.SIGALRM, limit)
    budget = (
        480
        + 60 * max(0, args.recordings - 2)
        + (35 * args.recordings if args.wait_encoder else 0)
    )
    signal.alarm(budget)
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
