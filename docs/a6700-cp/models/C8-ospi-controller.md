# C8 OctalSPI controller (to Adam)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: OctalSPI controller (to Adam).
- Base / IRQ (as recorded): `0xF1054000`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (config idle, RDSR/RDID, PHY ready); Adam side via the opt-in `adam-stub`
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-ospi-model`; opt-in `adam-stub`, `cp-ospi-flash` [input-bound], `cp-ospi-nor`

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

- E9351, E9428, E6700002
