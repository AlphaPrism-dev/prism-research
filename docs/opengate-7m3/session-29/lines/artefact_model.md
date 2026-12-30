# v21 hardware artefacts: quantitative model (C0114 lines, C0111 geometry)

Date: 2026-12-16. Image analysis only (no camera, no USB, no QEMU). Inputs read, never modified:
`~/Desktop/C0110/C0111/C0114/C0115.MP4` (3840x2160 yuvj420p H.264, 23.976p, 264 frames) and
`packs/a7m3-fw404-opengate-v21/medida-v21/IMG07315_preview.png` (1616x1080, full 3:2 sensor).
Native YUV planes were decoded with ffmpeg (no RGB round trip). Every 12th frame was used (22 per clip), plus
30 consecutive C0111 frames. Scripts: `lines/scripts/` (they read scratch YUV dumps; paths are in `yuvlib.py`).

Figures in this folder:
- `c0114_profiles.png`: raw row profile, de-warped profile with lattice sites, zoom, and the scans.
- `c0114_curvature.png`: the lines are curved, with the iso-u curves of the fitted radial model overlaid.
- `c0114_site_template.png`: depth of each site folded mod 70. The columns are constant over the 8 repetitions.
- `c0114_temporal.png`: dCb row profile against frame number.
- `c0111_geometry.jpg`: annotated C0111 frame.
- `c0111_rows.png`: temporal std per row, luma at the content end, Cb per half, period scans.

## 1. C0114 (A3 rows + CalcRC case 0x33 / 15:9) against C0115 (stock)

### 1.1 Measurement
- SIFT affine C0115 -> C0114 (frames 2/10/18; 241/818/832 inliers): sx 1.0212, sy 0.9571-0.9577,
  tx -40.5, ty +51.6. This matches the earlier result. C0115 was warped into C0114 geometry, and the planes
  were differenced (dY, dCb, dCr) as the per-row median over wall columns, excluding the bottle at x 1450-2350.
- The defect is almost only in Cb. Row high-pass std: Cb 2.27 (stock 0.045), Cr 0.22, Y 0.23 (stock 0.10).
  Regression at the line rows: dCr = -0.115 dCb (r = -0.92) and dY = +0.109 dCb (r = 0.96).
  At a line centre, dCb is about -12.5, which gives dY -1.4 and dCr +1.4. In BT.709 full-range RGB that is
  dB of about -24 codes (around -16 % of the wall level), dR +0.9 and dG +0.3. **Each line is a pure loss of
  blue** in that row. Between the lines, Cb differs from stock by only -0.7 to -0.9. The reported cast
  (Cb 121.9 vs 127) is almost all the average of the lines.
- **Temporal stability:** every frame's dCb profile correlates 0.995-0.997 with the 22-frame mean, and the
  median per-row std over time is 0.0 codes. The same rows are hit in every frame over the whole clip. This
  is a fixed pattern, not noise and not something that drifts frame to frame.

### 1.2 The lines are bent by the downstream distortion correction
The sub-row phase of the lines changes across x. Cross-correlating column bands shows that a band halfway
to the edge is offset by -1.6 chroma rows at the top and +1.6 at the bottom compared with the centre. The
lines bow outward, symmetric about the frame centre. I fitted a radial model
`u = yc + (y-yc)(1 + a r^2 + b r^4)`, with `r^2 = ((x-xc)^2+(y-yc)^2)/1920^2` in luma px. Values: a = -0.0315,
b = +0.006, xc = 1920, yc = 1080. With this model the 2-D dCb field becomes a function of u alone:
**R^2 = 0.977, against 0.24 with no de-warp.**
- So the defect is created **upstream of the lens distortion correction**, in a frame where the lines are
  straight. It is not added by the encoder or by any later output stage.
- In u, the line amplitude is uniform over the whole height: about -12.5 Cb at line sites in all eight
  270-row bins, with 50 % occupancy in each. "Strongest in the middle" is a projection effect. Near the
  centre the lines are straight, so a full-width row mean keeps their depth. Near the top and bottom they
  curve, so row means smear them out.

