# A15 SDIF0/1, MMC

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: SDIF0/1, MMC.
- Base / IRQ (as recorded): `0xF10D2000`/`0xF10D4000` INTID 212/214; `0xF10D8000` INTID 210; card detect SCU `0xF1388F44` bits 24/25.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status: mmc0 slot **model, default on** (`generic-sdhci` + `sd-card`, sdhci `v4-blkcnt32`); the controller always exists, the slot is empty unless an `A6700_SD` image is attached (IF_SD index 1); the SCU word 0xF1388F44 bit 24 follows the card (1 = empty, active low) [I: mcmn_drv polls it, no IRQ import]; MMC2 (`0xF10D8000`, INTID 210) carries the Wi-Fi SDIO card, model default on (`bcm-wlan`, [X4](X4-wifi-bt.md)); SDIF1 `0xF10D4000` **missing**
- Options (`=off` controls; default on; names checked against a6700_options.json): `sd-slot`, `sd-card-detect` (inert without `sd-slot`). Record: artifacts/a6700-work/ca-sdslot.md

- `sd-card-uhs` (default auto): a card image above 32 GiB is a UHS-I U3/V30 card (SDR104, CMD19, Auto CMD23) [O run][A size rule]; UHS-II not modelled (E6700071).

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- AP-12 (waits for the Wi-Fi path decision)

## Records

- E9461, E9462, E6700071
