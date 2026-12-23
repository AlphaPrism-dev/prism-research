# E6700048 - ILCE-6700 AP-CP PCIe link in the power-on run, both directions (plan AM)

**Date:** 2026-12-16 (session) · **Round:** E6700048 · **Type:** link model (default on under the existing `pcie-mem-link`) and the status of the first power-on runs of it. Follows E6700047. Emulators commits `6f17b0d`, `5b9fef9`, `fbaccfb`, `214303c`, `36b114d`, `9b4a3ed` (plan AM hand-offs a and b); prism-research launcher commit `bd4a7dc69`. Latest build `BUILD_ID=9b4a3ed205a2-e1f7ec36`. Acceptance not reached: the chain stops after 8 messages consumed by the AP (section 7). [The "8 messages" count is superseded: see the correction note, E6700049.]

Labels: [O] observed (code, run log, `summary.json`), [I] inferred, [A] assumed or stand-in, [U] unknown, [O-neg] negative observation.

## 1 Goal and expected result [O] [I]

UIPC traffic flows both ways in the default ROM power-on, with no harness and no stand-in on the AP-CP link. Four steps are needed: the AP pcie-if rings reach the CP; the AP doorbell P18.9 reaches CP INTID 290 (`snd_init_done`); the CP DMAC writes its page into AP DRAM and toggles P18.3 to the AP (INTID 92); the AP pulls the message. Expected visible result [I]: the AP prints `First Event From Front`, or a new concrete wait shows up.

## 2 Starting point [O]

- Before plan AM the only AP-CP path in the power-on run was the SPI0 chardev (`spi0-link` / `cp-spi0-link`). It carried the LINE frames (REQ/ACK/PRSNT), SCU and forward PCIe MEM frames. In the acceptance run al-acc (E6700047): 215856 posted MEM writes (the CP firmware download) and one read. No CP-to-AP path existed. All 5 `pciedma issue` lines in ap.log are the loader's DW eDMA, the last at epoch 28895, so the kernel phase used no AP-to-CP path.
- The CP in al-acc reached application level: the PCIDMA init ran (cp.log:119-126), MTG/VPH/camv periods were programmed, the SIO peers ran, CPU0/2/3 idled in WFI and CPU1 ran app code. Its UIPC send threads wait at the `snd_init_done` gate (E9240 1.5). The AP rang P18.9 once (ap.log:196-202) and nothing received it.
- [O] The CP is a PCIe endpoint of the AP root complex (E6700013): EP 1556:1100, BAR2 64-bit (cfg 0x18 reads 0x4 before sizing). The real kernel prints `reg 0x18: [mem 0x00000000-0xfffffffff 64bit]` and `BAR 2: assigned [mem 0x0-0xfffffffff 64bit]` (hw3/dmesg.txt 135, 166-167).
- [O] Doorbell pins: AP P18.9 (ch0) / P18.8 (ch1) to CP INTID 290 / 289 (edge). CP P18.3 / P18.2, toggled by read-and-invert (0xBD2380), to AP GPIO P17.4 (INTID 92) / P17.3 (INTID 91). No image declares the physical wires [U] (E9240 1.3-1.4, E9864 H7).

## 3 Decision: transport and control [O]

- **Transport:** extend the existing AP-CP board link (the `spi0` chardev, HELLO v3 to v4). It already carries SPI0, the board lines, and forward PCIe MEM with stamps, boundary apply and drain counters. The chardev id stays, so the launcher argv does not change. A second chardev was refused: it would duplicate the stamp, drain and quantum machinery (no overengineering).
- **Control:** no new option. The existing `pcie-mem-link` (default on) controls forward MEM, reverse MEM, CP DMAC routing, AP GPL-slot routing and doorbell lines 3..6. `pcie-mem-link=off` restores the previous behaviour. The new paths are active only when no `cp-link` chardev is present, so the harness keeps its own paths and P18.9 is never handled twice. `cp-link-*`, `cp-peer` and `cp-stub` stay inert on this path.

## 4 What landed [O]

