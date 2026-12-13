# E6700009 - a6700 eMMC boot areas `nflashaB0`/`nflashaB1`: why they were never captured, how the running kernel exposes them, and their first read-only capture (`a6700_jiritsu_dump --boot`, macOS, 2026-12-13): two-pass agreement, `nflashaB1` all zero

**Date:** 2026-12-13 · **Round:** E6700009 (stream CAPTURE, id reserved by the coordinator) · **Type:** static analysis of a6700 firmware and earlier receipts, tool extension and offline tests, and one physical read-only run over USB from macOS (section 7). Claim: **C6700009**.

**Status:** sections 1 to 6 are offline analysis written before the run; section 7 is the physical run of 2026-12-13 03:09 UTC (first run of this tool from a macOS host).

Labels: [O] observed in a6700 bytes or receipts, [O static] read from a6700 binaries by disassembly, [O-neg] searched and absent, [I] inferred, [A] chosen, [U] unknown.

## 0 Authorization

Owner go-ahead relayed by the coordinator, 2026-12-13 (verbatim intent): "build the tool, or shell access via the helper method, so I can get the dump; if it is read-only you have my go." Scope: read-only capture of `nflashaB0`/`nflashaB1` and a read-only exec facility over the same helper. Excluded: any write, mode switch, firmware install, raw storage write, bulk `/dev/mem`, `nflasha23` (E0222), any change of boot-area write-protect or `force_ro` state.

Disclosed before the run: the helper route writes two files (`/tmp/jiritsu/run.sh`, `/tmp/jiritsu/libJit.so`) to the `nflasha6` (Jiritsu) vfat partition for the session and removes them at stop (E9201 section 3). It is the "helper method" named in the go-ahead, but it is not a pure read (section 4.3). The run was started by the coordinator on the owner's behalf with the runbook command after the owner's power cycle.

## 1 Why the boot areas were never captured [O]

- The live device exposes them: E9324's `info.txt` (`artifacts/dumps/a6700-live-2026-11-29-full2/info.txt`, SHA-256 `4ff27abc...71ac`) lists `252 126 4096 nflashaB0` and `252 127 4096 nflashaB1` in `/proc/partitions`, `nflashaB0 8192` and `nflashaB1 8192` from `/sys/class/block/*/size`, and `brw------- 1 root 0 252, 126 /dev/nflashaB0` and `252, 127 /dev/nflashaB1`.
- The tool did not read them because its allowlist is `partinf.conf`: `PARTITIONS` (tool `ea37df1d...`, E9566) holds only `nflasha1..30` names with `partinf.conf` sizes, `chunk_job` refuses any other name, and `parse_info` reads sizes only from `pnflashaN` lines. `partinf.conf` (`artifacts/firmware/a6700-complete/partinf.conf`) has 30 `nflashaN` entries and no boot-area entry. E9324 section 4.3 already records that `nflashaB0`, `nflashaB1` and `cnflasha*` "are not in `partinf.conf` and were not read".
- So the gap was a tool limitation (allowlist built from `partinf.conf`), not a missing device node or a lock. No a6700 boot-area image exists in `artifacts/` (E6700007, [O-neg] search of 2026-12-13).

## 2 How the running kernel exposes the boot areas

