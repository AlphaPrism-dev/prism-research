# E2300048 — Recovering the first 4,804 stereo frames of 4K 30p movies

2026-12-26. Offline ILCE-6400 2.00 WBI, original menu, virtual F01
pipeline and card. The guest chose the recording format, supplied the
stop position and wrote the files. The microphone and codec are models.

At 45 pictures, the timing of the **first** coded picture changed how
much of the already encoded PCM the guest retained. The reordered video
payload was identical across the two timing policies. In the first file
the guest kept 67,268 of 72,072 stereo frames. In the second it kept all
72,072. In each case every stored byte matched the corresponding suffix
of that run's encoder ring.

The [HD60 result](2300046-imola-gop-audio-origin.md) suggested testing
this at a different frame rate. The [earlier 4K trial](2300045-imola-gop-menu.md)
also had three longer recordings with a final picture but no MP4 on the
virtual card. I therefore varied both the supply and the timestamp origin.

## What changed

The stock 30p 100M start has size 3840×2160, timing words 4,004 and
240,000, GOP M/N/Nd of 3/15/30, eight slices, target 97,000,000 bits/s
and High Level 5.1. The F01 model feeds approximately 15 pictures per
virtual second. The file advances at 30,000/1,001 pictures per media
second. A supply of 24,000 stereo frames per virtual second preserves
the declared 48 kHz media rate. This is an experimental time base.

With GOP fidelity the previous PTS of the first coded I picture was
99,009 on the 90 kHz clock. The I/P control started at 90,000.
Subtracting 9,009 from PTS **and** DTS after the two integer conversions
keeps every presentation offset. The initial DTS becomes 80,991.

```text
three-picture lead = floor(3 × 180000 × 4004 / 240000) = 9009 ticks
predicted missing PCM = floor(9009 × 48000 / 90000) = 4804 stereo frames
45 pictures = 135135 ticks = 72072 stereo frames
retained before alignment = 72072 - 4804 = 67268
```

In u3-rate and u3-lead the complete stored video has the same SHA-256
and both clips have 30 composition rows. Both decodes presented all 45
pictures. Sound lasted 126,127 and 135,135 movie ticks respectively.
The first duration is consistent with the guest's integer scale
conversion. The two captured audio inputs have different hashes.
Each file was compared with its **own** ring, never the other run's.
These observations support the numerical prediction. The exact guest
instructions that select the audio prefix still need to be isolated.

## Twelve boots

The [ledger](manifests/2300048-imola-4k-clock.csv) binds each run to
the executable, trace-free acquisition receipt, directory listing,
encoder report, file and timeline report. All digests are SHA-256.
The input counter and ES cursor are separate observations. A blank
file field means there was no matching entry in the closed card's
directory. Both incomplete acquisitions retain their later RAM cuts.

| Runs | Clock and origin | Pictures | Stereo frames at STOP | Stereo frames in file |
| --- | --- | ---: | ---: | ---: |
| u2-off | Both off | 120 | 192,192 | No MP4 |
| u2-rate | Supply only | No final picture | No STOP | No MP4 |
| u2-lead | Supply and aligned GOP | 120 | 192,192 | 192,192 |
| u3-rate | Supply only | 45 | 72,072 | 67,268 |
| u3-lead | Supply and aligned GOP | 45 | 72,072 | 72,072 |
| u4-30 | Integrated option | 135 | 216,216 | 216,216 |
| u5-30 | Integrated option, I/P | 45 | 72,072 | 72,072 |
| u6-30 | Integrated option | 210 | 336,336 | 336,336 |
| pub1 / pub2 | Public collector | 45 / 120 | 72,072 / 192,192 | 72,072 / 192,192 |
| pub3 / pub4 | Final format guards | 30 / 135 | 48,048 / 216,216 | 48,048 / 216,216 |

The off case ended at cursor 375,840 against STOP 192,192. The long
supply-only attempt still advanced from 204 to 408 input pictures
between the last two RAM cuts. The second button input does not by
itself establish an accepted stop. Neither absence establishes a
permanent stall. In particular, the short supply-only case did close.

The ten completed files have 930 coded pictures. The one I/P control
has 44 displayed pictures because of the one-picture edit. Reordered
presentations preserve every coded picture. Of the 7,125 stored VCL
slices, 7,080 came from the reordered files. The nine complete files
with aligned starts or the I/P control agree on video, metadata and
sound lengths. The 210-picture file lasts 7.007 media seconds. All
ten clips have sidecar XML. None had a thumbnail in the card listing.
The small JPEG is a separate operation. The result does not qualify
camera playback, return to preview or a second recording.

