# ILCE-5000 (CXD90014): SD-card mod loading, auto-boot and Mod Manager — survey and port plan

Status: **survey** (2026-12-12). The only working a5000 code so far is the RAM-only menu rows in
[`mods/a5000/mods_menu`](../../mods/a5000/mods_menu/README.md), installed over the emulator's root
shell. This note records what Mod Loader v2, SD auto-boot and the Mod Manager do today for the
`CXD90045` bodies, the emulator facts gathered for the a5000, and what a `CXD90014` port of each
would need. It claims no a5000 support for any of the three; none has been built or run.

Labels: **[E]** emulator, **[S]** static analysis, **[I]** inference. Body: none (emulator only).

## How the repository does each today (all `CXD90045`)

- **Mod Loader v2** (`tools/native_camera/mlv2/`): a shim in the zero tail of `libtestcmd.so`, a
  position-independent core from `/tmp_bt/mlv2/core.bin`, a guard that installs with `im.elf`
  threads frozen (`mlv2_guard.c`), and per-target `*_layout.py` files. Mods are `SMOD v2` files
  (`mlv2.h`) read from `mods/` on the card. The menu build appends a fake **7th "Mods" tab** and is
  written around the `CXD90045` menu (`core.c` `core_before_set_root`, which accepts only a 6- or
  7-child root; `PAS_MenuListTab`, the 7th-tab rectangle tables). There is no `CXD90014` layout.
- **SD auto-boot** (`sd_boot*.sh`, `sd_boot_hook.c`, `card_read.c`): a hook added to
  `/etc/ld.so.preload` over a `CXD90045` service mode (Jiritsu USB) spawns a worker that reads
  `MLV2.TAR` from the card by parsing FAT/exFAT off the raw block device (major 250). Evidence
  (E0681) is QEMU plus offline only.
- **Mod Manager** (`tools/mod_manager_gui.py`, `src/a6400/mod_manager/`): the supported bodies are
  hard-coded in `SUPPORTED_CATALOG_TARGETS`, `TARGET_MLV2_LAYOUTS`, `SUPPORTED_MLV2_TARGETS`,
  `USB_DEBUGGER_TARGETS` and the UI option list. Every transport is a `CXD90045` one (native USB
  debugger, Senser, Jiritsu); there is no telnet/adb transport.

The a6000 (`CXD90014`) uses none of the three; it has only the RAM-only `mm_install.py` menu rows.
The a5000 is in the same position.

## Emulator facts for the a5000 card path

Gathered in the `sony-a5000` QEMU machine with an SD image attached (`A5K_SD`, FAT), firmware 1.10:

- [E] The card is a **FUSE mount at `/android/mnt/sdcard`** (`FuFsys … fuse.FuFsys rw` in
  `/proc/mounts`), owned by `im.elf`, not a Linux VFS `vfat` mount. It is **read-write**: creating
  `MODS/` and writing then reading a file back works. This matches the a5000 RE note
  `storage/0001` (libInfraFuFsys bridges the engine Fsys to `/android/mnt/sdcard`).
- [E] The raw card block devices exist too: `/dev/mmca` (250:10) and `/dev/mmca1` (250:11), as in
  the a5000 RE note `boot/0017`.
- [E] `im.elf` links **glibc 2.11.2** with `libdl` and `libpthread` already mapped — so a preload
  `.so` can use `dlopen`/`pthread` rather than being limited to raw syscalls.
- [E] `string_korean.uxc` is a read-only private mapping inside `im.elf` (the menu rows relabel
  unreferenced strings there).
- [E] `/setting/mode` exists and is empty (no `dmode`, no `env.txt`); `/setting` is writable.
- [S] There is no `/tmp_bt` on the a5000; the writable tmpfs seen is `/android` (and `/tmp`).

## What a `CXD90014` (a5000) port of each would need

### 1. Load mods from the card in the MENU (loader)

A loader running inside `im.elf` that scans a card folder for `SMOD v2` mods, builds the menu rows
from that list with the method already proven in `mods/a5000/mods_menu` (rows and extra pages on the
Application tab, not a 7th tab), and applies a mod's hooks when its row is switched ON.

- Reuse: the `SMOD v2` format (`mlv2.h`) and the row/option/page encoding in `mm_install.py`.
- New for the a5000: read the folder through the FUSE mount at `/android/mnt/sdcard` (the engine
  Fsys owns the card; a worker thread inside `im.elf` is the natural place), rather than the
  `CXD90045` `/tmp_bt` + raw-FAT path. The `core.c` 7th-tab build does not apply.

**Partly implemented**: [`mods/a5000/mods_loader`](../../mods/a5000/mods_loader/README.md) builds a
preload `.so` that, loaded into `im.elf` by the autostart, scans `/android/mnt/sdcard/MODS` and
`/setting/a5k/mods` and **discovers and validates SMOD v2 mods** (header check, logged). Verified end
to end in the emulator: with a hook-free test mod in `/setting/a5k/mods`, a cold boot logged
`discovered … A5KTest.mod` / `code_size 216` with `im.elf` and the MENU UI healthy (receipt
[`docs/evidence/external-a5000-mods/README.md`](../evidence/external-a5000-mods/README.md) §6).

