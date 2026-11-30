# E0808 — ILCE-7M3 4.04: a one-shot volatile launcher loads Mod Loader v2 into RAM without `/setting` or `/etc/ld.so.preload` (QEMU), the 4.04 `libJiritsu.so` writes `libJit.so` to `/dev/nflasha6` before `dlopen`, and RearLcd60fps is the first hooked SMOD v2 mod on 4.04 (Unicorn + QEMU)

Date: 2026-11-30. **Offline only.** Disassembly of the 4.04 package files, Unicorn, and QEMU `sony-a7m3`
(QEMU 11.1.3 + the overlay of [E0807](0807-ilce-7m3-mod-loader-v2-port-loads-smod-from-sd-in-qemu.md), binary
`df635ee5…`) with the boot inputs of [E0791](0791-qemu-peripherals-vmstate-five-devices.md) and the virtual SD
slot of [E0805](0805-ilce-7m3-virtual-sd-slot1-mount-and-sd-staged-diagnostic.md). **No camera, USB device,
physical card, service mode (Senser/Jiritsu) or real internal storage was involved; nothing in this record was
run on hardware.** Every guest write went to a disposable qcow2 overlay of the emulator's eMMC image or to guest
RAM. Everything below is validated only in QEMU and/or Unicorn.

Labels: [C] confirmed by disassembly of the 4.04 files, a Unicorn run or a QEMU run receipt, [H] hypothesis,
[I] inference, [A] assumption.

Correction (2026-11-30, same day, before merge): a full per-function trace of the 4.04 `libJiritsu.so` corrects
two statements of the first version of section 2. `/tmp/jbusy` is a script-in-progress lock that must be
**absent** for `SET_FILE2` of `libJit.so` (the first version said it must exist), and the `/tmp/jiritsu/ramdsk`
tmpfs exists only inside `SET_FIRM` (the first version left its caller open). It also records that `/tmp` is the
NAND partition `nflasha10`, so Jiritsu `MOUNT` writes there. Sections 0, 1, 2, 6 and 7 are updated.

## 0. Short answer

- [C] **A volatile launch path works in QEMU.** `tools/native_camera/mlv2/ram_launch_ilce7m3.sh` runs the
  E0807 worker contract once, from a tmpfs kit directory, with no preload hook and nothing under `/setting`:
  it records the SHA-256 of `/etc/ld.so.preload` and a manifest of `/setting` (read only), refuses to run if
  either already carries a Mod Loader install, installs through `guard check` (stock) → `guard install` →
  `guard check` (must report `hooks=v2 shim=shim`), and records the persistent state again. In run145 the
  seventh "Mods" tab and a test mod ON/OFF worked and the launcher reported
  `A7M3_RAM_PERSISTENT_UNCHANGED`; a cold boot of the same overlay (run146) showed the stock six tabs and no
  loader process or tmpfs content.
- [C] **The 4.04 Jiritsu upload is not RAM-only.** `libJiritsu.so` 4.04 (`f4ba0aaf…`) `adj_cmd_set_file2`
  (`0x5E20`) mounts `/dev/nflasha6` on `/tmp/jiritsu` as **read-write vfat** with
  `MS_SYNCHRONOUS|MS_DIRSYNC|MS_NOATIME` (`0xC0ED0490`, no `MS_RDONLY`), opens the target with
  `O_WRONLY|O_CREAT|O_TRUNC` (`0x241`, mode 0755), writes, **`fsync`s**, closes, and only then, when the path is
  exactly `/tmp/jiritsu/libJit.so`, calls `dlopen(path, RTLD_LAZY)` (`0x60F8`) and `dlclose` (`0x6110`). Any
  `libJit.so` route on this body therefore writes `libJit.so` to the NAND service partition `nflasha6` before it
  runs; it can be deleted afterwards (`FILE_DELETE2`), but it is not zero-write. Jiritsu `MOUNT` also creates and
  removes its mount point `/tmp/jiritsu` on `/tmp`, which on 4.04 is the NAND partition `nflasha10` (vfat, shared
  with `/etc`; [E0806](0806-ilce-7m3-persistent-sd-boot-companion-in-qemu.md)). It need not touch `/setting`
  (`nflasha2`) or the files in `/etc`.
