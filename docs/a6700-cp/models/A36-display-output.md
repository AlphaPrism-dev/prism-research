# A36 Display output and video-plane mix

Status: missing
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: Display output (panel/EVF/HDMI) and video-plane mix.
- Base / IRQ (as recorded): on the CP (C26, C27, C29).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **missing** on the AP (only the host-side scanout tap); composition and panel output are CP code, modelled in [C38](C38-cp-panel.md)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): see C26, C27, C29

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- panel reader type `0x019CA308` [U]

## Records

- E9480, E9481, E9882, E9883
- E6700053
