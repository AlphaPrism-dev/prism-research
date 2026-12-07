# E0822 — ILCE-7M3 4.04: the 1080p comp=0 4:2:2 (`hd_comp0`) port needs three IMOLA patches the base kit omits

Date: 2026-12-01.

**Provenance.** The addresses, stock bytes and instruction windows below were re-derived by
static disassembly of the public ILCE-7M3 `4.04` `av-cam.bin`, SHA-256
`e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` — the same image this
repository's [`docs/avcam-map-a7m3/`](../avcam-map-a7m3/avcam_progress.md) map is built on. The
camera result was produced on the owner's own `ILCE-7M3` (owner-reported firmware `4.04`) by the
external fork [`slicey64/a7iii`](https://github.com/slicey64/a7iii) (`GPL-3.0`, built on
`ArcaneLantern/a7iii-open-gate-test`), using that fork's own RAM-patch transport (Senser/Jiritsu
staging and `/dev/mem` writes). That transport is **outside this repository's camera
authorization** (see [AGENTS.MD](../../AGENTS.MD) §2 and the fork's entry in
[RELATED_REPOSITORIES.md](../RELATED_REPOSITORIES.md)); the result is recorded here as an
external-fork observation, cross-checked against the firmware bytes, not as a run of this
repository's harness. Prose is written fresh for this `MIT` repository; no `GPL-3.0` text was
copied.

## 0. What changes, in one paragraph

