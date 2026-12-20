# Clip template measurements: A3 / A3r / A3s / A2 lines in physical sensor rows

Date: 2026-12-17. Desk work only. There was no USB, camera, QEMU, sudo or /dev/mem use. No input was modified.

Scripts are in `v23/inv/scripts_clip_template/` (s1..s15). They run with `~/.venvs/a7m3-usb/bin/python` (cv2 + numpy;
there is no scipy/matplotlib). Scratch YUV dumps and npz files are in the session scratchpad, not kept.

Plots:
- `clip_template_sites.png`: per-site line depth for A3, A3r and A3s, indexed by physical template site k.
- `clip_template_phase.png`: template phase in sensor rows for each mode, with the window-relative alternative marked.
- `clip_template_c0111.png`: C0111 right-half profile against the raw-anchored template, and the offset scan.

## 0. Inputs

The source files are hashed with sha256 and are read only.

> **NOTE:** C0110/C0111/C0114/C0115 and IMG07315.ARW are no longer on the Desktop. They were read in place from
> `~/Library/Mobile Documents/.Trash/`, and nothing was moved or restored. If the owner empties the iCloud trash,
> these inputs are lost.

| file | sha256 |
|---|---|
| ~/Desktop/C0123.MP4 (stock, v22) | f07ccbd54ab6ac5420dabf82fbbc75be6ae1b587907dba877333b7b09ce01fba |
| ~/Desktop/C0124.MP4 (A3r) | 48718bd00990fd8cd8d1016e59c0ff5c0669fb75c4b3202c24868c7a96dac168 |
| ~/Desktop/C0125.MP4 (A3s) | 25491a75900688adaa84b1c9965480e3420d01b88570bebd0bab48991f3ead98 |
| .Trash/C0110.MP4 (stock, v21, raw scene) | 43680414fc4519a2f49d3e350a413e4c033a3de0baa6fccbda292fd949c33ebf |
| .Trash/C0111.MP4 (A2) | f82d9e5464342b54eabd704f4b39ebff2e419cceedefacce252d9f1ba8ba6f36 |
| .Trash/C0114.MP4 (A3, v21) | fe18766ac29f04127973e76b5e1293614165c7e85b97b6af577a7943e92c5a92 |
| .Trash/C0115.MP4 (stock, v21) | 5fdc3f6812fe7a1646e3cf797f1ecd15af23a794868d5a08ca2e4be2ff111fd3 |
| .Trash/IMG07315.ARW | eeb2c3e4326e34f6fd16a25e1e6bb64791296cf032ac0f16924ed5064232a491 |

New output files (sha256):
- `clip_template_sites.png` 3f6a0f0f28ec497b9fa195e256b859815f78fb35363a7d5715280a5ca43c2199
- `clip_template_phase.png` 35ac111d97c83f3034fdeadedfb34a30dbd5c45d342c5bad81a6127d1448694e
- `clip_template_c0111.png` 0282199f071cecdb1b10e0015a99d43f0495fce9587eed14e0f971bb39b7f0f4

The script hashes are listed in section 7.

## 1. Method (as in artefact_model.md, made general)

1. **Decode.** Native yuvj420p planes from ffmpeg, every 12th frame. Frame counts: C0114 22, C0115 22, C0123 15,
   C0124 18, C0125 23, C0111 22, C0110 22.
2. **Difference against stock.** The stock clip is SIFT-affine-warped into mode geometry, as in `a114.py`/`d2.py`.
   - Pairs: C0114 against C0115 (v21), and C0124 and C0125 against C0123 (v22).
   - The result is the frame-mean dCb image.
3. **De-warp.**
   - High-pass the dCb image over 31 chroma rows.
   - Mask the can columns (luma x 1450-2350) and the strongest 10 % of stock vertical gradients.
   - Fit the radial model `u = yc + (y-yc)(1 + a r^2 + b r^4)` (`dist.py`).
   - Build a 0.25-row u profile.