### 1.3 Line positions: a fixed lattice with a 70-site period
Line minima were taken from the de-warped, super-resolved profile (0.5-row bins, 236 lines over u = 73..2095):
- Every spacing is a multiple of about 3.64 rows (3.6, 7.3, 11.0, 14.6, 18.1, 21.7). Phase coherence over
  pitch peaks at **p = 3.6426 u-rows** (coherence 0.83; 0.02 at p ± 0.04). The residual std is 0.36 row,
  and the local pitch is constant over the height (3.639-3.648 in 300-row windows).
- **The positions are not snapped to the output row grid.** frac(u) is uniform (circular R = 0.05), and no
  rescaled integer grid (s = 0.90..1.10) does better than chance (R = 0.24, which is the noise level).
  The lines follow a continuous input-side coordinate. They do not mark output rows where a sampling
  decision flipped.
- **Pitch in sensor rows.** The centre-column u-range for 2160 output rows is 2139.8, and the resize input is
  3524.8 sensor rows (QEMU RC). That gives k_c = 1.6472 sensor rows per u-row, so the lattice pitch is
  **3.6426 x 1.6472 = 6.000 sensor rows** (three Bayer row-pairs).
- **Occupancy.** 554 lattice sites fall in the field and half of them hold a line. Folding the site depth
  gives these R^2 values:

  | fold period (sites) | 2 | 5 | 7 | 10 | 14 | 35 | **70** | 71 | 140 |
  |---|---|---|---|---|---|---|---|---|---|
  | R^2 | 0.14 | 0.24 | 0.21 | 0.48 | 0.45 | 0.56 | **0.968** | 0.03 | 0.98 |

  The pattern is exactly periodic with **70 sites = 420 sensor rows = 255.0 output rows**. A direct period
  scan of the continuous profile peaks at P = 255.00 u-rows with R^2 0.94-0.96, and nothing else comes close.
  Per-site agreement with the 70-site template is 99.8 % on average (worst site 86 %), and 35 of the 70 sites
  are defective. Template (n mod 70, `#` = strong line < -6, `+` = weak line -2..-6, `.` = clean):

  `#..+#.#.+.#+..##..+.#+..#.#.+..#.+#.#.+.#..+.##.+.#..+#.#..##..+#.#.+.`

  Site n sits at u = 0.416 + 3.6426 n (n = 296 is at the frame centre). The template has strong
  period-10 (60 sensor rows) and period-14 (84 sensor rows) components. A model that adds the two explains
  R^2 0.78. Single-beat threshold rules (frac(n a + b) < w with a = p/70..p/280) reach 71 % accuracy at best,
  and AND/OR/XOR of a 1/10 beat and a 1/14 beat reach 77 %. No simple arithmetic rule was found, so the
  template stands as the empirical fact.
- Absolute sensor row (uncertain by several rows, because the A3 window offset is assumed to be centred,
  with its top at about row 238): the sites fall near s = 222 + 6n, that is s ≡ 0 (mod 6).

### 1.4 The requested Bayer-parity beat test (rejected)
The model: output row y samples input row floor(k y + φ), and the line appears where that parity is odd, or
where it flips, or where the step skips a row. The indicator was smoothed for 4:2:0 and correlated with the
de-warped profile at integer y, scanning k over 1.40-2.00 and φ over 0-2:
- Best overall: corr 0.37 ("odd", k = 1.890, φ = 1.46), 0.33 ("flip", k = 1.863) and 0.28 ("skip",
  k = 1.945). None of these k values is physically plausible, since the expected k is 1.63-1.65.
- At the expected ratios: k = 3524.8/2160 = 1.6319 gives corr 0.03, k = 1.6472 gives 0.11, and k = 28/17
  gives 0.13. The 99 % null level for one test is 0.08.
- A 2-row Bayer beat at k of about 1.64 would give an alias at 0.18 cycles/row. The data has no peak there.
  The epoch-fold scan of the profile peaks at 0.0275 (1/36.4 = 10 sites), 0.0196 (1/51 = 14 sites) and
  0.0137 cycles/row.

