"""ILCE-6700 (CXD90057) Jiritsu RAM-chunk partition acquisition.

Opt-in live tool. It enters Senser service mode through the pinned Sony-PMCA-RE
protocol, uploads a tiny worker script and an AArch64 loader through the
Jiritsu SET_FILE_PATH/SET_FILE2 commands, and then reads allowlisted
``/dev/nflasha*`` partitions with ``busybox dd`` into a single reused chunk
file on the camera's ``/tmp_wbshd`` tmpfs, fetching each chunk with GET_FILE.

The default is a full coverage run: every non-zero partition in partinf.conf
except the repository-excluded ``nflasha23`` (PMBP, E0222). ``--partitions all``
is accepted explicitly; a subset can still be requested for a bounded run.

Boundaries enforced here (see docs/evidence for the supporting record):
  * Only the two files ``/tmp/jiritsu/run.sh`` and ``/tmp/jiritsu/libJit.so`` and
    the control files in the nonce RAM directory are ever written. On this
    body ``/tmp/jiritsu`` is the ``/dev/nflasha6`` (Jiritsu, vfat) mount, so those two
    files are written to ``nflasha6`` for the duration of the session; both are removed.
  * Partition reads are read-only ``dd`` calls bounded to 4096-byte multiples.
    ``nflasha23`` is excluded; no raw write, format, firmware or factory
    command is ever sent.
  * One session, no retries of uncertain transfers, cleanup on every exit.
  * ``--boot`` reads the two eMMC boot areas ``/dev/nflashaB0`` and ``/dev/nflashaB1``
    (not in partinf.conf; E6700009) with the same read-only ``dd`` chunk path, twice.
    No sysfs, ioctl or write-protect state is touched; the a6700 kernel has no
    ``mmc_block`` and therefore no ``force_ro`` attribute.
  * ``--exec`` runs extra commands only after ``validate_exec_command`` accepts them
    (read-only ``cat``/``ls``/``sha1sum`` of /proc, /sys and the boot nodes; fail closed).
  * ``--wifi-shell-launch`` additionally uploads the Wi-Fi
    diagnostic daemon into its own fresh ``/tmp_wbshd/a6700-wshd-<32 hex>`` directory, starts
    it, and removes the helper files as usual; the daemon's own boundaries are documented in
    ``tools/native_camera/a6700_wifi_shelld.c``. The client flags (``--wshd-*``) talk to the
    running daemon over TCP only and never touch USB.
  * ``--dry-run`` prints every camera-side command and contacts nothing.
Nothing here is imported by the emulator; it needs a camera, a libusb-1.0 route to
054C:0E76 and 054C:0336 (WinUSB on Windows; on macOS root and ``--macos-detach-msc``
because the kernel mass-storage driver owns 0E76), and ``--confirm-helper-upload``.
Python, not Rust: a small extension of this existing Python CLI that drives the
Python-only Sony-PMCA-RE Senser library.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess
import sys
import time
import uuid

CHUNK_BYTES = 512 * 1024
MIN_MEMFREE_KIB = 8 * 1024  # the repository's documented camera memory floor
RUN_SH = "/tmp/jiritsu/run.sh"
LOADER = "/tmp/jiritsu/libJit.so"
RAM_PARENT = "/tmp_wbshd"
EXCLUDED = frozenset({"nflasha23"})
# Partition sizes in bytes from the ILCE-6700 2.00 partinf.conf (512-byte sectors).
PARTITIONS = {
    "nflasha1": 0xBF80 * 512, "nflasha2": 0xA000 * 512, "nflasha4": 0x6000 * 512,
    "nflasha6": 0xC800 * 512, "nflasha10": 0x6000 * 512, "nflasha11": 0x96000 * 512,
    "nflasha12": 0x14000 * 512, "nflasha13": 0x2000 * 512, "nflasha18": 0xA000 * 512,
    "nflasha22": 0x20800 * 512,
    # Present in the update, but the update copies are incomplete for the GUI work:
    # nflasha15 has appFw.so only (no gui.so/libDpro_EVF.so/libMpApp.so/libVssApp.so/
    # subapp.so), and nflasha5 is a WBI2 RAM snapshot. Read them live for the full set.
    "nflasha3": 0x25800 * 512,
    "nflasha5": 0x96000 * 512,
    "nflasha8": 0x20000 * 512,
    "nflasha15": 0x165800 * 512,
    # Present in the update; read only to cross-check the channel against the update image.
    "nflasha7": 0x8000 * 512,
    # Reserved user-group partition, non-zero in partinf. Optional: skip if the live
    # kernel does not expose it rather than failing the whole coverage run.
    "nflasha30": 0xB000 * 512,
}


def _partition_number(name: str) -> int:
    return int(name.removeprefix("nflasha"))


# Every non-zero partition except the repository-excluded nflasha23 (PMBP, E0222).
ALL_PARTITIONS = tuple(sorted(PARTITIONS, key=_partition_number))
OPTIONAL_PARTITIONS = frozenset({"nflasha30"})
# One launch per power cycle: libJiritsu dlopens the uploaded loader and the library stays
# mapped, so a second upload in the same boot does not run the constructor again.
CROSSCHECK_CHUNKS = {}  # full nflasha7 in a coverage run; no silent truncation
# Default to a full coverage run so a missing update copy cannot be overlooked again.
DEFAULT_PARTITIONS = ("all",)

# eMMC boot areas, exposed by Sony's emmc.ko as their own block devices (E6700009). They are not
# in partinf.conf, so ``all`` never selects them; only explicit names or ``--boot`` do. Sizes and
# device numbers are the live 2026-11-29 values (E9324 info.txt: /proc/partitions 4096 KiB,
# /sys/class/block/<name>/size 8192 sectors, ``brw------- root 252,126/127``). A read makes the
# driver switch EXT_CSD[179] PARTITION_ACCESS (bits 2:0, volatile) with CMD6 set/clear-bits; the
# persistent boot-enable bits are not in the mask (emmc.ko 0xf618/0xd110, E6700009 section 3).
BOOT_PARTITIONS = {"nflashaB0": 8192 * 512, "nflashaB1": 8192 * 512}
BOOT_DEVICE_NUMBERS = {"nflashaB0": (252, 126), "nflashaB1": (252, 127)}
BOOT_PASSES = 2
READABLE = {**PARTITIONS, **BOOT_PARTITIONS}


def expand_partitions(names) -> list[str]:
    """Expand the ``all`` token and validate the requested partition names."""
    names = list(names)
    if "all" in names:
        if len(names) != 1:
            raise ValueError("'all' cannot be combined with explicit partition names")
        return list(ALL_PARTITIONS)
    for name in names:
        if name in EXCLUDED or name not in READABLE:
            raise ValueError(f"Partition not allowed: {name}")
    if len(set(names)) != len(names):
        raise ValueError("Partition named twice")
    return names


ZERO_SHA1 = hashlib.sha1(bytes(CHUNK_BYTES)).hexdigest()


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class JiritsuStatus(RuntimeError):
    def __init__(self, status: int):
        self.status = status
        super().__init__(f"Jiritsu status {status:#010x}")


def worker_script(ram_dir: str) -> bytes:
    if re.fullmatch(RAM_PARENT + r"/a6700-[0-9a-f]{32}", ram_dir) is None:
        raise ValueError("RAM directory must be a fresh nonce directory below /tmp_wbshd")
    return (
        "#!/bin/sh\n"
        f"R={ram_dir}\n"
        'exec >"$R.log" 2>&1\n'
        'busybox mkdir "$R" || exit 30\n'
        'printf "ready\\n" >"$R/ready.tmp" && busybox mv "$R/ready.tmp" "$R/ready" || exit 31\n'
        "while :; do\n"
        ' if [ -f "$R/stop" ]; then\n'
        f'  busybox rm -rf "$R" "$R.log"; busybox rm -f {LOADER} {RUN_SH}; exit 0\n'
        " fi\n"
        ' if [ -f "$R/input" ] && [ -f "$R/go" ]; then\n'
        '  busybox mv "$R/input" "$R/current" && busybox rm "$R/go" || exit 32\n'
        '  busybox rm -f "$R/output"\n'
        '  . "$R/current" >"$R/output.tmp" 2>&1\n'
        '  echo "__RC__:$?" >>"$R/output.tmp"\n'
        '  echo "__JOB__:$JOBID" >>"$R/output.tmp"\n'
        '  busybox mv "$R/output.tmp" "$R/output" && busybox rm "$R/current" || exit 33\n'
        " else\n"
        '  busybox sleep 0.1 || busybox sleep 1\n'
        " fi\n"
        "done\n"
    ).encode("ascii")


def chunk_job(partition: str, ram_dir: str, offset: int, count: int) -> bytes:
    size = PARTITIONS.get(partition, BOOT_PARTITIONS.get(partition))
    if size is None or partition in EXCLUDED:
        raise ValueError(f"Partition not allowed: {partition}")
    if offset < 0 or count <= 0 or offset % 4096 or count % 4096 or count > CHUNK_BYTES:
        raise ValueError("Chunk range must be a positive 4096-byte multiple up to 512 KiB")
    if offset + count > size:
        raise ValueError("Chunk exceeds the partition")
    return (
        f"busybox rm -f {ram_dir}/chunk; "
        f"busybox dd if=/dev/{partition} of={ram_dir}/chunk bs=4096 "
        f"skip={offset // 4096} count={count // 4096} 2>&1 && "
        f"busybox sha1sum {ram_dir}/chunk && printf END >>{ram_dir}/chunk\n"
    ).encode("ascii")


INFO_JOB = (
    b"busybox cat /proc/uptime /proc/meminfo /proc/partitions /proc/mounts; "
    b"for p in /sys/class/block/nflasha*; do n=${p##*/}; printf '%s %s\\n' $n "
    b"$(busybox cat $p/size); done; busybox ls -l /dev/nflasha*; busybox df\n"
)

# --state mode: a fixed list of read-only text queries. No partition, no /dev node and no
# process memory is read; nothing is written except the worker's own output file in the
# nonce RAM directory. The list is data, not user input: ``validate_state_command`` checks
# every entry and the per-pid template before a job is sent.
STATE_INTERRUPTS_GAP_S = 5.0
STATE_MAX_PIDS = 96
STATE_QUERIES = (
    ("uptime_start", "busybox cat /proc/uptime"),
    ("interrupts_1", "busybox cat /proc/interrupts"),
    # interrupts_2 is sent STATE_INTERRUPTS_GAP_S seconds after interrupts_1 (host wait).
    ("interrupts_2", "busybox cat /proc/interrupts"),
    ("version", "busybox cat /proc/version /proc/cmdline"),
    ("cpuinfo", "busybox cat /proc/cpuinfo /proc/stat /proc/loadavg"),
    ("modules", "busybox cat /proc/modules"),
    ("iomem", "busybox cat /proc/iomem"),
    ("devices", "busybox cat /proc/devices /proc/misc /proc/filesystems"),
    ("mounts", "busybox cat /proc/mounts /proc/partitions /proc/meminfo"),
    # dmesg without -c/-C reads the ring buffer non-destructively (syslog READ_ALL).
    ("dmesg", "busybox dmesg"),
    # One stat line per task: pid, (comm), state, ..., vsize (field 23; 0 for kernel threads).
    ("proc_stat", "for d in /proc/[0-9]*; do busybox cat $d/stat; done"),
    ("sys_class", "busybox ls /sys/class"),
    # The A6700 kernel has no gpiolib and no IIO (kallsyms: no gpiochip_add, gpiolib_sysfs_init or
    # iio_device_register); GPIO and key/ADC state are exposed by the Sony UDIF proc directory.
    ("udm_list", "busybox ls -l /proc/udm"),
    # gpio-sn.c gpio_read_proc: DIR/RDATA/IEN/PORT/WDATA of every port the driver probed, read
    # through the driver's own mapping (GPL source, ilce-6700-v200 drivers/char/gpio-sn.c).
    ("udm_gpio", "busybox cat /proc/udm/gpio"),
    # input.ko proc read in whatever print mode is current (module default 0 = "table").
    ("udm_input", "busybox cat /proc/udm/input"),
    ("sys_input", "busybox cat /proc/bus/input/devices"),
    ("sys_platform", "busybox ls /sys/bus/platform/devices"),
    ("debugfs_list", "busybox ls /sys/kernel/debug"),
)
STATE_PID_TEMPLATE = "busybox cat /proc/{pid}/cmdline /proc/{pid}/status /proc/{pid}/maps"
# One stat line per thread of the process: tid, (thread name), state, ..., processor (field 39).
STATE_PID_TASKS_TEMPLATE = "busybox cat /proc/{pid}/task/*/stat"
STATE_END_QUERY = ("uptime_end", "busybox cat /proc/uptime")
# --state-input-modes (separate opt-in): input.ko returns raw ADC values, GPIO key bits, the
# current key state and the sub-micro front keys only after its print mode is selected by a write
# to /proc/udm/input. The write handler (input.ko .text 0x1d8) only parses the word and stores a
# mode index (table 0, get 1, adc 2, front 3, gpio 4, vgrip 5); the read handler (0x33f8) then
# queries the key path. These are the only writes of the --state mode. Each command is matched
# exactly; "table" (the module default) is restored at the end even when a mode read fails.
INPUT_MODE_QUERIES = (
    ("input_adc", "echo adc >/proc/udm/input; busybox cat /proc/udm/input"),
    ("input_gpio", "echo gpio >/proc/udm/input; busybox cat /proc/udm/input"),
    ("input_get", "echo get >/proc/udm/input; busybox cat /proc/udm/input"),
    # front sends a synchronous message to the sub-micro (power switch, play, menu): last.
    ("input_front", "echo front >/proc/udm/input; busybox cat /proc/udm/input"),
)
INPUT_MODE_RESTORE = ("input_restore", "echo table >/proc/udm/input; busybox cat /proc/udm/input")
_STATE_APPLETS = ("busybox cat ", "busybox ls ", "busybox dmesg", "for d in /proc/[0-9]*; do busybox cat ")
_STATE_FORBIDDEN = (">", "|", "`", "$(", "&&", "||", "/dev/", "kmsg", "kcore", "pagemap",
                    "dmesg -", " dd", "rm ", "mv ", "cp ", "echo", "printf", "busybox mount", "umount", "insmod",
                    "rmmod", "modprobe", "kill", "reboot", "nflasha", "sysrq", "/setting", "/tmp")


def validate_state_command(command: str) -> str:
    """Refuse anything but a read-only ``cat``/``ls``/``dmesg`` of /proc or /sys text."""
    if not command.isascii() or "\n" in command or not command.startswith(_STATE_APPLETS):
        raise ValueError(f"State query outside the read-only applet list: {command!r}")
    loop = "for d in /proc/[0-9]*; do busybox cat $d/stat; done"
    if (";" in command or "&" in command) and command != loop:
        raise ValueError(f"State query chains commands: {command!r}")
    for token in _STATE_FORBIDDEN:
        if token in command:
            raise ValueError(f"State query contains {token!r}: {command!r}")
    if re.search(r"/(mem|kmem|environ)(\s|;|$)", command):
        raise ValueError(f"State query reads process memory or environment: {command!r}")
    for path in re.findall(r"(?:^|\s)(/\S+)", command):
        if not path.startswith(("/proc/", "/sys/")):
            raise ValueError(f"State query reads outside /proc and /sys: {path!r}")
    return command


def _check_pid(pid) -> int:
    if not isinstance(pid, int) or isinstance(pid, bool) or not 1 <= pid < 1 << 22:
        raise ValueError(f"Invalid pid {pid!r}")
    return pid


def state_pid_command(pid: int) -> str:
    return validate_state_command(STATE_PID_TEMPLATE.format(pid=_check_pid(pid)))


def state_pid_tasks_command(pid: int) -> str:
    return validate_state_command(STATE_PID_TASKS_TEMPLATE.format(pid=_check_pid(pid)))


# --boot: read-only checks before the first boot-area read and the closing uptime read.
# ``ls`` of the sysfs directory records which attributes exist (no ``force_ro``: no mmc_block).
BOOT_PRECHECK_JOB = (
    b"busybox ls -l /dev/nflashaB0 /dev/nflashaB1; "
    b"busybox ls /sys/class/block/nflashaB0 /sys/class/block/nflashaB1; "
    b"for n in nflashaB0 nflashaB1; do for a in dev size ro removable; do "
    b"printf '%s %s %s\\n' $n $a $(busybox cat /sys/class/block/$n/$a); done; done\n"
)
UPTIME_JOB = b"busybox cat /proc/uptime\n"

# --exec: extra read-only commands in the same helper session (one launch per power cycle, H27).
# Grammar, not a deny list: ``busybox <applet> [options] <paths>`` with no shell metacharacter,
# or the one fixed ``dd ... | sha1sum`` form for a bounded boot-area range. Everything else fails.
EXEC_MAX_COMMANDS = 32
EXEC_APPLET_OPTIONS = {
    "cat": frozenset(),
    "ls": frozenset({"-l", "-a", "-la", "-al", "-n", "-ln", "-d", "-ld"}),
    "sha1sum": frozenset(),
    "md5sum": frozenset(),
    "dmesg": frozenset(),  # no -c/-C/-n: reads the ring without clearing it
    "uname": frozenset({"-a", "-r", "-v", "-m"}),
    "id": frozenset(),
}
_EXEC_PLAIN = re.compile(r"[A-Za-z0-9_./:,+@=-]+(?: [A-Za-z0-9_./:,+@=-]+)*")
_EXEC_DD = re.compile(r"busybox dd if=/dev/(nflashaB[01]) bs=4096 skip=(\d{1,4}) count=(\d{1,3}) "
                      r"2>/dev/null \| busybox (sha1sum|md5sum)")
_EXEC_DEV_READS = frozenset({"/dev/nflashaB0", "/dev/nflashaB1"})
# /proc: an allowlist. Driver proc files (Sony /proc/udm, emmc.ko register dumps) can issue
# hardware commands on read, and /proc/<pid>/{root,cwd,fd} reach arbitrary nodes (/dev/mem).
_EXEC_PROC_ALLOWED = re.compile(
    r"^/proc/(version|cmdline|uptime|meminfo|partitions|mounts|modules|devices|misc|filesystems"
    r"|interrupts|softirqs|iomem|ioports|cpuinfo|stat|loadavg|diskstats|vmstat|zoneinfo|buddyinfo"
    r"|swaps|locks|kallsyms|consoles|execdomains|udm/gpio|udm/input|bus/input/devices)$"
    r"|^/proc/(\d+|self)(/task/\d+)?/(cmdline|comm|status|stat|statm|maps|limits|wchan|sched"
    r"|mountinfo|mounts)$"
    r"|^/proc/sys/[A-Za-z0-9_./-]+$")
# /sys: anything but debugfs, firmware, power, and bus resource/config/ROM/EEPROM nodes.
_EXEC_SYS_FORBIDDEN = re.compile(
    r"^/sys/kernel/debug(/|$)|^/sys/firmware(/|$)|^/sys/power(/|$)"
    r"|/(resource\d*(_wc)?|rom|config|eeprom|nvmem|mem)$")


def _exec_path_ok(path: str, *, allow_dev: bool) -> bool:
    if not path.startswith("/") or "//" in path or "/." in path or "nflasha23" in path:
        return False
    if allow_dev and path in _EXEC_DEV_READS:
        return True
    if path.startswith("/proc/"):
        return bool(_EXEC_PROC_ALLOWED.match(path))
    return path.startswith("/sys/") and not _EXEC_SYS_FORBIDDEN.search(path)


def validate_exec_command(command: str) -> str:
    """Accept only a read-only command from the fixed grammar above; raise otherwise."""
    if not isinstance(command, str) or not command.isascii() or "\n" in command:
        raise ValueError(f"Exec command is not one ASCII line: {command!r}")
    dd = _EXEC_DD.fullmatch(command)
    if dd:
        blocks = BOOT_PARTITIONS[dd.group(1)] // 4096
        skip, count = int(dd.group(2)), int(dd.group(3))
        if count < 1 or count > CHUNK_BYTES // 4096 or skip + count > blocks:
            raise ValueError(f"Exec dd range outside the boot area or above 512 KiB: {command!r}")
        return command
    if not _EXEC_PLAIN.fullmatch(command):
        raise ValueError(f"Exec command has a shell metacharacter or empty word: {command!r}")
    words = command.split(" ")
    if len(words) < 2 or words[0] != "busybox" or words[1] not in EXEC_APPLET_OPTIONS:
        raise ValueError(f"Exec command outside the busybox applet allowlist: {command!r}")
    applet, args = words[1], words[2:]
    options = [a for a in args if a.startswith("-")]
    paths = [a for a in args if not a.startswith("-")]
    if any(o not in EXEC_APPLET_OPTIONS[applet] for o in options):
        raise ValueError(f"Exec option not allowed for {applet}: {command!r}")
    if applet in ("dmesg", "uname", "id"):
        if paths:
            raise ValueError(f"Exec {applet} takes no operand: {command!r}")
        return command
    if not paths:
        raise ValueError(f"Exec {applet} needs an absolute path: {command!r}")
    for path in paths:
        if applet == "ls":
            ok = path.startswith("/") and "/." not in path and "//" not in path
        else:
            ok = _exec_path_ok(path, allow_dev=applet in ("sha1sum", "md5sum"))
        if not ok:
            raise ValueError(f"Exec path not allowed for {applet}: {path!r}")
    return command


# ---------------------------------------------------------------------------
# Wi-Fi diagnostic shell (plan PI-W).
#
# One launch per power cycle (H27): the Jiritsu helper uploads the daemon into its own
# fresh tmpfs directory /tmp_wbshd/a6700-wshd-<32 hex>, starts it, and removes the two
# helper files. The daemon binds only the IPv4 address of wlan0, authenticates with
# HMAC-SHA256 (the token never crosses the network), and exits after --idle seconds or at
# the --lifetime deadline (0 = no limit; the launcher default). The host client keeps the deny guard (section below).
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
WSHD_MAX_BYTES = 65536
WSHD_INSTALL_PART = 2048
WSHD_INSTALL_PART_MAX = 3900  # keeps every printf job below Channel's 16000-byte cap
WSHD_CONNECT_TIMEOUT_S = 5.0
WSHD_READ_TIMEOUT_S = 330.0
WSHD_INPUT_MODES = ("table", "get", "adc", "gpio", "front")
WSHD_TOKEN_RE = re.compile(r"[0-9a-f]{64}")
WSHD_DIR_RE = re.compile(re.escape(RAM_PARENT) + r"/a6700-wshd-[0-9a-f]{32}")
WSHD_GREET_RE = re.compile(r"A6700-WSHD (\S+) CHALLENGE ([0-9a-f]{64})")
WSHD_DAEMON_DEFAULT = REPO_ROOT / "artifacts/a6700-wifi-shell/build/a6700_wifi_shelld"


def default_wshd_daemon() -> Path:
    return WSHD_DAEMON_DEFAULT


def wshd_token(root: Path) -> str:
    """The shell HMAC token from ``<root>/.secrets/camera_a6700_shell.env`` (``TOKEN=<64 hex>``),
    created with mode 0600 when absent (``.secrets`` 0700). The caller must never print or log
    the result, and never put it into report.json, events or the dry-run output."""
    secret_dir = root / ".secrets"
    path = secret_dir / "camera_a6700_shell.env"
    if path.is_file():
        for line in path.read_text(encoding="ascii").splitlines():
            line = line.strip()
            if line.startswith("TOKEN="):
                token = line[len("TOKEN="):]
                if WSHD_TOKEN_RE.fullmatch(token) is None:
                    raise ValueError(f"{path}: TOKEN= is not 64 lowercase hex")
                return token
        raise ValueError(f"{path}: no TOKEN= line")
    token = secrets.token_hex(32)
    if not secret_dir.exists():
        secret_dir.mkdir(mode=0o700)
        os.chmod(secret_dir, 0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, f"TOKEN={token}\n".encode("ascii"))
    finally:
        os.close(fd)
    os.chmod(path, 0o600)
    return token


def wshd_dir() -> str:
    """A fresh daemon directory matching the daemon's own rule
    ``/tmp_wbshd/a6700-wshd-<32 lowercase hex>`` (wshd_dir_ok in the C policy unit)."""
    path = f"{RAM_PARENT}/a6700-wshd-{uuid.uuid4().hex}"
    if WSHD_DIR_RE.fullmatch(path) is None:
        raise AssertionError("wshd directory does not match the daemon rule")
    return path


def wshd_escape_octal(data: bytes) -> bytes:
    """Every byte as a 3-digit octal escape ``\\NNN`` for ``busybox printf``; nothing else may
    sit between the quotes of the generated job."""
    return b"".join(("\\%03o" % byte).encode("ascii") for byte in data)


def wshd_install_jobs(binary: bytes, token: str, wdir: str, part: int = WSHD_INSTALL_PART,
                      port: int = 4641, idle: int = 0, lifetime: int = 0) -> list[bytes]:
    """The camera-side jobs of the Wi-Fi shell launch, in order, each a worker job script
    (same shape as the other jobs passed to run_job). The token appears only in job 4."""
    if WSHD_DIR_RE.fullmatch(wdir) is None:
        raise ValueError("wshd directory must be /tmp_wbshd/a6700-wshd-<32 lowercase hex>")
    if WSHD_TOKEN_RE.fullmatch(token) is None:
        raise ValueError("token must be 64 lowercase hex")
    if not binary:
        raise ValueError("empty daemon binary")
    if not 1 <= part <= WSHD_INSTALL_PART_MAX:
        raise ValueError(f"part size must be 1..{WSHD_INSTALL_PART_MAX}")
    if idle != 0 and not 60 <= idle <= 86400:
        raise ValueError("idle must be 0 (unlimited) or 60..86400")
    if lifetime != 0 and not 300 <= lifetime <= 86400:
        raise ValueError("lifetime must be 0 (unlimited) or 300..86400")
    jobs = [
        # the camera's busybox has no df applet (live run 2026-12-13): read the mount line instead
        (f"busybox mkdir -m 700 {wdir} && busybox cat /proc/mounts && "
         "busybox cat /proc/meminfo\n").encode("ascii"),
    ]
    for offset in range(0, len(binary), part):
        chunk = binary[offset:offset + part]
        jobs.append(b"printf '" + wshd_escape_octal(chunk)
                    + f"' >> {wdir}/d.part\n".encode("ascii"))
    jobs.append((f"busybox mv {wdir}/d.part {wdir}/a6700_wifi_shelld && "
                 f"busybox chmod 700 {wdir}/a6700_wifi_shelld && "
                 f"busybox sha1sum {wdir}/a6700_wifi_shelld\n").encode("ascii"))
    # 64 lowercase hex, so the single-quote wrapping is safe.
    jobs.append((f"umask 077; printf '%s\\n' '{token}' > {wdir}/key\n").encode("ascii"))
    jobs.append((f"cd {wdir} && ./a6700_wifi_shelld --dir {wdir} --port {port} --idle {idle} "
                 f"--lifetime {lifetime}; busybox sleep 1; busybox cat {wdir}/status; "
                 f"busybox ls -la {wdir}\n").encode("ascii"))
    return jobs


def launch_wifi_shell(channel, ram_dir: str, out: Path, report: dict, args) -> None:
    """Upload the daemon into its own tmpfs directory, verify the camera SHA-1, write the key,
    start it and record the READY status. On any failure the caller's normal cleanup runs."""
    daemon = Path(getattr(args, "wifi_shell_daemon", None) or default_wshd_daemon())
    if not daemon.is_file():
        raise RuntimeError(f"Wi-Fi shell daemon not found: {daemon}; build it with "
                           "tools/native_camera/build_a6700_wifi_shelld.sh")
    binary = daemon.read_bytes()
    if binary[:4] != b"\x7fELF" or binary[18:20] != b"\xb7\x00" or len(binary) > WSHD_MAX_BYTES:
        raise ValueError(f"{daemon} is not an AArch64 ELF of at most {WSHD_MAX_BYTES} bytes")
    token = wshd_token(REPO_ROOT)
    wdir = wshd_dir()
    port = int(getattr(args, "wifi_shell_port", 4641))
    idle = int(getattr(args, "wifi_shell_idle", 0))
    lifetime = int(getattr(args, "wifi_shell_lifetime", 0))
    jobs = wshd_install_jobs(binary, token, wdir, WSHD_INSTALL_PART, port, idle, lifetime)
    report["wifi_shell"] = {"wdir": wdir, "daemon": str(daemon), "binary_bytes": len(binary),
                            "binary_sha256": hashlib.sha256(binary).hexdigest(),
                            "jobs": len(jobs), "port": port, "idle_s": idle,
                            "lifetime_s": lifetime}
    report.setdefault("events", []).append(
        {"t": now(), "event": "wifi shell preflight", "wdir": wdir})
    preflight = run_job(channel, ram_dir, jobs[0])
    (out / "wshd_preflight.txt").write_text(preflight, encoding="utf-8")
    match = re.search(r"^MemFree:\s+(\d+) kB", preflight, re.M)
    memfree = int(match.group(1)) if match else None
    report["wifi_shell"]["memfree_kib"] = memfree
    if memfree is None or memfree < MIN_MEMFREE_KIB:
        raise RuntimeError(f"MemFree below guard: {memfree}")
    part_count = (len(binary) + WSHD_INSTALL_PART - 1) // WSHD_INSTALL_PART
    for job in jobs[1:1 + part_count]:
        run_job(channel, ram_dir, job)
    rename_result = run_job(channel, ram_dir, jobs[1 + part_count])
    match = re.search(r"^([0-9a-f]{40})\s+\S+/a6700_wifi_shelld$", rename_result, re.M)
    if match is None or "__RC__:0" not in rename_result:
        raise RuntimeError(f"daemon rename/hash job failed: {rename_result[-200:]!r}")
    host_sha1 = hashlib.sha1(binary).hexdigest()
    if match.group(1) != host_sha1:
        run_job(channel, ram_dir, f"busybox rm -rf {wdir}\n".encode("ascii"))
        raise RuntimeError(f"camera SHA-1 {match.group(1)} != host SHA-1 {host_sha1}")
    run_job(channel, ram_dir, jobs[2 + part_count])
    status_text = run_job(channel, ram_dir, jobs[3 + part_count])
    (out / "wshd_status.txt").write_text(status_text, encoding="utf-8")
    ready = re.search(r"^READY (\d{1,3}(?:\.\d{1,3}){3}) (\d+) (\d+) (\S+)$", status_text, re.M)
    if ready is None or "__RC__:0" not in status_text:
        raise RuntimeError(f"daemon did not report READY: {status_text[-300:]!r}")
    report["wifi_shell"].update({"addr": ready.group(1), "pid": int(ready.group(3)),
                                 "uptime": ready.group(4),
                                 "status_sha256": hashlib.sha256(
                                     status_text.encode("utf-8")).hexdigest()})


