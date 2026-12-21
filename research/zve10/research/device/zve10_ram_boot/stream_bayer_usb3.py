"""Stream live 29.97 fps IMX284 Bayer RAW video over USB 3.0 from Senser mode."""
import argparse
import ctypes
from ctypes import wintypes
import json
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[3]
DWC3_DIR = REPO.parent / "external/zve10_raw_usb3/dwc3"
RAM_BOOT_DIR = Path(__file__).resolve().parent
KO_OUT = REPO / ".local/out/bayer_usb3/raw_usb3_bayer.ko"
GCC = Path("C:/msys64/ucrt64/bin/arm-none-eabi-gcc.exe")

FRAME_W = 2016
FRAME_H = 574
FRAME_BYTES = FRAME_W * FRAME_H * 2
WIRE_MAGIC = 0x33425355
FORMAT_BAYER12_W0 = 5
HEADER_BYTES = 64
OUT_W = 1008
OUT_H = 570


def ensure_kernel_module() -> bytes:
    src = DWC3_DIR / "raw_usb3.c"
    if not KO_OUT.exists() or any(
        path.stat().st_mtime_ns > KO_OUT.stat().st_mtime_ns
        for path in (src, DWC3_DIR / "dcf_extent.h")
    ):
        KO_OUT.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(GCC),
            "-marm", "-march=armv5te", "-mfloat-abi=soft",
            "-fno-common", "-fno-builtin", "-fno-stack-protector",
            "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-O2", "-Wall", "-Wextra", "-Werror",
            "-DRAW_CAPTURE_ONLY",
            "-c", str(src), "-o", str(KO_OUT),
        ]
        subprocess.run(cmd, check=True)
    return KO_OUT.read_bytes()


def launch_on_camera(frames: int, runner_bytes: bytes, ko_bytes: bytes, *, movie=False, overlap=False, reboot_after_probe=False) -> None:
    capture = ("b5-overlap" if overlap else "b5-usb") if movie else f"sa-usb3 {int(frames)}"
    sys.path[:0] = [
        str(REPO),
        str(REPO / "research/common"),
        str(REPO / "research/device/zve10_hardware_map"),
    ]
    import senser_fix  # noqa: F401
    from capture_display_state import TerminalSession
    from pmca.commands.usb import senserShellCommand
    from pmca.platform.backend.senser import SenserPlatformBackend
    from zve10_dumpall import _preflight

    _preflight()
    launched = [False]

    def worker(device):
        SenserPlatformBackend(device).start()
        device.setTerminalEnable(False)
        device.setTerminalEnable(True)
        commands: set[str] = set()
        terminal = TerminalSession(device.dev, commands)

        def run(cmd: str, *, allow_failure: bool = False, timeout: int = 20):
            commands.add(cmd)
            rc, body = terminal.run(cmd, timeout=timeout)
            print(f"$ {cmd} -> rc={rc}", flush=True)
            if body.strip():
                print(body.strip(), flush=True)
            if rc != 0 and not allow_failure:
                raise RuntimeError(f"Command failed (rc={rc}): {cmd}")
            return rc, body

        try:
            run("mkdir -p /tmp_bt")
            run("rm -f /tmp_bt/bayer_test")
            run("rm -f /tmp_bt/raw_usb3.ko /tmp_bt/go.sh")
            device.writeFile("/tmp_bt/bayer_test", runner_bytes)
            while device.dev.readTerminal():
                pass
            run("chmod 755 /tmp_bt/bayer_test")
            device.writeFile("/tmp_bt/raw_usb3.ko", ko_bytes)
            while device.dev.readTerminal():
                pass
            command = f"exec /tmp_bt/bayer_test {capture}"
            if reboot_after_probe:
                if not (movie and overlap):
                    raise ValueError("Reboot is only for the bounded B5 timing probe")
                command = (f"/tmp_bt/bayer_test {capture}; sleep 2; "
                           "/bin/busybox sync; /bin/busybox reboot -f")
            script = (
                "#!/bin/sh\n"
                "rmmod raw_usb3 2>/dev/null\n"
                "rmmod raw_uvc 2>/dev/null\n"
                "insmod /tmp_bt/raw_usb3.ko || exit 1\n"
                "IFS=: read MAJ MIN < /sys/class/misc/raw_usb3/dev\n"
                "/bin/busybox rm -f /tmp_bt/raw_usb3\n"
                "/bin/busybox mknod /tmp_bt/raw_usb3 c $MAJ $MIN || exit 2\n"
                "export LD_LIBRARY_PATH=/usr/lib:/lib\n"
                # Let the DWC3 disconnect/reconnect complete before sensor power-up.
                f"(sleep 7; {command}) >/tmp_bt/sa_usb3.log 2>&1 </dev/null &\n"
                "echo LAUNCHED_RC 0\n"
            ).encode("ascii")
            device.writeFile("/tmp_bt/go.sh", script)
            while device.dev.readTerminal():
                pass
            run("sh /tmp_bt/go.sh")
            launched[0] = True
        finally:
            try:
                device.setTerminalEnable(False)
            except Exception:
                pass

    for _ in range(3):
        senserShellCommand(complete=worker)
        if launched[0]:
            break
        time.sleep(2.0)
    if not launched[0]:
        raise RuntimeError("No Senser-capable ZV-E10 found in Mass Storage mode")


