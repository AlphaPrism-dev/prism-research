"""Fast resilient RAM-only uploader & hot-reloader for ILCE-7C FW 2.03 (054C:0D29 -> 054C:0336).

Features:
- Separate child process (--enter-only) for 054C:0D29 -> 054C:0336 so 054C:0336 opens in a clean libusb context.
- 48 KiB chunks + gzip compression ON by default (--no-gzip to disable) + same-session clear_halt retry BEFORE doing a full USB reconnect.
- Automatic chunk resume keyed by (launcher pid, tar sha256) so interrupted uploads skip already-sent chunks.
- RAM-only hot-reload (--push-mod <path>): uploads 48 KiB chunks (u000..uNNN) + push_go; the on-camera
  watcher assembles and atomically swaps /tmp_bt/mods/<Mod>.mod and triggers /tmp_bt/mlv2/reload.
"""
import argparse
import gzip
import hashlib
import json
import re
import socket
import struct
import subprocess
import sys
import time
import types
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(line_buffering=True)

ROOT = Path(__file__).resolve().parents[3]
PROGRESS_FILE = ROOT / "artifacts/tests/a7c_203_stage_a_filmsim/flash_progress.json"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".cache/Sony-PMCA-RE"))
sys.modules["pmca.apk"] = types.ModuleType("pmca.apk")

from src.a6400.mod_manager.tools_bundle import configure_libusb_backend  # noqa: E402
configure_libusb_backend()

import usb.core  # noqa: E402
import usb.util  # noqa: E402
from pmca.usb.driver.generic import GenericUsbDriver, MscBbbDriver  # noqa: E402
from pmca.usb.driver.generic.libusb import UsbBackend  # noqa: E402
from pmca.usb.sony import SonySenserAuthDevice, SonySenserDevice  # noqa: E402

STAGE_DIR = ROOT / "artifacts/tests/a7c_203_stage_a_filmsim"
DEFAULT_MOD = ROOT / "mods/ilce_7c_203/FilmSimulations.mod"
USB_SWITCH_BIN = ROOT / "artifacts/tests/usb_pc_remote_a7c_203/usb_pc_remote_arm"
CHUNK_SZ = 48 * 1024


def enter_senser_child() -> None:
    for _ in range(30):
        if usb.core.find(idVendor=0x054C, idProduct=0x0336) is None:
            break
        time.sleep(0.3)
    udev = None
    for _ in range(200):
        udev = usb.core.find(idVendor=0x054C, idProduct=0x0D29)
        if udev is not None:
            break
        time.sleep(0.3)
    if udev is None:
        raise RuntimeError("NO_0D29")
    time.sleep(0.5)
    for attempt in range(2):
        try:
            if attempt > 0:
                try:
                    usb.util.claim_interface(udev, 0)
                    udev.clear_halt(0x81)
                    udev.clear_halt(0x02)
                except Exception:
                    pass
            drv = MscBbbDriver(UsbBackend(udev))
            auth = SonySenserAuthDevice(drv)
            auth.start()
            auth.authenticate()
            print("054C:0D29 authenticated -> switching to 054C:0336")
            return
        except Exception as e:
            if attempt == 1:
                raise
            print(f"   [enter retry after: {e}]")
            time.sleep(0.5)


if "--enter-only" in sys.argv:
    enter_senser_child()
    sys.exit(0)


