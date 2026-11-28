# E9207: a6700 GPE interrupt messages come from the LIRO image `av-cam.bin`

Date: 2026-11-28. Emulation and static analysis only (QEMU 10.0.0 `sony-a6700`). No camera
access. Follows E9206 section 4 (boundary: `im.elf` waits in `IntrWaitBitCore` on queue
`0x820888` for bit `0x01000000`; no producer of queues `0x820886..9` in Linux user space or
kernel modules; LIRO reports `Magic unmatched 0 != 4c49524f`).

## Inputs

- `av-cam.bin` from the `nflasha3` FAT of the 2.00 update
  (`~/Downloads/bionz-x-research/artifacts/firmware/a6700-complete/images/nflasha3.bin`, read
  with `mcopy`, image not modified), 13,805,416 bytes, SHA-256
  `d31bdf03e736da47a1195170e8a72a00a3559ee594ac99799e070d5fa30080ad`. Copied to
  `artifacts/a6700-boot/av-cam.bin`. The same FAT holds `vmlinux.bin`; its SHA-256 (`bf878384...6da`)
  equals the `artifacts/a6700-boot/vmlinux.bin` the machine boots, so the image pair is identity
  matched. Other files in that FAT: `adam_app.bin`, `bonobo.bin`, `bt_firm.hcd`, `wole_app.bin`,
  `sabin/idt_cam.bin` (not examined further).
- `liro.ko` from `nflasha15` `/kmod` (E9206 dump), `vmlinux.bin`, `kemco.txt`, the DTB.
- Tools: capstone 5 (AArch64), `llvm-objdump -d -r`, `llvm-nm`, `mtools`, small Python scans
  (`movz/movk`, `adrp/add` cross references, `__ksymtab` lookup).
- Map: `knowledge_map query LIRO` gives the CXD90045 picture (E0028, E0644, E0656): `liro.ko`
  runs `av-cam.bin` (`ORIL` image) in kernel context. Used as a lead only; everything below was
  checked on the a6700 files.

## 1. What the LIRO image is and who loads it (observation, static)

- `av-cam.bin` starts with the LIRO function table: word 0 `0xffffffc001000058`, then `ORIL`
  (`0x4c49524f`, the magic `liro.ko` checks) and version 5, then pointers into
  `0xffffffc0010000xx`. The run log prints the same table once the image is present (section 4).
- `liro.ko` prints `Param:adrs=401000000, debug=0, delay=0` and `entry point:ffffffc001000000`.
  `kemco.txt` reserves `memrsv=0x01000000@0x401000000:ex` (16 MiB, executable); the image is
  13.2 MiB.
- `liro.ko` has parameters `adr`, `load`, `fn` and calls `filp_open`/`vfs_read` only on the
  `load=1` path. `im.elf` holds the format `"%s adr=0x%lx %s %s"` and the optional debug suffix
  `"fn=/system/av-cam.bin load=1 debug=1"`. The logged boot uses `debug=0` (no `load`), so the
  module expects the image to be in RAM already. No other `nflasha15` binary, `vmlinux.bin` or the
  initrd contains `av-cam`.
- Inference: like `Backup.bin` (commit 48de0e5), the boot loader copies `av-cam.bin` from
  `nflasha3` to `PA 0x401000000` before the kernel starts. The boot loader itself was not
  disassembled, so this hand-off is inferred, not observed.

## 2. Who posts to queues `0x820886..9` (observation, static)

`av-cam.bin` (load VA `0xffffffc001000000` = file offset 0; the image uses the fixed I/O VA
`0xffffffff_Fxxxxxxx` for physical `0xFxxxxxxx`):

