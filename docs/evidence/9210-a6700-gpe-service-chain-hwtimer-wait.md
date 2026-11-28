# E9210 ILCE-6700 GPE service chain: the handler is registered, task 1 waits on the hwtimer wakeup

Date: 2026-11-28. Emulation and static analysis only (QEMU 10.0.0 `sony-a6700`,
`gpe-execute=on`). No camera access. Follows E9209 (boundary: GIC INTID 54 is not enabled and
the av-cam service start `FUN_1073518` is never reached). Inputs are the identity-matched files
of E9205-E9209 plus the guest utimer module and the WIP timer build:

| Input | SHA-256 |
| --- | --- |
| `artifacts/a6700-boot/vmlinux.bin` | `bf878384f09ac2fc7ca5cd673e7ededb803a214f3fb410e19102ce575d6b16da` |
| `artifacts/a6700-boot/av-cam.bin` | `d31bdf03e736da47a1195170e8a72a00a3559ee594ac99799e070d5fa30080ad` |
| `artifacts/a6700-boot/initrd.img` | `76e56da1585c60b3addede9e6180f8695a8aca7ab4077d3253300472df9a5a19` |
| `artifacts/a6700-boot/emmc-full.img` (canonical; former `analysis/emmc-patched.img` and `run/emmc-run.img` duplicates removed after a byte-identity check) | `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d` |
| `artifacts/a6700-boot/emmc.img` (as found) | `878ae65a6c6c7edb121bf11c989330d3ecc1705eafbf6cfea3b2e44572a3aac9` |
| `analysis/usr_full/kmod/utimer.ko` (guest module) | `4274003013e03caf83bd1e6108209566a97d417d09812daebc31519c01c18d5c` |
| QEMU `qemu-system-aarch64` (committed model, no `hwtimer-irq`) | `75c8fe832ef94c48c52ba2b64991eaed76dbcc3809a7155a069b0ebf581d9fac` |
| WIP QEMU `qemu-system-aarch64` (`-M sony-a6700,hwtimer-irq=on`, build tree) | `5c8cdda6…` (recorded prefix only; mtime 2026-11-28 20:07) |

No firmware input was modified and every new artifact is under the git-ignored
`artifacts/a6700-boot/` tree. The reports behind this record are
`artifacts/a6700-boot/analysis/fresh-session-findings.md`,
`fresh-liro-irq-findings.md`, `fresh-runtime-probe.md`, `fresh-module-deps.md`,
`fresh-vmstate-test.md`, `dma330-completion-contract.md`, `emmc-image-forensics.md` and
`hwtimer-contract-readonly.md` ("H"). H derives the timer register/IRQ contract from the guest
instructions and the WIP run `run-hwt-6`; its stale "dma330" label and its "necessary but not
sufficient" inference are superseded by section 6 here and by `dma330-completion-contract.md`.
The committed and WIP binaries are different builds: all runs cited for guest behavior in this
record use the committed `75c8…` binary unless the run name says `run-hwt-6`.

## 1. Correction to the E9209 boundary: the GPE handler is registered

E9209 stated that the command service "has no registered GPE handler" and that the missing step
was the service start. The registration half of that statement is wrong and is corrected here.
The missing step is the **unmask** of an already-registered handler.

Observations:

- `/proc/interrupts` contains exactly **58** `liro-*` actions, all with count 0, including
  `54: 0 0 0 0 GIC-0 54 Level liro-54`.
- The 58 actions come from the static table at `0xffffffc001bd8e08`, stride `0x20`, swept by
  `def_inh` from `FUN_102f934`:

  ```
  entry 0: INTNO 54   handler 0xffffffc0012eb988   cpu 1    <-- GPE0 core0
  entry 1: INTNO 55   handler 0xffffffc0012ebac8   cpu 1    <-- GPE0 core1
  entry 2: INTNO 56   handler 0xffffffc0012ebbe4   cpu 1    <-- GPE1 core0
  entry 3: INTNO 57   handler 0xffffffc0012ebd24   cpu 1    <-- GPE1 core1
  ```

  `FUN_102f934` iterates `off = 0 .. 0x740` step `0x20` (0x740/0x20 = 58) and calls the OSAL
  slot `+0x2f8` (`def_inh`) with `(intno, &table + 8 + off)`.