class SenserSession:
    def __init__(self) -> None:
        self.dev = None
        self.sdev = None
        self.auth = None
        self.connect()

    def connect(self) -> None:
        for attempt in range(3):
            try:
                already_0336 = usb.core.find(idVendor=0x054C, idProduct=0x0336) is not None
                if not already_0336:
                    subprocess.run([sys.executable, __file__, "--enter-only"], check=True)
                    time.sleep(0.4)
                dev = None
                for _ in range(60):
                    dev = usb.core.find(idVendor=0x054C, idProduct=0x0336)
                    if dev is not None:
                        break
                    time.sleep(0.25)
                if dev is None:
                    raise RuntimeError("NO_0336")
                if not already_0336:
                    time.sleep(0.6)
                self.dev = dev
                drv = GenericUsbDriver(UsbBackend(dev))
                self.auth = SonySenserAuthDevice(drv)
                self.sdev = SonySenserDevice(drv)
                if already_0336:
                    try:
                        self.jiritsu(0x02, b"\x00\x00")
                        return
                    except Exception:
                        self.clear_pipes()
                for auth_try in range(3):
                    try:
                        self.auth.start()
                        self.auth.authenticate()
                        self.jiritsu(0x02, b"\x00\x00")
                        return
                    except Exception:
                        if auth_try == 2:
                            raise
                        self.clear_pipes()
                        time.sleep(0.4)
            except Exception as e:
                if attempt == 2:
                    raise
                print(f"   [connect retry {attempt+1}: {e}]")
                self.close()
                time.sleep(2.5)

    def clear_pipes(self) -> None:
        if self.dev is None:
            return
        for ep in (0x81, 0x02, 0x82, 0x01):
            try:
                self.dev.clear_halt(ep)
            except Exception:
                pass
        time.sleep(0.25)

    def close(self) -> None:
        if self.sdev is not None:
            try:
                self.jiritsu(0x02, b"\x00\x01", check=False)
            except Exception:
                pass
        if self.auth is not None:
            try:
                self.auth.stop()
            except Exception:
                pass
        if self.dev is not None:
            try:
                usb.util.dispose_resources(self.dev)
            except Exception:
                pass
        self.dev = None
        self.sdev = None
        self.auth = None

    def reconnect(self) -> None:
        print("   [reconnecting 054C:0336...]")
        self.close()
        time.sleep(0.8)
        self.connect()

    def jiritsu(self, cmd: int, body: bytes, check: bool = True) -> tuple[int, bytes]:
        time.sleep(0.03)
        res, data = self.sdev.sendSenserPacket(0x40, struct.pack("<HH", 0x1001, cmd) + body)
        data = bytes(data)
        if res != 0 or len(data) < 4:
            raise RuntimeError(f"Senser error cmd=0x{cmd:04x} res={res} len={len(data)}")
        status = struct.unpack_from("<I", data)[0]
        if check and status != 0:
            raise RuntimeError(f"Jiritsu cmd=0x{cmd:04x} status=0x{status:08x}")
        return status, data[4:]

    def j_set_path(self, target_path: str) -> None:
        self.jiritsu(0x0F, b"\x00" + target_path.encode("ascii") + b"\x00")

    def j_write(self, target_path: str, payload: bytes) -> None:
        for attempt in range(5):
            try:
                self.j_set_path(target_path)
                self.jiritsu(0x10, b"\x00\xff\x00" + payload)
                return
            except Exception as e:
                if attempt == 4:
                    raise
                name = target_path.split("/")[-1]
                if "0x1000001c" in str(e):
                    print(f"   [camera rejected {name} (0x1000001c); clearing partial file and retrying same session]")
                    try:
                        self.j_delete(target_path)
                    except Exception:
                        pass
                    time.sleep(1.5)
                    continue
                if attempt == 0:
                    print(f"   [same-session retry for {name}: {e}]")
                    self.clear_pipes()
                else:
                    print(f"   [write retry {attempt} for {name}: {e}]")
                    self.reconnect()
                try:
                    self.j_delete(target_path)
                except Exception:
                    pass

    def j_read(self, target_path: str) -> tuple[int, bytes]:
        for attempt in range(4):
            try:
                self.j_set_path(target_path)
                return self.jiritsu(0x11, b"\x00\xff\x00", check=False)
            except Exception as e:
                if attempt == 3:
                    raise
                if attempt == 0:
                    self.clear_pipes()
                else:
                    print(f"   [read retry {attempt}: {e}]")
                    self.reconnect()
        raise RuntimeError("unreachable")

    def j_delete(self, target_path: str) -> int:
        self.j_set_path(target_path)
        st, _ = self.jiritsu(0x12, b"\x00\xff", check=False)
        return st


