# ILCE-6700 hardware and module inventory (current status)

One row per hardware block, per side (AP, CP, Adam, aux MCU), with its **current** emulator status. Facts that hold:
[FINDINGS.md](FINDINGS.md). Row history (every earlier status, option recipe, first run and recount) is preserved verbatim in
[docs/archives/inventory-history-2026-12.md](../archives/inventory-history-2026-12.md), which also carries the phase-1 edits of
2026-12-14 (live-camera notes in C1, C2, C3, C7, C21, C32, the memory rows). Seeds: [R4](research/R4-module-inventory.md)
(AP blocks, modules), [R5](research/R5-ldec-and-missing-modules.md), [R1](research/R1-soc-and-cp-identity.md),
[R2](research/R2-memory-and-flash.md), [R3](research/R3-aux-controllers.md). E-ids resolve with
`python -m tools.research.knowledge_map query E<id>`.

## How to maintain

- **A change to a device contract updates its row here in the same change**: the status, the option names the code accepts
  (`a6700_options.json`), the record. Replace the old text; do not append history (the record keeps it). Re-read the file right
  before editing; other agents edit it concurrently.
- Status words (exactly one per row): **model** (device or contract model, default-on with an `=off` control, per
  `emulators/qemu-a6700/AGENTS.md` section 10 and `tests/test_a6700_default_on.py`), **stand-in** (host-made reply or input,
  default-on only where the frontier uses it, else opt-in; labelled in records), **opt-in** (alternative boot mode, probe,
  input-bound or harness-managed option, off by default), **stub** (storage-only or fixed-value window, no behaviour),
  **missing** (only the read-zero/log-only catch-all, or nothing). A **missing** row becomes a blocker as soon as the
  missing-model check of [SOLVER_PLAYBOOK.md section 2d](SOLVER_PLAYBOOK.md) matches it.
- Labels: [O] observed, [I] inference, [A] assumption, [U] unknown, [W] upstream lead. Do not upgrade an [I] when copying it.
- Bases are physical addresses; INTID = GIC SPI + 32. AP catch-alls: `a6700-soc` `0xF0000000..0xF1FFFFFF`, `a6700-f2`
  `0xF2000000..0xF5FFFFFF`, `a6700-pcie` `0xF6000000..0xF7FFFFFF` (read zero, log). CP default is fail closed (`cp.unmapped`);
  a page served by `cp-reg-store` plain storage returns what was written and never stops the run, so a polled bit there is a
  missing model, not a fault (E9883).
- Backlog item ids AP-xx / CP-xx are those of E6700019 (2026-12-13 dump-by-dump disposition).

## 1. AP (CXD90057, 4 x Cortex-A35, Linux 4.9)

