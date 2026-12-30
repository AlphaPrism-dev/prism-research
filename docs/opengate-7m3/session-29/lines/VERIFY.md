# Adversarial verification of `lines/SYNTHESIS.md`

Date: 2026-12-16. Desk work only:
- no USB or camera access;
- no QEMU run (none was running; no run was needed, because the new variants have no card yet and QEMU cannot show
  the lines);
- no input file was modified. The only new file is this one.

Verdicts:
- **CONFIRMED**: re-derived or re-measured here, and the result holds.
- **PLAUSIBLE**: consistent with everything checked, but not proven, or not re-checked.
- **REFUTED**: contradicted by the bytes, the arithmetic or a stronger reading of the evidence.

## 0. Bottom line

1. **The central A3 finding holds: the 420-row line template is a property of physical sensor rows.** I re-ran
   `raw_template.py` and got byte-identical output (B corr 0.877, R 0.834, fold 0.699 at 210).
   - Two robustness tests were new: the template is found with the **same phase** (B site 0 at raw row 225 mod 420)
     separately in the top and bottom halves of the raw and in four different column bands. B corr is 0.72-0.89
     and R corr 0.56-0.85.
   - The RC/CalcRC causes and the FE-phase cause therefore stay ruled out.
2. **The fix design (A3k / A3kb) rests on a wrong reading of the sensor registers, and it should be replaced.**
   - 0x0012, 0x002C and 0x002E are **not** independent "stills vs 4K" settings. They form one triple, fixed by the
     window first row. The kit itself states the rule (`arcane-kit/.../K2_open_gate/helper/emu_m3og.py`, v14 notes in
     `m3og.py`), and I checked it against all 9 used stock reglist columns, 9 of 9:
     `0x002C = 2*floor(first/164)`, `0x002E = 21 - 0x002C`, `0x0012 = 27 - 0x002C` (minus 1 in the decimated
     columns, where 0x0717 > 2). The pre-window scan is `pre = first - 82*0x002C`: 45 for stock 4K and at most 163
     in any stock mode.
   - For A3 (first row 299) the rule gives **(0x002C, 0x002E, 0x0012) = (2, 19, 25)**, pre = 135.
   - v21 A3 writes (0, 21, 27), the kit test 24 values for first row 61. That gives pre = 299, outside every stock
     mode.
   - **A3k** (0x0012 = 0x17 with 0/21) is a combination that occurs in no stock column and no kit test.
   - **A3kb** (4/17/0x17 with first row 299) gives pre = -29: the window would start 29 rows before the coarse scan
     start. The kit placed its own test 16 at first row 329 precisely so that pre = 1 with the 4K triple.
   - Replace both variants with **A3r = A3 with the rule triple (2, 19, 25)**, which is exactly what kit test 17
     used. Optionally add **A3s = +88 rows at first row 329 with the stock triple untouched** (kit test 16
     geometry). See section 3.
3. **The A2 "1.5 x" arithmetic is right. Its trigger is not established.**
   - The numbers re-derive exactly (1.7759 / 1447 / 2.7747 sensor rows per output row).
   - The stated trigger, "FE V step > 6144", is perfectly confounded with two other variables. The transfer period
     is 836 / 823 / 801 / 707 and the rows are +0 / +148 / +244 / +624, all monotone in the same order as the steps
     5818 / 6072 / 6236 / 6888.
   - A2's period of 707 is below the stock minimum of 800.
   - Stock FE records use V steps 9598 and 14637, and the 4K record's own H step is 6281. So 6144 is not a hardware
     limit of the FE as such.
   - "The FE consumes 1.5 x" and "the sensor/DFE delivers 2/3 of the lines over the full height" predict identical
     geometry, including the wrap.
4. **Stock behaviour, PAL, stills and restore:** no new risk from the proposed changes. A3-family modes are refused on
   50 Hz bodies (`ntsc_only`). Stills use reglist columns 0/1, which are not touched. Restore writes stock only where
   a unit still holds its target. The synthesis omits the C-side changes that new modes need (section 4).

---

## 1. Facts table (section 1 of SYNTHESIS)

