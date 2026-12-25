# E6700012 - AP live hardware map of the ILCE-6700 (udm device table, static iomap, GIC-400 enables and SPI routing, clocks, SCU words, GPIO layout with SIGBUS ports, hwtimers) as read on 2026-12-13 through the Wi-Fi diagnostic shell

**Date:** 2026-12-13 · **Round:** E6700012 · **Type:** live read-only capture analysis (AP side), offline consolidation; no write to the camera, no new run, no CP read in this record.

Labels: [O] observed in a raw capture or a procfs/debugfs file (path given), [I] inferred, [A] chosen or assumed, [U] unknown, [W] upstream lead (none used here), [O-neg] searched and absent.

Source notes: `artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/AP_FINDINGS.md` (sections 1 to 4, 6 to 8, 13) and `DATA_INDEX.md` (sections 3, 4.1, 4.4, 7). Capture directories are under `artifacts/dumps/` (git-ignored). Raw dumps are not copied here; the hashes below are from `DATA_INDEX.md` section 7 where that index lists the file (files under 1 MiB are not hashed there and are cited by path only).

## 1 Inputs

| Input | Path (relative to prism-research) | Identity |
|---|---|---|
| GICD snapshot | `artifacts/dumps/a6700-hwinv-20261213/mmio_gicd_f13a1000.bin` | 4096 B, not in the sha list (under 1 MiB) |
| SCU snapshot | `artifacts/dumps/a6700-hwinv-20261213/mmio_scu_f1388000.bin` | 8192 B, not hashed |
| Clock summary | `artifacts/dumps/a6700-hwinv-20261213/hwinv/dbg/clk_clk_summary` | text |
| udm tables | `artifacts/dumps/a6700-hwinv-20261213/hwinv2/drv/udm_devices`, `udm_gpio`, `udm_input`, `udm_dmm_*`, `udm_ma_memspace_info` | text |
| Live DT | `artifacts/dumps/a6700-wifi-shell-20261213-normal/live_fdt.dts` | text, 694 lines |
| Boot DT | `artifacts/dumps/a6700-wifi-shell-20261213-normal/boot_dtb.dts` | text, 697 lines |
| Kernel cmdline, meminfo, iomem, interrupts | `artifacts/dumps/a6700-hwinv-20261213/hwinv/proc/` | text |
| GPIO port registers | `artifacts/dumps/a6700-hwinv-20261213/hw3/gpio_f101d000.bin` to `gpio_f102f000.bin` | 19 files, 256 B each except ports 9, 14, 15, 16 (0 B) |
| Per-process maps | `artifacts/dumps/a6700-hwinv-20261213/hwinv2/maps/*.txt` | 308 files; `534.txt` is im.elf |

Platform: Linux 4.9.337 SMP PREEMPT, 4 x Cortex-A35 (CPU part 0xd04), `mem=4G`, `threadirqs`, `warm.mode=2`. [O] `hwinv/proc/cmdline`, `live_fdt.dts` (DT compatible `cxd,cxd90057`).

## 2 Device table and static iomap

[O] `hwinv2/drv/udm_devices` (81 lines) and `/proc/iomem`. The udm blocks have no `ioremap` line in `/proc/vmallocinfo`; the map is a static iomap of 0xF0000000..0xFFFFFFFF [I] (from `udm_ldec` printing `reg addr 0xfffffffff1055000`). The `eSRAM` extent is `0xFE000000` (length 0x1000000, DMM extent 0xFE000000+0x6C0000).

