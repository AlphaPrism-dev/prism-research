# E0823 — ILCE-7RM4A 1.13 in QEMU `sony-a7rm4a`: a second shutter press writes `DSC00002.JPG`, a card present at cold boot works, playback browses both shots, and an XAVC S movie is written with the F01 model set and an SD speed class

Date: 2026-12-03. Offline only: QEMU on a Linux host, boot inputs built from the public 1.13
updater (E0812). The updater was read as data and never executed. No camera, physical SD card or
USB device was involved. Continues [E0820](0820-ilce-7rm4a-shutter-press-writes-jpeg-to-card.md)
(first JPG) and [E0822](0822-ilce-7rm4a-ilce-6400-arw-strip-is-fe-aif-craw2-buffer.md) (RAW
buffer), and updates C818.

Labels: [C] confirmed by a run receipt, disassembly or test, [I] inference, [A] assumption.

## 0. Short answer

1. **[C] Second press.** In 4 of 4 runs on the final build, a second full press 288 s (wall)
   after the first wrote `DCIM/100MSDCF/DSC00002.JPG` next to `DSC00001.JPG`. Both are
   9504 x 6336 with a 1616 x 1080 MPF preview. The first shot is 30 s at ISO 12800; the second
   is 1/8000 s at ISO 100. No guest Oops occurred in those runs.
2. **[C] A rare Oops; [I] during the second capture.** 15 double-press runs were made on
   three builds. One of them (db1) hit a kernel Oops around the second press and wrote only
   `DSC00001.JPG`.
   - The fault is a NULL dereference in an av-cam method reached from IRQ 36 (sec. 2.2).
   - The field it reads was zero in an idle live-view dump. [I] An IRQ 36 event reached the
     method while its capture object was not (yet) set up, during the second capture.
   - The cause is not identified.
3. **[C] Card at cold boot.** With the card attached to `pcie-sd0` from QEMU start, instead of
   being inserted through QMP:
   - the firmware shows its update notice, then reads the card (slot icon with a progress bar);
   - the shooting screen then shows 177 shots remaining;
   - a full press writes `DSC00001.JPG`.

   This resolves the cold-boot item of C818.
