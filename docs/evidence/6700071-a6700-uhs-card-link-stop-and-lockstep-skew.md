# E6700071 - ILCE-6700 simulator: a 64 GiB UHS-I card, and two stops of the co-simulation fixed

**Date:** 2026-12-25 · **Type:** SD card model, AP-CP link boundary rule, SIO lockstep rule; runs and host tests.

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown.
Run ids are under `artifacts/a6700-work/` and `artifacts/a6700-runs/` (git-ignored).

## 1 UHS-I card (`sd-card-uhs`, default auto, 623bbec)

- [A] A card image above 32 GiB is a UHS-I U3 / V30 card, a smaller one the previous card.
- [O] The driver refuses an SDR104 card without the CMD23 bit and then uses Auto CMD23; QEMU's SDHCI dropped that
  mode bit, so multi-block reads timed out. Fixed.
- [O] Run fi-10: one mount in SDR104, ARW and JPEG on the card, playback, movie position shows a time in minutes and
  no card dialog.
- [U] UHS-II is not modelled. Not run: resumed against cold, three quick shots, host time with a 64 GiB card.

## 2 Link stop after movie to photo (5030263)

- [O] The AP applied CP writes only up to the nominal epoch boundary; a write stamped 1 ns later stayed queued and the
  run ended with a link drain timeout (runs fe-d, fe-d2 on 79ab312). The AP now applies every queued write at its
  boundary. Run fh-2 runs past that point.

## 3 Lockstep skew at an SIO cut (99c75a1)

- [O] Two runs (en-78, fc/r37) stopped with the CP and Darwin epochs one apart after a boundary stop 10 to 12 ns late.
- [O code] The CP asked for an extra stop that Darwin had already passed. A host test reproduces the stop text.
- [I] The window is derived from the code; no co-simulation run has proven the fix.
