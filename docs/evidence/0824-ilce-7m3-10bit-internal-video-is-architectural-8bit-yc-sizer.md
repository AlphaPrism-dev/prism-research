# E0824 — ILCE-7M3 4.04: internal 10-bit video is architecturally walled — the YC producer path is 8-bit

Date: 2026-12-01 → 2026-12-02 (wave-2.5 close-out).

**Provenance.** Decoded by static disassembly of the public ILCE-7M3 `4.04` `av-cam.bin`, SHA-256
`e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` (this repository's
[`avcam-map-a7m3`](../avcam-map-a7m3/avcam_progress.md) image). This record states firmware facts
and a decision; it carries no camera action. Facts only; no `GPL-3.0` prose copied from the fork
([`slicey64/a7iii`](https://github.com/slicey64/a7iii)) that originated the analysis. An
independent researcher ([`abetllacer/a7iii-1080p-10bit-comp0`](https://github.com/abetllacer/a7iii-1080p-10bit-comp0),
already catalogued in [RELATED_REPOSITORIES.md](../RELATED_REPOSITORIES.md) and
[E0808](0808-ilce-7m3-volatile-ram-launcher-libjiritsu-404-and-hooked-smod-in-qemu.md)) reaches
the same verdict by independent evidence.

## 0. What changes, in one paragraph

The A7III can be made to record a 10-bit H.264 **stream** (High 10 / High 4:2:2 profiles), but the
**source is 8-bit**: every YC/producer buffer in the video path is sized 8-bit, so the extra bits
are manufactured by the encoder, not captured. The verdict is settled at the instruction level
("CALLED WALLED", 2026-12-02); the one escape hatch (a runtime depth byte read through virtual
dispatch) is not statically decidable and would need a read-only live RAM trace to overturn. This
record exists so the question is not re-chased.

## 1. The authoritative proof — the shared YC sizer `FUN_63d42b14`

`FUN_63d42b14` computes, for the uncompressed (`comp == 0`) case, a buffer of exactly `w*h*2`
(2 bytes/pixel = 8-bit 4:2:2):

```
FUN_63d42b14:
  cbz  r2, uncompressed         ; r2 = comp
  ; compressed:  aic(w,64) * h
uncompressed:
  lsls r3, r0, #1               ; r3 = w * 2        <-- 2 bytes/pixel
  mul  r0, r1, r3               ; r0 = h * (w*2) = w*h*2  (8-bit UYVY 4:2:2)
```

A real 10-bit 4:2:2 buffer (16-bit samples) would exceed `w*h*2`; it is exactly `w*h*2`, so these
buffers are 8-bit. `FUN_63d42b14` is **shared** — a BL scan finds 12 direct callers (face
detection `FUN_6394b4b0`, live-view `FUN_6393d864` among them), so it is not exclusively the
encoder-input sizer. The movie per-frame producer `FUN_63941720` is one of the 12 and calls the
sizer four times (`0x639418c2/f2`, `0x63941c34/5a`) while building its transfer configs, so the
movie YC buffers are sized 8-bit. The verdict does not rest on this one function; the facts in §2
each confirm 8-bit independently.

## 2. Corroborating, independent facts

- **Encoder input depth field `McAvcYcData + 0x36`** (`McAvcYcData` @ `0x64356e58`, stride `0x3c`)
  is never written in `av-cam`, so the depth at the encoder input stays 0 (8-bit). All four
  PC-relative formations of the base `0x64356e58` live in `0x639563c0` and are **reads**. A scan of
  59,388 functions for `strb [reg,#0x36]` found 105 sites, **none** bound to this table; the
  `0x63938454` `comp==1` hazard store at `+0x36` targets a different table (`0x64355548`).
- **InputFormat decode** at `create_imola_enc_start_param` (`0x639f12bc`) maps `(compress, chroma,
  depth)`; 8-bit `comp=0` lands on InputFormat 6. 10-bit formats exist and the codec can fetch
  10-bit, but forcing a 10-bit encoder mode over 8-bit frames records cleanly yet produces garbage
  (green stripes) — a 10-bit encoder with no 10-bit producer is useless.
- **The codec** `sfmc_enc_codec_video` (`0x636898d0`) hard-wires `chroma = 0` at `0x63689922` (the
  byte [E0822](0822-ilce-7m3-hd-comp0-422-1080p-port-three-missing-imola-patches.md) flips) and
  normalizes any nonzero depth to 1, reading it from a runtime object, not the fixed table.
- **Producer search** (VFX / Spica / RCV / SyncYCOut) found every stage sizing only 1 B/px
  (`comp=1`) or 2 B/px (`comp=0` 8-bit 4:2:2); no 10-bit YC producer exists in 4.04.
- **Port-mode lead closed.** The port-register writer `0x639d92c8` encodes `[2:0]`=mode,
  `[6:4]`=fmt, `[7]`=flag, `[15:8]`=burst. The `[15:8]` field is a FIFO burst size
  `(size + 31) >> 5` in 32-byte units, **not** a bytes-per-pixel field; mode-5 sites carry no
  adjacent pixel math, and "mode 7" live was `fmt=7` in `[6:4]`, a different field.

## 3. Why the decoded clip cannot decide it

Measuring the low 2 bits of a decoded 10-bit clip is inconclusive: an 8-bit source pushed through a
10-bit H.264 encoder produces a near-uniform low-2-bit distribution and step-size-1 differences
(the DCT/quantization roundtrip spreads values across all 10 bits). The cleanest clips
(`C0169` 1080p, `C0136` 4K) show exactly that, which is consistent with an 8-bit source, not proof
of 10-bit. Bit depth is a firmware fact, not a clip statistic.

## 4. Why it is architectural

The sensor is 14-bit, but the video pipeline truncates to 8-bit early (DFE/ISP → YC) and every
YC/producer buffer format is 8-bit. There is no 10-bit carrier to the encoder, so real 10-bit video
would require building a 10-bit producer path (buffer format + sizing + the whole YC chain +
encoder input depth) that does not exist. Internal 10-bit video arrived with the A7S III / A7 IV, a
later generation.

## 5. The achievable ceiling (confirmed on the owner's camera, external fork)

- **1080p uncompressed 4:2:2** — `hd_comp0` + the three edits in
  [E0822](0822-ilce-7m3-hd-comp0-422-1080p-port-three-missing-imola-patches.md) (clip `C0169`).
- **4K 4:2:2, compressed, 10-bit container** — AVC High 4:2:2 rows (clip `C0136`).

Both give genuine 4:2:2 chroma over stock 4:2:0 in a 10-bit container with 8-bit tonality. The
4:2:2 is real; the 10 bits are container-only.

## 6. Observation, inference and limits

- **Observed (offline):** the sizer math; the 12 callers; the read-only depth table; the 105 `+0x36`
  stores with none bound to `0x64356e58`; the InputFormat decode; the port-mode field meanings.
- **Inference:** that no runtime path writes a nonzero depth — a strong negative, not a closed one.
  The depth byte is read from a runtime object `P = *(this+0x10)` in a vtable method
  (`sfmc_enc_timing_setup` `0x636b12e4`, vtable `0x646a8648`) reached by virtual dispatch, so `P`'s
  producer is not in the direct-call graph; a 203-function direct-call closure of the 17 vtable
  methods found no `STR*` to `+0x36/+0x3a/+0xb2`.
- **The only thing that could overturn it:** a read-only live RAM trace capturing
  `P = *(this+0x10)`, `P+0x7c` vs `0x64356e58 + n*0x3c`, and `P+0xb2` / codec `r1+0x36` at
  `0x636b12e4` / `0x63c641da` during recording. Not pursued.
- **Decision (2026-12-02): internal 10-bit is hardware-walled on the A7III 4.04.**

## 7. Dependent implementation

Documentation only. Settles the "is there real 10-bit?" question so future encoder-shard work in
[`docs/avcam-map-a7m3/`](../avcam-map-a7m3/shards/S2D_codecs_raw_aif.json) does not re-open it. No
camera action; no `README.md` label.

## 8. Next boundary

If ever authorized and desired, the single read-only live RAM trace in §6 is the only open lead; it
needs a qualified in-camera read path, which this repository does not have for the ILCE-7M3.
