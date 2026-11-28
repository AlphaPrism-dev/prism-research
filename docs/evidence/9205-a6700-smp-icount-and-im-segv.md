# E9205: a6700 SMP icount workaround, `im.elf` SEGV root cause and the GPE FIFO boundary

Date: 2026-11-28. Emulation only (QEMU 10.0.0 `sony-a6700`). No camera access. Inputs are the
local captures under the git-ignored `artifacts/a6700-boot/` (identities in E9202).

## 1. SMP>1 page corruption and the icount workaround

Observation (prior runs in this session, receipts kept):

- SMP>1 runs without `-icount` sometimes fault in `busybox` early in user space. The exception
  monitor shows the right code at the wrong pages: a virtual page holds the content of another
  file page (wrong page-to-content pairing), so the fault is guest page-content corruption, not a
  bad binary. Fault counts per run family: `run-x-b-*` 3/6 `busybox`, `run-k-smp2-*` 1/8,
  `run-s-a-*` 1/4, `run-s-b-*` 1/5, `run-s-c-*` 1/2.
- With `-icount shift=N,sleep=off` (`run-i0-a0-*`, `run-i1-a1-*`, `run-i3-a3-*`; N = 0, 1, 3,
  SMP=4, `Total of 4 processors activated`) every run that finished (8 of 8: `i0-a0-1`,
  `i1-a1-1/2`, `i3-a3-1..5`) reached `im.elf` without a `busybox` fault. `i0-a0-2`, `i1-a1-3`
  and `i3-a3-6` were stopped before a marker and are not counted.
- `emulators/qemu-a6700/run_first_boot.sh` therefore adds `-icount shift=1,sleep=off` when
  SMP>1 (`NOICOUNT=1` disables it).

Inference: the corruption depends on host-time-driven virtual time across vCPUs. The guest
ordering assumption that breaks is not identified. icount is a workaround, not a fix.

## 2. The `im.elf` SEGV at `...9d0` (runs without the backup hand-off)

Observation (`run-i3-a3-1/uart0.log`, same in every `...9d0` run):

- `SEGV (PC=0x7f9fd4a9d0)`, `DABT (lower EL) (0x92000006) at 0x0`, `x0 = 0`,
  `lr = 0x7f9fd4aa48`. The maps put PC in `libMWF.so` (base `0x7f9fd0a000`): offset `0x409d0` =
  `MonQueue::GetQueueRemain()`, first instruction `ldp x1, x2, [x0]`. This is a load through a
  NULL `this`, not a NULL function-pointer call.
- Call chain (FP stack): `MonQueue::IsNearlyFull` (`0x40a48`) <- `MonDrv::PutcharSub`
  (`0x3f4c0`, loads the output-queue pointer from GOT `0x63e50`) <- `MonDrv::PutsNoCR` <-
  `Monitor::Init` <- `MWF::Initialize` (`0x27d90`) <- `im.elf`.
- `MonDrv::Init` (`0x3f1dc`) reads `Backup_read_8Byte(0xFA0028)` (FixedAreaTop) and
  `Backup_read_8Byte(0xFA005D)` (FixedAreaSize), opens `/dev/mem` and `mmap`s that area. Only
  on success does it construct the two `MonQueue`s and store them in GOT `0x63e88`/`0x63e50`.
  On failure it prints `ERROR : Failed to mmap!` and returns without them. The UART shows
  `[ulogio] failed to load config from driver!`, `FixedAreaTop : 00000000`,
  `FixedAreaSize : 00000000`, `ERROR : Failed to mmap!` right before the SEGV, and
  `backup_init() error` appears twice in these runs.
- With the boot-loader copy of `Backup.bin` at `PA 0x404000000` (`run_until_crash.sh ... 1`):
  `FixedAreaTop : 10268000`, `FixedAreaSize : 0007C000`, `Logical Addr : 0x7f90a2c400`, and no
  `...9d0` SEGV (`run-m-smp1-bk-1`, `run-m-smp4-bk-1`).

Root cause: the `...9d0` SEGV comes from the missing boot-loader backup hand-off. It is the
fault the README already recorded, and these runs were started with `with_backup = 0`. It is not
related to dwc3.

## 3. With the backup hand-off: SMP=1 vs SMP=4

- SMP=1 (`run-m-smp1-bk-1`): `osal_set_cpuset_cpus write(<pid>) ln=3, err=-28` (ENOSPC) repeats.
  Inference: the cpusets name CPUs that are absent with one vCPU, so attaching a task fails.
  `usb_portMonitor.ko` init fails (`insmod: ... Cannot allocate memory`), but its kernel thread
  `UsbPortMonitor` (pid 431) keeps running in the freed module text and takes
  `IABT (current EL) (0x86000007)` at `pc 0xffffff8000a15718`. This is the "UsbPortMonitor NULL
  call" of commit 48de0e5. It is an SMP=1 artefact: with SMP=4 the module loads and no cpuset
  error appears. dwc3 `-19` is still logged, but it does not cause this fault.
