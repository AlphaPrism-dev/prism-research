# C12 CP loader exec (AArch64 EL3 stage)

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP loader exec (AArch64 EL3 stage).
- Base / IRQ (as recorded): `0xFE049000`; mailbox `0xFE005000`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **opt-in** (boot-mode alternative)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `cp-loader-exec`, `cp-loader`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- -

## Records

- E9222, E9432
