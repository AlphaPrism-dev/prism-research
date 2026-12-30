# E1300029 — Verify the two CCNR outputs across the entire 4K movie ring

2026-12-27. ILCE-6400 v2.00 in QEMU 11.1.3. Six cold boots including
two without a TCG plugin, GDB stub or stepping. Synthetic bars input.

**All six 4K planes now match the full 3840×2160 luma test image
with the experimental stripe option enabled.** The same executable
with the option disabled reproduced the 4,007,040-byte zero tail
in every plane. Both 4K 30p controls completed 75 pictures. Their
encoded video samples matched each other exactly. The IMOLA HLE in
this experiment still emits neutral pictures independently of the
test image in memory.

The [six-run ledger](manifests/1300029-ccnr-runs.tsv) contains the
capture, executable, plane, video, decode and verifier digests. The
[device code](https://github.com/AlphaPrism-dev/emulators/pull/24)
and [original overlapping writes](1300028-avcam-imola-picture.md)
have independent checks.

## Input and output widths

The register values below come from paused reads of the two virtual
devices. On this body they are at `0xf3850000` and `0xf3950000`.
The [original CPU geometry and binding](https://github.com/AlphaPrism-dev/prism-research/pull/1642)
supply an independent path to these controls. The local width of
1,984 includes a margin. The active banks each have width 1,920.

| Offset | HD left | 4K left | 4K right |
| --- | ---: | ---: | ---: |
| +0x24, +0x28 | 1920, 1080 | 1984, 2160 | 1984, 2160 |
| +0x2c, +0x30 | 1920, 648 | 1984, 540 | 1984, 540 |
| +0xa0, +0xf8 | 0, 0 | 0, 0 | 1, 1856 |
| +0x46c | 3840 | 7680 | 7680 |
| +0x4a4, MBL base | M | M | M + 1920 |
| +0x4b0 | 64 | 64 | 128 |
| +0x1c00, +0x1c04, +0x1c30 | 0, 0, 0 | 1, 2, 0 | 1, 1, 1 |
| +0x2028, +0x202c | 1920, 648 | 1920, 540 | 1920, 540 |
| +0x3028, +0x302c | 1920, 1080 | 1920, 2160 | 1920, 2160 |

The HD right unit was unused. For a single 4K submission the two
MBL bases differ by 1,920 bytes. M takes one of six values starting
at `0x27000000` with a step of `0x7e9000`. At the positive 4K 24p
100M checkpoint the paused left bank already named plane 1 while
the right still named plane 0. The ordered instruction log independently
matched each left write with its right partner. The verifier retains
the two paused indices separately. A stopped pair of registers alone
cannot identify a common submission.

When the layout matches, each rising edge at +0x500 writes 1,920
columns, with 3,840 bytes between row starts. Left uses logical
columns 0 through 1919. Right samples columns 1920 through 3839
and starts at its own programmed address. The model requires no
inter-bank host scheduling. Neither bank fills the other half. The
model uses the same scene coordinates for both. The chosen pitch
and lack of overlap blending are test-image assumptions. The units
of the two shifts, physical bus layout, sample precision and chroma
path remain open.

## QMP-only comparison

The two controls used the same menu choice, a 21-second first hold
and the same combined system binary. Both made a complete MP4, XML
and JPEG set with 120,120 stereo frames. The firmware and the device
settings agreed apart from the stripe option. All twelve extents were
zero before recording.

| Control | Plane SHA-256 across all six locations | Zero tail |
| --- | --- | ---: |
| m68b-30-off | `7598dde2fd234a0a23ab26a3f78a91aafcf101637675570b15572ec6f1852759` | 4,007,040 bytes |
| m68b-30 | `6ed111568a43c1606719ccae94af3e92a03eb6f84c970758bbcdc13b5fcd250d` | 0 bytes |

The independent prediction generates the upper eight luma bars,
the intervening horizontal ramp and the lower sixteen stripes
from full-frame coordinates. The disabled prediction uses two
complete local fills as in E1300028. Both predictions compare every
byte, including the bottom-right pixel. The MP4 video samples in
each case total 30,342,162 bytes, SHA-256
`061c0399ab0c1e38714c06d37d6fa5839906d3d5ffd6599ac4ee43801d559681`.
Each audio track matched its own guest buffer. The whole files differ.
Earlier m68 launches ended before boot because the settings overlay
also needed `qemu-io`. Building that target preserved the measured
system executable digest. The paired m68b runs started over with
fresh cards.

## Original ARM cross-checks

| Run | Format | Pictures | Matched video bytes | Complete planes | Paused indices |
| --- | --- | ---: | ---: | ---: | --- |
| m69-hd | HD 60p 50M | 150 | 15,639,537 | 10 | 5 |
| m69-30 | 4K 30p 100M | 90 | 36,410,637 | 6 | 3, 3 |
| m69-60 | 4K 24p 60M | 36 | 10,697,834 | 6 | 2, 2 |
| m69-100 | 4K 24p 100M | 72 | 36,410,763 | 6 | 1, 0 |

All 28 planes matched, including the unchanged HD scene. The
[ARM replay](../../tools/research/avcam_imola_picture.py) checked
59,828 probe events and 1,092 ARM windows per pass. It reproduced
348 commands and 348 complete reports. All 99,158,771 video bytes
at the second elementary-stream spans matched their respective
MP4 samples. All 480,480 stereo frames in the four movies matched
the audio rings in a separate media check. At m69-60 line 7,876
there was another post-close transition from plane 0 to 2 after
the last block release. E1300028 saw the same change in m64-60.
Both runs retained all in-recording addresses in order.

## Inputs and setup

Start with [E1300028](1300028-avcam-imola-picture.md#inputs-and-setup).
The extra emulator change is [emulators #24](https://github.com/AlphaPrism-dev/emulators/pull/24)
at `ea5ce3642521f6c9bfbd5900654efab0f5074a97`. Build `qemu-system-arm`, `qemu-img`
and `qemu-io`. Leave the live-view input on `bars`. Pass
`-M ccnr-movie-stripes=on` or `-M ccnr-movie-stripes=off` at startup.
Capture the requested value as the integer `requested_ccnr` and read
the actual Boolean `ccnr-movie-stripes` on `/machine` into `ccnr_stripes`.
The verifier requires agreement between the request, QOM property
and command-line selection.

Use the same fixed extents as E1300028. At `c1record` add four
small QEMU windows per bank, at the base for 0x510 bytes, +0x1c00
for 64 bytes, +0x2028 for 8 bytes and +0x3028 for 8 bytes. These
are emulated devices only. For the QMP-only controls omit the
plugin and unimplemented-access log, set `args.profile` to `none`
and `args.unimp` to false, omit the event cap and record zero trace
sizes. These controls check the device registers, planes and MP4
samples separately. They do not claim a CPU trace match.

```sh
python -m tools.research.avcam_imola_picture --dev "$dev" \
    --capture "$work/m68b-30-off/capture.json" --ccnr-movie-stripes off \
    --capture-sha256 1ca255cc0e3b68eb411e8178dfe66c9784de46d3649befa02cc419c91d8c915c
python -m tools.research.avcam_imola_picture --dev "$dev" \
    --capture "$work/m69-60/capture.json" --ccnr-movie-stripes on \
    --capture-sha256 a447ab2a3af86420ec642f9cb80ec953b4b14ecb3e5e96053186eeecd5df66c9
PRISM_IMOLA_DEV="$dev" PRISM_IMOLA_P62="$work" PRISM_CCNR_CAPTURES="$work" \
    python -m unittest -v tests.test_avcam_imola_picture
```

Both Python versions and extractions reproduced all six new reports
byte for byte. The original E1300028 report format and checksums are
unchanged when the new option is omitted. No firmware, virtual card,
raw trace or image bytes are included.
