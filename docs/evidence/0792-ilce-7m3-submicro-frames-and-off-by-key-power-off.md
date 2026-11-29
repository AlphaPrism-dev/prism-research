# E0792 — ILCE-7M3 4.04 in QEMU `sony-a7m3`: the post-DMP idle is an `OFF_BY_KEY` power-off; the body's own sub-micro frames sit 0x11000 below the a6400's

Date: 2026-11-29. Offline only: QEMU on a macOS host, boot inputs built from the public 4.04
updater package. No camera, USB device, SD card or service mode was involved. Builds on
[E0790](0790-ilce-7m3-qemu-boot-pcie-fe-dmac-dfe-ddr.md) (C916) and the a6400 frame route of
[E0651](0651-qemu-a6400-stock-finder-monitor-rear-lcd.md) / [E0665](0665-qemu-boots-from-the-public-updater.md).

Labels: [C] confirmed by a run receipt or disassembly, [I] inference, [A] assumption.

## 0. Short answer

1. **The full-option boot is not waiting after `DMP_2D_Initialize`: it powers itself off [C].**
   av-cam's own log (the ulogio `LOGB` buffer, read from guest memory) records
   `ActionReqPowerOff` → `OFF_BY_KEY` → `ActionHandleToPowerO…` → `ActionSetStateHaltin…` →
   `ActionClearAllBootIn…` → `ALL OFF` → `Suspend` / `SuspendComp` in 2/2 boots without
   sub-micro frames (`SUBMICRO_PAGE=`). This is the power-lever-OFF outcome that E0525
   (a6400, factor 7) and the ILCE-7C bring-up (`OFF_BY_KEY`) describe. C916 is resolved.
2. **The a7 III frames are in its own packaged warm-boot image [C].** A CRC-16/CCITT-FALSE
   scan of every decoded section of the 4.04 `nflasha5` (WBI1) finds the same 384-byte A/C/B
   block the a6400 uses, **0x11000 lower**: slot A `0x034323A4` (type `0x20`), slot C
   `0x03432424` (`0x60`), slot B `0x034324A4` (`0x30`), with the CPU-to-micro slots at
   `0x034325C8` (`0x21`) and `0x034326C8` (`0x31`). Slot B TLV `0x03` is the hibernate state
   `00 40 00 02`, the same value the a6400 package carries.
3. **With those frames, powered as E0651 does, the boot no longer powers off [C].** In 2/2
   boots the log carries no `ActionReqPowerOff` / `OFF_BY_KEY` and continues through
   `M_CLOCK`, media detection, `ActionMediaMount`, `ActionFilesystemMount…`,
   `ActionCntLoaded` and `ModeNtfy`. The YUV layer stays off and every thread is again
   asleep, so the next boundary is after `ModeNtfy` (§5).
4. **The link wiring the machine models matches this body [C].** The av-cam function
   `0x63770DF0` copies 16 Backup ids into globals through its GOT. Read from guest memory,
   they give the same lines as the a6400 (E0526): strobe P0.8, release-lock P0.9, request
   P2.5, CS P5.14, S2REQ P7.15, exposure P1.2, link SIO channel 3.
5. **Code change.** `tools.research.qemu_packaged_inputs` takes `--body` (default
   `ilce_6400`, unchanged) and pins the a7 III block in `SUBMICRO_RX_BY_BODY`. The address is
   checked, never searched: all three slots must pass their CRC, or the build stops.

## 1. Inputs and tools

| item | value |
| --- | --- |
| host, QEMU, repository | as E0790 (macOS 27.2.1 arm64, QEMU v11.1.3 + overlay); emulator tree as merged in `main` with E0790 (`921bb080`) |
| packaged `nflasha5` | 31,448,352 bytes, SHA-256 `112e5efe2845df2861b3b1dbae6ce84f7e2b5cf2098115b4cb511aa96b60a325` (WBI1) |
| packaged `0800_appli/setting/ulogio.bin` | 3,664 bytes, `LGNM 171H_Dslr_Astra-Diadem`, `LOGB` `0x03085000` size `0x478000`, `PRTB` `0x034FD000` size `0x8000` (same buffers as the a6400 / ZV-E10 file of E0525) |
| `av-cam.bin` | `e1b0f84e…` (E0790), ORIL at VA `0x635C6000` = PA `0x035C6000` |
| frames, packaged | 384 bytes, SHA-256 `8ff409a141045c5bb25982ebd989138178e4bb598fc37c4491eb276ad9cfc5d7` |
| frames, powered | 384 bytes, SHA-256 `86ced27ae9e46797c3e7e385c515110586d21c32160a5d4118d1f45eef16037e` (bytes 281, 283, 382, 383 differ: TLV `0x03` data and the slot B CRC) |