| # | Verdict | Reason / re-check |
|---|---|---|
| F1 | CONFIRMED (arithmetic) | sx = 3000.7/2937.4 = 1.0215 and sy = 1688/1762.42 = 0.9578 reproduce the QEMU prediction. The HW values come from `CAMERA_V21_RESULTS.md` (C0114 apply log `units=204 bytes=254 tbb=14->33 st=ok`) and were not re-measured. |
| F2 | PLAUSIBLE | `CAMERA_V21_RESULTS.md` records C0108 (v19 A3) rowHF 0.268 / Cb 121.8. The v19 `recibo-A3/` folder is **empty**, so the v19 A3 apply log is not on disk. The lines and cast in C0108 prove that *something* was applied, but not byte-for-byte that v19 A3 = v21 A3 minus the RC byte. The RC exclusion also follows independently from F7, so the conclusion does not depend on F2. |
| F3 | PLAUSIBLE (consistent with `setdiff_A3.txt`) | The rc0/rc1 pbl diffs are only `+0x0C`, `+0x18` (4172 -> 4084) and `+0x20` (0 -> 0x28D35). There is no vertical RC word. Register semantics are [I]. |
| F4 | CONFIRMED | `0x03E0D9A4`/`0x03E12DA4` stock `0x16BA1889` matches av-cam.bin. The A3 target `0x17B81889` gives 6072 and the A2 target `0x1AE81889` gives 6888 (`og_avcam_sites.h`). In the FE input stage, `setdiff_A3` shows 3392 -> 3540. |
| F5 | PLAUSIBLE (not re-measured) | Taken from `artefact_model.md`. Internal arithmetic checks: pitch 3.6426 x (3524.8/2139.8) = 6.000, and 70 x 6 = 420. |
| F6 | PLAUSIBLE (not re-measured) | Same source. |
| F7 | **CONFIRMED** | Re-run reproduces every number. New checks (scratch `rt2.py`, not kept), B / R best corr: top half of the raw 0.87 / 0.81, bottom half 0.79 / 0.67, columns 0-1500 0.89 / 0.85, columns 1500-3000 0.85 / 0.79. The site-0 phase is the same in every subset (B row 225 mod 420). Template rows are +0.43 % brighter (0.0038 vs -0.0006 mean residual). The permutation null was not re-run; the 210-row fold peak (0.70 vs ≤ 0.32) is independent evidence anyway. ARW layout check: file size 49 104 384 = 430 080 + 6048 x 4024 x 2, so the data is uncompressed and the offset is right. |
| F8 | **REFUTED as a cross-check** (uninformative) | "Agree within 3 rows modulo 420" compares 222 + 6n with 224 + 6n. Any two lattice phases agree within 3 rows mod 6, so the statement carries no information unless the absolute offset is known to better than 6 rows (one site), and it is not. `artefact_model.md` used a 4000-row frame with a centred window (top 238). The registers give first row 299 and stills first row 59. The raw drops 18 of the 4042 stills rows at an unknown split, and the FE/RC crop offsets of A3 are unknown at the ±10-row level. Whether the C0114 template index and the raw template index are the same physical rows mod 420 is therefore **untested**. F7 does not need F8: the shape match scans all shifts and is controlled by the permutation null. |
| F9 | Bytes CONFIRMED; "not needed by the geometry" **REFUTED** | Stock bytes match av-cam.bin. The reglist row bases are `0x646F04D0` / `0650` / `0668`, and column 14 sits at row + 4 + 14, so the changed bytes are at `0x646F04E2` / `0662` / `067A`. Rule copy: `opengate_7m3_plan.py` line 619. But by the stock rule (section 2) a first row of 299 **requires** a change of the triple, from (4, 17, 23) to (2, 19, 25). Only the *value* that A3 copied (0/21/27) is unneeded. |
| F10 | CONFIRMED, interpretation REFUTED | Column values read from av-cam.bin (`0x0012` cols 0..18 = 27, 27, 21, 21, 27, 26, 20, 26, 26, 20, 20, 27, 21, -, 23, 19, 17, 22, 16). The reading "0x1B = stills value, 0x17 = 4K value" is wrong: 0x0012 tracks 0x002C (section 2). |
| F11 | PLAUSIBLE | Not re-measured. Absolute check: with the preview scaled by 4024/4000 rows, the measured 2.759 and 1.554 become 2.7756 and 1.5633. These match the 1.5 x model (2.7747) and stock (5818/4096 x 1.1 = 1.5625). |
| F12 | PLAUSIBLE | From QEMU. 0xF3021548 0x4000 -> 0x6666 is A2-only per `qemu_resizer_diff.md`. |
| F13 | PLAUSIBLE | Static claim, not re-checked. Irrelevant to the fix. |
| F14 | PLAUSIBLE | `static_resizer.md` arithmetic re-checked: 4000 / 1584 = 2.525 and 2.525 / 1.682 = 1.50. |
| F15 | CONFIRMED, wording too strong | FE record scan of av-cam.bin (`0x63E0D798 + 0x540*k`): V step 14637 in 4 records (input 4000 -> 1119) and 9598 in 3 records (2624 -> 1120). H steps 6281 / 7153 / 8127 also exceed 6144. The 9598/14637 figures had no source in any report. |

