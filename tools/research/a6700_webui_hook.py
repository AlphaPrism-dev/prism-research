"""Per-run web UI for the ILCE-6700 runners (E6700008): start and stop one panel server per run.

Every ``a6700_run`` (AP), ``a6700_cp_run`` (CP) and link-harness co-sim run starts
``emulators/qemu-a6700/tools/a6700_panel.py --run <rundir>`` as a child process (own process
group, ``a6700_run._detach_kwargs``) before QEMU starts, and stops it at the end of the run
(``stop`` in the runner, plus an ``atexit`` fallback; the panel also ends by itself when its
runner pid is gone).  The panel binds 127.0.0.1 on an OS-assigned port, writes
``<rundir>/webui.json`` {url, pid, port} and the hook prints the URL on stderr::

    a6700-webui: http://127.0.0.1:<port>/ (run <rundir>)

The panel only tails the files the runners already write, so the run stays observer-free.

Opt out: runner flag ``--no-webui`` or ``A6700_WEBUI=0``.  ``A6700_WEBUI_LINGER=S`` keeps the
server S seconds after the run (default 0: it stops with the run).  A co-sim serves both sides
from the harness directory; its AP/CP runners see ``A6700_WEBUI_PARENT`` and start none.

Camera control (``a6700_run --webui-control``): the runner adds a unix-socket chardev and the
machine property ``ap-keys-live`` (opt-in, E6700008); the hook records the socket in
``<rundir>/webui.keys.json`` so the panel (this run's or the co-sim parent's) connects to it.
The panel is located through ``project_paths.emulator_dir`` (``ALPHAPRISM_EMULATORS``).

Python, not Rust: runner orchestration glue imported by the Python runners (tools/AGENTS.md).
"""
from __future__ import annotations

import atexit
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

ENV = "A6700_WEBUI"
PARENT_ENV = "A6700_WEBUI_PARENT"
LINGER_ENV = "A6700_WEBUI_LINGER"
WEBUI_JSON = "webui.json"
RUN_INFO_JSON = "webui.run.json"
KEYS_INFO_JSON = "webui.keys.json"
KEYS_CHARDEV = "apk"
#: macOS sun_path is 104 bytes including the NUL (Linux 108); a6700_runctl_run uses the same bound.
SUN_PATH_MAX = 104
START_WAIT_S = 10.0


@dataclass
class Handle:
    rundir: Path
    proc: Optional[subprocess.Popen] = None
    url: Optional[str] = None
    skipped: Optional[str] = None
    linger_s: float = 0.0
    stopped: bool = False
    info: dict = field(default_factory=dict)


def disabled_reason(no_webui: bool = False, env=None) -> Optional[str]:
    """Why the web UI is off for this run, or None when it starts."""
    env = os.environ if env is None else env
    if no_webui:
        return "--no-webui"
    if env.get(ENV, "").strip().lower() in ("0", "off", "no", "false"):
        return f"{ENV}={env.get(ENV)}"
    return None


def parent_dir(rundir: Path, env=None) -> Optional[Path]:
    """The co-sim directory whose panel already serves ``rundir`` (a child run), else None."""
    env = os.environ if env is None else env
    parent = env.get(PARENT_ENV, "")
    if not parent:
        return None
    try:
        Path(rundir).resolve().relative_to(Path(parent).resolve())
    except ValueError:
        return None                       # a stale variable from another run: not our parent
    return Path(parent)


def panel_script(env=None) -> Path:
    from project_paths import emulator_dir
    path = emulator_dir("qemu-a6700", env=env) / "tools" / "a6700_panel.py"
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing (set ALPHAPRISM_EMULATORS to the emulators checkout)")
    return path


def prepare_keys_socket(rundir: Path) -> Path:
    """Socket path of the ap-keys-live chardev: <rundir>/keys.sock, or a short temp path when the
    run directory is too deep for AF_UNIX.  A stale socket file is removed."""
    path = Path(rundir) / "keys.sock"
    if len(str(path)) >= SUN_PATH_MAX:
        path = Path(tempfile.mkdtemp(prefix="a6700k-")) / "k.sock"
    path.unlink(missing_ok=True)
    return path


def keys_qemu_args(socket_path: Path) -> tuple[str, list[str]]:
    """(machine option suffix, -chardev arguments) for --webui-control."""
    return (f",ap-keys-live={KEYS_CHARDEV}",
            ["-chardev", f"socket,id={KEYS_CHARDEV},path={socket_path},server=on,wait=off"])


