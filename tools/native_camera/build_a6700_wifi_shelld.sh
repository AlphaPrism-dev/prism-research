#!/usr/bin/env bash
# Builds the ILCE-6700 Wi-Fi diagnostic daemon (freestanding static AArch64) and runs the host policy test.
# Inputs: artifacts/toolchains/zig-0.13.0 (zig cc). Output: artifacts/a6700-wifi-shell/build/.
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
ROOT=$(cd "$HERE/../.." && pwd -P)
ZIG="$ROOT/artifacts/toolchains/zig-0.13.0/ziglang/zig"
[ -x "$ZIG" ] || { echo "missing $ZIG: unpack ziglang==0.13.0.post1 there (see scope)" >&2; exit 2; }
OUT="$ROOT/artifacts/a6700-wifi-shell/build"
mkdir -p "$OUT"
"$ZIG" cc -target aarch64-linux-none -nostdlib -static -ffreestanding -fno-stack-protector -Os \
  -Wall -Wextra -o "$OUT/a6700_wifi_shelld" "$HERE/a6700_wifi_shelld.c" "$HERE/a6700_wifi_shelld_policy.c"
cc -DWSHD_HOST_TEST -O1 -Wall -o "$OUT/wshd_policy_test" "$HERE/a6700_wifi_shelld_policy.c"
"$OUT/wshd_policy_test"
size=$(wc -c <"$OUT/a6700_wifi_shelld")
[ "$size" -le 65536 ] || { echo "daemon is $size bytes (> 64 KiB cap)" >&2; exit 3; }
file "$OUT/a6700_wifi_shelld"
shasum -a 256 "$OUT/a6700_wifi_shelld"
