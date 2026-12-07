# E0825 — ILCE-7RM4A 1.13 in QEMU: the panel is black while a movie records because the CCNR model writes no frame, and stays black after stop because the thumbnail's DGI fill was refused; both models fixed

Date: 2026-12-03. Offline only: QEMU on a Linux host, boot inputs built from the public 1.13
updater (E0812). The updater was read as data and never executed. No camera was involved.
Resolves the two movie limits of E0823 ("the live view is black while recording", "after a
recording the screen stays black").

Labels: [C] confirmed by a run receipt, register dump, disassembly or test, [I] inference, [A]
assumption.

## 0. Short answer

1. **[C] During recording the panel shows frames nobody writes.**
   - When MOVIE is pressed, VPH ch51 (the panel YUV layer) switches from the still live-view
     buffers to six luma planes of 1920 × 1080 at pitch 1920 (four from `0x1ddc2000` and two
     from `0x1edc2000`, stride `0x1fa400` = 1920 × 1080), with `en144 = 0x1000233`. The layer
     is on.
   - Two of those planes, read with QMP `pmemsave` during recording, were all zero.
   - [C] Their addresses reach only one register: `0xF38504A4` of the CCNR engine
     (`0xF3850000`, IRQ 74), written once per frame. A plugin watched every MMIO store whose
     value fell in `0x1dd00000..0x1f200000`; no AIF channel was programmed with them.
   - The CCNR model completed each kick but wrote nothing.
2. **[C] After stop the firmware waits on the movie thumbnail.**
   - Stop starts `MSG_ID_SDF_RESIZE_ROTATE`. Its first step is a DGI fill (op `0x1300`) on SA1
     (ZMA1): 1280 × 720 at pitch 1920, colour `0x10801080` (UYVY video-range black).
   - The SA model accepted only colour `0x00800080`, the value E0650 saw on the ILCE-6400, so it
     refused the fill (`cxd90014-sa1: unsupported DGI op 0x1300`).
   - av-cam logged `dgi_jpeg_common_wait_safin` (`jpegErr 0x24`) and
     `SDF_INTRA_ERR_TIMEOUT`, and never returned to shooting. In ml1 it was still black 900 s
     (wall) after stop, at guest uptime 172 s.
3. **Changes (QEMU models).**
   - The CCNR model, when the machine has a `liveview-source`, writes the test image's luma
     into the plane at `+0x4A4`, using `+0x24/+0x28/+0x2C` for width, height and pitch.
     - It does this only for a DRAM plane with a sane geometry.
     - The still-capture strips (pitch 0, output in SRAM `0xFF020020`) are left alone.
   - The DGI fill writes the colour its descriptor gives at `+0x68`.
4. **[C] Result on `sony-a7rm4a` with the E0823 movie recipe:**
   - The panel shows the bars, with the movie OSD, while recording.
   - 20 s (wall) after stop the camera is back in still live view, without the drive-mode and
     focus-area icons yet; from the 60 s check on the OSD is complete. It stays there through
     the 900 s check.
   - The clip and its XML are written and decode cleanly.
   - `THMBNL/C0001T01.JPG` (1280 × 720) is written. Its colours are wrong (sec. 5).
   - A still JPEG differs from the E0823 runs only in header bytes that already differ between
     those runs.

## 1. Inputs and tools

| item | value |
| --- | --- |
| recipe | E0823 movie recipe: E0820 still recipe + `MOVIE_CODEC_HLE CODEC_LIMITS`, the F01 set, `NFC_RFDET_IDLE=1`, `-global sd-card.speed-class=10`; `LIVEVIEW_SOURCE=bars` |
| builds | `98269e3d` (`main` `d2eadce5` + E0822, the E0823 build) for the diagnosis; `ccnr-wip1` = `main` `d2eadce5` + the CCNR change; `ccnr-wip2` = `ccnr-wip1` + the DGI fill change; final = this branch (`#1185`'s head `401b6795` + both changes). E0822 changes only the FE AIF cRAW2 fill, which a movie does not use. |
| av-cam | 1.13 `av-cam.bin` from the run directory, loaded at `0x635c6000` |
| new plugins | `emulators/qemu-a6400/tools/mmio_value_watch.c` (MMIO stores whose value lies in a range) and `avcam_logger_trace.c` (av-cam logger format strings at `0x63982008` and `0x63c663d0`), both passive |

## 2. Diagnosis [C]

**VPH.** These are the model's own `[VPH]` lines and QMP `xp` of `0xF3440140`.

| phase | ch51 base | lb / skip / lines | en144 | ch53 (OSD) base |
| --- | --- | --- | --- | --- |
| live view (still) | `0x22c00000` / `0x23000000` | `0x340 / 0x300 / 1066` | `0x1000233` | `0x22b1d000` |
| recording, and after stop (before the fix) | cycles over `0x1ddc2000`, `0x1dfbc400`, `0x1e1b6800`, `0x1e3b0c00`, `0x1edc2000`, `0x1efbc400` | `0x400 / 0x380 / 1080` | `0x1000233` | `0xFE33A000` |

The display was on throughout. Before the fix the firmware never switched back after stop.

**CCNR registers during recording.** QMP `xp /2048wx 0xF3850000` (run mc2) gave, among others:

| offset | value | reading |
| --- | --- | --- |
| `+0x24 / +0x28 / +0x2C` | `0x780 / 0x438 / 0x780` | output 1920 × 1080, pitch 1920 [I] |
| `+0x4A4` | the six planes in turn | output luma plane [C: same addresses as VPH ch51] |
| `+0x418 / +0x428` | `0xFE060000` / `0xFE073B00`, swapping | input strips in SRAM [I] |
| `+0x420 / +0x42C / +0x450` | `0x1f1b6800` / `0x1f33ac00`, swapping | two alternating frames, probably the NR reference [I] |

In still live view every CCNR register reads 0; the engine is kicked only while recording and,
with another layout, during a still capture.

**Still capture uses the same engine differently.** In run cj1 the 16 logged kicks had width
40 to 72, height 6336, pitch 0 and output `0xFF020020` (SRAM).

**After stop.** The `avcam_logger_trace` run cl1 (before the fill fix) printed, after the
RecMedia regeneration:

```
[SDF][RCV]  MSG ID: MSG_ID_SDF_RESIZE_ROTATE REQ ID: 518
[SDF] transStart : 867 , offset : 1 , vfc : 866
[jpg][err] src/dgi_jpeg_common.c(682): dgi_jpeg_common_wait_safin   jpegErr 0x24
[jpg][err] src/dgi_jpeg_close.c(213): dgi_jpeg_close_tskproc_sa_ack  saDrvErr 5
[SDF] CMP: MSG_ID_SDF_RESIZE_ROTATE REQ ID:518
[SDF][ERROR] SDF_INTRA_ERR_TIMEOUT
```

With `-d unimp` (runs cu1 and cd1), SA1 boots after stop and then refuses op `0x1300` with
descriptor `0x17f00180`. The descriptor, saved with `pmemsave` after stop, is:

| offset | value |
| --- | --- |
| `+0x18 / +0x1C / +0x20` | 1280 / 720 / 1920 (width, height, pitch) |
| `+0x44` | `0x1b200000` (destination) |
| `+0x5C` | `0x17f00580` (report) |
| `+0x68` | `0x10801080` (colour) |
| `+0x110 / +0x118 / +0x120 / +0x124` | 1 / `0x1b200000` / `0x003fc001` / `0x1b200000` |

All other words are 0. Every check of the model passes except the colour. E0650 binds `+0x68`
to the native colour setter.

## 3. Changes

- `cxd90045_cam.c`, CCNR: `ccnr_fill_output()` on each kick.
  - It writes the luma of the machine's `liveview-source` to `+0x4A4` with the `+0x24/+0x28/
    +0x2C` geometry, rendered once per size.
  - It acts only for width and height 16..4096, pitch ≥ width, and a plane inside DRAM
    `0x04800000..0x40000000`. Otherwise, and with no source, the engine writes nothing, as
    before.
  - It prints the first 16 kicks' layouts (`[CCNR]`).
- `sony_a6400.c` passes the live-view source to both CCNR units.
- `cxd90014_sa.c`, DGI fill: the colour check is removed; the fill writes `+0x68`. The other
  checks of the descriptor are unchanged.
- Tests in `tests/test_qemu_liveview.py`:
  - `test_ccnr_writes_liveview_source_luma_to_programmed_plane`: the bars' luma reaches the
    plane, and padding is left alone.
  - `test_ccnr_leaves_still_strip_layout_alone`: the pitch-0 layout writes nothing, and the
    kick still completes.
  - `test_zma1_fill_writes_descriptor_colour`: black over a 2D sub-rectangle, and nothing
    outside it. It needs `A6400_ZMA1_STARTUP_SIDECAR`.
  - The new tests fail on build `98269e3d` and pass on the final build.

## 4. Runs with the change [C]

cs1 and cu2 ran on `ccnr-wip2`, cs2 on the final build.

| run | plan | result |
| --- | --- | --- |
| cs1 | movie, then 900 s | bars and OSD while recording; back in still live view at the first check after stop (20 s wall; drive-mode and focus-area icons not yet drawn) and with the complete OSD at 60/180/360/600/900 s; `SDF_INTRA_ERR_TIMEOUT` 0 times; no Oops; `C0001.MP4` (8,392,146 B, 60 video samples, 1920 × 1080 59.94p; 59 frames decoded with 0 errors, the first sample has a negative PTS as in E0823), `C0001M01.XML`, `THMBNL/C0001T01.JPG` |
| cu2 | movie with `-d unimp` | thumbnail: fill ok, VFX copy, `jpeg_encode op=0x1400` 1280 × 720 from `0x1b200000` ok (64,818 B entropy-coded data), then a 160 × 120 encode |
| cs2 | as cs1, on the final stacked build | screens identical to cs1's while recording and at 360/600/900 s; at the other checks, including the card screen before recording, only OSD items differ (exposure readouts, the stabiliser warning), and the picture is the same; back in still live view at the first check; `C0001.MP4` 8,392,146 B, 59 frames decoded with 0 errors; `C0001T01.JPG` byte-identical to cs1's |

The still run cj1 (`ccnr-wip1`) wrote a `DSC00001.JPG` of the same size as the 15 E0823
double-press runs (1,540,673 B, 9504 × 6336 + MPF 1616 × 1080). It differs from E0823 db15 in
47 bytes, all at or before `0x9818`. Those 15 files already differ from one another at 67
positions (dates and MakerNote fields), and every one of the 47 is among them.

### 4.1 Regression runs

Builds: `ccnr-wip2` (`main` `d2eadce5` + this change) and the final build (`#1185`'s head
`401b6795` + this change, the branch this record is on).

| run | body, build | flow | result |
| --- | --- | --- | --- |
| fj1 | ILCE-7RM4A, `ccnr-wip2` | still JPEG (E0820) | `DSC00001.JPG` 1,540,673 B, 9504 × 6336; 49 bytes differ from db15, all at positions that already vary between the 15 E0823 runs |
| fp2 | ILCE-7RM4A, final | playback of fj1's card | the shot is shown as in E0823 pb5; the screens differ only in the shot data (pb5's card held two shots) |
| fp3 | ILCE-7RM4A, final | playback of cs1's card | the clip is listed as `C0001` with its thumbnail (the colours of sec. 5) |
| e25-movie3 / e25-movie-base3 | ILCE-6400 2.00, final / `98269e3d` | stock `run_movie_flow`, 30 s recording, 150 s after stop | final: `C0001.MP4` with 90 video samples, `C0001T01.JPG` 73,597 B, still live view after stop; baseline: no clip |
| e25-cap3 / e25-cap-base3 | ILCE-6400 2.00, final / `98269e3d` | still JPEG (E0821 `CAIF_CAPTURE_SYNC=1` recipe) | both `DSC00001.JPG` 6000 × 4000, 819,200 B; 96 bytes differ, all at or before `0x9872`, ahead of the first SOS (`0x9ab3`): metadata only, the image data is identical |

