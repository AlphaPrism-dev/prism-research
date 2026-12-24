# E6700003 - AP<->CP SPI0 link: `loader_nor` SPI0/GPIO handshake decoded, slave-capable PL022 (`a6700-spi0`), AP master and SCU CP_RESET/CP_BOOTMODE coupling, host ROM-monitor harness `a6700_spi0_link`; the pushed CP image stops fail-closed at the eFuse block `0xF13B8000`

**Date:** 2026-12-13 · **Round:** E6700003 (stream SPI of the ILCE-7M4-RE port, id reserved by the coordinator) · **Type:** static decode (capstone 5.0.7), a new opt-in device and options in the emulators worktree `emulators-wt-spi` (branch `ilce7m4re/spi` off `fe65c70`, uncommitted), a new host tool with unit tests in this repository, one private build and bounded observer-free CP runs. No camera, USB, serial or flash access. Claim: **C6700003**.

Labels: [O] observed, [O-neg] searched and absent, [I] inferred, [A] chosen or assumed, [U] unknown, [W] upstream A7IV lead (DavidBuchanan314/ILCE-7M4-RE `38edb6da`), not a6700 evidence.

**Integration status:** pending. The machine code sits in the worktree branch `ilce7m4re/spi`; the `emulators` main checkout was still at `fe65c70` when this record was filed, and stream MERGE's `merge_report.md` did not exist yet. Option names below are the names the worktree code accepts.

**Integration status (updated 2026-12-13):** merged into the emulators working tree (uncommitted), `ilce7m4re-audit-20261213/merge_report.md`. Stream MERGE applied the FIX, WEBUI, SPI and BOOT patches (in that order) to the working tree of the `emulators` main checkout (still at `fe65c70`, nothing committed) and built `$A6700_QEMU_BUILD/merged/qemu-11.1.4/build/qemu-system-aarch64` (sha256 `513cd932…95de2`); every stream control was reproduced on it (mg-ctl 145,058,138; mg-fix 11,356,163,527; mg-cpctl; mg-wu; mg-spi2; mg-rom11; mg-xts2). For this record: `mg-spi2` reaches the same fail-closed stop (`UNMAPPED read 0xF13B8003`, PC `0xfe04411c`) and `mg-cpctl` equals the CP ROM NOR control. Merge decision: `cp-spi0-link` now needs `cp-scu-straps=on`, and the AP `spi0-link` forwards CP_RESET only with `scu-decode=on`. The status line above is kept as filed.