def user_pids(proc_stat_text: str) -> list[tuple[int, str]]:
    """Pids with a non-zero vsize (user processes) from the ``proc_stat`` query output."""
    found = []
    for line in proc_stat_text.splitlines():
        match = re.match(r"^(\d+) \((.*)\) (\S) (.*)$", line)
        if not match:
            continue
        rest = match.group(4).split()
        # rest[0] is field 4 (ppid), so vsize (field 23) is rest[19]; rest[18] is starttime
        # (field 22), which is non-zero for kernel threads too (E9566 run state-2 receipt).
        if len(rest) > 19 and rest[19].isdigit() and int(rest[19]) > 0:
            found.append((int(match.group(1)), match.group(2)))
    return sorted(set(found))


def tool_provenance(argv) -> dict:
    """Command line, tool blob hash and Git state, recorded in report.json (E9324 gap 2)."""
    here = Path(__file__).resolve()
    result = {"argv": list(argv) if argv is not None else sys.argv[1:],
              "tool_sha256": hashlib.sha256(here.read_bytes()).hexdigest()}
    root = here.parents[2]
    # safe.directory: the macOS route runs as root (sudo) in a checkout owned by the user.
    git = ["git", "-c", f"safe.directory={root}"]
    for key, cmd in (("git_head", git + ["rev-parse", "HEAD"]),
                     ("git_tool_status", git + ["status", "--porcelain", "--", str(here)])):
        try:
            done = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=20)
            result[key] = done.stdout.strip() if done.returncode == 0 else f"rc={done.returncode}"
        except Exception as error:  # noqa: BLE001 - provenance is best effort, recorded
            result[key] = repr(error)
    result["tool_dirty"] = bool(result.get("git_tool_status"))
    return result


