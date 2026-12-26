# Sony ZV-E10 — Live 4K (3840×2160) 12-Bit Bayer RAW @ 23.976 fps over USB 3.0

We built a zero-copy, PL330-free hardware readout path on the **Sony ZV-E10 (`CXD90057` + `IMX284`)** that streams **uncompressed 3840×2160 12-bit RGGB Bayer RAW at 23.976 fps (~398 MB/s)** over USB 3.0 SuperSpeed to a host PC, with live debayered preview and lossless **12-bit CinemaDNG** export.

## Measured Results (`bench_b5_usb.py --overlap --rows 240 --crop 3840x2160 --bounded`)

| Metric | Measured Value |
| --- | --- |
| **Active Resolution** | `3840 × 2160` RGGB Bayer (`16,588,800` bytes/frame) |
| **Cadence / Frame Rate** | **`41.71 ms` median interval (`23.976 fps`)**, `p95 = 41.738 ms` |
| **Integrity (101 frames)** | `101 / 101` unique CRCs, `0` repeated strips, `0` sentinel strips, `0` missing blue rows |
| **ISP0/AIF3 DMA Busy** | `36.76 ms` per frame (`4.81 ms` trigger-to-busy) |
| **USB 3.0 Bulk IN** | `20.29 ms` per frame (`9 × 1,844,224` B single-TRB strips, `21.42 ms` slack) |
| **Bit Depth** | `12-bit` linear-range (`0..4095`, `or_mask = 0xfff`, packed `val << 2` in `u16`) |

---

## 1. Proof of Real 12-Bit RAW Data

Every pixel arrives from `ISP0 AIF3` as `RAW_FORMAT_BAYER12_W0` (`val << 2` in little-endian `uint16`, `0..16380`, step `4`, `(val & 3) == 0` for 100% of samples). Shifting right by 2 (`>> 2`) recovers the native `0..4095` 12-bit code space (`black level ≈ 128 ADU`, `white level = 4095 ADU`).

![12-bit Bayer histograms and quantization step vs photon shot noise](assets/zve10_12bit_histograms.png)

### Measured Code Distribution (`b5-ispcrop-02` & `clip01/dng/frame_000000.dng`)
- **Full dynamic range (`b5-ispcrop-02`, `>> 2`):** `min = 135`, `max = 4095`, **`or_mask = 0xfff`** (all 12 bits active).
- **Shadows (`135..300` ADU):** `161/301` unique codes; `144..300` populates **every single integer step (`Δ = 1 ADU`)**; `135..143` steps by `2` due to the stock `B5_STOCK_LUT` knee near black level.
- **Midtones (`301..1500` ADU):** `831/1200` unique codes (`Δ = 1` up to `~780`, `Δ = 2` up to `~1400`, `Δ = 4` above `~1400`).
- **Highlights (`1501..4095` ADU):** `391/2595` unique codes — piecewise `Δ = 4` (`1503..2047`) and `Δ = 8` (`2048..4095`). This comes from Sony's `Ofmt0` (`0xfc0ad004 = 0x1000`, `0xfc0a7064 = 0x31`) compression-3 / `IifDec8` strategy-2 piecewise companding on the full-width `6080`-px DFE → IIF0 link (used by both `0xb5` 4K movie and `0x1f` still modes, unlike `0x2c` uncompressed on smaller modes), and stays well below theoretical photon shot noise ($\sqrt{N - 128} \approx 37\text{–}63$ ADU) across the entire upper range.
- **Shadow odd/even comb (`133..300` ADU):** `frame_000000.dng` shows `2,206,636` even vs. `6,087,764` odd codes (`B5_STOCK_LUT` + `IifDec8` de-companding introduces an odd-biased rounding asymmetry near black level, with `133..143` stepping by `2` and `144..300` populating every 1-ADU code).
- **Recorded CinemaDNG (`clip01/dng/frame_000000.dng`):** Unpacking the 12-bit big-endian stream (`2 px → 3 bytes`) matches `frames.raw >> 2` bit-for-bit (`133..1390` ADU in the indoor test clip, `4,955,953` shadow samples at `Δ = 1` above `144`).

---

## 2. Hardware Pipeline & Key Breakthroughs

```
IMX284 (mode 0xb5, 6048+32 px @ 23.976 fps)
  └─▶ SLVS-EC RX (0xfc0f0000, 2 ports)
        └─▶ DFE: SGC0/1/2 + Ofmt0 (0xfc0ad004=0x1000) + Ofmt_Mwrap (0xfc0a706c=1) + B5_STOCK_LUT (0xfc0b3000)
              └─▶ IIF0: IifDec8 strategy 2 (0xf3122400) + SGC2/3 (CAMCORE_SYNC_ROUTE_EN @ 0xf3120038 BIT(8))
                    └─▶ ISP0: 0xf3000450 = 0x05ba0b0b  +  B5_ISP_CROP (0x011c..0x04db = 3840 px)
                          └─▶ AIF3 repeat4 (0xf3001600, stride 7680 B, alternating 2 × 48 MiB 0x347 DMM slots)
                                └─▶ DWC3 USB 3.0 Bulk IN (raw_usb3.ko, 9 × 1.84 MB single-TRB strips/frame)
```

