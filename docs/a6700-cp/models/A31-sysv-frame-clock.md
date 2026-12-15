# A31 SYSV frame clock

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: SYSV frame clock.
- Base / IRQ (as recorded): `0xF3402000`, INTID 69.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (16.67 ms tick is a placeholder [A])
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `sysv-clock`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- AP-17: rate unverified on the camera

## Records

- E9212
