# E0793 — ILCE-7M3 4.04 in QEMU `sony-a7m3`: with its own sub-micro frames the firmware draws the first-boot Language menu, and the a6400 rear-key model navigates it

Date: 2026-11-29. Offline only: QEMU on a macOS host, boot inputs built from the public 4.04
updater package. No camera, USB device, SD card or service mode was involved. Follows
[E0792](0792-ilce-7m3-submicro-frames-and-off-by-key-power-off.md) (C918).

Labels: [C] confirmed by a run receipt or disassembly, [I] inference, [A] assumption.

## 0. Short answer

1. **After `ModeNtfy` the application is waiting for the user [C].** With the powered a7 III
   frames, a `screendump` of VPH head 0 shows the stock first-boot **Language** screen
   (`English` highlighted, then `Français`, `Italiano`, `Español`, `繁體中文`, footer
   `Select / Enter`). The firmware draws it on the OSD plane: VPH channel 53 alternates two
   640×480 RGBA4444 buffers at PA `0x22A80000` and `0x22B16000` (line pitch `0x500`). Both
   buffers saved with `pmemsave` hold the same full-screen image. The YUV layer stays off,
   as expected for a menu. Without frames the same buffers are fully transparent and the
   screen is black. C918 is resolved.
2. **The CPU does send sub-micro slot A [C].** With `-d unimp`, SIO channel 3 carried 2,098
   CPU frames of type `0x21` (slot A), 2,098 of `0x61` and 5,992 of `0x31` in one run, each
   answered by the replay. Unlike the ILCE-7C notes, slot A is not missing on this body.
3. **The a7 III ADC key table matches the rear-control model [C].** The guest's
   `/proc/udm/input` lists the arrow ladder on ADC port `0x0F` with bands `0x000–0x05B`,
   `0x05C–0x111`, `0x112–0x1B7`, `0x1B8–0x257`, `0x258–0x304`. The `rear-controls` levels
   45 / 182 / 356 / 520 / 686 (unit 1 channel 3, E0573) fall one into each band. Port `0x0C`
   carries `0x1F8` at `0x000–0x111` and `0x7095` at `0x1B8–0x257`, the C2/Delete and Fn codes
   E0573 reports for the a6400, at the model's levels 45 and 520.
4. **The firmware navigates its own menu from those keys [C].** With `REAR_CONTROLS=1`, HMP
   `sendkey` (1 s hold) of down, down, up, up and enter moved the highlight through the list.
   The header followed the highlighted language (`Language` → `Langue` → `Lingua`). Enter on
   `Français` selected French and opened the next first-boot screen, `Avis confidentialité`
   (privacy notice with a `Je comprends` button).

No code changes: this record uses the E0792 inputs and existing opt-in options.

## 1. Inputs and command

| item | value |
| --- | --- |
| host, QEMU | as E0790 / E0792 (macOS 27.2.1 arm64, QEMU v11.1.3 + overlay) |
| repository | `main` `14eada64` plus the E0792 change (same tree as the replay runs) |
| boot inputs | `python3 -m tools.research.qemu_packaged_inputs --body ilce_7m3 …` (E0792); frames powered `86ced27a…` |
| `libObj.so` | from the package's `nflasha15` |

```sh
MACHINE_NAME=sony-a7m3 A6400_PACKAGED_DATA_DIR=<inputs> RUN_DIR=<new dir> ULOGIO= \
CRCDC_MODEL=1 PCIE_LINKUP=1 PCIE_ROOTPORT=1 PCIE_CARD_READER=1 FE_DMAC_POLL=1 DFE_DDR_READY=1 \
SUBMICRO_FRAMES=<inputs>/submicro-frames-powered.bin \
SUBMICRO_FRAMES_SHA=86ced27ae9e46797c3e7e385c515110586d21c32160a5d4118d1f45eef16037e \
[REAR_CONTROLS=1] TIMEOUT=210..240 \
QEMU_EXTRA="-icount shift=0,sleep=on -monitor unix:<sock>,server,nowait [-d unimp -D <log>]" bash run.sh
```

