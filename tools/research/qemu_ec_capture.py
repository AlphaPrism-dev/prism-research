"""E6400002 / E6400003. Capture ILCE-6400 exposure events in the packaged QEMU board.

Python drives the existing QMP media session, WBI reader and TCG v7 builder.
By default this records a control without instruction observers.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import sys
import time

from project_paths import PROJECT_ROOT
from tools.research import qemu_packaged_inputs, qemu_tcg_trace, qemu_wbi_media_flows as flow
from tools.research import wbi_logging_trace as wbi
from tools.research.inventory import digest
from tools.research.qemu_runtime import check_qemu_abi, require_qemu_run_script
from tools.research.qemu_snapshot import default_qemu_dir
from tools.research.toolchain import toolchain_config

PROFILE = PROJECT_ROOT / "tools/native/ilce6400-ec-trace"
PINS = json.loads((PROFILE / "inputs.json").read_text(encoding="utf-8"))
PROBES = PROFILE / "probes.tsv"
GRID_PROBES = PROFILE / "grid.tsv"
STARTUP_PROBES = PROFILE / "startup.tsv"
STARTUP_DIGEST = "357b84547fc620c59f1ecf14eefc71fc3d229896701268895d7b3048df7acbf8"
ORIL = 0x635C6000
BASE = 0x64350F04
SAMPLES = (("", 0x035C6000, 0x1800000), ("-ext", 0x02E70000, 0x5000), ("-stats", 0x1679A000, 4096))
MAX_EVENTS = 220000


def require(condition: bool, message: str):
    if not condition:
        raise ValueError(message)


def verify(path: Path, expected: str):
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(f"Expected regular file {path}. See the E6400002 inputs and setup.")
    actual = digest(path)
    require(actual == expected, f"{path}: expected SHA-256 {expected}, found {actual}")


def boot_inputs(data: Path):
    require(not (data / "boot-manifest.json").exists(), "Use the packaged inputs, not a captured boot")
    if not (data / "manifest.json").is_file():
        raise FileNotFoundError(f"Missing {data}/manifest.json. Omit --data-dir to build the inputs.")
    for name, value in PINS["boot"].items():
        verify(data / name, value)
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["body"] == "ilce_6400" and manifest["source"] == "packaged updater"
            and len(manifest["outputs"]) == len(PINS["boot"])
            and {r["path"]: r["sha256"] for r in manifest["outputs"]} == PINS["boot"],
            "Unexpected packaged manifest. Rebuild with python -m tools.research.qemu_packaged_inputs")


def logging_input(updater: Path) -> bytes:
    image = updater / "0700_part_image/dev/nflasha5"
    verify(image, PINS["wbi"])
    mem = wbi.PackageMemory(image.read_bytes())
    pointer, size, name = struct.unpack("<III", mem.read(wbi.STATE_PHYSICAL, 12))
    require(size == 3772 and mem.read(wbi.cached_physical(name), 20) == b"/setting/ulogio.bin\0",
            "Wrong logging descriptor in the packaged WBI")
    blob = mem.read(wbi.cached_physical(pointer), size)
    require(sha256(blob).hexdigest() == PINS["ulogio"], "Wrong WBI logging input")
    return blob


def probe_options(*, grid: bool = False, startup: bool = False) -> tuple[list[str], list[str]]:
    require(not (grid and startup), "Startup and Movie grid probes have different schedules")
    profile, pins, schema, sizes = PROBES, PINS, "A6ECF004", (64, 43)
    if startup:
        verify(PROFILE / "inputs.json", "8ca01dc27e0e9dcec1990ab0fc326e18c9e724f74f6aaeab748847c8cf0a3797")
        profile, schema, sizes = STARTUP_PROBES, "A6ECU001", (64, 46)
        pins = {"schema": schema, "probes": STARTUP_DIGEST}
    if grid:
        pins = json.loads((PROFILE / "grid.json").read_text(encoding="utf-8"))
        verify(PROFILE / "inputs.json", pins["base"])
        profile, schema, sizes = GRID_PROBES, "A6ECF005", (11, 26)
    verify(profile, pins["probes"])
    magic, *rows = profile.read_text(encoding="ascii").splitlines()
    require(magic == pins["schema"] == schema, "Unknown EC probe profile")
    probes, refs = [], []
    for line in rows:
        key, pc, *reads = line.split("\t")
        probes.append(f"{key}:{pc}")
        refs.extend(f"{key}:{read}" for read in reads)
    require((len(probes), len(refs)) == sizes, "Incomplete EC probe profile")
    return probes, refs


def safe_argument(path: Path) -> str:
    # run.sh expands QEMU_EXTRA as a list of words. A comma starts a plugin parameter.
    text = str(path)
    require(bool(re.fullmatch(r"[/a-zA-Z0-9._+-]+", text)), f"Unsafe argument in QEMU option list: {path}")
    return text


def observer_args(out: Path, *, grid: bool = False, startup: bool = False) -> str:
    safe_argument(out)
    probes, refs = probe_options(grid=grid, startup=startup)
    so, log = ("grid.so", "grid.jsonl") if grid else ("trace.so", "tcg.jsonl")
    return qemu_tcg_trace.format_plugin_arg(out / so, out_jsonl=out / log,
                                             probes=probes, derefs=refs, ring=0, max_events=MAX_EVENTS)


def check_layout(launcher: Path):
    # This pinned run.sh reads toolchain.json and invokes qemu_media from
    # its own checkout. A separate emulator checkout can lack both.
    root = launcher.parents[2]
    for relative in ("tools/toolchain.json", "tools/research/qemu_media.py"):
        if not (root / relative).is_file():
            raise FileNotFoundError(
                f"Missing {root / relative}. From the research root with the pinned in-tree launcher, "
                'use export ALPHAPRISM_EMULATORS="$PWD" and repeat the capture.'
            )


def ensure_ready(updater: Path, qemu: Path, data: Path | None, out: Path, traced: bool,
                 *, grid: bool = False, startup: bool = False) -> dict:
    """Check all boot inputs and create only new files in the caller's private output."""
    require(not grid or traced, "Grid observation requires the full EC trace")
    require(not startup or (traced and not grid), "Startup requires its own traced session")
    launcher = require_qemu_run_script()
    check_layout(launcher)
    verify(launcher, PINS["launcher"])
    verify(launcher.parent / "tools/rear_panel.py", PINS["front_end"])
    version = toolchain_config()["qemu"]["version"]
    abi = check_qemu_abi(qemu, version)
    require(abi["ok"], f"Expected QEMU {version} under {qemu}. Run {launcher.parent}/setup-qemu.sh")
    binaries = {name: digest(qemu / "build" / name) for name in ("qemu-system-arm", "qemu-io", "qemu-img")}
    config = logging_input(updater)
    if data is None:
        for tool in ("mkfs.fat", "mcopy"):
            require(bool(shutil.which(tool)), f"Missing {tool}. Install dosfstools and mtools, or use --data-dir.")
        data = out / "packaged"
        qemu_packaged_inputs.build(updater, data)
    boot_inputs(data)
    log = out / "ulogio.bin"
    log.write_bytes(config)
    result = dict(schema=PINS["schema"], pins=digest(PROFILE / "inputs.json"), qemu=abi["version"],
                  executables=binaries, plugin=None, trace=None)
    if traced:
        verify(launcher.parent / "tools/tcg_trace.c", PINS["observer"])
        args = observer_args(out, startup=startup)
        so = qemu_tcg_trace.build_plugin(out / "trace.so", qemu)
        (out / "tcg.cfg").write_text(args, encoding="ascii")
        result["plugin"] = digest(so)
        if startup:
            result.update(schema="A6ECU001", boot_profile=STARTUP_DIGEST)
        if grid:
            # The original profile fills all 64 probe slots. A separate copy of the
            # same observer keeps both its event bound and every original site.
            args = observer_args(out, grid=True)
            so = qemu_tcg_trace.build_plugin(out / "grid.so", qemu)
            (out / "grid.cfg").write_text(args, encoding="ascii")
            result.update(schema="A6ECF005", pins=digest(PROFILE / "grid.json"), grid_plugin=digest(so))
    return result


