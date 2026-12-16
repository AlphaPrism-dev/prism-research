# AD4 Adam DDR and Synopsys DDR PHY

Status: missing
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam DDR and Synopsys DDR PHY.
- Interface (as recorded): own; the CP window reaches DDR at Adam 0x10000000.. through the bank register 0x01010800.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **missing**. Phase 1 of plan AI (E6700042) has no DDR: the DDR range (Adam 0x10000000..0x1FFFFFFF and the NB archive at 0x17800000) refuses on both sides (CP window and Adam catch-all) until the controller and PHY are modelled.
- Options (`=off` controls; opt-in; names checked against a6700_options.json): -

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: no code yet (the DDR range is refused in cp_adam_real_win_write and cp_adam_unmapped).

## Open

- Phase 2: model the DDR controller and PHY training (loader census: DDRMEMC, PHY APB, mailbox "firmware complete") as default-on models. Owner decision 2026-12-16 reverses the earlier "never as a model" note.

## Records

- R1 F3, E6700042