- SMP=4 + icount (`run-m-smp4-bk-1`, stock `artifacts/a6700-boot/qemu` build): the MonDrv init
  succeeds, then `LIRO (liro) ... Magic unmatched 0 != 4c49524f` / `tsk_entry_1st() error`
  (nothing at `PA 0x401000000`: another boot-loader hand-off, not handled here), then
  `Unhandled fault: synchronous external abort (0x92000050) at 0x0000007f79363280`, and the
  UART stalls.

## 4. The synchronous external abort: unmapped `0xF2000000..0xF5FFFFFF`

Method: a scratch-only QEMU build (`target/arm/tcg/tlb_helper.c`
`arm_cpu_do_transaction_failed` logs PA/VA/PC, the registers, and the 4 KiB code pages at PC and
LR). This is a diagnostic patch and is not in the repository. The code page was matched
byte-for-byte against the files of `nflasha15` `/lib` (debugfs `rdump`, read-only).

Observation (`run-m-smp4-bk-4`, `run-m-smp4-bk-5`): `pa=0xf3400280`, 4-byte store, EL0,
`x2 = 0x15`, `x23 = 0xf3400080`. The page is `libgpe.so` file offset `0xe000`, and PC is
`DrawCompGpe1_core0+0x124` (`0xe3b0`, `str w2, [x0, x1]`). The function maps
`GetLogicalAddress(0xF3090000, 0x20000)` (GPE registers) and `GetLogicalAddress(0xF3400080,
0x900)`, then stores `0x15` to the table entries `0xF3400280` and `0xF3400080` (tables at
`0x16020` = {`0xF3400080`, `0xF3400140`} and `0x16028` = {`0xF3400280`, `0xF3400340`}, indexed
by GPE), then calls `Gperm::Init`. The machine mapped nothing at `0xF2000000..0xF5FFFFFF`, so
QEMU returned a decode error. The same addresses are the clock/reset block `0xF3400000` on
CXD90045 (`sony_a6400.c` `CXD90045_SUGI_CLK_BASE`, readback `0x15` at `+0x80`). That is a lead
only: the CXD90057 register semantics are not verified.

Patch: `emulators/qemu-a6700/hw/arm/sony-a6700.c` adds
`create_unimplemented_device("a6700-f2", 0xF2000000, 0x04000000)`. This follows the policy of
the existing `a6700-soc` window: reads return zero and every access is logged under
`-d unimp`. It is a discovery window, not a register model.

## 5. Next boundary: GPE command-FIFO free count at `0xF3090000 + 0x0`

Observation (`run-m-smp4-bk-f2-1`, scratch build with the patch): there is no external abort.
`CGL-VERSION: "20180404MCA"` is printed, then the UART stalls. `unimp.log` has 13 `a6700-f2`
writes: `0xF3400280`/`0xF3400080` <- `0x15`, then GPE0 `+0x0C` <- 0, `+0x10` <- `0xFFFFFFFF`,
`+0x100` <- 0, `+0x104` <- `0xFFFFFFFF`, `+0x18` <- 7, `+0x58/+0x70/+0x74/+0x7C/+0x80/+0x84` <- 0.
After those, 6.8 M reads of `0xF3090000 + 0x0` follow.
`cglWaitCFifoAvailableMC` (`libgpe.so 0x13edc`) reloads the free-entry count from register
`+0x0` until it covers the request. A zero read therefore means "FIFO full" forever.

Not done: the GPE (2D drawing engine with a command FIFO) is not modelled. A constant non-zero
free count would discard commands and would be a fabricated success, so it was not added.
Next steps are the CXD90057 GPE register contract (FIFO count, `cglReadMemReg32MC(+0x18)` bits
0/1 in `cglInitMC`, interrupt/completion), the LIRO image hand-off at `PA 0x401000000`, and the
dwc3 core ID registers.

Continued in E9206 (`9206-a6700-gpe-fifo-model.md`): GPE register contract and a
FIFO-accounting model; the boundary moves to the PE-sync interrupt message.

## Commands

```sh
# boot (stock build), with / without the Backup.bin boot-loader copy
STALL=8 artifacts/a6700-boot/run_until_crash.sh run-m-smp1-bk-1 1 1
STALL=8 artifacts/a6700-boot/run_until_crash.sh run-m-smp4-bk-1 4 1
# diagnostic / patched scratch build: same runner with QDIR=<scratch build dir>, STALL=20
# (the logging build is slower in wall time; STALL=8 stopped run-m-smp4-bk-2/-3 in a
# legitimate 4 s virtual-time gap before the fault, so those receipts are failures)
llvm-objdump -d -C libMWF.so / libgpe.so     # files dumped read-only with debugfs from nflasha15
```

Failures kept: `run-m-smp4-bk-2`, `run-m-smp4-bk-3` (stall cut-off too short for the logging
build). Repeatability: the PA/PC of the external abort were identical in `-bk-4` and `-bk-5`.
Not verified on the camera.
