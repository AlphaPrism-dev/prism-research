# E9206: a6700 GPE register contract from `libgpe.so` and a FIFO-accounting model

Date: 2026-11-28. Emulation only (QEMU 10.0.0 `sony-a6700`). No camera access. Follows E9205
section 5 (boundary: `cglWaitCFifoAvailableMC` polls `0xF3090000 + 0x0` and reads 0 forever).

## Inputs

- `libgpe.so` from `nflasha15` `/lib` (dumped read-only with `debugfs rdump`, originals not
  modified), 106,520 bytes, SHA-256
  `f2d0ab0b6c2c2b07805f53d24ff2cdffc375dd5c773454586aaefb8e6f8db141`.
- `nflasha15` `/kmod` (120 `.ko` files, dumped read-only the same way) and
  `artifacts/a6700-boot/cxd90057.dtb` (decompiled with `dtc`).
- Tools: `llvm-objdump -d -C`, `llvm-readelf -r`, `llvm-nm -D`.
- Prior work: `knowledge_map query gpe` / `sugilite` returns only the CXD90045 GPES BAR at
  `0xF1000000` and the DMP SMAPH-S30 `grm_gles` path (E0313, E0314, E0530). That is a different
  GPU with a different register map, so it was not used. `cgl`, `libgpe`, `CFifo` and
  `0xF3090000` have no map entry.

## 1. Register contract (observation: static disassembly)

All register accesses go through `CglCFifoBase[gpe]` (GOT `0x28f40` -> `0x2b2e8`).

| Item | Evidence |
|---|---|
| GPE0 base `0xF3090000`, GPE1 base `0xF3190000` (+ `phys2virt_offset_reg`) | `pltInitMC` `0x13e38`, `0x13e74` |
| Register accessors mask the offset to 20 bits | `cglReadMemReg32MC` `0x13448`, `cglWriteMemReg32MC` `0x13390` |
| C-FIFO data port: `+0x0` for FIFO 0, `+0x120` for FIFO 1 (default put function) | `0x132ac..0x132c8` (`csel 0x120 / 0`, `str w2, [x1, x0]`) |
| C-FIFO free-entry count: 32-bit read of `+0x0`, used for both FIFO indices | `cglWaitCFifoAvailableMC` `0x13f44..0x13f48`, `cglSyncCFifoAvailableMC` `0x13ec0` |
| Wait semantics: loop until cached count >= request, then subtract the request | `0x13f20..0x13f30` |
| S-FIFO data port and free count: `+0x60` | put `0x131bc`, `cglWaitSFifoAvailableMC` `0x140cc`, sync `0x14054` |
| Busy register `+0x20`: `cglWaitBusyMC` waits for bits to clear | `0x1417c` -> `cglWaitMemRegBitsOffMC` `0x13df4` |
| Interrupt enable `+0x0C`, interrupt clear `+0x10` (core 0); `+0x100`/`+0x104` for core 1 | `cglWaitIntrOnMC` `0x13ca0` (`+0x10`), `0x13cc0` (`+0x0C`); MM init table |
| `+0x18` config: bit 0 selects the `0xDECAFACE` C-FIFO terminator, bit 1 the S-FIFO one | `cglInitMC` `0x12bd0..0x12c00`, `cglWriteMemReg32MC` `0x13398` |
| MM init table (11 offset/value pairs at file `0x16f10`) | `+0xC=0, +0x10=~0, +0x100=0, +0x104=~0, +0x18=7, +0x58/+0x70/+0x74/+0x7C/+0x80/+0x84=0` |

Largest single C-FIFO wait: `cglWriteCFifo32AMC`, `cglWriteCFifo16AMC` and
`cglWriteCFifo8APMC` split bursts into chunks of at most 60 (`0x3c`) words (`0x12f44`, `0xf378`,
`0x11c68`) and wait for the whole chunk. A free count that never reaches 60 would therefore
deadlock those paths, so the hardware depth is at least 60. The exact depth is not in the code.

C-FIFO command packet (PE register write, `cglWritePERegsMC` `0xe66c..0xe6b4`): header
`0x48000000 | (reg << 12) | count` (count <= 0xFFF), then `count` data words, then `0xDECAFACE`
when the terminator flag is set. S-FIFO SPC register write (`cglWriteSPCReg1MC` `0xec70`): header
`0xB000 | ((reg & 0xF) << 16)`, data, terminator, then `0xD000` after enabling interrupt bit
`0x10000000`.

Completion path: `cglWaitIntrMC` (`0x13bd4`) -> `IntrWaitBitCore` (`0x155a0`) blocks in
`osal_rcv_msg_tmo(queue, ..., -1)` until a message carries the requested bit. The queue is
`0x820886`/`0x820887` (GPE0/GPE1) for bit `0x800` and `0x820888`/`0x820889` otherwise
(`0x15578..0x155f8`). Completion is a message, not a register poll. `cglPEUnitSyncMC` (`0x11914`)
enables bit `0x01000000`, writes PE register 0 and waits for that bit.

Not found:

- No GPE kernel driver: none of the 120 `/kmod` modules contains `gpe` or the GPE base
  (`grep -a`; the only `gpe` hit is the `os_tsk_sigpending` string in `liro.ko`). The DTB has no
  node for `0xF3090000`, `0xF3190000` or `0xF3400000`.
- No producer for queues `0x820886..9`: neither the queue ID as a data word nor a
  `mov #0x886` / `movk #0x82, lsl #16` pair occurs in `nflasha15` `/lib`, `/bin`, `/kmod` or the
  initrd outside `libgpe.so`. Inference (not verified): the GPE interrupt is serviced outside
  Linux user space, possibly by the LIRO image that is missing at `PA 0x401000000` (E9205 3).

