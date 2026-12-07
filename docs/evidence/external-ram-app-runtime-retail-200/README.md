# External receipt: a RAM-only app runtime inside `im.elf` on ILCE-6400 retail FW 2.00 (`8.2.5.7`)

Date: 2026-12-05 (camera sessions on 2026-12-02, 2026-12-03 and 2026-12-04). Contributor: the author
of the pull request that adds this file, working with an AI assistant (Claude). Scope: how a
self-contained native runtime, loaded as one Mod Loader v2 mod, starts small apps from the SD card,
what those apps can reach, and how everything is given back, on one ILCE-6400 running build
`8.2.5.7`. This record is **not an upstream a6400 milestone**. It does not change the a6400 status
snapshot or its test count.

The runtime is the contributor's own code (its Mods row reads `Arcade 8.2.5.7`); its source, its
apps and the apps' content are not part of this record. Only free software is named below
(doomgeneric with Freedoom data, the PCSX-ReARMed interpreter); other apps are described by kind and
size.

## In short

- **Load.** One SMOD v2 mod runs inside `im.elf`. At ON it finds the two OSD planes in
  `/proc/self/maps`, checks free memory, maps its own stack and frame buffers, starts one worker
  thread and redirects two `im.elf` GOT words to catch camera sleep. Apps are position-independent
  `ARC1` packages read from the SD card through Sony's Fsys, relocated into a fresh mapping, given a
  fresh memory arena, and unmapped when they return.
- **Access.** An app is native code in `im.elf`'s address space: no sandbox. Through the runtime it
  gets a 640×480 RGBA4444 back buffer copied to both OSD planes, the camera keys (swallowed from
  Sony while it runs), touch, a millisecond clock, a memory arena (25.2–26.2 MiB with this
  runtime's own 16 MiB reserve for Sony), read-only SD files and a log.
- **Exit.** On the camera, sessions ended by MENU held 800 ms or by the app returning; every OFF
  that followed logged that the worker was gone, and the next ON in the same boot always started
  cleanly. By the source and in simulation (not observed): OFF also stops a running app, a 3 s
  watchdog, an 8 MiB memory floor and camera sleep end the runtime, the OSD is cleared, every
  runtime mapping is unmapped, the GOT words are put back if still the runtime's, and Mod Loader
  restores its 12-byte input hook. Until reboot, the runtime's files in `/tmp_bt`, the mod's code
  mapping (kept by Mod Loader) and, by estimate, Sony's copies of the swallowed key events remain.
- **Measured** on the contributor's camera: 12 ON sessions, 14 app launches, no refusal and no
  failure in the three kept logs; a doomgeneric + Freedoom app ran 82 s while available memory
  (`MemFree + Inactive(file)`) went down to 35,040 kB and MemFree to 1,112 kB, camera stable.
- **Not solved:** giving an app all the memory and hardware it asks for. The arena size follows
  from the runtime's own reserve for Sony (25.2–26.2 MiB with 16 MiB kept, up to 30.2 MiB with the
  10 MiB of an earlier build), not from a measured ceiling; the GPU was never used; only `8.2.5.7`
  on one body was run. The open/close GOT words are the same ones WiFiSync uses: never switch both
  mods ON together.

## Inputs