## 2. New finding: the sensor "block triple" rule

Data (av-cam.bin reglist `0x646F0320`, the columns that have a window):

| col | first row (0x0728/29) | rows (2 x B x k) | 0x002C | 0x002E | 0x0012 | 0x0717 | rule 2*floor(first/164) | pre |
|---|---|---|---|---|---|---|---|---|
| 0, 1, 4 (stills) | 59 | 4042 | 0 | 21 | 27 | 2 | 0 | 59 |
| 2, 3 | 605 | - | 6 | 15 | 21 | 2 | 6 | 113 |
| 6 | 599 | - | 6 | 15 | 20 | 6 | 6 | 107 |
| **14 (4K24)** | **373** | **3412** | **4** | **17** | **23** | 2 | 4 | **45** |
| 15 | 665 | - | 8 | 13 | 19 | 2 | 8 | 9 |
| 16 | 983 | - | 10 | 11 | 17 | 2 | 10 | 163 |
| 17 | 371 | - | 4 | 17 | 22 | 6 | 4 | 43 |
| 18 | 977 | - | 10 | 11 | 16 | 4 | 10 | 157 |

Kit tests (decoded from `m3og_design.h` through `parse_header`; reglist column 14 only):

| kit tests | first row | triple | pre | note |
|---|---|---|---|---|
| 1, 2, 21, 24, 25 | 61 | 0 / 21 / 27 | 61 | full height (A1/A2 = test 24): **rule-consistent** |
| 3, 5, 7, 9-15, 18, 19 | 327 | 0 / 21 / 27 | 327 | kit v14 note: "no stock mode: more than 163" |
| 6 | 281 | 0 / 21 / 27 | 281 | |
| **16** | **329** | **4 / 17 / 23 (stock)** | **1** | "block registers left at the 4K column's values" |
| **17** | **281** | **2 / 19 / 25** | **117** | "the block registers the stock rule gives" |
| v21 A3 | 299 | 0 / 21 / 27 | 299 | not rule-consistent |
| proposed A3k | 299 | 0 / 21 / **23** | - | combination never seen |
| proposed A3kb | 299 | 4 / 17 / 23 | **-29** | window before the scan start |
| **A3r (recommended)** | 299 | **2 / 19 / 25** | 135 | rule-consistent, inside the stock pre range |

Consequences for the root-cause section:
- **H-L1 and H-L2 are one lever, not two.** 0x0012 follows 0x002C in every stock column. A test that moves one
  without the other is not single-variable in any useful sense. It creates an untested combination, so a failure
  would not tell which hypothesis is wrong.
- **There is a new candidate, H-L5:** the pre-window scan is 299 rows in A3 (0/21/27 at row 299), against 45 in 4K and
  at most 163 in stock. Anything indexed from the coarse scan start, such as a per-row correction table or a row
  counter, sees a different row origin. This explains "the special rows are not compensated" as well as H-L1 does,
  and A3r tests both at once.
- **Counter-evidence to keep in mind:** A2 (first row 61, triple 0/21/27, pre 61) is *rule-consistent* and still shows
  blue-loss lines, mainly in the right half and growing toward the sensor bottom. So either the triple is not the
  whole story (the video DFE path may compensate only with the 4K triple, which is H-L1/H-L2 as "triple value"), or
  A2's lines have another cause inside its broken readout. A clean A3r would not by itself prove that (0, 21, 27) is
  what makes lines.
