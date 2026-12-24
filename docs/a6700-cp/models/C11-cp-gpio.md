# C11 CP GPIO (bell out, PRSNT pin)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP GPIO (`a6700-gpio` `0xF101D000`), P18.3/P18.2 bell out.
- Base / IRQ (as recorded): port 18 pins 3/2.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: Shared GPIO base facts (0xF101D000) are owned by [A11](A11-gpio.md); this file states the CP-side pins and the PRSNT net.

## Status and options

- Status (as recorded): **model** (bell out with latch read-back [A])
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-link-bell-out`
- `cp-off-net` (default on): output P1.3 (XPOWEROFF) reaches the AP's C2M_OFF input over the SPI0 link (E6700060).

## Sources audited

- Plan R decode (run u-gates, build 83a6be43e1d8): CP MINI Loader writes to its PRSNT pin, fallback P0.21 (resolver stub 0xFE0A7558 returns -1).
- Writes: WDATA_CLR 0xFE0A7B08, PORTSEL/FUNC_SET 0xFE0A7B20, INEN_CLR 0xFE0A7B38, DIR_SET 0xFE0A7B4C (drives 0); WDATA_SET 0xFE0A7E10 (drives 1) only when Init-Dev 0xFE0A7D40 returns 0. Fallback pin reads 0xFE0A7A44 and 0xFE0A7A84.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Bell out P18.3/P18.2 with latch read-back (`cp-link-bell-out`) | E9410, E9412 | CP link (AP bell path) | yes | [A] read-back |
| P0.21 output during MINI Loader pre-init: WDATA_CLR, PORTSEL/FUNC_SET, INEN_CLR, DIR_SET (pin drives 0) | plan R; E6700006 offsets | CP MINI Loader pre-init | yes | [O] offsets decode |
| P0.21 WDATA_SET (drives 1) only when Init-Dev returns 0 (0xFE0A7D40) | plan R | CP MINI Loader | partial | [O] firmware write; net level in plan R.1 |
| PRSNT net to AP P17.7 (`pcie-prsnt-net`): net = P0.21 output value when DIR is set, else 0 (pull-down) | plan Q.1; plan R.1; E6700030; E6700034 | AP PCIe state 7 | partial | [A] pull-down (owner decision 2026-12-15, committed in emulators 69ab470); run x-gates: AP passes state 7 after the CP's WDATA_SET |

## Code

- hw/arm/sony-a6700-cp.c (CP GPIO, bell out and the PRSNT net); the AP side is in A11.

## Open

- F31-H7
- PRSNT net non-inverted with a board pull-down: committed in emulators 69ab470 (plan R.1; E6700030); the board value is [A]; rows marked partial until verified (owner brief).

## Records

- E9410, E9412, E9864, E6700030, E6700034