- [C] **Same command structure as the ILCE-6400A 1.01 library**, other addresses (section 2).
- [C] **First hooked SMOD v2 mod on 4.04.** RearLcd60fps ([E0740](0740-rear-lcd-60fps-high-quality-mod.md))
  builds for `TARGET_ILCE7M3` (Backup_read hook only, no live apply). Unicorn on the real 4.04 `libbackup.so`
  at two bases: only BK4 `0x01071489` changes (2 → 1) while ON. QEMU, loaded by the volatile launcher: the
  core relocated the hook to the live `libbackup.so` base (different on every boot), 714 real `Backup_read`
  calls passed through the hook during about 30 s ON, and OFF restored the 16 stock bytes.
- [C] A defect of the first 4.04 build (a 129-byte log line in a 128-byte stack buffer) corrupted the core's
  OFF path (run151); fixed with a 160-byte buffer for this target only.
- Not shown: the 30 → 60 fps effect itself (QEMU never read `0x01071489`); any physical behaviour.

## 1. Inputs and tools

| Input | Size | SHA-256 |
| --- | ---: | --- |
| 4.04 `nflasha15/lib/libJiritsu.so` | 154,284 | `f4ba0aaf0b45455cd004effdbbfffdfcaba825e7d14a4ae9a935c523573d202a` |
| 4.04 `nflasha15/lib/libbackup.so` | 9,384 | `b6420f8f7cacade524e1ba7c5b0d8b06691c22ed793dca084fdf1c1d9ae092f3` |
| 4.04 `nflasha15/lib/viewUnified2.so` | 10,854,816 | `f561a1e5fa0d10d55727dd4a10ced97c9613b698a40b489ff9317634485e5129` |
| 4.04 `nflasha15/lib/libObj.so` | 19,825,596 | `1117453a969c9dedeb9bf6b006514fd9c2644a79085590a797189df109d64d23` |
| 4.04 `av-cam.bin` (E0791 inputs) | 18,449,784 | `e1b0f84e8323005a34b43de6dd0083fca712d2c654f0d9716512e0a54631bbe7` |

The ILCE-6400A 1.01 `libJiritsu.so` (`c3621c7e…`) was not available on this host; section 2 compares against
the addresses published in [E0554](0554-a6400a-v101-jiritsu-command-dispatch.md) and
[E0643](0643-cxd90045-miscreg-efuse-and-a6400a-jiritsu-chunk-planner.md).

Built here with host clang and the single-object linkers of E0806/E0807 (no ARM binutils; the CI builds with gcc):

| Output | Bytes | SHA-256 |
| --- | ---: | --- |
| `libJit.so` from `jiritsu_ram_loader_ilce7m3.S` (camera path `/tmp/jiritsu/ramdsk/mlv2_ram_launch.sh`, not usable: section 2) | 392 | `1ced9ee5f1c631b1b0ca6bd5d87b6bc23807603ebffccecc071ca73e7ad6393a` |
| same, QEMU path `/tmp_bt/kit/mlv2_ram_launch.sh` | 384 | `a668962233233084be7fa4b472f1d51209500108ffdf41982a587337c3d777eb` |
| `RearLcd60fps.mod` (`TARGET_ILCE7M3`, fixed build) | 956 | `7e3f8f78f1c4fc0be9ceaf64fae3f9069af2536ef1a064ef1d11db3b1ac655ef` |

Loader binaries are the E0807 `rel3` set (guard, `mlv2.req`, `core.bin`; hashes in E0807). Test cards (4 GiB
SDHC FAT32, `qemu_media`): `MLV2.TAR` with guard, request, core and the mods, plus `RAMKIT/{LAUNCH.SH,
CARDREAD.ELF,LIBJIT.SO}`.

