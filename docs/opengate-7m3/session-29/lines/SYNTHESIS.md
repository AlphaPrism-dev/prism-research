# Session 29 / lines: synthesis (A3 yellow/blue lines, A2 over-squeeze and wrap, next mod version)

Date: 2026-12-16. Desk work only: no USB, no camera, no QEMU run in this step, and no input file was modified.

This combines `static_resizer.md` (static analysis), `qemu_resizer_diff.md` (QEMU MMIO captures) and
`artefact_model.md` (hardware clip measurements). It also uses `../CAMERA_V21_RESULTS.md`,
`../QEMU_MMIO_RESULTS.md`, `../static/{SYNTHESIS,fullheight,descriptors}.md` and the writer tables
(`a7m3-opengate-lab/mods/opengate_7m3/og_avcam_sites.h`, `tools/research/opengate_7m3_plan.py`).

One new measurement was made for this synthesis: `raw_template/raw_template.py` and its output
`raw_template/raw_template_out.txt`. It reads the stock stills raw `~/Desktop/IMG07315.ARW` (read only).

Tags:
- **[O]** observed in bytes, logs, MMIO or probes;
- **[HW]** measured on camera clips;
- **[N]** new result in this synthesis;
- **[I]** inference or hypothesis.

Several claims from the three reports are withdrawn or downgraded. They are listed in section 6.

---

## 0. Bottom line

1. **A3 lines.** The lines are not made by any resizer:
   - not by CalcRC or the RC (resize/crop engine);
   - not by the FE (Bayer front-end scaler) vertical step;
   - not by a Bayer-parity beat.

   They are a fixed set of **physical sensor rows**. The firmware compensates these rows in stock modes, and the
   A3 sensor programming leaves them uncompensated.
   - The 70-site / 420-row line template measured in C0114 is also present in the stock stills raw IMG07315.ARW.
     It sits on the same rows (R rows 224 + 6n, B rows 225 + 6n, modulo 420), with correlation 0.877 against a
     permutation null whose maximum is 0.52 [N].
   - The most likely candidates are the on-chip phase-detect AF pixel rows [I].
   - The leading lever is the sensor register **0x0012**, which A3 changes from the 4K value 0x17 to the stills
     value 0x1B. Next come the coarse-block registers 0x002C/0x002E (4/17 -> 0/21), and then a row origin tied
     to the window start [I, ranked in 2.4].
2. **A2 over-squeeze and wrap.** The ARM programs a correct 4016 -> 2388 -> 2376 squeeze (FE step 6888).
   - The hardware consumes input lines **1.5 x faster** than programmed.
   - The numbers fit this model better than the "16:9 output-height constant" reading: ratio to stock 1.7759 vs
     1.7778, measured 1.7752 ± 0.001. Content end at output row 1447 vs 1440, measured 1446.5. No register holds
     1440 [O + HW + N arithmetic].
   - The right FE half then runs on through vertical blanking into the next sensor frame; that is the wrap. The
     left half stops at the frame end, and a stale frame remains below it.
   - The trigger is an FE vertical step above 6144 (ratio 1.5). The mechanism is unknown [I].
   - The A3p freeze is not explained. Its FE step (6236) is also above 6144, but an untested transfer
     period/lead is the other candidate.
3. **Next mod version (v22).** Keep A3 (v21) as the control and add two A3 variants that differ only in the
   sensor registers:
   - **A3k**: 0x0012 stays 0x17. 203 units.
   - **A3kb**: 0x0012, 0x002C and 0x002E stay stock. 201 units.

   Both keep CalcRC case byte 0x33, FE step 6072 (≤ 6144) and every DFE count of v21 A3. The predicted geometry is
   the same as v21 A3 (SIFT stock -> mode sx 1.0213-1.0216, sy 0.9575-0.9577).
   - Pass criterion: Cb row high-pass std < 0.1 (stock 0.045, v21 A3 2.27).
   - Validate the applied values and the REC entry in QEMU first, one run at a time. QEMU cannot show the lines.
   - Do not use any FE step > 6144 (rules out A2, A1 and A3p) until the 1.5 x rule is understood.

---

## 1. What is established (facts)

