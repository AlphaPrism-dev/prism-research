# E9213 ILCE-6700 stock AppConfig AppFw waits forever in udtr_ufp_exit for CP-bound queue 0x912503D0; the DMM-block attribution is refuted and the console wedge is a harness artifact

Date: 2026-11-29. Emulation and static analysis only (QEMU 10.0.0 `sony-a6700`, full opt-in set
`gpe-execute,gpe-draw,hwtimer-irq,sfifo-complete,sysv-clock,adc-complete,gpio-model,crypt-window-wait=on`,
`-smp 4 -icount shift=1,sleep=off`, fresh qcow2 overlay per boot). No camera, USB, SD or host
`/dev/mem` access. Follows E9212. Labels: [O] observed in guest memory, bytes or logs; [I] inference;
[A] assumption. The stop location in section 2 is **one gdbstub-attached stop, not yet repeated and
not observer-free** (E9211 rule); it is a "where", not yet a "blocks here" claim.

## 1. Scope and result

1. [O, one stop] The stock personality (`AppConfig.so`) `AppFw` thread sleeps in `osal_rcv_msg_tmo`
   with timeout `0xFFFFFFFF` on reply queue `0x811D619B`, waiting for an answer from
   `0x912503D0` that `libupdaterufp` `udtr_ufp_exit` requested. The frame loop is not reached.
2. [I] `0x912503D0` is a CP-forwarded id; the machine has no CP endpoint, so no reply can arrive.
3. Refuted: "AppFw blocks in appFw's DMM helper `0x191a2f0` waiting for `0x61003C`" and the later
   "strong" DMM-allocator (`0x350d2d8`) attribution (section 4).
4. [O, 3/3 + control] The serial "console wedge" is a harness artifact: a `-chardev socket` client
   that never reads freezes QEMU after 8,192 bytes. It supersedes `uipc-dump-stall.md` (section 5).

## 2. Inputs and identities

