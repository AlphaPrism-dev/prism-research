# E6700049 - ILCE-6700 Adam boot 2, Adam app devices and the PCIe link gaps G1-G12 (plans AO and AP)

**Date:** 2026-12-16 to 2026-12-17 (session) · **Round:** E6700049 · **Type:** Adam device models (boot 2, app devices up to the NPU, JNP, AIF and key block) and link model fixes. Follows E6700048. Emulators commits `ceadadf`, `85bf9fa`, `52dd2bd` (plan AO), the fixes `3fd066c`, `bea5c5c`, `63340fa`, `41ae51e`, `3d3ad8d` (plan AO and AM follow-ups) and `611740f` (plan AP). Build of the last runs: `BUILD_ID=611740f3f096-b74a8748` (ap-acc, ap-diag). Acceptance not reached: no run prints `First Event From Front`, and B004 = 3 is not written (section 6).

Labels: [O] observed (commit message, code, run log, `summary.json`), [I] inferred, [A] assumed or stand-in, [U] unknown, [O-neg] negative observation.

## 1 Goal and expected result [O] [I]

Plan AO (`artifacts/a6700-work/recovered/plan-AO-adam-boot2-app-link.md`) bundles three analyses so that one run covers the whole path:

- Adam boot 2: the CP's 0x93 read request is accepted, and the NB archive writes land in `adam.ddr`.
- The Adam app devices on the path from the entry to B004 = 3: the generic timer, register 0x01019000, the GPIO ports, the PL330 and PL022 blocks.
- The PCIe link gaps G1-G12 of the link audit (plan AO part 3).

Plan AP (`artifacts/a6700-work/recovered/plan-AP-adam-timers-npu.md`) follows the next stop, `ao-acc4`: the user main's Initialize loops reach the NPU, JNP and AIF drivers. Plan AP adds the SP804 timers with per-timer interrupts and the NPU, JNP, AIF and key-block pages.

Expected visible result [I]: B004 = 3 is written, the link carries the app's messages, and the AP prints `First Event From Front`.

## 2 Starting point [O]

- Plan AO's acceptance list names "no stop at the 0x93 write" as the first thing to fix (plan AO, Acceptance) [O plan text].
- Plan AP starts from run `ao-acc4` (default): a stop at Adam `UNMAPPED read 0x0300d014 pc=0x0fe4344c` (plan AP, Facts) [O plan text; the same line is in `ao-acc4/cp.log`].
- Plan AP's diagnostic run `ao-look` (mmio-stop=off) lists 32 Adam unmapped accesses in 5 s, all in 0x03000000, 0x0300C000 and 0x0300D000. Adam then ends in the T-Kernel idle loop at 0x0FE652E0, because user main sleeps on a flag that the SP804 timer never sets (plan AP, header) [O plan text; `ao-look` is not in the run directories read for this record].

## 3 Decisions [O plan text]

Plan AO part 1 (Adam window):
- Opcode 0x12 keeps today's semantics.
- Opcode 0x93 with the ext byte 0x6C is a read request: a 4-byte write whose value is a multiple of 4 between 4 and 0x2000, inside the readable set, is accepted, logged once and not stored. Anything else refuses, named.
- NB archive region only (0x17800000 + 0x2800000, `cp_adam_region` r == 4): window writes with opcode 0x12 land in `adam.ddr`; `cp_adam_log_regions` hashes `adam.ddr` for r == 4.

Plan AO part 2 (Adam app devices, census section 5):
- Generic timer at 12 MHz (CNTFRQ set the way QEMU sets it for that CPU type) [I from TVAL 12000 = 1 ms tick].
- Register page 0x01019000 as storage.
- GPIO ports 0x01005100..0x01005600 (six ports, stride 0x100) inside the 0x01005000 page; set and clear latches; the port at 0x01005400 has an interrupt block that no source drives.
- PL330 x2 at 0x01007000 (INTIDs 91/92/93) and 0x03004000 (INTIDs 142/143/144).
- PL022 SSP x2 at 0x01009000 and 0x0100A000 (INTIDs 65..76) [I identity], no slave attached.
- UART check only.
- Left fail-closed in plan AO: the 4th SP804, VIPLite NPU, JNP and AIF, the DDR/PHY power library. Plan AP replaces this part (below).

