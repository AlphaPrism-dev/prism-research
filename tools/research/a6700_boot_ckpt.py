"""Boot checkpoint of ``a6700 power-on``: continue a boot this simulator made itself, or boot from ROM.

Python: it is part of the power-on launcher (QMP and process orchestration).

A real boot that reaches ``SAVE_NS`` of AP guest time stores its state once: the three machines (hw/arm/a6700-ckpt.c in the
emulators repository), the launcher's lockstep state, the eMMC and SD card overlays and the logs and pictures so far. A later power-on
with the same key continues there. The key is the SHA-256 of everything the boot depends on (``key_parts``): any difference
is another key and therefore a real boot. The machines check themselves as well (a fresh process must equal the stored boot
after machine init); when one refuses, nothing was changed and the launcher boots from ROM.

Where: ``artifacts/a6700-boot-ckpt/<key>/`` (git-ignored; it holds guest RAM, never commit it). The ``KEEP`` last used stay.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from project_paths import PROJECT_ROOT

SCHEMA = "a6700-boot-ckpt/1"
ROOT_REL = Path("artifacts") / "a6700-boot-ckpt"
#: AP guest time of the checkpoint: the shooting screen is up when the first screen was answered at 5.0 s (ENTER).
SAVE_NS = 6_000_000_000
#: About 1.2 GB each. In the 195 runs of 2026-12-22 to 24 (three agents, a new binary for most runs) a key that came back had at
#: most 4 other keys used in between.
KEEP = 12
SOURCES = ("a6700.py", "a6700_timebase.py", "a6700_keys.py", "a6700_boot_ckpt.py")
#: Files and directories of the run directory that a continued run starts with.
CLONED = ("emmc.qcow2", "sd.qcow2", "ap-uart0.log", "cp-uart0.log", "ap-unimp.log", "keys.script.jsonl", "scanout",
          "scanout-gpe0")
LOGS = ("ap.log", "cp.log", "dw.log")
LINK_WAIT_S = 20.0


class CheckpointRefused(RuntimeError):
    """The checkpoint does not fit; the machines are to be started again for a real boot."""


def script_until(script: list[tuple[int, str]], ns: int) -> list[list]:
    return [[ms, line] for ms, line in script if ms * 1_000_000 <= ns]


def key_parts(binary_sha256: str, argv: dict[str, list[str]], run: Path, inputs: list[dict],
              script: list[tuple[int, str]], channel: str, storage: dict | None = None) -> dict:
    """Everything the state at SAVE_NS depends on. The run directory's own path is replaced: it names only host files. The
    log-only -plugin (window_trace) is left out, it changes no state. A file that an option names counts with its content.
    storage: the hashes of the card image and of an earlier run's storage (the inputs are the storage without them)."""
    here = Path(__file__).resolve().parent

    def options(args: list[str]) -> list[str]:
        at = args.index("-plugin") if "-plugin" in args else len(args)
        return [arg.replace(str(run), "{run}") for arg in args[1:at] + args[at + 2:]]
    values = {part.split("=", 1)[-1] for args in argv.values() for arg in options(args) for part in arg.split(",")}
    return {"schema": SCHEMA, "save_ns": SAVE_NS, "binary": binary_sha256,
            "argv": {name: options(args) for name, args in argv.items()},
            "files": {v: hashlib.sha256(Path(v).read_bytes()).hexdigest() for v in sorted(values) if Path(v).is_file()},
            "inputs": {item["name"]: item["sha256"] for item in inputs}, "storage": storage or {},
            "keys": script_until(script, SAVE_NS), "channel": channel,
            "launcher": {name: hashlib.sha256((here / name).read_bytes()).hexdigest() for name in SOURCES},
            "host": [platform.system(), platform.release(), platform.machine()]}


def key_of(parts: dict) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:20]


def clone(src: Path, dst: Path) -> None:
    """Copy a file or tree; on APFS a clone (no data is copied)."""
    if platform.system() == "Darwin":
        subprocess.run(["cp", "-c", "-R", str(src), str(dst)], check=True)
    elif src.is_dir():
        shutil.copytree(src, dst)
    else:
        shutil.copy2(src, dst)


def discard(path: Path) -> None:
    """Remove a checkpoint: it leaves its name in one step, so no other run ever finds a part of it."""
    gone = path.with_name(f".del-{path.name}-{os.getpid()}")
    try:
        path.rename(gone)
    except OSError:                      # another run removed it
        return
    shutil.rmtree(gone, ignore_errors=True)


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:                      # it exists and belongs to somebody else
        pass
    return True


