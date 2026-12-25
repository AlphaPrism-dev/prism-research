# C7 CP PCIe endpoint

Status: opt-in
Audit: partial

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

- E6700037: the inbound offset rule, from the aa-accept4 CRC proof (CP applied 0x0400_0000 for bus 0x8_0400_0000) and the AP MEM route (sony-a6700.c 14718, 18486-18501). The rule is in [L1](L1-ap-cp-pcie.md).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Inbound offset rule: an AP write to bus 0x8_ or 0xB_ lands at CP PA = bus & 0xFFFFFFFF (CP DRAM); no BAR or iATU translation is modelled | E6700037 (reviewer F1); aa-accept4 CRC | AP DMA data and mailbox stores (0x8_0400_0000, 0x8_0010_7F10..7F30) | partial | [I] hardware; [O] run: 0x8_0400_0000 landed at CP PA 0x0400_0000 |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- BAR2 (64-bit) size needs a BAR write [U]; the inbound translation for the AP's writes, including the 0xB_ range, is not modelled (F32-H13, E6700013, E6700029). The offset rule above is a model convention [O]; the hardware behaviour is [I] (E6700037).

## Records

- E9222, E6700013, E6700019, E6700029, E6700037
