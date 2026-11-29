"""Read-only start-of-session checks for ILCE-6700 (sony-a6700) QEMU and Ghidra work.

  python -m tools.research.a6700_preflight

Prints a PASS/WARN/FAIL table and exits 1 if any check FAILs.  Nothing is started, stopped
or modified: running QEMU processes are only listed (never killed), ports are tested with a
local bind (never a connect, because opening a QEMU gdbstub connection pauses that guest),
and the Ghidra MCP check is a plain socket connect without the MCP protocol.

Probes that need a gdbstub import :func:`free_gdb_port` instead of hardcoding ``-s``:

    from tools.research.a6700_preflight import free_gdb_port, gdb_args
    port = free_gdb_port()
    cmd += gdb_args(port) + ["-S"]
"""
from __future__ import annotations

import errno
import getpass
import importlib.util
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from project_paths import PROJECT_ROOT
from tools.research import a6700_run as run

GDB_PORTS = range(1234, 1241)
GHIDRA_TCP_PORT = 8089
GIB = 1024 ** 3
DISK_WARN, DISK_FAIL = 20 * GIB, 4 * GIB
MEM_WARN = 6 * GIB  # one QEMU (-m 4G) plus headroom; the Ghidra server alone is -Xmx4g
ANALYSIS = run.BOOT / "analysis"
HANDOFF = (PROJECT_ROOT / "artifacts" / "a6700-boot" / "notes"
           / "a6700-live-partition-recapture-handoff.md")
STATUS_ORDER = ("PASS", "WARN", "FAIL")


@dataclass
class Check:
    name: str
    status: str
    detail: str


# ---- pure helpers (unit-tested) ------------------------------------------------------------

def free_gdb_port(ports: Iterable[int] = GDB_PORTS,
                  is_free: Callable[[int], bool] | None = None) -> int:
    """First port in ``ports`` that nothing listens on; RuntimeError if none.

    There is a window between this check and QEMU's own bind; a probe must still treat
    QEMU's "Address already in use" as a failed start, not retry on the same port.
    """
    test = is_free or port_is_free
    for port in ports:
        if test(port):
            return port
    raise RuntimeError(f"no free gdb port in {list(ports)}; list QEMU owners with a6700_preflight")


def gdb_args(port: int) -> list[str]:
    """QEMU gdbstub arguments bound to loopback only (replaces ``-s``)."""
    return ["-gdb", f"tcp:127.0.0.1:{port}"]


def parse_qemu_ps(text: str) -> list[dict]:
    """Parse ``ps -axo pid=,etime=,command=`` output into qemu-system-aarch64 entries."""
    procs = []
    for line in text.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or "qemu-system-aarch64" not in parts[2].split(None, 1)[0]:
            continue
        pid, etime, command = parts
        argv = command.split()
        drive = next((m.group(1) for a in argv
                      if (m := re.search(r"(?:^|,)file=([^,]+\.qcow2)(?:,|$)", a))), None)
        gdb = None
        if "-s" in argv:
            gdb = 1234
        for i, a in enumerate(argv[:-1]):
            if a == "-gdb" and (m := re.search(r":(\d+)$", argv[i + 1])):
                gdb = int(m.group(1))
        sockets = [m.group(1) for a in argv if (m := re.search(r"(?:unix:|path=)([^,]+)", a))]
        procs.append({"pid": int(pid), "etime": etime, "drive": drive,
                      "rundir": Path(drive).parent.as_posix() if drive else None,
                      "gdb_port": gdb, "sockets": sockets, "waits_for_gdb": "-S" in argv})
    return procs


def parse_vm_stat(text: str) -> int | None:
    """Reclaimable bytes (free + inactive + speculative) from macOS ``vm_stat``."""
    m = re.search(r"page size of (\d+) bytes", text)
    if not m:
        return None
    pages = 0
    for key in ("Pages free", "Pages inactive", "Pages speculative"):
        if km := re.search(rf"^{key}:\s+(\d+)\.", text, re.M):
            pages += int(km.group(1))
    return pages * int(m.group(1))


