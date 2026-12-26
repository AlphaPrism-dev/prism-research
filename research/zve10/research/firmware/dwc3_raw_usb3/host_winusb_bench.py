"""Async multi-URB WinUSB bulk IN benchmark + live DWC3 GTXTHRCFG sweep for VID_1209&PID_5A30."""
from collections import deque
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import struct
import sys
import time

VID = 0x1209
PID = 0x5A30
PIPE_ID = 0x81

DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x01
FILE_SHARE_WRITE = 0x02
OPEN_EXISTING = 3
FILE_FLAG_OVERLAPPED = 0x40000000
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
ERROR_IO_PENDING = 997
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
RAW_IO = 7
MAXIMUM_TRANSFER_SIZE = 8


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


GUID_DEVINTERFACE_USB_DEVICE = GUID(
    0xA5DCBF10, 0x6530, 0x11D2,
    (ctypes.c_ubyte * 8)(0x90, 0x1F, 0x00, 0xC0, 0x4F, 0xB9, 0x51, 0xED)
)


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_void_p),
        ("InternalHigh", ctypes.c_void_p),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


class WINUSB_SETUP_PACKET(ctypes.Structure):
    _fields_ = [
        ("RequestType", ctypes.c_ubyte),
        ("Request", ctypes.c_ubyte),
        ("Value", wintypes.WORD),
        ("Index", wintypes.WORD),
        ("Length", wintypes.WORD),
    ]


setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
winusb = ctypes.WinDLL("winusb", use_last_error=True)

setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID),
    wintypes.DWORD, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)
]
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
    ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p
]
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE
]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.WaitForMultipleObjects.argtypes = [
    wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD
]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

winusb.WinUsb_Initialize.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
winusb.WinUsb_Free.argtypes = [ctypes.c_void_p]
winusb.WinUsb_SetPipePolicy.argtypes = [
    ctypes.c_void_p, ctypes.c_ubyte, wintypes.ULONG, wintypes.ULONG, ctypes.c_void_p
]
winusb.WinUsb_GetPipePolicy.argtypes = [
    ctypes.c_void_p, ctypes.c_ubyte, wintypes.ULONG,
    ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p
]
winusb.WinUsb_ControlTransfer.argtypes = [
    ctypes.c_void_p, WINUSB_SETUP_PACKET, ctypes.c_void_p, wintypes.ULONG,
    ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p
]
winusb.WinUsb_ReadPipe.argtypes = [
    ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_void_p, wintypes.ULONG,
    ctypes.POINTER(wintypes.ULONG), ctypes.POINTER(OVERLAPPED)
]
winusb.WinUsb_AbortPipe.argtypes = [ctypes.c_void_p, ctypes.c_ubyte]
winusb.WinUsb_ResetPipe.argtypes = [ctypes.c_void_p, ctypes.c_ubyte]
winusb.WinUsb_GetOverlappedResult.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(OVERLAPPED),
    ctypes.POINTER(wintypes.ULONG), wintypes.BOOL
]


def _can_open_winusb(path: str) -> bool:
    h = kernel32.CreateFileW(
        path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
        None, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, None
    )
    if h == INVALID_HANDLE_VALUE:
        return False
    iface = ctypes.c_void_p()
    try:
        if not winusb.WinUsb_Initialize(h, ctypes.byref(iface)):
            return False
        winusb.WinUsb_Free(iface)
        return True
    finally:
        kernel32.CloseHandle(h)


def find_device_path(vid: int, pid: int, *, guid=GUID_DEVINTERFACE_USB_DEVICE, child=False) -> str | None:
    needle = f"vid_{vid:04x}&pid_{pid:04x}".lower()
    hdev = setupapi.SetupDiGetClassDevsW(
        ctypes.byref(guid), None, None,
        DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
    )
    if not hdev or hdev == INVALID_HANDLE_VALUE:
        return None
    matches = []
    try:
        idx = 0
        did = SP_DEVICE_INTERFACE_DATA()
        did.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
        while setupapi.SetupDiEnumDeviceInterfaces(
            hdev, None, ctypes.byref(guid), idx, ctypes.byref(did)
        ):
            idx += 1
            req_size = wintypes.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdev, ctypes.byref(did), None, 0, ctypes.byref(req_size), None
            )
            if req_size.value == 0:
                continue
            buf = ctypes.create_string_buffer(req_size.value)
            cb = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = cb
            if setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdev, ctypes.byref(did), buf, req_size.value, None, None
            ):
                path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                if needle + ("&mi_" if child else "") in path.lower():
                    matches.append(path)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)
    if not matches:
        return None
    if child:
        for path in matches:
            if "&mi_00" not in path.lower() and _can_open_winusb(path):
                return path
        for path in matches:
            if _can_open_winusb(path):
                return path
    return matches[0]


