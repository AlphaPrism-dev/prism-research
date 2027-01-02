# A4 UART0..4 (PL011)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: UART0..4 (PL011).
- Base / IRQ (as recorded): `0xF1000000 + 0x1000*n`, INTID 250..254.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (+ runctl UART tap); UART3 = BT HCI
- Options (`=off` controls; opt-in; names checked against a6700_options.json): -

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

- E9202, E9399
