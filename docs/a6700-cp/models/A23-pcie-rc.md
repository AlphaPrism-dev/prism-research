# A23 PCIe pcie_i (RC)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: PCIe `pcie_i` (RC).
- Base / IRQ (as recorded): ctrl `0xF7000000`, cfg `0xDFFC0000`, PHY `0xF11C0000` (256 KiB live), INTID 198.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: Link-level rows of the AP-CP PCIe path are in [L1](L1-ap-cp-pcie.md).

## Status and options

- Status (as recorded): **model**: DBI storage, LTSSM/link-up, unrolled iATU (AP-01), live RC capabilities (AP-07), live PHY size (AP-15); RTSTA W1C and gen3-link stand-ins default-on
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `pcie-ep`, `pcie-iatu-unrolled`, `pcie-rc-caps-live`, `pcie-phy-size-256k`, `pcie-rtsta-w1c`, `pcie-link-gen3`, `pcie-phy-sram-ready` (PHY `+0x200AC` bit 2 from the SCU, stand-in [A]), `pcie-ob-aperture` (outbound `0xD8000000..0xDFFFFFFF` follows the enabled iATU regions)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- the 16 KiB PHY SRAM copy to `0xF11D8000` is not modelled [U] (E6700021); the AP PCIe state 7 waits for GPIO P17.7 (PRSNT) to read 1, polarity [U] (F32-H12, E6700029)

## Records

- E9259, E9344, E9349, E6700013, E6700019, E6700021, E6700029
