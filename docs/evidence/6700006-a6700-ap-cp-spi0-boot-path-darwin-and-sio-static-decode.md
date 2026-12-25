# E6700006 - AP<->CP SPI0 boot path (A7IV AP loader decode vs a6700 `loader_nor`), a6700 Darwin firmware, the SIO bit-29 conflict, and doc corrections from the ILCE-7M4-RE audits

**Date:** 2026-12-13 · **Round:** ILCE-7M4-RE port completion, stream DOCS · **Type:** static decode only (capstone 5.0.7, llvm-objdump), doc corrections; no QEMU build or run, no Ghidra, no camera access, no emulator change. Claim: **C6700006** (supersedes C6700002).

Labels: [O] observed, [O-neg] searched and absent, [I] inferred, [A] chosen, [U] unknown, [W] upstream A7IV lead (not a6700 evidence even when the decode of the A7IV bytes is [O]).

## Inputs and tools

| Input | Identity | Origin |
|---|---|---|
| A7IV AP eSRAM loader `esram_0xfe040000.bin` [W] | 190,464 B, sha256 `2e37d90bc8f489db13a0319a3e7f8f1e746921c380484147b922957af3e95d74` | `artifacts/upstream/ilce-7m4-re-38edb6da/emmc_boot/` (DavidBuchanan314/ILCE-7M4-RE `38edb6da`) |
| a6700 `loader_nor.bin` | sha256 `5887ce4e6ca5fe1acdf6b675457f70e9798c61686f1d62c95190158855c96b22` (E6700002) | `artifacts/tests/a6700-nor-image/loader_nor.bin` |
| a6700 `darwin_core.bin` | 230,176 B, sha256 `e4b4b5f1767a6a77ff69a912ab66eb19e3800157c2cf07b256cc1a4cb61aad27` | update 2.00 `firmware.tar` member `0640_darwin/darwin_core.bin` (plain; `darwin.sum` size `0x38320`) |
| a6700 AP `sio.ko` | sha256 `4c691856af8c5bf1cfde4c6a998d453fad724d2fede5ae737d7933fcef1911ea`, version `2.02` | `artifacts/firmware/a6700-2.00-decrypted/nflasha1-updater/initrd/usr/kmod/sio.ko` |
| a6700 `cpapp-b.bin` | E9862/E9865/E9875 decodes re-read, not re-decoded | `artifacts/a6700-boot/cp-fw/` |
| stock Backup | `63a1f044…` (values read with stream SPI's `scripts/ldrbkup_spi.py`, `tools.research.a6700_cp_backup_overlay`) | `artifacts/a6700-boot/run/fat/Backup.bin` |

Commands: `tar xf artifacts/firmware/a6700-2.00/firmware.tar -C <notes>/docs-work 0640_darwin/darwin_core.bin 0641_darwin_sum/darwin.sum`;
capstone linear sweeps with ADRP/ADD, MOVZ/MOVK and PC-literal tracking (AArch64 for the loaders, Thumb + M-class for Darwin);
`/opt/homebrew/opt/llvm/bin/llvm-objdump -d -r sio.ko`; `python -m tools.research.a6700_binsearch consts 0x51005C [--cp]`;
`gh api repos/ma1co/fwtool.py/pulls/52` and `.../contents/devices.yml?ref=a2f77d6e`. Working notes (git-ignored, not
durable on their own): `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/{esram_spi_boot,darwin,sio_conflict}.md`,
listings in `docs-work/`. No proprietary bytes enter the repository.

## 1 A7IV AP loader: step table, SPI master, handshake and ROM-monitor push [O on W input]

- Step records `{u64 fn, u64 flags, char name[16]}`; common table `0xFE069428`: `DBG/UPD SW Read 0xFE04FB3C`, `Init InfSec`, `Init eMMC`, **`Init SPI 0xFE04FEB0`**, `DwnCom:InitCom`, `Setup PCIe`, `Wake DDR`, `DDR Log Init`, `check_sus_e`, `emmc_re_ini`, `Init FAT`, **`ld nor_ldr.img 0xFE04FF00`**, **`snd bin bootrom 0xFE050058`**, `Switch Bkup`, `Read Bkup Both`, `Load Backup CP`, `Init DbgLv`, `Init Pwr2nd`, `backup_reset`, `backup_reset CP`, `date_init`, `efuse_init`, **`get ANK mode 0xFE04FE34`**, `make boot mode`, `set boot factor`, `DATE save mem`, **`SPI 1st 0xFE04FC68`**. The On table later runs `Trans Backup CP`, `Trns CP Config`, `Trns CP Escape 0xFE050158`, …, `Jmp2 Kernel`.
- Strap byte `[ctx+0x238]` (`0xFE04FB3C`): bit 0 `DEBUG_MODE_SW` (Backup `0xF909D5/D6`), **bit 2 `SPI_BOOT_MODE` (`0xFE051B58`: GPIO port/bit from Backup `0xF90AC6/0xF90AC7`; SCU `0xF13887C4 = 0x40000`, `0xF1388908 = 0x40000`; GPIO `DIR_CLR +0x08`, `INEN_SET +0x24`, read `RDATA +0x10`)**. `XFORCE_UPDATE` `0xFE0514A4` (Backup `0xF90AFD/AFE`) vetoes the SPI steps. GPIO offsets per GPL `drivers/char/gpio-sn.h`.
- `Init SPI` = `spi_ctrl_master_init(3)` `0xFE061508`: pins from Backup `0xF909B5..BC` (SCK/SCS/TXD/RXD port, bit); SCU clksel SET `0xF1388234 = 2`, CLR `0xF1388238 = 1`; SCU `0xF13887C8 = 0xE0` [U]; PL022 `0xF1017000`: `CPSR = {0x30,0x18,0x0C,0x06}[3] = 6`, `CR0 = 0x01CF` (16-bit, SPO 1, SPH 1, SCR 1), `CR1 = 0` then `|= SSE`; GPIO `PORTSEL_CLR +0x38` for the four pins, `INEN_SET` for RXD. SCK = 16 MHz if SSPCLK is 192 MHz [I, upstream `scu.h`/`cetus.c`].
- GPIO handshake master `0xFE060E4C`: REQ = Backup `0xF909CF/D0` (output idling high: `WDATA_SET`, `PORTSEL_SET`, `DIR_SET`), ACK = `0xF909D1/D2` (input). Receive `0xFE061694`: wait ACK high, REQ low, wait ACK low, read 16-byte blocks while ACK low or RX FIFO not empty, REQ high; timeout `0x2DC6C0` ticks. Messages: 8-byte header + payload; `response_id 0x81` = OK.
- **`SPI 1st`** (`_spi_comm_1st 0xFE061E80`, skipped only under `XFORCE_UPDATE`): sends a 0xC0-byte "init com" block (`+0xBC` = Backup `0x51003A`, `+0xBD` = Backup `0x510055`) as an 8-byte header + 0x60-byte payload, expects 0x81.
- **ROM-monitor push**, only when strap bit 2 is set and `XFORCE_UPDATE` clear: `ld nor_ldr.img` mounts partition 8 (`Mount Updater Partition[%d]`), reads `\nor_ldr.img` to `0xFE300000`, optional `\nor_ldr.bin` over `+0x9000`; `snd bin bootrom` (`0xFE061DC0`) first spins until AP SCU `0xF1388F10` bit 5 = 1 and bit 6 = 0 (no timeout), then DOWNLOAD `0x21` (`{0x21, 1, 0, size, dst 0xFE040000, count size/2}`, data in acknowledged 16-byte frames, response `0x81`) and ENTRY `0x13` at `0xFE049000`. Words: ready `0xC3` tags `0x10`/`0x11`, ack `0x3A` tag `0x2n`, response tag `0x3n`, `0xFFFF` filler (`spi_read_to_bootrom 0xFE061CD0`). Equal to upstream `cetus.c` framing [W]. [O-neg, MOVZ/MOVK scan] no write to AP SCU `+0xF1C`/`+0xF20` in this loader.
- Darwin primitive `0xFE04DD3C` (SIO): see section 5.

## 2 a6700 `loader_nor`: the two tables and the handshake slave [O]

- `0xFE058690..0xFE058750`: `SPI_BOOT_MODE = (LdrBkup 0x51005C == 2) || (CP BOOTMODE 0xF1388F10 bit 2)` (bit read `0xFE053B94`; a failed `0x51005C` read counts as 1), logged `LDR:SPI_BOOT_MODE:%d[bk=%d][sw=%d]`; clear -> table A `0xFE05FA20`, set -> table B `0xFE05FBC0`.
- Table A: `Init SPI 0xFE052E1C` (`spi_ctrl_slave_init` + `spi_handshake_gpio_slave_init`, `0xFE059DD8`), `SPI 1st 0xFE052CFC` (flags 1), `Init OSPI-NOR`, `Setup PCIe`, `Wake DDR`, …. Table B: `PCIe 1st 0xFE052B70`, `Wake DDR`, `PCIe Clear Sig`, `Notify 2ndReady`, … (no SPI, no OSPI-NOR init).
- `SPI 1st` calls `0xFE05A518` (`spi_response_combined_init_comm`), which receives a 0xC0-byte block and stores its `+0xBC`/`+0xBD` to `[ctx+0x1F4]`/`[ctx+0x1F5]`: the slave side of the AP loader's `SPI 1st` [I, structure match of a W and an O input].
- CP SCU accesses: `+0xF1C = 0` before `SEQ_E:Assert Cetus error request` (`0xFE055FA4`); `+0xF20` bit 0 read before OSPI init (`0xFE04F794`); `+0xF18` pulsed 0/1 (`0xFE05839C`, [U]). The A7IV AP loader logs `SEQ_E:Detect Cetus error request` when AP BOOTMODE bit 5 is clear (`0xFE06072C`) [W]; [I] CP `+0xF1C` drives a line the AP reads as BOOTMODE bit 5.
- `ADJUST_BOOTMODE` is Backup `0x510058` on both loaders (1 `COLD_BOOT`, 2 `SSBI_BOOT`; AP `0xFE05CD34`, CP `0xFE057E44`); `0x51005C` is a different id whose name is [U] (stream SPI's script labels it `ADJUST_BOOTMODE`, which is wrong). `a6700_binsearch consts 0x51005C`: no construction site in cpapp or the AP tree; two cpapp literals are coincidental u16 table data [O].

## 3 Boot path: E6700002's conclusion qualified [I]

- Table B is the loader's "pushed over SPI" path (BOOTMODE bit 2 is the Cetus ROM's SPI-monitor select, E6700002 §1), table A the NOR cold-boot path whose `SPI 1st` is a loader-to-loader GPIO handshake, not the ROM monitor.
- a6700 facts from E6700007 (stream DECRYPT): stock Backup `0x4B0003 = 2` (`MP_EMMC_CP_NONE`), `0x51005C = 2` in both maps (also read here), `nor_ldr.img` in the live `nflasha8`, the updater's `spicom.elf` ROM-monitor master and `ud_spicom_boot.elf` (AP SCU `+0xF1C`/`+0xF20`).
- Reading: the a6700 CP is pushed by the AP through the ROM monitor at every cold boot and runs table B; table A is the NOR-boot configuration of boards with a CP NOR (`MP_EMMC_CP_NOR`) [I]. E6700002's conclusion (CP boots from the AP over SPI, ROM monitor) stands; its reason does not: its table-B fault came from an EXBL NOR boot with `bk = 2` and BOOTMODE bit 2 = 0, a combination the camera does not use [I], so "real hardware faults the same way" does not follow.
- Open [U]: whether `PCIe 1st` faults on the real pushed path (the monitor stages the whole `nor_ldr.img` at `0xFE040000`); whether the AP loader's `SPI 1st` runs on the push path (CP table B has none); the a6700 strap pin (boot0 not captured).

## 4 a6700 Darwin firmware `darwin_core.bin` [O static]

- ARMv7-M Thumb-2 (udiv, ubfx, cbz, tbb; no FPU): Cortex-M3 [I]. **Linked at `0x00004200`** (419 of 903 Thumb pointers land on a `push` at that base; next best 30; base 0: 11); the "Boo" block below `0x4200` is not in the file (banner `Start Darwin :Boo=%d.%d.%d.%d/Core=%d.%d.%d.%d`); tag `DWN_VER0.5.1.11`.
- Vectors (flash `0x4200`): SP `0x200026D0`, Reset `0x45ED`, NMI `0x45F5`, HardFault `0x4609`, MemManage `0x4613`, BusFault `0x461D`, UsageFault `0x4627`, SVCall `0x454D` and PendSV `0x4577` (RTOS context save through `[0x20002714]`), SysTick and IRQs default `0x7227`; a second handler list at flash `0x42FC` [U use].
- Peripheral bases (FM3 names [I]): Flash I/F `0x40000000`, CRG `0x40010000`, **HW WDT `0x40011000`**, dual timer `0x40015000`, `0x40023000` [U], base timer `0x40025000+`, ADC `0x40027000/0x40027100`, CR trim `0x4002E000`, ext. IRQ `0x40030000`, IRQ batch read `0x40031000`, GPIO `0x40033000`, LVD/deep standby `0x40035000`, **MFS `0x40038100/300/400/500`** (ch1/3/4/5), **CRC `0x40039000`**, RTC `0x4003B000`, `0x4003E000` [U], DMAC `0x40060000`, NVIC, SCB (ICSR, AIRCR, SCR, SHPR3). Power-off/reset at `0x52F4`: SLEEPDEEP, deep-standby control, `WFI`, AIRCR `0x05FA0004`.
- **Watchdogs:** HW WDT unlock `+0xC00 = 0x1ACCE551`/`~`, stop `0x6830` (`+0x08 = 0`, called after every received AP command), start `0x685C` (`+0x00 = n*99999`), clear `0x68B8` (`+0x0C = 0xFF, 0`). **VWDT:** four byte counters at **`0x2000270C`** (A7IV upstream `0x200026FC` [W]), `0xFF` = off; arm `0x68D4`, disarm `0x68F0`, tick `0x690A` (called every 100000 time units from `0x9DAE`, expiry -> `0x8B8A`, power-off path); channel 0 reload byte **`[0x2000003C]`** (same as upstream).
- **AP link ("InitCom" `0x4D0E`):** one 0x80-byte frame per exchange through SIO (`0xB404` init, `0xBA04` transfer, channel table at flash `0x39628`, stride `0x4C`; InitCom uses entry 1 = MFS ch5 `0x40038500`), CRC from the hardware CRC unit over bytes 0..`0x7D` against u16 `+0x7E`; commands `0x11` (state), `0x12` (write to `0x20000000+off`, `off % 0x78 == 0`, dirty bitmap `0x200026E2`), `0x13` (flags), `0x16` (read `len & 0x7F <= 0x78`; RAM range `[0x20000000, 0x20004000)` checked **only when length bit 7 is set**, otherwise any address); replies `0x10` (status) or `0x16`. Confirms upstream `darwin.h` on a6700 firmware, with the bit-7 range check as a refinement.

## 5 SIO `+0x00` bit 29 / `+0x10` bit 24 [O / W / I]

- A7IV AP loader Darwin primitive `0xFE04DD3C` [W]: `+0x10 = 0x01000000`, `+0x14/+0x18` rate, `+0x00 = 0xD8000000`, `+0x04 = 0x30000000`, XCS low (GPIO `WDATA_CLR`), `+0x08 = 0`, `+0x0C = 0x7F000000`, TX to `+0x100`, `+0x00 |= bit 29`, **poll until bit 29 reads 0** (0x10000 tries, else error 3), RX from `+0x100`, XCS high, `+0x00 = 0xC0000000`, clear bit 29, `+0x10 = 0`. So the A7IV AP SIO clears bit 29 by itself at block end while `+0x10` bit 24 is set [I, strong].
- a6700 AP `sio.ko` [O] (first identified a6700 AP SIO user; updater initrd only, [O-neg] elsewhere by file name): open `+0x00 = 0xD0000000`, `+0x10 = 0`, `+0x04 = 0x30000000`; prepare refuses with -EBUSY while bit 29 is set, `+0x0C = (len-1)<<24`; master start `+0x10 = 0x01000000`, `+0x04 = 0x30000000|mode<<24`, `+0x14/+0x18` divisor, `+0x00 = 0x28000000|arg<<24`; IRQ handler (`.text+0x298`) writes `+0x00 = (old & 0x15000000) | 0xC0000000`, clearing bit 29 itself, keeps bit 25 as error status, then a tasklet copies `+0x100`; no poll.
- a6700 CP (E9865): ISR treats "bit 29 still set" as done and calls the stop; the callback ignores the status.
- Reading [I]: `+0x10` bit 24 as an interrupt enable fits all three; a self-clearing bit 29 is required by the A7IV polled client and tolerated by both a6700 drivers, while the `cp-sio-xfer` latch is [A] and would hang a polled client. Not decided for the CP: whether the final callback status `[ctx+1]` depends on the ISR's bit-29 branch is [U] (static next step). The a6700 AP loader is not captured.

## 6 Doc corrections made in this round

- INVENTORY A5 (SPI0 is the CP link; was "never [I]"), A12 (`sio.ko`), X1 (Darwin firmware facts).
- E6700002: dated correction block and inline mark on section 3; "default path unchanged" / "Defaults unchanged" marked wrong (the change added default-on `scu-decode`, `tca`, `xreset-req`, `cp-uart`). Claim C6700002 retracted, superseded by C6700006.
- PUBLIC_SOURCES_SURVEY §8.3 (codename "cetus" observed on the a6700 in `loader_nor`; "Adam" is the AI unit on the CP's OSPI bus, C1153), §8.7 (the serial backdoor is in the AP/Mira ROM; Cetus has its ROM SPI-monitor mode), §8.9 item 1 (PR #52 head `a2f77d6e`, open, has no ILCE-6700 entry in `devices.yml`; only ILCE-7M4 `0x01030081` and ZV-1F [O, `gh api`]), §8.10 (fastboot payload headers were ported into default-on AP models; boot-path qualification).
- RELATED_REPOSITORIES: the owner's 2026-12-13 exception to "a6700 addresses need a local observation before a default-on model" for the E6700002/E6700005 [W] models, with their `=off` controls.
- A6700_SESSION_SETUP §3.4 and NEXT_SESSION (new section "CP boot track: AP<->CP SPI0 link").

## Assumptions, failures, repeatability

- [A] FM3 peripheral naming for Darwin; the A7IV AP loader stands in for the uncaptured a6700 AP loader (every section 1 and 5 fact is [W]).
- First draft of section 3 concluded the opposite (table A + handshake as the a6700 normal path); it was revised before filing after reading the E6700007 notes (`MP_EMMC_CP_NONE`). The working note was revised the same way; this paragraph is the record of the failed first reading.
- Static results are deterministic for the hashed inputs. The Darwin base `0x4200` is a statistical fit, consistent with every code address used above.

## Next boundary

The AP<->CP SPI0 link (emulator streams SPI/BOOT): AP PL022 master, slave-capable CP PL022, AP SCU `+0xF1C`/`+0xF20` coupling to CP reset and BOOTMODE bit 2, the ROM-monitor protocol first, then table B's `PCIe 1st` on a pushed image. Static next steps: the `[ctx+1]` reader in cpapp (SIO), the a6700 `SPI_BOOT_MODE` strap (needs the a6700 boot0, BLOCKED on an owner go-ahead).
