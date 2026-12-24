# E6700051 - ILCE-6700 simulator speed: the power-on resumes its own boot at 6.0 s in 1 to 4 s, the running simulator needs half the host time, and the CP's endless 0xF4810000 poll was a missing HDMI CEC status (F31-H37)

**Date:** 2026-12-24 · **Type:** one hardware model (`cp-cec`), host tooling, host-time work; receipts for unchanged guest behaviour.
Emulators commits `4eed0a7` (cp-cec), `126276d` (boot checkpoint), `3a7c6b8` (host time, patch 0030); prism-research commits
`48ceeb4fb`, `34c973ffd` (`--boot`), `6e9e4521f` (round trips), `d6c60f040` (`--boot resume`). Follows E6700043; its section 5
(checkpoint not implementable) is superseded by section 2 here.

Labels: [O] observed in a run summary, log, profile or source; [I] inferred; [A] assumed; [U] unknown.

## 1 cp-cec: the poll of F31-H37 [O unless marked]

- The page 0xF4810000 is an HDMI CEC controller (model file C30). As plain storage it gave the driver its own clear of status
  +0x180 bit 0 back as a received message; the driver read length 0, reported an error, and the stack switched the block off and
  on, about every 3 ms from 1.12 s on without an end. With a write-1-to-clear status [I] the loop does not start.
- Runs `fast-6` (`cp-cec=off`) and `fast-5` (on), 7 guest s: CP instructions 3,255,909,316 -> 1,246,786,905 (-62 %), CP CPU time
  91.6 -> 67.6 s; the same 66 panel pictures. So the load was a retry storm of a missing model, not work the camera does.

## 2 Boot checkpoint [O]

A real ROM power-on stores the three paused machines, the eMMC overlay and the launcher's state at 6.0 s of AP time; a later run
with the same key (binary, options, inputs, keys before 6.0 s, launcher sources, host) continues there. Design: emulators README
"Boot checkpoint of the ROM power-on"; use: A6700_SESSION_SETUP.md 3.11.

| Pair (real, resumed) | Up to | Identical |
| --- | --- | --- |
| `fast-13`, `fast-14` | 8.5 s, ENTER at 5.0 s, MENU at 6.5 s | icounts dw 27,194,861 / cp 1,468,919,625 / ap 1,767,162,835, 46843 boundaries, AP and CP registers, kernel log, eSRAM, Darwin SRAM, UART logs, ap-unimp.log, key log, 113 files of panel pictures, 512 draw pictures |
| `fk-34`, `fk-35` (0.3 s checkpoint, commit `3a7c6b8` build) | 0.35 s | the same fields |

Only the start-up and checkpoint lines of `ap.log`, `cp.log`, `dw.log` and the pictures' `wall_ns` differ. Stored once in 2 to
16 s (host load 8 to 200), 1.2 GB.

Two gaps of QEMU's own device state came out: the vmstate of a 32-bit CPU with EL3 loses SCR and one bank of the banked cp15
registers (the Adam cores then stop in an endless prefetch abort), and `sdhci` loses Host Control 2 (64-bit ADMA descriptors are
read as 32-bit ones). The checkpoint stores both directly. A `savevm` rung of the AP or the CP has the same gaps [I].

## 3 Host time [O]

Profiles (`sample`, run `fast-15`, per guest phase) and what was changed in `3a7c6b8`: DMA330 programs walked the flat view for
every opcode and beat; the eMMC was read with one `blk_pread` per 512 bytes; every due virtual deadline and every idle pass woke
the main loop, which then competed for the BQL; `tcg_tb_lookup` for each device access in the middle of a TB; SHA-256 of the
picture receipts in portable C; panel and scene rows computed again although their sources repeat.

| Run | What | 1-min load at the end | Wall | CPU dw / cp / ap |
| --- | --- | --- | --- | --- |
| `sp-final` | reference before this work, 7 s | 3 | 136.4 s | 6.5 / 74.5 / 54.5 s |
| `fast-15` | before `3a7c6b8`, 7 s | 25 | 412.7 s | 10.3 / 72.1 / 102.4 s |
| `fast-16` | after, 7 s | 78 (up to 230 before) | 295.8 s | 8.2 / 65.1 / 72.5 s |
| `fr-1`, `fr-3` | before, resumed, 6 to 8 s | alternating with the next row | 37.2, 35.5 s | 1.9 / 16.9 / 7.1 s |
| `fr-2`, `fr-4` | after, resumed, 6 to 8 s | | 17.2, 17.7 s | 0.9 / 9.9 / 4.5 s |

`fast-15` and `fast-16` have equal icounts (cp 1,249,741,414, ap 1,602,784,851, dw 22,338,252), 43776 boundaries, registers,
kernel log, eSRAM, Darwin SRAM, UART and ap-unimp logs, 579 picture receipts and draw logs (without `wall_ns`).

- Start to the shooting screen: 121.7 s (`sp-final`, load 3) -> 1.0 s (`fast-10`, load 8), 1.8 to 3.8 s at loads far above the
  core count. The first run of a new binary or option set still boots for real.
- Running simulator (shooting screen): 18.2 -> 8.7 host s per guest s at the same load.
- Launcher round trips (`6e9e4521f`): the 25579 epochs of 1 us at the start 17.2 to 17.4 -> 14.4 to 15.8 s.

## 4 Not done [I]

- AP and CP at the same time within an epoch: at most the AP's third of the running simulator; it changes when the CP sees the
  AP's posted writes (plan R.1), so it is a guest-visible timing change.
- The first 0.1 s (about 15 to 17 s): the CP polls the SPI0 slave status while the epochs are 1 us. Skipping a poll loop to the
  next possible change needs a proof per loop that nothing else can end it.
