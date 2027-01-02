# E6700068 - ILCE-6700 simulator: a generic lens with aperture and focus drive; autofocus does not work

**Date:** 2026-12-25 · **Type:** lens model, runs and static decode. Continues E6700063.

**A generic lens is on the mount from power-on, the aperture follows the body and the focus drive moves. With the AF/MF
switch at MF (default) a shot is taken. Autofocus gives no real focus confirmation on main.**

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown.
Run ids name directories under `artifacts/a6700-runs/` or, with a prefix such as `fb/`, `artifacts/a6700-work/`
(git-ignored). CP addresses are `cpapp-b`. The lens values are neutral and ours [A].

## 1 Lens on the mount (`cp-lens`, a6ded71)

- [O] The CP talks to the lens itself (UART 0xF1001000, DMA by the PL080 at 0xF1058000, handshake pins).
- [O] The CP paces the lens with its V line (event unit 2 input 19). The lens sends its own frames after each V; with
  the wrong sequence byte 239 times in a row the CP ends the connection. The requested blocks go in two frames, one
  per item, because the CP's parsers store both lists from the same place.
- [O] AF/MF switch: `cp-lens-mf`, default on (MF). Runs x3 (lens on) and x4 (off): menu, playback, shot, power-off.
- [O] Runs x3 to x6 used the build before the rebase. Run fa-a on a6ded71: the lens start-up and dial work; the panel
  stayed on the processing screen after a long exposure without statistics (see E6700069).

## 2 Aperture

- [O] Run fc/r33: per-V item 0x03 payload byte 3 carries the aperture code the body wants, ramped, also in live view.
  Command 0x2F stays the same at every F-number and is not the aperture command. Landed 7957d4b.

## 3 Focus drive

- [O] Item 0x1F names two positions and the CP takes its reply as the end of the scan; 0x1C stops. The lens moves at a
  finite speed [A] (548b5c7). Run fb/w9 (same code on an older base).
- [O] A lens frame counts for autofocus only if block 0x43 marks it as part of a scan (1a34157). Block 0x41 word 0
  is the focus position [I] (9208414). Command 0x1D moves to a position (8a5615d, f8ad9b2).

## 4 Autofocus

- [O] A missing event was the end of the FOPD focus detection (INTID 0x68). Model `cp-fopd-events`, one start and end
  per live view frame, default on (6a6e08f).
- [O] On 6a6e08f a half press showed a green dot and the full press took a frame (runs fb/v2, fb/v4). The model writes
  no detection data, so that dot was not a measurement. With the scan mark the dot no longer appears (run fb/y5, build
  5fae6176d215, landed rebased as f8ad9b2): the search runs, the camera does not hang, a frame is taken, no green dot.
- [O offline] The CP's judge, run in an emulator of single functions outside the simulator, keeps a contrast peak when
  each lens position has one record. In the runs several records share a position. No run has tested this.
- The branch `fb-af7` (contrast model, one focus result per sensor frame) is **unproven** and not on main.
