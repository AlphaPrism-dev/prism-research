# E6700011 - opt-in AP SIO channel 0 (`a6700-sio`, `darwin-link`) and the Darwin sub-MCU machine `sony-a6700-darwin` running the unmodified `darwin_core.bin`: the a6700 eMMC loader passes `DwnCom:InitCom` and `Setup PCIe` and stops in "Wake DDR" polling the unmodelled DDR PHY `0xF105E400`/`0xF105F400`

**Date:** 2026-12-13 · **Round:** E6700011 (stream DARWIN of the ILCE-7M4-RE port, id reserved by the coordinator) · **Type:** a6700 static decode (AP loader primitive, `darwin_core.bin`), a Unicorn harness trace of `darwin_core.bin` (lead for the model), a new opt-in device and a new opt-in machine in the emulators worktree `emulators-wt-darwin` (branch `ilce7m4re/darwin` off `fe65c70`, carrying the merged FIX/WEBUI/SPI/BOOT state plus this stream; uncommitted), private builds and bounded runs. No camera, USB, serial or flash access. Claim: **C6700011**.

Labels: [O] a6700 bytes (static), [O harness] Unicorn trace of `darwin_core.bin` (scratch `tmp/darwin-plan/`), [O run] QEMU run receipt, [O-neg] searched and absent, [I] inferred, [A] chosen or assumed, [U] unknown, [W] upstream lead (DavidBuchanan314/ILCE-7M4-RE `38edb6da`, A7 IV).

**Integration status:** pending (MERGE2). The machine code sits in the worktree branch `ilce7m4re/darwin`; stream MERGE2 is merging it into the `emulators` main checkout working tree on 2026-12-13.

*Update 2026-12-13:* merged into the emulators working tree (uncommitted), `ilce7m4re-audit-20261213/merge2_report.md`, build `254fe841…3ada`. Runs: m2-ctl 145,058,138 (= mg-ctl); m2-rom11 (= mg-rom11); m2-dw (= dw-rom2) and m2-dw-raw (encrypted boot0 + SPAcc engine + Darwin in one run) both reach the Wake DDR stop (core 0 in the poll loop `0xFE042508..0xFE042568`, no -305 word).

Results (details in section 5):

- With the opt-in AP option `darwin-link` and the opt-in machine `sony-a6700-darwin` running the unmodified `darwin_core.bin`, the AP eMMC loader (track R: Mira ROM [W], plaintext-marker a6700 boot0 [A], warm path) **passes step 6 `DwnCom:InitCom`** with one real Darwin status frame, **passes step 7 `Setup PCIe`**, and **stops in step 8 "Wake DDR"** polling the unmodelled DDR PHY status `0xF105E400`, then `0xF105F400` (run `dw-rom2`) [O run]. Before: -305 at `InitCom` after about 1610 all-zero exchanges (E6700004, `mg-rom11`).
- One exchange suffices: AP `{0x11, 0x06, 0...}`, Darwin reply command `0x10` with a valid CRC field `0x8d36` [O run].
- With `darwin-link` unset the AP machine is unchanged: `boot-uart` icount 145,058,138 (`dw-ctl2`) and the `mg-rom11` end state (`dw-rom3`) [O run].
- Next boundary: the DDR controller/PHY contract `0xF105E000..0xF1061FFF`, not Darwin. The CP SPI-push track (E6700003) stops before the same block range on the CP side.

Working notes (git-ignored): plan and full code `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/plan_darwin.md` (sha256 at filing `f5b0308be54333e066860ea5fe138d9a614af139dac183a00c555b7fc9d4f4c5`), draft `record_darwin.md`, earlier static notes `darwin.md`; run launcher `tmp/darwin-stream/scripts/dwrun.py` (sha256 `3fb1b962b5b49a49e7cf58075a31d30dc89708598e3ef65a08d65b54ac9a5236`); harness scratch `tmp/darwin-plan/` (`uemu2.py`, `models2.py`, `darwin.lst`, `run_x.log`, `run_long2.log`, `run_dbg0.log`). No firmware byte, ROM byte or key is in this record.