## 2. Model (`emulators/qemu-a6700/hw/arm/sony-a6700.c`, `a6700_create_gpe`)

- Two blocks, `0xF3090000` and `0xF3190000`, size `0x20000` (the size `im.elf` maps), over the
  `a6700-f2` discovery window.
- `+0x0` read returns `64 - fill` (C-FIFO), `+0x60` read returns `64 - fill` (S-FIFO). Depth 64
  is an assumption: the smallest power of two that satisfies the derived lower bound of 60.
- Writes to `+0x0`, `+0x120` (C-FIFO 0/1, shared count because the library reads one count) and
  `+0x60` (S-FIFO) are accepted, logged under `-d unimp` as `not executed`, and counted. A write
  into a full FIFO is logged under `guest_errors` and dropped.
- A `QEMU_CLOCK_VIRTUAL` timer drains all pending words 1000 ns after the first one (fixed
  latency, an assumption, not a timing model) and logs `drained ... NOT executed, no completion`.
- Commands are not interpreted. No interrupt, no message and no status bit is produced. Every
  other register stores and returns the written value and logs each access (`+0x18` read back as
  written is needed by `cglInitMC`; it is a config register in the library's use). Busy `+0x20`
  is never set, so it reads 0.

## 3. Verification

Scratch tree (`scratchpad/qsrc/qemu-10.0.0`, with extra scratch-only `pl330-rd/-wr` and
`sdhci-cmd/-win` logging; repository `sony-a6700.c` copied in, `ninja qemu-system-aarch64`),
SMP=4, icount, Backup.bin:

```sh
QDIR=<scratch>/myqemu STALL=20 artifacts/a6700-boot/run_until_crash.sh run-n-smp4-bk-gpe-1 4 1
```

Observation (`run-n-smp4-bk-gpe-1/unimp.log`, `uart0.log`):

- `CGL-VERSION: "20180404MCA"` is printed. The MM init writes appear as `a6700-gpe0` writes,
  `+0x18` reads back `0x7`, busy `+0x20` reads 0 (9 times).
- 73 C-FIFO packets follow (`0x48020001, 0x00000000, 0xdecaface`, ...; 72 from the
  `cglInitPERegsMC` table plus one), each drained by the timer. No overflow, no `a6700-gpe1`
  access. `cglWaitCFifoAvailableMC` no longer loops: the 6.8 M `+0x0` reads of E9205 are gone.
- The last GPE accesses are `write +0x10 <- 0x1000000`, `write +0x0C <- 0x1000000`, then packet
  `0x48000001, 0x00000001, 0xdecaface` (PE register 0 <- 1). This is the `cglPEUnitSyncMC`
  sequence (`cglWaitIntrOnMC(0x01000000)`, `cglWritePEReg1MC`).
- The kernel and other processes continue (`SCSI subsystem initialized`, `usb-storage`,
  `nflasha22` FAT mount at 12.46 s; pl330/eMMC traffic in the log) and then the UART is silent
  for 20 s (`stall.txt`).

Inference: `im.elf` is now blocked in `IntrWaitBitCore` waiting on queue `0x820888` for bit
`0x01000000` (the next instruction after the logged packet in `cglPEUnitSyncMC` is
`cglWaitIntrMC` at `0x1196c`). The thread state was not read (no gdbstub run), so this is not
proven.

Clean build (no scratch logging): a fresh extract of the QEMU 10.0.0 tarball (SHA-256
`22c07560...3896`), `install_machine.sh` (repository `sony-a6700.c` plus its three patch scripts),
configured with the `build_qemu.sh` options plus `--disable-pvg`, and `ninja qemu-system-aarch64`.
Installed as `artifacts/a6700-boot/qemu/qemu-system-aarch64` (SHA-256 `539cb4ab...a3ac`); the
previous binary is kept as `qemu-system-aarch64.pre-gpe` (SHA-256 `5309f033...6e6e`).

```sh
STALL=20 artifacts/a6700-boot/run_until_crash.sh run-n-smp4-bk-gpe-clean-1 4 1
```

Observation (`run-n-smp4-bk-gpe-clean-1`): same result as the scratch run: `CGL-VERSION`, 73
C-FIFO packets, no overflow, last packet `0x48000001, 0x00000001, 0xdecaface`, the `nflasha22`
FAT mount at 12.67 s, then a 20 s UART stall. The drain timer split the last packet into 2 + 1
words here (3 in the scratch run): the drain point depends on virtual time, the packet content
does not.

Build failures kept as receipts: `install_machine.sh` stops at its `sed -i ".../a ..."` (GNU sed
syntax, BSD sed on macOS: "undefined label"); the meson line was added by hand in the scratch
tree. The first clean build failed in `hw/display/apple-gfx.m` (`PGTask_t` obsoleted in the
macOS 27 SDK); `--disable-pvg` avoids it. `build_qemu.sh` also uses `nproc`, which macOS lacks.
`run_until_crash.sh` now takes `QDIR` (default `artifacts/a6700-boot/qemu`).

## 4. Next boundary

The PE-unit sync interrupt (`0x01000000`) must arrive as an OSAL message on queue `0x820888`.
Its producer and the GPE IRQ line are unknown (no DT node, no kernel driver). Next steps: identify
the producer of queues `0x820886..9` (LIRO image hand-off at `PA 0x401000000`, `osal_uipc.ko`),
and the GPE interrupt status register. A completion must not be injected until that contract is
known and the commands are executed or explicitly marked as not executed.

Not verified on the camera.

Continued in E9207 (`9207-a6700-liro-avcam-gpe-interrupt-path.md`): the queue `0x820886..9` producer is
the LIRO image `av-cam.bin` (IRQ handlers for Linux IRQ 0x36..0x39); status/clear/IRQ wiring added.