| # | Fact | Source |
|---|---|---|
| F1 | v21 A3 + 15:9 (C0114) vs stock C0115: sx 1.0212-1.0215, sy 0.9569-0.9578. QEMU predicted 1.0215 / 0.958 from FE step 6072 and RC H step 4084. | [HW] [O] |
| F2 | **v19 A3 (C0108, stock 16:9 RC) already had the same lines and cast**: row HF Y 0.268, row-Cb HF 2.40, Cb 121.8, vs v21 C0114 0.262 / 121.9. The lines do not depend on the CalcRC case byte, the RC crop, the RC vertical ratio (1.0535 vs 1.100) or the RC horizontal upscale (4084 < 4096 exists only in v21). | `../CAMERA_V21_RESULTS.md` (correction section) [HW] |
| F3 | FE (Bayer front-end scaler, per half at 0xF3011200 / 0xF3111200) is the only vertical scaler. The RC is vertically 1:1 on the 2388-row FE output (2376 rows used), and no RC vertical register differs between stock, A3 and A2. | [O] QEMU p29L_* |
| F4 | A3: FE V input/crop 3392 -> 3540 and step 5818 -> 6072. A2: input/crop 4016 and step 6888. FE output 2388/2016 in all three. | [O] |
| F5 | C0114 lines: almost pure blue loss (dB ≈ -24 codes ≈ -16 %, dR +0.9, dG +0.3). Frame-locked (per-frame corr 0.995-0.997). Created **before** the lens distortion correction. Uniform amplitude over the height in de-warped coordinates. On a 3.6426 u-row lattice, continuous in phase (not snapped to output rows), with an exact 70-site repeat and 35/70 sites occupied. | `artefact_model.md` [HW] |
| F6 | A Bayer-parity / output-sampling beat does not reproduce the lines (corr ≤ 0.13 at the true ratio, 99 % null 0.08). | `artefact_model.md` 1.4 [HW] |
| F7 | **New: the C0114 70-site template is a property of the sensor rows themselves.** In the stock stills raw (IMG07315.ARW, 6048x4024 RGGB, 14-bit, uncompressed), the same-colour vertical residual per row repeats with a 210 plane-row (= 420 sensor-row) period. Fold consistency for B: 0.699 at 210, 0.22-0.32 at 200-220. On a 6-row lattice it matches the C0114 template with corr **0.877 (B)** and **0.834 (R)**; across 300 random permutations of the template the best corr is at most 0.52 (median 0.34). The sites are at raw rows **224 + 6n (R)** and **225 + 6n (B)** mod 420, i.e. one R/G + G/B row pair every 6 rows, occupied by the template. In the stills raw these rows are slightly brighter (+0.4 %) and about 25 % smoother (mean vertical residual 0.0352 vs 0.0445), which is what an interpolation or compensation leaves behind. | `raw_template/` [N] |
| F8 | Absolute phase cross-check: `artefact_model.md` placed the C0114 sites at about s = 222 + 6n (assuming a centred A3 window). F7 places them at raw rows 224/225 + 6n. These agree within 3 rows modulo 420, which supports that both are the same physical rows. | [HW] + [N]; the raw-row to readout-row mapping is [I] |
| F9 | A3 changes these sensor registers (reglist, column 14): **0x0012 0x17 -> 0x1B** (the stills value), **0x002C/0x002E 4/17 -> 0/21** (coarse blocks, the stills/LV values) and the window 0x0728/0x072A 373/1706 -> 299/1780. The A3 rule copies 0x0012/0x002C/0x002E from kit test 24 ("register values the kit changes in every enlarged window: kept"). They are not needed by the +148-row geometry itself. | `og_avcam_sites.h` units 0x046F04E0 / 0x046F0660 / 0x046F0678 (modes 0xF), `opengate_7m3_plan.py` `rule_targets` [O] |
| F10 | Stock modes: 4K24 uses 0x0012 = 0x17 with blocks 4/17. HD uses 0x16 with 4/17. Stills use 0x1B with 0/21 and window 59/2021. Decimated LV uses 0x1A/0x1B with 0/21. | `../static/descriptors.md` [O] |
| F11 | A2 (C0111): top band vertical scale vs stock 1.775 ± 0.001 (sy 1.7738-1.7766), horizontal 1.001. 2.759 sensor rows per output row. Sensor bottom at output row 1446.5 (preview fit). Left half live to row 1429, then a frozen stale (unsqueezed, stock-geometry) frame. Right half live to row 1442, then a dark band at rows 1442-1453, then a second copy of the squeezed image from the sensor top (D = 1453.5 -> 1457.7), covering the upper ~49 % of the sensor. Seam at x = 1920. The right half has the lines and a -7 Cb cast. | `artefact_model.md` 2 [HW] |
| F12 | A2 programming as captured: FE 4016 -> 2388 (6888), RC stock in both axes. The 3:2 case byte does not reach the RC registers. Camcore 0xF3021548 changes 0x4000 -> 0x6666 (A2 only, setter 0x6379A60E). | [O] |
| F13 | The aspect-type id at [sp+0x4C] in CalcRC is written and never read. | `static_resizer.md` 6 [O] |
| F14 | A1 (v19, stock 16:9 RC) and A2 (3:2 RC) both fill about 2/3 of the FE output with the full sensor height (66.0-66.8 % vs 66.7 %). | [HW] + [O] |
| F15 | FE V step per mode: stock 5818 ok, A3 6072 ok (lines), A3p 6236 live view froze, A1/A2 6888 1.5 x over-squeeze. Stock FE records for LV / low-output modes do use steps above 6144 (9598, 14637). | [O] [HW] |