Plan AO part 3 (link), by gap:
- G4, G11, G12: one bus-to-CP helper. seg 8 below 0x80000000 maps to the offset; seg 5 below 0x7E000000 maps to 0x80000000 + offset; seg 0xB maps to low32; seg 4 and seg 0 map to low32 (convention [I], logged); anything else refuses.
- G5: CP DMAC local operands accept any CP RAM range; a pull abort becomes a named stop.
- G1, G3, G8: one GPL walker for LL and non-LL (LL decided by `ctrl1 & 0x200`; command 0x008 is a single block; a kind-6 terminator is required before any byte moves).
- G2: forward DMA reads up to 4096 bytes per frame.
- G9: EP header and command RW bits; BAR2 64-bit sizing; MSI control stored, no vector.
- G6 (back-pressure) was deferred in plan AO; commit `52dd2bd` implements queue back-pressure (see section 4). G7 (pulse spacing) is a candidate only; its discriminator is listed in the plan acceptance and is not counted here.

Plan AP (Adam app devices from entry to B004 = 3):
- SP804 x4 at 0x01000000 + m * 0x1000 with per-timer interrupts: timer t of module m goes to INTID 51 + 2m + t [O census table 0xFE7AD04; module 1 timer 0 = the loader tick, INTID 53]. Clock 48 MHz [A].
- NPU page 0x03000000 as storage with 0x004 reading 0xFFFFFFFF [I idle], 0x000 reading written | 0x30000, 0x010 read-to-clear with no source, 0x388 reading 0; INTID 94 not raised [U command path].
- JNP page 0x0300C000 and AIF page 0x0300D000 as storage with busy bits read 0; no interrupts.
- Key block 0x01018000 (reset 0; +0x18 bit 3 = 0 takes the no-write path).
- DDRC 0x03207680 bit 31 reads 0 (the app's write-then-poll pairs). The loader's 0x7780 rule is unchanged.
- No new option: everything sits under `adam`.

## 4 What landed [O commit messages]

| Commit | Plan | Content |
| --- | --- | --- |
| `ceadadf` | AO | Adam window read request (0x93 / 0x6C, not stored); NB archive writes into `adam.ddr`; Adam app devices: has_el3, cntfrq 12 MHz, GPIO set/clear, PL330 x2, PL022 x2, 0x01019000. |
| `85bf9fa` | AO | Bus-form helper (seg 8 < 2 GiB, seg 5, seg 0xB, GPL seg 0/4); one GPL walker for LL and non-LL (0x008, 166 entries, q = 7); 4096-byte forward DMA reads; CP DMAC operands in any CP RAM and a named stop on a pull abort; EP header, BAR2 and MSI control; PL022 select. |
| `52dd2bd` | AO | GPL slots run through the timed DW chunk engine (4096 bytes per tick, queue back-pressure, done bit and INTID 198 after the last chunk); CP DMAC bank A finishes from a timer tick when the posted-store queue is short (G6). |
| `3fd066c` | AO fix | pciedma routes by bank when the link is up (A destination and B source always the CP); peer high word 4 is the AP view of CP DRAM (E9240 2.1) [I]. |
| `bea5c5c` | AO fix | CP DMAC peer high word 4 (AP PA in AP request descriptors, bank-B pulls) is the same AP DRAM word as the 0x8_ form [I]. |
| `63340fa` | AO fix | pciedma link segments are bounded by the posted-store queue, not the pcie-if ring payload bound (the Icdt issues 0x1D2300 bytes). |
| `41ae51e` | AO fix | spi0 posted records keep enqueue order: the stamp is clamped to the previous one (parallel-time vCPU clocks against the timer clock), at most one round [A]. |
| `3d3ad8d` | AO fix | Adam GIC first-cpu-index = Adam CPU0's cpu_index, so its banked CPU interface is interface 0/1, not 4/5 (the loader's tick never woke the boot-2 wfi). |
| `611740f` | AP | Adam SP804 x4 with per-timer interrupts (patch 0023 `a6700-patch-sp804_timer_irq`, `timer-irq` outputs), VIPLite NPU, JNP, AIF and key-block storage, DDRC 0x7680 bit 31. |

