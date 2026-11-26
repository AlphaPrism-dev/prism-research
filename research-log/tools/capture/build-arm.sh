#!/bin/sh
# Build the static ARMv7 reader with the cross compiler unpacked in loop/tools/arm-root (no root needed).
set -e
H="$(cd "$(dirname "$0")" && pwd)"; A="$H/../arm-root"
export LD_LIBRARY_PATH="$A/usr/lib/x86_64-linux-gnu"
mkdir -p "$H/build-arm"
"$A/usr/bin/arm-linux-gnueabihf-gcc" --sysroot="$A" -isystem "$A/usr/arm-linux-gnueabihf/include" \
  -B"$A/usr/arm-linux-gnueabihf/lib/" -L"$A/usr/arm-linux-gnueabihf/lib" \
  -std=c99 -D_GNU_SOURCE -Wall -Wextra -Werror -O2 -static -march=armv7-a -mfpu=vfpv3-d16 -mfloat-abi=hard \
  -o "$H/build-arm/ro_words" "$H/ro_words.c"
sha256sum "$H/build-arm/ro_words"