## 2. `libJiritsu.so` 4.04 against the ILCE-6400A 1.01 library [C]

The 4.04 library exports 126 symbols, including every handler name, so the addresses below come from
`.dynsym` and from Thumb disassembly with PLT and string resolution.

| Item | ILCE-6400A 1.01 (E0554/E0643) | ILCE-7M3 4.04 |
| --- | --- | --- |
| Dispatcher passed to `osal_reg_sync_msg_queue_cb` | `0x7015` | `0x6735` (queue `0x016F0480`) |
| Selector | halfword `+0x1A`, 1..18, TBB | same (`cmp #0x11`, TBB), same 18 log strings incl. `JIRISTU_*` |
| `GET_FILE` | halfword 8 | 8 |
| `adj_cmd_set_file2` | `0x5A68..0x5D26` | `0x5E20..0x61C8` |
| `dlopen("/tmp/jiritsu/libJit.so", 1)` / `dlclose` | `0x5D08` / `0x5D20` | `0x60F8` / `0x6110` |
| `cmd_mount`, `sys_mount`, `ramdisk_mount`, `ramdisk_umount` | — | `0x58CC`, `0x3834`, `0x4988`, `0x49E0` |
| `adj_cmd_set_firm`, `sys_file_chk_exist`, `jit_thread` | — | `0x5BE8`, `0x3A60`, `CImJiritsu::jit_thread` (`0x6B24`) |
| `get_access_filename`, `adj_cmd_get_file2`, `adj_cmd_get_file_hash` | — | `0x4F6C`, `0x53E0`, `0x62DC` |

- `cmd_mount` (`MOUNT`) area 0 creates the directory `/tmp/jiritsu` and mounts `/dev/nflasha6` there; the unmount
  form unmounts it and removes the directory. `/tmp` is not a tmpfs on 4.04: it is `nflasha10` vfat rw (E0806, QEMU
  run118 `/proc/mounts`, shared with `/etc`), so both steps change `nflasha10`. `sys_mount` always uses `vfat`
  with flags `0xC0ED0490`; for the card area (`sys_media_mount`, `/dev/mmca1` or `/dev/ms1` on `/mnt`) an exFAT
  card would therefore not mount [I, not executed].
- `sys_file_chk_exist` (`0x3A60`) returns **0 when the path exists** (`stat` succeeds) and 1 otherwise.
- **`/tmp/jbusy` is a script-in-progress lock.** `jit_thread` creates it (`open`, `0x6ECE`) right before the
  official Jiritsu script entry `RunScriptI` and `unlink`s it after (`0x6EF4`); at load time it falls back to
  the emergency script `/tmp/jiritsu/tmmc.jit` if it is still there (`0x6CD2`), and `cmd_format` deletes it.
  `adj_cmd_set_file2` (`0x5FD4`, only for the exact path `/tmp/jiritsu/libJit.so`) and `adj_cmd_set_firm`
  (`0x5C12`, log "jiritsu running") **refuse with `0x10000011` when it exists**. The normal state is no
  `/tmp/jbusy`; nothing has to create it. Because `/tmp` is on NAND, a lock left by an interrupted script would
  survive a restart until `cmd_format` [I].
- **`/tmp/jiritsu/ramdsk` exists only inside `SET_FIRM`.** `ramdisk_mount` (`tmpfs`, `size=5M`) has one caller,
  `adj_cmd_set_firm` (`0x5C94`). That handler mounts `nflasha6`, mounts the ramdisk, writes and `fsync`s
  `/tmp/jiritsu/ramdsk/jiritsu.dat` (at most 5 MiB), extracts it with `tar` into `/tmp/jiritsu` (that is, onto
  `nflasha6`), removes `/tmp/jiritsu/jcount`, and calls `ramdisk_umount` on every exit path (`0x5CD2`, `0x5D5C`,
  `0x5D64`). No other command leaves a tmpfs mounted under `/tmp/jiritsu`, so it cannot hold a launcher kit.