def parse_launcher_pid(receipt: str) -> str | None:
    m = re.search(r"A7M3_RAM_LAUNCH_START pid=(\d+)", receipt)
    return m.group(1) if m else None


def load_progress(progress_file: Path = PROGRESS_FILE) -> dict:
    if progress_file.exists():
        try:
            return json.loads(progress_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_progress(data: dict, progress_file: Path = PROGRESS_FILE) -> None:
    progress_file.parent.mkdir(parents=True, exist_ok=True)
    progress_file.write_text(json.dumps(data), encoding="utf-8")


def prepare_mod_payload(mod_path: Path, *, auto_on: bool = True, use_gzip: bool = True) -> tuple[str, bytes]:
    """Load a .mod, optionally set SMOD_V2_FLAG_AUTO_ON, and optionally gzip-compress it."""
    mod_bytes = bytearray(mod_path.read_bytes())
    # Optionally set SMOD_V2_FLAG_AUTO_ON (0x08) in the in-RAM upload buffer (offset 8,
    # outside code_fnv1a_32) so MLV2 auto-enables the mod after a cold reflash without manual MENU toggle.
    if auto_on and len(mod_bytes) >= 12 and mod_bytes[:4] == b"SMOD":
        flags = struct.unpack_from("<I", mod_bytes, 8)[0]
        if (flags & 0x08) == 0:
            struct.pack_into("<I", mod_bytes, 8, flags | 0x08)
            print(f"Set SMOD_V2_FLAG_AUTO_ON (flags 0x{flags:x} -> 0x{flags|0x08:x}) in RAM upload")
    raw = bytes(mod_bytes)
    mod_name = mod_path.name
    if use_gzip:
        gz = gzip.compress(raw, compresslevel=6)
        if len(gz) < len(raw):
            return mod_name + ".gz", gz
    return mod_name, raw


def wifi_push_mod(
    mod_path: Path,
    host_spec: str,
    *,
    auto_on: bool = True,
    use_gzip: bool = True,
    timeout_s: float = 5.0,
) -> tuple[str, int, float]:
    """Push a .mod / .mod.gz to the opt-in ram_launch Wi-Fi TCP listener without leaving PC Remote."""
    if ":" in host_spec:
        host, port_s = host_spec.rsplit(":", 1)
        port = int(port_s)
    else:
        host, port = host_spec, 49152
    t0 = time.monotonic()
    mod_name, payload = prepare_mod_payload(mod_path, auto_on=auto_on, use_gzip=use_gzip)
    with socket.create_connection((host, port), timeout=timeout_s) as sock:
        sock.sendall((mod_name + "\n").encode("ascii") + payload)
        sock.shutdown(socket.SHUT_WR)
    dt = time.monotonic() - t0
    print(f"[{dt:.2f}s] Wi-Fi pushed {mod_name} ({len(payload)} B) -> {host}:{port}")
    return mod_name, len(payload), dt


def push_mod_via_watcher(sess: SenserSession, mod_path: Path, t0: float, *, auto_on: bool = True, use_gzip: bool = False) -> None:
    mod_name, mod_bytes = prepare_mod_payload(mod_path, auto_on=auto_on, use_gzip=use_gzip)
    n_chunks = (len(mod_bytes) + CHUNK_SZ - 1) // CHUNK_SZ
    print(f"[{time.monotonic()-t0:.1f}s] Hot-pushing {mod_name} ({len(mod_bytes)} B in {n_chunks}x{CHUNK_SZ // 1024} KiB chunks)...")
    try:
        sess.j_delete("/tmp/jiritsu/../../tmp_bt/mlv2/push_res")
    except Exception:
        pass
    for idx, off in enumerate(range(0, len(mod_bytes), CHUNK_SZ)):
        chunk = mod_bytes[off : off + CHUNK_SZ]
        sess.j_write(f"/tmp/jiritsu/../../tmp_bt/mlv2/u{idx:03d}", chunk)
        print(f"   mod chunk u{idx:03d} ({len(chunk)} B)")
    extra_idx = n_chunks
    while extra_idx < n_chunks + 16:
        try:
            if sess.j_delete(f"/tmp/jiritsu/../../tmp_bt/mlv2/u{extra_idx:03d}") != 0:
                break
        except Exception:
            break
        extra_idx += 1
    sess.j_write("/tmp/jiritsu/../../tmp_bt/mlv2/push_go", mod_name.encode("ascii"))
    time.sleep(1.5)
    for _ in range(20):
        st, raw = sess.j_read("/tmp/jiritsu/../../tmp_bt/mlv2/push_res")
        if not (st == 0 and raw):
            time.sleep(0.5)
            continue
        if st == 0 and raw:
            res = raw.decode(errors="replace").strip()
            print(f"[{time.monotonic()-t0:.1f}s] Watcher result: {res}")
            if not res.startswith("PUSH_OK"):
                raise RuntimeError(f"Watcher push failed: {res}")
            return
    raise RuntimeError("Timed out waiting for /tmp_bt/mlv2/push_res")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--push-mod", type=Path, default=None, help="Hot-push/reload a single .mod via the RAM watcher")
    ap.add_argument("--no-default-mod", action="store_true", help="Skip pushing FilmSimulations.mod after base install")
    ap.add_argument("--no-auto-on", action="store_true", help="Do not set SMOD_V2_FLAG_AUTO_ON on uploaded .mod")
    ap.add_argument("--arm-test", default=None, help="Write /tmp_bt/mods/filmsim_test (e.g. '90 150') in RAM")
    ap.add_argument("--pull-log", type=Path, default=None, help="Read /tmp_bt/mods/film_sim_live.log to a local file")
    ap.add_argument("--gzip", dest="gzip", action="store_true", default=True, help="Gzip-compress MLV2.TAR and hot-pushed .mod payloads (default: on)")
    ap.add_argument("--no-gzip", dest="gzip", action="store_false", help="Disable gzip compression for MLV2.TAR and hot-pushed .mod payloads")
    ap.add_argument("--enable-wifi", nargs="?", const="49152", default=None, help="Enable opt-in Wi-Fi push listener on camera (default port 49152) during USB session")
    ap.add_argument("--wifi", default=None, help="Hot-push --push-mod over Wi-Fi TCP (<ip[:port]>) without leaving PC Remote")
    ap.add_argument("--pc-remote-a1", action="store_true", help="Stage 1 (A1): install RAM-only Bkup_Read GOT override for PC Remote (replug USB to switch)")
    ap.add_argument("--auto-pc-remote", action="store_true", help="Stage 2 (A2): install A1 + trigger CmnViewNetworkUtil::startRemoteUSB() after Senser closes")
    ap.add_argument("--usb-switch-delay", type=int, default=1, help="Seconds to wait after Senser closes before firing A2 startRemoteUSB() (default: 1)")
    ap.add_argument("--no-wait-pc-remote", action="store_true", help="Do not wait for 054C:0D2B enumeration after --auto-pc-remote")
    ap.add_argument("--stage-dir", type=Path, default=STAGE_DIR, help="Staging directory holding libJit.so and MLV2.TAR")
    ap.add_argument("--usb-switch-bin", type=Path, default=USB_SWITCH_BIN, help="Path to usb_pc_remote_arm helper binary")
    args = ap.parse_args()
    stage_dir = args.stage_dir
    progress_file = stage_dir / "flash_progress.json"
    usb_switch_bin = args.usb_switch_bin

    if args.wifi is not None:
        if args.push_mod is None:
            raise RuntimeError("--wifi requires --push-mod <path>")
        wifi_push_mod(args.push_mod, args.wifi, auto_on=not args.no_auto_on, use_gzip=args.gzip)
        print("HOT-RELOAD QUEUED via Wi-Fi! Nudge MENU on the camera to activate.")
        return

    t0 = time.monotonic()
    sess = SenserSession()
    try:
        st0, raw0 = sess.j_read("/tmp/jiritsu/../../tmp_bt/mlv2/receipt")
        receipt = raw0.decode(errors="replace") if st0 == 0 else ""
        print("=== initial receipt ===")
        print(receipt)

        if args.push_mod is not None:
            if "A7M3_RAM_WATCH_READY" not in receipt:
                raise RuntimeError("Camera is not running the RAM watcher (A7M3_RAM_WATCH_READY missing). Run base flash first.")
            use_gzip = args.gzip
            if use_gzip and "gzip=1" not in receipt:
                print(f"[{time.monotonic()-t0:.1f}s] Note: running watcher lacks gzip=1 marker; falling back to uncompressed hot-push.")
                use_gzip = False
            push_mod_via_watcher(sess, args.push_mod, t0, auto_on=not args.no_auto_on, use_gzip=use_gzip)
            if args.arm_test:
                payload = (args.arm_test.strip() + "\n").encode("ascii")
                sess.j_write("/tmp/jiritsu/../../tmp_bt/mods/filmsim_test", payload)
                print(f"[{time.monotonic()-t0:.1f}s] Armed /tmp_bt/mods/filmsim_test: {args.arm_test!r}")
            print(f"[{time.monotonic()-t0:.1f}s] HOT-RELOAD QUEUED! Open or nudge MENU on the camera to activate.")
            return

        if args.pull_log is not None and args.push_mod is None and not args.arm_test:
            st_l, raw_l = sess.j_read("/tmp/jiritsu/../../tmp_bt/mods/film_sim_live.log")
            if st_l != 0:
                raise RuntimeError(f"Could not read film_sim_live.log (st={hex(st_l)})")
            args.pull_log.parent.mkdir(parents=True, exist_ok=True)
            args.pull_log.write_bytes(raw_l)
            print(f"[{time.monotonic()-t0:.1f}s] Pulled film_sim_live.log ({len(raw_l)} B) -> {args.pull_log}")
            return

        if args.arm_test and args.push_mod is None and "A7M3_RAM_INSTALLED" in receipt:
            payload = (args.arm_test.strip() + "\n").encode("ascii")
            sess.j_write("/tmp/jiritsu/../../tmp_bt/mods/filmsim_test", payload)
            print(f"[{time.monotonic()-t0:.1f}s] Armed /tmp_bt/mods/filmsim_test: {args.arm_test!r}")
            return

        if "A7M3_RAM_INSTALLED" not in receipt:
            libjit = (stage_dir / "libJit.so").read_bytes()
            raw_tar = (stage_dir / "MLV2.TAR").read_bytes()
            tar_bytes = gzip.compress(raw_tar, compresslevel=6) if args.gzip else raw_tar
            tar_sha = hashlib.sha256(tar_bytes).hexdigest()

            if "A7M3_RAM_USB_WAIT" not in receipt or "A7M3_RAM_USB_TIMEOUT" in receipt:
                print(f"[{time.monotonic()-t0:.1f}s] Phase 1: uploading libJit.so ({len(libjit)} B)...")
                if "A7M3_RAM_USB_TIMEOUT" in receipt:
                    sess.j_delete("/tmp/jiritsu/../../tmp_bt/mlv2/receipt")
                    sess.j_delete("/tmp/jiritsu/../../tmp_bt/mlv2/usb_ready")
                lj_ok = False
                for lj_try in range(4):
                    try:
                        sess.j_set_path("/tmp/jiritsu/libJit.so")
                        sess.jiritsu(0x10, b"\x00\xff\x00" + libjit)
                        try:
                            sess.j_delete("/tmp/jiritsu/libJit.so")
                        except Exception:
                            pass
                        lj_ok = True
                        break
                    except Exception as e:
                        print(f"   [libJit.so try {lj_try+1} err: {e}; reconnecting & checking receipt...]")
                        sess.reconnect()
                        st_chk, raw_chk = sess.j_read("/tmp/jiritsu/../../tmp_bt/mlv2/receipt")
                        if st_chk == 0 and b"A7M3_RAM_USB_WAIT" in raw_chk:
                            print("   [libJit.so already triggered!]")
                            lj_ok = True
                            break
                if not lj_ok:
                    raise RuntimeError("Phase 1 libJit.so upload failed after 4 attempts")
                time.sleep(0.3)
                st, raw = -1, b""
                for _ in range(45):
                    st, raw = sess.j_read("/tmp/jiritsu/../../tmp_bt/mlv2/receipt")
                    if st == 0 and b"A7M3_RAM_USB_WAIT" in raw:
                        receipt = raw.decode(errors="replace")
                        break
                    time.sleep(0.35)
                if st != 0 or b"A7M3_RAM_USB_WAIT" not in raw:
                    raise RuntimeError(f"No A7M3_RAM_USB_WAIT; st={hex(st)} receipt:\n{raw.decode(errors='replace')}")
            else:
                print(f"[{time.monotonic()-t0:.1f}s] Phase 1: worker already waiting (A7M3_RAM_USB_WAIT)...")

            pid = parse_launcher_pid(receipt) or "unknown"
            prog = load_progress(progress_file)
            done_set = set(prog.get("done", [])) if (prog.get("pid") == pid and prog.get("sha") == tar_sha) else set()
            n_chunks = (len(tar_bytes) + CHUNK_SZ - 1) // CHUNK_SZ
            # Never trust remembered progress: read each chunk back and compare before skipping it.
            for idx in sorted(done_set):
                off = idx * CHUNK_SZ
                want = tar_bytes[off : off + CHUNK_SZ]
                try:
                    st_v, raw_v = sess.j_read(f"/tmp/jiritsu/../../tmp_bt/mlv2/p{idx:03d}")
                except Exception:
                    st_v, raw_v = -1, b""
                if st_v != 0 or bytes(raw_v) != want:
                    print(f"   [chunk p{idx:03d} on camera is missing/corrupt; will re-send]")
                    done_set.discard(idx)
            if done_set:
                print(f"[{time.monotonic()-t0:.1f}s] Resuming base MLV2.TAR ({len(done_set)}/{n_chunks} chunks already on camera)...")
            else:
                print(f"[{time.monotonic()-t0:.1f}s] Uploading slim base MLV2.TAR{' (gzip)' if args.gzip else ''} ({len(tar_bytes)} B in {n_chunks}x{CHUNK_SZ // 1024} KiB chunks)...")

            for idx, off in enumerate(range(0, len(tar_bytes), CHUNK_SZ)):
                if idx in done_set:
                    continue
                chunk = tar_bytes[off : off + CHUNK_SZ]
                sess.j_write(f"/tmp/jiritsu/../../tmp_bt/mlv2/p{idx:03d}", chunk)
                done_set.add(idx)
                save_progress({"pid": pid, "sha": tar_sha, "done": sorted(done_set)}, progress_file)
                print(f"   chunk p{idx:03d}/{n_chunks-1:03d} ({len(chunk)} B)")

            sess.j_write("/tmp/jiritsu/../../tmp_bt/mlv2/usb_ready", b"gz\n" if args.gzip else b"1\n")
            print(f"[{time.monotonic()-t0:.1f}s] Base TAR uploaded; waiting for guard install...")
            time.sleep(1.2)
            receipt = ""
            term_markers = (
                "A7M3_RAM_WATCH_READY",
                "A7M3_RAM_GUARD_REFUSED",
                "A7M3_RAM_VERIFY_FAILED",
                "A7M3_RAM_BAD_MEMBER",
                "A7M3_RAM_REFUSED",
            )
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                st, raw = sess.j_read("/tmp/jiritsu/../../tmp_bt/mlv2/receipt")
                if st == 0 and raw:
                    receipt = raw.decode(errors="replace")
                    if any(m in receipt for m in term_markers):
                        break
                time.sleep(0.4)
            print("=== receipt ===")
            print(receipt)
            if "A7M3_RAM_INSTALLED" not in receipt:
                raise RuntimeError(f"guard install not finished:\n{receipt}")
            save_progress({}, progress_file)

        if not args.no_default_mod and DEFAULT_MOD.exists():
            if "A7M3_RAM_WATCH_READY" in receipt:
                use_gz_def = args.gzip and ("gzip=1" in receipt)
                if args.gzip and not use_gz_def:
                    print(f"[{time.monotonic()-t0:.1f}s] Note: running watcher lacks gzip=1 marker; falling back to uncompressed hot-push.")
                push_mod_via_watcher(sess, DEFAULT_MOD, t0, auto_on=not args.no_auto_on, use_gzip=use_gz_def)
            else:
                print("Note: A7M3_RAM_WATCH_READY not in receipt; skipping hot-push.")

        if args.arm_test:
            payload = (args.arm_test.strip() + "\n").encode("ascii")
            sess.j_write("/tmp/jiritsu/../../tmp_bt/mods/filmsim_test", payload)
            print(f"[{time.monotonic()-t0:.1f}s] Armed /tmp_bt/mods/filmsim_test: {args.arm_test!r}")

        if args.enable_wifi is not None and "A7M3_RAM_WATCH_READY" in receipt:
            wport = str(int(args.enable_wifi))
            sess.j_write("/tmp/jiritsu/../../tmp_bt/mlv2/wifi_enable", (wport + "\n").encode("ascii"))
            print(f"[{time.monotonic()-t0:.1f}s] Enabled opt-in Wi-Fi push listener on port {wport}")

        if args.pull_log is not None:
            st_l, raw_l = sess.j_read("/tmp/jiritsu/../../tmp_bt/mods/film_sim_live.log")
            if st_l != 0:
                raise RuntimeError(f"Could not read film_sim_live.log (st={hex(st_l)})")
            args.pull_log.parent.mkdir(parents=True, exist_ok=True)
            args.pull_log.write_bytes(raw_l)
            print(f"[{time.monotonic()-t0:.1f}s] Pulled film_sim_live.log ({len(raw_l)} B) -> {args.pull_log}")

        if args.pc_remote_a1 or args.auto_pc_remote:
            if not usb_switch_bin.exists():
                raise RuntimeError(f"Missing {usb_switch_bin}; run mods/usb_pc_remote/build_wsl.sh first")
            sw_mode = "a2" if args.auto_pc_remote else "a1"
            sw_delay = max(0, min(15, int(args.usb_switch_delay)))
            sw_bytes = usb_switch_bin.read_bytes()
            try:
                sess.j_delete("/tmp/jiritsu/../../tmp_bt/mlv2/usb_pc_remote_bin")
            except Exception:
                pass
            sess.j_write("/tmp/jiritsu/../../tmp_bt/mlv2/usb_pc_remote_bin", sw_bytes)
            sess.j_write("/tmp/jiritsu/../../tmp_bt/mlv2/usb_switch_req", f"{sw_mode} {sw_delay}\n".encode("ascii"))
            print(f"[{time.monotonic()-t0:.1f}s] Queued RAM-only PC Remote ({sw_mode}, delay={sw_delay}s)")

        print(f"[{time.monotonic()-t0:.1f}s] DONE!")
    finally:
        sess.close()

    if args.auto_pc_remote and not args.no_wait_pc_remote:
        print("Waiting for 054C:0D2B (PC Remote) enumeration...")
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            if usb.core.find(idVendor=0x054C, idProduct=0x0D2B) is not None:
                print("PC Remote (054C:0D2B) enumerated!")
                return
            time.sleep(0.35)
        raise RuntimeError("054C:0D2B did not enumerate within 20s; check /tmp_bt/mlv2/usb_switch.log or replug USB.")


if __name__ == "__main__":
    main()
