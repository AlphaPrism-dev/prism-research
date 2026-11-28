# E9208 a6700 timer counter, SCU PLL lock and the GPE-init run up to the PE-sync bit

Date: 2026-11-28. Emulation only (QEMU 10.0.0 `sony-a6700`). No camera access. Follows E9207
section 5 (boundary: 5 M reads of `0xF104200C` return 0, so the counter never moves). Inputs are
the same identity-matched files:
`artifacts/a6700-boot/vmlinux.bin` (SHA-256 `bf878384...6da`),
`av-cam.bin` (SHA-256 `d31bdf03...ad`, E9207) and `run/fat/Backup.bin` from the local eMMC image.

## 1. Who polls the counter: correction to E9207

Observation (monitor PC samples, `run-pc-timer-pre/sample-1..3.txt`, pre-timer binary
`cedd20da...f89f`, SMP=4, icount, Backup.bin + av-cam.bin): in all three samples CPU0 is at
`PC=0xffffff800832042c` with `X00=0xfffffffff104200c` and `X01=0xffffff8008686d00`. The other
three CPUs are idle at `0xffffff8008097988`. Disassembly of `vmlinux.bin` (base
`0xffffff8008080000`):

```
ffffff8008320410: cmp   w0, #3
ffffff8008320414: b.hi  ...
ffffff8008320418: adrp  x1, #0xffffff8008686000
ffffff800832041c: sbfiz x0, x0, #5, #0x20
ffffff8008320420: add   x1, x1, #0xd00        ; table 0xffffff8008686d00
ffffff8008320424: ldr   x0, [x1, x0]
ffffff8008320428: add   x0, x0, #0xc
ffffff800832042c: ldr   w0, [x0]
ffffff8008320430: ret
```

CPU0's table entry is `0xfffffffff1042000`, so the 5 M reads are a **kernel** counter poll. The
av-cam read helper at `0xffffffc0012f5c90` (E9207) uses the same address and register, but it is
not the caller in this run; the E9207 attribution to av-cam was an inference and is corrected
here. The guest code at `0xffffff8008322a34` reads this counter once per iteration and compares
elapsed ticks against `0xF4240` (1,000,000), another sign that the source is expected to run at
1 MHz.

## 2. Timer register contract and model

Observation (E9207 unimp log and this run): the block is 32-bit, 16 channels at
`0xF1042000 + ch*0x1000`. `av-cam`'s pbl_timer HAL (`0x12f5c38..0x12f6d6c`) uses control `+0x0`,
flags `+0x4` (write-one-to-clear, bits 0/4 before a start), compare `+0x8`, counter `+0xC` and
capture `+0x14`. The guest writes `0x32`, then `0x1032` (start, bit 12) to channels 0..3 at
boot, and later `now + 0x2710` (10,000) to `+0x8` with `0x1132`; 10,000 ticks at 1 MHz are 10 ms.
The timer-only run (`run-p-timer-2`, binary `ef247e8b...ecb98`) shows the counter at `0x306b77`
before a `0x20306b77` compare write and at `0x3267d2` before a `0x328ee2` compare write, i.e. the
guest computes the compare from the live counter.

Model (`sony-a6700.c`, `TYPE_A6700_TIMER`): free-running up counter at
`4 MHz >> (ctrl & 3)` (the CXD4115 family rate, E0037/E0040 and
`emulators/qemu-a6400/.../cxd4115_timer.c`). `0x1132` selects 1 MHz. This rate is an assumption
derived from the guest's own 10 ms and 1 s values, not a measured clock. `+0x4` reads 0 (W1C, no
source), `+0x8` stores the compare value, `+0xC` returns the live count and is not logged (tight
poll), `+0x14` capture, compare/reload events and interrupts are not modelled, and no IRQ line
exists. The device has VMState, so `savevm`/`loadvm` keeps the counter phase. The previous
binary is kept as `qemu-system-aarch64.pre-timer` (`cedd20da...f89f`).

## 3. SCU PLL lock: the next spin

After the timer delay, the stall moved to `av-cam 0x12a2330`
(`run-pc-sample-1`, timer-only binary): it sets `x19 = 0xfffffffff1388100`, writes
`ldr/ orr #0x8000000/ str` (SCU `+0x100`, bit 27) and polls bit 24:

```
ffffffc0012a23b0: ldr  w8, [x19]
ffffffc0012a23b4: orr  w8, w8, #0x8000000
ffffffc0012a23b8: str  w8, [x19]
ffffffc0012a23bc: ldr  w8, [x19]
ffffffc0012a23c0: tbz  w8, #0x18, #0xffffffc0012a23bc
```

The SCU register block is the existing `a6700-scu` stub (`0xF1388000`, DATA/SET/CLR groups;
`PLL(ch)=+0x100+ch*4`). Model: for `+0x100..+0x11F`, a stored bit 27 reports bit 24 set on the
next read. This is an explicit readiness contract: no PLL/VCO is modelled and no clock rate is
claimed. It is logged as `a6700-scu: PLL +0x100 requested, reporting lock (bit 24)`.

## 4. Reached: CGL version, GPE init, 73 packets