| Base | Size | Block | Driver | INTID |
|---|---|---|---|---|
| 0xF1000000 + n*0x1000, n=0..4 | 0x1000 each | PL011 UART0-4 (`/dev/ttyAMA0-4`) | amba-pl011 | 250-254 |
| 0xF1005000, 0xF1006000, 0xF1007000 | 0x1000 each | udm SIO0-2 | udm sio | 261-263 |
| 0xF1012000 / 0xF1013000 | 0x1000 | I2C0 / I2C1 (DesignWare) | i2c_designware | 248 / 249 |
| 0xF1017000..0xF101B000 | 0x1000 each | SPI0-4 (PL022, `/dev/spidev0-4.0`) | ssp-pl022 | 225-229 |
| 0xF101D000 | 0x13000 | GPIO ports 0..18, 0x1000 per port | udm gpio (`/dev/gpio`) | 88-111, 218-219 [I] |
| 0xF1042000..0xF1045000 | 0x1000 each | hwtimer0-3 | udm hwtimer | 232-235 |
| 0xF1052000 | 0x1000 | WDT | udm wdt | 230 (not enabled) |
| 0xF1055000 | 0x1000 | LDEC | udm ldec | 224 |
| 0xF1056000 / 0xF1057000 | 0x1000 each | PL330 DMA330 #0 / #1 | udm dma330 | 112-119 + 144 (abort); 145-152 + 177 |
| 0xF105A000..0xF105D000 | 0x1000 each | DDRC0-3 | udm ddrc | none |
| 0xF10C0000 | 0x11000 | USB3 DWC3 | dwc3 | 216 |
| 0xF10D1000 | 0x1000 | Memory Stick | ms_drv | 220 |
| 0xF10D2000 / 0xF10D4000 / 0xF10D6000 / 0xF10D8000 | 0x2000 each | SDHCI mmc0 (SD slot), mmc1, eMMC, mmc2 (Wi-Fi SDIO [I]) | mmc_drv / emmc.ko | 212 / 214 / 208 / 210 |
| 0xF1100000, 0xF1140000, 0xF1180000, 0xF11C0000, 0xF1200000 | 0x40000 each | PCIe PHYs n, m0, m1, i, c | udm pciephy | none |
| 0xF1388000 | 0x2000 | SCU (clock, reset, PLL, bootmode) | cxd900xx clock/reset | none |
| 0xF13A1000 / 0xF13A2000 | 0x1000 / 0x2000 | GIC-400 GICD / GICC | irq-gic | none |
| 0xF3090000 | 0x20000 | block mapped by im.elf via /dev/mem | userspace only | 54-55 (emulator) |
| 0xF3400000 | 0x1000 | block mapped by im.elf via /dev/mem | userspace only | none |
| 0xF6400000, 0xF6800000, 0xF6C00000, 0xF7400000 | 0x380000 each | ctrlreg for pcie_n, m0, m1, c | dw-pcie | 206, 200, 202, 204 |
| 0xF7000000 | 0x380000 | ctrlreg for pcie_i (DBI at +0) | dw-pcie | 198 |
| 0xF7300000 | 0x4000 | pcie_i unrolled iATU | dw-pcie | none |
| 0xF7380000 | 0x80000 | pcie_i DMAC (8 channels) | udm pcidma | 198-206 |
| 0xF7FC0000 | 0x40000 | spacc (DWC elpmem crypto) | no driver bound | 221 |
| 0xF8000000 | 0x4000000 | crypt-emmc PIO window | crypt_emmc | none |
| 0xDFFC0000 / 0xDFFD0000 / 0xDFFE0000 | 0x10000 each | pcie_i config cfg0 / cfg1 / MEM window | dw-pcie | none |
| 0x400000000 | 0x100000000 | System RAM (4 GiB kernel window) | memblock | none |

[O] Only im.elf (pid 534) maps hardware through `/dev/mem`: 0xF3090000 (len 0x20000) and 0xF3400000 (len 0x1000). All other `/dev/mem` maps of any process are DRAM (`hwinv2/maps/*.txt`). [O-neg] no other process maps a hardware block.

[O] Device-tree differences: boot memory `reg = <0x4 0x0 0x0 0x20000000>` (512 MiB) versus live `<0x4 0x0 0x2 0x0>` (8 GiB); initrd addresses disagree between the DT and the cmdline (`initrd=0x408000000,0x1000000`). [U] which is authoritative. [O] `MemTotal 234240 kB`.

## 3 Memory reservations (memrsv, from cmdline)

[O] `memrsv` carve-outs (uc = uncached, ex = executable): 0x400000000 (0x1000, DT `pcie_ep_dummy`); 0x400020000 (0x60000, boottime, klog at 0x400040000); 0x401000000 (0x1000000, ex); 0x402000000 (0x400000, tmonitor); 0x403E00000 (0x200000, uc, wbimem); 0x404C00000 (0x400000, uc); 0x405000000 (0x1000000, wbimem); 0x408000000 (0x1000000, initrd per cmdline); 0x410200000 (0xBE00000, uc, heaps); 0x422000000 (0x2000000); 0x424000000 (0xC400000, DMM roots); 0x430400000 (0xCFC00000, uc, OSD buffers and udm allocations). About 297 MiB is left to the kernel allocator [O, derived].

## 4 GIC-400 enables and routing

[O] `mmio_gicd_f13a1000.bin`: GICD_CTLR = 0x1; GICD_TYPER = 0xFC68 (288 INTIDs, 4 CPUs); GICD_IIDR = 0x0200143B.

- [O] ISENABLER: 16 SGIs + INTID 27 + 78 SPIs = 95 enabled bits; 79 non-SGI enabled.
- [O] IPRIORITYR for enabled INTIDs = 0xA0; IGROUPR all zero (group 0); ISACTIVER all zero.
- [O] ITARGETSR for SPIs (INTID 32..287): CPU0 = 128 entries, CPU1 (0x2) = 51, CPU2 (0x4) = 14, CPU3 (0x8) = 2, unset = 61. Examples: INTIDs 34-67 to CPU1; 183 to CPU2; 198 to CPU3; 233 to CPU1; 234 to CPU2; 235 to CPU3; the rest mostly CPU0.
- [O] ICFGR: edge for GPIO-line INTIDs 91, 92, 99, 100, 103, 105 and for 69, 70; level for the others.
- [O-neg] `udm_gpio` reports irq=0 for all 19 ports; GPIO line INTIDs follow `88 + n` [I].

