# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-14, current through E6700025)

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
| Default (every default-on model on) | **145,053,219** | 595,710,400 | emulators `1ff261f` (AP-02 `scu-seed`), unchanged through `6ed46cf` (ROM-path plans D-L, E6700020-E6700024) |
| `scu-seed=off` control | **145,058,138** | 595,720,400 | the pre-AP-02 canonical head (`defon-r1`); records before 2026-12-14 cite it |

PC `0xffffff80082f4ad4` in both. A default-on head that moves is a signal, not a failure, as long as the
`=off` control reproduces its value (E6700019 section 1). A ladder build must reproduce the head that
matches its options (E9431).

## Binaries

`bins/current` is `det-b69f3fc7` (2026-12-02) and lags emulators HEAD (`6ed46cf`, 2026-12-14) by every
model since: it does not carry the AP-xx options of E6700019, the E6700002-E6700011 machines, the 2026-12-12
defaults, or the ROM-path options of E6700020-E6700025. Before any run, confirm the binary has the options under test
(`strings $QBIN | rg '<option>'`); a run on an older binary is no receipt for newer code. The E6700019
receipts used the `defon` tree build (identities: E6700019 section 2). The ROM-path receipts (E6700020-E6700025)
used `bins/6ed46cfb03b2-78eb5963` (sha256 in E6700025). Base tree: `q11.1.4` in the build root
(`artifacts/toolchains/qemu-a6700-build/` on macOS; build logs under its `logs/`).

## Current state

1. **ROM-only power-on, frontier [F32](frontier/F32.toml) (open; E6700020-E6700025).** Zero-flag power-on, nothing
   preloaded, Darwin first: Darwin reaches Seton at 112 ms (gate [A]), then AP and CP start. The AP boot ROM runs the
   eMMC loader through all 27 steps; the camera's kernel (4.9.186-scel) brings up four CPUs, mounts the squashfs root
   at 1.04 s and loads the Sony modules (run `m2-dram`: budget 3 s AP time, 2 min 18 s wall). A userspace start is not
   observed: no panic and no init error line (F32-H2). The options and summary fields are in
   [A6700_SESSION_SETUP section 3.11](../A6700_SESSION_SETUP.md).
2. **Frame path, frontier [F31](frontier/F31.toml) (open).** First co-sim frame (E6700001, C6700001):
   resume run `gate-e670001-h38-resume-r2` (rung `e9883c-e32000`, binary `e9883-vout-ready-c5911a99`,
   preset `e9883-head`, scanout tap via `--ap-opt`, epoch 60000) shows 25 non-clear firmware draws on two OSD
   surfaces (guest 36.378-36.448 s) after the single OSD post `0xBA525A` x1 and GO `0xB44A36` x1. Both real
   firmwares are on the default path. F31-H38's "no scanout draw is shown" is refuted; the single post
   produces a frame [I]. The AP `sequence_display_setup::run()` completes for object `0x10c1780` on the
   mode-0 property-update path (`[this+0x1d0]=0`); `set_lcd_brightness` and `vdf_update_yuv` stay 0.
   Earlier stops on this path (E9768-E9883, Bonobo stand-in E9873): FINDINGS (c) and the archive.
3. **CP boot track (E6700002-E6700011; emulators `fe65c70`, `c8fc8df`; prism-research `aa4cb45e8`).**
   Booting both chips the camera's way; separate from the frame path (the co-sim still preloads the CP).
   Both tracks stop before DDR [O]:
   - AP ROM boot (E6700011): with `darwin-link` and the Darwin machine `sony-a6700-darwin`, the eMMC loader
     passes `DwnCom:InitCom` and `Setup PCIe` and stops in step 8 "Wake DDR", polling the unmodelled DDR
     PHY status `0xF105E400`, then `0xF105F400` (run `dw-rom2`). Superseded by E6700025: the ROM-only run
     `m2-dram` passes "Wake DDR" and completes all 27 steps (item 1).
   - CP SPI push (E6700003): the pushed DGU code stops fail-closed at the eFuse block `0xF13B8000`; the next
     records program the DDR controller/PHY `0xF105E000..0xF1061FFF`.
   - Raw boot0 (E6700010) boots through the Mira ROM [W] without the plaintext fixture (SPAcc warm path,
     eMMC boot operation cold path); the ROM UART boot mode starts the upstream fastboot payload, whose DWC3
     session gets no reply [U].
   - Reading [I] (E6700006, E6700007): the a6700 CP is pushed by the AP through the ROM monitor at every
     cold boot and then runs `loader_nor` table B.
