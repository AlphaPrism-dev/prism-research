# ILCE-6400 exposure trace verifier

This read-only Rust tool joins a packaged QEMU run to the original EC
workers. It checks ordered instruction observations, the first 16 bytes
of each 32-byte writer record, four scalar calls, six outputs and the following
frame's inputs. The [measurement record](../../../docs/evidence/6400002-qemu-ec-frame-order.md)
describes the scope and the remaining boundaries.

## Inputs and setup

Run from the research repository root with stable Rust 1.88 or later.
The tests construct their events locally. They need no firmware or QEMU.
After the initial dependency fetch the crate builds offline.

```sh
m=tools/native/ilce6400-ec-trace/Cargo.toml
cargo fetch --locked --manifest-path "$m"
cargo test --locked --offline --manifest-path "$m"
cargo build --release --locked --offline --manifest-path "$m"
```

For existing private captures made by the [QMP driver](../../research/qemu_ec_capture.py),
pass the directory containing `capture.json`. On Windows use the executable
with the `.exe` suffix. The verifier never executes a captured file.

```sh
tools/native/ilce6400-ec-trace/target/release/ilce6400-ec-trace "$CAPTURE"
```

The `A6ECF004` directory holds seven sets of paused RAM samples, the
launcher copy of `qemu-run/av-cam.bin`, and, for traced runs only, the
observer binary and `tcg.jsonl`. Keep the whole directory private. Check
[inputs.json](inputs.json) and the [probe list](probes.tsv) before
changing either profile. Hashes check file identity and consistency.
A receipt alone cannot establish the origin of its own observations.

## Repeating the collection

Use a macOS or Linux shell, including WSL2. Follow the
[QEMU setup](../../../docs/TCG_TRACE_WORKFLOW.md) with the matching
`sony-a6400` QEMU 11.1.3 build and its source tree, the repository
Python environment, dosfstools, mtools, a C compiler and GLib development
headers visible through `pkg-config`. Use an existing extraction of the
2019 ILCE-6400 2.00 updater including the unpacked `nflasha3` tree. The
repository's optional extraction command requires a separate Git-ignored
`fwtool.py/fwtool.py` installation. The local checkout for this study
was [ma1co/fwtool.py at cdba742](https://github.com/ma1co/fwtool.py/tree/cdba742b73eed5981480c326aeb30033aabf0223).

The pinned launcher reads `tools/toolchain.json` and runs
`tools.research.qemu_media` from its own repository root. The following
commands select the in-tree launcher and observer in this revision, even
when the normal project resolver would prefer a sibling checkout. The
QEMU build in `Q` is separate from those source files. Only new output
directories are accepted. Use simple absolute paths with letters, digits,
slashes, dots, hyphens, plus signs and underscores.

```sh
# Set FW to firmware.tar_unpacked and Q to the QEMU source directory with build/.
export ALPHAPRISM_EMULATORS="$PWD"
out=$(mktemp -d)
python -m tools.research.qemu_packaged_inputs "$FW" "$out/data"
python -m tools.research.qemu_ec_capture "$FW" "$out/control" --qemu-dir "$Q" --data-dir "$out/data"
python -m tools.research.qemu_ec_capture "$FW" "$out/observed" --qemu-dir "$Q" --data-dir "$out/data" --trace
for run in control observed; do
  tools/native/ilce6400-ec-trace/target/release/ilce6400-ec-trace "$out/$run" > "$out/$run.json" || exit 1
done
```

Omit `--data-dir` to build a new verified input set inside the output
directory. Each invocation uses a fresh guest, its own sparse 4 GiB
virtual card and a disposable eMMC overlay. It extracts the logging
configuration from the pinned packaged WBI. The control has no TCG
plugin. With `--trace`, the driver compiles the repository's existing
v7 observer using the 64 sites and 43 RAM reads in the profile. Both
runs use the same QMP input sequence, a disconnected network, modeled
bars, no lens and no debugger. They do not access a physical device.

## Interpreting a result

A successful run prints one `A6ECR005` JSON object. The control reports
only the seven RAM observations with `timing` set to null. A trace also
reports each checkpoint's last event, the number of complete intervals,
the adjacent comparisons, the first four exceptions to a field-only
selector and up to 32 changes in the six EC outputs. Each adjustment
gives the frame number, firmware line argument, old value and new value.
The elapsed guest tick count, initial state and event counts may vary.

The reader checks the launch metadata, chronological samples and resource
transition. It accepts both observed orders of the send return and job
entry, including preemption on the same core. It requires a following
frame-handler entry to close an interval. A partial final interval is
listed separately. Wrong inputs, incomplete lines, inconsistent counts,
unobserved branches or a log reaching 220,000 events fail the check. A
failure leaves the original files intact. Inspect the reported event
or interval before extending the profile. No physical frame rate,
recorded movie, completed stop or sensor response is established.
