# E2800004 — DSC-ZV1 (ZV-1) 2.01: offline Unicorn-verified IMOLA 4:2:2 / 10-bit input contracts, `DmmConfig.bin` 4K pools, and `libmpr.so` `tkhd` DAR serializer

Date: 2027-01-01. Scope: **offline only** (static Thumb-2 disassembly + Cortex-A5 Thumb-2
Unicorn verification on unmodified `Update_DSCZV1V201.exe` extracted binaries). Zero
physical camera, USB, Wi-Fi, or SD card access.

## 0. What changes, in one paragraph

Offline analysis and Unicorn execution on `DSC-ZV1 2.01` `av-cam.bin` (`48db9510…`),
`libmpr.so` (`9560859c…`), and `DmmConfig.bin` (`9e9e53a7…`) establish three cross-body
contracts for ZV-1 Open Gate and 4:2:2 / 10-bit IMOLA encoding:

1. **`av-cam.bin` `create_imola_enc_start_param` (`0x63A15928`):** Stock `compress == 1`
   selects `InputFormat = 3` (8-bit 4:2:2 `APL0` 50% DPCM at `1.00 B/px`), while
   `compress == 0` with `chroma == 1` selects `InputFormat = 4` (8-bit 4:2:2) or `5`
   (10-bit 4:2:2 packed). The 26-byte `InputBufferWidth ×2` patch window (`E0822`) matches
   byte-for-byte at `VA 0x63A15928` (`PA 0x03A15928`) and passes Unicorn verification across
   all four `(compress, chroma, depth)` paths.
2. **`av-cam.bin` `sfmc_enc_codec_video` (`0x63691BE6`):** The stock `input_image_chroma = 0`
   hardwire (`00 23` before `str r3, [r4, #0x1c]`) sits at `VA 0x63691BE6` (`PA 0x03691BE6`)
   immediately after the `ldrb.w r3, [r1, #0x36]` depth check; patching `00 23 -> 01 23`
   outputs `chroma = 1` in Unicorn while preserving `depth` (`0` or `1`).
3. **`DmmConfig.bin` 4K `1.00 B/px` pools & `libmpr.so` `tkhd` serializer (`+0x00859EC8`):**
   `DmmConfig.bin` (`79,232 B`) contains eight `8,294,400 B` (`0x7E9000` = `3840×2160 × 1.00 B/px`)
   pool entries (clusters at `0x76cc..0x771c` and `0x8e78..0x8ea0`), matching the `InputFormat = 3`
   4K 4:2:2 frame size from [E0815](0815-a6400-cxd90045-10bit-pre-imola-donor-audit.md). In
   `libmpr.so`, the ISO/IEC 14496-12 `tkhd` serializer sits at `+0x00859EC8` with the identical
   12-byte PIC prologue (`2de9f04fb7b004af4ff00008`), `r5 = [r7, #0xF0]` track descriptor, and
   `[r5+0x5C]` / `[r5+0x60]` width/height layout as `ILCE-6400` (`E0893`).

## 1. Inputs

| file | bytes | SHA-256 |
| --- | ---: | --- |
| `nflasha3_unpacked/av-cam.bin` (`ORIL v4` @ `0x635C6000`) | 17,410,440 | `48db9510ba1ae2e21b68b2db932755de1e6b83c47f6be084e18eddacd85912aa` |
| `nflasha15_unpacked/lib/libmpr.so` | 13,016,964 | `9560859c777b2e238e3b86c5d84e5edb2be8c3e17222e84a9d5a7a90e2ec4be9` |
| `0800_appli/setting/DmmConfig.bin` | 79,232 | `9e9e53a789b20bdb7a648e10d99e11a299643811f181aa463f6a6f8aed74e3c7` |

## 2. IMOLA 4:2:2 / 10-bit input contracts (`av-cam.bin`)

### 2.1 `sfmc_enc_codec_video` (`VA 0x63691BE6`, `PA 0x03691BE6`)

Unmodified disassembly (`0x63691BDC..0x63691BE8`):

```armasm
0x63691bdc: 91f83630  ldrb.w r3, [r1, #0x36]   ; McAvcYcData + 0x36 (depth)
0x63691be0: 03b1      cbz    r3, #0x63691be4
0x63691be2: 0123      movs   r3, #1
0x63691be4: 6361      str    r3, [r4, #0x14]   ; depth_out
0x63691be6: 0023      movs   r3, #0            ; stock chroma=0 -> patch 01 23 (chroma=1)
0x63691be8: e361      str    r3, [r4, #0x1c]   ; chroma_out
```

