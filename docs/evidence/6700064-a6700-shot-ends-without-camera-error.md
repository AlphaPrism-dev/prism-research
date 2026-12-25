# E6700064 - ILCE-6700 simulator: a shot ends without the camera error screen (shutter unit model and SGC1 stop); no development yet

**Date:** 2026-12-24 · **Type:** Darwin shutter models and CP SGC1 stop; runs. Continues E6700062.

**A shot now ends in live view with the buffer count 1. There is still no developed picture, no JPEG and no file, and
the CP stops about 10 s after the shot.**

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored). Darwin addresses are link addresses
(`darwin_core.bin` is linked at 0x4200).

Emulators `3ef6230`..`4151772` (shutter unit), `827c079` (SGC1 stop).

## 1 What the Darwin firmware does at revision 2 [O code]

- Only `0x69B4(2)` depends on the revision here (callers 0x1588A, 0x158BE, 0x158E4, 0x2BC02).
- The arm (0x2C1A4 to 0x1594A) selects INT00_2 rising, sets DRQSEL bit 28 and programs DMAC channel 6 to copy one word
  from the timer 0x40023004 to a time buffer (input capture by DMA). The completion (IRQ 44, then 0x158FE) posts the
  event. ADC interrupt events are ignored on this path (0x2917E). Disarm: 0x2C16E.
- Each of the three events needs a new rising edge, so INT00 is a position pulse [I].
- The blades are released by P4C := 1 (run `ea-1`).

## 2 Models (default on, `=off` controls)

- `darwin-mcu-rev`: the byte at 0x4002F000 reads a code that gives revision 2. **[A]**: no camera value exists.
- `darwin-shutter`, curtains: after the P4C release the blade sensor (ADC unit 1 channel 8, rest 0x400) goes to 0xC00,
  0x400, 0xC00, with one INT00_2 pulse per position, 1 ms apart. **[A]** values and times. The blades reopen when the
  recharge ends (P65 falls).
- `darwin-shutter`, cam motor: P40 (P41 low) runs a motor with three position switches P25 (INT01), P26 (INT02) and
  P60 (INT16) [I wiring]. Turn 60 ms, coast 3 ms, rest position 40 ms; low windows P25 30 to 5, P26 15 to 25,
  P60 35 to 37 ms. **[A]** all times. A rest with P60 low fails the position check 0x2838A (runs `ea-4`, `ea-5`) [O].
- `darwin-shutter`, busy signal: P65 rises 20 ms after P66 (before: 1 ms). **[A]**; no drive data gives the delay.
- DMAC channels 4 to 7 have their interrupt lines; a repeating ADC scan with a full, overrun FIFO stops its timer.

## 3 SGC1 stop [O code and run]

- The firmware enables SGC1 with +0x1000 = 1 and stops it (routine 0x2668D0) by writing +0x1000 = 0 and polling +0x1010
  bit 16 without sleeping.
- The model now runs the generator while +0x1000 bit 0 is set and stops it at the next frame start, clearing bit 16
  [I: the end of the current frame]. The old stop on the run bit of +0x100C is removed (no firmware write clears it).
- Run `ef-2` (still capture): "SGC1 stopped" at 9.017 s and the restarted generator delivers the still frame. Run `ef-1`
  (live view, menu, playback) does not reach the routine. This closes the SGC1 item of E6700062 section 4.

## 4 Results

- [O] Run `ea-3`: the event state +0x32F goes from 1 to 4 and state 7 passes.
- [O] Run `ea-6` (17 s): the Darwin error report 0x1CD66 never runs, the CP's MkOpen wait ends (0x4927F8 runs,
  0x492420 does not), and the panel is back in live view with the buffer count 1.
- [O] Run `ea-7` (27 s): the CP flag wait 0x48CB86 (bit 0x8000) runs its full 10 s; Stage_OpdEndCallback 0x48CBC0 never
  runs. About 10 s after the shot the CP QEMU stops on an unmapped write at 0xF54C1000. No development start write.

## 5 Corrections of older records

- E6700062 section 4 and NEXT_SESSION: **P11.17 is a CP output**, not a CP input from Darwin. The MkOpen wait ends on a
  low edge of CP P11.15, which is Darwin P1A: a second P1A pulse. Darwin raises P1A again in state 0x18 only after P65
  reads high; with the early P65 the pin was still high and no edge came [O code and runs `ea-2`, `dx-6`].
- E6700062 section 3: the model default revision 1 is replaced by the assumed revision 2; the busy comparator slot is
  not on the revision 2 path.

## 6 Command

```
python -m tools.research.a6700 power-on --sd-card <card.img> --keys <keys> --budget 17 --max-wall 3500
```
`<keys>`: `3000 up tap 100`, `4000 enter tap 100`, `12500 shutter-half press`, `13500 shutter-full tap 1500`,
`16000 shutter-half release`.
