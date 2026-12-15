# E6700031 - ILCE-6700 AP DDRC: command-driven model (MRW completion, LP command SREF, PHY SREF tail) and the loader's SELFREF / power-off sequence, with the whole-device audit (plans R and R2; frontier F32)

**Date:** 2026-12-15 (session) · **Round:** E6700031 · **Type:** contract change, static audit and power-on runs (host-side emulator only; no camera access). Follows E6700030.

Labels: [O] observed in a run log, gate file or register dump (run name given), [O static] read from the loader or GPL code, [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent, [W] datasheet or upstream reference (not a camera read).

## 1 The change [O]

- Emulators `69ab470` (plan R): option `ddrc-cmd` (default on, `=off` = the earlier storage and forced INTSTAT hook). A WRMODE EXEC write completes after a modelled time and then latches INTSTAT bit 26 (cleared by INTACK, write-1-to-clear); LPSTATE reads IDLE (0x40) only while no LP command is active [I].
- Emulators `6ad3124` (plan R2): an LP command with the SREF field completes per chip select and latches INTSTAT bit 5; the PHY `+0x050` write that only toggles bit 4 (R_SRE_IO_N, the SREF tail) does not retrigger the group A/B rule; vmstate version 2 for the per-channel state.
- Prism-research `023f065d5` (plan R documents) and `5eb452f34` (plan R2 documents; the A19 model file). Build of run v-gates: `69ab47070905-6e55dd37`. Build of run x-gates: `5c310caf920a-83e6bc9f` (contains R2).

## 2 The loader's SELFREF sequence [O static]

- Callers: the terminator handler `0xFE04F9C8` calls `0xFE05D724` ("LDR_E:Set SELFREF" on error), which calls `0xFE0550D0`; the power-off sequence "poff seq" `0xFE04FC9C` (mode m in {7, 8, 13, 14}) calls `0xFE0550D0` at `0xFE04FDE0`.
- `0xFE0550D0`, per DDRC channel n (base `0xF105A000 + 0x1000*n`):
  1. MRW (MR17): `+0x454` bit 26 (INTACK); MR value in MRSINGLE0 `+0x314` [7:0] for CS0 and in MRSINGLE1 [23:16] (register `+0x334`) for CS1 when CS1 is used (the loader's `w20` != 0); `+0x2C4` := `0x02800011` (CS0) or `0x02800111` (CS1) (WRMODE: EXEC bit 25, SINGLE bit 23, CS, MR); poll `+0x44C` bit 26 (INTSTAT).
  2. Clear `+0x274` bits 11:8 (the LP_AUTO_ENTRY_EN byte `+0x275` in the GPL source); poll LPSTATE_CS0 (`+0x270[30:24]`) and LPSTATE_CS1 (`+0x274[6:0]`) == 0x40 (IDLE).
  3. INTACK `0x20`; LPCMD `+0x248` bits 14:8 := 0x31 (LPCMD_SREF_CMD = ENTER | SREF | MEM clock gating); poll INTSTAT bit 5 (LPCMD_DONE), no timeout; PC `0xFE055360`.
  4. PHY `+0x050` (`0xF105E050 + 0x1000*n`) clears bit 4; `udelay(4)`; SCU `0xF1388324` := `0xFFFFF` (DDR resets asserted); `udelay(2)`; SCU `0xF1388018` := `0xFFFFF` (DDR clocks off); `[0xFE06B14C]` := 2.
- Names are from the GPL `regs-ddrc.h` and the same sequence in the GPL `pm_macro.S` (`pm_memory`, `ddr_ctrl`, `issue_lp_cmd`), called from `sleep.S` (`cxd90057_suspend`) [O]. LPSTATE_IDLE = 0x40 [O name]; the meaning "no low-power state with automatic entry disabled" is [I] from the GPL order.

## 3 Audit (R2 step 0) [O]

Sources audited, all [O]: the whole loader image (one DDRC/PHY table `0xFE0640E8..0xFE064127`, referenced only by `0xFE055104`; no other DDRC or PHY constant); the GPL tree of the ILCE-6700 v200 release (every user of `regs-ddrc.h`: `ddr.c` `ddrc_wrmodereg`, `pm_macro.S`); the shipped AP kernel image `kimg.bin` (Linux 4.9.186), the 2.00 `vmlinux` (4.9.337) and 1755 modules and ELFs of the local firmware set. In those sources the only DDRC and PHY users are the MRW, the LP command and the PHY tail of section 2 (the 32-bit literal scan of `0xF105A000..0xF1061FFF` found no other user).
- Result: A19 Audit = complete, for the sources listed.
- [U] `kimg.bin` reports Linux 4.9.186 and the 2.00 kernel 4.9.337. The origin of `kimg.bin` is not recorded (A19 Open).
- Wake-time DDR register data is not in the loader image; the groups A to D of `a6700-ddr.c` (already modelled) cover it [O].

## 4 Model choices [A] and [I]

- WRMODE EXEC completion: deadline = now + T_MRW, T_MRW = 10 ns, on QEMU_CLOCK_VIRTUAL; the value is a datasheet minimum (LPDDR4 tMRW = max(10 nCK, 10 ns)) [W], not a camera read.
- INTACK is write-1-to-clear: bit 26 clears only when the written value has bit 26 set (likewise bit 5). The group-D write 0x800000 does not clear a pending MRW completion.
- LPSTATE: before the controller START bit (`DDRC+0x000` bit 0) the reset value is [U] (0 in the model); after START and with no LP command, IDLE 0x40 [I]; after an ENTER+SREF command the per-CS value reads 0x44 [A: constructed as bit 6 | SREF state 4; the real value is [U]; the only reader is the kernel's `cxd90057_sus_end_msg` debug print].
- LPCMD readback is storage (written value); LP_AUTO_ENTRY_EN is storage (nothing sets it after the clear) [I].
- Commands other than SREF (EXIT, DPD, unknown) are logged once ("ddrc-cmd: LP command 0x.. not modelled") and leave the state unchanged (fail-visible). No source uses them [O].
- PHY `+0x050`: the A/B rule is skipped only when `(old ^ new) == BIT(4)` and the new bit 4 is 0 (the SREF tail); the skip applies to the AP instance only.

## 5 Run evidence [O]

- Run v-gates and v-det (build 69ab470, before R2): the AP stops in the SELFREF LP-command poll at `0xFE055360`.
- Run w-inputs (build 69ab470, before R2, budget 1 s): the SELFREF caller `0xFE05D724` is reached at AP icount 243,564,415 (`x30` = `0xFE04FDE4`, the poff sequence). The diagnostic line `ddrc-cmd: LP command 0x31 on channel 0 not modelled (LPSTATE reads 0, INTSTAT bit 5 never set)` appears at epoch 28413, and the AP stops at PC `0xFE055360`. The INTSTAT reads of `+0x44C` return 0x10 on channels 0 to 3 (diagnostic: the old canned bits 26 and 5 not both set) [O].
- Run x-gates (build 5c310ca, contains R2): the boot takes the On sequence (section of E6700032), so `0xFE05D724`, `0xFE0550D0` and the power-off `0xFE060D6C` have 0 hits [O-neg]. No power-on run after `6ad3124` executes SELFREF.
- Consequence [O]: the R2 acceptance step 3 (boot mode 7 runs SELFREF to the power-off loop at `0xFE060D6C`, no "not modelled" line) has no run. The R2 completion path is verified only as code, not on a stop. This is an open item (section 7).

## 6 Relation to the frontier

- Not on the F32 open list: the DDRC work concerns the mode-7 path, which the x-gates run does not take. The coordinator decides whether a frontier row is needed for the mode-7 path.

## 7 Open

- [O-neg] No run after `6ad3124` reaches the SELFREF gate; run the mode-7 gate run (budget 5 s; gates `selfref_caller` `0xFE05D724`, `0xFE055360`, `0xFE060D6C`) to close R2 acceptance step 3.
- [U] The real post-SREF LPSTATE value; discriminator: the camera kernel's `cxd90057_sus_end_msg` output during a suspend (camera go-ahead needed).
- [U] DRAM access semantics after the DDR clocks are off (R2.3): the model keeps DRAM working; the loader does not touch DRAM afterwards [O].
- [U] The origin of `kimg.bin` (section 3).

## 8 Claims

- Claim C6700033: the AP DDRC command model, the SELFREF sequence and the audit result, with the labels above.