4. **Lattice.**
   - The pitch comes from a phase-coherence scan, and the site offset from the minimum mean profile on the sites.
   - Each site's depth is the minimum of the lightly smoothed profile within ±0.75 u.
   - Fold mod 70 and correlate with the artefact_model template (`#`=1, `+`=0.5, `.`=0) over 70 shifts.
5. **Sensor rows.**
   - Sensor rows per u-row: β = 6 / pitch, using the 6-row lattice found in the raw.
   - Physical anchor: the scene point at the stock output centre (1920, 1080) is mapped into the mode with the
     SIFT affine, giving `y_centre`, and then `s_rel = β (u - u(y_centre))`. This is in sensor rows relative to the
     physical row that stock 4K puts at its output centre. That row is the same in every session, because stock
     geometry does not change.
   - Raw anchor: C0110 (stock, same scene and session as IMG07315) was SIFT-matched against the raw 2x2-block image,
     plain and radially de-warped. Result: **the stock output centre is raw row 2010.6 ± 0.3** (frames 2/10/18:
     2010.3-2010.9; local and global fits agree; 1.5755 raw rows per stock output row).
   - Cross-check of the raw row origin (not needed for the result): 2079 (stock window centre) - 2010.6 - 59 = 9.4
     dropped rows at the top. That is a symmetric 9/9 split of the 18 dropped stills rows.
6. **A2 (C0111).** The A2 rows are under Cb Nyquist, so the template cannot be read site by site. Instead:
   - Fit a forward model on the right-half Cb profile: template sites at raw rows 224 + 6n (mod 420), each blurred
     with a Gaussian of 5.6 raw rows (one chroma row) and high-passed like the data.
   - Map u to raw rows with a C0111 to raw SIFT fit (8 frames, 4393 right-half inliers, pre-stretched by 1.776):
     `raw_row = -38.64 + 2.80827 u + 0.00327 x`, residual sd 1.46 rows.
   - Scan an extra offset delta from -210 to +210 rows.

## 2. Template extraction: results

| clip | mode | pitch (u-rows) | geometric prediction | de-warp a / b / yc (R^2) | template corr (next) | sites | line sites |
|---|---|---|---|---|---|---|---|
| C0114 | A3 (v21) | 3.6427 | 3.6426 (artefact_model) | -0.0315 / 0.006 / 1080 (0.979) | **0.985** (0.459) | 554 | 35/70 |
| C0124 | A3r | 3.6423 | = A3 | -0.0315 / 0.006 / 1080 (0.976) | **0.712** (0.493) | 553 | **20/70** |
| C0125 | A3s | **3.7052** | 6 / (1.6472 x 0.9575 / 0.9741) = 3.7055 | -0.0310 / 0.006 / 1081 (0.979) | **0.859** (0.444) | 544 | 35/70 |

- The C0114 rebuild reproduces artefact_model.md: the same template at shift 0, with u0 = 0.34 against 0.416.
- The A3s pitch matches the 6-sensor-row lattice at the A3s scale to 0.01 %.
- In A3s the distortion de-warp keeps the same coefficients in output pixels.
- All three are frame-locked. In every mode the per-repetition mean depth is constant over the 7-9 repetitions of
  420 rows, within ±0.4 (s4).

## 3. Phase in physical sensor rows (H-L3 test)

Template site 0 (`#` at k = 0), in sensor rows relative to the stock output-centre row, mod 420 (s3/s13).

| clip | mode | s_rel | anchor spread (3 SIFT frames) | per-repetition phase sd | in raw rows (+2010.6, mod 420) |
|---|---|---|---|---|---|
| C0114 | A3 | **312.8** | ±0.6 | 0.12 | 223.4 |
| C0124 | A3r | **313.8** | ±0.2 | 0.09 | 224.4 |
| C0125 | A3s | **313.0** | ±0.7 | 0.16 | 223.6 |
| IMG07315 raw | stills | | | | **224 (R) / 225 (B)** (raw_template.py) |

The total uncertainty is about ±1 sensor row per mode. It is dominated by the SIFT anchor, plus about ±1 row for the
raw template's own R/B phase.

