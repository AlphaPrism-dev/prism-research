# vchain: vertical size along the 4K24 movie chain (stock vs Mode A3)

Static analysis only: no QEMU run, no USB or camera access, inputs not modified.
Source image: `av-cam.bin` (FW 4.04, file offset = VA - 0x635C6000). A3 values come from
`og_avcam_sites.h` (units with modes bit1; 203 units, parsed by `scratch/vchain/a3units.py`).

Tags:
- [O] observed in bytes or code;
- [I] inferred;
- [3P] third-party or earlier-report claim not re-checked here.

## 0. Starting point (hardware fact)

- A3 was applied on the camera with every readback ok, and the clip is clean and live. SIFT stock -> A3 gives
  sx 0.9999, sy 1.0001, ty +6.6 px at 3840x2160 [O, measurement supplied with the task].
- If the extra 148 sensor rows had been carried to the output and squeezed into 2160, sy would be about
  3436/3584 = 0.959 [I arithmetic].
- If they had been carried and recorded taller, the frame size would change. Neither happened.
- So some stage between the DFE and the encoder still selects a stock-sized (16:9, 3376-row sensor-domain)
  window or scale [I].
- The earlier C0025/C0026 reference (`a3ref/a3ref_numbers.json`) also fits isotropic scaling better than the
  1.043 anisotropic hypothesis (rms 4.92 vs 16.27) [O, earlier file].

## 1. Vertical chain map

Rows are sensor-domain lines unless the Units column says otherwise.

