# E6700018 - Incident on the ILCE-6700 during live CP snapshots on 2026-12-13: an OSAL uipc OOM (qid 0x806800F5) and frozen CP stamps and producer counters followed a CP-over-PCIe snapshot series taken while the user was in the menu and in playback; the UI stopped, the AP shell kept answering until 8528 s; the cause is unresolved and an open hypothesis (iATU OB0 retargeting) is recorded, not proven

**Date:** 2026-12-13 · **Round:** E6700018 · **Type:** incident record (factual timeline and observations from captures; the captures were made in earlier sessions of the same day). No write, no new live contact, no run in this record.

Labels: [O] observed in a capture or log (path given), [I] inferred, [U] unresolved, [O-neg] searched and absent, [A] assumption.

Source notes: `artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/AP_FINDINGS.md` (sections 0 item 8, 5, 9, 12, 13 item 4 and 10), `CP_FINDINGS.md` (sections 9, 11), `DATA_INDEX.md` (section 2 caveats 1 and 4, section 4.1).

## 1 Captures and their relation to the incident

| Snapshot | AP uptime (s) | Directory (relative to prism-research) |
|---|---|---|
| base_S (idle baseline) | 8232.48 to 8239.61 | `artifacts/dumps/a6700-hwinv-20261213/st_base_S/` |
| s1_menu (menu open) | 8348.62 to 8355.74 | `artifacts/dumps/a6700-hwinv-20261213/st_s1_menu/` |
| s2_play (playback) | 8399.79 to 8406.90 | `artifacts/dumps/a6700-hwinv-20261213/st_s2_play/` |
| s9_hung | 8521.48 to 8528.63 | `artifacts/dumps/a6700-hwinv-20261213/hung/st_s9_hung/` |

[O] The AP kernel log of the hang boot: `artifacts/dumps/a6700-hwinv-20261213/dmesg_hung.txt` (427 lines, ends at 8359.54 s). The OOM line is the first line of `artifacts/dumps/a6700-hwinv-20261213/uipc_stat_kernel.txt`.

Hashes (from `DATA_INDEX.md` section 7): `st_s9_hung/cp_01090000.bin` sha256 e3ecd56613521329200d4e668d6a7a50fd792bb45c79742d811f5959011fa7fa, `st_s9_hung/cp_011d0000.bin` sha256 446430bbb9694731f2d873b94b052de6d222b6d8be812c89b5528000c13bef95, `st_s2_play/cp_01090000.bin` sha256 2c9506d5ad6d84061d66d04a8a9577f078451c317808d349230343733b2fe0b2, `st_s1_menu/cp_01090000.bin` sha256 c28a0eb60ebb41d24a9304592a8304f9dc4a82caaea73fd5d09234d7cec0a181.

## 2 Timeline (AP uptime unless marked)

| AP uptime (s) | Event | Source |
|---|---|---|
| about 21:49 to 21:50 UTC (wall clock) | CP snapshot probes (`hw3`, `cpsnap s1..s3`) | `hwinv/` session log |
| 3476.68 | pcieif ALLOC TMO retry | `dmesg_hung.txt` |
| 7330.44 to 7330.54 | eight `pcie_get_link: could not find such a device` lines, channels 1 to 4 (disabled controllers) | `dmesg_hung.txt` |
| 7948.25 to 7954.44 | eight `Unhandled fault: synchronous external abort (0x92000010)` at user VAs 0x7F..; process not identified | `dmesg_hung.txt` |
| 8232 to 8239 | base_S snapshot (idle baseline) | `st_base_S/uptime_*` |
| 8348.62 to 8355.74 | s1_menu snapshot while the user is in the menu; the CP snapshot runs through atuwin | `st_s1_menu/uptime_*`; session 21:55:41 UTC |
| about 8359 | OOM: `uipc_stat_kernel.txt` created; first line `oom triggered by qid:0x806800f5` | `dmesg_hung.txt` line 427 |
| about 8376 | CP task timestamps froze (user report, not in any file) | user report [U] |
| 8399.79 to 8406.90 | s2_play snapshot; the AP shell still answered | `st_s2_play/uptime_*` |
| 8521.48 to 8528.63 | s9_hung snapshot; the AP shell still answered | `hung/st_s9_hung/uptime_*` |
| after 8528 | battery pulled (user report; no file records it) | user report |

[I] The AP-to-wall alignment comes from the `uptime_start` files and is not exact; the alignment of the 21:49 probe window with AP uptime is inferred.

## 3 Observed symptoms

[O] AP side: OSAL uipc statistics at the OOM (`uipc_stat_kernel.txt`): msgqs 786, sems 169, msgs 42, cbs 397, misc 377; queue class F5 is listed with size 4096 and no buffer address. [I] F5 is the exhausted pool. [U] The meaning of qid 0x806800F5 is not decoded.