def parse_meminfo(text: str) -> int | None:
    """``MemAvailable`` bytes from Linux ``/proc/meminfo``."""
    m = re.search(r"^MemAvailable:\s+(\d+) kB", text, re.M)
    return int(m.group(1)) * 1024 if m else None


def format_table(checks: list[Check]) -> str:
    """Fixed-width table; multi-line details are indented under their row."""
    width = max([len(c.name) for c in checks] + [5])
    out = [f"{'check':<{width}}  status  detail", f"{'-' * width}  ------  {'-' * 40}"]
    for c in checks:
        first, *rest = c.detail.splitlines() or [""]
        out.append(f"{c.name:<{width}}  {c.status:<6}  {first}")
        out += [f"{'':<{width}}  {'':<6}  {r}" for r in rest]
    return "\n".join(out)


def overall(checks: list[Check]) -> str:
    return max((c.status for c in checks), key=STATUS_ORDER.index, default="PASS")


def human(n: int) -> str:
    return f"{n / GIB:.1f} GiB" if n >= GIB else f"{n / 1024 ** 2:.0f} MiB"


def rel(path: str | Path, root: Path = PROJECT_ROOT) -> str:
    """Path relative to the repository root when inside it, else unchanged."""
    try:
        return Path(path).relative_to(root).as_posix()
    except ValueError:
        return str(path)


# ---- live, read-only probes ------------------------------------------------------------------

def port_is_free(port: int) -> bool:
    """True if loopback, IPv4 wildcard and IPv6 wildcard binds all succeed (no SO_REUSEADDR)."""
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET, "0.0.0.0"),
                         (socket.AF_INET6, "::")):
        try:
            s = socket.socket(family, socket.SOCK_STREAM)
        except OSError:
            continue  # family unavailable on this host
        try:
            s.bind((host, port))
        except OSError as e:
            if e.errno in (errno.EADDRINUSE, errno.EACCES):
                return False
        finally:
            s.close()
    return True


def check_file(name: str, path: Path, fail: bool = True) -> Check:
    if path.is_file():
        return Check(name, "PASS", f"{rel(path)} ({path.stat().st_size:,} bytes)")
    return Check(name, "FAIL" if fail else "WARN", f"missing: {rel(path)}")


def check_inputs() -> list[Check]:
    emmc_src = "A6700_EMMC" if "A6700_EMMC" in os.environ else "default"
    bk_src = "A6700_BACKUP" if "A6700_BACKUP" in os.environ else "default"
    checks = [check_file("qemu binary", run.QBIN),
              check_file(f"eMMC base ({emmc_src})", run.EMMC_BASE),
              check_file(f"Backup.bin ({bk_src})", run.BACKUP)]
    checks += [check_file(f"input {p.name}", p) for p in
               (run.KERNEL, run.DTB, run.INITRD, run.AVCAM, run.KEMCO)]
    if shutil.which("qemu-img") is None:
        checks.append(Check("qemu-img", "FAIL", "not on PATH (a6700_run creates overlays with it)"))
    return checks


