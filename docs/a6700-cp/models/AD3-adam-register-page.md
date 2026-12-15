# AD3 Adam register page and status word

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam register page and status word.
- Interface (as recorded): OSPI direct window `0xD4000000 + adam`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **opt-in** (status words only from a declared [A] script)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `adam-stub`, `adam-stub-status=<path>`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (adam-stub, CP-side contract only).

## Open

- G11/G17 values are Adam's own computation [U]

## Records

- E9423, E9428
