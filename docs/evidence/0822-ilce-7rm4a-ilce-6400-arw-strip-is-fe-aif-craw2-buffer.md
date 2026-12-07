# E0822 — ILCE-7RM4A 1.13 and ILCE-6400 2.00 in QEMU: the ARW strip is the FE AIF cRAW2 buffer; the model now fills it with cRAW2 colour bars and both bodies write ARWs that decode to them

Date: 2026-12-03. Offline only: QEMU on a Linux host, boot inputs built from the public
ILCE-7RM4A 1.13 (E0812, E0820) and ILCE-6400 2.00 (E0665, E0821) updaters. The updaters were
read as data and never executed. No camera, physical SD card or USB device was involved.
Follows [E0820](0820-ilce-7rm4a-shutter-press-writes-jpeg-to-card.md) (JPEG to card on the
ILCE-7RM4A) and [E0821](0821-ilce-6400-f01-osal-uipc-oops-from-caif-frame-lengths.md)
(CAIF frame padding); builds on #1164.

Labels: [C] confirmed by a run receipt, disassembly or test, [I] inference, [A] assumption.

## 0. Short answer

1. **[C] Before this change both bodies wrote an ARW whose image was garbage.** RAW+JPEG
   captures wrote a well-formed ARW 2.3 (`Compression` 32767, cRAW2) next to the JPG, but
   LibRaw decoded the strip to noise:
   - ILCE-7RM4A, 9600 x 6376: 45 distinct values, maximum 4320 of 16380 (m1, r2);
   - ILCE-6400, 6048 x 4024: 54 distinct values, maximum 11092 (ar1, ar2).
   E0789/C216 checked that the ARW is written and has the right geometry, not its pixels.
2. **[C] The strip is the buffer the FE AIF still channels write, at 1 byte per pixel.** The
   firmware stores as the ARW strip a cRAW2 buffer whose row pitch is the RAW width
   (1 MiB-aligned base):

   | body | RAW | buffer | channels armed on it (base offset, bytes per line, pitch, lines) |
   | --- | --- | --- | --- |
   | ILCE-6400 2.00 | 6048 x 4024 | `0x96000000` | whole frame (0, 6048, 6048, 4024); stripes (0, 2208), (0x800, 2272), (0x1060, 1856), pitch 6048, 4024 lines; every 3rd row (0, 6048, 18144, 1342) |
   | ILCE-7RM4A 1.13 | 9600 x 6376 | `0x8EC00000` | halves (0, 4864) and (0x12A0, 4832), pitch 9600, 6376 lines; stripes (0x18C0, 2240), (0x2100, 1120), pitch 9600; every 5th row (0x1260, 4928, 48000, 1276) |

   The ILCE-7RM4A arms the same two halves on a second buffer, `0x8B000000`; what the firmware
   uses it for was not identified. The strip size in the ARW is exactly width x height
   (6048 x 4024 = 24,337,152 B; 9600 x 6376 = 61,209,600 B).
3. **[C] The model wrote 16-bit Bayer values there, per channel.** `aif_fill_bayer_if_still`
   wrote 14-bit RGGB bars at 2 bytes per pixel, spread across each channel's own line rather
   than across the frame, and skipped channels with more than 6000 lines. On the ILCE-7RM4A
   that left the 6376-line channels unwritten and overwrote every 5th row with 16-bit data; on
   the ILCE-6400 every channel with at least 2048 bytes per line (all but the 1856-byte stripe)
   wrote 16-bit data into a 1 B/px buffer. A cRAW2 decoder reads either as noise.
4. **[C] RCRAW CompressRaw is not on this path.** The model's `0xF3030000` RCRAW/IDT block
   (CompressRaw `cmd 0x6000x`, C216) executed no command at all during a RAW+JPEG capture on
   either body (debug build logging every command it executes: ILCE-7RM4A rd1, ILCE-6400 ar2;
   0 commands, while the same runs logged the FE AIF still channels).
5. **[C] Change:** at each frame event, before filling, the FE AIF model records the frame of
   each 1 MiB-aligned buffer from the event's still channels that can define one (pitch a
   multiple of 32 within 2048..16384 B, 1000..8192 lines of at least 2048 B): the one with the
   most lines, then the smallest pitch, so the whole frame or a half rather than an every-m-th-row
   channel. Width = pitch. Every still channel that starts inside a recorded frame is then filled
   **by address** from one cRAW2 image of eight colour bars (RGGB, black 512, bar level 12116),
   in any channel order. A new frame drops older recorded frames that overlap it. A channel
   whose line runs past the end of a frame row (the ILCE-7RM4A every-5th-row channel, which ends
   32 bytes into the next row) gets the bytes of the next row; nothing is written past the end
   of the frame. Other channels keep the old fill. The cRAW2
   encoder now takes 11-bit codes and maps levels through the tone curve the firmware writes
   (tag `0x7010`), and CompressRaw uses the same encoder.