## 1 Inputs and tools

| Input | Identity | Label |
|---|---|---|
| `darwin_core.bin` (update 2.00 `firmware.tar` `0640_darwin/`, plain; copy in `notes/ilce7m4re-audit-20261213/docs-work/0640_darwin/`) | 230,176 B, sha256 `e4b4b5f1767a6a77ff69a912ab66eb19e3800157c2cf07b256cc1a4cb61aad27` | [O] |
| decrypted a6700 boot0 loader (`boot-inputs/a6700-esram-0xfe040000.bin`) | `9ad6bc5822a1a22e600e20a3b7b1dc42ffbfc9f7f9d90f7f3717b994c24d5ccf` | [O] bytes, [A] pad (E6700004) |
| drive `boot-inputs/drive-a6700-plain/emmc.vmdk` (`a6700-boot0-plain.bin` `a32cac6c…afb5`) | E6700004 | [A] constructed |
| A7IV Mira ROM | `f93eaef4…6ee3fc3` | [W] |
| GPL `platform.c:215-234`, `irqs.h:100-101` (SIO base `0xF1005000 + 0x1000 * ch`, IRQ_SIO_BASE 261 = GIC SPI 0xE5) | a6700 GPL tree | [O] |
| updater `sio.ko` 2.02 (bit 31/30 strobes) | E6700006 | [O] / [I] |

Tools: capstone sweeps of the loader and `darwin_core.bin`; Unicorn harness of `darwin_core.bin` (`tmp/darwin-plan/uemu2.py` + `models2.py`) for the first-touch order and the peripheral reactions (lead only, the run receipts below are the evidence). New test in this repository: `tests/test_a6700_darwin_options.py` (sha256 at filing `7e7530e155803b7baed6b5e0b7586959d16a13a07049e81d677a79b6ab2e5820`).

## 2 Contracts

**AP SIO ch0, the loader's Darwin primitive `0xFE04DD3C` [O].**
- Base `0xF1005000 + [0xFE06B948] << 12`, channel 0 (Backup `0xF900D4`, map A). Setup `+0x10 = 0x01000000`, `+0x14 = rate << 24`, `+0x18 = (rate << 16) & 0xFF000000` (rate 3), `+0x00 = 0xD8000000`, `+0x04 = 0x30000000`; XCS low (GPIO P4.2 WDATA_CLR); wait >= 0x65 us; `+0x08 = 0`; `+0x0C = 0x7F000000`; TX copy to `+0x100`; `+0x00 |= bit 29`; poll bit 29 until 0 (0x10000 reads, else 3); RX copy from `+0x100` (memcpy `0xFE04C100`, `ldp w3, w4`); XCS high; wait 0x3E9 us; `+0x00 = 0xC0000000`; `+0x00 &= ~bit 29`; `+0x10 = 0`.
- CRC-16/CCITT-FALSE in software (`0xFE04D43C`) over bytes 0..0x7D, LE at `+0x7E`. Reply check: CRC mismatch -> 4, `rx[0] != expected` -> 3; retries until the timeout.
- `InitCom` `0xFE04E75C` -> `0xFE06070C` (Backup `0x510001` must be 7) -> `0xFE053A78`: TX `{0x11, 0x06, 0...}`, expected command 0x10, 3 s; 4/5 -> -305, other nonzero -> -304, 0 -> pass.
- E6700006 open point "SIO bit 29: self-clearing [W] versus the `cp-sio-xfer` latch [A]": the AP model clears BUSY when the exchange completes (the loader polls it), the CP model is unchanged.