- The kernel wrapper `subsys_request_irq` (`0xffffff80083213d8`) calls
  `irq_modify_status(irq, 0, 0x1400)`, which sets bit 12 (`IRQ_NOAUTOEN`) before delegating to
  `request_threaded_irq`. `__setup_irq` (`0xffffff80080ec168`) tests bit 12 and takes the
  `desc->depth = 1` branch, so `irq_startup()` (and therefore any `GICD_ISENABLER` write) is
  skipped. Installing the action and unmasking the line are two different operations here.
- The only unmask of INTID 54/55 is `FUN_ffffffc0012eb880(0)`:
  `dis_int(0x36)`, `dis_int(0x37)`, GPE0 stores `0xF3090010 <- 0x79ffde34` and
  `0xF3090104 <- 0x68f01c33`, then `ena_int(0x36)`/`ena_int(0x37)`. `ena_int(n)` writes
  `0xfffffffff13a1100 + (n>>5)*4`; for `n = 0x36`/`0x37` that is `0xfffffffff13a1104`,
  `GICD_ISENABLER1`, bits 22/23 (INTID 54/55). `GICD_ISENABLER0` bit 22 would be INTID 22.

So the E9209 boundary is refined: `def_inh` already registered the liro trampoline with
`dev_id = 0x12eb988` on INTNO 54, the line is masked on purpose, and the firmware-owned
`ena_int` in `FUN_12eb880(0)` is the enable that never runs.

## 2. The consumer of the `0xbcf310` RW word: a task descriptor, not a function pointer

`0xffffffc001bcf310` is the `+0x70` field of a `0x130`-byte task descriptor at
`0xffffffc001bcf2a0` (descriptor index 2 of the 76-entry table at `0xffffffc001bcf040`):

| offset | value | meaning |
| --- | --- | --- |
| `+0x00` | `1` | descriptor present |
| `+0x10` | `0x10` | state word, bit 4 = suspended |
| `+0x28` | `3` | task id |
| `+0x2c` | `5` | initial priority |
| `+0x68` | `0` | entry argument |
| **`+0x70`** | **`0xffffffc001073518`** | **entry `FUN_1073518`** |
| `+0x78` | `5` | priority |
| `+0x7c` | `0x1000` | stack size |
| `+0x88` | `2` | CPU affinity (CPU 2) |

`initSCT` (`FUN_102d71c`, part of `entry_pre`) sweeps the table with `FUN_102f860`:

```c
puVar1 = &DAT_ffffffc001bcf040;   /* 0xbcf040 */
lVar2 = 0x4c;                     /* 76 entries */
do {
    FUN_102e728(*(u32 *)(puVar1 - 8), puVar1);   /* CRE_TSK(id, entry) */
    puVar1 += 0x130;
} while (--lVar2);
```

`FUN_102e728` is an API-table thunk: `[0xffffffc001000020] = 0xffffffc0010001a4`, and slot 0
(`+0x48`) is `0xffffffc0010001ec`, installed by liro `FUN_0010a048` ("tsk_entry") as
`CRE_TSK`. `CRE_TSK` in liro.ko (`FUN_00104240`) stores the descriptor, creates the kernel
thread `kliro_3` with the liro trampoline `FUN_00102bb8` on CPU 2, and sets priority 5.

The trampoline is the only consumer of `+0x70`:

```c
while (entry == task_table[id-1] && ((*(u64 *)(entry + 0x10) >> 4) & 1))
    schedule();                                  /* stay suspended */
...
(**(code **)(entry + 0x70))(*(u64 *)(entry + 0x68));   /* FUN_1073518(0) */
```

