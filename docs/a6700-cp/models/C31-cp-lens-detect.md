# C31 CP lens detect

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP lens detect.
- Base / IRQ (as recorded): P17.21, Backup `0xF90AA4`/`0xF90AA5`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** ([A] empty mount); LIF parks in state `0x13` with sub-state `0xB` [O]
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-lens-detect-open`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- No lens model. The interface (UART 0xF1001000, pins, frames, handshake, start-up order) is decoded statically in E6700063.

## Records

- E9772, E6700063
