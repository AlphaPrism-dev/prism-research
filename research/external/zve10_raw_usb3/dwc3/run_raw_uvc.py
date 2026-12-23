"""Upload raw_uvc.ko to /tmp on live ZV-E10, switch gadget in RAM, and run OpenCV UVC bench."""
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4] / "research" / "zve10"
sys.path[:0] = [str(ROOT / "research" / "common"), str(ROOT)]
import senser_fix  # noqa: F401
from pmca.commands.usb import senserShellCommand
from pmca.platform.backend.senser import SenserPlatformBackend


def pump(raw, seconds=2.0, quiet_after=0.3, marker=None):
    buf = b""
    last = time.monotonic()
    end = last + seconds
    while time.monotonic() < end:
        d = raw.readTerminal()
        if d:
            buf += d
            last = time.monotonic()
            if marker and re.search(rf"^{re.escape(marker)} [0-9]+\r?$", buf.decode("latin1", "replace"), re.M):
                time.sleep(0.05)
                buf += raw.readTerminal() or b""
                break
        elif (time.monotonic() - last) > quiet_after and not marker:
            break
        else:
            time.sleep(0.02)
    return buf.decode("latin1", "replace")


def main():
    ko_path = Path(__file__).resolve().parent / "raw_uvc.ko"
    ko_bytes = ko_path.read_bytes()
    print(f"Uploading {ko_path.name} ({len(ko_bytes)} bytes) to /tmp/raw_uvc.ko...")

    ran_insmod = [False]

    def complete(dev):
        SenserPlatformBackend(dev).start()
        raw = dev.dev
        print("Connected to Senser device.")
        dev.setTerminalEnable(False)
        dev.setTerminalEnable(True)
        pump(raw, 1.5)
        try:
            dev.writeFile("/tmp/raw_uvc.ko", ko_bytes)
            print("Uploaded /tmp/raw_uvc.ko; running insmod...")
            raw.writeTerminal(b"rmmod raw_usb3 2>/dev/null; rmmod raw_uvc 2>/dev/null; insmod /tmp/raw_uvc.ko 2>&1; echo INSMOD_RC $?\n")
            out = pump(raw, 5.0, marker="INSMOD_RC")
            if out.strip():
                print("Shell:", out.strip())
            if not re.search(r"^INSMOD_RC 0\r?$", out, re.M):
                raise RuntimeError(f"insmod failed or timed out:\n{out}")
            ran_insmod[0] = True
        finally:
            try:
                dev.setTerminalEnable(False)
            except Exception:
                pass
        print("Waiting for VID_1209&PID_5A31 (RawUVC30)...")

    senserShellCommand(complete=complete)
    if not ran_insmod[0]:
        print("ERROR: Camera not in Mass Storage / Senser mode.")
        sys.exit(1)

    bench = Path(__file__).resolve().parent / "host_uvc_bench.py"
    rc = subprocess.call([sys.executable, str(bench), "5", "20"])
    sys.exit(rc)


if __name__ == "__main__":
    main()