class Channel:
    """Senser Jiritsu exchanges over an authenticated 054C:0336 handle."""

    def __init__(self, senser_device, log):
        self.dev = senser_device
        self.log = log
        self.count = 0

    def exchange(self, code: int, body: bytes) -> bytes:
        if code not in (8, 15, 16):
            raise ValueError("Jiritsu command outside the allowlisted read/upload set")
        self.count += 1
        res, data = self.dev.sendSenserPacket(0x40, struct.pack("<HH", 0x1001, code) + body)
        data = bytes(data)
        if res != 0 or len(data) < 4:
            raise RuntimeError(f"Senser envelope refused request: res={res!r} len={len(data)}")
        status = struct.unpack_from("<I", data)[0]
        self.log.append({"t": now(), "code": code, "request": len(body),
                         "status": status, "reply": len(data) - 4})
        if status:
            raise JiritsuStatus(status)
        return data[4:]

    def read(self, path: str) -> bytes:
        if not re.fullmatch(r"/[A-Za-z0-9_./-]+", path) or ".." in path:
            raise ValueError("Unsafe read path")
        return self.exchange(8, b"\x01\x00\x00/.." + path.encode("ascii") + b"\0")

    TRANSIENT = (0x10000006, 0x10000008, 0x1000000A)

    def read_retry(self, path: str, attempts: int = 8, delay: float = 0.25) -> bytes:
        """Idempotent read; these statuses are also returned for transient conditions."""
        for attempt in range(attempts):
            try:
                return self.read(path)
            except JiritsuStatus as error:
                if error.status not in self.TRANSIENT or attempt == attempts - 1:
                    raise
                time.sleep(delay * (attempt + 1))
        raise AssertionError("unreachable")

    def exists(self, path: str) -> bool:
        try:
            self.read(path)
            return True
        except JiritsuStatus as error:
            if error.status != 0x10000006:
                raise
            return False

    def write(self, path: str, data: bytes, ram_dir: str | None) -> None:
        owned = {RUN_SH, LOADER}
        if ram_dir:
            owned |= {f"{ram_dir}/input", f"{ram_dir}/go", f"{ram_dir}/stop"}
        if path not in owned or not data or len(data) > 16000:
            raise ValueError("Upload outside the owned control files")
        target = "/tmp/jiritsu/../.." + path if path.startswith(RAM_PARENT + "/") else path
        self.exchange(15, b"\0" + target.encode("ascii") + b"\0")
        self.exchange(16, b"\x00\xff\x00" + data)


