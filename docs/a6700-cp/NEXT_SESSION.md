# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-23, current through E6700050)

This file is the handoff only: current state, open items, next steps. It holds no rules; the rules are in
[AGENTS.md](AGENTS.md) (ILCE-6700 research) and `emulators/qemu-a6700/AGENTS.md` (emulators checkout).
Everything that used to be here (frame-path history, F31 earlier stops, older plans, used camera go-aheads,
per-round schedules) is preserved verbatim in
[docs/archives/next-session-history-2026-12.md](../archives/next-session-history-2026-12.md).

Do not read the big reference files end to end. Look things up on demand:
`python -m tools.research.knowledge_map query <id|address|term> --short`, then the one section you need of
[FINDINGS.md](FINDINGS.md) (hub), [INVENTORY.md](INVENTORY.md) (device rows), the open rows of
[frontier/F31.toml](frontier/F31.toml) and [frontier/F32.toml](frontier/F32.toml), or [A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md) (procedures).

## Regression heads (the one place for these numbers)

AP `boot-uart` head (`--stop-on-uart 'Brought up 4 CPUs' --budget 60`, runner passes `-smp 4 -m 4G`):

| Configuration | icount | guest ns | Since |
| --- | --- | --- | --- |
| Default (every default-on model on) | **145,053,219** | 595,710,400 | emulators `1ff261f` (AP-02 `scu-seed`), unchanged through `5c310ca` (ROM-path plans D-T.1, E6700020-E6700034; reported unchanged after N, O, P, R2 and T.1 in run x-e3-default) |
| `scu-seed=off` control | **145,058,138** | 595,720,400 | the pre-AP-02 canonical head (`defon-r1`); records before 2026-12-14 cite it; unchanged in run x-e3-scuoff (E6700034) |

PC `0xffffff80082f4ad4` in both. A default-on head that moves is a signal, not a failure, as long as the
`=off` control reproduces its value (E6700019 section 1). A ladder build must reproduce the head that
matches its options (E9431).

## Binaries

`bins/current` is `det-b69f3fc7` (2026-12-02) and lags emulators HEAD (`5c310ca`, 2026-12-15) by every
model since: it does not carry the AP-xx options of E6700019, the E6700002-E6700011 machines, the 2026-12-12
defaults, or the ROM-path options of E6700020-E6700034. Before any run, confirm the binary has the options under test
(`strings $QBIN | rg '<option>'`); a run on an older binary is no receipt for newer code. The E6700019
receipts used the `defon` tree build (identities: E6700019 section 2). The ROM-path receipts of E6700020-E6700025
used `bins/6ed46cfb03b2-78eb5963` (sha256 in E6700025). The receipts of E6700026-E6700029 used `bins/aa13dd8f8e88-df45b813`
(plan N, `gpio-rom-reset`; `p-gates`, `q-gates`, `r-rep1`..`r-rep3`) and `bins/c6788568d912-dbbc1743` (plan P,
`spi0-boundary-apply`; `s-det1`..`s-det3`, `s-off`, `t-cpexc`; sha256 in E6700029). The receipts of E6700030-E6700034
used `bins/69ab47070905-6e55dd37` (plan R; `v-gates`, `v-det`, `w-inputs`) and `bins/5c310caf920a-83e6bc9f` (plans R2 and
T.1; `x-gates`, `x-e3-default`, `x-e3-scuoff`; run identities in E6700034 section 1). Base tree: `q11.1.4` in the build root
(`artifacts/toolchains/qemu-a6700-build/` on macOS; build logs under its `logs/`).

## Current state

1. **ROM-only power-on, frontier [F32](frontier/F32.toml) (open; E6700020-E6700034).** Zero-flag power-on, nothing
   preloaded, Darwin first: Darwin reaches Seton at 112 ms (gate [A]), then AP and CP start. The AP boot ROM runs the
   eMMC loader through its steps; the camera's kernel (4.9.186-scel) brings up four CPUs, mounts the squashfs root
   at 1.04 s and loads the Sony modules (run `m2-dram`, E6700025: budget 3 s AP time, 2 min 18 s wall). That was
   the state before the CP push; the loader now runs its CP push too (item 2).
