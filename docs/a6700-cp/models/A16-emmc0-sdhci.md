# A16 eMMC0 (Arasan SDHCI)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: eMMC0 (Arasan SDHCI).
- Base / IRQ (as recorded): `0xF10D6000`, INTID 208.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (`generic-sdhci` + patched card, ADMA2-64); CMD21 HS200 tuning and the tuning block read on the live part (E6700020); ROM-boot paths opt-in
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `emmc-live-regs` (tuning, UHS-I); opt-in `emmc-rom-warm`, `emmc-boot-op`, `emmc-rom-sleep`; `emmc-boot-size` [param]

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- host HS200 mode after tuning: kernel "HS200 mode is not enabled" (F32-H5)

## Records

- E9202, E6700004, E6700010, E6700020
