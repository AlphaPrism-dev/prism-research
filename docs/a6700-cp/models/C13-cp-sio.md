# C13 CP SIO

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP SIO (`INT_NO_SIO0..4`).
- Base / IRQ (as recorded): `0xF1005000..0xF100A004`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model**: register window and divisor-timed block completion (INTID 444+ch); Bonobo peer is a default-on **stand-in** derived from the CP parser (X2)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-sio-window`, `cp-sio-xfer`, `cp-sio-idle`, `cp-sio-peer-bonobo`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- F31-H31; SIO bit 29 semantics

## Records

- E9848, E9865, E9870, E9873
