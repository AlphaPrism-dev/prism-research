"""Host runtime helpers shared by the QEMU runners.

Two cross-host hazards are handled here:

* **Unix-domain socket paths.** QMP/serial/GDB sockets are ``AF_UNIX`` paths.
  Under WSL they must live on the Linux filesystem (``/tmp``), never on
  ``/mnt/c`` (DrvFS); on macOS ``$TMPDIR`` is the per-user socket-friendly
  location. ``socket_dir``/``socket_tempdir`` centralise that choice so every
  runner places its sockets the same way.
* **Upfront environment validation.** A QEMU run needs the sibling
  ``../emulators`` checkout (``emulators/qemu-a6400/run.sh``) and a QEMU build
  whose version matches ``tools/toolchain.json``. ``require_qemu_run_script``
  and ``check_qemu_abi`` fail early with a clear message instead of failing
  late and silently.

Standard library only; every probe is read-only.
"""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from project_paths import PROJECT_ROOT, emulators_location

#: Environment override for the directory that hosts runtime Unix sockets.
SOCKET_DIR_ENV = "A6400_SOCKET_DIR"
EMULATORS_HINT = (
    "the sibling ../emulators checkout (AlphaPrism-dev/emulators) is required for "
    "QEMU runs; see docs/A6700_SESSION_SETUP.md#0-repository-layout-split-of-2026-12-09"
)


def socket_root() -> Path:
    """Directory that can host ``AF_UNIX`` sockets on this host.

    ``$A6400_SOCKET_DIR`` wins when set; WSL/Linux use ``/tmp``; macOS uses
    ``$TMPDIR``; Windows uses ``%TEMP%`` (``AF_UNIX`` is supported there on
    Windows 10+).
    """
    override = os.environ.get(SOCKET_DIR_ENV)
    if override:
        return Path(override)
    if os.name == "nt":
        return Path(os.environ.get("TEMP") or tempfile.gettempdir())
    if sys.platform == "darwin":
        return Path(os.environ.get("TMPDIR") or "/tmp")
    tmp = Path("/tmp")
    return tmp if tmp.is_dir() else Path(tempfile.gettempdir())


def socket_dir(prefix: str = "a6400") -> Path:
    """Create (and return) a short, unique directory for Unix sockets."""
    root = socket_root()
    root.mkdir(parents=True, exist_ok=True)
    # mkdtemp gives a unique name; keep it short for the 108-byte sun_path limit.
    return Path(tempfile.mkdtemp(prefix=f"{prefix}-{os.getpid()}-", dir=root))


@contextmanager
def socket_tempdir(prefix: str = "a6400"):
    """``with socket_tempdir(...) as path:`` - removes the directory on exit."""
    path = socket_dir(prefix)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def emulators_dir(root: Path = PROJECT_ROOT) -> Path:
    """Resolved emulator tree (pinned, sibling or in-tree checkout)."""
    return emulators_location(root)[0]


def qemu_run_script(root: Path = PROJECT_ROOT) -> Path:
    return emulators_dir(root) / "qemu-a6400" / "run.sh"


def require_qemu_run_script(root: Path = PROJECT_ROOT) -> Path:
    """Return ``emulators/qemu-a6400/run.sh`` or fail with the checkout hint."""
    try:
        script = qemu_run_script(root)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"{exc}; {EMULATORS_HINT}") from exc
    if not script.is_file():
        raise FileNotFoundError(f"Missing {script}; {EMULATORS_HINT}")
    return script


def qemu_binary(qemu_dir: Path) -> Path:
    return Path(qemu_dir) / "build" / "qemu-system-arm"


def qemu_version(binary: Path, *, timeout: float = 20.0) -> str | None:
    """``QEMU emulator version ...`` first line, or None when it cannot run."""
    if not Path(binary).is_file():
        return None
    try:
        out = subprocess.run([str(binary), "--version"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    line = out.stdout.splitlines()[0].strip() if out.stdout else ""
    return line or None


def check_qemu_abi(qemu_dir: Path, pinned_version: str) -> dict:
    """Validate the QEMU binary against the toolchain pin; never raises.

    Returns ``{"binary", "present", "version", "pinned", "ok"}``; ``ok`` is True
    only when the binary exists and the pin appears as a complete version token
    (so a short pin such as ``11.1`` does not match ``11.1.3``).
    """
    binary = qemu_binary(qemu_dir)
    version = qemu_version(binary)
    ok = False
    if version and pinned_version:
        exact = version.split()[3:4] == [pinned_version]
        token = re.search(rf"(?<![\d.]){re.escape(pinned_version)}(?![\d.])", version)
        ok = exact or token is not None
    return {"binary": str(binary), "present": binary.is_file(), "version": version,
            "pinned": pinned_version, "ok": ok}