---

## 2. Root cause of the A3 (+148 rows) yellow/blue lines

### 2.1 Conclusion

The lines are caused by a **fixed set of physical sensor rows** (one Bayer row pair every 6 rows, occupied by a
70-site / 420-row template) whose blue (and, more weakly, red) response differs from the neighbouring rows.
- The stock pipeline compensates these rows. Even in the stills raw they appear only as compensated rows: slightly
  brighter and smoother (F7).
- In A3 the compensation does not happen. Those B rows reach the video pipeline about 16 % low (F5), and the 4:2:0
  conversion turns that into Cb lines with a small Y/Cr crosstalk.
- The "yellow cast" is the average of the lines (`artefact_model.md` 1.1).

Status:
- **Proven [HW + N]:**
  - the lines are locked to sensor rows;
  - the same template exists in the stock raw (F7, F8);
  - they appear before distortion correction (F5);
  - they do not depend on the RC or CalcRC (F2).
- **Hypothesis [I]:** that these rows are the on-chip PDAF (phase-detect AF) rows. The a7 III sensor carries dense
  on-sensor PDAF. A 6-row lattice with an irregular 420-row layout and a single-colour deficit is the signature of
  masked focus pixels. Nothing in the data needs a different explanation, but the identity of the rows is not
  proven.

### 2.2 What is ruled out, and why

| Candidate (from) | Verdict | Reason |
|---|---|---|
| CalcRC 15:9 byte / RC crop (first camera report) | **Ruled out** | v19 A3 with the stock 16:9 RC has the same lines at the same strength (F2). |
| RC horizontal upscale 4084 < 4096, `+0x0C`, fractional H start (QEMU candidate c) | **Ruled out** | It exists only in v21, but the lines are in v19 too (F2). Horizontal parameters also cannot make row lines. |
| RC `+0x1C` stale at 5818 (QEMU candidate b) | **Ruled out as the generator** | An RC/FE-row coordinate cannot reproduce a template that is a property of physical sensor rows in a stills raw (F7). It may still be a separate latent bug. |
| FE vertical step 6072 / FE Bayer-phase drift (static report 5, QEMU candidate a) | **Ruled out as the generator** | Same reason as above. In addition, a direct FE-phase model (lattice of 4 FE rows, phase drift 9/128 per site, any window and phase) reaches corr 0.21 with the template [N]. The FE step only maps the defect rows onto output rows. |
| Bayer-parity / output-sampling beat | **Ruled out** | F6. |
| The RC V filter table not matched to the new ratio (static, low) | **Ruled out** | F2 (both RC ratios give the same lines). |

Note on pitch [N]: 4 FE rows = 3.636 output rows, close to the measured 3.6426 u-rows, so "every 4th FE row" was a
tempting reading. It is excluded by F7: the template phase follows sensor rows, and the stills raw has no FE at all.

### 2.3 Why A3 loses the compensation: candidate levers

All four candidates below are sensor-side or DFE-side. They are ranked by prior.

1. **H-L1: sensor 0x0012 = 0x1B (stills value)** [I, highest prior].
   - 4K24 runs the sensor with 0x17. The stills setting (0x1B) is what produces the stills raw. In that raw the
     special rows are only usable after a compensation step on the stills path (F7).
   - In A3 the video path receives the rows as the stills sensor setting delivers them, and the video DFE path does
     not apply the stills compensation.
   - A3 does not need 0x1B for its geometry. It inherited the value from kit test 24 by rule (F9).