4. **Live camera session 2026-12-13 (E6700012-E6700018) and backlog session (E6700019).** The live dumps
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

- **F32 (E6700025 section 5; rows F32-H2..H9 in [frontier/F32.toml](frontier/F32.toml)):** the userspace start
  (`/sbin/init` exec, F32-H2); the kernel's DWC3 `f10c0000.usb` "not a DesignWare USB3 DRD Core" and the SPI1-4
  `amba_device_add -19` (F32-H3, F32-H4); the eMMC "HS200 mode is not enabled" (F32-H5); the loader ring
  suppression and the skipped loader steps 15/16 under flag 0x8000 (F32-H6); Darwin's TX underruns after XFER #1
  (F32-H9). Camera go-aheads only for F32-H7 (the cores 1-3 secondary release window) and F32-H8 (the Darwin Seton gate).
- **F31-H38:** name the sequence after `sequence_display_setup` and what the AP waits for after the GO;
  trace the GPE-command issuer to decide whether the draws are the AP UI stack coming alive (superseding the
  F31-H24 blocker) or a CP-side boot display.
- **F31-H37:** the 8 `E9883_F481_*` late-dispatch gates fired 94 times in the E6700001 run; deref values
  not decoded.
- **CP boot track:** (1) does `PCIe 1st` also fault on the real pushed path (whole `nor_ldr.img` at
  `0xFE040000`)? (2) does the AP loader's `SPI 1st` run on the push path? (3) which Backup map the AP loader
  selects, and the a6700 AP strap value [U] (E6700004). (4) SIO bit 29: self-clearing [W] versus the
  `cp-sio-xfer` latch [A] (E6700006 section 5). (5) where `loader_nor` logs (all CP UART files empty).
- **Backlog [U] (E6700019 section 5):** AP-12 SDHCI mmc1/mmc2 (waits for the Wi-Fi path decision), AP-14
  GIC `num-irq` 480 -> 288 (changes the GIC saved-state size; see owner questions below), AP-16 SPI1-4 /
  SIO1-2 / memory stick, AP-17 unverified blocks (ADC `0xF1040000`, GPE1, SYSV; needs a camera capture),
  CP-04 NC windows (overlap with the bootrom), CP-06 revisit now that AP-01/AP-07 are modeled. s2/s9 producer
  stop: cheapest unlock is the caller xref of func `0x1811F8` in `cpapp-b.bin`.
- **Tooling:** the scanout tap records `guest_time_ns` only; add `wall_ns` per draw.

## Next steps (ranked)

1. F32-H2 first (no camera): the `/sbin/init` exec and the userspace task list of a power-on run
   (`a6700_trace`, `a6700-ap-tasks`). Then the read-only decodes F32-H3, F32-H4 and F32-H6 (kernel probes and loader
   ring writes, static), F32-H5 (SDHCI writes around the mode switch) and F32-H9 (Darwin MFS5 enable at each START).
2. F31-H38 statically first: callers of the post-`sequence_display_setup` sequence and the GPE-command
   issuer (ledger, `a6700_refs`, typed C on 8093); one gated run from the E6700001 rung only if static work
   cannot split the row.
3. CP boot track: the DDR controller/PHY contract `0xF105E000..0xF1061FFF`, shared by both tracks (AP
   "Wake DDR" polls `0xF105E400`/`0xF105F400`; CP after eFuse `0xF13B8000`), derived from the AP loader's
   Wake DDR step and the CP DDR records, fail-closed, no invented training results; the CP eFuse model goes
   with it (E6700003 decision: model eFuse and DDR fail-closed together, or keep DGU behind a stand-in).
4. Then the AP loader's own SPI0 push to the CP (replacing the host harness `a6700_spi0_link`).
5. The fastboot DWC3 session: one read of DCTL/DEVTEN/GEVNTADR with the payload in `dwc3_event_poll`
   (E6700010).
6. F31-H37 deref decode from the existing E6700001 gate logs (no run).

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