[E0808](0808-ilce-7m3-volatile-ram-launcher-libjiritsu-404-and-hooked-smod-in-qemu.md) and the
[RELATED_REPOSITORIES.md](../RELATED_REPOSITORIES.md) entry for
[`abetllacer/a7iii-1080p-10bit-comp0`](https://github.com/abetllacer/a7iii-1080p-10bit-comp0)
record a 24-block A7III `comp=0` 4:2:2 1080p RAM patch whose blocks "all hold their stock bytes
in 4.04 / live QEMU RAM", not run on hardware here. The external fork reports that the 24-block
base alone records a **garbage** clip (64-pixel column artifact + green/`U≈V` chroma), and that
the base is a port of the `ILCE-6400` `hd_comp0` mod that is **missing three IMOLA encoder-input
edits** the a6400 original carries. Adding those three — `input_image_chroma = 1`
(`0x63689922`), `InputBufferWidth ×2` when `input_image_compress == 0` (`0x639f1360`), and the
`Sequence_Movie` APL0-bypass analog (`0x63934e00`) — produced a **clean uncompressed 4:2:2
1080p** recording on the owner's camera (clip `C0169`). The first two sites hold their stock
a6400-equivalent bytes in the A7III image; the APL0 substitution is the one remaining un-ported
difference and was resolved last.

## 1. The two IMOLA input edits (a6400 → A7III)

The `ILCE-6400` `hd_comp0` mod carries two IMOLA encoder-input patches that the A7III 24-block
base omits. Both A7III sites were located by signature in the `4.04` image and confirmed to hold
the a6400-equivalent stock bytes.

| edit | a6400 2.00 site | ILCE-7M3 4.04 site | stock → target |
| --- | --- | --- | --- |
| `input_image_chroma = 0 → 1` (interleaved UYVY) | `0x03682d2e` | **`0x63689922`** | `00 23` → `01 23` (`movs r3,#0` → `movs r3,#1`, before `str r3,[r4,#0x1c]`) |
| `InputBufferWidth ×2` when `compress == 0` (stride fix) | `0x039d6d3c` | **`0x639f1360`** | 26-byte window below |

`InputBufferWidth` 26-byte window at `0x639f1360` (registers and offsets are identical to the
a6400, so the a6400 patch ports verbatim):

```
stock:   84 f8 20 60 84 f8 21 60 e3 61 02 23 84 f8 22 60 84 f8 23 30 d5 f8 b0 77 00 2f
patched: 26 62 d5 f8 b0 77 00 2f 08 bf 5b 00 e3 61 02 23 84 f8 23 30 00 2f 00 bf 00 bf
```

Disassembled at the A7III VA, the patched window is:

```
0x639f1360  str   r6,[r4,#0x20]
0x639f1362  ldr.w r7,[r5,#0x7b0]   ; input_image_compress (moved up)
0x639f1366  cmp   r7,#0
0x639f1368  it    eq
0x639f136a  lsleq r3,r3,#1          ; compress==0 -> InputBufferWidth *= 2   <-- the fix
0x639f136c  str   r3,[r4,#0x1c]     ; store (doubled) width
0x639f136e  movs  r3,#2
0x639f1370  strb.w r3,[r4,#0x23]
0x639f1374  cmp   r7,#0 ; nop ; nop
```

The patch drops the stock `strb.w r6,[r4,#0x21]` / `[r4,#0x22]` zero-stores to make room, exactly
as the a6400 mod does. `0x639f1360` sits inside `0x639f12bc`, the IMOLA encoder-start-parameter
function (`create_imola_enc_start_param`) that selects the input format; see
[E0824](0824-ilce-7m3-10bit-internal-video-is-architectural-8bit-yc-sizer.md).

### Why each edit maps to a symptom

- **64-pixel column artifact → stride.** Uncompressed UYVY 4:2:2 is 2 bytes/pixel, so a 1920-pixel
  row is 3840 bytes wide. Without the `×2`, the encoder reads at a 1920-wide stride; every row
  half-reads and wraps, giving a period-64 column pattern. This is stride-driven and therefore
  **depth-independent**, which is why an 8-bit `d422` test clip showed the identical structure.
- **Green / `U≈V` chroma → `input_image_chroma` left at 0** (not interleaved UYVY).

## 2. The APL0-bypass substitution (the last un-ported difference)

The a6400 `hd_comp0` mod carries a `Sequence_Movie` APL0 bypass (a6400 `0x03906f0c`). The A7III
24-block base replaced that single edit with a different approach (AIC-enable + SAIC blocks). With
only the two IMOLA edits added on top of that base, the clip improved but was not perfectly clean.
Adding the APL0-bypass analog at **`0x63934e00`** (clip `C0169`) produced a clean result. This is
the substitution the base kit made and the one edit that still had to be ported back.

## 3. The a6400-vs-A7III `hd_comp0` delta

| a6400 `hd_comp0` component | present in the A7III 24-block base? |
| --- | --- |
| YC mode-table `comp=0`, pool `0x2d9` | yes |
| VFX src/dst uncompressed 4:2:2 | yes |
| AVC encoder High 4:2:2 rows | yes (6 of 8; the A7III base omits the 60p pair) |
| `Sequence_Movie` APL0 bypass (`0x03906f0c`) | **replaced** by AIC-enable + SAIC blocks |
| IMOLA `input_image_chroma = 1` (`0x03682d2e`) | **missing** |
| IMOLA `InputBufferWidth ×2` (`0x039d6d3c`) | **missing** |

## 4. Observation, inference and limits

- **Observed (bytes, offline):** `0x63689922` holds `00 23`; the 26-byte window at `0x639f1360`
  holds the stock bytes above and both are byte-identical to the a6400 2.00 stock at the mapped
  sites; `0x639f1360` lies inside `0x639f12bc`.
- **Observed (external fork, owner's camera):** the 24-block base alone records garbage; base + the
  three edits records a clean uncompressed 4:2:2 1080p clip (`C0169`).
- **Inference, not attested here:** that these three edits are necessary *and sufficient* on every
  A7III 4.04 body and every 1080p sub-mode. One body, one session, the modes listed in `C0169`
  only. The 4:2:2 is genuine; the 10 bits of any container are not
  ([E0824](0824-ilce-7m3-10bit-internal-video-is-architectural-8bit-yc-sizer.md)).
- **Not done here:** no run of this repository's harness; no QEMU replay of the three edits; the
  fork's `/dev/mem` transport is not authorized in this repository and was not used here. The clip
  statistics are not a bit-depth proof (see E0824 §"Why the decoded clip can't prove it either
  way").
- **Repeatability:** the fork reports one clean session (`C0169`); the byte facts are static and
  reproducible against `e1b0f84e…`.

## 5. Dependent implementation

Documentation only. No repository code changes in this record. A future `ilce_7m3` encoder shard
in [`docs/avcam-map-a7m3/`](../avcam-map-a7m3/shards/S2D_codecs_raw_aif.json) could promote
`0x639f12bc` / `0x63689922` to `LOCATED`/`DECOMPILED` with this record as the source. This record
does not earn a `README.md` "Verified on camera" label, because the result came from the external
fork's unauthorized transport, not this repository's harness.

## 6. Next boundary

- A QEMU replay of the three edits on the packaged `av-cam.bin`, which this repository *can* run,
  to reproduce the clean path inside the authorized harness.
- Whether the omitted 60p AVC row matters for 1080p60 `comp=0`.
- A section-level check that `0x63934e00` is the true APL0-bypass analog rather than an adjacent
  sequence edit.