## Inputs and setup

Use the [E2300045 inputs, exact guest and tool identities](2300045-imola-gop-menu.md#inputs-and-setup)
with the separate [emulator checkout at 9201ed5](https://github.com/AlphaPrism-dev/emulators/tree/9201ed51ab183f393cdb637cd2b887257c6ff1f9).
Set `ALPHAPRISM_EMULATORS` to that checkout's absolute root. Build
the ARM target there. The launcher SHA-256 must be
`3a78bd9fd7be91718c0e6a0d07619f270dce27d761f49dd63e869bee85994d8e`.
Supply the reviewed local executable digest independently. pub3 used
the ILCE-6400 overlay. pub4 additionally applied the ILCE-6000 setup
script before building. Both still ran the ILCE-6400 machine. pub1
and pub3 used the first extraction, pub2 and pub4 the second. Both
updater trees passed every input hash in the same manifest.

```sh
out="$work/menu-4k-clock"
python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
    --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$out" \
    --mode 4k30 --gop-fidelity --uhd-clock --hold 34 --settle 85
python -m tools.research.qemu_codec_report "$out/codec.jsonl" --clip "$out/C0001.MP4" \
    --timeline "$report_sha" "$clip_sha" \
    --audio-cut "$out/driver.bin" "$driver_sha" "$out/ring.bin" "$ring_sha"
```

Use a new private output below `artifacts/analysis`. Preserve the printed
report, clip, driver and ring digests before running the second command.
Use 15/28 for the short dwell and 34/85 for the longer one. The
collector verifies both the board clock and the unique IMOLA property
over QMP. The native menu and the Movie key are the only mode inputs.
No gdb, single-step, instruction observer or guest memory edit is used.
The dwell is wall time, so picture counts can vary with host load.

For each complete file the reporter first validates the start fields,
GOP, packet boundaries, slice headers and timing as in E2300045.
At this rate the predicted exclusive residue is
`floor(floor(pictures × 90000 × 1001 / 30000) × 48000 / 90000)`.
Read the [same two fixed QMP windows as HD60](2300046-imola-gop-audio-origin.md#how-the-qmp-check-works).
The command, size, requested position, empty local counters and ring
bounds must all agree. For whole GOPs through 300 pictures the occupied
prefix fits without wrapping. Reject an unknown format, an inconsistent
end or a single differing byte in the PCM suffix. The timing result
uses only the progressive 4K30 observations above. It cannot be
extrapolated to 24p.

## Controls and repeatability

- u2-off used [2d8d0bf](https://github.com/AlphaPrism-dev/emulators/tree/2d8d0bfebab4c16c1d421ff80ebc1733c53b4182)
  without the clock. For the two diagnostic builds I recompiled only
  `cxd90045_imola.c` from that tree and relinked the unchanged objects.
  With the HD60 clock enabled, the additional selector used 3840×2160,
  4,004/240,000 and 3/15/30 to choose 24,000. The rate-only build
  computed the extra three-picture lead without applying it. The
  rate-pts build also subtracted it from both fields after conversion.
  The two source hashes are `59c2a3ad78dd5f1e3e2b23e9fd8f047003d14d617a5e498956191d656b95b1a8`
  and `e6900fdc8adf5f1a9428b0a52da4430fd70342dd1fc8a6a42ca830f03e85ebde`.
- u4 through u6 and pub1/pub2 used the first separately gated build.
  It also required eight slices and the exact target. Negative qtests
  found that invalid chroma, depth and a different AVC level could still
  select the clock. The final gate requires High Level 5.1 and stock
  chroma/depth 1/0. A restart with unreadable parameter blocks releases
  the old 4K selection. The final build passed all three counterexamples,
  a malformed restart, changed N, Nd, timing, resolution, slices and
  target, and missing board and codec dependencies.
- The eight u-runs used the same route with extra QMP pauses at ready,
  before, 6 and 14 seconds into the dwell, record, and 8, 28, 47 and
  85 seconds after the second input. Read the input counter at
  `0x0412d74c` and the driver and ring at 28 and 85 seconds. In the
  six complete u-runs both cuts explain the same stored bytes. The
  public runs instead use one late cut. The first two pilot scripts
  failed on an undefined QMP command alias after encoder reports at
  105 and 120 pictures. They have no complete receipts and are excluded.
- Re-read the closed images and re-run the report in forward and
  reverse order under Python 3.15.2 and optimized 3.13.18. Keep the
  raw inputs, snapshots and generated media private. The remaining
  boundary is the thumbnail and preview transition after STOP.
