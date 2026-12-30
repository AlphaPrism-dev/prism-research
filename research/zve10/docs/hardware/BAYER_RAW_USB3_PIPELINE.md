# Sony ZV-E10 Live Bayer RAW over USB 3.0 Pipeline

**Status as of 26 December 2026 · ZV-E10 firmware 2.03 · CXD90057 · USB 3.0 (`raw_usb3.ko`)**

This document describes the end-to-end live Bayer RAW capture and streaming pipeline built for the Sony ZV-E10: from sensor bring-up and DFE/IIF0/ISP0 routing, through DDR double-buffering and overlap scheduling, to zero-copy scatter-gather USB 3.0 bulk streaming (`raw_usb3.ko`) and host WinUSB/OpenCV preview.

---

## 1. End-to-End Architecture

```text
[Host PC: preview_rawusb.py / bench_b5_usb.py]
   │  1) USB Mass Storage -> Sony Senser shell (054c:0d95)
   │     uploads /tmp_bt/bayer_test + /tmp_bt/raw_usb3.ko + /tmp_bt/go.sh
   │  2) DWC3 gadget re-enumerates as WinUSB SuperSpeed (1209:5a30)
   ▼
[Camera Linux (3.0.27_nl-rt106+ ARMv5TE)]
   ├── bayer_test (senser_bayer_runner.c + movie_aif3.h + mode1_aif3.h)
   │     • Boots/wakes sensor & DFE/IIF0/ISP0 hardware via /dev/mem
   │     • Allocates two contiguous 48 MiB DDR buffers via Sony DMM (type 0x347)
   │     • Arms ISP0 AIF3 (0xf3002380) repeat4 DMA (6080 × 2162 × 16-bit W0)
   │     • Submits 24-row strips via ioctl(RAW_IOC_QUEUE_FRAME) as DMA progresses
   │
   └── raw_usb3.ko (research/firmware/dwc3_raw_usb3/raw_usb3.c)
         • Replaces Mass Storage gadget with custom SS WinUSB bulk IN endpoint (0x81)
         • Maps each strip's 64-byte raw_usb3_wire_hdr + N<=26 physical DDR extents
           directly into DWC3 scatter-gather TRBs (zero CPU copy)
   │
   ▼  USB 3.0 SuperSpeed Bulk IN (EP 0x81, 1024 B maxpacket, bMaxBurst = 15)
[Host Receiver: WinUSB -> preview_rawusb.py]
   • Reassembles 75 strips/frame (3200×1800) or 144 strips/frame (3840×2160)
   • Unpacks 12-bit-in-bits[13:2] Bayer words, demosaics RGGB, displays live preview
```

Two sensor profiles are supported in the USB3 toolchain:
- **Mode 1 (`sa-usb3`):** `2016 × 574` active W0 raster (`4032 B` stride), `29.97 fps`.
- **Mode `0xB5` (`b5-overlap` / `--uhd`, primary target):** `6080 × 2162` AIF3 transport envelope (`12160 B` stride), targeting **`23.976 fps`** (`24000/1001`, `41.708 ms` period), streamed zero-copy at **`3200 × 1800` @ `23.986 fps`**.

---

## 2. Launch Sequence (Senser -> DWC3 WinUSB)

Host entry points ([preview_rawusb.py](../../research/device/zve10_ram_boot/preview_rawusb.py), [bench_b5_usb.py](../../research/device/zve10_ram_boot/bench_b5_usb.py), [stream_bayer_usb3.py](../../research/device/zve10_ram_boot/stream_bayer_usb3.py)) automate deployment without persistent flash modifications:

1. **Preflight & Build:** `test_bayer_senser.py:build_runner()` cross-compiles `/tmp_bt/bayer_test` from `senser_bayer_runner.c` (with `-DB5_W=... -DB5_H=...`, optional `-DB5_ROWS=...`, `-DB5_BOUNDED`, `-DB5_STOCK_*`), and `ensure_kernel_module()` compiles `/tmp_bt/raw_usb3.ko` with `-DRAW_CAPTURE_ONLY`.
2. **Senser Upload:** Opens Sony Mass Storage device (`054C:0D95`), enters Sony's Senser shell, writes `/tmp_bt/bayer_test`, `/tmp_bt/raw_usb3.ko`, and `/tmp_bt/go.sh`.
3. **USB Role Switch:** `/tmp_bt/go.sh` unloads `raw_usb3` / `raw_uvc`, `insmod`s `/tmp_bt/raw_usb3.ko`, creates `/tmp_bt/raw_usb3` from `/sys/class/misc/raw_usb3/dev`, sleeps `7 s` for DWC3 disconnect/reconnect to complete on Windows/WinUSB (`1209:5A30`), and launches `/tmp_bt/bayer_test b5-overlap`.