Observation (`run-p-pll-1`, binary `e25bfc98...218f`, SMP=4, icount, Backup.bin + av-cam.bin,
`STALL=25`): after the PLL unlock the UART prints `CGL-VERSION: "20180404MCA"` at 9.726 s, then
`unimp.log` contains the GPE0 init sequence (writes `+0x0C=0`, `+0x10=~0`, `+0x100=0`,
`+0x104=~0`, `+0x18=7`, `+0x58/+0x70/+0x74/+0x7C/+0x80/+0x84=0`), 73 C-FIFO packets ending in
`0xdecaface`, and the final `+0x10 <- 0x1000000`, `+0x0C <- 0x1000000`, packet
`0x48000001, 0x00000001, 0xdecaface`. The machine still logs every accepted word as
`not executed` and drains it; no status bit is ever set. The UART continues with
`SCSI subsystem initialized`, `usb-storage`, the wlan allocator and the `nflasha22` FAT mount at
12.75 s, then stops. This is the `liro init gpe0` sequence of E9206 section 3 (the library does
not print its own marker), now reached with the LIRO image present.

The PE-unit-sync status bit `0x01000000` in `+0x14` is still 0 and is **not** injected. The
completion path is the OSAL message queue `0x820888` posted by the av-cam GPE handler (E9207);
until the GPE commands are executed or an explicit not-executed policy exists, this bit and the
queue remain the next boundary.

## 5. GPE window and IRQ review

- The GPE window is now one 4 KiB page at `0xF3090000`/`0xF3190000`. Every observed register is
  below `+0x124` (E9206); the previous `0x20000` covered `0xF30A0000`, the work-DMA fill engine
  that av-cam `entry_pre` programs. In `run-p-pll-1` those accesses are logged as
  `a6700-f2 ... 0x10a1200` and no longer as GPE. The fill is still not executed; the checked
  destination range in the LIRO image was zero, so this run does not depend on it.
- IRQ wiring re-check against QEMU's `arm_gic`: `gic_set_irq()` maps an external input line `N` to
  INTID `N + 32`; SPIs use the SPI number as the `qdev_get_gpio_in()` line. GPE `SPI 22 + 2n + c`
  therefore is INTID 54..57, which is Linux IRQ `0x36..0x39`, matching the av-cam handler table
  (E9207). The lines are level `(status & enable) != 0` and stay low because no source sets a
  status bit. No message is injected.

## 6. Regression and tests

- Baseline without `av-cam.bin` (`run-p-baseline-1`, new binary): `Magic unmatched 0 != 4c49524f`,
  `tsk_entry_1st() error`, `CGL-VERSION`, 73 C-FIFO packets, last packet
  `0x48000001, 1, 0xdecaface`, `nflasha22` mount at 12.73 s, then the 20 s UART stall. This is the
  E9206 result; the timer and PLL changes do not alter it.
- Full offline suite on this host (Python 3.15, macOS): `Ran 2758 tests`, 344 skipped. Before the
  map/status bookkeeping below it reported 9 failures and 2 errors; all non-environmental failures
  were the three unassigned E9205-E9207 records and the stale status card. `test_camera_gui_window`
  cannot import `_tkinter` in this Python build (environmental, not a repository regression).
  After the map/status refresh the suite is re-run; the result is recorded in the status snapshot.

## 7. Next boundary

1. `0x01000000` in GPE `+0x14`: execute the queued commands in a PE model, or add an explicit
   contract that marks them as not executed and a consumer-side policy. Do not set the bit or post
   to `0x820888` without that decision.
2. GPE VMState: a snapshot taken after the GPE init reloads the FIFO/register state as reset.
   Either convert `A6700Gpe` to a QEMU device with VMState, or save snapshots before the GPE init.
3. Timer `+0x14` capture, compare/reload and any timer interrupt line are unmodelled; only add
   them from an observed contract.

## Commands

```sh
A=artifacts/a6700-boot
# timer-only / PLL PC sampling (monitor unix socket)
QBIN=$A/qemu/qemu-system-aarch64.pre-timer R=$A/run-pc-timer-pre artifacts/a6700-boot/analysis/sample_run.sh
QBIN=$A/qemu/qemu-system-aarch64 R=$A/run-pc-sample-1 artifacts/a6700-boot/analysis/sample_run.sh
# full path
EXTRA_QEMU="-device loader,file=$A/av-cam.bin,addr=0x401000000,force-raw=on" STALL=25 \
  $A/run_until_crash.sh $A/run-p-pll-1 4 1
# baseline
STALL=20 $A/run_until_crash.sh $A/run-p-baseline-1 4 1
# build
sh emulators/qemu-a6700/install_machine.sh ~/qemu-a6700-build/qemu-10.0.0
ninja -C ~/qemu-a6700-build/qemu-10.0.0/build qemu-system-aarch64
```

Host note: copying the ad-hoc signed `qemu-system-aarch64` over an existing file kept the
destination's FinderInfo xattrs and macOS killed the binary (`Killed: 9`); remove the destination
first, copy, then `xattr -c`. The installed binary hashes are `ef247e8b...ecb98` (timer only) and
`e25bfc98...218f` (timer + PLL lock); the pre-timer binary is `cedd20da...f89f`.

Not verified on the camera.
