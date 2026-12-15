# A34 AP side of the CP link

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: AP side of the CP link (P17.3/P17.4 IRQ 91/92, P18.8/P18.9 doorbell).
- Base / IRQ (as recorded): GPIO pins of A11.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** + **stand-in**: link endpoint, bells (one CP bell = one P17.4 edge), latch, pulses, Icdt DMA, CP pull service
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-stub`, `cp-link-bell`, `cp-link-bell-latch`, `cp-link-bell-pulse`, `cp-link-bell-ch1-pin`, `cp-link-bell-line`, `cp-link-icdt-dma`, `cp-link-serve-pull`, `cp-link-serve-pull-split`; `cp-link=<chardev>` [runner]; `cp-link-snap` [harness]

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- F31-H7: the physical stage between CP P18.3 and the AP GIC input [U]; the P18.8 pad level on the ROM path is 0 [I] (E6700027); the AP-to-CP `0xB_` window (F32-H11)

## Records

- E9412, E9413, E9424, E9580, E9864, E6700027
