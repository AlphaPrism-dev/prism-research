# E6700052 - ILCE-6700 simulator: the power-on runs through Adam and the CP-Darwin link to the camera's shooting screen, and reports the SD slot as the card option says

**Date:** 2026-12-24 · **Type:** hardware models and board inputs; summary of the runs between E6700050 and the first shooting screen.

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown; [W] upstream lead.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored).

Emulators commits include `e8097ff` (CP SIO5 to Darwin MFS5), `bf05559`, `ccf0f80`, `7b5d13c`, `afc2d14`, `90d3b4b`, `f088c79`,
`52b3b17`, `99bda29`, `2618eab`, `d27d602`, `10e8efb`, `f582aae`, `62fea14`. Follows E6700050, whose Darwin ADC stop is passed.

## 1 CP, Darwin and Adam [O unless marked]

- The CP-Darwin link runs; Darwin's P24 and P09 are wired to CP pins. The CP validator accepts the frames and prints
  "First Event From Front" at 1.812 s (run `az-p29`, board pin P29 = 0; the role of P29 stays [U]).
- Adam takes the CP mailbox command and reports ready: 15 networks created (run `bj-adam`). The NPU front end completes only
  init command buffers; compute kicks raise nothing.
- Darwin MFS5 showed an RX interrupt storm that QEMU's NVIC level re-pend could cause (run `bq-storm`). The option
  `nvic-level-yield` (default on) lets an equal-priority pending interrupt go first [I]; a real Cortex-M3 window of this kind
  is not expected. Run `bo-nvic`: 149 link cycles.

## 2 Shooting screen [O]

- With Darwin's error inputs quiet (P25 = 0 [O path], P26 = 1, P60 = 1 [A], P3A = 1 [I]) the AP shows no camera error.
  P25 = 1 had made the CP post shutdown factor OFF_BY_MECH_ERR.
- The AP then draws the whole still shooting screen (run `ce-long`).
- SD card detect is Darwin P3E (low = card) [O]. Default: empty slot. `--sd-card IMAGE` attaches an overlay and sets P3E = 0;
  the screen then shows the card state. Run `ci-isp`: with the empty slot the app shows "NO CARD" and no dialog.
- Camera error and card read error before these inputs were model faults, not card or mount faults.

## 3 Not claimed

- Wall time and repeatability: E6700054. Live view: E6700053.