def read_telemetry(hwusb):
    pkt = WINUSB_SETUP_PACKET(0xC0, 0x24, 0, 0, 32)
    buf = ctypes.create_string_buffer(32)
    xferred = wintypes.ULONG(0)
    if winusb.WinUsb_ControlTransfer(hwusb, pkt, buf, 32, ctypes.byref(xferred), None):
        vals = struct.unpack("<8I", buf.raw[:xferred.value])
        return vals
    return None


def set_gtxthrcfg(hwusb, val: int):
    pkt = WINUSB_SETUP_PACKET(0x40, 0x22, (val >> 16) & 0xFFFF, val & 0xFFFF, 0)
    xferred = wintypes.ULONG(0)
    return bool(winusb.WinUsb_ControlTransfer(hwusb, pkt, None, 0, ctypes.byref(xferred), None))


def set_fast_queue(hwusb, enabled: bool):
    pkt = WINUSB_SETUP_PACKET(0x40, 0x23, 1 if enabled else 0, 0, 0)
    xferred = wintypes.ULONG(0)
    return bool(winusb.WinUsb_ControlTransfer(hwusb, pkt, None, 0, ctypes.byref(xferred), None))


def set_stream_mode(hwusb, mode: int, *, interface_id=None):
    pkt = WINUSB_SETUP_PACKET(0x40 if interface_id is None else 0x41, 0x25, mode & 0xFFFF, interface_id or 0, 0)
    xferred = wintypes.ULONG(0)
    return bool(winusb.WinUsb_ControlTransfer(hwusb, pkt, None, 0, ctypes.byref(xferred), None))


def queue_sg_test(hwusb, phys_hi16: int, len_code: int):
    pkt = WINUSB_SETUP_PACKET(0x40, 0x26, phys_hi16 & 0xFFFF, len_code & 0xFFFF, 0)
    xferred = wintypes.ULONG(0)
    return bool(winusb.WinUsb_ControlTransfer(hwusb, pkt, None, 0, ctypes.byref(xferred), None))


def read_sg_telemetry(hwusb, *, interface_id=None):
    pkt = WINUSB_SETUP_PACKET(0xC0 if interface_id is None else 0xC1, 0x27, 0, interface_id or 0, 32)
    buf = ctypes.create_string_buffer(32)
    xferred = wintypes.ULONG(0)
    if winusb.WinUsb_ControlTransfer(hwusb, pkt, buf, 32, ctypes.byref(xferred), None):
        return struct.unpack("<7Ii", buf.raw[:xferred.value])
    return None


def read_one_sg_frame(hwusb, buf, max_len: int, timeout_ms: int = 5000, *, pipe=PIPE_ID):
    ev = kernel32.CreateEventW(None, True, False, None)
    ov = OVERLAPPED()
    ov.hEvent = ev
    transferred = wintypes.ULONG(0)
    try:
        ok = winusb.WinUsb_ReadPipe(hwusb, pipe, buf, max_len, ctypes.byref(transferred), ctypes.byref(ov))
        if not ok:
            err = ctypes.get_last_error()
            if err != ERROR_IO_PENDING:
                raise ctypes.WinError(err, f"WinUsb_ReadPipe failed err={err}")
            w = kernel32.WaitForMultipleObjects(1, (wintypes.HANDLE * 1)(ev), False, timeout_ms)
            if w != WAIT_OBJECT_0:
                winusb.WinUsb_AbortPipe(hwusb, pipe)
                tmp = wintypes.ULONG(0)
                winusb.WinUsb_GetOverlappedResult(hwusb, ctypes.byref(ov), ctypes.byref(tmp), True)
                raise TimeoutError(f"WinUsb_ReadPipe timeout after {timeout_ms}ms")
            if not winusb.WinUsb_GetOverlappedResult(hwusb, ctypes.byref(ov), ctypes.byref(transferred), False):
                err = ctypes.get_last_error()
                raise ctypes.WinError(err, f"GetOverlappedResult failed err={err}")
        return transferred.value
    finally:
        kernel32.CloseHandle(ev)