6. **[C] Result:** RAW+JPEG on both bodies writes an ARW that LibRaw 0.22.2 decodes to the
   eight bars, every pixel 512 or 12116, all rows of the same parity identical. Developed,
   it shows the same eight bars in the same order as the camera's JPG (sec. 3). JPEG-only
   captures still work on both bodies.

## 1. Inputs, build and tools

| item | value |
| --- | --- |
| repository | runs of sec. 3-4: `qemu/a6400-caif-frame-pad` (#1164) `2294e61e` + this change; re-run of sec. 3.1: `main` `d2eadce5` (after #1164 merged) + this change |
| ILCE-7RM4A boot inputs and recipe | as E0820 (`CAIF_CAPTURE_SYNC=1`, IIF1 model, PCIe card reader). For the runs v1–v9 the inputs were rebuilt from the updater (`545fdf6c…`) with `qemu_packaged_inputs --body ilce_7rm4a`; `emmc.img` `9fb95b07…`, `idt_cam.bin` `45ffdff1…`, `setting.tar` `26881c8b…` and both sub-micro frame files equal E0812 |
| ILCE-6400 boot inputs and flow | as E0821 (`build_wbi_env`, `NFC_RFDET_IDLE=1`); RAW+JPEG through the stock menu (File Format), as E0789 |
| `qemu-system-arm` before | #1164 `e1568cb70de967ba…` (m1, r2, ILCE-7RM4A); debug builds of the same sources that only add logging of FE AIF channel setup and RCRAW commands (r3, r4, rd1 on the ILCE-7RM4A; ar1, ar2 on the ILCE-6400) |
| `qemu-system-arm` this change | `84c59738c644e99c…`, 103,725,808 B (final runs, sec. 3); on `main` `d2eadce5`: `98269e3d…` (sec. 3.1), with `main` alone `cc42d6a0…`; intermediate builds sec. 4 |
| decoder | rawpy 0.28.0 / LibRaw 0.22.2 (`raw_image`, `postprocess` with unit white balance) |

Every capture: fresh 4 GiB FAT32 card image (`qemu_media create-sdhc`, one qcow2 overlay per
run), boot, card inserted at the shooting screen, File Format set to RAW+JPEG in the stock menu,
half press then full press, files checked after QEMU exited. `-icount shift=0,sleep=on`
throughout.

The local directory holding the earlier ILCE-7RM4A inputs, runs and debug builds was deleted
during this work to free disk space. The ILCE-7RM4A numbers in sec. 0, 2 and 4 were read from
those runs before the deletion; their serial logs and cards are no longer available. The final
ILCE-7RM4A runs were repeated on rebuilt inputs (above). The ILCE-6400 runs are unaffected.

The tone curve: both bodies' ARWs carry `0x7010` = 8000, 10400, 12900, 14100, black 512 (all four
channels), white 16380, CFA RGGB. A decoder maps 11-bit code p to curve[2p]: knees at
2000, 2600, 3225, 3525, 4095 with slopes 1, 2, 4, 8, 16 [C, LibRaw `tone_curve` of rf3 and
arf3]. A Python prototype of the encoder, spliced into an ARW the emulated camera wrote,
decoded through LibRaw to the intended levels before the C change was written.

## 2. Mechanism [C]

Channel setup was logged at the point where the model fills still channels (base, bytes per
line `lb`, skip, lines; pitch = lb + skip). The table in sec. 0 lists the still channels on the
RAW buffer; the rest are small (400 x 400 and 3-line channels, a channel at `0xFF000000` with
control bit `0x800`, which the model skips) and keep the old fill.

The cRAW2 layout (LibRaw `sony_arw2_load_raw`; dcraw stores the same values >> 2): each 16-byte
block holds 16 pixels of one colour (11-bit max and min, their 4-bit positions, 14 7-bit deltas
shifted by sh, where sh is the smallest value, at most 4, with max - min < 128 << sh); a
32-pixel span of a row is two blocks, even columns then odd. So a frame row of width W occupies
exactly W bytes and every 32-byte-aligned span of the buffer is self-contained. That is why the model can fill any channel by address:
the byte at frame offset F is byte F mod W of row F / W of one precomputed image.

The bar code is the first code reaching 75 % of 512..16380 (1898, level 12436), moved down to a
multiple of 16 codes above black's code 256: code 1888, level 12116. Blocks that span a bar
edge then encode both levels exactly whatever their shift. With the plain code such blocks
decoded to 12116 at the bar edges (sec. 4).

