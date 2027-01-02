# A20 USB wrapper / PHY

Status: stub
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: USB wrapper / PHY.
- Base / IRQ (as recorded): `ss_usb` `0xF1080000`, `phy_cr` `0xF10A0000`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stub**; USB PHY SRAM bypass model; `phy_cr` is an opt-in stand-in
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `usbphy-sram-bypass`; opt-in `usb-phy-cr`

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

- E9283, E6700004, E6700005