- `adj_cmd_set_file2`: byte `+0x1C` selects the target (0 → `nflasha6` on `/tmp/jiritsu`, 1 → the card on `/mnt`,
  `0xFF` → DMM); it refuses `jit.log` and `history.txt` as targets, and for `libJit.so` it requires `/tmp/jbusy`
  to be **absent** and at most 5 MiB used in the area.
- Read-only commands exist: `GET_FILE2` opens with `O_RDONLY` (flags 0 at `0x556A`) and `GET_FILE_HASH` returns an
  MD5. The path comes from `SET_FILE_PATH` and is joined to the area base (`/tmp/jiritsu` or `/mnt`);
  `get_access_filename` has no `..` filter, so a base-prefixed path such as `/mnt/../etc/ld.so.preload` would
  resolve outside the base [I, not executed]. Mode 0 mounts `nflasha6` read-write first, and every command
  needs service mode, so none of them is a read-only check of the camera.
- `jiritsu_ram_loader.S` and its 4.04 copy need no `libJiritsu.so` offset: they only rely on `dlopen` running
  the library constructor.
- The 6400A category word `0x1001` (E0554, `0x8A46`) was not located in 4.04; it is not needed here.

## 3. Volatile launcher (run145, run146) [C]

`ram_launch_ilce7m3.sh` (pinned `MLV2.TAR` digest after its header, package convention of E0681):

1. exits unless its own directory is on `tmpfs` (longest `/proc/mounts` prefix) and the card reader is there;
2. mounts its own tmpfs on `/tmp_bt` (E0807 contract);
3. prints `A7M3_RAM_PRE preload=<sha|absent> setting_manifest=<sha>` and refuses
   (`A7M3_RAM_REFUSED`) if `/etc/ld.so.preload` names `mlv2` or the E0806 companion files exist in `/setting`;
4. waits for `im.elf`, `libtestcmd.so`, `viewUnified2.so` and the card; checks the archive digest and member
   names before extracting;
5. `guard check` must report `STATE hooks=stock v1_build=-1 shim=zero`; `guard install`; `guard check` must
   report `STATE hooks=v2 v1_build=-1 shim=shim` (else `A7M3_RAM_VERIFY_FAILED`);
6. prints `A7M3_RAM_POST …` and `A7M3_RAM_PERSISTENT_UNCHANGED` or `…_CHANGED`;
7. watches the card like the E0807 worker (removal → `sd-disabled`, the core switches mods OFF).

It never opens `/setting` or `/etc` for writing (`tests/test_mlv2_ram_launch_ilce7m3.py`, 9 tests). Rollback:
the guard verifies stock bytes before writing; after an install, card removal restores the stock menu, and a
cold boot clears the RAM state.

`jiritsu_ram_loader_ilce7m3.S` is a DT_INIT constructor that does only `vfork`, `setsid`, `close(3..255)`,
`execve("/bin/sh", {"/bin/sh", MLV2_RAM_SCRIPT}, {"PATH=…"})` and `exit(127)` on failure; the parent returns
at once. Unicorn (both builds): the child path issues exactly that sequence and the parent returns with the
stack restored.

**[A] Transport stand-in.** QEMU has no Senser/Jiritsu device. The three kit files were copied by sector from
the card into a guest tmpfs (`busybox dd` from `/dev/mmca`, SHA-256 checked) and the constructor was run by
`LD_PRELOAD=/tmp_bt/kit/libJit.so /bin/busybox true` from the root console.

| Run | Overlay | Result |
| --- | --- | --- |
| run145 | new (stock) | Kit OK, trigger `rc=0`; launcher `sh` child of init; `FREEZE threads=176`, `STATE stock → v2/shim`, `A7M3_RAM_INSTALLED`, `A7M3_RAM_PERSISTENT_UNCHANGED` (`preload=absent` before and after). Menu: seventh "Mods" tab; "Hello A7M3" OFF → ON → OFF (`mod_on`, `mod_off`, `HELLO_A7M3 on/off`); live view afterwards. |
| run146 | run145's, cold boot, no injection | No `/etc/ld.so.preload`, empty `/tmp_bt`, no loader process, stock six-tab menu (the same keys land on "My Menu Setting"). |

