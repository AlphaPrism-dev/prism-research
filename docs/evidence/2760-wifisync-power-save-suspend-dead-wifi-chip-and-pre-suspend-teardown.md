# E2760 — WiFiSync and the camera's power-save suspend: the Wi-Fi chip comes back dead, a command to it wedges the next suspend, and `im.elf`'s suspend writer is a safe place to tear the AP down first

Date: 2026-11-30. Physical observations on one ILCE-6400 2.00 (public-updater build 8.2.5.7) running
contributor WiFiSync test builds through Mod Loader v2 (RAM only), plus offline static analysis.
The code of the fix is proposed in a separate WiFiSync pull request; this record is the evidence
behind it.

Labels: [C] confirmed by a captured log or disassembly, [O] observed by the camera owner without a
captured log, [I] inference.

## Short answer

1. [C] After a power-save suspend and wake with WiFiSync's access point up (its own `bcmdhd`
   instance, as `mods/wifisync/wifisync_ap.sh up` loads it), the Wi-Fi chip no longer answers on
   SDIO: the kernel logs `request_cmd52 mmcio_read_ioreg failed!` and
   `request_cmd52 mmcio_write_ioreg failed!` without end. `wlan0`, the `bcmdhd` module and
   `wpa_supplicant` all stay present, so a health check based on them sees nothing wrong.
2. [C] Any ioctl to the dead chip then blocks for good in state D. In the captured log the first
   `wl` waits in `down()` from `dhd_os_sdlock`, called by `dhd_bus_txctl`; `wpa_supplicant`, two
   more `wl` and two `ifconfig` wait on `rtnl_lock` behind it.
3. [C] The next suspend then fails and the camera restarts:
   `Freezing of tasks failed after 5.01 seconds (6 tasks refusing to freeze, wq_busy=0)`,
   `PM: suspend_freeze_processes failed`, `kernel BUG at kernel/power/suspend.c:214!`, an Oops in
   process `im.elf` (pid 152) with `enter_state` called from `state_store`,
   `Entering exception monitor.`, then `WARMBOOT`.
4. [C] `im.elf` suspends Linux itself: one function (`0x93D8` in the 8.2.5.7 file) opens
   `/sys/power/state`, writes `warm` or `mem` (or nothing, behind a flag test), and closes it, through the PLT stubs of `open`
   (GOT `0x14C20`) and `close` (GOT `0x14CAC`). Its only caller handles upm message `0x0092014F`,
   the same chain E0799 found on the ILCE-7M3. In the 8.2.5.7 `/usr`, `/` and `/system` trees no
   other file contains the string `power/state`.
5. [I] So a mod can learn that the camera is about to suspend, while the chip still answers, by
   redirecting those two GOT words in RAM: shut its AP down when `im.elf` opens
   `/sys/power/state`, and cold-start it after the `write` returns (the resume). After a wake it
   must not send any command to a chip that may be dead, and must not unload `bcmdhd` then either:
   `dhd_detach` → `dhd_bus_detach` → `dhd_bus_stop` calls `dhd_os_sdlock` too.
6. [O] A WiFiSync test build with that logic (`b211c054…`, below) synced about 400 photos on the
   same camera; the camera went into power-save and after the wake the sync resumed by itself. The
   `/log` lines of that run were not captured.
7. [C] The 8.2.6.0 `im.elf` of an owner's dump (21,820 bytes) has the same suspend writer at the same
   addresses: every checked range is byte-identical to the 8.2.5.7 file.

## Inputs

| Input | Bytes | SHA-256 |
| --- | ---: | --- |
| `nflasha15_unpacked/bin/im.elf`, public ILCE-6400 2.00 updater (8.2.5.7) | 21,868 | `866729eb0bc1e6f5aba04d8bf8e45491985afe89a078ccb106a1ce2476865225` |
| `nflasha15_unpacked/kmod/bcmdhd.ko`, same updater (not stripped) | | `6ba8c852e9eccaa6c82f91ebc9f7a6ee43a4df09c23bd83a4d1854e2e1531cfe` |
| `/usr/bin/im.elf` from an owner's ILCE-6400 dump, build 8.2.6.0 | 21,820 | not published (private dump) |
| Kernel log after the crash: `/proc/klog` read over USB after the restart (128 KiB ring) | | local, not published |
| Filtered `dmesg` after the first wake (build `ac57a84f…`) | | local, not published |

Contributor test builds (Mod Loader v2 SMOD v2 `.mod`, target `ilce_6400_8257`; not in this
repository):

| Build | SHA-256 | Behaviour after a suspend |
| --- | --- | --- |
| `ac57a84f` | `ac57a84f0515de2227735d9aa9aec3b2c2fc059864190652082885ddda8ec351` | no probe of the chip: AP silently gone, no crash in the one sleep observed |
| `b2d107e0` | `b2d107e0b1681b5b0064259fecf4ffcce075b6d0fe45f8cc834518fa5cf9b6e4` | probes the chip with `wl -i wlan0 bands` every 15 s and restarts the AP with `ifconfig`: crash at the next suspend (items 2 and 3) |
| `b211c054` | `b211c05457ec4b4796025b64a96572822d2329aa1c664c70c15a0e03fa55f714` | pre-suspend teardown through the `im.elf` hook, cold start after the wake, no command to a possibly dead chip: sync resumed after a real sleep (item 6) |

