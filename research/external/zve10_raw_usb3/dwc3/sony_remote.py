"""Run from pmca-re with its venv. Verify Sony PC Remote only, without shooting.
Protocol reference: https://github.com/gphoto/libgphoto2/tree/master/camlibs/ptp2
"""
import time
from contextlib import contextmanager

def connect(driver):
    def read(code, args):
        status, data = driver.sendReadCommand(code, args)
        print(f"Operation {code:#06x} {args} returned {status:#06x}, {len(data)} bytes", flush=True)
        if status != 0x2001:
            raise RuntimeError(f"Camera response {status:#06x}")
        return data
    read(0x9201, [1, 0, 0])
    read(0x9201, [2, 0, 0])
    for attempt in range(3):
        info = read(0x9202, [300, 1])
        if len(info) >= 6 and int.from_bytes(info[2:6], 'little'):
            break
        time.sleep(.25)
    else:
        raise RuntimeError("No Sony remote properties reported")
    print("Protocol", int.from_bytes(info[:2], 'little'), flush=True)
    read(0x9201, [3, 0, 0])


@contextmanager
def sony_session():
    from pmca.usb.driver.windows.wpd import MtpContext
    with MtpContext() as context:
        matches = [d for d in context.listDevices(0x054c) if d.idProduct == 0x0d97]
        if len(matches) != 1:
            raise ValueError("Expected one Sony PC Remote WPD device")
        camera = context.openDevice(matches[0])
        try:
            connect(camera)
            yield
        finally:
            camera.device.Close()
