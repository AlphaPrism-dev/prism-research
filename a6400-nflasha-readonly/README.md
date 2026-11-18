# a6400 nflasha read-only check and dumps (2026-11-12)

Strictly read-only verification of the ILCE-6400 internal-flash (`nflasha*`) block
devices in normal Linux boot, over the native USB debugger in Mass Storage mode
(no mode switch, no camera-side write, no SD write, no internal-flash write).

* Camera debugger identity: `A6400_USB_DEBUG_V1`, protocol 2, daemon pid 749,
  transport `usb_extcmd`; camera USB device `VID_054C&PID_0CA8` (Mass Storage).
* Host Python: `C:\Python314\python.exe` (the workspace venv lacks Crypto). PMCA's
  Windows-MTP driver regenerates its comtypes cache, so the client is run with
  `comtypes.client.gen_dir` redirected to `artifacts/host-cache/comtypes-gen`
  (workspace sandbox cannot write into site-packages).
* Camera uptime across the whole session 1,557.57 s → 1,846.30 s (monotone; no
  reboot). PID 149 (`im.elf`) fd 29 → `/dev/nflasha4` unchanged. `/tmp_bt` empty.

## 1. Device nodes and partitions (`ls -la /dev/nflasha*`, `cat /proc/partitions`)

Requested devices, all present in `/proc/partitions`:

| device | major:minor | sectors | bytes | exposed |
| --- | --- | --- | --- | --- |
| `/dev/nflashaB0` | 252:126 | 8,192 | 4,194,304 | yes |
| `/dev/nflashaB1` | 252:127 | 8,192 | 4,194,304 | yes |
| `/dev/nflasha1` | 252:1 | 16,256 | 8,323,072 | yes |
| `/dev/nflasha3` | 252:3 | 98,304 | 50,331,648 | yes |

`/proc/partitions` (disk `nflasha` 252:0 = 1,908,736 KiB): partitions 1,2,3,4,5,6,7,
10,11,12,13,15,16,17,18,23 plus the two boot-area disks `nflashaB0`/`nflashaB1`
(252:126/127). `/sys/block/nflashaB0/size` and `nflashaB1/size` report 8,192
sectors; `ro` = 0 for both. SD: `mmca10` 250:10 = 7,782,400 KiB,
`mmca10p1` 250:11 = 7,778,304 KiB.

## 2. Mount and free-space check

* `mount | grep mmc` → **empty** (exit status 1). The camera does not mount any
  `mmc*` device; the full `/proc/mounts` has no mmc entry. The SD is exported to
  the host as USB Mass Storage and is not a camera-side mount.
* `df -h` → `sh: df: not found` (exit 127). This firmware has no `df`; `stat` and
  `which` are also absent, so the camera cannot report filesystem free space.
* Host side: the camera enumerates as `USB\VID_054C&PID_0CA8` but is bound to the
  PMCA libusb-win32 driver, so Windows exposes no drive letter/volume in this
  state (no removable disk in `Get-Disk`; the only unlettered FAT32 volume is a
  local 96 MB volume). SD free space is therefore **not measurable** in this
  binding. Local artifact storage: C: 698.68 GB free (not a constraint).
* Consequence: the literal `dd if=/dev/nflashaB0 of=<sd_mount>/...` is not
  applicable — there is no camera-side mmc mount, and the camera exec surface has
  a 5 s limit. The dumps were read through the debugger `read` operation
  (camera-side `open(O_RDONLY)` + `pread`) and streamed straight into this host
  directory, which is strictly read-only on the camera.

## 3. Dumps (read-only, 4,064-byte chunks, re-read verified)

| device | bytes | SHA-256 | nonzero bytes | seconds | re-read checks |
| --- | --- | --- | --- | --- | --- |
| `nflashaB0` | 4,194,304 | `3db81064bbb62f2af3937bc68adac7b37482a8f3a582734cb2036fd5a3f4d260` | 72,955 | 25.9 | 3/3 match |
| `nflashaB1` | 4,194,304 | `bb9f8df61474d25e71fa00722318cd387396ca1736605e1248821cc0de3d3af8` | **0** | 26.0 | 3/3 match |
| `nflasha1` | 8,323,072 | `b264e1e61bde1808dbe4b14df834933040af6a48f90e89bb08338ca07515451f` | 6,026,371 | 51.4 | 3/3 match |
| `nflasha3` | 50,331,648 | `cd4178d4518e13c64630d9de62fdbfbc05c0774f1ee8291f9fc56998910719a6` | 16,336,222 | 93.1 | 3/3 match |

Hashes are recorded in `manifest.json` while streaming and were independently
re-computed host-side with `Get-FileHash -Algorithm SHA256` (identical).
`nflashaB0/B1` are **not** hardware-locked: full-length reads succeed.

Shape (not a format decode; no proprietary content published here):

* `nflashaB0`: `EXBL` magic at offset 0 (rest of the 512-byte header zero), a
  second `EXBL` record at offset 52,704 (`0xcde0`). Non-zero non-`0xFF` content
  (70,256 B; 564 printable strings ≥ 8 chars, ARM Thumb code) in the first
  ~160,492 bytes; the remainder of the 4 MiB is zero-filled. Boot-loader style
  `INS_*` strings (e.g. `INS:awake_cmd0`) appear in the payload. The updater's
  preserved `pformat.elf` carries the same `EXBL` literal and an `awake_*` config
  key namespace, so the boot-area format is consistent with Sony tooling; **no
  preserved image is identity-matched**.
* `nflashaB1`: all 4,194,304 bytes are `0x00` (no `EXBL`, no `0xFF` erasure
  pattern); readable but carries no data. Not a read error (full chunks, stable
  re-reads).
* `nflasha1` matches the E0306 dump byte-for-byte (same SHA-256), so the earlier
  boot/updater vfat image is reproducible.
* `nflasha3` is the mounted `/system` vfat (FAT12 boot sector at offset 0).
  Because it is mounted rw while read, this dump is a byte dump, not an atomic
  filesystem snapshot.

## 4. Not touched

* `/dev/nflasha2` (`/setting`) and `/dev/nflasha4` (MPR, app fd 29) were not read
  or written by this check. No `Backup`/`backup` access.
* No camera-side write, no dd on the camera, no ioctl, no mode switch, no SD
  change, no internal-flash write. `/proc/mounts` before and after are identical.

## Files

| path | content |
| --- | --- |
| `manifest.json` | per-device hashes, chunk list, re-read verifications, probes |
| `dump-*.log`, `dump-console.txt` | streaming logs |
| `receipts/probe-*.json` | step 1/2 commands, output, statuses |
| `receipts/probe2-*.json` | sysfs sizes, single-sector read test |
| `receipts/postcheck-*.json` | final responsiveness/mount/no-reboot check |
| `nflashaB0-shape.json` | B0 byte-class run map and magic offsets |
| `nflashaB0-4194304.bin` etc. | the raw read-only images |

## Reproduce

```powershell
python artifacts\analysis\e-nflasha-readonly\probe.py
python artifacts\analysis\e-nflasha-readonly\probe2.py
python artifacts\analysis\e-nflasha-readonly\dump.py
python artifacts\analysis\e-nflasha-readonly\postcheck.py
```

`artifacts/` is git-ignored, so the large `.bin` dumps are not tracked.