Observers: HMP `screendump`, `pmemsave` and `sendkey` through the monitor socket from about
140 s of wall time, and one console command at 120 s (`cat /proc/udm/input`). None of them
stops or single-steps the guest. The `-d unimp` log is only for the SIO count; it was not
enabled in the screen and key runs.

## 2. Runs

| run | options beyond the E0792 base | result |
| --- | --- | --- |
| run31-sio | `-d unimp` | SIO ch3: `0x21` × 2,098, `0x61` × 2,098, `0x31` × 5,992; OSD ch53 scanned out; no `OFF_BY_KEY` |
| run31-evsel | `-d unimp`, `EVSEL_LATE_US=500 CAMPIG_ENABLE_READBACK=1 SGC1_EVENT_A=1` (a6400 menu options, experiment) | same as run31-sio (`0x21` × 2,521) |
| run32-powered | — | screendump and both OSD buffers: Language screen |
| run32-base | no frames (`SUBMICRO_PAGE=`) | OSD buffers fully transparent, black screendump |
| run33-keys | `REAR_CONTROLS=1` | key table read; navigation below |

All five boots reached `DMP_2D_Initialize`, and in all five VPH channel 53 scans out the two
480-line OSD buffers (stderr `[VPH] ch53 base=0x22A80000/0x22B16000 … lines=480`), with or
without frames. Only the content differs: the no-frames buffers are transparent.

run33 key sequence, one `screendump` 8 s after each key (15 s after enter):

| step | key | screen |
| --- | --- | --- |
| s0 | — | `Language`, `English` highlighted |
| s1 | down | `Langue`, `Français` highlighted |
| s2 | down | `Lingua`, `Italiano` highlighted |
| s3 | up | `Lingua`, `Italiano` highlighted, list scrolled down one row (`简体中文` visible) |
| s4 | up | `Langue`, `Français` highlighted |
| s5 | enter | `Avis confidentialité` in French |

Step s3 is not explained. A 1 s host hold is about 100 ms of guest time at this host's
speed, so one key may have produced an extra down repeat before the up [I]; it was not
investigated.

## 3. a7 III key table (`/proc/udm/input`, run33)

Only the rows this record relies on, as printed by the guest (bands are ADC counts, hex):

```text
ID: 0-1  port: c-0    0/ 5b ... H2 key: 1f8-1
ID: 0-1  port: c-0   5c/111 ... H2 key: 1f8-1
ID: 0-1  port: c-0  1b8/257 ... H2 key:7095-1
ID: 0-1  port: c-0  258/304 ... H2 key:70ec-1
ID: 0-1  port: f-0    0/ 5b ... H2 key: 1ac-1
ID: 0-1  port: f-0   5c/111 ... H2 key:   3-1
ID: 0-1  port: f-0  112/1b7 ... H2 key:  15-1
ID: 0-1  port: f-0  1b8/257 ... H2 key:  30-1
ID: 0-1  port: f-0  258/304 ... H2 key: 1af-1
```

The same table lists ports `0x0D`, `0x10`–`0x16` (ADC), GPIO keys P0.10 (`0x1F0`), P1.1,
P9.16 and P9.22, five FRONT(CA) sub-micro bits (port `0x6000` bits 0, 1, 2, 5, 9: POWER is
bit 0 active low as on the a6400) and a VGRIP group. Only the up/down/center path was exercised
here; left, right, Fn, C2 and the other ports were not pressed.

## 4. Assumptions and limits

- [A] The `rear-controls` mapping (levels, the unit-1 channel numbering and the non-ladder keys)
  is the a6400 model of E0573. This record checks it against the a7 III table only for ports
  `0x0C` and `0x0F`, and exercises only up, down and center.
- The first-boot wizard appears because the packaged `/setting` and Backup are factory
  defaults. It is expected stock behaviour, not an emulator fault.
- One screen run and one key run with frames; the OSD scan-out itself was seen in 5/5 boots (4 with frames).
- Next boundary: finish the first-boot wizard (privacy notice, then area, date and time) and
  reach the shooting screen, then check what the live-view (YUV) path needs.