Observations: the guest has `/proc/542/comm = liro-kliro_3`, parked in `set_prio` (the
trampoline's suspend loop), and 250+ `liro-kliro_*` kernel threads exist. There is no static
code or data cross-reference to `0x1bcf310`; the dispatch is the indirect `+0x70` call with the
descriptor supplied by `CRE_TSK`.

## 3. The service chain and its ordering

The full path is present and ordered; the branch that must release task 3 is static and
unconditional:

```
entry_main FUN_ffffffc00102e0d0
  -> FUN_102f980                             act_tsk(1); return 0
       liro trampoline wakes task 1
  -> task 1 FUN_102fb00                      descriptor 0xbcf040, id 1
       -> 0x102fc68  FUN_12f00d8             PBL ADC init gate
       -> 0x102fd54  act_tsk(0x37)           ADC task, unconditional
       -> 0x102fe80  FUN_1073360
            -> 0x1073380  act_tsk(3)         clears 0xbcf2b0 bit 4
  -> liro-kliro_3 trampoline calls FUN_1073518
       -> FUN_102f49c(3,8)                   Vset_cpu(3,8)
       -> FUN_10733a0(1,1,0,0x30,2)
       -> FUN_1072388                        handler-registration block
            -> FUN_10733a0(1,2,0,0x78,0x280) GPE0 before FUN_12ec1e4
                 -> FUN_12ec1e4                 "liro init gpe0"
                      -> FUN_12eb880(0)         dis_int/GPE regs/ena_int
            -> FUN_10733a0(1,2,0,0x79,0x82)  GPE1 before FUN_12ec2dc
                 -> FUN_12ec2dc                 "liro init gpe1"
       -> FUN_1072870                        activates ~54 worker tasks
       -> FUN_102e7c8                        exd_tsk
```

`FUN_10733a0` is a boot-progress checkpoint writer (queue `0x8f013a`, command `0xbf`); it does
not register the handler. The handler was registered by the `def_inh` sweep in section 1. The
`0x78`/`0x280` checkpoint precedes the GPE0 module command and `0x79`/`0x82` precedes GPE1;
the `0x82` tag belongs to GPE1, not GPE0.

## 4. Runtime block: task 1 sleeps before `act_tsk(3)`

Observation (`run-t1`/`run-t2`, gdbstub hardware breakpoints, patched eMMC overlay):

| Address | Role | Result |
| --- | --- | --- |
| `0xffffffc00102fc68` | task 1 call site `bl 0x12f00d8` | hit at guest 9.485675 s |
| `0xffffffc0012ef5b0` | `FUN_12ef5b0(0)`, PBL ADC channel open | hit at 9.485681 s, `x0=0` |
| `0xffffffc0012ef7dc` | `osal_snd_sync_direct` call in the wait loop | hit at 9.485710 s, `x0=0x910041`, `x2=0x28f`, `x3=0x140` |
| `0xffffffc0012ef7e0` | return address of that call | **never** (44.7 s and 67.0 s runs) |
| `0xffffffc001073518` | task 3 entry | **never** (67.0 s and 2861.8 s runs) |
| `0xffffffc0012ec1e4` | `liro init gpe0` | **never** |
| `0xffffffc0012ec2dc` | `liro init gpe1` | **never** |
| `0xffffffc0012eb880` | GPE0 unmask | **never** |
| `0xffffffc0012eb988` | GPE0 IRQ handler | **never** |
| `0x00406374` | im.elf IMDB executor | 60 hits, guest 5.53-9.21 s |
| `0x00405f5c` | im.elf module entry | 60 hits, guest 5.53-10.15 s |

`/proc/540/stack` (`liro-kliro_1`) at guest 29.94 s:

```
[<ffffff80080879fc>] __switch_to+0x5c/0x80
[<ffffff80005f7094>] utimer_res_sleep+0x2c/0x68 [utimer]
[<ffffff80005f5f64>] utimer_usleep+0xcc/0x128 [utimer]
[<ffffff80005f6c9c>] utimer_dump_counter+0x24c/0x3b8 [utimer]
[<ffffff80005cb8f0>] uipc_oom+0x88/0xce0 [osal_uipc]
[<ffffff80005cd88c>] osal_snd_sync_direct+0xd4/0x328 [osal_uipc]
[<ffffffc0012ef7e0>] 0xffffffc0012ef7e0
[<ffffff8000beaebc>] os_phys_to_virt+0x74/0x88 [liro]
[<ffffff80080bd09c>] kthread+0xdc/0xf0
wchan: utimer_res_sleep
```

`/proc/542/stack` (`liro-kliro_3`) is `set_prio -> __switch_to`, i.e. task 3 is still
suspended. (`uipc_oom`, `utimer_dump_counter` and `set_prio` are nearest-symbol names; the
`osal_uipc`/`utimer`/`liro` frames and the av-cam return address `0x12ef7e0` are unambiguous.)

Two long runs confirm the state is terminal, not a slow path:

| Run | eMMC | icount | guest uptime | result |
| --- | --- | --- | --- | --- |
| `run-p-son` | patched overlay | `sleep=on` | 67.0 s (157 s wall) | all four vCPUs idle from ~34 s; no UART after 13.163 s |
| `run-p-soff` | patched overlay | `sleep=off` | 2861.78 s (267 s wall) | same idle state from wall ~84 s |

All four vCPUs report `0xffffff8008097988` (`ret` after `wfi`) with only timer-handler
excursions; PSTATE `0x600001c5` (EL1h, DAIF masked). No user-mode PC is seen after guest ~22 s.
That is an idle machine waiting on a timer that never fires, not a crash or a spin.

## 5. hwtimer evidence: registered and guest-enabled, but never fired by the model

`/proc/interrupts` from the 29.9 s run:

```
 27:  2741  9267  3147  8682  GIC-0  27 Level  arch_timer
 54:     0     0     0     0  GIC-0  54 Level  liro-54
232:     0     0     0     0  GIC-0 232 Level  hwtimer0
233:     0     0     0     0  GIC-0 233 Level  hwtimer1
234:     0     0     0     0  GIC-0 234 Level  hwtimer2
235:     0     0     0     0  GIC-0 235 Level  hwtimer3
```

- `arch_timer` (INTID 27) is the only active source.
- The guest **does enable** INTIDs 232-235: `run-hwt-6` logs four byte writes to
  `GICD_ISENABLER7` at `0x11c..0x11f` with `0x11d = 1, 2, 4, 8` (bits 8..11 of the `0x11c`
  word). The committed model never asserts those lines, which is why the `/proc/interrupts`
  counts stay 0; the guest enable and the model gap are separate facts. This replaces the
  earlier "no `0x11C` write" negative, which came from a GIC trace filter that only covered
  `0x100-0x107` (`fresh-liro-irq-findings.md:466-470`).
- No `GICD_ISPENDR` write is observed, but that trace filter never covered `0x200`, so the
  absence is not established by that run.
- No write sets `GICD_ISENABLER1` bit 22 (`0x00400000`); the final GIC debug line of the
  `sleep=on` run is `A6700GICDBG intid54 enabled=0 pending=1 level=1 target=1 ctlr=2`
  (the `sleep=off` run prints `target=2`; the handler table still requests cpu 1).
- The `a6700-timer` model at `0xF1042000` implements control/flags/compare/counter but has
  **no compare event and no IRQ output** (E9208).

The utimer wakeup therefore cannot arrive: `osal_snd_sync_direct(0x910041)` parks task 1 in
`utimer_res_sleep`, and the return address `0x12ef7e0` after the sleep is never reached.

## 6. Correction: `0xF1040000` is the PBL ADC, not DMA330

E9209/E9208 working notes called `0xF1040000` a DMA330 channel block. Static analysis of
`av-cam.bin` identifies it as the **PBL ADC**:

- The name table at `0xffffffc001bfe820` (`{id, name, fn}`, `0x18` bytes per entry) maps
  `pbl_adc_open` to `0x12edd38`, `pbl_adc_close` to `0x12edd60`, `pbl_adc_set_mode` to
  `0x12edd80`, `pbl_adc_set_repeat` to `0x12edde4`, `pbl_adc_set_func` to `0x12ede30`,
  `pbl_adc_set_clkctl` to `0x12edea8`, `pbl_adc_set_ch` to `0x12edef0`, `pbl_adc_start` to
  `0x12edf24`, `pbl_adc_get_data` to `0x12edf5c` and `pbl_adc_check` to `0x12edfa4`.
- `FUN_12ee058` publishes that table as service name `"adc"` via `FUN_109efd8("adc", table)`.
- `dma330.ko` contains no literal `0xF1040000`; the DMA330/PL330 controllers are the modelled
  `0xF1056000`/`0xF1057000` blocks.

Completion is not MMIO-polled:

```
FUN_12ef5b0(ch)
  program 0xF1040000 + ch*0x1000 (0x00/0x04/0x08/0x0C/0x44/0x48/0x4C/0x50, all 16-bit)
  start 0x04[0] <- 1
  wait loop:
    send 0x910042 -> t                      (read the utimer clock)
    if (t - t0) > 999: rc = -7; break       (timeout)
    send 0x910041 (sleep 1 unit)            (blocks in utimer)
    test RAM flag 0x1bc0b80[ch]
```

- The only static writers are the IRQ path: INTID **264** (ch0) / **265** (ch1), i.e. SPI
  **232/233**, through `0x12efdf4`/`0x12efe38`, which test `0x0C[0]`, acknowledge `0x0C[4]`
  and tail-call `cb_table[ch]`; the default callbacks `0x12efe40`/`0x12efe50` set
  `0x1bc0b80[ch] = 1`. The static data table binding INTID 264/265 to those two handlers is
  **inferred**, not proven: the registration and dispatcher path were not observed.
- On timeout `FUN_12ef5b0` returns `-7` (`0xfffffff9`). `FUN_12f054c` marks the channel
  disabled (`0x1bc0b88`/`0x1bc0b8c = 0`) and returns. `0x12f00d8` ignores the result, and
  there is no branch or test of `w0` between `0x102fc68` and `0x102fe80`, so task 1 falls
  through unconditionally to `act_tsk(0x37)` at `0x102fd54` and to
  `FUN_1073360 -> act_tsk(3)` at `0x102fe80`.

Therefore the ADC completion model is **not required** for progress. The only hard gate is that
the `0x910041` 1-tick sleep returns on each loop iteration and the `0x910042` clock advances,
so the 999-tick delta can be exceeded. That is the hwtimer wakeup/IRQ contract.

**Superseded reports.** `fresh-session-findings.md:160-165` and
`fresh-runtime-probe.md:266-286,319-328` call `0xF1040000` a DMA330 block and propose a DMA330
completion model. Those sections are superseded by `dma330-completion-contract.md:14-33,345-359`
and by this section: the block is the PBL ADC, and task 1 does not need its completion to
continue.

Do not confuse the two interrupt ranges: hwtimer0..3 are GIC INTIDs **232-235** (SPI 200-203),
while the ADC uses INTIDs **264/265** (SPI 232/233). A timer wired to qdev lines 232-235 would
collide with the ADC's SPI 232/233.

## 7. GPE VMState round-trip: pass within scope

Under `-icount shift=1,sleep=off`, with `gpe-execute=on`, a snapshot after the PE-unit sync:

| Step | Run 1 | Run 2 |
| --- | --- | --- |
| `savevm gpe1` | 1.008 s | 0.984 s |
| snapshot size / clock | 163 MiB, `0000:00:09.163` | 163 MiB, `0000:00:09.189` |
| host write `+0x10` (status-clear) | `+0x14` status reads 0 | `+0x14` status reads 0 |
| `loadvm gpe1` | 1.268 s | 1.145 s |
| readback after load | status `0x01000000`, enable `+0x0c` `0x01000000`, scratch `+0x10` `0x01000000` | same |
| continuation | UART +946 B to `dosfsck` | UART +1061 B to `FAT-fs (cnflasha22)` at 12.470654 s |
| QEMU exit | 0 | 0 |

The GIC input level for SPI 22 is restored as well: after the load, a second host-side clear is
taken through `gic_set_irq()`'s level-change path, which prints `pending=0 level=0` only if the
level was 1 immediately before.

Limits: `savevm`/`loadvm` do not dump per-field state. The readback is the GPE MMIO window after
the load, made conclusive only by the deliberate host-side perturbation. The PE register file
`pe[4096]`, FIFO contents (empty at the save: free count `0x40`, `cfill = 0`), parser fields
and the drain-timer expiry are in the same vmsd and were not independently observed. The
pre-load and final `+0x10` status-clear writes are host-side gdbstub physical writes while the
VM is stopped; they are not guest behavior.

## 8. Init and module sequence: nothing missing gates the service

- `init` -> 4 initrd modules (`devno`, `dma330`, `crypt-emmc`, `emmc`) -> `setup_nflash` ->
  `pivot_root` -> `init2` -> `mount -a -T fstab` -> `insmod_drv2` -> `bootin.elf` at `init2`
  line 64 -> getty. `MODE=3` because `/setting/mode/dmode` is absent.
- `insmod_drv2` requests 39 modules; 30 are present and load; 9 are missing (`pciedma`,
  `pci_ep_zq`, `nfc`, `grm_gles`, `accel`, `mag`, `emg`, `sata_drv`, `msen_drv`). The first
  failure is `pciedma.ko` at 4.22 s, but `pciedma` is built into the kernel. All nine fail by
  5.29 s and init continues (no `set -e`, no return-code checks).
- The 13.1 s UART line is `AiDic_init` finishing `dosfsck` and mounting the empty FAT16
  `nflasha22` on `/usr/data/ai_dict`, not an init step. GPE TIDs 628/629 predate
  `AiDicController` 663, so the mount is downstream of `GpeInit`, not a gate.
- av-cam start: `init2:64 /usr/bin/bootin.elf &` -> bootin forks/execs `im.elf` ->
  `init_module` (syscall 105) on `/usr/kmod/liro.ko` with
  `fn=/system/av-cam.bin load=1 debug=1` -> liro maps av-cam and calls `entry_pre`/`entry_main`.
  In the current image, liro consumes the host preload at PA `0x401000000`
  (`Param:adrs=401000000`, no `load=1`); those bytes are the same `av-cam.bin` that `mdir`
  lists on `nflasha3` (SHA-256 `d31bdf03...ad`).

## 9. eMMC correction: only the 512-byte FAT boot sectors were lost

The E9209 section 1 dd commands, mount receipts and partition bodies are corroborated; the
original "all zero" scope is corrected in E9209 section 1a. E9209 omitted what happens after
the mount. The current `emmc.img` is not a zeroed-partition image: only the 512-byte FAT
boot sectors at LBA 0 of `nflasha3` and `nflasha8` are zero. Their partition bodies are
byte-identical to `images/nflasha3.bin`/`images/nflasha8.bin`; `nflasha7`/`nflasha15` are
byte-identical in full.

- The guest itself writes 512 zero bytes to sector 0 of both partitions after mounting them.
  This was reproduced in `run-p-son` over a known-good backing: the overlay gained one 64 KiB
  cluster at each partition start, and only bytes `0x000-0x1FF` differ from the source.
- A raw boot therefore destroys the patch again (mount succeeds first, the next boot fails).
  Boot each run from a fresh qcow2 overlay, or re-apply the two sectors before every raw run.
- `emmc-full.img` (SHA-256
  `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d`) was verified with
  `mdir`: `/system` lists `av-cam.bin`,
  `vmlinux.bin`, `sabin/` and the other files; `/cp` lists `DGU.bin`, `cpapp-b.bin`,
  `cpImg.dat`, `loader_spi.bin` and the rest.
- E9209's "after the patch the mounts succeed" is recorded by `run-serial-mount-3` (UART log
  last written 17:56:04; its `mount` output names `/system`, `/cp` and `/usr`). The same image
  was re-damaged at 17:56:23 by the raw `run-q-gpe-exec-2` boot.
