# E2800001 — DSC-ZV1 (ZV-1) 2.01: offline firmware profile, UVC module hashes, and host-observed USB identities

Date: 2027-01-01. Two halves:

- **Offline:** Sony's official Windows updater `Update_DSCZV1V201.exe`, unpacked as data only
  (never executed) on a NixOS Linux host.
- **Physical, host-side read-only:** A physical Sony DSC-ZV1 running firmware `2.01`,
  connected over USB to the NixOS host and enumerated with `lsusb` across normal USB modes.

No Sony vendor command was sent, no driver was replaced, no mode switch was initiated by the
host, no debugger was installed, and nothing was written to the camera, its SD card, or its
internal flash. No `/proc`, `/dev/mem`, or partition read inside the camera took place.

## 0. What changes, in one paragraph

The Sony **DSC-ZV1 (ZV-1)** gains a registered `STATUS_REFERENCE` `TargetProfile` (`dsc_zv1`)
in `src/a6400/targets/`. Offline unpacking of `Update_DSCZV1V201.exe` (`6b32c867…8e243`,
matching [E0477](0477-bionz-x-platform-map-13-updaters.md)) confirms `crypterName: CXD90045`,
updater model ID `0x91020014`, firmware version `2.01`, rootfs `version.txt`
`29114_04.2021031701`, kernel vermagic `3.0.27_nl-rt106+ SMP preempt mod_unload ARMv7`,
ten decoded kernel `kallsyms` addresses (matching [E0480](0480-ten-bodies-gain-kernel-symbols-offline.md)),
and SHA-256 hashes for the stock UVC/USB module chain (`usbg_video.ko`, `usbg_audio.ko`,
`libInfraStreamingUsb.so`, `libInfraUsbCmn.so`, `devno.ko`). Host-side `lsusb` observations on
a physical ZV-1 running `2.01` pin four mode-labelled USB PIDs under VID `0x054C`:
Mass Storage `0x0C1A`, MTP `0x0C1B`, PC Remote `0x0C44`, and USB Streaming `0x0DE4`, plus
`054C:0830` (USB Bus-powered Device) and `054C:0C19` (default/unlabelled mode, also listed in
`config.yaml`'s `normalUsbDescriptors`).

## 1. Offline inputs and hashes

| file | bytes | SHA-256 |
| --- | ---: | --- |
| `Update_DSCZV1V201.exe` | 339,546,088 | `6b32c86707be1dccdd04c52633327e971ce86413165f02fe39ceff0070e8e243` |
| `Update_DSCZV1V201.ufu` (`0xae9d0..0x13b89788`) | 330,149,304 | extracted via `tools.research.sony_updater_payload` |
| `nflasha3_unpacked/vmlinux.bin` | 4,117,632 | `af6d4e97ecb663f3d52f8ee8cae0f799c9e14783b64c786604917f83edae0bc2` |
| `nflasha3_unpacked/av-cam.bin` | 17,410,440 | `48db9510ba1ae2e21b68b2db932755de1e6b83c47f6be084e18eddacd85912aa` |
| `nflasha15_unpacked/lib/libmpr.so` | 13,016,964 | `9560859c777b2e238e3b86c5d84e5edb2be8c3e17222e84a9d5a7a90e2ec4be9` |
| `nflasha7_unpacked/version.txt` (`29114_04.2021031701`) | 19 | `c3830f030909a8d43b18b6c9e80618f1610ad680ff0733cf491e2b74110a7ff2` |
| `nflasha15_unpacked/kmod/usbg_video.ko` | 20,680 | `fa9405dcc0b4165f1a8460271f16058f9f190ac722870dffb82ec0e81fc54ff8` |
| `nflasha15_unpacked/kmod/usbg_audio.ko` | 20,468 | `18e182ac6aa9992f73738fcee8b2de70222aba6e7ac1270c1c3e3e69aeb45939` |
| `nflasha15_unpacked/lib/libInfraStreamingUsb.so` | 52,424 | `bd883ca8fe72930072fbc04570008732c33b351cda9f1f15e469e3a2b824c0cb` |
| `nflasha15_unpacked/lib/libInfraUsbCmn.so` | 93,816 | `159f5a8931f19fa46c97fc65a29c92043a1c26c938c4dd3ceee9f4a81d8adbc2` |
| `nflasha7_unpacked/kmod/devno.ko` (also in `initrd.img`) | 4,368 | `df6eecc5e3a8dd9ac8655e406e7b2f676b3c707a56bf53786f8007fc2876627b` |

### Commands run

```bash
python -m tools.research.sony_updater_payload tmp/Update_DSCZV1V201.exe artifacts/analysis/zv1-201/payload
python fwtool.py/fwtool.py unpack -f artifacts/analysis/zv1-201/payload/Update_DSCZV1V201.ufu -o artifacts/analysis/zv1-201/unpacked
python -m tools.research.scaffold_target --target-id dsc_zv1 --model-name "Sony DSC-ZV1 (ZV-1)" --firmware-version 2.01 --vmlinux artifacts/analysis/zv1-201/unpacked/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/vmlinux.bin
```

### Decoded kernel `kallsyms` (`vmlinux.bin` `af6d4e97…`)

| symbol | address |
| --- | --- |
| `do_PrefetchAbort` | `0x601085EC` |
| `ret_to_user` | `0x6010DF34` |
| `do_page_fault` | `0x60116D94` |
| `usb_gadgetcore_unregister_driver` | `0x602BC730` |
| `usb_gadgetcore_register_driver` | `0x602BC7E0` |
| `usb_gadgetcore_ioctl` | `0x602BCA2C` |
| `setup_req` | `0x602BD70C` |
| `make_config_desc` | `0x602BFF38` |
| `usb_gcw_start` | `0x602C1B80` |
| `usb_gcw_stop` | `0x602C1BBC` |

All six USB gadget-core symbols match [E0480](0480-ten-bodies-gain-kernel-symbols-offline.md)
verbatim. `usbg_video.ko` (`fa9405dc…`, 20,680 B) and `usbg_audio.ko` (`18e182ac…`, 20,468 B)
match [E0479](0479-uvc-is-a-module-package-delta.md) verbatim. `av-cam.bin` (`48db9510…`)
matches [E0863](0863-spica-irq74-ccnr-isr-ycpin-and-4k-tap-runtime-trace.md) verbatim.

## 2. Physical host-side read-only USB observations (firmware 2.01)

Captured via `lsusb` on NixOS with the camera switched manually through its stock USB modes:

| camera mode | `lsusb` line | VID:PID | tier |
| --- | --- | --- | --- |
| Mass Storage | `Bus 001 Device 034: ID 054c:0c1a Sony Corp. ZV-1` | `054C:0C1A` | `observed` (also in `config.yaml` `normalUsbDescriptors`) |
| MTP | `Bus 001 Device 036: ID 054c:0c1b Sony Corp. ZV-1` | `054C:0C1B` | `observed` |
| PC Remote | `Bus 001 Device 039: ID 054c:0c44 Sony Corp. ZV-1` | `054C:0C44` | `observed` |
| USB Streaming | `Bus 001 Device 038: ID 054c:0de4 Sony Corp. ZV-1` | `054C:0DE4` | `observed` |
| Unlabelled initial connect | `Bus 001 Device 030: ID 054c:0c19 Sony Corp. ZV-1` | `054C:0C19` | `observed` (also in `config.yaml` `normalUsbDescriptors`; mode label not pinned) |
| USB Bus-powered | `Bus 001 Device 029: ID 054c:0830 Sony Corp. USB Bus-powered Device` | `054C:0830` | `observed` |

### 2.1 Verbose `lsusb -v` descriptor summary (`bcdDevice = 0x0200`)

Both `054C:0C1A` (Mass Storage) and `054C:0DE4` (USB Streaming) report USB 2.00 High Speed
(480 Mbps), `bcdDevice = 0x0200` (`2.00`), `iManufacturer = "Sony"`, `iProduct = "ZV-1"`,
Bus Powered (`500 mA`), `bMaxPacketSize0 = 64` (device serial number omitted):

- **Mass Storage (`054C:0C1A`):** 1 interface (`bInterfaceClass = 8` Mass Storage,
  `bInterfaceSubClass = 6` SCSI, `bInterfaceProtocol = 80` Bulk-Only), `EP 0x81 IN` (Bulk, 512 B)
  and `EP 0x02 OUT` (Bulk, 512 B).
- **USB Streaming (`054C:0DE4`):** 4 interfaces across two IADs (`EF/02/01`):
  - **UVC 1.00 (Interfaces 0–1):** 48 MHz clock, 1 format (`FORMAT_MJPEG`, fixed-size samples),
    1 frame (`1280×720`, `dwFrameInterval = 333333` [30.00 fps], `dwMaxVideoFrameBufferSize = 14,745,600`),
    BT.709 primaries/transfer + SMPTE 170M matrix, **Bulk** `EP 0x81 IN` (`512 B`).
  - **UAC 1.00 (Interfaces 2–3):** Stereo 2-ch (`L+R`), 16-bit PCM @ `48,000 Hz`,
    Isochronous Async `EP 0x82 IN` (`1024 B`, `bInterval = 4`).

### 2.2 Stock 4K XAVC S reference clip baseline (`C0320.MP4` + `C0320M01.XML`)

Recorded in-camera on the same physical ZV-1 (`2.01`) and inspected offline with `ffprobe`:

| property | observed stock value (`C0320.MP4`, `180,363,492 B`, `sha256: 00481068…5353d`) |
| --- | --- |
| Container / brand | `XAVC` (`XAVCmp42iso2`), 3 tracks (`avc1`, `twos`, `rtmd`) |
| Video stream (track 1) | `H.264 High@L5.1`, `3840×2160`, `SAR 1:1`, `DAR 16:9`, `yuv420p` (`8-bit`), `color_range = tv`, `bt2020nc` / `arib-std-b67` (HLG) / `bt2020`, `30000/1001` (`29.97p`), `97.98 Mbps`, `420` frames (`14.014 s`) |
| Audio stream (track 2) | `pcm_s16be` (`twos`), `48,000 Hz`, 2 ch, 16-bit (`1.536 Mbps`) |
| Timed metadata (track 3) | `rtmd` (`1.228 Mbps`, `420` frames; XML lists `ImagerControlInformation`, `LensControlInformation`, `DistortionCorrection`, `Gyroscope`, `Accelerometor`) |
| Sidecar XML (`C0320M01.XML`) | `manufacturer="Sony"`, `modelName="ZV-1"`, `videoCodec="AVC_3840_2160_HP@L51"`, `pixel="3840"`, `numOfVerticalLine="2160"`, `aspectRatio="16:9"`, `rec2100-hlg` / `rec2020` / `rec2020ncl` |

## 3. Offline `av-cam.bin` Open Gate & IMOLA anchor survey (`48db9510…`)

Static inspection of `DSC-ZV1 2.01` `av-cam.bin` (`17,410,440 B`, `ORIL v4` at `0x635C6000`,
data section VA `0x6459C080`, size `0xB9C5C`) identifies the camera's imager string
`IMX37319C_ImagerCtrl_IMX373E` (`IMX373E`) and confirms the presence of `SyncRCCalc.cpp`,
`S-Ele Refresh ng force exception`, `create_imola_enc_start_param()`, `InputFormat`, and
`sfmc_enc_codec_video.cpp`.

Two Open Gate sites were located by Thumb-2 disassembly and verified offline in Unicorn
(`UC_ARCH_ARM | UC_MODE_THUMB`) on unmodified `DSC-ZV1 2.01` `av-cam.bin` bytes:

| site | VA / PA | type | stock (LE) | patched (LE) | Unicorn-verified behavior |
| --- | --- | --- | --- | --- | --- |
| `SyncRCCalc` `tbb[0]` (`16:9 -> 3:2`) | `0x6396A2C2` / `0x0396A2C2` (after `tbb [pc, r3]` @ `0x6396A2BE`) | `U16` | `0x1B14` | `0x1B0E` | `enum 0 (16:9)`: `(out_aspect=1, 16:9)` → `(out_aspect=2, 3:2)`; `4:3 (1)` and `3:2 (2)` untouched |
| `VphCalcPanelAutoAspectBars` `vph_lcd_169_to_32` | `0x63DD5FA4` / `0x03DD5FA4` (entry `0x63DD5F92`) | `U16` | `0xD007` | `0xD005` | `LCD movie 16:9`: `LCD_169 (0x63A94158)` → `LCD_32 (0x63A94114)`; photo `3:2` & `4:3` untouched |
| `VphCalcPanelAutoAspectBars` `vph_evf_169_to_32` | `0x63DD5FBE` / `0x03DD5FBE` (entry `0x63DD5F92`) | `U16` | `0xD003` | `0xD005` | `EVF movie 16:9`: `EVF_169 (0x63A9419C)` → `EVF_32 (0x63A941D0)`; photo `3:2` & `4:3` untouched |

These are offline Unicorn function-slice verifications only; `IMX373E` sensor `reglist`/`FE`
tables, `libmpr.so` `tkhd` DAR hooks, `IMOLA` `InputFormat = 3` / `High 4:2:2 10-bit`
patches, and physical camera recording remain open.

## 4. Boundaries

- **Reference profile only (`STATUS_REFERENCE`):** No live `/proc`, `/sys`, `/dev/mem`,
  `GetModelInfo`, or partition capture was performed on the camera.
- **`uipc_queues` stays empty:** OSAL UIPC queue IDs require live `/proc/osal/uipc` or
  per-body disassembly confirmation and are not copied from `ILCE-6400`.
- **`product_code` stays `None`:** Not captured in this `lsusb` pass.
- **No execution or mod-loader claim:** Registering `dsc_zv1` records verified offline and
  host-USB identities only; it does not claim QEMU boot, Unicorn L3 execution, or Mod Loader v2
  support on `DSC-ZV1`.
