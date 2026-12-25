# A42 AP JPEG units

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Added 2026-12-25 (E6700067).

## Identity

- Side: AP (CXD90057).
- Block: av-cam's hardware JPEG units (the `cp-jpeg` device on the AP bus).
- Base / IRQ: `0xF3020000` [O]; five units.
- Clocks, resets and nets: [U].

## Status and options

- **model**, default on.
- Options (`=off` controls): `apjpeg`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/misc/a6700-cpjpeg.c (`ap-bus`).

## Contract

- A shot uses unit 0 for a decode of the main JPEG and an encode of the same size; then the application records the file [O run er-1].

## Open

- Encode parameters not decoded as registers (chroma sampling, restart) are refused [U].

## Records

- E6700067
