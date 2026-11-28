# E9209 a6700 eMMC system/CP partitions and the GPE command-service boundary

Date: 2026-11-28. Emulation and static analysis only (QEMU 10.0.0 `sony-a6700`). No camera
access. Follows E9208 (boundary: the 73-packet GPE init is queued and the PE-sync bit
`0x01000000` is not injected). Inputs are the same identity-matched files:
`vmlinux.bin` (SHA-256 `bf878384...6da`), `av-cam.bin` (`d31bdf03...ad`), the initrd, and the
local eMMC image built from `partinf.conf`.

**Corrections (E9210).** The GPE handler is already registered by the 58-entry `def_inh`
sweep; the missing step is the firmware-owned `ena_int` unmask, and task 1 waits on the
hwtimer wakeup rather than on a missing registration (E9210 sections 1-5). The eMMC section
is corrected in section 1a: only the 512-byte FAT boot sectors were missing, and the guest
writes them to zero again after mounting. Sections 4 and 6 carry inline correction notes for
the invalid 12.67 s lldb receipt, the registered-handler/ordering wording, and the GPE1 store
value `0x68f01c33`.

## 1. eMMC image: nflasha3 and nflasha8 were zero

The boot init mounts `/system` from `nflasha3` and `/cp` from `nflasha8`, but both mounts failed
with `EINVAL`. The host `partinf.conf` gives `nflasha3` at sector `0x16000` (size `0x25800`)
and `nflasha8` at sector `0xEC000` (size `0x20000`). Inspection of the local
`artifacts/a6700-boot/emmc.img` showed all zero bytes at both offsets, although the partition
images exist:

| Input | SHA-256 (prefix) |
| --- | --- |
| `images/nflasha3.bin` (FAT12, 32,762,880 B) | `19ea9c502eac74558cf296a0...` |
| `images/nflasha8.bin` (FAT12, 25,008,128 B) | `f12fa3699da841786b9d5531...` |

Patch (local, git-ignored image; no firmware file is modified):

```sh
cd artifacts/a6700-boot
dd if=images/nflasha3.bin of=emmc.img bs=512 seek=$((0x16000)) conv=notrunc
dd if=images/nflasha8.bin of=emmc.img bs=512 seek=$((0xEC000)) conv=notrunc
```

After the patch the init script's own mounts succeed, and the guest shell reports:

```
/dev/nflasha3 on /system type vfat (rw,sync,...)
/dev/nflasha8 on /cp type vfat (rw,sync,...)
```

`ls -l /system` lists `adam_app.bin`, `av-cam.bin`, `bonobo.bin`, `bt_firm.hcd`, `initrd.img`,
`sabin/`, `vmlinux.bin` and `wole_app.bin`. The `mount -t vfat /dev/nflasha3 /system` shell test
returns `EBUSY` only because the init script has already mounted it. This removes the
`/system`/`/cp` `EINVAL` lines from the boot log; it does not change the GPE boundary in section 2.

### 1a. Correction (E9210): only the 512-byte boot sectors are missing, and the guest wipes them again

> **Corrected by E9210.** The text above is preserved as the original record. E9210 section 9
> established the following from a read-only forensic pass over the same image and overlays.

- The image is not a zeroed-partition image. Only the **512-byte FAT boot sectors at LBA 0** of
  `nflasha3` and `nflasha8` are zero; the partition bodies are byte-identical to
  `images/nflasha3.bin` and `images/nflasha8.bin`, and `nflasha7`/`nflasha15` are identical in
  full. Inspecting only the first bytes at a partition offset therefore reports "all zero" even
  though the filesystem is present, which is why the original diagnosis sounded broader than it
  was. The dd patch and the successful mounts above are corroborated by
  `run-serial-mount-3` (UART log last written 17:56:04; its `mount` output names `/system`,
  `/cp` and `/usr`).
- The patch is **not durable across a raw boot**: after mounting both partitions, the guest
  itself writes 512 zero bytes to sector 0 of each. This was reproduced in `run-p-son` over a
  known-good backing (the overlay gained one 64 KiB cluster at each partition start, and only
  bytes `0x000-0x1FF` differ from the source). The same raw boot of `emmc.img`
  (`run-q-gpe-exec-2`) re-damaged the image at 17:56:23, 19 s after the successful mount log.
