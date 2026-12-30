# E2300045 — From the ILCE-6400 menu to a reordered 4K movie

2026-12-26. Verified offline on the packaged ILCE-6400 v2.00 updater in
`sony-a6400` QEMU. This experiment separates **the application's movie
container**, **the encoder model's H.264 stream** and **host presentation**.
The firmware owns the menu, recorder and file. The IMOLA model supplies
the pictures. The decoded images contain no real scene.

**The guest closed a 4K 30p MP4 with B pictures and a composition table.**
Three independent 4K 30p recordings with the GOP model and two controls
each produced 45 coded pictures. The original 1,001-tick video edit
appeared in all five. With the simple I/P model it excludes the first
picture. With the reordered stream it instead brings the two leading
B pictures into the timeline ahead of the first displayed I. FFprobe
resolved every video packet and FFmpeg decoded 45/45 pictures in the
reordered files. The controls displayed 44/45 with the edit enabled
and 45/45 with it ignored.

This closes a specific gap between the 4K mailbox checks in
[E0815](0815-qemu-imola-gop-fidelity-matches-a-real-xavc-s-stream.md)
and the booted IIF1 experiment in
[E0817](0817-qemu-iif1-sgc-run-bit-unblocks-4k-movie-start.md). The
string `IBBP...` describes **coding order** in these captures. It is
not the initial **display order**. This observation concerns the
retained model files. It does not reinterpret any unavailable physical
clip or promote the model to a physical encoder.

## What reached the card

[The 19-run ledger](manifests/2300045-imola-gop-menu.csv) separates
the 13 completed pilot boots from six runs of the public collector.
All used the same menu gates and model build. `gop=0` still enables
codec limits. Only the optional GOP layer is absent. Empty fields
mean unavailable evidence.

| Native selection | Model start | Complete boots | Final-picture reports | MP4 and clip XML |
| --- | --- | ---: | ---: | ---: |
| HD 60p 50M | 1920×1080, M/N/Nd 3/30/60, four slices | 4 | 4 | 4 |
| 4K 30p 100M | 3840×2160, 3/15/30, eight slices | 8 | 8 | 5 |
| 4K 24p 60M | 3840×2160, 3/12/24, eight slices | 7 | 0 | 0 |

All nine nonempty movies had a matching XML `Duration` in coded
pictures. Their 555 coded samples yielded 551 presented pictures with
the edit list. The four HD movies also had a thumbnail. The five 4K
movies had **no thumbnail entry** at export. Finalization of every
companion file, a return to preview and playback on a camera are open.

