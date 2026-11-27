#!/usr/bin/env bash
# A-0029: every trace arm's build sha256 (full or prefix, >= 6 hex) must still exist under loop/builds.
# Usage: bash loop/tools/check_trace_build.sh <sha>...   exit 1 if any sha matches no retained qemu-system-arm.
[ $# -ge 1 ] || { echo "usage: $0 <sha256 or prefix>..." >&2; exit 2; }
root=$(cd "$(dirname "$0")/../.." && pwd)
sums=$(find "$root/loop/builds" -maxdepth 3 -type f -name qemu-system-arm -exec sha256sum {} +)
rc=0
for s in "$@"; do
    [[ $s =~ ^[0-9a-f]{6,64}$ ]] || { echo "$s: not a sha256 prefix" >&2; rc=2; continue; }
    hit=$(grep "^$s" <<<"$sums" | awk '{print $2}')
    if [ -n "$hit" ]; then echo "$s: ${hit//$'\n'/ }"; else echo "$s: NOT RETAINED"; [ $rc -eq 0 ] && rc=1; fi
done
exit $rc