- Practical rule: boot from a fresh qcow2 overlay of a known-good image, or re-apply the two
  sectors before every raw run. `artifacts/a6700-boot/emmc-full.img` (SHA-256
  `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d`) is that known-good
  image. The former duplicates `analysis/emmc-patched.img` and `run/emmc-run.img` were
  removed in a storage cleanup after the three files had been verified byte-identical; the
  canonical path is now `emmc-full.img` and the identity claim is unchanged. `mdir` lists
  `av-cam.bin`,
  `vmlinux.bin`, `sabin/` and the rest on `/system`, and `DGU.bin`, `cpapp-b.bin`,
  `cpImg.dat`, `loader_spi.bin` and the rest on `/cp`.
- The GPE findings of this record are not invalidated: av-cam executes from the host preload at
  PA `0x401000000`, and no GPE/GIC observation reads `/system` or `/cp`.
- The guest code that performs the sector-0 write is not identified; the
  `AL_EMMC_SEQ ... Invalid refresh context CID` message makes the Sony eMMC refresh path a
  hypothesis, not an established cause.

See `artifacts/a6700-boot/analysis/emmc-image-forensics.md` for the full table, hashes and
commands.

## 2. GPE command execution is now modelled (opt-in)

`sony-a6700` has a `gpe-execute` machine property (default off; `GPE_EXECUTE=1` in
`run_first_boot.sh`). The old FIFO-only behaviour is the default and remains the baseline.

When enabled, the C-FIFO word stream is parsed in the format `cglWritePERegsMC` emits:

```
header 0x48000000 | (pe_reg << 12) | count
count data words
optional 0xdecaface terminator
```

The data words are applied to a PE register file in order. The final packet of
`cglInitPERegsMC` is `0x48000001, 0x00000001, 0xdecaface` (PE[0] <- 1). Completing that packet
sets `status[0] |= 0x01000000` and raises the GPE IRQ. This is the exact bit
`cglPEUnitSyncMC` (`libgpe.so` `0x11914`) enables and waits for; the LIRO handler forwards
`(enable & status)` to OSAL queue `0x820888`. No other PE register write completes a command,
and the S-FIFO is still queued/logged but not executed.

`run-q-gpe-exec-2` (patched eMMC, SMP=4, icache count, `GPE_EXECUTE=1`, `STALL=30`) shows:

```
a6700-gpe0: core 0 PE-unit sync complete, status |= 0x01000000
a6700-gpe0: irq core0=1 core1=0 status=01000000/00000000 enable=01000000/00000000
```

The GPE device also has `VMState` now: the C-FIFO/S-FIFO queues, parser state, PE register file,
register block, status and drain timer are saved by `vmstate_a6700_gpe`; the previous gap in
E9208 section 7 item 2 is addressed in the model. A snapshot/loadvm test after the GPE init is
still on the next-boundary list.

## 3. The IRQ still does not reach the av-cam handler

A temporary build-tree GIC debug print (not in the repository source) reports at the stall:

```
A6700GICDBG set line 22 level 1
A6700GICDBG intid54 enabled=0 pending=1 level=1 target=2 ctlr=2
```

So the GPE model's line is correct, but GIC INTID 54 is **not enabled** and is targeted at CPU1.
The av-cam handler never runs; `/system`/`/cp` data does not change this. The guest UART still
stops at `13.105108` after the `nflasha22` FAT mount.

## 4. Who must enable the IRQ: the av-cam command service

The headless GhidraMCP analysis imported the a6700 files at their hosted addresses
(`av-cam-a6700-v2.elf` AArch64 at `0xffffffc001000000`, plus `im.elf`, `liro.ko`,
`libIMDB.so`, `libgpe.so`). The call chain is:

```
FUN_ffffffc001073518  (av-cam service table at file offset 0xbcf310)
  -> FUN_ffffffc001072388
       -> FUN_ffffffc0010733a0(1,2,0,0x79,0x82)   GPE0 command registration
       -> FUN_ffffffc0012ec1e4                     "liro init gpe0"
       -> FUN_ffffffc0012ec2dc                     "liro init gpe1"
```

`FUN_ffffffc0012ec1e4` calls `FUN_ffffffc0012eb880(0)`, which disables IRQs `0x36`/`0x37`,
clears `+0x10`/`+0x104` with `0x79ffde34`/`0x1c3368f0`, and enables the IRQs. A QEMU gdbstub
hardware breakpoint on `0xffffffc001073518` was set before boot; the guest reached
`end entry_main` (8.90 s) and continued to 12.67 s with the breakpoint **never firing**. The
registration path is therefore not part of `entry_main`.