| Function (VA) | Registers | Queue | Behaviour |
|---|---|---|---|
| `0x...12eb988` GPE0 core 0 | `0xF309000C` enable, `+0x14` status, `+0x10` clear | `0x820886` (bit `0x800`), `0x820888` (other bits) | `pending = enable & status`; message word = `0x800` or `pending & ~0x800`; after a send it masks the sent bits in `+0x0C`; finally writes `pending` to `+0x10` |
| `0x...12ebac8` GPE0 core 1 | `+0x100` enable, `+0x108` status, `+0x104` clear | queue 0 | same pattern (`Intr1WaitBitCore` in `libgpe.so` also waits on queue 0) |
| `0x...12ebbe4` GPE1 core 0 | `0xF319000C`, `+0x14`, `+0x10` | `0x820887`, `0x820889` | same |
| `0x...12ebd24` GPE1 core 1 | `0xF3190100`, `+0x108`, `+0x104` | queue 0 | same |

This matches the consumer in `libgpe.so` (`IntrWaitBitCore` `0x155a0`, `cglWaitIntrOnMC` writes
`+0x10` then `+0x0C`, E9206 section 1). The E9206 scan missed these producers because it looked for
`movk #0x82, lsl #16`; `av-cam` builds the ID as `movz #0x82, lsl #16; movk #0x886`.

Registration: the 32-byte records at `0xbd8e08` (58 entries, loop at `0x...102f950`) hold
`{irq, 0, handler, 1}`; the GPE handlers are entries with IRQ `0x36`, `0x37`, `0x38`, `0x39`.
The IRQ number is passed unchanged through the `liro.ko` service table to `os_request_irq`
(`liro.ko 0x1378`), which calls the kernel's `subsys_request_irq` (`vmlinux`
`0xffffff80083213d8`, from `__ksymtab`). That function calls `irq_to_desc(irq)` directly and then
`request_threaded_irq`, so `0x36` is a Linux IRQ number. `liro init gpe0/gpe1` (`0x...12ec1e4`,
`0x...12ec2dc`) disable IRQ `0x36/0x37` (`0x38/0x39`), write `0x79ffde34` to `+0x10` and
`0x1c3368f0` to `+0x104`, and enable them again. Both masks contain bits `0x800` and
`0x01000000`.

IRQ number to GIC line: the boot log prints `NR_IRQS:512` and `ttyAMA0 ... (irq = 250)` for DT
`interrupts = <0 0xda 4>`, and likewise 251..254 for SPI `0xdb..0xde`. So this kernel numbers
IRQs as GIC INTIDs (SPI + 32). Inference: GPE0 core 0/1 = INTID 54/55 = SPI 22/23; GPE1 = SPI
24/25. The DTB has no GPE node because the IRQs are requested by number, not through the DT.

Answer to E9206's open question: the GPE completion messages are posted by `av-cam.bin`'s IRQ
handlers, which run in kernel context on the Linux CPUs under `liro.ko`. There is no separate
sub-core in this path. They post only when the GPE status register has a bit that is also
enabled.

## 3. Patch

- `emulators/qemu-a6700/hw/arm/sony-a6700.c` (`a6700_gpe_update`, `a6700_create_gpe`):
  status `+0x14` (core 0) / `+0x108` (core 1) is read-only and returns the internal status;
  `+0x10` / `+0x104` clear the written status bits; each core drives a level line
  `(status & enable) != 0` to GIC SPI `22 + 2*gpe + core`. No source sets a status bit, because
  the FIFO model still does not execute commands, so the lines stay low. No message is injected.
  Plus `#include "hw/irq.h"`.
- LIRO preload: no code change. The runner's `EXTRA_QEMU` adds
  `-device loader,file=$A/av-cam.bin,addr=0x401000000,force-raw=on`, the same hand-off method as
  `Backup.bin`.

## 4. Verification

Clean tree `scratchpad/qclean/qemu-10.0.0` (E9206), repository file copied in,
`ninja qemu-system-aarch64`. Installed as `artifacts/a6700-boot/qemu/qemu-system-aarch64`
(SHA-256 `cedd20da...f89f`); previous binary kept as `qemu-system-aarch64.pre-gpeirq`
(`539cb4ab...a3ac`, the E9206 clean binary).

