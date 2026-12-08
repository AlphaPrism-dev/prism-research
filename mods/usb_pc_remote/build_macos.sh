#!/bin/bash
# Build ILCE-7C FW 2.03 (a7c_203) RAM-only USB PC Remote auto-switch helper on macOS (llvm@22).
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=${1:-artifacts/tests/usb_pc_remote_a7c_203}
mkdir -p "$OUT"
D=mods/usb_pc_remote

LLVM=/opt/homebrew/opt/llvm@22/bin
LLD=/opt/homebrew/opt/lld@22/bin
CC="$LLVM/clang"
LD="$LLD/ld.lld"
OBJCOPY="$LLVM/llvm-objcopy"

for tool in "$CC" "$LD" "$OBJCOPY"; do
    [ -x "$tool" ] || { echo "$tool not found (brew install llvm@22 lld@22)" >&2; exit 1; }
done

"$CC" --target=thumbv7-linux-gnueabi -mthumb -mcpu=cortex-a5 -nostdlib \
    -Wl,-Ttext=0 -Wl,--build-id=none -fuse-ld="$LD" "$D/usb_pc_remote_stub.S" -o "$OUT/usb_stub.elf"
"$OBJCOPY" -O binary "$OUT/usb_stub.elf" "$OUT/usb_stub.bin"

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
    "$CC" --target=armv7a-linux-gnueabi -std=gnu11 -O2 -Wall -Wextra -Werror -march=armv7-a -mfloat-abi=softfp \
        -nostdlib -fno-stack-protector \
        -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=0 -U_TIME_BITS -D_TIME_BITS=32 \
        -U_FILE_OFFSET_BITS -D_FILE_OFFSET_BITS=32 \
        -I"$OUT" -fuse-ld="$LD" \
        -Wl,-e,_start,-z,defs,-z,max-page-size=4096,--dynamic-linker=/lib/ld-linux.so.3,--build-id=none,--hash-style=both \
        tools/native_camera/probe_start.S "$D/usb_pc_remote_a7c_203.c" \
        "$COMPACT_LIBC" \
        -o "$OUT/usb_pc_remote_arm"
    "$LLVM/llvm-strip" -s "$OUT/usb_pc_remote_arm"
else
    echo "MLV2_COMPACT_LIBC not found; set MLV2_COMPACT_LIBC to libc-2.11.2.so for macOS cross-link" >&2
    exit 1
fi
ls -la "$OUT/usb_stub.bin" "$OUT/usb_pc_remote_arm"
