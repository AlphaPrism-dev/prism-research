# E0790 — ILCE-7M3 4.04 in QEMU `sony-a7m3`: PCIe link-up, the av-cam DFE DDR3 polling stall, and opt-in FE-DMAC / DDR models

Date: 2026-11-29. Offline only: QEMU on a macOS host, boot inputs built from the public 4.04
updater package. No camera, USB device, SD card or service mode was involved.

## 0. What changes, in one paragraph

The packaged ILCE-7M3 4.04 boot on the `sony-a7m3` machine gains five opt-in machine options,
all default off. `pcie-linkup`, `pcie-rootport` and `pcie-card-reader` get the kernel past
`pcie_ctl_start` and give `mmc_drv` its O2 Micro `1217:8520` reader. `fe-dmac-poll` and
`dfe-ddr-ready` remove a stall that hit about half of all boots, whatever the PCIe options.
av-cam's "DFE DDR3 Init" polls registers that no model answered. When that spin landed on
CPU 0 it starved the eMMC IRQ thread, and storage I/O and the console stopped. With all five
options, 3/3 boots pass `DMP_2D_Initialize` with no kernel BUG or Oops, `mmc_drv` removes the
empty reader cleanly at 12.8 s, and the guest goes idle (observed to at least 69 s of guest
time). With `pcie-linkup` alone, 6/6 boots reach the known `RC not found` BUG (11.4–12.9 s) in
about 60 s of wall time, not the earlier 5 minutes.

## 1. Inputs and tools

| item | value |
| --- | --- |
| host | macOS 27.2.1 (arm64), Apple Silicon |
| QEMU | v11.1.3 (`005c61c0…`, pinned by `setup-qemu.sh`) + `patches/qemu-v11.1.3-sony-a6400.patch` + `qemu-overlay/`, `--target-list=arm-softmmu --enable-sdl --disable-werror` |
| repository base | `main` `21ac1d48` |
| boot inputs | built locally from the 4.04 package with `tools.research.qemu_packaged_inputs` (sub-micro frames skipped: the a6400 WBI addresses fail the CRC on this body). Not tracked, not published |
| kernel | `vmlinux.bin` `175df4fc…` (the image of [E0482](0482-three-stubs-gain-sourced-values.md) and [E0789 (ILCE-7M3 host USB identity)](0789-ilce-7m3-host-usb-identity-and-pmbp-lun.md)) |
| `av-cam.bin` | 18,449,784 bytes, SHA-256 `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7`, ORIL loaded at PA `0x035C6000` (VA `0x635C6000`) |
| `libObj.so` | from the package's `nflasha15` |
| observer | `emulators/qemu-a6400/tools/tcg_trace.c` built on macOS with `cc -O2 -Wall -Wextra -Wno-unused-parameter -fPIC -shared -undefined dynamic_lookup` against QEMU's `include/plugins` (the repository's `-Werror` gcc build does not run on this host); QEMU `-trace gic_set_irq,gic_dist_write,gic_acknowledge_irq,sdhci_*` |

Base command (from `emulators/qemu-a6400`):

```sh
MACHINE_NAME=sony-a7m3 A6400_PACKAGED_DATA_DIR=<inputs> RUN_DIR=<new dir> \
SUBMICRO_PAGE= ULOGIO= CRCDC_MODEL=1 PCIE_LINKUP=1 \
[PCIE_ROOTPORT=1 [PCIE_CARD_READER=1]] [FE_DMAC_POLL=1] [DFE_DDR_READY=1] \
TIMEOUT=<s> bash run.sh < /dev/null
```

`run.sh` keeps its default `-icount shift=0,sleep=on`. The guest runs about ten times slower
than wall time on this host (`DMP_2D_Initialize` about 15–45 s of wall time), so boots shorter
than about 120 s of wall time, or several boots run in parallel, cannot show whether a boot
stalled.

## 2. PCIe options (`pcie-linkup`, `pcie-rootport`, `pcie-card-reader`)

The contracts are recorded in the `sony_a6400.c` comment block above `CXD90045_PCIE0_DBI`. In
short:

- The a7 III `kemco.txt` enables both PCIe channels. `pcie_ctl_start` (`0x60122b24`) polls
  ctrl `+0x000` bit 30 at DBI + `0x20000` (`0xF0140000` / `0xF0180000`) and then BUG()s at
  `pcie_ctl.c:428`. Without `pcie-linkup` the boot oopses at 0.89 s.
- With `pcie-linkup` alone, LIRO loads av-cam, `entry_main` returns and im.elf reaches
  `DMP_2D_Initialize : 0`. Then `mmc_stop_pci` → `pcie_root_ctrl` BUG()s at `pcie.c:841`
  ("RC not found") at about 11.35 s, the boundary the ILCE-7C bring-up documents.
- `pcie-rootport` adds the qemu-a7c root-port header (slot 2 hot-plug). `pcie-card-reader`
  adds the qemu-a7c O2 Micro endpoint. `/usr/kmod/mmc_drv.ko` of this body lists `1217:8520`,
  and `f_pcie2_dme_map_irq` (`0x60121470`) maps channel 1 INTA to GIC 240. `mmc_drv` probes
  the reader (`mmc_pci_probe_cb(1)`, `mmcd_init_for_pci`).

