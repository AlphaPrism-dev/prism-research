# A39 AP CPU view of DRAM

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: AP CPU view of DRAM (bus view for the cores only).
- Base / IRQ (as recorded): DRAM at `0x4_0000_0000` (4 GiB); low alias from PA 0 below `0xD8000000` for the cores.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: Plan L function rows (CPU low alias of DRAM) are owned by [M1](M1-ap-dram-d8czk.md); this file keeps the option row.

## Status and options

- Status (as recorded): **model** (CPU-only alias; the DMA, SPACC and `pciedma` views are unchanged); the camera's CPU-side behaviour is [A]
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `ap-dram-lo-alias`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- the 32-bit secondary release on the real bus [A] (F32-H7, camera go-ahead)

## Records

- E6700024, E6700025