def libusb_library(find=None) -> tuple[str | None, str]:
    """Locate libusb-1.0: ``PRISM_LIBUSB``, then ``libusb-package``, then the system search
    (on macOS this finds Homebrew's ``libusb``). Returns (path or None, source label)."""
    override = os.environ.get("PRISM_LIBUSB")
    if override:
        return (override, "PRISM_LIBUSB") if Path(override).is_file() else (None, "PRISM_LIBUSB missing")
    try:
        import libusb_package  # noqa: PLC0415
        path = libusb_package.find_library("usb-1.0")
        if path:
            return str(path), "libusb_package"
    except ImportError:
        pass
    if find is None:
        import ctypes.util  # noqa: PLC0415
        find = ctypes.util.find_library
    path = find("usb-1.0")
    return (path, "system") if path else (None, "not found")


def usb_modules(source: Path):
    sys.path.insert(0, str(source))
    import usb.backend.libusb1 as libusb1  # noqa: PLC0415
    import usb.core  # noqa: PLC0415
    import usb.util  # noqa: PLC0415
    path, origin = libusb_library()
    if path is None:
        raise RuntimeError("libusb-1.0 not found: install libusb-package (pip), or on macOS "
                           "`brew install libusb`, or set PRISM_LIBUSB to the library file")
    backend = libusb1.get_backend(find_library=lambda _name: path)
    if backend is None:
        raise RuntimeError(f"libusb-1.0 at {path} did not load")
    return usb, backend, {"libusb": path, "libusb_source": origin}


CAMERA_PRODUCT_NAME = "ILCE-6700"


def darwin_camera_mounts(run=subprocess.run, product: str = CAMERA_PRODUCT_NAME) -> list[str]:
    """Mounted volumes whose BSD disk belongs to the camera's USB node (ioreg; passive)."""
    tree = run(["ioreg", "-r", "-n", product, "-l", "-w0"], capture_output=True, text=True, timeout=20)
    if tree.returncode != 0:
        raise RuntimeError(f"ioreg failed (rc={tree.returncode}); cannot check camera volumes")
    disks = set(re.findall(r'"BSD Name" = "(disk\d+(?:s\d+)?)"', tree.stdout))
    mounts = run(["mount"], capture_output=True, text=True, timeout=20)
    if mounts.returncode != 0:
        raise RuntimeError(f"mount failed (rc={mounts.returncode}); cannot check camera volumes")
    mounted = []
    for line in mounts.stdout.splitlines():
        match = re.match(r"^/dev/(disk\d+(?:s\d+)?) on (.+?) \(", line)
        if match and match.group(1) in disks:
            mounted.append(f"/dev/{match.group(1)} on {match.group(2)}")
    return mounted


def darwin_release_interface(device, *, allow_detach: bool, events: list,
                             geteuid=None, mounts=darwin_camera_mounts) -> None:
    """macOS: the mass-storage driver owns 0E76 interface 0. Detaching it (libusb "capture",
    which re-enumerates the device) needs root; refuse unless asked, root, and no camera
    volume is mounted on the host. Fail closed on every check."""
    try:
        active = bool(device.is_kernel_driver_active(0))
    except NotImplementedError:
        active = False
    events.append({"t": now(), "event": "darwin kernel driver check",
                   "pid": f"{device.idProduct:04X}", "active": active})
    if not active:
        return
    if not allow_detach:
        raise RuntimeError(f"macOS: a kernel driver owns interface 0 of 054C:{device.idProduct:04X}; "
                           "unmount the camera volumes and rerun as root with --macos-detach-msc")
    if (geteuid or os.geteuid)() != 0:
        raise RuntimeError("--macos-detach-msc needs root (sudo); libusb capture is refused otherwise")
    mounted = mounts()
    if mounted:
        raise RuntimeError(f"camera volumes still mounted on the host: {mounted}; "
                           "run `diskutil unmount` for each first")
    device.detach_kernel_driver(0)
    events.append({"t": now(), "event": "darwin kernel driver detached",
                   "pid": f"{device.idProduct:04X}"})


def enter_and_open(source: Path, events: list, *, macos_detach: bool = False):
    usb, backend, library = usb_modules(source)
    events.append({"t": now(), "event": "usb backend", "platform": sys.platform, **library})
    from pmca.usb.driver.generic import GenericUsbDriver  # noqa: PLC0415
    from pmca.usb.driver.generic.libusb import UsbBackend  # noqa: PLC0415
    from pmca.usb.sony import SonySenserAuthDevice, SonySenserDevice  # noqa: PLC0415

    def pids():
        return {d.idProduct: d for d in usb.core.find(find_all=True, idVendor=0x054C, backend=backend)}

    def claim(device):
        if sys.platform == "darwin":
            darwin_release_interface(device, allow_detach=macos_detach, events=events)
        try:
            device.set_configuration()
        except Exception as error:  # noqa: BLE001 - recorded, not fatal
            events.append({"t": now(), "event": f"set_configuration: {error!r}"})
        usb.util.claim_interface(device, 0)

    current = pids()
    events.append({"t": now(), "event": "start", "pids": sorted(f"{p:04X}" for p in current)})
    if 0x0E76 in current:
        device = current[0x0E76]
        claim(device)
        auth = SonySenserAuthDevice(GenericUsbDriver(UsbBackend(device)))
        auth.start()
        auth.authenticate()
        auth.stop()
        usb.util.dispose_resources(device)
        events.append({"t": now(), "event": "entry authentication OK"})
        for _ in range(60):
            time.sleep(0.5)
            if 0x0336 in pids():
                break
        time.sleep(2)
    device = usb.core.find(idVendor=0x054C, idProduct=0x0336, backend=backend)
    if device is None:
        raise RuntimeError("054C:0336 did not appear")
    claim(device)
    auth = SonySenserAuthDevice(GenericUsbDriver(UsbBackend(device)))
    auth.start()
    auth.authenticate()
    events.append({"t": now(), "event": "service authentication OK"})
    return usb, backend, device, auth, SonySenserDevice(auth.driver)


def parse_info(text: str) -> dict:
    meminfo = re.search(r"^MemFree:\s+(\d+) kB", text, re.M)
    # /proc/partitions lists 1-KiB blocks under the physical names pnflashaN.
    sizes = {"nflasha" + m.group(2): int(m.group(1)) * 1024
             for m in re.finditer(r"^\s*\d+\s+\d+\s+(\d+) pnflasha(\d+)$", text, re.M)}
    # The boot areas have no pnflasha alias: /proc/partitions lists them as nflashaB0/B1.
    boot = {m.group(4): {"proc_bytes": int(m.group(3)) * 1024,
                         "proc_dev": (int(m.group(1)), int(m.group(2)))}
            for m in re.finditer(r"^\s*(\d+)\s+(\d+)\s+(\d+) (nflashaB[01])$", text, re.M)}
    for m in re.finditer(r"^(nflashaB[01]) (\d+)$", text, re.M):  # INFO_JOB sysfs size loop
        boot.setdefault(m.group(1), {})["sysfs_bytes"] = int(m.group(2)) * 512
    for m in re.finditer(r"^(\S)\S+\s+\d+\s+\S+\s+\S+\s+(\d+),\s+(\d+) .* /dev/(nflashaB[01])$",
                         text, re.M):
        boot.setdefault(m.group(4), {})["node"] = {"type": m.group(1),
                                                   "dev": (int(m.group(2)), int(m.group(3)))}
    return {"memfree_kib": int(meminfo.group(1)) if meminfo else None, "sizes": sizes, "boot": boot}