The boot inputs and frames are built locally and are not tracked or published.

```sh
python3 -m tools.research.qemu_packaged_inputs --body ilce_7m3 <a7m3>/firmware.tar_unpacked <new dir>
```

On the 4.04 package this writes `emmc.img`, kernel, initrd, `av-cam.bin`, `idt_cam.bin` and
`setting.tar` byte-identical to the inputs E0790 used (`c387e5ac…`, `175df4fc…`, `36f85f9e…`,
`e1b0f84e…`, `d21e2c0b…`, `1cee77f3…`), plus the two frame files above. `manifest.json` records
`body` and `submicro_rx`.

Boot command (from `emulators/qemu-a6400`), all E0790 options on:

```sh
MACHINE_NAME=sony-a7m3 A6400_PACKAGED_DATA_DIR=<inputs> RUN_DIR=<new dir> ULOGIO= \
CRCDC_MODEL=1 PCIE_LINKUP=1 PCIE_ROOTPORT=1 PCIE_CARD_READER=1 FE_DMAC_POLL=1 DFE_DDR_READY=1 \
SUBMICRO_PAGE=                                         # "no frames" runs
SUBMICRO_FRAMES=<inputs>/submicro-frames-powered.bin \
SUBMICRO_FRAMES_SHA=86ced27ae9e46797c3e7e385c515110586d21c32160a5d4118d1f45eef16037e  # "powered" runs
TIMEOUT=210..230 QEMU_EXTRA="-icount shift=0,sleep=on -monitor unix:<sock>,server,nowait" bash run.sh
```

`ULOGIO=` only skips the ZV-E10 stand-in: the a7 III package ships its own `ulogio.bin` and
`ULOGIOD_MAIN` runs. Observers: the serial console (stdin piped) printed every task's `comm`
and `wchan` and `/proc/interrupts` at about 110 s and 170 s of wall time (run27), and
`/proc/osal/uipc` (run28); the HMP monitor saved `LOGB`, `PRTB` and PA `0x04100000`–`0x05000000`
with `pmemsave` at about 145 s (run29, run30) and printed `info registers -a`. The guest has
no `cut`, `od` or `dd`, so the console cannot read memory itself. None of these observers
single-steps or stops the guest. run27 also ran one boot with the TCG ring plugin; its
"kernel" range assumed `0xC0000000` and caught only the vector page (this kernel runs at
`0x60000000`), so it adds nothing here.

## 2. Frame scan of the packaged `nflasha5`

Every section was decoded with `tools.research.wbi_memory` and every byte offset whose first
byte is `0x20/0x21/0x30/0x31` was tested for a valid little-endian CRC-16/CCITT-FALSE over
bytes 0..125 (`src/a6400/execution/submicro_link.py`). 161 offsets pass. Nearly all are
code, text or repeated patterns (for example many `0x21` blocks of `21 00 01 15`). One cluster
has the link frame layout:

| PA | type | CRC | content |
| --- | --- | --- | --- |
| `0x034323A4` | `0x20` slot A | ok | byte 28 = `0x01` [I: power lever ON, as on the ILCE-7C] |
| `0x03432424` | `0x60` slot C | ok | |
| `0x034324A4` | `0x30` slot B | ok | TLVs `01`, `02`, `03` = `00 40 00 02` (hibernate), `0B`, `10`, `14` |
| `0x03432524` | — | — | `RBUF` header, not a frame |
| `0x034325C8` | `0x21` CPU→micro A | ok | |
| `0x034326C8` | `0x31` CPU→micro B | ok | TLV `0A` data `00 60 …` [I: the power-off request, as on the ILCE-7C] |

This is the a6400 block (`0x034433A4..0x03443524`, E0651) shifted by `-0x11000`, with slot B
at `+0x100` from slot A, as on the a6400. The a6400 addresses fail the CRC on this image,
which is why the E0790 inputs skipped the frames. The address is now a pinned constant, not a
scan result applied at build time.

## 3. The no-frames boot powers off

