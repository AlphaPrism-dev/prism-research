# Session 29 QEMU MMIO comparison (stock / Mode C / dev tbb[0]) at the 4K 24p REC entry

Runs: ~/a7m3-runs/p29stock-*, p29C-*, p29dev-* (runmode2.sh, mem capture 0xFC000000-0xFC1FFFFF + SIO 0xF2405000).
Full table: mmio_diff.md (mmio_diff.py). Stock and dev end in the known no-guard S-Ele crash after the REC entry; C applied
(364 units / 629 B, st=ok) and did not crash.

- Mode C vs stock: 92 PAs differ. The sensor register bank (P2S 0xFC0883xx) carries the mode byte 0x16 -> 0x18 and
  the 0x023C change; receiver/link/imager/ofmt blocks (0xFC099xxx, 0xFC0A1xxx-0xFC0ADxxx) get the crop horizontal
  values. NOT changed: SGC0 timing (0xFC0A11xx) and the transfer period registers 0xFC0A1520/1524. This matches the
  static diagnosis (scripts_locales/sesion-29/static/cbreak.md): the sensor is switched to the crop readout mode while
  line timing and transfer pacing stay at 4K24 values, so no frame is delivered on hardware.
- dev vs stock: 20 PAs differ, all explained by the shorter capture window before the crash (truncated value
  sequences) and SIO burst counters; no sensor mode, receiver, timing or transfer change. Consistent with tbb[0] being
  the output-aspect switch of the resize calculator (digital 3:2 crop after readout).

## Resize calculator input, stock vs A3 (runs p29rcstock / p29rcA3, probes rcprobes.txt)

FitAspect 0x63D4537A in the 4K movie path (ratio record 16:9 = {0x10, 0x9}), input rectangle in Q12 half-sensor units:
- stock: 3000.7 x 1688.4 (= 6000 x 3376 / 2)
- A3 (st=ok, 203 units): 3000.7 x **1762.4** (= 6000 x 3524 / 2)

So A3's extra rows DO reach the RC input; the 16:9 case of the CalcRC aspect switch (tbb byte at 0x635D6432) then
inscribes 3000.7 x 1687.9 again, which is why the hardware clip (C0107 -> C0108) shows sx = sy = 1.000.
Predicted with the aspect case changed (same mechanism as the dev patch, tbb[0] byte):
- A3 + 15:9 (0x33): 2937.3 x 1762.4 -> +4.4 % vertical field, -2.1 % horizontal.
- A3p (3656 rows) + 15:9: 3000.7 x 1800.4 -> full width, +6.6 % vertical.
- A1/A2 (4000 rows) + 3:2 (0x0E): 3000 x 2000 -> full 3:2 open gate.

## v21 validation (runs p29v21A3 / p29v21A3p / p29v21A2, card sd29-v21, RC fit = Auto)

All three applied with final_rb=ok and st=ok, REC entry with no exception monitor (crash=0).
CalcRC in the 4K movie path (FitAspect input -> ClampToSmaller result, Q12 half-sensor units):

| Mode | apply | tbb | RC input | RC output | expected SIFT stock -> mode (sx, sy) |
| --- | --- | --- | --- | --- | --- |
| stock | - | 14 | 3000.7 x 1688.4 | 3000.7 x 1688 | 1, 1 |
| A3 + 15:9 | 204 units / 254 B | 14->33 | 3000.7 x 1762.4 | 2937.4 x 1762.4 | 1.022, 0.958 |
| A3p + 15:9 | 208 / 403 | 14->33 | 3000.7 x 1810.3 | 3000.7 x 1800.4 | 1.000, 0.938 |
| A2 + 3:2 | 208 / 407 | 14->0e | 3000.7 x 2000.0 | 3000.0 x 2000.0 | 1.000, 0.844 (full 6000x4000, 3:2) |

QEMU proves the programming and the geometry chain; it cannot prove that the sensor delivers the extra rows (A1
was truncated at ~69 % on hardware; A2 tests the 0x1524 lead fix).
