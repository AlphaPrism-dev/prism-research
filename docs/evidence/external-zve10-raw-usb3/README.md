# External ZV-E10 USB 3 RAW capture research

Date: 2026-12-13. Contributor: `qn06142`. Target: Sony ZV-E10 firmware 2.03,
CXD90045. This receipt summarizes contributor-local reverse engineering and
camera runs. It does not claim an upstream implementation or a safe,
reproducible camera modification.

Reviewable source snapshot: [ZV-E10 USB 3 RAW research code](../../../research/external/zve10_raw_usb3/README.md).

## Live UHD Bayer over USB 3

This is the Senser video path, separate from PC Only ARW still capture. On
firmware 2.03, IMX284 readout reaches ISP0 AIF3 through DFE and IIF0. AIF3
writes one 6080 × 2162 transport envelope in a DMM lease. The runner sends
the active 3840 × 2160 crop as strips from that buffer over DWC3 Bulk IN,
without RDCW0. The samples are 12-bit Bayer W0 carried in 16-bit words.

| Configuration | Contributor's physical result |
| --- | --- |
| B5 default, 15-row strips, gated AIF3 repeat and USB overlap | 101 complete consecutive frames, 101 distinct CRCs, 11.998 fps |
| B4 experimental repeat capture | 101 complete frames, 101 distinct CRCs, 14.206 fps; longest interval 166.82 ms |
| B5 full DMA, one strip sent per frame, tick-aligned probes | DMA often still started every 83.41 ms while receiver ticks continued at about 23.976 Hz |
| Standalone synthetic WinUSB Bulk IN | 427.34 MB/s with eight queued 2 MiB reads; active UHD at 23.976 fps requires about 397.7 MB/s before transport overhead |

The capture-only cadence runs show that restricting USB traffic alone does
not close the B5 gap. The exact frame ownership and rearm condition remain
open. Full-rate hardware-triggered 4K24 and tear-free delivery have not been
demonstrated. The sampled B4 run reported 39 missing blue rows per checked
frame. The preview interpolates affected samples for display; the recorded
Bayer payload retains the original samples.

![Colorized ZV-E10 RawUSB preview](zve10-4k-preview.gif)

The GIF is a display preview. For test conditions, negative results, memory
layout and sample validation see the [UHD experiment notes][uhd],
[IIF0 cadence status][iif], and [movie scheduling analysis][schedule]. The
stock scheduling analysis is from offline firmware replay. It supplies
hypotheses for the cadence issue without establishing the physical fix.
The [standalone AIF3 and ZVOS handoff][aif3] documents the related capture
work. The measured USB runs used Senser.

[uhd]: ../../../research/zve10/research/device/zve10_ram_boot/B5_UHD.md
[iif]: ../../../research/zve10/research/device/zve10_ram_boot/IIF0_B5_CURRENT_STATUS.md
[schedule]: ../../../research/zve10/research/device/zve10_ram_boot/MOVIE_SCHEDULING.md
[aif3]: ../../../research/zve10/docs/hardware/AIF3_RAW_CAPTURE.md

## PC Only capture update

The capture-only composite driver avoids the synthetic benchmark buffer pool.
With Sony PC Remote set to **Still Img. Save Dest. → PC Only**, the `libObj.so`
handoff at `0xa1865c` sent a 24,767,232-byte ARW on pipe `0x84`. The camera
returned to live view, and Playback showed no new image. This route uses
Sony's PC Only completion and leaves Sony's SD/DCF path alone. The hook
waits for USB DMA completion before releasing the shared DMM handles.

A later Hi+ RAW burst produced **53 consecutive, decodable ARWs** across two
receiver sessions. Eight queued reads received frames 1–32 at 5.34 fps. The
depth-one receiver collected the rest of that same burst. Frame 33 decoded
on the host but timed out in the camera log during the receiver handoff.
Playback showed no new images. Playback is an indirect SD check.

Depth eight took a median 54 ms per transfer in the camera, with 186.13 ms
between converter entries on average. The mean interval outside the timed
USB submit/wait was 131.94 ms. Depth one sampled a different portion of the
burst and is not a controlled comparison of capture cadence. The earlier
428–434 MB/s physical SG benchmark established transport headroom, while
11 fps full-size RAW capture remains unverified.

The source snapshot includes the pipelined WinUSB receiver, the PC Only
SMOD v2 builder, and an offline-tested recorder timing variant. The newly
packaged timing variant has yet to run on the camera. It leaves the sensor,
ISP and save destination unchanged and logs Linux recorder phase times to RAM.

## Findings

### USB transport

The local USB 3 backend enumerated as `/dev/raw_usb3` (misc minor 54) and
completed an earlier physical-scatter/gather throughput test at 428–434 MB/s,
approximately 31.28 fps for the tested frame size. That test used source
address `0x96000000`; it is a transport benchmark, not proof that the camera's
RAW capture path can sustain that rate.

A later captured stock ARW was sent through the composite PC Remote interface
using physical extents. The host receiver reported completion with status zero
and 24,832,768 payload bytes. The received file was 24,832,768 bytes and decoded
with LibRaw as a ZV-E10 image with a 6048 × 4024 raw canvas. The transport
completed, but the camera subsequently displayed “Recovering data” and rebooted.
Successful USB delivery therefore did not establish a successful recorder
transaction or clean camera-side completion.

### Recorder and DCF findings