**Verdict:** the lines are **not** a beat between the output sampling and the 2-row Bayer period. They are a
fixed set of input (sensor-domain) rows, on a 6-row lattice with a 420-row repeat, that each lose about 16 %
of their blue. One numerical coincidence is worth noting: with k = 28/17 exactly (1.64706, inside the
measurement error of k_c), 420 input rows map onto exactly 255 output rows. Nothing else in the data needs
this.

Hypotheses for the mechanism (not tested here):
- (a) The front-end reads or line-buffers the taller window in 6-row groups, and some groups pick up the
  wrong colour row (a B/G row replaced or partly blended).
- (b) A row or DMA buffer whose size is not a multiple of the row length wraps with a 420-row beat.
  (Row length here: 6000 px times the bit depth.)

Both predict that the pattern depends only on the readout geometry, which fits 1.5 below.

### 1.5 Cross-check from C0111
The C0111 right-half lines (section 2.5) repeat about every 150.8 u-rows. At 2.7778 sensor rows per output
row that is about 419 sensor rows, which again points to a sensor-domain period of about 420 rows, even though
the vertical scale differs (2.78 vs 1.65). The evidence is weaker here: fold R^2 0.27-0.33 against a
background of about 0.15. C0110 and C0115 have no lines (row high-pass std 0.047 / 0.045).

## 2. C0111 (A2 + CalcRC case 0x0E / 3:2)

### 2.1 Vertical and horizontal scale
I used SIFT on the region inside each half/band. The squeezed regions were matched after a 1.78x vertical
pre-stretch. Three frames per region; the reference is C0110 (same session, stock geometry) and the RAW preview.
- Top band, against C0110: sy = 1.7738 / 1.7740 / 1.7752 (left) and 1.7751 / 1.7766 / 1.7743 (right).
  sx = 1.0004-1.0020. **The vertical squeeze relative to stock is 1.775 ± 0.001; horizontal is 1.001.**
- Against the preview (0.74504 preview px per row, at 4000/1080 sensor rows per preview px): **2.759 sensor
  rows per output row** vertically, against 1.554 for C0110. The ratio is 1.776.
- Exact interpretation: the vertical step is the horizontal step times 16/9 (1.7778; measured 1.775-1.776,
  within 0.15 %). Equivalently, the whole 4000-row input is mapped onto about 2160 x 2/3 = 1440 output rows.
  The preview fit puts the sensor bottom at output row 1446.5. For a 3:2 input this is what you get if the
  scaler output height is computed with the 16:9 constant (out_h = 2160 x 2/3, or v-step = h-step x 16/9)
  instead of 2160. The A2 "squeeze" is therefore one wrong constant in the vertical output size. Rows are
  not being lost.

### 2.2 Where the content ends (per half)
Measured with temporal std per row (live rows ~0.74, frozen rows ~0.2) and luma discontinuities:
- **Left half (x < 1920):** live from row 0 (sensor top, preview y = 2.3 px, about 0.2 %) to **row 1429**.
  Rows 1423-1429 are a dark smear. Row 1429 corresponds to about 98.8 % of the sensor height, so the last
  ~45 sensor rows are not shown on the left.
- **Right half (x ≥ 1920):** live to about row 1442 (about 99.4 % of the sensor), then a **dark/garbage band
  at rows 1442-1453** (row-mean luma falls to 12 at row 1451), then live content again down to row 2159.
- There is also a thin yellow line at rows about 1388-1396 in the right half.

### 2.3 What the bottom band contains
- **Bottom-left (x 0-1919, rows 1430-2159) is a frozen stale frame.** Its temporal std is 0.22, against 0.74
  for live rows and 0.755 for C0110 in the same region. It maps onto C0110 with an *identity* affine
  (sx 1.0005, sy 0.9999, tx -1.3, ty +0.2; 168 inliers), so it is unsqueezed stock geometry. It is an old
  4K frame that was never overwritten. It is not the same pixels as any C0110 frame (mean |diff| 0.3-1.2),
  so it is probably the last live-view or recording frame before A2 was applied.
