# E2000009 — Compare the two ZV-E10 CinemaDNG exporters on a complete sample cycle

2026-12-27. Host-only test with constructed Bayer words. No camera,
driver or recorder was used.

**Both header corrections in [PR #1651](https://github.com/AlphaPrism-dev/prism-research/pull/1651)
are present in the tested files.** The movie declaration changed
exactly four bytes per frame, as predicted by
[E2000006](2000006-zve10-bayer-files-and-cinemadng.md). The alternate
30 fps declaration changed two. Every before-and-after strip was
identical. The earlier assessment applies to its original revision.

## Inputs and setup

The tested code was the standalone host `export_dng.py` from two
reviewed revisions. The capture program was never imported.
[The correction](https://github.com/AlphaPrism-dev/prism-research/commit/434d7642bff09a5456cb848278090dcdab858bf3)
and the [inspected later head](https://github.com/AlphaPrism-dev/prism-research/blob/e61f9f31971152dae30b66b425be6fe97fa177f9/research/zve10/research/device/zve10_ram_boot/export_dng.py#L31-L35)
contain the same exporter blob. The file writer and extraction
helpers named in E2000006 retained their earlier blob identities.

| File-only input | Bytes | Git blob | SHA-256 |
| --- | ---: | --- | --- |
| [Original](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/export_dng.py) | 6,908 | `480ff3767be280c1c1beebeeadb3d62eace38ba1` | `a5416a4815ccba83917da3f1c5eee8089e10c28c4617272e06a2990964cc961e` |
| [Corrected](https://github.com/AlphaPrism-dev/prism-research/blob/434d7642bff09a5456cb848278090dcdab858bf3/research/zve10/research/device/zve10_ram_boot/export_dng.py) | 7,063 | `00b7dd4cbb28c4f975edb90f7bf3a5de00956f53` | `8d885798bbd3f4b4ed0d48b0890ed844780bb5cebc79f5211a32d9e3f17aea6c` |

Use the [optional Rust integration test](../../tools/native/zve10-dng-check/tests/exporters.rs)
from the research root. The test verifies both input sizes and Git
blob IDs before starting either revision. It passes those same
bytes to an isolated interpreter on standard input. The output files
are synthetic and confined to a fresh directory under `artifacts/tests`.
The successful test removes only that directory. The regular checker
stays read-only and its default tests need no Python or exported files.

The run used Rust 1.100.0, Git, Python 3.13.18, NumPy 2.4.6 and
libtiff 4.7.2 with `tiffinfo` and `tiffdump` on PATH. The optional
test needs roughly 800 MiB of temporary space. With both commits
available in a local repository, set `source_repo` to its path and
export only the host files. The links above also identify the
exact files for a separate checkout.

```sh
set -eu
work=$(mktemp -d)
file=research/zve10/research/device/zve10_ram_boot/export_dng.py
export ZVE10_DNG_OLD="$work/original.py"
export ZVE10_DNG_NEW="$work/corrected.py"
git -C "$source_repo" show f1d49e1e9695312dec9e3be16a48783342e3941e:"$file" > "$ZVE10_DNG_OLD"
git -C "$source_repo" show 434d7642bff09a5456cb848278090dcdab858bf3:"$file" > "$ZVE10_DNG_NEW"
python3.13 -m venv "$work/python"
export ZVE10_DNG_PYTHON="$work/python/bin/python"
"$ZVE10_DNG_PYTHON" -m pip install --only-binary=:all: numpy==2.4.6
cargo test --release --locked --offline --manifest-path tools/native/zve10-dng-check/Cargo.toml \
    --test exporters -- --ignored --nocapture
```

## Coverage of the file comparison

Make two clips of five 3840 × 2160 frames each. For ordered pair
number `i` across a clip use `i mod 16777216` as a 24-bit number.
The high and low 12 bits are successive Bayer codes. Store both in
little-endian 16-bit words with either shift 2 or shift 0.
The two sidecars use the corresponding nominal rates and black
levels in E2000006.

Each clip contains 20,736,000 pairs, which includes all 16,777,216
possible ordered pairs. The cycle wraps in the fifth frame after
188,416 pairs. Each exporter writes both strip depths. The
[twenty file pairs](manifests/2000009-zve10-export-pairs.tsv)
are identified by the Git object names of each complete DNG and
their common strip starting at byte 480. The counter resets for
the second clip. The ledger contains no pixel data.

| Storage | Output | Files per revision | Strip bytes per frame | Changed offsets |
| --- | --- | ---: | ---: | --- |
| Shift 2, nominal 24000/1001 | 12 bits | 5 | 12,441,600 | 230, 324, 460, 464 |
| Shift 2, nominal 24000/1001 | 16 bits | 5 | 16,588,800 | 230, 324, 460, 464 |
| Shift 0, nominal 30 | 12 bits | 5 | 12,441,600 | 230, 324 |
| Shift 0, nominal 30 | 16 bits | 5 | 16,588,800 | 230, 324 |

Four independent observations constrain the result.

1. The Rust checker reconstructed each word from the corresponding
   output and verified the source bit mask. All 40 files had
   matching samples. It rejected the original declarations and
   accepted the corrected files in all four combinations.
2. Reading a packed pair as one 24-bit integer reproduced its
   original ordinal modulo the cycle. For 16-bit output the
   independent check used two little-endian words. The five
   pairs across storage shifts gave identical 12-bit strips and
   distinct 16-bit strips, as expected from the stored shifts.
3. Full byte comparisons isolated the changes. The model count
   changed from 11 to 12 and the rate type from 5 to 10.
   The [updated declarations](https://github.com/AlphaPrism-dev/prism-research/blob/434d7642bff09a5456cb848278090dcdab858bf3/research/zve10/research/device/zve10_ram_boot/export_dng.py#L80-L88)
   count the terminating zero and use a signed rational.
   Only the shift-2 case also changed the ratio, from 23976/1000
   to 24000/1001. The other profile kept 30000/1000.
4. For every file `tiffdump` independently showed the expected
   count and type. `tiffinfo` reported the missing terminating
   zero only on the earlier files. The corrected movie rate also
   passed the exact integer ratio check.

## A complete export prefix can hide a short input

A separate control removed the last two bytes from the shift-2
clip, leaving four full frames and 16,588,798 trailing bytes.
The [corrected exporter](https://github.com/AlphaPrism-dev/prism-research/blob/434d7642bff09a5456cb848278090dcdab858bf3/research/zve10/research/device/zve10_ram_boot/export_dng.py#L133-L145)
returned zero and wrote four complete DNGs. Those four matched
the corresponding complete-clip files exactly. The checker rejected
the source length before evaluating the headers. Retain the source
and the sidecar when verifying a recording. A decodable output
prefix cannot establish completeness.

The same Git object identities were reproduced on four executions
of the comparison. The first run preceded the libtiff and short-input
controls. These results cover the two recorded host implementations
on generated data. They establish no sensor precision, physical
throughput, actual frame cadence or color calibration.
