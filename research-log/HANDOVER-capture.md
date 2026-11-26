# Capture handover: camera register values for the 41 unmodelled addresses

Written 2026-11-26 by the loop session. Private (this folder only). Never send captures upstream.

## Start here

1. Push the reader and run it with no arguments (section 4).
2. Pages are approved (section 2).
3. Capture session A (lens window). It is the largest single group.

## 1. What a capture buys

Baseline: sequencer step 42 of 43, 0 mismatches, 41 unmodelled (read|write, address) pairs. Last step: L0160.

| Order | Group | Page | Pairs | Value of a live read | Risk |
| --- | --- | --- | --- | --- | --- |
| A | Lens window | `0xF6000000` | 14 | High: direct reply bytes | Low to medium: the firmware itself copies it |
| B | Status, read-only in the emulator | `0xF2404000`, `0xF2900000`, `0xF2932000`, `0xF2401000` | 9 | High: direct values | Medium: read side effects unknown |
| C | eMMC0 vendor registers | `0xF0304000` | 15 | Partial (post-init values) | Highest: live internal storage controller |
| D | AudioIp, SIRCS | `0xF3428000`, `0xF2400000` | 3 | Partial | Medium |

A captured value does not retire a pair by itself. A lead must still write a model from it and pass the red team.

## 2. Safety rules (from `AGENTS.MD`, E0314, E0647)

- `tools/devmem_policy.py` classes all 8 pages **GO**: each needs your explicit per-address go-ahead.
- One page, one `mmap`, `O_SYNC`, 4 KiB. No `read()` on `/dev/mem`, no bulk scans, no DRAM.
- A bus error reboots the camera unless the reader catches SIGBUS. Catching does not cover imprecise aborts.
- Do **not** dump whole pages. Read only the listed offsets: other offsets can pop a FIFO or clear a status
  (for example the eMMC data port).
- Writes: none. Helpers stay under `/tmp_bt`. Remove your own helper afterwards.
- Before and after each session: record `/proc/uptime` (must rise), debugger ping, `/tmp_bt` listing, `/proc/klog`.
- The unattended loop never touches the camera. This is an interactive session with you present.

Go-ahead: **all 8 pages approved by you on 2026-11-26. You run the capture; the loop never does.**

- [x] A `0xF6000000`
- [x] B `0xF2404000`
- [x] B `0xF2900000`
- [x] B `0xF2932000`
- [x] B `0xF2401000`
- [x] C `0xF0304000`
- [x] D `0xF3428000`
- [x] D `0xF2400000`

## 3. Address list

Width and order come from one emulator boot (`loop/scratch/L0125/boot1/qemu-d.log`). `r` = read, `w:x` = write of
hex value x. In the emulator every read returned 0, so written values after a read may differ on hardware.

### A. Lens window, `0xF6000000`

| Offset | Emulator access | Note |
| --- | --- | --- |
| `+0x00..+0x10` | 1-byte and 4-byte reads; 14 distinct addresses | the lens handler copies 17 bytes |

- Capture `+0x00..+0x10` as bytes first (the 17 bytes the firmware itself reads), then words at
  `+0x00, +0x04, +0x08, +0x0C`.
- Optional, only after that: bytes `+0x11..+0xFF`. Nothing shows the firmware reads them, so side effects are
  unknown.
- Two states: lens attached, and no lens. Record the lens model.
- Take 5 samples, 1 s apart.
- Known from static analysis (F-0110): word `+0..+3` is invalid if `0` or `0xFFFFFFFF`; word `+4..+7` the same;
  byte `+9` selects a state; `+8` and `+0x0A..+0x10` are opaque.

### B. Status reads

| Address | Width | Emulator access | Note |
| --- | --- | --- | --- |
| `0xF2404010`, `0xF2404110`, `0xF2404210` | 16 bit | 2 reads each | counter channels, offset `+0x10`; no code-defined idle value (F-0038) |
| `0xF2900030` | 32 bit | 2 reads | kernel PCIe power-save routine; tests mask `0x11500000`, no loop: one value per read |
| `0xF29320C0` | 32 bit | 341 reads | av-cam reads it once per call; code tests bits `0x80` and `0x1`: capture a time series (100 samples, about 10 ms apart) while shooting |
| `0xF030410C` | 32 bit | 1 read | eMMC page: capture in session C |
| `0xF2401000`, `+0x10`, `+0x14`, `+0x20` | 16 bit | 1 read each | I2C controller; an idle snapshot only (F-0035) |