2. **H-L2: coarse block 0x002C/0x002E = 0/21** [I]. Also a stills/LV value inherited from test 24.
   - If the row compensation is organised per coarse block, moving the block start from 4 to 0 re-indexes it.
3. **H-L3: a compensation row origin tied to the window start** [I].
   - The window start moves 373 -> 299 (74 units). 74 mod 6 = 2, so a window-relative compensation would miss
     every special row. That matches "all 35 template sites are lines".
   - Shifting the window by a multiple of 6 does **not** help. With the template, the best shift (10 sites = 60
     rows) still leaves 9 of 35 rows uncompensated [N].
   - Under H-L3 only a matching origin register fixes the lines. That register is not yet identified.
4. **H-L4: transfer/line period 823 (stock 836)** [I, low].
   - The special rows might need a longer slot.
   - It is the only timing change in A3. It cannot be tested cheaply, because the period was chosen so that the
     +148 rows fit.

A2 note:
- A2 also sets 0x1B and 0/21 and also shows blue-loss lines with a ~420-sensor-row super-period (F11).
- That its lines are much stronger on the right FE half and grow toward the sensor bottom is **not explained**
  [open].

### 2.4 Discriminating tests (hardware; QEMU first only for applying and REC entry)

| Variant | Units vs v21 A3 | If the lines vanish | If the lines stay |
|---|---|---|---|
| A3k | drop 0x046F04E0 (0x0012 stays 0x17) | H-L1 confirmed; ship A3k | go to A3kb |
| A3kb | drop 0x046F04E0, 0x046F0660, 0x046F0678 | H-L2 (or H-L1 + H-L2) | H-L3/H-L4: static search for the compensation origin (section 5, task S1) |

A failure mode to watch in both variants: if the stock coarse block (4/17) or 0x17 gates rows outside the stock
window, the +148 rows come back black or garbage. That shows as a dark band about 90 output rows high at one frame
edge, a sy different from 0.9575, or a freeze. Such a result is informative, not a regression of the stock path.

---

## 3. Root cause of the A2 vertical over-squeeze and wrap (and A3p)

### 3.1 What happens

- **Programmed [O]:** 4016 rows -> FE step 6888 (1.682) -> 2388 FE rows -> RC 2376 -> 2160 (1.100). That is
  1.85 sensor rows per output row, full height.
- **Delivered [HW]:** 2.759 sensor rows per output row, and the full sensor height ends at output row 1446.5.

Two readings were offered. The numbers decide between them [N]:

| Model | Ratio to stock | Content end (output row) | Register support |
|---|---|---|---|
| FE consumes input at 1.5 x the programmed step (6888 x 1.5 = 10332) (static report, QEMU report) | 10332 / 5818 = **1.7759** | 4016 / 2.5225 / 1.1 = **1447** | No register holds the 1.5; the factor is downstream of every ARM write |
| Output height computed with a 16:9 constant, out = 2160 x 2/3 (measurement report) | 16/9 = 1.7778 | 1440 | **None**: QEMU shows FE out 2388 and RC out 2376 in A2, and no 1440 anywhere |
| Measured | **1.7752 ± 0.001** | **1446.5** | - |

- **The 1.5 x FE model is preferred.** It is within the measurement error on both numbers. The 16:9 model misses
  the ratio by about 2.5 σ, misses the end row by 6.5 rows, and has no register to live in.
- The two models are numerically close only because 6888 x 1.5 / 5818 happens to be near 16/9.

The wrap follows from the same model without extra assumptions [I, strong]:
- After the content (about 1592 FE rows), the FE still has 2388 - 1592 = 796 rows to fill. At 2.52 lines per FE
  row that needs about 2008 more input lines.
- After the vertical blanking (the dark band, about 11 output rows), those lines come from the **next** sensor
  frame: 2008 minus blanking ≈ 1980 rows ≈ 49 % of 4016.
- That is exactly the measured "copy of the upper ~49 % of the sensor" (F11). The drift of D (1453.5 -> 1457.7)
  fits a slightly different line count in the blanking.
- The left FE half evidently stops at the end-of-frame sync. It writes nothing more, so the previous frame's
  pixels stay in the buffer: the stale stock-geometry frame. The right half does not stop.
- The per-half difference (sync handling, the lines, the -7 Cb) is a per-FE-half behaviour. It is not explained.