| # | Stage | Address (VA / PA) | Field | Stock | A3 | Tag |
|---|---|---|---|---|---|---|
| 1 | Sensor V window (reglist col 14) | `0x646F13CA` (start lo), `0x646F13FA` (count lo); block `0x646F0662/067A`; mode byte `0x646F04E2` | start / count (end-anchored, start+count = 2079) | 373 / 1706 (3412 rows) | 299 / 1780 (3560 rows); 0x0012 0x17->0x1B | [O] bytes; [I] row meaning |
| 2 | Receiver lines | PA `0xFC0A1224` (+`2224`), `1244`, `125C`; lists `0x63E1B2E0/B310/B340`, `0x63E1C514/544/574` | rcv lines | 3519 / 3517 | 3667 / 3665 | [O] |
| 3 | Link lines | PA `0xFC0A?320` lists (lnk0/lnk1/lnkw) | lines | 3505 / 3489 | 3653 / 3637 | [O] |
| 4 | Image lists | PA `?420` / `?43C` (img0/img1) | in / out / crop | 3441 / 3436 / 3425 / 3391 | 3589 / 3584 / 3573 / 3539 | [O] |
| 5 | DFE output format (ofmt0) | PA `0xFC0AD620` (hi words, lo lines) from `0x63E17584/94`; `0xFC0AD63C` lo from `0x63E175A4`; `0xFC0AD314` total from `0x63E17604` | lines / out lines / total | 3436 / 3426 / 0x4FB72 | 3584 / 3574 / 0x5325E | [O] |
| 6 | Mux | PA `0xFC0A7018` total from `0x63E1BF1C`; `701C` words 760; `7068` stride 6080 | total = lines*760 | 0x27BAF0 (3426*760) | 0x297250 (3574*760) | [O] |
| 7 | Transfer (TrsSgc) | `0x63E19CE4` (lines, period), `0x63E19D5C` hi; `0x1524` | lines / period | 3436 / 835 (836); 0x1524 = 635 | 3584 / 822 (823); 0x1524 = 635 | [O] |
| 8 | Ports 5/6/9 | `0x63E1ADFC`, `0x63E1BD14`, `0x63E1797C` | height | 3437 | 3585 | [O] |
| 9 | Timing ROM / RT copy | `0x63E21204/08`, `0x64200D88/8C` | period / VMAX-like | 836 / 1718 | 823 / 1792 | [O] |
| 10 | dfe_drv sizes | (A3 units, cls dfe_drv) | V | 3392 / 3437 | 3540 / 3585 | [O] |
| 11 | **FE record 10 / 26 input** | rec10 `0x63E0D798`, rec26 `0x63E12B98` (+0x540*k table, selector `0x637872C4`) | +0x02 in H; +0x0A crop H; +0x12 crop H | 3426 / 3392 / 3376 | 3574 / 3540 / 3524 | [O] |
| 12 | FE y-offsets | rec+0x04/+0x0C (0,34 / 12,42) | y0 | 34 / 42 | 34 / 42 (unchanged, so end-anchored) | [O] |
| 13 | FE half/quarter heights | rec fields | V/2, V/4 | 1711 / 1695 / 848 | 1785 / 1769 / 885 | [O] |
| 14 | **FE vertical step** | rec10 `0x63E0D9A6` (+0x20E), rec26 `0x63E12DA6`; hstep +0x20C = 6281 | 4096-unit V step | 5818 (3392*4096/5818 = 2388) | 6072 (3540*4096/6072 = 2387.8) | [O] bytes; [I] semantics |
| 15 | **FE output / post-scaler** | rec+0x52/+0x5A/+0x6E/+0x76/+0x96/+0x9E/+0x20A = 2388; rec+0x62/+0x7E/+0xA6/+0xD2/+0x51E = 2376; plus 2381..2402 coefficients at +0x26C..+0x4DA | out V | 2388 / 2376 (= 1.1 x 2160) | **unchanged** (design: same output) | [O] |
| 16 | Combined FE output size | `0x63CC9974` returns height from rec26+0xD2 | V | 2376 | 2376 | [O] |
| 17 | **Imager effective-area table** | base `0x63E21840`, stride 0x4C, 47 rows; registered by `0x637B2E10` (obj+0x34), indexed at `0x637B4AF2` / `0x637B5B42` | row 28 (4K24 NTSC) `0x63E22090`, V at **`0x63E220CC`** (row+0x3C); row 27 (PAL) V at `0x63E22080` | 6000 x **3376** (exact 16:9) | **unchanged: 3376** | [O] bytes; [I] role |
| 18 | RC (SyncRCCalc / CalcRC `0x635D6230`) | input global g = `0x6433D580` (+0x18/+0x1A); cfg+0x618/0x61C -> RC out +0x98/+0x9A; limits cfg+0x650/0x654 | input H, crop | 16:9 (2160-equivalent) | same | [O] code; [I] runtime values |
| 19 | Strips | `0x63776EB0`; height from T180 `0x63E4C224 + idx*8 + 4` (`0x63E4C228`, `0x63E4C2C0`) | strip height x4 | 540 (4 x 540 = 2160) | 540 | [O] |
| 20 | APL table | `apl_mov_get_table` `0x637791B8`, rows idx 0/19 at `0x63E08B3C/0x63E08B4C` | WxH | 3840x2160 | 3840x2160 | [O] |
| 21 | YC pin | `get_yc_info` `0x63C48E60` (pin+0x18..+0x2C valid size) | valid V | 2160 | 2160 | [3P] V17 QEMU |
| 22 | Encoder | `create_imola_enc_start_param` `0x639F12BC`: +0x18 InputVSize from ctx+0x7A2 | InputVSize | 2160 | 2160 | [O] code, [3P] value |

## 2. Where A3 stays at the stock window

### 2.1 What the bytes say

- A3 grows every DFE quantity by +148 lines (rows 1 to 10), consistently [O].
- In the FE record, A3 grows the input and crop heights, the half heights and the V step.
- It deliberately keeps the FE output at 2388/2376 [O]. That is a squeeze design: the 148 extra rows are meant
  to be absorbed by a larger V step, 6072 instead of 5818.
- Downstream of the FE output, everything is already in output space: RC, strips, APL, YC and encoder. None of
  it needs a change for a squeeze [I].
- So the squeeze can only fail at, or before, the FE vertical scaler [I].

### 2.2 Why the clip shows no squeeze

**Measured.** sy = 1.0001 and ty = +6.6 px [O].