**Darwin firmware facts.**
- [O] link base 0x4200, SP 0x200026D0, reset 0x45ED, main 0x4704; never writes VTOR [O-neg]; SRAM range check `0x4E58..0x4E64` (0x20000000..0x20003FFF).
- [O] `InitCom` `0x4D0E` builds the status frame `0x4B58` (command 0x10, CRC by the hardware CRC unit `0xC788`); SIO wrapper `0x512A` (open `0xB404`, start `0xBA04`, stop `0xB5F2`); channel table `0x39628` entry 1 = MFS5 `0x40038500`, NVIC 21 RX (`0xBB47`), 22 TX (`0xBBF3`).
- [O] The NVIC-enable helper `0x7470` is called with -2 and -5 (`0x6A78`, `0x6A80`); the address wraps to `0x0000E0FC` (stores `0x40000000`, `0x08000000`) [O run `dw-solo1`, icount 12104/12114].
- [O] `0x5DB2..0x5E22` ADC conversion; `0x5DF2` writes SCCR back after the conversion, so SFCLR must read 0 [I FM3]. `0x25E54` maps ADC u1c4 through table `0x3AC50` {0x33D, 0x23D, 0x1C5} to switch positions {0, 2, 1}, default 3; `0x261CA` sets the comparator direction from it (`0x61C6`).
- [O harness], confirmed [O run `dw-solo4`]: first-touch order of peripheral blocks before the first exchange: `0x4002F000`, LVD `0x40035814`, GPIO `0x40033300`, DMAC `0x40060010`, ADC `0x40027000`, CRG `0x40010004`, flash IF `0x40000100`, CR trim `0x4002E00C`, `0x40023008`, base timer `0x40025101`, MFS0, ext-int, MFS3, IRQ batch `0x4003104C`, HW WDT `0x40011C00`, RTC, CRC, MFS5 (the dual timer `0x40015000` is QEMU's SP804, not counted).

**Link wire format (C6700011).** `hw/misc/a6700-sio.h`: frame `{u8 'D', u8 type, u16 LE len}` + payload; HELLO 0x01 `{1, role, 0, 0}` (1 AP, 2 Darwin), XFER 0x10 `{u32 seq, n bytes}` (1 <= n <= 256), XFER_RESP 0x11 `{seq, n bytes}`, ERROR 0x7F. AP = socket client and master: HELLO at its first START, then one XFER per START. Darwin = server and slave: answers one XFER per MFS5 arming (SMR mode 2, SCR MS|RXE|TXE) with the bytes its TX FIFO shifts out and pushes the AP's bytes into its RX FIFO. A bad magic/length/role or a sequence mismatch is a link REFUSE on that side.

## 3 Emulator changes (worktree `emulators-wt-darwin`, `emulators/qemu-a6700/`; all opt-in)

| Option | Machine | Group | Behaviour |
|---|---|---|---|
| `darwin-link=<chardev id>` | `sony-a6700` | harness | Creates `a6700-sio` (AP SIO ch0) at `0xF1005000`, IRQ GIC SPI 0xE5, as link master. A START (bit 29 0->1) sends XFER and blocks for XFER_RESP with the BQL held, so AP time is frozen during the wait; no peer -> BUSY stays (fail-closed); bits 31/30 strobes [I sio.ko]; `+0x10` bit 24 IRQ enable [I]; 1..8-byte accesses (8 split in two). File-scope string, no struct field. Without it `0xF1005000` stays in the `a6700-soc` catch-all. Blocks snapshots |
| `darwin-image=<file>` | `sony-a6700-darwin` | param | `darwin_core.bin` at 0x4200 in flash 0x4000..0x3FFFF (rest 0xFF [A]); size and vector words checked; required |
| `darwin-link=<chardev id>` | `sony-a6700-darwin` | harness | Slave end of the link (socket server); empty: Darwin runs alone |
| `darwin-adc=U.C:V/...` | `sony-a6700-darwin` | param | 12-bit ADC input per unit/channel [A]; a conversion without a value refuses |
| `darwin-pins=PXY:L/...` | `sony-a6700-darwin` | param | input level of FM3 pin `PXY`; others read their pull-up enable |

- `hw/misc/a6700-sio.h`, `hw/misc/a6700-sio.c` (new; sha256 at filing `2ba2bb4b1d89490eb12834afc5d12a7cfe00b845fe5331075b64ea3ba7d35bc6`, `98335cf1658985b28c948b49abe756863584bd5b00d20a1de41e78a6b075305f`).
- `hw/arm/sony-a6700-darwin.c` (new; `b914a96dc829d125d4b02488be1f626fb7cb771e045f8f358144266f0812ea13`): `-M sony-a6700-darwin`, ARMv7-M cortex-m3 (48 IRQs, 4 priority bits, bit-band, VTOR 0x4200), SRAM 16 KiB, SP804 at `0x40015000` 5 MHz on NVIC 14 [I], an I/O window with CRG, GPIO, ADC x2, CRC, IRQ batch, MFS5 CSIO slave and guarded storage blocks; every other access, a flash write in programming mode, a DMA channel enable, UART output, CRC32 or an enabled scan interrupt is a REFUSE (stderr line, then shutdown). A store to flash in read mode is logged and dropped [I] (the firmware's own `0x0000E0FC` stores). No bool options, so no default-on decision.
- Darwin is a separate QEMU process: an M-profile vCPU inside the AP's round-robin icount schedule would change AP guest time.
- `install_machine.sh` (3 copies, Kconfig `select ARM_V7M`/`ARM_TIMER`, 2 meson lines), `options_manifest.py` (Darwin machine without the layout header) + regenerated `a6700_options.json` (`sony-a6700-darwin`: 4 options, param 3, harness 1; `sony-a6700`: 127), README section "AP<->Darwin SIO link and the Darwin sub-MCU machine (E6700011, opt-in)". No change to `build_qemu.sh`, the QEMU core tree or the CP machine.

## 4 Build

`sh emulators-wt-darwin/emulators/qemu-a6700/build_qemu.sh $A6700_QEMU_BUILD/qemu-11.1.4 $A6700_QEMU_BUILD/wt-darwin` (logs `tmp/darwin-stream/build*.log`). Final QBIN `$A6700_QEMU_BUILD/wt-darwin/qemu-11.1.4/build/qemu-system-aarch64`, sha256 `c026f9a31277bb0d62a2e2e7b6c9c0b36be41a92d82985ec849d54876446323a`. Same F-060 note (6 core files) as the merged build. `-M help` lists `sony-a6700`, `sony-a6700-cp`, `sony-a6700-darwin`. Earlier binaries (first-access fixes, section 6): `2a2faece…`, `a3fa0efa…`, `b02d47dc…`, `b7f6ce10…`.

## 5 Runs

All in `artifacts/a6700-boot/`. Launcher (QEMU started directly, like `romrun.py`; one HMP read per side at the end, then SIGTERM):

```
venv/bin/python -I tmp/darwin-stream/scripts/dwrun.py darwin $QBIN artifacts/a6700-boot/<run> "<darwin opts>" <wall s>
venv/bin/python -I tmp/darwin-stream/scripts/dwrun.py pair $QBIN artifacts/a6700-boot/<run> "<darwin opts>" <wall s> <vmdk> "<ap opts>" 4
```

Run values [A]: `darwin-image=<darwin_core.bin>,darwin-adc=0.0:0x800/0.1:0x800/0.2:0x800/0.3:0x800/1.4:0xE00,darwin-pins=P5B:1` ('/' because the `-M` parser splits on ','; P5B = the AP's XPWR_OFF line, pulled up [I]).

Headline command (`dw-rom2`, exact argv in `dw-rom2/summary.json`, wall 180 s):

```
$QBIN -M sony-a6700-darwin,darwin-image=<darwin_core.bin>,<run values>,darwin-link=dw -display none -nodefaults -no-reboot \
  -icount shift=5,sleep=off -d guest_errors,unimp -D RUN/darwin-qemu.log -chardev socket,id=dw,path=RUN/dw.sock,server=on,wait=off &
$QBIN -M sony-a6700,ap-rom-boot=on,emmc-rom-warm=on,ap-bootrom=<Mira ROM>,emmc-boot-size=4194304,spacc-id=on,log-level=full,darwin-link=dw \
  -smp 4 -m 4G -display none -no-reboot -rtc base=2026-01-01T00:00:00,clock=vm -chardev socket,id=dw,path=RUN/dw.sock \
  -drive if=sd,format=qcow2,file=RUN/emmc.qcow2 -icount shift=1,sleep=off -d unimp,guest_errors -D RUN/unimp.log
```

| Run | Binary | Command | Result |
|---|---|---|---|
| dw-solo1 | 2a2faece | `dwrun.py darwin`, run values, 120 s | REFUSE flash write `0x40000000` to `0xE0FC` (icount 12104): first-draft flash rule; failed receipt, kept; fixed |
| dw-solo2 | a3fa0efa | same | comparator CMD1 = 1 fires, deep-standby writes, no arming: SFCLR bug; failed receipt, kept; fixed |
| dw-solo3 | b02d47dc | same, with ADC logs | shows the SCFD read with an empty FIFO after each conversion (SFCLR) |
| dw-solo4 | b7f6ce10 | same | armed #1 at icount 64807, no REFUSE, idle 120 s; first-touch order = harness |
| dw-neg-adc | b7f6ce10 | without `darwin-adc` | `REFUSE adc unit 0 ch 2: conversion without a darwin-adc value` (icount 7552): fail-closed control |
| dw-neg-p5b | b7f6ce10 | without `darwin-pins` | armed #1 (icount 65737), then `REFUSE read of unmodelled 0x40038201` (icount 140073, power-off path): fail-closed control |
| dw-ctl | b7f6ce10 | `a6700_run --cold --stop-on-uart 'Brought up 4 CPUs' --budget 60 --max-wall 600` (the `mg-ctl` options) | icount 145,058,138, PC `0xffffff80082f4ad4` |
| dw-rom0 | b7f6ce10 | `romrun.py`, `mg-rom11` options, darwin off | = `mg-rom11` |
| dw-rom1 | b7f6ce10 | `dwrun.py pair`, 180 s | 1 XFER (AP 0x11, Darwin 0x10, CRC field 0x8D36); then a synchronous abort, ELR `0xFE04C100` (the `ldp w3, w4` 8-byte load refused by the SIO ops) -> fatal -307; failed receipt, kept; fixed (accesses up to 8 bytes) |
| dw-solo5 | c026f9a3 | run values | armed #1 at icount 64807 |
| dw-ctl2 | c026f9a3 | as dw-ctl | reached, guest 595,720,400 ns, **icount 145,058,138**, PC `0xffffff80082f4ad4` |
| dw-rom3 | c026f9a3 | as dw-rom0 | core 0 `0xfe05b168`, cores 1..3 `0xfe0494f4`, -305 word at `0xFE15FFD0`, uart0 identical, `unimp.log` 166,531 lines (first 100,000 identical to `mg-rom11`), eSRAM differs in 9 stack bytes `0xFE15FF50..` |
| **dw-rom2** | c026f9a3 | headline (above) | below |

**Headline `dw-rom2` [O run].**
- Darwin: armed #1 at icount 64807; `AP connected`, `AP link open (peer role 1)`, `XFER #1 seq 1, 128 bytes: AP byte0 0x11, Darwin byte0 0x10 crc field 0x8d36 (icount 27604043)`. AP: `a6700-sio ch0: Darwin link open (peer role 2)`, `XFER #1 128 bytes: AP byte0 0x11, Darwin byte0 0x10, Darwin crc field 0x8d36`. One exchange only: the loader accepted the first frame (CRC check and command 0x10).
- AP end: core 0 PC `0xFE042508` (LR `0xFE04247C`), x6/x23 = `0xF105F400`; the step entry `0xFE06A0C0` ("Wake DDR", step 8 of table `0xFE069FE0`) on the stack; no -305 word; cores 1..3 `0xFE0494F4`.
- `unimp.log` 47,027,958 lines (gzipped to `unimp.log.gz`, count in `unimp.log.linecount`): the DDR PHY slices `0xF105E000`/`0xF105F000`/`0xF1060000`/`0xF1061000` are set up, then 35,714,295 reads of `0xF105E400` (corrected, was "4.6 M") and 11.3 M of `0xF105F400` (read-as-zero `a6700-soc` catch-all).
- *Correction 2026-12-13:* the earlier "4.6 M" reads of `0xF105E400` was not a like-for-like count; `merge2_report.md` recounted dw-rom2 with the same method as m2-dw and m2-dw-raw and got 35,714,295 for all three (the `0xF105F400` count grows with wall time: 11,312,830 / 10,310,102 / 9,641,919).
- QEMU processes ended with each run (`pgrep` empty afterwards).

**Observers:** one HMP read per side after the wall window (AP: `info registers -a`, `xp`, `pmemsave`; Darwin: registers and SRAM dump); no gdbstub, no `-trace`. `dw-ctl`/`dw-ctl2` are observer-free `a6700_run` runs.

## 6 Assumptions, failures, repeatability

- [A] the ADC inputs and the P5B level are chosen inside the firmware's accept windows (unit 0 ch 3 passes at <= ~1100 and 2048..2700; unit 1 ch 4 at 0xE00 = switch position 0, comparator quiet), not measured.
- [I] comparator direction (CMD1), SCCR/ADCR flag semantics, CRG ready bits, MFS FIFO/trigger semantics, the SP804 layout of the dual timer and the 40/5 MHz clocks come from FM3-family behaviour and are checked only by the firmware's reaction.
- [A] MFS3 I2C (charger at 0x6B [I]) has no bus; the firmware's timeout path runs. The boot block `0..0x3FFF` is absent (unmapped).
- [A] TX underrun shifts out 0xFF (not hit). An XFER waits without limit until Darwin arms.
- [I] `+0x10` bit 24 as IRQ enable: the AP asserts SPI 0xE5 while done is set; not taken in `dw-rom2`.
- The track still uses the plaintext-marker boot0 [A] and the A7IV ROM [W]; E6700010's SPAcc engine and boot operation replace the fixture but were not combined with `darwin-link` in a run of this stream.
- Failures kept: `dw-solo1`, `dw-solo2`, `dw-rom1` (each fixed in the model, section 5).
- `tests.test_a6700_default_on` failed in this worktree before the change (3 E6700010 AP options classified in prism-research but not registered in the worktree); unrelated, not touched by this stream.
- Repeatability: Darwin's arming icount is deterministic (64807, `dw-solo4`, `dw-solo5`, `dw-rom2`). Darwin runs free (`-icount shift=5,sleep=off`), so its frame counter bytes depend on when the AP's XFER arrives (host timing); the AP side is instruction-deterministic because the START write blocks with AP time frozen.

## 7 Next boundary

The DDR PHY status contract of the "Wake DDR" step (`0xF105E000..0xF1061FFF`; polls of `0xF105E400` and `0xF105F400`), not Darwin. The CP SPI-push track stops before the same block range (eFuse `0xF13B8000`, then DDR controller/PHY `0xF105E000..0xF1061FFF`, E6700003), so both boot tracks now converge on one DDR controller/PHY contract. Never invent DDR-training results (SOLVER_PLAYBOOK 14.7); derive the contract from firmware code: the AP loader's Wake DDR step (`0xFE06A0C0`) on the AP side and, on the CP side, the DDR records that follow the eFuse reads in the pushed `nor_ldr.img` (E6700003).
