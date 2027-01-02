# E6700072 - ILCE-6700 simulator: integration checks and reviews since E6700066, and what they do not cover

**Date:** 2026-12-25 · **Type:** runs on merged builds, read-only code reviews.

**Emulators fd47a9d as a whole has had no co-simulation run: it has host tests and the boot head only. Simulator runs
are paused by the owner.**

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown.

## 1 Reviews

- [O] E6700066 L1 to L3 fixed (ef9153d, runs eq-1, eq-2). The AP engine reset path is untested.
- [O] cd31a72..d320c05: rejected (one decoder stack over-read, seven low); all fixed in 56a2f89 (run et-1).
- [O] 56a2f89..25ac1fe: approved; low findings fixed in 0c74aa9 and 5e847ba (run ff-2).
- [O] 25ac1fe..74361fb (without those two): approved with follow-ups; movie ones landed in 3042399. SPI ones were on a
  branch that the shared PL080 work replaced; whether each is covered there is [U].
- [U] No review of the commits after 74361fb is recorded.

## 2 Integration checks

- [O] fa (a6ded71): lens on, panel steps and resumed equal to cold passed; power-off 12.5 s after a shot and live view
  12 s after a long exposure failed. Both were followed up (E6700067, E6700069).
- [O] fe (79ab312): cold boot, menu, three shots with files, playback, restart with the card, resumed equal to cold over
  all 1158 panel draws, power-off, host tests passed. Movie to photo stopped with a link timeout (E6700071).
- [O] fe saw a moved default boot head. [I] Its method caused that: the recorded head 144,962,536 / 595,665,208 ns was
  measured again on later commits (42ca40a, 3042399, 99c75a1).

## 3 Not covered

- [O] No run of fd47a9d: not the rebased shared PL080, SPI and colour changes, the skew fix or the autofocus changes of
  f8ad9b2 together.
- [O] Do not work on main: photo after the movie position, autofocus, a steady F11 exposure, HEIF, movie recording,
  audio.
- [O] Not checked: thumbnail picture is wrong in its lower lines; savevm rungs do not hold the movie wait bits or the
  SPI and DMA state (boot checkpoint only); host speed of the landed set was not measured.
- Branches `fc-dgain`, `en-sacore` and `fb-af7` are finished but **unproven**; nothing here claims they work.
