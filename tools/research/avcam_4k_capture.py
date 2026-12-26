"""Record a bounded stock ILCE-6400 v2.00 movie start in QEMU (E1300024).

Python supplies QMP orchestration for the existing F01 session and v7 observer.
Use a POSIX host and run from the project root. See E1300024 for input setup.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import tempfile
import time
from unittest.mock import patch

from project_paths import PROJECT_ROOT
from tools.research import avcam_leaf_specs as stock, qemu_tcg_trace as tcg
from tools.research import qemu_wbi_media_flows as flow, wbi_logging_trace as wbi
from tools.research.inventory import digest
from tools.research.qemu_runtime import check_qemu_abi, require_qemu_run_script

SITES = PROJECT_ROOT / "docs/evidence/manifests/1300024-4k-start.probes"
SITE_SHA = "cd225052693c980fdf1f91ddad969d3c168f5debaff41a18e8930fee2eed46db"
MANIFEST = "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148"
SD = "8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2"
BACKUP = "241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154"
LOGGER = "a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44"
HIGHLIGHT = "310647aff3eaf543acdbf18ffed339d930913179b5ee9cdc4c12f978b7bddce6"
# Each group ends with the additional wall-clock settling time in seconds.
MODES = {
    "24-60": ("", "9024ffbb8775aea84a42fe3a5ba88503dbc8c13052357a577d9ce93eb3a16f9b"),
    "24-100": ("d1 c2 u1 c4 u2", "ad37ac17fe887df46e01a0c6af171898eec2b6b39b138b5570628727e4047239"),
    "30-100": ("d1 c2 uuu1 c4", "9ec9527c506a17175bd79e0ebd9f85c1a6ff6f8fabd6240a3797478a0f80bd12"),
}
MAX_EVENTS = 135_000
FIELD_PHASE = {"off": 0, "even": 1, "odd": 2}
FIELD_LAUNCHER = "3a78bd9fd7be91718c0e6a0d07619f270dce27d761f49dd63e869bee85994d8e"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(path, expected, remedy="See E1300024, Inputs and setup."):
    require(path.is_file() and not path.is_symlink() and digest(path) == expected,
            f"Missing or mismatched {path}, expected SHA-256 {expected}. {remedy}")


def sites():
    verify(SITES, SITE_SHA)
    pcs, derefs = {}, []
    for line in SITES.read_text(encoding="ascii").splitlines():
        name, raw, *reads = line.split()
        pc = int(raw, 16)
        require(name not in pcs and pc not in pcs.values() and pc % 2 == 0
                and stock.BASE <= pc < 0x63DD6000, f"Bad probe {line}")
        pcs[name] = pc
        derefs.extend(f"{name}:{read}" for read in reads)
    require(len(pcs) == 64 and len(derefs) <= 64, "Wrong v7 profile size")
    return pcs, derefs


def packaged(updater, data):
    build = f"Run 'python -m tools.research.qemu_packaged_inputs {updater} {data}' with a fresh data directory."
    unpack = ("Run 'python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe' "
              "and supply its firmware.tar_unpacked directory.")
    require(not (data / "boot-manifest.json").exists(), "Use the packaged updater profile")
    verify(data / "manifest.json", MANIFEST, build)
    manifest = json.loads((data / "manifest.json").read_bytes())
    for directory, key, remedy in ((updater, "inputs", unpack), (data, "outputs", build)):
        for record in manifest[key]:
            verify(directory / record["path"], record["sha256"], remedy)


def ensure_ready(args, tmp):
    launcher = require_qemu_run_script()
    if args.sysv_field is not None:
        verify(launcher, FIELD_LAUNCHER, "Use the split E1300025 emulator checkout.")
        verify(args.qemu / "build/qemu-system-arm", args.system_sha256, "Check the E1300025 build.")
    else:
        require(launcher.is_relative_to(PROJECT_ROOT), "Set ALPHAPRISM_EMULATORS to this research root")
        verify(launcher, "75bcac5470dc3344acb7b133bb75f3f25e7d74476bb2aea53bb023f0d2fc0446")
    verify(launcher.parent / "tools/rear_panel.py",
           "a78ae667bde200636d9ab270bf02ebb173aa1d01c59f84f19789acae4dab959c")
    verify(launcher.parent / "tools/tcg_trace.c",
           "3798d07451d23dd295f162db94b97f211373290871a92cfaadb2e79543f2cc51")
    require(check_qemu_abi(args.qemu, "11.1.3")["ok"],
            f"Expected QEMU 11.1.3 in {args.qemu}/build. Configure as in E1300024, then run "
            f"'ninja -C {args.qemu}/build qemu-system-arm qemu-io qemu-img'.")
    require(shutil.which("mdir") and shutil.which("mtype"), "Install mtools and put its bin directory on PATH")
    packaged(args.updater, args.data)
    memory = wbi.PackageMemory((args.updater / "0700_part_image/dev/nflasha5").read_bytes())
    ptr, length, name = struct.unpack("<III", memory.read(wbi.STATE_PHYSICAL, 12))
    require(length == 3772 and memory.read(wbi.cached_physical(name), 20) == b"/setting/ulogio.bin\0",
            "Wrong package logging descriptor")
    logger = tmp / "ulogio.bin"
    logger.write_bytes(memory.read(wbi.cached_physical(ptr), length))
    verify(logger, LOGGER)
    card = tmp / "sd.img"
    flow.create_sdhc_fat32_image(card, size_gib=4)
    verify(card, SD)
    return logger, card, launcher


def verify_field(cmd, phase):
    require(cmd("qom-get", path="/machine", property="movie-60p-clock") is True,
            "Missing common movie clock")
    actual = cmd("qom-get", path="/machine/peripheral/vph", property="sysv-field-phase")
    require(type(actual) is int and actual == FIELD_PHASE[phase], "Wrong SYSV field phase")


def press(qmp, key):
    for down in (True, False):
        qmp.command("input-send-event", events=[{
            "type": "key", "data": {"key": {"type": "qcode", "data": key}, "down": down},
        }])
        time.sleep((0.88 if key == "r" else 0.42) if down else 1.10)


def observe(session, mode, pcs, trace, receipt):
    qmp = session.qmp
    scratch = session.out_dir / "sample"
    image = stock.load_image(session.data_dir / "av-cam.bin")

    def read(pa, size):
        qmp.command("pmemsave", val=pa, size=size, filename=str(scratch))
        raw = scratch.read_bytes()
        scratch.unlink()
        require(len(raw) == size, "Short private RAM observation")
        return raw

    def screen(name, expected=None):
        for _ in range(10):
            path, _ = session.screendump(name)
            actual = digest(path)
            if expected is None or actual == expected:
                receipt["screens"][name] = actual
                return
            time.sleep(0.35)
        raise ValueError(f"{name} screen {actual}, expected {expected}")

    def sample(name):
        screen(name)
        qmp.command("stop")
        try:
            require(not qmp.command("query-status")["running"], "Guest did not pause")
            if name == "ready":
                for pc in pcs.values():
                    off = pc - stock.BASE
                    require(read(pc - 0x60000000, 4) == image[off:off+4], f"Probe identity {pc:#x}")
            applied, requested, pending = (struct.unpack("<I", read(pa, 4))[0]
                                           for pa in (0x041B12CC, 0x041B1330, 0x041B1334))
            cut = dict(offset=trace.stat().st_size if pcs else None,
                       frame=int.from_bytes(read(0x0435184C, 4), "little"),
                       requests=int.from_bytes(read(0x0412D74C, 4), "little"),
                       sa=struct.unpack("<II", read(0x040D76B8, 8)),
                       tcub=[applied, requested, pending & 0xFF])
            receipt["samples"][name] = cut
            print(name, cut, flush=True)
        finally:
            qmp.command("cont")

    receipt["boot"] = session.wait_liveview(max_steps=38)
    require(session.insert_sd(settle_s=0, wait_mount_s=65), "No virtual card mount")
    receipt["repair"] = session.wait_model_repair(timeout_s=120)
    time.sleep(8)
    sample("ready")
    extra, expected = MODES[mode]
    groups = ("m2 urd2 dd1 c1 u1 c4 " + extra).split()
    keys = dict(m="m", u="up", d="down", r="right", c="ret")
    for i, group in enumerate(groups, 1):
        for char in group[:-1]:
            press(qmp, keys[char])
        time.sleep(int(group[-1]))
        screen(f"page{i}", HIGHLIGHT if i == 5 else expected if i == len(groups) else None)
    press(qmp, "m")
    time.sleep(3)
    sample("before")
    for name, delay in (("a", 6), ("b", 8), ("record", 1), ("c", 8), ("after", 20)):
        if name in ("a", "c"):
            press(qmp, "r")
        time.sleep(delay)
        sample(name)
    session.eject_sd()


def card_receipt(card):
    require(flow._mbr_part1_offset(card) == 4194304, "Unexpected virtual card partition")
    drive = ["-i", f"{card}@@4194304"]
    path = "::/PRIVATE/M4ROOT/CLIP"
    env = dict(os.environ, LC_ALL="C")
    listing = subprocess.run(["mdir", *drive, path], capture_output=True, timeout=30, check=True, env=env)
    clip = subprocess.run(["mtype", *drive, path + "/C0001.MP4"], stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, timeout=30, env=env)
    return dict(mdir=listing.stdout.decode("ascii"), mtype_rc=clip.returncode,
                mtype_stderr=clip.stderr.decode("ascii", "replace"))


def trace_counts(trace, pcs):
    hits = Counter()
    with trace.open("rb") as stream:
        for i, line in enumerate(stream, 1):
            require(i < MAX_EVENTS, "Trace reached its event limit")
            item = json.loads(line)
            name = item["id"]
            hits[name] += 1
            require(item["type"] == "probe_hit" and int(item["va"], 16) == pcs[name]
                    and item["hit"] == hits[name], f"Bad event at line {i}")
    require(hits["vd"] > 0, "No frame witness")
    return hits


def capture(args):
    out = args.out
    require(out.is_relative_to(PROJECT_ROOT / "artifacts/analysis"), "Use a fresh artifacts/analysis subdirectory")
    for path in (out, args.updater, args.data, args.qemu):
        require(re.fullmatch(r"[/a-zA-Z0-9._+-]+", str(path)), f"Unsafe launcher path {path}")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    pcs, derefs = sites() if args.profile == "trace" else ({}, [])
    trace, report = out / "trace.jsonl", out / "codec.jsonl"
    binary = args.qemu / "build/qemu-system-arm"
    record = dict(mode=args.mode, profile=args.profile, manifest=MANIFEST, sd=SD, screens={}, samples={})
    with tempfile.TemporaryDirectory(dir=out) as folder:
        tmp = Path(folder)
        logger, card, launcher = ensure_ready(args, tmp)
        record["qemu"] = digest(binary)
        extra = " -net none -global cxd90045-campig.iif1-model=on"
        if args.sysv_field is not None:
            record.update(phase=args.sysv_field, launcher=digest(launcher))
            extra += f" -global cxd90014-vph.sysv-field-phase={FIELD_PHASE[args.sysv_field]}"
        if pcs:
            plugin = tcg.build_plugin(tmp / "trace.so", args.qemu)
            record.update(sites=SITE_SHA, plugin=digest(plugin))
            extra += " -plugin " + tcg.format_plugin_arg(
                plugin, out_jsonl=trace, ring=0, max_events=MAX_EVENTS,
                probes=[f"{name}:{pc:#x}" for name, pc in pcs.items()], derefs=derefs)
        build = flow.build_wbi_env

        def profile(**kw):
            env = build(**kw)
            env["QEMU_EXTRA"] += extra
            return env

        # Use a short local path even in a deeply nested worktree (AF_UNIX).
        def sockets(_prefix):
            directory = tmp.relative_to(PROJECT_ROOT) / "sock"
            require(len(str(directory / "qmp.sock")) < 100, "Use a shorter output name")
            directory.mkdir(mode=0o700)
            return directory

        clean = dict(PATH=os.environ["PATH"], HOME=str(Path.home()), LC_ALL="C", TMPDIR=str(tmp),
                     ALPHAPRISM_EMULATORS=str(launcher.parents[2]), A6400_QEMU_DIR=str(args.qemu),
                     PYTHONDONTWRITEBYTECODE="1", CODEC_LIMITS="1", GOP_FIDELITY="1", CODEC_REPORT=str(report))
        if args.sysv_field is not None:
            clean["MOVIE_60P_CLOCK"] = "1"
            clean["PYTHONPATH"] = str(PROJECT_ROOT)
        session = flow.WbiQemuSession(tmp, card, SD, logger, data_dir=args.data)
        with patch.dict(os.environ, clean, clear=True), patch.object(flow, "build_wbi_env", profile), \
                patch.object(flow, "socket_dir", sockets):
            try:
                with session:
                    if args.sysv_field is not None:
                        verify_field(session.qmp.command, args.sysv_field)
                    verify(tmp / "qemu-run/av-cam.bin", stock.IMAGE_SHA256)
                    verify(tmp / "qemu-run/Backup.bin", BACKUP)
                    observe(session, args.mode, pcs, trace, record)
            except Exception:
                if (tmp / "stderr.log").is_file():
                    shutil.copyfile(tmp / "stderr.log", out / "failed-stderr.log")
                raise
        require(session.proc.returncode == 0, "Unexpected QEMU exit")
        verify(tmp / "qemu-run/av-cam.bin", stock.IMAGE_SHA256)
        record["card"] = card_receipt(card)
        record["serial"] = digest(tmp / "serial.log")
        record["stderr"] = digest(tmp / "stderr.log")
    verify(binary, record["qemu"])
    packaged(args.updater, args.data)
    if pcs:
        record.update(trace=digest(trace), hits=trace_counts(trace, pcs))
    record["codec"] = digest(report)
    with (out / "receipt.json").open("x", encoding="ascii") as output:
        json.dump(record, output, indent=2, sort_keys=True)
        output.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("profile", choices=("plain", "trace"))
    parser.add_argument("--sysv-field", choices=FIELD_PHASE,
                        help="compare SYSV bit 1 policies with the common split-board clock")
    parser.add_argument("--system-sha256", help="independently reviewed executable digest for --sysv-field")
    for name in ("updater", "data", "qemu", "out"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args(argv)
    if (args.sysv_field is not None) != (args.system_sha256 is not None):
        parser.error("--sysv-field and --system-sha256 must be used together")
    if os.name != "posix" or Path.cwd() != PROJECT_ROOT:
        parser.error("Use a POSIX host and run from the repository root")
    import fcntl

    def limit(*_):
        raise TimeoutError("Capture wall limit reached")

    root = PROJECT_ROOT / "artifacts/analysis"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / ".avcam-4k.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Another capture owns this research root. Retry after it exits.")
        old = {sig: signal.signal(sig, limit) for sig in (signal.SIGALRM, signal.SIGTERM, signal.SIGINT)}
        mask = os.umask(0o077)
        try:
            signal.alarm(480)
            capture(args)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            parser.error(str(exc))
        finally:
            signal.alarm(0)
            for sig, handler in old.items():
                signal.signal(sig, handler)
            os.umask(mask)


if __name__ == "__main__":
    main()
