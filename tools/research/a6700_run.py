"""Single runner for the ILCE-6700 QEMU machine (sony-a6700).

Observer-free by construction: fresh qcow2 overlay on the raw eMMC image, no
gdbstub, no monitor (an HMP unix socket exists only for --snapshot-at /
--load-snapshot).  Command shape: artifacts/a6700-boot/analysis/hwtimer-irq-model.md
section 4.  Hard wall timeout; only this runner's own process group is killed.

  python -m tools.research.a6700_run <rundir> [--machine-opts gpe-execute=on,hwtimer-irq=on]
      [--timeout 200] [--unimp] [--snapshot-at SECONDS | --load-snapshot TAG] [--keep-big-logs]

--snapshot-at saves HMP `savevm t<SECONDS>` into the run's qcow2 once the UART shows
the guest clock past SECONDS (skips the ~13 s boot later).  --load-snapshot TAG
resumes from that snapshot: <rundir> must already hold the emmc.qcow2 written by
the --snapshot-at run, and the same --machine-opts must be given.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

from project_paths import PROJECT_ROOT

BOOT = PROJECT_ROOT / "artifacts" / "a6700-boot"
QBIN = Path(os.environ.get(
    "QBIN", os.path.expanduser("~/qemu-a6700-build/qemu-10.0.0/build/qemu-system-aarch64")))
EMMC_BASE = Path(os.environ.get(
    "A6700_EMMC", str(BOOT / "emmc-full.img")))
KERNEL = BOOT / "vmlinux.bin"
DTB = BOOT / "cxd90057.dtb"
INITRD = BOOT / "initrd.img"
BACKUP = Path(os.environ.get(
    "A6700_BACKUP", str(BOOT / "run" / "fat" / "Backup.bin")))
AVCAM = BOOT / "av-cam.bin"
KEMCO = BOOT / "kemco.txt"
DEFAULT_OPTS = "gpe-execute=on,hwtimer-irq=on"
BIG_LOG_BYTES = 50 * 1024 * 1024
UART_TS = re.compile(r"^\[\s*(\d+\.\d+)\]")
DEV_PREFIX = re.compile(r"\b(a6700-[A-Za-z0-9_]+):")
GIC_PATTERNS = ("intid54", "dist write off=104 val=40")


def make_overlay_cmd(base: Path, overlay: Path) -> list[str]:
    return ["qemu-img", "create", "-q", "-f", "qcow2", "-b", str(base), "-F", "raw", str(overlay)]


def build_qemu_cmd(rundir: Path, drive: Path, opts: str, unimp: bool, hmp: bool,
                   load_tag: str | None = None) -> list[str]:
    if Path(drive).resolve() == EMMC_BASE.resolve() or Path(drive).suffix != ".qcow2":
        raise ValueError(f"refusing to boot the raw base image or a non-overlay drive: {drive}")
    cmd = [str(QBIN), "-M", f"sony-a6700,{opts}", "-smp", "4", "-m", "4G", "-display", "none",
           "-no-reboot", "-serial", f"file:{rundir}/uart0.log",
           "-monitor", f"unix:{rundir}/hmp.sock,server,nowait" if hmp else "none",
           "-kernel", str(KERNEL), "-dtb", str(DTB),
           "-device", f"loader,file={rundir}/kemco.emu.txt,addr=0x400001000,force-raw=on",
           "-device", f"loader,file={INITRD},addr=0x408000000,force-raw=on",
           "-drive", f"if=sd,format=qcow2,file={drive}",
           "-device", f"loader,file={BACKUP},addr=0x404000000,force-raw=on",
           "-device", f"loader,file={AVCAM},addr=0x401000000,force-raw=on"]
    # icount forces single-threaded TCG ("No MTTCG when icount is enabled").
    # A6700_MTTCG=1 is an opt-in speed experiment without the deterministic clock.
    if os.environ.get("A6700_MTTCG") == "1":
        cmd += ["-accel", "tcg,thread=multi"]
    else:
        cmd += ["-icount", "shift=1,sleep=off"]
    if unimp:
        cmd += ["-d", "unimp,guest_errors", "-D", f"{rundir}/unimp.log"]
    if load_tag:
        cmd += ["-loadvm", load_tag]
    return cmd


def last_uart(path: Path) -> tuple[str | None, float | None]:
    """Last non-empty UART line and its guest timestamp (None if untimestamped)."""
    if not path.exists():
        return None, None
    last = None
    for line in path.read_text(errors="replace").splitlines():
        if line.strip():
            last = line
    m = UART_TS.match(last) if last else None
    return last, float(m.group(1)) if m else None


def uart_guest_time(path: Path) -> float | None:
    """Newest timestamp in the last 64 KiB of the UART log."""
    if not path.exists():
        return None
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 65536))
        tail = f.read().decode(errors="replace")
    stamps = [float(m.group(1)) for line in tail.splitlines() if (m := UART_TS.match(line))]
    return stamps[-1] if stamps else None


def count_logs(files: list[Path]) -> dict:
    prefixes: Counter = Counter()
    gic = {p: 0 for p in GIC_PATTERNS}
    for f in files:
        if not f.exists():
            continue
        with open(f, errors="replace") as fh:
            for line in fh:
                prefixes.update(DEV_PREFIX.findall(line))
                for p in GIC_PATTERNS:
                    gic[p] += p in line
    return {"device_prefixes": dict(sorted(prefixes.items())), "gic": gic}


def delete_big_logs(rundir: Path, keep: bool) -> dict[str, int]:
    """Delete unimp.log and any *.log/*.out above 50 MB; return deleted name -> bytes."""
    deleted: dict[str, int] = {}
    if keep:
        return deleted
    for f in sorted(rundir.iterdir()):
        if f.is_file() and f.suffix in (".log", ".out") and (
                f.name == "unimp.log" or f.stat().st_size > BIG_LOG_BYTES):
            deleted[f.name] = f.stat().st_size
            f.unlink()
    return deleted


def write_summary(rundir: Path, info: dict, keep_big: bool) -> dict:
    uart_line, uart_ts = last_uart(rundir / "uart0.log")
    summary = dict(info, last_uart_line=uart_line, last_uart_guest_time=uart_ts,
                   **count_logs([rundir / "run.out", rundir / "unimp.log"]))
    summary["deleted_logs"] = delete_big_logs(rundir, keep_big)
    (rundir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    lines = [f"{k}: {v}" for k, v in summary.items() if not isinstance(v, (dict, list))]
    lines += [f"command: {' '.join(summary['command'])}"]
    lines += [f"{k}: {json.dumps(summary[k])}" for k in ("device_prefixes", "gic", "deleted_logs")]
    (rundir / "summary.txt").write_text("\n".join(lines) + "\n")
    return summary


def hmp_command(sock_path: Path, command: str, wait: float = 120.0) -> str:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(wait)
    s.connect(str(sock_path))
    s.recv(65536)  # banner
    s.sendall((command + "\n").encode())
    out = b""
    while not out.rstrip().endswith(b"(qemu)"):
        d = s.recv(65536)
        if not d:
            break
        out += d
    s.close()
    return out.decode(errors="replace")


def snapshot_watcher(rundir: Path, at: float, tag: str, proc: subprocess.Popen, result: dict) -> None:
    while proc.poll() is None:
        t = uart_guest_time(rundir / "uart0.log")
        if t is not None and t >= at and (rundir / "hmp.sock").exists():
            try:
                result["output"] = hmp_command(rundir / "hmp.sock", f"savevm {tag}")
                result["saved_at_guest_time"] = t
            except OSError as e:
                result["error"] = str(e)
            return
        time.sleep(0.5)


def run(args: argparse.Namespace) -> dict:
    rundir = Path(args.rundir).resolve()
    overlay = rundir / "emmc.qcow2"
    if args.load_snapshot:
        if not overlay.exists():
            raise SystemExit(f"--load-snapshot needs {overlay} from a --snapshot-at run")
    else:
        if overlay.exists():
            raise SystemExit(f"{overlay} exists; refusing to reuse a run directory")
        rundir.mkdir(parents=True, exist_ok=True)
        subprocess.run(make_overlay_cmd(EMMC_BASE, overlay), check=True)
    (rundir / "kemco.emu.txt").write_text(KEMCO.read_text().replace(
        "console=ttynull0", "console=ttyAMA0,460800 earlycon=pl011,0xf1000000"))
    for stale in ("uart0.log", "run.out", "unimp.log", "hmp.sock"):
        (rundir / stale).unlink(missing_ok=True)
    tag = f"t{int(args.snapshot_at)}" if args.snapshot_at is not None else None
    cmd = build_qemu_cmd(rundir, overlay, args.machine_opts, args.unimp,
                         hmp=tag is not None or bool(args.load_snapshot), load_tag=args.load_snapshot)
    qsha = hashlib.sha256(QBIN.read_bytes()).hexdigest()
    t0 = time.time()
    snap: dict = {}
    with open(rundir / "run.out", "w") as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        if tag:
            threading.Thread(target=snapshot_watcher, daemon=True,
                             args=(rundir, args.snapshot_at, tag, proc, snap)).start()
        try:
            status = f"exit {proc.wait(timeout=args.timeout)}"
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)  # own child's group only
            proc.wait()
            status = f"timeout after {args.timeout} s (killed)"
    info = {"qemu_binary": str(QBIN), "qemu_sha256": qsha, "command": cmd, "exit_status": status,
            "wall_seconds": round(time.time() - t0, 1)}
    if snap or tag:
        info["snapshot"] = dict(snap, tag=tag)
    return write_summary(rundir, info, args.keep_big_logs)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("rundir")
    ap.add_argument("--machine-opts", default=DEFAULT_OPTS)
    ap.add_argument("--timeout", type=float, default=200)
    ap.add_argument("--unimp", action="store_true", help="enable -d unimp,guest_errors log")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--snapshot-at", type=float, metavar="GUEST_SECONDS")
    g.add_argument("--load-snapshot", metavar="TAG")
    ap.add_argument("--keep-big-logs", action="store_true")
    s = run(ap.parse_args(argv))
    print(f"{s['exit_status']}; last UART t={s['last_uart_guest_time']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