| Input | SHA-256 |
| --- | --- |
| `artifacts/a6700-boot/vmlinux.bin` | `bf878384f09ac2fc7ca5cd673e7ededb803a214f3fb410e19102ce575d6b16da` |
| `artifacts/a6700-boot/av-cam.bin` | `d31bdf03e736da47a1195170e8a72a00a3559ee594ac99799e070d5fa30080ad` |
| `artifacts/a6700-boot/initrd.img` | `76e56da1585c60b3addede9e6180f8695a8aca7ab4077d3253300472df9a5a19` |
| `artifacts/a6700-boot/cxd90057.dtb` | `c5735ad9c6da8c48fb24eeee0bb743d07c486a47d5db19bef13b5eaea24ad280` |
| `artifacts/a6700-boot/kemco.txt` | `1cdf25cf232a86f8a80298245d944e5913ade69dbd11f0bf870dabed57ef8772` |
| `artifacts/a6700-boot/run/fat/Backup.bin` (stock, personality `AppConfig.so`) | `63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823` |
| `artifacts/a6700-boot/emmc-full-live2.img` (4 GiB eMMC base; not E9212's `emmc-full.img`) | `155f0afe2646ac35181f2268d7426c4f5a6b94e77afc3b7bdd1a51d07f7abea8` |
| QEMU `~/qemu-a6700-build/qemu-10.0.0/build/qemu-system-aarch64` (branch `feat/a6700-gpe-draw`; source commit not recorded in the receipts) | `dc701d0bd24387a4dbc4edfc708db020d9f088e71f0dd3d785656f99dab41dac` |
| `analysis/usr_full/lib/appFw.so` | `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3` |
| `analysis/usr_full/lib/libupdaterufp.so` | `f2e7d27602e3f7b236fc41dd93fccf53ba24f0793fd454e7fec171ae378beca7` |
| `analysis/usr_full/lib/libInfraBluetoothLowEnergy.so` | `87d24b33907a7272b1d4bc7fbc05673980ce14eaaecb7ab920103d96fbf5e09b` |
| `analysis/usr_full/lib/libosal_uipc.so` | `09ebf5980237fc473077dc844763dcb00cba423f431646e3be7c0ca49ea70ff3` |
| `analysis/usr_full/bin/im.elf` | `5171f576d8b76cfbf15581389183b390c445bd6ff9dd97fd6668c5f64e77dc91` |
| `analysis/usr_full/kmod/dmm.ko` | `cf4a2fd966832ced14c06e7d256bc9ccb16d24bc5dc5b0cea367e3cf7cadc0ce` |
| `analysis/usr_full/kmod/osal_uipc.ko` | `efae90e636878d50598146d84b40377ef6c01338e6ad2d08254ab672d8ce881b` |
| `analysis/usr_full/kmod/pcie-if.ko` | `26f376a9025f0b56b5ede7ebabdbf5dd8a5235d6627abe2abfd1430e2af578bc` |
| `analysis/vmlinux-kallsyms.elf` (vmlinux-to-elf output: 41,265 symbols, `4.9.337-scel+`, base `0xffffff8008080000`) | `384631de6753a6dae5c2324852a4b9b9dd912a679f67c20add765ae406188b24` |
| `analysis/vmlinux-kallsyms.txt` (symbol list of the ELF above) | `4a479325dc7c859764c17e686256285d334c69fdedad2ec346647e51f1586710` |

Static decodes used Homebrew LLVM `llvm-objdump` on the `usr_full` files above (addresses are ELF
VAs; Ghidra = ELF + `0x100000`). No Ghidra program was renamed, imported or saved.

### 2.1 Working receipts (git-ignored, hash-pinned)

As in E9212 §2.1, `/artifacts` is git-ignored; these notes and receipts are the provenance of this
record and are local only. Large logs (`run.out`, `unimp.log`) and overlays are not listed.

| Local receipt under `artifacts/a6700-boot/analysis/` | SHA-256 |
| --- | --- |
| `task_dump.py` (after the post-run fixes; the run used the earlier version) | `f81e4d414313478401a0f9c52b6e20d0a565b17f7217ab8778dc78baa3434a37` |
| `run-appfw-stopdump-3/receipt.txt` | `be463fc53fdd791f3a7ed5d2e5bd5b26330460224d3cbdae6d9049d27b0f5ef7` |
| `run-appfw-stopdump-3/dump.log` | `57033c4593b1f1cc628c70a20120e5b80015014694241d7a0fcda55afa6aa3c9` |
| `run-appfw-stopdump-3/result.json` | `3f7dd259eb0f3c6b5eaa698264f6efb5887b41dff3428dc640837690e6610647` |
| `run-appfw-stopdump-3/command.txt` | `3837b148a3892562119110eeb325dd082c436a945a0b1d5fb5b83982c07e4d20` |
| `run-appfw-stopdump-3/uart0.log` | `1499c1532372938615dc05cce8e301990ace20a4cdf6427945609b3c52b37e90` |
| `appfw-gate2-chain.md` | `95b62f3c92a7bc317eee698be3a3bbe31a1fa0504f1418897d941efb46ac12c0` |
| `appfw-post-dmm-gates.md` | `b8570b9239d727d4dd5713fb63f18ad9a18251e815c0bfb30fc8f4dbe795d5e5` |
| `appfw-gui-gate.md` (Part IV superseded) | `06f2a18ff20252c57d81912830305b46772b464f6f0a76ade55e294d984dd885` |
| `dmm-61003c-server.md` | `9ac2f49543964ca6fb95e0ffc6aff6fc59a1711df7aa9555e1f1e45f9527bd10` |
| `cp-producer-survey.md` | `c5a221bee9a64307db55389e872b1cf496badee8903e925fca33a74a6bf2efa4` |
| `stock-boot-unmodelled-survey.md` | `45cc57326f52ba8ae82cda83e7b810a90c8795f0ce15fffe34ec9cd5cec0508a` |
| `uart-wedge.md` | `ba565f72db9d0ed38c2aa718b5445fe186ffb47a9fcc6aec41698616537a2186` |
| `uart_wedge_repro.py` | `04fbd5037754792295ab605302a44ced4eb37008e7d8a16b87e6224412cdc043` |
| `run-uw-nd-1/result.json`, `-2`, `-3` | `399afb2f2bc407d3bb72b69c4a0f056bfd2e0e1bbcda4fbb25bb28a87583ab48`, `56493eecf8732b5dee64b4e11d293d0b43f0ea280e2777ca1caae34c6535c6d9`, `608ecf48ed558f1a9d3ed5b7311c1d1b09df97877a86db5e994cad4ede637953` |
| `run-uw-nd-1/sample.txt`, `-2`, `-3` | `64198c00e380d89e585230ac9e4a7d2255a7b443d67ec593820f1037e784b1da`, `3d5d5f9c67a6e7ca4e3e577227326e1dfc9c1d87d84555042d4384fef086a889`, `e9ef4e246e23a6c0b99e20f9842eadcbcdbeddc0696b3b3c87c8aacb510bbe58` |
| `run-uw-dr-1/result.json`, `-2`, `-3`, `-long` | `b6fff9c674635680e565b316160905879992d5e91b24889b6873df941a8571b5`, `81dbff06b59b601bc876a59c8b98deb8c5e672a88e1dbc631765a4e08f8ad10d`, `d3c3130ba7315bc1cb3a3b78eb00b7698caadf799565ba1b8a8866ad896b928c`, `0615a40c24fba23d9cc6d4889adf37e6d1108243aef73b324fb0facd074b1c2e` |
| `uipc-dump-stall.md` (superseded) | `3e8b3c57a53ed5d846c37767440f48a100d55f08a9b4aec494a53c14cba96078` |
| `run-dmm-bp-2/receipt.txt`, `bp.log` | `b5b5c6b5746de4057ded10d5c2e9e1b169c21960bd2916b416837ae1850c1c0f`, `9e8b05bf678dfdea69de2461e758b3ae35d3a5e08fd7b7e895e0c7a17c5ef202` |
| `run-dmm-bp-3/receipt.txt`, `bp.log`, `uart0.log` | `9b13b61633ed2ad14ce10fa5df3b672bc04682ac9e50e1653c9ff291316fa5b9`, `31d9482132b650a2d4b9fc33573776bd57972aed704825d5fcdddb71e2e2ab7e`, `9b74cb2176c38173bbf29e1284597f7356515ebfff65b495371380c7d07d35af` |
| `bp_dmm2.py`, `bp_dmm3.py` | `b8989ebdaf5d2f8016cd27b28e748d931c3dbd73f34f48215bea17a5014d9fca`, `fc26b95f96c97df2b3552eccd3b245cd253bc72ed5b60766bf59245c6b1f2f46` |
| `run-dmm-state-1/receipt.txt`, `-2`, `-3` | `804273984646b93d4e5d44be8766388225c078969236d7646d62be8168c4ca8a`, `a94fd320d0fde0f8bc602ed1b155e5a30c2b2a12dc2b083e7c2f0d67439db8b0`, `d211139a8f15c07e7737519a5aae1b303502a365f49e00a5712e2e0bdd36e424` |
| `dmm_state_probe.py`, `dmm_state_probe2.py`, `dmm_state_probe3.py`, `dmm_state_cont.py` | `d80c5849069ef2a80ea4545792de374b72ae2a920050d8b533c6affeb89b6f7e`, `a5a4ff10a3bdb60c09d06e82b19d40fb3c22bbc435f864f4b1d0d66b66009148`, `bba5abc7b20049106ba7640f54108dc51bd39c15a8b05bbe123939c328121432`, `462369c0b4498db31774ff0eab047d1d99f640b4295df7ff8d9f9141d2e5cd3d` |
| `run-appfw-stopdump-1-failed-driverlost/command.txt`, `dump.log` | `788900c7a349b5f34a211329e31ae8339730b505e57d885755e8cdefcd606b71`, `410944834ee41ca6945c2aa141f0a4c73b04c7575c56717fda970a25b6f4c599` |
| `run-appfw-stopdump-2-failed-filestall/command.txt`, `dump.log` | `156473b2cae4ba6d1f4693a88c1efdaa41622ab6a06a4722da2fbf51eb8a3283`, `410944834ee41ca6945c2aa141f0a4c73b04c7575c56717fda970a25b6f4c599` |
| `display-output-path.md` | `72ad3789f6dc2d2d296d104261ca1070a02d5584e7991db24aee4b415cd5de18` |
| `HANDOFF-2026-11-29.md` | `50cdf85142eb57a7620b54cda1b059ece581f426171ac57cd89e3d8dda592558` |

Both failed stop-dump `dump.log` files are the identical 26-byte start line (no snapshot taken).

## 3. The stop location (`run-appfw-stopdump-3`)

Command (`receipt.txt`; exact QEMU line in `command.txt`):

```sh
A6700_EMMC=$PWD/artifacts/a6700-boot/emmc-full-live2.img \
  python3 artifacts/a6700-boot/analysis/task_dump.py artifacts/a6700-boot/analysis/run-appfw-stopdump-3 \
  --comm AppFw --comm memmgr --win-reg 2
```

Policy: `-gdb tcp:127.0.0.1:1235` **without** `-S`; no breakpoints, no single-stepping, no shell
input; the socket console was never connected (so section 5 does not apply). The guest stayed busy
(1.03-1.09 host CPU-s per wall-s, UART constant at 18,840 B after the boot marker at wall 62.2 s), so
the driver used its bounded `max-after-marker` 600 s fallback and attached once at wall 663 s (stop
reply `T05`). All four vCPUs were in `cpu_do_idle+0x8` (EL1). A second snapshot never happened (the
old script waited for quiescence again); QEMU was ended by SIGTERM.

Kernel walk validation [O]: `init_task.comm` = `swapper/0`, pid 0; `init_mm.pgd` = `swapper_pg_dir`
= `0xffffff800872c000` (PA `0x40072c000`, linear alias reads identical bytes); `memstart_addr`
`0x400000000`; 47 modules (`dmm`, `osal_uipc` resolve); 368 tasks walked; the user fp chain links
through mapped libraries. Struct offsets were derived from `vmlinux-kallsyms.elf` disassembly
(listed in `receipt.txt`).

[O] `AppFw`: tid 688, tgid 506 (`im.elf`), state 1 (`TASK_INTERRUPTIBLE`). Kernel stack
`__schedule <- schedule <- [osal_uipc]+0x43cc <- +0x1034 <- +0x584 <- cdev_ioctl <- sys_ioctl`;
syscall `0x1d` `ioctl(3, 0x80000007, 0x7f60888740)`; arg block: qid `0x811D619B`, timeout
`0xFFFFFFFF`. User chain, innermost first:

| Frame | Role |
| --- | --- |
| `libupdaterufp` `0x1928` (from `udtr_ufp_exit` `0x35c4`, cmd 4) | `osal_valloc_msg_wait(0x912503D0, 8)`; `msg[0]=4`; `osal_set_msg_src(msg, [.bss 0x25258])`; async `osal_snd_msg(0x912503D0)`; then `osal_rcv_msg_tmo([0x25258]=0x811D619B, &msg, -1)` with no retry |
| `im.elf` `0x4066b0`/`0x405660` | handler for `0x940022` (dlsym + call the library exit), run by sync callback `0x402e08` on the sender's stack |
| `libInfraBluetoothLowEnergy` `+0x55278` (`pvtImClose`) | sync send `0x940022` to `0x0094016A` |
| `libInfraBluetoothLowEnergy` `+0x34b8c` (`pvtCreateServiceInstance`) | BLE service creation |
| `im.elf` `0x406030` (handler `0x406374`) | handler for `0x940021` (load library, dlsym, call) |
| `appFw` `0x34c0a88` (fn `0x34c0a18`) | sync `{0x940021, 0x1a0, 3}` to `0x0094016A` |
| `appFw` `0x34c0f00` <- `0x3496e1c` <- `0x34a9f44` <- `0x2e03fa0` <- `0x2e05734` | model init path |
| `appFw` `0x190c184` (frame-loop setup `0x190c144`, call `0x190c178`) <- `0x190ca90` <- `0x190a4a8` <- `0x361b6e4` | App init, AppConfig branch, thread trampoline |

Static support: `appfw-gate2-chain.md` §§1-2 (sync callbacks run in the sending thread:
`u_osal_snd_sync_msg` `0x3a98` calls the returned callback with `blr x2` at `0x3b18`) and
`appfw-post-dmm-gates.md` table B. [O] `memmgr` (`dmm.ko`, pid 430) is idle in its own receive
(`[osal_uipc]+0x43cc <- [dmm]+0x8238 <- +0x718c <- +0x74`).

[I] Not established: that `[0x25258]` is filled by `osal_dynamic_id` in `udtr_ufp_init` (`0x3344`),
and why AppConfig's BLE service path closes the updater channel.

## 4. Who must answer `0x912503D0`, and the refuted DMM attribution

[I] `0x912503D0` has bit 31 and bit 28 set. By the `osal_snd_msg` routing rule (E9212 C25,
`cp-producer-survey.md` §0.4) such ids go to the single public callback registered by `pcie-if.ko`,
i.e. to the co-processor. [O] The CP-ready handshake never completes: in all 14 stored `run-*/uart0.log`
boot-time dumps `pcie-if` logs "PCIeIF Trigger to other chip" at 4.59 s and never "Trigger from other
chip"; P17.4 reads 0; IRQ 91/92 and PCIeDMAC 198..206 count 0 (`run-post-gpe-2`); the machine has no PCIe endpoint, CP core or ring consumer
(`cp-producer-survey.md`, `stock-boot-unmodelled-survey.md` §2). Open: an AP-side registrant of
`0x912503D0` is not ruled out (no full `usr_full` constant search yet), and the reply layout is not
decoded.

**Refuted.** `appfw-gui-gate.md` Part IV (`run-gdb-3`) said AppFw blocks in appFw's DMM helper
`0x191a2f0` waiting for `0x61003C`. [O] `0x191a140` (alloc, type `0x20`) and `0x191a2f0` (free,
type `0x23`) are called only from the sync callback on the adjust-command queue `0x80870935`
(`dmm-61003c-server.md` §0, `appfw-post-dmm-gates.md` A.1-A.2); the earlier stack scan capped appFw
at the `.text` size `0x1ec5c30` instead of the mapping end (A.3). The replacement attribution
(`appfw-post-dmm-gates.md` A.4 and table B row 9, "[I strong]": App::init allocator `0x350d2d8` on
`0x0061003C`) is also not supported: in `run-appfw-stopdump-3` neither `0x350d2d8`, `0x191a27c` nor
`0x191a3f8` is on the live stack. Both are superseded by section 3. [I] `run-gdb-3` showed the same
reply qid `0x811D619B`, so it was plausibly the same wait; that is not proven.

[O, gdbstub-observed, not observer-free] `run-dmm-bp-2` (57 hits) and `run-dmm-bp-3` (55 hits):
every `memmgr` receive was followed by dispatch status 2, `dmm_reply_sender` and `dmm_SndMsg` to the
source qid; no defer, timer or `SndDyn` path was hit. `run-dmm-bp-3` is a **failure receipt**: with
breakpoints armed from `-S`, 77 `AL_SDHCI_EMMC wait_cmd_done` timeouts appear from guest 16.13 s and
the guest panics at 393.78 s in `va_emmc_reset` (`kalcnflasha15`). [I] step-over with IRQs masked
under icount starved the eMMC completion interrupt.

## 5. Harness finding: the socket-console wedge

[O] `uart-wedge.md`, observer-free (`uart_wedge_repro.py`, no gdbstub, no monitor): a client that
connects to the `-chardev socket` console and never `recv()`s freezes the whole machine after exactly
8,192 bytes (macOS `net.local.stream.recvspace` and client `SO_RCVBUF` = 8192). `run-uw-nd-1..3`:
wedge at `uart0.log` byte 23,648 in 3/3, resuming when the client closes. The host `sample` shows the
only TCG vCPU thread in `pl011_write -> qemu_chr_write -> g_usleep` in every sample: QEMU's
`qemu_chr_fe_write_all` retries `EAGAIN` while holding the BQL. Draining controls `run-uw-dr-1..3`
(40/40 commands) and `run-uw-dr-long` (600/600 commands, 4,898,329 bytes, guest 5.52 -> 250.90 s)
never wedge, and no UART interrupt was lost. It is not a PL011/GIC model bug; no model change was
made. This supersedes the guest-side attribution in `uipc-dump-stall.md` and in the
`run-dmm-state-1`/`-3` receipts (the uipc table lock, console path or output volume).

Not explained: `run-dmm-bp-2` stopped after 2,972 bytes (gdbstub, below 8 KiB);
`run-appfw-stopdump-2` (`-serial file:`) stalled at guest ~5.35 s with QEMU at 0 % CPU, vCPU 1
polling in `[emmc]+0x14ac` and vCPU 3 at EL0. Both are failure receipts, not root-caused.

## 6. Guest hazards observed

- [O] `cat /proc/osal/minfo` oopses the guest kernel (`run-dmm-state-2`, guest 447.62 s: `__memcpy`
  <- `scnprintf` <- `vpool_dump+0x48` <- `osal_free_stack+0xc0` [osal_uipc] <- `proc_reg_read`).
  [I] The handler writes the user buffer without `copy_to_user`; on a camera the exception monitor
  would most likely reboot. Never read it, in the emulator or on hardware.
- [O, static] `/proc/udm/dmm_global_que` calls `osal_rcv_msg_tmo(0x61003C, &m, 0)` and frees the
  message (`dmm-61003c-server.md` §1): reading it destroys one pending DMM request. Do not read it.

## 7. Display context

[O] No GPE draw has executed in any recorded run (`draw #` count 0); the machine has no display or
panel model (`display-output-path.md` §1). The frame loop (`0x190c5f0`) that would issue the first
`drawFramebuffer` is downstream of the wait in section 3.

## 8. Assumptions, failures and repeatability

- One stop only, gdbstub attached (no `-S`, no breakpoints, no stepping). The block claim rests on
  state 1, timeout -1 and the absence of a reply source, not on two snapshots or an observer-free
  run. The 537 MB `run.out` was deleted after counting (kept `run.out.head200`, `run.out.non-gicdbg`).
- The QEMU source commit for binary `dc701d0b...` is not recorded; the eMMC base is
  `emmc-full-live2.img`, not E9212's canonical image.
- Failed receipts kept: `run-dmm-state-1` and `-3` (socket wedge), `run-dmm-state-2` (minfo oops;
  guest vfat writes did not reach the overlay), `run-dmm-bp-2` (unexplained stop), `run-dmm-bp-3`
  (eMMC panic), `run-appfw-stopdump-1` (driver lost with its shell), `run-appfw-stopdump-2`
  (`-serial file:` stall).
- Repeat: the command in section 3 with a new run directory (fixed `task_dump.py`: `--snapshots`,
  bounded `--snap-gap`); `uart_wedge_repro.py <rundir> --client nodrain|drain --count 10 --quiet 30`.
  Every driver that connects to `serial.sock` must drain it.

## 9. Next boundary

1. Repeat the stop location with a second independent snapshot and an observer-free control
   (`tools.research.a6700_run`).
2. Search `0x912503D0` across all of `usr_full` (rule out an AP-side registrant); decode the reply
   `udtr_ufp_exit` expects (`0x19c4`, `udtr_conv_stat2err` `0x3cd0`) and why AppConfig's BLE service
   path runs `udtr_ufp_exit`.
3. Then decide between an opt-in, fail-closed `0x912503D0` cmd-4 responder derived from that
   contract and a CP endpoint stub for the P17.4 / IRQ 92 handshake. Neither is implemented.
