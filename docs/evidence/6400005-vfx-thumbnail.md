# E6400005 — The second JPEG prevented return from a 4K movie

2026-12-27. ILCE-6400 v2.00 in F01 QEMU. The [4K30 audio
study](2300048-imola-4k-clock.md) had ten readable MP4s and no
thumbnails. The guest had already encoded a large JPEG in the cases
traced here. It was waiting for a second, smaller one.

**The 160×120 encode exceeded the remaining space by 94 bytes.**
The last resizer transfer determined whether the same encoder could
fit the same output descriptor. A model that averages 8×8 sample
groups reproduced the predicted 5,928-byte scan, including EOI.
The guest delivered the thumbnail and returned to the preview
resource. All observed byte counts describe synthetic QEMU images.

## What failed

The [15-boot ledger](manifests/6400005-vfx-thumbnail.csv) pins
inputs, closed-card observations and separate file reports. The
[observer table](manifests/6400005-movie-observers.csv) also covers
the [next open](6400006-imola-restart.md). A blank column is
unmeasured. The T-series uses the suffix `-30` for 4K30 and `-hd`
for HD60. Names are local to this experiment.

| Runs | VFX policy | 1280×720 scan | 160×120 scan | JPEG on card | Late resource and handle |
| --- | --- | ---: | ---: | ---: | --- |
| T1–T3, T5, T10 at 4K30 | point | 444,707 | 10,253 | absent | 0x39, 3 |
| T1–T3 at HD60 | point | 64,849 | 6,295 | 73,628 | 0x37, 4 |
| T4 at HD60 | area | 64,849 | 6,229 | 73,116 | 0x37, 4 |
| T4, T9 at 4K30 | area | 444,707 | 5,928 | 452,974 | 0x37, 4 |
| T6, M1, M3 at 4K30 without TCG | area | untraced | 5,928 | 452,974 | 0x37, 4 |
| M2 at 4K30 without TCG | point | untraced | incomplete | absent | 0x39, 3 |

Both MOVIE inputs preceded closed-card inspection. All 15 runs wrote
MP4 and XML, nine wrote a JPEG. All 900 coded pictures were decoded
with and without edit-list handling. Twelve runs with the movie clock
also allowed an exact comparison with the complete encoded PCM. T9,
T10 and M3 use the separate VFX change alone. They retain audio
duration errors. In M1 and M2 both 75-picture movies held all 120,120
stereo frames. Only M1 had a thumbnail.

