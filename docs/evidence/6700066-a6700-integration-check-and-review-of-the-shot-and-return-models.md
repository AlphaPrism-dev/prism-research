# E6700066 - ILCE-6700 simulator: integration check of the merged shutter, SGC1 and AP engine models, and open review findings

**Date:** 2026-12-24 · **Type:** runs on the merged build and a read-only code review. Belongs to E6700064, E6700065.

Labels: [O] observed in a run or source; [I] inferred; [U] unknown.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored). Emulators `cd31a72`.

## 1 Runs [O]

- `ei-a` (real boot): live view moves, MENU opens and closes, PLAY, half press back to live view, a full shot with the
  buffer count 1 and live view 3 s later. The CP did not stop in the 6 s after the shot.
- `ei-b` (same keys, resumed from the boot checkpoint of `ei-a`): the 480 panel frames and the guest times are
  identical to `ei-a`, so the checkpoint holds the new devices' state (no job was in flight at the save).
- `ei-c` (resumed): power-off by the switch from live view; panel black.
- No new "unimplemented device" line against `ea-6` and `eb-7`, and no guest error.
- Not checked: the wheel in playback (the card of this run had no picture), a saved file.
- Host time: about 6 host seconds per guest second in the resumed run, with possible other load on the host.

## 2 Review of `8906696..cd31a72`: approved, three low findings, all open

- L1 (`sony-a6700-darwin.c`): the MFS channel 6 and 7 lines still drive NVIC 42 to 45 unconditionally, so a DRQSEL write
  can drop a pending DMAC channel 4 to 7 line that is then not raised again. Not seen in the runs.
- L2 (`sony-a6700-darwin.c`): IRQ 38 is also raised for DMAC channels 4 to 7, whose status its handler does not clear;
  whether 38 can starve IRQ 44 depends on priorities [U].
- L3 (`sony-a6700.c`): `apsabin` and `aprc` have no reset handler; matters only if the AP is reset in place.
