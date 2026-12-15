# A25 PCIe eDMA channel 0

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: PCIe eDMA channel 0.
- Base / IRQ (as recorded): `0xF7380000`, INTID 198 (shared).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (ch 0, banks A/B, link pull and deferred done, GPL-audit fixes); `pciedma` is built into the kernel
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `pciedma`, `pciedma-irq-mask`, `pciedma-strict`, `cp-link-pull`, `cp-link-pull-defer`, `cp-link-pull-slots`, `cp-link-defer-all`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- -

## Records

- E9395, E9406, E9411, E9417
