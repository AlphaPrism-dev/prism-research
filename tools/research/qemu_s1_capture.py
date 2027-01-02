"""E1300020. Collect the ILCE-6400 S1 sequence on a fresh packaged QEMU boot.

Python is QMP orchestration glue for the existing WBI and TCG helpers.
The separate native reader checks the observations after QEMU exits.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from struct import unpack

from project_paths import PROJECT_ROOT, emulator_dir
from tools.research import qemu_runtime as runtime
from tools.research import qemu_tcg_trace as tcg
from tools.research import qemu_wbi_media_flows as wbi
from tools.research.inventory import digest
from tools.research.wbi_logging_trace import (
    STATE_PHYSICAL,
    PackageMemory,
    cached_physical,
)

PROFILE = PROJECT_ROOT / "tools/native/ilce6400-s1/probes.tsv"
PROFILE_SHA = "b38cfc70c6048c624d7ec76847b0357ac63581a7833526594efcc8feee9279a1"
RESPONSE_SHA = "f75083199869340bf31c5adfea436434771a74a311350d60719dc951e02c3560"
PROFILES = {
    "contact": PROFILE_SHA,
    "plain": PROFILE_SHA,
    "response": RESPONSE_SHA,
    "compare": "c827977326c0baae962ca6b92650fc0b008f93934ddd5e2fcbf845667d33b404",
    "records": "66bbf4be987f373fdfed1a6df4993bb3c97be7a647d9930133d99806e6052c01",
}
MANIFEST = "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148"
LOGGER = "a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44"
PRESET = "241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154"
CARD = "8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2"
SOURCES = {
    "run.sh": "75bcac5470dc3344acb7b133bb75f3f25e7d74476bb2aea53bb023f0d2fc0446",
    "tools/rear_panel.py": "a78ae667bde200636d9ab270bf02ebb173aa1d01c59f84f19789acae4dab959c",
    "tools/tcg_trace.c": "3798d07451d23dd295f162db94b97f211373290871a92cfaadb2e79543f2cc51",
}
ROUTE = ["0", "4", "p1", "6", "w2", "5", "p4", "4", "w6", "e5", "p1", "6", "w5", "e5", "p7", "w6", "4"]
# Read the sequencer, request flags, frame and five menu words while paused.
SLICES = ((0x43305D0, 124), (0x448F9F6, 3), (0x4350F04, 0x2700), (0x4407CEC, 4), (0x4407CFC, 16))
MODEL = [
    "SUBMICRO_LENS_POWER",
    "EMOUNT_LENS",
    "SD_UHS_U3",
    "STILL_CAPTURE",
    "LIVEVIEW_SOURCE",
    "ZMA1_STARTUP",
    "ZMA1_JPEG_FILL",
    "ZMA1_JPEG_DECODE",
    "MOVIE_CODEC_HLE",
    "REAR_CONTROLS",
    "SHUTTER_EDGE_IRQ",
    "EVSEL_LATE_US",
    "CAMPIG_ENABLE_READBACK",
    "SGC1_EVENT_A",
    "WORK_DMA",
    "DDRB_CONTROL",
    "DFS_CONTROL",
    "PERIPHERALS",
    "CLKRST_MODEL",
    "NFC_RFDET_IDLE",
    "HDMI_PLUGGED",
    "AUDIO_IO",
    "P2S_CH1",
    "PL330_DMA",
]


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify(path, expected):
    require(
        path.is_file() and digest(path) == expected, f"Wrong or missing input {path}, expected SHA-256 {expected}"
    )


def boot_inputs(data: Path):
    require(
        (data / "manifest.json").is_file(),
        f"Missing {data}/manifest.json. Run "
        f'LC_ALL=C.UTF-8 python -m tools.research.qemu_packaged_inputs "$UPDATER" "{data}"',
    )
    verify(data / "manifest.json", MANIFEST)
    require(not (data / "boot-manifest.json").exists(), "Expected the packaged inputs only")
    for record in json.loads((data / "manifest.json").read_bytes())["outputs"]:
        verify(data / record["path"], record["sha256"])


def observer(out: Path, mode: str = "contact"):
    raw = PROFILE.read_text(encoding="ascii")
    require(sha256(raw.encode()).hexdigest() == PROFILE_SHA, "Unexpected S1 probe profile")
    require(mode in ("contact", "response", "records", "compare"), "Unknown probe profile")
    if mode != "contact":
        # Keep IRQ and sequencer/frame sites, replace only the 17 transport probes.
        raw = (
            raw[: raw.index("pin\t")]
            + PROFILE.with_name(mode + ".tsv").read_text(encoding="ascii")
            + raw[raw.index("request\t") :]
        )
        require(sha256(raw.encode()).hexdigest() == PROFILES[mode], f"Unexpected {mode} profile")
    probes, reads = [], []
    for line in raw.splitlines():
        name, va, *specs = line.split()
        probes.append(f"{name}:{va}")
        reads.extend(f"{name}:{s}" for s in specs)
    return tcg.format_plugin_arg(
        out / "trace.so", out_jsonl=out / "tcg.jsonl", probes=probes, derefs=reads, ring=0, max_events=190000
    )


def ensure_ready(tree: Path, data: Path, updater: Path, out: Path, traced: bool):
    for path in (tree, data, out):
        require(re.fullmatch(r"[/A-Za-z0-9._+-]+", str(path)), f"Unsafe QEMU option path {path}")
    require(not out.exists(), f"Use a new private capture directory. Already exists at {out}")
    emulator = emulator_dir("qemu-a6400")
    for name, pin in SOURCES.items():
        verify(emulator / name, pin)
    # This revision's two Python helpers use the local pre-split copy.
    for name in ("tools/rear_panel.py", "tools/tcg_trace.c"):
        verify(PROJECT_ROOT / "emulators/qemu-a6400" / name, SOURCES[name])
    for binary in ("qemu-system-arm", "qemu-img", "qemu-io"):
        require(
            (tree / "build" / binary).is_file(),
            f'Missing {tree}/build/{binary}. Run ninja -C "{tree}/build" qemu-system-arm qemu-img qemu-io',
        )
    version = runtime.qemu_version(runtime.qemu_binary(tree))
    require(version and "version 11.1.3" in version, "Expected the plugin-enabled QEMU 11.1.3 build")
    boot_inputs(data)
    image = updater / "0700_part_image/dev/nflasha5"
    require(
        image.is_file(),
        f"Missing {image}. Run python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe",
    )
    verify(image, "19a702b030306a32f4287131da314e5c89d66163997f0f9a23b0967981b0001b")
    memory = PackageMemory(image.read_bytes())
    pointer, size, name = unpack("<3I", memory.read(STATE_PHYSICAL, 12))
    require(
        size == 3772 and memory.read(cached_physical(name), 20) == b"/setting/ulogio.bin\0",
        "Wrong WBI logging tuple",
    )
    log = memory.read(cached_physical(pointer), size)
    require(sha256(log).hexdigest() == LOGGER, "Unexpected WBI logging bytes")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    (out / "ulogio.bin").write_bytes(log)
    plugin = digest(tcg.build_plugin(out / "trace.so", tree)) if traced else None
    wbi.create_sdhc_fat32_image(out / "sd.img", size_gib=4)
    verify(out / "sd.img", CARD)
    return {
        "magic": "A6S1Q001",
        "manifest": MANIFEST,
        "sources": SOURCES,
        "profile": PROFILE_SHA,
        "qemu": digest(runtime.qemu_binary(tree)),
        "version": version,
        "plugin": plugin,
    }


def environment(tree: Path, data: Path, out: Path, sock: Path, mode: str):
    require(re.fullmatch(r"[/A-Za-z0-9._+-]+", sock.as_posix()), "Use a simple temporary socket path")
    full = wbi.build_wbi_env(
        run_dir=out / "qemu-run",
        sd_image=out / "sd.img",
        sd_sha256=CARD,
        qmp_sock=sock.as_posix(),
        ser_sock=sock.as_posix(),
        ulogio=out / "ulogio.bin",
        qemu_dir=tree,
        data_dir=data,
        idt_cam=data / "idt_cam.bin",
    )
    # Keep only explicit F01 values. No inherited overrides, guest networking or interactive console.
    keys = (
        "RUN_DIR TIMEOUT ULOGIO A6400_QEMU_DIR A6400_PACKAGED_DATA_DIR SUBMICRO_FRAMES SUBMICRO_FRAMES_SHA "
        "IDT_CAM SD_IMAGE SD_SHA256 QEMU_EXTRA"
    )
    env = {k: full[k] for k in keys.split() + MODEL}
    env.update(
        PATH=os.environ["PATH"],
        HOME=str(Path.home()),
        LC_ALL="C",
        PYTHONDONTWRITEBYTECODE="1",
        ALPHAPRISM_EMULATORS=str(emulator_dir("qemu-a6400").parents[1]),
        SERIAL=f"file:{out}/serial.log",
    )
    env["QEMU_EXTRA"] += " -net none -global cxd90045-campig.iif1-model=on"
    if mode != "plain":
        env["QEMU_EXTRA"] += " -plugin " + observer(out, mode)
    return env


@contextmanager
def session(env, out, sock):
    with (out / "console.log").open("xb") as log:
        proc = subprocess.Popen(
            ["bash", str(runtime.require_qemu_run_script())],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            qmp = wbi._load_rear_panel().Qmp(sock, proc)
            try:
                qmp.socket.settimeout(30)
                yield qmp.command
                qmp.command("quit")
                require(proc.wait(timeout=15) == 0, "QEMU failed to exit cleanly")
            finally:
                qmp.close()
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


def stimulate(cmd, token, press):
    events = []
    for key in token[:-1]:
        phases = [(True, 0.42), (False, 1.10)] if key == "e" else [(key == "p", 0.42)]
        for down, wait in phases:
            if press or key == "e":
                code = "e" if key == "e" else "s"
                cmd(
                    "input-send-event",
                    events=[{"type": "key", "data": {"key": {"type": "qcode", "data": code}, "down": down}}],
                )
                events.append(code + ("+" if down else "-"))
            time.sleep(wait)
    time.sleep(int(token[-1]))
    return events


def sample(cmd, out, index, traced, code):
    def offset():
        return (out / "tcg.jsonl").stat().st_size if traced else 0

    def read(address, size):
        dest = out / f"{index:02}-{address:x}.bin"
        cmd("pmemsave", val=address, size=size, filename=str(dest))
        require(dest.stat().st_size == size, f"Short QMP read at {address:#x}")
        return dest.read_bytes()

    cmd("stop")
    try:
        require(cmd("query-status")["running"] is False, "QMP did not pause")
        end = offset()
        if index in (0, len(ROUTE) - 1):
            require(read(0x35C7000, len(code)) == code, "Guest executable differs from the updater")
        ram = b"".join(read(*span) for span in SLICES)
        if index == 0:
            require(unpack("<3I", ram[60:72]) == (0x63E80F18, 43, 42), "Did not reach preview step 42")
        ppm = out / f"{index:02}.ppm"
        cmd("screendump", filename=str(ppm), device="vph", head=0)
        require(wbi.count_nonblack_pixels(ppm) >= 1000, "Blank display")
        require(cmd("query-status")["running"] is False and end == offset(), "Unstable paused trace cut")
        return {"offset": end, "ram": sha256(ram).hexdigest(), "ppm": digest(ppm)}
    finally:
        cmd("cont")


def capture(tree, data, updater, out, role, mode):
    traced = mode != "plain"
    meta = ensure_ready(tree, data, updater, out, traced)
    code = (data / "av-cam.bin").read_bytes()[4096:0x810000]
    samples = []
    with runtime.socket_tempdir("s1") as folder:
        sock = folder / "qmp"
        env = environment(tree, data, out, sock, mode)
        with session(env, out, sock) as cmd:
            verify(out / "qemu-run/Backup.bin", PRESET)
            verify(out / "qemu-run/av-cam.bin", digest(data / "av-cam.bin"))
            time.sleep(41)
            for i, token in enumerate(ROUTE):
                events = stimulate(cmd, token, role == "press")
                samples.append(dict(token=token, keys=events, **sample(cmd, out, i, traced, code)))
                print(i, token, events, samples[-1]["offset"], flush=True)
    boot_inputs(data)
    verify(out / "sd.img", CARD)
    verify(out / "ulogio.bin", LOGGER)
    verify(out / "qemu-run/Backup.bin", PRESET)
    verify(runtime.qemu_binary(tree), meta["qemu"])
    trace = digest(out / "tcg.jsonl") if traced else None
    meta.update(
        profile=PROFILES[mode],
        role=role,
        model={k: env[k] for k in MODEL},
        samples=samples,
        trace=trace,
        exit=0,
    )
    with (out / "capture.json").open("x", encoding="ascii", newline="\n") as f:
        print(json.dumps(meta, indent=2, sort_keys=True), file=f)
    print("Capture SHA-256", digest(out / "capture.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tree", "data", "updater", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--role", choices=("press", "idle"), required=True)
    mode = parser.add_mutually_exclusive_group()
    parser.set_defaults(profile="contact")
    mode.add_argument(
        "--compare",
        dest="profile",
        action="store_const",
        const="compare",
        help="trace the gated HS and ZAF comparison",
    )
    mode.add_argument(
        "--records",
        dest="profile",
        action="store_const",
        const="records",
        help="trace the two EC record banks and lane selection",
    )
    mode.add_argument(
        "--response",
        dest="profile",
        action="store_const",
        const="response",
        help="trace the EC response predicate and HS load",
    )
    mode.add_argument(
        "--plain",
        dest="profile",
        action="store_const",
        const="plain",
        help="collect paused control samples without TCG probes",
    )
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("Use a POSIX host with QEMU and AF_UNIX sockets")

    def expired(*_):
        raise TimeoutError("S1 capture exceeded 540 seconds")

    signal.signal(signal.SIGALRM, expired)
    signal.alarm(540)
    try:
        capture(
            args.tree.resolve(),
            args.data.resolve(),
            args.updater.resolve(),
            args.out.resolve(),
            args.role,
            args.profile,
        )
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    main()