def check_qemu_processes() -> list[Check]:
    try:
        text = subprocess.run(["ps", "-axo", "pid=,etime=,command="], capture_output=True,
                              text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        return [Check("running QEMU", "WARN", f"ps failed: {e}")]
    procs = parse_qemu_ps(text)
    if not procs:
        return [Check("running QEMU", "PASS", "none")]
    lines = []
    for p in procs:
        gdb = f" gdb={p['gdb_port']}{' (-S)' if p['waits_for_gdb'] else ''}" if p["gdb_port"] else ""
        lines.append(f"pid {p['pid']} up {p['etime']}{gdb} run={rel(p['rundir']) if p['rundir'] else '?'}")
        for s in p["sockets"]:
            lines.append(f"  socket {rel(s)} ({'present' if Path(s).exists() else 'absent'})")
    lines.append("report only: kill a QEMU only if your own session started it")
    return [Check(f"running QEMU ({len(procs)})", "WARN", "\n".join(lines))]


def check_ports() -> list[Check]:
    busy = [p for p in GDB_PORTS if not port_is_free(p)]
    free = [p for p in GDB_PORTS if p not in busy]
    detail = f"busy: {busy or 'none'}; free: {free or 'none'}"
    if not free:
        return [Check("gdb ports 1234-1240", "FAIL", detail)]
    return [Check("gdb ports 1234-1240", "WARN" if busy else "PASS",
                  detail + f"; free_gdb_port() -> {free[0]}")]


def check_ghidra() -> list[Check]:
    sock_dir = Path(os.environ.get("TMPDIR", tempfile.gettempdir())) / f"ghidra-mcp-{getpass.getuser()}"
    lines, reachable = [], False
    for sock in sorted(sock_dir.glob("*.sock")):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(1.0)
        try:
            s.connect(str(sock))
            lines.append(f"{sock} connects")
            reachable = True
        except OSError as e:
            lines.append(f"{sock} stale ({e.strerror or e})")
        finally:
            s.close()
    try:
        socket.create_connection(("127.0.0.1", GHIDRA_TCP_PORT), timeout=1.0).close()
        lines.append(f"tcp 127.0.0.1:{GHIDRA_TCP_PORT} connects")
        reachable = True
    except OSError:
        lines.append(f"tcp 127.0.0.1:{GHIDRA_TCP_PORT} not listening")
    if not reachable:
        lines.append("start: artifacts/tools/ghidra-mcp/run-headless.sh (see docs/A6700_SESSION_SETUP.md)")
    return [Check("Ghidra MCP", "PASS" if reachable else "WARN", "\n".join(lines))]


def check_resources() -> list[Check]:
    free = shutil.disk_usage(PROJECT_ROOT).free
    disk = Check("disk free (repo volume)", "PASS", human(free))
    if free < DISK_FAIL:
        disk.status = "FAIL"
    elif free < DISK_WARN:
        disk.status = "WARN"
    avail = None
    try:
        if sys.platform == "darwin":
            avail = parse_vm_stat(subprocess.run(["vm_stat"], capture_output=True, text=True).stdout)
        elif Path("/proc/meminfo").exists():
            avail = parse_meminfo(Path("/proc/meminfo").read_text())
    except OSError:
        pass
    if avail is None:
        mem = Check("memory available", "WARN", "unknown")
    else:
        mem = Check("memory available", "PASS" if avail >= MEM_WARN else "WARN",
                    f"{human(avail)} (QEMU uses -m 4G each)")
    return [disk, mem]


def check_python() -> list[Check]:
    venvs = [p for p in (PROJECT_ROOT / ".venv" / "bin" / "python", PROJECT_ROOT / "venv" / "bin" / "python")
             if p.exists()]
    exe = Check("python", "PASS" if venvs else "WARN",
                f"{sys.executable} ({sys.version.split()[0]})"
                + ("" if venvs else "; no repo .venv/venv on this host"))
    checks = [exe]
    for mod, label, required in (("capstone", "capstone", True), ("usb", "pyusb (optional)", False)):
        found = importlib.util.find_spec(mod) is not None
        status = "PASS" if found or not required else "WARN"
        checks.append(Check(f"module {label}", status, "importable" if found else "not installed"))
    return checks


def check_reports() -> list[Check]:
    reports = sorted(ANALYSIS.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not reports:
        return [Check("analysis reports", "WARN", f"none under {rel(ANALYSIS)} (git-ignored; not cloned)")]
    newest = "\n".join(p.name for p in reports[:5])
    return [Check(f"analysis reports ({len(reports)})", "PASS", f"newest under {rel(ANALYSIS)}:\n{newest}"),
            check_file("handoff doc", HANDOFF, fail=False)]


def collect() -> list[Check]:
    return (check_inputs() + check_qemu_processes() + check_ports() + check_ghidra()
            + check_resources() + check_python() + check_reports())


def main(argv=None) -> int:
    checks = collect()
    print(format_table(checks))
    result = overall(checks)
    print(f"\noverall: {result}")
    return 1 if result == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
