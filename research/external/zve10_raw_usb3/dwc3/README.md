# Bare-Metal DWC3 USB 3.0 & UVC Throughput Harness (`raw_usb3` / `raw_uvc`)

Minimal out-of-tree Linux 3.0.27 (`3.0.27_nl-rt106+`) kernel modules loaded strictly into RAM (`/tmp/*.ko`) to bypass Sony's stock `usbg_video` / `libcomposite` pipeline and measure the actual hardware SuperSpeed ceiling of the ZV-E10 DWC3 (`0xf0200000`) link and host UVC drivers.

## Verified Hardware Results (12 December 2026, ZV-E10 fw 2.03)

### 1. Pure Bulk IN WinUSB (`raw_usb3.c`, `VID_1209&PID_5A30`)
Device pool: `16 x 64 KB` lowmem buffers, `DEPCFG0.BurstSize = 15` (`bMaxBurst = 15`), `GSBUSCFG0 = 0x0000000f`, `GSBUSCFG1 = 0x00000f00`, `GTXFIFOSIZ(1) = 0x00420700`.

| Configuration | Payload Read | Measured Throughput |
| --- | --- | --- |
| Normal `usb_gadget_map_request` (`fast_queue=0`) | `718.0 MiB` in `3.004s` | `239.05 MiB/s` (`250.66 MB/s`) |
| Zero-cache-flush `fast_ep_queue` (`fast_queue=1`, `8 x 1 MiB` URBs) | `1223.0 MiB` in `3.002s` | `407.45 MiB/s` (`427.24 MB/s`) |
| `fast_ep_queue` (`8 x 2 MiB` URBs) | `1224.0 MiB` in `3.003s` | `407.54 MiB/s` (`427.34 MB/s`) |
| `GTXTHRCFG` sweep (`0x21100000`, `0x24100000`, `0x28100000`) | `1224.0 MiB` in `3.004s` | `427.09–427.30 MB/s` |

### 2. Live UVC 1.1 Bulk VideoStreaming (`raw_uvc.c`, `VID_1209&PID_5A31` `RawUVC30`)
Uses `scatterlist` (`req->sg`, `12 B` static UVC header + `8 x 57,600 B` `order:4` buffers = `460,812 B` per UVC payload, `3` in-flight URBs / `27` TRBs) with `fast_ep_queue` and `GTXTHRCFG = 0x24100000`.

| Windows Backend / Mode | Measured Frames | Measured Wire YUY2 Throughput |
| --- | --- | --- |
| OpenCV `CAP_DSHOW` (`1280x720`, BGR24 decode) | `1171` in `5.003s` (`234.08 fps`) | `411.47 MiB/s` (`431.46 MB/s`) |
| OpenCV `CAP_DSHOW` (`1920x1080`, BGR24 decode) | `521` in `5.002s` (`104.15 fps`) | `411.91 MiB/s` (`431.92 MB/s`) |
| OpenCV `CAP_MSMF` (`1280x720`, `CONVERT_RGB=0`) | `1173` in `5.003s` (`234.45 fps`) | `412.12 MiB/s` (`432.14 MB/s`) |
| OpenCV `CAP_MSMF` (`1920x1080`, `CONVERT_RGB=0`) | `522` in `5.002s` (`104.36 fps`) | `412.76 MiB/s` (`432.81 MB/s`) |

## Key Kernel / DWC3 Constraints Discovered
- **`usb_gadget_map_request` (`0x602b96c4`)** asserts `virt_addr_valid(req->buf)` (`__kmalloc` lowmem only; `dma_alloc_coherent` triggers `BUG()`) and cleans the full L1/L2 cache per URB via `v7_dma_clean_range` (`~176 MB/s` CPU cost at USB 3 rates).
- **Direct gadget switch (`raw_switch_thread`):** calling `dwc3_gadget_pullup(0)` disables EP0 (`eps[0]`/`eps[1]`) while `pullup(1)` restarts `RUN_STOP` without re-arming `ep0_out_start`. Toggling `dwc3_gadget_run_stop` (`0x602b2df4`), waiting `900 ms`, clearing `DCFG.DEVADDR`, resetting `gadget->state`/`ep0state`, and re-arming `dwc3_ep0_out_start` (`0x602b6eb4`) enumerates cleanly at SuperSpeed without disturbing PHY clocks.
- **`fast_ep_queue`:** after initial mapping, `dep->dwc` sits at `*(u8 **)(dep + 0x48)` and `dwc->lock` at `dwc + 0x70`. For `scatterlist` payloads, `dwc3_prepare_trbs` handles `req->sg` (`sizeof(struct scatterlist) == 16`) across `order:4` buffers so Windows `usbvideo.sys` receives `460,812 B` transfers instead of `57 KB` fragments.

## Build (ARM cross-compiler)
```powershell
arm-none-eabi-gcc -marm -march=armv5te -mfloat-abi=soft -fno-common -fno-builtin -fno-stack-protector -fno-unwind-tables -fno-asynchronous-unwind-tables -O2 -Wall -Wextra -Werror -c raw_usb3.c -o raw_usb3.ko
arm-none-eabi-gcc -marm -march=armv5te -mfloat-abi=soft -fno-common -fno-builtin -fno-stack-protector -fno-unwind-tables -fno-asynchronous-unwind-tables -O2 -Wall -Wextra -Werror -c raw_uvc.c -o raw_uvc.ko
```

Connect the ZV-E10 in Mass Storage (`054c:0d95`) with WinUSB/libusb0 drivers installed (plus WinUSB for `VID_1209&PID_5A30` on `raw_usb3`), then run:
```powershell
python run_raw_usb3.py
# or (from a fresh Mass Storage boot):
python run_raw_uvc.py
```

## PC Only RAW capture

Build the composite capture variant for use with `PcRawTraceV2.mod`. It uses
the camera's RAW frame extents and skips the synthetic benchmark buffer pool.
Run these commands from this directory:

```powershell
arm-none-eabi-gcc -marm -march=armv5te -mfloat-abi=soft -fno-common -fno-builtin -fno-stack-protector -fno-unwind-tables -fno-asynchronous-unwind-tables -O2 -Wall -Wextra -Werror -DRAW_COMPOSITE -DRAW_CAPTURE_ONLY -c raw_usb3.c -o raw_usb3_capture.ko
python run_raw_usb3.py --capture-only
python capture_arw_usb3.py --composite --read-depth 8 --burst 64 --burst-idle 10 --output-dir /path/to/captures
```

Load the driver in Mass Storage mode. Enable just **PC RAW Trace v2** in
Mod Manager, set **Still Img. Save Dest.** to **PC Only**, and reconnect in
PC Remote mode. The driver is staged under `/tmp_bt`. Wait for pipe `0x84`
to connect before shooting. Use full-size RAW only for this path.
