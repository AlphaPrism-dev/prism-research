# E6700051 - ILCE-6700 simulator speed: the power-on resumes its own boot at 6.0 s in 1 to 4 s, the running simulator needs half the host time, and the CP's endless 0xF4810000 poll was a missing HDMI CEC status (F31-H37)

**Date:** 2026-12-24 · **Type:** one hardware model (`cp-cec`), host tooling, host-time work; receipts for unchanged guest behaviour.
Emulators commits `9fa9639` (cp-cec), `ff4c451` (boot checkpoint), `e454f5e` (host time, patch 0030); prism-research commits
`48ceeb4fb`, `34c973ffd` (`--boot`), `6e9e4521f` (round trips), `d6c60f040` (`--boot resume`). Follows E6700043; its section 5
(checkpoint not implementable) is superseded by section 2 here.

Labels: [O] observed in a run summary, log, profile or source; [I] inferred; [A] assumed; [U] unknown.

## 1 cp-cec: the poll of F31-H37 [O unless marked]

- The page 0xF4810000 is an HDMI CEC controller (model file C30). As plain storage it gave the driver its own clear of status
  +0x180 bit 0 back as a received message; the driver read length 0, reported an error, and the stack switched the block off and
  on, about every 3 ms from 1.12 s on without an end. With a write-1-to-clear status [I] the loop does not start.
- Runs `fast-6` (`cp-cec=off`) and `fast-5` (on), 7 guest s: CP instructions 3,255,909,316 -> 1,246,786,905 (-62 %), CP CPU time
  91.6 -> 67.6 s; the same 66 panel pictures. So the load was a retry storm of a missing model, not work the camera does.
- Correction after review (emulators `2eecc17`): the first version answered only a 0 to 1 edge of the start bit +0x044, so from
  the second transmission on no result came. The driver writes 1 for each transmission with no 0 between two of them (step
  lists 0x11A88B0, 0x11A8950); 0 comes only from the open and close lists. Now every write of 1 is a transmission and the bit
  clears itself [I]. The runs in this record used the first version.

## 2 Boot checkpoint [O]

A real ROM power-on stores the three paused machines, the eMMC and card overlays and the launcher's state at 6.0 s of AP time; a
later run with the same key (binary, options and the content of the files they name, inputs, the content of the card image and of
an earlier run's storage, keys before 6.0 s, launcher sources, host) continues there, also with `--window-trace`, which then
records what follows. A stored boot that is incomplete, or that a machine refuses, is removed and the boot is real. Design: emulators README
"Boot checkpoint of the ROM power-on"; use: A6700_SESSION_SETUP.md 3.11.

| Pair (real, resumed) | Up to | Identical |
| --- | --- | --- |
| `fast-13`, `fast-14` | 8.5 s, ENTER at 5.0 s, MENU at 6.5 s | icounts dw 27,194,861 / cp 1,468,919,625 / ap 1,767,162,835, 46843 boundaries, AP and CP registers, kernel log, eSRAM, Darwin SRAM, UART logs, ap-unimp.log, key log, 113 files of panel pictures, 512 draw pictures |
| `fk-34`, `fk-35` (0.3 s checkpoint, commit `e454f5e` build) | 0.35 s | the same fields |
| `fk-42`, `fk-43` (0.3 s checkpoint, commit `2eecc17` build) | 0.35 s | the same fields (no pictures or keys yet); `fk-42` first found an incomplete checkpoint, refused it and booted from ROM |
| `cr-1`, `cr-2` (`--sd-card`, commit `1443041` build) | 13.0 s, battery question answered at 8.0 and 9.5 s, PLAY at 11.0 s | icounts dw 41,991,897 / cp 2,141,097,281 / ap 2,383,072,779, 56752 boundaries, and the same fields (375 files of panel pictures); both overlays have equal content (`qemu-img compare`); the panel shows the card's picture 2/2 in playback; the card image and the checkpoint are unchanged |
| `cr-4`, `cr-5` (`--sd-card` and `--storage-from cr-1`, 0.3 s checkpoint) | 0.35 s | the same fields, both overlays |

`cr-3` (`--window-trace-cp`, no `--boot` option) continued from the checkpoint of `cr-1` and recorded from 6.000 s on.

Only the start-up and checkpoint lines of `ap.log`, `cp.log`, `dw.log` and the pictures' `wall_ns` differ. Stored once in 2 to
16 s (host load 8 to 200), 1.2 GB.

Nothing is on the way between the machines at the stop: SPI0, SIO and posted PCIe writes are counted on both ends. PCIe reads
need no count, because the requester's CPU thread waits inside the load for the answer (`spi0_mem_wait`, `a6700-spi0.c`), so a
machine never pauses with its own read under way.

Two gaps of QEMU's own device state came out: the vmstate of a 32-bit CPU with EL3 loses SCR and one bank of the banked cp15
registers (the Adam cores then stop in an endless prefetch abort), and `sdhci` loses Host Control 2 (64-bit ADMA descriptors are
read as 32-bit ones). The checkpoint stores both directly. A `savevm` rung of the AP or the CP has the same gaps [I].

## 3 Host time [O]

Profiles (`sample`, run `fast-15`, per guest phase) and what was changed in `e454f5e`: DMA330 programs walked the flat view for
every opcode and beat; the eMMC was read with one `blk_pread` per 512 bytes; every due virtual deadline and every idle pass woke
the main loop, which then competed for the BQL; `tcg_tb_lookup` for each device access in the middle of a TB; SHA-256 of the
picture receipts in portable C; panel and scene rows computed again although their sources repeat.

| Run | What | 1-min load at the end | Wall | CPU dw / cp / ap |
| --- | --- | --- | --- | --- |
| `sp-final` | reference before this work, 7 s | 3 | 136.4 s | 6.5 / 74.5 / 54.5 s |
| `fast-15` | before `e454f5e`, 7 s | 25 | 412.7 s | 10.3 / 72.1 / 102.4 s |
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
- A second stored point after the battery question (9.7 s). Data [O]: of the 142 runs of 2026-12-22 to 24 that went past 9.7 s,
  14 had the binary, options, storage and keys up to there of a former run, and 4 of a former run without a trace. Gain: 3.7
  guest s for each of these (about 35 s on a quiet host, 99 s in `cr-2`). Cost: 2 to 10 s and 1.2 GB for each of the 128
  different keys. It costs about as much as it gives.
- How often the 6.0 s point can help [O]: 48 of 195 runs had the key of a former run, 28 of a former run without a trace; 74 of
  116 binaries were used for one run only. The boot of a new binary is the cost that remains.