- **H-L3 (window-relative compensation origin)** is not weakened. The F7 raw shows that the stock compensation
  makes the rows *smoother* (interpolation-like). If the compensation is interpolation, applying it to the wrong
  rows would be nearly invisible, so the absence of positive (blue-gain) lines in C0114 does not exclude a shifted
  correction.
- **PDAF identity: PLAUSIBLE, weaker than stated.** In the stills raw the template-row offset is row-wide (B plane:
  per-column difference median +0.36 %, mean +0.43 %, no dominant horizontal period; the largest FFT peak is 4x the
  median). Masked focus pixels would be sparse along the row. C0114's -16 % blue is also a whole-row average.
  "A fixed per-row correction on a 6-row / 420-row layout" fits; "sparse masked pixels" is not supported by these
  data.

## 3. Section-by-section verdicts on SYNTHESIS

### 0 / 2. A3 root cause
| Claim | Verdict | Reason |
|---|---|---|
| Lines are fixed physical sensor rows, not made by RC, CalcRC, FE step or a Bayer beat | **CONFIRMED** | F7 re-run plus the half and column-band robustness checks. The phase is constant across the frame. |
| "The firmware compensates these rows in stock modes" | PLAUSIBLE | Supported: stock 4K C0115 is clean (HF 0.045), and the stills raw has smoother and brighter template rows. "Compensated" versus "never defective in 4K readout" is not separated by any data. |
| PDAF rows | PLAUSIBLE (weakened) | Section 2. |
| Leading lever 0x0012 (H-L1), then 0x002C/2E (H-L2) | **REFUTED as framed** | They are one coupled triple (section 2). Rank instead: (1) triple/pre (H-L1+2+5 together), (2) H-L3, (3) H-L4. |
| H-L3 arithmetic: 74 mod 6 = 2; best realigning shift 10 sites leaves 9/35 | CONFIRMED | Re-computed: min over shifts = 9 misses, at s = 10 and s = 60. The units are rows (start+count = 2079 means the window is centred at row 2079, and start is in rows). |
| H-L4 period 823 | PLAUSIBLE, low | Kit tests 18/19 (live picture) ran at period 814 with 0/21/27 at 327. Their line status is unknown (findings M3-F078 are not on disk). |
| A2 lines unexplained | Agreed | |

### 3. A2 over-squeeze / A3p
| Claim | Verdict | Reason |
|---|---|---|
| Effective vertical rate 1.5 x programmed; 1.7759 vs measured 1.775 ± 0.001; end row 1447 vs 1446.5; 16:9 model worse | **CONFIRMED** | Re-derived. The absolute check with the 4024-row preview scale (F11) also fits. |
| "FE consumes input 1.5 x faster" (mechanism located in the FE) | PLAUSIBLE only | Equally fitted by the sensor/DFE delivering 2/3 of the rows over the full height, in which case the DFE line counters finish on the next frame and give the same wrap. No data separates the two. |
| Wrap = right half continues into the next frame (49 %) | PLAUSIBLE | Partly tautological: the copy covers (2160 - 1453.5) output rows at the same scale, which is 49 % by construction. It does exclude a fixed output height of 1440. The dark band of about 11 output rows (about 30 sensor rows) is the right order for the about 2 % transfer blanking (707 x 4060 versus the frame budget). |
| Trigger = FE V step > 6144 | **REFUTED as established** | Confounded with the transfer period (A2/A1 at 707 < stock minimum 800; A3p at 801) and with the row count. Stock records with V step 9598/14637 and H step 6281 show that 6144 is no FE limit as such. A word-by-word comparison of the big-step records with rec 10 found only heights, crop margins (12 vs 8) and the step itself separating them. No obvious "pre-decimation" flag (first pass; not exhaustive). |
| Lead for the per-half difference | [N] | The two 4K FE records differ at `+0x210` (rec at `0x63E0D798`: 0; rec at `0x63E12B98`: 16184) and at `+0x48..+0x98` (12,8,4,0,4 vs 0,40,0,0,0). If these are the left/right halves (as `qemu_resizer_diff` assumes), they are the first per-half difference to probe for "left stops, right wraps". |
| A3p freeze unexplained, two candidates | Agreed | Add the period confound to (a). |

