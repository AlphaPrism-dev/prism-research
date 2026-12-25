# C19 CP hardware JPEG codec, 5 units

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP hardware JPEG codec, 5 units.
- Base / IRQ (as recorded): `0xF55A0000 + n*0x10000`, INTID `0x8E + n`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status: **model**: decode and encode. The firmware decodes card pictures and encodes developed ones [O runs]; trim and rate != 1 refused. The unit's output starts with the scan header; the CP writes the JPEG header [O].
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-jpeg`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- rate 2/4/8, trim
- A restart interval and source blocks other than 8 lines are refused [I]

## Records

- E9464, E9470, E6700059, E6700067