def check_boot_exposure(name: str, info: dict) -> None:
    """Fail closed unless /proc/partitions, sysfs and the /dev node agree with the expected area."""
    entry = info.get("boot", {}).get(name)
    expected = BOOT_PARTITIONS[name]
    dev = BOOT_DEVICE_NUMBERS[name]
    if not entry:
        raise RuntimeError(f"{name}: not listed by the live kernel")
    if entry.get("proc_bytes") != expected or entry.get("sysfs_bytes") != expected:
        raise RuntimeError(f"{name}: live size {entry.get('proc_bytes')}/{entry.get('sysfs_bytes')} "
                           f"differs from {expected}")
    if tuple(entry.get("proc_dev", ())) != dev:
        raise RuntimeError(f"{name}: /proc/partitions device {entry.get('proc_dev')} is not {dev}")
    node = entry.get("node") or {}
    if node.get("type") != "b" or tuple(node.get("dev", ())) != dev:
        raise RuntimeError(f"{name}: /dev node {node} is not block device {dev}")


JOB_COUNTER = [0]


def run_job(channel: Channel, ram_dir: str, job: bytes, *, timeout: float = 90.0) -> str:
    """Run one shell fragment on the camera; the worker tags its output with the job id."""
    JOB_COUNTER[0] += 1
    job_id = JOB_COUNTER[0]
    channel.write(f"{ram_dir}/input", f"JOBID={job_id}\n".encode("ascii") + job, ram_dir)
    channel.write(f"{ram_dir}/go", b"1\n", ram_dir)
    deadline = time.monotonic() + timeout
    marker = f"__JOB__:{job_id}"
    while time.monotonic() < deadline:
        try:
            text = channel.read(f"{ram_dir}/output").decode("utf-8", "replace")
        except JiritsuStatus as error:
            # A job result can be briefly absent (0x...06) or busy (0x...08/0A) while the
            # worker moves it into place; poll until the deadline instead of aborting.
            if error.status not in Channel.TRANSIENT:
                raise
            text = ""
        if marker in text.split("\n"):
            return text
        time.sleep(0.1)
    raise TimeoutError("Camera job did not finish")


DIAG_TESTS = (
    ("txt", 4095), ("txt", 4097), ("txt", 65535), ("txt", 524291),
    ("txt", 4096), ("txt", 65536), ("txt", 524288),
    ("zero", 4096), ("zero", 65536),
    ("rand", 4096), ("rand", 65536),
    ("part0", 4096), ("part0", 65536), ("part100", 4096), ("part100", 65536),
)


def diagnose_reads(channel, ram_dir) -> list:
    """Create small known files in the RAM directory and record which GET_FILE reads succeed."""
    results = []
    for kind, size in DIAG_TESTS:
        name = f"{ram_dir}/t_{kind}_{size}"
        if kind == "txt":
            make = f"busybox dd if=/dev/zero bs={size} count=1 2>/dev/null | busybox tr '\\000' 'A' >{name}"
        elif kind == "zero":
            make = f"busybox dd if=/dev/zero of={name} bs={size} count=1 2>&1"
        elif kind == "rand":
            make = f"busybox dd if=/dev/urandom of={name} bs={size} count=1 2>&1"
        else:
            skip = int(kind[4:])
            make = f"busybox dd if=/dev/nflasha7 of={name} bs=4096 skip={skip} count={size // 4096} 2>&1"
        text = run_job(channel, ram_dir, (make + f"; busybox ls -l {name}\n").encode("ascii"))
        row = {"kind": kind, "size": size, "make": text[-160:]}
        try:
            data = channel.read_retry(name)
            row["read"] = {"bytes": len(data), "sha1": hashlib.sha1(data).hexdigest()}
        except JiritsuStatus as error:
            row["read"] = {"status": hex(error.status)}
        results.append(row)
    return results


def plan_selection(args) -> tuple[str, list[str], list[str]]:
    """(mode, selected partitions, validated exec commands); raises ValueError when refused."""
    exec_commands = [validate_exec_command(c) for c in (getattr(args, "exec", None) or [])]
    if len(exec_commands) > EXEC_MAX_COMMANDS:
        raise ValueError(f"More than {EXEC_MAX_COMMANDS} exec commands")
    if getattr(args, "wifi_shell_launch", False):
        return "wifi-shell", [], []
    partitions = getattr(args, "partitions", None)
    if getattr(args, "state", False):
        return "state", [], exec_commands
    if getattr(args, "boot", False):
        return "boot", list(BOOT_PARTITIONS), exec_commands
    if partitions is None and exec_commands:
        return "exec", [], exec_commands
    selected = expand_partitions(partitions if partitions is not None else DEFAULT_PARTITIONS)
    return "dump", selected, exec_commands


