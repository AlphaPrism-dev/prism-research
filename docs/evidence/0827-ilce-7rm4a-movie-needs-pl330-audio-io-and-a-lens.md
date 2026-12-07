# E0827 — ILCE-7RM4A 1.13 in QEMU: of E0823's ten-switch "F01 set", a movie clip needs only PL330_DMA, AUDIO_IO and a lens

Date: 2026-12-03. Offline only: QEMU on a Linux host, boot inputs built from the public 1.13
updater (E0812). The updater was read as data and never executed. No camera was involved.
Resolves the E0823 limit "which members of the F01 set the movie needs was not bisected".

Labels: [C] confirmed by a run receipt, register trace or log, [I] inference.

## 0. Short answer

1. **[C] Three switches are enough.**
   - With the E0820 still recipe plus `MOVIE_CODEC_HLE=1 CODEC_LIMITS=1` and
     `-global sd-card.speed-class=10` (as in E0823), the clip is written with only
     `PL330_DMA=1 AUDIO_IO=1 EMOUNT_LENS=fe50f18`.
   - In run q3 with these three switches:
     - `C0001.MP4` has 59 frames decoded with 0 errors and 1.86 s of 48 kHz stereo LPCM;
     - `C0001M01.XML` and the thumbnail are written;
     - after stop the camera is back in still live view with the full OSD.
   - Four runs used these switches (q3, q3b, lg0 with the logger plugin, pw1 with the PL330
     access watch), and each one wrote the clip.
   - `EMOUNT_LENS=selp1650` works as well, so any modelled lens will do.
2. **[C] Each of the three is needed.**

   | missing | runs | card after MOVIE, 30 s, MOVIE | screen after stop |
   | --- | --- | --- | --- |
   | `PL330_DMA` | bs6, lg2 | `C0001.MP4` of 0 B and the thumbnail `C0001T01.JPG` | bars, no OSD |
   | `AUDIO_IO` (and `PERIPHERALS`) | pp4, au1 | no clip | bars, no OSD |
   | a lens (`EMOUNT_LENS` and `PERIPHERALS`) | bs10, q2, lg1 | no clip | bars, no OSD |

   - `PERIPHERALS=1` turns on both `AUDIO_IO` and a lens (`fe50f18` on full-frame bodies),
     which is why it was needed in the leave-one-out round.
   - The other seven switches of the set made no difference to whether a clip was written:
     `DFS_CONTROL`, `WORK_DMA`, `DDRB_CONTROL`, `SGC1_EVENT_A`, `CAMPIG_ENABLE_READBACK`,
     `HDMI_PLUGGED=0`, `NFC_RFDET_IDLE`.
   - `NFC_RFDET_IDLE=1` is still needed for playback (E0821).
3. **[C] The PL330 is driven by the kernel module `dma330`.**
   - Every PC that accessed the PL330 (`0xF0030000`) in pw1 lies in `dma330` (loaded at
     `0x5f49c000`, 247,683 B).
   - It issues `DMAGO` for channel 2 (non-secure) through the debug-instruction registers:
     `DBGINST0` = `0x02a20200`, and `DBGINST1` = program address `0x202bf288` or `0x202c6ca8`.
   - It enables events 2 and 4 (`INTEN` = `0x14`) and acknowledges event 2 (`INTCLR` = 4).
     Event 2 is IRQ 117 in the model.
   - Which driver hands `dma330` the transfer was not identified.
4. **[C] Without a lens or without audio I/O, the recording pipeline never sends data.**
   - Without a lens, av-cam's logger shows no SDF pin connect, send or disconnect (only
     `MSGID_PIN_GET`), no SDF request and no `[TCUB]` media regeneration.
   - Without audio I/O, the pins connect, but `PIN_SEND` and the SDF requests never come, and
     the microphone-delay lines (`MIC_DLY_V`) are missing.
   - Both of these failures print `FW: int_BONOBO_start_Handler #0 stop` and
     `int_BONOBO_* jitter NG` lines. Neither the lg0 run, which writes the clip, nor the run
     without PL330 prints them.

## 1. Method

- Build: the E0825 build (`#1196`).
- Plan: E0823's movie plan (shooting screen and card, MOVIE, 30 s, MOVIE, 140 s, `sysrq w`).
  The waits are wall-clock time, so runs went in batches of at most four, each leave-one-out
  batch with a full-set control.
- A clip was judged by copying `PRIVATE/M4ROOT/CLIP/C0001.MP4` off the card and counting its
  video packets with `ffprobe`.