2. **CP push and its next stop (E6700026-E6700029, 2026-12-15).** Three changes release the push:
   the pad-level seed of P18.8 (`gpio-rom-reset`, default on) stopped the loader's predicate from skipping steps 15
   and 16 (E6700027, F32-H6 refuted); the launcher's AP bootmode `0x131` (bit 6 clear) passes the step-16 DOWNLOAD
   gate (E6700027, run `q-gates`: the SPI0 counts grow and the CP leaves its ROM monitor); SPI0 is deterministic with
   `spi0-boundary-apply` (E6700028, runs `s-det1`..`s-det3` bit-identical: SPI0 counts 25,578 / 25,575, icount
   identical, `cp.log` and `dw.log` identical). The next stop (E6700029, run `t-cpexc`): the CP MINI Loader takes a
   synchronous external data abort (ESR `0x96000010`, ELR `0xFE0A7584`) polling its flag `2ND!` at
   `0x0000000B_FE0B0000`, and halts at -307; the AP is at its step 27 and waits in its PCIe state 7 on P17.7
   (PRSNT). The kernel does not start on this path (`kernel_log` empty in every P run), so the userspace question is
   not reachable on it yet. Old-state reading (E6700026): the kernel was idle from 1.96 s with the CP in its ROM
   monitor, which is the cause F32-H10 records.
   **Answered after that stop (E6700030-E6700034, 2026-12-15, plans Q, R, R2, T.1):** the PRSNT net is the CP's P0.21
   output, non-inverted with a board pull-down [A]; the CP maps its RAM at `0xB_` (low 32 bits [I]); the AP-to-CP memory
   link carries the posted writes. Run `x-gates` (build `5c310caf920a-83e6bc9f`, 5 s): the CP reads `2ND!`, jumps to
   `0xFE049000` (CP icount 51,196,325) and runs the pushed block; the AP stops in a 1 s udelay before its DDR! read
   (`0xFE05DC7C`, not reached); the kernel does not start. Darwin's reply +0x18 is now the real camera's `0x4A09`
   (board defaults; E6700033), so the On sequence runs and the SELFREF path does not (E6700032).
3. **Frame path, frontier [F31](frontier/F31.toml) (open).** First co-sim frame (E6700001, C6700001):
   resume run `gate-e670001-h38-resume-r2` (rung `e9883c-e32000`, binary `e9883-vout-ready-c5911a99`,
   preset `e9883-head`, scanout tap via `--ap-opt`, epoch 60000) shows 25 non-clear firmware draws on two OSD
   surfaces (guest 36.378-36.448 s) after the single OSD post `0xBA525A` x1 and GO `0xB44A36` x1. Both real
   firmwares are on the default path. F31-H38's "no scanout draw is shown" is refuted; the single post
   produces a frame [I]. The AP `sequence_display_setup::run()` completes for object `0x10c1780` on the
   mode-0 property-update path (`[this+0x1d0]=0`); `set_lcd_brightness` and `vdf_update_yuv` stay 0.
   Earlier stops on this path (E9768-E9883, Bonobo stand-in E9873): FINDINGS (c) and the archive.
4. **CP boot track (E6700002-E6700011; emulators `fe65c70`, `c8fc8df`; prism-research `aa4cb45e8`).**
   Booting both chips the camera's way; separate from the frame path (the co-sim still preloads the CP).
   Both tracks stop before DDR [O]:
   - AP ROM boot (E6700011): with `darwin-link` and the Darwin machine `sony-a6700-darwin`, the eMMC loader
     passes `DwnCom:InitCom` and `Setup PCIe` and stops in step 8 "Wake DDR", polling the unmodelled DDR
     PHY status `0xF105E400`, then `0xF105F400` (run `dw-rom2`). Superseded by E6700025: the ROM-only run
     `m2-dram` passes "Wake DDR" and completes all 27 steps (item 1).
   - CP SPI push (E6700003): the pushed DGU code stops fail-closed at the eFuse block `0xF13B8000`; the next
     records program the DDR controller/PHY `0xF105E000..0xF1061FFF`. Superseded for the ROM path by E6700027 and
     E6700029 (item 2): the loader's own push now reaches the CP MINI Loader.
   - Raw boot0 (E6700010) boots through the Mira ROM [W] without the plaintext fixture (SPAcc warm path,
     eMMC boot operation cold path); the ROM UART boot mode starts the upstream fastboot payload, whose DWC3
     session gets no reply [U].
   - Reading [I] (E6700006, E6700007): the a6700 CP is pushed by the AP through the ROM monitor at every
     cold boot and then runs `loader_nor` table B.