| Fact | Source | Label |
|---|---|---|
| The a6700 kernel is built without `mmc_block`: `# CONFIG_MMC_BLOCK is not set` (line 2481; `CONFIG_MMC=m` line 2473). So there is no `mmcblk0boot0/1`, no `force_ro` and no `boot_wp` sysfs attribute. | `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/.config` (Sony GPL 2.00 kernel, 4.9.337; running kernel `4.9.337-scel+`, E9566 `version`) | [O]; [I] that this `.config` is the running build (same version string; `emmc.ko` vermagic `4.9.337-scel+ SMP preempt mod_unload aarch64`) |
| The eMMC is driven by Sony's proprietary `emmc.ko` (`license=Proprietary`, `author=Sony Corporation`), loaded live (`/proc/modules`: `emmc 233472 12`, E9566 state-3). It registers its own gendisks (`register_blkdev`, `alloc_disk`, `device_add_disk`) under major 252 and has `init_boot_part`, `init_fs_part`, `init_cfs_part`, `emmc_seq_get_boot_capacity`, `emmc_seq_switch_partition`. | `nflasha7` `/kmod/emmc.ko` SHA-256 `14d17ea8065e3bc751a699dc644f00d247225640175d2957fb2a44bea39e5e4d` (equal to the `nflasha3` initrd copy) in `artifacts/firmware/a6700-2.00-decrypted/fwtool-unpack/firmware.tar_unpacked/0700_part_image/dev/` | [O static] |
| `emmc.ko` imports no `set_disk_ro`/`set_device_ro`; the driver does not mark the boot gendisks read-only. | `.symtab` undefined symbols | [O static]; [I] sysfs `ro` reads 0 (as on the A6400, E0414; to be read by `boot_precheck.txt`) |
| Device nodes come from `devtmpfs` (`/dev devtmpfs` in `/proc/mounts`), owner root, mode 0600; the helper worker runs as uid 0 with full capabilities (`Uid: 0 0 0 0`, `CapEff: 0000003fffffffff`, E9566 state-3 `pid_1013.txt`, the `busybox` worker). | E9324 `info.txt`; E9566 receipts | [O] |
| Sony's own updater opens `/dev/nflashaB0` as a plain block device: `pformat.elf /dev/nflashaB0`, `ud_get_addr_from_infosec.elf /dev/nflashaB0 mis_s`, `ud_get_data_from_mis.elf /dev/nflashaB0 ...` (reads) and `dd ... of=/dev/nflashaB0` (write) with no write-protect step. | `updater.img` `/bin/loader_writer.sh`, SHA-256 `ff5f25c1e32e52fe3053ab987cf8bb38bfb96597194f9d85be67d90e48f1d342` | [O] |

Conclusion [I]: on the running a6700 the boot areas are ordinary root-only block devices `/dev/nflashaB0` (252:126) and `/dev/nflashaB1` (252:127), 4 MiB each. A read-only open needs root and nothing else. There is no `force_ro` to change, and the updater's unguarded `dd of=/dev/nflashaB0` shows that the device is also writable by root: the capture tool must never emit a write, which its job templates and validator enforce (section 5).

## 3 What a boot-area read does inside the driver [O static]

Disassembly (capstone, `.rela.text` resolved) of `emmc.ko` `14d17ea8...`:

- `emmc_seq_switch_partition` (`.text 0x15398`) returns at once when the requested partition equals the cached one (`[dev+0x2d0]`); otherwise it calls `0xf618`.
- `0xf618` (`switch_partition`): maps the current and the target partition id to an access value through `0xd110` (`to_partition_access`; jump table at `.rodata+0xb98`: id 0, 8, 9 -> 0 (user area), id 1 -> 1 (boot 1), id 2 -> 2 (boot 2), id 3..7 -> `BUG` "Unsupported partition access"). If the current access is non-zero it sends CMD6 **Clear Bits** of that value on EXT_CSD index `0xB3` (179, `PARTITION_CONFIG`); then CMD6 **Set Bits** of the target value on the same index (`0xeaa8` passes access mode 1). A failed clear is followed by `0xe8c0` and the set anyway; the set (CMD6 plus the status wait `0xcfd8`) is retried once after `0xe8c0`, and a second failure prints, calls `emmc_dump` and **`panic`** (`0xf6e8`).
- `0xe9e8` builds the CMD6 argument as `(access << 24) | (index << 16) | (value << 8)` with command index 6.

[I] A read of `nflashaB0` therefore toggles only `PARTITION_ACCESS` (EXT_CSD[179] bits 2:0, which JEDEC defines as volatile) with masks 1 or 2; the persistent `BOOT_PARTITION_ENABLE`/`BOOT_ACK` bits are never in the mask. This is a controller register change made by the kernel on every boot-area access, not a write of flash data, and it is reset at power-on. [U] how often the running firmware itself switches to a boot area after boot; the A6400 boot-area reads of E0414 (a different kernel and driver) were harmless. The `panic` path is a real risk if the eMMC rejects CMD6 twice; it would warm-reboot the camera (abort criterion in the runbook).

## 4 Read-only feasibility

1. Reading needs no `force_ro`, sysfs or ioctl change (sections 2, 3). [I]
2. The read is `busybox dd if=/dev/nflashaB0 of=/tmp_wbshd/<nonce>/chunk bs=4096 skip=K count=M` (busybox opens `if=` `O_RDONLY`), the E9324 chunk path unchanged. [O] tool
3. Camera writes that remain: the helper's two files on `nflasha6` (created and removed per session) and tmpfs control/chunk files. No other write. This is the same footprint the owner approved for E9201/E9324/E9566. [O] tool, E9201
4. Host side on macOS: the libusb detach of the mass-storage driver re-enumerates `054C:0E76`; the tool refuses it unless `--macos-detach-msc`, root and no mounted camera volume. [O] tool