The failure differs from the [historical fill predicate](https://github.com/AlphaPrism-dev/prism-research/pull/1656).
In T1–T5 the three fills completed. The two encode requests used mask
4 at `0x639f87d0`. In T2–T5 the original 24-byte submissions at
`0x639fb228` have Thumb callback `0x639faac9`, operation byte 0x14
and descriptor addresses `0x15ef8680` then `0x15ef8000`. The two
extra reads requested at `0x639fb1a2` did not yield descriptor bytes.
The register held a physical output address. They are unused. The
actual descriptor verification comes from independent paused reads.

- The first 4K JPEG has a completion. In T2, T3 and T5 the second
  encoder request has no callback before the observed timeout.
  At `0x639f87d4` r0 is −50. The logger at `0x639f884e` receives
  `jpegErr` and 0x24, and the outer result at `0x639fb234` is 0x24.
  The task observed `SDF_INTRA_ERR_TIMEOUT` at `0x636a2302`.
- T1, T2, T3 and T5 respectively entered the second wait in frames
  902, 1,029, 815 and 798. Each returned 300 VD intervals later.
  The independent T10 board returned after 292 intervals. This
  timing is not a hardware constant.
- With the area model both callbacks in T4 and T9 precede successful
  returns in the same VD interval. The corresponding uninstrumented
  samples in T6, M1 and M3 reached the new preview handle.

## The byte boundary

Read the 384-byte descriptor at guest PA `0x15ef8000` while recording.
Its SHA-256 is `8b6c839736e040159ea1b1cd3f915cfb32e7f4161e70cd9c70666d6779d0b5b3`.
The 0x1400 request uses ten 16-pixel MCU columns, height 120 and
pitch 160. The output starts at `0x1bcbf200` with limit 0x2800,
and the low seven bits at +4 specify offset 81. The available span
is 10,240 − 81 = 10,159. The larger enclosing extent is not the
per-operation limit.

I linked the build's `hw_misc_cxd90045_jpeg.c.o` against its existing
GLib. The source hash is
`afb1141fc6bd7d52bf865464879114b4dd02bed9a801efb27799cba31a371e15`.
Call `cxd90045_jpeg_encode_uyvy_ecs` on the first 38,400 bytes at
`0x11e53c00` with width 160, height 120, byte stride 320, 4:2:2
and DRI zero. Reverse the bytes within each word of descriptor
+0x80 and +0xc0 for the two 64-entry quantization tables. The return
includes the end marker. This reuses the emulator's encoder. It is
an independent input and span check, not an independent JPEG codec.

In the failing T2, T3, T5 and T10 cuts the first 10,159 encoded
bytes matched the entire available destination. The SA write had a
partial effect. The report at `0x15ef8500` read (0,1,0). The emulator
reported an unsupported request after its bounded write. No completion
or padding was added. The successful 4K reports read (0,1,6009).

The 1280×720 outer JPEG and its 160×120 Exif thumbnail both decode.
The embedded offset is 792 relative to the TIFF base at file byte 12.
The 589-byte header precedes the scan. Bytes 508 through the small
EOI equal the reported prefix of the guest's output, including the
last 81 header bytes. The two DQT payloads match the descriptor.
The IFD1 length includes padding after the small EOI. Searching for
the first EOI alone would misidentify the end of the outer image.

## Why averaging changes the result

In T3, VFX channel 0 reads `0x1e800000`, 720 rows of 2,560 active
bytes with 1,280 more skipped per row. Channel 1 writes
`0x11e54ec0`, 90 rows of 320 bytes. The destination starts 15 rows
into the small image. Both 15-row bands are the guest's UYVY black
fill. VFX0 and VFX1 occur at `0xf30a1000` and `0xf30b1000`.
Writes on the next page give 0x8000 at +0x18/+0x1c, 0x3800 at
+0x20/+0x24, 0x050002d0 at +0x28 and 0x00a0005a at +0x2c.
These are consistent with Q12 steps 8 and initial centers 3.5,
1280×720 in and 160×90 out.

The original model selected the top left UYVY pair. That calculation
reproduced all 28,800 active bytes in both T3 runs. The other
calculation averages eight rows and eight pairs for each chroma
component. The two Y samples cover the adjacent left and right
groups of eight pixels. Add 32 and divide the sum by 64 using
integer division. Before the changed model booted, this calculation
predicted 5,928 and 6,229 encoded bytes. Exactly 15,003 active bytes
differ between predictions for 4K30 and 5,775 for HD60. T4 matched
the area result on every byte. T5 restored point sampling on the
same executable and reproduced the 4K failure.

The [optional model](https://github.com/AlphaPrism-dev/emulators/pull/22)
selects only the measured AIF transfer geometry. Neither filter
coefficients nor rounding are claimed as physical. No JPEG parameter,
guest limit, firmware instruction or callback was changed.

## Inputs and setup

Use the [E2300045 setup](2300045-imola-gop-menu.md#inputs-and-setup),
the [VFX tree](https://github.com/AlphaPrism-dev/emulators/tree/5749df0eb2af990e4f451b1792040da387c34a8b)
and that checkout's overlay setup. For the combined experiment take
the [clock tree](https://github.com/AlphaPrism-dev/emulators/tree/572cbc865e7dda666945d19c9039827ebb8a63a3)
and apply only the VFX change to `hw/misc/cxd90045_cam.c` under the
ILCE-6400 overlay. That source has SHA-256
`64103c0ee77c1bf1582bee982cabb22a26d049f6f94072b0cf0908bf7adcb5c4`.
Build before running. Set `ALPHAPRISM_EMULATORS` to the emulator
repository root. Provide the reviewed local executable digest.

```sh
python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
    --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$work/vfx-area" \
    --mode 4k30 --gop-fidelity --thumbnail box8 --uhd-clock --hold 23 --settle 85
```

Repeat with `point` in a fresh directory. Omit `--uhd-clock` on the
VFX-only tree. Its launcher hash is
`44a044bfeb7526006641a43f03595fe32a3b30b11c43305dc34225309bd43341`.
The [QMP checks](../../tools/research/_qemu_vfx_thumbnail.py) verify
both properties, cut only fixed RAM windows and report both pixel
comparisons, the two resource rows and any embedded image. A missing
thumbnail stays absent, even with a valid MP4.

T1 uses the [fill sites](https://github.com/AlphaPrism-dev/prism-research/blob/63f5cc0c5b8408db418bdb9da94b4b36c4a94f1b/docs/evidence/manifests/6400003-fill.tsv)
after its first line. T2–T5, T9 and T10 add the
[seven encoder sites](manifests/6400005-jpeg-encode.tsv). Use
`tools.research.qemu_tcg_trace`, v7, ring 0, maximum 120,000
events, translated instruction VA, and `-d unimp -D` with a private
log. Use the most recent `vdpre` r0 for the frame. T runs use the
additional [E2300048 pauses](2300048-imola-4k-clock.md#controls-and-repeatability).
T1 uses the first 4K clock build. T2/T3 use the narrower format
checks. T4–T6 use the early area build, before the invalid-source
guard was moved ahead of channel selection. T9/T10 and M3 use the
independent VFX change. M1 and M2 combine that change with clock
commit `9201ed5`. The two M1/M2 receipts deliberately have no plugin.
All ledger and per-file analysis outputs reproduced in reverse order
under optimized Python 3.13.18 after Python 3.15.2.