5. **Live camera session 2026-12-13 (E6700012-E6700018) and backlog session (E6700019).** The live dumps
   became default-on models with `=off` controls: AP-01 `pcie-iatu-unrolled`, AP-02 `scu-seed`/`scu-size-2k`,
   AP-03 `gpio-absent-fault`, AP-04 `pl330-abort-line`, AP-05 `gic-live-targets`, AP-06 default 4 CPUs
   (`-smp 1` control), AP-07 `pcie-rc-caps-live`, AP-08 `pcie-ep-caps-live`, AP-09 `i2c-designware`, AP-10
   default 4 GiB RAM (`-m` control), AP-13 `gpio-seed-live`, AP-15 `pcie-phy-size-256k`, CP-02
   `cp-live-windows`, CP-03 `cp-memcfg4-device` (emulators `85651cb..8517363`; receipts per item in
   E6700019 section 3). Handoff points of the live session (E6700019 section 4): the CP stamp/FIFO producer
   stop between snapshots s2 and s9 stays [U] (E6700018); CP DRAM above 1 GiB is mapped by `cp-dram-window`
   and CP-02, its physical extent stays [U]; the endpoint BAR2/link values are now the live ones (AP-07,
   AP-08); the CP debug shell never starts on this camera (`console_enable=N`, E6700016).

## Open items

- **F32 (E6700030-E6700034; rows F32-H2 and F32-H9..H19 in [frontier/F32.toml](frontier/F32.toml)):** (a) the CP
  side of the `0xB_` window (F32-H11) and (b) the PRSNT output against the AP's P17.7 wait (F32-H12) are supported in
  the model (E6700030). Open: (c) the CP PCIe endpoint inbound path (F32-H13, the model's link bypasses it); the CP
  2nd loader's progress after its jump (F32-H16); the AP's DDR! wait in its 1 s udelay (F32-H17); Darwin EXTI routing
  (F32-H18); the battery value 0xB00 [A] (F32-H19, camera read needs a go-ahead). Then the userspace start (`/sbin/init`
  exec, F32-H2). The SIO determinism (F32-H14) and the Darwin underruns (20 lines in run x-gates; F32-H9, F32-H15).
  R2 acceptance step 3 (boot mode 7 to the power-off loop) has no run after `6ad3124` (E6700031 section 7). The kernel's DWC3 `f10c0000.usb` "not a DesignWare USB3 DRD Core" and the SPI1-4
  `amba_device_add -19` (F32-H3, F32-H4); the eMMC "HS200 mode is not enabled" (F32-H5). Refuted: the loader's skipped
  steps 15/16 were a model fault (F32-H6; the ring-header suppression `[+8]` = 1 stays [U]). Supported: the old-state
  stall was the CP never booting (F32-H10). Camera go-aheads only for F32-H7 (the cores 1-3 secondary release window)
  and F32-H8 (the Darwin Seton gate).
- **F31-H38:** name the sequence after `sequence_display_setup` and what the AP waits for after the GO;
  trace the GPE-command issuer to decide whether the draws are the AP UI stack coming alive (superseding the
  F31-H24 blocker) or a CP-side boot display.
- **F31-H37:** the 8 `E9883_F481_*` late-dispatch gates fired 94 times in the E6700001 run; deref values
  not decoded.
- **CP boot track (items 4 above):** (1) does `PCIe 1st` also fault on the real pushed path (whole `nor_ldr.img` at
  `0xFE040000`)? (2) does the AP loader's `SPI 1st` run on the push path? (E6700029: step 27 is reached in the P
  runs). (3) which Backup map the AP loader selects, and the a6700 AP strap value [U] (E6700004). (4) SIO bit 29:
  self-clearing [W] versus the `cp-sio-xfer` latch [A] (E6700006 section 5). (5) where `loader_nor` logs (all CP UART
  files empty).
- **Backlog [U] (E6700019 section 5):** AP-12 SDHCI mmc1/mmc2 (waits for the Wi-Fi path decision), AP-14
  GIC `num-irq` 480 -> 288 (changes the GIC saved-state size; see owner questions below), AP-16 SPI1-4 /
  SIO1-2 / memory stick, AP-17 unverified blocks (ADC `0xF1040000`, GPE1, SYSV; needs a camera capture),
  CP-04 NC windows (overlap with the bootrom), CP-06 revisit now that AP-01/AP-07 are modeled. s2/s9 producer
  stop: cheapest unlock is the caller xref of func `0x1811F8` in `cpapp-b.bin`.
- **Tooling:** the scanout tap records `guest_time_ns` only; add `wall_ns` per draw.
- **Observation to keep in view:** the P-path runs carry one SIO frame each way at the stop (E6700028 section 6); run
  `x-gates` carries 208 Darwin XFERs with 20 TX-underrun lines on the on-arrival delivery (E6700034 section 5), with no
  repeat, so the SIO determinism is open.

## Next stop (2026-12-23, through E6700050)

