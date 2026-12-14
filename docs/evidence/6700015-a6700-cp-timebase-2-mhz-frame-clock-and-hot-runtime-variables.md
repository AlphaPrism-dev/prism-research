# E6700015 - CP runtime dynamics on the ILCE-6700 as read on 2026-12-13: CNTPCT at 2,000,000 Hz (two independent checks), the 59.94 Hz frame words (16.683 ms period), the 29.97 Hz camV class, the 1 MHz and 15,344/s classes, and the hot runtime variables that a model must reproduce

**Date:** 2026-12-13 · **Round:** E6700015 · **Type:** live CP RAM snapshot analysis (offline); no write to the camera, no new run.

Labels: [O] observed in a raw snapshot or firmware file (path given), [I] inferred, [A] chosen or assumed, [U] unknown.

Source notes: `artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/CP_FINDINGS.md` (sections 4, 6, 10), `cp_live_dynamics.md` and `.json` (sections 3, 4, 5), `CP_DOC_CONTRADICTIONS.md` (C1, C3, D2, C4 timebase and frame-clock wording).

## 1 Inputs

| Input | Path (relative to prism-research) | Identity |
|---|---|---|
| Snapshot s1 (menu) | `artifacts/dumps/a6700-hwinv-20261213/st_s1_menu/` (`cp_01090000.bin` sha256 c28a0eb60ebb41d24a9304592a8304f9dc4a82caaea73fd5d09234d7cec0a181; `cp_011d0000.bin` sha256 59428bba577236a4fed0e8a601e883adb84588769c36509b9c93147e336f78a8) | `uptime_*.txt` next to it |
| Snapshot s2 (play) | `artifacts/dumps/a6700-hwinv-20261213/st_s2_play/` (`cp_01090000.bin` sha256 2c9506d5ad6d84061d66d04a8a9577f078451c317808d349230343733b2fe0b2; `cp_011d0000.bin` sha256 6c3790688244e774037d40a66311e5c5c9a02b2718a5e06fcb58c6e6482d1261) | |
| Snapshot s9 (hung) | `artifacts/dumps/a6700-hwinv-20261213/hung/st_s9_hung/` (`cp_01090000.bin` sha256 e3ecd56613521329200d4e668d6a7a50fd792bb45c79742d811f5959011fa7fa; `cp_011d0000.bin` sha256 446430bbb9694731f2d873b94b052de6d222b6d8be812c89b5528000c13bef95) | |
| Snapshot s1..s3 (CP) | `artifacts/dumps/a6700-hwinv-20261213/cpsnap_s{1,2,3}_{01090000,011d0000}.bin` | sha256 in `DATA_INDEX.md` section 7 |
| CP RAM by CP VA | `artifacts/dumps/a6700-ram-20261213/cp_ram_va0_1GiB.bin` | sha256 4ac3e3d37b66b2a993a46c2fc903ad479b099421c7446c9dac5de1e57e888a37 |
| AP OS tick base | `artifacts/dumps/a6700-hwinv-20261213/st_*/uptime_*.txt` (AP uptime and CP timebase columns) | text |

## 2 Counter and timebase

[O] The CP reads the ARM generic timer physical count CNTPCT (`mrrc p15,0,..,c14`).

[O] Frequency 2,000,000 Hz. Two independent checks:
- The OS tick base at 0x016C08C8 advanced 102,305,999 ticks between s1 and s2 (51.17 s of AP uptime, rate 1.99934 MHz) and 243,478,000 ticks between s2 and s9 (121.69 s, rate 2.00081 MHz).
- [O] `cntfrq` = 2 MHz on every vCPU in the emulator (`sony-a6700-cp.c:7978`), consistent with the firmware read.

[O] Correction: an earlier "2.07 MHz" reading came from an event stamp older than now (0x010BC9B8), so its apparent rate is an artifact of its age (`CP_DOC_CONTRADICTIONS` C1 and the CP_FINDINGS note on timebase). The timebase is 2 MHz.

## 3 Frame clock and camV

[O] The 60 Hz frame word at 0x010B1578 advanced by 3067 counts between s1 and s2 (59.93 per second) and by 7294 between s2 and s9 (59.93 per second).

[O] Live frame period = 33,366.67 CNTPCT ticks at 2 MHz = 16.683 ms. That equals 900,900 clocks at 54 MHz (59.94 Hz) [I, the rate of the register clock is not measured directly].

[O] The camV class is 29.97 Hz: 27 MHz / 900,900 clocks, which is the decision recorded in E9794 for the camera generator clock. The 60 Hz frame word and the 29.97 Hz camV class are separate cadences; the 27 MHz figure belongs to camV, not to the 60 Hz frame.

[O] Correction (`CP_DOC_CONTRADICTIONS` C3): the INVENTORY row C21 states that the 60 Hz frame period register runs at 27 MHz. A 27 MHz clock would give 450,450 clocks per 59.94 Hz frame; the measured period is consistent with 900,900 clocks at 54 MHz for the 60 Hz frame. [I] The 27 MHz value in that row is not supported for the 60 Hz frame; it is consistent only with the 29.97 Hz camV class.

## 4 Frequency classes in the 1 GiB snapshot set

[O] `cp_live_dynamics.md` section 4: 59.94 Hz (frame), 29.97 Hz (camV, 27 MHz / 900,900), 15,344 per second (256 times frame), 1 MHz (CNTPCT >> 1), and 2 MHz (raw CNTPCT). About 90% of changed words are bulk buffers in 43 runs (per-frame image or statistics buffers [I]).

## 5 Hot runtime variables

[O] Most useful for future modelling (`cp_live_dynamics.md` section 5):
- 59.94 Hz frame words at 0x010AF9C8, 0x010B1578, 0x010B25F8, 0x010DF0A8 (DFS VFC counters). 0x011DE010 (0x0007A4FC) and its stamp 0x011DE014 belong to the same group.
- Message FIFO header at 0x010AF9C0 (head, tail, count; values 0x00140D0D, 0x00140606, 0x00140303 in s1..s3; full at count 0x14). The FIFO is 20 slots of 0x90 bytes at 0x010AF9B8.
- 1 MHz VDF stamp at 0x010B1B90 (RTTI `N3VDF20DevCmdForceYcMemFree`, pairing heuristic).
- Adam sequencer and OSPI words at 0x010A9710 and 0x011DEA84.
- Link ring pointer 0x011DFA10 (moves continuously on hardware).
- ADF audio counter 0x011FCDEC (6.14 k per second).
- Per-frame image buffers (158,517 words in 43 runs).

[O] Likely emulator mismatches (state the emulator has no producer for): the Adam sequencer and OSPI words, the link ring pointer, the ADF audio counter, and the per-frame image buffers (section 10 of CP_FINDINGS).

## 6 Interpretation limits

[I] The timebase and the 60 Hz frame cadence are measured on a running camera. They are not a model of the producers. The producer of the FIFO stamps and the DFS VFC counters is not identified (E6700018 records that these froze while the clock kept running).

[U] The MTG register clock (0xF5410A30 period register, bits 21:0 = clocks - 1) is not measured directly; the 54 MHz value is an inference from the period.

## 7 Open items

- [U] Direct measurement of the 54 MHz versus 27 MHz clock source for the 60 Hz frame.
- [U] Whether 0x010AF9C8 advances with the producer or with the clock alone (E6700018).
