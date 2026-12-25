# A19 DDRC / DDR PHY

Status: model
Audit: complete

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057) and CP (CXD90058, Cetus; plan W, [E6700035](../../evidence/6700035-a6700-cp-ddrc-and-ddr-phy-as-the-ap-command-model-dgu-restore-path-and-the-cp-ddrc-cmd-option-plan-w.md)). Both sides run the same controller and PHY model; the CP instance rows are marked CP.
- Block: DDRC / DDR PHY.
- Base / IRQ (as recorded): DDRC `0xF105A000 + 0x1000*n`; PHY `0xF105E000..0xF1061FFF` (4 channels, `0xF105E000 + 0x1000*n`). No DDRC interrupt line appears in any audited source.
- Clocks, resets and nets: the SCU resets and clocks of the DDR blocks are written by the loader power-off tail (rows 14 and 15 below); the DDR clock and reset nets are otherwise [U].
- Links: Owner of the DDR PHY 0xF105E000..0xF1061FFF facts shared with [C33](C33-cp-efuse-ddr.md); C33 states only the CP-side wiring (machine option, mapping, seed table).
- CP restore path (plan W, E6700035): the CP DGU script (Wake DDR, step of loader image `nor_ldr.img`) drives the DDRC and PHY of each channel through the restore sub 0x5B, because the live MIS eFuse signature matches. The CP rows below are the same registers and the same script language as the AP's.

## Status and options

- Status (as recorded, corrected from the code on 2026-12-15 by plan R2): **model**. The old text "stub (PHY on the catch-all)" is stale: `ddrc-cmd` and `ddr-phy` are default on, the PHY is mapped (not the catch-all), and the DDRC command model is in place. The AP ROM boot polls PHY `0xF105E400` and `0xF105F400` (E6700011).
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `ddrc-cmd`, `ddr-phy` (AP); `cp-ddrc-cmd`, `cp-ddr-phy` (CP, plan W)

## Sources audited

