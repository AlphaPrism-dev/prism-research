# E6700025 - ILCE-6700 ROM-only power-on in the emulator: the camera's loader runs all 27 steps, its kernel brings up four CPUs, mounts the squashfs root and loads the Sony modules (run `m2-dram`); userspace start not observed; frontier F32 opened

**Date:** 2026-12-14 (session) · **Round:** E6700025 · **Type:** milestone run record (host-side emulator run; no write to the camera, no camera access of any kind). Opens frontier F32.

Labels: [O] observed in a run log, the kernel capture or the run summary (run name and file given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

Run: `artifacts/a6700-runs/m2-dram` (`start.txt`: `boot=rom`, `build=6ed46cfb03b2-78eb5963`, `order=darwin->ap+cp`, inputs `mira[W] cetus[W] boot0[O] boot1[O] user[O] darwin[O]`). Binary: `artifacts/toolchains/qemu-a6700-build/bins/6ed46cfb03b2-78eb5963/qemu-system-aarch64`, sha256 `78eb596359dbd0f820fc7c5ea7f3c0e979a142392b078a00b66888ab00726b92`, emulators `6ed46cf`. Budget 3.0 s AP guest time; stop reason `budget`; AP guest time at stop 3,007,000,000 ns; host wall time 22:46:14 to 22:48:32 UTC (2 min 18 s). The power-on launcher is `venv/bin/python -m tools.research.a6700 power-on` with zero flags (nothing preloaded).

## 1 The chain, in order [O] unless marked

1. **Power order.** Darwin starts alone. Its power state (SRAM `0x200026D4`) reaches 1 "Seton" at Darwin time 112 ms (`power_on.darwin_ns_at_ap_power_on` = 112000000, window [111 ms, 112 ms]); the MFS5 slave is armed at icount 65546 (`dw.log`). AP and CP start there (E6700023). [A] Seton stands for the unknown supply enable.
2. **AP boot ROM and eMMC loader.** The AP starts in its mask ROM and the eMMC loader prints `eMMC Loader Ver.00.76 (Sep 20 2022 23:56:21)` (`ap-esram-end.bin`, `loader-log.txt`). The step table of `summary.json` lists 27 steps, from "DBG/UPD SW Read" (step 1) to "SPI 1st" (step 27), with no failure record. Steps 12 to 27 carry flag 0x8000 in the table. The loader's own log has 2 lines; its ring header `[+8]` = 1 (the value plan D names for a suppressed ring) [I, E6700020 section 5].
3. **Darwin link.** The AP SIO link carries 37 transfers each way (`timebase.frame_counts_at_stop`, `sio` tx and rx), and the first XFER returns Darwin byte 0x10 (E6700022). Later XFERs underrun (30 underrun lines in `dw.log`, rate-limited).
4. **The camera's own kernel.** `Linux version 4.9.186-scel (0000400063@dic-0000400063-u16) ... #1 SMP PREEMPT Mon Mar 17 22:00:25 JST 2025` in the DRAM capture `ap-dram-16m.bin` (the loader's load of the kernel and initrd from eMMC is [I]; the loader log does not show the load).
5. **Four CPUs.** `CPU1: Booted secondary processor`, `CPU2: ...`, `CPU3: ...`, then `Brought up 4 CPUs`; memory `3695072K/4194304K available`. Cores 1-3 are released through the 32-bit DRAM window of E6700024.
6. **Root mount.** `VFS: Mounted root (squashfs filesystem) readonly on device 1:0.` at kernel time 1.039249 s; `Freeing unused kernel memory: 320K` at 1.042595 s.
7. **Sony modules.** `devno: loading out-of-tree module taints` at 1.156316 s; `dma330`, `ALFReD`, the eMMC `Samsung 4FTE4R` with 1864 MiB and `pnflasha` partitions, and backup.ko `NO SAVE MODE`.
8. **Kernel console.** The console is the RAM ring `klog0` (`0x20000@0x400040000`) and `ttynull0`; there is no UART console, so `ap-uart0.log` is 0 bytes. That is the camera's behaviour as the kernel log shows it [O, kernel cmdline and log].
9. **End.** The last timestamped kernel line is at 1.962042 s (158 timestamped lines). The budget ended at AP time 3.007 s with the kernel quiet.