**Findings:**
1. **The lines are the same physical sensor rows, with the same template index, in A3, A3r, A3s and the stills raw.**
   - A3s minus A3 = +0.2 ± 0.9 rows.
   - A3r minus A3 = +1.0 ± 0.7 rows.
   - Video against raw: 223.4-224.4 against 224/225.
   - This closes VERIFY F8: C0114 template index = raw template index = the same physical rows mod 420.
2. **A model where the lines follow the window start is refuted.** In such a model the lines would be rows where a
   misplaced correction does damage, or rows indexed from the window.
   - It predicts A3s at s_rel 313 ± 30 = 343 or 283, because the window start differs by +30 rows.
   - Measured: 313.0. The difference is more than 30 sigma.
   - A 30-row shift is exactly 5 sites. The template correlation at shift sh ± 5 is -0.07 / -0.03 for A3s, against
     0.86 at sh.
3. **H-L3 proper is consistent with A3 and A3s, but it cannot explain A3r.** H-L3 proper means a stock correction
   table indexed from the window start, with the lines being the defect rows it no longer covers. Origin shifts
   against stock 373:

   | mode | origin shift vs 373 | mod 6 | hits lattice sites? | H-L3 prediction | measured |
   |---|---|---|---|---|---|
   | A3 | -74 | 4 (= -2 rows) | none | all 35 sites uncorrected, full depth, at physical rows | 35/35 at physical rows |
   | A3s | -44 | 4 (= -2 rows) | none | same | 35/35, amplitude 0.93 x A3 (depth-weighted) |
   | A3r | -74 (same window as A3) | 4 | none | identical to A3 | **different: 20/35 sites** |

   A3 and A3s are both off by exactly -2 mod 6. H-L3 therefore predicts that both are fully lined, which is what was
   measured. In that sense the A3s result is fully consistent with H-L3, and it does not separate H-L3 from "this
   window is uncorrected for some other reason".
4. **A table indexed from the coarse scan start is refuted.** The origin would be first - pre = 82 x 0x002C:
   stock 328, A3 0, A3r 164, A3s 328.
   - A3s would have the stock origin and be clean.
   - It is fully lined, uniformly over the whole height.

## 4. A3r: what the triple changes (WHICH rows, and how much)

The 0.61 amplitude is **not** a uniform scale. Line depth per template site, in Cb codes relative to clean sites,
over a ±1.5-row window (s6):

| class | A3 (C0114) | A3r (C0124) | A3s (C0125) |
|---|---|---|---|
| strong S (< -10.5) | 23 sites, -13.71 ± 1.21 | **0 sites** | 22 sites, -13.66 ± 1.49 |
| weak w (-3..-10.5) | 12 sites, -8.84 ± 0.59 | **20 sites, -8.95 ± 0.46** | 13 sites, -9.16 ± 0.69 |
| clean | 35, -0.88 ± 0.51 | 50, -0.44 ± 0.49 (15 of them are vanished A3 line sites: -0.47 ± 0.51) | 35, -0.92 ± 0.45 |

- **The levels are discrete.** Every A3r site is either at the A3 weak level (-8.95 against -8.84) or indistinguishable
  from clean (vanished: -0.47 ± 0.51 against clean -0.43 ± 0.47).
- **No site keeps the strong level.**
- Cross-tab A3 to A3r:

  | A3 class | to w | to clean |
  |---|---|---|
  | S | 16 | 7 |
  | w | 4 | 8 |

- **Vanished sites (k):** 8, 11, 15, 18, 20, 21, 33, 40, 43, 46, 50, 53, 60, 63, 68. These come from s6 (±1.5-row
  window). The ±4.5-row waveform minimum in s5 picks up a neighbour's dip at 11/15/33/46/53/60/63.
