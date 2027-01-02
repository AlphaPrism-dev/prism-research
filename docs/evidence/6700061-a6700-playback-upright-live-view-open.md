# E6700061 - ILCE-6700 simulator: playback is upright with the camera's resting posture; live view still does not return from playback

**Date:** 2026-12-24 · **Type:** stabiliser status field (model value); open result. Supersedes E6700059's open turn.

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits `6e6a806` (`cp-camera-posture`), `2d462a9` (comment).

## 1 The turn [O unless marked]

- The firmware chose the turn. The display resize's rotate value comes from appFw `calc_degree_rotate` (0x3216b40; inputs
  exif, panel, setting, mirror, panel angle). Run `pd-5`: exif 0, panel 180, setting 0, mirror 0, panel angle 0, so the
  result made the CP use the backwards write port.
- The panel value follows a UI orientation property. In the real CP RAM both stabiliser (Bonobo) status reply kinds carry
  two acceleration vectors at bytes 10..21, of opposite sign, about one g on the first axis; the model's peer sent zeros.
- `cp-camera-posture=level` (default) puts about one g on that axis; `inverted` and `off` are the controls. Run `pe-1`
  (level): all playback pictures upright, four forward resize jobs and no backwards one.
- [U] The CP code from the vectors to the orientation event is not decoded.

## 2 Return to live view: open

- [O] After a half press the shooting overlay returns, but the video plane keeps the last playback picture (run `pe-1`).
- [O] appFw's transition out of playback waits behind `sequence_playback_vga_cache_yuv`. That sequence sends a YC resize
  request (size 0x44, queue 0x82830752) straight to the CP, gets the first reply (0x10, status 0) and never the second
  (0x18). The CP's resize handler (`ApiResizeRotate`, 0x457de8) never runs for it; decode requests (0x58) complete
  (runs `pf-1`, `pf-2`). `libInfraAvbbc` is not on this path (earlier working note withdrawn).
- [U] Which CP or transport code sends that accept, and where the request goes then. No model was changed.
- [I] The short dark green picture on return (run `pc-3`) is a buffer nothing has written.

## 3 Addresses for the next step

appFw: resize build 0x34bdae0, send 0x34bdc7c, wait returns 0x34bdc90 (first) and 0x34bdca0 (second); decode send
0x34bd23c. CP (`cpapp-b`): SDF receive thread 0x451544 (loop to 0x451724), dispatcher 0x4528fc to 0x453360, execute post
0x452c24, completion 0x4531d0, instance acquire 0x454c84, OSAL send 0x679082.

## 4 Limits and commands

MENU from playback and a second PLAY/return were never run. `pe-1` was not repeated on a later build.

```
python -m tools.research.a6700_sd_fixture --out <card.img>
python -m tools.research.a6700 power-on --sd-card <card.img> --keys <keys> --budget 19
```
`<keys>`: `3000 up tap 100`, `4000 enter tap 100`, `11000 play tap 100`, `14000 wheel +1`, `15500 wheel -1`,
`16500 shutter-half press`, `17000 shutter-half release`.