- The earlier `analysis/emmc-patched.img` and `run/emmc-run.img` were byte-identical
  duplicates of `emmc-full.img` (same SHA-256 above). They were verified identical, then
  removed in a storage cleanup; `artifacts/a6700-boot/emmc-full.img` is the canonical path and
  the byte-identity statement remains valid.
- The GPE findings are not invalidated: av-cam executes from the host preload at
  `0x401000000`, and none of the GPE/GIC evidence reads `/system` or `/cp`.

## 10. Observation vs inference

| # | Statement | Type | Basis |
| --- | --- | --- | --- |
| 1 | 58 `liro-*` actions exist and INTNO 54 maps to handler `0x12eb988` on CPU 1 | observation | `/proc/interrupts`; static table `0x1bd8e08` |
| 2 | `subsys_request_irq` sets bit 12 and `__setup_irq` skips `irq_startup` | observation | decompiled `0x83213d8`/`0x80ec168` |
| 3 | The only INTID 54/55 unmask is `FUN_12eb880(0)` -> `ena_int(0x36/0x37)` | observation | static + GIC trace |
| 4 | `0xbcf310` is the `+0x70` entry of descriptor `0xbcf2a0`, consumed by `FUN_102bb8` | observation | static table and liro trampoline |
| 5 | 250+ `liro-kliro_*` threads exist and `kliro_1`/`kliro_3` match `/proc` | observation | `/proc/540/stack`, `/proc/542/stack` |
| 6 | Task 1 blocks in `osal_snd_sync_direct(0x910041)` and never returns to `0x12ef7e0` | observation | breakpoints + `/proc` stack |
| 7 | `0x1073518`, `0x12ec1e4`, `0x12ec2dc`, `0x12eb880`, `0x12eb988` never execute | observation | hardware breakpoints over 67 s and 2862 s |
| 8 | hwtimer0..3 are registered; the guest enables them with `GICD_ISENABLER7` byte writes, but the committed model never asserts the lines | observation | `/proc/interrupts`; `run-hwt-6` GIC log; GICD write histogram |
| 9 | `0xF1040000` is the PBL ADC; its only static writers are the INTID 264/265 handlers | observation for the block and the writers; inference for the INTID-to-handler binding | name table, `cb_table`, IRQ path |
| 10 | Task 1 ignores the ADC return code and falls through to `act_tsk(3)` | observation | linear disassembly, no branch/test of `w0` |
| 11 | The 999-tick abort threshold is measured in utimer/hwtimer clock units | inference | `0x910041`/`0x910042` shape; unit not proven |
| 12 | The `0x1400` bit is the kernel's no-auto-enable flag (IRQ_NOAUTOEN) | inference | `__setup_irq` bit-12 test; Sony export has no symbol name |
| 13 | The guest sector-0 write comes from the Sony eMMC refresh path | hypothesis | `AL_EMMC_SEQ ... Invalid refresh context CID`; no code identified |

