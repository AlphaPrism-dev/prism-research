# a6400 read-only full acquisition (E0477)

Strictly read-only pass over the connected Sony ILCE-6400 (CXD90045), 2026-11-13.
No camera-side write of any kind: no `dd of=`, no `flash_erase`, no `nandwrite`,
no remount, no ioctl, no SD change, no mode switch. All device reads used
`open(O_RDONLY)` + `pread` through the native USB debugger (`OP_READ`); the only
`OP_EXEC` commands were non-mutating (`cat`, `ls`, `uname`) plus one note that
`find`/`sed`/`wc` are absent on this busybox.

## Partitions dumped from /dev/nflasha*

| partition | image bytes | sha256 | status |
| --- | ---: | --- | --- |
| nflasha1 | 8323072 | `b264e1e61bde1808dbe4b14df834933040af6a48f90e89bb08338ca07515451f` | complete |
| nflasha10 | 12582912 | `20fdcceafe522cb472234393f41fb9e0f03e8b5324b6c7d60357c3bc2806078c` | complete |
| nflasha11 | 524288000 | `8cf6e1f976cfedbdda6466106f7ba3984dc33f0084a2071c6beb0b6ccd500040` | complete |
| nflasha12 | 41943040 | `9c6e709ea6b256fc22b653a5bf755cb24588ad7fe5670d260bbf3e25d0eb2803` | complete |
| nflasha13 | 4194304 | `d06ba75e9e4676be31d677b751a522a38d798508fe8dd63e1f1d10bceb87db7c` | complete |
| nflasha15 | 314572800 | `70d2613fcd24b13cfc4d75e98f435171fdfc50a6bc64d408e2df42ffb8197064` | complete |
| nflasha16 | 146800640 | `a6b881004b30e6eada284149d14f2502f26bf03fac68d98307f772d0648abc56` | complete |
| nflasha17 | 104857600 | `e903cf019a659e973b88e2a241d5b88e7bbcd93f9a7de0e7e6b6d16383abd8f6` | complete |
| nflasha18 | 20971520 | `f6a0459bf9af14d4bc6b4133428163437b981102d1cd8d6a1c28e3667570b84b` | complete |
| nflasha2 | 20971520 | `e912cf28c8f4711b96bcf9ed73f16c37f766ca54f8bda1680c255face6e6812e` | complete |
| nflasha23 | 2097152 | `fc82a5d6e9779a55b311075a5dae5f056332f7c42e4fc61608cfc5279c6bdaf0` | complete |
| nflasha3 | 50331648 | `cd4178d4518e13c64630d9de62fdbfbc05c0774f1ee8291f9fc56998910719a6` | complete |
| nflasha4 | 12582912 | `8d3a91661cc29181858fcd32c18441facf109291807474ad9cce936090a7d974` | complete |
| nflasha5 | 62914560 | `a4724f7d7b7691d6a8cabc61ae18de247c2a24dea8dffdbf134c553a952fbbe5` | complete |
| nflasha6 | 16777216 | `d7d81719a09a19ad59b72be3f866b486ebd0bb15125b9e5aa50db29ca9b9b615` | complete |
| nflasha7 | 8388608 | `f65cb8467e55f057309defc25466185ab0d847e21f2217d27068ebd32e482bd5` | complete |
| nflashaB0 | 4194304 | `3db81064bbb62f2af3937bc68adac7b37482a8f3a582734cb2036fd5a3f4d260` | complete |
| nflashaB1 | 4194304 | `bb9f8df61474d25e71fa00722318cd387396ca1736605e1248821cc0de3d3af8` | complete |

Every partition listed in `/proc/partitions` was streamed to
`<partition>.bin`; three sample chunks per partition were re-read and matched
byte-for-byte (`verifications_ok` in `manifest-final.json`). The whole-disk
node `/dev/nflasha` (1,908,736 KiB, ~1.95 GB) is **not** included: the pass
captures the partitions; a whole-disk image would duplicate them plus the
unpartitioned gaps and at ~158 kB/s costs ~3.4 h.

## Filesystem archives and manifests

- `fs-setting.tar` - live `/setting` tree (settings, menus, Wi-Fi/USB config,
  `Backup.bak`, `Backup.bin`, `DmmConfig.bin`, `facerec*`, `psd.bin`,
  `ulogio.bin`, `gps/`, `mode/`, `appfw_infra/`, `updater/`, ...).
- `fs-backup.tar` - `/setting` backup/calibration/factory files
  (`Backup.bak`, `Backup.bin`, `DmmConfig.bin`, `facedmy.bin`, `facerec*`,
  `psd.bin`, `ulogio.bin`, `gps/`, `mode/`).
- `fs-etc-var.tar` - live `/etc`, `/tmp` and `/root` (there is no `/var` on
  this rootfs; no `/Backup` mount exists - the backup data lives in `/setting`).
- `full-tree-manifest.txt` - recursive `ls`-based permission/size manifest for
  `/setting /etc /tmp /root /system`.
- `system-inventory.txt` / `.json` - `/proc/partitions`, `/proc/mtd` (absent),
  `/proc/mounts`, `/proc/cmdline`, `/proc/cpuinfo`, `/proc/meminfo`, version,
  `/dev/nflasha*` nodes, per-partition sector sizes, backup probes.
- `SHA256SUMS.txt`, `manifest.json`, `manifest-final.json` - integrity records.

## Mounted/rw caveat

`/system` (nflasha3), `/setting` (nflasha2), `/etc` + `/tmp` (nflasha10),
`/lens` (nflasha18), `/cert` (nflasha12) and `/log` (nflasha11) are mounted
rw/vfat while being read, so those raw images are point-in-time snapshots, not
atomic; the three-point re-read verification is recorded per partition.

## Privacy

`artifacts/` is git-ignored (`.gitignore` line 12), so these dumps (including
potential Wi-Fi credentials, serials and user settings) are never committed.
