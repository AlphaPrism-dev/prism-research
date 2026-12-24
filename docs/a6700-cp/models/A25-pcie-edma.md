# A25 PCIe eDMA channel 0

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: PCIe eDMA, DesignWare eDMA v0 (unrolled layout); channel 0 is the first of 8 write and 8 read channels.
- Base / IRQ (as recorded): `0xF7380000`, INTID 198 (shared).
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (DW eDMA v0 whole device under `pciedma-dw`: the register map, per-channel blocks, single-block and linked-list dispatch, back-pressure; the GPL slot-command path and the banks A/B, link pull and deferred done as before); `pciedma` is built into the kernel
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `pciedma`, `pciedma-irq-mask`, `pciedma-strict`, `pciedma-dw` (default on; `=off` gives the old model, 0x008 reads 0), `cp-link-pull`, `cp-link-pull-defer`, `cp-link-pull-slots`, `cp-link-defer-all`

## Sources audited

- Sony GPL `include/linux/pcidma.h` (PCIDMA_CH_MAX 8) and `drivers/misc/pciedma/regs.h` (channel blocks at 0x200 + 0x200 x ch, read direction at +0x100, CH_CONTROL1 CS bits) [O]. The GPL kernel driver does not read 0x008 [O].
- Linux `dw-edma-v0-regs.h` at upstream commit b79f17517ad8c928c3acb1c89bcca9e242b29c84, register facts only [O upstream, I silicon]. The `artifacts/upstream/linux/SOURCES.txt` record (URL, sha256) is not there [U].
- The loader's use: eDMA init 0xFE05E7EC, submit 0xFE05E768, done and error tests 0xFE05F168 and 0xFE05F0F0, copy helper 0xFE05E24C (DMA branch at 21,504 B or more), "Trans Backup CP" 0xFE052FC0 [O static decode, E6700037].

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| DMA_CTRL 0x008: NUM_WR_CH [3:0] = 8, NUM_RD_CH [19:16] = 8 (0x00080008) | E6700037; GPL pcidma.h | AP loader eDMA init 0xFE05E7EC | yes | [O GPL usage, I silicon] |
| Engine enable 0x00C/0x02C; doorbells 0x010/0x030 (channel in bits [2:0]; the upstream stop bit is stored and logged once) | E6700037 | AP loader submit 0xFE05E768 | yes | [O loader, I silicon] |
| INT status 0x04C/0x0A0 (done bits; abort bits 16+ch), mask 0x054/0x0A8 (set = masked), clear 0x058/0x0AC (W1C), error 0x05C/0x0B4/0x0B8 | E6700037 | loader poll 0xFE05F168 (done), 0xFE05F0F0 (error) | yes | [O GPL regs, I silicon] |
| Channel block 0x200 + 0x200 x ch (write), read bank at +0x100: CH_CONTROL1 (LLE, LIE, RIE, CCS, CS bits [6:5]), CH_CONTROL2, TRANSFER_SIZE, SAR, DAR, LLP | E6700037; GPL regs.h; upstream v0 | AP loader submit and init | yes | [O GPL, I silicon] |
| Single block, LLE=0: one SAR to DAR transfer of TRANSFER_SIZE bytes (loader ORs 0x18 into CH_CONTROL1) | E6700037 | copy helper 0xFE05E24C, 1.4 MB at 0xFE052FF0 | yes | [O loader use, I silicon] |
| Linked list, LLE=1; GPL slot commands 0x008 and 0x300 unchanged | E6700037; reviewer F2d, F3d | GPL pcie-if and icdt users | yes | [O GPL, I] |
| Completion: done bit after the last chunk is queued and the modelled time has passed; CS = stopped; LIE raises INTID 198 subject to the mask | E6700037; reviewer F3b | every transfer | yes | [O code, I silicon] |
| Error: an unroutable destination sets the abort bit and the error bit (16+ch), logs once, and the run goes on | E6700037; reviewer F2 | error path | yes | [O code, I silicon] |
| Data path: 4 KiB chunks handed to the ordered MEM queue; no 1 MiB cap; odd tails split into 4, 2 and 1 bytes | E6700037 (commits 404df8e, 509bef3) | 1.4 MB transfer | yes | [O code] |
| Timing: 250 MB/s, one constant (2.5 GT/s x1 line rate after 8b/10b; not a measured payload rate) | E6700037; reviewer F3a | every transfer | yes | [A] |
| Back-pressure: a chunk is not handed out while the AP posted-store queue lacks room for it; the engine retries one chunk time later; the transfer waits and never fails | E6700037; plan AC.1 | AP MEM route (bus 0x8_ and 0xB_) | yes | [I] flow control; retry schedule [O code] |
| Snapshot block: pair snapshots are refused while a transfer is in flight (`a6700_dw_inflight`) | E6700037; reviewer F3c | snapshot | yes | [O code] |
| Remote interrupt RIE: stored and logged once; the remote MSI target is not modelled | E6700037 | loader sets RIE (0x18) | partial | [U] |
| Channel 7 blocks (0x1000/0x1100) in a file-scope subregion outside the snapshot window | E6700037; reviewer F2a | channel 7 only | partial | [I] |
| Read direction beyond the existing use | — | — | no | [U] (non-goal) |

## Code

- hw/arm/sony-a6700.c: `a6700_dw_*` (chunk hand-off and step; route at `a6700_dw_route`; back-pressure in the step), `a6700_pciedma_*` (register decode and issue); file level for the rest.
- hw/misc/a6700-spi0.c: `a6700_spi0_mem_free()`, the free posted-store records that the back-pressure check reads.

## Open

- Remote interrupt target (RIE) [U].
- Channel 7 subregion is not in the snapshot; a resumed run would lose its state [I]. Snapshots are refused while a transfer is in flight.
- Payload rate of 250 MB/s is [A]; not measured.
- Error and abort cause bits beyond the done and error bits the loader reads [U].
- Upstream source record (sha256) for dw-edma-v0 is missing from `artifacts/upstream/linux/SOURCES.txt` [U].

## Records

- E9395, E9406, E9411, E9417, E6700037
