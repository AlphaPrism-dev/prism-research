# E6700037 - ILCE-6700 AP DW eDMA into CP DRAM over the PCIe MEM link, the CP gpioint block and PCIe back-pressure: runs aa-accept4, ab-accept and ac-accept (plans AA, AB, AC)

**Date:** 2026-12-16 (session) · **Round:** E6700037 · **Type:** decode, contract changes (emulator models, default on with `=off` controls) and three default-run acceptance checks. Follows E6700036. Frontier F32; the stop chain is in section 1, the next stop in section 5. Persister record: the models are in [A25](../a6700-cp/models/A25-pcie-edma.md), [L1](../a6700-cp/models/L1-ap-cp-pcie.md), [C7](../a6700-cp/models/C7-cp-pcie-endpoint.md), [C26](../a6700-cp/models/C26-cp-model-less-pages.md) and [C34](../a6700-cp/models/C34-cp-gpioint.md).

Labels: [O] observed in a run log, a run summary, bytes or decoded code (source given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown.

## 1 Stop chain [O]

1. **z-accept2 (E6700036, build a48b2cd7b880-71aabb12):** the AP is in the eDMA done poll of the loader step "Trans Backup CP" (PC 0xFE05F124), and the CP is in "Wait for BKUP" (PC 0xFE059C00). The eDMA model reports 0 channels: DMA_CTRL 0x008 is not decoded, so the loader's channel counts (0xFE06AE80/84) stay 0, it never submits the copy, and the CP never sees the BKUP mailbox. [O static decode of the loader; SRC `a6700_pciedma_read`]
2. **aa-accept4 (build eb19c29c9201-fa09c884):** the AP DW write channel 0 completes the 1,417,177-byte transfer (source 0x4_040E_4000, bus destination 0x8_0400_0000, epoch 28349), and the CP applies it byte-exact (section 2). The CP then leaves "Wait for BKUP" and stops at its first unmapped record of "Ld Config REG" (CP step 13): `UNMAPPED write addr=0xf1030004 size=4 val=0x100 pc=0xfe051be0`. The run ends on the CP's QMP close (`stop.reason = machine`). [O ap.log, cp.log, summary.json]
3. **Decode of "Ld Config REG" [O static]:** block 1 of the stock `Backup.bin` (the block that the DMA moved) holds 481 plain-store records for the IDs 0xF9014A, 0xFC0000 and 0xFB0000. All 481 are plain stores. Eleven of them target unmapped addresses: five GPIO-interrupt registers at 0xF1030000 (GPIO port 19, "GPIOINT"), and two records each at 0xF138E000, 0xF1393000 and 0xF1394000 (nothing is documented about these three pages [U]). The first unmapped one is 0xF1030004, the 276th record of the second ID set (FC0000 index 275).
4. **ab-accept (build 0b958482f51d-1698c1b4):** the CP applies all 481 records and reaches step 18 "Wait for KERNEL" (it polls KRNE at 0x8_0010_7F20; PC 0xFE059BE8, cp-regs.txt) [O]. Record index 99, `F101D048 = 0x002000C0`, clears the CP's P0.21 (PRSNT) WDATA bit while DIR is set, so the net goes from 1 to 0 [I]. The AP then stops on `pcie-mem-overflow: the AP posted-store queue is full` at epoch 28367 [O ap.log]. The quantum had doubled to 100 ms, because the quantum policy counts only SPI0 and SIO traffic and never the posted MEM writes (80,129 records flushed). The queue cap is 65,536 records (16 MiB) per epoch, which 250 MB/s reaches after 67 ms of DMA time [I arithmetic]. This is the stop that plan AC fixes.
5. **ac-accept (build 4001f3c4bf8e-9d149887):** budget stop at AP 679.6 ms (vclock 679.633 ms) [O summary.json]. Five DW issues (counts 1 to 5, the last at epoch 29146) complete with no overflow [O ap.log]. The CP has left its 2nd loader and runs the CP application (AArch32, PC 0x0060E760) [O cp-regs.txt]. The quantum reads 100 ms at the stop, after the last transfer, as an idle quantum [I].

Build cost (this session): cold build 227 s; warm builds 82 to 108 s at 99.4 % ccache hits [O build logs, reported by the owner].

## 2 CRC proof of the transfer [O]

- aa-accept4 ap.log: `a6700-pciedma-dw: evidence bank A ch 0 done: src=0x4040e4000 dst=0x804000000 len=0x159fd9 (1 element) crc32=0x2431a626 epoch=28349`.
- aa-accept4 cp.log: `a6700-spi0 (CP slave): applied CP RAM [0x04000000, 0x04159fd9) 1417177 bytes crc32 0x2431a626`.
- Same length (0x159FD9) and same CRC32 (0x2431a626) at both ends: the transfer landed byte-exact at CP DRAM 0x0400_0000.
- Both lines came from a one-off instrument added in commit eb19c29 and removed again in 8bf012c. Later builds do not print them. The run log is the only copy of this proof; it is not a standing check.
- Address rule [I]: bus 0x8_0400_0000 is CP PA 0x0400_0000. One offset rule for the MEM route: CP PA = bus & 0xFFFFFFFF, for bus 0xB_ always and bus 0x8_ with `pcie-mem-cp-map` (sony-a6700.c, a6700_dw_route at 18486-18501 and the MEM check at 14718). Link frames carry the low 32 bits. Hardware side [I]: the CP endpoint's inbound translation is not modelled (E6700013), so the rule is a model convention and not measured hardware behaviour.

## 3 Models built and deviations from the plans

Emulators checkout (commits on main):
- AA: ce4719d `pciedma-dw` (DW eDMA v0 register model: 8 write and 8 read channels, single-block LLE=0 and linked-list LLE=1; the GPL slot commands 0x008 and 0x300 unchanged) and `pcie-mem-cp-map` (identity CP map route, see section 2). 509bef3 splits odd tails into 4, 2 and 1 bytes. 404df8e: chunked hand-off, busy doorbell ignored, LLP stop position.
- AB: 0b95848 `cp-gpioint` (CP block at 0xF1030000, default on) and three new `cp-reg-store` pages (0xF138E000, 0xF1393000, 0xF1394000; [U] semantics).
- AC: 4001f3c DW back-pressure (a chunk is not handed out while the posted-store queue has no room for it). prism-research b5157fd71: the quantum policy counts PCIe MEM traffic like SIO.
- Build tooling: 053abc9 and da27e93 (a6700-build: ccache and a fixed build path). See [A6700_SESSION_SETUP section 1](../A6700_SESSION_SETUP.md#1-checklist).

Deviations from the plans (plans AA, AB and AC, with the AA reviewer round 1, F1 to F3d):
- AA F1 (enabling): `sony-a6700-cp.c` is not changed by the AA commits. The CP applies MEM_WR frames through the memory-link path (`spi0_mem_rx_write`, a6700-spi0.c:836-918), not through the `cp-link-dram-write` window (E9594, 0x1B800000..0x3FFFFFFF), which still governs WRITE CP_DRAM frames only [O code].
- AC.1: the code re-arms the DMA timer by one chunk time and tries again (sony-a6700.c:18684) instead of retrying at the next boundary. The queue is flushed at each epoch end, so the retry succeeds then [O code].
- AB: writes to unknown offsets of `cp-gpioint` are ignored with one log line (the plan said stored). The SET and CLR aliases read 0 [O code, a6700 gpio convention].
- Plan acceptance: the unit tests and the options manifest were not reported to the persister, so no test count is claimed here [U]. No `=off` run was made (plan AA acceptance 3).

## 4 Options (default on; `=off` controls; names as the code accepts them)

- `pciedma-dw` (`sony-a6700`; needs `pcie-ep` and `pciedma`): the DW eDMA v0 model. `=off` gives the earlier model (0x008 reads 0, GPL commands only).
- `pcie-mem-cp-map` (`sony-a6700`; needs `pcie-mem-link`): the identity CP map route for bus 0x8_. `=off` gives the 0xB-only route.
- `cp-gpioint` (`sony-a6700-cp`): the GPIOINT block at 0xF1030000. `=off` leaves the page unmapped, as before.
- Existing options unchanged: `pciedma-irq-mask`, `pciedma-strict`, `pcie-mem-link`.

## 5 Next stop [O]

The AP is at PC 0xFE05B15C in its loader (ap-regs.txt of ac-accept). The CP has left its 2nd loader and runs the CP application (AArch32, system mode, PC 0x0060E760). The AP's loader code at 0xFE05B15C is not decoded yet [U]; that decode is the next step, under plan AA's follow-up. No run was made for this record beyond the three acceptance runs.

## 6 Open and unknown

- [U] Remote interrupt (RIE): stored and logged once; the remote MSI target is not modelled.
- [U] Channel 7 blocks (0x1000/0x1100) live in a file-scope subregion, not in the snapshot. Pair snapshots are blocked while a transfer is in flight (a6700_link_quiescent) [O code; not run in an acceptance check].
- [U] `cp-gpioint` interrupt output: which pins feed it and which INTID it raises. No interrupt is modelled. The AP side of the same IP (Linux FUSB driver) is not mapped [I].
- [U] PRSNT: the AP reads the drop only in PCIe state 7 (section 1 item 4). Whether the AP samples it again is not decided by these runs.
- [A] 250 MB/s is the 8b/10b line rate of 2.5 GT/s x1, not a measured payload rate. One constant.
- [U] The upstream dw-edma-v0 source record (URL and sha256) named in plan AA is not in `artifacts/upstream/linux/SOURCES.txt`; the register facts used are from the GPL `regs.h` and the upstream v0 layout at commit b79f17517ad8c928c3acb1c89bcca9e242b29c84, recorded here by commit only.
- [I] The ac-accept run shows no overflow to budget; the AP is not yet past its loader, so later DMA behaviour is not covered.

## 7 Runs

- `artifacts/a6700-runs/aa-accept4`, build eb19c29c9201-fa09c884: AP and CP logs with the CRC lines (section 2); CP stop at 0xF1030004 (section 1 item 2).
- `artifacts/a6700-runs/ab-accept`, build 0b958482f51d-1698c1b4: all 481 records applied, step 18 reached; AP stop `pcie-mem-overflow` at epoch 28367 (section 1 item 4). Log: `ap.log`; state: `cp-regs.txt`, `summary.json`.
- `artifacts/a6700-runs/ac-accept`, build 4001f3c4bf8e-9d149887: budget stop at AP 679.6 ms; five DW issues; no overflow; AP PC 0xFE05B15C, CP PC 0x0060E760 (section 5). Files: `ap-regs.txt`, `cp-regs.txt`, `summary.json`.
- Inputs and gates: the default power-on order (Darwin first, AP and CP after the Seton gate [A], E6700023); no `=off` run.