| Commit | Hand-off | Content |
| --- | --- | --- |
| `6f17b0d` | a | HELLO v4 (a v3 peer is refused by name). MEM_WR/MEM_RD carry u64 bus addresses; `Spi0MemRec` and the `a6700_spi0_mem_*` API widen to 64 bit. Reverse direction: CP posted stores, and CP loads (MEM_RD answered by the paused AP, up to 4096 bytes per frame). The AP applies CP stores and pulses at its boundary in stamp order. Bus 0x8_xxxxxxxx = AP PA 0x4_xxxxxxxx [I]; other high words, AP-owned ring words and addresses outside AP DRAM fail closed by name. MEM_LINE (0x54) carries doorbell pulses 3..6 in the stamped stream, one 0-1-0 pulse per level change, never coalesced with stores. Reverse counters `rev_wr_tx`, `rev_wr_rx`, `rev_applied`, `rev_pending`, `rev_rd` in the boundary JSON; line frames count in `wr_tx`/`wr_rx`. `SPI0_MAX_PAYLOAD` 5 KiB; an oversize frame is a named link stop. P18 latch read-back on both sides under `pcie-mem-link`. |
| `5b9fef9` | a | The known differences of the reverse link are logged once per link at the HELLO exchange. |
| `bd4a7dc69` | a (launcher) | `pcie_drained` waits for the reverse pair too. `drain_rev` in `staggered_tail` applies the CP posted writes and pulses at the AP boundary. `mem_crossed` compares forward and reverse counters of both ends, so the quantum drops to the floor after a reverse crossing. The named PCIe MEM stops are read by their reason (`pcie-mem-reverse` and the rest). |
| `fbaccfb` | a | The reverse store check uses the ring ownership rule (E9240 5.4), not the cp-peer slot allow-list. |
| `36b114d` | a | Reverse CP stores and loads test AP RAM at any PA. The plan-Q helper refused PAs >= 4 GiB, and AP DRAM is 0x4_xxxxxxxx. The refused address is named; the overlay skips pulse records. |
| `214303c` | b | CP DMAC (no `cp-link`, `pcie-mem-link` on): bank A destination 0x8_xxxxxxxx = posted reverse stores (8/4/2/1 bytes each); bank B source = reverse loads (up to 4096 bytes per frame) into CP DRAM; the loopback shadow is not used on this path; other high words refuse the list by name. AP pciedma GPL slot, default branch only: destination on the MEM route (0xB_, or 0x8_ with `pcie-mem-cp-map`) = forward stores; source on the MEM route = forward loads (the forward read limit is unchanged). AP DRAM copies and the DW eDMA path are unchanged. |
| `9b4a3ed` | b | pciedma peer side by bank (A dst, B src). A bus address below 4 GiB is CP local via BAR2 at bus 0 [I], matching the real dmesg line in section 2. The kernel's bank-B pulls carry plain CP addresses, e.g. src 0x01E1FFC0. |

Hand-off (c), BAR2 sizing and MSI config (plan AM piece 5), is not done.

## 5 Known differences [A] [I] [U]

- [A] CP reverse stores and pulses are applied at the AP's next boundary (start of AP epoch k+1), in stamp order. CP loads of AP DRAM are answered by the paused AP. Both are bounded by one quantum. Logged at link start (`5b9fef9`).
- [A] The doorbell wire and the 0-1-0 pulse stage are assumed (E9864 H7). CP INTID 289/290 are driven directly as GIC inputs. The CP ready input P17.2 is not wired [U]; the INTID 290 edge alone sets `snd_init_done` (E9240 1.5).
- [I] Reverse address rule: bus 0x8_xxxxxxxx = AP PA 0x4_xxxxxxxx (E9240 2.1).
- [O] The CP DMAC bank A destination in am-b is bus `0x803f83ca0` (the 0x8_ form of the AP page). The AP's bank-B pulls carry plain CP addresses (src `0x01E1FFC0` in am-b3). How the CP's outbound window maps to AP DRAM beyond the ring pages is [U].

## 6 Runs [O]

All runs are default power-on with a 5 s budget. Receipts are `artifacts/a6700-runs/<name>/` (`summary.json`, `ap.log`, `cp.log`).

| Run | Build | Result |
| --- | --- | --- |
| am-a | `fbaccfb0b859-8ad621a6` | Budget; wall 110.0 s. Link v4 up; about 27 AP doorbell pulses forward. The CP sent 62 reverse records (pulses) and the AP applied 62 (`timebase.pcie_mem`: CP `rev_wr_tx` 62, AP `rev_wr_rx` 62, `rev_applied` 62). No reverse MEM yet. |
| am-b | `214303c81061-d9487ab7` | Stop `pcie-mem-reverse` at epoch 29167, "store outside AP DRAM". Cause: the plan-Q RAM helper rejected PAs >= 4 GiB (fixed in `36b114d`). First CP DMAC copy: local 0x01c72040 to peer bus 0x803f83ca0, len 0x20, tail 0x803f82004, flag 0x803f83ce8 [O cp.log]. The QMP cleanup after the stop reported broken pipes; the stop reason is the named one. |
| am-b2 | `36b114d72d01-550568bb` | Budget; wall 101.8 s. 245 reverse records applied (`rev_wr_rx` 245, `rev_applied` 245). The AP klog has 61 `(pcieif_dma_cb:65)PCIeDMAC transfer fail` lines: AP pciedma bank-B pulls with src 0x1e1ffc0 were refused as "segment outside guest DRAM" (fixed in `9b4a3ed`). |
| am-b3 | `9b4a3ed205a2-e1f7ec36` | Budget; wall 105.5 s; no errors. `pcie_mem`: forward wr 215951, forward rd 324; reverse wr 245, all applied; reverse rd 0. No DMA failure. The CP DMAC wrote 183 copy entries in 61 messages (descriptor into the AP ring high-window slots 0x803f82020 and onward, tail 0x803f82004, flag 0x803f83ce8) [O cp.log]. The AP pciedma issued 16 slots in epoch 29179: 8 bank-B pulls (list kind 9 entries, e.g. src 0x1e1ffc0 dst 0x408bffec0 len 0x14) and 8 bank-A acks [O ap.log], toggling P18.9 after each pair [I: 8 pull/ack pairs]. [Superseded by E6700049: the log holds 16 issues in total, 11 of them in epoch 29179 (6 bank B, 5 bank A).] Then nothing more. AP klog 156 lines, ending at `[1.592635] Restarting tasks ... done.`. No `First Event From Front` [O-neg]. |

