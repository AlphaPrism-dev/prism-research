# AD4 Adam DDR, DDR controller and DWC PHY

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 3. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Adam (AI unit, behind the CP).
- Block: Adam DDR (0x10000000..0x1FFFFFFF), DDR controller (0x03200000..0x03207FFF with the pad IO at 0x03205000), Synopsys DWC DDR PHY APB (0x02000000..0x027FFFFF: four 2 MiB instances selected by id bits 21:20, E6700046), and the DDR clock/reset pages 0x03180000 and 0x031C0000.
- Interface (as recorded): Adam address space; the CP window reaches DDR through the bank register 0x01010800 (cp_adam_xlate). DDR writes from the CP refuse (phase 1 window policy), except the NB archive since E6700049.
- Clocks, resets and nets: [U] except the loader's own sequence (E6700044 section 4).

## Status and options

- Status (as recorded): **model** from E6700044 (plan AI2, phase 2 of the Adam loader devices), updated by E6700046 (plan AK). The DDR range is RAM [I]; the PHY is 16-bit registers at 2 x regaddr [O strings: Synopsys DWC DDR PHY] with four instances (8 MiB window): instance 0 holds the MicroReset mailbox [O] (MicroReset 0xD0099 written 0 posts training message 0x07, labelled stand-in [A]; the ack is a write of 0 to 0xD0031); instances 1..3 are plain storage. The DDRC is plain storage with derived bits: 0x03207800 bit 0 is the DFI init handshake [I] (reads 0 for CP_ADAM_DFI_INIT_NS = 1 us virtual [A] after a write to 0x03207548 takes bit 16 from 0 to 1; reset 1; E6700046 section 4), 0x03207760 bits 7:4 and 11:8 and 0x03207780 bit 0 as in E6700044. Meaning of the derived bits [U]; the DDRC identity is [U] (loader name ddrmemc). The training results are [A]: there is no real eye data and no DDR init timing. E6700049 (plan AO part 1 and plan AP; emulators 71e9d93 and 688998f): the NB archive region (0x17800000, length 0x2800000, region r == 4) takes window opcode 0x12 writes into `adam.ddr`; other DDR writes refuse as before. DDRC 0x03207680 bit 31 reads 0 (the app's write-then-poll pairs; the loader's 0x7780 rule is unchanged). The key block 0x01018000 is storage (reset 0; +0x18 bit 3 = 0 takes the no-write path).
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `adam` (default on; no separate option for the DDR models)

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c: cp_adam_phy_read and cp_adam_phy_write (mailbox at instance 0, instances 1..3 storage), cp_adam_ddrc_read and cp_adam_ddrc_write (derived bits; the 0x7800 handshake uses CpAdamDev.dfi_complete_deadline, set by the 0x7548 write), cp_adam_devices_create (DDR RAM, PHY, DDRC and the two DDR clock pages), CP_ADAM_PHY_* , CP_ADAM_DDRC_* and CP_ADAM_DFI_INIT_NS constants.

## Open

- The real PHY training results, the DDR init time and the DDRC meaning [U]; a poll whose producer has no loader write pair stays refused (the rule of E6700044).
- The DFI init latency T (1 us virtual) is [A]: no firmware value is known. The rule must be short against the loader's 300 ms elapsed check (0x5E88).
- DDR writes from the CP window stay refused (phase 1 window policy), except the NB archive (0x17800000), which takes opcode 0x12 writes since E6700049; the 0x03207860 poll is satisfied by its reset value (plain storage, E6700044 section 3).
- Acceptance run of plan AI2 and plan AK: pending (no power-on run was made).

## Records

- E9423, E6700042, E6700044, E6700046, E6700049, E6700050