Working notes (git-ignored, not durable on their own): `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/spi0_handshake.md` (full decode, sections 1-11), `record_spi.md` (the stream's draft of this record), run scripts `scripts/{regress,cpctl,run1,run2}.sh`, decode scripts `scripts/{ldr,ldrbkup_spi,stig_ops,mis_script}.py`. No firmware byte, ROM byte or key is in this record.

## 1 Inputs and tools

| Input | Identity | Label |
|---|---|---|
| `artifacts/tests/a6700-nor-image/loader_nor.bin` (a6700 2.00 `0750_nor_loader/loader_nor.tar`, VA `0xFE049000`) | sha256 `5887ce4e6ca5fe1acdf6b675457f70e9798c61686f1d62c95190158855c96b22` | [O] |
| Stock Backup `artifacts/a6700-boot/run/fat/Backup.bin`; LdrBkupList from `firmware.tar` | sha256 `63a1f044…5823` | [O] |
| Live `nor_ldr.img` (`artifacts/firmware/a6700-2.00-decrypted/cp-data-live/nor_ldr.img`, 417,792 B) | sha256 `7113dc4eae1bce65779e45d14c57a153c0260d29e3b778ff0be9afda278bfc09` (E6700007) | [O] |
| `artifacts/a6700-boot/cp-fw/loader_spi.bin` (39,184 B) | sha256 `314d372d0d2b9883c3b9dc04b40389edb3100e6d5ef529633cc427c3d0cab72e` | [O] |
| a6700 AP eMMC loader: `nflashaB0` live capture (E6700009), decrypted offline with `a6700-emmc boot0` and the A7IV Mira pad | boot0 sha256 `bc3f8b82…735d`; decrypted image sha256 `9ad6bc5822a1a22e600e20a3b7b1dc42ffbfc9f7f9d90f7f3717b994c24d5ccf` | [O] bytes, [A] pad |
| A7IV AP eSRAM loader `esram_0xfe040000.bin` (master side of the handshake) | sha256 `2e37d90b…5d74` | [W] |
| A7IV Cetus ROM `bootrom/CXD90058_Cetus_0xFFFF0000.bin` | sha256 `27a06e28…2b89` | [W] |
| Upstream `payloads/fastboot/src/cetus.c`, `cetus/src/{spi,monitor}.c` | `38edb6da` | [W] |
| Constructed NOR image `spi-inputs/nor-LdrBkup-mapB-51005C0.bin` (LdrBkup map B with `0x51005C` set to 0 so `loader_nor` takes table A) | sha256 `499367ded9d7c3e3715378de6327169cf97106e24cf71ca3d07bef693c789b1b` (LdrBkup `5ca1f90d…4157`) | [A] constructed |
| Control NOR image `spi-inputs/nor-LdrBkup-mapB.bin` (byte-identical to E6700002's `cp-nor.bin`) | sha256 `eb53bfa13136585313cefa266720bebc06729db5931559e7695ce8f9336092db` (LdrBkup `c5e78e17…99a6`) | [O] |

Tools: capstone 5.0.7 sweeps (scripts above); `tools/native/a6700-cp-exbl` 0.2.0 (`nor`); `python -m tools.research.a6700_cp_backup_overlay make-ldrbkup`; new `tools/research/a6700_spi0_link.py` (sha256 at filing `84c5c4274cdfee03e5ed4121b0a2114e101478977a331c2e2453aec16efb8e22`) and `tests/test_a6700_spi0_link.py` (`332bafc6f0e62a2446cab542d6c3581dec6e905e650b9a13a6a6fd017eb68fc4`). Upstream and stream inputs: stream DECRYPT's `ap_spi0_user.md` (E6700007: the a6700 AP SPI0 master is the updater's `spicom.elf` + `ud_spicom_boot.elf`); stream DOCS's correction (E6700006: Backup id `0x51005C` is unnamed; `ADJUST_BOOTMODE` is `0x510058`).

## 2 Static decode [O unless labelled]

- The handshake sits only in `loader_nor` table A (`0xFE05FA20`: `Init SPI 0xFE052E1C`, `SPI 1st 0xFE052CFC`), chosen when `SPI_BOOT_MODE` = (`0x51005C` == 2) | (CP BOOTMODE `0xF1388F10` bit 2) is 0. The stock Backup holds `0x51005C` = 2 in both maps -> table B (`PCIe 1st`), as the E6700002 runs `rom6`/`rom7` saw.
- **Correction of E6700002:** its `-310` (`-0x136`) is the `Init SPI` step's own error (`0xFE052E50`): `spi_slave_init` failed because the empty BKSB bank lacked the pin ids. A REQ-assert timeout gives `-407` (`-0x197`). The audit's "[I] -310 is the REQ-assert timeout" is refuted.
- PL022 slave programming: CR0 `0x01CF` (16-bit, SPO = SPH = 1), CPSR 6 (frequency index 3), CR1 `4` then `|2` (MS, SSE); polling only (IMSC untouched); every wait 3 s (`0x2DC6C0` us).
- Pins from LdrBkup ids `0xF909BD..C4` (SPI pads, map B: port 1 bits 3/2/1/0 = SCK/SCS/TXD/RXD), `0xF909D1/D2` (map B P17.8, CP input) and `0xF909CF/D0` (map B P18.1, CP output, idle high); both lines active low. Map A: `0xF909D1/D2` = P17.5, `0xF909CF/D0` = P17.6, SPI pad ids absent. Naming: the CP loader's view calls the input REQ and the output ACK; the a6700 AP loader labels `0xF909CF/D0` `EXT:SPI_REQ` (E6700004). On each side `0xF909CF/D0` is the output and `0xF909D1/D2` the input; the board wiring between the two chips is [U].
- recv/send framing: 8-word (16-byte) frames; recv = REQ low -> ACK low -> frames while REQ low or RX not empty -> ACK high; send = REQ low -> 8 words queued + ACK low per chunk -> TX empty -> ACK high -> wait REQ high -> drain. [W] A7IV AP master mirror (`0xFE061694` / `0xFE061814`).
- `spi_response_combined_init_comm` `0xFE05A518`: header byte 0 = command; 2 = "ank mode" (16-byte payload, response `{0x81, 8}` + `data2`, step repeats), 1 = configuration (0xC0-byte payload -> `0xFE26C200` and loader config, step done).
- `Init OSPI-NOR` (`0xFE058D60`): controller write-protect `+0x58` (no flash command); RDID `0x9F` compared with `C2 80 3A` (Macronix) and `2C 5B 1A` (Micron) at `0xFE05C36C`; Macronix path: RDSR, RDCR `0x15`, WREN + WRSR `0x01` {SR|2, (CR & ~7)|7}, WIP poll; mode {OCT, DDR, 96M}: WRCR2 `0x72` at `0x300` = 5, WRCR2 at `0` = 2 (DTR OPI), then dual-byte opcodes with inverted extension bytes. Micron path not decoded [U].
- a6700 AP side (E6700007): the ROM-monitor protocol of `spicom` (4 MHz, 16-bit, mode 3, STATUS `0x11` first, HASH `0x12`, ENTRY `0x13`, DOWNLOAD `0x21` in 4096-byte chunks); reset sequence `+0xF1C` = 0, `+0xF20` = 1, 1 ms, `+0xF1C` = 1.
- a6700 AP eMMC loader (decrypted boot0, `spi0_handshake.md` section 9): master pins from the same Backup ids as the CP; `spi_master_init(3)`: AP SCU `+0x234 <- 2` / `+0x238 <- 1`, CPSR 6, CR0 `0x01CF`, CR1 0 then SSE (master); CP push when Backup `0x51005C == 2`: `+0xF20 <- 1`, `+0xF1C <- 0`, 1000 us, `+0xF1C <- 1`, then the ROM-monitor download of `\nor_ldr.img`.
- `SPI 1st` command-1 payload (AP builder `0xFE050294`, `spi0_handshake.md` section 10), 0xC0 bytes: zero word, 9 AP globals (`0xFE069D04..27`), `0xFE06CE48`, `0xFE06CE44`, `0xFE069D2C`, zero word, date word (`0xFE054E24`), 0x80 bytes of PMIC (Darwin) register data (`0xFE26C200`), Backup `0x51003A` and `0x510055` bytes (both 0 in map B), two zero bytes. The globals, the date word and the PMIC bytes are AP runtime state that no capture holds [U]: no real payload can be built without inventing data (boundary).
- DGU and the block at `0xF13B8000` (`spi0_handshake.md` section 11): DGU is a script interpreter driven by the MIS script at `0xFE080A00`; the block is read-only **eFuse** input (the AP loader names it: `EFUSE_CHIPID` = `0xF13B8000` bits 15:12, `EFUSE_TYPEID` from SCU `0xF1388F41` with an `0xF13B8010` override). Seven byte/word reads (+1, +2, +3, +4..7, +8, +9 bit 0, +0x11 bits 7:4) build a chip-type selector and an 8-byte signature that is compared with a saved one; no writes, no polls. a6700 values partly recovered [O data]: Backup map B TYPEID `0xA`, CHIPID 1; the saved signature in the live `nor_ldr.img` is 8 bytes (sha256 of those bytes `d043fec2f59b4ee06523fa763b74242da9662c6c861997d04a96da26f8d5de63`; the value is not written here). The records after it program the DDR controller/PHY at `0xF105E000..0xF1061FFF`. **No model added**: bits are undetermined, the SCU `0xF1388F41` source has two candidates, and DDR training follows.

## 3 Emulator changes (worktree `emulators-wt-spi`; all opt-in)

Files: `emulators/qemu-a6700/hw/misc/a6700-spi0.c` + `.h` (new), `hw/arm/sony-a6700.c`, `hw/arm/sony-a6700-cp.c`, `install_machine.sh`, `README.md` (section "AP<->CP SPI0 link ..."), `a6700_options.json` (regenerated in the worktree on the coordinator's request with `python3 options_manifest.py`: the 7 new options; the coordinator regenerates once more after the merge).

- `a6700-spi0` (new device, created only by the options below): PL022 register set with master and slave mode and the link chardev (HELLO / XFER / XFER_RESP / LINE / SCU / SYNC / ERROR). Slave underrun repeats the last word [A, W]; a disabled slave answers `0xFFFF` [A]; BSY (slave) = TX FIFO not empty [A]; RT latched when a transfer leaves RX non-empty [A]. Snapshots are blocked with a link attached. Wire format in the file header and the README.
- AP `spi0-link=<chardev>` ([harness]): master at `0xF1017000`, IRQ SPI `0xC1` [O DTB]; AP SCU `+0xF1C/+0xF20` writes are forwarded. `spi0-req`/`spi0-ack` ([param], not wired by default: the a6700 AP pins are [U]).
- CP `cp-spi0-slave=on` ([stand-in] boot-mode alternative, needs `cp-loader-exec`): the slave replaces QEMU's `pl022`; REQ input `cp-spi0-req` (default 17.8), ACK output `cp-spi0-ack` (default 18.1), wired through the GPIO block; `cp-spi0-link=<chardev>` ([harness]). SCU follow: `+0xF20` bit 0 -> BOOTMODE bit 2 [I]; `+0xF1C` bit 0 = 0 pauses the VM (CP held), 0 -> 1 runs `qemu_system_reset` and resumes.
- `a6700-gpio`: named output `drive` (driven level per pin; undriven pins high [A]); file-scope state, no vmstate or struct change; nothing is connected unless a link option is on.
- `cp-bootrom`: CPU `rvbar` = `0xFFFF0000` (reset PC unchanged).
- `cp-ospi-nor`: RDCR `0x15`, WRSR `0x01`, WRCR2 `0x72` (CR2 `0x0` mode, `0x300` dummy cycles), OPI-mode opcode shape check; register state in snapshot blob `cp-ospi`/6 (exists only with `cp-ospi-nor`). Unknown opcodes still refuse with a log line. Datasheet semantics [A].

## 4 Host harness (this repository)

- `tools/research/a6700_spi0_link.py` (Python: harness glue over a QEMU chardev socket): `LinkMaster` (wire), `CetusMonitor` ([O] spicom protocol, [W] `cetus.c` UPLOAD), `spicom_boot` ([O] updater sequence: reset into the monitor, STATUS, DOWNLOAD `nor_ldr.img` at `0xFE040000`, DOWNLOAD loader at `0xFE049000`, ENTRY), `LoaderHandshake` (`loader_nor` `SPI 1st`; the payload must be supplied, there is no default). `SPI1ST_FIELDS` / `check_spi1st_payload`: the decoded command-1 layout; a payload file (kept under `artifacts/`, never committed) with the wrong length or non-zero always-zero fields (`+0x00`, `+0x34`, `+0xBE..BF`) is refused.
- `tests/test_a6700_spi0_link.py`: constructed word-level fixtures (codec, HELLO role refusal, monitor boot/status/download/hash/upload/entry, spicom chunking and zero pad, target error, handshake command 2, payload size checks, command-1 layout coverage and always-zero fields). `venv/bin/python -m unittest tests.test_a6700_spi0_link` -> 13 tests OK (re-run at filing; the draft's count of 11 was stale).

## 5 Build and runs

Build: `sh emulators-wt-spi/emulators/qemu-a6700/build_qemu.sh $A6700_QEMU_BUILD/qemu-11.1.4 $A6700_QEMU_BUILD/wt-spi` (full configure + build, exit 0; the only warning in the a6700 files is the pre-existing `sony-a6700-cp.c` standin-wake format warning). `QBIN=$A6700_QEMU_BUILD/wt-spi/qemu-11.1.4/build/qemu-system-aarch64`, incremental rebuilds of one tree:

| sha256 | Used for |
|---|---|
| `3c4ae1ef6f87b320b2e947fa955e93af8182474cd796f1a8feed3cd900e7ec5c` | controls and `spi1` |
| `52766f6b532b48c41dc704ae6ca2ee56b57ed64064766a9e903c8913e9baf62c` | `spi2` (adds the `a6700-spi0` config-write log lines only) |

Baseline for the controls: stream FIX's `fe65c70` build `wt-fix/fe65c70` (sha256 `df29b34e…`, E6700005). Run store: `artifacts/a6700-store/spi-runs/` (git-ignored).

### 5.1 Regression controls, all new options off [O]

- AP default cold boot to UART "Brought up 4 CPUs" (`scripts/regress.sh`: `a6700_run <rundir> --cold "<reason>" --stop-on-uart 'Brought up 4 CPUs' --budget 60 --max-wall 600`): `ctl-spi` (new binary) and `ctl-base` (baseline) both **verdict reached at icount 145,058,138**, guest 595,720,400 ns, PC `0xffffff80082f4ad4`, the canonical `boot-uart` value.
- CP E6700002 ROM NOR boot without the new options (`scripts/cpctl.sh`: `a6700_cp_run <rundir> --loader --loader-exec --cp-dma330 --cp-ospi-flash <abs nor-LdrBkup-mapB.bin> --cp-ospi-nor --cp-bootrom <abs Cetus ROM> --budget 8`): `cpctl2-spi` and `cpctl2-base` identical: header read 0x800 + awake region 0x21800 through the OSPI model, budget at guest 8 s, icount 4,000,000,000, PC `0xfe056ab4`, empty `cp-uart.log`, equal stderr apart from paths.

### 5.2 Bounded runs with the options on (CP only; the host harness plays the AP) [O unless labelled]

Common: Cetus ROM [W], NOR image `nor-LdrBkup-mapB-51005C0.bin` [A], runctl on, `-icount shift=1`, no gdbstub, no HMP. Exact command of `spi2` (`scripts/run2.sh`; `spi1` differs in the harness steps only):

```sh
QBIN=$A6700_QEMU_BUILD/wt-spi/qemu-11.1.4/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run $R \
  --loader --loader-exec --cp-dma330 --rr-slice-ns 1000000 \
  --cp-ospi-flash $N/nor-LdrBkup-mapB-51005C0.bin --cp-ospi-nor --cp-bootrom $ROM \
  --qemu-arg=-chardev --qemu-arg=socket,id=spi0,path=$S,server=on,wait=off \
  --qemu-arg=-machine --qemu-arg=cp-spi0-slave=on,cp-spi0-link=spi0 \
  --qemu-arg=-serial --qemu-arg=file:<uart1> --qemu-arg=-serial --qemu-arg=file:<uart2> --qemu-arg=-serial --qemu-arg=file:<uart3> \
  --budget 400 --max-wall 7000
venv/bin/python -m tools.research.a6700_spi0_link listen $S --seconds 120 --timeout 60
venv/bin/python -m tools.research.a6700_spi0_link monitor $S --boot --timeout 300 spicom-boot <nor_ldr.img> <loader_spi.bin>
venv/bin/python -m tools.research.a6700_spi0_link listen $S --seconds 120 --timeout 60
kill -TERM <runner>
```

- **spi1** (`scripts/run1.sh`, binary `3c4ae1ef`): harness `listen` 150 s, then `monitor --boot status`, then `monitor hash 0xFFFF0000 <ROM>`.
  - NOR boot reached `loader_nor` (header and awake reads as in the control).
  - Serviced SCU frames: `CP_RESET <- 0` paused the CP, `CP_BOOTMODE <- 1` set the strap to `0x4`, `CP_RESET <- 1` reset and resumed it.
  - **The A7IV Cetus ROM entered its SPI monitor** and answered through the slave model: filler `0xFFFF`, ready `0x10C3`, `0x11C3`, ack, response tags. STATUS -> `81 00..` (45 polls).
  - HASH (`0x12`) over `0xFFFF0000`, 0xC000 bytes, returned **7,567,820 = the byte sum of the ROM file**: opcode `0x12` is the 32-bit byte sum on this ROM, as the a6700 spicom decode says [O emulation of the W ROM].
  - The runner was stopped with SIGTERM after the harness (exit 143, no `summary.json`).
- **spi2** (binary `52766f6b`):
  - Phase A: `loader_nor`'s `spi_slave_init` wrote **CPSR `0x0006`, CR0 `0x01CF`, CR1 `0x0004` then `0x0006`** = the static decode; with the map-B pin ids present `Init SPI` no longer fails (E6700002's -310 is gone). No master asserted REQ; the loader then waits in `SPI 1st` (3 s guest timeout, -407 by the decode). No UART output on ch0..3 (all four `-serial` files empty), so what the CP did after the timeout is [U] (silence is not a stop).
  - Phase B: the ROM monitor (it programs CR0 **`0x00CF`**, SCR 0, then CR1 4/6) took STATUS, DOWNLOAD of the device `nor_ldr.img` (417,792 B, **102 chunks**) to `0xFE040000`, DOWNLOAD of `loader_spi.bin` (39,184 B, **10 chunks**) to `0xFE049000`, ENTRY `0xFE049000` (all `0x81`), 66,088 word polls, 9 s wall.
  - **Stop:** the CP ran the pushed code and **stopped fail-closed at `UNMAPPED read 0xF13B8003` size 1, PC `0xFE04411C`, EL3, guest 11.62 s, icount 5,809,699,694** (verdict `refused`, runctl exit 30). `0xFE04411C` lies in the DGU image (`0xFE040800 +`) that `nor_ldr.img` staged: `loader_spi` called DGU, whose MIS script reads the eFuse block the machine does not model (section 2). No model was added, so no `spi3` run.
  - 32 RX overrun lines in each run: the master's poll words arriving while the ROM had not drained its RX FIFO; the protocol tolerates them ([W] upstream note); no command frame was lost.

Not exercised in a run: the `loader_nor` `SPI 1st` exchange itself (needs the AP's 0xC0-byte payload [U]; the harness refuses to invent one); the new NOR register commands (`Init OSPI-NOR` runs only after `SPI 1st` in table A; table B and the SPI-boot path skip it); the AP master device (`spi0-link` on `sony-a6700`; no AP-side guest user runs in the emulated kernel boot: the a6700 users are the pre-kernel eMMC loader and the updater); CP `rvbar` (no observer used).

## 6 Assumptions, failures, repeatability

- [A] constructed LdrBkup `0x51005C = 0`; [A] the A7IV Cetus ROM stands in for the a6700 CP ROM; [A] slave underrun / disabled-slave / BSY / RT semantics; [I] AP `+0xF20` bit 0 -> CP strap bit 2 (the ROM does enter the monitor in emulation: consistent, but not a6700 evidence for the strap wiring); [A] the a6700 boot0 decrypted with the A7IV Mira pad (the plaintext result supports it).
- Failed receipts kept: `cpctl-spi`, `cpctl-base` (relative QBIN path: `FileNotFoundError` for the QEMU binary in `cpctl-spi.out`); rerun as `cpctl2-*`.
- The audit's `-310` reading is refuted (section 2); E6700002's `-310` is not a handshake timeout.
- Controls are deterministic equal pairs. `spi1`/`spi2` are single finding runs; link timing depends on host scheduling, so the `spi2` stop is reproducible in kind (a fail-closed refusal at the first eFuse read), not necessarily at the same icount.
- `tests/test_agents_size_cap.py` of the emulators repo fails on the main checkout as well (emulator `AGENTS.md` 12,692 B); not caused by this change.

## 7 Next boundary

1. SPI-boot path: the eFuse block `0xF13B8000` (read contract decoded, values partly known) can be modelled fail-closed only together with a firmware-derived DDR controller/PHY contract (`0xF105E000..0xF1061FFF`), or DGU stays behind a stand-in (E6700002 `--skip-ddr-training` stage). Owner decision.
2. `loader_nor` `SPI 1st` on real data needs the AP's runtime command-1 fields (globals, date, PMIC registers); an emulated AP loader that gets past `DwnCom:InitCom` (E6700004: Darwin model) can produce them without a capture.
3. Find where `loader_nor`'s log output goes (UART channel word at `0xFE20C018`; all CP UART files stayed empty).