**What each hypothesis predicts.**
- **FE V step 6072 used, with the whole 3540 window.** sy would be 0.958. Refuted.
- **FE input taken as stock 3392 rows, stock step, with the new rows above the image.** Because the sensor
  window is end-anchored, the new rows would be read first. A stock-sized FE window at the stock y-offset would
  then sit about 148 sensor rows higher, which is about 94 output px of shift. Refuted by ty = 6.6 px.
- **FE window kept at a stock-equivalent 3376-row region anchored to the same sensor rows as stock.** This
  gives sy = 1 and a small ty. It is consistent [I].
  - 6.6 output px ≈ 6.6*3392/2160 ≈ 10 sensor rows.
  - That matches a difference of a few lines in the FE y-offset or centring: (3524-3376)/2 = 74 is too large.
    A margin difference such as 42-34 = 8 or 12-0 = 12 fits [I].

### 2.3 Ranked crop-point candidates

1. **The imager effective-area row for 4K24 (`0x63E22090`, V = 3376 at `0x63E220CC`; PAL `0x63E22080`)** [I, strongest].
   - It is the only vertical quantity on the sensor side of the FE that is exactly the stock 16:9 window and that
     A3 does not change [O].
   - It is registered in the sensor-driver object and indexed per driver mode. It feeds `0x63CED824`
     (struct copy of size-row fields +0x04..+0x44 into a mode-info object) and `0x635CA100` / `0x635CA230`
     (timing/geometry maths) [O].
   - The mode-info object is exposed through vtable getters (`0x63CECA7A..0x63CECAA4`, slots +0x44..+0x50) [O].
   - That object is the natural source of "effective frame = 6000x3376" for camera-core FE/RC setup, for example
     the RC cfg+0x618..0x654 sizes and limits, and the FE re-derivation of window and step [I].
   - No direct writer of RC g+0x18/+0x1A or cfg+0x618 from this row was found statically [open].
2. **FE record not honoured at run time** [I, medium].
   - The record is copied by `0x63CCCA90` (memcpy rec+0x108, 0x438 bytes), so the step lands at out+0x106 [O].
   - If the copy happens from a cached or boot copy, or the V step is recomputed from the imager sizes
     (candidate 1), the patched 6072 and 3540 would be ignored.
   - The consumer of out+0x106 has not been identified [open].
3. **The sensor did not deliver the extra rows as image** [I, low].
   - The extra DFE lines may carry blanking or OB data. The FE crop with the y-offset kept would still select the
     stock image rows.
   - This is low because the camera readbacks were all ok and the clip is clean (no garbage band) [O].
4. **RC re-crop** [I, low].
   - An RC compensation that inscribes the 16:9 window would also need the height to come in larger. FitAspect
     only inscribes, so it cannot squeeze; it would crop.
   - An RC crop would also scale width (sx ≈ 1.044), which was not observed [O measurement]. So RC is not the
     sole crop point.

## 3. Minimal coherent patch proposal

The goal is a squeeze, which keeps all output-space stages (RC, strips, APL, YC, encoder) at stock 3840x2160.

1. **Keep A3 as built** (sensor, DFE, ports, transfer, FE input/crop, FE V step 6072) [O, already validated
   live on hardware].
2. **Add: imager effective-area V for the 4K24 rows**, `0x63E220CC` (NTSC row 28) and `0x63E22080` (PAL row 27),
   u32 3376 -> 3524 (0x0D30 -> 0x0DC4) [I].
   - Only NTSC is needed for an NTSC-only A3, but patch both for symmetry.
   - Check the adjacent margin fields (row+0x38 = 8, +0x40 = 8, +0x44 = 8, +0x34 = 12) for the anchoring. Leave
     them stock first; a non-zero residual ty would point to the y margin.
   - Expected result if candidate 1 is right: sy ≈ 0.958 and the full 6000x3524 field visible.
