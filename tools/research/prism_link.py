#!/usr/bin/env python3
"""Host CLI for Prism Link (Dev) (`PrismLink.mod`).

Drives the in-camera developer/agent backplane over Senser (`j_write`/`j_read` to
volatile `/tmp_bt/prism/`) or PC Remote PTP `0x9207` (`0xD2FF` 8-bit arg latch +
`0xD2FE` 8-bit op), reusing `flash_ram_fast.SenserSession` and
`filmsim_auto_eval._reopen_ptp_no_close`.

Tracks `(pid, uptime_ms)` across invocations in a small local state file and flags
`WARM_REBOOT_DETECTED` immediately if PID changes or uptime decreases.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PL_DIR = "/tmp_bt/prism"
PL_CMD = f"{PL_DIR}/cmd"
PL_STATUS = f"{PL_DIR}/status.json"
PL_RESULTS = f"{PL_DIR}/results.txt"
PL_SELFTEST = f"{PL_DIR}/selftest.txt"
PL_EVENTS = f"{PL_DIR}/events.txt"
PL_MAPS = f"{PL_DIR}/maps.txt"
PL_PEEK = f"{PL_DIR}/peek.bin"
PL_READ = f"{PL_DIR}/read.bin"
PL_MODS_JSON = f"{PL_DIR}/mods.json"
PL_SHOT = f"{PL_DIR}/shot.ppm"
PL_SHOT_RAW = f"{PL_DIR}/shot.bin"

PTP_ARG_CODE = 0xD2FF
PTP_OP_CODE = 0xD2FE
PTP_MENU_CODE = 0xD2F1

PL_SHOT_RAW_MAGIC = 0x48534C50  # "PLSH"
PL_PTP_RD_MAGIC = 0x30524C50    # "PLR0"
PL_PTP_SEEK_MAGIC = 0x30534C50  # "PLS0"
PL_PTP_WR_MAGIC = 0x30574C50    # "PLW0"
PL_PTP_UP_MAGIC = 0x30554C50    # "PLU0"

PL_CH_STATUS = 0
PL_CH_RESULTS = 1
PL_CH_MODS = 2
PL_CH_EVENTS = 3
PL_CH_MAPS = 4
PL_CH_PEEK = 5
PL_CH_READ = 6
PL_CH_SELFTEST = 7
PL_CH_SHOT_BUF = 8
PL_CH_LOADER_LOG = 9

SONY_VID = 0x054C
PC_REMOTE_PIDS = (0x0D2B, 0x0CAA, 0x0C93, 0x0D9A)
MSC_PIDS = (0x0D29, 0x0CA8, 0x0C91, 0x0D98)

DEFAULT_STATE_FILE = ROOT / "artifacts" / "tests" / "prism-link-session" / "last_state.json"

PTP_OPS: dict[str, tuple[int, int]] = {
    "status": (0x01, 0),
    "selftest": (0x02, 0),
    "reload": (0x03, 0),
    "unload-all": (0x04, 0),
    "dump": (0x05, 0),
    "hud-off": (0x06, 0),
    "hud-corner": (0x06, 1),
    "hud-full": (0x06, 2),
    "events-off": (0x07, 0),
    "events-keys": (0x07, 1),
    "events-touch": (0x07, 2),
    "events-uxc": (0x07, 4),
    "events-all": (0x07, 7),
    "events-flush": (0x08, 0),
    "shot": (0x09, 0),
    "shot-sd": (0x09, 0),
    "shot-ram": (0x09, 1),
    "shot-ram-half": (0x09, 2),
    "mods": (0x0A, 0),
    "usb-stock": (0x0B, 0),
    "usb-pcremote": (0x0B, 1),
    "usb-msc": (0x0B, 2),
    "keypad-off": (0x0C, 0),
    "keypad-on": (0x0C, 1),
    "debugger-off": (0x0D, 0),
    "debugger-on": (0x0D, 1),
    "breadcrumbs-off": (0x0E, 0),
    "breadcrumbs-on": (0x0E, 1),
    "prepare-off": (0x0F, 0),
}


def encode_ptp_pair(op: int, arg: int = 0) -> tuple[tuple[int, int], tuple[int, int]]:
    """Return `(code, uint8_val)` sequence: latch `0xD2FF`, then execute `0xD2FE`."""
    if not (0 <= op <= 0xFF and 0 <= arg <= 0xFF):
        raise ValueError(f"op={op:#x} arg={arg:#x} must fit in uint8")
    return ((PTP_ARG_CODE, arg), (PTP_OP_CODE, op))


def encode_ptp_seek(chan: int, offset: int = 0) -> bytes:
    """Build a 12-byte `PLS0` Data-Out payload for PTP `0x9205(0xD2FE)`."""
    return struct.pack("<III", PL_PTP_SEEK_MAGIC, chan & 0xFFFFFFFF, offset & 0xFFFFFFFF)


def encode_ptp_cmd_write(lines: list[str], seq: int | None = None) -> bytes:
    """Build a `PLW0` Data-Out payload writing an `@end`-framed command to `/tmp_bt/prism/cmd`."""
    return struct.pack("<I", PL_PTP_WR_MAGIC) + frame_cmd(lines, seq=seq)


def encode_ptp_upload_chunk(name: str, offset: int, chunk: bytes, *, final: bool = False) -> bytes:
    """Build a `PLU0` Data-Out payload uploading one `.mod` chunk to `/tmp_bt/mods/<name>`."""
    if not name or "/" in name or ".." in name or not name.endswith(".mod"):
        raise ValueError(f"invalid mod filename: {name!r}")
    name_b = name.encode("ascii") + b"\x00"
    flags = 1 if final else 0
    return struct.pack("<III", PL_PTP_UP_MAGIC, flags, offset & 0xFFFFFFFF) + name_b + chunk


def parse_ptp_read_packet(blob: bytes) -> tuple[int, int, bytes]:
    """Parse a `PLR0` Data-In packet from PTP `0x9203(0xD2FE)` -> `(total_len, offset, chunk)`."""
    if len(blob) < 16:
        raise ValueError(f"short PLR0 packet: {len(blob)} B")
    magic, total_len, offset, chunk_len = struct.unpack_from("<IIII", blob, 0)
    if magic != PL_PTP_RD_MAGIC:
        raise ValueError(f"bad PLR0 magic: {magic:#x}")
    if 16 + chunk_len > len(blob):
        raise ValueError(f"truncated PLR0 payload: need {16 + chunk_len}, got {len(blob)}")
    return total_len, offset, blob[16 : 16 + chunk_len]


def decode_plsh_rgba4444(blob: bytes) -> tuple[int, int, bytes]:
    """Decode a `PLSH` RGBA4444 blob into `(width, height, rgba8888_bytes)`."""
    if len(blob) < 16:
        raise ValueError(f"short PLSH header: {len(blob)} B")
    magic, width, height, fmt = struct.unpack_from("<IIII", blob, 0)
    if magic != PL_SHOT_RAW_MAGIC or fmt != 1:
        raise ValueError(f"unsupported PLSH header: magic={magic:#x} fmt={fmt}")
    need = width * height * 2
    if len(blob) < 16 + need:
        raise ValueError(f"truncated PLSH pixels: need {16 + need}, got {len(blob)}")
    pix = blob[16 : 16 + need]
    out = bytearray(width * height * 4)
    j = 0
    for i in range(0, need, 2):
        px = pix[i] | (pix[i + 1] << 8)
        r = (px >> 12) & 0xF
        g = (px >> 8) & 0xF
        b = (px >> 4) & 0xF
        a = px & 0xF
        out[j] = r | (r << 4)
        out[j + 1] = g | (g << 4)
        out[j + 2] = b | (b << 4)
        out[j + 3] = a | (a << 4)
        j += 4
    return width, height, bytes(out)


def encode_rgba_png(width: int, height: int, rgba: bytes) -> bytes:
    """Encode RGBA8888 bytes to PNG (Pillow if available, pure-stdlib zlib fallback)."""
    import zlib

    if len(rgba) != width * height * 4:
        raise ValueError(f"RGBA length mismatch: {len(rgba)} != {width * height * 4}")
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)

    stride = width * 4
    raw = b"".join(b"\x00" + rgba[y * stride : (y + 1) * stride] for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b"")


def save_shot_output(data: bytes, out_path: Path | None, *, raw_ppm: bool = False) -> tuple[bytes, str]:
    """Convert `PLSH` RGBA4444 to transparent PNG by default (or pass through PPM)."""
    if len(data) >= 16 and struct.unpack_from("<I", data, 0)[0] == PL_SHOT_RAW_MAGIC:
        w, h, rgba = decode_plsh_rgba4444(data)
        if raw_ppm:
            rgb = bytearray(w * h * 3)
            for i in range(w * h):
                rgb[i * 3 : i * 3 + 3] = rgba[i * 4 : i * 4 + 3]
            payload = f"P6\n{w} {h}\n255\n".encode("ascii") + bytes(rgb)
            fmt = f"ppm {w}x{h}"
        else:
            payload = encode_rgba_png(w, h, rgba)
            fmt = f"png {w}x{h}"
    else:
        payload = data
        fmt = "raw"
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(payload)
    return payload, fmt


def frame_cmd(lines: list[str], seq: int | None = None) -> bytes:
    """Build an atomic `/tmp_bt/prism/cmd` payload ending with `@end`."""
    out: list[str] = []
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if seq is not None and i == 0 and not s.startswith("@"):
            out.append(f"@{seq} {s}")
        else:
            out.append(s)
    out.append("@end")
    return ("\n".join(out) + "\n").encode("ascii")


def check_warm_reboot(status: dict[str, Any], state_file: Path = DEFAULT_STATE_FILE) -> bool:
    """Compare `(pid, uptime_ms)` against prior call and update state file.

    Returns True if a warm reboot was detected (PID changed or uptime went backward).
    """
    pid = int(status.get("pid", 0))
    uptime_ms = int(status.get("uptime_ms", 0))
    prev: dict[str, Any] | None = None
    if state_file.is_file():
        try:
            prev = json.loads(state_file.read_text(encoding="utf-8"))
        except Exception:
            prev = None
    rebooted = False
    if prev and pid > 0 and int(prev.get("pid", 0)) > 0:
        if pid != int(prev["pid"]) or uptime_ms < int(prev.get("uptime_ms", 0)):
            rebooted = True
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(
            {
                "pid": pid,
                "uptime_ms": uptime_ms,
                "body": status.get("body"),
                "ts_utc": datetime.now(timezone.utc).isoformat(),
                "warm_reboot": rebooted,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return rebooted


def format_diff(before: bytes, after: bytes, base_va: int) -> list[str]:
    """Summarize changed 32-bit words (or trailing bytes) between two peek buffers."""
    n = min(len(before), len(after))
    lines: list[str] = []
    pos = 0
    while pos + 4 <= n:
        w0 = struct.unpack_from("<I", before, pos)[0]
        w1 = struct.unpack_from("<I", after, pos)[0]
        if w0 != w1:
            lines.append(f"+0x{pos:04x} (0x{base_va + pos:08x}): 0x{w0:08x} -> 0x{w1:08x}")
        pos += 4
    while pos < n:
        if before[pos] != after[pos]:
            lines.append(f"+0x{pos:04x} (0x{base_va + pos:08x}): 0x{before[pos]:02x} -> 0x{after[pos]:02x}")
        pos += 1
    if len(before) != len(after):
        lines.append(f"len changed: {len(before)} -> {len(after)}")
    return lines


def senser_path(guest_path: str) -> str:
    """Convert a guest `/tmp_bt/...` path to the Jiritsu `SET_FILE_PATH` traversal form."""
    if guest_path.startswith("/tmp/jiritsu/"):
        return guest_path
    if guest_path.startswith("/tmp_bt/"):
        return "/tmp/jiritsu/../.." + guest_path
    raise ValueError(f"unsupported Senser guest path: {guest_path!r}")


def _unmount_sony_disks() -> None:
    if sys.platform != "darwin":
        return
    import re
    import subprocess

    res = subprocess.run(["diskutil", "list", "external"], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return
    current_disk: str | None = None
    disks: list[str] = []
    for line in res.stdout.splitlines():
        m = re.match(r"^(/dev/disk\d+)\s+\(external", line)
        if m:
            current_disk = m.group(1)
            continue
        if current_disk and ("Untitled" in line or "PMHOME" in line) and current_disk not in disks:
            disks.append(current_disk)
    for disk in disks:
        u = subprocess.run(["diskutil", "unmountDisk", disk], capture_output=True, text=True, check=False)
        print(f"unmountDisk {disk}: rc={u.returncode} {(u.stdout or u.stderr).strip()}", file=sys.stderr)


def _close_senser_bounded(sess: Any, timeout_s: float = 2.0) -> bool:
    """Close a SenserSession with a bounded wait so macOS libusb never hangs exit."""
    sys.stdout.flush()
    t = threading.Thread(target=sess.close, daemon=True)
    t.start()
    t.join(timeout=timeout_s)
    if t.is_alive():
        print(
            f"Warning: Senser session close timed out after {timeout_s:.1f}s; exiting anyway.",
            file=sys.stderr,
        )
        return False
    return True


def _open_senser(msc_pid: int | None):
    _unmount_sony_disks()
    from tools.native_camera.mlv2.flash_ram_fast import SenserSession

    return SenserSession(msc_pid=msc_pid)


def _senser_read_bytes(sess: Any, remote: str) -> tuple[int, bytes]:
    st, data = sess.j_read(senser_path(remote))
    return st, bytes(data)


def _senser_read_text(sess: Any, remote: str) -> str:
    st, data = _senser_read_bytes(sess, remote)
    if st != 0:
        raise RuntimeError(f"j_read({remote}) status=0x{st:08x}")
    return data.decode("utf-8", errors="replace")


def _senser_cmd(sess: Any, lines: list[str], wait_s: float = 0.8) -> str:
    seq = int(time.time() * 1000) & 0x7FFFFFFF
    sess.j_write(senser_path(PL_CMD), frame_cmd(lines, seq=seq))
    time.sleep(wait_s)
    return _senser_read_text(sess, PL_RESULTS)


def _reclaim_macos_ptp() -> None:
    if sys.platform != "darwin":
        return
    import subprocess

    subprocess.run(["killall", "-9", "ptpcamerad", "icdd"], capture_output=True, check=False)
    time.sleep(0.2)


def _detect_sony_usb() -> tuple[str | None, int | None]:
    """Detect connected Sony USB body: prefer PC Remote over MSC."""
    try:
        import usb.core
    except Exception:
        return None, None
    for pid in PC_REMOTE_PIDS:
        if usb.core.find(idVendor=SONY_VID, idProduct=pid) is not None:
            return "ptp", pid
    for pid in MSC_PIDS:
        if usb.core.find(idVendor=SONY_VID, idProduct=pid) is not None:
            return "msc", pid
    return None, None


def _ptp_open_with_reclaim(pid: int | None = None):
    from tools.research.filmsim_auto_eval import _reopen_ptp_no_close

    if sys.platform == "darwin":
        _reclaim_macos_ptp()
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            client, _ = _reopen_ptp_no_close(None, pid=pid)
            return client
        except Exception as exc:
            last_exc = exc
            ctx = getattr(exc, "__context__", None)
            err_hit = (
                getattr(exc, "errno", None) == 13
                or getattr(ctx, "errno", None) == 13
                or "Access denied" in str(exc)
                or "Access denied" in str(ctx)
                or type(exc).__name__ == "GenericUsbException"
            )
            if attempt == 0 and sys.platform == "darwin" and err_hit:
                _reclaim_macos_ptp()
                continue
            raise
    assert last_exc is not None
    raise last_exc


class PtpLinkSession:
    """Persistent bidirectional PC Remote session using Sony PTP 0x9203/0x9205/0x9207 on 0xD2FE."""

    def __init__(self, pid: int | None = None) -> None:
        self.client = _ptp_open_with_reclaim(pid=pid)

    def close(self) -> None:
        close = getattr(self.client, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    def _set_prop_u8(self, code: int, value: int) -> int:
        payload = struct.pack("<H", value & 0xFFFF)
        drv = getattr(self.client, "drv", None)
        if drv is not None and hasattr(drv, "sendWriteCommand"):
            return int(drv.sendWriteCommand(0x9207, [code], payload))
        resp = self.client.transact(0x9207, (code,), payload)
        return int(resp[0]) if isinstance(resp, tuple) else int(resp)

    def _write_d2fe(self, payload: bytes) -> int:
        drv = getattr(self.client, "drv", None)
        if drv is not None and hasattr(drv, "sendWriteCommand"):
            return int(drv.sendWriteCommand(0x9205, [PTP_OP_CODE], payload))
        resp = self.client.transact(0x9205, (PTP_OP_CODE,), payload)
        return int(resp[0]) if isinstance(resp, tuple) else int(resp)

    def _read_d2fe(self) -> bytes:
        drv = getattr(self.client, "drv", None)
        if drv is not None and hasattr(drv, "sendReadCommand"):
            rc, data = drv.sendReadCommand(0x9209, [])
            if int(rc) != 0x2001:
                raise RuntimeError(f"PTP 0x9209 rc={int(rc):#x}")
            return bytes(data or b"")
        resp = self.client.transact(0x9209, (), None)
        if isinstance(resp, tuple):
            rc, data = resp[0], resp[1]
            if int(rc) != 0x2001:
                raise RuntimeError(f"PTP 0x9209 rc={int(rc):#x}")
            return bytes(data or b"")
        return bytes(resp or b"")

    def read_channel(self, chan: int, *, max_bytes: int = 2 * 1024 * 1024) -> bytes:
        rc = self._write_d2fe(encode_ptp_seek(chan, 0))
        if rc != 0x2001:
            raise RuntimeError(f"PTP seek chan={chan} rc={rc:#x}")
        out = bytearray()
        total_len: int | None = None
        completed = False
        try:
            while len(out) < max_bytes:
                pkt = self._read_d2fe()
                tot, off, chunk = parse_ptp_read_packet(pkt)
                total_len = tot
                if off == 0 and len(out) > 0:
                    out.clear()
                out.extend(chunk)
                if not chunk or (total_len is not None and len(out) >= total_len):
                    completed = True
                    break
        finally:
            if not completed:
                try:
                    self._write_d2fe(encode_ptp_seek(0xFFFFFFFF, 0))
                except Exception:
                    pass
        return bytes(out)

    def cmd(self, lines: list[str], *, wait_s: float = 2.0) -> str:
        seq = int(time.time() * 1000) & 0x7FFFFFFF
        rc = self._write_d2fe(encode_ptp_cmd_write(lines, seq=seq))
        if rc != 0x2001:
            raise RuntimeError(f"PTP cmd write rc={rc:#x}")
        deadline = time.monotonic() + wait_s
        last = ""
        prefix = f"{seq} "
        while True:
            time.sleep(0.06)
            try:
                last = self.read_channel(PL_CH_RESULTS).decode("utf-8", errors="replace")
            except Exception:
                last = ""
            if last.startswith(prefix) or time.monotonic() >= deadline:
                return last

    def pulse_menu(self, hold_s: float = 0.85) -> None:
        self._set_prop_u8(PTP_MENU_CODE, 1)
        time.sleep(hold_s)
        self._set_prop_u8(PTP_MENU_CODE, 1)
        time.sleep(0.35)

    def push_mod(self, mod_path: Path, *, auto_on: bool = True, auto_menu: bool = True, chunk_sz: int = 1536) -> str:
        raw = bytearray(mod_path.read_bytes())
        if auto_on and len(raw) >= 12:
            flags = struct.unpack_from("<I", raw, 8)[0] | 8
            struct.pack_into("<I", raw, 8, flags)
        total = len(raw)
        off = 0
        while off < total:
            chunk = bytes(raw[off : off + chunk_sz])
            final = (off + len(chunk)) >= total
            rc = self._write_d2fe(encode_ptp_upload_chunk(mod_path.name, off, chunk, final=final))
            if rc != 0x2001:
                raise RuntimeError(f"PTP upload off={off} rc={rc:#x}")
            off += len(chunk)
        res = self.cmd([f"reload {mod_path.name}"], wait_s=1.5)
        if auto_menu:
            self.pulse_menu()
            time.sleep(0.25)
            res = self.cmd(["mods"], wait_s=1.5)
            self.pulse_menu()
        return res


def _ptp_send_code(code: int, value: int, *, pid: int | None = None) -> int:
    client = _ptp_open_with_reclaim(pid=pid)
    try:
        payload = struct.pack("<H", value & 0xFFFF)
        drv = getattr(client, "drv", None)
        if drv is not None and hasattr(drv, "sendWriteCommand"):
            return int(drv.sendWriteCommand(0x9207, [code], payload))
        resp = client.transact(0x9207, (code,), payload)
        return int(resp[0]) if isinstance(resp, tuple) else int(resp)
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()


def _cmd_selftest_unicorn() -> int:
    import subprocess

    proc = subprocess.run(
        [sys.executable, str(ROOT / "mods" / "prism_link" / "test_prism_link_unicorn.py"), "-v"],
        cwd=str(ROOT),
    )
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Host CLI for Prism Link (Dev)")
    ap.add_argument("--msc-pid", type=lambda x: int(x, 0), default=None, help="USB MSC PID for Senser")
    ap.add_argument("--ptp", action="store_true", help="Use PC Remote PTP 0x9203/0x9205/0x9207")
    ap.add_argument("--ptp-pid", type=lambda x: int(x, 0), default=None, help="USB PC Remote PID")
    ap.add_argument("--no-auto-menu", action="store_true", help="Do not auto-pulse MENU (0xD2F1) for UI commands over PTP")
    ap.add_argument("--reset-state", action="store_true", help="Clear saved warm-reboot tracker state before running")
    ap.add_argument("--state-file", type=Path, default=DEFAULT_STATE_FILE)
    sub = ap.add_subparsers(dest="command", required=True)

    sub.add_parser("status")
    p_cmd = sub.add_parser("cmd")
    p_cmd.add_argument("text", nargs="+")
    sub.add_parser("mods")
    p_en = sub.add_parser("enable")
    p_en.add_argument("mod")
    p_dis = sub.add_parser("disable")
    p_dis.add_argument("mod")
    p_set = sub.add_parser("set")
    p_set.add_argument("mod")
    p_set.add_argument("sub_idx", type=int)
    p_set.add_argument("val", type=int)
    p_push = sub.add_parser("push")
    p_push.add_argument("mod_path", type=Path)
    p_push.add_argument("--no-auto-on", action="store_true")
    p_peek = sub.add_parser("peek")
    p_peek.add_argument("va")
    p_peek.add_argument("length", type=int)
    p_peek.add_argument("--out", type=Path, default=None)
    p_diff = sub.add_parser("diff")
    p_diff.add_argument("va")
    p_diff.add_argument("length", type=int)
    p_diff.add_argument("--wait", type=float, default=2.0)
    p_watch = sub.add_parser("watch")
    p_watch.add_argument("va")
    p_watch.add_argument("length", type=int)
    p_watch.add_argument("--interval", type=float, default=1.0)
    p_watch.add_argument("--count", type=int, default=5)
    p_read = sub.add_parser("read")
    p_read.add_argument("path")
    p_read.add_argument("offset", type=int, nargs="?", default=0)
    p_read.add_argument("length", type=int, nargs="?", default=65536)
    p_wgt = sub.add_parser("widget")
    p_wgt.add_argument("grp", type=int)
    p_wgt.add_argument("lay", type=int)
    p_wgt.add_argument("wid", type=int)
    p_emit = sub.add_parser("emit")
    p_emit.add_argument("event_hex")
    p_emit.add_argument("type", type=int, nargs="?", default=0)
    p_emit.add_argument("flag", type=int, nargs="?", default=0)
    p_tap = sub.add_parser("tap")
    p_tap.add_argument("x", type=int)
    p_tap.add_argument("y", type=int)
    p_ev = sub.add_parser("events")
    p_ev.add_argument("action", choices=["off", "keys", "touch", "uxc", "all", "flush"])
    p_shot = sub.add_parser("shot")
    p_shot.add_argument("--ram", action="store_true")
    p_shot.add_argument("--half", action="store_true", help="2x2 decimated 320x240 PPM (~225 KiB, fits in 1 MiB /tmp_bt)")
    p_shot.add_argument("--buf", action="store_true", help="Zero-tmpfs RAM capture streamed via PTP 0x9203")
    p_shot.add_argument("--ppm", action="store_true", help="Emit P6 PPM instead of transparent RGBA PNG")
    p_shot.add_argument("--out", type=Path, default=None)
    p_batch = sub.add_parser("batch", help="Run multiple commands over one persistent session")
    p_batch.add_argument("commands", nargs="+")
    p_gfx = sub.add_parser("gfx-off")
    p_gfx.add_argument("offset_hex")
    sub.add_parser("dump")
    sub.add_parser("prepare-off")
    p_td = sub.add_parser("teardown")
    p_td.add_argument("--receipt", type=Path, default=None)
    p_st = sub.add_parser("selftest")
    p_st.add_argument("--mode", choices=["unicorn", "qemu", "live"], default="unicorn")

    args = ap.parse_args(argv)

    if args.reset_state and args.state_file.exists():
        args.state_file.unlink()

    if args.command == "selftest" and args.mode == "unicorn":
        return _cmd_selftest_unicorn()
    if args.command == "selftest" and args.mode == "qemu":
        print("Use the QEMU harness under artifacts/tests/prism-link-qemu/ for mode=qemu.", file=sys.stderr)
        return 2

    use_ptp = args.ptp
    ptp_pid = args.ptp_pid
    msc_pid = args.msc_pid
    if not use_ptp and msc_pid is None and ptp_pid is None:
        kind, det_pid = _detect_sony_usb()
        if kind == "ptp":
            use_ptp = True
            ptp_pid = det_pid
        elif kind == "msc":
            msc_pid = det_pid
    elif ptp_pid is not None:
        use_ptp = True

    if use_ptp:
        sess_p = PtpLinkSession(pid=ptp_pid)
        auto_menu = not args.no_auto_menu
        try:
            if args.command == "status":
                sess_p.cmd(["status"], wait_s=1.0)
                st = json.loads(sess_p.read_channel(PL_CH_STATUS).decode("utf-8", errors="replace"))
                if check_warm_reboot(st, args.state_file):
                    print("WARM_REBOOT_DETECTED", file=sys.stderr)
                print(json.dumps(st, indent=2))
                return 0
            if args.command == "cmd":
                print(sess_p.cmd([" ".join(args.text)]))
                return 0
            if args.command == "batch":
                for line in args.commands:
                    print(f">>> {line}")
                    print(sess_p.cmd([line]))
                return 0
            if args.command == "mods":
                print(sess_p.cmd(["mods"], wait_s=1.0))
                if auto_menu:
                    sess_p.pulse_menu()
                txt = ""
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline:
                    txt = sess_p.read_channel(PL_CH_MODS).decode("utf-8", errors="replace").strip()
                    if txt:
                        break
                    time.sleep(0.1)
                print(txt)
                return 0
            if args.command in ("enable", "disable", "set"):
                c = (
                    f"mod-on {args.mod}"
                    if args.command == "enable"
                    else (f"mod-off {args.mod}" if args.command == "disable" else f"mod-set {args.mod} {args.sub_idx} {args.val}")
                )
                print(sess_p.cmd([c], wait_s=1.0))
                if auto_menu:
                    sess_p.pulse_menu()
                return 0
            if args.command == "push":
                print(sess_p.push_mod(args.mod_path, auto_on=not args.no_auto_on, auto_menu=auto_menu))
                return 0
            if args.command == "peek":
                print(sess_p.cmd([f"peek {args.va} {args.length}"]))
                data = sess_p.read_channel(PL_CH_PEEK)
                if args.out:
                    args.out.write_bytes(data)
                else:
                    print(data.hex())
                return 0
            if args.command == "read":
                print(sess_p.cmd([f"read {args.path} {args.offset} {args.length}"]))
                sys.stdout.buffer.write(sess_p.read_channel(PL_CH_READ))
                return 0
            if args.command == "events":
                print(sess_p.cmd([f"events {args.action}"]))
                if args.action == "flush":
                    print(sess_p.read_channel(PL_CH_EVENTS).decode("utf-8", errors="replace"))
                return 0
            if args.command == "shot":
                cmd_txt = "shot buf" if (args.buf or not (args.half or args.ppm)) else ("shot ram half" if args.half else "shot ram ppm")
                print(sess_p.cmd([cmd_txt], wait_s=2.0))
                chan = PL_CH_SHOT_BUF
                deadline = time.monotonic() + 2.0
                data = b""
                while time.monotonic() < deadline:
                    if cmd_txt == "shot buf":
                        st = json.loads(sess_p.read_channel(PL_CH_STATUS).decode("utf-8", errors="replace"))
                        if st.get("shot_ready"):
                            data = sess_p.read_channel(chan)
                            break
                    else:
                        data = sess_p.read_channel(chan)
                        if data:
                            break
                    time.sleep(0.08)
                payload, fmt = save_shot_output(data, args.out, raw_ppm=args.ppm)
                if args.out:
                    print(f"SAVED {args.out} ({len(payload)} B, {fmt})")
                else:
                    sys.stdout.buffer.write(payload)
                return 0
            if args.command == "selftest":
                print(sess_p.cmd(["selftest"], wait_s=1.5))
                print(sess_p.read_channel(PL_CH_SELFTEST).decode("utf-8", errors="replace"))
                return 0
            key = args.command
            if key not in PTP_OPS:
                print(f"Command {key!r} is not mapped over PTP.", file=sys.stderr)
                return 2
            op, arg = PTP_OPS[key]
            for code, val in encode_ptp_pair(op, arg):
                rc = sess_p._set_prop_u8(code, val)
                print(f"0x9207 {code:#x}={val:#x} -> rc={rc:#x}")
                if rc != 0x2001:
                    return 1
            return 0
        finally:
            sess_p.close()

    sess = _open_senser(msc_pid)
    try:
        if args.command == "status":
            _senser_cmd(sess, ["status"])
            txt = _senser_read_text(sess, PL_STATUS)
            st = json.loads(txt)
            if check_warm_reboot(st, args.state_file):
                print("WARM_REBOOT_DETECTED", file=sys.stderr)
            print(json.dumps(st, indent=2))
            return 0
        if args.command == "cmd":
            print(_senser_cmd(sess, [" ".join(args.text)]))
            return 0
        if args.command == "mods":
            print(_senser_cmd(sess, ["mods"]))
            st, data = _senser_read_bytes(sess, PL_MODS_JSON)
            if st == 0:
                print(data.decode("utf-8", errors="replace"))
            return 0
        if args.command == "enable":
            print(_senser_cmd(sess, [f"mod-on {args.mod}"]))
            return 0
        if args.command == "disable":
            print(_senser_cmd(sess, [f"mod-off {args.mod}"]))
            return 0
        if args.command == "set":
            print(_senser_cmd(sess, [f"mod-set {args.mod} {args.sub_idx} {args.val}"]))
            return 0
        if args.command == "push":
            raw = bytearray(args.mod_path.read_bytes())
            if not args.no_auto_on and len(raw) >= 12:
                flags = struct.unpack_from("<I", raw, 8)[0] | 8
                struct.pack_into("<I", raw, 8, flags)
            dst = f"/tmp_bt/mods/{args.mod_path.name}"
            sess.j_write(senser_path(dst), bytes(raw))
            print(_senser_cmd(sess, [f"reload {args.mod_path.name}", "selftest"], wait_s=1.5))
            return 0
        if args.command == "peek":
            print(_senser_cmd(sess, [f"peek {args.va} {args.length}"]))
            st, data = _senser_read_bytes(sess, PL_PEEK)
            if st != 0:
                print(f"peek read failed: 0x{st:08x}", file=sys.stderr)
                return 1
            if args.out:
                args.out.write_bytes(data)
            else:
                print(data.hex())
            return 0
        if args.command == "diff":
            va = int(args.va, 0)
            _senser_cmd(sess, [f"peek {va:#x} {args.length}"])
            _, before = _senser_read_bytes(sess, PL_PEEK)
            time.sleep(args.wait)
            _senser_cmd(sess, [f"peek {va:#x} {args.length}"])
            _, after = _senser_read_bytes(sess, PL_PEEK)
            diffs = format_diff(before, after, va)
            print("\n".join(diffs) if diffs else "NO_CHANGES")
            return 0
        if args.command == "watch":
            va = int(args.va, 0)
            _senser_cmd(sess, [f"peek {va:#x} {args.length}"])
            _, prev = _senser_read_bytes(sess, PL_PEEK)
            for idx in range(args.count):
                time.sleep(args.interval)
                _senser_cmd(sess, [f"peek {va:#x} {args.length}"])
                _, cur = _senser_read_bytes(sess, PL_PEEK)
                diffs = format_diff(prev, cur, va)
                print(f"[{idx + 1}/{args.count}] " + ("; ".join(diffs) if diffs else "NO_CHANGES"))
                prev = cur
            return 0
        if args.command == "read":
            print(_senser_cmd(sess, [f"read {args.path} {args.offset} {args.length}"]))
            st, data = _senser_read_bytes(sess, PL_READ)
            if st != 0:
                return 1
            sys.stdout.buffer.write(data)
            return 0
        if args.command == "widget":
            print(_senser_cmd(sess, [f"widget {args.grp} {args.lay} {args.wid}"]))
            return 0
        if args.command == "emit":
            print(_senser_cmd(sess, [f"emit {args.event_hex} {args.type} {args.flag}"]))
            return 0
        if args.command == "tap":
            print(_senser_cmd(sess, [f"tap {args.x} {args.y}"]))
            return 0
        if args.command == "events":
            print(_senser_cmd(sess, [f"events {args.action}"]))
            if args.action == "flush":
                st, data = _senser_read_bytes(sess, PL_EVENTS)
                if st == 0:
                    print(data.decode("utf-8", errors="replace"))
            return 0
        if args.command == "batch":
            for line in args.commands:
                print(f">>> {line}")
                print(_senser_cmd(sess, [line]))
            return 0
        if args.command == "shot":
            if args.buf:
                print(_senser_cmd(sess, ["shot buf"], wait_s=1.2))
                return 0
            if args.half:
                cmd_txt = "shot ram half"
                remote_shot = PL_SHOT
            elif args.ram:
                cmd_txt = "shot ram ppm" if args.ppm else "shot ram"
                remote_shot = PL_SHOT if args.ppm else PL_SHOT_RAW
            else:
                cmd_txt = "shot"
                remote_shot = ""
            print(_senser_cmd(sess, [cmd_txt], wait_s=1.2))
            if remote_shot:
                st, data = _senser_read_bytes(sess, remote_shot)
                if st != 0:
                    print(f"shot read failed: 0x{st:08x}", file=sys.stderr)
                    return 1
                try:
                    sess.j_delete(senser_path(remote_shot))
                    sess.j_delete(senser_path(remote_shot + ".tmp"))
                except Exception:
                    pass
                payload, fmt = save_shot_output(data, args.out, raw_ppm=args.ppm)
                if args.out:
                    print(f"SAVED {args.out} ({len(payload)} B, {fmt})")
                else:
                    sys.stdout.buffer.write(payload)
            return 0
        if args.command == "gfx-off":
            print(_senser_cmd(sess, [f"gfx-off {args.offset_hex}"]))
            return 0
        if args.command == "dump":
            print(_senser_cmd(sess, ["dump"], wait_s=1.5))
            return 0
        if args.command == "prepare-off":
            print(_senser_cmd(sess, ["prepare-off"], wait_s=1.5))
            return 0
        if args.command == "selftest":
            print(_senser_cmd(sess, ["selftest"], wait_s=1.0))
            print(_senser_read_text(sess, PL_SELFTEST))
            return 0
        if args.command == "teardown":
            pre_txt = _senser_read_text(sess, PL_STATUS)
            pre = json.loads(pre_txt)
            res = _senser_cmd(sess, ["prepare-off"], wait_s=1.5)
            post_txt = _senser_read_text(sess, PL_STATUS)
            post = json.loads(post_txt)
            rebooted = int(post.get("pid", 0)) != int(pre.get("pid", 0)) or int(post.get("uptime_ms", 0)) < int(pre.get("uptime_ms", 0))
            for remote in (PL_CMD, PL_STATUS, PL_RESULTS, PL_SELFTEST, PL_EVENTS, PL_MAPS, PL_PEEK, PL_READ, PL_MODS_JSON, "/tmp_bt/mods/PrismLink.mod"):
                try:
                    sess.j_delete(senser_path(remote))
                except Exception:
                    pass
            receipt = {
                "ts_utc": datetime.now(timezone.utc).isoformat(),
                "pre": pre,
                "post": post,
                "prepare_off_result": res.strip(),
                "warm_reboot_detected": rebooted,
            }
            payload = json.dumps(receipt, indent=2) + "\n"
            digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            out_path = args.receipt or (ROOT / "artifacts" / "tests" / "prism-link-session" / f"teardown-{int(time.time())}.json")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(payload, encoding="utf-8")
            print(f"TEARDOWN_DONE sha256={digest} warm_reboot={rebooted} saved={out_path}")
            return 1 if rebooted else 0
    finally:
        _close_senser_bounded(sess)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