- **Bottom-right (x 1920-3839, rows ≥ 1453.5) is a second copy of the squeezed live image, starting again
  from the sensor top.** Matching rows by NCC (0.96-0.995) gives: bottom row y shows top-band row
  y - D, with D = 1453.5 ± 0.5 at y = 1530-1900, drifting to D = 1457.7 at y = 2130.
  So the scale is about 0.6 % smaller (preview fit: sy 0.740 vs 0.7445 for the top). The copy covers top
  rows 0-~705, the upper ~49 % of the sensor. Horizontal geometry matches the top band within about 2 px.
- I tried to tell whether the copy is the same frame re-read or the next frame using noise correlation, but
  it was inconclusive. After removing global per-frame components, the correlation is 0.00 at frame lags
  -2..+2. The H.264 encoder and in-camera NR remove the frame-specific grain this test needs.

### 2.4 Left/right offset at x = 1920
- **Top band: no geometric offset.** At the seam the left and right affine fits to the preview agree to
  0.06 preview px vertically (about 0.1 output row) and 0.1 px horizontally. Strip cross-correlation at
  x 1908-1931 gives +0.4 row (r = 0.86), which is within noise. The halves differ only in where they stop
  and in colour.
- The seam is exactly at **x = 1920**. Temporal std in the bottom band steps from 0.52 at column 1919 to
  0.79 at column 1920, and line energy in Cb jumps by 2x between the 32-px blocks just before and just after
  1920.
- **Bottom band:** left = stale unsqueezed frame, right = wrapped copy (D = 1453.5). These are two unrelated
  pictures, so there is no meaningful row offset between them.
- **Colour:** the right half has a global Cb offset of -7 (118.5 vs 125.5 on the same wall). It is present
  in the top band and in the wrap, together with the lines.
- Reading: two independent half-width writers (2 x 1920 columns). The left one stops after about 1430 rows.
  The right one keeps writing to 2160 rows, so it wraps through the input a second time after a ~11-row
  blanking or garbage gap. Only the right writer's data path has the line defect and the Cb offset.

### 2.5 C0111 lines (right half)
- Cb row high-pass std is 7.7 on the right against 0.78 on the left. The left also shows weak dips in rows
  800-1420. Luma high-pass is 1.09 against 0.20. The lines are also blue-loss lines.
- Unlike C0114, the amplitude grows toward the **bottom of the sensor**: strongest at output rows
  900-1420, which is sensor rows about 2500-3950. The wrapped copy, which shows the sensor top, is as weak
  as the top of the top band. So the amplitude depends on sensor row, not on output row.
- A 6-sensor-row lattice would be 2.16 output rows here. That is below Cb Nyquist (4 luma rows), and the
  radial de-warp fits only to R^2 0.86 (Cb) and 0.56 (Y), so the super-resolution that worked for C0114
  does not resolve the lattice. Only the super-period about 151 u-rows (about 420 sensor rows) is visible.

## 3. Summary for the next step
1. The C0114 lines are a deterministic, frame-locked, sensor-domain row defect: about -16 % blue on a fixed
   half of the rows of a 6-sensor-row lattice, with a 70-site / 420-sensor-row repeat. They are applied
   before distortion correction and are uniform in amplitude. They do not fit a resize-phase/Bayer-parity
   beat (corr ≤ 0.13 at the true ratio).
   Look for a 6-row and a 420-row (or 60/84-row) quantity in the front-end/readout configuration that the
   +148-row A3 window breaks. Examples: line-buffer or DMA chunk size against row count, sensor readout
   group size, or an SIO VMAX/line-timing budget. Do not look in the 4K resizer coefficients.
2. C0111: the vertical output height for the 3:2 input is 2/3 of 2160. Equivalently, the vertical step is
   16/9 times the horizontal step. The fix target is the derived output height or v-step, not the input
   rows. The frame is written by two half-width paths. The left path stops at row 1429. The right path
   writes all 2160 rows, wrapping after an ~11-row gap. Rows the left path never writes keep a stale stock
   frame.