What triggers the 1.5 x [I, medium-low]:
- The pattern is that FE vertical ratios ≤ 1.5 work (5818, 6072) and those above fail (6236 froze, 6888 gives
  1.5 x).
- Stock records do use larger steps for LV/low-output modes (F15). So the FE can reduce more than 1.5, but
  probably only with a different tap / line-buffer / pre-decimation configuration word that rec 10/25 do not carry.
- Candidates:
  - FE `+0x1214` (256/160, unchanged in all modes);
  - the rest of the FE record words that A2 leaves at stock;
  - camcore 0xF3021548 (0x4000 -> 0x6666, A2 only). This is the one value the firmware itself changes in reaction
    to A2.
- A1 (v19) shows the same 2/3 shape, which is consistent with the same cause.

### 3.2 A3p (+244 rows, FE step 6236) freeze

Not explained. There are two candidates:
- (a) The FE step 6236 > 6144. By the A2 analogy, this should give an over-squeeze plus a wrap, not a freeze. A
  freeze would need a different failure, for example an FE line-buffer overflow at 1.52.
- (b) The A3p transfer timing (period 801, lead 600), which was never validated on hardware.

A3p should not be retried until A3k/A3kb is clean and the 6144 question is answered.

---

## 4. Fix design for the next mod version (v22)

### 4.1 Mode set (writer mode mask bits; v21 bits: A2 = 0, A3 = 1, B = 2, A3p = 3)

| Mode | Content | Units | Changed bytes (writer log "bytes") | Status |
|---|---|---|---|---|
| A3 (keep) | v21 A3 unchanged, including rcfit 0x33 | 204 | 254 | control for the lines |
| **A3k** (new, e.g. bit 4) | A3 **without** unit `0x046F04E0` (u32 0x1317AE15 -> 0x131BAE15; the changed byte is 0x646F04E2, sensor 0x0012). 0x0012 stays 0x17. | **203** | 253 | primary candidate |
| **A3kb** (new, e.g. bit 5) | A3 **without** `0x046F04E0`, `0x046F0660` (0x08040006 -> 0x08000006, byte 0x646F0662, sensor 0x002C) and `0x046F0678` (0x0D11000F -> 0x0D15000F, byte 0x646F067A, sensor 0x002E). Blocks stay 4/17. | **201** | 251 | second candidate |
| A2, A3p, B | Drop them from the menu, or leave them hidden | - | - | FE step > 6144 or REC refused |

What A3k and A3kb keep unchanged from v21 A3 (all the rows of `A3_823_plus148`):
- window 299/1780 (`0x046F13C8` byte 0x75 -> 0x2B, `0x046F13F8` byte 0xAA -> 0xF4; the high bytes stay 0x01/0x06);
- DFE line counts +148 and transfer period 823;
- FE rec 10/25 input/crop 3540 and step 6072 (`0x03E0D9A4` / `0x03E12DA4` 0x16BA1889 -> 0x17B81889);
- the CalcRC tbb byte `0x035D6432` 0x14 -> 0x33, class 5, written last and restored first.

Implementation:
- In `opengate_7m3_plan.py`, give `rule_targets` an exclusion set for reglist offsets: 0x646F04E2 for A3k, plus
  0x646F0662/0x646F067A for A3kb. The generator then splits the three mode-0xF units into a mask without the new
  bits.
- The pages and batches stay those of A3 (15). Each removed unit only changes 1 byte.
- Restore is unchanged: these units are simply not written for the new modes.

### 4.2 RC rectangle

- **Keep case byte 0x33 (15:9).**
  - It is a TBB table byte, read on the data side, and it is proven on hardware (C0114 geometry = prediction).
  - Cost: a 2.1 % horizontal crop, recorded as a 1.021 anamorphic squeeze. Correct it in post by stretching
    vertically 1.0213, or accept it.
  - None of the existing cases fits better:
    - 3:2 crops 12 % of the width;
    - 17:9 (1.889 > W/H 1.7026) crops height below stock;
    - 16:9 gives back the stock field (v19).
- **Optional later: exact 17:10.**
  - Patch the 15:9 case immediates at VA `0x635D649A` (PA `0x035D649A`, `movs r7,#0xF`: 0x0F -> 0x11) and VA
    `0x635D649C` (PA `0x035D649C`, `movs r1,#9`: 0x09 -> 0x0A). That makes 2 more units.
  - FitAspect then keeps the full height: 1762.42 x 1.7 = 2996.1 ≤ 3000.67.
  - **Risk:** these are instruction bytes. The writer does not maintain the av-cam I-cache (`og_avcam_sites.h` code
    note), so a cached CalcRC may ignore them. Test this only as a separate single-variable step after A3k/A3kb.
  - 206:121 (0xCE/0x79) is exact but leaves no margin for PAR jitter.

