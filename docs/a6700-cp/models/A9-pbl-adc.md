# A9 PBL ADC

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: PBL ADC.
- Base / IRQ (as recorded): `0xF1040000..0xF1041FFF`, INTID 264/265.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (completion, released `0x3FF` derived, latency [A]); key levels from `ap-keys`; live thresholds are raw 10-bit codes
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `adc-complete`; `ap-keys=<file>` [param]

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- AP-17: block unverified on the camera; 32-bit access accepted, upper half RAZ/WI (E6700021)

## Records

- E9212, E9448, E6700017, E6700021
