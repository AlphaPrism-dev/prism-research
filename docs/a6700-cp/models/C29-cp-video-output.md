# C29 CP video output units

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP video output units.
- Base / IRQ (as recorded): `0xF1246000`, `0xF1247000`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (`+0x010` bit 0 ready when `(+0x000 & 3) == 3` [A])
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-vout-ready`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- -

## Records

- E9883