```sh
A=artifacts/a6700-boot
# LIRO only, previous binary
EXTRA_QEMU="-device loader,file=$A/av-cam.bin,addr=0x401000000,force-raw=on" STALL=20 \
  $A/run_until_crash.sh run-o-smp4-bk-liro-1 4 1
# new binary: regression without the image, then with it
STALL=20 $A/run_until_crash.sh run-o-smp4-bk-gpeirq-1 4 1
EXTRA_QEMU="...same..." STALL=20 $A/run_until_crash.sh run-o-smp4-bk-liro-gpeirq-1 4 1
```

Observations:

- `run-o-smp4-bk-gpeirq-1` (no image): same as E9206: `Magic unmatched`, `CGL-VERSION`,
  219 C-FIFO words (73 packets), last accesses `+0x10 <- 0x1000000`, `+0x0C <- 0x1000000`, the
  `nflasha22` mount at 12.67 s, 20 s UART stall. The patch does not change the boundary.
- `run-o-smp4-bk-liro-1` and `run-o-smp4-bk-liro-gpeirq-1` (image preloaded): `liro.ko` prints
  `API support list` (`OSAL`, `Backup 2`), the entry table (`entry(pre) ffffffc00100006c`,
  `entry(main) ffffffc0010000a8`, ...), `ram ffffffc001bcf000 + 15b768`,
  `bss ffffffc001459261 + 760905`, `start entry_pre`, `end entry_pre`, `start entry_main`,
  `end entry_main` (8.97 s). No `tsk_entry_1st() error`. Then 20 s of UART silence; `im.elf` does
  not print `CGL-VERSION`, and no GPE register below `+0x11000` is accessed, so `liro init gpe0`
  has not run yet.
- During `entry_pre` the image programs `0xF30A1200..0xF30A12C4` (destination `0x0146e000`,
  length `0x760905`, `+0x11280 <- 0x20` then `0x21`, then reads `+0x11284` = 0). These addresses
  fall inside the `a6700-gpe0` window (size `0x20000` from E9206), so they are logged as
  `a6700-gpe0 +0x112xx`, but they are a different block (on CXD90045 `0xF30A` is the work-DMA
  fill engine, E0641/E0642). The fill is not executed. The file bytes in
  `0x46e000..+0x760905` are all zero, so this run is not affected.
- After `end entry_main` the log has 4.8 M (5.2 M in the second run) reads of `0xF104200C`
  (baseline: 76). `av-cam` `0x...12f5c90` reads `0xF1042000 + ch*0x1000 + 0xC` (timer channel
  counter; `+0x0` control, `+0x8` reload, written `0x1132`/`0x20000000` just before). The machine
  maps it to the read-as-zero `a6700-soc` window, so the counter never moves. Inference: a
  `av-cam` delay or time-base loop is spinning there. The PC of the spinning loop was not read
  (no gdbstub run).

  Correction (E9208 section 1): a monitor PC sample shows the spin is the kernel counter reader
  at `0xffffff8008320410` (`ldr w0, [base + 0xC]`, per-CPU table `0xffffff8008686d00`), not the
  av-cam helper. The register contract is the same.

No QEMU process was left running (runner kill, `pgrep` empty).

## 5. Next boundary

The timer block at `0xF1042000` (channels at `+0x1000` steps; the kernel writes `0x1032` to
`0xF1043000..0xF1045000`). The CXD90045 model `emulators/qemu-a6400/qemu-overlay/hw/timer/cxd4115_timer.c`
is a lead for its register layout and must be checked against the a6700 code before use. After
that: `liro init gpe0`, and then the PE-unit-sync bit `0x01000000` in status `+0x14`. Setting that
bit means the PE has processed the commands, so it must wait for a model that executes them or
for an explicit "not executed" marker policy. The GPE window should be reduced so that
`0xF30A0000` is a separate (work-DMA) device.

Not verified on the camera.

Continued in E9208 (`9208-a6700-timer-pll-and-gpe-init.md`): the timer counter model, the SCU PLL
lock, `CGL-VERSION` and the GPE-init run up to the PE-sync bit, plus the GPE window shrink.
