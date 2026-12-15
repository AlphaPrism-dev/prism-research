# C1 CPU cluster, 4 cores

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CPU cluster, 4 cores.
- Base / IRQ (as recorded): `tmon_cpu=0x0F`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (Cortex-A15 AArch32 by choice; secondary release via the loader mailbox + `sev`)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-cores=4`, `cp-rr-slice-ns` [param]

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- MIDR never read [U]

## Records

- E9231, E9432, E6700014