@contextmanager
def winusb_read_pipeline(interface, pipe, depth, size):
    """Keep bulk reads posted and deliver their bytes in submission order."""
    limit = wintypes.ULONG()
    length = wintypes.ULONG(ctypes.sizeof(limit))
    if not winusb.WinUsb_GetPipePolicy(interface, pipe, MAXIMUM_TRANSFER_SIZE,
                                      ctypes.byref(length), ctypes.byref(limit)):
        raise ctypes.WinError(ctypes.get_last_error())
    # 1024-byte boundaries also satisfy this gadget's 512-byte USB 2 packets.
    size = min(size, limit.value) // 1024 * 1024
    if not size:
        raise ValueError("WinUSB read limit is smaller than one SuperSpeed packet")
    raw_io = ctypes.c_ubyte(1)
    if not winusb.WinUsb_SetPipePolicy(interface, pipe, RAW_IO, 1, ctypes.byref(raw_io)):
        raise ctypes.WinError(ctypes.get_last_error())

    slots = []
    pending_reads = deque()
    resubmit_error = None

    def submit(slot):
        event, buffer, operation, transferred = slot
        if not kernel32.ResetEvent(event):
            raise ctypes.WinError(ctypes.get_last_error())
        ctypes.memset(ctypes.byref(operation), 0, ctypes.sizeof(operation))
        operation.hEvent = event
        transferred.value = 0
        complete = winusb.WinUsb_ReadPipe(interface, pipe, buffer, size,
                                         ctypes.byref(transferred), ctypes.byref(operation))
        if not complete:
            error = ctypes.get_last_error()
            if error != ERROR_IO_PENDING:
                raise ctypes.WinError(error)
        pending_reads.append((slot, not complete))

    def read(timeout_ms):
        nonlocal resubmit_error
        if resubmit_error is not None:
            raise resubmit_error
        slot, pending = pending_reads[0]
        event, buffer, operation, transferred = slot
        if pending:
            status = kernel32.WaitForSingleObject(event, timeout_ms)
            if status == WAIT_TIMEOUT:
                raise TimeoutError(f"WinUSB read timed out after {timeout_ms} ms")
            if status != WAIT_OBJECT_0:
                raise ctypes.WinError(ctypes.get_last_error())
            pending_reads.popleft()
            if not winusb.WinUsb_GetOverlappedResult(interface, ctypes.byref(operation),
                                                     ctypes.byref(transferred), False):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            pending_reads.popleft()
        data = ctypes.string_at(buffer, transferred.value)
        try:
            submit(slot)
        except OSError as exc:
            # A disconnect after read completion can still leave a full ARW.
            if not data:
                raise
            resubmit_error = exc
        return data

    try:
        for _ in range(depth):
            buffer, operation, transferred = ctypes.create_string_buffer(size), OVERLAPPED(), wintypes.ULONG()
            event = kernel32.CreateEventW(None, True, False, None)
            if not event:
                raise ctypes.WinError(ctypes.get_last_error())
            slot = (event, buffer, operation, transferred)
            slots.append(slot)
            submit(slot)
        print(f"WinUSB pipe {pipe:#04x}: {depth} queued reads of {size:,} bytes", flush=True)
        yield read
    finally:
        inflight = [slot for slot, pending in pending_reads if pending]
        if inflight:
            winusb.WinUsb_AbortPipe(interface, pipe)
            for _, _, operation, transferred in inflight:
                winusb.WinUsb_GetOverlappedResult(interface, ctypes.byref(operation),
                                                   ctypes.byref(transferred), True)
        for event, _, _, _ in slots:
            kernel32.CloseHandle(event)