- `0xF030410C` belongs to session C, so session B covers 9 pairs.
- The I2C slave phase cannot be captured by a passive read.

### C. eMMC0 vendor registers, `0xF0304000` (32 bit)

| Offset | Emulator order | Kind |
| --- | --- | --- |
| `+0x100` | `w:7` | write first |
| `+0x108` | `w:e000000 r w:10000` | write first |
| `+0x10C` | `r` | read only |
| `+0x124` | `r w:200 r w:0` | read first |
| `+0x158` | `r w:300 w:40 r w:300` | read first |
| `+0x204` | `r w:0 r w:1e00000 r w:2 r w:0 r w:40000 ...` (6 r, 6 w) | read first |
| `+0x208` | `w:7` | write only in the boot |
| `+0x244` | `r w:8000` | read first |
| `+0x4FC` | `r w:0 w:0` | read first |

- The camera runs from this storage. Capture while the camera is idle, no card activity, no file access.
- Safety evidence: the eMMC driver's own register dump loads `+0x000..+0x1FF` and `+0x200..+0x213` (L0160).
  That covers `+0x100..+0x208`. It does **not** cover `+0x244` or `+0x4FC`: read those two last, one at a time.
- Not shown: that the dump path ever ran on a camera.

### D. AudioIp and SIRCS

| Address | Width | Emulator order | Note |
| --- | --- | --- | --- |
| `0xF3428000` | 32 bit | `r w:1000` | read-modify-write |
| `0xF2400000` | 32 bit | `w:654c` | the interrupt handler also reads it (F-0095) |

## 4. The reader tool

`loop/tools/capture/ro_words.c` (README beside it). Written and tested on the host 2026-11-26: 13 tests pass.

- Reads only an approved table of (address, width) pairs, only on pages passed with `--go`, read-only.
- The camera build opens `/dev/mem` only. Catches SIGBUS during a load and continues.
- ARM binary: `loop/tools/capture/build-arm/ro_words` (static ARMv7, `mmap64`, single `ldrb`/`ldrh`/`ldr` loads),
  sha256 `ed4fab41465b43a7c7631f5036f8b2a7a9f354aeee28b6113d3e7287ad7961d8`. Rebuild with `loop/tools/capture/build-arm.sh`.
- **Proven in QEMU (2026-11-26):** on the stock camera kernel 3.0.27 this binary starts; with no arguments it prints
  the usage line (exit 2); `--go 0xF6000000 0xF6000000:4` printed one JSON line (value 0, the emulator's answer) and
  exit 0. Log: `loop/scratch/reader-guest/check.txt`.
- **Never run on a camera.** First camera step: run it with no arguments; it must print the usage line and exit 2.

Run it with `tools/camera_debugger.py` (`push` to `/tmp_bt`, then `exec`).

## 5. What a capture cannot tell

- **Reset values.** The camera is already configured when you read it. For read-first registers (session C and D)
  you get the post-init value. Bits the driver preserves can be inferred; the pre-driver value cannot.
- **Timing and side effects.** A single read does not show when a status changes.
- **Write-only registers.** A read may return anything; treat it as an observation, not a contract.

## 6. Where results go

- Folder: `artifacts/captures/<YYYYMMDD>-mmio/` (git-ignored). Never upstream, never in a pull request.
- `reads.jsonl`, one line per read:
  `{"pa":"0xF6000000","width":1,"value":"0x..","sample":0,"uptime_s":0.0,"state":"shooting, lens X"}`
- `session.json`: camera firmware version, kernel Image SHA-256, tool SHA-256, commands, go-ahead list.
- `receipts/`: uptime, ping, `/tmp_bt` listing and `/proc/klog` before and after. Keep failed runs too.
- Then restart the loop or tell it: "captures in `artifacts/captures/<date>-mmio/`". The first lead models group A.
