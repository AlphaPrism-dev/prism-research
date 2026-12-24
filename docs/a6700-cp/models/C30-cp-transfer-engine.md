# C30 CP transfer-engine page

Status: stub
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP transfer-engine page.
- Base / IRQ (as recorded): `0xF4810000` (status `+0x094`, start `+0x098`).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stub** (`cp-reg-store`; `+0x094` reads 0, polled)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-reg-store`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- F31-H37

## Records

- E9880, E9883
