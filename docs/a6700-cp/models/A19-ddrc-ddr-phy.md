# A19 DDRC / DDR PHY

Status: model
Audit: complete

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: DDRC / DDR PHY.
- Base / IRQ (as recorded): DDRC `0xF105A000 + 0x1000*n`; PHY `0xF105E000..0xF1061FFF` (4 channels, `0xF105E000 + 0x1000*n`). No DDRC interrupt line appears in any audited source.
- Clocks, resets and nets: the SCU resets and clocks of the DDR blocks are written by the loader power-off tail (rows 14 and 15 below); the DDR clock and reset nets are otherwise [U].
- Links: Owner of the DDR PHY 0xF105E000..0xF1061FFF facts shared with [C33](C33-cp-efuse-ddr.md); C33 states only the CP-side instantiation.

## Status and options

- Status (as recorded, corrected from the code on 2026-12-15 by plan R2): **model**. The old text "stub (PHY on the catch-all)" is stale: `ddrc-cmd` and `ddr-phy` are default on, the PHY is mapped (not the catch-all), and the DDRC command model is in place. The AP ROM boot polls PHY `0xF105E400` and `0xF105F400` (E6700011).
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `ddrc-cmd`, `ddr-phy`

## Sources audited

- Loader image (plan R2 decode, 2026-12-15): the whole eSRAM loader image. One `{DDRC,PHY}` table at 0xFE0640E8..0xFE064127, referenced only by 0xFE055104; no other DDRC or PHY constant in the image. Readers of the DDRC block are the MRW, the LP command, the PHY SREF-tail clear and the power-off tail of 0xFE0550D0 (rows 1 to 5, 14 and 15 below).
- GPL users of `regs-ddrc.h` (artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/drivers/udif/mach-cxd900xx/): `ddr.c` (`ddrc_wrmodereg`, the probe, suspend and resume MR writes, rows 1 to 3), `include/mach/pm_macro.S` (`pm_memory`, `ddr_ctrl`, `issue_lp_cmd`, rows 4 to 8, run by `cxd90057_suspend`), `params.c` (the `ddrctrl` parameter stores `DDRC_SREF` or `DDRC_DPD` in a variable and reads no register; row 6), `platform.c` (the `ddrc0..3` iomem table at `0xF105A000 + 0x1000*n`, size `0x1000`, mapped by the udif framework; row 1). Checked; no other GPL reader of the DDRC block was found.
- Kernel image scan, step 0 of plan R2 (2026-12-15, read-only): 32-bit little-endian literals in `0xF105A000..0xF1061FFF` and AArch64 MOVZ/MOVK pairs building such an address (hw 0 and 1, within 3 instructions). Scanned: `kimg.bin` (Linux 4.9.186-scel, 16 MiB); `firmware/a6700-2.00/kernel/vmlinux.bin` (Linux 4.9.337-scel+, the 2.00 firmware kernel, the same version as the `.ko` modules and as `vmlinux-kallsyms.elf`). Result: no MOVZ/MOVK pair in either kernel. `vmlinux.bin` has 19 literal hits: 8 in the `{DDRC,PHY}` table at 0x6413e0 read by 8 literal loads of `cxd90057_suspend` (the pm_macro.S path; byte-matched to the kallsyms symbols), 8 in the `ddrc0..3` iomem table at 0x63e668 (pointed to by the `udif_devices` entry at +0x410), and 3 coincidences (one aligned value not referenced by any code, two unaligned bytes inside code). `kimg.bin` has 21 hits with the same two tables and the same literal-load shape (8 loads from one function, at the same relative offsets as in 4.9.337; no symbols, so the attribution is [I]), and the same kinds of coincidence. The 4.9.186 and 4.9.337 kernels differ in version: the source of `kimg.bin` is not recorded (Open).
- Module and userspace scan, step 0 of plan R2 (2026-12-15, read-only): 1756 files, `kimg.bin` plus every candidate under `artifacts/a6700-boot`, `artifacts/firmware` and `artifacts/dumps` that is a `.ko` (350) or an ELF (1405). 109 AArch64 files have literal hits (204 aligned hits in all). Code references (ADR, ADRP plus ADD or LDR, LDR literal) to an aligned hit exist only in the `vmlinux-kallsyms.elf` (the same suspend table) and in `usr_full/bin/bsa_server` (one `ldr W` to `0xF105D800`, a Bluetooth-stack constant; its 99 hits are mostly this value). 17 files contain the string `/dev/mem` (generic libraries and `pformat.elf`) but no code reference to a DDRC or PHY address. `usr_full/kmod/grm_ma.ko` has one hit at an unaligned offset inside `.text` (a coincidence). The 102 x86-64 ELF files have no hit. No new DDRC or PHY user was found, so Audit = complete.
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
| PHY +0x050 (`0xF105E050 + 0x1000*n`): a write that only clears bit 4 (R_SRE_IO_N, the SREF tail) is stored without re-running the group A/B trigger rule (AP PHY, `ddrc-cmd` on); a bit-4-only set and every other write run the rule as before | plan R2.2; GPL pm_macro.S PHY read-modify-write | AP loader and kernel SREF path | yes | [O] register; [I] skip condition (`old ^ new == BIT(4)` and new bit 4 = 0) |
| DDR PHY 0xF105E000..0xF1061FFF (4 channels): status B+0x400 driven by writes to B+0x050 (groups A, B and ipsx); other offsets storage (a6700_ddr_phy_map) | code: hw/misc/a6700-ddr.c; sony-a6700.c AP init | AP ROM boot and kernel | partial | [O] code |
| PHY status polls 0xF105E400 and 0xF105F400 in the AP ROM boot (step 8, Wake DDR) | E6700011; old row (A19 status text) | AP ROM boot | partial | [U] which polls the modelled storage answers |
| DDRC latches: INTSTAT bit 4 per channel (group C) and bit 23 of channel 0 (group D); group D write 0x800000 is not an ack | code: hw/misc/a6700-ddr.c (`a6700_ddrc_latch_write`); plan R.2 | AP loader | partial | [O] code; [A] ack semantics |
| Power-off tail (0xFE0550D0 after SREF): udelay(4); SCU reset bank 2 SET 0xF1388324 := 0xFFFFF (DDR PHY_REG, AHB, AXI, CORE and PHY resets); udelay(2); SCU CLKEN bank 1 CLR 0xF1388018 := 0xFFFFF (DDR clocks off) | plan R2 audit item 4; SCU model (A7) | AP loader after SREF | partial | [O] addresses; the SCU writes complete as in the SCU model |
| DRAM access after the DDR clocks are off and the PHY is in reset | plan R2.3 | AP loader (no DRAM access after the tail) | no | [U] semantics; accesses keep working in the model |
| Loader GPIO write 1<<6 to port 0x12 (0xF102F044, 004, 034, 048) and the `b .` loop at 0xFE060D6C: the power-off request | plan R2.3; plan T (Darwin power IC) | AP loader power-off | no | [I] request to the PMIC path; not part of R2 |