`/setting/Backup.bin` and `Backup.bak` changed in both runs, also in run146 with no loader: the firmware saves
its own settings there.

## 4. RearLcd60fps for `TARGET_ILCE7M3`

### 4.1 4.04 contracts [C]

- `libbackup.so` `Backup_read` at `+0x1204` with the ILCE-6400 14-byte prologue
  `80b584b002af07f108034ff0ff32`; its IPC call is `backup_sync_msg(&ret, 0x3E014D, 3, 2)` with `{id, buf}` on
  the stack (`0x1222`).
- `viewUnified2.so` `CmnViewModelWrpCameraEeStatus::setCameraDispResolutionEEFrameRateNoAdapter(int dev)`
  (`0x2A2610`, static, `r0 = dev`) reads Display Quality `0x01070C8A` and, for High and `dev == 1`, BK4
  `0x01071489` (Standard: `0x0107148A`), then posts model request `0x172` to `model/CAMERA`. The library holds
  five `0x01071489` literals.
- Its reads go through `BackupManager::Bkup_Read` (`libObj.so` `0x15B2CC`), which calls `Backup_read`.
- Not identified in 4.04: the ILCE-6400 `getMountAdapterType` and panel-output (`0x1200600B`) helpers. The
  4.04 build therefore has no live apply: the override acts at Sony's next own call (eye sensor, Display
  Quality change, playback → shooting) [I].

### 4.2 Build

`mods/rear_lcd_60fps/build_v2_wsl.sh --target ilce_7m3` (gcc, CI) or the local clang equivalent: hook
`0x040b5204:80b584b002af07f108034ff0ff32:rlcd_hook_backup_read`, `--bss 36` (extra `all_reads` counter),
`--reloc-layout tools/native_camera/mlv2/reference_layout_ilce7m3.txt` (im.elf maps of a QEMU cold boot,
libraries only; `libbackup.so` at `0x040B4000`). The relocation table holds `libbackup.so` and the trampoline's
resume word `0x040B5213`. The ILCE-6400 and 6400A sources preprocess to the same text as before.

Two local-tool lessons: the layout must not contain `/dev/mem` lines (`pack_mod_v2` treats them as a library
named `mem` that spans the hook target), and the linker must keep `$d` mapping symbols or `pack_mod_v2` finds
no word to relocate.

### 4.3 Unicorn [C]

`mods/rear_lcd_60fps/test_mod_v2_unicorn_ilce7m3.py` maps the real 4.04 `libbackup.so` at `0x040B4000` and at
`0x04B27000`, parses, relocates and hooks the `.mod` as `core.c` does, and serves `backup_sync_msg` from a BK4
table. Both bases: stock read before ON gives 2; while ON, `0x01071489` gives 1 and `0x0107148A`,
`0x01070C8A`, `0x01071487`, `0x0107147D` are unchanged; a failed read leaves the buffer untouched; after OFF
and revert, 2. Log lines fit the 160-byte buffer.

### 4.4 QEMU (loaded by the volatile launcher) [C]

`libbackup.so` loaded at a different base in each boot (`0x04061000`, `0x040D3000`, `0x04062000`,
`0x040C4000`, `0x040B6000`; run13 reference `0x040B4000`).