The ILCE-6400 movie flow depends on host load, because its waits are wall-clock times. Earlier
attempts with the stock waits (15 s recording, 20 s after stop):

| runs | QEMU instances on the host | final | baseline |
| --- | --- | --- | --- |
| e25-movie, e25-movie-base | 5 for the final run, 2 for the baseline run | `C0001.MP4` of 0 B: recording had not started at the 15 s screenshot and was still on at the stop screenshot | 30 video samples; the panel is uniform green while recording |
| e25-movie2, e25-movie-base2 | 2, side by side | `C0001.MP4` of 0 B | no clip |

With the stock flow the photo also failed on both builds (`e25-cap2`, `e25-cap-base2`: no new
JPEG), so the photo pair above uses the E0821 recipe. These runs show that the change does not
stop the ILCE-6400 movie; they do not compare the two builds' reliability.

No run on any build logged a kernel Oops.

## 5. Limits

- **The thumbnail's colours are wrong.**
  - The thumbnail source (`0x1b200000`) is written by the VFX AIF (`0xF30A1000`) DRAM-to-DRAM
    copy from a movie plane: 1472 + 512 bytes per line to 1920 + 640, and 1080 lines to 720.
  - The firmware reads the plane at 1 byte per pixel and writes UYVY at 2 bytes per pixel.
  - The copy model moves bytes as they are, so luma lands in the chroma positions: the
    JPEG decodes as magenta and green bars.
  - [I] The VFX converts luma (and chroma from a place not identified) to UYVY. Not modelled
    here.