| # | Block | Base / IRQ | Status now | Options (`=off` controls; opt-in) | Records | Open |
| --- | --- | --- | --- | --- | --- | --- |
| A1 | GIC-400 | GICD `0xF13A1000`, GICC `0xF13A2000` | **model**; SPI targets from the live ITARGETSR (AP-05); model `num-irq` 480 versus live 288 INTIDs | `gic-live-targets` | E9202, E6700012, E6700019 | AP-14 (saved-state change, owner question) |
| A2 | ARMv8 generic timer | PPI 13/14/11/10, 2 MHz | **model** | - | E9202 | - |
| A3 | PMU | SPI 240..243 | **missing** | - | - | never needed |
| A4 | UART0..4 (PL011) | `0xF1000000 + 0x1000*n`, INTID 250..254 | **model** (+ runctl UART tap); UART3 = BT HCI | - | E9202, E9399 | - |
| A5 | SPI0..4 (PL022) | `0xF1017000..0xF101B000`, SPI 193..197 | SPI0 is the AP-to-CP boot link: **opt-in** `a6700-spi0` master/slave with a link chardev, created only by `spi0-link`, forwards the SCU `+0xF1C`/`+0xF20` writes; on the ROM path the loader's CP push runs over it (E6700027), and words are applied only at the paused timebase boundaries with `spi0-boundary-apply` (E6700028); SPI1-4 not checked | `spi0-link` [harness], `spi0-req`/`spi0-ack` [param]; `spi0-boundary-apply` (default on, `=off` on-arrival) | E6700003, E6700006, E6700007, E6700027, E6700028 | the CP MINI Loader's 2ND! poll aborts on the 0xB_ window (F32-H11, E6700029); AP-16 |
| A6 | I2C0/1 (DesignWare) | `0xF1012000` SPI 216, `0xF1013000` SPI 217 | **model** (two DW_apb_i2c masters, AP-09); users `ioexp.ko`, `indctr.ko` not decoded | `i2c-designware` | E6700019 | decode the users only if a wait shows up |
| A7 | SCU (clock/reset/OCTRL/WDT_MISC) | `0xF1388000` (2 KiB live window) | **model**: per-offset decode, PLL ready, BOOTMODE read-only (the launcher's ROM-path value `0x131`, bit 6 clear [A]: the loader's DOWNLOAD gate needs bit 6 = 0, E6700027), `+0xF1C`/`+0xF20` latches, TCA ACK block `0xF10D0000`, XRESET_REQ (P0.9), live SCU seed words (AP-02) | `scu-decode`, `tca`, `xreset-req`, `scu-seed`, `scu-size-2k` | E9208, E6700002, E6700012, E6700019, E6700027 | bit 6 rising when the CP leaves its ROM monitor, not modelled [U] (E6700027) |
| A8 | PBL hwtimer ch0..3 | `0xF1042000 + 0x1000*n`, INTID 232..235 | **model** (`a6700-timer`, 4 MHz) | `hwtimer-irq`, `timer-count-reset` | E9208, E9211, E6700005 | - |
| A9 | PBL ADC | `0xF1040000..0xF1041FFF`, INTID 264/265 | **model** (completion, released `0x3FF` derived, latency [A]); key levels from `ap-keys`; live thresholds are raw 10-bit codes | `adc-complete`; `ap-keys=<file>` [param] | E9212, E9448, E6700017, E6700021 | AP-17: block unverified on the camera; 32-bit access accepted, upper half RAZ/WI (E6700021) |
| A10 | WDT (timer ch16) | `0xF1052000`, INTID 230/231 | **missing** (a hang never resets) | - | - | never needed |
| A11 | GPIO ports 0..18 | `0xF101D000 + 0x1000*n`, INTID 88..111 | **model**: port latches, port 17 drives 26 IRQ lines, key 17.18 released at reset, SIGBUS on absent ports (AP-03), live seed and ICFGR edge marking (AP-13); on the ROM path the pad levels are input levels only where the live snapshot had inputs, and the loader-programmed registers start at reset (`gpio-rom-reset`, E6700027: P18.8 at 0 [I], six other pads at 0 [A]) | `gpio-model`, `gpio-key-idle-high`, `gpio-absent-fault`, `gpio-seed-live`, `gpio-rom-reset`; `gpio-reset-high`, `ap-keys` [param] | E9212, E9448, E9619, E6700012, E6700019, E6700027 | map-B GPIO keys (ports 6/7/11/17); the six [A] pad levels (E6700027) |
| A12 | SIO ch0..2 | `0xF1005000 + 0x1000*n`, INTID 261..263 | ch0: **opt-in** `a6700-sio` link master to the Darwin machine (X1); the START no longer blocks the process, a host-side 10 s budget stops the VM as `sio-timeout` (fail-closed); ch1/ch2 **missing** | `darwin-link=<chardev>` [harness] | E6700006, E6700011, E6700022, E6700028 | bit 29 self-clearing [W] vs latch [A]; AP-16; delivery on arrival, so not deterministic while SIO traffic runs (F32-H14); Darwin underruns on XFER #2..#15 [U] (F32-H9, F32-H15) |
| A13 | LDEC (LZ77 decoder) | `0xF1055000`, INTID 224; input window `0xFC000000` [I] | **model** (port of the A6400/A6000 model) | `ldec` | R5, E9421, E9443 | - |
| A14 | Memory Stick | `0xF10D1000`, INTID 220 | **missing** | - | - | AP-16 |
| A15 | SDIF0/1, MMC | `0xF10D2000`/`0xF10D4000` INTID 212/214; `0xF10D8000` INTID 210; card detect SCU `0xF1388F44` bits 24/25 | mmc0 slot **opt-in** (`generic-sdhci` + `sd-card`, sdhci `v4-blkcnt32`; needs an `A6700_SD` image); mmc1 and SDIO **missing** | `sd-slot`, `sd-card-detect` [input-bound] | E9461, E9462 | AP-12 (waits for the Wi-Fi path decision) |
| A16 | eMMC0 (Arasan SDHCI) | `0xF10D6000`, INTID 208 | **model** (`generic-sdhci` + patched card, ADMA2-64); CMD21 HS200 tuning and the tuning block read on the live part (E6700020); ROM-boot paths opt-in | `emmc-live-regs` (tuning, UHS-I); opt-in `emmc-rom-warm`, `emmc-boot-op`, `emmc-rom-sleep`; `emmc-boot-size` [param] | E9202, E6700004, E6700010, E6700020 | host HS200 mode after tuning: kernel "HS200 mode is not enabled" (F32-H5) |
| A17 | crypt-emmc | regs `0xF10E0000`, PIO window `0xF8000000` | **stub** pass-through (plaintext image) with the window-wait model; AES-256-XTS is an opt-in stand-in for the ROM boot: STATUS bit 1 idle/ready, bit 18 output empty per read (the decrypted output drains), key words redacted from the logs (E6700020) | `crypt-window-wait`; opt-in `crypt-emmc-xts` | E9202, E6700004, E6700020 | - |
| A18 | DMA330 x2 (PL330) | `0xF1056000` SPI 80..87, `0xF1057000` SPI 113..120 | **model** (QEMU `pl330`): DMAEND MFIFO flush, dedicated abort lines INTID 144/177 (AP-04); peripheral 0 of DMA330 #1 is driven by the crypt decrypt output while the XTS model is on (E6700020, [I] wiring) | `pl330-dmaend-flush`, `pl330-abort-line`; `crypt-emmc-xts` | E9441, E9443, E6700019, E6700020 | - |
| A19 | DDRC / DDR PHY | DDRC `0xF105A000 + 0x1000*n`; PHY `0xF105E000..0xF1061FFF` | **stub** (DDRC storage; PHY on the catch-all). The AP ROM boot stops polling PHY `0xF105E400`/`0xF105F400` | - | E9202, E6700011 | DDR controller/PHY contract (NEXT_SESSION step 2) |
| A20 | USB wrapper / PHY | `ss_usb` `0xF1080000`, `phy_cr` `0xF10A0000` | **stub**; USB PHY SRAM bypass model; `phy_cr` is an opt-in stand-in | `usbphy-sram-bypass`; opt-in `usb-phy-cr` | E9283, E6700004, E6700005 | - |
| A21 | DWC3 core | `0xF10C0000`, INTID 216 | **opt-in** (`0xF10CC000` device page only) | opt-in `dwc3-gadget` | E9283, E6700010 | F26 (owner go-ahead per run); fastboot session unanswered (E6700010) |
| A22 | FUSB OTG | regs at `0xF10C0000` | **missing** (VBUS via the A11 GPIO page) | - | E9212 | never needed |
| A23 | PCIe `pcie_i` (RC) | ctrl `0xF7000000`, cfg `0xDFFC0000`, PHY `0xF11C0000` (256 KiB live), INTID 198 | **model**: DBI storage, LTSSM/link-up, unrolled iATU (AP-01), live RC capabilities (AP-07), live PHY size (AP-15); RTSTA W1C and gen3-link stand-ins default-on | `pcie-ep`, `pcie-iatu-unrolled`, `pcie-rc-caps-live`, `pcie-phy-size-256k`, `pcie-rtsta-w1c`, `pcie-link-gen3`, `pcie-phy-sram-ready` (PHY `+0x200AC` bit 2 from the SCU, stand-in [A]), `pcie-ob-aperture` (outbound `0xD8000000..0xDFFFFFFF` follows the enabled iATU regions) | E9259, E9344, E9349, E6700013, E6700019, E6700021, E6700029 | the 16 KiB PHY SRAM copy to `0xF11D8000` is not modelled [U] (E6700021); the AP PCIe state 7 waits for GPIO P17.7 (PRSNT) to read 1, polarity [U] (F32-H12, E6700029) |
| A24 | PCIe `pcie_m0/m1/c/n` | `0xF6800000`/`0xF6C00000`/`0xF7400000`/`0xF6400000` | **missing** (log-only; disabled in the DT) | - | E9417 | never needed [I] |
| A25 | PCIe eDMA channel 0 | `0xF7380000`, INTID 198 (shared) | **model** (ch 0, banks A/B, link pull and deferred done, GPL-audit fixes); `pciedma` is built into the kernel | `pciedma`, `pciedma-irq-mask`, `pciedma-strict`, `cp-link-pull`, `cp-link-pull-defer`, `cp-link-pull-slots`, `cp-link-defer-all` | E9395, E9406, E9411, E9417 | - |
| A26 | SPAcc crypto | `0xF7FC0000`, SPI 189 | **missing** for the kernel users (log-only region); ROM-boot stand-ins opt-in | opt-in `spacc-id`, `spacc-engine` | E6700004, E6700010 | kernel users (`elp*.ko`) not modelled |
| A27 | FEC | `0xF10DA000`, SPI 191 | **missing** | - | - | never needed [I] |
| A28 | eSRAM | `0xFE000000` (16 MiB) | **model** (RAM) | - | E9202 | - |
| A29 | AP mask ROM (upper page, key-scramble pad) | `0xFFFF0000` (48 KiB) | **stub** (zero page, never a guessed key); a ROM file and the ROM boot are opt-in | `ap-bootrom=FILE` [param], opt-in `ap-rom-boot`, `ap-uart-boot` [harness] | E6700002, E6700004, E6700010 | - |
| A30 | GPE0/GPE1 (2D engine) | `0xF3090000` INTID 54/55, `0xF3190000` INTID 56/57 | **model**: C-FIFO execution, S-FIFO ack, draw ops, SPC sprites and CME start; scanout tap default-on (host observation) | `gpe-execute`, `sfifo-complete`, `gpe-draw`, `gpe-draw-spc`, `display-scanout` | E9444, E9445, E9846, E6700001 | blend byte order [I]; AP-17: GPE1 unverified |
| A31 | SYSV frame clock | `0xF3402000`, INTID 69 | **model** (16.67 ms tick is a placeholder [A]) | `sysv-clock` | E9212 | AP-17: rate unverified on the camera |
| A32 | Camera front-end and media blocks | `0xF2000000..0xF5FFFFFF` | **missing** on the AP (log-only) | - | E9202 | live view |
| A33 | NIC bridge | `0xF1500000` | **missing** | - | - | [U] |
| A34 | AP side of the CP link (P17.3/P17.4 IRQ 91/92, P18.8/P18.9 doorbell) | GPIO pins of A11 | **model** + **stand-in**: link endpoint, bells (one CP bell = one P17.4 edge), latch, pulses, Icdt DMA, CP pull service | `cp-stub`, `cp-link-bell`, `cp-link-bell-latch`, `cp-link-bell-pulse`, `cp-link-bell-ch1-pin`, `cp-link-bell-line`, `cp-link-icdt-dma`, `cp-link-serve-pull`, `cp-link-serve-pull-split`; `cp-link=<chardev>` [runner]; `cp-link-snap` [harness] | E9412, E9413, E9424, E9580, E9864, E6700027 | F31-H7: the physical stage between CP P18.3 and the AP GIC input [U]; the P18.8 pad level on the ROM path is 0 [I] (E6700027); the AP-to-CP `0xB_` window (F32-H11) |
| A35 | AP-side CP stand-in (`cp-peer` reply rows; not hardware) | CP ring rows | **stand-in**: the frontier reply rows default-on (inert without their prerequisite); PROBE and lookahead rows opt-in | `cp-peer`, `cp-*-reply`, `cp-adf-*` rows; opt-in `cp-seq-probe-*`, `cp-front-key`, `cp-adf-so10` and others (classification test) | E9362, E9419, E9429, E9440 | M6: the real CP reply behind every stand-in |
| A36 | Display output (panel/EVF/HDMI) and video-plane mix | on the CP (C26, C27, C29) | **missing** on the AP (only the host-side scanout tap); composition and scanout are CP code | see C26, C27, C29 | E9480, E9481, E9882, E9883 | panel reader type `0x019CA308` [U] |
| A37 | AP key input path (A9 + A11 -> `input.ko` -> InfraInput `0x807A0020`) | Backup `0x01120000` key unit | **stand-in** input: host levels via `ap-keys` / `ap-keys-live`; front keys via the opt-in `cp-front-key` stand-in; VGRIP **missing** | `ap-keys`, `ap-keys-live` [param]; opt-in `cp-front-key` | E9448, E9451, E9452, E6700008, E6700017 | the real CP key-state producer behind `0x90280132` |
| A38 | SYSV camera V interrupt | `0xF3402000`, INTID 32 | **model** ([I] status and enable bit 8, [A] A31 tick) | `sysv-camv-irq` | E9771 | rate and phase relative to the CP [U] |
| A39 | AP CPU view of DRAM (bus view for the cores only) | DRAM at `0x4_0000_0000` (4 GiB); low alias from PA 0 below `0xD8000000` for the cores | **model** (CPU-only alias; the DMA, SPACC and `pciedma` views are unchanged); the camera's CPU-side behaviour is [A] | `ap-dram-lo-alias` | E6700024, E6700025 | the 32-bit secondary release on the real bus [A] (F32-H7, camera go-ahead) |

