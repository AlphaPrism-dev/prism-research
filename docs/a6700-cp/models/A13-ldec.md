# A13 LDEC (LZ77 decoder)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: LDEC (LZ77 decoder).
- Base / IRQ (as recorded): `0xF1055000`, INTID 224; input window `0xFC000000` [I].
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (port of the A6400/A6000 model)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `ldec`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- -

## Records

- R5, E9421, E9443