def apply_opt_out(no_webui: bool) -> None:
    """--no-webui of a parent runner (the link harness) also turns off its child runners."""
    if no_webui:
        os.environ[ENV] = "0"


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    os.replace(tmp, path)


def _machine_of(command) -> Optional[str]:
    if not command:
        return None
    for i, arg in enumerate(command[:-1]):
        if arg == "-M":
            return command[i + 1]
    return None


def start(rundir, *, side: str, command=None, args=None, no_webui: Optional[bool] = None,
          keys_socket=None, qmp=None, qmp_owner: Optional[str] = None, env=None,
          wait_s: float = START_WAIT_S, out=None) -> Handle:
    """Start the run's web UI (never raises: a UI failure must not cost the run)."""
    out = sys.stderr if out is None else out
    env = os.environ if env is None else env
    rundir = Path(rundir).resolve()
    if no_webui is None:
        no_webui = bool(getattr(args, "no_webui", False))
    handle = Handle(rundir=rundir)
    try:
        rundir.mkdir(parents=True, exist_ok=True)
        if keys_socket:
            _write_json(rundir / KEYS_INFO_JSON, {"socket": str(keys_socket), "chardev": KEYS_CHARDEV,
                                                  "property": "ap-keys-live", "evidence": "E6700008"})
        why = disabled_reason(no_webui, env)
        if why:
            handle.skipped = why
            print(f"a6700-webui: off ({why})", file=out, flush=True)
            return handle
        parent = parent_dir(rundir, env)
        if parent is not None:
            handle.skipped = f"served by the co-sim web UI of {parent}"
            return handle
        try:
            handle.linger_s = max(0.0, float(env.get(LINGER_ENV, "0") or 0))
        except ValueError:
            handle.linger_s = 0.0
        info = {"side": side, "started": round(time.time(), 3), "runner_pid": os.getpid(),
                "runner_argv": [sys.executable] + sys.argv, "command": list(command) if command else None,
                "machine": _machine_of(command), "keys_socket": str(keys_socket) if keys_socket else None,
                "qmp": str(qmp) if qmp else None, "qmp_owner": qmp_owner}
        _write_json(rundir / RUN_INFO_JSON, info)
        (rundir / WEBUI_JSON).unlink(missing_ok=True)
        argv = [sys.executable, str(panel_script(env)), "--run", str(rundir), "--port", "0",
                "--side", side, "--owner-pid", str(os.getpid()), "--linger", str(handle.linger_s)]
        if keys_socket:
            argv += ["--keys-socket", str(keys_socket)]
        if qmp:
            argv += ["--qmp", str(qmp), "--qmp-owner", qmp_owner or "none"]
        from tools.research.a6700_run import _detach_kwargs
        log = open(rundir / "webui.log", "a", encoding="utf-8")
        try:
            handle.proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log,
                                           stderr=subprocess.STDOUT, **_detach_kwargs())
        finally:
            log.close()
        atexit.register(stop, handle)
        if side == "cosim":
            os.environ[PARENT_ENV] = str(rundir)   # the harness's AP/CP runners start no UI
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline and handle.proc.poll() is None:
            try:
                data = json.loads((rundir / WEBUI_JSON).read_text())
                if data.get("pid") == handle.proc.pid:
                    handle.url, handle.info = data["url"], data
                    break
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(0.05)
        if handle.url:
            print(f"a6700-webui: {handle.url} (run {rundir})", file=out, flush=True)
        else:
            print(f"a6700-webui: no URL within {wait_s:g} s (see {rundir / 'webui.log'})", file=out, flush=True)
    except Exception as exc:  # noqa: BLE001 - the run goes on without its UI
        handle.skipped = f"start failed: {type(exc).__name__}: {exc}"
        print(f"a6700-webui: {handle.skipped}", file=out, flush=True)
    return handle


def stop(handle: Optional[Handle], timeout: float = 5.0) -> None:
    """Stop the run's own panel child (its pid, never by name).  With a linger the panel ends by
    itself that long after the runner is gone.  Idempotent."""
    if handle is None or handle.stopped or handle.proc is None:
        return
    handle.stopped = True
    proc = handle.proc
    if proc.poll() is not None:
        return
    if handle.linger_s > 0:
        return
    try:
        proc.terminate()
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=timeout)
    except ProcessLookupError:
        pass