### 4.3 Alignment constraints and limits

- **Extra rows:** a multiple of 4 (rule). Window start parity unchanged (373 and 299 are both odd). FE crop
  y-offsets stay even. Start + count = 2079 kept (299 + 1780) [O, `fullheight.md` invariant].
- **FE vertical step ≤ 6144**, which caps the input at 2388 x 1.5 = 3582 rows (+190 over stock). A3's 3540 is
  inside. A3p (3636) and A1/A2 (4016) are not.
- **RC:** no vertical alignment exists (offset and height are integer + Q12 fraction, with no even-row rule; static
  report 2). For the full height, the case ratio must satisfy H x num/den ≤ W of the FitAspect input.
- **Special-row lattice:** shifting the window by a multiple of 6 rows does not realign the compensation (2.3, H-L3).
  Do not use that as a fix.
- **Later extension:** +176 rows (FE step round(5818 + 1070 x 176/624) = 6120). Base H 1776.0, W/H 1.6896. The 15:9
  case then gives sx 1.0137, sy 0.9504. 17:10 would crop height there; use 27:16.
  - Only after the lines are fixed.
  - Do not use +188 rows (step 6140), which is too close to the unproven 6144 edge.

### 4.4 Predicted results (SIFT stock -> mode, as in `CAMERA_V21_RESULTS.md`)

| Mode | sx | sy | Lines (Cb row high-pass std) |
|---|---|---|---|
| v21 A3 (control) | 1.0213 | 0.9575 | about 2.3 (as C0114) |
| A3k | 1.0213-1.0216 | 0.9575-0.9577 | < 0.1 if H-L1; about 2.3 otherwise |
| A3kb | 1.0213-1.0216 | 0.9575-0.9577 | < 0.1 if H-L1 or H-L2 |
| A3k + 17:10 (optional) | 1.0015 | 0.9577 | as A3k |

If 0x17 or 4/17 gates the new rows, expect a black or garbage band about 148 sensor rows (about 90 output rows) at
one frame edge, and sy closer to 1.0 over the live part.

Measurement of the lines:
- Use the `lines/scripts/` pipeline: row high-pass on Cb, wall region, stock 0.045.
- Run the template check: fold the de-warped dCb profile at 255 u-rows and correlate with the template. Expect
  corr < 0.1 for a fix.

### 4.5 QEMU validation before the camera

Run one instance at a time, about 12 min each, with `lines/runmode3.sh` (slow wizard and keys, same capture
windows) and the new card. Three runs: A3k, A3kb, plus a restore check.

For each run check:
1. **Apply log:** `final_rb=ok units=203` (A3k) or `units=201` (A3kb), `bytes=253` / `251`, `tbb=14->33 st=ok`.
   Then OFF in stills: `restore ... units restored=203/201 err=0`.
2. **Sensor bank / SIO:**
   - the 0x0012 register write `0xFC0883B4` stays **0x17** (v21 A3 showed 0x17 -> 0x1B);
   - for A3kb, the 0x002C/0x002E values stay stock;
   - window 299/1780 and the receiver/link/imager line counts +148 are identical to v21 A3
     (`p29L_A3-20261216T180125Z-mem`).
3. **FE:** `+0x1204/+0x1208` = 3540 and `+0x1210` = 6072 on both halves.
4. **RC:** ClampToSmaller `a` = 2937.37 x 1762.42 (rcprobes), `+0x18` = 4084, and RC0 `+0x20` = 0x28D35.
5. **No exception monitor and no crash after REC.** QEMU uses no sensor image, so it cannot show the lines or the
   gating. It only proves that the bytes applied and that the REC path accepts them.
6. **Diff:** `setdiff.py` against the v21 A3 run must show only the sensor-register values listed in point 2.

Optional probes in the same runs (cheap, they answer open questions):
- `0x6379A628` (writer of camcore 0xF3021548), with lr;
- `0x63D73F02` (RC `+0x1C` writer), with lr.

### 4.6 Camera protocol

