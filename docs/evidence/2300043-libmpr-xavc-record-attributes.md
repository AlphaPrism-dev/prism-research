# E2300043 - How the ILCE-6400 recorder selects and rejects XAVC dimensions

2026-12-26. ILCE-6400 v2.00 official updater 00016147, ARM ELF VAs in
`libmpr.so`. [Issue #1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405),
[libmpr F02](../map/libmpr.md#f02), [U-13](../map/coverage.toml) **partial**.

**The first store to the recorder pair in this path is `0x7d8c60`.** The updater
compares the packed width **and height** before copying the attributes.
1920×1280 and 3840×2560 both reach error `0xb0810001`, source line `0x1a0`,
with neither dimension written. Their widths alone pass the later AVC check in
[E2300021](2300021-three-by-two-container-roundtrip.md). That explains how
independently supplied 3:2 entries can serialize despite an earlier rejection.

[E0753 §6](0753-a6400-open-gate-rec-format-id-contract-and-a12.md) located the
3840×2160 literal. [E9845](9845-libmpr-stock-recorder-geometry-handoff.md)
observed the downstream stock 1920×1080 reads. This replay connects the literal
to an actual decision, finds the upstream selector conversion and tests the
resulting records at the track, sample description and clip metadata calls.
It uses **separate original-code runs with explicit fixture handoffs**. No new
camera, USB, QEMU, sensor, hardware encoder or completed clip observation.

## Where the dimensions come from

The two startup paths use the same conversion. In 78 cases (13 definitions,
aspect inputs 0, 1 and 3, both paths), the target selects both the input
slot and the recorder line. The four-entry caller array places the target
two positions away from its numeric ID, modulo four. The fixture
uses Fea core state 3, target state 1, codec 6 and the original AviMMgr table.
ID 3 uses quality 12 (mode `0x31`) and ID 12 quality 29 (mode `0x3e`), both
with rate 3. Other rows use quality 14 (mode `0x34`) and rate 5.
All addresses below are offsets from the updater ELF base or from a named object.

| Original operation | Observed handoff |
| --- | --- |
| FeaIf setters `0x54a084`, `0x549fd8` | Definition and aspect land at core + target × `0x108` + `0x1668` and `0x1664`. Logging and bypass flags are clear. |
| Caller array | RecStart loads the target at `0x531b52`, EncStart at `0x532b6e`. Later, `0x531e56/0x531e5a` or `0x532d00/0x532d08` reads the same element and stores it in the local array at frame +`0x198` or +`0x17c`. Both calls reload that element. Every other local element keeps its marker. |
| FeaCore RecStart `0x531c24`, EncStart `0x532bbc` | Both call `0x537be4`. The real AviMMgr slots at `0xaf3708 + 0x18/+0x1c` return the receiver then 2, so the first query keeps the stored aspect. The local MovieRecParam starts at frame + `0x24` or +8, with aspect +`0x14` and definition +`0x18`. |
| RecStart BL `0x531e70 → 0x412118 → 0x3dec4c`, EncStart BL `0x532d24 → 0x412898 → 0x3debd0` | Original vtable `0x9d7f08` slot +`0x10` dispatches from `0x3decb0` or `0x3dec2e` to MovieRecorder::ConvMovieRecParam `0x3db644`. Destination is MovieRecorder + `0x44ec` or `0x4c1c` respectively, plus line × `0x1cc`. All neighboring lines retain their guards. |
| Converter `0x3db6f0..0x3db7bc` | The aspect is a separate word at +`0x18`. A 13-way switch at `0x3db70a` writes two u16 fields at +`0x1c/+0x1e`. Definition 13 and `0xffffffff` fail earlier with setter result 5. Aspect 5 passes the setter but marks the converted record invalid and leaves its aspect unwritten. |
| Line and XAVC manager | The original line call `0x3fafd6` passes line object +`0x60` through manager vtable `0x9db7f0` slot +`0x10` to `0x3e87c8`. Constructor `0x3e7b14` and writer lookup `0x3d7a28` execute. Loads `0x3e8838/0x3e883c` widen the pair into words +`0x10/+0x14` of the 88-byte SetWriteAttribute input. Aspect is at +`0xc`. The BL at `0x3e88fa` reaches `0x61f52c` with that writer. |
| XavcMovieWriterFilter, vtable `0xa72860` | Copy request at `0x61f55a` targets filter +`0x250`. Slots +`0x20` and +`0x60` pack the low halves at filter +`0x260/+0x264` into RecAttr +`0xc/+0xe`, and +`0x25c` into +`0x10`. Both calls (`0x61eca8`, `0x61ed82`) reach `0x93da6c` with identical 56-byte records. |
| XAVC sequence and stream | Sequence slot +`0x2b0` calls `0x936978 → 0x942e38`. Library slot +8 calls `0x921a58`. The M4MainRec slot +`0xf4` at `0x928cd0` compares stream against +`0x1a0`. Mismatch reports `0xb0100006` at line `0xb4`. Invalid video type wins first at `0xa7`. A match stores video type at +`0x19c` and reaches the MP4 facade via `0x921ada`. |

[E2932](2932-mixed-target-recording-setters.md) covers the setter batches.
[E2923](2923-encstart-media-aspect-override.md) varies supplied media query
outputs. Here the AviMMgr query runs without supplied results. The concrete
manager and filter selections come from [E9838](9838-libmpr-stock-xavc-muxer-ownership.md)
and [E9848](9848-libmpr-xavc-filter-handoff.md). The remaining object links are fixtures.

## Which pairs survive each decision

Each row shows the converter's output. The independently called
`MprLibCore::GetPictureSize` at `0x87f6ac` either returns 1 and writes that
pair or returns 0 and preserves both sentinels. Its results agree with
[E2921](2921-monitor-encoder-aspect-crosscheck.md). The last two columns are
the **video codec selectors at the NRT parser copy request** for the selected
quality, rate and profile fixtures. They are metadata values, not supported
camera modes. A dash means that stage was not entered after a setter rejection.

| ID | Width × height | GetPictureSize | SetRecAttribute | M4 main | M4 sub |
| ---: | --- | --- | --- | --- | --- |
| 0 | 1280×720 | yes | copied | 0 | 33 |
| 1 | 1440×1080 | yes | copied | reject | reject |
| 2 | 1920×1080 | yes | copied | 16 | 44 |
| 3 | 3840×2160 | yes | copied | 21 | reject |
| 4 | 4096×2160 | no | reject | — | — |
| 5 | 720×480 | yes | reject | — | — |
| 6 | 720×576 | yes | reject | — | — |
| 7 | 640×480 | yes | copied | reject | reject |
| 8 | 800×480 | yes | copied | reject | reject |
| 9 | 640×360 | yes | copied | reject | 28 |
| 10 | 720×512 | no | reject | — | — |
| 11 | 720×608 | no | reject | — | — |
| 12 | 480×270 | yes | copied | reject | 23 |

The MP4 facade reads its recorder pointer at +8 and calls
`mp4FileLib_Rec::SetRecAttribute` at `0x7e35a0 → 0x7d86ec`. The first
failing check selects the error line at `0x7d8c14 → 0x7e1f74`.

| RecAttr field | Accepted values | First error line |
| --- | --- | --- |
| +0 record mode | `0x10..0x18`, `0x20`, `0x30..0x36`, `0x38`, `0x3a`, `0x3e..0x3f`, `0xb3..0xc5` | `0x171` |
| +8 video type | 3, 15 | `0x17d` |
| +`0xc` packed pair | exactly the eight copied rows above | `0x1a0` |
| +`0x28` frame rate | 0, 2 through 9 | `0x1e4` |
| +`0x14` audio type | 1, 2, 3 | `0x1f1` |

The packed LE word is `(height << 16) | width`. Load `0x7d8d04` feeds the
first comparison at `0x7d8d08`, against 480×270. The seven remaining
comparisons at `0x7d8afc..0x7d8b30` include 800×480 via addition of
`0xa0` to the 640×480 constant. A match proceeds
to the rate switch. On success four original block stores at `0x7d8c60..0x7d8c6e`
copy all 56 bytes into recorder +`0x58`. The first writes the pair at +`0x64`,
the second writes the aspect at +`0x68`. The entire setter returns zero with
SP and callee-saved registers preserved. On failure neither store occurs.
The reporter is an explicit stop. An independent continuation at `0x7d8c18`
reloads `0xb0810001` from the image and returns it through the original saved
frame. The timing mirrors at +`0x98/+0x9c` and +`0xa8/+0xac` are still written.
A rejected setter need not leave the whole object unchanged.

All 2,252 additional setter cases matched, including crossed widths and
heights, adjacent sizes, both video types and competing errors. 87 copied.
The other 2,165 reached the five diagnostics in table order 219, 16, 1,907,
9 and 14 times. Both 1620×1080 and 3240×2160 also hit the pair error.

**Reusing a recorder.** In a separate sequence, a valid 1920×1080 rate-5
request sets timing +`0x90/+0xa0` to 60000/1001. A 1920×1280 rate-3 request
leaves it there. A 3840×2160 rate-3 request with invalid audio type 4
has already changed it to 30000/1001 at the audio error report. After
each rejection, GetRecAttribute still returns all 56 bytes of the earlier
1920×1080 request and the separate rate output is still 5. This demonstrates
why a field readback alone cannot identify the most recent attempted request.

## Track and sample description are separate decisions

For every copied size, all 40 record modes and nine rate selectors were
tested with video 3, audio 3, progressive picture 1, aspect 1 and media
`XAVC`. The two independent cuts use the same original recorder fields.
The track starts at `0x7d92a2` with an empty movie. The actual next-ID query
returns 1. The setup runs through `0x7d985a → 0x7eaa1c → 0x7f481c`.
The AVC cut at `0x7da770` has a separately supplied existing video track
and reference 1. It runs through `0x7dab30 → 0x7eabc4 → 0x7f52d4`. Both
use the original callback table initialized at `0x7e8b6c` and reach
`0x837f2a` before an external memory fill (92 or 36 bytes) on admitted
paths. No allocation, inserted entry or completed write is inferred.

| Size | Modes reaching the track memory request (hex) | Other modes |
| --- | --- | --- |
| 480×270 | 3e, 3f, b8, b9 | track diagnostic `0x611` |
| 640×360, 640×480, 800×480, 1440×1080 | all 40 | — |
| 1280×720 | 31, 33, 34, 3a, b4, bb | track diagnostic `0x4bb` |
| 1920×1080 | 10, 16, 17, 18, 31, 33, 34, 35, 3a, b4, bb | rates 4–7 give track `0x5b3`, others give `0x527` |
| 3840×2160 | 30, 31, 32, 33 | track diagnostic `0x5f8` |

Of 2,880 cases, 1,665 reached both requests. Another 1,070 reached only the
AVC request. The remaining 145 reached track diagnostic `0x527` and AVC
diagnostic `0x17f3`. All reported `0xb0810001`. For example 3840×2160
at mode `0x34` passes the pair and AVC checks but fails track setup.
The normalized matrix SHA-256 is
`692078ee6d74ee92692f612ff651710856cba8bed3d05142f7c554edb5dd4701`.

### Four 3:2 pairs through separate recorder fixtures

The setter rejected **all 1,440 requests** at line `0x1a0` across the same
40 modes and nine rates. Each run first assigned 1920×1080 with the same
mode and rate. After rejection the getter returned the previous record and
rate intact. The verifier never passes a rejected record to a later call.

A second, independent guest tests the narrower question of what each
template can represent. It starts with a valid 1920×1080 assignment to
initialize timing, then receives the four dimension bytes as fixture data
at recorder +`0x64`. No firmware code changes. Counts are per pair, out of
360 independent track and sample runs.

| Dimensions | Both memory requests | AVC request only | Neither |
| --- | ---: | ---: | ---: |
| 1920×1280 | 99 | 116 | 145 |
| 3840×2560 | 36 | 324 | 0 |
| 1620×1080 | 0 | 0 | 360 |
| 3240×2160 | 0 | 0 | 360 |

For the first two pairs the mode and rate restrictions reproduce the
1920 and 3840 rows above. Widths 1620 and 3240 reach the track reporter
from `0x7d9720` (line `0x616`) and AVC reporter from `0x7da80a` (line
`0x1760`), both with `0xb0810001`. The latter path writes the dimensions
into the template but leaves the next eight resolution bytes untouched.
The normalized independent results have SHA-256
`347f52d645026806c3e45765bf614ea4c1be0cb5aafb50207ca0e8c623c2e26d`.

## From a recorder profile to the clip XML inputs

The track code writes the unscaled pair at +`0x2308/+0x230a`. For
1440×1080 it also writes 4 and 3 at +`0x230c/+0x230e` and display halves
`1920,0,1080,0` at +`0x2354`. The AVC template still says 1440×1080.
At 640×480, switching aspect from 0 to 1 changes the template's vertical
resolution from 72 to 96, with the dimensions unchanged.

* The original call `0x7d9daa → 0x7ce72a` copies the track profile from
  +`0x22e8` to +`0xb8`, packing width high and height low at +`0xd8`.
  The `0x7dab42..0x7dab60` cut copies the sample resolution halves to +`0x227a`.
* The original getters at `0x7da2cc` and `0x7da440` return through the facade.
  GetRecAttribute returns all 56 original bytes. GetProfileInfoForRec writes
  the dimensions at profile +4/+6 and calls `0x7ce798` for aspect. It writes 1
  for 1920×1080 even with request aspect 0 or 3. At 640×480 it writes 0 for
  72/72 and 1 for 72/96. At 800×480 the profile aspect retains its sentinel.
* With those results at the CloseRecFile frame offsets +`0x3a8` and +`0x3e0`,
  the uninterrupted cut starting at `0x921e4c` dispatches slots +`0xdc/+0xe0`.
  M4MainRec (`0xb717d0`) calls `0x9282fc → 0x8fafb0`. Only 1280×720,
  1920×1080 and 3840×2160 reach its profile tables. A different pair reports
  `0xb0810001` at line `0x9c`. M4SubRec (`0xb72958`) calls
  `0x929a70 → 0x8fb0b0` and has a different set, shown above. Of the 1,665
  dual admissions, 189 reach the main video-record copy. These counts describe
  combinations of fixture inputs. The separate substream control supplies
  port 7 at owner +`0x1c8` to match the main method's constant.
* The original width and height stores at `0x921ec8/0x921ed0` and aspect
  conversion `0x921eda → 0x8fb3c0` populate video +`0x18/+0x1a/+0x1c`.
  Changing only capture rate to 24 gives 2398 and 5994 for capture and
  format respectively. An independent profile aspect 3 fails at line `0x1fa`.
  Database sequencer state 1 instead of 2 fails at line `0xf90` with `0xb0100006`.
* `0x921efc → 0x8fdc20 → 0x919160`, slot +`0x4c` to `0x90d6c4` and parser
  slot +`0x20` to `0x912e74` request a 32-byte copy to the record pointed
  to by parser +`0x1c`. The pre-existing destination stays untouched at the
  import. Using the source as a separate consumer input, cuts at `0x910848`,
  `0x910888` and `0x9108c8` reach decimal conversion with the same width and
  height and select the original `16:9` label. [E9840](9840-libmpr-original-clip-xml-video-layout.md)
  covers XML emission. This experiment stops before formatting the numbers.

## SPS and frame controls

FFmpeg/libx264 generated nine one-frame black controls in memory. Independent
host decoding reproduced every input byte. The table gives progressive 8-bit
4:2:0 macroblock extents and the SPS crop offsets in two-pixel units. Left
and top offsets are zero. Only the SPS NAL is supplied to the guest.

| Host visible dimensions | Macroblock extent | Right, bottom crop |
| --- | --- | --- |
| 1920×1080 | 1920×1088 | 0, 4 |
| 1920×1088 | 1920×1088 | 0, 0 |
| 1620×1080 | 1632×1088 | 6, 4 |
| 1920×1280 | 1920×1280 | 0, 0 |
| 3840×2160 | 3840×2160 | 0, 0 |
| 3840×2560 | 3840×2560 | 0, 0 |

For a fixed recorder request of 1920×1080, the saved AVC type selects
`0x94329a → 0x921468 → 0x7e3a4c`. The separate call at `0x7e3a7a` runs
`0x7dad3c` with selector zero and first-entry state. Recorder +`0xc0` is
`0x0164002a` from the track projection. The diagnostic loop reads every NAL
byte. The four Exp-Golomb reads in `0x7da608` use only byte offsets 4 and 5
in these controls. The original `0x7dae5a → 0x7da708` carries extension-present
1 and (chroma format, luma depth minus 8, chroma depth minus 8) = (1,0,0).
Three further 1920×1080 controls (4:2:0 10-bit, 4:2:2 8-bit, 4:2:2 10-bit)
change that tuple to (1,2,2), (2,0,0), (2,2,2). The separate template cut
uses those observed arguments. Its extension changes and its dimensions
remain 1920×1080 in every case. Null SPS or zero length reports line
`0xf55` and selector 1 reports `0xf99`, all with `0xb0810001`.

This isolates a first-entry metadata consumer. It establishes neither
acceptance of mismatched streams for recording nor any physical bit depth,
crop, sensor area or encoder support. [E9830](9830-libmpr-record-side-avc-stbl.md)
covers the separate list construction and sample table writer.

## Inputs and setup

The pinned file is 12,740,352 bytes, SHA-256
`40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`.
Use a locally extracted [updater](../ADDING_A_BIONZX_CAMERA.md#step-1--inspect-your-firmware-offline)
and the repository environment with Unicorn 2.1.4 and FFmpeg with libx264,
including 10-bit and 4:2:2. The [verifier](../../tools/research/libmpr_record_attributes.py)
rejects a missing or different file. From the repository root, set `DEV` and
`RECHECK_DEV` to the two unpacked `0700_part_image/dev` directories.

```sh
python -m tools.research.knowledge_map query "coded geometry"
python -m tools.research.libmpr_record_attributes --image "$DEV/nflasha15_unpacked/lib/libmpr.so"
python -m tools.research.libmpr_record_attributes --reverse --image "$RECHECK_DEV/nflasha15_unpacked/lib/libmpr.so"
python -m unittest discover -s tests -p 'test_libmpr_record_attributes.py' -v
```

On macOS arm64, Python 3.15.2 and FFmpeg 9.0.2, both extractions gave
byte-identical JSON (SHA-256 `e22cad47d3dfdeecc04a21c4c27b51cc1642b261d4f65a11d7d0255377b2d6b4`
with LF). Host encoder versions can change the SPS digests. Both runs
verify the normalized matrix and all nine frame controls independently.
Counts above are per pass. Each file runs at `0x02000000` and `0x06000000`
with and without the instruction witnesses and store observer. Only the
PLT and nonzero diagnostic stops remain in the control. Every invocation
has a 30,000-instruction cap. The image is read-only to the guest.
The loader applies `R_ARM_RELATIVE` and resolves no external calls.

**Fixture boundaries.** A shared disabled logger is constructed at
`0x7cb0a4`. FeaCore frame construction reaches external copies at
`0x531c9e/0x531d38` or `0x532c9e`. The actual MovieRecorderIf calls start
in separate windows starting at `0x531e30/0x532cf4` and reach the converter copy at
`0x3db8fa` after the dimension stores. The line-zero Multi copy sites
`0x401b0e/0x401bbe` and the BNI line transfer sites `0x3f0f48/0x3f0f78`
request `0x1cc` bytes. The asynchronous transfer between owners is unobserved.
The harness supplies the observed record to a BNI fixture and to the
separate line-manager input. It supplies the writer copy source to an
initialized filter. The two packers start after their clears at
`0x61ec40/0x61ed1c`. XAVC dispatch enters after the lock at `0x93dada`,
then at `0x942e5c` and `0x7e359c` after timer setup. No lock, timer, copy,
allocation, error reporter or I/O result is substituted. For the SPS route
the separate `0x7da72c` cut uses a fresh marked frame after the unresolved
16-byte fill. The track/profile and sample/profile copies are likewise
separate cuts after the omitted container work.

The first source fixture supplied different target and line IDs directly.
That reproduced the 78 counts, but missed the caller array loads. The
current run uses the same ID for both loads and executes the original
line stores. An earlier prediction limited to the eight accepted pairs
also missed the two unknown-width errors. A first independent template
fixture had no initialized timing and stopped at the `strcmp` import
`0x192d24`. The final independent runs start with a verified assignment.

An exploratory broad Unicorn memory-read hook changed the branch after
`0x723fd0`, yielding capture rate 0 instead of 30 for ID 12. That run
failed the packed-record comparison. The verifier observes the two SPS
load instructions directly and repeats the checks without those observers.
A separate initial post-report cut ran past its intended stop before the
epilogue. The final check uses the saved caller frame and actual return PC.
An initial SPS projection reused a caller stack as its local template. A
nested call overwrote the template and reached an unexpected diagnostic.
The verified projection uses disjoint frame and stack storage.

**Open.** Confirm the live selection and transfer of the same records across
all asynchronous and import boundaries, the captured-build `stbl` route,
and the physical encoder input, coded SPS, crop, track and XML in one closed
non-16:9 recording. No function grade, support status or delivery verdict changes.
