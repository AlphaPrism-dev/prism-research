# C38 CP panel, mixer and video plane

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2.

## Identity

- Side: CP (Cetus, AArch32).
- Block: mixer units `0xF5540000` onward, VPH panel readers (R4 `0xF42A1400` for video), DSI host `0xF1250000` and the
  panel behind it.
- Clocks, resets and nets: [U].

## Status and options

- Status: **model**, default on: `cp-vfxmix` (mixer with pixels), `cp-panel` (the panel shows the latched buffer),
  `cp-panel-video` (video plane under the OSD), `cp-panel-dcs` (address mode, display off and sleep, DSI done bit). Each has
  `=off`.
- [A] The video plane layout of the live view is a stand-in; plain 4:2:2 is used for playback.

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (emulators checkout).

## Open

- Live view codec, VPH colour matrix and blend order [U].
- Selfie touch axis [U].

## Records

- E6700053, E6700055, E6700059
