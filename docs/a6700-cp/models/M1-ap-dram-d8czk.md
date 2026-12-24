# M1 AP DRAM, Micron D8CZK

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 5. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: Memory and storage.
- Item (as recorded): Micron `D8CZK`.
- Identity (as recorded): LPDDR4X 4 GiB [W, high].
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Assignment (as recorded): AP DRAM (`mem=4G`) [I, medium]
- Emulator (as recorded): AP `-m 4G` default (AP-10)
- Options: as in the Emulator line above.

## Sources audited

- hw/arm/sony-a6700.c (2026-12-15 check): A6700_RAM_BASE :100 (0x400000000); RAM mapped at :22679; CPU dram-lo alias (a6700.cpu-view and a6700.dram-lo, priority -2000, size MIN(RAM, 0xD8000000)) :22710-22722; DMA view a6700.dma-view-lo (size MIN(RAM, 0xF0000000)) :23613-23622.
- E6700012 (live map): System RAM 4 GiB window (line 56); DT boot memory 512 MiB versus live 8 GiB, MemTotal 234240 kB (line 60).
- E6700024 (plan L): static decode of the loader secondary release, run l-gates (build 726c82e), 2026-12-14 decode.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| AP DRAM at 0x4_0000_0000, size = machine RAM (4 GiB default), mapped as the RAM region | E6700012; E6700024 | AP loader, AP kernel (/proc/iomem, memblock) | yes | [O] |
| DMA view low alias (`a6700.dma-view-lo`): DMA330 and SDHCI see DRAM at 0 (bus low 32 bits) | E9202; E6700024 | DMA masters (kernel drivers) | yes | [O] camera driver addresses |
| CPU low alias (`ap-dram-lo-alias`, default on): the AP cores see DRAM at 0x0.. below 0xD8000000 (CPU-only view) | E6700024; plan L | AP loader cores 1-3 and kernel | partial | [I] real bus behaviour [A]; [O] model code |
| Loader secondary release: 32-bit entry slot (`ldr w2, [0xFE00500C + 4*core]; br x2`); slots of cores 1-3 hold 0x000800B0 at the end | E6700024; plan L (ap-esram-end.bin) | AP loader, cores 1-3 (reached) | partial | [O] |
| Fail-closed 0xD8000000..0xDFFFFFFF (PCIe outbound) still aborts for the CPUs (the alias ends below it) | plan L acceptance 4 | AP loader CFG scan at 0xD8000000 | yes | [O] |
| No remap or DRAM-window register programmed on the ROM path (static decode of 0xFE052864..0xFE052C90; BootROM writes SCR_EL3 and VBAR_EL3 only) | E6700024; plan L | AP loader | yes | [O-neg] |
| Unnamed table-driven writes (0xF1550108..0xF155012C, 0xF1551108..0xF155112C, 0xF10D7000.., 0xF11D8000 16 KiB copy): none is a CPU address remap by any evidence | plan L | AP loader | no | [U] open leads only |

## Code

- hw/arm/sony-a6700.c (RAM, DMA view, CPU view); option names under Status and options.

## Open

- E6700012 MemTotal contradiction (open): the live kernel reports MemTotal 234240 kB under a 4 GiB System RAM window; the DT boot memory (512 MiB) and live DT (8 GiB) disagree; which is authoritative [U] (line 60).
- Behaviour of the 32-bit release slot on the real AP bus: [A] (F32-H7, camera go-ahead).
- The 0xD8000000 bound of the CPU alias is fixed (plan L.1.1); a new window below it needs a stop before the bound changes.

## Records

- E6700012, E6700024, E6700025 (cited in the rows above); E6700032 (the loader copies the backup store to AP DRAM 0x4_04000000, BK4 map A, section 4).