Unicorn (`UC_ARCH_ARM | UC_MODE_THUMB`, `0x63691BDC..0x63691BEA`):
- `depth=0`: stock `(0, 0)` → patched `(0, 1)`
- `depth=1`: stock `(1, 0)` → patched `(1, 1)`

### 2.2 `create_imola_enc_start_param` (`VA 0x63A15928`, `PA 0x03A15928`)

The 26-byte stock window at `0x63A15928` matches [E0822](0822-ilce-7m3-hd-comp0-422-1080p-port-three-missing-imola-patches.md) verbatim:

```text
stock:   84f82060 84f82160 e361 0223 84f82260 84f82330 d5f8b077 002f
patched: 2662 d5f8b077 002f 08bf 5b00 e361 0223 84f82330 002f 00bf 00bf
```

Unicorn (`0x63A15924..0x63A15986`, reading `width` from `[r5+0x798]`, `depth` from `[r5+0x7AC]`,
`compress` from `[r5+0x7B0]`, `chroma` from `[r5+0x7B4]`, writing `InputBufferWidth` at `[r4+0x1C]`
and `InputFormat` at `[r4+0x50]`):

| case | stock `(InputBufferWidth, InputFormat)` | patched `(InputBufferWidth, InputFormat)` |
| --- | --- | --- |
| 4K `APL0` DPCM (`w=3840, comp=1, ch=0, d=0`) | `(3840, 3)` | `(3840, 3)` |
| 1080p uncomp 4:2:2 8-bit (`w=1920, comp=0, ch=1, d=0`) | `(1920, 4)` | `(3840, 4)` |
| 1080p uncomp 4:2:2 10-bit (`w=1920, comp=0, ch=1, d=1`) | `(1920, 5)` | `(3840, 5)` |
| 1080p uncomp 4:2:0 8-bit (`w=1920, comp=0, ch=0, d=0`) | `(1920, 6)` | `(3840, 6)` |

As documented in [E0815](0815-a6400-cxd90045-10bit-pre-imola-donor-audit.md) and
[E0824](0824-ilce-7m3-10bit-internal-video-is-architectural-8bit-yc-sizer.md), the pre-IMOLA
`CXD90045` YC pipeline is 8-bit; `InputFormat = 3` carries 8-bit 4:2:2 at `1.00 B/px` (`8,294,400 B`
at `3840×2160`), which matches the eight `0x7E9000` (`8,294,400 B`) entries in ZV-1 `DmmConfig.bin`
(`0x76cc..0x771c` and `0x8e78..0x8ea0`). Any future claim of true `>8-bit` pre-IMOLA precision
still requires uncompressed pre-IMOLA DRAM validation via `tools/research/verify_10bit_lsb.py`.

## 3. `libmpr.so` `tkhd` DAR serializer (`+0x00859EC8`)

Static Thumb-2 disassembly of `libmpr.so` (`9560859c…`) locates a unique match for the
12-byte PIC prologue `2de9f04fb7b004af4ff00008` at file/VA offset **`+0x00859EC8`**:

- `0x00859EDA`: `ldr.w r5, [r7, #0xF0]` loads the track descriptor pointer `desc`.
- `0x00859F06..0x00859F16`: copies `0x60` bytes from `desc + 8` into `[r7 + 0x00 .. r7 + 0x5F]`,
  placing `[desc + 0x5C]` (fixed-point 16.16 width) at `[r7 + 0x54]` and `[desc + 0x60]`
  (fixed-point 16.16 height) at `[r7 + 0x58]`.
- `0x00859FE0..0x0085A11A`: serializes the ISO/IEC 14496-12 `tkhd` box fields in big-endian,
  matching `ILCE-6400` `+0x827B24` / `+0x836FA4` ([E0893](0893-a6400-opengate-a3-live-tkhd-qemu-and-smod-v2.md)).

## 4. Boundaries

- **Offline only:** No physical ZV-1 clip, Mod Loader v2 hook, or QEMU `sony-zv1` boot was run.
- **Still open for ZV-1:** `IMX373E` sensor `reglist` / `FE` records and `S-Ele` crash guard
  address in `av-cam.bin`, `CodecConf` profile/bitrate table sites for `High 4:2:2 10-bit`,
  and a `prism-loader` Mod Loader v2 hook table for `DSC-ZV1 2.01`.
