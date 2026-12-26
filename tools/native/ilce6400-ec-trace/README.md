# ILCE-6400 exposure trace verifier

This read-only Rust tool joins a packaged QEMU run to the original EC
workers. It checks ordered instruction observations, the first 16 bytes
of each 32-byte writer record, four scalar calls, six outputs and the following
frame's inputs. The [measurement record](../../../docs/evidence/6400002-qemu-ec-frame-order.md)
describes the scope and the remaining boundaries. The optional
[grid study](../../../docs/evidence/6400003-qemu-ec-grid-return.md)
follows the previous job's coefficient through the original log lookup.

## Paired startup samples

The Python acquisition driver also accepts `--trace-startup` as a
separate mode. Use the same verified inputs as below, a fresh output
directory, and about 1.5 GiB of free space plus any space required to
build the packaged inputs. Keep the directory private.

```sh
python -m tools.research.qemu_ec_capture "$UPDATER" "$NEW_DIRECTORY" \
  --qemu-dir "$A6400_QEMU_DIR" --data-dir "$DATA" --trace-startup
```

The [startup profile](startup.tsv) uses one v7 observer. Each of frames
90 through 115 triggers two pauses. The first follows the EC release
callback. The second follows MAIN phase 3. Check each trace cutoff in
the receipt for the actual last event. The request to pause and the
virtual CPU stop are separate events. The driver requires the requested
frame number at each stop and waits until at least frame 117 to delimit
the final comparison. It has a 260 s observation limit inside the normal
540 s session limit. It does not insert a card or issue a button press.
The `A6ECU001` receipt is for paired firmware replays. The Rust
verifier here accepts the two seven-pause Movie profiles only.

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

## Observing the grid coefficient

The original 64-site profile fills one instance of the v7 observer.
`--trace-grid` collects it unchanged alongside a second, independently
built instance with [11 sites and 26 reads](grid.tsv). Use the same
inputs and setup as above. With a fresh output directory, run

```sh
python -m tools.research.qemu_ec_capture "$FW" "$out/grid" --qemu-dir "$Q" --data-dir "$out/data" --trace-grid
tools/native/ilce6400-ec-trace/target/release/ilce6400-ec-trace --grid "$out/grid"
```

This pair uses capture `A6ECF005` and report `A6ECR006`.
[grid.json](grid.json) binds the original input manifest and the new
probe list. Keep both plugins, both logs and all seven RAM sets private.
Each log has its own 220,000-event limit, digest and paused byte cuts.
The reader joins the two streams at VD_Pre, the tag comparison, the
plane and the grid exit. It compares all registers, the CPU and shared
RAM bytes. It never uses the sampled PC as the instruction address.

`timing.grid` reports the three runtime coefficient sources, control
changes, conditional writes, per-cut writer frames and any alternate
loop. The writer follows the grid in each observed job. A loop must
match the previous frame's publication, every call argument, the image
table and both output prefixes. `observed_loops` and `observed_cells`
include a fully observed loop in an unclosed last interval when
`loop_in_open_tail` is true. The main interval totals always exclude it.

The supplemental profile covers the two measured control sequences.
One retains the post-Movie resource at both late cuts. The other
reacquires the preview resource with handle 4 and has one 48 × 26 loop
during the transition. A new sequence, a cut inside a grid or a writer,
or a pause with newer timing words than the latest selection needs
separate evidence. A failed v4 run cannot be upgraded by adding a log
from another run. Its original 2,001 prefix check still applies.

## Interpreting a result

A successful v4 run prints one `A6ECR005` JSON object. The control reports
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