- Record in one load: stock, then A3 (control), then A3k, then A3kb, all on the same scene, about 10 s each.
- Toggle the mod in stills between modes, and confirm each apply in the log.
- **Read the log over USB before pulling the battery** (C0094 was invalid because nothing had been written).
- Decision:
  - A3k clean -> ship A3k (H-L1).
  - A3k lined and A3kb clean -> ship A3kb (H-L2).
  - Both lined -> static task S1 (section 5) before any further hardware test.
  - Black band or freeze -> the row gating needs the stills values; fall back to S1.

---

## 5. Ranked risks

1. **H-L3 is the true cause** (the compensation origin follows the window start), so neither A3k nor A3kb removes
   the lines.
   - Likelihood medium.
   - Cost: one camera session.
   - Mitigation: static task **S1** before or in parallel with the session. Across all drive modes in
     `descriptors.md`, look for a DFE or sensor register field that varies with the window start (59, 371, 373, ...)
     in a way that is consistent modulo 6 or 420. Also search the DFE register lists for a 70- or 140-entry bitmask
     (35 set bits). The exact search of av-cam.bin, idt_cam.bin and the kernel image for the template (both bit
     orders, all rotations) found nothing [N], so the table may be generated, held in the sensor, or stored per row.
2. **Gating:** 0x17 and/or blocks 4/17 do not deliver the 148 extra rows. Result: a black/garbage band, a freeze or
   REC refused.
   - Likelihood medium for A3kb, lower for A3k.
   - Recovery is as for A3p (battery pull); it was harmless before. Restore order is unchanged.
3. **The special rows are not PDAF rows** and the compensation is not a simple on/off. The fix then needs a register
   not yet found.
   - The data (F7) proves only that the rows are special and compensated in stock.
4. **I-cache:** only for the optional 17:10 immediates. The patch may not take effect, or may take effect late
   (mixed geometry across clips). Keep it out of the first test.
5. **The 6144 limit is not the real rule.** A3's 6072 could be marginal (for example temperature- or
   scene-dependent), or the limit could be lower in other frame rates.
   - A3 recorded a stable geometry in two sessions (v19, v21), so this risk is low for A3 itself.
6. **QEMU false confidence:** QEMU validates writes and the REC path, not image content. All line conclusions need
   hardware.
7. **Stale state between modes:** switching mode without OFF/ON wrote nothing in an earlier load. Keep the log read
   as part of the protocol.
8. **The A2 path (open gate) stays blocked** until the FE > 1.5 configuration is found.
   - Static task S2: compare FE records whose steps are > 6144 (LV, 9598/14637) with rec 10/25 word by word, and see
     which word is set only in the large-step records.
   - The alternative is to grow the FE output height (2388 -> about 2680 for 4016 rows at 6144), which means many
     post-FE buffers, ref.H cfg+0x624 and sync+0x14A. That is expensive and must be QEMU-first.

---

## 6. Corrections to the three reports

- **Static report:**
  - "Lines come from the A3 FE Bayer-domain vertical squeeze" is withdrawn as the mechanism. The FE only carries
    sensor-row defects (F7).
  - Its RC findings stand (vertical RC clean, aspect id dead).
  - Its "6144 rule" stands as the best description of A2/A3p, still unexplained.
  - "v19 looked clean because of the RC crop" is superseded: v19 had the same lines (F2).
- **QEMU report:**
  - Candidate (c) (RC horizontal upscale) is ruled out by F2, and (b) (RC `+0x1C`) as the generator by F7.
  - "The decisive run is v19 A3 vs v21 A3" is no longer needed for the lines. Both are lined, and the A3k/A3kb runs
    replace it.
  - Its register map and A2 analysis stand.
- **Measurement report:**
  - The C0114 lattice, template, blue-loss and de-warp results stand and are now tied to physical rows (F7).
  - "A2 = one wrong 16:9 output-height constant" is downgraded. The 1.5 x FE model fits the ratio and the end row
    better, and no register holds 1440 (3.1).
  - Its "6.000 sensor rows" pitch is confirmed independently by the raw (3 plane rows = 6 sensor rows).

## 7. Files

- `raw_template/raw_template.py`: the stills-raw template test (reads `~/Desktop/IMG07315.ARW` only).
  `raw_template/raw_template_out.txt` holds its output and the permutation null.
- Inputs: `static_resizer.md`, `qemu_resizer_diff.md`, `artefact_model.md`, `setdiff_A3.txt`, `setdiff_A2.txt`,
  `../CAMERA_V21_RESULTS.md`.