Because `av-cam` and Sony's imaging daemons are not driving `ISP0 AIF3` cleanly after Senser takeover, bounded runs (`--bounded`) finish with `sync; /bin/busybox reboot -f` to return the camera cleanly to stock Mass Storage mode.

---

## 3. On-Camera Hardware Bring-Up (`senser_bayer_runner.c` + `movie_aif3.h`)

`b5_single()` executes the `0xB5` capture path under Senser Linux using `/dev/mem` and Sony's `DmmCh::allocNew` DMM allocator:

### 3.1 Memory & Safety Guards
- Verifies `ISP0` / `DFE` idle state (`0xf3000400`, `0xf3000410`, `0xf3003300`, `0xfc0a3300`, `0xfc0a1410`, `ISP0_AIF3_BASE`) and checks the refresh/state guard at PA `0x043d6c7c < 3`.
- Uses the primary `48 MiB` (`0x03000000`) contiguous DMM `0x347` allocation (`mode1_dma_pa`) plus a second `48 MiB` contiguous DMM `0x347` allocation (`b5_slot2_open()`, `b5_slot2_pa`) for dual-slot pipelining, filling sentinel `UINT32_MAX` words before and after `B5_BYTES` (`26,289,920 B`) to detect overruns.

### 3.2 Sensor, SyncSeq & Receiver Bring-Up
- Clears PSAVE (`dd68=0`), runs DFE mailbox handshake (`0xfc098808 = 0x003c0006`, `0xfc098908 = 0x00020000`), configures DFE PLL/PHY, Phase-1 clocks, `SyncSeq` (`0xfc0800f4 = 0x00012ac8`), `SGC0` (`0xfc0a1110 = 0x00010001`), and Mode `0xB5` sensor SPI tables (`b5_spi_0/1/2` in `b5_link.h`, logical active rect `4896 × 2760`, `24000/1001`, `VDNum = 2`).
- Waits for 8 consecutive `B5 VD` lock interrupts (`~41.7 ms` spacing).

### 3.3 DFE, `IifDec8`, `IIF0`, and `ISP0` Configuration
1. **DFE Setup (`b5_windows` + optional stock tables):**
   - Programs `SGC1`/`SGC2`/`SGC3` (`0xfc0a12xx/13xx/14xx`), `Mwrap` (`0xfc0a701c = 0x02f8` = `760` 4-px groups = `3040` px; `0xfc0a7068 = 0x17c0` = `6080` px; `0xfc0a7018 = 0x0020cba0`), `FOPD` (`0xfc0ad6xx`), and crossbar registers (`0xfc0a0150..018c`).
   - With `--stock-dfe` (`B5_STOCK_AIF4`, `B5_STOCK_ZPD`, `B5_STOCK_LUT`), also programs `b5_aif4_writes` (`0xfc0a0000` / `0xfc0ac000`), `b5_zpd_writes` (`0xfc098xxx` / `0xfc0991xx`), and `b5_lut_writes` (`0xfc0b0000..0xfc0b6208` + `0xfc0a5004`).
2. **`IIF0` & `IifDec8` Decoder (`b5_dec` + `b5_window()`):**
   - Enables `IifDec8` strategy 2 (`0xf3122004 = 1`, `0xf3122418 = 0x05ef0b09`, `0xf312241c = 0x05ef`, i.e., `1520` groups = `6080` px wide × `sv = 2825`).
   - Overrides `sa_config` window registers (`b5_window()` in `movie_aif3.h`) so `IIF0` (`0xf31203xx/04xx`) and `ISP0 CamHead` (`0xf30004xx`) pass all `1520` 4-pixel groups (`6080` px, `0x5ef`) rather than stock Mode 1 or stock `b5_pipe` sub-crops.
3. **`ISP0 AIF3` DMA (`0xf3002380`):**
   - Armed in `repeat4` ring mode via `s1r_arm_repeat4_addrs(slot_pa[0], slot_pa[1], slot_pa[0], slot_pa[1], 12160, 2161)` (`12160` bytes/row, `LOOP0 = 2161` -> `2162` rows = `26,289,920` bytes/frame).

