# ILCE-6400 S1 trace reader

This Rust program verifies a **completed** private QEMU capture. It never
starts an emulator or contacts a device. The [QMP driver](../../research/qemu_s1_capture.py)
is a separate tool. [E1300020](../../../docs/evidence/1300020-avcam-s1-half-press.md)
describes the ARM branches, measured outcomes and independent Unicorn
controls. Run the commands below from the research repository root.

## Inputs and setup

The reader needs stable Rust 1.88 or later, the locked dependencies and
one capture directory. It has no Python fallback. The capture driver uses
the existing Python WBI, plugin and QMP helpers on a POSIX host. Use a
private ignored work area, simple absolute paths without spaces, and a
filesystem supporting sparse files. Keep the capture directory intact.
It contains proprietary inputs, guest RAM and screenshots.

```sh
set -eu
umask 077
mkdir -p artifacts/analysis
work=$(mktemp -d "$PWD/artifacts/analysis/s1.XXXXXXXX")
crate=tools/native/ilce6400-s1
cargo build --release --locked --target-dir "$work/target" --manifest-path "$crate/Cargo.toml"
cargo test --locked --target-dir "$work/target" --manifest-path "$crate/Cargo.toml"
reader="$work/target/release/ilce6400-s1"
```

With a saved capture, run `"$reader" "$CAPTURE"`. The JSON report goes to
standard output on success. A changed input, missing trace site, incomplete
route or failed comparison returns a nonzero exit. The reader does not
search for a better-fitting subset or register new references.

### Collect new inputs

Set `UPDATER` to an independently unpacked ILCE-6400 v2.00
`firmware.tar_unpacked` directory. The owner-supplied updater can be
extracted with `python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`.
Use the project's Python environment. The FAT builder used dosfstools 4.2
and mtools 4.0.50 with a UTF-8 locale. The plugin build needs a C compiler,
pkg-config and GLib. Keep the QEMU build separate from the capture outputs.

Use a prepared plugin-enabled QEMU 11.1.3 arm-softmmu tree in
`A6400_QEMU_DIR`. The reference used upstream
`005c61c0ef6f6ae615283440b4bb7be51b2c6ddd` plus the Sony patch and
overlay in this revision. The overlay tree is
`65835897baaf27ed94adb1128432a8f8de601acd`. All 35 overlay files matched
the build tree. No emulator code is supplied by the reader. To stage a
new build, use a **new directory** with the existing setup script.
The headless configure flags below reproduce the build options.

```sh
export ALPHAPRISM_EMULATORS="$PWD"
export A6400_QEMU_DIR="$work/qemu"
bash emulators/qemu-a6400/setup-qemu.sh
(
    cd "$A6400_QEMU_DIR/build"
    ../configure --target-list=arm-softmmu --enable-plugins --disable-werror \
        --disable-docs --disable-sdl --disable-cocoa --python="$(command -v python3)"
    ninja qemu-system-arm qemu-io qemu-img
)
```

Use the same `ALPHAPRISM_EMULATORS` setting with a prepared build. The
driver verifies the project launcher, QMP helper and logging plugin
sources. It checks every packaged output, extracts the 3,772-byte logging
input directly from the WBI, checks the packaged preset and creates a new
sparse SD image for each boot. Do not supply an existing output directory.

```sh
export ALPHAPRISM_EMULATORS="$PWD"
D="$work/data"
LC_ALL=C.UTF-8 LANG=C.UTF-8 python -m tools.research.qemu_packaged_inputs "$UPDATER" "$D"
collect_s1() {
    name="$1"
    role="$2"
    shift 2
    TMPDIR=/tmp python -m tools.research.qemu_s1_capture \
        --tree "$A6400_QEMU_DIR" --data "$D" --updater "$UPDATER" \
        --out "$work/$name" --role "$role" "$@"
    "$reader" "$work/$name" > "$work/$name.json"
}
collect_s1 press1 press
collect_s1 idle1 idle
collect_s1 response1 press --response
collect_s1 responseidle idle --response
collect_s1 records2 press --records
collect_s1 recordsidle idle --records
collect_s1 compare1 press --compare
collect_s1 compareidle idle --compare
collect_s1 plain1 press --plain
collect_s1 plainidle1 idle --plain
```

For held-out repeats use new output names such as `press2`, `response2`,
`records3` and `compare2` with the same options. The driver accepts one
profile per process. Traces can differ between boots. Each new capture gets
its own identity. The reference [ledger](../../../docs/evidence/avcam/1300020-s1-runs.csv)
records the full input and report hashes for the runs in the evidence.

| Profile | Instruction sites / reads | Distinct observations |
| --- | ---: | --- |
| Default | 64 / 45 | S1 pins, message pointers, actions and completion dispatch |
| `--response` | 64 / 52 | EC tag, age, retained reply and HS slot 2 |
| `--records` | 64 / 58 | Both record groups, indexed copies and scalar operands |
| `--compare` | 64 / 51 | HS input, SVD operand copy and gated ZAF comparison |
| `--plain` | 0 / 0 | Paused checks only, no TCG plugin |

The default [probe list](probes.tsv) retains its first two IRQ sites and
all sites starting at `request` in every traced run. The other three lists
replace exactly 17 contact probes. Each register read is from the named
instruction, before it executes. A translated block's PC register may
differ from the instruction VA. Every dereference is checked against its
base register, offset and size. The reader checks the profile digest,
per-site hit counters, Thumb state, CPU range, byte cuts and final LF.
The observer cap is 190,000 events. The reader rejects logs near the cap.

## Route and limits

After a 41-second host wait, the QMP driver uses
`0 4 p1 6 w2 5 p4 4 w6 e5 p1 6 w5 e5 p7 w6 4`. A token ends in a host
wait in seconds. `p` presses the emulated key `s`, `w` releases it and
`e` toggles eye contact with one down/up pair. The extra waits are 0.42 s
after an S1 edge or eye-down and 1.10 s after eye-up. Idle keeps these
waits and the eye events while omitting both S1 edges. No S2, menu, guest
shell, network, debugger, attached camera or external storage is used.
The time limit for the driver is 540 host seconds per boot. The reader
needs the RAM reads, images, logging input, capture manifest, trace and
plugin if present, plus the private `qemu-run/av-cam.bin` and
`qemu-run/Backup.bin`. It never opens the disposable disk overlays.

The 17 checkpoints pause the guest, read selected RAM through QMP and
capture head 0. The first and last also compare the guest code after
the vector page against the updater. The reader verifies both executable
windows, every paused tuple and all screenshot hashes. It takes only
**complete** arm-to-arm intervals after the first cut for frame statistics.
It checks the partial ends against the expected common-site order and
reports the excluded event counts. Extra profile-specific conclusions
are restricted to complete intervals. CPU migration between contexts is
allowed. Queue identity and the EC stack offsets are checked separately.

The JSON capture format is `A6S1Q001`, the result is `A6S1R001`. In
`frames`, `rows` counts CS 0x102, 0x111 and 0x103 in that order. Each
`runs` entry contains the first stamp, decimal command and interval count.
`lag_errors` tests the same publication against MAIN at offsets 0, 1 and
2 on a common denominator. `latch.open_per_pulse` counts the zero-phase
opportunities in each consecutive group of 4/4/2 results. The
[public receipt test](../../../tests/test_avcam_s1.py) recomputes these
counts from the initial phase and the 0x111 width in the CSV. Only `--compare`
observes the actual downstream comparisons. `--plain` has no interval or
IRQ verdict. Counts, software fields and screen contents cannot establish
a physical refresh rate or exposure time.