## Code

- hw/misc/a6700-ddr.c and hw/misc/a6700-ddr.h (PHY trigger, `a6700_ddr_sre_tail`, `a6700_ddr_set_sre_io_data`, latches, eFuse).
- hw/arm/sony-a6700.c (DDRC block, `ddrc-cmd`: `a6700_ddrc_cmd_write`, `a6700_ddrc_cmd_intstat`, `a6700_ddrc_cmd_lpstate`, the read hook in `a6700_regs_word`, the top-level vmstate `a6700-ddrc-cmd` version 2; `ddr-phy` mapping and the AP init call of `a6700_ddr_set_sre_io_data`).
- Commits: emulators 69ab470 (plan R) and 6ad3124 (plan R2).

## Open

- DDR controller/PHY contract (NEXT_SESSION step 2).
- Post-SREF LPSTATE [A] 0x44 (constructed as the valid bit 0x40 plus the SREF state code 4); the real value is [U]. Settle it with the camera kernel print enabled by `cxd90057_sus_end_msg` during suspend (the future discriminator).
- The source of `kimg.bin` (Linux 4.9.186-scel) is not recorded; the 2.00 firmware kernel `vmlinux.bin` and the `.ko` modules are 4.9.337. The audit covers both images; the attribution of the 4.9.186 hits is by shape ([I]).
- DRAM access after the DDR clocks and PHY are off (plan R2.3): not modelled, accesses keep working; the loader makes no DRAM access after the tail [O].
- The GPIO port 0x12 bit 6 write and the PMIC or Darwin power-off path are not part of R2 (plan T).
- Plan R is committed (emulators 69ab470, prism-research 023f065d5); the WRMODE, INTSTAT and LPSTATE rows are partial by design, not in progress. Plan R2 code is committed in emulators 6ad3124 (E6700031). No run after 6ad3124 reaches SELFREF (E6700031 section 5); the R2 gate run (loader reaches the power-off loop 0xFE060D6C with boot mode 7, and the `ddrc-cmd=off` stall) is still open.
- Stale row (code check 2026-12-15, fixed by plan R2): ddr-phy is default on and maps the PHY and the eFuse (sony-a6700.c AP init); the text "PHY on the catch-all" was wrong.

## Records

- E9202, E6700011, E6700031 (command model, SELFREF sequence, audit)
