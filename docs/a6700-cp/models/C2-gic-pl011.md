# C2 GIC-400, PL011 x4

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: GIC-400, PL011 x4.
- Base / IRQ (as recorded): CBAR `0xF13A0000`, `0xF1000000`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model**; UART ch1..3 PL011 default-on. Live: the debug shell never starts, printf goes to the klog ring `0x000E0000`
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-uart`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- where `loader_nor` logs

## Records

- E9359, E9409, E6700002, E6700016
