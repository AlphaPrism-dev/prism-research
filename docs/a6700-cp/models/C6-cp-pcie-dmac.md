# C6 CP PCIe DMAC

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP PCIe DMAC.
- Base / IRQ (as recorded): `0xF6780000`, INTID 403.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (contract C1..C16; CP pulls AP request bodies, split pull, DRAM write)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-dmac-model`, `cp-link-peer-pull`, `cp-link-peer-pull-split`, `cp-link-dram-write`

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

- E9239, E9422, E9424, E9465