- **Luma only.** The CCNR model writes luma only. Where the movie frames' chroma lives is not
  known, and the CCNR's own input and reference frames are not modelled.
- **Width shown.** As in still live view, the panel shows the first `lb` bytes of each line:
  in movie mode 1024 of 1920 columns (VPH ch51 `lb = 0x400`, `skip = 0x380`), so about half
  of the bars. The VPH model's crop is unchanged here.
- **No real image.** The movie's video samples are still the codec model's synthetic stream.
  The plane is the panel's and, presumably, the encoder's input, but the codec HLE does not
  read it.
- **Same layout assumed.** The fill is applied to any CCNR kick with a DRAM plane. Only the
  ILCE-7RM4A movie and still layouts and the ILCE-6400 movie layout were observed.
- **ILCE-6400 panel colours.**
  - The ILCE-6400 2.00 movie programs the CCNR the same way (1920 × 1080, pitch 1920, five
    planes, here ten from `0x27000000` at stride `0x1fa400`).
  - Its VPH ch51 uses `lb = 0x780`, `skip = 0`, and the VPH model treats a line of 1280 bytes
    or more with no size register as UYVY.
  - So the panel shows the bars as magenta and green while recording. Before this change it
    showed a uniform green: an all-zero plane read as UYVY.
  - Playback layers really are UYVY with similar line lengths (`lb = 0x680`, `0xb80` on the
    ILCE-7RM4A). The register that tells the formats apart was not found, so the VPH model is
    not changed here.