3. **Do not change** the FE output 2388/2376, RC/tbb, strips T180, APL rows, `0x63777782`, or the encoder.
   Recording taller (for example 3840x2256) would need the Mode-B-style set: APL rows, T180 strip heights, YC,
   libmpr OPEN/enc_ch_size, and the FE post-scaler test-27 pattern. That is out of scope for the minimal patch [3P V17].
4. **If step 2 has no effect**, the next lever is the FE record copy path.
   - Verify in QEMU that out+0x106 = 6072 after `0x63CCCA90`, and find who reads it.
   - If an imager-derived recomputation overrides it, patch the source size (candidate 1) or the recompute.

Validate in QEMU before the camera. Use the probes below with A3 applied, stock vs A3 vs A3+imager-row patch.
Do not touch the camera until QEMU shows the FE V step 6072 (or a 3524/3540-based recomputed step) actually in
use.

## 4. QEMU probes (TCG PC + deref specs)

| id | PC / spec | What to read |
|---|---|---|
| fe_copy | `0x63CCCA90` | r0 = out, r1 = record pointer (rec10 `0x63E0D798`, rec26 `0x63E12B98`?) |
| fe_copy_step | `fe_copy:r1+0x20E:2` | FE V step in the source record (expect 5818 stock / 6072 A3) |
| fe_copy_crop | `fe_copy:r1+0xA:2` | FE crop height (3392 / 3540) |
| fe_out | `0x63CC9974` | combined FE output size (2376) |
| imgrow_reg | `0x637B4AF2` | r8 = 0x4C stride, mode index |
| imgrow_use | `0x637B5B42` | r5 = mode, [r4+0x34] = table base |
| imgrow_copy | `0x63CED824` | r1 = size row (expect `0x63E22090` for 4K24) |
| imgrow_v | `imgrow_copy:r1+0x3C:4` | effective V (3376 stock) |
| imgrow_geo | `0x635CA100` | geometry/timing calc from the size row |
| rc_g | `0x635D72FE` | store of RC global g (`0x6433D580`) |
| rc_cfg | `0x635D679C` | cfg+0x618/0x61C input size |
| rc_in | `0x635D7784` | RC input W/H at sp+0x1B0/0x1B4 |
| rc_fit | `0x635D784C` | FitAspect args |
| strip | `0x63776EB0` | strip stage; T180 `0x63E4C228` read (540) |
| apl | `0x637791B8` | APL table row lookup |
| enc_v | `0x639F12BC` | InputVSize = [ctx+0x7A2] |
| mmio_of | PA `0xFC0AD63C`, `0xFC0AD620`, `0xFC0A7018` | expect A3: 3574 lo, 3584 lines, 0x297250 |

## 5. Open items

- Writer of RC g+0x18/+0x1A and of cfg+0x618/0x61C (candidates: `0x639B3D5A`, `0x636D52AA`, `0x63BE19C0`,
  `0x63B9BF6A`) [open].
- Consumer of the FE RAM copy out+0x106 (V step); `0x63776836` reads [r0+0x106] but in a different struct
  [open, uncertain].
- Whether rec26 fields +0xEA..+0xF0 (2848/2856/1912/1912) and +0x49C..+0x4AC (1912) are vertical. A3 leaves them
  stock [O]; their role is unknown [open].

## Verification

Adversarial re-check of every crop point and probe against the av-cam.bin bytes and disassembly. Static analysis
only. Scripts are in `scratch/vchain_verify/`: `v1.py` (bytes and A3 coverage), `dz.py` (Thumb disassembly) and
`bl.py` (BL and pointer xrefs).

### V.1 Confirmed

- **Imager effective-area table.**
  - Row 28 is at `0x63E22090` and row 27 at `0x63E22044`. Both are 6000 (+0x1C) x 3376 (+0x3C), so the V words are
    at `0x63E220CC` and `0x63E22080` [O].
  - No A3 unit, in any mode, lies in `0x63E21840 .. +47*0x4C` [O].
  - The full row layout is H 12 + 6000 + 12 + 56 = 6080 (the mux stride) [O]. In V, the rows before the effective
    area are 22 (+0x30) + 12 (+0x34) + 8 (+0x38) = 42, which equals the FE y-offset 42. The rows after it are
    8 (+0x40) + 8 (+0x44) [O].
  - Rows 24/25 are 3840x2160, and rows 27/28 are the only 6000x3376 rows [O].