def demosaic_bayer12(payload: memoryview, white_ema: float | None) -> tuple[np.ndarray, float]:
    """Fast vectorized RGGB demosaic of 2016x574 12-bit-in-bits[13:2] Bayer words."""
    words = np.frombuffer(payload, dtype="<u2").reshape(FRAME_H, FRAME_W) >> 2
    r = np.maximum(words[0::2, 0::2].astype(np.float32) - 128.0, 0.0)
    g = np.maximum(
        0.5 * (words[0::2, 1::2].astype(np.float32) + words[1::2, 0::2].astype(np.float32)) - 128.0,
        0.0,
    )
    b = np.maximum(words[1::2, 1::2].astype(np.float32) - 128.0, 0.0)

    p99 = float(np.percentile(g[::4, ::4], 99.5))
    target_white = max(p99 * 1.15, 64.0)
    if white_ema is None:
        white_ema = target_white
    else:
        white_ema = 0.9 * white_ema + 0.1 * target_white

    scale = 1.0 / white_ema
    r_n = np.clip(r * (1.70 * scale), 0.0, 1.0)
    g_n = np.clip(g * (1.00 * scale), 0.0, 1.0)
    b_n = np.clip(b * (1.40 * scale), 0.0, 1.0)

    bgr = np.stack((b_n, g_n, r_n), axis=-1)
    bgr = np.power(bgr, 0.45, out=bgr)
    bgr_u8 = np.clip(bgr * 255.0, 0.0, 255.0).astype(np.uint8)
    return cv2.resize(bgr_u8, (OUT_W, OUT_H), interpolation=cv2.INTER_LINEAR), white_ema


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=150, help="number of frames to stream (0 = until quit)")
    parser.add_argument("--out", type=Path, default=REPO / ".local/out/bayer-usb3-live-01")
    parser.add_argument("--save-raw", action="store_true", help="also save raw .bayer frames to <out>/raw")
    parser.add_argument("--no-preview", action="store_true", help="disable live OpenCV preview window")
    parser.add_argument("--skip-upload", action="store_true", help="connect directly to already-active VID_1209&PID_5A30")
    args = parser.parse_args()

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    if args.save_raw:
        (out / "raw").mkdir(parents=True, exist_ok=True)

    sys.path[:0] = [str(RAM_BOOT_DIR), str(DWC3_DIR)]
    import host_winusb_bench as usb

    if not args.skip_upload:
        import test_bayer_senser

        ko_bytes = ensure_kernel_module()
        runner_bytes = test_bayer_senser.build_runner(owned_dma=True)
        print(f"Launching on camera: ko={len(ko_bytes)} B, runner={len(runner_bytes)} B, frames={args.frames}")
        launch_on_camera(args.frames, runner_bytes, ko_bytes)

    print("Waiting for VID_1209&PID_5A30...", flush=True)
    deadline = time.monotonic() + 25.0
    path = None
    while time.monotonic() < deadline:
        path = usb.find_device_path(usb.VID, usb.PID)
        if path:
            break
        time.sleep(0.25)
    if not path:
        raise RuntimeError("VID_1209&PID_5A30 did not enumerate within 25s")
    print(f"Connected: {path}", flush=True)

    hfile = usb.kernel32.CreateFileW(
        path,
        usb.GENERIC_READ | usb.GENERIC_WRITE,
        usb.FILE_SHARE_READ | usb.FILE_SHARE_WRITE,
        None,
        usb.OPEN_EXISTING,
        usb.FILE_FLAG_OVERLAPPED,
        None,
    )
    if hfile == usb.INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())

    hwusb = ctypes.c_void_p()
    if not usb.winusb.WinUsb_Initialize(hfile, ctypes.byref(hwusb)):
        err = ctypes.get_last_error()
        usb.kernel32.CloseHandle(hfile)
        raise ctypes.WinError(err)

    raw_io_off = ctypes.c_ubyte(0)
    usb.winusb.WinUsb_SetPipePolicy(hwusb, usb.PIPE_ID, usb.RAW_IO, 1, ctypes.byref(raw_io_off))
    if not usb.set_stream_mode(hwusb, 1):
        raise RuntimeError("set_stream_mode(1) failed")
    usb.winusb.WinUsb_ResetPipe(hwusb, usb.PIPE_ID)

    max_buf = 3 * 1024 * 1024
    rx_buf = (ctypes.c_ubyte * max_buf)()
    video_path = out / "bayer_usb3.mp4"
    writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"mp4v"), 29.97, (OUT_W, OUT_H))
    if not writer.isOpened():
        raise RuntimeError(f"Failed to open VideoWriter for {video_path}")

    received = 0
    total_bytes = 0
    last_fid = None
    white_ema = None
    last_bgr = None
    t_first = None
    t_last = None
    ts_first = None
    ts_last = None
    # Keep the finite USB read loop independent of disk and codec latency.
    buffered = [] if args.no_preview and 0 < args.frames <= 300 else None

    try:
        target = args.frames if args.frames > 0 else 10**9
        for _ in range(target):
            n = usb.read_one_sg_frame(hwusb, rx_buf, max_buf, timeout_ms=30000 if not received else 5000)
            now = time.perf_counter()
            if n != HEADER_BYTES + FRAME_BYTES:
                raise RuntimeError(f"Unexpected packet size {n}, expected {HEADER_BYTES + FRAME_BYTES}")
            mv = memoryview(rx_buf).cast("B")
            hdr = usb.parse_wire_hdr(bytes(mv[:HEADER_BYTES]))
            if hdr["magic"] != WIRE_MAGIC or hdr["format"] != FORMAT_BAYER12_W0:
                raise RuntimeError(f"Unexpected wire header: {hdr}")
            if hdr["width"] != FRAME_W or hdr["height"] != FRAME_H or hdr["payload_len"] != FRAME_BYTES:
                raise RuntimeError(f"Unexpected geometry in header: {hdr}")
            if last_fid is not None and hdr["frame_id"] != last_fid + 1:
                raise RuntimeError(f"Frame ID gap: {last_fid} -> {hdr['frame_id']}")
            last_fid = hdr["frame_id"]

            if t_first is None:
                t_first = now
                ts_first = hdr["ts_ns"]
            t_last = now
            ts_last = hdr["ts_ns"]
            received += 1
            total_bytes += n

            payload = mv[HEADER_BYTES : HEADER_BYTES + FRAME_BYTES]
            if buffered is not None:
                buffered.append(bytes(payload))
                if received % 30 == 0:
                    print(f"Received {received} frames", flush=True)
                continue
            if args.save_raw:
                (out / "raw" / f"frame_{received - 1:05d}.raw").write_bytes(payload)

            bgr, white_ema = demosaic_bayer12(payload, white_ema)
            last_bgr = bgr
            writer.write(bgr)

            if not args.no_preview:
                cv2.imshow("ZV-E10 Live Bayer RAW USB3", bgr)
                key = cv2.waitKey(1) & 0xFF
                if key in (27, ord("q"), ord("Q")):
                    print("Stopped by user.", flush=True)
                    break

            if received % 30 == 0 or received == args.frames:
                dt = max(t_last - t_first, 1e-6)
                fps = (received - 1) / dt if received > 1 else 0.0
                mbps = (total_bytes - (HEADER_BYTES + FRAME_BYTES)) / 1e6 / dt if received > 1 else 0.0
                print(f"[{received}] fid={hdr['frame_id']} phys={hdr['first_phys']:#010x} fps={fps:.2f} rate={mbps:.2f} MB/s", flush=True)
    finally:
        if not args.no_preview:
            cv2.destroyAllWindows()
        usb.winusb.WinUsb_Free(hwusb)
        usb.kernel32.CloseHandle(hfile)
        try:
            for index, data in enumerate(buffered or ()):
                if args.save_raw:
                    (out / "raw" / f"frame_{index:05d}.raw").write_bytes(data)
                last_bgr, white_ema = demosaic_bayer12(memoryview(data), white_ema)
                writer.write(last_bgr)
        finally:
            writer.release()

    if last_bgr is not None:
        cv2.imwrite(str(out / "frame_last.png"), last_bgr)

    host_dt = (t_last - t_first) if (t_first is not None and t_last is not None and received > 1) else 0.0
    dev_dt = ((ts_last - ts_first) / 1e9) if (ts_first is not None and ts_last is not None and received > 1) else 0.0
    stats = {
        "frames": received,
        "bytes_per_frame": FRAME_BYTES,
        "total_wire_bytes": total_bytes,
        "host_span_s": round(host_dt, 6),
        "host_fps": round((received - 1) / host_dt, 4) if host_dt > 0 else 0.0,
        "device_span_s": round(dev_dt, 6),
        "device_fps": round((received - 1) / dev_dt, 4) if dev_dt > 0 else 0.0,
        "throughput_MB_s": round((total_bytes - (HEADER_BYTES + FRAME_BYTES)) / 1e6 / host_dt, 2) if host_dt > 0 else 0.0,
        "video": str(video_path),
    }
    (out / "stats.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print("DONE:", json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
