"""OpenCV (DirectShow & Media Foundation) + ffmpeg UVC throughput benchmark for RawUVC30 (VID_1209&PID_5A31)."""
import re
import subprocess
import sys
import time
import cv2


def wait_for_uvc_camera(wait_s: float = 20.0) -> str | None:
    deadline = time.monotonic() + wait_s
    ps = (
        "Get-PnpDevice -PresentOnly | "
        "Where-Object { $_.InstanceId -match 'VID_1209&PID_5A31' } | "
        "ForEach-Object { \"$($_.Status)|$($_.Class)|$($_.FriendlyName)|$($_.InstanceId)\" }"
    )
    while time.monotonic() < deadline:
        out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps], text=True).strip()
        if out:
            for line in out.splitlines():
                if line.startswith("OK|Camera") or line.startswith("OK|Image"):
                    return out
        time.sleep(0.3)
    return None


def find_dshow_target() -> tuple[int | None, str | None]:
    p = subprocess.run(
        ["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
        capture_output=True, text=True
    )
    out = (p.stdout or "") + "\n" + (p.stderr or "")
    vids: list[tuple[str, str]] = []
    cur_name = None
    for line in out.splitlines():
        m = re.search(r'"([^"]+)"\s+\(video\)', line)
        if m:
            cur_name = m.group(1)
            vids.append((cur_name, ""))
            continue
        if cur_name and "Alternative name" in line:
            pass
        elif cur_name and "@" in line and vids:
            vids[-1] = (cur_name, line.strip())
            cur_name = None
    for idx, (name, alt) in enumerate(vids):
        if "vid_1209&pid_5a31" in alt.lower() or "rawuvc30" in name.lower():
            return idx, name
    return None, None


def bench_cap(label: str, idx: int, api: int, w: int, h: int, target_fps: int, duration: float = 4.0, raw_yuy2: bool = False) -> bool:
    cap = cv2.VideoCapture(idx, api)
    if not cap.isOpened():
        print(f"[{label} {w}x{h}] idx={idx} failed to open")
        cap.release()
        return False
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUY2"))
    if raw_yuy2:
        cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
    cap.set(cv2.CAP_PROP_FPS, target_fps)
    aw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    ah = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    rfps = cap.get(cv2.CAP_PROP_FPS)
    ok, frame = cap.read()
    if not ok or frame is None:
        print(f"[{label} {w}x{h}] idx={idx} {aw}x{ah} fps={rfps:.1f} failed first read()")
        cap.release()
        return False
    # Re-verify RawUVC30 is still enumerated (prevent OBS Virtual Camera fallback on index shift)
    if api == cv2.CAP_DSHOW:
        cur_idx, cur_name = find_dshow_target()
        if cur_idx != idx or not cur_name:
            print(f"[{label} {w}x{h}] ABORT: RawUVC30 vanished after open (cur={cur_idx},{cur_name!r})")
            cap.release()
            return False
    print(f"[{label} {w}x{h}] Opened idx={idx} {aw}x{ah} rfps={rfps:.1f} shape={frame.shape} dtype={frame.dtype} mean={float(frame.mean()):.1f}")

    frames = 0
    t0 = time.perf_counter()
    t_last = t0
    f_last = 0
    raw_bytes_per_frame = aw * ah * 2
    while True:
        now = time.perf_counter()
        if now - t0 >= duration:
            break
        ok, frame = cap.read()
        if not ok or frame is None:
            print(f"[{label} {w}x{h}] read() returned False at frame {frames}")
            break
        frames += 1
        now = time.perf_counter()
        if now - t_last >= 1.0:
            dt = now - t_last
            df = frames - f_last
            fps = df / dt
            mbps = (df * raw_bytes_per_frame) / 1e6 / dt
            print(f"  [{now - t0:4.1f}s] {fps:6.2f} fps  ({mbps:6.2f} MB/s wire YUY2)")
            t_last = now
            f_last = frames

    dt = time.perf_counter() - t0
    fps = frames / dt
    mbps = (frames * raw_bytes_per_frame) / 1e6 / dt
    mibps = (frames * raw_bytes_per_frame) / (1024 * 1024) / dt
    print(f"[{label} {w}x{h}] TOTAL: {frames} frames in {dt:.3f}s = {fps:.2f} fps | {mibps:.2f} MiB/s ({mbps:.2f} MB/s YUY2 wire)")
    cap.release()
    return frames > 0


def find_msmf_index() -> int | None:
    for idx in range(6):
        cap = cv2.VideoCapture(idx, cv2.CAP_MSMF)
        if not cap.isOpened():
            cap.release()
            continue
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 240)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        cap.release()
        print(f"  [probe MSMF] idx={idx} {w}x{h} fps={fps:.1f}")
        if w == 1280 and h == 720 and fps >= 60.0:
            return idx
    return None


def bench_ffmpeg_dshow(name: str, w: int, h: int, fps: int, duration: float = 4.0) -> None:
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "info",
        "-f", "dshow", "-rtbufsize", "128M",
        "-pixel_format", "yuyv422", "-video_size", f"{w}x{h}", "-framerate", str(fps),
        "-t", f"{duration:.1f}",
        "-i", f"video={name}",
        "-c:v", "copy", "-f", "null", "-"
    ]
    print(f"[ffmpeg-dshow {w}x{h}@{fps}] Running raw copy bench on \"{name}\"...")
    p = subprocess.run(cmd, capture_output=True, text=True)
    lines = ((p.stdout or "") + "\n" + (p.stderr or "")).splitlines()
    for line in lines:
        if any(k in line for k in ("Stream #", "frame=", "fps=", "Error", "Could not")):
            print(" ", line)


def main():
    dur = float(sys.argv[1]) if len(sys.argv) > 1 else 4.0
    wait_s = float(sys.argv[2]) if len(sys.argv) > 2 else 20.0
    info = wait_for_uvc_camera(wait_s)
    if not info:
        print(f"ERROR: VID_1209&PID_5A31 not found within {wait_s}s")
        sys.exit(1)
    print(f"Found UVC PnP device:\n{info}")
    time.sleep(2.0)

    ds_idx, ds_name = find_dshow_target()
    print(f"DirectShow target: idx={ds_idx} name={ds_name!r}")

    any_ok = False
    if ds_idx is not None:
        any_ok |= bench_cap("DSHOW", ds_idx, cv2.CAP_DSHOW, 1280, 720, 240, dur, raw_yuy2=False)
        ds_idx2, _ = find_dshow_target()
        if ds_idx2 is not None:
            any_ok |= bench_cap("DSHOW", ds_idx2, cv2.CAP_DSHOW, 1920, 1080, 100, dur, raw_yuy2=False)
        else:
            print("[DSHOW 1920x1080] Skipped: RawUVC30 no longer present")

    msmf_idx = find_msmf_index()
    if msmf_idx is not None:
        any_ok |= bench_cap("MSMF-RAW", msmf_idx, cv2.CAP_MSMF, 1280, 720, 240, dur, raw_yuy2=True)
        any_ok |= bench_cap("MSMF-RAW", msmf_idx, cv2.CAP_MSMF, 1920, 1080, 100, dur, raw_yuy2=True)
    else:
        print("[MSMF] No >=60fps 1280x720 RawUVC30 device found")

    if ds_name:
        bench_ffmpeg_dshow(ds_name, 1920, 1080, 100, dur)

    sys.exit(0 if any_ok else 1)


if __name__ == "__main__":
    main()
