# AD4 Adam DDR, DDR controller and DWC PHY

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam DDR (0x10000000..0x1FFFFFFF), DDR controller (0x03200000..0x03207FFF with the pad IO at 0x03205000), DWC DDR PHY APB (0x02000000..0x021FFFFF), and the DDR clock/reset pages 0x03180000 and 0x031C0000.
- Interface (as recorded): Adam address space; the CP window reaches DDR through the bank register 0x01010800 (cp_adam_xlate). DDR writes from the CP still refuse (phase 1 window policy).
- Clocks, resets and nets: [U] except the loader's own sequence (E6700044 section 4).

## Status and options

- Status (as recorded): **model** from E6700044 (plan AI2, phase 2 of the Adam loader devices). The DDR range is RAM [I]; the PHY is 16-bit registers at 2 x regaddr [I DWC] with the MicroReset mailbox [O]: MicroReset 0xD0099 written 0 posts training message 0x07 (labelled stand-in [A]), the ack is a write of 0 to 0xD0031. The DDRC is plain storage with three derived bits (0x03207800 bit 0, 0x03207760 bits 7:4 and 11:8, 0x03207780 bit 0), each tied to its loader write->poll pairs in E6700044 section 5. Meaning of the derived bits [U]. The training results are [A]: there is no real eye data and no DDR init timing.
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `adam` (default on; no separate option for the DDR models)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: cp_adam_phy_read and cp_adam_phy_write (mailbox), cp_adam_ddrc_read and cp_adam_ddrc_write (derived bits), cp_adam_devices_create (DDR RAM, PHY, DDRC and the two DDR clock pages), CP_ADAM_PHY_* and CP_ADAM_DDRC_* constants.

## Open

- The real PHY training results, the DDR init time and the DDRC meaning [U]; a poll whose producer has no loader write pair stays refused (the rule of E6700044).
- DDR writes from the CP window and the NB archive (0x17800000) stay refused (phase 1 window policy); the 0x03207860 poll is satisfied by its reset value (plain storage, E6700044 section 5).
- Acceptance run of plan AI2: pending (no power-on run was made).

## Records

- E9423, E6700042, E6700044