---

## 4. Transport Buffer Layout & Bayer Line Wrapping

Each `6080 × 2162` little-endian `uint16_t` (`W0`, 12-bit sample in bits `[13:2]`) frame landed in DDR by `ISP0 AIF3` is split horizontally into two halves with blanking/OB in the middle:

| Column Range (Pixels) | Width | Contents |
|---|---:|---|
| `0 .. 2943` | `2944` | Right half of image (`736` groups) |
| `2944 .. 3007` | `64` | Zero blanking (`16` groups) |
| `3008 .. 3039` | `32` | Optical Black (`~506–508` ADU, `8` groups) |
| `3040 .. 6079` | `3040` | Left half of image (`760` groups) |

**Half-line memory wrap property:**  
The Left half (`3040..6079`) of logical output row `y` is written in transport row `y + 1`, while its matching Right half (`0..2943`) is written in transport row `y + 2`. Because `row y+1 [3040..6079]` ends at byte `(y+2) * 12160`, `row y+2 [0..2943]` immediately follows it in contiguous physical DDR!

Therefore, reading a single linear span of `B5_W * 2` bytes starting at:
```c
phys_addr = dma_pa + (1 + row) * 12160U + (4160U + B5_XOFF) * 2U;
```
with `B5_XOFF = (3840 - B5_W) / 2` and `B5_YOFF = (2160 - B5_H) / 2` produces a centered `B5_W × B5_H` crop (`4160` starts `1920` pixels left of `6080` for `3840`, or `4480` for `3200`) with **zero per-row memory copies** and **aligned `RGGB` Bayer phase** across the `6079 | 0` center wrap.

---

## 5. Timing, Cadence, and Overlap Streaming (`b5_overlap`)