| run | frames | `DMP_2D_Initialize` | LOGB power-off sequence | last app entries |
| --- | --- | --- | --- | --- |
| run29-base | none | yes | yes | `… ActionModelSuspend`, `SusCmp`, `Final` |
| run30-base | none | yes | yes (3 matching lines) | same |
| run29-powered | powered | yes | none | `… ActionCntLoaded`, `ActionCntStlMediaInf…`, `ModeNtfy` |
| run30-powered | powered | yes | none | `ModeNtfy` |

The log entries are fixed-width records, so long names are truncated in the buffer (`…`).
Before the split both cases log the same object initialisation (`ActionSetStateBootin`,
`ActionSetStateBooted`, `setBatteryInfo`, `ActionPowerStatusCha…`, `ActionModelInitializ…`,
`ActionObjectTopology…`, two `7CMP wait`). The no-frames case then logs
`ActionReqPowerOff` twice and `OFF_BY_KEY`. The powered case logs `OFF Err`, then the clock
(`getDstMin`, `M_CLOCK`, `getUseAreaFromBackup`), `setYuvAutoMute`, media detection
(`ActionMediaDetectRej…` twice, then `ActionMediaDetectIns…`), `ActionMediaMount`,
`ActionFilesystemMoun…`, content counting and `ModeNtfy`.

At the observation time the two cases look the same from outside. run27 (one boot of each)
shows every task asleep in `osal_rcv_msg_tmo`, `futex_wait_queue_me`, `trcv_mbf` and similar
waits, no task in `vpool_alloc` (so the E0525 queue starvation is absent), and all four CPUs
at the same kernel idle PC `0x6011A4DC` (`info registers -a`, run28). `i2c_uipc` and
`liro-kliro_3` sleep in `i2c_xfer` with 0 interrupts on `i2c0`/`i2c1`. That is the
`cxd90045-i2c` default contract (the message phase completes only with `touchscreen=on`),
shared with the a6400 boots, so it is not this boundary [I]. Between the two console dumps
(60 s of wall time) the link keeps running in both cases: `liro-129` (strobe, P0.8) +55,325
and `liro-204` (SIO channel 3) +5,258.

## 4. Link lines read from av-cam

`0x63770DF0` (Thumb) calls the Backup reader `0x635E3B54` for each id and stores the result
through the GOT at `0x647538B4` (`add r4, pc` at `0x63770DFC` + `0xFE2AB4`). Values read
from guest memory in run30 (identical with and without frames):

| Backup ids | value (port, pin) | role (E0526 names) |
| --- | --- | --- |
| F90465/66 | 0, 8 | strobe |
| F9045F/60 | 0, 9 | release-lock |
| F904CA/CB | 2, 5 | request |
| F900B1/6D | 5, 14 | SIO chip select |
| F90455/56 | 7, 15 | S2REQ |
| F9045D/5E | 7, 14 | not named |
| F90457/58 | 7, 13 | not named |
| F90200/01 | 1, 2 | exposure |
| F900D4 (byte) | 3 | link SIO channel |

These are the lines `sony_a6400.c` wires for every CXD90045 body (`CXD90045_SM_STROBE_LINE`
P0.8, `CXD90045_SM_REQ_LINE` P2.5, SIO channel 3), so no machine change is needed for the link.

## 5. Assumptions, limits and next boundary

- [A] The powered copy changes only slot B TLV `0x03`, as E0651 does on the a6400. Whether a
  powered a7 III sends exactly `00 00 00 03` there is not verified on this body.
- [I] Slot A byte 28 = `0x01` is read as "power lever ON" by analogy with the ILCE-7C notes;
  the replay result (no `OFF_BY_KEY`) is consistent with it but does not prove the byte's role.
- The frames come from the package's warm-boot snapshot, which was taken at power-off. They are
  a fixture, not a live link.
- Two boots per case; the guest runs about ten times slower than wall time, and observation
  windows were 210–230 s of wall time.
- Next boundary: with frames, what the application waits for after `ModeNtfy` before it
  turns on the view (YUV layer still off), and what `OFF Err` reports. The ILCE-7C notes say
  the CPU never sent slot A until evsel frame events arrived; that is the first thing to check
  here.

## 6. Regression

- `tests.test_qemu_packaged_inputs`: 12 tests pass, including four new body-address tests (the
  a7 III block is pinned 0x11000 below the a6400's, the selected body reads its own address,
  another body's address fails closed, an unknown body is refused before any output).
- The default (`ilce_6400`) path and its constants are unchanged. No a6400 package is on this
  host, so the a6400 build was not replayed here.
- Full suite and guardrails: see the change description.