def parse_wire_hdr(raw_bytes: bytes):
    magic, hdr_bytes, uid, ts_ns, fid, plen, w, h, fmt, flags, n_ext, phys0 = struct.unpack(
        "<IIQQIIHHHHII", raw_bytes[:48]
    )
    return {
        "magic": magic, "hdr_bytes": hdr_bytes, "uid": uid, "ts_ns": ts_ns,
        "frame_id": fid, "payload_len": plen, "width": w, "height": h,
        "format": fmt, "flags": flags, "n_extents": n_ext, "first_phys": phys0,
    }


def run_sg_tests(hwusb):
    print("\n=== Physical SG Zero-Copy Smoke Tests (0x96000000+) ===")
    raw_io_off = ctypes.c_ubyte(0)
    winusb.WinUsb_SetPipePolicy(hwusb, PIPE_ID, 7, 1, ctypes.byref(raw_io_off))
    assert set_stream_mode(hwusb, 1), f"set_stream_mode(1) failed err={ctypes.get_last_error()}"
    winusb.WinUsb_ResetPipe(hwusb, PIPE_ID)

    st = read_sg_telemetry(hwusb)
    print(f"SG initial state: mode={st[0]} hw_mask={st[1]:#x} trbs={st[2]} sw={st[3]} done={st[4]}")

    max_buf = 32 * 1024 * 1024
    rx_buf = (ctypes.c_ubyte * max_buf)()

    cases = [
        ("A: ZLP exact-1MiB boundary", 0x9600, 0xFFFE, 1048512, 1),
        ("B: IMX284 0xb5 4896x2760 cRAW", 0x9600, 0x0000, 13512960, 0),
        ("C: Full 24.3MB multi-TRB split (>16MiB)", 0x9600, 0xFFFF, 24337152, 0),
    ]
    for label, phys_hi, lcode, exp_len, exp_zlp in cases:
        t0 = time.perf_counter()
        assert queue_sg_test(hwusb, phys_hi, lcode), f"queue_sg_test({label}) failed err={ctypes.get_last_error()}"
        n = read_one_sg_frame(hwusb, rx_buf, max_buf, timeout_ms=5000)
        dt = time.perf_counter() - t0
        hdr = parse_wire_hdr(bytes(memoryview(rx_buf)[:64]))
        sample = bytes(memoryview(rx_buf)[64:80]).hex()
        print(
            f"[{label}] got={n} B (expected {64 + exp_len} B) in {dt*1e3:.2f} ms "
            f"({n/1e6/dt:.2f} MB/s) magic={hdr['magic']:#010x} fid={hdr['frame_id']} "
            f"flags={hdr['flags']:#x} phys0={hdr['first_phys']:#010x} sample[0:16]={sample}"
        )
        assert n == 64 + exp_len, f"length mismatch: {n} != {64 + exp_len}"
        assert hdr["magic"] == 0x33425355, f"bad magic {hdr['magic']:#x}"
        assert hdr["payload_len"] == exp_len, f"bad payload_len {hdr['payload_len']}"
        assert (hdr["flags"] & 1) == exp_zlp, f"bad ZLP flag {hdr['flags']}"
        assert hdr["first_phys"] == (phys_hi << 16), f"bad first_phys {hdr['first_phys']:#x}"

    # Test D: NRDY idle wait then ERDY wakeup
    print("[D: NRDY idle wait -> late frame wakeup]")
    ev = kernel32.CreateEventW(None, True, False, None)
    ov = OVERLAPPED()
    ov.hEvent = ev
    xf = wintypes.ULONG(0)
    try:
        ok = winusb.WinUsb_ReadPipe(hwusb, PIPE_ID, rx_buf, max_buf, ctypes.byref(xf), ctypes.byref(ov))
        assert not ok and ctypes.get_last_error() == ERROR_IO_PENDING
        w = kernel32.WaitForMultipleObjects(1, (wintypes.HANDLE * 1)(ev), False, 250)
        assert w != WAIT_OBJECT_0, "expected idle wait before queueing frame!"
        t0 = time.perf_counter()
        assert queue_sg_test(hwusb, 0x9600, 0x0000)
        w2 = kernel32.WaitForMultipleObjects(1, (wintypes.HANDLE * 1)(ev), False, 3000)
        assert w2 == WAIT_OBJECT_0, "late frame failed to wake waiting ReadPipe!"
        assert winusb.WinUsb_GetOverlappedResult(hwusb, ctypes.byref(ov), ctypes.byref(xf), False)
        dt = time.perf_counter() - t0
        assert xf.value == 64 + 13512960
        print(f"  -> Woke idle ReadPipe cleanly: {xf.value} B in {dt*1e3:.2f} ms ({xf.value/1e6/dt:.2f} MB/s)")
    finally:
        kernel32.CloseHandle(ev)

    # Test E: 10-frame pipelined 13.5MB burst
    n_burst = 10
    print(f"[E: {n_burst}x 13.5MB pipelined burst from 0x96000000]")
    t0 = time.perf_counter()
    rx_bytes = 0
    ev = kernel32.CreateEventW(None, True, False, None)
    try:
        # Queue initial 4 frames to fill pipeline, then drain & top up
        for _ in range(4):
            assert queue_sg_test(hwusb, 0x9600, 0x0000)
        queued = 4
        for i in range(n_burst):
            if queued < n_burst:
                assert queue_sg_test(hwusb, 0x9600, 0x0000)
                queued += 1
            n = read_one_sg_frame(hwusb, rx_buf, max_buf, timeout_ms=5000)
            assert n == 64 + 13512960
            rx_bytes += n
    finally:
        kernel32.CloseHandle(ev)
    dt = time.perf_counter() - t0
    print(
        f"  -> {n_burst} frames ({rx_bytes/(1024*1024):.2f} MiB) in {dt:.3f}s = "
        f"{rx_bytes/1e6/dt:.2f} MB/s ({n_burst/dt:.2f} fps)"
    )

    st2 = read_sg_telemetry(hwusb)
    print(f"SG final state: mode={st2[0]} hw_mask={st2[1]:#x} trbs={st2[2]} sw={st2[3]} done={st2[4]} last_uid={st2[5]} last_bytes={st2[6]} st={st2[7]}")

    # Verify clean switch back to MODE_BENCH (0)
    print("[F: Switch back to MODE_BENCH=0 and verify 1s stream]")
    assert set_stream_mode(hwusb, 0)
    raw_io_on = ctypes.c_ubyte(1)
    winusb.WinUsb_SetPipePolicy(hwusb, PIPE_ID, 7, 1, ctypes.byref(raw_io_on))
    winusb.WinUsb_ResetPipe(hwusb, PIPE_ID)
    set_fast_queue(hwusb, True)
    run_burst_test(hwusb, 1.0, 8, 2 * 1024 * 1024)


