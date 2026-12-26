"""Upload raw_usb3 kernel module to RAM (/tmp_bt) on live ZV-E10, switch gadget, and run host bench or composite stage."""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "pmca").is_dir())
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
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--composite", action="store_true",
                        help="Deploy raw_usb3_composite.ko to /tmp_bt, create /tmp_bt/raw_usb3 node, and keep Sony MSC/PC Remote active")
    mode.add_argument("--capture-only", action="store_true",
                      help="Deploy raw_usb3_capture.ko for RAW USB Only without benchmark buffers")
    args = parser.parse_args()

    composite = args.composite or args.capture_only
    if args.capture_only:
        ko_name = "raw_usb3_capture.ko"
    elif composite:
        ko_name = "raw_usb3_composite.ko"
    else:
        ko_name = "raw_usb3.ko"
    ko_path = Path(__file__).resolve().parent / ko_name
    ko_bytes = ko_path.read_bytes()
    remote_ko = "/tmp_bt/raw_usb3.ko"
    print(f"Uploading {ko_path.name} ({len(ko_bytes)} bytes) to {remote_ko}...")
    completed = [False]

    def complete(dev):
        completed[0] = True
        SenserPlatformBackend(dev).start()
        raw = dev.dev
        print("Connected to Senser device.")
        dev.setTerminalEnable(False)
        dev.setTerminalEnable(True)
        pump(raw, 1.5)
        try:
            dev.writeFile(remote_ko, ko_bytes)
            print(f"Uploaded {remote_ko}; running insmod...")
            cmd = (
                f"rmmod raw_usb3 2>/dev/null; rmmod raw_uvc 2>/dev/null; "
                f"insmod {remote_ko} 2>&1; rc=$?; "
                f"if [ $rc -eq 0 ] && [ -r /sys/class/misc/raw_usb3/dev ]; then "
                f"  IFS=: read MAJ MIN < /sys/class/misc/raw_usb3/dev; "
                f"  /bin/busybox rm -f /tmp_bt/raw_usb3; "
                f"  /bin/busybox mknod /tmp_bt/raw_usb3 c $MAJ $MIN; "
                f"  /bin/busybox ls -l /tmp_bt/raw_usb3; "
                f"fi; "
            )
            cmd += "echo INSMOD_RC $rc\n"
            raw.writeTerminal(cmd.encode("ascii"))
            out = pump(raw, 5.0, marker="INSMOD_RC")
            if out.strip():
                print("Shell:", out.strip())
            if not re.search(r"^INSMOD_RC 0\r?$", out, re.M):
                raise RuntimeError(f"insmod failed or timed out:\n{out}")
        finally:
            try:
                dev.setTerminalEnable(False)
            except Exception:
                pass
        if not composite:
            print("Waiting for VID_1209&PID_5A30...")

    senserShellCommand(complete=complete)
    if not completed[0]:
        raise SystemExit("No Senser-capable Sony camera found in Mass Storage mode.")

    if composite:
        print("Composite RAW USB3 backend loaded in /tmp_bt. Next stage mlv2 (/tmp_bt) and switch USB Connection to PC Remote.")
        return

    bench = Path(__file__).resolve().parent / "host_winusb_bench.py"
    rc = subprocess.call([sys.executable, str(bench), "3", "20"])
    sys.exit(rc)


if __name__ == "__main__":
    main()
