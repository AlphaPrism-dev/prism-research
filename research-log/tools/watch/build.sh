#!/bin/bash
# Build the reusable read-only TCG watch plugin against a QEMU build tree.
# Usage: build.sh [qemu build dir]   (default: loop/builds/L0147)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BUILD="${1:-/home/alex/Bionz-x-research-QEMU/loop/builds/L0147}"
INC="$BUILD/include/plugins"

if [ ! -f "$INC/qemu-plugin.h" ]; then
    echo "build.sh: missing $INC/qemu-plugin.h" >&2
    echo "usage: $0 [qemu build dir]  (the dir must contain include/plugins/qemu-plugin.h)" >&2
    exit 1
fi
if ! command -v pkg-config >/dev/null 2>&1; then
    echo "build.sh: pkg-config not found (needed for glib-2.0 cflags)" >&2
    exit 1
fi

# Same link model as loop/scratch/L0155/task.md: glib symbols are resolved
# from the QEMU executable at load time, so no -lglib is linked.
gcc -std=gnu11 -O2 -fPIC -shared \
    $(pkg-config --cflags glib-2.0) \
    -I "$INC" \
    "$HERE/watch.c" -o "$HERE/watch.so"

echo "built $HERE/watch.so"