class Session(flow.WbiQemuSession):
    """Start the stock F01 media flow with a fresh overlay and no inherited launch switches."""

    traced = False
    grid = False
    startup = False

    def launch_environment(self):
        clean = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR") if k in os.environ}
        clean.update(LC_ALL="C", LANG="C", PYTHONDONTWRITEBYTECODE="1")
        safe_argument(self.qmp_sock)
        safe_argument(self.ser_sock)
        env = super().launch_environment(base_env=clean)
        env["QEMU_EXTRA"] += " -net none -global cxd90045-campig.iif1-model=on"
        if self.traced:
            env["QEMU_EXTRA"] += " -plugin " + observer_args(self.out_dir, startup=self.startup)
            if self.grid:
                env["QEMU_EXTRA"] += " -plugin " + observer_args(self.out_dir, grid=True)
        return env


def fields(image: bytes) -> dict:
    def word(address: int, n: int = 4) -> int:
        return struct.unpack_from({2: "<H", 4: "<I"}[n], image, address - ORIL)[0]

    return dict(frame=word(BASE + 0x948), field=word(BASE + 0x954),
                counts=[word(BASE + off) for off in (0xA44, 0xA50, 0xED0)],
                auxiliary=[word(BASE + 0x266C + off) for off in (4, 16, 20, 24, 28, 32)],
                records=[word(0x643F07BC + off, 2) for off in (0x204, 0x20C, 0x284, 0x28C)],
                resources=[[word(addr), word(addr + 8)] for addr in (0x641E395C, 0x641E3A7C)],
                plane=[word(0x643F5054), word(0x643F505C, 2), word(0x643F505E, 2)])


