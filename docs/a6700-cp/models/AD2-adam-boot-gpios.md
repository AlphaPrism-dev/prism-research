# AD2 Adam boot GPIOs P8.4 / P9.7 / P9.4

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam boot GPIOs P8.4 / P9.7 / P9.4.
- Interface (as recorded): CP GPIO.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **opt-in** ([A] timing)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `adam-stub`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (adam-stub, CP-side contract only).

## Open

- retail map-A producer [U]

## Records

- E9398, E9423, E9428