- **Registration of the table at obj+0x34** [O].
  - `0x637B2E10` resolves to caller sp+0x18 = `0x63E21840`. `0x637B4A2C` then calls `0x637B5868`, which stores caller
    sp+0x18 to obj+0x34.
  - Other pointers registered by the same constructor: obj+0x38 = `0x63E20F58`, obj+0x3C = `0x63E213C0`, and
    obj+0x48 = `0x63E20A34`.
- **Copy of the table row at `0x63CED824`** [O].
  - Its only caller is `0x637B5BA6`. It is called with r0 = [obj+0x14] + 0x78*idx and r1 = the imager row.
  - It copies row+0x3C (V 3376) to out+0x50. The `imgrow_v` spec `r1+0x3C:4` is valid.
- **FE record values** [O]:
  - rec10 `0x63E0D798` and rec26 `0x63E12B98`: +0x0A = 3392, +0x12 = 3376, +0x20C = 6281, +0x20E = 5818,
    +0xD2 = 2376.
  - A3 unit u32 at `0x63E0D9A4`/`0x63E12DA4`: 0x16BA1889 -> 0x17B81889, so the step goes 5818 -> 6072.
  - A3 unit at +0x08: 0x0D400C60 -> 0x0DD40C60, so the crop height goes 3392 -> 3540.
  - The A3 header names the second record `fe_rec_19`. The offset between the two records is 16 x 0x540, so the
    "rec26" name follows this report's numbering only.
- **FE output size function `0x63CC9974`** [O]. It calls the selector `0x637872C4` and reads rec+0xD0/+0xD2. Its
  only caller is `0x6394C4B8`.
- **Output-space values** [O]:
  - T180 `0x63E4C228` and `0x63E4C2C0` = 540.
  - APL rows `0x63E08B3C/4C` = 0x08700F00 (3840x2160).
  - No A3 unit near the T180 table, the APL rows or `0x6433D580`.
- **Probe PCs** [O]. All of them fall on instruction boundaries:
  - `0x635D72FE` (str g -> sp+0x18);
  - `0x635D679C` (ldrh cfg+0x618);
  - `0x635D7784`;
  - `0x635D784C` (bl FitAspect);
  - function entries `0x63776EB0`, `0x637791B8` and `0x639F12BC`.

### V.2 Refuted or corrected

1. **The `0x63CCCA90` register roles were swapped** [O].
   - The function calls `memcpy(dst=r1, src=r0+0x108, 0x438)`; `0x63AD2A58` is a standard ARM memcpy. The helpers
     `0x63CCCA4C/56/6C` read from r0 and write to r1.
   - So **r0 = FE record (source)** and **r1 = out (destination)**.
   - Corrected probe specs: step `r0+0x20E:2`, crop `r0+0xA:2`.
   - After the copy, the values land at: step at out+0x106 (u16), rec+0x0A at out+0x44C (s32), rec+0x12 at
     out+0x45C (s32), and rec+0x00/+0x02 at out+0x438/+0x43C.
   - The only caller is `0x63CCCBD4`.
2. **The FE offset labels were wrong** [O].
   - The record header is (W, H) at +0x00, then (x, y) at +0x04/+0x06 = (0, 34), then (W, H) at +0x08 = 3168 x 3392,
     then (x, y) at +0x0C/+0x0E.
   - rec10 has (12, 42) at +0x0C/+0x0E; rec26 has (0, 42).
   - So the y-offset 42 is at **+0x0E**, not +0x0C; +0x0C is an x offset.
