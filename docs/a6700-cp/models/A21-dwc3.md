# A21 DWC3 core

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: DWC3 core.
- Base / IRQ (as recorded): `0xF10C0000`, INTID 216.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **opt-in** (`0xF10CC000` device page only)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `dwc3-gadget`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- F26 (owner go-ahead per run); fastboot session unanswered (E6700010)

## Records

- E9283, E6700010