def acquire(args, argv=None) -> int:
    state_mode = bool(getattr(args, "state", False))
    try:
        mode, selected, exec_commands = plan_selection(args)
    except ValueError as error:
        print(f"Refusing: {error}", file=sys.stderr)
        return 2
    boot_selected = [name for name in selected if name in BOOT_PARTITIONS]
    passes = int(getattr(args, "boot_passes", BOOT_PASSES) or BOOT_PASSES)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=False)
    events: list = []
    channel_log: list = []
    ram_dir = f"{RAM_PARENT}/a6700-{uuid.uuid4().hex}"
    allowed = list(ALL_PARTITIONS) + (list(BOOT_PARTITIONS) if boot_selected else [])
    report = {"tool": "a6700_jiritsu_dump", "started": now(), "events": events,
              "mode": mode,
              "provenance": tool_provenance(argv),
              "partitions": {}, "ram_dir": ram_dir,
              "coverage": {"selected": selected, "allowed": allowed,
                           "excluded": sorted(EXCLUDED), "captured": [],
                           "skipped": []}}
    usb = device = auth = None
    uploaded = False
    channel = None
    try:
        usb, backend, device, auth, senser = enter_and_open(
            Path(args.pmca_source), events, macos_detach=bool(getattr(args, "macos_detach_msc", False)))
        channel = Channel(senser, channel_log)
        for path in (RUN_SH, LOADER):
            if channel.exists(path):
                raise RuntimeError(f"Pre-existing {path}; refusing to overwrite")
        script = worker_script(ram_dir)
        loader = Path(args.loader).read_bytes()
        if loader[:4] != b"\x7fELF" or loader[18:20] != b"\xb7\x00" or len(loader) > 16000:
            raise ValueError("Loader must be a small AArch64 ELF")
        uploaded = True
        channel.write(RUN_SH, script, ram_dir)
        if channel.read(RUN_SH) != script:
            raise RuntimeError("run.sh readback mismatch")
        channel.write(LOADER, loader, ram_dir)  # SET_FILE2 dlopens it, which starts run.sh
        events.append({"t": now(), "event": "loader uploaded", "loader_sha256": hashlib.sha256(loader).hexdigest()})
        deadline = time.monotonic() + 30
        while True:
            try:
                channel.read(f"{ram_dir}/ready")
                break
            except JiritsuStatus as error:
                if error.status != 0x10000006 or time.monotonic() > deadline:
                    raise
                time.sleep(0.2)
        events.append({"t": now(), "event": "worker ready"})

        info_text = run_job(channel, ram_dir, INFO_JOB)
        (out / "info.txt").write_text(info_text, encoding="utf-8")
        info = parse_info(info_text)
        report["info"] = info
        if info["memfree_kib"] is None or info["memfree_kib"] < MIN_MEMFREE_KIB:
            raise RuntimeError(f"MemFree below guard: {info['memfree_kib']}")
        if getattr(args, "wifi_shell_launch", False):
            launch_wifi_shell(channel, ram_dir, out, report, args)
        if state_mode:
            capture_state(channel, ram_dir, out, report,
                          input_modes=bool(getattr(args, "state_input_modes", False)))
        if args.diagnose or args.diagnose_first:
            report["diagnose"] = diagnose_reads(channel, ram_dir)
            if args.diagnose:
                args.partitions = []
        if mode in ("boot", "exec"):
            report["uptime"] = {"start": parse_uptime(info_text)}
        if boot_selected:
            text = run_job(channel, ram_dir, BOOT_PRECHECK_JOB)
            (out / "boot_precheck.txt").write_text(text, encoding="utf-8")
            report["boot_precheck"] = {"sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                                       "force_ro_present": "force_ro" in text}
        for name in selected:
            if name in BOOT_PARTITIONS:
                if not capture_boot_partition(channel, ram_dir, name, info, out, report, passes):
                    report["coverage"].setdefault("disagreed", []).append(name)
                if report["partitions"].get(name, {}).get("sha256"):
                    report["coverage"]["captured"].append(name)
                continue
            size = info["sizes"].get(name)
            if size is None and name in OPTIONAL_PARTITIONS:
                report["coverage"]["skipped"].append(
                    {"partition": name, "reason": "not exposed by the live kernel"})
                events.append({"t": now(), "event": "partition not exposed", "partition": name})
                continue
            if size != PARTITIONS[name]:
                raise RuntimeError(f"{name}: live size {size} differs from partinf {PARTITIONS[name]}")
            limit = CROSSCHECK_CHUNKS.get(name, args.max_chunks)
            capture_partition(channel, ram_dir, name, size, out, report, limit)
            if report["partitions"].get(name, {}).get("sha256"):
                report["coverage"]["captured"].append(name)
        if exec_commands:
            run_exec(channel, ram_dir, out, report, exec_commands)
        if mode in ("boot", "exec"):
            end = parse_uptime(run_job(channel, ram_dir, UPTIME_JOB))
            report["uptime"]["end"] = end
            start = report["uptime"]["start"]
            report["uptime"]["monotonic"] = (start is not None and end is not None and end > start)
    except Exception as error:  # noqa: BLE001 - recorded, cleanup follows
        report["failure"] = repr(error)
        events.append({"t": now(), "event": "failure", "error": repr(error)})
    finally:
        report["cleanup"] = cleanup(channel, ram_dir, uploaded)
        report["cleanup"]["verified"] = bool(report["cleanup"].get("run_sh_absent")
                                             and report["cleanup"].get("loader_absent"))
        try:
            if auth is not None:
                auth.stop()
        except Exception as error:  # noqa: BLE001
            report["stop_error"] = repr(error)
        if usb is not None and device is not None:
            usb.util.dispose_resources(device)
        report["finished"] = now()
        report["channel_exchanges"] = channel_log
        skipped = {row["partition"] for row in report["coverage"]["skipped"]}
        missing = [name for name in selected
                   if name not in report["coverage"]["captured"] and name not in skipped]
        report["coverage"]["missing"] = missing
        report["coverage"]["complete"] = not missing
        sums = []
        for name in selected:
            stems = [boot_stem(name, i) for i in range(passes)] if name in BOOT_PARTITIONS else [name]
            for stem in stems:
                entry = report["partitions"].get(stem, {})
                if entry.get("file") and entry.get("sha256"):
                    sums.append(f"{entry['sha256']}  {entry['file']}")
        (out / "SHA256SUMS.txt").write_text("\n".join(sums) + ("\n" if sums else ""),
                                            encoding="ascii")
        (out / "coverage.json").write_text(
            json.dumps(report["coverage"], indent=2), encoding="utf-8")
        (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"captured {len(report['coverage']['captured'])}/{len(selected)} partitions; "
              f"excluded={sorted(EXCLUDED)}; skipped={sorted(skipped)}; missing={missing}",
              file=sys.stderr)
    if state_mode and uploaded and not report["cleanup"]["verified"]:
        return 1
    if report["coverage"].get("disagreed") or report.get("uptime", {}).get("monotonic") is False:
        return 1
    return 1 if ("failure" in report or report["coverage"].get("missing")) else 0


STEP_STATE = {"bytes": CHUNK_BYTES}
MIN_STEP = 8 * 1024


def capture_partition(channel, ram_dir, name, size, out, report, max_chunks, stem=None):
    stem = stem or name
    target = out / f"{stem}.bin"
    partial = out / f"{stem}.bin.partial"
    digest = hashlib.sha256()
    entry = {"bytes": size, "zero_chunks": 0, "fetched_chunks": 0}
    report["partitions"][stem] = entry
    offset = index = 0
    with partial.open("wb") as handle:
        while offset < size:
            if max_chunks is not None and index >= max_chunks:
                entry["truncated_by_max_chunks"] = True
                break
            count = min(STEP_STATE["bytes"], size - offset)
            text = run_job(channel, ram_dir, chunk_job(name, ram_dir, offset, count))
            match = re.search(r"^([0-9a-f]{40})  \S+/chunk$", text, re.M)
            records = re.search(r"^(\d+)\+(\d+) records out$", text, re.M)
            if (not match or "__RC__:0" not in text or not records
                    or (int(records.group(1)), int(records.group(2))) != (count // 4096, 0)):
                raise RuntimeError(f"{name}@{offset}: job failed: {text[-200:]!r}")
            if match.group(1) == hashlib.sha1(bytes(count)).hexdigest():
                data = bytes(count)
                entry["zero_chunks"] += 1
            else:
                try:
                    # The camera file carries a 3-byte "END" pad: every observed GET_FILE failure
                    # concerned a file whose size is a multiple of 4096.
                    padded = channel.read_retry(f"{ram_dir}/chunk")
                except JiritsuStatus as error:
                    if error.status not in Channel.TRANSIENT or STEP_STATE["bytes"] <= MIN_STEP:
                        raise
                    STEP_STATE["bytes"] //= 2
                    report.setdefault("step_reductions", []).append(
                        {"partition": name, "offset": offset, "failed_bytes": count,
                         "new_bytes": STEP_STATE["bytes"]})
                    continue  # same offset again; bounded by MIN_STEP halvings
                if padded[-3:] != b"END":
                    raise RuntimeError(f"{name}@{offset}: chunk pad missing")
                data = padded[:-3]
                entry["fetched_chunks"] += 1
                if len(data) != count or hashlib.sha1(data).hexdigest() != match.group(1):
                    raise RuntimeError(f"{name}@{offset}: transferred chunk differs from camera SHA-1")
            handle.write(data)
            digest.update(data)
            offset += count
            index += 1
    entry["sha256"] = digest.hexdigest()
    entry["chunk_bytes_at_end"] = STEP_STATE["bytes"]
    if not entry.get("truncated_by_max_chunks"):
        os.replace(partial, target)
        entry["file"] = target.name


def boot_stem(name: str, index: int) -> str:
    return name if index == 0 else f"{name}.pass{index + 1}"


def capture_boot_partition(channel, ram_dir, name, info, out, report, passes=BOOT_PASSES) -> bool:
    """Read one eMMC boot area ``passes`` times through the chunk path; True when all agree."""
    check_boot_exposure(name, info)
    size = BOOT_PARTITIONS[name]
    hashes = []
    for index in range(passes):
        stem = boot_stem(name, index)
        capture_partition(channel, ram_dir, name, size, out, report, None, stem=stem)
        hashes.append(report["partitions"][stem]["sha256"])
    agree = len(set(hashes)) == 1
    report.setdefault("boot", {})[name] = {"passes": passes, "sha256": hashes, "agree": agree,
                                           "device": list(BOOT_DEVICE_NUMBERS[name])}
    return agree


def run_exec(channel, ram_dir, out: Path, report: dict, commands) -> None:
    """Run validated read-only commands; a failed command is recorded and the list continues."""
    exec_dir = out / "exec"
    exec_dir.mkdir()
    rows: list = []
    report["exec"] = rows
    for index, command in enumerate(commands):
        validate_exec_command(command)
        row = {"index": index, "command": command, "t": now()}
        rows.append(row)
        try:
            text = run_job(channel, ram_dir, (command + "\n").encode("ascii"))
        except Exception as error:  # noqa: BLE001 - recorded; read-only, the list continues
            row["error"] = repr(error)
            continue
        rc = re.search(r"^__RC__:(\d+)$", text, re.M)
        row["rc"] = int(rc.group(1)) if rc else None
        data = text.encode("utf-8")
        row["bytes"] = len(data)
        row["sha256"] = hashlib.sha256(data).hexdigest()
        row["file"] = f"exec/{index:02d}.txt"
        (exec_dir / f"{index:02d}.txt").write_bytes(data)


def parse_uptime(text: str) -> float | None:
    match = re.match(r"^\s*(\d+\.\d+) ", text)
    return float(match.group(1)) if match else None


def validate_input_mode_command(command: str) -> str:
    """Only the exact /proc/udm/input mode commands above are accepted."""
    allowed = {cmd for _, cmd in INPUT_MODE_QUERIES} | {INPUT_MODE_RESTORE[1]}
    if command not in allowed:
        raise ValueError(f"Input-mode command outside the fixed list: {command!r}")
    return command


def capture_state(channel, ram_dir, out: Path, report: dict, input_modes: bool = False) -> None:
    """Run the fixed read-only query list; a failed query is recorded and the list continues."""
    state_dir = out / "state"
    state_dir.mkdir()
    rows: list = []
    report["state"] = {"queries": rows}

    def one(name: str, command: str, validator=validate_state_command) -> str:
        validator(command)
        row = {"name": name, "command": command, "t": now()}
        rows.append(row)
        try:
            text = run_job(channel, ram_dir, (command + "\n").encode("ascii"))
        except Exception as error:  # noqa: BLE001 - recorded; read-only, the list continues
            row["error"] = repr(error)
            return ""
        rc = re.search(r"^__RC__:(\d+)$", text, re.M)
        row["rc"] = int(rc.group(1)) if rc else None
        data = text.encode("utf-8")
        row["bytes"] = len(data)
        row["sha256"] = hashlib.sha256(data).hexdigest()
        (state_dir / f"{name}.txt").write_bytes(data)
        return text

    stat_text = ""
    for name, command in STATE_QUERIES:
        if name == "interrupts_2":
            time.sleep(STATE_INTERRUPTS_GAP_S)
        text = one(name, command)
        if name == "proc_stat":
            stat_text = text
    pids = user_pids(stat_text)
    report["state"]["user_pids"] = [{"pid": pid, "comm": comm} for pid, comm in pids]
    if len(pids) > STATE_MAX_PIDS:
        report["state"]["pids_truncated"] = len(pids) - STATE_MAX_PIDS
    for pid, _comm in pids[:STATE_MAX_PIDS]:
        one(f"pid_{pid}", state_pid_command(pid))
        one(f"pid_{pid}_tasks", state_pid_tasks_command(pid))
    if input_modes:
        report["state"]["input_modes"] = True
        try:
            for name, command in INPUT_MODE_QUERIES:
                one(name, command, validate_input_mode_command)
        finally:
            one(*INPUT_MODE_RESTORE, validate_input_mode_command)
    one(*STATE_END_QUERY)
    starts = [r for r in rows if r["name"] in ("uptime_start", "uptime_end") and r.get("sha256")]
    values = {}
    for row in starts:
        text = (state_dir / f"{row['name']}.txt").read_text(encoding="utf-8")
        match = re.match(r"^(\d+\.\d+) ", text)
        values[row["name"]] = float(match.group(1)) if match else None
    report["state"]["uptime"] = values
    if values.get("uptime_start") is not None and values.get("uptime_end") is not None:
        report["state"]["uptime_monotonic"] = values["uptime_end"] > values["uptime_start"]


def _job_lines(label: str, ram_dir: str, job: bytes) -> list[str]:
    lines = [f"JOB {label}: SET_FILE_PATH+SET_FILE2 {ram_dir}/input, then {ram_dir}/go; "
             f"poll GET_FILE {ram_dir}/output"]
    lines += ["    | " + line for line in job.decode("ascii").rstrip("\n").split("\n")]
    return lines


def dry_run_plan(args, ram_dir: str | None = None) -> list[str]:
    """Every camera-side exchange and shell job the run would issue, in order (no USB)."""
    mode, selected, exec_commands = plan_selection(args)
    ram_dir = ram_dir or f"{RAM_PARENT}/a6700-{'0' * 32}"
    passes = int(getattr(args, "boot_passes", BOOT_PASSES) or BOOT_PASSES)
    lines = [f"# dry run, mode {mode}: no USB access, no file written; the real nonce differs per run",
             f"# host platform {sys.platform}; libusb {libusb_library()}"]
    if sys.platform == "darwin":
        lines.append("USB 054C:0E76: if the macOS mass-storage driver holds interface 0: refuse unless "
                     "--macos-detach-msc, root and no camera volume mounted; then libusb detach (capture)")
    lines += ["USB 054C:0E76: set_configuration, claim interface 0, vendor request StartSenser "
              "(1, 0x37ff, 0xd7aa), Senser authenticate (3 rounds), StopSenser (1, 0xc800, 0x2855)",
              "USB wait for 054C:0336; claim interface 0; StartSenser; Senser authenticate",
              f"GET_FILE {RUN_SH} (must be absent: H27 pre-check of the previous run)",
              f"GET_FILE {LOADER} (must be absent)"]
    script = worker_script(ram_dir)
    lines.append(f"SET_FILE_PATH+SET_FILE2 {RUN_SH} ({len(script)} bytes, sha256 "
                 f"{hashlib.sha256(script).hexdigest()}), GET_FILE readback must match:")
    lines += ["    | " + line for line in script.decode("ascii").rstrip("\n").split("\n")]
    loader = getattr(args, "loader", None)
    if loader and Path(loader).is_file():
        data = Path(loader).read_bytes()
        lines.append(f"SET_FILE_PATH+SET_FILE2 {LOADER} ({len(data)} bytes, sha256 "
                     f"{hashlib.sha256(data).hexdigest()}; libJiritsu dlopens it, which starts run.sh)")
    else:
        lines.append(f"SET_FILE_PATH+SET_FILE2 {LOADER} (loader file not given or missing)")
    lines.append(f"poll GET_FILE {ram_dir}/ready (30 s)")
    lines += _job_lines("info", ram_dir, INFO_JOB)
    if mode == "wifi-shell":
        daemon = Path(getattr(args, "wifi_shell_daemon", None) or default_wshd_daemon())
        wdir = f"{RAM_PARENT}/a6700-wshd-{'0' * 32}"
        placeholder_token = "0" * 64
        binary = daemon.read_bytes() if daemon.is_file() else None
        if binary is None:
            lines.append(f"WIFI SHELL: daemon {daemon} is missing; a live run would refuse")
        else:
            jobs = wshd_install_jobs(binary, placeholder_token, wdir, WSHD_INSTALL_PART,
                                     int(getattr(args, "wifi_shell_port", 4641)),
                                     int(getattr(args, "wifi_shell_idle", 0)),
                                     int(getattr(args, "wifi_shell_lifetime", 0)))
            part_count = (len(binary) + WSHD_INSTALL_PART - 1) // WSHD_INSTALL_PART
            labels = (["wshd preflight"] + [f"wshd part {i:02d}" for i in range(part_count)]
                      + ["wshd rename+hash", "wshd key", "wshd launch+status"])
            lines.append(f"WIFI SHELL: upload {len(binary)} bytes (sha256 "
                         f"{hashlib.sha256(binary).hexdigest()}) to {wdir}; the token comes from "
                         ".secrets/camera_a6700_shell.env and is redacted as <token>; job kinds: "
                         f"preflight {len(jobs[0])} B, {part_count} parts, rename+hash, key, "
                         "launch+status")
            for label, job in zip(labels, jobs):
                if label == "wshd key":
                    job = job.replace(placeholder_token.encode("ascii"), b"<token>")
                lines += _job_lines(label, ram_dir, job)
    if mode == "state":
        lines.append("STATE: fixed STATE_QUERIES list (see --state), then per-pid reads")
    boot = [name for name in selected if name in BOOT_PARTITIONS]
    if boot:
        lines.append("CHECK: /proc/partitions, sysfs size and /dev node of each boot area equal "
                     f"{ {n: (BOOT_PARTITIONS[n], BOOT_DEVICE_NUMBERS[n]) for n in boot} }")
        lines += _job_lines("boot_precheck", ram_dir, BOOT_PRECHECK_JOB)
    for name in selected:
        size = READABLE[name]
        for index in range(passes if name in BOOT_PARTITIONS else 1):
            for offset in range(0, size, CHUNK_BYTES):
                count = min(CHUNK_BYTES, size - offset)
                label = f"{boot_stem(name, index) if name in BOOT_PARTITIONS else name}@{offset:#x}"
                lines += _job_lines(label, ram_dir, chunk_job(name, ram_dir, offset, count))
                lines.append(f"GET_FILE {ram_dir}/chunk unless the camera SHA-1 is the zero-chunk SHA-1")
    for index, command in enumerate(exec_commands):
        lines += _job_lines(f"exec {index:02d}", ram_dir, (command + "\n").encode("ascii"))
    if mode in ("boot", "exec"):
        lines += _job_lines("uptime_end", ram_dir, UPTIME_JOB)
    lines += [f"SET_FILE_PATH+SET_FILE2 {ram_dir}/stop (worker removes {ram_dir}, {ram_dir}.log, "
              f"{LOADER}, {RUN_SH} and exits)",
              f"GET_FILE {RUN_SH}, {LOADER}, {ram_dir}/ready (existence checks; known to raise "
              "GenericUsbException, then H27: confirmed only by the next run's pre-check)",
              "USB StopSenser on 0336; release the device"]
    return lines


def cleanup(channel, ram_dir, uploaded) -> dict:
    result = {"attempted": uploaded}
    if channel is None or not uploaded:
        return result
    try:
        channel.write(f"{ram_dir}/stop", b"1\n", ram_dir)
        time.sleep(2)
        result["run_sh_absent"] = not channel.exists(RUN_SH)
        result["loader_absent"] = not channel.exists(LOADER)
        result["ram_dir_absent"] = not channel.exists(f"{ram_dir}/ready")
    except Exception as error:  # noqa: BLE001
        result["error"] = repr(error)
    return result


# ---------------------------------------------------------------------------
# Wi-Fi shell client (plan PI-W W4). Talks to the running daemon over TCP only; it never
# touches USB. The deny guard below is the host-side complement to the daemon's open root
# shell (owner decision 2026-12-13). Best-effort tokenizing, not a shell parser.
# ---------------------------------------------------------------------------

_WSHD_GUARD_PROTECTED = ("/setting", "/etc", "/var", "/tmp/", "/usr")


def wshd_guard(cmd: str) -> str | None:
    """Return a refusal reason, or None when the command may be sent to the daemon."""
    if not cmd or not cmd.isascii() or "\n" in cmd or "\r" in cmd:
        return "command must be one non-empty ASCII line"
    for literal in ("/dev/mem", "nflasha23", "/dev/stream"):
        if literal in cmd:
            return f"forbidden path {literal!r}"
    if re.search(r"\bdd\b", cmd) and "of=" in cmd:
        return "dd with of= writes; refused"
    if re.search(r">{1,2}\s*/dev/", cmd):
        return "redirect to /dev/ refused"
    if re.search(r"\b(reboot|poweroff|halt)\b", cmd):
        return "power control refused"
    if re.search(r"\bmtd", cmd):
        return "mtd refused"
    if re.search(r"\b(flash_erase|flashcp|nandwrite|fw_setenv|mkfs[.\w]*|updater)\b", cmd):
        return "flash/firmware tool refused"
    if re.search(r"\b(u?mount)\b", cmd):
        return "mount/umount refused"
    if "sysrq" in cmd:
        return "sysrq refused"
    if re.search(r"\b(kill|killall|pkill|insmod|rmmod|modprobe|reboot|init|telinit)\b", cmd):
        return "process/module control refused"
    # Writes to /proc and /sys change kernel or hardware state; only the input.ko print mode is allowed.
    for target in re.findall(r">{1,2}\s*[\"']?(/(?:proc|sys)/[^\s\"';|&]*)", cmd):
        if target != "/proc/udm/input":
            return f"write to {target} refused"
    if re.search(r"\btee\b[^|;&]*?(/(?:proc|sys)/)", cmd):
        return "tee onto /proc or /sys refused"
    words = cmd.split()
    if "rm" in words:
        flags = words[words.index("rm") + 1:]
        recursive = any(f == "--recursive" or (f.startswith("-") and not f.startswith("--")
                                               and re.search(r"[rR]", f[1:])) for f in flags)
        if recursive:
            for token in flags:
                if token.startswith("-") or token == "rm":
                    continue
                if not token.startswith(RAM_PARENT + "/a6700-"):
                    return f"recursive rm outside {RAM_PARENT}/a6700- refused: {token!r}"
    protected_re = "|".join(re.escape(p) for p in _WSHD_GUARD_PROTECTED)
    if re.search(r">{1,2}\s*[\"']?(?:" + protected_re + r")", cmd):
        return "redirect onto a flash mount refused"
    if re.search(r"\btee\b[^|;&]*?[\"']?(?:" + protected_re + r")", cmd):
        return "tee onto a flash mount refused"
    for piece in re.split(r"[;|&]+", cmd):
        piece_words = piece.split()
        for i, word in enumerate(piece_words):
            if word in ("cp", "mv"):
                targets = [t for t in piece_words[i + 1:] if not t.startswith("-")]
                if targets and targets[-1].startswith(_WSHD_GUARD_PROTECTED):
                    return f"{word} target on a flash mount refused: {targets[-1]!r}"
    return None


def wshd_check_exec(cmd: str, owner_override: bool) -> str | None:
    """The guard decision the client applies to every ``exec`` command. The one-line ASCII
    hygiene check is protocol framing, not policy: it applies under --owner-override too."""
    if not cmd or not cmd.isascii() or "\n" in cmd or "\r" in cmd:
        return "command must be one non-empty ASCII line"
    return None if owner_override else wshd_guard(cmd)


def wshd_log(log_path: Path, entry: dict) -> None:
    """Append one session-log line. The token is never logged: requests are the daemon's
    command lines, which never carry it."""
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


class WshdConnection:
    """One authenticated session: greeting, HMAC-SHA256 auth, one-line requests, D/E frames.

    Protocol (matches session() in a6700_wifi_shelld.c): the server greets
    ``A6700-WSHD <ver> CHALLENGE <64 hex>``; the client answers
    ``AUTH <hex(HMAC-SHA256(key=token ASCII bytes, msg=bytes.fromhex(nonce)))>`` and expects
    ``OK``. Replies are ``D <n>\n`` + n bytes frames repeated, ending ``E <rc> <word>\n``.
    """

    def __init__(self, sock, token: str, log_path: Path):
        self.sock = sock
        self.buf = b""
        line = self._read_line()
        greet = WSHD_GREET_RE.fullmatch(line)
        if greet is None:
            raise RuntimeError(f"unexpected greeting: {line!r}")
        self.version = greet.group(1)
        nonce = bytes.fromhex(greet.group(2))
        mac = hmac.new(token.encode("ascii"), nonce, hashlib.sha256).digest()
        sock.sendall(b"AUTH " + mac.hex().encode("ascii") + b"\n")
        reply = self._read_line()
        wshd_log(log_path, {"t": now(), "request": "AUTH", "rc": 0 if reply == "OK" else 1,
                            "word": reply, "bytes": 0})
        if reply != "OK":
            raise RuntimeError(f"daemon refused the token: {reply!r}")

    def _read_line(self) -> str:
        while b"\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("daemon closed the connection")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("ascii", "replace")

    def _read_exact(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("daemon closed the connection")
            self.buf += chunk
        data, self.buf = self.buf[:n], self.buf[n:]
        return data

    def request(self, request: str) -> tuple[bytes, int, str]:
        self.sock.sendall((request + "\n").encode("ascii"))
        data = b""
        while True:
            line = self._read_line()
            if line.startswith("D "):
                try:
                    n = int(line[2:])
                except ValueError:
                    raise RuntimeError(f"bad data frame: {line!r}") from None
                data += self._read_exact(n)
            elif line.startswith("E "):
                end = re.fullmatch(r"E (-?\d+) (\S*)", line)
                if end is None:
                    raise RuntimeError(f"bad end frame: {line!r}")
                return data, int(end.group(1)), end.group(2)
            else:
                raise RuntimeError(f"unexpected reply line: {line!r}")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def wshd_client(args) -> int:
    """Client mode: exactly one action, no USB. Guard refusals exit 2."""
    actions = (args.wshd_cmd, args.wshd_input, args.wshd_watch, args.wshd_status, args.wshd_shutdown)
    if sum(1 for action in actions if action) != 1:
        print("Refusing: exactly one of --wshd-cmd, --wshd-input, --wshd-watch, --wshd-status, "
              "--wshd-shutdown is required", file=sys.stderr)
        return 2
    if not args.wshd_host:
        print("Refusing: the client needs --wshd-host (the daemon's wlan0 address)", file=sys.stderr)
        return 2
    if args.wshd_input and args.wshd_input not in WSHD_INPUT_MODES:
        print(f"Refusing: input mode {args.wshd_input!r} outside {WSHD_INPUT_MODES}",
              file=sys.stderr)
        return 2
    if args.wshd_cmd:
        for command in args.wshd_cmd:
            reason = wshd_check_exec(command, args.owner_override)
            if reason:
                print(f"Refusing: {reason}: {command!r}", file=sys.stderr)
                return 2
    out = Path(args.output_dir) if args.output_dir else Path("tmp/wshd-client")
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "wshd_session.jsonl"
    token = wshd_token(REPO_ROOT)
    try:
        sock = socket.create_connection((args.wshd_host, args.wshd_port),
                                        timeout=WSHD_CONNECT_TIMEOUT_S)
        sock.settimeout(WSHD_READ_TIMEOUT_S)
    except OSError as error:
        print(f"Refusing: connect to {args.wshd_host}:{args.wshd_port} failed: {error!r}",
              file=sys.stderr)
        return 1
    conn = None
    try:
        conn = WshdConnection(sock, token, log_path)

        def one(request: str) -> None:
            data, rc, word = conn.request(request)
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
            wshd_log(log_path, {"t": now(), "request": request, "rc": rc, "word": word,
                                "bytes": len(data)})

        if args.wshd_status:
            one("status")
        elif args.wshd_shutdown:
            one("shutdown")
        else:
            for command in args.wshd_cmd or []:
                one(f"exec {command}")
            if args.wshd_input:
                one(f"input {args.wshd_input}")
            if args.wshd_watch:
                one(f"watch {args.wshd_watch}")
            if args.wshd_input or args.wshd_watch:
                one("input table")  # restore the print mode before quitting
            one("quit")
    except (OSError, RuntimeError) as error:
        print(f"Wi-Fi shell session failed: {error!r}", file=sys.stderr)
        return 1
    finally:
        if conn is not None:
            conn.close()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", help="new directory (must not exist); required unless --dry-run")
    parser.add_argument("--loader", help="AArch64 libJit.so loader (required unless --dry-run)")
    parser.add_argument("--pmca-source", help="Sony-PMCA-RE checkout at the pinned commit "
                                              "(required unless --dry-run)")
    parser.add_argument("--partitions", nargs="+", default=None,
                        help="partition names, or 'all' for every non-zero partition except "
                             "nflasha23 (default: all)")
    parser.add_argument("--boot", action="store_true",
                        help="Read only the eMMC boot areas nflashaB0 and nflashaB1 (read-only dd, "
                             "--boot-passes passes each); no other partition")
    parser.add_argument("--boot-passes", type=int, default=BOOT_PASSES, choices=(1, 2, 3),
                        help=f"With --boot: reads per boot area (default {BOOT_PASSES})")
    parser.add_argument("--exec", action="append", metavar="CMD",
                        help="Extra read-only command in the same session (repeatable); only "
                             "'busybox cat|ls|sha1sum|md5sum|dmesg|uname|id' of /proc, /sys and "
                             "/dev/nflashaB0|B1 pass validate_exec_command")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print every camera-side command and exchange, then exit; no USB")
    parser.add_argument("--macos-detach-msc", action="store_true",
                        help="macOS only: detach the mass-storage driver from 054C:0E76 interface 0 "
                             "(libusb capture; needs root and no mounted camera volume)")
    parser.add_argument("--max-chunks", type=int, default=None,
                        help="Stop each partition after N chunks (staged qualification)")
    parser.add_argument("--diagnose-first", action="store_true",
                        help="Run the read diagnostics, then continue with the partitions")
    parser.add_argument("--diagnose", action="store_true",
                        help="Only test which GET_FILE reads of small RAM files succeed")
    parser.add_argument("--state", action="store_true",
                        help="Only run the fixed read-only /proc and /sys query list; read no "
                             "partition (cannot be combined with --partitions or --diagnose*)")
    parser.add_argument("--state-input-modes", action="store_true",
                        help="With --state: also select the input.ko print modes adc/gpio/get/front "
                             "by writing /proc/udm/input, read each, and restore 'table'")
    parser.add_argument("--confirm-input-mode-write", action="store_true",
                        help="Required with --state-input-modes: acknowledges the /proc/udm/input writes")
    parser.add_argument("--confirm-helper-upload", action="store_true",
                        help="Required: acknowledges the owned run.sh/libJit.so upload")
    parser.add_argument("--wifi-shell-launch", action="store_true",
                        help="Upload the Wi-Fi diagnostic daemon into its own fresh tmpfs "
                             "directory and start it; reads no "
                             "partition; the helper files are removed as usual")
    parser.add_argument("--confirm-wifi-shell", action="store_true",
                        help="Required with --wifi-shell-launch")
    parser.add_argument("--wifi-shell-daemon", default=str(default_wshd_daemon()),
                        help="built daemon binary (default: %(default)s)")
    parser.add_argument("--wifi-shell-port", type=int, default=4641,
                        help="daemon listen port (default 4641)")
    parser.add_argument("--wifi-shell-idle", type=int, default=0,
                        help="daemon idle exit in seconds, 60..86400; 0 = unlimited (default 0)")
    parser.add_argument("--wifi-shell-lifetime", type=int, default=0,
                        help="daemon lifetime in seconds, 300..86400; 0 = unlimited (default 0)")
    parser.add_argument("--wshd-host",
                        help="client mode: IPv4 address of the running daemon (its wlan0 "
                             "address from the launch status); never touches USB")
    parser.add_argument("--wshd-port", type=int, default=4641,
                        help="client mode: daemon port (default 4641)")
    parser.add_argument("--wshd-cmd", action="append", metavar="CMD",
                        help="client mode: one exec command for the daemon (repeatable); the "
                             "host deny guard applies unless --owner-override")
    parser.add_argument("--wshd-input", metavar="MODE",
                        help="client mode: one /proc/udm/input read "
                             "(table|get|adc|gpio|front); 'table' is restored before quit")
    parser.add_argument("--wshd-watch", metavar="SPEC",
                        help="client mode: 'SECONDS INTERVAL_MS MODES' watch (comma-separated "
                             "modes); 'table' is restored before quit")
    parser.add_argument("--wshd-status", action="store_true",
                        help="client mode: one daemon status read")
    parser.add_argument("--wshd-shutdown", action="store_true",
                        help="client mode: ask the daemon to exit and clean up")
    parser.add_argument("--owner-override", action="store_true",
                        help="client mode: skip the host deny guard for --wshd-cmd "
                             "(owner decision 2026-12-13)")
    args = parser.parse_args(argv)
    if (args.wshd_host or args.wshd_cmd or args.wshd_input or args.wshd_watch
            or args.wshd_status or args.wshd_shutdown):
        return wshd_client(args)
    if args.state and (args.partitions is not None or args.max_chunks is not None
                       or args.diagnose or args.diagnose_first or args.boot or args.exec):
        print("Refusing: --state reads no partition and takes no partition, boot, exec or "
              "diagnose option", file=sys.stderr)
        return 2
    if args.boot and (args.partitions is not None or args.max_chunks is not None
                      or args.diagnose or args.diagnose_first):
        print("Refusing: --boot reads only nflashaB0/nflashaB1 and takes no partition, "
              "max-chunks or diagnose option", file=sys.stderr)
        return 2
    if args.boot_passes != BOOT_PASSES and not args.boot:
        print("Refusing: --boot-passes needs --boot", file=sys.stderr)
        return 2
    if args.wifi_shell_launch and (args.partitions is not None or args.boot or args.exec
                                   or args.state or args.diagnose or args.diagnose_first
                                   or args.max_chunks is not None):
        print("Refusing: --wifi-shell-launch starts the daemon only and takes no partition, "
              "boot, exec, state, max-chunks or diagnose option", file=sys.stderr)
        return 2
    if args.wifi_shell_launch and not args.confirm_wifi_shell:
        print("Refusing: --wifi-shell-launch needs --confirm-wifi-shell", file=sys.stderr)
        return 2
    if args.dry_run:
        try:
            print("\n".join(dry_run_plan(args)))
        except ValueError as error:
            print(f"Refusing: {error}", file=sys.stderr)
            return 2
        return 0
    if not (args.output_dir and args.loader and args.pmca_source):
        print("Refusing: --output-dir, --loader and --pmca-source are required", file=sys.stderr)
        return 2
    if args.state_input_modes and not (args.state and args.confirm_input_mode_write):
        print("Refusing: --state-input-modes needs --state and --confirm-input-mode-write",
              file=sys.stderr)
        return 2
    if not args.confirm_helper_upload:
        print("Refusing to contact the camera without --confirm-helper-upload", file=sys.stderr)
        return 2
    return acquire(args, argv)


if __name__ == "__main__":
    raise SystemExit(main())