def storage_files(image: Path) -> list[Path]:
    """Every file a disk image reads from: itself, its backing files and the extents of a vmdk."""
    out = subprocess.run(["qemu-img", "info", "-U", "--backing-chain", "--output=json", str(image)],
                         check=True, capture_output=True, text=True).stdout
    files = []
    for item in json.loads(out):
        extents = item.get("format-specific", {}).get("data", {}).get("extents", [])
        files += [item["filename"], *(extent["filename"] for extent in extents)]
    return [Path(name) for name in files]


class BootCheckpoint:
    """The checkpoint decision of one power-on. ``resume`` is set when a stored boot fits; ``reason`` says why not.
    observed: a traced boot, which is no source of checkpoints."""

    def __init__(self, mode: str, parts: dict, script: list[tuple[int, str]], budget_ns: int, blocker: str | None,
                 observed: bool = False):
        self.observed = observed
        self.parts = parts
        self.key = key_of(parts)
        self.root = Path(os.environ.get("A6700_BOOT_CKPT_DIR") or PROJECT_ROOT / ROOT_REL)
        self.dir = self.root / self.key
        self.script = script
        try:
            self.meta = json.loads((self.dir / "meta.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.meta = {}
        self.resume = False
        self.save = False            # this real boot stores a checkpoint when it gets there
        self.stored: dict | None = None
        if mode == "real":
            self.reason = "--boot real"
        elif blocker:
            self.reason = blocker
        elif budget_ns < SAVE_NS:
            self.reason = f"the budget ends before the checkpoint time ({SAVE_NS / 1e9:.1f} s)"
        elif not self.meta:
            self.reason = "no checkpoint of this binary, options, inputs, storage and keys yet"
            if observed:
                self.reason += "; a traced boot stores none, a run without the trace does"
            self.save = not observed
        else:
            late = [ms for ms, _ in script if SAVE_NS < ms * 1_000_000 <= self.meta["ap_ns"]]
            if late:
                self.reason = f"the key script has an event at {late[0]} ms, just before the stored stop"
            else:
                self.resume, self.reason = True, "the key fits"

    def describe(self) -> str:
        if self.resume:
            at = f"{self.meta['ap_ns'] / 1e9:.3f} s"
            return ((f"the trace starts at guest time {at}; --boot real records the boot too\n" if self.observed else "")
                    + f"boot: RESUMED from checkpoint {self.key} at guest {at} (made by run "
                    f"{self.meta['run']}, {self.meta['created']}); --boot real boots from ROM")
        return f"boot: REAL power-on from ROM ({self.reason})"

    def refused(self, why: str) -> None:
        """The stored boot does not fit: remove it and boot from ROM (which stores a new one, unless it is observed)."""
        self.resume, self.save, self.reason = False, not self.observed, f"the checkpoint was refused: {why}"
        discard(self.dir)

    # ---- files
    def place(self, run: Path, overlays: dict[str, tuple[Path, str]]) -> None:
        """Before the machines start: storage, logs and pictures of the stored boot go into the new run directory. overlays:
        the storage images of this run and what each is based on (path, format); the run writes only its own copies."""
        try:
            os.utime(self.dir)           # first: prune() of another run removes the least recently used
            missing = [name for name in self.meta["files"] if not (self.dir / name).exists()]
            if missing:
                raise CheckpointRefused(f"files are missing: {', '.join(missing)}")
            for name in CLONED + LOGS:
                src, dst = self.dir / name, run / name
                if name in self.meta["files"]:
                    if dst.is_dir():
                        shutil.rmtree(dst)
                    clone(src, dst)
            for name, (base, form) in overlays.items():
                subprocess.run(["qemu-img", "rebase", "-u", "-b", str(base), "-F", form, str(run / name)], check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckpointRefused(str(exc)) from exc

    # ---- machines
    @staticmethod
    def _all(qmp: dict, value) -> None:
        """Set the checkpoint property on every machine at the same time; the first error is raised."""
        errors: list[str] = []

        def one(name: str) -> None:
            try:
                qmp[name].command("qom-set", {"path": "/machine", "property": "checkpoint", "value": value(name)},
                                  timeout_s=300.0)
            except Exception as exc:     # any failure of one machine is the caller's decision
                errors.append(str(exc))

        threads = [threading.Thread(target=one, args=(name,)) for name in qmp]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if errors:
            raise CheckpointRefused("; ".join(errors)[:600])

    def base(self, qmp: dict) -> bool:
        """Real boot, links up, before the first cont: remember the state machine init left. False: no checkpoint then."""
        try:
            self._all(qmp, lambda name: "base")
        except CheckpointRefused as exc:
            self.save, self.reason = False, f"{self.reason}; none will be stored: {exc}"
            return False
        return True

    def load(self, qmp: dict) -> dict:
        """The stored machines into the fresh ones; returns the launcher's lockstep state."""
        self._all(qmp, lambda name: f"load:{self.dir / name}")
        return json.loads((self.dir / "lockstep.json").read_text(encoding="utf-8"))

    def store(self, qmp: dict, run: Path, lockstep: dict, ap_ns: int, keys) -> None:
        """Called at a boundary at or after SAVE_NS (all machines paused, links drained). Never ends the run."""
        self.save = False
        started = time.monotonic()
        late = [ms for ms, _ in self.script if SAVE_NS < ms * 1_000_000 <= ap_ns]
        if keys is not None and (keys.live_used or keys.pending or late):
            self.stored = {"key": None, "reason": "keys were pressed outside the key script, or one is still due"}
            return
        tmp = self.root / f".tmp-{self.key}-{os.getpid()}"
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            self._all(qmp, lambda name: f"save:{tmp / name}")
            for name in CLONED + LOGS:
                if (run / name).exists():
                    clone(run / name, tmp / name)
            (tmp / "lockstep.json").write_text(json.dumps(lockstep), encoding="utf-8")
            meta = {"schema": SCHEMA, "key": self.key, "ap_ns": ap_ns, "run": run.name,
                    "files": sorted(p.name for p in tmp.iterdir()),
                    "created": time.strftime("%Y-%m-%d %H:%M:%S"), "parts": self.parts}
            (tmp / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
            if not self.dir.exists():        # another run with the same key may have been faster
                tmp.rename(self.dir)
            self.prune()
            self.stored = {"key": self.key, "ap_ns": ap_ns, "host_s": round(time.monotonic() - started, 2)}
        except (CheckpointRefused, OSError, subprocess.SubprocessError) as exc:
            self.stored = {"key": None, "reason": str(exc)[:600]}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        print("a6700 power-on: boot checkpoint "
              + (f"{self.key} stored at guest {ap_ns / 1e9:.3f} s in {self.stored['host_s']} s" if self.stored["key"]
                 else f"not stored: {self.stored['reason']}"), file=sys.stderr, flush=True)

    def prune(self) -> None:
        """Keep the last used checkpoints; clear away what killed runs left half stored or half removed."""
        for part in [*self.root.glob(".tmp-*-*"), *self.root.glob(".del-*-*")]:
            if not pid_alive(int(part.name.rsplit("-", 1)[1])):
                shutil.rmtree(part, ignore_errors=True)
        kept = sorted((p for p in self.root.iterdir() if (p / "meta.json").is_file() and not p.name.startswith(".")),
                      key=lambda p: p.stat().st_mtime, reverse=True)
        for old in kept[KEEP:]:
            discard(old)

    def report(self) -> dict:
        return {"mode": "resumed" if self.resume else "real", "key": self.key, "reason": self.reason,
                "from_ap_ns": self.meta.get("ap_ns") if self.resume else 0, "stored": self.stored}


def wait_links(run: Path, second_sio: bool, timeout_s: float = LINK_WAIT_S) -> str | None:
    """Wait until every machine has its links' sockets open; None, or what is missing. The first frame of each link leaves at
    the first stop, so before the first cont nothing is on the way."""
    want = {"dw.log": ["AP connected"] + (["CP connected"] if second_sio else []),
            "ap.log": ["(AP master): chardev connected", "sio ch0: chardev connected"],
            "cp.log": ["(CP slave): chardev connected"] + (["sio ch5: chardev connected"] if second_sio else [])}
    end = time.monotonic() + timeout_s
    while True:
        missing = [f"{log}: {text}" for log, texts in want.items() for text in texts
                   if text not in (run / log).read_text(encoding="utf-8", errors="replace")]
        if not missing or time.monotonic() > end:
            return "; ".join(missing) or None
        time.sleep(0.01)
