# C28 CP CetusSlvsecMphy (SLVS-EC M-PHY)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP CetusSlvsecMphy (SLVS-EC M-PHY).
- Base / IRQ (as recorded): `0xF1248000`, `0xF1248100`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status: **model**, default on: `cp-slvsec` (PHY and link page) and `cp-imager-p2s` (sensor control channel; unknown sensor
  registers read 0 and are logged). No link data is carried.

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- Link data and lane timing [U]

## Records

- E9877
- E6700052