- Loader image (plan R2 decode, 2026-12-15): the whole eSRAM loader image. One `{DDRC,PHY}` table at 0xFE0640E8..0xFE064127, referenced only by 0xFE055104; no other DDRC or PHY constant in the image. Readers of the DDRC block are the MRW, the LP command, the PHY SREF-tail clear and the power-off tail of 0xFE0550D0 (rows 1 to 5, 14 and 15 below).
- GPL users of `regs-ddrc.h` (artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/drivers/udif/mach-cxd900xx/): `ddr.c` (`ddrc_wrmodereg`, the probe, suspend and resume MR writes, rows 1 to 3), `include/mach/pm_macro.S` (`pm_memory`, `ddr_ctrl`, `issue_lp_cmd`, rows 4 to 8, run by `cxd90057_suspend`), `params.c` (the `ddrctrl` parameter stores `DDRC_SREF` or `DDRC_DPD` in a variable and reads no register; row 6), `platform.c` (the `ddrc0..3` iomem table at `0xF105A000 + 0x1000*n`, size `0x1000`, mapped by the udif framework; row 1). Checked; no other GPL reader of the DDRC block was found.
- Kernel image scan, step 0 of plan R2 (2026-12-15, read-only): 32-bit little-endian literals in `0xF105A000..0xF1061FFF` and AArch64 MOVZ/MOVK pairs building such an address (hw 0 and 1, within 3 instructions). Scanned: `kimg.bin` (Linux 4.9.186-scel, 16 MiB); `firmware/a6700-2.00/kernel/vmlinux.bin` (Linux 4.9.337-scel+, the 2.00 firmware kernel, the same version as the `.ko` modules and as `vmlinux-kallsyms.elf`). Result: no MOVZ/MOVK pair in either kernel. `vmlinux.bin` has 19 literal hits: 8 in the `{DDRC,PHY}` table at 0x6413e0 read by 8 literal loads of `cxd90057_suspend` (the pm_macro.S path; byte-matched to the kallsyms symbols), 8 in the `ddrc0..3` iomem table at 0x63e668 (pointed to by the `udif_devices` entry at +0x410), and 3 coincidences (one aligned value not referenced by any code, two unaligned bytes inside code). `kimg.bin` has 21 hits with the same two tables and the same literal-load shape (8 loads from one function, at the same relative offsets as in 4.9.337; no symbols, so the attribution is [I]), and the same kinds of coincidence. The 4.9.186 and 4.9.337 kernels differ in version: the source of `kimg.bin` is not recorded (Open).
- Module and userspace scan, step 0 of plan R2 (2026-12-15, read-only): 1756 files, `kimg.bin` plus every candidate under `artifacts/a6700-boot`, `artifacts/firmware` and `artifacts/dumps` that is a `.ko` (350) or an ELF (1405). 109 AArch64 files have literal hits (204 aligned hits in all). Code references (ADR, ADRP plus ADD or LDR, LDR literal) to an aligned hit exist only in the `vmlinux-kallsyms.elf` (the same suspend table) and in `usr_full/bin/bsa_server` (one `ldr W` to `0xF105D800`, a Bluetooth-stack constant; its 99 hits are mostly this value). 17 files contain the string `/dev/mem` (generic libraries and `pformat.elf`) but no code reference to a DDRC or PHY address. `usr_full/kmod/grm_ma.ko` has one hit at an unaligned offset inside `.text` (a coincidence). The 102 x86-64 ELF files have no hit. No new DDRC or PHY user was found, so Audit = complete.
- CP loader image and MIS scripts (plan W, 2026-12-15, E6700035): `artifacts/firmware/a6700-2.00-decrypted/cp-data-live/nor_ldr.img` (sha256 `7113dc4e…fc09`; EXBL header, DGU.bin at 0xFE040800, second loader entry 0xFE049000, LdrBkup 0xFE048800, MIS.bin at 0xFE080000 with script files at +0xA00, +0xC200, +0x13200) and MIS file 0 (`artifacts/a6700-boot/cp-fw/MIS.bin`, sha256 `4cd3e9bc…550daf98`). The DGU interpreter trace of the live run (`notes/ddr-20261215/trace_live.txt`, record table `ddrc_recs.txt`) gives every DDRC and PHY access of the restore path for each channel; decode scripts in `notes/ddr-20261215/scripts/`. Checked: the restore-path subs (0x20, 0x43, 0xD, 0x5B, 0x73, 0x2B, 0x58) and the MRW records as tabulated in `ddrc_recs.txt`; the poll and INTACK records of the AP training path (the sub 0x52 and 0x2A bit-4 polls) were compared for the INTACK bit-4 ack. The table is the decode output, not a per-record re-audit. The DGU interpreter itself is audited in `notes/ddr-20261214/`.
- Labels for this audit: [O] = the GPL names and the loader and kernel decodes above; [I] = the attribution by shape (no symbols in `kimg.bin`) and the immediate bit-5 latch; [A] = the constructed SREF value 0x44; [U] = the real post-SREF value and the DRAM behaviour after the DDR clocks are off.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| DDRC channels 0..3 at 0xF105A000 + 0x1000*n: plain storage with reset 0 (writes read back); mapped by the udif framework | plan R; GPL platform.c | AP loader and kernel | yes | [O] |
| INTSTAT +0x44C read: with `ddrc-cmd` on, bit 26 (WRMODE done) and bit 5 (LPCMD done) are computed; with `=off`, the forced bits 26 and 5 on every read (the canned reply) | plan R.2 and R2 (`a6700_regs_word`, `a6700_ddrc_cmd_intstat`) | AP loader SELFREF path; kernel `issue_lp_cmd` poll | partial | [O] names; [A] forced bits with `=off` |
| WRMODE +0x2C4 EXEC (bit 25): INTSTAT bit 26 set when the T_MRW (10 ns, virtual time) deadline passes; INTACK (+0x454) write-1-to-clear of bit 26 | plan R.2; [O] regs-ddrc.h names, [O] tMRW | AP loader step 1 of 0xFE0550D0; kernel `ddrc_wrmodereg` | partial | [O] names; [O] tMRW |
| WRMODE MR value recorded: MRSINGLE0 low byte (CS0), MRSINGLE1 bits 23:16 (CS1); MR17 = PASR at suspend, 0 at probe and resume; no DRAM side effect | plan R.2; GPL ddr.c:58-95 | AP loader; kernel `ddrc_wrmodereg` | partial | [O] field positions; [U] DRAM effect of the MR write |
| LPCMD +0x248 ENTER with SREF (command 0x31 = ENTER + SREF + MCKG, any gating): both chip selects of the channel go to SREF; INTSTAT bit 5 latches at once; INTACK (+0x454 bit 5) clears it | plan R2.1; [O] regs-ddrc.h `LPCMD_SREF_CMD`; GPL pm_macro.S `issue_lp_cmd` | AP loader 0xFE0550D0 step 3; kernel `cxd90057_suspend` | partial | [O] names and command value; [A] immediate latch (no timing known) |
| LPCMD other commands: EXIT (0x32), DPD (0x39), MRR, frequency change, any unknown value: not modelled; logged once per channel; state unchanged | plan R2.1; GPL params.c (`DDR_CTRL_DPD`, no command issued) | not used by any audited source | no | [O] no source issues them; [I] fail-visible log |
| LPSTATE_CS0 +0x270[30:24] and LPSTATE_CS1 +0x274[6:0] (read-only): 0 before START; IDLE 0x40 after START; SREF 0x44 after ENTER+SREF; the stored bits are not returned | plan R.2 and R2; GPL pm_macro.S `issue_lp_cmd` (wait for 0x40) | AP loader and kernel SELFREF path | partial | [I] IDLE meaning; [A] SREF value 0x44; [U] real SREF value and pre-START value |
| LP_AUTO_ENTRY_EN (+0x274 bits 15:8; the loader clears bits 11:8) and LPCMD readback: plain storage; no automatic entry and no self-clear are modelled | plan R2.1 items 4; [O] regs-ddrc.h `LP_AUTO_ENTRY_EN`, `LPCMD_REG` | AP loader 0xFE0550D0 | partial | [I] storage; [U] self-clear of LPCMD |
| PHY +0x050 (`0xF105E050 + 0x1000*n`): a write that only clears bit 4 (R_SRE_IO_N, the SREF tail) is stored without re-running the group A/B trigger rule (per PHY: AP `ddrc-cmd`, CP `cp-ddrc-cmd`, plan W); a bit-4-only set and every other write run the rule as before | plan R2.2; GPL pm_macro.S PHY read-modify-write | AP loader and kernel SREF path | yes | [O] register; [I] skip condition (`old ^ new == BIT(4)` and new bit 4 = 0) |
| DDR PHY 0xF105E000..0xF1061FFF (4 channels): status B+0x400 driven by writes to B+0x050 (groups A, B and ipsx); other offsets storage (a6700_ddr_phy_map) | code: hw/misc/a6700-ddr.c; sony-a6700.c AP init | AP ROM boot and kernel | partial | [O] code |
| PHY status polls 0xF105E400 and 0xF105F400 in the AP ROM boot (step 8, Wake DDR) | E6700011; old row (A19 status text) | AP ROM boot | partial | [U] which polls the modelled storage answers |
| DDRC latches: INTSTAT bit 4 per channel (group C) and bit 23 of channel 0 (group D); group D write 0x800000 is not an ack | code: hw/misc/a6700-ddr.c (`a6700_ddrc_latch_write`); plan R.2 | AP loader | partial | [O] code; [A] ack semantics |
| INTACK +0x454 bit 4: write-1-to-clear of the group-C latch (DDRC+0x44C bit 4), both sides, behind each side's ddrc-cmd; the script acks with 0x10 after each bit-4 poll | plan W.1.2; `ddrc_recs.txt` (AP sub 0x52 and 0x2A records, CP sub 0x5B records); code: hw/misc/a6700-ddr.c | AP training path; CP Wake DGU restore path | yes | [O] ack value and order; [I] same IP on both sides |
| CP DDRC 0xF105A000..0xF105DFFF (cp-ddr-phy): plain storage with the latches and the 0xF105A2CC seed (low byte 0x05); CP instance of the same model | plan W; code: hw/arm/sony-a6700-cp.c (`cp_create_regs` "cp-ddrc") | CP Wake DGU | yes | [O] data; [I] mapping |
| CP DDRC command model (cp-ddrc-cmd, default on): WRMODE EXEC completes bit 26 after T_MRW, INTACK, LPCMD ENTER+SREF, LPSTATE; state saved as the E9413 blob `a6700-cp-ddrc-cmd` only when on | plan W.1.1 and W.1.4; same model as the AP rows above | CP Wake DGU (MRW polls, sub 0x5B) | partial | [O] register names and values; [I] same IP as the AP; [A] SREF value 0x44 |
| PHY +0x9F0 bit 4: sticky latch set by a write of 1 to PHY +0x054 bit 0 (cleared by PHY reset); bit 5: 1 while PHY +0x050[29:28] == 3, read-derived; other bits storage; both sides behind ddrc-cmd | plan W.1.3; script write order in sub 0x5B (START, then poll) and sub 0x58 (write 3, then poll bit 5); code: hw/misc/a6700-ddr.c `a6700_ddr_phy_ext_read` | CP polls (bit 4 x4, bit 5 x4); AP Wake DDR polls | partial | [O] polls and write order; [I] latch and derived bit 5; [A] stickiness; [U] the real device event |
| Restore path per channel (CP and AP training): PHY +0x050 bit 24, bits 20:16 = 0x12; PHY +0x054 bits 13:8 = 0x24; DDRC +0x058[25:24] = 2, +0x05C[1:0] = 2; START; poll bit 4; INTACK 0x10; four MRW (WRMODE 0x0280000C, 0x0280010C, 0x0280000E, 0x0280010E); SCU clears at 0xF1388240/260/244/264 | E6700035 section 2; `ddrc_recs.txt`; CP sub 0x5B | CP Wake DGU with the live eFuse signature (no retraining) | partial | [O] record values; [I] field meaning; [U] DRAM effect of the MRW |
| DGU poll time-out: a timed-out poll sets status 0x80010600 "poll time-out" and the script continues (fail-stop off); the CP model's poll outcome follows the model, not a stand-in | E6700035 section 2; DGU poll op 0x29 (0xFE042414, counter 0xF104200C) | CP Wake DDR (0xFE052E94) | partial | [O] script behaviour; not a model |
| Power-off tail (0xFE0550D0 after SREF): udelay(4); SCU reset bank 2 SET 0xF1388324 := 0xFFFFF (DDR PHY_REG, AHB, AXI, CORE and PHY resets); udelay(2); SCU CLKEN bank 1 CLR 0xF1388018 := 0xFFFFF (DDR clocks off) | plan R2 audit item 4; SCU model (A7) | AP loader after SREF | partial | [O] addresses; the SCU writes complete as in the SCU model |
| DRAM access after the DDR clocks are off and the PHY is in reset | plan R2.3 | AP loader (no DRAM access after the tail) | no | [U] semantics; accesses keep working in the model |
| Loader GPIO write 1<<6 to port 0x12 (0xF102F044, 004, 034, 048) and the `b .` loop at 0xFE060D6C: the power-off request | plan R2.3; plan T (Darwin power IC) | AP loader power-off | no | [I] request to the PMIC path; not part of R2 |