### 5.1 Resolving 12 fps vs 24 fps: The 1-Bit `0xf3120038` Fix + `b5_overlap`
- **Root cause & 1-bit hardware fix:** In Mode `0xB5`, `SGC0` and the DFE receiver produce every frame at **`41.708 ms`** (`23.976 fps`, `83,416` ticks @ `2 MHz`), but without `IIF0`'s sync-route enable bit, `IIF0`/`ISP0` skipped every second period (`83.413 ms` = `11.988 fps`, `24/48` periods in HS3). Hardware bisection proved it was a single bit in **`CAMCORE_SYNC_ROUTE(SGC1_TOP_BASE)` (`0xf3120038`)**: setting **`BIT(8)` (`CAMCORE_SYNC_ROUTE_EN` = `0x00000100U`)** unlocked all consecutive periods:
  - `b5-hs3-arb-sgc-01`: `HS completed=24`, `dt=166800` (`11.988 fps`)
  - `b5-hs3-bisect-3120038` (`0xf3120038 = 0x100` alone): **`HS completed=47`, `dt=83416` (`23.976 fps`)**
  - `b5-hs3-bisect-3000038` (`0xf3000038 = 0x100` alone): `HS completed=24`, `dt=166825` (`11.988 fps`)
  - `b5-hs3-baked-01` (baked into [movie_aif3.h](../../research/device/zve10_ram_boot/movie_aif3.h#L433-L434)): **`HS completed=47`, `dt=83414` (`23.976 fps`)**
- **Overlap streaming (`b5_overlap`) across two DDR slots:** To sustain `23.976 fps` over USB without stalling `AIF3` while waiting for USB completion, `b5_overlap` allocates two DMM DDR slots (`slot_pa[0]`, `slot_pa[1]`), keeps `repeat4` and request gates continuously armed (`keep_gates = 1` except on the final bounded frame), re-arms `b5_submit_upstream()` (`DFE_LNKSGC_BOF = 0`, `0xfc0ad610/1410/1310/1210 = 1`), and runs `b5_pump_dual()` concurrently inside the DMA wait loop:
  - As soon as `AIF3` cursor offset `off` passes `(34 + B5_YOFF) * 12160U`, `movie_aif3.h` begins queuing `B5_ROWS`-row USB strips (`limit = (off - (34 + B5_YOFF)*12160) / (B5_ROWS * 12160)`) from the currently filling slot (`cur_pa`), while draining any remaining strips of the previous slot (`prev_pa`) in parallel.
  - Because `AIF3` writes sequentially down the `2162`-row raster while `USB` reads behind the write frontier on strips already written (`~34`-row lead guard), DMA never overtakes USB reads and USB transfers finish within `~2–3 ms` of `AIF3` `EOF`.

### 5.2 Why Full `3840×2160` Required Packing vs Why `3200×1800` Runs Zero-Copy
`raw_usb3.ko` enforces `RAW_MAX_EXTENTS = 26` per `raw_usb3_frame_desc` (plus 1 extent for the 64-byte `raw_usb3_wire_hdr`, fitting within `RAW_SG_MAX_TRBS = 30`).
- At **`3840 × 2160`** (`16,588,800 B/frame`, `~397.8 MB/s` @ `23.976 fps`), `15`-row strips require `144` USB transfers/frame (`~3.45` ms overhead + sustained near-link-saturation throughput). Attempting `PL330` DMA controller packing (`b5_pl330_*` in `movie_aif3.h`) to coalesce lines into larger contiguous transfers suffered DDR bus contention / USB3 abort interactions with live `AIF3` + `DWC3`.
- Switching to a centered **`3200 × 1800`** 16:9 crop (`B5_W = 3200`, `B5_H = 1800`, `6400 B/line`, **`11,520,000 B/frame`**, `~276.3 MB/s` @ `23.976 fps`) with **`B5_ROWS = 24`** requires **`75` strips/frame** (`24 <= 26` extents/strip) with **zero CPU or PL330 copying**.

---

## 6. USB 3.0 Kernel Module & Wire Protocol (`raw_usb3.ko`)

Implemented in [raw_usb3.c](../../research/firmware/dwc3_raw_usb3/raw_usb3.c):
- **USB Enumeration:** `VID = 0x1209`, `PID = 0x5A30`, `bcdUSB = 0x0300`, `bMaxPacketSize0 = 512`, `EP 0x81` Bulk IN (`wMaxPacketSize = 1024`, SS Companion `bMaxBurst = 15` -> 16 packets/burst). Includes MS OS 1.0 `0xEE` string + Extended Compat ID (`WINUSB`) so Windows auto-binds WinUSB without manual `.inf` installation.
- **Zero-Copy Scatter-Gather Engine (`MODE_SG_FRAMES`):**
  - `4` hardware `usb_request` slots (`RAW_SG_HW_SLOTS = 4`), `30` scatterlist TRBs per slot (`RAW_SG_MAX_TRBS = 30`), `16`-entry software queue (`RAW_SG_SW_SLOTS = 16`), and `16`-entry completion ring (`RAW_SG_DONE_SLOTS = 16`).
  - `ioctl(fd, RAW_IOC_QUEUE_FRAME, &desc)` validates `n_extents <= 26` and physical DDR bounds (`dcf_prefix_extent`), prepends a DMA-coherent `64`-byte `raw_usb3_wire_hdr`, maps all row extents directly into `usb_request->sg` (bypassing `dma_map_sg`), and calls `usb_ep_queue(g_ep_in, req, GFP_ATOMIC)`.
  - `ioctl(fd, RAW_IOC_WAIT_DONE, &w)` returns completion `{uid, frame_id, bytes_sent, status}` so `b5_pump_dual()` tracks exact per-strip ownership.

### Wire Header (`struct raw_usb3_wire_hdr`, 64 bytes)
| Field | Type | Description |
|---|---|---|
| `magic` | `u32` | `0x33425355` (`'USB3'`) |
| `header_bytes` | `u32` | `64` |
| `uid` | `u64` | Monotonic strip ID (`B5_PARTS * frame_id + strip + 1`) |
| `timestamp_ns` | `u64` | Kernel `sched_clock()` timestamp when mapped to HW slot |
| `frame_id` | `u32` | Capture frame index |
| `payload_len` | `u32` | Strip payload bytes (`3200 * 24 * 2 = 153,600 B`) |
| `width`, `height` | `u16, u16` | Strip dimensions (`3200 × 24`) |
| `format` | `u16` | `5` (`RAW_FORMAT_BAYER12_W0`) |
| `flags` | `u16` | `(strip_index << 1)` plus `RAW_FLAG_ZLP` bit when `(total_wire % mps) == 0` |
| `n_extents` | `u32` | Scatter-gather extent count (`24`) |
| `first_phys` | `u32` | First physical DDR extent address (`desc->ext[0].phys_addr`) |
| `reserved[4]` | `u32[4]` | `reserved[2]` holds `((wait_us) << 16) \| (busy_us)` on final strip (`queued == B5_PARTS - 1`) |

---

## 7. Host Receiver & Live Preview (`preview_rawusb.py` / `bench_b5_usb.py`)

- **WinUSB Reader (`_usb_frames`):** Opens `VID_1209&PID_5A30` via [host_winusb_bench.py](../../research/firmware/dwc3_raw_usb3/host_winusb_bench.py) (`winusb.dll`, `WinUsb_SetPipePolicy(..., RAW_IO, ...)` on `PIPE_ID = 0x81`), keeps overlapped `WinUsb_ReadPipe` requests in flight matching strip transfer size (`64 + B5_ROWS * B5_W * 2`), parses the `64`-byte header (`0x33425355`), and assembles complete frames.
- **Debayer & Display (`render()`):** For UHD (`uhd=True`), reshapes `uint16` little-endian `W0` strips into `2 × 2` Bayer cells (`B = cells[:, 1, :, 1]`, `G = averaged greens`, `R = cells[:, 0, :, 0]`) and resizes to `960`-px display width; for Mode 1 (`2016 × 574`), demosaics `words[:, 2:1998]` via `cv2.demosaicing(..., cv2.COLOR_BayerRGGB2BGR)`. Shifts pixels `>> 2` to 12-bit, then applies a 4096-entry LUT (black subtraction `128`, adaptive `99.5`th-percentile white scaling, channel gains `2.13, 1.0, 2.66`, gamma `0.45`) and displays via OpenCV (`preview_rawusb.py --uhd --rows 24 --crop 3200x1800`).

---

## 8. Measured Benchmarks & Current Status

### Verified Live Streaming Performance (`3200 × 1800`)
From `bench_b5_usb.py --overlap --rows 24 --crop 3200x1800 --bounded`:
- **Frames captured:** `101 / 101` frames, **`101` unique CRCs**
- **Measured cadence:** **`23.986 fps`** (median interval `41.7045 ms`, p95 `43.282 ms`, max `63.350 ms`)
- **In-frame timing:** DMA busy `36.77 ms`, strip submission `38.82 ms`, last-strip-to-next-frame `2.84 ms`
- **Integrity:** `0` repeated strips, `0` sentinel strips, `0` long gaps, clean shutdown/reboot

### Known Image Issues & Current Investigation State
1. **Missing Blue Rows & L/R Brightness Step (Root-caused & verified in `b5-frame`):**
   - *Symptom:* Without DFE stock tables, live frames exhibit `37–44` completely zeroed blue rows, a `mod 4` blue column oscillation, and a `6–21%` brightness/color step across `col 6079 | col 0`.
   - *Fix verified:* Running with `--stock-dfe` ([b5-stockdfe-01](../../.local/out/b5-stockdfe-01/b5.raw) and [b5-x0-01](../../.local/out/b5-x0-01/b5.raw)) eliminates **all** zeroed pixels (`0` exact zero pixels across the entire `3840 × 2160` active area) and matches left/right channel intensities within `~0.4%` (`1038.4 / 1372.5` vs `1043.9 / 1378.5` ADU at `6079 | 0`).
   - *Remaining work:* Narrow down the minimal subset (`B5_STOCK_LUT` vs `B5_STOCK_AIF4` / `B5_STOCK_ZPD`), wire it into live USB3 streaming (`movie_aif3.h` / `preview_rawusb.py` / `bench_b5_usb.py`), and verify `0` missing rows at `24 fps`.

2. **Center Seam Horizontal Gap at `x = width / 2` (`col 6079 | col 0`):**
   - *Symptom:* Sloped/diagonal objects crossing the center column (`6079 | 0`) jump horizontally, while horizontal edges (`0 px` vertical offset on horizontal bar `y = 245–246`) and Bayer phases (`row y+1 | row y+2`) align cleanly. Estimated missing horizontal span at `6079 | 0` is `~60–104` raw pixels (note `3040 - 2944 = 96` px = `64` zero px + `32` OB px at `2944..3039`).
   - *Probe result (`b5-x0-01`):* Overriding `IIF3 X_START` (`0xf3120438 = 0x00000032` instead of `0x00080032`) did **not** shift `2944..3039` or remove the seam discontinuity, localizing the split/blanking gap upstream of `IIF3` (in `DFE` / `Mwrap` / `IifDec8`, e.g., `0xfc0a1450 = 0x00080030`, `0xfc0a1d48 = 0x05ef0008`, `0xfc0a701c = 0x02f8`, `0xfc0a7068 = 0x17c0`, or `0xf312035c` vs stock `b5_pipe`).
