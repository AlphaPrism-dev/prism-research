# E6700034 - ILCE-6700 ROM power-on reaches the CP 2nd loader: run x-gates on build 5c310caf920a-83e6bc9f (plans Q, R, R2, T.1); the AP is in a 1 s udelay and the CP runs the pushed block; open blockers (frontier F32)

**Date:** 2026-12-15 (session) · **Round:** E6700034 · **Type:** power-on run with gates (host-side emulator only; no camera access). Follows E6700033. Frontier F32.

Labels: [O] observed in a run log, gate file or summary (run name given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown.

## 1 The run [O]

- Run name `x-gates`; build `5c310caf920a-83e6bc9f` (emulators `5c310ca`, which contains plan R2 `6ad3124` and plan T.1 `51f9d82`). Command: the run-x script's power-on gate run with no machine options. Gate files `gates-x-ap.txt` (sha256 `fb7ab2c684147929bd5e023e77474455f47d80f2412f7b5d7853f784783b0dc8`) and `gates-x-cp.txt` (sha256 `c2183a687acfd17c658846a39f2f826c7378b51ec09da93b70a86f726bc33381`).
- Options: default on (the effective option list of `ap.log` and `cp.log`), with the boot from the ROM (`boot=rom`), the Darwin-first order, the board defaults of E6700033 (`board-power-on on`, no `darwin-adc` or `darwin-pins`), and the staggered epochs of E6700030.
- Budget 5 s: stop reason `budget`, AP guest time at stop 5,063,150,000 ns, 28,445 boundaries, host wall 204.21 s, `spi0_policy` boundary-apply with 51,154 apply iterations.
- E3 heads of the same build (runs x-e3-default and x-e3-scuoff, run-x script): uart-stop icount 145,053,219 and 145,058,138, unchanged.

## 2 Gate sequence [O]

AP (`ap-gates.log`; icounts are the AP's own):
- `lowbatt_cmp` `0xFE060C28` at 34,439,139 (x19 = 0xB0, x20 = 0, x21 = 0x9D): lowbatt 0 (E6700032).
- `psw_ret` `0xFE05199C` at 35,179,521 (x0 = 0): psw_off 0.
- `seq_sel` `0xFE05E054` at 35,275,189.
- `pcie_open_done` `0xFE05FF78` at 35,456,943: the AP passes PCIe state 7 after the CP's PRSNT (E6700030 section 2).
- `push_blk` `0xFE05DA28` at 37,044,636 (x0 = 0xFE06B6D8): the CP block push (On sequence seq B).
- `w_2nd` `0xFE05D9F8` at 37,408,621: the "2ND!" flag store.

CP (`cp-gates.log`; icounts are the CP's own):
- `cp_ml_entry` `0xFE0A4000` at 48,178,045: the MINI Loader runs.
- `cp_initdev` `0xFE0A7D40` at 48,950,014 (x0 = 0): Init-Dev success.
- `cp_prsnt_set` `0xFE0A7E10` at 48,950,110: PRSNT driven high.
- `cp_2nd_seen` `0xFE0A7784` at 51,111,678: the CP's poll sees "2ND!" (E6700029 section 2 poll address).
- `cp_jump_2nd` `0xFE049000` at 51,196,325: the CP enters the pushed block.

Gates with 0 hits [O-neg]: `cp_exc_e` `0xFE0A838C` (no abort, E6700029 is not reproduced); `rd_ddr` `0xFE05DC7C` (the AP's "DDR!" poll); `selfref_caller` `0xFE05D724` and `power_off` `0xFE060D6C` (no SELFREF, mode 7 not taken); `sync_abort_538c8` `0xFE0538C8`.

## 3 Registers at the stop [O]

- AP CPU 0: PC `0xFE05B19C`, in the udelay loop `0xFE05B15C..0xFE05B1A4`, x0 = 1,000,000 us (0xF4240); return address (x30) `0xFE05A21C`. The caller of that return address is not identified in this record [U].
- CP CPU 0: PC `0xFE056A98`, inside the pushed block (offset 0xDA98 from `0xFE049000`), so the CP runs the image it received [O]. The CP's second core is at `0xFE0494F4` [O]; its role is not decoded here.

## 4 Link and boundary counters [O]

- Summary `pcie_mem`: `prsnt` 1, `mem_window` true; AP `wr_tx` 1053, `rd` 0; CP `wr_rx` 1053, `wr_applied` 1053, `wr_pending` 0, `rd` 0 (E6700030 section 4).
- `stagger`: `from_epoch` 28173, 272 staggered epochs; drain host time maximum 0.00144 s.

## 5 Darwin SIO [O]

- `dw.log` has 20 TX-underrun lines (16 "mfs5 TX underrun: 128 of 128 bytes shifted out as 0xFF" and 4 "XFER # ... TX underrun" lines). The first underrun is XFER #2 at Darwin icount 2,188,401; XFER #7 follows at 2,292,757. The XFER lines printed cover #1 to #16 and #100 and #200 (last at icount 5,487,663).
- The log ends with "AP disconnected after 208 XFERs" [O]; the time of the disconnect relative to the budget stop is [U] (the line is the last line of the log).
- This is the first run in which the SIO carries more than one frame each way on a power-on path that reaches the CP. E6700028 section 6 (the P runs) had one frame each way. The underruns recur on this path (E6700025 m3-klog showed the same pattern). F32-H9, F32-H14 and F32-H15 stay open; this run adds counts, not a cause.

## 6 Kernel and loader [O]

- `kernel_log` status is `empty` at this stop [O]: the kernel does not start on this path before the stop.
- The loader log `loader-log.txt` ends at `LDR:FIQ_STATE:[1]` [O]; the loader steps reached are not counted here.
- The AP's "DDR!" read (gate `0xFE05DC7C`) has 0 hits and `rd` is 0 [O-neg]. The AP is still in the udelay of section 3.

## 7 Limits

- [O] Emulator only. The camera is not run; the real CP is not observed past its own 2nd loader.
- [I] The "2ND!" flag and the block push reach the CP through the model's MEM link (E6700030). The real board path is [U] (F32-H13).
- [U] The distribution of the 1 s udelay: its caller and the reason for the wait (the AP's wait for the CP to answer the push, or a loader delay) are not decided here (F32-H17).
- [U] Determinism of this run: it has no repeat. The determinism of the earlier runs (v-gates, v-det) predates R2 and T.1.
- The R2 power-off path is not reached (E6700031 section 5): this run takes the On sequence.

## 8 Frontier F32 (rows and their status after this record)

- F32-H11 (0xB_ window) supported by E6700030 (the model reading [I]; the real CP target [U]).
- F32-H12 (PRSNT polarity and wiring) supported by E6700030 (the board net is [A]).
- F32-H13 (CP endpoint inbound path) open.
- F32-H14 (SIO determinism), F32-H9 and F32-H15 (Darwin underruns) open, with the counts of section 5.
- New rows: F32-H16 (the CP's 2nd loader progress after its jump, open), F32-H17 (the AP's "DDR!" wait and its 1 s udelay, open), F32-H18 (Darwin EXTI routing, open), F32-H19 (battery value 0xB00 [A], open).
- F32-H2 (PID 1 starts) stays open; the kernel start on this path is not reached.

## 9 Claims

- Claim C6700036: the x-gates run result (sections 2 to 6) with the labels above; the claim says the ROM power-on reaches the CP 2nd loader (`cp_jump_2nd`) and that the AP's DDR! wait, the kernel start and the SELFREF path are not reached.
