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

## Plan AM status (E6700048)

- Power-on path: **partial**. The AP-CP link (the `spi0` chardev, HELLO v4) carries forward and reverse MEM and doorbell lines 3..6 under the existing `pcie-mem-link` (default on; no new option). The CP DMAC and the AP GPL slot route onto it.
- Acceptance run am-b3 (build `9b4a3ed205a2-e1f7ec36`): the CP fills the AP ring (61 messages), the AP consumes 8 and stops; no `First Event From Front`.
- Known differences [A]: reverse stores and pulses apply at the AP's next boundary; CP loads are answered by the paused AP (both within one quantum); the doorbell wire and 0-1-0 pulse stage (E9864 H7).
- Open [U]: why the AP consumer stops after 8 messages; BAR2 sizing and MSI config (plan AM hand-off c, not done); the CP outbound translation beyond the ring pages.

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

- E9412, E9413, E9424, E9580, E9864, E6700027, E6700048