Busiest INTIDs at capture (`hwinv/proc/interrupts`): 27 arch_timer (PPI 11) 8,636,656; 232 hwtimer0 2,315,487; 198 PCIeDMAC/PCIe PME/aerdrv 3,172,701 (CPU3); 210 mmc2 3,728,913; 264 liro-264 724,780 (ADC ch0, emulator attribution [I]); 212 mmc0 10,167; 91 and 92 (pcie_ep_int_hi/_lo) 470,539 and 1,223,930. The `liro` module owns and forwards 41 INTIDs (32, 34-67, 178-193, 242-247, 264-265 and others); only the emulator-attributed ones have a block identity [U] for the rest.

## 5 Clocks

[O] `hwinv/dbg/clk_clk_summary`: 108 clocks, runtime values at capture (not reset values). Enabled at capture: `fix_pll4_1`, `gate_pcie_i_aux`, `fix_pll4_12`, `sel_uart0`, `gate_uart0`, `fix_pll4_48`, `sel_uart1-4`, `gate_uart1-4`, `fix_pll3_99`, `gate_pcie_i_p`, `fix_pll3_396`, `gate_pcie_i_mst`, `gate_pcie_i_slv`, `gate_pcie_i_dbi`, `gate_x2v_pcie0`, `gate_x2v_pcie1`. All other PCIe controller gates, timers, SPI, I2C, MS, SDHCI, GIC, DMA and spacc gates are at enable_count 0.

[I] The udm drivers write the SCU gate words directly, so the Linux clock framework is not the only user.

[O] SCU CLKEN words (base + ch*0x10): 0x000 = 0x00000FC7, 0x010 = 0x030FFFFF, 0x020 = 0x00000B0F, 0x030 = 0x306F010E, 0x040 = 0x013FFFFF, 0x050 = 0x000007C7, 0x060 = 0x0071EFFB, 0x070 = 0x01800001, 0x080 = 0x0000003E.

## 6 SCU non-zero words

[O] `mmio_scu_f1388000.bin`: 92 non-zero 32-bit words, all below offset 0xF70. Selected: bootmode strap +0xF10 = 0x00000171; +0xF1C = 1; +0xF40 = 0x800; +0xF44 = 0x0C010000; +0xF48 = 5; +0xF54 = 0x101; PLL words +0x100..+0x128 with PLL1 and PLL2 bit 24 (lock) set; reset group +0x300 = 0x01001FC0, +0x310 = 0x00077770, +0x330 = 0x3C.

[I] The CP-related names (+0xF1C "CP released", +0xF48) come from the CP contract and the emulator, not from a Sony symbol.

[O] The SCU DT node says 0x2000 bytes; the emulator model uses 0x1000 (AP_FINDINGS 6, gap G19).

## 7 GPIO layout

[O] Base 0xF101D000 + port*0x1000. Offsets: DIR +0x00, RDATA +0x10, IEN +0x20, PORT +0x30, WDATA +0x40. Verified on `hw3/gpio_f101d000.bin` (port 0): +0x00 = 0x0280, +0x10 = 0x73, +0x20 = 0x1FF, +0x30 = 0x83; equal to `udm_gpio` port 00.

[O] SIGBUS ports: ports 9, 14, 15 and 16 (`gpio_f1026000.bin`, `gpio_f102b000.bin`, `gpio_f102c000.bin`, `gpio_f102d000.bin`) are 0-byte files; the reads raised SIGBUS. Do not read these ports again without a reason.

[O] Idle noise (10 s, `normal/gpio_noise.txt`): port 00 bit 5 and port 04 bits 0-3 toggle; ports 17 and 18 count freely.

## 8 Hardware timers

[O] hwtimer0-3 at 0xF1042000..0xF1045000 (udm hwtimer, INTIDs 232-235); `hw3/hwtimer_f104[2-5]000.bin` (4 files). hwtimer0 is the second busiest INTID (2,315,487 at capture). [I] Timer frequency and programming not decoded in this record.

## 9 Corrections carried forward

- [O] The SPI routing is not "CPUs 1-3": most SPI targets are CPU0 (128), then CPU1 (51), CPU2 (14), CPU3 (2).
- [O] The AP shell answered after the OOM line (see E6700018); the AP hardware map here is from the captures taken before and during the incident.

## 10 Open items

- [U] Which of the two DT memory sizes and which initrd range is authoritative.
- [U] The function of the 41 `liro` INTIDs without a block identity.
- [U] The ADC and liro-264 attribution (E6700017).
