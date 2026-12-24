# A38 SYSV camera V interrupt

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: SYSV camera V interrupt.
- Base / IRQ (as recorded): `0xF3402000`, INTID 32.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** ([I] status and enable bit 8, [A] A31 tick)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `sysv-camv-irq`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- rate and phase relative to the CP [U]

## Records

- E9771
