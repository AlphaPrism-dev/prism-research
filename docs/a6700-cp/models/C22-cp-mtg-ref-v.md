# C22 CP MTG reference V

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP MTG reference V (`REF_HD`/`REF_24`).
- Base / IRQ (as recorded): `0xF5410008`/`0xF541000C`, INTID `0xCA`/`0xCD`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** ([I] period and counter, [A] free-running)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-mtg-ref-tick`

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

- E9770, E9771