def run_burst_test(hwusb, duration: float, num_urbs: int, urb_size: int) -> float:
    bufs = [(ctypes.c_ubyte * urb_size)() for _ in range(num_urbs)]
    ovs = [OVERLAPPED() for _ in range(num_urbs)]
    events = (wintypes.HANDLE * num_urbs)()
    for i in range(num_urbs):
        ev = kernel32.CreateEventW(None, True, False, None)
        ovs[i].hEvent = ev
        events[i] = ev

    def submit(i: int):
        kernel32.ResetEvent(events[i])
        transferred = wintypes.ULONG(0)
        ok = winusb.WinUsb_ReadPipe(
            hwusb, PIPE_ID, bufs[i], urb_size, ctypes.byref(transferred), ctypes.byref(ovs[i])
        )
        if not ok and ctypes.get_last_error() != ERROR_IO_PENDING:
            raise OSError(f"WinUsb_ReadPipe[{i}] failed err={ctypes.get_last_error()}")

    for i in range(num_urbs):
        submit(i)

    total_bytes = 0
    total_urbs = 0
    t0 = time.perf_counter()
    try:
        while time.perf_counter() - t0 < duration:
            w = kernel32.WaitForMultipleObjects(num_urbs, events, False, 2000)
            if w < WAIT_OBJECT_0 or w >= WAIT_OBJECT_0 + num_urbs:
                break
            idx = w - WAIT_OBJECT_0
            xferred = wintypes.ULONG(0)
            if not winusb.WinUsb_GetOverlappedResult(hwusb, ctypes.byref(ovs[idx]), ctypes.byref(xferred), False):
                break
            total_bytes += xferred.value
            total_urbs += 1
            submit(idx)
    finally:
        dt = time.perf_counter() - t0
        winusb.WinUsb_AbortPipe(hwusb, PIPE_ID)
        tmp_xf = wintypes.ULONG(0)
        for i in range(num_urbs):
            winusb.WinUsb_GetOverlappedResult(hwusb, ctypes.byref(ovs[i]), ctypes.byref(tmp_xf), True)
            kernel32.CloseHandle(events[i])

    mbps = total_bytes / 1e6 / dt
    mibps = total_bytes / (1024 * 1024) / dt
    print(f"  -> {total_bytes/(1024*1024):.1f} MiB in {dt:.3f}s ({total_urbs} URBs) = {mibps:.2f} MiB/s ({mbps:.2f} MB/s)")
    return mbps