- **Present sites (k):** 0, 3, 4, 6, 10, 14, 24, 26, 28, 31, 34, 36, 38, 45, 48, 54, 56, 59, 64, 66.
- **So the triple changes WHICH rows are left uncorrected (15 of 35 sites fully disappear) and HOW MUCH (the strong
  sites drop to the weak level).**
  - It is not a "partial alignment" of one table, because the remaining sites are not shifted. The centroid
    difference A3r - A3 is -0.02 ± 1.2 rows.
  - The selection is identical in every 420-row repetition, so it is not a spatial gradient.
  - Energy check: sum of squared depths, A3r/A3 = 0.31, sqrt = 0.56, against the measured row-HF ratio of 0.61.
- **The strong/weak class is not a fixed property of a physical row.**
  - A3s has the same 35 sites as A3, but a different S/w assignment: S to S 14, S to w 9, w to S 8, w to w 4.
  - For example, k = 0 is S in A3 and w in A3s, and k = 3 is w in A3 and S in A3s.
  - S and w dips have the same width (FWHM 5.1 against 4.9-5.0 sensor rows) and the same centroid (|Δ| < 0.2 row).
    So "S" is not a second defect row displaced inside the 6-row site. It is a larger loss on the same row(s), and
    the S/w level depends on the readout configuration.
- **No simple decomposition.** No decomposition into a 60-row-periodic set plus an 84-row-periodic set reproduces the
  three-level pattern. The best is 17/70 mismatches for A3, 9/70 for A3r and 23/70 for A3s (s7). The per-mode site
  sets stand as empirical facts.

Interpretation (inference): the per-row compensation in this window is not "on/off at a shifted origin". Each defect
row has a residual that takes two non-zero discrete levels (about -9 and about -13.7 Cb, ratio 1.53). Different
readout settings (the triple/pre at the same window, or the window start with the stock triple) change which rows
take which level. A3r cancels 15 rows completely, which shows that this window can be compensated row by row. The
compensation is selected per row by something the triple feeds into, so a table of 420-row-periodic entries selected
by a readout parameter fits better than an origin offset.

## 5. A3 vs A3r absolute offset (side result)

- A3 and A3r have nominally identical geometry (sx/sy agree to 3e-4).
- Their lines sit at u-positions that differ by 2.5 u-rows (4.1 sensor rows).
- The stock-centre scene anchor differs by 3.3 output px (5.4 rows) in the same direction (y_centre 1085.2 in v21,
  1082.1 in v22; A3s 1080.0).
- So the physical-row result holds either way. Either the camera moved between C0115 and C0114 (v21), or the A3r
  readout starts about 4-5 rows from A3. The clips cannot separate the two.
- With a fixed camera in v22: A3s is centred (1080.0 ± 0.5, window centre 2079), and A3r is 2.1 px (3.5 rows) off
  centre.
- Low-confidence lead: the triple/pre change may move the effective first row by a few rows.

## 6. C0111 (A2) right-half lines

- **Profile.** Right half (x 2450-3820, top band, u 40-1370), Cb row-HF sd 6.63; left half 1.05.
- **De-warp.** With vertical anisotropy 1.7764: a = -0.0265, b = 0, yc = 970, R^2 0.864 (0.349 without de-warp).
  - Caveat: yc is at the edge of the search grid. Tested yc 450-970.
- **Fit.** The raw-anchored forward model, binary 35-site template at raw rows 224 + 6n mod 420:
  - **best at delta = +0.5 raw rows**, corr 0.429;
  - best correlation more than 12 rows away from the peak: 0.188 (|corr| 0.235);
  - with A3 / A3s / template weights: 0.428 / 0.417 / 0.402, all at +0.5;
  - with A3r weights: 0.21. A2 matches the full 35-site set, not the A3r subset.
- **Sub-ranges.**

  | u range | best delta | corr | best elsewhere |
  |---|---|---|---|
  | 40-500 | -2.0 | 0.20 | 0.14 |
  | 500-950 | +2.0 | 0.68 | 0.29 |
  | 950-1370 | -0.5 | 0.58 | 0.26 |

  The amplitude grows toward the sensor bottom, as already reported.
