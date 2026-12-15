# A19 DDRC / DDR PHY

Status: stub
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: DDRC / DDR PHY.
- Base / IRQ (as recorded): DDRC `0xF105A000 + 0x1000*n`; PHY `0xF105E000..0xF1061FFF`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: Owner of the DDR PHY 0xF105E000..0xF1061FFF facts shared with [C33](C33-cp-efuse-ddr.md); C33 states only the CP-side instantiation.

## Status and options

- Status (as recorded): **stub** (DDRC storage; PHY on the catch-all). The AP ROM boot stops polling PHY `0xF105E400`/`0xF105F400`
- Options (`=off` controls; opt-in; names checked against a6700_options.json): -

## Sources audited

- Plan R decode (run u-gates, build 83a6be43e1d8): loader terminator 0xFE04F9C8 -> 0xFE05D724 ("LDR_E:Set SELFREF" on error) -> 0xFE0550D0; WRMODE 0x2C4 EXEC, INTSTAT 0x44C, INTACK 0x454, LPSTATE 0x270/0x274, LPCMD 0x248.
- Register names: artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/drivers/udif/mach-cxd900xx/include/mach/regs-ddrc.h [O]; LPSTATE_IDLE 0x40 [O name]; GPL pm_macro.S issue_lp_cmd (plan R, about lines 119-150).
- Code (2026-12-15): ddrc-cmd default on (sony-a6700.c :21197); INTSTAT read hook and LP read path (sony-a6700.c :1787-1796); DDR PHY map and latches (hw/misc/a6700-ddr.c); ddr-phy default on (sony-a6700.c :21201, mapping :23490-23493).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| DDRC channels 0..3 at 0xF105A000 + 0x1000*n: plain storage with reset 0 (writes read back) | plan R | AP loader | yes | [O] |
| INTSTAT +0x44C read hook: forced bits 26 and 5 on every read (the canned reply, ddrc-cmd=off) | plan R (sony-a6700.c read hook) | AP loader SELFREF path | partial | [A] canned, not a completion |
| WRMODE +0x2C4 EXEC (bit 25): INTSTAT bit 26 set when the T_MRW (10 ns, virtual time) deadline passes; INTACK (+0x454) write-1-to-clear of bit 26 (plan R in progress) | plan R.2; [O] regs-ddrc.h names, [O] tMRW | AP loader SELFREF path | partial | [O] names; [O] tMRW |
| WRMODE MR value recorded: MRSINGLE0 low byte (CS0), MRSINGLE1 bits 23:16 (CS1); no DRAM side effect | plan R.2 | AP loader | partial | [O] field positions |
| INTSTAT bit 5 (LPCMD done): never set, because the LP command is not modelled | plan R.2 | AP loader SELFREF path | no | [I] |
| LPSTATE_CS0 +0x270[30:24] and LPSTATE_CS1 +0x274[6:0]: IDLE 0x40 after START; reset value before START [U] | plan R.2; GPL pm_macro.S issue_lp_cmd | AP loader and kernel self-refresh path | partial | [I] IDLE meaning; [U] pre-START value |
| LP_AUTO_ENTRY_EN clear (+0x274 bits 11:8) by the loader | plan R.2 | AP loader 0xFE0550D0 | partial | [U] field name to confirm in regs-ddrc.h |
| LPCMD +0x248 write with a non-zero command: LP state machine (self-refresh entry and exit) not modelled; LPSTATE reads 0 afterwards; first write logs "ddrc-cmd: LP command not modelled" | plan R.2; GPL pm_macro.S | AP loader SELFREF and kernel self-refresh | no | [O] GPL sequence; [U] state machine (plan R2) |
| DDR PHY 0xF105E000..0xF1061FFF (4 channels): status B+0x400 driven by writes to B+0x050; other offsets storage (a6700_ddr_phy_map) | code: hw/misc/a6700-ddr.c; sony-a6700.c :23490-23493 | AP ROM boot and kernel | partial | [O] code; status text stale (see Open) |
| PHY status polls 0xF105E400 and 0xF105F400 in the AP ROM boot | old row (A19 status text) | AP ROM boot | partial | [U] which polls the modelled storage answers |
| DDRC latches: INTSTAT bit 4 per channel and bit 23 of channel 0 (a6700_ddrc_latch_write); group D write 0x800000 is not an ack | code: hw/misc/a6700-ddr.c; plan R.2 | AP loader | partial | [O] code; [A] ack semantics |

## Code

- hw/misc/a6700-ddr.c (PHY, eFuse, latches); hw/arm/sony-a6700.c (DDRC block, ddrc-cmd, ddr-phy option).

## Open

- DDR controller/PHY contract (NEXT_SESSION step 2)
- plan R in progress: the WRMODE, INTSTAT and LPSTATE rows are partial until the plan R commit is verified (owner brief; emulators HEAD already has a commit named plan R, 69ab470).
- LPCMD and the self-refresh state machine are Modelled = no, to be done in plan R2 (owner brief).
- Stale row (code check 2026-12-15): ddr-phy is default on (sony-a6700.c :21201) and maps the PHY and the eFuse (:23490-23493); the text "PHY on the catch-all" does not match the code. Status left unchanged by this migration; owner decision.

## Records

- E9202, E6700011