| Input | Size (B) | SHA-256 |
| --- | ---: | --- |
| `Update_ILCE6400V200.exe` (Sony public updater) | `314,230,712` | `ea460cbec5f8b62119630f0a653eeca4f4ffad887670e60c0fd9c0345e6b30a6` |
| `nflasha15_unpacked/bin/im.elf` (`8.2.5.7`) | `21,868` | `866729eb0bc1e6f5aba04d8bf8e45491985afe89a078ccb106a1ce2476865225` |
| `nflasha15_unpacked/lib/libObj.so` (`8.2.5.7`) | `20,860,436` | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `nflasha15_unpacked/lib/libInfraFsys.so` (`8.2.5.7`) | `411,548` | `75f24fd03f4a187563622d6320f0690108fa6e231ac6e84cbda9303b8dc9af2c` |
| `0800_appli/setting/kemco.txt` (kernel command line file, `8.2.5.7`) | `1,655` | `5f9573148e6dc71d9ddf8f64de1311e6241a411eaba110288ae83f5cc02d50ca` |
| Runtime mod, build that ran on 2026-12-03 (contributor's, not published) | `28,072` | `fec6b5c95d06c6f480274403c2e7e71a5904140a92f04be21d76133cc09be73c` |
| Runtime mod, build that ran on 2026-12-04 (contributor's, not published) | `29,304` | `75875f68fddca1c6a08a12bee4e0aaae2ff1f920951353c77cab99768cc9f79a` |
| Runtime log, 2026-12-03 (294 lines) | `8,155` | `f12e976ad196be69ca15fdda61f561318873ceba2ef2aeed48ee3c78ec1681cc` |
| Runtime log, 2026-12-04, first set, "12-04a" (135 lines) | `4,805` | `bab4bf9f4efd357b5acf1c4171ab662cf0c4a0739e333ebdc2423902f6277062` |
| Runtime log, 2026-12-04, second set, "12-04b" (152 lines) | `4,638` | `256551124177323f530ec06abe26d42614bf310d7ab102772b1b7bb381aa9662` |

The firmware files come from the same updater as the [retail WiFiSync
receipt](../external-wifisync-retail-200/README.md) (same `libInfraFsys.so` hash). The logs and the
mod files are the contributor's and are not attached: the logs name private test apps. Each log
line is `<monotonic ms> <key> <value>`, the value in hexadecimal; lines whose key is `|` carry an
app's own `ap_log` text. Numbers below are decoded from those values.

Which mod wrote which log: the contributor's notes record `fec6b5c9` installed on 2026-12-03 and
`75875f68` installed on 2026-12-04, and name `75875f68` as the last build run on the camera. The
logs agree: the 2026-12-03 log has no `on_active_file_kb` line (added in `75875f68`), and neither
2026-12-04 log has an `announce_swallowed` line (added by the next build, which did not run).

Tools: repository `main` at `e1c78c3bb` (`tools.research.elf_symbols`, `tools.research.bl_disasm`,
`tools/native_camera/mlv2/core.c`, `mods/wifisync/wifisync_mod.c` read); Python 3.15.2 with
pyelftools 0.33 and Capstone 5.0.7, run with `-I`; the contributor's Unicorn 2.1.4 suite with the
real `8.2.5.7` libraries; `arm-linux-gnueabi-gcc` 13.3.0 in an Ubuntu 24.04 container without
network for the mod builds.

## Method

1. **Physical.** Mod Loader v2 and the runtime mod were installed in RAM (`/tmp_bt/mods/`) by the
   contributor's phone app; apps were copied to `A:/Arcade/` on the SD card. The contributor
   switched the mod ON and OFF in the Mods tab and used the apps. The runtime's own log
   (`/tmp_bt/arcade/arcade.log`, RAM) was read back afterwards with `tools/camera_debugger.py read`
   (read-only). No other camera access was made for this record; the 2026-12-02 `/proc/mounts` and
   `/proc/meminfo` values quoted below come from the contributor's earlier read-only debugger
   sessions.
2. **Offline, firmware.** The addresses the runtime relies on were re-read in the `8.2.5.7` files
   as data: dynamic symbols, `.rel.plt` relocations, bytes and a few Thumb instructions.
3. **Offline, binary.** The `75875f68` mod file was parsed as data: SMOD v2 header, hook record,
   RLC1 table, every `svc` site of its code and its path strings.
4. **Offline, source.** The runtime source matching `75875f68` was read; Mod Loader v2
   (`tools/native_camera/mlv2/core.c`) and WiFiSync (`mods/wifisync/wifisync_mod.c`) were read at
   `e1c78c3bb`; pending pull request #1220 was read at `2898d9661`.

## 1. How an app loads

### ON (on the thread that calls the mod's `on()`, kept short)

Order of the runtime's `on(1)` entry, which Mod Loader v2 calls after writing the mod's hook
(`enable_loaded_arg()` in `core.c`):

1. Refuse if a worker named `arcade` from an earlier ON is still alive (`/tmp_bt/arcade/worker`
   holds its TID; `/proc/self/task/<tid>/comm` is checked).
2. Find OSD A and OSD B in `/proc/self/maps`: the `/dev/stream` mappings with file offsets
   `23a80000` and `23b16000`, read-write, at least 614,400 bytes. These are the mappings `im.elf`
   already has (E0298, safe OSD capture); the runtime never opens `/dev/stream` itself.
3. Read `/proc/meminfo`. Available memory is `MemFree + Inactive(file)`. ON is refused below
   11,696 kB: an 8 MiB floor, plus 1,456 KiB of the runtime's own buffers, plus a 2 MiB margin.
4. Map, all anonymous and read-write: a 256 KiB region aligned to its size (one context page at
   the bottom, the worker stack above), a 614,400-byte back buffer and a 614,400-byte spare buffer.
5. Start one worker with a raw `SYS_clone` (flags `0x01250f00`: `CLONE_VM | FS | FILES | SIGHAND |
   THREAD | SYSVSEM | CHILD_CLEARTID | CHILD_SETTID`, no `CLONE_SETTLS`). A `pthread_create`
   option exists for a future GPU worker and was never used on the camera.
6. Install the sleep hook: check four `im.elf` ranges by hash (the `/sys/power/state` writer at
   `0x93d8`, its path at `0xbf5e`, `open@plt` at `0x8e6c`, `close@plt` at `0x9024`), then replace
   the GOT words of `open` (`0x14c20`) and `close` (`0x14cac`), but only if both still point into
   libc, libpthread or `im.elf` code. Otherwise it logs `suspend_hook_busy` and goes on without it.

**Physical** (12 of 12 ONs in the three logs): no refusal; `thread_kind 1` (clone); OSD A at
`0x0e393000` and OSD B at `0x0e879000` in all 12 sessions, across three boots (the monotonic
clock restarts between the three logs). The worker
logged its inherited policy as `sched_was 00020001` (`SCHED_RR`, priority 1) and `sched_now
00000000` (`SCHED_OTHER`; the `sched_setscheduler`, `setpriority(nice 10)` and
`sched_setaffinity(CPU 3)` calls all returned 0). The sleep hook was installed in the 5 sessions of
2026-12-04 (`suspend_hook 1`) and refused in all 7 sessions of 2026-12-03 (`suspend_hook_busy
12a01f25`: at least one of the two words did not point into libc, libpthread or `im.elf` code; the
logged value is the `open` word; the log does not name its holder). **Probable holder:** WiFiSync
from `main` (`e88c78fd`), which the contributor ran on the same camera that day; the contributor's
notes know no other mod that sets these words.

**Inference:** the thread that runs a mod's `on()` (Sony's menu thread) runs at `SCHED_RR`
priority 1, because a cloned thread starts with its creator's policy.

While the sleep hook is in, every `open` and `close` that `im.elf` itself makes through its PLT
goes through the runtime's two hooks, which issue the system calls directly.

### The worker

- Waits, without a time limit, for MENU or a shutter half-press (the user closing Sony's menu), so
  it never draws over the menu. Logged `menu_closed` 496 to 8,418 ms after ON.
- Resolves `WidgetSystem::sys_getInstance` (touch) and the five Fsys entry points, each checked by
  hash. All 12 sessions logged `widget 06043da9` and `fsys 00000000` (resolved). With the symbol
  at `libObj.so+0x5f0da9`, `libObj.so` was mapped at `0x05a53000` in every session, not at the
  `0x05d18000` of `reference_layout_ilce6400.txt` (see Related records): addresses must be
  resolved at run time.
- Loads the resident launcher, then runs `poll`, the app's `frame`, the screen copy, and sleeps to
  the next 33 ms tick (at least 1 ms every frame).
- Reads `/proc/meminfo` once a second and ends the runtime (app and launcher) below 8 MiB
  available.

### Packages (`ARC1`)

Format, from the runtime's `arcade_payload.h` (unchanged between the two builds that ran):

- 48-byte header: magic `ARC1`, version 1, image size, bss size, relocation count, Thumb offsets of
  `payload_init`, `payload_frame`, `payload_quit`, FNV-1a 32 of the image and of the relocation
  words, API version.
- The image (linked at address 0), then `nrel` 32-bit image offsets. Loading adds the mapping base
  to each of those words. The packer refuses any dynamic relocation other than `R_ARM_RELATIVE`,
  any `DT_NEEDED` and any interpreter, so a package has no shared library.
- Limits: image 8 MiB, bss 16 MiB, 256 Ki relocations.

Loading (source, `75875f68`): read the header and image through Fsys in 64 KiB blocks, check the
limits, the image hash, each relocation offset and the relocation hash, refuse a file longer than
its header says; map image + bss read-write-execute (rounded to 4 KiB); apply the relocations;
clean and invalidate caches by running `cacheflush` on each of the four CPUs in turn; call
`payload_init` with a function table. Any failure unmaps everything and returns a code
(`EABSENT`, `ETRUNC`, `EDAMAGED`, `EVERSION`, `EMEMORY`, `EINIT`) to the launcher.

- The resident launcher (`A:/Arcade/ARCADE.BIN`, 46,440-byte image, 207 relocations in all 12
  sessions) asks for a package with `pkg_start("<DIR>/JEU.BIN")`. The package is loaded after the
  launcher's frame and runs in its place; the launcher's arena is set aside untouched. Two launcher
  builds ran, differing in bss only: 41,244 B (2026-12-03 and 12-04a, mapping 90,112 B) and
  75,296 B (12-04b, a larger game list, mapping 122,880 B).
- **Budget** for a package: available memory − 16 MiB (kept for Sony) − the runtime's 1,456 KiB −
  the launcher's mapping and used arena pages. Its arena is the budget minus its own mapping, at
  most 48 MiB, read-write, pages taken on first touch. Check against the log of 2026-12-04, first
  launch: `pkg_avail_kb` 44,828 → (44,828 − 16,384 − 1,456) KiB − 90,112 B launcher mapping =
  27,545,600 B, the logged `pkg_budget`; first launch of 12-04b: (45,640 − 16,384 − 1,456) KiB −
  122,880 B = 28,344,320 B, also as logged.
- When `payload_frame` returns 1, the runtime calls `payload_quit`, closes the package's Fsys
  handle, unmaps its arena and image, gives the launcher its arena back, and reports the result
  through `pkg_result`.

**Physical** (three logs): 14 package launches, 0 refusals, no `pkg_err` line, `pkg_fails 0` in
every session that ran one.

| Date | Kind of app | Image (B) | Relocations | Budget (B) | Arena (B) | `pkg_start` → `pkg_init` | Ran | End |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 2026-12-03 | 8 launches of 5 game packages (7 sessions) | 97,904 – 1,795,164 | 246 – 600 | 26,132,480 – 31,969,280 | 24,199,168 – 31,686,656 | 0.05 – 0.35 s | 17.7 – 46.8 s | 4 returns, 4 MENU held |
| 2026-12-04 | emulator, own test program | 67,212 | 58 | 27,545,600 | 27,381,760 | 0.05 s | 37.7 s | MENU held |
| 2026-12-04 | emulator, free demo program | 270,036 | 2,007 | 27,660,288 | 26,791,936 | 0.17 s | 32.9 s | returned |
| 2026-12-04 | doomgeneric + Freedoom | 353,676 | 1,636 | 27,496,448 | 26,894,336 | 2.36 s | 82.2 s | MENU held |
| 2026-12-04 | PCSX-ReARMed interpreter, test program | 534,432 | 2,065 | 28,344,320 / 27,373,568 | 27,463,680 / 26,492,928 | 0.13 / 0.14 s | 39.2 / 40.6 s | returned twice |
| 2026-12-04 | 8-bit console emulator | 85,888 | 500 | 26,472,448 | 26,378,240 | 0.05 s | 3.1 s | returned |

`pkg_start` → `pkg_init` covers the read, the checks, the relocation, the cache flush and the app's
own `payload_init`; doomgeneric's init reads its WAD (`R_Init` to `ST_Init` in the log). The
2026-12-03 budgets are larger because that build kept 10 MiB, not 16 MiB, for Sony.

## 2. What an app can reach

| Resource | How | Class |
| --- | --- | --- |
| Screen | `ap_backbuffer()`: 640×480 RGBA4444 (alpha 15 opaque, 0 shows live view). `ap_present()` copies it whole into OSD A and OSD B every frame; one plane alone flickers ([E0074](../0074-native-hardware-tally-frame-milestone.md)). | physical |
| Keys | The runtime's EventManager::push hook queues the mapped camera keys (family `0x1501_iiis`) and swallows them from Sony while an app runs; every other event goes to Sony. `ap_poll()` returns down / pressed / released masks. | physical (`swallowed` counts in every log). On 2026-12-02, with an earlier build (`a15633f2`) showing a key-test pattern, the contributor pressed Playback, MOVIE, half and full shutter and reported that everything worked; whether a file was created was not recorded. |
| Touch | Read each frame from `WidgetSystem` (finger 0 record), not swallowed: Sony also sees it. | source |
| Time | `ap_ticks_ms()` (monotonic), `ap_sleep_ms()`. | source |
| Memory | `ap_alloc()` from one arena (zeroed, 8-byte aligned, never freed), `ap_arena_free()`. | physical (arena sizes in the table above) |
| SD card | `ap_file_size()`, `ap_file_read()` under `A:/Arcade/`, read-only, through `Fsys_Open` (flag 1 = read, as in [E0698](../0698-wifisync-camera-side-mod.md)), `Fsys_Read`, `Fsys_Seek`, `Fsys_Close`, `Fsys_Stat`. Paths: letters, digits, `_ - . /`, no `..`, at most 80 characters. The card is not mounted in Linux. | physical |
| Log | `ap_log()`: one line in the runtime's log, which is capped at 64 KiB. | physical |
| CPU | The app's code runs on the runtime's worker: `SCHED_OTHER`, nice 10, pinned to CPU 3. | physical |
| Anything else in `im.elf` | Nothing stops an app from calling Sony functions, issuing system calls or writing any writable memory of `im.elf`: no sandbox. | inference |

Not provided: GPU, audio, network, writing files, other processes. The GPU (DMP SMAPH-S30) was
never used: rendering is CPU-only into the OSD planes.

**Fsys on the camera (physical).** In all 12 sessions the resident `ARCADE.BIN` (an 8.3 upper-case
name) was found and read. On 2026-12-04 doomgeneric found `DOOM/FREEDOOM.WAD` (log `adding
DOOM/FREEDOOM.WAD`), and its optional `doom/commandes.txt`, which the card layout does not
include, gave `fsys_open_miss A:/Arcade/doom/commandes.txt` and `fsys_code 80000041`. So
`Fsys_Open` returns `0x80000041` for that path; the contributor's simulator had used `0x80000002`
for a missing file.

**Contributor's notes, no kept log (2026-12-02):** a long file name (`doom/freedoom1.wad`) that the
contributor confirmed was on the card was not found, three times, while the 8.3 name `ARCADE.BIN`
was. The runtime since requires 8.3 upper-case names; whether Fsys resolves long names is not
established.

**Offline (binary, `75875f68`).** The 175 `svc` sites of the mod's code set `r7` to one of 23
numbers: `exit`, `read`, `write`, `open`, `close`, `unlink`, `lseek`, `rename`, `mkdir`, `munmap`,
`setpriority`, `clone`, `sched_getparam`, `sched_setscheduler`, `sched_getscheduler`, `nanosleep`,
`prctl`, `mmap2`, `gettid`, `sched_setaffinity`, `sched_getaffinity`, `clock_gettime`, and the ARM
`cacheflush` (`0x0f0002`, loaded with `movw`/`movt` into `r3`, then `mov r7, r3`). 174 sites have an
immediate move to `r7` within the 12 instructions before; the scan found no other number. The
paths it opens are `/proc/self/maps`, `/proc/meminfo`, `/proc/self/task/<tid>/comm`, files under
`/tmp_bt/arcade/` (log, rotated log, worker TID file, `pthread` marker, a test copy of
`ARCADE.BIN`, `files/`) and `A:/Arcade/...` through Fsys. `/lib/libc-`, `/lib/libpthread-` and
`/im.elf` are only compared with `/proc/self/maps` lines, and `FN: READ A:/ARCADE/HELLO.TXT` is the
built-in test pattern's label (Fn reads that file). The code contains no `/dev` string and not
the FORMAT key value `0x1A00002E`. The 2026-12-03 build (`fec6b5c9`) scans the same way: 159 `svc`
sites using a subset of the same numbers (no `rename`), the same paths without the rotated log,
no `/dev`. The apps are separate binaries and were not scanned; the runtime gives them no
file-write call, and doomgeneric's freestanding libc refuses write modes in `fopen` and sends
`fwrite` only to the log.

### Input details

- **Physical** (owner's observation, 2026-12-04): while an emulator app ran, some keys made Sony's
  playback screen flash for a moment. **Inference** (contributor's simulation with the real
  `libObj.so` and the key logs of 2026-12-02): Sony's key thread pushes a screen-change event
  `0x15070010` in the same millisecond as Playback, MENU and some half-presses; `75875f68` swallows
  the key but passes that event, and Sony redraws. A build that also swallows it has not run on the
  camera.
- **Offline** (`core.c`): Mod Loader v2 refuses to switch a mod ON when its hook target does not
  hold the original bytes (`tgl_err 2`). FilmSimulations
  ([E0822](../0822-a6400-8257-physical-hardware-filmsims-and-mlv2-post-menu-fix.md)) hooks the
  same EventManager::push entry on `8.2.5.7`, so it and this runtime cannot be ON at the same time:
  the second one is refused. Not tried on the camera.
- **Inference:** EventManager::push queues an event and Sony's dispatcher frees it later, so a
  swallowed event is never freed. The contributor's estimate from the allocation path is about 184
  bytes of `im.elf` heap per swallowed key (an earlier note said 24), kept until reboot: about
  0.2 MB for the 1,163 keys swallowed on 2026-12-03. Not measured.

## 3. How an app exits

| Exit | What happens | Seen on the camera |
| --- | --- | --- |
| App returns 1 | Package: back to the launcher, everything of the package unmapped. Launcher: the runtime ends (`worker_end_why 0`). | yes: 8 package returns, 6 runtime ends |
| MENU held 800 ms | Two paths, in both builds that ran (one `cmp.w r2, #800` in `cam_poll`, one in the hook): the worker ends the session once MENU has been down 800 ms, before the release, and the hook then swallows that release; if the worker is busy (for example loading a package), the hook ends it at the release and swallows it. Both log `worker_end_why 1`. | yes: 6 sessions; the log does not say which path fired |
| OFF in the Mods tab | Keys back to Sony first, stop request, wait up to 2.5 s for the worker, OSD cleared, mappings unmapped, sleep hook removed. | OFF yes (9 times); OFF while an app was running: no |
| Watchdog | The hook gives every event back to Sony if the worker has not beaten for 3 s (60 s while a package loads). | simulation only |
| Memory floor | Checked each second; below 8 MiB available the whole runtime ends, app and launcher (`worker_end_why 3`). | simulation only |
| Camera sleep | Through the GOT hook: stop before `im.elf` writes `/sys/power/state`, wait up to 1.5 s. Without the hook: a jump of the boot clock against the monotonic clock stops the app after resume. | simulation only |

**At the end** (source, `75875f68`): the worker calls the app's `payload_quit`, unmaps the package,
calls the launcher's quit, clears OSD A and B to transparent if it drew (Sony redraws its icons on
its next change), unmaps the arena, the resident image, the back and spare buffers, deletes the
worker TID file and exits. OFF then unmaps the stack region, puts each GOT word back only if it
still holds the runtime's hook, and returns. Mod Loader then restores the 12 hook bytes, only if
they still hold its own jump (`hooks_revert()` in `core.c`; otherwise `mod_off_failed`). If the
worker does not end within 2.5 s, OFF logs `off_worker_alive` and leaves the worker's stack mapped
(the worker still unmaps its other buffers when it ends); a new ON is refused while it lives.

**Physical:** every one of the 9 OFFs in the logs wrote `off_worker_gone` (worker ended, stack
unmapped); none wrote `off_worker_alive`. In each case the worker had already ended by MENU held or
by the launcher, so OFF stopping a running app was not exercised. Three sessions end their log
without an OFF line.

### What stays behind

- The runtime's own stores outside its mappings while ON: the OSD pixels and the two `im.elf` GOT
  words (when not busy); Mod Loader writes the 12 EventManager::push bytes. Its calls into Fsys and
  `WidgetSystem` also change Sony's state as any caller's would.
- Files in `/tmp_bt` (tmpfs, 1,024 KB on this body per the contributor's read of `/proc/mounts` on
  2026-12-02): the mod file and `/tmp_bt/arcade/arcade.log` (at ON a log over 32 KiB becomes
  `arcade.old.log`). The worker TID file is deleted when the worker ends; only if OFF times out
  (`off_worker_alive`) do the TID file and the 256 KiB stack region stay. All go at reboot.
- The runtime writes nothing to the SD card or to flash: Fsys is opened with the read flag only,
  and the system-call and path scans above found no other write path. Apps were not scanned (see
  above).
- Mod Loader keeps the mod's code mapping after OFF and reuses it at the next ON (`load_code()`:
  "old mappings are never unmapped").
- Sony's heap keeps the swallowed events (inference above).

## 4. Memory with Sony running

| Log, ON | MemFree at ON (kB) | Available at ON (kB) | `Active(file)` (kB) | `AnonPages` (kB) | Lowest available (kB) | Lowest MemFree (kB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 12-03 ON 1 | 1,404 | 43,472 | – | – | 42,288 | 1,200 |
| 12-03 ON 2 | 2,300 | 43,340 | – | – | 39,192 | 1,108 |
| 12-03 ON 3 | 2,868 | 41,176 | – | – | 37,156 | 1,124 |
| 12-03 ON 4 | 3,428 | 39,452 | – | – | 36,988 | 1,080 |
| 12-03 ON 5 | 3,016 | 38,788 | – | – | 36,512 | 1,216 |
| 12-03 ON 6 | 3,324 | 38,620 | – | – | 35,848 | 1,056 |
| 12-03 ON 7 | 3,416 | 37,956 | – | – | 33,848 | 1,364 |
| 12-04a ON 1 | 5,228 | 45,452 | 10,408 | 36,620 | 44,352 | 4,128 |
| 12-04a ON 2 (doomgeneric) | 5,284 | 45,508 | 10,408 | 36,632 | 35,040 | 1,112 |
| 12-04b ON 1 | 1,916 | 53,804 | 2,344 | 36,168 | 40,028 | 1,264 |
| 12-04b ON 2 | 6,460 | 45,352 | 10,076 | 37,108 | 44,588 | 5,472 |
| 12-04b ON 3 | 6,152 | 45,288 | 10,096 | 37,116 | 38,940 | 1,356 |

Available = `MemFree + Inactive(file)`. "Lowest" values are the worker's once-a-second readings over
the whole session. `Active(file)` and `AnonPages` are logged from `75875f68` on.

**Physical:**

- MemFree stays at 1–6 MB with Sony running. The kernel command line file of the `8.2.5.7`
  updater (`/setting/kemco.txt`, in the input table) sets `page_alloc.minkb=128
  page_alloc.lokb=1024 page_alloc.hikb=1280`; this body's live command line was not read. The
  ILCE-6400 command line recorded upstream (`research/reports/a6400_hw_dump.txt`, line 6, another
  body and a 2021 kernel build) has the same values.
  [E0758](../0758-codec10-high-bit-depth-cortex-a5-codec.md) reports the same MemTotal
  (112,544 kB) and MemFree of about 1.2–3 MB.
- In the session that ended with doomgeneric, available memory was 44,780 kB at its `pkg_start`;
  the session minimum was 35,040 kB, and MemFree went down to 1,112 kB, with no memory stop, no
  failure and the camera responsive.
- Between the two ONs of 2026-12-04a, available memory rose by 56 kB with `Active(file)` unchanged
  and `AnonPages` +12 kB.
- In 2026-12-04b, ON 1 was 261 s after boot (its monotonic timestamp). Available memory fell by
  8,452 kB to ON 2 while `Active(file)` rose by 7,732 kB (91 %) and `AnonPages` by 940 kB, whose
  origin is unknown. Between ON 2 and ON 3 it fell by 64 kB.
- On 2026-12-03 available memory at ON fell by 5,516 kB over 7 cycles; that build did not yet log
  `Active(file)`.

**Inference:**

- The kernel reclaimed page cache under the apps' load: MemFree stayed near 1 MB while
  `MemFree + Inactive(file)` fell by about 9.7 MB. The logs hold no `Cached` value and no reclaim
  counter.
- The drop after boot is mostly Sony's file cache becoming active (91 % matched by
  `Active(file)`); the 940 kB of `AnonPages` is not attributed.
- No runtime leak: every OFF unmapped the runtime's memory (`off_worker_gone`), and the
  contributor's simulation found the same mapping list after 7 ON/OFF cycles as before the first.
  The +12 kB of `AnonPages` in 12-04a matches the heap estimate for the 64 keys swallowed in
  between, but heap growth is page-granular and shared with all of `im.elf`, so it is not
  attributed.

**Contributor's notes, no kept log (2026-12-02):** an earlier build that counted MemFree alone
against the same 11,696 kB threshold refused ON twice (MemFree 2,068 and 1,648 kB). The
`/proc/meminfo` read that day: MemTotal 112,544, MemFree 4,572, Buffers 1,540, Cached 50,724,
`Active(file)` 18,988, `Inactive(file)` 32,832, Shmem 444, SReclaimable 1,292, Mapped 26,700 kB,
no swap.

## 5. Frame rate and screen copy

| Log | Build | Copy method | Mean copy (ms) | Worst copy (ms) | Frames / s |
| --- | --- | --- | ---: | ---: | ---: |
| 12-03, 7 ONs | `fec6b5c9` | 4-byte stores | 22.55 (407,225 ms / 18,058 frames; per ON 21.95–32.27) | 62–78 | 16.6–24.8 |
| 12-04a ON 1 | `75875f68` | 32-byte `LDM`/`STM` blocks | 9.14 | 18 | 29.9 |
| 12-04a ON 2 | `75875f68` | same | 9.36 | 86 | 28.3 |
| 12-04b ON 1, 2, 3 | `75875f68` | same | 8.95, 14.67, 9.11 | 31, 42, 12 | 14.9, 22.7, 10.7 |

Mean copy = `present_ms_sum / frames`. Frames per second = `frames` over the time from `active` to
`worker_end_why`, for the whole session (launcher and apps together). The worst frame was 70 ms
in 12-04a ON 1 and 1,543 ms in ON 2; the log does not say which frame that was (the contributor's
notes put it at doomgeneric's start).

- **Offline** (contributor's Unicorn count): the full copy into both planes went from 544,343
  instructions with 307,200 4-byte stores to 96,017 instructions with 38,400 32-byte stores, same
  bytes at the same addresses.
- **Inference:** the copy is limited by the number of bus writes to the OSD mapping, not by
  computation. A full-screen copy into both planes costs about 9 ms per frame of a 33 ms budget.
  The memory attribute of `im.elf`'s `/dev/stream` mapping was not read.
- **Inference:** doomgeneric ran at about 28 frames per second. The log counts frames per session
  only; the 28.3 of 12-04a ON 2 includes the launcher and the emulator app.
- The PCSX-ReARMed interpreter's own log lines give 300 emulated frames in 34.0 s and 32.6 s
  (8.8–9.2 per second).

## 6. Shared `open`/`close` GOT words

WiFiSync on `main` installs its sleep hook on the same two `im.elf` GOT words
([docs/WIFISYNC_PORTING.md](../../WIFISYNC_PORTING.md)). The two mods behave differently when the
other already holds them:

| | This runtime | WiFiSync on `main` (`e1c78c3bb`) | WiFiSync with pending PR #1220 |
| --- | --- | --- | --- |
| Words held by another mod at ON | `suspend_hook_busy`, no hook, falls back to the clock check | `suspend_hook_check()` refuses only a half-own pair; otherwise saves the other mod's words as "originals" and installs its own | refuses ON (`rs_suspend 42`, `RS_E_GOT_WORD`), nothing written |
| Hook bodies | issue `open`/`close` as system calls | issue `open`/`close` as system calls (do not chain) | same |
| OFF | restores a word only if it is still its own | restores its saved "originals" | unchanged by the PR; with a foreign word ON is refused, so none is saved |

**Physical:** on 2026-12-03 the runtime found a foreign `open` word (`0x12a01f25`) at all 7 ONs and
stayed without a sleep hook; it ran 7 cycles normally. **Probable:** WiFiSync from `main`
(`e88c78fd`) was ON first for all 7 cycles, the safe order, with the runtime backing off. On
2026-12-04 the contributor's universal WiFiSync test build (from the code that PR #1220 ports)
refused ON while this runtime was ON (confirmed by the contributor), then installed its hooks when
started without it (reported in #1220).

**Inference** (source reading, not run): with this runtime ON first and WiFiSync from `main` second,
the runtime's sleep stop never runs, and WiFiSync's OFF writes the runtime's hook addresses back
into `im.elf`. If the runtime goes OFF before WiFiSync, `im.elf`'s `open` and `close` then run
through the runtime's code. Mod Loader keeps that code mapped and the hooks fall through to the
system call when the runtime is OFF, so no crash is expected, but nobody has run this. **Rule: never
switch WiFiSync and this runtime ON together.**

## 7. Addresses (`8.2.5.7`)

| Item | File | Address | How found |
| --- | --- | --- | --- |
| EventManager::push entry | `libObj.so` (`60ffd2b0…`) | VA = file offset `0x842598` | dynsym `_ZN12EventManager4pushEP5Eventb` = `0x00842599`, size 180; the 8.2.5.7 hook of [E0802](../0802-bm-blockers-phase-a-8257-profile-live-picker-hardening.md) |
| 12 original bytes | same | `0x842598`..`0x8425a3` | `2de9f04184b0044602af0846` = `push.w {r4-r8,lr}`, `sub sp,#0x10`, `mov r4,r0`, `add r7,sp,#8`, `mov r0,r1`; resume at `0x8425a4` (`mov r5,r1`) |
| Same 12 bytes elsewhere | same | file offset `0x9c0808` | byte search: 2 occurrences, the second not covered by a dynamic symbol (a different function, as [E9248](../9248-cp8-8257-libobj-mapping-and-aslr-anchor.md) found), so the site is identified by symbol and address, not by bytes |
| Hook record in the mod | `75875f68` | target `0x0655a598`, RLC1 word `0x0655a5a5` | SMOD v2 hook record and RLC1 table (`libObj.so` reference range `0x05d18000`..`0x07144000`); template `dff804f000bf00bf` + mod offset `0x4019`; the same target and resume values as E0802 |
| `open` GOT word | `im.elf` (`866729eb…`) | VA `0x14c20`, file offset `0x4c20` | `.rel.plt` `R_ARM_JUMP_SLOT` (type 22) `open`; file value `0x00008e58` (lazy stub); `open@plt` `0x8e6c` loads through it |
| `close` GOT word | same | VA `0x14cac`, file offset `0x4cac` | `.rel.plt` `R_ARM_JUMP_SLOT` `close`; file value `0x00008e58`; `close@plt` `0x9024` loads through it |
| `/sys/power/state` | same | VA `0xbf5e`, file offset `0x3f5e` | one occurrence in the file |
| Fsys entry points | `libInfraFsys.so` (`75f24fd0…`) | `Fsys_Open` `0x1bf84`, `Fsys_Read` `0x18588`, `Fsys_Close` `0x18388`, `Fsys_Stat` `0x1a544`, `Fsys_Seek` `0x18e8c` | dynsym (Seek: `0x00018e8d`, size 624; the others as in the WiFiSync receipt) |
| `WidgetSystem::sys_getInstance` | `libObj.so` | `0x5f0da8` | dynsym `_ZN2ux6wgtsys12WidgetSystem15sys_getInstanceEv` = `0x005f0da9`, size 24 |

The `im.elf` values equal the `8.2.5.7` lines of `docs/WIFISYNC_PORTING.md`.

## Related records

- [E0074](../0074-native-hardware-tally-frame-milestone.md): OSD A/B physical addresses, RGBA4444,
  both planes must be painted. Same here.
- E0298 (safe OSD capture): `im.elf` already maps OSD A/B through
  `/dev/stream`; opening it from another process preceded a reboot. This runtime writes
  `im.elf`'s existing mapping from inside `im.elf` and never opens the device.
- [E0019](../0019-multithreading-and-sys-clone.md): `SYS_clone` under the emulator with glibc's
  NPTL flags (`0x3d0f00`, with `CLONE_SETTLS`). The runtime's raw clone has no `CLONE_SETTLS`, so the
  worker shares its creator's thread pointer and must not call code that keys state on
  `pthread_self()` (the reason for the unused `pthread_create` option).
- [E0034](../0034-stream-device-and-graphics-allocator-boundary.md): `/dev/stream` and the graphics
  allocator in the emulator. Not used by this runtime.
- [E0643](../0643-cxd90045-miscreg-efuse-and-a6400a-jiritsu-chunk-planner.md) uses an 8 MiB
  MemFree floor as a conservative probe policy. Not a contradiction, but with Sony running MemFree
  alone sits at 1–6 MB on this body, so a MemFree-only floor refuses; this runtime counts
  `MemFree + Inactive(file)`.
- [E0758](../0758-codec10-high-bit-depth-cortex-a5-codec.md): 4 × Cortex-A5, no NEON, no hardware
  divide; same MemTotal as here.
- [E0822](../0822-a6400-8257-physical-hardware-filmsims-and-mlv2-post-menu-fix.md): FilmSimulations
  hooks the same EventManager::push entry on `8.2.5.7`.
- [E0802](../0802-bm-blockers-phase-a-8257-profile-live-picker-hardening.md): the `8.2.5.7` hook
  at `0x842598` (reference VA `0x0655A598`, resume `0x0655A5A5`). Same values here.
- [E9248](../9248-cp8-8257-libobj-mapping-and-aslr-anchor.md): in the QEMU guest `libObj.so` moves
  with each boot; it infers a fixed camera base of `0x05d18000` from the profile anchor.
- [`notes/ilce6400-fw200-8257-macos-patch-notes.md`](../notes/ilce6400-fw200-8257-macos-patch-notes.md):
  a live `8.2.5.7` session with `libObj.so` at `0x05a53000` (bias `-0x2c5000`), labelled ASLR.
- [Retail WiFiSync receipt](../external-wifisync-retail-200/README.md): same `libInfraFsys.so`
  and Fsys identities.

One refinement, no contradiction: on this body `libObj.so` was at `0x05a53000` in all 12 sessions
across three boots, the base of the patch notes, not the `0x05d18000` that E9248 infers for the
camera. **Inference:** on this body the base does not move between boots, so the notes' "ASLR"
label is not shown on the camera. Mod Loader's RLC1 step adds the live bias to hook targets and
listed words, which is why a mod built against the reference layout still lands.

## Not established

1. The 12 hook bytes after OFF were not read on the camera. **Inference:** they were back each
   time, because Mod Loader refuses ON (`tgl_err 2`) unless every hook target holds its original
   bytes, a failed revert leaves the mod enabled (`mod_off_failed`), and each of the 9 ONs that
   followed an OFF in the same boot (12-03: 6, 12-04a: 1, 12-04b: 2) reached the runtime's
   `on()`. Mod Loader writes `mod_off` or `mod_off_failed` to `/tmp_bt/mods/mod_loader.log`; that
   log was not read or kept. The restore was also checked in the contributor's simulation.
2. The GOT words after OFF were not read either. That they were restored is **inferred** from the
   next ON logging `suspend_hook 1` (which needs both words to point into libc, libpthread or
   `im.elf` code), 3 times on 2026-12-04.
3. Watchdog, memory-floor and camera-sleep exits, and OFF while an app runs, were exercised in
   simulation only.
4. The `pthread_create` worker option never ran on the camera. The GPU was never used.
5. Builds other than `8.2.5.7`: an `8.2.6.0` mod was built and never run; the ILCE-6400A target
   was only prepared. One body was used.
6. Giving an app all the memory and hardware it asks for is not solved: the arena (25.2–26.2 MiB
   on 2026-12-04, up to 30.2 MiB with the earlier 10 MiB reserve) follows from the runtime's own
   reserve for Sony; the real ceiling with Sony running was not measured. Taking more (Sony's memory
   units, a larger Linux memory) was only studied offline.
7. Long file names through Fsys; the swallowed-event heap cost; whether swallowed keys keep Sony's
   auto power-off timer from resetting.
8. The cause of the playback-screen flashes is probable, not proven on the camera.
9. A fault inside an app is a fault in `im.elf`. With `exception.reboot=1` in the updater's
   kernel command line file (this body's live command line was not read) a camera restart is
   expected (inference); no app fault happened in these sessions.

## Reproduce

The physical part needs the runtime, which is not published. The firmware facts can be checked
from the public updater, unpacked as in the
[WiFiSync receipt](../external-wifisync-retail-200/README.md). Commands from the repository root:

```bash
USR=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked
python -m tools.research.elf_symbols $USR/lib/libObj.so | grep -E 'EventManager4push|WidgetSystem15sys_getInstance'
python -m tools.research.bl_disasm dis 0x842598 0x10 --file $USR/lib/libObj.so --base 0
python -m tools.research.elf_symbols $USR/lib/libInfraFsys.so | grep -E ' Fsys_(Open|Read|Close|Stat|Seek)$'

python - "$USR" <<'EOF'
import struct, sys
usr = sys.argv[1]
im = open(usr + "/bin/im.elf", "rb").read()
obj = open(usr + "/lib/libObj.so", "rb").read()
# im.elf is ET_EXEC: the segment that holds the GOT maps VA 0x14xxx at file offset 0x4xxx
for name, va in (("open", 0x14C20), ("close", 0x14CAC)):
    print(f"im.elf GOT {name} VA {va:#x}: file word {struct.unpack_from('<I', im, va - 0x10000)[0]:#010x}")
print(f"im.elf VA 0xbf5e: {im[0x3F5E:0x3F6F]!r}, occurrences {im.count(b'/sys/power/state')}")
win = obj[0x842598:0x8425A4]
print(f"libObj+0x842598: {win.hex()}  occurrences of these 12 bytes: {obj.count(win)}")
EOF
```

Expected output of the last block:

```text
im.elf GOT open VA 0x14c20: file word 0x00008e58
im.elf GOT close VA 0x14cac: file word 0x00008e58
im.elf VA 0xbf5e: b'/sys/power/state\x00', occurrences 1
libObj+0x842598: 2de9f04184b0044602af0846  occurrences of these 12 bytes: 2
```

To read a runtime log with the same keys, decode the third field of each line as hexadecimal and
pair `present_ms_sum` with `frames` for the mean copy time.

## Boundaries

- One ILCE-6400 on `8.2.5.7`, RAM only, three days. The logs are the runtime's own; no external
  measurement of timing or memory was taken.
- The 2026-12-03 log covers only the sessions after that day's last restart; earlier runs that day
  (cause of the restart not recorded) were lost with their log, and the 2026-12-02 builds are not
  counted in the 12 sessions.
- Nothing here is a mod for the repository: no code, no package and no build recipe is added.
