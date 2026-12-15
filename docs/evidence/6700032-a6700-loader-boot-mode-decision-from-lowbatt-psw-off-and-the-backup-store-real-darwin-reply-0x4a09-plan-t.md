# E6700032 - ILCE-6700 AP loader boot-mode decision: the factors lowbatt and psw_off, the backup store they read, and the real Darwin reply 0x4A09 (plans O and T.1; frontier F32)

**Date:** 2026-12-15 (session) · **Round:** E6700032 · **Type:** static decode and power-on runs (host-side emulator only; no camera access; the real backup value is read from a raw dump already on the workspace, not from the camera). Follows E6700031.

Labels: [O] observed in a run log, gate file or register dump (run name given), [O static] read from the loader code, [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

## 1 The boot-mode selector [O static]

- The selector at `0xFE05E054` branches on the mode `m = [ctx+0x1B4]` (ctx `0xFE06B6D8`):
  - bits `0x1C76` -> On sequence: seq B (`0xFE06A880`) if `[ctx+0x238]` bit 2 is set, else seq A (`0xFE06A540`);
  - bits `0x6380` -> Off sequence `0xFE06A380`, then the power-off `0xFE060D6C` (writes `1<<6` to GPIO port 0x12 registers `0xF102F044/004/034/048`, then loops);
  - mode 3 -> UPD `0xFE06ACE0`.
- Step 24 "make boot mode" (`0xFE04F85C` -> `0xFE051230`) computes the mode from a factor table `0xFE064538` (25 entries; the off factors 6..16 select mode 7). Factors lowbatt and psw_off are the two inputs read here.
- The poff sequence `0xFE04FC9C` (m in {7, 8, 13, 14}) runs Sleep eMMC (`0xFE053480`), `0xFE05E100`, and Set SELFREF (call `0xFE04FDE0`; E6700031).
- "Send 2nd Loader" (`0xFE04ED84`, push `0xFE05DA28`) and "Exec 2nd Loader" (`0xFE04EBD0`, flag "2ND!" at `0xFE05D9F8`) exist only in On sequence seq B [O static]. They do not run in mode 7.

## 2 Factor lowbatt [O static, O in runs]

- Code: step 18 at `0xFE060810`, compare `0xFE060C28`, store `0xFE060C60` into `[0xFE06B928]`.
- Inputs: Batt = Darwin reply `+0x30`; ACV = Darwin reply `+0x31` (E6700033 section 2). Threshold byte from backup ID `0x920010` = 0x9D; the ACV threshold ID `0x92008F` reads `0xFFFFFFFF` and falls back to the same threshold.
- Rule: lowbatt = (Batt < th) AND (ACV < th).
- [O] Run w-inputs (build `69ab47070905-6e55dd37`): the compare gate `0xFE060C28` at icount 34,439,139 has x19 (Batt) = 0x80, x20 (ACV) = 0x80, x21 (th) = 0x9D: lowbatt = 1, and the store gate `0xFE060C60` hits (x0 = 0x4).
- [O] Run x-gates (build `5c310caf920a-83e6bc9f`): the same gate at icount 34,439,139 has x19 = 0xB0, x20 = 0, x21 = 0x9D: lowbatt = 0 (Batt 0xB0 is not below 0x9D).

## 3 Factor psw_off [O static, O in runs]

- Code: `0xFE05186C` (the decode of the log line "BOM:-eg:%X ms:%X ig:%X nb:%X us:%X").
- Keys: eg = `0x510013`, B = `0x510014`, ig = `0x92004E`, nb = `0x920050`, ms = `0x92004A`, us = `0x92004C`, G = `0x2CF000A` (BKID_APP_ACT_POWER_OFF_SHUTTER_POSITION), H = Darwin reply `+0x75` (getter `0xFE0606EC`).
- Predicate: if ms == 0 -> (us AND eg) != 0; if ig AND eg -> 0; if (ms AND NOT B) != 0 -> (nb AND eg) != 0; if G != 1 -> 1; else bit (H-8) of 0x7FFC.
- The loader writes `0x510013` = reply `+0x10` (0 if reply `+0x14` bit 6 is set) and `0x510014` = NOT(reply `+0x18`) at every boot (writer `0xFE05BD40`, calls `0xFE060B20` and `0xFE060B48`).
- [O] Run w-inputs: the psw gates `0xFE05194C`, `0xFE05196C`, `0xFE0519AC` hit and `psw_ret` `0xFE05199C` returns x0 = 1 (psw_off = 1). The gate `0xFE05196C` shows x10 = `0xFFFFB8D7` (= NOT 0x4728, the emulator's reply +0x18 at that time).
- [O] Run x-gates: `psw_ret` returns x0 = 0 (psw_off = 0), with reply +0x18 = 0x4A09.

## 4 The backup store [O static, O from the raw dump]

- The backup store is the FAT files `BACKUP.BIN` and `BACKUP.BAK` in the eMMC partition nflasha2. The loader copies it to DRAM `0x4_04000000` (BK4 map A).
- RPMB is not used by the loader: no RPMB access in run x-gates (`ap-rpmb-trace.log` is empty) [O].
- The real camera's on-disk value of `0x510014` in the raw eMMC dump `pnflasha-raw-20261214` (read through `crypt-emmc-xts`; the dump is kept outside the repository) is `0xFFFFB5F6` [O]. Since `0x510014` = NOT(reply +0x18), the real reply +0x18 at the last real boot was `0x4A09` [O].
- The emulator's reply +0x18 before the T.1 board inputs was `0x4728` (run w-inputs). The emulator now reads the real-camera value (run x-gates; E6700033 section 3).

## 5 What the runs show [O]

- Run w-inputs (before the board inputs, build `69ab470`): psw_off = 1 and lowbatt = 1. [I] The selector then takes the Off sequence, since the SELFREF caller `0xFE05D724` is reached at AP icount 243,564,415 (E6700031 section 5). The stop is the unmodelled LP command, so the power-off loop is not reached.
- Run x-gates (after the board inputs, build `5c310caf920a-83e6bc9f`): lowbatt = 0 and psw_off = 0; the On sequence runs: push `0xFE05DA28` at AP icount 37,044,636, flag "2ND!" `0xFE05D9F8` at 37,408,621 (E6700034).
- [I] The mode is not 7 in run x-gates: the power-off gate `0xFE060D6C` has 0 hits and the Off sequence never starts [O-neg].

## 6 Limits

- [A] The mode decision is the loader's own; the factor inputs are the Darwin reply and the backup values above. The emulator's reply comes from the board defaults of E6700033.
- [U] The mode value `m` itself is not read from the gate file (the `seq_sel` gate logs the selector arguments only).
- [U] The 25 entries of the factor table are decoded only for factors 6..16 (mode 7); the others are not decoded here.
- [U] The real camera's boot-time values other than `0x510014` (`0x510013` and the other backup IDs): not measured.

## 7 Claims and frontier

- Claim C6700034: the boot-mode selector, the factors lowbatt and psw_off with their inputs, the backup store source and the real reply value 0x4A09, with the labels above.
- Frontier F32: no row decided here. The inputs feed F32-H19 (battery value [A]) and F32-H18 (Darwin EXTI routing) in E6700033.