## 2 Not observed: userspace start [O-neg] and [I]

- [O-neg] No runtime `Kernel panic - not syncing`, no runtime `Failed to execute`, no `No working init found`, no `VFS: Unable to mount` line. Those strings are in the kernel image only as format or table strings, which the search matched without a runtime timestamp.
- [I] PID 1 was started: the kernel frees its init memory just before it runs `/sbin/init` (`init=/sbin/init` is on the command line; the freeing line is at 1.042595 s).
- [U] That `/sbin/init` ran and that any userspace process ran. No userspace output reached any console (`ap-uart0.log` empty), and a search of the DRAM capture found no timestamped userspace line. So the milestone is kernel-level: root mounted and modules loaded. It is not evidence of a userspace start, and no record should say "to userspace" without that evidence.

## 3 Kernel-log items still open [O]

- `dwc3 f10c0000.usb: not a DesignWare USB3 DRD Core`, followed by `failed to initialize core` and `Configuration mismatch. dr_mode`. The DWC3 core is the opt-in `dwc3-gadget` page only (INVENTORY A21).
- `amba_device_add() failed (-19)` for `/soc/spi1@F1018000`, `spi2@F1019000`, `spi3@F101A000`, `spi4@F101B000` (0xF1018000..0xF101B000). The SPI1-4 blocks are deferred in the model (AP-16).
- eMMC `HS200 mode is not enabled in device controller` (2 lines). E6700020 section 5.

## 4 Regression and the runs behind the chain

- E3 preload heads in the latest plan pairs: `m-e3-default` icount 145,053,219 and `m-e3-scuoff` icount 145,058,138 (verdict `reached` in both); the earlier pairs `c3`, `g`, `i`, `j`, `k`, `l` show the same two values. The build of each pair is not restated here; the run summaries hold it.
- Run receipts for each plan's gate: `i-gates` (plan I), `j-gates` (plan J), `k-gates` (plan K, lockstep before the gate), `l-gates` (plan L, before the alias: ESR `0x86000010`), `p-261214173849` and `p-261214200946` (plans D, F, H). Plan-level records: E6700020 to E6700024.

## 5 Frontier F32, ROM-only power-on to Linux userspace (opened by this record)

F32 is the boot track that follows the preload path. It is proposed in the session fact sheet as "ROM-only power-on to Linux userspace" and supersedes the preload path as the focus for boot work; F31 (live-view path) stays open. The hypotheses and discriminators are in `docs/a6700-cp/frontier/F32.toml`.

Open items, in order of cost:
1. [U] Userspace start (section 2): trace the `/sbin/init` exec and its first syscalls (no new camera access).
2. [U] The kernel's DWC3 and SPI1-4 probes (section 3): decode the probe checks against the model's registers.
3. [U] The eMMC host mode after tuning (HS200 not enabled).
4. [U] Why the loader ring is suppressed (`[+8]` = 1) and why steps 15 and 16 (`ld mini-ldr.bin`, `snd bin BootRom`) are skipped under flag 0x8000 [I, the loader's choice].
5. [U] Darwin's re-arm timing after XFER #1 (30 underruns). Each underrun is a visible firmware retry, never a faked success.
6. [A] The CPU low alias (E6700024), the Darwin Seton gate (E6700023) and the camera's real rail and PCIe behaviour: camera go-aheads only (F32-H7, F32-H8).
7. [U] Throughput: 2 min 18 s of host wall for 3.0 s of AP guest time; the CP and Darwin emulation bound it (E6700022).
