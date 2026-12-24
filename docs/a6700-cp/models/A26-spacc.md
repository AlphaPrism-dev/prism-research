# A26 SPAcc crypto

Status: missing
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: SPAcc crypto.
- Base / IRQ (as recorded): `0xF7FC0000`, SPI 189.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **missing** for the kernel users (log-only region); ROM-boot stand-ins opt-in
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `spacc-id`, `spacc-engine`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- kernel users (`elp*.ko`) not modelled

## Records

- E6700004, E6700010