**Menu rows for the discovered mods work** (opt-in via `/setting/a5k/mods/MENU_ROWS`): the deferred
worker builds a toggle row for each discovered mod on the **Application tab of Sony's own MENU**,
labelled with the mod's name, and applies the mod when the row is switched **On**. This is an
in-process port of [`mods/a5000/mods_menu`](../../mods/a5000/mods_menu/README.md) (`mm_install.py`):
the row value handlers live in the loader `.so`, so the five `CmnViewProcessDataMgr` vtable slots
point straight at them (no code cave), and the row/option/page `CmnViewSettingNode`s are built in one
anonymous mapping and spliced onto the live Application tab; library offsets are resolved from
`/proc/self/maps`. Verified end to end in the emulator — two mods (`Blackout`, `FreeCapture`) appeared
as named rows under "Application List"/"Introduction" with the stock On/Off options; switching one On
logged `menu_on …/FreeCapture.mod` and `testmod-on-in-im.elf` (the mod's `on(2)` ran inside `im.elf`),
the row's value flipped On, and the whole MENU/UI stayed healthy (receipt
[`docs/evidence/external-a5000-mods/README.md`](../evidence/external-a5000-mods/README.md) §7).

**Auto-apply also works** (opt-in via `/setting/a5k/mods/APPLY_WORKER`, no menu rows): the worker maps
each auto-on mod RWX, verifies its FNV-1a and runs its `on(2)`. Verified in the emulator (receipt §6).
Two fixes were needed for both paths: a per-CPU `ml_cacheflush` instead of `ml_flush_all`'s affinity
juggling (hangs off the main thread), and PIC mod code (`-fpie`, so the mod runs at the loader's mmap
base). The constructor-time apply path stays off (too early; it wedges `im.elf`).

Switching a row **Off** runs the mod's `off(2)`, restores every hook's original bytes and unmaps the
code; switching On again re-applies. The full On/Off/On cycle was verified in the emulator with a
hook-free mod (receipt §7).

Still open:
- Hook-site tables and code-cave relocation for the a5000 libraries, for real feature mods (the
  verified mod is hook-free, so the hook apply/revert engine is exercised only by the test contract,
  not yet against a live a5000 hook site), plus the RLC1/SMNU/TGT1/EXC1 SMOD v2 trailers.

### 2. Start at power-on (sdboot)

The a5000 RE (`boot/0003` of Oein/a5000-cfw) shows `/sbin/init` reads `/setting/env.txt` and honours
`LD_PRELOAD` only when `/setting/mode/dmode` exists, and the preload is inherited into `im.elf`.
Both files live on `/setting` (rw FAT, NAND-backed, reboot-recoverable), so a hook `.so` placed there
and named in `env.txt`, with `dmode` present, is the entry point — the a5000 equivalent of the
`CXD90045` `/etc/ld.so.preload` route.

**This part is implemented**: [`mods/a5000/sd_boot/install_autostart.py`](../../mods/a5000/sd_boot/README.md)
installs and removes exactly that autostart plumbing (it writes only `/setting/env.txt`,
`/setting/mode/dmode` and copies a caller-supplied `.so` under `/setting`; it carries no payload of
its own and writes no firmware byte). Its config builders are covered hermetically by
`tests/test_a5000_sd_boot.py`, and the tool was **verified end to end in the emulator** with a benign
marker `.so`: after `install` and a cold reboot of the same NAND, the marker's constructor had run
inside `im.elf` (`/setting/a5k/boot_marker.txt` written) and `marker.so` was mapped in
`/proc/<im.elf>/maps`; `--remove` cleared both files (receipt
[`docs/evidence/external-a5000-mods/README.md`](../evidence/external-a5000-mods/README.md) §5). This
is the same `env.txt` + `dmode` mechanism the a5000 project documents (`boot/0003`, 2026-12-08).

What is still open is the **payload** this autostart would load: the in-`im.elf` mod loader of
step (1). Writing `/setting` is a NAND change, so on a real camera this route is governed by the
prism-loader repo's hardware-verification and recovery rule, not this one.

### 3. Mod Manager

A desktop entry for the a5000 should **not** be added to the `CXD90045` target lists until a loader
and a transport exist: the repo forbids a profile that claims compatibility for a body that has
never been run (`docs/ADDING_A_BIONZX_CAMERA.md`). When (1) and a transport (the a5000's telnet/adb,
e.g. via OpenMemories-Tweak) are built and run, the body can be registered in the manager's lists.

## Not claimed

Nothing above has been built or run. (1) and (2) are designs over emulator observations; (3) is
deliberately deferred. The one thing that exists and is tested (emulator only) is the menu-row
installer in `mods/a5000/mods_menu`.