## 5 Tool change (`tools/research/a6700_jiritsu_dump.py`)

Tool SHA-256 after this change (and at the run, `report.json` provenance) `90bd0ec24154206b6aa3feadc3cde757ecfdad20eb35615752650c849be3ea1f` (uncommitted, on `da75ddcbf`; before: `ea37df1d...`, E9566). Tests `tests/test_a6700_jiritsu_dump.py` SHA-256 `790df0c45744f30ecfc309124caba7b64237ea0099ec90ad6f69637344e81f03`, 48 tests, offline, constructed fixtures only.

- `--boot`: selects `nflashaB0`, `nflashaB1` (`BOOT_PARTITIONS`, 4 MiB each; `all` never includes them). Before the first read, `check_boot_exposure` fails closed unless `/proc/partitions` (bytes and 252:126/127), the sysfs size and the `/dev` node type and numbers all match; `BOOT_PRECHECK_JOB` records `ls -l` of the nodes, the sysfs attribute list and `dev/size/ro/removable` (read-only). Each area is read `--boot-passes` times (default 2) into `<name>.bin` and `<name>.pass2.bin`; `report.boot.<name>.agree`; disagreement exits 1. Camera SHA-1 per chunk and zero-chunk skipping as in E9324; host SHA-256; `SHA256SUMS.txt`, `coverage.json`, `report.json`, non-overwriting output directory.
- `--exec CMD` (repeatable, at most 32): runs after the reads in the same session. `validate_exec_command` accepts only `busybox cat|ls|sha1sum|md5sum|dmesg|uname|id` with fixed options, no shell metacharacter, `cat` of an allowlist of standard `/proc` files (`version`, `partitions`, `mounts`, `modules`, `interrupts`, ...; per-pid `status`/`stat`/`maps`/`cmdline`; `/proc/sys/*`; `/proc/udm/gpio` and `/proc/udm/input` only, because driver proc files can issue hardware commands on read and `/proc/<pid>/{root,cwd,fd}` reach arbitrary nodes) and of `/sys` except debugfs, `/sys/firmware`, `/sys/power` and bus `resource*`/`config`/`rom`/`eeprom`/`nvmem` nodes, `sha1sum`/`md5sum` also of `/dev/nflashaB0|B1`, and one fixed `busybox dd if=/dev/nflashaB[01] bs=4096 skip=N count=M 2>/dev/null | busybox sha1sum|md5sum` form bounded to the area and 512 KiB. Everything else is refused before any USB access.
- Uptime is read at the start (`info.txt`) and at the end; a non-monotonic value exits 1.
- `--dry-run`: prints every Jiritsu exchange and every shell job (run.sh body, info, pre-check, 32 chunk jobs, exec, uptime, stop) and exits without importing USB.
- macOS: libusb from `PRISM_LIBUSB`, `libusb-package`, or the system search (Homebrew); `--macos-detach-msc` as in section 4.4; `git -c safe.directory` so provenance works under `sudo`.

## 6 macOS transport [O passive before the run, 2026-12-13]

- Camera enumerated as `054C:0E76` "ILCE-6700" (bcdDevice 0x0200, high speed). Interface 0 is class 8/6/0x50 (mass storage, bulk-only) with `UsbExclusiveOwner = IOUSBMassStorageInterfaceNub`; `disk14` (SD, exFAT, mounted read-write at `/Volumes/Untitled`) and `disk15` (`PMHOME`, FAT32, read-only) hang below it. A browser process held a user client on the device.
- The Senser entry authenticates over the bulk endpoints of that interface (`SonySenserAuthDevice._sendAuthPacket` in Sony-PMCA-RE `a82f5ba`), so libusb must own interface 0. On macOS that requires detaching the kernel driver (libusb 1.0.30 "capture"), which needs root. No passwordless `sudo` in the agent session, so the run was started from the owner's shell (section 7).
- The repository's mod manager (`src/a6400/mod_manager/usb_driver.py`, `tools_bundle.py`) uses the same libusb path and only documents WinUSB binding on Windows; no macOS kernel-driver handling exists in the repository [O-neg]. `prism-manager`/`prism-loader` are not cloned in this workspace.
- Before 0E76 the camera showed `054C:096F` (full speed, "USB Bus-powered Device"), the Sony bus-power HID identity (E0597; E9201 section 5 saw it between StopSenser and 0E76). The tool does not use it.