## 11. Next boundary

Port and verify the WIP `hwtimer-irq=on` model; do not implement from zero. The committed
`0xF1042000` model has no compare event or IRQ. The build-tree WIP model already asserts
INTID 232 and the guest enters `hwtimer_isr` (515 assertions of line 200 in `run-hwt-6`, ISR
PCs `0xffffff800831fc3c`/`…fc04`). Port it with these derived contract points:

1. **Registers.** Four channels at `0xF1042000 + ch*0x1000`, 32-bit accesses: `+0x0` ctrl
   (bit 12 start, bit 8 compare-arm gate, bit 1 IRQ enable, `ctrl & 3` prescaler), `+0x4`
   flags (bit 0 match, W1C; bit 4 reset counter), `+0x8` absolute compare (one-shot), `+0xC`
   free-running counter, `+0x14` capture. The rate is `4 MHz >> (ctrl & 3)`; every driver
   value uses 2, i.e. **1 MHz**.
2. **Arm on bit 8.** `hwtimer_arm_compare` writes `+0x8 = expiry` then `ctrl = 0x1132`
   (start + arm); the ISR acks with `+0x4 = 1` then writes `ctrl = 0x1032` (clears bit 8). A
   model that arms on `ctrl & 0x1000` (bit 12) alone does not match the observed gate.