| Run | What happened |
| --- | --- |
| run147, run148 | **Void.** The delayed `quit` of the previous run (sent to `LAST_MEM`) stopped QEMU 30 s in. |
| run149, run150 | ON: `Backup_read` live bytes `dff804f0 00bf00bf <mod+1> 0000 43f8` (hook relocated to the live base). After about 150 s idle in the menu the screen was black and the OFF key never reached the core; `im.elf` stayed alive with the hook in place. |
| run151 | Fast ON/OFF (< 60 s). OFF ran (`all=0x2ca`: 714 hooked calls while ON) but the core logged `mod_off 00000000` and the hook bytes stayed: the 4.04 log line (129 bytes with the newline) overflowed `char buf[128]` by one byte into the caller's stack. |
| run152 | Fixed build (`buf[160]` for `TARGET_ILCE7M3` only), long idle again: black screen, OFF not reached, as in run149/150. |
| run153 | Fixed build, fast ON/OFF: `mod_on 04c43000`; ON bytes as above; OFF: `mod_off 04c43000`, `Backup_read` back to `80b584b002af07f108034ff0ff3243f8`, mod log `all=0x2ca`; then 120 s idle **with the mod OFF and no hook**: black screen again. |

So the black screen after about a minute in the menu also happens without the mod; it is probably the
firmware's power-save timeout from which the emulated display does not come back [H]. All valid ON/OFF checks
were done within 60 s. `hits=0` in every run: QEMU never read `0x01071489` (Standard Display Quality by default,
no EE frame-rate transition), so the 30 → 60 fps change itself is shown only in Unicorn.

## 5. Two third-party ILCE-7M3 4.04 repositories (data only)

Both were cloned into a scratch directory and read; nothing from them was compiled, installed or run, and their
headers and C files were parsed as data with regexes. Upstream claims are leads (AGENTS.MD).

### 5.1 `ArcaneLantern/a7iii-open-gate-test` (kit 2 v15 `7617c19`, kit 2 v16 `d679075`)

- **Transport [C, their code].** `K2_open_gate/m3og.py` (v16) runs one service session per step: PMCA-RE
  service-mode switch and login, `READ_HASP`, Jiritsu MOUNT `00 00` (creates `/tmp/jiritsu`, mounts
  `/dev/nflasha6`), a known-answer read of `DeviceInfo.xml`, `SET_FILE_PATH /tmp/jiritsu/libJit.so`,
  **`SET_FILE2` of the pinned library** ("the camera writes it and loads it"), **`FILE_DELETE2`** of the library
  with a read that confirms it is gone, read and delete of the helper's result file, and always the unmount
  (`00 01`) and stop request. Its own text says the library "is written to the service work partition … and
  deleted again in the same session". There is no other USB transport: the safety of this route is the
  PC-side allowlist (only those commands, one pinned library, deletes limited to the library and the result)
  plus deletion after loading. It matches section 2: `libJit.so` is written to `nflasha6` and `fsync`ed before
  `dlopen`. The kit sends command codes `0x400F`..`0x4012` and `MOUNT 0x4002` with category `0x1001`; how
  `libsencore.so` maps them to the 4.04 halfwords 15..18 and 2 was not traced [I].
- The helper (`m3og.c`) reads and, in the test levels, writes av-cam RAM with `pread`/`pwrite` on `/dev/mem`;
  AGENTS.MD forbids DRAM access through `/dev/mem` on a camera ([E0647](0647-ilce6400-devmem-reboot-root-cause-and-policy.md)).
- **Tables against 4.04.** Static (`av-cam.bin`): v15 44 of 54 checks equal (LIRO header, both identity ranges,
  16 pages, 25 of 35 blocks); v16 45 of 55 (adds `dfe_l54`, `0x63E1B1B4`, 96 bytes). The 10 other blocks are
  runtime tables that are zero in the file. Live guest RAM (HMP `pmemsave` at PA = VA − `0x60000000`, read
  only, 59.94 Hz system): v15 31 of 35 blocks (run146), v16 32 of 36 (run154) equal the kit's stock bytes,
  including every NTSC runtime table; the four PAL runtime tables (`timing_rt_pal`, `timing_derived_pal`,
  `readout_a/b_pal`) differ while the system is NTSC [I].

### 5.2 `abetllacer/a7iii-1080p-10bit-comp0` (`609677e`)