Wall time against the plan bound (no more than about 2x al-acc, 70.7 s): am-a 110.0 s, am-b2 101.8 s, am-b3 105.5 s, about 1.5x. The bound is met.

## 7 Result against the acceptance [O] [I]

- Met: link v4 is up in the default run; the CP's reverse records are applied at the AP boundary; the CP DMAC writes its ring descriptors into the AP page; the AP pulls, acks and toggles P18.9 for the pulls in the log (the count of 8 is superseded, E6700049).
- Not met: `First Event From Front`. The AP pcie-if consumer stops, while the CP has filled 61 (the count of 8 is superseded, E6700049).
- Open [U]: why the AP pcie-if consumer stops while the CP keeps filling the ring. This is the next question. This record reaches no verdict on it and starts no run.

## 8 Device completeness

Taken from the model file the record touches, [A34-ap-cp-link.md](../a6700-cp/models/A34-ap-cp-link.md). Its Function coverage table is empty, so the items are listed here.

- Modelled: forward and reverse MEM frames; LINE 3..6 pulse stream; reverse counters; quantum rule; CP DMAC bank A/B routing; AP GPL-slot routing; the BAR2 low-range routing of `9b4a3ed` [I].
- Open [U]: hand-off (c), BAR2 sizing and MSI config; the MSI-X table (cap 0xB0); the CP outbound translation beyond the ring pages; the physical doorbell wires (E9864 H7); the P17.2 ready input; the AP pcie-if consumer stop after 8 messages.
- Refused: a CP-side EP register model (the CP does not wait for link training or BAR, E9240 1.1); a P17.2 wire.

## 9 Refused

- No new option and no second chardev. No change to the `cp-link-*`, `cp-peer` or `cp-stub` options; they stay inert on this path. Retiring the harness is a later owner decision.
- No remap of high bus words other than 0x8_ to 0x4_.

## 10 Deviations from the plan [O]

- Hand-off (c), BAR2 and MSI config, is not done.
- Hand-off (b) was run (am-b3), but its acceptance criterion (`First Event From Front`) is not met (section 7).
- The model files of the pciedma, CP DMAC and EP blocks (A25, C6, C7, C10, L1) are not updated here; this change touched A34 only, as briefed. They need a follow-up.
- The INVENTORY row for A34 keeps its Status `model` and Audit `not audited`; the partial power-on state is recorded in the model file only.
- The plan and scope files named in the brief were no longer in the session scratchpad. Their text was recovered from the last full reads in the session transcript (plan: Revision 2 read; scope: the write that created it). The plan's content is reproduced in the decisions above.

## Correction note (2026-12-23, E6700049)

- **Superseded: the "8 messages" count.** The count of 8 in the header, in section 6 (am-b3 row), in section 7 and in the "met" line is not a message count. The owner's statement (2026-12-23) is that it is an artifact of the log limit: the logger prints only the first 8. This correction takes that cause as stated. The code path that prints only the first 8 was not located in the sources read for E6700049; the am-b3 cp.log VPH frame counters that print the first 8 are a different path.
- **What `am-b3/ap.log` shows [O]:** 16 `a6700-pciedma: issue bank A/B <- q=0 (count N)` lines whose counts run 1 to 16 across epochs. Counts 1 to 5 are bank A at epochs 28329 to 28895 (the loader's DW eDMA, section 2). Epoch 29179 holds 11 issues: bank B at counts 6, 8, 10, 12, 14 and 16 (6 pulls), and bank A at counts 7, 9, 11, 13 and 15 (5 acks). So "16 slots in epoch 29179" and "8 bank-B pulls and 8 bank-A acks" are wrong for that log. The first copy in that epoch is `q=0 len=20 src=1e1ffc0 dst=408bffec0` [O].
- **Unchanged [O]:** `am-b3/ap.log` has no `First Event From Front` line (0 matches). The consumer stop stays open [U] (section 7).
- Not changed: the run receipts, the builds, the wall times and the section 2 to 5 facts. Records are corrected in place, not rewritten.

## Records

- E6700047 (acceptance run al-acc: the first full default power-on without a fail-closed stop).
- E6700037 (quantum rule, offset rule), E6700028 (boundary micro-quanta), E6700030 (staggering, PRSNT), E6700013 (EP config, BAR2).
- E9240 (UIPC ring protocol, doorbells, `snd_init_done`), E9864 (edge rule, H7), E9422 and E9424 (bank-B pulls), E9869 (loopback shadow artefact), E9254 (two memories, no shared buffer).
- Model file: [A34-ap-cp-link.md](../a6700-cp/models/A34-ap-cp-link.md).