## Code

- hw/misc/a6700-ddr.c and hw/misc/a6700-ddr.h (PHY trigger, `a6700_ddr_sre_tail` per PHY, `a6700_ddr_phy_ext_read` for +0x9F0, latches, eFuse, the shared DDRC command model `a6700_ddrc_cmd_write`, `a6700_ddrc_cmd_intstat`, `a6700_ddrc_cmd_lpstate`, `a6700_ddrc_cmd_read`, `a6700_ddrc_cmd_dirty`, state type `A6700DdrcCmdState`).
- hw/arm/sony-a6700.c (AP DDRC block, `ddrc-cmd`: one file-scope `a6700_ddrc_cmd_st`, the read hook in `a6700_regs_word`, the top-level vmstate `a6700-ddrc-cmd` version 2; `ddr-phy` mapping with `a6700_ddr_phy_map(false, ddrc-cmd)`).
- hw/arm/sony-a6700-cp.c (CP DDRC block, `cp-ddr-phy` and `cp-ddrc-cmd`: `cp_ddrc_cmd_st`, the read and write hooks in `cp_regs_read` and `cp_regs_write`, the E9413 blob `a6700-cp-ddrc-cmd` registered only when on).
- Commits: emulators bd28cf8 (plan R), 70fd13d (plan R2), 2040e17 (plan W: shared command model per side, PHY +0x9F0, `cp-ddrc-cmd`).

