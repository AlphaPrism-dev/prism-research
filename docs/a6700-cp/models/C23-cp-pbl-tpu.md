# C23 CP PBL TPU counters

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP PBL TPU counters.
- Base / IRQ (as recorded): `0xF100F000`, `0xF1010000`. E6700041 adds units 3 and 6, `0xF100E000` and `0xF1011000` (conditional paths [I-low]); units 3..6 are the mapped range, units 7 and up collide with cp-i2c (`0xF1012000`) and SPI0 (`0xF1017000`).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (counter reads 0 until written; identity [A])
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-tpu`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- dial pulse setter

## Records

- E9870, E6700041
