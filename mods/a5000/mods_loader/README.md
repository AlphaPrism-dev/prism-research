# a5000 SD mod loader

`loader.c` builds `mods_loader.so`, loaded into `im.elf` at boot by the autostart in
[`mods/a5000/sd_boot`](../sd_boot/README.md). It is the CXD90014 counterpart of
[Mod Loader v2](../../../tools/native_camera/mlv2) and reuses its on-disk **SMOD v2** format
(`mlv2.h`) and syscall helpers (`mlv2_sys.h`).

## What it does

- **Default (safe, verified in the emulator):** the constructor self-gates to `im.elf`, scans
  `/android/mnt/sdcard/MODS` and `/setting/a5k/mods` for `.mod` files, reads and validates each
  SMOD v2 header (magic, version, code/bss sizes, entry offsets, hook count) and logs it to
  `/setting/a5k/mods_loader.log`. It does **not** map or run mod code in the constructor, so the UI
  comes up normally.
- **Apply path (implemented, OFF by default, experimental):** the engine maps each auto-on mod's code
  RWX, verifies it (FNV-1a), zeroes its bss, applies its hooks (save original → template fixup →
  patch → i-cache flush) and runs its `on(2)` entry. Two opt-in triggers exist:
  - `/setting/a5k/mods/APPLY_IN_CTOR` — apply in the constructor. **Wedged `im.elf`** in the emulator
    (too early; UI never came up), even for a hook-free mod.
  - `/setting/a5k/mods/APPLY_WORKER` — apply from a deferred worker thread (a raw `clone` sharing
    `im.elf`'s address space, waiting ~45 s past boot). The thread **spawns cleanly and `im.elf`
    boots normally**, but applying from it still wedged `im.elf` at ~45 s. Cause not yet isolated (a
    raw `CLONE_THREAD` task has no TLS; `ml_flush_all` juggles CPU affinity off the main thread).

  Both stay off by default. A robust deferred apply (pthread or `CLONE_SETTLS`; flush without affinity
  moves; gate on the target libraries being mapped) is the next increment, tracked in
  [`docs/a5000/SD_LOADER_PORT.md`](../../../docs/a5000/SD_LOADER_PORT.md). The engine is kept so it is
  complete and reviewable.

## Build

```
mods/a5000/mods_loader/build.sh OUTDIR            # OUTDIR/mods_loader.so
mods/a5000/mods_loader/build.sh OUTDIR testmod    # + OUTDIR/testmod.elf (hook-free test mod)
```

The test mod is packed into SMOD v2 with the shared tool:

```
python -m tools.research.pack_mod_v2 --elf OUTDIR/testmod.elf --name "A5K Test" \
    --on tm_on --off tm_off --bss 4 --auto-on --out A5KTest.mod
```

## Scope and safety

- RAM-only: the loader maps mod code into `im.elf` with `mmap`/`mprotect`; it writes no Sony firmware
  byte on disk. A power cycle is stock once the autostart is removed.
- Everything was exercised only in the `sony-a5000` QEMU machine; no camera was used.
- Not yet: the deferred worker thread; Mods-menu rows for the discovered mods
  ([`mods/a5000/mods_menu`](../mods_menu/README.md) builds the row/page nodes); the RLC1/SMNU/TGT1/
  EXC1 SMOD v2 trailers; per-a5000-library hook-site tables for real feature mods.
- Header-validation and the default-off apply gate are pinned by `tests/test_a5000_mods_loader.py`
  (no emulator or firmware input).
