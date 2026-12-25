# E6700070 - ILCE-6700 simulator: movie live view runs and the encoder core answers; photo after movie does not work

**Date:** 2026-12-25 · **Type:** CP movie units, AP sys-V count, encoder command model; runs.

**The movie position gives a moving live view. Nothing is recorded, there is no audio, and after the lever returns to
photo the shutter stays disabled.**

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown.
Run ids `en-` are under `artifacts/a6700-work/en/` and `artifacts/a6700-runs/` (git-ignored).

## 1 Movie live view

- [O] The CP needs its movie units: capture load words, port ends, the segment byte of a port address (without it a
  port wrote over CP code), STP and VFX job ends, and the video plane written by the resize engines (234c277).
- [O] av-cam makes INTID 69 edge triggered and the AP's vertical-sync count stayed at 0 with a held level. [I] A held
  level gives one edge only, so the count never moved and the AP returned no frame. Model `sysv-field-irq`: one edge per field, count unit 1/119.88 s [I]
  (ce0fbfd, 42ca40a).
- [O] Runs en-42, en-43, en-45 (branch builds): 4K 60p live view at 30 draws/s, MENU, back to a live photo view.
- [A] The video plane's packing and colour are the model's own.

## 2 Video encoder core (`imola`, b365982)

- [O] The AP's movie entry waited for ever in the encoder open: the core at 0xF3800000 was not modelled.
- [O] Its firmware is for several MIPS32 processors with custom instructions; it is not executed.
- The model answers the driver's commands and posts "firmware runs" and "init done"; no picture or stream comes back
  [U]. Reply values and timing are [I].
- [O] Run en-78 (branch build da31f04, which also lacked some changes then on main): encoder session opens and closes,
  movie entry works, no shot afterwards. b365982 itself has host tests and the AP boot head only.

## 3 Photo after movie

- [O] The CP's shutter enable word goes to 0 at the lever and never returns (run en-80, unlanded branch build).
- [O] On lever back to photo the AP's exit sequence waits in an audio path request; the CP's zoom noise reduction is
  still in "start sent" since movie entry, so capture is never enabled again.
- [I] The start never completes because the CP's audio DSP core at 0xF5480000 raises no completion (static).
- The branch `en-sacore` (core completion and audio DMA ring) is **unproven**, never run and not on main.
- [U] The dark picture after the return and the record key's effect; recording and audio are not modelled.
