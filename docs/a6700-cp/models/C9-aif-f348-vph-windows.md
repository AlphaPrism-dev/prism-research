# C9 AIF/AIC, CAMTDL, F348, RDCL, ZPD, VPH windows

Status: stub
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: AIF/AIC, CAMTDL, F348, RDCL ports, ZPD, VPH window.
- Base / IRQ (as recorded): `0xF3411000..`, `0xF3480000`, `0xF5800000`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stub** storage groups
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-aif-window`, `cp-aif-window2`, `cp-camtdl-window`, `cp-f348-window`, `cp-zpd-window`, `cp-vph-window`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| ZPD pre-read start/end interrupt: INTID 0xA2 (ISR 0x772690), status `0xF5800904` (write 1 to clear), enable `0xF5800908`; bit 0 start (0x262094), bit 4 end (0x2621B4); armed by write port `+0x280` GO | emulators 138603c, run sf-2 | live view and still capture (flag 0x33 bit 0x20000, callback 0x4930E4) | yes (in `cp-camcore-events`, per sensor frame; no data written) | [O] registers and handlers; [I] bit meaning; [A] frame timing; [U] data format |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- live view

## Records

- E9228, E9245, E9247
