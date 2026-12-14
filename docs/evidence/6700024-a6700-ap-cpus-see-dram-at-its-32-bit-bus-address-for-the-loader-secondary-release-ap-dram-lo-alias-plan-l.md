# E6700024 - ILCE-6700 AP cores see DRAM at its 32-bit bus address for the loader's secondary release: CPU-only low alias, option `ap-dram-lo-alias` (plan L)

**Date:** 2026-12-14 (session) · **Round:** E6700024 · **Type:** emulator model (bus view for the CPUs) with host-side power-on runs (no write to the camera, no camera access of any kind).

Labels: [O] observed in a dump, decode or run log (run name given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent. [W] marks an upstream lead, not evidence.

Source notes: run `l-gates` (build `726c82e`, before the change: the failure), `m2-dram` (build `6ed46cfb03b2-78eb5963`, after the change). Static decode of the loader handoff `0xFE052864..0xFE052C90` and the BootROM. The DRAM address fact is from the live `/proc/iomem` record E6700012 and `R2-memory-and-flash.md`.

## 1 Problem

- **Without the alias (run `l-gates`).** The ROM path runs all 27 loader steps, then hands off to the kernel. The AP console is empty. Secondary cores 1-3 wait in `wfe` (`0xFE0494A0..0xFE049508`) and then `ldr w2, [0xFE00500C + 4*core]; br x2`: a 32-bit entry slot. The loader writes that slot with `str w8` at `0xFE052BB0`, taking the low 32 bits of the entry from `[x27, #0x14]`. The slots for cores 1-3 hold `0x000800B0` at the end (`ap-esram-end.bin`). `0x800B0` is the Image's text offset `0x80000` plus `0xB0`, the Image's own EL3 park stub. Logged in `l-gates`: `ESR 0x86000010` (IFSC 0x10, an instruction-fetch external abort) with ELR `0x800B0`, which is the cores-1-3 fetch that PA `0x800B0` cannot satisfy.
- **Why PA `0x800B0` decodes nothing.** Real DRAM is at PA `0x4_0000_0000` [O, E6700012 live `/proc/iomem`; `R2-memory-and-flash.md:32`]. The model mapped DRAM to the CPUs only there, and the 4 KiB trampoline ROM at PA 0 exists only on the preload path. So the fetch is a synchronous external abort [I, from the decode above].
- **The camera's own precedent (DMA masters).** The model already carries the 32-bit DRAM bus-address contract for DMA masters: `a6700.dma-view-lo` aliases DRAM at 0 for the DMA330 and the SDHCI, because the camera's drivers hand them only the low 32 bits of DRAM addresses (E9202: `0x103B4C20`, `0x08823E00`) and the transfers work on the real camera [O].

## 2 Remap check

The loader handoff `0xFE052864..0xFE052C90` has no `msr` and no MMIO store. The loader keeps the full 64-bit entry for its own core (`str x8` to `0xFE06B970`, later `blr`) and stores only the low word for cores 1-3 (`str w8` at `0xFE052BB0`, wait loop `ldr w2; br x2`, zero-extended). The BootROM writes only `SCR_EL3` and `VBAR_EL3`. No remap or DRAM-window register is programmed. Table-driven writes exist (`0xF1550108..12C`, `0xF1551108..12C`, `0xF10D7000..`, the `0xF11D8000` copy); none is evidence of a CPU address remap, and they stay open leads [O].

[I] Sony's loader stores the secondary entry as a 32-bit address and the camera boots all four cores, so on the real AP bus a 32-bit address in this range reaches DRAM for CPU fetches too: the same low DRAM window the DMA masters use. Not verified on the camera [A]; no record contradicts it.

## 3 Model (emulators `hw/arm/sony-a6700.c`)

- **Option `ap-dram-lo-alias` (default-on; `=off` = the CPUs link `sysmem` directly, as before).** When on, the CPUs link a CPU-only container view `a6700.cpu-view` (size 1 << 40, like the DMA view). Inside it, an alias of `sysmem` (offset 0, whole size) sits at priority 0, and `a6700.dram-lo` (an alias of RAM offset 0, size MIN(RAM, 0xD8000000)) sits at priority -2000 and fills only the gaps. The CPU link is the existing `memory` property; `secure-memory` stays unset, so secure accesses use the same view.
- **Bound.** `a6700.dram-lo` always ends below the PCIe outbound CPU window `0xD8000000..0xDFFFFFFF`, independent of `pcie-ep`, `pcie-iatu-unrolled` and `pcie-ob-aperture`.
- **Unchanged paths.** `address_space_memory`, `sysmem` and the `a6700.dma-view` are byte-for-byte unchanged. SPACC (which refuses low addresses as "rejected by the bus"), `pciedma`, `cp_stub` and every other non-CPU master keep today's decode.
- **Priority.** The `sysmem` alias wins wherever it decodes anything, including the `-1001` aperture's decode error. Every MMIO block, the eSRAM `0xFE000000`, the bootrom `0xFFFF0000`, the PCIe outbound windows and the preload trampoline ROM at PA 0 keep their decode. The alias fills only addresses that decode nothing today.
- **Layout.** No vmstate change and no struct field; the option is a bool in machine state.
- **Labels in the code.** The loader's 32-bit release slot and the DMA precedent are [O]; the CPU-side alias is [I]/[A].

## 4 Results

- **Heads.** `l-e3-*` and `m-e3-*` (the preload-path E3 pair) show icount 145,053,219 (default) and 145,058,138 (`scu-seed=off`), verdict `reached`. Plan L's rule that the preload heads must not move is met; the ROM path has no head of its own in these receipts.
- **Milestone `m2-dram`** (build `6ed46cfb03b2-78eb5963`): `ap.log`/`ap-gates.log` show no `ESR 0x86000010` [O-neg]; the kernel log has `CPU1: Booted secondary processor`, `CPU2: Booted secondary processor`, `CPU3: Booted secondary processor` and `Brought up 4 CPUs` (see E6700025).
- **`=off` control and fail-closed check.** The plan's acceptance requires that `ap-dram-lo-alias=off` reproduces `ESR 0x86000010` / ELR `0x800B0` on the new binary, and that `pcie-ob-aperture=off` with the alias on still aborts at `0xD8000000` (ESR `0x96000010`, ELR `0xFE05F218`). The session notes report both results; the run directories for those two control runs were not located by name in `artifacts/a6700-runs/` [U, receipt location].
- **mtree.** The session notes state that `address_space_memory` is identical in the mtree; the mtree dump of the milestone run is `m2-dram/ap-mtree.txt` (not diffed in this record).
- **Checked users.** The `&address_space_memory` users (ROM blobs at `:182/:197` inside `sysmem`, `:2756/:3988` adding `A6700_RAM_BASE`, SPACC, `pciedma`, `cp_stub`) are device masters or ROM placement; none reads a guest pointer on the CPU's behalf. `a6700_st_vread`/`a6700_st_pread` keep their in-RAM check.

## 5 Open items

- [A] The CPU-side low alias on the real AP bus. Not verified on the camera. Cheapest unlock: a camera observation of cores 1-3 release with an owner go-ahead, tied to F32-H7 (camera discriminator, `needs_go_ahead`).
- [U] Whether the table-driven writes listed in section 2 include a remap that the camera uses. Cheapest unlock: decode the writers of `0xF1550108` and `0xF1551108` (offline).
- [U] The two control runs (section 4): their receipts must be located by name before a citation outside this record.
