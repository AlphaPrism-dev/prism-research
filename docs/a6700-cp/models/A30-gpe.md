# A30 GPE0/GPE1 (2D engine)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: GPE0/GPE1 (2D engine).
- Base / IRQ (as recorded): `0xF3090000` INTID 54/55, `0xF3190000` INTID 56/57.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model**: C-FIFO execution, S-FIFO ack, draw ops, SPC sprites and CME start; scanout tap default-on (host observation)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `gpe-execute`, `sfifo-complete`, `gpe-draw`, `gpe-draw-spc`, `display-scanout`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- blend byte order [I]; AP-17: GPE1 unverified

## Records

- E9444, E9445, E9846, E6700001