- **Left half:** no significant template (0.25 at -85.5, against 0.23 elsewhere).
- **Finding: the A2 right-half lines are the same physical raw rows (±2) as the A3 lines and the stills-raw template.**
  - This holds even though A2 has a rule-consistent triple (0/21/27 at row 61, pre 61), a different window start and
    a different vertical scale (2.808 raw rows per u).
  - Window-start-relative indexing is refuted for A2 too: 61 - 373 = -312, which would move the template by
    -312 mod 420.
  - The A2 confound in VERIFY.md (lines with a rule-consistent triple) is therefore the same physical defect set.
    Whether rows are compensated depends on the per-half path: the left half is almost clean and the right half
    fully lined. The FE per-half words (+0x210, +0x48..+0x98) stay the lead.

## 7. Uncertainty and caveats

- **Phases.** About ±1 sensor row: the SIFT anchor (0.2-0.7) and the lattice fit (< 0.2) in quadrature, plus the
  ±1 row of the raw template's own R/B phase.
- **Template identity.** Identity across modes is exact to the site: the template correlation peak is 0.71-0.99,
  against at most 0.49 at any other shift.
- **Anchor assumption.**
  - The anchor assumes the camera did not move between the stock and mode clips of a session.
  - Within v22, the internal consistency of C0124 to C0125 (y 1079.6 predicted against 1079.8 measured) supports
    this.
  - v21 has an unexplained 3.3 px difference (section 5). It does not change the physical-row conclusion, because the
    lines moved with the scene.
- **C0111** relies on one raw-to-video SIFT map with an x-slope of 0.0033 raw rows/px. Over the analysed band that
  slope smears the lattice by about 4.6 rows. That limits the result to the 420-row template (and its 60/84-row
  content), not the 6-row sites.
- **Depth values** are dCb codes against stock, after a 31-chroma-row high-pass. A3s is measured against C0123
  (different scene from C0114), so absolute depths between sessions carry about ±0.5 code scene error.

Script hashes (sha256, `scripts_clip_template/`):
- s1_diff 58fb30ff...; s2_dewarp 013b8ab3...; s3_lattice 50ed0701...; s4_sites 25dd0ebb...; s5_shape f1e3ccdd...
- s6_class 181959585...; s7_decomp e8fdbf12...; s8_raw 22e4f4a2...; s9_c111 a1ce29f1...; s10_c111map bcf237e9...
- s11_c111fit 0573a033...; s12_c111null b112cf03...; s13_err 363fdc38...; s14_width fa9eb8e1...; s15_plots 74b1d87d...

## 8. Consequences for v23

- **Do not look for a window-start origin register as the whole fix.** Window-start indexing is refuted directly by
  A3s and A2.
- H-L3 survives only in the weak form "the stock table is mis-registered by -2 mod 6 in both A3 and A3s". A3r
  contradicts it as the only mechanism.
- The **readout configuration (triple/pre) selects which physical rows are compensated, and by how much.**
  A3r = (2, 19, 25), pre 135, at row 299 removes 15 of 35 sites and all strong residuals.
  - The most informative next variants keep the A3 window and vary only the triple/pre inputs:
    - (a) A3 window with pre = 45 (the stock pre) by another first-row/triple combination, if the rule allows one.
    - (b) the stock 4K window (row 373) with the A3r triple (2, 19, 25), to see whether that triple damages stock.
    - (c) A3s geometry with the rule triple for row 329, which is (4, 17, 23): already tested = A3s, lined.
  - Since (c) is lined while stock (row 373, same triple) is clean, the triple alone is not sufficient. What matters
    is the combination of the window rows and the triple (for example pre = 1 against 45).
- **A shift test isolating pre at a constant triple:** A3s at row 329 with the stock triple (pre 1) is lined.
  - Proposed: keep the stock triple and move the first row to 371 (pre 43, as in reglist column 17), with +2 rows of
    height. This tests "pre must be about 45" with almost stock geometry.
  - Further proposed: row 349 (pre 21).
  - These are design suggestions, untested.
- **A2:** the same physical set, compensated on the left FE half and not on the right. The per-half FE words remain
  the A2 lever.