## Observations on the camera

### First wake: the access point is gone, nothing looks wrong (build `ac57a84f`) [C]

- The camera slept and woke; the phone saw no beacon from the camera afterwards.
- WiFiSync's own log has no `ap_lost` and no wake line: its 5 s check saw `wlan0`, `bcmdhd` and
  `wpa_supplicant` in place.
- The filtered `dmesg` holds 75 `request_cmd52 … failed` lines, the first at 212.87 s.

### Next suspend: the crash (build `b2d107e0`) [C]

The `/proc/klog` ring read after the restart is full: 1,339 `request_cmd52 … failed` lines between
84.18 s and 85.79 s overwrote everything older. The generic kernel lines that remain, in order:

```text
[   85.766225] Freezing of tasks failed after 5.01 seconds (6 tasks refusing to freeze, wq_busy=0):
[   85.766721] wpa_supplicant  D 603c4950     0  2412      1 0x00080001
[   85.768082] [<603c6998>] (_mutex_lock+0x0/0x14) from [<602fd6ac>] (rtnl_lock+0x14/0x1c)
[   85.768323] [<602fd698>] (rtnl_lock+0x0/0x1c) from [<5f5950a0>] (nl80211_pre_doit+0x28/0x490 [cfg80211])
[   85.770996] wl              D 603c4950     0  2680      1 0x00080001
[   85.771808] [<603c5d94>] (__down+0x0/0xa8) from [<601543f0>] (down+0x34/0x44)
[   85.772166] [<601543bc>] (down+0x0/0x44) from [<5f5bdfa0>] (dhd_os_sdlock+0x2c/0x48 [bcmdhd])
[   85.772555] [<5f5bdf74>] (dhd_os_sdlock+0x0/0x48 [bcmdhd]) from [<5f5d78b8>] (dhd_bus_txctl+0x110/0x3f4 [bcmdhd])
[   85.774656] [<5f5c0540>] (dhd_ioctl_entry+0x0/0x31c [bcmdhd]) from [<602f4154>] (dev_ifsioc+0x2a0/0x2c4)
[   85.776641] wl              D 603c4950     0  2683      1 0x00080001
[   85.778095] [<602fd698>] (rtnl_lock+0x0/0x1c) from [<602f47d0>] (dev_ioctl+0x658/0x708)
[   85.779585] ifconfig        D 603c4950     0  2692      1 0x00080001
[   85.781042] [<602fd698>] (rtnl_lock+0x0/0x1c) from [<6034aeb0>] (devinet_ioctl+0x1a4/0x744)
[   85.782769] ifconfig        D 603c4950     0  2703      1 0x00080001
[   85.785907] wl              D 603c4950     0  2706   2705 0x00080001
[   85.788872] PM: suspend_freeze_processes failed
[   85.788952] kernel BUG at kernel/power/suspend.c:214!
[   85.789511] Internal error: Oops: 817 [#1] PREEMPT SMP
[   85.790896] PC is at __bug+0x24/0x30
[   85.791780] Process im.elf (pid: 152, stack limit = 0x68614128)
[   85.793549] [<60166fe4>] (enter_state+0x0/0x198) from [<601664b8>] (state_store+0x88/0x98)
Entering exception monitor.
[    0.765120] WARMBOOT
```

