# A29 AP mask ROM (upper page)

Status: stub
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: AP mask ROM (upper page, key-scramble pad).
- Base / IRQ (as recorded): `0xFFFF0000` (48 KiB).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stub** (zero page, never a guessed key); a ROM file and the ROM boot are opt-in
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `ap-bootrom=FILE` [param], opt-in `ap-rom-boot`, `ap-uart-boot` [harness]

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

- E6700002, E6700004, E6700010