- The number of video samples, 30 or 60, is how far the guest got in the same wall time. It
  also varies between runs with identical switches (q3 60, q3b 30), so it is not a measure of
  the switches.

## 2. Runs [C]

All runs use the E0820 still recipe (`a7run.sh`: `REAR_CONTROLS PCIE_CARD_READER IDT_CAM
LIVEVIEW_SOURCE=bars EVSEL_LATE_US=500 STILL_CAPTURE FE_DMAC_POLL ZMA1_STARTUP ZMA1_JPEG_FILL
ZMA1_JPEG_DECODE CLKRST_MODEL CAIF_CAPTURE_SYNC`, `iif1-model=on`), `-icount`,
`MOVIE_CODEC_HLE=1 CODEC_LIMITS=1` and `-global sd-card.speed-class=10`.

**Leave one out of the full set** (`AUDIO_IO DFS_CONTROL WORK_DMA DDRB_CONTROL PL330_DMA
SGC1_EVENT_A CAMPIG_ENABLE_READBACK PERIPHERALS HDMI_PLUGGED=0 NFC_RFDET_IDLE`):

| run | left out | video samples |
| --- | --- | --- |
| bs0, bs4, bs8, bs12 | nothing (controls) | 30 each |
| bs1 | `AUDIO_IO` | 30 |
| bs2 | `DFS_CONTROL` | 30 |
| bs3 | `WORK_DMA` | 60 |
| bs5 | `DDRB_CONTROL` | 60 |
| bs6 | `PL330_DMA` | `C0001.MP4` of 0 B |
| bs7 | `SGC1_EVENT_A` | 60 |
| bs9 | `CAMPIG_ENABLE_READBACK` | 60 |
| bs10 | `PERIPHERALS` | no clip |
| bs11 | `HDMI_PLUGGED=0` | 30 |
| bs13 | `NFC_RFDET_IDLE` | 60 |

**Only the named switches**, with `PERIPHERALS` split into its parts. The parts are taken from
the machine's `peripherals` property: touchscreen, `bcm4339`, `hdmi-cec`, `audio-io`,
`emount-lens`, the IMU on SIO channel 4, the calibration ROM at `0xF6000000`, and on dual-slot
bodies the second SDHCI.

| run | switches | video samples |
| --- | --- | --- |
| mn1 / mn2 / mn3 | `PL330_DMA PERIPHERALS` / + `HDMI_PLUGGED=0` / + `NFC_RFDET_IDLE` | 30 / 60 / 30 |
| mn4 | `PL330_DMA` | no clip |
| pp1 | `PL330_DMA TOUCHSCREEN` | no clip |
| pp2 | `PL330_DMA BCM4339` | no clip |
| pp3 | `PL330_DMA HDMI_CEC HDMI_PLUGGED=0` | no clip |
| pp4 | `PL330_DMA EMOUNT_LENS=fe50f18` | no clip |
| q1 | `PL330_DMA TOUCHSCREEN BCM4339 HDMI_CEC HDMI_PLUGGED=0 EMOUNT_LENS=fe50f18 AUDIO_IO` | 60 |
| q2 | `PL330_DMA AUDIO_IO` + a drive `a6400-sd2` (second SDHCI) | no clip |
| q3, q3b | `PL330_DMA AUDIO_IO EMOUNT_LENS=fe50f18` | 60, 30 |
| q4 | `PL330_DMA PERIPHERALS` | 60 |
| q5 | `PL330_DMA AUDIO_IO EMOUNT_LENS=selp1650` | 60 |

q3's clip: 1920 × 1080 59.94p H.264, 59 frames decoded with 0 errors (the first sample has a
negative PTS, as in E0823), LPCM 48 kHz stereo 89,280 samples (1.86 s). No run logged a kernel
Oops.

## 3. Diagnosis runs [C]

- **lg0, lg1, lg2, au1.** The `avcam_logger_trace` plugin (E0825), at most 40 lines per
  format, ran with:
  - lg0: `PL330_DMA AUDIO_IO EMOUNT_LENS=fe50f18`, which wrote a clip;
  - lg1: lg0 without the lens, no clip;
  - lg2: lg0 without PL330, `C0001.MP4` of 0 B;
  - au1: lg0 without `AUDIO_IO`, no clip.
