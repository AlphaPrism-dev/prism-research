"""Receive framed ARWs using the existing WinUSB SG transport."""
import argparse
from contextlib import nullcontext
import struct
import sys
import time
from pathlib import Path

HEADER = struct.Struct("<IIQQIIHHHHII4I")
MAGIC = 0x33425355
ARW_FORMAT = 4
MAX_FILE = 64 * 1024 * 1024
READ_SIZE = 1024 * 1024
PIPELINE_DEPTH = 8
PIPELINE_READ_SIZE = 2 * READ_SIZE
RAW_INTERFACE_GUID = "18e9442e-d021-4a61-ad87-3ca61ee77509"


class CompositeRaw:
    """Only open the RAW WinUSB child. Never claim the Sony WPD interface."""
    VID, PID = 0x054C, 0x0D97

    def __init__(self, backend):
        self.backend = backend

    def __getattr__(self, name):
        return getattr(self.backend, name)

    def find_device_path(self, vid, pid):
        from uuid import UUID
        guid = self.GUID.from_buffer_copy(UUID(RAW_INTERFACE_GUID).bytes_le)
        return self.backend.find_device_path(vid, pid, guid=guid, child=True)

    def configure(self, handle):
        import ctypes as c
        class Pipe(c.Structure):
            _fields_ = [("kind", c.c_int), ("address", c.c_ubyte),
                        ("packet", c.c_ushort), ("interval", c.c_ubyte)]
        descriptor = (c.c_ubyte * 9)()
        if not self.winusb.WinUsb_QueryInterfaceSettings(handle, 0, c.byref(descriptor)):
            raise c.WinError(c.get_last_error())
        if (list(descriptor[:2]) != [9, 4] or descriptor[3] != 0 or
                descriptor[5] != 0xff or descriptor[4] != 1):
            raise ValueError("Expected a single-pipe vendor interface")
        pipe = Pipe()
        if not self.winusb.WinUsb_QueryPipe(handle, 0, 0, c.byref(pipe)):
            raise c.WinError(c.get_last_error())
        if pipe.kind != 2 or not 0x81 <= pipe.address <= 0x8f:
            raise ValueError("Expected a bulk IN endpoint")
        self.interface_id = descriptor[2]
        self.PIPE_ID = pipe.address
        print(f"RAW interface {self.interface_id}, pipe {self.PIPE_ID:#04x}", flush=True)

    def read_sg_telemetry(self, handle):
        return self.backend.read_sg_telemetry(handle, interface_id=self.interface_id)

    def set_stream_mode(self, handle, mode):
        return self.backend.set_stream_mode(handle, mode, interface_id=self.interface_id)

    def read_one_sg_frame(self, *args):
        return self.backend.read_one_sg_frame(*args, pipe=self.PIPE_ID)

    def remote_session(self):
        from sony_remote import sony_session
        return sony_session()


def receive_frame(read, pending=None):
    """Read records with a common UID and zero-based chunk indices.

    The sender puts the count in flags[31:16] and the file size in reserved.
    These become wire reserved[0] and reserved[1]. Both zero means one record.
    The reader returns None at EOF and b"" for a USB zero-length packet.
    """
    if pending is None:
        pending = bytearray()

    def take(count):
        while len(pending) < count:
            data = read()
            if data is None:
                raise EOFError("Incomplete ARW record")
            if data:
                pending.extend(data)
        data = bytes(pending[:count])
        del pending[:count]
        return data

    frame = bytearray()
    identity = None
    for index in range(65535):
        (magic, header_size, uid, _, chunk_id, length, width, height, fmt,
         _, extent_count, _, chunks, total, _, _) = HEADER.unpack(take(HEADER.size))
        if magic != MAGIC or header_size != HEADER.size or fmt != ARW_FORMAT:
            raise ValueError("Expected a framed ARW record")
        if not chunks and not total:
            chunks, total, chunk_id = 1, length, 0
        if not (1 <= chunks <= 65535 and 1 <= length <= total <= MAX_FILE
                and 1 <= extent_count <= 26 and width and height):
            raise ValueError("Invalid ARW header")
        current = (uid, width, height, chunks, total)
        if identity is None:
            identity = current
        remaining = total - len(frame) - length
        if current != identity or chunk_id != index or remaining < chunks - index - 1:
            raise ValueError("ARW chunk sequence or size mismatch")
        while length:
            if pending:
                n = min(length, len(pending))
                frame.extend(memoryview(pending)[:n])
                del pending[:n]
            else:
                data = read()
                if data is None:
                    raise EOFError("Incomplete ARW payload")
                n = min(length, len(data))
                frame.extend(memoryview(data)[:n])
                pending.extend(data[n:])
            length -= n
        if index + 1 == chunks:
            if len(frame) != total or not frame.startswith(b"II*\0"):
                raise ValueError("Invalid TIFF signature or incomplete ARW")
            return uid, frame
    raise ValueError("Too many ARW chunks")


