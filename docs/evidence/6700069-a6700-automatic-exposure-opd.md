# E6700069 - ILCE-6700 simulator: automatic exposure closes its loop over the OPD unit; F11 does not settle

**Date:** 2026-12-25 · **Type:** OPD and sensor exposure model, runs and static decode. Continues E6700053.

**Live view brightness follows the camera's own exposure control at F2.8. At F11 it cycles and the photo is too bright.**

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown.
Run ids `fc/rN` are under `artifacts/a6700-work/`, `fe-` under `artifacts/a6700-runs/` (git-ignored). CP addresses are `cpapp-b`.

## 1 Decode

- [O code] The exposure control reads the OPD unit (0xF3590000, APB page 0xF3591000): a status word, and a result
  buffer of 99 zones (9 x 11) of 12 bytes each: count and two sums.
- [O] Run fc/r19: the second sum is the zone brightness; it is not divided by the count.
- [O code] Sensor registers: 0x12/13 frame length factor, 0x16/17 shutter position, 0x2E/2F gain code with
  gain = 4095 / (4095 - code). [I] Bit 0 of 0x2D selects the high conversion gain.
- [A] Live view's exposure unit count per frame is a fitted constant; the model puts the OPD tap before digital gain.

## 2 Model and results (`cp-opd`, default on; 79ab312, 7957d4b, 18ef74a)

- [O] Run fc/r23 (branch build of 79ab312): P mode settles at 1/60 F2.8 and stays. r25: compensation +-2 changes the
  picture; r26: S and A settle after a dial step. r31: the JPEG is close to live view. r24 (`=off`): 30".
- [O] Run fc/r33: the aperture follows the body's per-V request (E6700068). r35: M with fixed ISO darkens with shorter
  times. r37: F2.8 photo close to live view.
- [O] Run fe-a (on 79ab312): three JPEGs within about 10 % of the live view's mean level.
- [O] Run fc/r38 (M mode): up to ISO 1600 units x gain equals ISO x time; above it the sensor gain stops at 15.8x.

## 3 Open

- [O] F11: live view cycles between three shutter values with a period of about 0.3 s (r40); the F11 photo is clipped.
  [U] the cause. The conversion gain ratio and register latency are refuted as causes.
- [U] Which statistics movie mode meters with.
- A digital gain stage (branch `fc-dgain`) is **unproven** on the current base and not on main: the runs that showed a
  steady F11 were on an older base, and its landing run was stopped.
