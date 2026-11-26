#!/bin/bash
# One boot with the reusable watch plugin, modelled on
# loop/scratch/L0164/run_one.sh.
#
# Usage: run.sh <name> <pal|ntsc> "<plugin args>" [qemu build dir]
#   <name>          output dir: loop/scratch/watch-tool/<name>/
#   <pal|ntsc>      TV_SYSTEM=pal for pal, unset for ntsc
#   "<plugin args>" space- or comma-separated watch.c arguments, e.g.
#                   "pc=0x63bfdf48 w=0x64428154:0x290"
#   [qemu build dir] A6400_QEMU_DIR (default loop/builds/L0147)
#
# Environment: TIMEOUT (wall seconds, default 300; 0 = none),
#              WATCH_QEMU_SRC (source tree holding run.sh).
# The plugin must have been built first with loop/tools/watch/build.sh.
# Prints the Backup.bin SHA-256 (PAL 8f22e5e7... / NTSC 13345a90...) and
# deletes the disposable qcow2.
set -u -o pipefail

R=/home/alex/Bionz-x-research-QEMU
NAME="${1:?usage: run.sh <name> <pal|ntsc> \"<plugin args>\" [qemu build dir]}"
TV="${2:?usage: run.sh <name> <pal|ntsc> \"<plugin args>\" [qemu build dir]}"
PARGS="${3:-}"
BUILD="${4:-$R/loop/builds/L0147}"
SO="$R/loop/tools/watch/watch.so"
O="$R/loop/scratch/watch-tool/$NAME"
TIMEOUT="${TIMEOUT:-300}"

# TV_SYSTEM=pal needs a source tree whose run.sh can rewrite the Backup
# region.  The main checkout predates that (L0143); prefer an explicit
# WATCH_QEMU_SRC, else the main tree when it supports the requested TV, else
# the L0164/L0165 worktree that the reference PAL runs used.
SRC="${WATCH_QEMU_SRC:-}"
if [ -z "$SRC" ]; then
    SRC="$R/qemu-a6400"
    if [ "$TV" = pal ] && ! grep -q 'TV_SYSTEM' "$SRC/run.sh" 2>/dev/null; then
        for cand in "$R/.claude/worktrees/L0165/qemu-a6400" \
                    "$R/.claude/worktrees/L0164/qemu-a6400"; do
            if [ -f "$cand/run.sh" ] && grep -q 'TV_SYSTEM' "$cand/run.sh"; then
                SRC="$cand"
                break
            fi
        done
    fi
fi

if [ ! -f "$SO" ]; then
    echo "run.sh: $SO not built (run loop/tools/watch/build.sh $BUILD)" >&2
    exit 1
fi
if [ ! -f "$SRC/run.sh" ]; then
    echo "run.sh: no run.sh under WATCH_QEMU_SRC=$SRC" >&2
    exit 1
fi
if [ "$TV" = pal ] && ! grep -q 'TV_SYSTEM' "$SRC/run.sh"; then
    echo "run.sh: $SRC/run.sh cannot apply TV_SYSTEM=pal (it would boot NTSC);" >&2
    echo "set WATCH_QEMU_SRC to a tree with the L0143 TV_SYSTEM change" >&2
    exit 1
fi

# QEMU splits -plugin arguments on commas; accept spaces for convenience.
ARGS="${PARGS//[[:space:]]/,}"
PLUGIN="-plugin $SO"
if [ -n "$ARGS" ]; then
    PLUGIN="$PLUGIN,$ARGS"
fi

TVENV=()
if [ "$TV" = pal ]; then
    TVENV=(TV_SYSTEM=pal)
elif [ "$TV" != ntsc ]; then
    echo "run.sh: TV must be pal or ntsc, got '$TV'" >&2
    exit 1
fi

mkdir -p "$O"
cd "$SRC"
rc=0
env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="$R/loop/home" \
    A6400_QEMU_DIR="$BUILD" A6400_QEMU_DATA_DIR="$R/artifacts/qemu-a6400/inputs-a" \
    ULOGIO= SUBMICRO_PAGE="$R/artifacts/qemu-a6400/e0526/camera-page-0x03443000.bin" \
    TIMEOUT="$TIMEOUT" \
    QEMU_EXTRA="-icount shift=0,sleep=on $PLUGIN" RUN_DIR="$O/qemu" \
    SERIAL="file:$O/serial.log" EVSEL_LATE_US=500 CAMPIG_ENABLE_READBACK=1 \
    SGC1_EVENT_A=1 GATE_FORCE_PROBE=1 LIVEVIEW_SOURCE=bars ENTRY_FORCE_PROBE=1 \
    WORK_DMA=1 IDT_CAM="$R/loop/scratch/idt-sidecar/idt_cam.bin" \
    CAMPIG_TRACE=1 "${TVENV[@]}" bash run.sh > "$O/run.log" 2>&1 || rc=$?

if [ -f "$O/qemu/Backup.bin" ]; then
    sha="$(sha256sum "$O/qemu/Backup.bin" | cut -d' ' -f1)"
    case "$TV" in
    pal)  want=8f22e5e704a8cf1b7db0a3ccacc8e69f7e0a58b1450b13f9a299776a3b30a22f ;;
    ntsc) want=13345a908433d7130adb382ee01a951ac8e691d091defd666d4d8a8af081232d ;;
    esac
    if [ "$sha" = "$want" ]; then verdict=OK; else verdict=MISMATCH; fi
    echo "Backup.sha256=$sha ($verdict, $TV expected $want)"
else
    echo "Backup.sha256=<missing: $O/qemu/Backup.bin not produced>"
fi
if [ "$rc" -ne 0 ]; then
    echo "qemu rc=$rc (124 = TIMEOUT=${TIMEOUT}s reached)"
fi
rm -f "$O"/qemu/*.qcow2
echo "run.log=$O/run.log"
exit "$rc"
