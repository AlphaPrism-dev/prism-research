# C20 CP GPE, 2 units x 2 cores

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP GPE, 2 units x 2 cores.
- Base / IRQ (as recorded): `0xF5500000`, `0xF5510000`; INTID `0x7B..0x7E`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (`cp-gpe=sync`, the default: FIFO accounting + PE/SP sync completion; other commands not executed)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-gpe=sync` (`off`/`fifo`)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- -

## Records

- E9502, E9503, E9507
