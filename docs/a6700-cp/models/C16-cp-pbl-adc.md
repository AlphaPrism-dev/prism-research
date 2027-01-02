# C16 CP PBL ADC

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP PBL ADC.
- Base / IRQ (as recorded): `0xF1040000` unit 0, `0xF1041000` unit 1, INTID 452/453.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (released `0x3FF` [A], continuous mode, no key injection)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-adc`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- retail keymap with dial entries [U]

## Records

- E9447, E9870