`dhd_bus_txctl+0x110` is the return address of the `BL dhd_os_sdlock` at `dhd_bus_txctl+0x10C`
in the updater's `bcmdhd.ko` (its `.rel.text` names that call). The ioctl in the `wl` stack is
`0x89F0` (`SIOCDEVPRIVATE`, the `wl` tool's private ioctl).

### With the pre-suspend teardown (build `b211c054`) [O]

Installed from the phone, RAM only. About 400 photos synced, the camera stayed on with the Wi-Fi
synchronised, then went into its power-save sleep; after the wake the sync resumed without any
user action, and the camera did not restart. Reported by the owner from a live check; the `/log`
lines (`presuspends`, `wakes`, `last_presuspend_rc`) were not captured.

## The suspend writer in `im.elf` [C]

8.2.5.7 file, `.text` at `0x9140`, image base `0x8000` (file offset = VA − `0x8000`):

| Item | VA | Detail |
| --- | --- | --- |
| suspend writer | `0x93D8`..`0x9433` | `0x5C` bytes with its literal pool; `0x93E2` `LDR r0,[pc,#0x44]` loads `0xBF5E`; `0x93E4` `BLX open@plt` with flags `0x1001` (`O_WRONLY` and `0x1000`); argument 1: `write@plt` of 4 bytes from `0xBF6F` (`warm`); otherwise, when the flag test at `0xA9E8` (bit 2 of a word) gives 0, 3 bytes from `0xBF74` (`mem`), else no write; `BLX close@plt`; returns 0, or −1 when `open` fails |
| path string | `0xBF5E` | `/sys/power/state`, the only occurrence of `power/state` in the file |
| `open@plt` | `0x8E6C` | `add ip, pc, #0, #12; add ip, ip, #0xB000; ldr pc, [ip, #0xDAC]!` → GOT `0x14C20` |
| `close@plt` | `0x9024` | → GOT `0x14CAC` |
| `write@plt` | `0x8F90` | → GOT `0x14C7C` |
| `.rel.plt` | | `R_ARM_JUMP_SLOT` (type 22) for `open` at `0x14C20`, `write` at `0x14C7C`, `close` at `0x14CAC` |
| caller | `0x9C60` | `BL 0x93D8` in the case at `0x9C48`: `LDR r2,[pc,#0x118]` loads `0x0092014F` (word at `0x9D64`), `CMP r3, r2`; argument 1 when the word at `*0x9D2C` (`0x14ED8`) equals `0x27`, else 0 |

The same chain on the ILCE-7M3 4.04 is in E0799 section 3 (function `0x9548`, caller `0x9E94`).

`bcmdhd.ko` (8.2.5.7), from `.symtab` and `.rel.text`: `dhd_bus_txctl+0x10C` and
`dhd_bus_stop+0x3C` both call `dhd_os_sdlock`; `dhd_bus_detach+0x3C` calls `dhd_bus_stop`;
`dhd_detach+0x50` calls `dhd_bus_detach`. Whether `dhd_bus_stop` reaches its lock call on every
path (it depends on its arguments and on the bus state) was not decoded here.

### 8.2.6.0 [C]

Byte comparison of the 8.2.6.0 `im.elf` (owner's dump) with the 8.2.5.7 file at the same VAs:
the `0x5C`-byte writer at `0x93D8`, the path at `0xBF5E`, the three PLT stubs at `0x8E6C`,
`0x9024`, `0x8F90`, the caller case `0x9C48`..`0x9C67`, and the literals at `0x9D64` and `0x9D2C`
are identical, and `.rel.plt` gives the same GOT words. The contributor's hook-profile checker
(`tools/wifisync_hook_profile.py check`, proposed with the WiFiSync code) reports
`MATCH ilce6400-fw200-8257` on that file. The ILCE-6400A 1.01 `im.elf` (23,240 bytes) has the
same function at other addresses and does not match.

## How the fix uses it

Proposed in the separate WiFiSync pull request, summarised here so this record can be read alone:

- At ON, the mod checks the writer, the path and both PLT stubs against pinned hashes, then
  stores its own functions into the GOT words `0x14C20` and `0x14CAC` of the running `im.elf`
  (RAM only; restored at OFF). Any mismatch: the hook is not installed and this is reported.
- When `im.elf` opens `/sys/power/state`, the mod stops its worker, kills `wpa_supplicant` and
  `dhcpd`, and runs `ap.sh suspend` (a 4 s cap; the kernel's freezer allows 5 s), before passing
  the call on. After the `write` returns, the next pass of the worker cold-starts the AP.
- A chip that may be dead (a new `mmcio … failed` kernel line, or a wake with the driver still
  loaded) gets no command and no unload: the mod kills only its own daemons and reports that the
  camera needs a restart for Wi-Fi.

## Reproduce

```sh
python -m tools.research.bl_disasm dis 0x93d8 0x5c --file im.elf --base 0x8000          # the writer
python -m tools.research.bl_disasm dis 0x8e6c 12 --file im.elf --base 0x8000 --arm       # open@plt
python -m tools.research.bl_disasm dis 0x9024 12 --file im.elf --base 0x8000 --arm       # close@plt
python -m tools.research.bl_disasm dis 0x9c48 0x20 --file im.elf --base 0x8000           # caller case
```

`im.elf` is `nflasha15_unpacked/bin/im.elf` of `Update_ILCE6400V200.exe` (E0665). The camera
part cannot be replayed without a camera; the emulator never suspends.

## Alternative explanations

- The chip may lose power for another reason during the sleep (the `ac57a84f` run had nothing of
  ours probing it). Either way the observable state after the wake is the same: modules loaded,
  chip silent.
- The crash needs a task stuck in the kernel on the dead chip; in this log all six are ours or
  were started by our script. How Sony's own Wi-Fi handles a suspend with the chip on was not
  studied.

## Not established

- The `/log` lines of the `b211c054` run, and the time the teardown adds to a suspend.
- A second sleep with a dead chip and no task of ours stuck (the `ac57a84f` state): one sleep was
  observed, not two.
- What upm does if `im.elf` answers the suspend request several seconds late.
- Bodies other than ILCE-6400 8.2.5.7 and 8.2.6.0 on a camera.