def main():
    args = [a for a in sys.argv[1:] if a != "--sg-test"]
    sg_test = "--sg-test" in sys.argv[1:]
    duration = float(args[0]) if len(args) > 0 else 3.0
    wait_s = float(args[1]) if len(args) > 1 else 20.0

    deadline = time.monotonic() + wait_s
    path = None
    while time.monotonic() < deadline:
        path = find_device_path(VID, PID)
        if path:
            break
        time.sleep(0.25)
    if not path:
        print(f"ERROR: VID_{VID:04X}&PID_{PID:04X} not found within {wait_s}s")
        sys.exit(1)

    print(f"Found device: {path}")
    hfile = kernel32.CreateFileW(
        path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
        None, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, None
    )
    hwusb = ctypes.c_void_p()
    if not winusb.WinUsb_Initialize(hfile, ctypes.byref(hwusb)):
        print(f"ERROR: WinUsb_Initialize failed err={ctypes.get_last_error()}")
        kernel32.CloseHandle(hfile)
        sys.exit(1)

    raw_io = ctypes.c_ubyte(1)
    winusb.WinUsb_SetPipePolicy(hwusb, PIPE_ID, 7, 1, ctypes.byref(raw_io))

    t = read_telemetry(hwusb)
    orig_thrcfg = 0
    if t:
        orig_thrcfg = t[5]
        print(
            f"Telemetry: urbs={t[0]} dev_buf={t[1]} dev_reqs={t[2]} "
            f"GSBUSCFG0={t[3]:#010x} GSBUSCFG1={t[4]:#010x} GTXTHRCFG={t[5]:#010x} "
            f"GUSB3PIPECTL={t[6]:#010x} GTXFIFOSIZ1={t[7]:#010x}"
        )

    try:
        if sg_test:
            run_sg_tests(hwusb)
            return

        print("[1] Normal map_request (fast_queue=0), 8x1MiB host URBs:")
        set_fast_queue(hwusb, False)
        run_burst_test(hwusb, duration, 8, 1024 * 1024)

        print("[2] Zero-cache-flush fast_ep_queue (fast_queue=1), 8x1MiB host URBs:")
        set_fast_queue(hwusb, True)
        run_burst_test(hwusb, duration, 8, 1024 * 1024)

        print("[3] fast_queue=1, 8x2MiB host URBs:")
        run_burst_test(hwusb, duration, 8, 2 * 1024 * 1024)

        for thrcfg in [0x21100000, 0x24100000, 0x28100000]:
            print(f"[4] fast_queue=1 + GTXTHRCFG={thrcfg:#010x}, 8x2MiB host URBs:")
            set_gtxthrcfg(hwusb, thrcfg)
            t2 = read_telemetry(hwusb)
            if t2:
                print(f"  readback GTXTHRCFG={t2[5]:#010x}")
            run_burst_test(hwusb, duration, 8, 2 * 1024 * 1024)

        if orig_thrcfg:
            set_gtxthrcfg(hwusb, orig_thrcfg)
    finally:
        winusb.WinUsb_Free(hwusb)
        kernel32.CloseHandle(hfile)


if __name__ == "__main__":
    main()
