# E6700067 - ILCE-6700 simulator: a shot is developed and written as ARW and JPEG, and shots follow each other over the CP's SPI link to Adam

**Date:** 2026-12-25 · **Type:** CP and AP unit models, Darwin timer, CP SPI and DMA models; runs. Continues E6700064.

**With the file setting RAW + JPEG a shot gives a JPEG and an ARW file on the card, playback shows it, and six shots in a
row worked. HEIF gives no file. The development pixel math is a stand-in, not Sony's image pipeline.**

Labels: [O] observed in a run, dump or source; [I] inferred; [A] assumed; [U] unknown.
Run ids name directories under `artifacts/a6700-runs/` (git-ignored). Commits are in the emulators repository.

## 1 Development and JPEG encode

- [O] The CP waits at the end of each development unit (detection jobs, DCVP, CamCore CDET, SPC, MBL, VFX, resize and
  copy engines) and each unit's DMA ports must drop GO at the job end (runs eh-2 to eh-16).
- [O] Run eh-19 (build 285272bb0016, temporary dump): main picture 6192x4128, screennail and thumbnail in CP RAM show
  the test scene.
- [A] The pixels come from the model's own math (quad demosaic, linear tone), not from a decoded image pipeline.
- [O] The CP writes the JPEG header itself from the quantisation table on; the encoder unit adds scan header, scan and
  end marker. Run eh-34 (temporary dump): the three streams decode on the host.
- [O] Landed: c9143dc, c66488d, d320c05 (run eh-40 on d320c05). Review fixes: 56a2f89 (run et-1, same JPEG sizes).

## 2 The file on the card

- [O] av-cam (AP) decodes the main JPEG and encodes it again on the AP's own JPEG units at 0xF3020000 before the
  application records the file. Model `apjpeg`, default on (9ef1a2d).
- [O] Run er-1: a JPEG (6192x4128) and an ARW on the card; both decode on the host.
- [O] After a shot the CP-Darwin exchange had stopped, so MENU, PLAY and power were dead. Darwin waited on a sequencer
  that base timer channel 13 advances from its external input (run er-5). The model now drives that input once per ms
  [A] (6eeaa5a, part of `darwin-shutter`); what drives the pin on the camera is [U]. Run er-6: PLAY shows the new picture.
- [O] Two later faults of a second shot: the right strip's column (fc27d7c) and DCVP ports that kept GO (25ac1fe).
  Run er-14: three shots with PLAY or MENU between them give three file pairs and playback 3/3 to 1/3.

## 3 Shots in quick succession and the SPI link to Adam

- [O static] 0xF101C000 + unit x 0x100 is a DesignWare SPI master (CP), moved by two ARM PL080 at 0xF1058000 and
  0xF1059000; Adam's end is its PL022 at 0x01009000. Model `cp-aspi` with one shared PL080 device (74361fb, 3cf11d6,
  e8f4879).
- [O] On 74361fb quick shots stopped (runs ag-7, ah-6, ah-10): the model's transmit count never reached zero, and the
  PL080 page was modelled twice (lens and SPI), so the completion was never cleared.
- [O] Run fj-3 (0b814b2): three quick shots, playback, power-off; command, reply and a result read complete and Adam
  answers with its own firmware. Run fj-4 (build ac47f31786e0): six shots, playback 6/6 to 4/6, MENU, power-off.
  These changes landed rebased as fd47a9d; **fd47a9d itself has had no co-simulation run.**
- [I] The transfer is a mailbox command, its reply and a result read; what the bytes mean is [U].

## 4 Not working or not modelled

- [O] HEIF: the CP takes the no-encode path, the buffer count stays "1" and no file is written (run er-8). There is
  no HEVC encoder model. A run without the RAW + JPEG setting therefore writes no file.
- [O] The thumbnail's lower 14 lines are not picture (the engine writes 106 of 120 lines). No fix is on main.
- [A] Sensor colour response chosen so that the camera's white balance gives grey (2b30a58, fd47a9d).
