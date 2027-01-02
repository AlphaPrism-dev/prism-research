# shellcheck shell=bash
# Keeps the working directories of this checkout on its own volume (macOS only; a no-op elsewhere).
# Source it; do not run it:  source scripts/env.sh
#
# - TMPDIR=<repo>/tmp is deliberately SHORT: macOS limits unix-socket paths to 104 bytes and QEMU
#   `unix:` sockets live under temp directories. `/tmp*` is git-ignored and excluded by .stignore.
# - PIP_CACHE_DIR=<repo>/artifacts/.cache/pip keeps the pip cache off the home disk.
# - artifacts/a6700-store/cosim makes a6700_pair_root() use the store instead of the Syncthing-synced
#   artifacts/a6700-boot/snapshots/cosim for the multi-GB pair rungs.
# CARGO_TARGET_DIR is not set: the crates build into tools/native/*/target.

if [ "$(uname -s)" = Darwin ]; then
    _prism_root="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd -P)"
    mkdir -p "$_prism_root/tmp" "$_prism_root/artifacts/.cache/pip" \
        "$_prism_root/artifacts/.host-state/macos/tmp" "$_prism_root/artifacts/a6700-store/cosim"
    export TMPDIR="$_prism_root/tmp"
    export PIP_CACHE_DIR="$_prism_root/artifacts/.cache/pip"
    unset _prism_root
fi
