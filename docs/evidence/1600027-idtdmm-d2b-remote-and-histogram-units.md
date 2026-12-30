# E1600027 — `#idtdmm` `D2B`: PC Remote's first buffer, two histogram buffers and one video buffer

- **Date:** 2026-12-30
- **Status:** Full-system QEMU run of the original firmware for two units, offline replay for all four. No camera or
  physical USB.
- **Test:** `tests/test_idtdmm_d2b_remote_and_histogram_units.py` (7 tests).
- **Receipt:** `docs/idtdmm-map/e1600027-live-remote-and-histogram.json`.
- **Inputs:** ILCE-6400 2.00 `av-cam.bin`, `libObj.so`, `libInfraPtpControl.so`, `usbg_stillimage.ko`, `dmm.ko` and
  `DmmConfig.bin`, all from the updater.
- **Follows:** E1600014, E1600019, E1600020 and E2784.

## Result

| Unit | Who requests it | When | Grant (first PA, size) | Seen live |
| --- | --- | --- | --- | --- |
| `0x289` | `libInfraPtpControl.so` `PTPT_open_remote`, through `usbg_stillimage.ko` | a PC Remote session opens | `0x15f15000`, 0x200000 B | yes |
| `0x1dd` | `libObj.so`, ObjRenderer | playback with the histogram display | `0x162daf00`, 0x96000 B | yes |
| `0x32f` | the same function, when its object's field `+0xb8` is 1 | not triggered | `0x3c000000`, 0x3fc000 B | no |
| `0x14b` | `av-cam.bin`, `0x638f5e9e` | not triggered | `0x84000000`, 0x2ffc00 B | no |

- **`0x289`.** `PTPT_open_remote` puts the number in a structure and calls `ioctl` `0xc00ce602`. The driver makes the
  DMM request. E1600019 had described the function's fallback, `0x27e`, but not this first request.
- **`0x1dd` and `0x32f`.** ObjRenderer's own log strings name them `STL_YC_HISTOGRAM` and `STL_YC_1920P_HISTOGRAM`.
  Their sizes fit 640×480 and 1920×1088 pictures at 2 bytes per pixel. The number is stored at `+0x61c`, and the
  field's address is passed to a command object.
- **`0x14b`.** E2784 showed that av-cam's request returns a handle without memory. Opening that handle, with the
  arguments E2791 uses, places one extent.

E1600014 found `0x1dd` at `0x25573c`, where it is only a label. That still holds. The request is made elsewhere, by the
function around `0x24c7de`.

## How the runs were made

- **Machine:** as in E1600020, with the same probes on `dmm.ko`'s request handlers.
- **`0x289`:** `tools.research.qemu_pc_remote_ptp`, which sets PC Remote in the stock menu and runs a PTP session from
  a virtual USB host. All 10 of its checks passed.
- **`0x1dd`:** one still was taken and played back, then DISP was pressed. This was done on the camera screen and,
  with the emulated HDMI cable plugged in, on the TV output. Both used `0x1dd`.

## Assumptions and limits

- **`0x32f` and `0x14b` are not live rows.** What sets `+0xb8` was not found. HDMI alone does not select `0x32f`.
- **libObj and libInfraPtpControl are read, not run.** For the two histogram units the replay sends the fields of the
  live message (E2800's method).
- **Declared, opt-in assumptions:** the receive loop of E1600019 for `0x289`, and E2791's Open arguments for `0x14b`.
- **Emulator, not a camera.** The USB host and the HDMI display are models.

## Shard change

`0x14b` and `0x289` go from `DECOMPILED`, and `0x1dd` and `0x32f` from `LOCATED`, to `SPEC_READY`.
D2B: 491 `SPEC_READY`, 56 `DECOMPILED`, 45 `LOCATED`.