### The Four Root-Cause Fixes

1. **12 fps → 24 fps Sync Routing (`CAMCORE_SYNC_ROUTE_EN`):**
   Setting `BIT(8)` at `0xf3120038` routes the camera-core vertical sync directly so `IIF0`/`ISP0` accept every `41.71 ms` period instead of dropping every second frame.
2. **Missing Blue Rows & L/R Tint Step (`B5_STOCK_LUT`):**
   Replaying the stock `0xfc0a5004` / `0xfc0b3000..` linearization LUT writes from `movie_uhd.py` eliminates the alternating zeroed blue rows and left/right pedestal mismatch.
3. **Center Seam & Swapped Halves (`0xf3000450 = 0x05ba0b0b`):**
   In `movie_aif3.h`, the other `ISP0` horizontal window registers had been widened from `~750` groups (`0x02xx`) to `~1520` groups (`0x05xx`), but `0xf3000450` was left at `0x02aa0b0b` (`682` groups, mid-line). That wrapped the horizontal blanking/OB block into the middle of each `6080`-px row (`[Right (2944) | 64 zero | 32 OB | Left (3040)]`). Widening `0xf3000450` to `0x05ba0b0b` moves the 32 OB columns to `0..31` and produces **all `6048` active IMX284 columns contiguously in `[Left | Right]` order (`32..6079`) with zero dead columns and zero center seam**.

![Before and after 0xf3000450 horizontal column profile](assets/zve10_seam_fix.png)

4. **Zero-Copy 3840×2160 @ 24 fps Without PL330 (`B5_ISP_CROP` + Two-Slot Ping-Pong):**
   Because rows are no longer split across a wrap boundary, `ISP0` output windows (`0xf3000430..45c`) can be cropped directly in hardware to `0x011c..0x04db` (`cols 1136..4975` = `3840` px, `AIF3` stride `7680` bytes).
   - `AIF3` repeat4 (`s1r_arm_repeat4_addrs`) alternates between two `0x347` `48 MiB` DMM leases (`0x0b000000` and `0x0e000000`).
   - `raw_usb3.ko` streams the completed slot in `9 × 240`-row (`1.84 MB`, single-TRB, under Windows WinUSB's `2 MiB` per-transfer cap) requests in `20.29 ms`, overlapping cleanly with the next frame's `36.76 ms` `AIF3` DMA.

![Two-slot ping-pong DMA and USB 3.0 overlap timeline](assets/zve10_usb3_timing.png)

---

## 3. Usage: Live Preview, Lossless Recording & CinemaDNG Export

1. Power on the ZV-E10 in **USB Mass Storage** mode on a USB 3.0 port (with WinUSB driver bound for the `RawUSB` interface).
2. Run live `3840×2160 @ 24 fps` preview and record lossless 12-bit RAW (`frames.raw` + `meta.json`):
   ```powershell
   .\.venv\Scripts\python.exe research\device\zve10_ram_boot\preview_rawusb.py --uhd --rows 240 --record .local\rec\clip01
   ```
   Press **`q`** or **`Esc`** to stop recording, flush to disk, and automatically reboot the camera.
3. Export the recorded clip to a **12-bit packed CinemaDNG sequence** (ready for Premiere Pro / DaVinci Resolve / RawTherapee):
   ```powershell
   .\.venv\Scripts\python.exe research\device\zve10_ram_boot\export_dng.py .local\rec\clip01
   ```
   *(Pass `--bits 16` for 16-bit container DNGs instead of 12-bit packed.)*

---

## 4. Credits & Upstream Foundations

This work builds directly on foundational Sony BIONZ X / ZV-E10 reverse-engineering from the open-source community:

- **[AlphaPrism-dev/prism-research](https://github.com/AlphaPrism-dev/prism-research)** (lead developer **ivica00** and contributors): Core `CXD90057` / `IMX284` hardware reverse-engineering (`DFE`, `IIF0`, `ISP0`, `AIF3`, `DMM` `0x347`), `Senser` harness, and `raw_usb3` / `DWC3` USB 3.0 transport foundations.
- **[ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE)**: The `pmca-re` framework, USB/updater shell tooling, and Sony camera reverse-engineering ecosystem.
- **[qn06142/zv-e10-re](https://github.com/qn06142/zv-e10-re)**: ZV-E10 RAM-boot, Stage 1–3 `ISP0`/`IIF0` pipeline verification, `0xf3000450` seam fix, `B5_ISP_CROP` two-slot ping-pong, live USB 3.0 preview/recording, and CinemaDNG export.
- **[nolan2628/ZVE10-Plugin](https://github.com/nolan2628/ZVE10-Plugin) & [ZVE10-Astra-Public](https://github.com/nolan2628/ZVE10-Astra-Public)**: Parallel ZV-E10 `av-cam` modding, UI/Open Gate, and `ZVP-Tool` RAW research.