The commit `611740f` message records the run that led to it: `ao-look` (user main blocked in the NPU software reset's 1-unit delay, SP804 module 0 timer 1, INTID 52, event flag with an infinite timeout), so B004 = 3 was never written.

Plan AO's census missed the NPU, JNP and AIF drivers, which user main reaches through virtual dispatch (`obj->vtbl[2]`) [O `611740f` message]. Plan AO part 2 item 7 kept them fail-closed; plan AP supersedes that for these blocks.

## 5 Runs [O]

All runs are default power-on with a 5 s budget. Receipts are `artifacts/a6700-runs/<name>/` (`summary.json`, `ap.log`, `cp.log`, `ap-klog.txt`).

| Run | Build | Wall | Stop | Adam and link facts |
| --- | --- | --- | --- | --- |
| ao-acc3 | `41ae51e76a5b-0eed1dac` | 78.213 s | budget | `cp.log`: `adam: boot 2 request entry=0x0fe10000`; one read request logged (`adam=0x0101b000 len=8`, not stored); 0 `adam: UNMAPPED` lines. Kernel log 160 lines, last `[1.582733] Restarting tasks ... done.` `pcie_mem`: forward wr_tx 354186, reverse wr_rx 1117 and applied 1117. 0 `transfer fail` lines in `ap-klog.txt`. |
| ao-acc4 | `3d3ad8dcd85d-a12194b2` | 59.41 s | machine: `cp: QMP socket closed by the machine` | `cp.log`: `adam: UNMAPPED read addr=0x0300d014 size=4 val=0x0 pc=0x0fe4344c` (0x0300D014 lies in the AIF page 0x0300D000 [I]). `adam: boot 2` present. |
| ap-acc | `611740f3f096-b74a8748` | 256.718 s | budget | `cp.log`: 0 `adam: UNMAPPED`; `adam: boot 2` present. Kernel log 160 lines, last `Restarting tasks ... done.` `pcie_mem`: forward wr_tx 354182, reverse wr_rx 1113 and applied 1113. 0 `transfer fail` lines. CP ADC: unit 0 scans started 2 completed 457 [O]. |
| ap-diag | `611740f3f096-b74a8748` | 378.813 s | budget | Same stop and log counts as ap-acc; with `window-trace/` (not analysed in this record). |

Wall time against the plan bound (plan AO: no more than al-acc, about 14 s per guest second, plus 30%, so about 18 s): ao-acc3 is 78.2 s for 5 s, about 15.6 s per second, inside the bound [O]. ap-acc (256.7 s) and ap-diag (378.8 s) are outside it [O]. The STEERING file records the same baseline figures (ao-acc3 78 s; ap-acc 257 s) [O].

Earlier diagnostics (the plan AP header) were `ao-acc4` and `ao-look`; `ao-look` is not in the run directories read for this record.

## 6 Result against the acceptance [O] [I]

Plan AO acceptance, Adam:
- Met: no stop at the 0x93 write (ao-acc3: the read request is logged, not stored).
- Met: `adam: boot 2` with the app region written: the boot 2 request is logged in ao-acc3, ap-acc and ap-diag. The app region write itself is not logged separately in the sources read [U].
- Not met: B004 = 3. The function that writes it (0xFE1DF90) never ran in `ar0-diag` [O, `ar0-diag.md`, never-ran list]. The run that answers this is the one of E6700050 (`ar0-diag`), not one of the runs above.
- Not checked: the plan's "CPU0 runs at 0x0FE10000" in the runs above; the CP's G17 poll result.
- [U] `ap-acc` and `ap-diag` show no Adam UNMAPPED line; whether the Adam CPU0 reaches the tick or the idle loop in those runs is not recorded in the sources read.

Plan AO acceptance, link:
- Met: no pciedma refusal: 0 `transfer fail` lines in `ap-klog.txt` in ao-acc3, ap-acc and ar0-diag [O].
- Met: reverse writes applied: ao-acc3 1117 of 1117, ap-acc 1113 of 1113 [O `pcie_mem`].
- Not checked: first-use lines that show the bus forms; the G7 discriminator counts.
- Wall: see section 5.

Plan AO and AP acceptance, AP:
- Not met: `First Event From Front`. Zero matches in `ao-acc3/ap.log`, `ap-acc/ap.log` and `ar0-diag/ap.log`; zero matches in all AO, AP, AQ and AR run directories read [O-neg].
- The AP kernel log stops at `[1.582733] Restarting tasks ... done.` in every run above [O].

Correction to E6700048: the "8 messages" statement is not a message count. See the correction note in [E6700048](6700048-a6700-ap-cp-pcie-link-power-on.md#correction-note-2026-12-23-e6700049).

## 7 Device completeness [O]

Taken from the Adam model files the record touches: [AD1](../a6700-cp/models/AD1-adam-core.md), [AD3](../a6700-cp/models/AD3-adam-register-page.md), [AD4](../a6700-cp/models/AD4-adam-ddr-phy.md) and [AD5](../a6700-cp/models/AD5-adam-peripherals.md). The link models [A34](../a6700-cp/models/A34-ap-cp-link.md), A25, C6, C7, C10 and L1 are not updated here (see section 8).

- Modelled (labels as stated above): Adam boot 2 request and NB archive writes; 12 MHz generic timer [I]; register page 0x01019000; GPIO ports; PL330 x2; PL022 x2; SP804 x4 with per-timer interrupts (48 MHz [A]); NPU, JNP and AIF pages as storage; key block; DDRC bit 31.
- Open [U]: the NPU command path and its completion interrupt (INTID 94); the JNP and AIF operation; PL022 slaves and chip-select wiring; the Adam GPIO pin map; the DDR/PHY power library beyond the key block; the Adam UART; the physical doorbell wires (E9864 H7); the P17.2 ready input.
- Link, from the commit messages [O]: EP header, BAR2 and MSI control (`85bf9fa`); pciedma bank routing and the high-word rules [I] (`3fd066c`, `bea5c5c`); the queue-bounded segments (`63340fa`); queue back-pressure (`52dd2bd`). Not verified by a run in this record.

## 8 Refused, deviations and open items

- No new option. Parts under `adam` and `pcie-mem-link`.
- Plan AO deferred G6 and G7. `52dd2bd` implements queue back-pressure (G6), which the plan had deferred [O]. G7 is not decided here.
- Plan AO part 2 item 7 said the NPU, JNP, AIF and key block stay fail-closed. Plan AP (`611740f`) models them as storage. The model files AD1, AD3, AD4 and AD5 carry the new blocks.
- E6700048 section 10 listed hand-off (c), BAR2 sizing and MSI config, as not done. Commit `85bf9fa` now states EP header, BAR2 and MSI control; this is commit-only evidence, no run.
- The model files A34, A25, C6, C7, C10 and L1 are not updated in this record (E6700048 section 10 listed them). They need a follow-up.
- The link acceptance first-use lines and the G7 discriminator counts were not checked.
- Acceptance not reached (section 6).

## Records

- E6700047 (hdmitx block; the earlier Adam and CP power-on state).
- E6700048 (PCIe link, plan AM; corrected in place by the note in that record).
- E6700050 (Adam GIC idle-EOIR, Darwin Base Timer and the Darwin flash-store drop; the next stop).
- E9423, E6700042, E6700044 (Adam loader devices, cited by the model files).
- Model files: [AD1](../a6700-cp/models/AD1-adam-core.md), [AD3](../a6700-cp/models/AD3-adam-register-page.md), [AD4](../a6700-cp/models/AD4-adam-ddr-phy.md), [AD5](../a6700-cp/models/AD5-adam-peripherals.md).
- Plans: `artifacts/a6700-work/recovered/plan-AO-adam-boot2-app-link.md`, `artifacts/a6700-work/recovered/plan-AP-adam-timers-npu.md`.
