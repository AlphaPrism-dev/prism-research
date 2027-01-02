# E6700062 - ILCE-6700 simulator: still capture passes the SGC1 start, the link training and the blade check, and still ends in the camera error screen because the curtain events are missing (NOT WORKING)

**Date:** 2026-12-24 · **Type:** SGC1, timer and Darwin ADC models; open result. Continues E6700058; answers its "who raises the error" [U].

**Still capture does not work: no developed picture, no JPEG, no file.**

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored). Darwin addresses are link addresses
(`darwin_core.bin` is linked at 0x4200).

Emulators commits `89646bf` (SGC1 start bit), `1b7bbf9` (timer channels 4..15), `638b600` (blade sensor), `04de47d` (ADC),
`24e5c85`, `2315710`; prism-research `4e655a007`, `6e799bf91`.

## 1 Passes now [O]

- The SGC1 start request bit clears when the generator takes it: "SGC1 start failed" no longer runs (run `dw-3`).
- CP timer channels 4..15 are wired (INTIDs 413..428): the SLVS-EC link training wait passes (`dw-3`).
- The Darwin blade sensor (ADC unit 1 channel 8) reads closed from the P1A fall after EXP_READY until the drive P66
  changes ([I]; level [A]), and the ADC raises its DMA request only with SCIE set, takes conversion time and restarts on
  SSTR: the blade check at 0x2AA8C passes (runs `dx-6`, `dx-7`). Model file [X1](../a6700-cp/models/X1-darwin.md).

## 2 Who raises the error [O, chain to the screen I]

The Darwin step after the exposure (0x2A83C) reports through 0x1CD66 (class 6); the AP's power manager then logs a shutdown
factor and shows the error screen. The value that carries the Darwin report to the AP factor is [U].

## 3 Why it stays [O code and runs, conclusion I]

- After the blade check the step wants the event state +0x32F (block 0x200036B0) to be 4; it is 1 (report at 0x2AAC4).
  The handler 0x2AB6E advances it on three crossings of the blade sensor seen by the ADC comparator: armed at >= 509
  (10 bit), then < 476, >= 509 and a third event, all between the arm (state 3) and the check (state 7). No interval
  between them is compared.
- The comparator callback slot is per ADC unit. At boot a power-switch watch (unit 1 channel 4, callback 0x26198) takes
  it; the firmware stops that watch after about 1,400 instructions and does not free the slot (run `dx-7`). The first
  curtain crossing therefore runs the old callback and disables the interrupt. No curtain waveform can then finish.
- This path is taken because the revision byte 0x20000715 is 1. It is `(byte 0x4002F000 & 3) + 1` (code at 0x6988), and
  the model answers 0 at 0x4002F000 only because the block is read-as-zero; that address is "Reserved" in the public FM3
  manual. So revision 1 is a model default, not a measurement. [I] The real part reads at least 1 there (revision >= 2),
  where the blade events come from the DMA completion (0x142C0) paced by INT00 (0x1594A). [U] what drives INT00, and
  what else the revision changes (`0x69B4(n)` is used in other places).
- No curtain model was written.

## 4 Also open

- The CP's MkOpen wait (input P11.17 from Darwin, not identified) still times out after 0.5 s; it is not the cause of the
  error.
- The firmware stops SGC1 by clearing +0x1000 and polling +0x1010 bit 16 (routine 0x2668D0); the model stops only on the
  run bit of +0x100C.
- No start write to the development units (0xF4000000..0xF43FFFFF) or the JPEG encoder (0xF55A0000..) was seen.
  `cp-jpeg` decodes only.
- [I] After a shot the ADC blade scan keeps a 2 us timer running until the next unit 1 read (host speed only).

## 5 Command

```
python -m tools.research.a6700_sd_fixture --out <card.img>
python -m tools.research.a6700 power-on --sd-card <card.img> --keys <keys> --budget 17 --max-wall 3500 \
  --window-trace "mem=off,cov" --window-trace-dw "mem=on,cov,watch=0x426680A8+4:w"
```
`<keys>`: `3000 up tap 100`, `4000 enter tap 100`, `12500 shutter-half press`, `13500 shutter-full tap 1500`,
`16000 shutter-half release`. Add `--boot real` to trace from power-on.