- **Darwin stop:** `REFUSE adc unit 0 ch 7: conversion without a darwin-adc value` at icount 51633570 (run `ar0-diag`, E6700050). The power sequencer's step reaches the ADC averaging read (0x153f0..0x1543e). Next: a value for unit 0 channel 7 with a source, or an owner-decided [A] value, then the other channels of the config table 0x37788. What channel 7 measures is [U]; the callers 0x973a and 0x9c44 are not decoded.
- **Darwin already passed:** the flash-store drop (`6af2637`): four stores to 0x0 and 0x4 are logged as dropped and the run goes on past icount 32.6M. The aq-diag trace writes 0x29 to 0x200039d1 (last write at pc 0x2729e, ic 1440006); task creation starts at 0x9A16 and 0x9A52 never ran in that window (E6700050 section 3).
- **Adam:** the tick handler 0xFE65C48 has not run in any run read (`ar0-diag`, never-ran). `ar0-diag/cp.log` has no `adam: boot 2` line. This is explained by its early stop [I]: ar0 stopped at CP vclock 1.728 s, and the line appears in `ap-acc` and `ap-diag` at CP guest time 2.527 to 2.827 s (E6700050 section 6). B004 = 3 is not reached.
- **AP:** `First Event From Front` is not printed in any run read (AO, AP, AQ, AR). The AP kernel log ends at `Restarting tasks ... done.` in each run.
- **Open record work:** the link model files A34, A25, C6, C7, C10 and L1 are not updated for E6700048 and E6700049 (see E6700049 section 8). The aq-diag trace shows the Base Timer ISR 0x1A7EC running 4 times; which channel each run served is not shown by the trace.
- The "Next steps (ranked)" list below predates E6700049 and E6700050. Items 1 to 7 still hold where they name an open row; re-check each against these notes before use.

## Next steps (ranked)

1. Static first (no run): (c) the CP endpoint inbound setup (F32-H13, INVENTORY C7); the decode of the AP's 1 s udelay
   caller at `0xFE05A21C` (F32-H17); the pin to ext-int routing for the Darwin EXTI (F32-H18, plan T.2, not implemented).
   (a) and (b) are answered in the model (E6700030); a camera read of P17.7 or of the battery ADC needs an owner go-ahead.
2. One run with a budget above 5 s on the x-gates gate set (adds the AP's DDR! read `0xFE05DC7C` and the CP's later gates,
   F32-H16/H17), then F32-H2 (the `/sbin/init` exec and the userspace task list via `a6700_trace` and `a6700-ap-tasks`).
   Add the mode-7 gate run (gates `0xFE05D724`, `0xFE055360`, `0xFE060D6C`; E6700031 section 7) to close R2 acceptance step 3.
3. SIO determinism and the Darwin underruns (F32-H14, F32-H15): two repeats of a run with the full SIO exchange under
   host load, compared with `a6700_trace diff` on the `dw.log` XFER lines. Then the MFS5 enable check per XFER (F32-H9).
4. Then the read-only decodes F32-H3, F32-H4 and F32-H5 (kernel probes and the SDHCI writes around the mode switch).
5. F31-H38 statically first: callers of the post-`sequence_display_setup` sequence and the GPE-command
   issuer (ledger, `a6700_refs`, typed C on 8093); one gated run from the E6700001 rung only if static work
   cannot split the row.
6. The fastboot DWC3 session: one read of DCTL/DEVTEN/GEVNTADR with the payload in `dwc3_event_poll`
   (E6700010).
7. F31-H37 deref decode from the existing E6700001 gate logs (no run).

## Other frontiers (unchanged, one line each)

- F12 per-row opt-ins are frozen; `a6700_cosim_rowcheck` identities need `ap-send-trace` (cp-peer only)
  (E9364, E9365).
- F28: the last UART line follows `uipc_oom` (message-pool exhaustion [I]); revisit after the co-sim drains
  messages.
- F27 paused (SD-slot plan not applied). F26 (DWC3 M2): each run needs an owner go-ahead.
- Map claim C25 / frontier F07 ("pciedma.ko missing") are stale for `pciedma` (built in, R5); marked in
  the map.

## Live camera data

Live-state captures: E9566 (2026-12-06; FINDINGS "Live camera state") and the 2026-12-13 dumps
(E6700012-E6700018; FINDINGS live section). Compare an emulator console capture with
`python -m tools.research.a6700_state_compare`. Camera access rules: root `AGENTS.md` section 2 and
[AGENTS.md](AGENTS.md) hard rules; no go-ahead is open.

## Questions for the owner (not decided here)

- AP-14: accept a GIC saved-state change (every pinned rung refuses and must be re-pinned) to match the
  live 288-INTID GIC?