Kernel modules: 120 `.ko` captured; `pciedma` is built in; 8 named by `insmod_drv2` are absent and none of the absences stops
the boot ([R5](research/R5-ldec-and-missing-modules.md) section 1).

## 2. CP ("Cetus" imaging front end, AArch32, `sony-a6700-cp`)

| # | Block | Base / IRQ | Status now | Options (`=off` controls; opt-in) | Records | Open |
| --- | --- | --- | --- | --- | --- | --- |
| C1 | CPU cluster, 4 cores | `tmon_cpu=0x0F` | **model** (Cortex-A15 AArch32 by choice; secondary release via the loader mailbox + `sev`) | `cp-cores=4`, `cp-rr-slice-ns` [param] | E9231, E9432, E6700014 | MIDR never read [U] |
| C2 | GIC-400, PL011 x4 | CBAR `0xF13A0000`, `0xF1000000` | **model**; UART ch1..3 PL011 default-on. Live: the debug shell never starts, printf goes to the klog ring `0x000E0000` | `cp-uart` | E9359, E9409, E6700002, E6700016 | where `loader_nor` logs |
| C3 | CP DRAM | `cp.dram` `[0, 0x10000000)` + `cp.memcfg2..4`; live windows `0xC0000000..0xD3FFFFFF` | **model**, partly: 256 MiB block plus the overrun window, the live windows (CP-02) and `memcfg4` as Device (CP-03) | `cp-dram-window`, `cp-live-windows`, `cp-memcfg4-device` | E9358, E6700014, E6700019 | physical extent above 1 GiB [U] |
| C4 | SCU, clock `0xF5400000`, pipeline `0xF5410000`, WDT, HS/Bonobo `0xF4800000`, misc pages | listed | **stub** (plain storage) with gap models (SCU command block, HS latch, PRC ports) and SCU straps; WDT expiry not modelled | `cp-scu-cmd`, `cp-hs-latch`, `cp-prc-ports`, `cp-scu-straps`; `cp-bootmode` [param] | E9432, E6700002, E6700005 | none until a CP wait names one |
| C5 | PBL timer compare IRQ | INTID 413 | **model** | `cp-timer-irq` | E9359 | - |
| C6 | CP PCIe DMAC | `0xF6780000`, INTID 403 | **model** (contract C1..C16; CP pulls AP request bodies, split pull, DRAM write) | `cp-dmac-model`, `cp-link-peer-pull`, `cp-link-peer-pull-split`, `cp-link-dram-write` | E9239, E9422, E9424, E9465 | - |
| C7 | CP PCIe endpoint | EP side of the link | AP-side endpoint capabilities are the live ones (AP-08); the CP-side `JUMP` answer is an **opt-in** stand-in. Live: 1556:1100, one unassigned 64-bit BAR2, PCIe cap at `0x70` | opt-in `cp-pcie-ep=respond`; AP `pcie-ep-caps-live` | E9222, E6700013, E6700019, E6700029 | BAR2 size (needs a BAR write); the inbound window for the AP's writes to the `0xB_` range is not modelled (F32-H13, E6700029) |
| C8 | OctalSPI controller (to Adam) | `0xF1054000` | **model** (config idle, RDSR/RDID, PHY ready); Adam side via the opt-in `adam-stub` | `cp-ospi-model`; opt-in `adam-stub`, `cp-ospi-flash` [input-bound], `cp-ospi-nor` | E9351, E9428, E6700002 | - |
| C9 | AIF/AIC, CAMTDL, F348, RDCL ports, ZPD, VPH window | `0xF3411000..`, `0xF3480000`, `0xF5800000` | **stub** storage groups | `cp-aif-window`, `cp-aif-window2`, `cp-camtdl-window`, `cp-f348-window`, `cp-zpd-window`, `cp-vph-window` | E9228, E9245, E9247 | live view |
| C10 | CP link endpoint (ring `0x03F80000`, AP page `0x403F80000`, bell INTID 290/289) | - | **model** (WRITE/READ_REQ/READ_RESP/BELL frames; `CP_POOL` and `AP_DRAM` reads) | `cp-link` [harness]; `cp-link-snap` [harness] | E9395, E9413, E9424 | - |
| C11 | CP GPIO (`a6700-gpio` `0xF101D000`), P18.3/P18.2 bell out | port 18 pins 3/2 | **model** (bell out with latch read-back [A]) | `cp-link-bell-out` | E9410, E9412, E9864 | F31-H7 |
| C12 | CP loader exec (AArch64 EL3 stage) | `0xFE049000`; mailbox `0xFE005000` | **opt-in** (boot-mode alternative) | opt-in `cp-loader-exec`, `cp-loader` | E9222, E9432 | - |
| C13 | CP SIO (`INT_NO_SIO0..4`) | `0xF1005000..0xF100A004` | **model**: register window and divisor-timed block completion (INTID 444+ch); Bonobo peer is a default-on **stand-in** derived from the CP parser (X2) | `cp-sio-window`, `cp-sio-xfer`, `cp-sio-idle`, `cp-sio-peer-bonobo` | E9848, E9865, E9870, E9873 | F31-H31; SIO bit 29 semantics |
| C14 | CP view of the AP file service (LoadFile, DMM) | queue `0x80BD017A`, DMM qid `0x2A` | **missing** (no AP reply in any run) | - | E9409 | Adam G8 |
| C15 | CP DMA330 x2 (PL330) | `0xF1056000`/`0xF1057000`; INTID `0x138+n`/`0x159+n` | **opt-in** (alternative to the storage-only `cp-dma-window`, default-on) | opt-in `cp-dma330`; `cp-dma-window` | E9428 | other CP users of the pl330 unchecked |
| C16 | CP PBL ADC | `0xF1040000` unit 0, `0xF1041000` unit 1, INTID 452/453 | **model** (released `0x3FF` [A], continuous mode, no key injection) | `cp-adc` | E9447, E9870 | retail keymap with dial entries [U] |
| C17 | CP GPIO key/eye pins (eye sensor, panel open) | pins [U] | **missing** (pin ids need the retail Backup; lens detect is C31) | - | E9447 | - |
| C18 | CP -> AP key path | none found; EV dial pair from queue `0x00410025` | **missing** (AP server not decoded) | - | E9447 | AP-side server decode |
| C19 | CP hardware JPEG codec, 5 units | `0xF55A0000 + n*0x10000`, INTID `0x8E + n` | **model** (decode only, fail closed; encode, trim, rate != 1 refused); no recorded firmware decode yet [U] | `cp-jpeg` | E9464, E9470 | rate 2/4/8, trim, output byte order |
| C20 | CP GPE, 2 units x 2 cores | `0xF5500000`, `0xF5510000`; INTID `0x7B..0x7E` | **model** (`cp-gpe=sync`, the default: FIFO accounting + PE/SP sync completion; other commands not executed) | `cp-gpe=sync` (`off`/`fifo`) | E9502, E9503, E9507 | - |
| C21 | CP MTG sync channel `RECV` | period `0xF5410A30`, counter `0xF54115BC`, INTID `0xFB` | **model** (edge pulse per period while enabled; 27 MHz unit [A]); status bit 28 of `0xF5410800` read-side model | `cp-mtg-recv-tick`, `cp-mtg-status`; opt-in PROBE `cp-mtg-recv-period-ns` | E9550, E9551, E9607 | timing-table boot row, GIC trigger type |
| C22 | CP MTG reference V (`REF_HD`/`REF_24`) | `0xF5410008`/`0xF541000C`, INTID `0xCA`/`0xCD` | **model** ([I] period and counter, [A] free-running) | `cp-mtg-ref-tick` | E9770, E9771 | - |
| C23 | CP PBL TPU counters | `0xF100F000`, `0xF1010000` | **model** (counter reads 0 until written; identity [A]) | `cp-tpu` | E9870 | dial pulse setter |
| C24 | CP event-router unit 1 | `0xF4840000`, INTID `0x27`/`0x28` [I] | **model**, no event source | `cp-evsel-u1` | E9870 | arm paths [U] |
| C25 | CP IDT SA (seven interrupt banks) | `0xF3590000`, INTID `0x6C..0x72` | **opt-in** stand-in (null-SA job completion, fabricated) | opt-in `cp-idt-sa` | E9870 | a firmware-derived completion contract |
| C26 | CP model-less register pages | `0xF4810000`, `0xF48A0000..`, `0xF5412000`, `0xF1250000`, ... | **stub** (`cp-reg-store` plain storage); `0xF1250000` display output block status `+0x0B0` is a **model** | `cp-reg-store`, `cp-disp-latch` | E9870, E9882 | name each block when a path depends on it |
| C27 | CP VPH and unit-2 sync/timer chain | `0xF42A0000`; unit 2 `0xF4850000` | **model** (sync ISR, panel/line frame ticks, compare timers, ext window, camera V sync) | `cp-vph-sync`, `cp-vph-pnl-frame`, `cp-vph-line-frame`, `cp-vph-u2-compare`, `cp-vph-sync-frame`, `cp-vph-ext-window`, `cp-camv-sync` | E9644, E9767, E9797, E9863, E9866 | - |
| C28 | CP CetusSlvsecMphy (SLVS-EC M-PHY) | `0xF1248000`, `0xF1248100` | **missing** (plain storage; the bit-25 poll times out, non-fatal) | - | E9877 | trigger of bit 25 [U] |
| C29 | CP video output units | `0xF1246000`, `0xF1247000` | **model** (`+0x010` bit 0 ready when `(+0x000 & 3) == 3` [A]) | `cp-vout-ready` | E9883 | - |
| C30 | CP transfer-engine page | `0xF4810000` (status `+0x094`, start `+0x098`) | **stub** (`cp-reg-store`; `+0x094` reads 0, polled) | `cp-reg-store` | E9880, E9883 | F31-H37 |
| C31 | CP lens detect | P17.21, Backup `0xF90AA4`/`0xF90AA5` | **model** ([A] empty mount); LIF parks in state `0x13` with sub-state `0xB` [O] | `cp-lens-detect-open` | E9772 | - |
| C32 | CP SPI0 (PL022) slave + GPIO REQ/ACK | `0xF1017000`; REQ P17.8, ACK P18.1 | **opt-in** (boot-mode alternative; host harness `a6700_spi0_link` plays the AP master) | opt-in `cp-spi0-slave` (needs `cp-loader-exec`), `cp-spi0-link`, `cp-spi0-req`, `cp-spi0-ack` | E6700003, E6700006, E6700007, E6700027, E6700028, E6700029 | the MINI Loader runs after the AP push (E6700027, E6700028); it aborts on the 2ND! poll at `0xB_FE0B0000` (E6700029, F32-H11); the `SPI 1st` payload [U] |
| C33 | CP eFuse block and the DDR controller/PHY after it | eFuse `0xF13B8000`; DDR `0xF105E000..0xF1061FFF` | **missing** (fail-closed `UNMAPPED read 0xF13B8003`) | - | E6700003 | owner decision of E6700003: model eFuse and DDR together, fail-closed |

