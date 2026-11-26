#!/usr/bin/env bash
# Run every qemu-a6400 test file the way it says it must be run.
#
# usage: run_qemu_tests.sh <tree> <build dir>
#
# <tree>      checkout or worktree that holds qemu-a6400/tests/
# <build dir> build tree whose build/qemu-system-arm is the model under test
#
# Unittest files run as `python3 -m unittest <file> -q` from <tree>.
# Standalone qtest files run as `python3 <file>` from <tree> with
# A6400_QEMU_DIR=<build dir> and every <LEAD>_OUT variable pointed at a
# throwaway directory under loop/scratch/qemu-tests/, so nothing is written
# under the checkout's artifacts/ or loop/scratch/<LEAD>/.
#
# One log per file goes to loop/scratch/qemu-tests/logs/<file>.log.
# Prints PASS / FAIL / SKIP plus a one-line reason per file.
# Exits non-zero if any file fails.

set -u

if [ "$#" -ne 2 ]; then
    echo "usage: $0 <tree> <build dir>" >&2
    exit 2
fi

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/../.." && pwd)

TREE=$1
BUILD=$2
if [ ! -d "$TREE" ]; then
    echo "FAIL: tree not a directory: $TREE" >&2
    exit 2
fi
if [ ! -d "$BUILD" ]; then
    echo "FAIL: build dir not a directory: $BUILD" >&2
    exit 2
fi
TREE=$(cd -- "$TREE" && pwd)
BUILD=$(cd -- "$BUILD" && pwd)

TESTS="$TREE/qemu-a6400/tests"
if [ ! -d "$TESTS" ]; then
    echo "FAIL: no test directory: $TESTS" >&2
    exit 2
fi

LOG_ROOT="${LOOP_TEST_LOGROOT:-$REPO_ROOT/loop/scratch/qemu-tests}"
LOG_DIR="$LOG_ROOT/logs"
TMP_DIR="$LOG_ROOT/tmp"
mkdir -p "$LOG_DIR" "$TMP_DIR" || exit 2

QEMU_BIN="$BUILD/build/qemu-system-arm"
TIMEOUT="${QEMU_TEST_TIMEOUT:-180}"

printf 'tree=%s\n' "$TREE"
printf 'build=%s\n' "$BUILD"
printf 'qemu=%s\n' "$QEMU_BIN"
printf 'logs=%s\n' "$LOG_DIR"
[ -x "$QEMU_BIN" ] || printf 'warning: qemu-system-arm is missing or not executable; qtest files will FAIL\n'
printf '\n'

failures=0
passes=0
skips=0

first_reason() {
    local log=$1 line
    line=$(grep -m1 -E '^(FAIL|ERROR): |^FAILED \(|^FAIL qtest:|^ERROR: |^KeyError:|^FileNotFoundError:|^AssertionError:|^RuntimeError:' "$log" 2>/dev/null || true)
    if [ -z "$line" ]; then
        line=$(grep -m1 -E 'FAIL|Error|error|Traceback|No such file|not found' "$log" 2>/dev/null || true)
    fi
    if [ -z "$line" ]; then
        line=$(tail -n 1 "$log" 2>/dev/null || true)
    fi
    printf '%s' "${line:0:180}"
}

# Run "$@" in "$TREE" as the leader of its own process group, capped at
# $TIMEOUT seconds, so a timed-out test cannot leave a QEMU child behind.
# Returns the test status (124 on timeout).
run_capped() {
    local log=$1 pid rc timed_out=0 start
    shift

    set -m
    ( cd "$TREE" && exec env "${ENV_ARGS[@]}" "$@" ) >"$log" 2>&1 &
    pid=$!
    set +m

    start=$SECONDS
    while kill -0 "$pid" 2>/dev/null; do
        if [ $((SECONDS - start)) -ge "$TIMEOUT" ]; then
            timed_out=1
            kill -TERM -- "-$pid" 2>/dev/null || true
            sleep 2
            kill -KILL -- "-$pid" 2>/dev/null || true
            break
        fi
        sleep 0.2
    done

    wait "$pid" 2>/dev/null
    rc=$?

    # The test normally reaps its QEMU child. If anything in the group
    # survives, kill it before moving on.
    if kill -0 -- "-$pid" 2>/dev/null; then
        kill -TERM -- "-$pid" 2>/dev/null || true
        sleep 1
        kill -KILL -- "-$pid" 2>/dev/null || true
        if [ "$timed_out" -eq 0 ]; then
            LEFT_OVER=1
        fi
    fi

    if [ "$timed_out" -eq 1 ]; then
        return 124
    fi
    return "$rc"
}

while IFS= read -r test_file; do
    base=$(basename "$test_file")
    name=${base%.py}
    log="$LOG_DIR/$name.log"
    out_dir="$LOG_DIR/$name.d"
    rm -rf "$out_dir"
    mkdir -p "$out_dir"

    ENV_ARGS=(A6400_QEMU_DIR="$BUILD" TMPDIR="$TMP_DIR" PYTHONDONTWRITEBYTECODE=1)
    # Point every declared per-test output variable at the throwaway dir.
    while IFS= read -r var; do
        [ -n "$var" ] && ENV_ARGS+=("$var=$out_dir")
    done < <(grep -oE '\b[A-Z][A-Z0-9_]*_OUT\b' "$test_file" | sort -u)

    if grep -qE '(^|[[:space:]])import unittest|unittest\.TestCase' "$test_file"; then
        CMD=(python3 -m unittest "qemu-a6400/tests/$base" -q)
        kind=unittest
    else
        CMD=(python3 "qemu-a6400/tests/$base")
        kind=qtest
    fi

    LEFT_OVER=0
    run_capped "$log" "${CMD[@]}"
    rc=$?

    status=PASS
    reason=""
    if [ "$rc" -eq 124 ]; then
        status=FAIL
        reason="timeout after ${TIMEOUT}s"
    elif [ "$rc" -ne 0 ]; then
        status=FAIL
        reason=$(first_reason "$log")
        [ -z "$reason" ] && reason="exit $rc"
    elif [ "$LEFT_OVER" -eq 1 ]; then
        status=FAIL
        reason="left a process running after exit"
    else
        ran=$(sed -n 's/^Ran \([0-9][0-9]*\) tests\?.*/\1/p' "$log" | tail -n 1)
        skipped=$(sed -n 's/.*skipped=\([0-9][0-9]*\).*/\1/p' "$log" | tail -n 1)
        if [ -n "$ran" ] && [ -n "$skipped" ] && [ "$skipped" -eq "$ran" ]; then
            status=SKIP
            reason="all $ran unittest cases skipped"
        elif [ -n "$skipped" ] && [ "$skipped" -gt 0 ]; then
            reason="$skipped unittest case(s) skipped"
        fi
    fi

    case "$status" in
        PASS) passes=$((passes + 1)) ;;
        SKIP) skips=$((skips + 1)) ;;
        FAIL) failures=$((failures + 1)) ;;
    esac

    printf '%-44s %-4s %s\n' "$base" "$status" "$reason"
done < <(find "$TESTS" -maxdepth 1 -type f -name 'test_*.py' | LC_ALL=C sort)

printf '\nsummary: %d passed, %d failed, %d skipped\n' "$passes" "$failures" "$skips"
[ "$failures" -eq 0 ]