3. **The claim that the imager V 3376 "feeds `0x635CA100`/`0x635CA230`" is refuted** [O].
   - `0x635CA100` receives the row as stack argument [sp+4] and reads only row+0x30/+0x34/+0x38 (the 42 lead-in
     rows) in float timing maths.
   - `0x635CA230` reads row+0x28 (= 6).
   - Neither reads row+0x3C. `0x635C9FF8` (called at `0x637B4B46` with the row at [sp+8]) was not cleared.
   - The only proven transport of 3376 is the copy to out+0x50 at `0x63CED824`. No consumer of out+0x50 is known.
   - This out struct is **not** the T14 runtime table at `0x64200068`+0x78*idx. If it were, out+4 would be row+0 = 3,
     but T14 row 28 +4 is 1718 [O/I].
   - Effect: candidate 1 is downgraded from "strongest" to **speculative** [I].
4. **The ty argument in 2.2 is weak** [I].
   - It rejects "stock FE window used" only if the 148 new sensor rows come **first** in DFE line order.
   - The sensor start moved 373 -> 299 with the end fixed. If the readout runs end -> start (reverse V readout), the
     new rows arrive **last**. A stock FE window at y=34 would then select the same rows: sy = 1 and ty ≈ 0, which
     matches the measurement.
   - The 6.6 px can also come from comparing two separate clips (framing).
   - So "the FE record or step is not used at run time" (old candidate 2) is **at least as likely** as the
     imager-row hypothesis.
5. **The A3 step value is not in doubt; whether it is in use is** [I]. sy = 1.0001 shows that the effective V scale
   is not 3540 -> 2388. Either a different record is selected (selector `0x637872C4`), the copy is made before the A3
   patch, or the step is recomputed.

### V.3 Corrected ranking and patch advice

1. **[I, first] The FE record is not honoured at run time.** Possible causes: a different index from `0x637872C4`,
   an early or cached copy via `0x63CCCBD4` -> `0x63CCCA90`, or the step recomputed downstream of out+0x106.
2. **[I, speculative] The imager effective-area row** (`0x63E220CC`/`0x63E22080`, 3376). It is unpatched and exactly
   16:9, but the only proven use is a copy to an object whose consumer is unknown.
3. **[I, low] RC re-crop.** It would give sx ≈ 1.044, which was not observed.
4. **[I, low] The extra rows are not image data.**

**Patch advice.** Do not ship the imager-row patch (3376 -> 3524) on its own. First confirm in QEMU, with A3 applied:
- at `0x63CCCA90`, r0 is `0x63E0D798` or `0x63E12B98` and [r0+0x20E] = 6072;
- after the copy, [r1+0x106] = 6072 and [r1+0x44C] = 3540;
- then trace which code reads out+0x106 (for example with a watchpoint).

Only if that path shows a 3376-based recomputation should `0x63E220CC` be patched. In that case, patch it together
with the lead/trail margins kept consistent with the sensor window: 42 + V + 16 = window rows − 6, giving 3524 for
3560 rows.

### V.4 Corrected probe list

`fe_copy:0x63CCCA90`, `fe_copy_rec:r0+0x0:4`, `fe_copy_step:r0+0x20E:2`, `fe_copy_crop:r0+0xA:2`,
`fe_copy_h12:r0+0x12:2`, `fe_copy_caller:0x63CCCBD4`, `fe_sel:0x637872C4`, `fe_out:0x63CC9974`,
`imgrow_use:0x637B5B42`, `imgrow_copy:0x63CED824`, `imgrow_v:r1+0x3C:4`, `imgrow_dst:r0+0x0:4`,
`imgrow_geo:0x635CA100`, `imgrow_geo_row:sp+0x4:4`, `imgrow_t:0x635C9FF8`, `rc_g:0x635D72FE`, `rc_cfg:0x635D679C`,
`rc_in:0x635D7784`, `rc_fit:0x635D784C`, `strip:0x63776EB0`, `apl:0x637791B8`, `enc_v:0x639F12BC`.

- `imgrow_reg:0x637B4AF2` is kept as a mid-function PC; there r5 = mode index.
- `imgrow_geo_row` must be read at function entry.
