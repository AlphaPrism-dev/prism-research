#!/bin/bash
# Build ILCE-7C FW 2.03 (a7c_203) RAM-only USB PC Remote auto-switch helper (A1 + A2).
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=${1:-artifacts/tests/usb_pc_remote_a7c_203}
mkdir -p "$OUT"
D=mods/usb_pc_remote

arm-linux-gnueabi-gcc -mthumb -mcpu=cortex-a5 -nostdlib -nostartfiles \
    -Wl,-Ttext=0 -Wl,--build-id=none "$D/usb_pc_remote_stub.S" -o "$OUT/usb_stub.elf"
arm-linux-gnueabi-objcopy -O binary "$OUT/usb_stub.elf" "$OUT/usb_stub.bin"

python3 - "$OUT/usb_stub.bin" "$OUT/usb_pc_remote_stub.h" << 'PY'
import sys, pathlib
raw = pathlib.Path(sys.argv[1]).read_bytes()
lines = [f"static const unsigned char usb_stub_bytes[{len(raw)}] = {{"]
for i in range(0, len(raw), 12):
    lines.append("    " + ", ".join(f"0x{b:02x}" for b in raw[i:i+12]) + ",")
lines.append("};")
pathlib.Path(sys.argv[2]).write_text("\n".join(lines) + "\n", encoding="utf-8")
PY

COMPACT_LIBC="${MLV2_COMPACT_LIBC:-}"
if [[ -z "$COMPACT_LIBC" ]]; then
    for cand in \
        "firmware/extracted_a7c_203/firmware.tar_unpacked/0700_part_image/dev/nflasha7_unpacked/lib/libc-2.11.2.so" \
        "artifacts/native/usb-debugger-e0401/libc.so.6"; do
        if [[ -f "$cand" ]]; then
            COMPACT_LIBC="$cand"
            break
        fi
    done
fi

if [[ -n "$COMPACT_LIBC" && -f "$COMPACT_LIBC" ]]; then
    arm-linux-gnueabi-gcc -std=gnu11 -O2 -Wall -Wextra -Werror -march=armv7-a -mfloat-abi=softfp \
        -nostdlib -fno-stack-protector \
        -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=0 -U_TIME_BITS -D_TIME_BITS=32 \
        -U_FILE_OFFSET_BITS -D_FILE_OFFSET_BITS=32 \
        -I"$OUT" \
        -Wl,-e,_start,-z,defs,-z,max-page-size=4096,--dynamic-linker=/lib/ld-linux.so.3,--build-id=none,--hash-style=both \
        tools/native_camera/probe_start.S "$D/usb_pc_remote_a7c_203.c" \
        "$COMPACT_LIBC" -lgcc \
        -o "$OUT/usb_pc_remote_arm"
    arm-linux-gnueabi-strip -s "$OUT/usb_pc_remote_arm"
else
    arm-linux-gnueabi-gcc -static -O2 -Wall -Wextra -Werror -march=armv7-a -mfloat-abi=softfp \
        -I"$OUT" "$D/usb_pc_remote_a7c_203.c" -o "$OUT/usb_pc_remote_arm"
    arm-linux-gnueabi-strip -s "$OUT/usb_pc_remote_arm"
fi
ls -la "$OUT/usb_stub.bin" "$OUT/usb_pc_remote_arm"
