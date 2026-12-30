# ZV-E10 Bayer file and DNG check

Compare a saved Bayer clip against its numbered DNG frames, or verify a single
extracted UHD plane against its source. The program opens existing regular files
for reading only. It has no capture or export path. [E2000006](../../../docs/evidence/2000006-zve10-bayer-files-and-cinemadng.md)
pins the file layout, arithmetic, controls and limits.
The [before-and-after comparison](../../../docs/evidence/2000009-zve10-cinemadng-export-comparison.md)
confirms both corrected declarations on two complete 12-bit code
cycles. Keep the saved clip and sidecar for the source-length check.

## Inputs and setup

Run from the repository root with stable Rust 1.88 or later. The default tests
use only Rust and synthetic files. The independent libtiff check in
[E2000006](../../../docs/evidence/2000006-zve10-bayer-files-and-cinemadng.md#reproduction-and-limits)
is opt-in.

```sh
cargo build --release --locked --offline --manifest-path tools/native/zve10-dng-check/Cargo.toml
cargo test --locked --offline --manifest-path tools/native/zve10-dng-check/Cargo.toml
```

The optional `exporters` test uses only the two reviewed host scripts
and generated UHD data. Set `ZVE10_DNG_OLD`, `ZVE10_DNG_NEW` and
`ZVE10_DNG_PYTHON` to absolute paths as shown in
[E2000009](../../../docs/evidence/2000009-zve10-cinemadng-export-comparison.md#inputs-and-setup).
It checks the input blob IDs before running the standalone exporters.
Git, NumPy and the libtiff command-line tools are needed for this
test only. Run it from the repository root.

```sh
cargo test --release --locked --offline --manifest-path tools/native/zve10-dng-check/Cargo.toml \
    --test exporters -- --ignored --nocapture
```

For an optional local comparison, use complete, closed files you have permission
to inspect. Replace the arguments below with their local paths. On Windows the
executable has the `.exe` suffix.

```sh
tools/native/zve10-dng-check/target/release/zve10-dng-check raw CLIP
tools/native/zve10-dng-check/target/release/zve10-dng-check compare CLIP
tools/native/zve10-dng-check/target/release/zve10-dng-check compare CLIP DNG_DIR
tools/native/zve10-dng-check/target/release/zve10-dng-check still ENVELOPE UHD_RAW
```

- `raw` reads `CLIP/meta.json` and `CLIP/frames.raw`. It checks the exact frame
  count and scans every little-endian word for bits outside the declared field.
- `compare` adds `CLIP/dng` or the explicit `DNG_DIR`. It requires one
  `frame_000000.dng`, `frame_000001.dng`, ... per saved frame and rejects
  extra DNGs. It checks the specific 27-entry, 480-byte header layout, the
  single uncompressed strip through EOF and every reconstructed source word.
  All frames must use the same bit depth and rate declarations. Color matrix
  and neutral values are checked for shape and nonzero denominators only.
- `still` compares a 6080 × 2162 word array with a 3840 × 2160
  `uhd_rggb.raw` extraction. Only the selected words must carry codes in
  bits 13–2. No display interpolation is applied.

The sidecar reader accepts the recorder's ten plain keys in any order, JSON
whitespace and the literal values shown here. Width and height must be positive
even integers up to 3840 and 2160. `frames` must be positive. `dropped` is a
nonnegative reported counter. The alternate declaration uses `shift` 0,
`black_level` 128 and `fps` 30.0 (or 30). Files over 4096 bytes, escapes,
duplicate keys, unknown fields and other number spellings are outside this
deliberately narrow input profile.

```json
{
  "width": 3840, "height": 2160, "fps": 23.976023976023978,
  "bayer": "RGGB", "bit_depth": 12, "container_bits": 16,
  "shift": 2, "black_level": 512, "frames": 1, "dropped": 0
}
```

Exit 0 means the selected file checks passed. Exit 1 indicates an input, layout,
metadata or sample error. Exit 2 indicates incorrect usage. Rows, columns and
frame indices start at zero. In `compare`, the short model count and unsigned
frame rate declaration still allow the sample comparison to run. Either makes
the final result fail. An otherwise matching 23976/1000 nominal rate is
reported as rounded. The program does not infer frame timing, color calibration,
sensor precision or general CinemaDNG compliance.