- **Without the lens (lg1).**
  - Missing, against lg0: the SDF pin messages other than `MSGID_PIN_GET` (`PIN_CONNECT`,
    `PIN_SEND`, `PIN_DISCONNECT`), every SDF request (`[SDF][RCV]`/`[EXEC]`/`ACK`/`CMP`,
    `SDF_INTRA_ERR_OK`); `[TCUB][RG]` media regeneration; `[RC] ResizeReqRt`;
    and the ADF stop sequence. That sequence is `ProcMsgSetPathSequencerIoy011` `ON_DONE ->
    ZNR_EE(OFF)`, `[AIP][ZNR_EE] SA CloseConfigCb Done` and `[ADF]Idle Start`.
  - Only in lg1: `FW: int_BONOBO_INT_REQ_Handler #%d jitter NG`, `FW: int_BONOBO_start_Handler
    #%d jitter NG` and `FW: int_BONOBO_start_Handler #0 stop`.
  - lg0 also logs the lens interface's own errors (`LIF: [BL][HS]POWER SEQ TIME OUT`, `FORCE
    LENS DETACH`), but its recording completes.
- **Without audio I/O (au1).**
  - Missing, against lg0: `[ADF][ADF][PROC] MIC_DLY_V`, `CALC_EE_DLY_V LIMIT`,
    `ProcPinInfoMgrBase::MonitorYcDelay`, `ProcPinDecoderExtCodec::Finalize()`,
    `MSGID_PIN_SEND` / `PIN_DISCONNECT`, the SDF requests and the ADF stop sequence.
  - Only in au1: the same `int_BONOBO_*` lines as lg1, `FW: HS jump %d %d/%dV`, and
    `[AIP][ZNR_EE][ERR] Ap = 0`.
- **Without PL330 (lg2).**
  - Missing, against lg0 (12 formats): the ADF stop sequence above (`P_DIS_CMP`, `P_R_DIS`,
    the `ZNR_EE` steps, `[AIP]Sa Close`, `[ADF]Idle Start`, `[ADF][AFNR]StopExecAfnr`,
    `[ADF][FACE]StopExecFace`), plus `[ADF]SET_OUTPUT Fifo SendComp`,
    `[ADF]CloseFreeNoiseTableArea` and `[SMP SELECTOR]:[LIF]change default`.
  - The SDF requests run, and the thumbnail is written.
  - [I] The clip stays at 0 B because the stop does not complete.
- **pw1.** It used the minimal set plus a passive plugin that logs I/O accesses in
  `0xF0030000..0xF0031000`, at most 3 per address, PC and direction. The plugin is a scratch
  tool kept in the git-ignored work area, not in this change. In each of the logged
  transfers:
  - `dma330` reads `DBGSTATUS` (`+0xD00`) and sets `INTEN` (`+0x20`) to `0x14`;
  - it writes `+0x004` and `DBGINST1` (`+0xD0C`) with addresses `0x202bf280`/`0x202bf288` or
    `0x202c6ca0`/`0x202c6ca8`, `DBGINST0` (`+0xD08`) = `0x02a20200` and `DBGCMD` (`+0xD04`) = 0;
  - it then reads `INT_EVENT_RIS` (`+0x28`) = 4 and writes `INTCLR` (`+0x2C`) = 4.

  The writing PCs, `0x5f49c124`..`0x5f49f7bc`, all fall in `dma330`, according to
  `/proc/modules` printed on the guest console (run mods1).

## 4. Changes

- `emulators/qemu-a6400/README.md`: the ILCE-7RM4A movie recipe is now the three switches; it
  notes that `PERIPHERALS=1` includes two of them and that `NFC_RFDET_IDLE=1` is needed for
  playback.
- Map: claim C8868 (the minimal set), C8869 (open: what needs the lens and `dma330`).

No emulator model is changed.

## 5. Limits

- One body (ILCE-7RM4A 1.13), one plan, one build. The ILCE-6400 F01 recipe (E0785) was not
  bisected.
- The lens is a model: av-cam logs lens-interface errors with it. Why recording needs a lens
  and audio I/O, and what the `BONOBO` handler waits for, were not examined beyond the logger
  diff.
- Which driver submits the `dma330` transfers, and what the program at `0x202bf280` does,
  were not examined.
- Wall-clock plans: a run that fails only under heavy host load would look like a needed
  switch. Each leave-one-out batch had a control that wrote a clip, and each needed switch
  was confirmed by more than one run that lacks only that switch (PL330: bs6, lg2; lens: bs10,
  q2, lg1; audio: pp4, au1).