At 4K 30p, the three reordered files had the same video payload SHA-256
`82705066f86c5644f75f91699cb6b7fd64827cb3d0143072bd9e5be9ecaedaf4`.
The two controls shared
`385f2aabf4511027841376f2ef2794f9cb81fad37f393bdd56ca7e0edc3f52c2`.
At 45 pictures the video and real-time metadata each occupy 45,045
ticks at 30 kHz, or 135,135 movie ticks at 90 kHz. The longer sound
track determines the movie header duration. For example, 131,996
stereo frames translate to 247,492.5 movie ticks in `g1-30`. The
headers and sound edit store 247,492. In `g1-hd` the corresponding
conversion is 137,278 × 60,000 / 48,000 = 171,597.5 and stores 171,597.
All nine files agree with truncation toward zero. These half ticks
matter when checking tracks. They cannot explain seconds of audio
excess. See the [separate PCM study](https://github.com/AlphaPrism-dev/prism-research/pull/1659).

## Why a one-picture edit has two results

For video sample `i` starting from zero, the decode time in media
ticks is `i × 1001`. The edit subtracts 1,001 from decode and
presentation times. The I/P controls have no composition table.
Packet zero has timestamps −1,001/−1,001 and the host discard flag.
The first visible packet is the following P picture.

With GOP fidelity on, the guest writes these version-zero `ctts`
runs repeatedly, with no trailing row.

| Samples in run | Offset in media ticks |
| ---: | ---: |
| 1 | 3,003 |
| 2 | 0 |

For each group of three, the two B pictures precede their anchor in
the sorted presentation timeline. The first six packets of `pub1-30`
are shown below. The type comes from the actual slice headers.

| Coded index | Type | DTS with edit | PTS with edit | Display index |
| ---: | --- | ---: | ---: | ---: |
| 0 | I, IDR | −1,001 | 2,002 | 2 |
| 1 | B | 0 | 0 | 0 |
| 2 | B | 1,001 | 1,001 | 1 |
| 3 | P | 2,002 | 5,005 | 5 |
| 4 | B | 3,003 | 3,003 | 3 |
| 5 | B | 4,004 | 4,004 | 4 |

There is no negative PTS here. FFprobe's decoded picture positions
match the **original packet byte offsets** in that sorted order.
A check based on identical pixels could not establish this permutation.
Ignoring edits adds 1,001 to the origin and retains all pictures. An
initial assertion that both framehash outputs start at zero failed.
The unedited B-picture stream starts at index one in a 1001/30000
time base. Checking that origin against the raw table, then checking
each record individually, resolves the discrepancy without renumbering
either output. HD uses 1001/60000.

### The sample payload accounts for the byte difference

At 4K 30p the model reports 97,000,000 target bits/s and 404,571
bytes per access unit. The 45-unit total is 18,205,695 bytes in
both policies, with zero dropped units and zero ring wraps. The
guest's video track stores fewer bytes.

| Policy | IDR sample numbers, one-based | IDR bytes | Other bytes each | Stored video bytes | Difference |
| --- | --- | ---: | ---: | ---: | ---: |
| GOP | 1, 31 | 404,494 | 404,565 | 18,205,283 | 412 |
| I/P | 1, 16, 31 | 404,539 | 404,565 | 18,205,347 | 348 |

The difference is accounted for **on every individual sample**.
For GOP the SPS and PPS in `avcC` are 52 and 17 bytes. With their two
four-byte lengths that is 77 bytes per IDR. For I/P they are 20 and
4, giving 32 bytes per IDR. The difference on each non-IDR is six
bytes, the model's length-prefixed access unit delimiter. Thus
`2 × 77 + 43 × 6 = 412` and `3 × 32 + 42 × 6 = 348`. The sample
NAL lists have an SEI only on IDRs, the slice units and one filler.
No sample contains the SPS, PPS or delimiter. These observations
account for the gap without asserting where each byte was removed.
The corresponding HD configuration costs 77 bytes with GOP and 33
without it, at 104,271 bytes per modeled access unit.

In the 4K GOP files all eight slices start at macroblocks
`0, 3840, 7920, 12000, 16080, 20160, 24240, 28320`. Picture zero
is IDR with frame number zero and POC zero. The first two B pictures
have frame number one and five-bit POC low fields 30 and 31. The next
P has frame number one and low field 3. Picture 15 is a non-IDR I.
Picture 30 resets the period. Every B slice is non-reference. In the
I/P control each picture has one slice, POC type 2 and a reset every
15 coded pictures. The report's requested slice count alone does
not describe those bytes.

The [reader](../../tools/research/_qemu_codec_timeline.py) checks the
start and final report, H.264 dimensions, High-profile parameter
sets, slice starts and types, frame numbers, POC, filler, one-based
sync samples, chunk coverage and disjoint extents. It verifies all
three time bases and edit lists before independent decoding. It
rejects alternate sample tables and unexpected GOP shapes. Compressed
sample membership, presentation and elementary size are separate from
the pre-existing `stsz` bitrate check in
[qemu_codec_report](../../tools/research/qemu_codec_report.py).
The neutral 3840×2160 YUV420P picture is 12,441,600 bytes of value
128, SHA-256
`dcce5c118e478e0465fce00005b36db6431439d7861f9edeb35b9c5fa388fd82`.

## Negative observations

- In all seven 24p cases, the native selection and a red REC label
  accompanied a valid 3840×2160 `enc_start` with 5,005 timing units and
  240,000 time scale. No `enc_stop` was in those reports. No MP4
  directory entry was present on the closed card. This includes a
  longer 34-second first dwell, an 85-second final wait and both
  settings of the GOP switch. E0817 used a different binary. The
  present outcome does not refute its positive observation.
- With further paused observations in `g4-24`, the counter at
  `0x6412d74c` was zero at frame stamps 642, 714, 885, 981, 1,176,
  1,359 and 1,754. From stamp 714 the local SA counters held four
  commands and 68 bytes, beginning with `0x35, 8`. These are finite
  observations. An absent host stop report does not establish a
  firmware halt.
- The three other 4K 30p attempts `g3-30`, `g5-30` and `g4b-30` had
  **final-picture** reports at 75, 60 and 120 inputs respectively
  but no file entry. The 120-input run retained `0x43, 16, 192192`
  and clear command counters at stamps 1,132, 1,364, 1,576 and 1,985.
  The two cases differ before media export. Neither the final model
  callback nor a red REC label establishes a file.
- A separate 30p pilot `g4-30` timed out in a QMP screen read during
  boot. Its diagnostic log SHA-256 is
  `c702fed7ce84f2b70348410c73047cfaca2306bc9f9308138e1359ee24dc5ef4`.
  It never reached the menu and is excluded from all 19 counts.
  The retry has a fresh identity. Local workloads overlapped some
  runs. No latency or frame-rate result is inferred from host time.

The distinction between an absent file and a zero-length entry
comes from the FAT directory. The private pilot's redirect target
was created even when `mtype` failed. All card directories were
therefore read again independently after shutdown. The public
collector now checks for an entry **before** creating any export.
The five zero-length cases in the separate HD clock study are
different observations.

## Inputs and setup

Run from the research root. The host checks need a recorded model
`codec.jsonl`, its matching guest MP4, both independent SHA-256
identities and FFprobe plus FFmpeg on PATH. The input pair is limited
to one completed channel, 1 MiB of report text, a 128 MiB MP4 and up
to 300 coded HD60 or 4K30 pictures. The checker refuses a partial GOP,
unsupported timing, multiple recordings, changed input, dropped unit,
wrapped encoder output or missing final-picture report. This narrow
contract does not change the existing `--clip` size-only check.

```sh
python -m tools.research.qemu_codec_report "$report" --clip "$clip" \
    --timeline "$report_sha256" "$clip_sha256" > "$out.json"
python -m unittest -q tests.test_qemu_codec_timeline tests.test_qemu_gop_capture
```

`audit_sha256` includes the printed JSON's final LF. All nine audits
matched when rerun in reverse order under optimized CPython 3.13.18
after CPython 3.15.2. Both used FFprobe and FFmpeg 9.0.2. Decoder errors
are fatal. The pinned screenshot and file digests, preliminary model
reports, card directory presence, both presentation orders and per-file
byte counts are different witnesses. No raw clip or guest memory
is part of this repository change.

### Acquisition on the virtual board

Source anchor `c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`. The
prepared macOS arm64 build used QEMU 11.1.3 at
`005c61c0ef6f6ae615283440b4bb7be51b2c6ddd`,
overlay tree `65835897baaf27ed94adb1128432a8f8de601acd`,
launcher `75bcac5470dc3344acb7b133bb75f3f25e7d74476bb2aea53bb023f0d2fc0446`
and QEMU executable
`98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50`.
This is the historical comparison profile. No code in the frozen
emulator directory was changed.

The extracted ILCE-6400 v2.00 updater supplied `av-cam.bin`
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`,
the UC2 preset, the modeled sub-micro inputs and the logging bytes.
The [capture driver](../../tools/research/qemu_gop_capture.py) verifies
the entire packaged manifest
`bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148`,
every listed input and output and the 3,772-byte logger from the WBI.
The two original extractions matched. Use a private, prebuilt QEMU
tree with a reviewed executable digest and all three image/system
tools. An independent build gets its own reviewed digest. The
expected flag is the executable's SHA-256, never the source commit.

```sh
set -eu
umask 077
export ALPHAPRISM_EMULATORS="$PWD"
export TMPDIR=/tmp
mkdir -p artifacts/analysis
work=$(mktemp -d "$PWD/artifacts/analysis/gop.XXXXXXXX")
export A6400_QEMU_DIR="$work/qemu"
python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe
updater="$PWD/firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked"
LC_ALL=C.UTF-8 LANG=C.UTF-8 python -m tools.research.qemu_packaged_inputs "$updater" "$work/data"
bash emulators/qemu-a6400/setup-qemu.sh
(
    cd "$A6400_QEMU_DIR/build"
    ../configure --target-list=arm-softmmu --enable-plugins --disable-docs \
        --disable-werror --disable-sdl --disable-cocoa
    ninja qemu-system-arm qemu-img qemu-io
)
shasum -a 256 "$A6400_QEMU_DIR/build/qemu-system-arm"
```

Set `system_sha` to the reviewed digest before starting each experiment. The package builder used dosfstools 4.2 and mtools 4.0.50.
Keep paths simple and free of spaces. Use separate output directories
for new boots. For the control, omit `--gop-fidelity`. Replace `4k30`
with `hd` for the HD control or `4k24` for the observed negative.

```sh
python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
    --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$work/test30" \
    --mode 4k30 --hold 15 --settle 28 --gop-fidelity
```

On a complete acquisition use the two printed input identities with
`--timeline` above. The raw output is private. A missing or empty movie
returns a nonzero exit after retaining `capture.json` and the closed
card listing. The program uses a fresh 4 GiB sparse card and the F01
WBI recipe with the stock overlay, no lens, virtual bars, HLE, an
isolated QMP socket, `-icount shift=0,sleep=on`, `-net none` and
`cxd90045-campig.iif1-model=on`. The opt-in IIF1 addition preserves
the QMP arguments. No USB, attached media, force probes, debugger or
TCG plugin participated. There was no live camera test.

The pilot used the same menu events, profiles and waits as the public
collector. It recorded the export exit codes separately. All routes
waited for the original sequencer at step 42, virtual card insertion
and guest repair, then eight host seconds. They selected MENU, Up,
Right, Down, Down, Down, Center, Up, checked the highlighted 4K page
and either canceled it with MENU or confirmed with Center. The 30p
selection additionally took Down, Center, Up three times and Center.
After verifying the applied menu, MENU returns to preview. MOVIE starts
and stops recording. The native screens match the separate
[SPICA experiment](https://github.com/AlphaPrism-dev/prism-research/pull/1642).
The `hold` and `settle` columns are delays after releasing MOVIE, in
host seconds. A new boot is compared by operands and file content,
not by assuming stable host timing.

Only `g4-24` and `g4b-30` add paused RAM samples. Their first 34 seconds
are split as 6, 8 and 20, and their last 85 seconds as 8, 20, 19 and 38.
A screen read precedes each pause. Query the frame at PA `0x0435184c`,
input count at `0x0412d74c` and the driver at `0x040d769c` using QMP
`pmemsave` while stopped. They are RAM addresses in **this virtual
machine**. The private receipt includes the per-cut hashes. A separate
[clock and ring comparison](2300046-imola-gop-audio-origin.md)
tests the audio prefix and a matching duration across both edit policies.