def save_burst(read, count, directory, idle_seconds=None):
    """Keep at most two writes outstanding. Publish only complete files."""
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4

    if count < 1:
        raise ValueError("Expected a positive frame count")
    directory.mkdir(parents=True, exist_ok=True)
    prefix = uuid4().hex
    pending = bytearray()
    writes = deque()
    total = 0
    arrival_times = []
    wire_bytes = 0
    first_read_at = last_read_at = None

    def read_record():
        nonlocal wire_bytes, first_read_at, last_read_at
        data = read()
        if data:
            wire_bytes += len(data)
            if idle_seconds is not None:
                last_read_at = time.perf_counter()
                if first_read_at is None:
                    first_read_at = last_read_at
        return data

    def save(path, data):
        partial = path.with_suffix(".part")
        stream = partial.open("xb")
        try:
            with stream:
                if stream.write(data) != len(data):
                    raise OSError("Short ARW write")
            partial.rename(path)
        finally:
            partial.unlink(missing_ok=True)

    with ThreadPoolExecutor(max_workers=1) as writer:
        for index in range(count):
            disk_wait_ms = 0.0
            if len(writes) == 2:
                wait_started = time.perf_counter()
                writes.popleft().result()
                disk_wait_ms = (time.perf_counter() - wait_started) * 1000
            first_read_at = last_read_at if pending else None
            initial_bytes = wire_bytes
            already_buffered = bool(pending)
            try:
                uid, frame = receive_frame(read_record, pending)
            except TimeoutError:
                if idle_seconds is None or not arrival_times or already_buffered or wire_bytes != initial_bytes:
                    raise
                print("Burst ended after the idle interval", flush=True)
                break
            arrived = time.perf_counter()
            if idle_seconds is not None:
                arrival_times.append(arrived)
                print(f"Frame {index + 1} uid={uid:016x} bytes={len(frame)} "
                      f"elapsed={arrived - arrival_times[0]:.6f}s "
                      f"read_span_ms={(arrived - first_read_at) * 1000:.2f} "
                      f"disk_wait_ms={disk_wait_ms:.2f}", flush=True)
            path = directory / f"burst-{prefix}-{index:06d}-{uid:016x}.arw"
            writes.append(writer.submit(save, path, frame))
            total += len(frame)
        for job in writes:
            job.result()
    if idle_seconds is not None and len(arrival_times) > 1:
        span = arrival_times[-1] - arrival_times[0]
        print(f"Arrival rate {(len(arrival_times) - 1) / span:.2f} fps "
              f"across {len(arrival_times)} complete frames", flush=True)
    return total


def report(usb, interface, stage, received):
    try:
        stats = usb.read_sg_telemetry(interface)
    except (OSError, struct.error):
        stats = None
    keys = "mode hw_mask active_trbs queued done_pending last_uid_low last_bytes last_status"
    info = " ".join(f"{k}={v}" for k, v in zip(keys.split(), stats)) if stats else "SG unavailable"
    print(f"{stage} received={received} {info}", file=sys.stderr, flush=True)


def read_session(usb, path, deadline, *, burst=None, read_depth=PIPELINE_DEPTH):
    import ctypes
    handle = usb.kernel32.CreateFileW(
        path, usb.GENERIC_READ | usb.GENERIC_WRITE,
        usb.FILE_SHARE_READ | usb.FILE_SHARE_WRITE, None, usb.OPEN_EXISTING,
        usb.FILE_FLAG_OVERLAPPED, None,
    )
    if handle == usb.INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    interface = ctypes.c_void_p()
    try:
        if not usb.winusb.WinUsb_Initialize(handle, ctypes.byref(interface)):
            raise ctypes.WinError(ctypes.get_last_error())
        if isinstance(usb, CompositeRaw):
            usb.configure(interface)
        received = 0
        idle_seconds = burst[2] if burst is not None and len(burst) > 2 else None
        if read_depth == 1:
            raw_io_off = ctypes.c_ubyte(0)
            if not usb.winusb.WinUsb_SetPipePolicy(interface, usb.PIPE_ID, 7, 1,
                                                   ctypes.byref(raw_io_off)):
                raise ctypes.WinError(ctypes.get_last_error())
            buffer = ctypes.create_string_buffer(READ_SIZE)

            def read_one(timeout_ms):
                count = usb.read_one_sg_frame(interface, buffer, READ_SIZE, timeout_ms)
                return ctypes.string_at(buffer, count)

            reads = nullcontext(read_one)
        else:
            reads = usb.winusb_read_pipeline(interface, usb.PIPE_ID, read_depth,
                                               PIPELINE_READ_SIZE)
        if not usb.set_stream_mode(interface, 1):
            raise ctypes.WinError(ctypes.get_last_error())

        def read():
            nonlocal received
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for an ARW")
            if received and idle_seconds is not None:
                remaining = min(remaining, idle_seconds)
            data = read_chunk(max(1, int(remaining * 1000)))
            received += len(data)
            return data

        try:
            with reads as read_chunk:
                report(usb, interface, "Connected", received)
                with usb.remote_session() if isinstance(usb, CompositeRaw) else nullcontext():
                    if burst is not None:
                        result = save_burst(read, *burst)
                    else:
                        result = receive_frame(read)
                report(usb, interface, "Complete", received)
        except (OSError, ValueError, EOFError) as exc:
            report(usb, interface, "Stopped", received)
            if burst is not None and received and isinstance(exc, OSError):
                raise EOFError(f"Burst stopped after {received} wire bytes ({exc})") from exc
            if received and isinstance(exc, OSError):
                raise EOFError(f"Interrupted ARW after {received} wire bytes") from exc
            raise
        return result
    finally:
        if interface.value:
            usb.winusb.WinUsb_Free(interface)
        usb.kernel32.CloseHandle(handle)


