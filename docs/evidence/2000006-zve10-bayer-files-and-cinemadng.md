# E2000006 - ZV-E10 Bayer files and uncompressed CinemaDNG strips

2026-12-26. Host file formats, static source inspection and synthetic tests.

[E2000009](2000009-zve10-cinemadng-export-comparison.md) subsequently
ran the original and corrected host converters against identical
synthetic clips. Both declaration corrections passed in that comparison.

A packed strip can preserve every 12-bit code while its DNG header has two
independent declaration errors. In the inspected export layout the camera model
count excludes its terminating zero and the frame rate has an unsigned TIFF
type. Both can be tested without a camera or a running exporter.

## Source and scope

The source is the added-file diff of [PR #1651](https://github.com/AlphaPrism-dev/prism-research/pull/1651)
at `f1d49e1e9695312dec9e3be16a48783342e3941e`, still open at inspection.
The checker was developed separately on `c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`.
The Git blob prefixes below identify the added files, including their line
endings. Only the host file definitions and intended sample format were used.
No patch code ran. No recording pair was available in this checkout.

| Host source at the inspected revision | Blob | Evidence |
| --- | --- | --- |
| [Still extraction](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/extract_b5.py#L8-L16) and [save order](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/extract_b5.py#L49-L55) | `6b5ed7210` | Input shape, adjacent-row halves and save before display repair |
| [File writer](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/preview_rawusb.py#L216-L254) and [sidecar](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/preview_rawusb.py#L293-L309) | `281459773` | Concatenated frame bytes, written and dropped counts, dimensions, nominal rates and levels |
| [Sample packing](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/export_dng.py#L9-L33), [IFD](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/export_dng.py#L42-L112) and [clip loop](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/export_dng.py#L122-L143) | `480ff3767` | Input stride, shifts, types, lengths, offsets, rate rounding and numbered output |
| [Stated sample format and clip observations](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/docs/hardware/ZVE10_4K_12BIT_BAYER_USB3_SHOWCASE.md#L14-L30) | `d68df9e38` | Contributor's claim of 12-bit data shifted left by two, RGGB order and a matching exported frame |

The last row supplies the intended word layout. The contributor's measured
distribution and file match have no independent physical verification here.
The existing [Codec10 writer](../../tools/codec10/dng.py) builds 16-bit frames
for another input path. It does not compare the proposed packed strips to input words.

## File boundaries

For output row `y = 0..2159` of the separate still extraction, the first 1920
words come from columns 4160–6079 of input row `y + 1`. The next 1920 come from
columns 0–1919 of row `y + 2`. Thus one contiguous read of 7680 bytes starting at
`2 * ((y + 1) * 6080 + 4160)` gives the expected row. The 6080 × 2162 source
occupies 26,289,920 bytes and the plane 16,588,800. The checker compares the saved
plane directly, without filling missing blue samples as a preview might.

For a clip of width `w` and height `h`, each saved frame occupies `2wh` bytes.
The recorder counts chunks written and counts a full recording queue separately
as `dropped`. The exporter uses the integer quotient of file size by `2wh`,
ignores any remainder and stops on a short read. It does not use `frames` or
`dropped` to decide how many files to write. A complete prefix alone therefore
cannot establish that the saved clip and export have the same extent.
The exporter requires width and height but defaults missing shift, black level
and rate to 2, 512 and 24000/1001. It writes the RGGB tag directly. The checker
requires explicit declarations so a missing field or a different CFA cannot
pass through those defaults.

The movie declaration uses shift 2, black 512 and nominal 24000/1001 fps. The
alternate declaration uses shift 0, black 128 and 30 fps. There is a conditional
ambiguity in the latter path. The [alternate array description](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/stream_bayer_usb3.py#L20-L22)
and [preview conversion](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/stream_bayer_usb3.py#L130-L132)
describe 2016 × 574 words shifted by two. The [sidecar dimensions](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/preview_rawusb.py#L296-L308)
come from the [crop arguments](https://github.com/AlphaPrism-dev/prism-research/blob/f1d49e1e9695312dec9e3be16a48783342e3941e/research/zve10/research/device/zve10_ram_boot/preview_rawusb.py#L422-L449).
A 2,314,368-byte frame cannot satisfy a 16,588,800-byte default UHD declaration.
For a shifted word such as `0x1000`, a shift-zero 12-bit export would retain
zero while the shifted code is 1024. These are counterexamples for mismatched
inputs. Which bytes reached a particular recording remains unknown.

## Sample and metadata checks

For little-endian word `s` and shift `k`, the exporter's 12-bit masks retain
`(s >> k) & 0xfff`. An inverse can recover `s` exactly only if all bits outside
`0xfff << k` were zero. At shift 2, both `0x0001` and `0x4000` alias zero.
The 16-bit export copies the original words, even if they violate the claimed
12-bit input layout. The checker requires that layout for both depths.

As a fixed example, source bytes `f0 2a 8c 04` encode words `0x2af0` and
`0x048c`. Shift 2 gives `0xabc` and `0x123`, packed as `ab c1 23`. The reader
uses overlapping big-endian windows `0xabc1 >> 4` and `0xc123 & 0xfff`.
This agrees with [Adobe DNG 1.4, page 18](https://web.archive.org/web/20220130173101id_/https://www.adobe.com/content/dam/acom/en/products/photoshop/pdfs/dng_spec_1.4.0.0.pdf#page=18)
on non-byte sample packing even for an `II` TIFF. The checker requires even
width so a pair cannot straddle rows. The exporter groups the flattened array
in pairs and has no separate odd-width row handling.

| UHD case | Bytes per row | Strip bytes | File bytes | Black / white |
| --- | ---: | ---: | ---: | ---: |
| 16-bit words in `frames.raw` | 7680 | — | 16,588,800 per frame | 512 / 16380 in the shifted layout |
| Packed 12-bit DNG | 5760 | 12,441,600 | 12,442,080 | 128 / 4095 |
| Word-preserving 16-bit DNG | 7680 | 16,588,800 | 16,589,280 | 512 / 16380 |

The one IFD starts at 8. Its count, 27 twelve-byte entries and zero next-IFD
pointer end at `8 + 2 + 27 * 12 + 4 = 338`. Make, Model, UniqueCameraModel,
ColorMatrix1, AsShotNeutral and FrameRate start at 338, 344, 352, 364, 436
and 460 respectively. The last ratio ends at 468. Twelve padding bytes put
the strip at 480. These offsets describe this writer. [TIFF 6.0, pp. 13–16](https://pdfa.org/wp-content/uploads/2020/07/TIFF6.pdf#page=13)
defines the entry structure, word alignment and ASCII count.

- **UniqueCameraModel (50708).** At byte 230 the declared ASCII count is 11.
  Bytes 352–362 hold `Sony ZV-E10`. The NUL at 363 lies outside that count.
  [Adobe DNG 1.4, p. 23](https://web.archive.org/web/20220130173101id_/https://www.adobe.com/content/dam/acom/en/products/photoshop/pdfs/dng_spec_1.4.0.0.pdf#page=23)
  includes the NUL in the count, here 12. The next offset is unchanged.
- **FrameRate (51044).** Byte 324 begins type 5 (RATIONAL).
  [Adobe CinemaDNG 1.1, §5.7.3, p. 11](https://web.archive.org/web/20160630184712id_/http://wwwimages.adobe.com/www.adobe.com/content/dam/Adobe/en/devnet/cinemadng/pdfs/CinemaDNG_Format_Specification_v1_1.pdf#page=11)
  specifies one SRATIONAL (type 10) when this optional tag is present.
  Positive small numerator and denominator values occupy the same eight bytes
  in both types. The declaration still differs.
- **Nominal rate.** Rounding frames per second to thousandths gives 23976/1000.
  Its ratio to 24000/1001 is exactly 999999/1000000. The checker identifies
  that one-part-per-million difference separately from the type error.
  Neither a nominal rate nor a drop counter gives per-frame timing.

For an exporter targeting both movie depths, count the encoded model bytes
including the NUL, declare tag 51044 as type 10 and preserve the nominal
integer pair 24000/1001. Independent synthetic files with these declarations
differ from the predicted movie files at exactly four zero-based byte positions.
The first two changes fix the field declarations. The last two preserve the
nominal rate. They have no effect on the strip offset, file length or samples.

| Offset | Field | Predicted byte | Nominal fixture byte |
| ---: | --- | --- | --- |
| 230 | Model count | `0b` | `0c` |
| 324 | Rate type | `05` | `0a` |
| 460 | Numerator | `a8` | `c0` |
| 464 | Denominator | `e8` | `e9` |

These are comparisons of this particular little-endian layout. They do
not identify offsets in an arbitrary DNG file. The tool opens inputs read-only.

## Reproduction and limits

Run the [Rust checker and tests](../../tools/native/zve10-dng-check/README.md)
from the repository root. The test data are constructed locally. The first
command runs the eleven hermetic tests. The optional second command replays the
independent reader check with libtiff 4.7.2 tools already on the path.

```sh
cargo test --locked --offline --manifest-path tools/native/zve10-dng-check/Cargo.toml
cargo test --locked --offline --manifest-path tools/native/zve10-dng-check/Cargo.toml --test files libtiff_declarations -- --ignored
```

- All 16,777,216 ordered pairs round-tripped using an independent 24-bit
  concatenation and the two-window decoder. Of 65,536 possible source words,
  exactly 4096 round-tripped at each tested shift. A two-code fixture containing
  only 0 and 4095 also gives an OR mask of `0xfff`.
- A 3840 × 2160 fixture repeats the 4096-code ramp 2025 times. All 8,294,400
  samples match with either header declaration. The two erroneous declarations
  give exit 1 even on a pixel match. Flipping the last bit reports zero-based
  row 2159, column 3839. The small fixtures separate the two errors and test
  both shifts, both depths, nonzero reported drops and multiple frames.
- Negative controls include the still-image seam, partial and extra frames,
  discarded source bits, a stale DNG, mixed depths, damaged IFD fields,
  mismatched levels and rate, zero denominators and strip truncation or padding.
- As a separate local check, libtiff 4.7.2 `tiffdump` read counts/types
  `50708 ASCII 11` and `51044 RATIONAL 1` on a synthetic UHD file with the
  predicted declarations. `tiffinfo` warned that the model string did not end
  in a null byte and supplied one. The 12-byte, SRATIONAL controls had no
  such warning. A rounded decimal display can hide the difference in ratios.

These results cover file arithmetic, selected fields and byte equality only.
The checker does not assess physical CFA phase, effective sensor precision,
color calibration, capture continuity, decoder compatibility or complete DNG
or CinemaDNG conformance. The file checks require neither a device nor an emulator.