3. **Match.** Fire once when the counter reaches `+0x8`; set `+0x4` bit 0 and raise a level
   IRQ while `pending && ctrl bit 1`. A `+0x4` write-one-to-clear lowers it. **Never reset
   `+0xC` on a match**: `utimer_get_syscnt` extends the 32-bit counter to 63 bits and av-cam
   computes absolute expiries, so a reset would fire the 999-tick test spuriously.
4. **Wiring.** Channels 0..3 -> GIC INTIDs 232-235 (SPI 200-203), matching `/proc/interrupts`;
   keep the other 12 channels IRQ-less. Do not wire them to SPI 232/233 (ADC INTIDs 264/265).
   Channel 0 / CPU 0 / INTID 232 is the utimer path that unblocks task 1; channels 1-3 serve
   the other per-CPU timeouts and are not on the critical path.

Known WIP deltas to close or document while porting: the bit-8 arm gate is not enforced in
`a6700_timer_rearm`; `update_irq` is not called after a `+0x0` ctrl write; `+0x4` bit 4 reads
back 0 after the av-cam HAL's reset write; and the `run-hwt-6` QMP ctrl readback
(`0x4402`/`0x4146`) matches neither the guest writes (`0x1132`/`0x1032`) nor the model state,
so it is an instrumentation anomaly, not a register fact.

