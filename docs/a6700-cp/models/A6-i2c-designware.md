# A6 I2C0/1 (DesignWare)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: I2C0/1 (DesignWare).
- Base / IRQ (as recorded): `0xF1012000` SPI 216, `0xF1013000` SPI 217.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (two DW_apb_i2c masters, AP-09); users `ioexp.ko`, `indctr.ko` not decoded
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `i2c-designware`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- decode the users only if a wait shows up

## Records

- E6700019