CP firmware services reached natively by the AP requests (no device rows): archive section 2 note (E9425).

## 3. Adam (AI unit, booted by the CP over OSPI)

Adam is modelled only from the CP side, through the opt-in `adam-stub` (no Adam code executes). Standalone with
`cp-dma330` and `adam-stub` ([A] map-A rebuild) the CP passes G2..G7 and waits at G8 (LoadFile `adam_app.bin`) (E9428).

| # | Block | Interface | Status now | Options | Records | Open |
| --- | --- | --- | --- | --- | --- | --- |
| AD1 | Adam core + INTROM + NPU | own address space (loader `0x0FEC0000`) | **opt-in** CP-side contract only | opt-in `adam-stub` | E9409, E9423, E9428 | G8 through the AP file service in the co-sim |
| AD2 | Adam boot GPIOs P8.4 / P9.7 / P9.4 | CP GPIO | **opt-in** ([A] timing) | opt-in `adam-stub` | E9398, E9423, E9428 | retail map-A producer [U] |
| AD3 | Adam register page and status word | OSPI direct window `0xD4000000 + adam` | **opt-in** (status words only from a declared [A] script) | opt-in `adam-stub`, `adam-stub-status=<path>` | E9423, E9428 | G11/G17 values are Adam's own computation [U] |
| AD4 | Adam DDR + Synopsys DDR PHY | own | **missing** | - | R1 F3 | never as a model [I] |