## 3. The stall: av-cam polling on CPU 0 starves the eMMC IRQ thread

### 3.1 It is a race, not the card reader

Identical command lines gave different outcomes. The table counts boots of at least 120 s of
wall time. Boots of 60 s run six at a time were too short to decide and are not counted.

| options | observer-free: DMP / stalled | with GIC trace or TCG plugin: DMP / stalled |
| --- | --- | --- |
| `pcie-linkup` | 2 / 1 | 5 / 5 |
| `+ pcie-rootport` | 0 / 1 (5 min) | 1 / 0 |
| `+ pcie-card-reader` | 0 / 1 (5 min) | — |

A stalled boot prints `subsys_request_irq: IRQ150 is occupied by cxd900x0-uart` at about
0.78 s and then nothing from user space. The console shell no longer runs `cat`. Every 6 s of
guest time `AL_SDHCI_EMMC … irq_handler didn't work in a time while command already completed`
appears. An earlier record of "im.elf silent after 0.79 s with the card reader" is this race.
It is not a card-reader effect.

### 3.2 Mechanism (QEMU GIC/SDHCI trace)

The eMMC interrupt is GIC 227 (SPI 195). It is level-triggered: `GICD_ICFGR14` is written
`0x0000A000`, which leaves bits 7:6 for 227 clear. Each cycle is the same: the SDHCI raises
227, CPU 0 acknowledges it, the hard handler disables it (`GICD_ICENABLER7` `0x19C` bit 3),
and the IRQ thread re-enables it (`GICD_ISENABLER7` `0x11C` bit 3). In a stalled boot the last
disable has no matching re-enable, and the line stays high. Every rise of 227 was acknowledged
(3,961/3,961), so the GIC and SDHCI models behave. The eMMC IRQ thread never runs.

### 3.3 Who holds CPU 0

`tcg_trace` rings (4,096 translation blocks, kernel VA range) were dumped at the end of three
traced boots. In every boot one CPU runs a single av-cam loop at `0x63CE8C3E..0x63CE8CE8`. It ran
on **CPU 0 in the stalled boot and on CPU 2 in both boots that reached DMP**. The loop is
`0x63CE8CCA`, the poll of av-cam's Front-End DMAC dispatcher (§4). A probe showed one call
with channel 5, reading `0xFC01D064` = `0x08000000` forever. [inference: the RT av-cam thread
on CPU 0 starves the eMMC IRQ thread that GIC 227 targets on CPU 0. Thread priorities were not
read.]

## 4. Contracts read in `av-cam.bin`

### 4.1 Front-End DMAC (`0xFC01D000`)

The dispatcher is `0x637AB50C(ch, desc, cb, cb_arg, flags)`. Per channel the registers sit at
`0xFC01D000 + ch * 0x10`:

| offset | use |
| --- | --- |
| `+0x10` | control. A start is refused while bit 31 is set (error 8). Cleared, then written `0xA0800000 \| (desc[8] / 4 - 1)` |
| `+0x14` | config / status. Cleared, then `flags \| 0x08000000`, with `\| 0x00180000` when a callback is given |
| `+0x18` / `+0x1C` | source `desc[0]` / destination `desc[4]`; `desc[8]` is the byte length, non-zero and a multiple of 4 (error 0x10 otherwise) |
| `0xFC01D000` | written `0x80000000` before each start |

Channels above 4 are accepted only without a callback (error 0x11). Without a callback the
dispatcher tail-calls `0x63CE8CCA`, which has no timeout. That loop returns 8 at once when
`+0x14 & 0x00180000`, and otherwise reads `+0x14` until a bit of `0x00070000` is set. It then
clears `+0x10` and `+0x14` and returns classifier `0x63CE8C6A` of the status: `(+0x14 >> 16) & 7`
of 5 → 0 (success); 1, 2, 3, 4 and 7 are returned as codes; 6 → `0xFF`.

The register layout matches the a6400 `cxd90045_fe.c` FE-DMAC (ctrl/cfg/src/dst, `0x180000` =
IRQ mode). That model has channels 0–4 only, signals completion only by clearing ctrl bits,
and on `sony-a7m3` exists only with `still-capture` / `movie-codec-hle`.

### 4.2 The only call: an indirect register read

The probe at the dispatcher gave `ch = 5`, `desc = {0x0101C0E8, 0x0103BFF0, 4}`, `cb = 0`,
`flags = 0`, called from `0x637A67B8`. That function adds `0x05000000` to its address argument
(`0xFC01C0E8` → `0x0101C0E8`, FE-local window `0x01000000..0x011FFFFF` = `0xFC000000..0xFC1FFFFF`),
copies one word by channel 5 to `0x0103BFF0`, and on status 0 returns `*(0xFC03BFF0)`.

### 4.3 "DFE DDR3 Init" (`0x637A7100..0x637A7420`)

