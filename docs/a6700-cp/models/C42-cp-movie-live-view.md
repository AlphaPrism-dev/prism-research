# C42 CP movie live view path

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Added 2026-12-25 (E6700070).

## Identity

- Side: CP (Cetus, AArch32).
- Block: capture load words, port ends, STP and VFX job ends, video plane of the movie position.
- Base / IRQ: several CamCore and engine pages; video plane written by the resize engines and read by VPH [O].
- Clocks, resets and nets: [U].

## Status and options

- **model**, default on with the units it extends.
- Options (`=off` controls): `cp-camcore-events`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (`cp_rc_link10`, port ends).

## Contract

- A port's start address has a segment byte beside `+0x20` [O].
- The video plane is one 10-bit plane of 2400-byte lines [O sizes]; its packing is [A].
- The AP returns frames by its sys-V count (A31) [I].

## Open

- Photo after movie: shutter stays disabled (audio DSP completion missing [I]; branch `en-sacore` unproven).
- Recording and audio not modelled.

## Records

- E6700070