[O] The AP shell (Wi-Fi diagnostic daemon) answered at 8399 s and at 8521 to 8528 s. Correction to an earlier brief: the AP did not stop at the OOM line; the UI and the CP timestamps stopped.

[O] Reported from the user and not verified in the files: the UI and the power switch stopped responding.

[O] CP side, comparing s2 and s9 (121.7 s apart; `CP_FINDINGS.md` section 9):
- Frozen (identical in s2 and s9): the FIFO header 0x010AF9C0 (`00141111`); the FIFO sequence word 0x010AF9C8 (`0007A4D8`); the FIFO stamp 0x010AF9D4 (`E44BC5A7`); the 1 MHz VDF stamp 0x010B1B90 (`F238C26C`); the 60 Hz word 0x010DF0A8 (`0007A4FD`); 0x011DE010 (`0007A4FC`); the stamp 0x011DE014 (`E45E19D7`); and the 0x010E0284 counter (`00000000`).
- Still advancing: the OS tick base 0x016C08C8 (2.0008 MHz); the event stamp 0x010BC9B8 (`E714D910` in s2 to `F56A9630` in s9); the ADF 60 Hz frame words 0x010B1578 (`0007AA5F` to `0007C6DD`, +7294 counts in 121.7 s, 59.93 per second) and 0x010B25F8 (`0007AA60` to `0007C6DF`).
- s1 to s2 advanced normally (0x010AF9D4 changed from `E0F46CE7` to `E44BC5A7`).

[O] Interpretation boundary: the onset is bracketed only between s2 (8399.8 s) and s9 (8521.5 s). The freeze is [O] between those two points; the user-reported 8376 s time is [U].

## 4 Hypotheses (none proven)

[I] The CP clock and its frame counters kept running, while the producer chain that stamps and queues the FIFO messages, and the DFS VFC counters, stopped updating (`CP_FINDINGS` section 9 interpretation).

[A, open hypothesis from the brief, not proven by the files] Retargeting OB0 for CP-window reads (atuwin) while other PCIe traffic is in flight collides with it. The OOM happened after the atuwin snapshot ended (8355.74 s) and before the next snapshot (8399.79 s). [U] Whether the atuwin retarget reached the endpoint during the window of the freeze; the `atu.txt` snapshots show the identity target only because atuwin restores it after each block (E6700013 section 3).

[U] The 7948 s external aborts happened about 400 s earlier and are not explained by atuwin.

[U] Whether the AP's `pmr` and `atuwin` reads contributed (`CP_FINDINGS` section 11).

[O-neg] No CP-side hook that takes a (dst, src, n) argument and is called with RW pointers was found (E6700016 section 6), so no CP-side write path is established for the freeze.

## 5 Reads made in the same sessions (factual record, not a governance judgement)

[O] Sessions before and during the incident made the following reads, recorded in the session logs:
- A 4 GiB AP RAM image by `busybox dd if=/dev/mem bs=1048576` (128 MiB per call, 20:54 to 21:13 UTC), some chunks timed out (rc 124). Image sha256 dc8e6375 (`artifacts/dumps/a6700-ram-20261213/ram_0x400000000_4GiB.bin`).
- OSD buffers by `dd if=/dev/mem bs=4096 count=320` (1.25 MiB per call, `artifacts/dumps/a6700-wifi-shell-20261213-normal/osd/`).
- About 3.4 GiB of PCIe space read through atuwin, with OB0 retargeted for each 64 KiB block (`a6700-cp-access-20261213/scan_*.txt`, 21:15 to 21:25 UTC; 1 MiB and 64 MiB iATU reads of CP DRAM 21:20 to 21:34).
- `nflasha23` (strictly excluded under `E0222`) and `pnflasha` reads by `dd`, 20:49 to 20:50 UTC (read-only).
- The exact read pattern in the 21:49 to 21:58 UTC window is not fully recorded [U].

[O] `atuwin` writes the iATU outbound region 0 target registers (lower/upper target) for each 64 KiB block and restores them afterwards (`AP_FINDINGS` 12.4).

## 6 Effect on the map

[O] The emulator does not model the freeze. The claims for the CP producer chain and for the endpoint in `docs/map/sources/qemu-a6700.toml` remain as they were; C6700018 records the incident as an observation with its open status.

## 7 Open questions

- [U] Cause of the freeze and whether atuwin's OB0 retargeting or the AP `pmr` reads contributed.
- [U] The meaning of qid 0x806800F5 and of the class F5 exhaustion.
- [U] The source of the user-reported 8376 s freeze time.