### 4. Fix design
| Claim | Verdict | Reason |
|---|---|---|
| A3k (drop unit `0x046F04E0`) | **REFUTED (do not build)** | Produces 0x0012 = 23 with 0x002C = 0, a combination absent from every stock column and every kit test. A failure would be uninterpretable. |
| A3kb (drop the three units) | **REFUTED as a safe test** | Pre = -29 with the 4K triple at first row 299. The gating risk is high, not "medium". The kit avoided exactly this with test 16 at row 329. |
| Unit and byte arithmetic (`0x646F04E2` / `0662` / `067A`; 204 -> 203 -> 201 units; 254 -> 253 -> 251 bytes) | CONFIRMED | The stock u32s match av-cam.bin. |
| Keep CalcRC case byte 0x33 | CONFIRMED | TBB at `0x635D6432` = `14 1b 0e 24 2d 33 3c 00`, and `tbb [pc,r3]` at `0x635D642E` (cmp #6). 0x33 lands at `0x635D6498` (`movs r3,#6; movs r7,#0xF; movs r1,#9`), the 15:9 body. The table byte is fetched as data, so there is no I-cache issue. |
| 17:10 immediates `0x635D649A` 0x0F -> 0x11, `0x635D649C` 0x09 -> 0x0A; 1762.42 x 1.7 = 2996.1 ≤ 3000.67; sx 1.0015 | CONFIRMED | The bytes are in av-cam.bin. The I-cache risk is correctly stated. |
| FE cap 3582 (+190); +176 -> step 6120, 15:9 sx 1.0137 / sy 0.9504; 27:16 fits | CONFIRMED arithmetic, rule unproven | The cap rests on the refuted 6144 trigger. Treat it as an empirical envelope ("6072 known good"), not as a rule. |
| Shifting the window by a multiple of 6 does not help | CONFIRMED (under H-L3) | |
| Implementation only via `rule_targets` exclusion set | **Incomplete** | New modes also need these changes in `opengate_7m3.c`: the mode enum, `OG_N_MODES` and the menu, `mode_bit()` (today `1 << (m-1)` for A2..A3P only), `ntsc_only()` (or the new modes run on PAL bodies!), the `order[]` restore list (line 1064), the A3 enable path (`PV_A3_DISABLED`) and the class-5 rcfit unit mask (now 0xA). `OG_BIT_RCFIT` = 0x80, so bits 4 and 5 are free. For A3r, the three units need *new targets*, not an exclusion: `0x1317AE15 -> 0x1319AE15`, `0x08040006 -> 0x08020006`, `0x0D11000F -> 0x0D13000F`. |
| Restore unchanged | CONFIRMED | `og_restore` writes stock only where the current value equals the target. A mode change restores first. |
| PAL | CONFIRMED safe **if** the new modes go into `ntsc_only()` | The reglist units have sys 0 (any). Only the mode-level refusal protects 50 Hz bodies. |
| Stills | CONFIRMED unaffected | Stills drives use reglist columns 0/1, and the mod writes only column 14 (plus 4K-only tables). The mod is written in stills but read at 4K entry. |

### 5. Risks
- Risk 2 (gating): likelihood **high** for A3kb (pre = -29). For A3r it is low to medium: pre = 135 is inside the
  stock range, but (2, 19, 25) is not used by any stock column. Kit test 17 used it, but froze for an unrelated
  reason (link window, fixed in test 18), so it never ran live.
- Static task S1 ("find a field that varies with the window start"): **already answered**. It is the triple itself,
  with the kit's rule.
- Static task S2: done here as a first pass (section 3.3). Next, check whether `+0x210` and `+0x48..+0x98` are per-half
  words and what the FE driver does with them.

## 4. Revised test design (replaces 4.1 / 4.4 / 4.6 of SYNTHESIS)

| Variant | Content | Units vs v21 A3 | Purpose |
|---|---|---|---|
| A3 (control) | v21 A3 | 204 | lines expected (HF about 2.3) |
| **A3r** | v21 A3 with the triple (2, 19, 25): `0x046F04E0` target `0x1319AE15`, `0x046F0660` target `0x08020006`, `0x046F0678` target `0x0D13000F` | 204 (same units, 3 new target bytes) | rule-consistent triple, pre 135. Clean means "triple/pre" (H-L1/2/5). Lined means H-L3/H-L4 or the video-path compensation needs exactly the 4K triple. |
| A3s (optional, second) | +88 rows: first row 329, count 1750 (2 x 1750 = 3500 rows), triple stock 4/17/23 (pre 1, the kit test 16 geometry). FE step round(5818 + 1070 x 88/624) = 5969. Period from the same occupancy rule as A3/A3p. | new generator run | Tests "4K triple + taller window". Clean means the 4K triple is what the video path needs. The rule generator must not copy kit test 24's triple here, so it needs an override. |

Geometry predictions for A3r: identical to v21 A3 (sx 1.0213-1.0216, sy 0.9575-0.9577). The triple does not move
the window.

QEMU checks before the camera (one instance at a time, `runmode3.sh`):
- apply log `units=204 bytes=254 tbb=14->33 st=ok`;
- p2s writes: `0xFC0883B4` = 0x19 (stock 0x17, v21 A3 0x1B), `0xFC08841C` = 2 (stock 4), `0xFC088424` = 19 (stock
  17). The last two addresses are inferred from `setdiff_A3.txt`, where stock writes 4 and 17 there; confirm them in
  the stock run;
- window `0xFC0885FC` = 0x2B and `0xFC088604` = 0xF4, as in v21 A3;
- FE/RC values as in SYNTHESIS 4.5 points 3-4;
- `setdiff.py` against `p29L_A3-20261216T180125Z-mem` shows only those three p2s values;
- no crash after REC; restore `restored=204 err=0`.

## 5. What must still be tested

1. **Hardware A3r vs A3 (same load, same scene, log read over USB before any battery pull).** This is the one
   decisive test for the triple/pre family. The pass criterion as in SYNTHESIS (Cb row HF < 0.1 and template corr
   < 0.1).
2. If A3r is lined: A3s (4K triple). If both are lined, go to H-L3: look for a DFE/sensor row-origin word, or test
   whether the compensation is interpolation (check whether non-template rows shifted by 74 or 148 rows mod 420 in
   C0114 are smoother than average).
3. F8 properly: get the stills raw's row origin (which 18 of the 4042 rows are dropped) and the A3 FE/RC vertical
   crop offsets (QEMU FE `+0x1204/+0x1208` crop start and RC V start). Only then can "same physical rows mod 420" be
   checked against C0114.
4. The A2 trigger: separate the FE step from the transfer period. Candidates are an A3 variant with FE step 6236
   but period 823 (rows unchanged, picture vertically squeezed), or a QEMU-visible check of the DFE line delivery.
   Until then, treat "step ≤ 6072, period ≥ 823" as the known-good envelope, not "step ≤ 6144".
5. Probe the per-half FE words `+0x210` and `+0x48..+0x98` (both 4K records) for the left/right A2 asymmetry.
6. Confirm the v19 A3 apply content (the recibo is missing) if F2 is ever needed as evidence on its own.

## 6. Sources checked
- `bionz-x-research/artifacts/qemu-a7m3-4.04/data-e0791/av-cam.bin` (offset = VA - 0x635C6000): reglist rows, the
  CalcRC switch/TBB/15:9 body, and the FE records `0x63E0D798 + 0x540*k`.
- `a7m3-opengate-lab/mods/opengate_7m3/og_avcam_sites.h` (units 653-692) and `opengate_7m3.c` (mode enum,
  `mode_bit`, `ntsc_only`, `OG_BIT_RCFIT`, restore).
- `a7m3-opengate-lab/tools/research/opengate_7m3_plan.py` (`rule_targets`, the PARAMS tables).
- `arcane-kit/windows/tools/camera_tests/K2_open_gate/`: `helper/m3og_design.h` (decoded with `parse_header`),
  `helper/m3og.c` (test levels 55/56), `helper/emu_m3og.py` (the triple rule) and `m3og.py` (v14/v15 notes).
- `~/Desktop/IMG07315.ARW` (read only): `raw_template.py` re-run, plus the robustness variants.
- `lines/setdiff_A3.txt`, `qemu_resizer_diff.md`, `static_resizer.md`, `artefact_model.md`,
  `../CAMERA_V21_RESULTS.md`.