## 3. Runs with the final build [C]

RAW+JPEG (File Format set in the stock menu before the press):

| run | body | files | ARW: decoded values (pixels) | rows 0-1 vs. expected bars | JPG |
| --- | --- | --- | --- | --- | --- |
| v7 | ILCE-7RM4A | `DSC00001.JPG`, `DSC00001.ARW` (61,418,496 B) | 512: 30,604,800; 12116: 30,604,800 | 0 mismatches | 9504 x 6336, MPF 1616 x 1080, `ILCE-7RM4A v35.35`, 30 s, ISO 12800 |
| v8 | ILCE-7RM4A | same | same | 0 | same |
| arf10 | ILCE-6400 | `DSC00001.JPG` (819,200 B slot), `DSC00001.ARW` (24,546,048 B, strip 6048 x 4024) | 512: 12,168,576; 12116: 12,168,576 | 0 | 6000 x 4000, MPF 1616 x 1080, `ILCE-6400 v35.35`, 30 s, ISO 6400 |
| arf11 | ILCE-6400 | same | same | 0 | same |

In all four, every even row equals row 0 and every odd row equals row 1, over the whole frame,
and black is 512 on all four channels, white 16380. Developed by LibRaw (camera colour matrix,
unit white balance), the centre of each bar is, left to right, white, yellow, cyan, green,
magenta, red, blue, black. The camera's JPG has the same bars in the same order. The RGB values
differ because LibRaw applies the camera matrix to the RAW and the JPG is the ZMA1 fill.

JPEG only: ILCE-7RM4A v9 (E0820 plan, 6 min after the press) wrote `DSC00001.JPG` 9504 x 6336
with its MPF preview; ILCE-6400 ajy6 wrote `DSC00001.JPG` 6000 x 4000 and no ARW.

No guest kernel Oops in any of these six runs. Files were checked with a local script that
converts the card, copies `DCIM/100MSDCF` with mtools, decodes each JPG and its MPF frames with
Pillow and each ARW with LibRaw.

### 3.1 Re-run on `main` [C]

After #1164 was merged, `main` (`d2eadce5`) changed the CamPig, CamCore, FE and IMOLA models.
The change was rebased onto it without edits to its code and rebuilt (`98269e3d`). The same
checks as above gave the same results:

- ILCE-7RM4A RAW+JPEG w1, w2: ARW only 512 and 12116 (30,604,800 px each), 0 mismatches, rows
  of one parity identical, JPG 9504 x 6336 with MPF;
- ILCE-6400 RAW+JPEG arf12, arf13: ARW only 512 and 12116 (12,168,576 px each), 0 mismatches,
  rows of one parity identical, JPG 6000 x 4000 with MPF;
- JPEG only: ILCE-7RM4A w3 and ILCE-6400 ajy7 wrote the JPG and no ARW.

No guest Oops in these six runs. On all `tests/test_qemu_*` modules, `main` alone (`cc42d6a0`)
and `main` with this change fail the same 18 tests (sec. 5); `tests.test_qemu_craw2_bars`
passes.

## 4. Intermediate builds [C]

| build | change | runs | result |
| --- | --- | --- | --- |
| `82b9ed0fb49aa4ab` | frame by first channel, row-based fill, channels must fit in one row | rf1 (ILCE-7RM4A); arf1, arf2 (ILCE-6400) | ILCE-6400: bars, 512 and 12436 only. ILCE-7RM4A: bars, but 30,624 pixels at 0 and stray levels in columns 9570..9599 of every 5th row. The every-5th-row channel ends 32 bytes into the next row, so this build rejected it and it fell back to the old 16-bit fill [I: from the channel geometry; the by-address fill removed it] |
| `14c523313223de8f` | fill by address | rf3 (ILCE-7RM4A); arf3 (ILCE-6400) | 512, 12436 and, only within 32 px of a bar edge, 12116 (28 and 84 columns); all rows of the same parity identical; the developed ARW of rf3 shows the same bars as its JPG (9504 x 6336, `ILCE-7RM4A v35.35`) |
| `6607928f58e5c26e` | bar level 12116 | qtests only | new cRAW2 qtest passes |
| `a40fb165a3e88db5` | a channel at the buffer base redefines a frame already recorded for that buffer; review cleanups | rf4, rf5 (ILCE-7RM4A); arf4, arf5 (ILCE-6400); jq1, jq2, ajy3 (JPEG only) | RAW: only 512 and 12116, each exactly half the pixels (rf4/rf5: 30,604,800 each; arf4/arf5: 12,168,576 each), 0 mismatches against the expected bars in rows 0-1, all rows of one parity identical; JPG and JPEG-only as sec. 3. The frame was defined only by a channel that came before the others in channel order; the FE AIF test's case 4 fails here |
| `51907c24cdf9a232` | frames recorded for all channels of a frame event before filling (first eligible channel, replaced only by one at the buffer base) | v1, v2, v3 (ILCE-7RM4A, inputs rebuilt); arf6, arf7, ajy4 (ILCE-6400) | as sec. 3: only 512 and 12116, 0 mismatches, rows of one parity identical; JPGs and JPEG-only as sec. 3. An independent review found that a channel starting past the frame's first MiB missed the frame and that a channel with fewer lines at the buffer base could redefine it; the FE AIF tests now cover both and fail here |
| `20cd2868a9e609e1` | frame from the definer with the most lines (then the smallest pitch); lookup by address range; no write past the frame end; review cleanups | v4, v5, v6 (ILCE-7RM4A); arf8, arf9, ajy5 (ILCE-6400) | as sec. 3. A second review found that an older frame overlapping a newer one at another base could still be picked; the ILCE-6400 FE AIF test now covers it and fails here |
| `84c59738c644e99c` | a new frame drops older frames that overlap it | sec. 3 | final |