def capture(usb, timeout, *, burst=None, read_depth=PIPELINE_DEPTH):
    deadline = time.monotonic() + timeout
    previous = None
    while time.monotonic() < deadline:
        path = usb.find_device_path(usb.VID, usb.PID)
        reason = "Waiting for RAW WinUSB child" if isinstance(usb, CompositeRaw) else "Waiting for RawUSB30"
        if path:
            try:
                return read_session(usb, path, deadline, burst=burst, read_depth=read_depth)
            except TimeoutError:
                raise
            except OSError as exc:
                # Older bench helpers returned plain OSError with a numeric suffix.
                code = getattr(exc, "winerror", None)
                if code is None and str(exc).startswith(("WinUsb_ReadPipe failed err=", "GetOverlappedResult failed err=")):
                    suffix = str(exc).rsplit("=", 1)[1]
                    code = int(suffix) if suffix.isdecimal() else None
                if code not in (2, 31, 433, 1167):
                    raise
                reason = f"Disconnected ({exc}). Waiting for RawUSB30"
        if reason != previous:
            print(reason, file=sys.stderr, flush=True)
            previous = reason
        time.sleep(max(0, min(.35, deadline - time.monotonic())))
    target = "RAW WinUSB child" if isinstance(usb, CompositeRaw) else "RawUSB30"
    raise TimeoutError(f"{target} did not become ready before the deadline")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--burst", type=int, help="Save up to N frames in one session")
    parser.add_argument("--burst-idle", type=float,
                        help="End a burst after this many seconds without another complete frame")
    parser.add_argument("--read-depth", type=int, default=PIPELINE_DEPTH,
                        help="Outstanding WinUSB reads (1 uses the original serial receiver)")
    parser.add_argument("--composite", action="store_true",
                        help="Require a dedicated RAW WinUSB child alongside Sony PC Remote")
    args = parser.parse_args()
    if not 1 <= args.read_depth <= 32:
        parser.error("--read-depth must be between 1 and 32")
    if args.burst is not None and args.burst < 1:
        parser.error("--burst must be positive")
    if args.burst_idle is not None and (args.burst is None or not 0 < args.burst_idle <= 30):
        parser.error("--burst-idle requires --burst and must be positive and at most 30 seconds")
    if not 0 < args.timeout <= 3600:
        parser.error("--timeout must be positive and at most 3600 seconds")

    import host_winusb_bench as usb
    if args.composite:
        root = next(p for p in Path(__file__).resolve().parents if (p / "pmca").is_dir())
        sys.path.insert(0, str(root))
        usb = CompositeRaw(usb)

    output_dir = args.output_dir
    if output_dir is None:
        root = next(p for p in Path(__file__).resolve().parents if (p / "pmca").is_dir())
        output_dir = root / ".local" / "captures"
    try:
        if args.burst:
            total = capture(usb, args.timeout, burst=(args.burst, output_dir, args.burst_idle),
                            read_depth=args.read_depth)
            print(f"Saved {total:,} ARW bytes to {output_dir}")
            return
        uid, frame = capture(usb, args.timeout, read_depth=args.read_depth)
    except (OSError, EOFError, ValueError) as exc:
        raise SystemExit(f"Capture failed ({exc})") from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / f"capture-{uid:016x}-{time.time_ns()}.arw"
    partial = destination.with_suffix(".part")
    with partial.open("xb") as stream:
        stream.write(frame)
    partial.rename(destination)
    print(f"Saved {len(frame):,} bytes to {destination}")


if __name__ == "__main__":
    main()
