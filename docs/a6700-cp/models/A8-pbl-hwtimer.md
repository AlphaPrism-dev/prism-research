# A8 PBL hwtimer ch0..3

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: PBL hwtimer ch0..3.
- Base / IRQ (as recorded): `0xF1042000 + 0x1000*n`, INTID 232..235.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (`a6700-timer`, 4 MHz)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `hwtimer-irq`, `timer-count-reset`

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

- E9208, E9211, E6700005