## 4. Aux MCUs and modules

| # | Part | Identity | Bus, side | Status now | Records | Open |
| --- | --- | --- | --- | --- | --- | --- |
| X1 | Darwin power IC, Cortex-M3 | `MB9AF004BGL` [W, high] | AP SIO ch0 | **model**: separate machine `sony-a6700-darwin` running the unmodified `darwin_core.bin`, linked by `darwin-link` (opt-in); MFS3 I2C master `darwin-mfs3-i2c` (model) with the 0x6B stand-in `darwin-i2c-0x6b` [A] (default on, ACKs writes); the MFS5 slave answers by its enable state; the power word `0x200026D4` gates AP and CP power-up (Seton, [A]) (E6700023) | R3, E6700011, E6700022, E6700023, E6700028 | the supply-enable signal the Seton gate stands for [U] (F32-H8); the 0x6B device identity [U]; TX underruns on XFER #2..#15 on the ROM path [U] (F32-H9, F32-H15); the SIO exchange is on arrival, not deterministic (F32-H14) |
| X2 | Bonobo IS/lens MCU, Renesas H8 | `R2J30503LG` [W, high] | CP SIO ch0/ch1 | **stand-in** `cp-sio-peer-bonobo` (protocol derived from the CP parser); no MCU model | R3, E9873 | F31-H31 |
| X3 | Two ST QFNs | `STPMIC0b` / `ADFAC` [U] | CP audio SIO ("Piroshki") | **missing** | R3 | never as a model [I] |
| X4 | Wi-Fi/BT module Type1DR (Murata) | Broadcom/Infineon class | AP UART3 + SDIO | **missing** | R3 | AP-12 path decision |
| X5 | I/O expander behind `ioexp.ko` | [U] | AP I2C (A6) | **missing** | R3 | [U] |