def sample(s: Session, role: str, original: bytes) -> dict:
    """Suspend the virtual CPUs while sampling three fixed guest RAM ranges together."""
    qmp = s.qmp
    qmp.command("stop")
    try:
        require(qmp.command("query-status")["running"] is False, "QEMU failed to pause")
        # The v7 observer flushes each probe before returning to translated code.
        trace = s.out_dir / "tcg.jsonl"
        cut = trace.stat().st_size if s.traced else None
        extra = s.out_dir / "grid.jsonl"
        grid_cut = extra.stat().st_size if s.grid else None
        parts = []
        for suffix, address, length in SAMPLES:
            path = s.out_dir / (role + suffix + ".bin")
            require(not path.exists(), f"Duplicate sample {path}")
            qmp.command("pmemsave", val=address, size=length, filename=str(path))
            require(path.stat().st_size == length, f"Short QMP sample: {path}")
            parts.append(path.read_bytes())
        require(qmp.command("query-status")["running"] is False, "Sample crossed a QEMU resume")
        require(not s.traced or trace.stat().st_size == cut, "Trace changed while sampling")
        require(not s.grid or extra.stat().st_size == grid_cut, "Grid trace changed while sampling")
    finally:
        qmp.command("cont")
    image, shared, grid = parts
    require(image[4096:0x810000] == original[4096:0x810000], "Sample differs from the ORIL executable")
    record = fields(image)
    if grid_cut is not None:
        record["grid_bytes"] = grid_cut
    record.update(role=role, trace_bytes=cut, sha256=[sha256(b).hexdigest() for b in parts],
                  shared_byte=shared[0x610], nonzero_grid_bytes=sum(bool(b) for b in grid[0x390:0xDE0]))
    record["nonblack"] = s.screendump(role)[1]
    print(role, record["frame"], record["counts"], flush=True)
    return record


def observe(session: Session, original: bytes) -> dict:
    boot = session.wait_liveview(max_steps=38, step_sec=5)
    shots = [sample(session, "booted", original)]
    require(session.insert_sd(settle_s=0.0), "No simulated SD mount witness")
    repair = session.wait_model_repair(timeout_s=75)
    time.sleep(8)
    for name in ("preview", "previewB"):
        shots.append(sample(session, name, original))
        time.sleep(1.7)
    session.press("movie", settle_s=10)
    for name in ("recA", "recB"):
        shots.append(sample(session, name, original))
        time.sleep(2.4)
    session.press("movie", settle_s=10)
    shots.append(sample(session, "after", original))
    time.sleep(18)
    shots.append(sample(session, "settled", original))
    return dict(boot=boot, repair=repair, samples=shots)


