"""Live ZV-E10 RawUSB preview. Run from the pmca-re root with uv run.

Power-cycle into USB Mass Storage before a new live session. Q or Esc exits.
Press A to switch between square samples and 16:9.
Use --replay DIR for saved 2016 x 574 Bayer .raw frames without a camera.
"""
import argparse
from contextlib import closing, ExitStack
import ctypes
import json
from pathlib import Path
import sys
import time
import queue
import threading

import cv2
import numpy as np

import stream_bayer_usb3 as raw

TITLE = "ZV-E10 | RawUSB preview"
UHD_BYTES = 3840 * 2160 * 2
FORMATS = {raw.FRAME_BYTES: (raw.FRAME_W, raw.FRAME_H), UHD_BYTES: (3840, 2160)}


def parse_crop(spec: str) -> tuple[int, int]:
    """Parse an even Bayer-aligned WxH active crop centered inside 3840x2160."""
    try:
        w_s, h_s = spec.lower().split("x", 1)
        w, h = int(w_s), int(h_s)
    except ValueError as exc:
        raise ValueError(f"Invalid --crop '{spec}', expected WxH") from exc
    if (w <= 0 or h <= 0 or w > 3840 or h > 2160 or w % 2 or h % 2
            or ((3840 - w) // 2) % 2 or ((2160 - h) // 2) % 2):
        raise ValueError(f"Unsupported Bayer crop {w}x{h} (must be even with even center offset)")
    return w, h


def _usb_frames(attach, movie=False, timing=None, overlap=False, strip_rows=15, frame_w=3840, frame_h=2160, cadence=False, b4=False, bounded=False, zpdctl=False, v1430=False, h525=False, dfe_toggle=False, syncseq_stock=False, irq_ack=False, iif0_toggle=False, dec2404=False, iif0_start6=False, iif0_start38=False, pipe_iif0=False, pipe_isp0=False, tickscan=False, mifscan=False, rxcontrol=False, iif0_reg=None, reboot=None):
    sys.path.insert(0, str(raw.DWC3_DIR))
    import host_winusb_bench as usb
    if not attach:
        if usb.find_device_path(usb.VID, usb.PID):
            raise RuntimeError("RawUSB is already connected. For a new session, power-cycle "
                               "into USB Mass Storage. Use --attach only for a running stream.")
        import test_bayer_senser
        module = raw.ensure_kernel_module()
        runner = test_bayer_senser.build_runner(owned_dma=True, movie_link=movie, strip_rows=strip_rows, frame_w=frame_w, frame_h=frame_h, cadence=cadence, b4=b4, bounded=bounded, zpdctl=zpdctl, v1430=v1430, h525=h525, dfe_toggle=dfe_toggle, syncseq_stock=syncseq_stock, irq_ack=irq_ack, iif0_toggle=iif0_toggle, dec2404=dec2404, iif0_start6=iif0_start6, iif0_start38=iif0_start38, pipe_iif0=pipe_iif0, pipe_isp0=pipe_isp0, tickscan=tickscan, mifscan=mifscan, rxcontrol=rxcontrol, iif0_reg=iif0_reg, stock_lut=movie, isp_crop=movie)
        print("Checking camera access and switching to Senser...", flush=True)
        raw.launch_on_camera(0, runner, module, movie=movie, overlap=overlap, reboot_after_probe=(cadence or bounded) if reboot is None else reboot)

    print("Waiting for RawUSB and sensor startup (allow 30 seconds)...", flush=True)
    deadline = time.monotonic() + 25
    while not (path := usb.find_device_path(usb.VID, usb.PID)):
        if time.monotonic() >= deadline:
            raise RuntimeError("RawUSB did not enumerate. Check the USB 3 cable and WinUSB driver.")
        time.sleep(0.2)
    handle = usb.kernel32.CreateFileW(
        path, usb.GENERIC_READ | usb.GENERIC_WRITE, usb.FILE_SHARE_READ | usb.FILE_SHARE_WRITE,
        None, usb.OPEN_EXISTING, usb.FILE_FLAG_OVERLAPPED, None)
    if handle == usb.INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    dev = ctypes.c_void_p()
    totals = [0, 0, 0, 0]
    previous = uid = None
    try:
        if not usb.winusb.WinUsb_Initialize(handle, ctypes.byref(dev)):
            raise ctypes.WinError(ctypes.get_last_error())
        off = ctypes.c_ubyte(0)
        usb.winusb.WinUsb_SetPipePolicy(dev, usb.PIPE_ID, usb.RAW_IO, 1, ctypes.byref(off))
        if not usb.set_stream_mode(dev, 1):
            raise RuntimeError("Could not select RawUSB frame mode")
        usb.winusb.WinUsb_ResetPipe(dev, usb.PIPE_ID)
        buf = (ctypes.c_ubyte * ((16 if attach or movie else 3) * 1024 * 1024))()
        view = memoryview(buf).cast("B")
        if cadence:
            if timing is None or not movie or not overlap:
                raise ValueError("Cadence probe requires overlap and timing")
            for i in range(101):
                size = usb.read_one_sg_frame(dev, buf, len(buf), timeout_ms=30000 if not i else 4000)
                h = usb.parse_wire_hdr(bytes(view[:64]))
                if (size != 64+15*7680 or h["magic"] != raw.WIRE_MAGIC or h["uid"] != i+1
                        or h["frame_id"] != i or h["height"] != 15 or h["width"] != 3840):
                    raise RuntimeError(f"Unexpected cadence strip {h}")
                timing.append((h["ts_ns"], h["ts_ns"], int.from_bytes(view[56:60], "little"), h["flags"]))
                yield view[64:size]
            return
        if movie:
            yield from movie_frames(usb, dev, buf, view, timing, frame_w, frame_h)
            return
        gaps = blanks = repeats = lost = received = 0
        start = None
        while True:
            try:
                size = usb.read_one_sg_frame(dev, buf, len(buf), timeout_ms=30000 if previous is None else 2000)
            except TimeoutError as exc:
                state = usb.read_sg_telemetry(dev)
                detail = (f"queued={state[3]}, last UID={state[5]}, status={state[7]}"
                          if state else "no device response")
                raise RuntimeError(f"RawUSB stalled ({detail}). Power-cycle into Mass Storage "
                                   "before restarting preview.") from exc
            payload = size - raw.HEADER_BYTES
            if payload not in FORMATS:
                raise RuntimeError(f"Unexpected USB packet size {size}")
            hdr = usb.parse_wire_hdr(bytes(view[:raw.HEADER_BYTES]))
            fields = ("magic", "hdr_bytes", "format", "width", "height", "payload_len")
            if tuple(hdr[k] for k in fields) != (raw.WIRE_MAGIC, raw.HEADER_BYTES,
                    raw.FORMAT_BAYER12_W0, *FORMATS[payload], payload):
                raise RuntimeError(f"Unexpected RawUSB frame {hdr}")
            fid = hdr["frame_id"]
            now = time.monotonic()
            if previous is not None:
                gaps += (fid - previous - 1) & 0xffffffff
                lost += (hdr["uid"] - uid - 1) & 0xffffffffffffffff
                blanks += (hdr["flags"] >> 1) & 127
                repeats += (hdr["flags"] >> 8) & 255
                received += 1
            else:
                start = now
            previous, uid = fid, hdr["uid"]
            if now - start >= 5:
                totals = [a+b for a,b in zip(totals, (gaps, blanks, repeats, lost))]
                print(f"USB {received/(now-start):.1f} fps  capture IDs skipped={gaps} "
                      f"blanks={blanks} repeated grids={repeats} missing UIDs={lost}", flush=True)
                start = now
                gaps = blanks = repeats = lost = received = 0
            yield view[raw.HEADER_BYTES:size]
    finally:
        if dev.value:
            if not attach:
                try:
                    usb.set_stream_mode(dev, 0)
                except OSError:
                    pass
            usb.winusb.WinUsb_Free(dev)
        usb.kernel32.CloseHandle(handle)
        if previous is not None:
            summary = [a+b for a,b in zip(totals, (gaps, blanks, repeats, lost))]
            print("Session: capture IDs skipped={} blanks={} repeated grids={} missing UIDs={}"
                  .format(*summary), flush=True)


def movie_frames(usb, dev, buf, view, timing=None, frame_w=3840, frame_h=2160):
    with ExitStack() as stack:
        yield from _movie_frames(usb, dev, buf, view, stack, timing, frame_w, frame_h)


def _movie_frames(usb, dev, buf, view, stack, timing, frame_w=3840, frame_h=2160):
    from extract_b5 import extract, SHAPE
    read = None
    # Accept both the original two-half envelope and active-row USB strips.
    layout = None
    part = 0
    uid = None
    frame_bytes = frame_w * frame_h * 2
    while True:
        try:
            if read is None:
                size = usb.read_one_sg_frame(dev, buf, len(buf), timeout_ms=30000 if uid is None else 4000)
                packet = view[:size]
            else:
                packet = memoryview(read(4000))
                size = len(packet)
        except TimeoutError as exc:
            raise TimeoutError(f"{exc}, last UID {uid}, next strip {part}, "
                               f"USB telemetry {usb.read_sg_telemetry(dev)}") from exc
        if size < raw.HEADER_BYTES:
            raise RuntimeError(f"Short B5 header {size}")
        h = usb.parse_wire_hdr(bytes(packet[:raw.HEADER_BYTES]))
        if layout is None:
            layout = (h["width"], h["height"], h["n_extents"])
            if layout == (6080, 1081, 1):
                parts = 2
                plane = np.empty(SHAPE, dtype="<u2")
            elif layout in ((3840, 120, 1), (3840, 240, 1), (3840, 2160, 1)):
                parts = 2160 // layout[1]
            elif layout[0] == frame_w and layout[1] == layout[2] and layout[1] in (7, 12, 14, 15, 24, 120, 240):
                parts = (frame_h + layout[1] - 1) // layout[1]
            else:
                raise RuntimeError(f"Unexpected B5 layout {layout}")
            chunk = layout[0]*layout[1]*2
        if (size != chunk + raw.HEADER_BYTES or h["payload_len"] != chunk
                or (h["width"], h["height"], h["n_extents"]) != layout
                or h["magic"] != raw.WIRE_MAGIC or h["hdr_bytes"] != raw.HEADER_BYTES
                or h["format"] != raw.FORMAT_BAYER12_W0):
            raise RuntimeError(f"Unexpected B5 descriptor {h}, size {size}")
        if (h["flags"] >> 1 != part or h["uid"] != parts*h["frame_id"]+part+1
                or (uid is not None and h["uid"] != uid+1)):
            raise RuntimeError(f"Out of sequence B5 strip {h}")
        if uid is None and parts != 2 and dev is not None:
            request = (chunk + raw.HEADER_BYTES + 1023) & ~1023
            depth = 4 if request > 4 * 1024 * 1024 else 16
            read = stack.enter_context(usb.winusb_read_pipeline(dev, usb.PIPE_ID, depth, request))
            ring = [memoryview(bytearray(frame_bytes)) for _ in range(4)]
            ring_idx = 0
        uid = h["uid"]
        if not part:
            first_ns = h["ts_ns"]
            if parts == 2:
                target = memoryview(plane).cast("B")
            else:
                target = ring[ring_idx] if dev is not None else memoryview(bytearray(frame_bytes))
                ring_idx = (ring_idx + 1) & 3
        start = part*chunk
        count = min(chunk, len(target)-start)
        target[start:start+count] = packet[raw.HEADER_BYTES:raw.HEADER_BYTES+count]
        part += 1
        if part == parts:
            part = 0
            if timing is not None:
                timing.append((first_ns, h["ts_ns"], int.from_bytes(packet[56:60], "little")))
            yield memoryview(extract(plane)).cast("B") if parts == 2 else target


def live_frames(attach, movie=False, overlap=False, b4=False, strip_rows=15, frame_w=3840, frame_h=2160, reboot=None, record_dir=None):
    frames = queue.Queue(1)
    stop = threading.Event()
    dropped = 0
    rec_q = queue.Queue(16) if record_dir is not None else None
    rec_stats = [0, 0]  # written, dropped
    rec_thread = None

    if record_dir is not None:
        record_dir.mkdir(parents=True, exist_ok=True)
        raw_path = record_dir / "frames.raw"

        def write_raw():
            with raw_path.open("wb", buffering=4 * 1024 * 1024) as f:
                while True:
                    chunk = rec_q.get()
                    if chunk is None:
                        break
                    f.write(chunk)
                    rec_stats[0] += 1

        rec_thread = threading.Thread(target=write_raw, daemon=True)
        rec_thread.start()

    def read():
        nonlocal dropped
        try:
            with closing(_usb_frames(attach, movie, overlap=overlap, strip_rows=strip_rows,
                                     frame_w=frame_w, frame_h=frame_h, b4=b4, reboot=reboot)) as stream:
                for frame in stream:
                    if stop.is_set():
                        return
                    # WinUSB reuses its receive buffer on the next read.
                    data = frame if movie else bytes(frame)
                    if rec_q is not None:
                        try:
                            rec_q.put_nowait(bytes(data))
                        except queue.Full:
                            rec_stats[1] += 1
                    try:
                        frames.get_nowait()
                        dropped += 1
                    except queue.Empty:
                        pass
                    frames.put_nowait(data)
        except SystemExit as exc:
            frames.put(RuntimeError(str(exc)))
        except Exception as exc:
            frames.put(exc)
        else:
            frames.put(None)

    worker = threading.Thread(target=read, daemon=True)
    worker.start()
    last = time.monotonic()
    reported = 0
    try:
        while True:
            try:
                item = frames.get(timeout=.2)
            except queue.Empty:
                if not worker.is_alive() and frames.empty():
                    raise RuntimeError("USB reader exited during startup or capture")
                continue
            if isinstance(item, Exception):
                raise item
            if item is None:
                return
            if time.monotonic() - last >= 5:
                last = time.monotonic()
                if dropped != reported:
                    reported = dropped
                    print(f"Display skips total={reported}", flush=True)
            yield item
    finally:
        stop.set()
        worker.join(2.5)
        if rec_thread is not None:
            rec_q.put(None)
            rec_thread.join(10.0)
            meta = {
                "width": frame_w,
                "height": frame_h,
                "fps": 24000 / 1001 if movie else 30.0,
                "bayer": "RGGB",
                "bit_depth": 12,
                "container_bits": 16,
                "shift": 2 if movie else 0,
                "black_level": 512 if movie else 128,
                "frames": rec_stats[0],
                "dropped": rec_stats[1],
            }
            (record_dir / "meta.json").write_text(json.dumps(meta, indent=2))
            print(f"Recorded {rec_stats[0]} raw frames (dropped {rec_stats[1]}) to {record_dir}", flush=True)
        print(f"Display skips total={dropped}", flush=True)


def replay_frames(folder):
    paths = sorted(folder.glob("*.raw"))
    if not paths:
        raise RuntimeError(f"No .raw frames found in {folder}")
    while True:
        for path in paths:
            data = path.read_bytes()
            if len(data) not in FORMATS:
                raise RuntimeError(f"Unexpected Bayer frame size in {path}")
            yield data


def render(data, white, wide=True, frame_w=3840, frame_h=2160):
    # Convert RGGB at sensor resolution and apply a 12-bit lookup table
    # at display resolution. Gains approximate the previous MP4 export.
    if len(data) == raw.FRAME_BYTES:
        w, h = raw.FRAME_W, raw.FRAME_H
    else:
        w, h = frame_w, frame_h
    words = np.frombuffer(data, dtype="<u2").reshape(h, w)
    if len(data) != raw.FRAME_BYTES:
        from extract_b5 import display_copy
        words, _ = display_copy(words)
        # Reduce 4x for display only. Average both green samples in each CFA cell.
        cells = words.reshape(h // 2, 2, w // 2, 2)
        green = cv2.addWeighted(cells[:, 0, :, 1], .5, cells[:, 1, :, 0], .5, 0)
        bgr = cv2.merge((cells[:, 1, :, 1], green, cells[:, 0, :, 0]))
        bgr = cv2.resize(bgr, (960, max(1, round(960 * h / w))), interpolation=cv2.INTER_AREA)
    else:
        bgr = cv2.demosaicing(words[:, 2:1998], cv2.COLOR_BayerRGGB2BGR)
        bgr = cv2.resize(bgr, (1008, 290 if wide else 567), interpolation=cv2.INTER_AREA)
    target = max(64., (float(np.percentile(bgr[::8, ::8, 1], 99.5)) / 4 - 128) * 1.15)
    white = target if white is None else white * .9 + target * .1
    ramp = (np.arange(4096, dtype=np.float32) - 128) / white
    lut = (np.clip(ramp[None, :] * np.array([[2.13], [1.0], [2.66]], np.float32),
                   0, 1) ** .45 * 255).astype(np.uint8)
    bgr >>= 2
    np.minimum(bgr, 4095, out=bgr)
    return cv2.merge([lut[i][ch] for i, ch in enumerate(cv2.split(bgr))]), white


def preview(source, replay=False, wide=True, gif_path=None, gif_seconds=4.0, frame_w=3840, frame_h=2160):
    white = None
    count = 0
    fps = 0.0
    start = deadline = None
    gif_frames = []
    gif_start = None
    gif_last = 0.0
    for data in source:
        image, white = render(data, white, wide, frame_w, frame_h)
        now = time.perf_counter()
        if start is None:
            start = deadline = now
            cv2.namedWindow(TITLE, cv2.WINDOW_AUTOSIZE)
        count += 1
        if now - start >= 1:
            fps = count / (now - start)
            start, count = now, 0
        label = ("REPLAY" if replay else "LIVE") + (f"  {fps:.1f} fps" if fps else "")
        label += f"  {frame_w}x{frame_h}" if len(data) != raw.FRAME_BYTES else "  A: " + ("native" if wide else "16:9")
        for color, thickness in [((0, 0, 0), 3), ((255, 255, 255), 1)]:
            cv2.putText(image, label, (14, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, thickness, cv2.LINE_AA)
        cv2.imshow(TITLE, image)
        if gif_path is not None:
            if gif_start is None:
                gif_start = now
                print(f"Recording {gif_seconds:g}s preview GIF to {gif_path}", flush=True)
            if now - gif_start < gif_seconds and now - gif_last >= 0.1:
                from PIL import Image
                small = cv2.resize(image, (480, 270), interpolation=cv2.INTER_AREA)
                gif_frames.append(Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB)))
                gif_last = gif_start + int((now-gif_start)*10) / 10
            elif gif_frames and now - gif_start >= gif_seconds:
                gif_path.parent.mkdir(parents=True, exist_ok=True)
                gif_frames[0].save(gif_path, save_all=True, append_images=gif_frames[1:],
                                   duration=100, loop=0, optimize=True)
                print(f"Saved preview GIF ({len(gif_frames)} frames): {gif_path}", flush=True)
                gif_frames = []
                gif_path = None
        wait = 1
        if replay:
            deadline = max(now, deadline + 1001 / (24000 if len(data) != raw.FRAME_BYTES else 30000))
            wait = max(1, round((deadline - time.perf_counter()) * 1000))
        key = cv2.waitKey(wait) if replay else cv2.pollKey()
        if key & 255 in (ord("a"), ord("A")):
            wide = not wide
        if key & 255 in (27, ord("q"), ord("Q")):
            break
        if cv2.getWindowProperty(TITLE, cv2.WND_PROP_VISIBLE) < 1:
            break
    if gif_frames:
        from PIL import Image
        gif_path.parent.mkdir(parents=True, exist_ok=True)
        gif_frames[0].save(gif_path, save_all=True, append_images=gif_frames[1:],
                           duration=100, loop=0, optimize=True)
        print(f"Saved preview GIF ({len(gif_frames)} frames): {gif_path}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aspect", choices=["native", "16:9"], default="native")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--uhd", action="store_true", help="B5 3840x2160 Bayer preview at about 12 fps with blue-row interpolation")
    parser.add_argument("--b4", action="store_true", help="experimental faster UHD readout, about 14 fps with occasional skipped frames")
    group.add_argument("--replay", type=Path, metavar="DIR", help="loop a folder of saved Bayer frames")
    group.add_argument("--attach", action="store_true", help="read an already-running RawUSB producer")
    parser.add_argument("--overlap", action=argparse.BooleanOptionalAction, default=None, help="keep AIF3 armed and send completed rows during UHD capture")
    parser.add_argument("--rows", type=int, choices=(7, 12, 14, 15, 24, 120, 240), default=15, help="USB strip height in rows (default: 15; use 24 for 24 fps cropped stream)")
    parser.add_argument("--crop", default="3840x2160", help="Active Bayer WxH crop centered in 3840x2160 (e.g. 3200x1800 for 24 fps)")
    parser.add_argument("--record-gif", type=Path, metavar="PATH",
                        help="save a 4-second, 480x270 GIF of the preview")
    parser.add_argument("--gif-seconds", type=float, default=4.0,
                        help="GIF recording duration in seconds (default: 4)")
    parser.add_argument("--record", type=Path, metavar="DIR",
                        help="record lossless 12-bit RAW frames (frames.raw + meta.json) to DIR")
    parser.add_argument("--no-reboot", action="store_true",
                        help="do not reboot the camera when UHD overlap preview exits")
    args = parser.parse_args(argv)
    if args.gif_seconds <= 0:
        parser.error("--gif-seconds must be positive")
    if args.record is not None and args.replay is not None:
        parser.error("--record cannot be used with --replay")
    if args.overlap is None:
        args.overlap = args.uhd
    if args.overlap and not args.uhd:
        parser.error("--overlap requires --uhd")
    if args.b4 and not (args.uhd and args.overlap):
        parser.error("--b4 requires --uhd with overlap")
    try:
        frame_w, frame_h = parse_crop(args.crop)
    except ValueError as exc:
        parser.error(str(exc))
    reboot = (args.uhd and args.overlap and not args.attach and not args.no_reboot)
    source = replay_frames(args.replay) if args.replay else live_frames(
        args.attach, args.uhd, args.overlap, args.b4, args.rows, frame_w, frame_h,
        reboot=reboot, record_dir=args.record)
    try:
        with closing(source):
            preview(source, bool(args.replay), args.aspect == "native",
                    args.record_gif, args.gif_seconds, frame_w, frame_h)
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, cv2.error) as exc:
        raise SystemExit(f"Preview stopped: {exc}") from exc
    finally:
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