## 7 Physical run, 2026-12-13 [O unless marked]

- **Preparation (reported by the coordinator):** battery power cycle by the owner; Brave closed; `diskutil unmountDisk` of `disk14` and `disk15`; camera in the mode that enumerates as `054C:0E76`. Host: macOS 27.2.1 arm64, `prism-research/venv` Python 3.15.2, pyusb 1.3.1, Homebrew libusb 1.0.30, Sony-PMCA-RE `a82f5ba`, run with `sudo`.
- **Command** (`report.json` `provenance.argv`; runbook `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/capture_boot0_runbook.md`):

```sh
sudo venv/bin/python -m tools.research.a6700_jiritsu_dump --boot \
  --output-dir artifacts/dumps/a6700-live-2026-12-13-boot \
  --loader artifacts/analysis/a6700-helper/libJit.so --pmca-source Sony-PMCA-RE \
  --macos-detach-msc --confirm-helper-upload \
  --exec "busybox sha1sum /dev/nflashaB0 /dev/nflashaB1" --exec "busybox cat /proc/version" \
  --exec "busybox ls -l /sys/class/block/nflashaB0 /sys/class/block/nflashaB1" --exec "busybox dmesg" \
  2>&1 | tee artifacts/dumps/a6700-live-2026-12-13-boot.console.txt
```

- **Identities:** tool SHA-256 `90bd0ec24154206b6aa3feadc3cde757ecfdad20eb35615752650c849be3ea1f` (`tool_dirty` true, HEAD `da75ddcbfa1ea65a9300407a8084a9049404451f`; the file on disk still has this hash); loader `0891d189fc58143ac6210d0d0813a5802f23d35e41e4b2726ce7c176ce24976b` (= E9324, E9566). Exit 0 (coordinator report); console line `captured 2/2 partitions; excluded=['nflasha23']; skipped=[]; missing=[]`.
- **Timeline (`report.json`, UTC):** started 03:09:06; libusb `/opt/homebrew/lib/libusb-1.0.dylib` (source `system`) 03:09:22; `0E76` kernel driver active, **detached** 03:09:23.217; entry authentication OK 03:09:23.373; `0336` kernel driver check `active: false` 03:09:28.399 (no macOS driver on the service identity); service authentication OK 03:09:28.438; loader uploaded and worker ready 03:09:28.5; exec 03:09:38.5 to 03:09:39.9; stop file written 03:09:40.018; finished 03:09:47. 306 Jiritsu exchanges, `failure` null, `stop_error` null.
- **Live exposure:** `info.txt` (SHA-256 `f06660ea...83f6`) repeats E9324: `252 126 4096 nflashaB0`, `252 127 4096 nflashaB1`, sysfs `nflashaB0 8192`/`nflashaB1 8192`, `brw------- root 252, 126/127`. MemFree 26,304 kB. `check_boot_exposure` passed for both.
- **Pre-check (`boot_precheck.txt`, SHA-256 `bfe1e5d7...fd09`):** both areas `dev 252:126/127`, `size 8192`, **`ro 0`**, `removable 0`. Sysfs attributes: `alignment_offset badblocks bdi capability dev discard_alignment ext_range holders inflight power queue range removable ro size slaves stat subsystem uevent`; **no `force_ro`** (`force_ro_present` false), consistent with section 2. `/sys/class/block/nflashaB0` links to `../../devices/virtual/block/nflashaB0` (`exec/02.txt`).
- **Result:**

| Area | Bytes | SHA-256 (pass 1 = pass 2) | Camera SHA-1 of the whole device (`exec/00.txt`) = host SHA-1 | Chunks zero / fetched (per pass) | Shape |
|---|---:|---|---|---|---|
| `nflashaB0` | 4,194,304 | `bc3f8b82071930a161750d5c85f88ba9da45f8ecedbff373d5657f093cfd735d` | `a89864e7a711678e07652b7d08b4f26c113f3e50` | 7 / 1 | `EXBL` magic at offset 0; 321,658 non-zero bytes, last non-zero byte at 0x631ED; zero to the end |
| `nflashaB1` | 4,194,304 | `bb9f8df61474d25e71fa00722318cd387396ca1736605e1248821cc0de3d3af8` | `2bccbd2f38f15c13eb7d5a89fd9d85f595e23bc3` | 8 / 0 | all zero (camera SHA-1 of every chunk = zero-chunk SHA-1) |

  Three independent agreements per area: pass 1 = pass 2 (host SHA-256), camera chunk SHA-1 = host chunk SHA-1 for every fetched chunk, and one camera-side `sha1sum` over the whole device = host SHA-1 of the assembled file. `SHA256SUMS.txt` 4 lines; `coverage.json` `complete: true`, no `disagreed`.
