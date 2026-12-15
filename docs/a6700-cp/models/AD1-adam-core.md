# AD1 Adam core, INTROM, NPU

Status: opt-in
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam core, INTROM, NPU.
- Interface (as recorded): own address space (loader `0x0FEC0000`).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Adam is modelled only from the CP side, through the opt-in `adam-stub` (no Adam code executes). Standalone with `cp-dma330` and `adam-stub` ([A] map-A rebuild) the CP passes G2..G7 and waits at G8 (LoadFile `adam_app.bin`) (E9428). Moved here from the section 3 intro on 2026-12-15 (plan S.1.5).

## Status and options

- Status (as recorded): **opt-in** CP-side contract only
- Options (`=off` controls; opt-in; names checked against a6700_options.json): opt-in `adam-stub`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (adam-stub, CP-side contract only).

## Open

- G8 through the AP file service in the co-sim

## Records

- E9409, E9423, E9428