## 5. Tests

`tests/test_qemu_craw2_bars.py` (new) decodes with a decoder written from the published format
(LibRaw's `curve[p << 1]`) and the `0x7010` curve, not from the model. The FE AIF tests arm
channels on FE AIF unit 0 through qtest and pulse its frame input.

- `test_all_channels_fill_one_craw2_frame_by_address` uses the ILCE-7RM4A channels of sec. 0:
  1. The two halves and the every-5th-row channel fill the 9600 x 6376 frame. Rows 2, 5, 6,
     3001 and 6375 equal row 0 or row 1 byte for byte, and those rows decode to 512 and 12116
     only, with the right channels in the white and black bars. The 64 bytes after the frame
     are untouched.
  2. The every-5th-row channel alone restores the last 32 bytes of row 5 and the first 32 of
     row 6.
  3. A two-line channel at row 4000 (past the frame's first MiB) is filled from the same
     image.
  4. On a new buffer, the every-5th-row channel fills correctly when it comes before, in
     channel order, the channel that defines the frame.
- `test_ilce6400_channels_and_frame_choice` uses the ILCE-6400 stripes and every-3rd-row
  channel without the whole-frame one, plus an every-2nd-row channel at the buffer base. That
  channel is not a firmware channel; it could define a frame but has fewer lines. The frame
  must come out 6048 x 4024. Then a 6048 x 4024 frame defined 1 MiB into an older
  9600 x 6376 frame must replace it: its rows follow its own origin and width.
- `test_compress_raw_writes_decodable_rggb_bars` decodes rows 0 and 1 of the CompressRaw output
  and requires every pixel to be 512 or 12116 on the right channel per bar.

| build | FE AIF tests | CompressRaw test |
| --- | --- | --- |
| #1164 fill (debug build) | fail | fail (old encoder) |
| `82b9ed0f` | fail (case 1) | — |
| `14c52331` | — | fail |
| `a40fb165` | fail (case 4) | pass |
| `51907c24` | fail (case 3 and the ILCE-6400 test) | pass |
| `20cd2868` | fail (ILCE-6400 test, overlapping frames) | pass |
| `84c59738` (final) | pass | pass |

The builds before `51907c24` were run against the test as it was then (cases 1, 2 and 4; no
ILCE-6400 test). Those binaries were in the deleted directory (sec. 1).

On all `tests/test_qemu_*` modules the final build and the #1164 build fail the same 18 tests,
so this change adds no failures. Those 18 already fail with #1164 on this host:
`test_qemu_a6000_machine` (9; the `sony-a6000` machine is not built here), `test_qemu_sdio_card`
(5), `test_qemu_sdio_warm` (3) and `test_qemu_dwc3_composite` (1). `test_knowledge_map` passes.

## 6. Limits

- The image is synthetic: eight bars, no sensor model, no optics. The JPG is still filled by the
  ZMA1 path (E0820), not developed from this RAW; the two agree because both are the same bars.
- The geometry rule (1 MiB-aligned buffer, pitch 2048..16384, at least 1000 lines) is read from
  these two bodies; other bodies of the family may need it widened.
- The purpose of the ILCE-7RM4A buffer at `0x8B000000` is not known; it is filled the same way.
- CompressRaw keeps its 6000 x 4000 contract for the qtest; no capture issues it.
- A recorded frame stays until a later frame event redefines its buffer or its slot (4 slots)
  is reused. A still channel that starts inside it, in a later event without a defining
  channel, also gets cRAW2 data.