> **Correction (E9210).** Two items in the paragraph above are corrected, without rewriting the
> original text:
>
> - The GPE1 store value is `0x68f01c33`, not `0x1c3368f0`; `FUN_12eb880` loads
>   `0x68f01c33` (E9210 section 1, `fresh-liro-irq-findings.md:346-351`).
> - The 12.67 s receipt is **invalid**. The lldb batch loop was stuck at `0x405f5c` at guest
>   0.833 s (six stops at the same PC, `fresh-runtime-probe.md:313-317`), so the probe never
>   reached 9 s, let alone 12.67 s. It is superseded by the 67.0 s and 2861.8 s runs in E9210,
>   where the breakpoints were genuinely armed and `0x1073518` still never fired.

The `libgpe.so` side is also specific: `GpeInit` (`0xe4f4`) calls `FUN_0010e440(0)`, creates the
`gpe0_info` and `gpe0_comp_info` threads, then calls `FUN_0010e440(1)`. `FUN_0010e440` sends a
synchronous OSAL message to queue `0x8f013a` with `"%4X %s %s"` -> `0082 B  GpeInit` (begin) /
`0082 E  GpeInit` (end). The guest thread list contains `MPGRM_GPE0` and `MPGRM_GPE0_COMP` in
`osal_rcv_msg_tmo`, so the begin/end calls returned and the threads exist; the command service
still has no registered GPE handler. The missing step is therefore the av-cam service start /
`FUN_1073518` call, not the PE-sync bit or the eMMC partition data.

> **Correction (E9210 section 1).** The clause "still has no registered GPE handler" is wrong,
> and the ordering in section 6 item 1 is wrong; the original text is preserved above and below.
> `def_inh` already registered the 58 `liro-*` actions (INTNO 54 -> `0x12eb988`, cpu 1); the
> missing operation is the firmware-owned `ena_int` unmask inside `FUN_12eb880(0)`, reached from
> `FUN_12ec1e4` (`liro init gpe0`). `FUN_1073518` calls `FUN_1072388`, which calls `FUN_12ec1e4`,
> so it cannot run "before the GPE init". The real remaining boundary is the hwtimer wakeup
> that lets task 1 reach `act_tsk(3)`; only then can the in-service `ena_int` run.

The `libIMDB.so` table also contains the GPE module descriptor: first word `0x20000001`, mask
`0x1`, flags `0xffffffdf`, command `0x82`, name `libgpe.so`, followed by `GpeInit`/`GpeSus`/
`GpeRes`. `im.elf` executes the IMDB entries 0x8000001..0x8000009 through
`FUN_004064fc`/`FUN_00406374`; the GPE descriptor's command `0x82` is not in the main init
sequence and is loaded only by the later app path. `THREAD_APP` (`im.elf:0x4030a8`) runs
0x8000008/0x8000009; the GPE entry is not currently reached.

## 5. Regression and tests

- The default machine (no `gpe-execute`) keeps the E9206/E9208 FIFO-only behaviour; the 73
  packets are logged as not executed and no status bit is set.
- The patched eMMC image changes only the fstab mounts in the UART log; it does not change the
  GPE state or the 13.1 s UART stall.
- Offline suite on this host: recorded after the evidence/map update; see the status snapshot.

## 6. Next boundary

1. Start/register the av-cam command service so `FUN_1073518` runs before the GPE init; the
   current evidence is the missing breakpoint hit and the absent `+0x0C` enable writes.
2. Re-run the gdbstub breakpoint probe with the patched eMMC and a longer window to see whether
   the app reaches `FUN_1073518` after 13 s.
3. Snapshot/loadvm after the GPE init to exercise the new `vmstate_a6700_gpe`.
4. Timer compare/reload/capture and any timer IRQ remain unmodelled; only add them from an
   observed contract.

Not verified on the camera.

## Commands

```sh
A=artifacts/a6700-boot
# patch the local eMMC image (derived artifact only)
dd if=$A/images/nflasha3.bin of=$A/emmc.img bs=512 seek=$((0x16000)) conv=notrunc
dd if=$A/images/nflasha8.bin of=$A/emmc.img bs=512 seek=$((0xEC000)) conv=notrunc
# full GPE run
QDIR=$HOME/qemu-a6700-build/qemu-10.0.0/build GPE_EXECUTE=1 \
  EXTRA_QEMU="-device loader,file=$PWD/$A/av-cam.bin,addr=0x401000000,force-raw=on" \
  STALL=30 $A/run_until_crash.sh $A/run-q-gpe-exec-2 4 1
# mount check
GPE_EXECUTE=1 QBIN=$HOME/qemu-a6700-build/qemu-10.0.0/build/qemu-system-aarch64 \
  python3 $A/analysis/serial_probe.py $A/run-serial-mount-3 \
  'mount -t vfat /dev/nflasha3 /system; echo RC=$?' 'ls -l /system' 'mount'
```