- **Cross-body [O]:** the a6700 `nflashaB1` hash equals the A6400 `nflashaB1` of E0414 (`bb9f8df6...`), which is the SHA-256 of 4 MiB of zeros. The a6700 `nflashaB0` (`bc3f8b82...`) differs from the A6400 `nflashaB0` (`3db81064...`, E0414); both start with `EXBL`.
- **Camera state:** `/proc/uptime` 1336.29 s (start, `info.txt`) to 1347.62 s (end): monotonic, no reboot. `/proc/version`: `Linux version 4.9.337-scel+ ... #1 SMP PREEMPT Sat May 24 03:39:03 JST 2025` (as E9566). `dmesg` (`exec/03.txt`, 18,528 bytes): last line at 1313.18 s (`FAT-fs (cnflasha6): Volume was not properly unmounted`, the libJiritsu mount of `nflasha6` at service entry, as in E9566); **no kernel message during the boot-area reads** (1336 to 1347 s), no `emmc` error and no `switch_partition` failure; the only `emmc` lines are the resume lines at 0.28 to 0.30 s.
- **Pre-upload check (H27):** the first two exchanges, GET_FILE of `/tmp/jiritsu/run.sh` and `/tmp/jiritsu/libJit.so`, returned `0x10000006` (absent) at 03:09:28.46, so the helper files of the 2026-12-06 state-3 run (E9566) were gone [O]; this closes that run's unverified cleanup.
- **Cleanup:** `cleanup = {"attempted": true, "error": "GenericUsbException()", "verified": false}`. The stop file write succeeded (last exchanges: SET_FILE_PATH 74 bytes + SET_FILE2 5 bytes, status 0); the following existence check raised the USB exception, as in E9324 and all E9566 runs (H27, F03). Helper removal is [U] until the next run's pre-check after a power cycle.
- **USB after the run:** the coordinator saw no camera on USB shortly after the run [O, coordinator]. A passive `ioreg` at 03:10:58 UTC (71 s after `finished`) showed `054C:0E76` "ILCE-6700" again with a new `sessionID` (9181515331090; before the run 9151697571103), `IOUSBMassStorageInterfaceNub` reattached, and macOS had mounted `disk14s1` (`/Volumes/Untitled`) and `disk15s1` (`PMHOME`) again [O]. [I] The gap was the camera leaving service mode and re-enumerating, as E9201 section 5 describes (`0336` -> `096F` -> `0E76`).
- **Receipts (SHA-256):** `report.json` `adfabd31d3d20e130820cacdb50c0b69e79b7143212d8700fa4df6402ddf2b9d`, `coverage.json` `22e35899...4e11`, `SHA256SUMS.txt` `173aee49...57ce`, `exec/00.txt` `6dd7506b...c1a5`, `exec/01.txt` `88e131d1...8729`, `exec/02.txt` `2a06dda7...4b09`, `exec/03.txt` `620e4319...ab94`, console `0e1709ed...d693`. The directory also holds a Finder `.DS_Store` written after the run (not a tool output). Files owned by `simon` after `chown`.

## 8 Assumptions, unknowns, failures

- [A] Sizes and device numbers held (checked live, section 7).
- [O] The macOS detach kept the libusb handle usable (entry authentication 156 ms after the detach); `0336` had no macOS kernel driver. Tested once, one host.
- [U] Whether the boot-area reads disturbed concurrent user-area I/O: no kernel message and a monotonic uptime are the only observations; no error was logged.
- [U] Helper removal from `nflasha6` (cleanup unverified, H27).
- [U] `nflashaB1` all zero: zeroed versus zero-backed cannot be told from the read (as E0414 for the A6400).
- Single run; the two passes are in the same boot.
- The captured `nflashaB0` holds the device's first-stage loader; it stays under the git-ignored `artifacts/dumps/` and is not published. This record carries hashes, sizes and shape only.

## 9 Next boundary

1. Offline: `tools/native/a6700-emmc boot0` on `nflashaB0.bin` (E6700007 note `emmc_boot0_a6700.md`), and compare with the CP `nor_ldr.img` / spicom contract.
2. H27/F03: confirm helper removal with the pre-upload check of the next authorised run after a power cycle.