- **Same transport.** `patch/run_hd_comp0.py` imports a copy of the kit's `m3og.py` and only swaps the step table
  for two pinned libraries (`libJit_hd_comp0_apply.so` `a58587d9…`, `libJit_hd_comp0_putback.so` `3e38cdad…`).
  The README's "Zero flash writes" does not hold for this transport: each run writes `libJit.so` to `nflasha6`
  and deletes it.
- **Mechanism.** `patch/m3hd_comp0.c` opens `/dev/mem` `O_RDWR`, checks the LIRO header, reads 24 blocks, refuses
  unless each holds its stock or target bytes, `pwrite`s the targets with read-back and rollback, and logs to
  `/tmp_network`. Its own header calls the result "uncompressed 8-bit 4:2:2" while the README says 10-bit; the
  README relies on a power-switch OFF/ON (warm suspend) to make the av-cam CPU see the patched code.
- **The 24 blocks against 4.04 [C].** LIRO header equal. In `av-cam.bin`, the 18 code and table blocks hold their
  stock bytes: `avc_start_{60,30,25,24}p_50m` (`0x63E34461`, `0x63E34529`, `0x63E3458D`, `0x63E345F1`, 6 bytes),
  `create_ch_*` (`0x63E38B84`, `0x63E38BD4`, `0x63E38BFC`, `0x63E38C24`, 6 bytes), `vfx_src_fmt` `0x63958FA6` and
  `vfx_dst_fmt` `0x639590C0` (`movs r2,#4 … adds r2,#3` → `#6 … #1`), `aic_en1_off` `0x63957C5E` and
  `aic_en2_off` `0x63957CD6` (`ldrb.w r3,[sp,#0x114/#0x115]` → `movs r3,#0; nop`), and six `saic_*` port counts
  `0x639313FA`..`0x63931512`. The six `yc_mode_*` words (`0x6433A3AC`..`0x6433A41C`, pool `0x295` → `0x2D9`,
  comp `1` → `0`) are zero in the file and hold their stock values in live guest RAM (run154). All 24 read as
  stock in QEMU.
- **SMOD v2 packaging: not done.** A Mod Loader v2 mod runs inside `im.elf`; none of `im.elf`'s `/dev/mem`
  mappings covers these physical addresses, so a mod would have to open `/dev/mem` and write av-cam DRAM itself
  (the method AGENTS.MD forbids on a camera), and the patched code runs on the av-cam CPU, whose cache behaviour
  QEMU TCG does not model. The emulator's movie encoder is a stub (`MOVIE_CODEC_HLE`), so a QEMU run could show
  only that bytes changed, not a 10-bit file.

## 6. Assumptions and limits

- [A] Section 3's transport stand-in replaces Senser/Jiritsu. The camera build's default script path
  `/tmp/jiritsu/ramdsk/mlv2_ram_launch.sh` does not exist outside `SET_FIRM` (section 2), so a camera route needs
  another way to place the launcher on a tmpfs. Whether `im.elf` keeps the injected loader after leaving service
  mode is untested (on the ILCE-6400A, recovery needed an ordinary restart, E0668).
- [A] E0805/E0807 emulator options (powered sub-micro frames, `idt-reg-readback`, …).
- Binaries are clang builds; the CI gcc builds were not run here.
- Nothing was run on a camera. The owner's rules exclude Senser/Jiritsu on this body.

## 7. Next boundary

1. A camera route for the kit that does not write `nflasha6` or `nflasha10`, or an owner decision to accept those
   writes and the deletions. It also needs a launcher delivery that does not rely on `/tmp/jiritsu/ramdsk`, and a
   result channel that the host can read without a `..` path.
2. The two 4.04 helpers for RearLcd60fps live apply; an emulated Display Quality = High run to observe the
   `0x01071489` override.
3. A decision on the 1080p comp=0 patch: it needs av-cam DRAM writes through `/dev/mem`, which AGENTS.MD forbids on
   a camera, so it is not packaged as an SMOD v2 mod.