def observe_startup(session: Session, original: bytes) -> dict:
    """Pair a release and late MAIN pause before the Movie experiment would start."""
    deadline = time.monotonic() + 260
    shots = []
    stamp = None
    wanted = [(frame, phase) for frame in range(90, 116) for phase in ("b", "l")]
    with (session.out_dir / "tcg.jsonl").open("rb") as stream:
        while time.monotonic() < deadline:
            start = stream.tell()
            line = stream.readline(8193)
            require(len(line) <= 8192, "Oversized EC probe event")
            if not line.endswith(b"\n"):
                require(session.proc.poll() is None, "QEMU exited during startup sampling")
                stream.seek(start)
                time.sleep(0.0005)
                continue
            row = json.loads(line)
            require(isinstance(row, dict) and row.get("type") == "probe_hit", "Unexpected startup trace record")
            key = row.get("id")
            if key == "vdpre":
                stamp = int(row["regs"]["r0"], 16)
                if len(shots) == len(wanted) and stamp >= 117:
                    return dict(samples=shots)
                if len(shots) < len(wanted):
                    require(stamp <= wanted[len(shots)][0], f"Missing startup cut before frame {stamp}")
                continue
            if len(shots) == len(wanted):
                continue
            target, phase = wanted[len(shots)]
            if stamp != target:
                continue
            if (phase == "b" and key == "callback") or (
                    phase == "l" and key == "main" and int(row["regs"]["r0"], 16) == 3):
                role = f"{phase}{target:03}"
                record = sample(session, role, original)
                require(record["frame"] == target, f"Late QMP stop for {role}")
                shots.append(record)
    raise TimeoutError(f"Startup observation ended after {len(shots)} of {len(wanted)} pauses")


def capture(updater: Path, out: Path, qemu: Path, data: Path | None, traced: bool, *,
            grid: bool = False, startup: bool = False):
    for path in (updater, qemu, data):
        if path is not None:
            require(not out.is_relative_to(path) and not path.is_relative_to(out), "Overlapping output")
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite {out}")
    for path in (out, updater, qemu, data):
        if path is not None:
            safe_argument(path)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    receipt = ensure_ready(updater, qemu, data, out, traced, grid=grid, startup=startup)
    data = data or out / "packaged"
    sd = out / "sd.img"
    flow.create_sdhc_fat32_image(sd, size_gib=4)
    verify(sd, PINS["card"])
    session = Session(out, sd, PINS["card"], out / "ulogio.bin", data_dir=data,
                      idt_cam=data / "idt_cam.bin", extra_env={"A6400_QEMU_DIR": str(qemu)})
    session.traced = traced
    session.grid = grid
    session.startup = startup
    with session:
        observation = observe_startup if startup else observe
        receipt.update(observation(session, (data / "av-cam.bin").read_bytes()))
    require(session.proc.returncode == 0, f"QEMU exited with {session.proc.returncode}")
    boot_inputs(data)
    verify(out / "qemu-run/av-cam.bin", PINS["boot"]["av-cam.bin"])
    if traced:
        trace = out / "tcg.jsonl"
        require(0 < trace.stat().st_size < 256 << 20, "Empty or oversized trace")
        receipt["trace"] = digest(trace)
        if grid:
            extra = out / "grid.jsonl"
            require(0 < extra.stat().st_size < 256 << 20, "Empty or oversized grid trace")
            receipt["grid_trace"] = digest(extra)
    with (out / "capture.json").open("x", encoding="utf-8") as file:
        json.dump(receipt, file, indent=2)
        file.write("\n")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("updater", type=Path, help="ILCE-6400 2.00 firmware.tar_unpacked")
    cli.add_argument("output", type=Path, help="new directory for private QEMU data and capture.json")
    cli.add_argument("--data-dir", type=Path, help="reuse a verified qemu_packaged_inputs directory")
    cli.add_argument("--qemu-dir", type=Path, default=default_qemu_dir(), help="sony-a6400 QEMU build tree")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--trace", action="store_true", help="compile and enable the read-only TCG v7 EC probes")
    mode.add_argument("--trace-grid", action="store_true",
                      help="record the full EC trace and a second observer for grid scaling (E6400003)")
    mode.add_argument("--trace-startup", action="store_true",
                      help="record 52 startup pauses at frames 90 to 115 without pressing Movie")
    args = cli.parse_args(argv)
    if os.name != "posix":
        cli.error("Use a macOS or Linux QEMU build, including WSL2")

    def expired(*_):
        raise TimeoutError("EC capture exceeded the 540-second limit")

    prev = signal.signal(signal.SIGALRM, expired)
    signal.alarm(540)
    try:
        capture(args.updater.resolve(), args.output.resolve(), args.qemu_dir.resolve(),
                args.data_dir.resolve() if args.data_dir else None, args.trace or args.trace_grid or args.trace_startup,
                grid=args.trace_grid, startup=args.trace_startup)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Capture failed: {error}", file=sys.stderr)
        return 1
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, prev)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