4. **[C] Playback.** On a card holding both shots, playback opens `100-0002` (2/2, 1/8000,
   ISO 100). Right goes to `100-0001` (1/2, 30", ISO 12800), left goes back, and a second
   Playback key returns to shooting. The runs need `NFC_RFDET_IDLE=1`:
   - without it, `nfc.ko` hits `kernel BUG at …/nfc_event.c:319` at 57-61 s guest uptime,
     roughly 30 s of guest time after the Playback key, in 2 of 2 runs, and the second
     Playback key no longer returns to shooting;
   - that BUG did not occur in any still or movie run.

   On the ILCE-6400 the same BUG fires at about 33-36 s uptime in any mode and is avoided by the
   same option
   ([E9278](9278-qm4-nfc-rfdet-idle-confirmation-and-q78-overflow.md), E0821).
5. **[C] Movie.** Pressing and releasing MOVIE wrote `PRIVATE/M4ROOT/CLIP/C0001.MP4` and
   `C0001M01.XML`, with this setup:
   - `MOVIE_CODEC_HLE=1 CODEC_LIMITS=1`;
   - the F01 model set (sec. 1);
   - `-global sd-card.speed-class=10`.

   The firmware asked for 1920 x 1080 59.94p, H.264 High@4.2, 50 Mbit/s, GOP N = 30, M = 3.
   The clip has 30 video samples at 49.997 Mbit/s and 2-channel 48 kHz LPCM; the XML names
   ILCE-7RM4A. Its pixels come from the codec model, not the camera: every decoded frame is the
   same flat grey. Two controls failed:
   - **Without the speed class**, the firmware shows its own message, "Cannot record in this
     recording setting. Either switch to an SDXC Class10 or UHS-I/UHS-II compatible memory
     card…", and writes nothing.
   - **Without the F01 set**, the screen shows REC but no clip is written.

## 1. Inputs, builds and recipe

| item | value |
| --- | --- |
| boot inputs | rebuilt from the 1.13 updater (`545fdf6c…`) with `qemu_packaged_inputs --body ilce_7rm4a`; `emmc.img` `9fb95b07…`, `idt_cam.bin` `45ffdff1…`, `setting.tar` `26881c8b…` and both sub-micro frame files equal E0812 |
| still recipe | E0820: `REAR_CONTROLS=1 PCIE_CARD_READER=1 PCIE_CARD_READER_DEVICE=0x8750+0x8751 IDT_CAM=… LIVEVIEW_SOURCE=bars EVSEL_LATE_US=500 STILL_CAPTURE=1 FE_DMAC_POLL=1 ZMA1_STARTUP=1 ZMA1_JPEG_FILL=1 ZMA1_JPEG_DECODE=1 CLKRST_MODEL=1 CAIF_CAPTURE_SYNC=1`, `-global cxd90045-campig.iif1-model=on`, empty `pcie-sd0`/`pcie-sd1` drives, card inserted with QMP `blockdev-change-medium` at the shooting screen; `caif-frame-pad` on (default since E0821) |
| playback | still recipe + `NFC_RFDET_IDLE=1` |
| movie | still recipe + `MOVIE_CODEC_HLE=1 CODEC_LIMITS=1` + F01 set `AUDIO_IO=1 DFS_CONTROL=1 WORK_DMA=1 DDRB_CONTROL=1 PL330_DMA=1 SGC1_EVENT_A=1 CAMPIG_ENABLE_READBACK=1 PERIPHERALS=1 HDMI_PLUGGED=0 NFC_RFDET_IDLE=1` + `-global sd-card.speed-class=10` |
| final build | `qemu-system-arm` `98269e3d…`: `main` `d2eadce5` + E0822 (#1181) |
| other builds | `84c59738…` (E0822 before the rebase, on #1164); `e1568cb7…` (#1164) |
| keys | QMP `send-key`, 200 ms holds (E0813); shutter = `s` (half, 3 s hold) then `s`+`spc` (full, 1.5 s); MOVIE = `r`; Playback = `p` |

Every run used a fresh qcow2 overlay of a blank 4 GiB FAT32 card (`qemu_media create-sdhc`).
Playback overlays were backed by a double-press card. `-icount shift=0,sleep=on` was used
throughout, and cards were read only after QEMU had exited.

Checks:
- JPGs: SOF0, a full Pillow decode of the main image and each MPF frame, and the EXIF model,
  software, exposure time and ISO.
- Clips: PyAV 19.0.2 (FFmpeg) stream parameters and a full decode, the repository's
  `validate_mp4_clip` and `qemu_codec_report --clip`, and the XML fields.

## 2. Second press [C]

Plan: E0820 JPEG plan, then 283 s after the first full press a half press (3 s hold) and, 5 s
later, the second full press; then 360 s more and `sysrq w`.

| build | runs | result |
| --- | --- | --- |
| `98269e3d` (final) | db12, db13, db14, db15 | 4/4: `DSC00001.JPG` (30 s, ISO 12800) + `DSC00002.JPG` (1/8000 s, ISO 100), both 9504 x 6336 + MPF 1616 x 1080, 1,540,673 B; 0 Oops |
| `84c59738` | db1, db2, db3, db6, db7, db8 | 5/6 both files, 0 Oops; db1: Oops during the second capture (estimated, sec. 2.2), `DSC00001.JPG` only |
| `e1568cb7` (#1164) | db4, db5, db9, db10, db11 | 5/5 both files, 0 Oops |

The first exposure is the Long Exposure NR case of E0819 (P mode picks 30 s, ISO 12800). The
second press metered 1/8000 s, ISO 100 (shown before and after the second press). The
firmware's metering inputs under the model were not examined.

### 2.1 Frequency

1 Oops in 15 runs; 1 in 6 on `84c59738` and 0 in 9 on the other builds. That is too few to tie
it to a build, and the E0822 change it would point to touches only FE AIF buffer contents.

### 2.2 The db1 Oops [C], cause [I]

`Unable to handle kernel NULL pointer dereference at virtual address 00000000`, `Oops: 17`, CPU 2,
guest time 78.14 s:
- The backtrace runs `isr_wrapper` (liro.ko) ← `handle_irq_event_percpu` ← IRQ 0x24 (36), with
  `pc 0x63d0ef1a` and `lr 0x63d0ddd7`. The screen was black within 120 s of the second press
  (screenshot M01).
- Timing. db1 has no `sysrq` dump, so its clock is estimated from the same plan in other runs.
  - From card insertion to the dump, db2 and db12 run at about 5.6-5.7 s wall per guest
    second. That puts db1's 78.1 s guest at about 495-510 s wall, at the second press
    (503.5 s).
  - Its screenshot 3 s after the second full press (506.5 s) still shows the live UI.
  - The runs that completed wrote `DSC00002.JPG` at 80-86 s guest.

  [I] So the Oops struck during the second capture, before its file was written.

Code (memory saved with QMP `memsave` from a live run on the same build, Thumb):

```
63d0ef0c push {r4-r7, lr}
63d0ef10 ldr  r6, [r0, #0x48]     ; this->+0x48
63d0ef14 ldr  r7, [r0, #0x7c]
63d0ef1a ldr  r3, [r6]            ; faults: r6 = 0
63d0ef1c ldr  r5, [r3, #0xc]      ; virtual slot 3
63d0ef28 blx  r5                  ; (r6, this->+0x7c, &local)
...       then clears +0x84, copies it to +0x88, calls 0x63d0e622 and an optional +0x80 hook
```

The caller `0x63d0ddba` is a pointer-to-member thunk. It takes the object `[r0+0x10]`, adjusted
by `[r0+0xc] >> 1`, and makes the call virtual if bit 0 of `[r0+0xc]` is set. In the Oops,
`r4 = 0x642b7878` (`this`). In live view with no capture, `this+0` is `0x642b8538` and words
`+0x04..+0x84` are all zero [C]; [I] `+0x48` is set while a capture is armed. It was not
observed during a capture.

[I] An IRQ 36 event reached this delegate during the second capture, while the object it uses
was not set up (or no longer set up). On the ILCE-6400, IRQ 36 is the CamPig front
end at `0xF3000000` (E1963); [A] the number means the same on this body. Which model raises the
event is not identified.

## 3. Card present at cold boot [C]

Plan: no QMP insertion. `pcie-sd0` was opened with `file=<card>,format=qcow2` from QEMU start,
and the notice was dismissed with down + OK (E0813).

| build | run | result |
| --- | --- | --- |
| `98269e3d` | cb3 | at 80 s the "There is the latest software version / ILCE-7RM4A Ver. 0.00" notice; after OK the slot icon shows a read-progress bar, then 177 shots remaining; full press → `DSC00001.JPG` 9504 x 6336 + MPF, 30 s, ISO 12800; 0 Oops |
| `84c59738` | cb2 | same result |

## 4. Playback [C]

Plan: insert the card at the shooting screen, wait 90 s, then Playback, wait 90 s, right, left,
Playback. The card is an overlay of db2's card (`84c59738`) or db12's card (`98269e3d`).

| build | run | `NFC_RFDET_IDLE` | result |
| --- | --- | --- | --- |
| `98269e3d` | pb4, pb5 | 1 | opens on 2/2 `100-0002` (1/8000, F0.0, ISO 100, 3:2 60M FINE); right → 1/2 `100-0001` (30", ISO 12800); left → 2/2; Playback → shooting screen; images show the JPG's bars; 0 BUG/Oops |
| `98269e3d` | pb3 | unset | same screens up to the left key, but `kernel BUG at …/Nfc-RsrcCommon_132H/driver/nfc_event.c:319!` at 61.68 s (`nfc_rsrc_event_thread`); the last Playback key leaves the playback screen on |
| `84c59738` | pb2 | unset | same BUG at 57.02 s |

None of the 20 runs without the option in sec. 2-3 and E0822 sec. 3.1 (db1-db15, cb2, cb3,
w1-w3) showed this BUG. [I] The
NFC event thread runs its RF-detect path in playback mode only, where the camera offers
NFC/smartphone transfer.

## 5. Movie [C]

Plan (E0820 shooting screen, card inserted): MOVIE, then 30 s, MOVIE, then 140 s.

| build | run | F01 set | speed class | result |
| --- | --- | --- | --- | --- |
| `98269e3d` | mv9 | yes | 10 | `C0001.MP4` 4,197,694 B + `C0001M01.XML` |
| `98269e3d` | mv10 | yes | default | firmware message "Cannot record in this recording setting. Either switch to an SDXC Class10 or UHS-I/UHS-II compatible memory card, etc. or change the file format. Slot 1"; no clip |
| `98269e3d` | mv11 | no | 10 | REC indicator and a black screen with REC 0:00, as in mv9; no clip |
| `84c59738` | mv6 / mv7 / mv8 | as mv9 / mv10 / mv11 | | same results; mv6's MP4 has the same size (4,197,694 B) and identical video samples; audio, metadata samples and timestamps differ, as do the XML dates and UMID |

mv9 clip:

| item | value |
| --- | --- |
| video | H.264 High, 1920 x 1080, 60000/1001 fps, 30 samples, 3,127,923 B; one IDR (sample 0); the first sample has a negative PTS, so FFmpeg outputs 29 frames, with 0 decode errors |
| rate | 49,996,805 bit/s in the clip against `target_bps` 50,000,000 (`qemu_codec_report`: `size_follows_bitrate` true) |
| audio | LPCM 16-bit big-endian, 48 kHz, 2 channels, 41,760 samples (0.87 s) |
| XML | `Duration` 30, `AVC_1920_1080_HP@L42`, 59.94p, 16:9, two LPCM16 channels, `Device` Sony ILCE-7RM4A |
| codec request (`ENC_START`) | 1920 x 1080, 59.94 fps, profile 100, level 42, 4:2:0 8-bit, 4 slices, CABAC, N = 30, M = 3, target 50 Mbit/s, peak 59.998 Mbit/s; `enc_stop` after 30 pictures, 0 AUs dropped |
| pixels | every decoded frame is the same flat grey (mean 130 of 255): the codec model's stream, not camera frames |

In both mv9 and mv11:
- the live view goes black during recording and the counter stays at 0:00 (guest time runs
  about 7-9 times slower than wall time);
- after the second MOVIE press the screen stays black until the end of the run, 140 s later.

In mv9 the clip is written anyway.

## 6. Limits

- The Oops of sec. 2.2 happened once. Its trigger is inferred from the code and an idle memory
  dump only; the IRQ 36 status value and the model that raised it were not captured.
- Which members of the F01 set the movie needs was not bisected (mv11 drops the whole set). An
  earlier, lost run passed `P2S_CH1=1`, which `run.sh` does not read; it is not part of this
  recipe.
- The movie's pixels are synthetic. The recorded length (30 pictures, 0.5 s at 59.94p) is how
  far the model got in 30 s of wall time, not the length a camera would record.
- The black screen after a recording was not investigated.
- Playback was checked on the screen only (browse and the per-shot data), not by decoding what
  is displayed.
- Still open from C818: the code that reads sub-micro slot A byte 2 bits 4 and 6.