Static analysis of the local `libmpr.so` identified the RAW direct-write call
site at `0x480d68`, its success path, and surrounding `Seq::WriteDcfFile`
paths. The earlier hook skipped the direct SD data write while returning a
success-like result. The broader recorder path also performs content
registration and DCF bookkeeping. A database/index inconsistency is a
plausible explanation for recovery, but the physical run did not identify the
specific failing operation.

The latest offline candidate redirects two recorder entry points before the
normal content-registration path and reuses Sony's RAW formatter before
sending its physical extents over USB. Unicorn replays of both candidate
entry paths and a saved ARW completed, and the returned bytes matched the ARW
fixture. These are offline control-flow results only. They do not verify the
candidate on the camera or establish that every bypassed recorder side effect
is safe to omit.

### Hardware and sensor mode boundary

The investigation identified IMX284 mode `0xb5` as 4896 × 2760 at 23.976 fps.
The estimated sensor payload rate of about 324.31 MB/s is below the local
measured USB benchmark. Still-capture setup currently fails before a cRAW
frame is produced because the `GetRawCanvas` lookup lacks selectors
`0x01`, `0x10`, and `0x1d` for that mode. No evidence here establishes
that adding aliases is sufficient, or that the stock cRAW encoder accepts
that geometry.

## Earlier DCF test attempt

The candidate package was staged in camera RAM and `/log/mlv2/mods`, and the
composite driver registered `/dev/raw_usb3`. During gadget takeover, kernel
logs showed repeated high-order page allocation failures and
`alloc_pool_buffers failed -12`. Windows then saw only Sony's stock PC Remote
interface. No RAW endpoint appeared and no shot was taken with this candidate.
The camera retained the loaded driver across the user's attempted power
restart. A receiver wait was stopped at the user's request.

This historical run failed during driver startup, before exercising the DCF
candidate. The cause of the earlier DCF recovery remains unresolved. The
working PC Only route above does not depend on that candidate.

### Stage 0 (`ISP0_AIF3`) and Stage 1 (`CamHead`) live Bayer tap

Bottom-up RAM-only Senser runs against stock LiveView (`CAMERA_SCN_EE_START_STOP`) characterized Stage 0 (`ISP0_AIF3`, `0xf3002380`) and Stage 1 (`CamHead`/`HEAD0`, `0xf3000400`) in [SENSOR_DMA.md](../../../research/zve10/docs/hardware/SENSOR_DMA.md#isp0_aif3--camhead-live-bayer-hardware-contract-zv-e10-fw-203), [STAGE1_ISP0.md](../../../research/zve10/docs/hardware/STAGE1_ISP0.md), and [BAYER_HANDOFF.md](../../../research/zve10/research/device/zve10_ram_boot/BAYER_HANDOFF.md):

- **Stage 0 (`ISP0_AIF3`):** `0xf3000008 = 0x08 -> 0xf3000000 = 0x08` gate order, exact `SIZE` clamping down to `64 B`, `CTRL[2:1] = 1` requirement, `CLR_FIFO` abort recovery, and 4-slot hardware `REPEAT` (`CTRL = 0x12 -> 0x13`, `+0x50 = 3`) auto-cycling were verified on hardware (`stage0-aif3-verify-01`, `stage1-eof-01`).
- **Stage 1 (`HEAD0` W0):** Setting `0xf3000478` bit 0 captures live 16-bit LE RGGB Bayer frames. Passive/active register inspection and drain runs (`stage1-inspect-04`, `stage1-probe-01`, `stage1-probe-02`) established `HEAD0` W0's true vertical window as **2016 × 1134** (`4,572,288 B`, `LOOP0 = 1133`), whereas downstream `ARC0`/`DEV0` crop to `1122` lines (`4,523,904 B`).
- **Multi-frame stall isolation & open boundary:** Suppressing `FW: S-Ele Refresh!` (`PA 0x043bf524 |= 0x00020000`) prevents the `>10` refresh exception, and disabling `ARC0/CAS0/DEV0/E00` (`stage1-probe-02` Case D) still reproduced `IIF3` buffer overflow (`0xf312047c bof = 1`) mid-frame, isolating the stall to `IIF3 -> HEAD0 -> ISP0_AIF3 -> DDR`. Passive `stage1-probe-03b` showed `ISP0_AIF3` AIC bus arbiter registers (`0xf2804114`, `0xf2807064`) default to `0x00000477` (`pri0 = 7`) while active DDR channels (`AIF1`, `AIF5`) run at `0x40000470` (`pri0 = 0`). Continuous multi-frame (`>= 8` frames) Stage 1 streaming with `0x40000470` remains unverified (`stage1-probe-04` pending).

## Evidence and reproduction limits

- Firmware and shared-library analysis was performed against the contributor's
  local ZV-E10 2.03 extraction. Proprietary firmware, modules, and camera dumps
  are not included.
- USB throughput, the received ARW, its host-side decode, kernel allocation
  errors, and camera screen outcomes were observed in a contributor-local
  session. Raw USB traffic, full kernel logs, and the private ARW are not
  included here.
- Unicorn tests used local firmware inputs and a saved ARW fixture that are
  unavailable in this repository. They are not independently reproducible from
  this receipt.
- No flash or `/usr` partition modifications are reported. The candidate was
  staged under the camera's RAM filesystem and `/log` package directory.
- Do not infer that the candidate is ready for another physical shot. The
  recorder route, DCF database behavior, RAM allocation strategy, and recovery
  cause still need verification.

## Next research step

Measure the Linux recorder phases and compare their cadence with RTOS
interval waits and still-descriptor publication. The existing transfer data
does not identify which upstream stage produced the gap between frames.