## Open

- DDR controller/PHY contract (NEXT_SESSION step 2).
- Post-SREF LPSTATE [A] 0x44 (constructed as the valid bit 0x40 plus the SREF state code 4); the real value is [U]. Settle it with the camera kernel print enabled by `cxd90057_sus_end_msg` during suspend (the future discriminator).
- The source of `kimg.bin` (Linux 4.9.186-scel) is not recorded; the 2.00 firmware kernel `vmlinux.bin` and the `.ko` modules are 4.9.337. The audit covers both images; the attribution of the 4.9.186 hits is by shape ([I]).
- DRAM access after the DDR clocks and PHY are off (plan R2.3): not modelled, accesses keep working; the loader makes no DRAM access after the tail [O].
- The GPIO port 0x12 bit 6 write and the PMIC or Darwin power-off path are not part of R2 (plan T).
- Plan R is committed (emulators bd28cf8, prism-research 023f065d5); the WRMODE, INTSTAT and LPSTATE rows are partial by design, not in progress. Plan R2 code is committed in emulators 70fd13d (E6700031). No run after 70fd13d reaches SELFREF (E6700031 section 5); the R2 gate run (loader reaches the power-off loop 0xFE060D6C with boot mode 7, and the `ddrc-cmd=off` stall) is still open.
- Plan W (E6700035, emulators 2040e17): the PHY has no vmstate in this tree, so the +0x9F0 latch is not saved by a snapshot (the same as the rest of the PHY storage). Saving the PHY would change the layout; it is not part of plan W.
- Plan W gate run (Wake DDR passes, PCIe Clear Sig, Notify 2ndReady 0xFE05269C, the next CP stop, the `cp-ddrc-cmd=off` control): not run by the persister; the coordinator's run decides whether the sub 0x5B model is right.
- Real-device event behind PHY +0x9F0 bit 5 (from +0x050[29:28] or another event) and the sticky lifetime of bit 4: [U].
- Stale row (code check 2026-12-15, fixed by plan R2): ddr-phy is default on and maps the PHY and the eFuse (sony-a6700.c AP init); the text "PHY on the catch-all" was wrong.

## Records

- E9202, E6700011, E6700031 (command model, SELFREF sequence, audit)
- E6700035 (CP restore path, INTACK bit 4, PHY +0x9F0, the CP instance `cp-ddrc-cmd`; plan W)
