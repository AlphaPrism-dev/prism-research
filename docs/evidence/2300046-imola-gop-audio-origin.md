# E2300046 — Where 2,402 stereo frames disappear in a reordered HD60 movie

2026-12-26. Verified offline on the packaged ILCE-6400 v2.00 guest and
the experimental QEMU movie clock. This is a timing comparison on
modeled audio and video. It involves no physical camera and identifies
no specific function as the trimmer.

**The missing PCM was at the front of the file.** The guest requested
48,048 stereo frames and SA3 published 48,048. With the original GOP
timestamps the file contained exactly frames [2,402, 48,048) of that
same buffer. Moving both timestamps forward by another 4,504 ticks gave
[4,804, 48,048). Aligning the first coded PTS with the I/P control
retained [0, 48,048) while preserving the original reordered H.264
payload, presentation order and composition offsets.

This follows the [packet and composition analysis](2300045-imola-gop-menu.md).
The [previous clock comparison](https://github.com/AlphaPrism-dev/prism-research/pull/1659)
used the simple encoder and no composition table. It establishes how
many samples reach the end of the stream. It cannot establish how many
are kept at the beginning of a reordered movie.

## Direct observations

[Sixteen independent acquisitions](manifests/2300046-imola-gop-audio.csv)
include six WBI movie-flow runs, eight runs with additional paused QMP
reads and two using the public menu collector's `--hd-clock` option.
Each row has separate model report, MP4 and analysis identities. The ten
QMP comparisons also carry driver, ring and occupied-prefix hashes.
The host also decoded all 1,560 coded pictures with edits ignored and
1,555 with edits honored. Five I/P controls each lost one displayed
picture to the video edit. No reordered file did.

| Trial | Timing policy | Pictures | STOP and occupied ES, stereo frames | Stored PCM | Missing at front |
| --- | --- | ---: | ---: | ---: | ---: |
| p1 | Initial reordered | 60 | 48,048 | 45,646 | 2,402 |
| p2 | I/P control | 60 | 48,048 | 48,048 | 0 |
| p3 | Both timestamps −4,504 | 90 | 72,072 | 72,072 | 0 |
| p4 | Both timestamps +4,504 | 60 | 48,048 | 43,244 | 4,804 |
| p5 | Aligned, stock HD60 gate | 60 | 48,048 | 48,048 | 0 |
| p6 | Same, longer dwell | 270 | 216,216 | 216,216 | 0 |
| p7 | Aligned rebuild | 60 | 48,048 | 48,048 | 0 |
| p8 | Rebuilt I/P control | 60 | 48,048 | 48,048 | 0 |
| pub3 / pub4 | Menu, aligned GOP / I/P | 90 each | 72,072 each | 72,072 each | 0 |

All ten had a complete, unwrapped output span. The two later cuts in
each p-run agreed byte for byte on both the 544-byte state and the
4,718,592-byte ring. In the two menu runs the reader used the single
post-recording cut. The readback is a residual memory comparison.
It does not establish a DMA completion time.

The first two runs have identical occupied audio bytes before muxing,
SHA-256 `faa5055f90692ee54cfcf3f68c3c300c638b3cd79f389d415f692faa1411f853`.
Only the reordered file omits a prefix. In p1, p4 and p5 the entire
stored video payload has SHA-256
`37cc9d5ab80c8d16f7b00a847e5bc00da07ca1ec2160134203cfaaec0f9d4b1d`.
All have 40 `ctts` rows and 60 presented pictures. The common video
bytes and the independent PCM end checks distinguish a timing effect
from an encoder size, frame-loss or terminal-padding explanation.

## How the QMP check works

1. During a stable QMP pause, read exactly 0x220 bytes at virtual-board
   PA `0x040d769c`. This is the driver at ORIL VA `0x640d769c` in this
   image. The local counters at offsets 0x1c and 0x20 must be zero.
   At offset 0x30 read the retained little-endian u32 ID 0x43, u32
   length 16 and u64 exclusive sample position. This is the residue
   identified in [the original producer replay](https://github.com/AlphaPrism-dev/prism-research/pull/1658).
2. The u32 triple at offset 0x1a0 is the ES base, write position and
   end. Require [`0x1d152000`, `0x1d5d2000`) and a position inside it.
   Read only that fixed **virtual** range, never a guest-selected host
   address. Reject a wrap, incomplete capture or unexpected STOP.
3. For this short progressive profile recompute
   `floor(floor(N × 90000 × 1001 / 60000) × 48000 / 90000)`.
   Require `write_position - base = 4 × STOP`. Each stereo frame has
   two 16-bit samples. These movie counts are multiples of 30, so
   they alone do not distinguish the two truncations.
4. Concatenate the PCM chunks in the order declared by `stsc` and
   `stco`. Exclude chunk alignment gaps. Subtract the stored length
   from the occupied ES length. Require exact agreement of **every**
   remaining byte through the exclusive end. The offset is determined
   by the lengths, not by a free search for a periodic waveform.
   A mismatch fails. Extra bytes outside the occupied prefix are
   outside the comparison.

## Controlled timestamp change

The HD60 start block has timing words 2,002 and 240,000, M/N/Nd
3/30/60, and 1,920 × 1,080 dimensions. With B pictures enabled,
the IMOLA model emits each VCL and non-VCL AUG with two timestamp
pairs. The initial DTS is 90,000 and the first coded PTS includes
the reorder lead. At 90 kHz that lead is

```text
lead = floor(3 × 180000 × 2002 / 240000) = 4504
floor(4504 × 48000 / 90000) = 2402
floor(9008 × 48000 / 90000) = 4804
```

The two diagnostic builds shifted both fields by an equal amount
**after** their integer conversions. No presentation difference was
changed. The observed PCM prefix differences agree with the 48 kHz
conversion. A direct 90 kHz to 48 kHz conversion is a sufficient
numerical explanation for these points. The actual firmware instruction
sequence that removes the prefix is still open.

| Case | Initial coded PTS | Initial DTS | PTS minus DTS |
| --- | ---: | ---: | ---: |
| I/P | 90,000 | 90,000 | 0 |
| Original GOP | 94,504 | 90,000 | 4,504 |
| Positive control | 99,008 | 94,504 | 4,504 |
| Aligned GOP | 90,000 | 85,496 | 4,504 |

These are **model clocks**. The first six pairs and their equal shift
are checked in the [emulator qtest](https://github.com/AlphaPrism-dev/emulators/blob/11cf80769f40dc2e020f529f99673b89127f75dc/emulators/qemu-a6400/tests/test_qemu_imola_codec_limits.py).
The parameterized implementation in
[emulators #21](https://github.com/AlphaPrism-dev/emulators/pull/21)
requires the explicit clock, codec limits, GOP fidelity and that exact
stock start shape. It leaves the original I/P path and the A7C control
unchanged for these timestamps. It does not patch the guest, modify
the MP4 after export or infer an appropriate shift for another rate.

### Independent WBI confirmation

The WBI-only pair w1 and w2 used the existing `movie` flow without
the additional memory pauses. Both recorded 60 pictures. GOP yielded
45,646 stereo frames with a sound duration of 57,057 against 60,060
video ticks. The I/P control stored 48,048 frames. The new w3 and w4
pair stored 48,048 each. The two 210-picture GOP runs w5 and w6 each
stored 168,168 frames. Their three track lengths were exactly 210,210
ticks at 60 kHz.

The 4,504-tick change is fully accounted for by the initial coded
picture. A decoder presents two B pictures before that I. Aligning the
first **coded** PTS and preserving all the offsets leaves the decoded
order unchanged. This distinction is measurable even though the
pictures are neutral. The corrected file does not establish physical
lip sync or the trigger instant on a camera.

## Inputs and setup

Use the [E2300045 inputs and tools](2300045-imola-gop-menu.md#inputs-and-setup).
The active build of the emulator lives in the separate
[emulators checkout](https://github.com/AlphaPrism-dev/emulators/tree/2d8d0bfebab4c16c1d421ff80ebc1733c53b4182).
Set `ALPHAPRISM_EMULATORS` to that repository root, not its inner
`emulators` subdirectory. Build from the same upstream QEMU release
with the same options there. Use the same verified data manifest.
The split launcher SHA-256 is
`62e5945bb1762db396c3afeb2e180eb37ad6bf09fd3cad8475a90b55303a737e`.
Keep the logging input, guest RAM and originals private.

```sh
out="$work/menu-gop"
python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
    --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$out" \
    --mode hd --gop-fidelity --hd-clock
python -m tools.research.qemu_codec_report "$out/codec.jsonl" --clip "$out/C0001.MP4" \
    --timeline "$report_sha" "$clip_sha" \
    --audio-cut "$out/driver.bin" "$driver_sha" "$out/ring.bin" "$ring_sha"
```

The capture prints the four identities and records them in `capture.json`.
On another fresh output, leave out `--gop-fidelity` for the I/P control.
All 16 host reports, including the ten optional ring comparisons, were
byte-identical with CPython 3.15.2 and optimized 3.13.18 in opposing
orders. The [ledger](manifests/2300046-imola-gop-audio.csv) contains
the corresponding SHA-256 values with LF endings.

### Historical arms

- w1–w2 and p1–p2 used `03bf06a1`, emulator commit
  `9d7476ba1634937e267cb3925298cd442374dd1a`. The p3 and p4 diagnostic
  executables are `9e13a825` and `3a137969`. In a private build copy,
  after assigning `pts90k` inside the GOP branch, compute the lead as
  above and subtract it from both `pts90k` and `dts90k` for p3, or add
  it to both for p4. The only modified translation unit was
  `hw/misc/cxd90045_imola.c`. It was recompiled with the build's own
  compiler flags and relinked into separate executables. No firmware
  byte changed.
- w3–w5 and p5–p6 used `13ea3ad5`, the first build with the stock
  profile gate. w6, p7–p8 and both menu controls used `d46477e4`,
  rebuilt after an explanatory source comment changed. All 36 overlay
  files of that build were checked against the proposal. The full
  binary digests in the ledger distinguish these runs.
- For w-runs use the WBI recipe in
  [the three-track study](https://github.com/AlphaPrism-dev/prism-research/pull/1659)
  with `MOVIE_60P_CLOCK=1 CODEC_LIMITS=1`, `CODEC_REPORT` set to a
  fresh absolute path and `GOP_FIDELITY` set to the ledger bit.
  The short CLI uses 15/20 host seconds. The longer function call uses
  `record_s=34` and `stop_settle_s=45`. These runs used no extra
  memory sampling and did not navigate through the menu.
- p-runs use the same seven-sample recipe as the `o` runs of that
  study. They add the controlled codec options above. Immediately after
  `recA`, `after` and `settled` take a second, separate QMP pause to
  read the fixed driver and ES ranges. Each additional pair is captured
  in one pause. Do not treat it as simultaneous with the earlier frame
  sample. The published `--audio-cut` audit uses the final pair.
- The two fresh `pub` acquisitions use the public menu route above.
  The command reader checks the actual QOM policy. No single stepping,
  debugger, custom TCG plugin, camera access or physical storage was
  involved.

An absent prefix is inferred only when the independent sample count,
driver cursor, STOP residue and file suffix agree. The experiment
cannot distinguish two identical periods of the synthetic oscillator
by audio content alone. No claim is made for wrapped streams, unrelated
LPCM formats, other cameras or hardware behavior.