| poll | register | waits for | call sites |
| --- | --- | --- | --- |
| `pollingWait_Denali_0E8` (`0x637A6840`, id, mask) | `0xFC01C0E8` via §4.2 | `(value & mask) != 0`: id 0 mask `0x8`, ids 1/2/3 mask `0x10000` | 4 |
| `pollingWait_DdyPhy_F20` (`0x637A6884`, id) | `0xFC02CF20`, direct `ldr` | bit 0 **clear** (`tst #1` / `beq` exit); the init writes 1 there first | 8 |

Both time out after 2,000,001 ticks of `0xF3C30000 + 0xE0`. That counter is the evsel 1 MHz
counter and is modelled, so each unanswered poll spins on one CPU for 2 s of guest time and
prints `polling timeout` to av-cam's log. The qemu-a7c bring-up models the same Denali block
(`a7c_denali_read`, +0x0E8 bit 16). There the CPU reads it directly at `0x637A51C4`; this body
reads it through the FE-DMAC.

## 5. New opt-in options

- **`fe-dmac-poll=on`** (`FE_DMAC_POLL=1`) maps `cxd90045.fe-dmac-poll` at `0xFC01D000`
  (256 B, priority −400, channels 0–5). It handles a start without IRQ mode whose source and
  destination both lie in the FE-local window. The words are copied synchronously, ctrl
  bit 31 is cleared and status 5 is set in `+0x14`. Every other start (IRQ mode, other
  addresses) is logged as `LOG_UNIMP` and left busy. It is refused together with
  `still-capture` / `movie-codec-hle`.
- **`dfe-ddr-ready=on`** (`DFE_DDR_READY=1`) maps `cxd90045.dfe-denali` at `0xFC01C000` (4 KiB)
  and `cxd90045.dfe-ddyphy` at `0xFC02CF00` (256 B), both plain storage at priority −400.
  `+0x0E8` reads with bits 16 and 3 set, and `+0x20` reads with bit 0 clear.

### Assumptions

- The FE-DMAC copy is synchronous, and status 5 is the hardware's success code. Both are
  inferred from the classifier, not from a camera register trace.
- The Denali and PHY flags never change. The DFE DRAM behind them is not modelled, so
  anything that depends on its contents is the next stop.

### Failure kept on record

The first `dfe-ddr-ready` build set `0xFC02CF20` bit 0 instead of clearing it. With it, 3/4
boots reached DMP, but a `vmem` watch showed 32,656,557 reads of `0x1` at `0x63CE60D0`, and
`0x637A688E..0x637A689E` was still the hot loop. The loop exits on bit 0 clear, and the model
was corrected.

## 6. Results (observer-free, all on the rebased tree unless noted)

| options | boots | result |
| --- | --- | --- |
| `pcie-linkup` + `fe-dmac-poll` | 4 | 1/4 DMP. The channel 5 poll returns (probe: 7 entries, 7 exits), but av-cam then spins in `pollingWait_DdyPhy_F20` on CPU 0 |
| `pcie-linkup` + both | 6 (pre-rebase) | **6/6 DMP**; `RC not found` BUG at 11.4–12.9 s, about 56–66 s of wall time |
| `pcie-linkup` + `pcie-rootport` + `pcie-card-reader` + both | 3 (pre-rebase) | **3/3 DMP**, no BUG or Oops. At 12.8 s `[MMC_DRIVER] callback mmc_pci_remove_cb(1)`, then idle with periodic eMMC tuning warnings to ≥ 69 s |
| post-rebase check | 2 + 2 | see §6.1 |

### 6.1 Post-rebase check

Two boots per configuration on base `21ac1d48` (the later rebase onto `e888e0ba` merged `sony_a6400.c` without conflict and was re-checked the same way): `pcie-linkup` + both reached DMP and
`RC not found` in 2/2; the card-reader configuration with both reached DMP in 2/2 with no BUG.

Full suite on this host: 2,943 tests, 18 failures and 1 error, the same set that fails on
`main` without these changes. They are host failures: no a6000 machine in this QEMU tree, the
`-Werror` gcc plugin build, and QEMU qtests. `tools.research.ci_check`: 6/6 PASS. All five options
default off, and without them the machine is unchanged by construction.

## 7. Observation, inference and limits

- **Observed:** outcome counts, GIC/SDHCI event sequences, ring and probe contents, serial logs.
  The stall claim is confirmed without an observer (§3.1). The traces were taken separately.
- **Static:** the av-cam contracts in §4 are read from the disassembly of the identity-matched
  `av-cam.bin`.
- **Inferred:** the CPU-0 starvation mechanism (§3.3) and the meaning of status 5.
- **Not done:** no camera register trace, no thread-priority read, no DFE DRAM model. The idle
  state after `mmc_pci_remove_cb` was not analysed.

## 8. Next boundary

With all five options the guest is idle after DMP, stella, wlan and the reader removal. The
likely wait is the sub-micro power state, whose frames were skipped because the a6400 WBI
addresses fail the CRC on this body. The ILCE-7C emulator stops at "power switch OFF" for the
same reason. Next: find which im.elf thread waits and on what, then locate the a7 III WBI
sub-micro frames.
