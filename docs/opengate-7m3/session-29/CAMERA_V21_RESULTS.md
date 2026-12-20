# v21 camera results (2026-12-16, one battery load, several modes; owner report)

Reference: IMG07315.ARW (stills, no mod), embedded 1616x1080 preview. Clip frames at t=5 s matched with SIFT
(RANSAC affine, clip px -> preview px). Stock 4K 16:9 covers 1.000 x 0.844 of the sensor.

| Clip | Mode (owner) | Result | Sensor coverage (w x h) | clip->sensor scale sx / sy |
| --- | --- | --- | --- | --- |
| C0110 | A3 + 15:9 | clean image | 0.995 x 0.839, top at y=0.080 | 0.419 / 0.420 (square, = stock) |
| C0111 | A2 + 3:2 | broken: top ~2/3 of frame holds the FULL sensor height squeezed; bottom ~1/3 repeats the top (wrap); halves split at x=1920 with yellow line noise on the right half | content 0.996 x 1.00 (starts at sensor top y=0.00) in ~67 % of frame rows | 0.419 / 0.745 |
| - | B | REC refused | - | - |
| - | A3p | live view stuck broken, unaffected by mode changes or USB; battery pulled | - | - |

Logs were not read (battery pulled before USB read), so the applied state of each clip is unconfirmed.

Findings
- A2 reads the whole 4000-row sensor (open gate) through to the encoder, but the vertical scale is 2.76 sensor rows
  per output row instead of the 1.85 needed for 4000 -> 2160 (ratio 1.78, close to 16/9). Content fills ~1440 of
  2160 rows; the rest is stale/wrapped buffer. The A1 "~69 % truncation" (C0023, 2026-12-08) has the same shape
  and is probably the same over-squeeze, not lost rows.
- C0110 shows no extra field (identical to stock). Either the 15:9 byte has no effect on hardware or A3 was not
  applied when it was recorded (unconfirmed without the log).
- Next: find where the resizer/vertical scale for the 4K output is derived (QEMU MMIO diff stock vs A2 during REC),
  and always read the log over USB before pulling the battery.

## Second load: C0093 (stock) vs C0094 (A3 + 15:9, applied in stills per owner)

SIFT C0093 -> C0094: 4718 inliers, sx 1.0001, sy 1.0003, tx +3.6, ty -4.5 px. Clean image, no extra field.
(Both cover 0.905 x 0.761 of the IMG07315 frame: framing differs from that RAW, irrelevant for the A/B.)
Conclusion: on hardware the CalcRC case byte (0x14 -> 0x33) with A3 rows does not change the recorded field.
The QEMU model of the RC input/output was right about the inputs but the 4K movie path on the body evidently
does not take its final crop from this FitAspect result (or the byte did not apply: log still unread).

### Correction after reading the log of this load (recibo-A3v21)

The log shows a single OG_ON with mode=0 (st=off), then menu selections A2, A3, B, A3p, P, 0 that were never
applied ("nothing_written", no toggle OFF/ON after selecting), then OG_OFF. Nothing was written in this load:
C0094 was recorded stock, so the A3 + 15:9 A/B above is INVALID, not a negative result. The C0110 result
(first load, log lost) is therefore also unconfirmed. Only C0111 (A2) visibly changed, so A2 was applied then.

## Third load: C0115 (stock) vs C0114 (A3 + 15:9, applied correctly per owner)

SIFT C0115 -> C0114 at t = 2/5/8 s (645/4486/4761 inliers): sx 1.0212-1.0215, sy 0.9569-0.9578, tx -41, ty +52.
This matches the QEMU prediction (1.022, 0.958): the CalcRC byte works on hardware and A3 + 15:9 records
+4.4 % vertical field (1762 vs 1688 half-units), squeezed 15:9 into 3840x2160 (horizontal 2.1 % anamorphic).
Defect: dense horizontal yellow/blue chroma lines (row high-pass std 0.262 vs 0.020 stock, Cb mean 121.9 vs 127.0),
strongest in the middle of the frame (tenths 4-6), irregular spacing. Looks like rows resampled with the wrong
Bayer row phase (R/G rows taken as G/B) in the vertical resize of the taller input; not present in v19 A3 (C0108),
whose RC output was the stock 16:9 rectangle. See medida-v21/lineas_115_vs_114.jpg.

Log of the third load (recibo-A3v21c) confirms C0114: `apply mode=A3 ... rcfit=auto`, all 15 pages rb=ok incl.
pg=035d6000 n=1, `final_rb=ok units=204 bytes=254 batches=15 tbb=14->33 st=ok`; OFF in stills:
`restore mode=A3 units restored=204 stock=0 skipped=0 err=0`. Clean apply/restore; the lines come from the
geometry, not from a bad write.

## CORRECTION (important): v19 A3 already had the same lines

Re-measured v19 frames (packs/a7m3-fw404-opengate-v19/medida-A3): C0107 stock rowHF Y 0.022, Cb 126.9;
C0108 (v19 A3, stock 16:9 RC output) rowHF Y 0.268, row-Cb HF 2.40, Cb 121.8 - the same yellow/blue lines and
cast as v21 C0114 (0.262 / 121.9). The owner also saw the yellow cast in earlier A3 tests. So the lines are caused
by the A3 sensor/DFE row programming (+148 rows), NOT by the CalcRC 15:9 byte; the byte only exposes the rows.