Success criteria, in order: hwtimer IRQ counts/assertions advance (INTID 232 is asserted);
the 1-tick `0x910041` sleep returns on each iteration and the 999-tick delta is exceeded so
`FUN_12ef5b0` returns `-7`; breakpoint `0x102fe80` fires; `0x1073518` fires;
`GICD_ISENABLER1` bit 22 (INTID 54) is written; handler `0x12eb988` runs. Tier: OFFLINE
EMULATION (QEMU, camera-derived inputs).

## 12. Regression and tests

The docs-only change that carries this record was checked against the recorded offline suite:
`python -m unittest discover -s tests -q` ran **2,856 tests with 354 skips** and zero
failures/errors on Python 3.15.2 (Homebrew, arm64 macOS); see `docs/TOOLCHAIN.md:544`. The
review-fix branch was re-run after rebasing onto `origin/main` at `4b7665d`: **2,861 tests,
354 skips, OK**; the five additional tests come from `main`, not from this change. A
reviewer's local rerun discovered 1,875 tests with 155 `unittest.loader._FailedTest` import
errors, almost all `ModuleNotFoundError: unicorn`; that is an environment gap on the review
host (missing test dependencies), not a regression, because the PR changes no code or test
inputs. The docs-only CI job is green.

**Correction (2026-11-28, review of PR #187):** the sentences above describe the first two commits
of that PR only. The PR now also carries commit `42e93e5`, which adds about 470 lines of C device
model to `emulators/qemu-a6700/hw/arm/sony-a6700.c` (opt-in `hwtimer-irq` and `adc-complete`
properties, both default off), so "the PR changes no code" and "docs-only" no longer hold for it.
The CI jobs listed here (unit suite, `knowledge_map`, status render) do not compile or boot QEMU.
The build and boot receipts for that code (binary SHA-256 `6a561bf7…`, boot runs with and without
a gdbstub, a savevm/loadvm roundtrip, an approving read-only diff review) are in
[E9211](9211-a6700-hwtimer-model-and-refuted-registration-boundary.md). The ADC completion latency
(1 us) is an assumption, not a captured value; the ADC block is not required for the boot progress.

## Commands and receipts

```sh
A=artifacts/a6700-boot
cd "$A"   # all relative paths below are under artifacts/a6700-boot
# definitive runs (patched overlay, fresh qcow2 per boot)
analysis/.venv/bin/python analysis/fresh_probe.py analysis/run-p-son --port 1246 \
  --icount-sleep on --wall-cap 600 --guest-target 62 --sample-every 15 \
  --hit-log-limit 60 --emmc emmc-full.img --label p-sleepon-patched
analysis/.venv/bin/python analysis/fresh_probe.py analysis/run-p-soff --port 1247 \
  --icount-sleep off --wall-cap 300 --guest-target 2800 --sample-every 15 \
  --hit-log-limit 60 --emmc emmc-full.img --label p-sleepoff-patched
# task-1 stack confirmation
GPE_EXECUTE=1 QBIN=$HOME/qemu-a6700-build/qemu-10.0.0/build/qemu-system-aarch64 \
  python3 analysis/serial_probe.py run-t2 'cat /proc/540/stack' 'cat /proc/542/stack'
# VMState round-trip
python3 analysis/fresh_vmstate_probe.py   # run 1 and run 2, see fresh-vmstate-test.md
# eMMC forensics (read-only)
python3 analysis/emmc_forensics.py compare emmc.img
python3 analysis/scan_overlays.py
mdir -i "emmc-full.img@@0x2c00000" ::/
mdir -i "emmc-full.img@@0x1d800000" ::/
# GhidraMCP (headless http://127.0.0.1:8089)
#   av-cam: 0x1bcf2a0/0x1bcf310, 0x102d71c, 0x102f860, 0x102f934, 0x1073518,
#           0x1072388, 0x12eb880, 0x12ec1e4, 0x12ef5b0, 0x12f00d8, 0x12f054c
#   liro.ko: 0x10a048, 0x104240, 0x1029b8, 0x102bb8
#   vmlinux: 0x2a13d8 (subsys_request_irq), 0x6c168 (__setup_irq)
```

Receipts under `$A`: `analysis/run-p-son/` and `analysis/run-p-soff/` (`probe.log`,
`observations.json`, `bp_hits.jsonl`, `samples.jsonl`, `summary.txt`, `gic_scan.txt`,
`uart0.log`, `uart_tail.txt`, `run.out`); `analysis/run-t1/`, `analysis/run-t2/`;
`analysis/fresh-vmstate-run/`, `analysis/fresh-vmstate-run2/`; `emmc-full.img` and
`analysis/emmc-image-forensics.md`; `analysis/run-hwt-6/` (`run.out`, `unimp.log`,
`qemu_cmd.txt`) and `analysis/hwtimer-contract-readonly.md` for the WIP timer evidence.

Not verified on the camera.
