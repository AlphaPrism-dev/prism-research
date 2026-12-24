# E6700030 - ILCE-6700 PCIe on the ROM power-on path: PRSNT net non-inverted with board pull-down, CP 0xB_ alias, AP-to-CP memory link and staggered epochs (plans Q and R.1; frontier F32)

**Date:** 2026-12-15 (session) · **Round:** E6700030 · **Type:** contract change and power-on run (host-side emulator only; no write to the camera, no camera access of any kind). Follows E6700029. Frontier F32.

Labels: [O] observed in a run log, gate file, summary or register dump (run name given), [O static] read from the loader or MINI Loader code, [I] inferred, [A] chosen or assumed (owner decision or model choice), [U] unknown, [O-neg] searched and absent, [W] upstream reference (not a camera read).

## 1 The change [O]

- Emulators: `d449c5b` (plan Q: options `pcie-prsnt-net`, `cp-pcie-b-alias`, `pcie-mem-link`, all default on, `=off` controls), `83a6be4` (boundary JSON keeps the machine members at top level), `69ab470` (plan R: the PRSNT net becomes non-inverted with a pull-down; the plan Q inverted wording is removed).
- Prism-research: `b5e2f4464` (launcher, staggered epochs), `d1e93166a` (test classification), `e54d5fb12` (stop matcher), `023f065d5` (plan R documents and classification).
- Effective options of run x-gates (its `ap.log` and `cp.log` option lines) list `pcie-prsnt-net`, `pcie-mem-link`, `pcie-ob-aperture`, `spi0-boundary-apply`, `ddrc-cmd` (AP) and `cp-pcie-b-alias`, `pcie-prsnt-net` (CP).

## 2 The PRSNT wire [O static] and the owner decision

- [O static] The CP MINI Loader's PRSNT pin is the fallback key P0.21 (its stub resolver at `0xFE0A7558` returns -1). Its pre-init writes are `0xFE0A7B08` WDATA_CLR (drives 0), `0xFE0A7B20` PORTSEL/FUNC_SET, `0xFE0A7B38` INEN_CLR and `0xFE0A7B4C` DIR_SET (output). `0xFE0A7E10` WDATA_SET (drives 1) is reached only when the Init-Dev call at `0xFE0A7D40` returns 0 (endpoint init success). No other store to P0.21 exists in the MINI Loader.
- [O static] The AP's PCIe state 7 (`0xFE05FED0`, after loader step 27) polls AP GPIO P17.7 (Backup `0xF909AD/AE`; fallback 17/7 at `0xFE05FBC8` and `0xFE05FC0C`) for RDATA = 1, then logs "LD3:PCIe Open state done" at `0xFE05FF78`. It has no timer.
- [O] Run v-gates (build 69ab47070905): the CP Init-Dev gate `0xFE0A7D40` returns x0 = 0 at CP icount 48,950,014, WDATA_SET `0xFE0A7E10` follows at CP icount 48,950,110, and the AP's `0xFE05FF78` is after it in the run's gate order. Run x-gates (build 5c310caf920a-83e6bc9f) gives the same CP icounts (`cp_initdev` 48,950,014, `cp_prsnt_set` 48,950,110). Its `ap.log` shows `a6700-spi0 (AP master): peer PRSNT -> 0` followed by `peer PRSNT -> 1`.
- Owner decision 2026-12-15, "Non-inverted, pull-down" (replaces plan Q's inverted net). [A] The board net is the CP's P0.21 output; while the CP does not drive it the AP reads 0 (pull-down); the AP's state 7 opens only after the CP's Init-Dev success raises the pin. The plan Q inverted net rested on a wrong decode ("the CP never sets it high") and is superseded; E6700029 section 4 (polarity [U]) is answered in the model by this decision, not by a board measurement.

## 3 The CP 0xB_ alias [O config, I mapping]

- Option `cp-pcie-b-alias` (default on) gives the CP CPU-only aliases for its RAM-backed regions below 4 GiB at `0xB_0000_0000 + base`. MMIO and unmapped parts of `0xB_` stay unmapped (an external abort, as in E6700029).
- [I] Bus `0xB_X` reaches CP local `X` (low 32 bits). This is the only reading that makes the AP's writes to `0xB_FE0B0000` and `0xB_FE049000` and the CP's reads of `0xFE0B0000` and `0xFE049000` agree.
- [O] Run x-gates: the CP's flag poll sees the "2ND!" word at `0xFE0A7784` (CP icount 51,111,678), and the CP jumps to `0xFE049000` (CP icount 51,196,325). The exception gate `cp_exc_e` (`0xFE0A838C`, E6700029 section 2) has 0 hits in this run [O-neg].
- [U] Whether the real `0xB_` range also aliases MMIO. [U] The real endpoint's inbound translation (F32-H13) is not decoded; the model's MEM link (section 4) carries the writes instead of the endpoint.

## 4 The AP-to-CP memory link [O counters, I transport]

- Frames on the existing SPI0 link chardev: MEM_WR (posted, sent at the AP's boundary stop), MEM_RD and MEM_RD_RESP (synchronous, served by the paused CP). The AP outbound MEM match (aperture CPU `0xD8000000`, 128 MiB, E6700029 section 3) maps `bus = target + (A - base)`.
- [O] Run x-gates, boundary summary `pcie_mem`: `prsnt` 1, `mem_window` true; AP `wr_tx` 1053, `rd` 0; CP `wr_rx` 1053, `wr_applied` 1053, `wr_pending` 0, `rd` 0. The "2ND!" word and the block pushes cross the link and are applied in the CP.
- [O-neg] The AP's "DDR!" read (gate `rd_ddr` `0xFE05DC7C`) has 0 hits in run x-gates, so no MEM read is exercised in this run (`rd` 0). The read path (paused-CP service) is unproven on a real stop. See E6700034 and F32-H17.

## 5 Staggered epochs [O]

- [O] Run x-gates: the launcher switches to staggered epochs at boundary 28173 when the CP reports PRSNT driven high (log line "staggered epochs from boundary 28173"); summary `timebase.stagger` gives `from_epoch` 28173 and 272 staggered epochs of 28,445 boundaries. Drain host time maximum 0.00144 s.
- [O] Earlier runs v-gates and v-det (build 69ab470, plan R) were bit-identical in gates and timebase. The x-gates run has no repeat, so its determinism is [U].

## 6 Limits

- [U] Real wiring of P0.21 and P17.7 on the board and whether the real pin is pulled down; [A] the pull-down is the owner decision.
- [A] The MEM link is a model transport, not PCIe TLPs. [U] The real CP inbound window (F32-H13).
- The wait is shown only up to the CP's jump: the AP's DDR! read and the kernel start are not reached (E6700034 section 5).

## 7 Claims and frontier

- Claim C6700032: the PRSNT net, the CP alias and the MEM link as the model's contracts, with the run x-gates counts [O] and the labels above.
- Frontier F32: F32-H11 (0xB_ window) supported, with the model reading [I] and the real CP target [U]; F32-H12 (PRSNT polarity and wiring) supported, with the board net [A]; F32-H13 (CP endpoint inbound path) stays open.
