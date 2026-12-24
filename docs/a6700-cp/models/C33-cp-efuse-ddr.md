# C33 CP eFuse block and DDR controller/PHY after it

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row. Status and Audit changed on 2026-12-15 by plan W (E6700035); see Open.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP eFuse block and the DDR controller/PHY after it.
- Base / IRQ (as recorded): eFuse `0xF13B8000`; DDR `0xF105A000..0xF105DFFF` (DDRC) and `0xF105E000..0xF1061FFF` (PHY).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.
- Links: the DDRC command model, the PHY and the eFuse contract are owned by [A19](A19-ddrc-ddr-phy.md) (the shared model, the restore path and its records). This file states only the CP-side wiring: the machine options, the mapping and the CP seed tables.

## Status and options

- Status (as recorded, plan W): **model**. The CP eFuse, the CP DDR PHY and the CP DDRC block are mapped and modelled; the earlier "missing, fail-closed `UNMAPPED read 0xF13B8003`" text describes the `=off` state.
- Options (`=off` controls; names checked against a6700_options.json): `cp-ddr-phy` (DDRC storage with latches, PHY and eFuse; default on), `cp-ddrc-cmd` (the DDRC command model and PHY `+0x9F0` status; default on, needs `cp-ddr-phy`).

## Sources audited

- CP side of the restore path (plan W, E6700035): the eFuse signature that the live MIS compare uses (`MIS 0x7F8` matches, so sub 0x5B runs) and the CP DDRC and PHY records of `nor_ldr.img` (see A19, Sources audited).
- Not audited: the other CP eFuse readers (any byte besides the signature compare) [U]; the CP DDR clock and reset nets [U].

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| eFuse `0xF13B8000..0xF13B8013` read-only, the CP bytes (CHIPID term at +0x01, the signature bytes +0x04..+0x09 and +0x11) | E6700003; `a6700_efuse_cp` in hw/misc/a6700-ddr.c | CP DGU signature compare | partial | [O] bytes as read live; [I] mapping; [U] other readers |
| CP DDR PHY 4 channels at `0xF105E000`, B+0x400 status driven by B+0x050, CP readback seed table (MIS 0x700..0x7AF copies) | A19 function coverage; hw/misc/a6700-ddr.c `a6700_ddr_cp_430`, `a6700_ddr_cp_432`, `a6700_ddr_cp_900` | CP Wake DGU | partial | [O] data; [I] mapping |
| CP DDRC `0xF105A000..0xF105DFFF`: plain storage with the latches and the `0xF105A2CC` seed (low byte 0x05); the command model when `cp-ddrc-cmd` is on | plan W; hw/arm/sony-a6700-cp.c (`cp_create_regs` "cp-ddrc", `cp_regs_read`, `cp_regs_write`) | CP Wake DGU | partial | [O] data; [I] mapping; [A] SREF value 0x44 |
| PHY `+0x9F0` bits 4 and 5 (sticky latch from `+0x054` bit 0; bit 5 from `+0x050[29:28]`), when `cp-ddrc-cmd` is on | plan W.1.3; A19 | CP polls (bit 4 x4, bit 5 x4) | partial | [I] derived bit 5; [A] stickiness; [U] real event |
| `cp-ddrc-cmd` OFF: DDRC plain storage with the latches; PHY `+0x9F0` plain storage (the pre-plan-W behaviour) | plan W.1.1 | control runs | partial | [O] the old behaviour; the poll time-outs it produced (run uv-gates) are in E6700035 section 3 |

## Code

- hw/misc/a6700-ddr.c and hw/misc/a6700-ddr.h: the shared PHY, eFuse and DDRC command model (contract in A19).
- CP instantiation in hw/arm/sony-a6700-cp.c: the option `cp-ddr-phy` (file-scope `cp_ddr_phy`) and `cp-ddrc-cmd` (file-scope `cp_ddrc_cmd`, `cp_ddrc_cmd_st`, inert with one line without `cp-ddr-phy`, an explicit `=on` refuses); the `cp-ddrc` window and the PHY and eFuse maps in the machine init (`sony_a6700_cp_init_body`); the E9413 blob `a6700-cp-ddrc-cmd` registered only when `cp-ddrc-cmd` is on.
- Commits: emulators b49e6eb (plan W).

## Open

- Owner decision of E6700003 (model eFuse and DDR together, fail-closed): implemented by plan W for the DDRC, PHY and eFuse windows. The fail-closed property holds only for `=off`.
- Status and Audit changed from missing and not audited to model and partial by the persister under plan W (E6700035), on the owner decision of "whole-device models" (2026-12-15). Owner to confirm.
- CP DDR clock and reset nets [U]; CP eFuse readers other than the signature compare [U].
- Plan W gate run (the CP's next stop after Wake DDR): not run by the persister.

## Records

- E6700003
- E6700035 (plan W: CP DDRC command model, PHY +0x9F0, `cp-ddrc-cmd`)