Physical controls (owner reference, 2026-12-10): no hardware path for the Photo/Video/S&Q ring is mapped; control state
during the live dumps was mode dial A, ring on Photo, power on (archive section 4).

## 5. Memory and storage

| Item | Identity | Assignment | Emulator |
| --- | --- | --- | --- |
| Micron `D8CZK` | LPDDR4X 4 GiB [W, high] | AP DRAM (`mem=4G`) [I, medium] | AP `-m 4G` default (AP-10) |
| Micron `D9XFN` | LPDDR4X 2 GiB [W, high] | CP DRAM [I, low-medium]; first GiB readable [O]; 2 GiB [U] | C3 |
| eMMC | one device, `nflasha1..30` from `partinf.conf`; Samsung 4 GB [low] | AP | 4 GiB image (A16) |
| CP SPI boot flash | a6700 part [U] (A7IV: Macronix `MX25UM51245G` [W]); layout from `pformat_config.txt` [O] | CP | constructed NOR image (`a6700-cp-exbl nor`), opt-in `cp-ospi-nor` (E6700002) |

## 6. Counts (2026-12-14, the first bold status word of each row; recount by script after a change)

| Side | model | stand-in | opt-in | stub | missing | rows |
| --- | --- | --- | --- | --- | --- | --- |
| AP (A1-A39) | 19 | 2 | 4 | 4 | 10 | 39 |
| CP (C1-C33) | 19 | 0 | 5 | 4 | 5 | 33 |
| Adam (AD1-AD4) | 0 | 0 | 3 | 0 | 1 | 4 |
| Aux (X1-X5) | 1 | 1 | 0 | 0 | 3 | 5 |
