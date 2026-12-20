# v23 camera results (2026-12-18)

Pack: packs/a7m3-fw404-opengate-v23 (MLV2.TAR 845f796c..., libJit.so 664b373e...). One battery load, `--run` 49/49.
Clips (copied to ~/Desktop/Test, order given by the owner): C0107 stock, C0108 A3r, C0109 A3rL, C0110 D1, C0111 D2.
The mid-load USB log read before D1 was not done; D1 ran before D2. No freeze, reboot or REC refusal.

## Log (recibo-v23/tmp_bt__mods__opengate_7m3.log)
All applies `tbl=ef897e38dfc051af` (v23), `final_rb=ok st=ok`; all restores `err=0`, `st=off`.
- A3r  units=204 bytes=254 maps=59 / restored=204 maps=15
- A3rL units=206 bytes=258 maps=59 / restored=206 maps=15
- D1   units=203 bytes=230 maps=59 / restored=203 maps=15
- D2   units=199 bytes=221 maps=57 / restored=199 maps=14 (two OG_CFG nothing_written while held=D2: menu browsing, harmless)
Map counts equal the LEEME predictions.

## Measurements (frames t2/t5 in packs/a7m3-fw404-opengate-v23/medida-v23; rowhf.py and SIFT vs C0107)
| clip | mode | Cb row HF | sx | sy | note |
|---|---|---|---|---|---|
| C0107 | stock | 0.035 | 1 | 1 | |
| C0108 | A3r | 1.31 | 1.0201 | 0.9565 | repeats v22 C0124 (1.32, 1.0210/0.9575) |
| C0109 | A3rL | 0.037 | 1.0198 | 0.9562 | stock-level lines, A3r geometry |
| C0110 | D1 | 1.66 | (647 inliers) | | A2-like: content ends near 2/3 height and wraps; halves differ |
| C0111 | D2 | 2.15 | 1.0374 | 0.8431 | full-height content to ~0.87, then black band and wrapped strip |

## Reading
- Lines: CONFIRMED. The cause is the stale DFE PD-row mask origin (0xFC0A1D14/2D14 hi). Origin 246 (324 - 78) clears
  them completely in A3r geometry. A3rL is the first clean extended-height mode (+148 rows, about 88 % sensor height).
- A2 band: the transfer pace (D1, period 707) triggers the 2/3 effect; the FE step (D2) does not (sy 0.843 matches the
  "not trigger" prediction 0.844). Per DESIGN 1.5, full height at 24p is not reachable with 760-word lines inside the
  stock transfer envelope; a different line width / frame rate strategy is needed.

## A3rL deep check (C0109 vs C0107 stock, C0108 A3r)
- Six frames (0.5-7.5 s) and 120 consecutive frames: Cb row HF 0.034-0.037 in every frame (stock 0.021-0.037; A3r
  1.29-1.34). Left and right halves, all ten height tenths, Y/Cr/Cb: all at stock level. No periodic row peak
  (peak/median 6-7 as stock; A3r 29 at about 7.3 rows). No column artefact.
- Sharpness (Laplacian var) 55.6-57.0 (stock 45-58), noise 0.29-0.35 (stock 0.30-0.38), mean YCrCb 149.7/126.9/127.0
  (stock 151.3/126.9/126.8; A3r 150.0). Frame-to-frame difference 0.232 mean (stock 0.257): no flicker or jitter.
- File: H.264 High 3840x2160 23.976p yuvj420p, about 99 Mb/s, same as stock. Top and bottom rows are clean picture.
- Geometry: sx 1.0198, sy 0.9562, so the picture is a 15:9 field squeezed into 16:9 (ratio 1.0665). To restore
  square pixels, scale vertically by 106.65 % (3840x2304, 5:3) in post. Horizontal field is about 2 % narrower than
  stock; vertical field about 4.6 % taller.

## Second A3rL session (~/Desktop/TEST 2): C0116 stock, C0117 A3rL, stills IMG07318.ARW (3:2, 6000x4000)
- Lines: C0117 Cb row HF 0.034-0.035 at t2/t5/t8, equal to C0116 stock (0.034-0.035). Repeats C0109.
- SIFT C0116 -> C0117: sx 1.0212, sy 0.9575 (C0109 1.0198/0.9562).
- Mapped onto the developed stills frame (sips, 6000x4000; SIFT affine):
  - stock C0116: x 1-5979 (99.6 % of the width), y 317-3682 (84.1 % of the height), uniform scale 1.556;
  - A3rL C0117: x 63-5916 (97.6 %), y 237-3751 (87.8 %), scale x 1.524 / y 1.625 (squeeze 1.0666, i.e. 15:9 in 16:9).
  - Unused sensor height with A3rL: rows 0-236 and 3752-3999 (about 12 %).

# v24 camera results (2026-12-18, pack a7m3-fw404-opengate-v24)

Log `packs/a7m3-fw404-opengate-v24/recibo-v24-{a,b,c}`: sequence A3rL (C0121-C0123), A3rL, A3rL17, A3rL, A3rL17; every
apply `st=ok` (A3rL 206/258, A3rL17 208/260 `code_units=2 icache=unverified`), every restore `err=0`. No freeze.
- A3rL confirmation clips (handheld): C0121 S-Log, C0122 saturated purple fan, C0123 ceiling lamp on flat ceiling:
  Cb row HF 0.013 / 0.038 / 0.019, no line pattern even at 20x amplification. Not covered: high ISO low light,
  outdoor sky.
- Tripod scene, mapped onto stills IMG07320.ARW (6000x4000):
  - C0127 (owner: A3rL): x 97.6 %, y 87.8 %, scale 1.524/1.624 = A3rL exactly.
  - C0128, C0129 (owner: A3rL17): x 99.6 % / 99.5 %, y 87.9 % / 87.8 %, scale 1.555/1.625 (ratio 1.045 = 17:10 in
    16:9). **A3rL17 works on the camera: stock width plus A3rL height.** Both clips identical (no torn 17:9).
  - C0126 (owner: "nothing"): x 100 % (framing differs slightly), y 88.2 %, scale 1.560/1.629 (ratio 1.044): this is
    NOT stock; the geometry is A3rL17's. It matches the first A3rL17 ON in the log. Treat C0126 as A3rL17.
  - Lines: Cb row HF 0.029-0.030 in all four (stock level).
- Desqueeze for A3rL17: vertical x1.0458 (3840x2259, 17:10).
- Clean pair with a true stock clip (same scene, photo IMG07321): C0131 stock x 99.5 % y 84.1 %; C0130 A3rL17
  x 99.4 % y 87.7 %. Direct SIFT C0130 vs C0131: sx 1.0013, sy 0.9576 (same width, +4.4 % height). Cb row HF
  0.032 vs 0.031. **A3rL17 confirmed against stock: same width, +3.6 points of sensor height, no lines.**
