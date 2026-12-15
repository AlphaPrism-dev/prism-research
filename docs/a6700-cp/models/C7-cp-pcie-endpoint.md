# C7 CP PCIe endpoint

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP PCIe endpoint.
- Base / IRQ (as recorded): EP side of the link.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: Link-level rows (iATU, 0xB_ window, MEM link, PRSNT net) are in [L1](L1-ap-cp-pcie.md).

## Status and options

- Status (as recorded): AP-side endpoint capabilities are the live ones (AP-08); the CP-side `JUMP` answer is an **opt-in** stand-in. Live: 1556:1100, one unassigned 64-bit BAR2, PCIe cap at `0x70`
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `cp-pcie-ep=respond`; AP `pcie-ep-caps-live`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- BAR2 size (needs a BAR write); the inbound window for the AP's writes to the `0xB_` range is not modelled (F32-H13, E6700029)

## Records

- E9222, E6700013, E6700019, E6700029
