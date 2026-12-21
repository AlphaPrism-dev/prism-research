# Experimental Senser UHD Bayer capture

Run commands from the ZV-E10 subtree root (`research/zve10` in Prism Research). Use a fresh output folder for each hardware test.

## Live 4K preview at about 12 fps

Start in USB Mass Storage. Either command launches the same Senser preview. Q or Esc exits.

    python research/device/zve10_ram_boot/test_bayer_senser.py --mode b5-preview
    python research/device/zve10_ram_boot/preview_rawusb.py --uhd

The default uses 15-row USB strips with AIF3 repeat and overlapping transfer. A 101-frame capture benchmark reached 11.998 fps. Display rate depends on the host. Use --uhd --no-overlap for the earlier single-shot path. No output directory is required for the live preview.

## Evidence

- .local/out/b5-frame-50/b5.raw is a complete 6080 x 2162 AIF3 transfer, 26,289,920 bytes in little-endian W0 storage. The sensor mode is 0xB5. The standalone runner uses ISP0 AIF3 and a 48 MiB DMM lease. No RDCW0 or ZVOS is needed.
- The output from extract_b5.py is 3840 x 2160, 16,588,800 bytes. For output row y, join transport row y+1 columns [4160,6080) with row y+2 columns [0,1920). No scaling. The row shift matches simultaneous blue-channel dropouts and Bayer phase. The exact horizontal join still needs a focused calibration target.
- The measured transport layout supersedes the logical rectangle model in movie_uhd.py for extraction. That model supplies an offline firmware cross-check only.
- The untouched crop contains 44 missing blue rows in this capture. Only the display copy interpolates 84,480 samples from adjacent valid blue rows. The cause is open. Gain and color are approximate.
- Firmware call 0x6379ce98 supplies 1050 in r1 and 1430 times two in r2. DrvSGC0 packs the former high and the latter low after subtracting one. 0x63776f2e selects IifDec8 profile 2 for compression 3 and enables IIF0 +0x48c. Keeping Mode 1 timing at +0x364 causes corruption after about 555 rows.
- b5-burst-04 and -05 each captured six different sample hashes at about 8 fps with 12 ms of drain time. These runs did not transmit video. Sensor sync runs at 23.976 Hz. A continuous host stream at that rate has not been demonstrated.
- The single-slot full-envelope USB run delivered 61 frames at 6.00 fps. Its first raw crop is in .local/out/uhd-live/first.raw. The display repair flagged 38 blue rows. A 23.976 Hz stream would need 630 MB/s.
- Sending active rows directly from DMA memory reduces payload to 397.7 MB/s at 23.976 Hz. The 24-row trial stalled after UID 47 with four pending requests and no hardware requests. With 15 rows and one header per strip, 144 strips per frame, the synchronous reader received 61 frames at 4.78 fps (.local/out/uhd-strips15/first.raw). Each request uses 16 transfer descriptors. The sender still waits for USB completion before rearming capture.

- With eight queued WinUSB reads of 115,712 bytes, bench_b5_usb.py received 101 consecutive frames with 101 distinct CRCs at 5.979 fps. Median camera timestamps span 55.53 ms from first to last strip submission and 111.29 ms until the next first strip. These are queue timings, not wire speed. The SG path calls fast_ep_queue_locked directly. The 427.34 MB/s synthetic benchmark used eight 2 MiB reads.

## Gated AIF3 repeat experiment

The 48 MiB lease fits only one transport envelope. In overlap mode all four repeat addresses refer to that slot. Upstream triggers are gated until the last USB completion. During DMA the sender queues active rows behind the current pointer with at least 32 transport lines of margin. The last strip waits for EOF and guard checks. The write pointer is an empirical progress indicator. Sample checks cannot exclude all tearing.

- First single-shot overlap run stopped after UID 97. Empty completion wakeups now use an elapsed deadline. A 12 ms drain uses 24,000 ticks.
- Single-shot overlap with the sync wait skipped after success delivered 101 distinct frames at 4.524 fps.
- Gated repeat with 15 rows delivered 101 distinct frames at 11.365 fps with median 57.25 ms strip span and 26.34 ms inter-frame gap.
- Seven rows fit three simultaneous requests in the 28-descriptor budget. The first session disconnected with WinError 31. Retry delivered 101 distinct frames at 11.990 fps with median 60.09 ms strip span and 23.31 ms gap. The last transfer repeats row 2159 for padding only. The host discards padding.
- Neither repeat run had identical consecutive sampled blocks or sampled 0xffff values. This does not establish frame-perfect capture or 24 fps.

    python research/device/zve10_ram_boot/bench_b5_usb.py --overlap --rows 15
    python research/device/zve10_ram_boot/bench_b5_usb.py --overlap --rows 7
    python research/device/zve10_ram_boot/preview_rawusb.py --uhd --overlap

## Reproduce

Power-cycle into Mass Storage with the camera aimed at a focused, well-lit subject. Run one command at a time.

    python research/device/zve10_ram_boot/test_bayer_senser.py --mode b5-burst --out .local/out/b5-burst-07
    python research/device/zve10_ram_boot/test_bayer_senser.py --mode b5-frame --out .local/out/b5-frame-55
    python research/device/zve10_ram_boot/extract_b5.py .local/out/b5-frame-55/b5.raw
    python research/device/zve10_ram_boot/verify_b5_preview.py .local/out/b5-frame-55

Experimental live display switches the camera to RawUSB. Q exits. Power-cycle before another session.

    python research/device/zve10_ram_boot/preview_rawusb.py --uhd

Omit --uhd for the original Mode 1 preview.

## Capture cadence experiments

The diagnostic build runs a full AIF3 transfer but sends just the first 15 active rows per image. Run with `python research/device/zve10_ram_boot/bench_b5_usb.py --overlap --cadence`. The stock preview keeps its 12 ms delay and full image transfers.

- In full streaming mode the median trigger-to-busy delay was 20.85 ms, busy duration 36.77 ms and first-to-last strip submission span 55.67 ms. One 24000/1001 period is 41.71 ms.
- In .local/out/b5-phase-run.log the four sweeps sampled seven gate registers after DMA busy fell. The active mask changed from 7f at +4.25 ms to 00 at +4.50 ms, near the next SGC0 count change. Request bits read zero. The sweep retained a 12 ms drain and reached 11.99 DMA frames/s.
- In .local/out/b5-rearm.log the first rearm attempt left the gates intact between successful transfers. Delays through 4.6 ms gave 250.24 ms between successful starts including timeout recovery. At 4.7, 5 and 6 ms the interval was 83.41 ms. None of the 100 measured intervals was one period. These timings alone cannot distinguish sensor output from receiver gating.
- The firmware provider reports 0xb5 drive 0x94 and 0x1f drive 4 at 24000/1001 with VDNum 2. The respective active rectangles are 4896 x 2760 and 6000 x 3376. The SGC0 register at 0xfc0a112c is a repeat flag, separate from the VDNum multiplier already applied to V. The 6080-word DMA stride does not establish a 6K sensor mode. The stock UI selection has not been traced here.

## Continuous receiver and experimental faster preview

Use `python research/device/zve10_ram_boot/preview_rawusb.py --uhd --b4` for the faster experimental profile. The default stays B5. Both run from Senser, use AIF3 repeat and keep one 6080 × 2162 DMA envelope. Software still submits upstream requests. Neither mode has demonstrated continuous hardware-triggered 4K24.

- The B4 drive 0x93 and B5 drive 0x94 readout uploads from mode 1 were byte-identical. The generated receiver tables differed at DFE +0x13d0. Native B4 uses H 840 and V 2860 at 72 MHz with IIF0 +0x360 high half 2240. B5 uses H 1050 and V 2860 with high half 2800.
- The one-strip diagnostic in b5-third.log kept the receiver count advancing twice per 83.41 ms DMA interval. In b5-pairmid.log both cycles had similar Mwrap channel 0 activity. Channel 1 was quiet. These counters do not prove pixel validity.
- In b5-edges2.log the receiver restarted around EOF +4.61 ms and IFMT around +4.86 ms. IIF0 and ISP0 requests remained pending during the missed cycle. The initial edge probe had an out-of-range gate index after its final transmitted sample. The probe was removed. The independent b5-decscan.log sweep saw decoder status 8 at +4.44 ms and 0 at +4.46 ms. In b5-decprobe.log the missed cycle showed 0 at IIF0 +0x2410 and 0x7fff3fff at +0x2420. Neither decoder nor SIF enable pulses restored continuous capture.
- V 3000 and 3200 at H 1050 produced occasional single-period captures at reduced sensor rates. H 840 and V 3575 retained 23.976 Hz and produced zero single-period intervals in 100 attempts. Native B4 delivered about 14.99 DMA frames/s with just one diagnostic strip.
- B4 full transfer stalls showed active mask 0x1f and request mask 0x60. The runner now reissues SGC2 and upstream requests when SGC3 and ISP0 are pending and AIF3 has not started. It does this at most twice. In b5-b4final.log 101 full frames yielded 101 unique CRCs at 14.206 fps with median interval 66.73 ms, maximum 166.82 ms and 39 missing blue rows in each of three sampled frames. Runs b5-b4sgc2 and b5-b4sgc2confirm reached 14.139 and 13.750 fps. The B5 retry run reached 11.870 fps. The sampled stale-strip and sentinel checks cannot rule out tearing.
- Median full-frame USB submission span remains about 55 ms. The 13-row experiment stalled at UID 162 and was removed. Previews still use 15 rows.

For 101-frame tests run `python research/device/zve10_ram_boot/bench_b5_usb.py --overlap --bounded` with optional `--b4`. The `--cadence` option restricts transmission to one strip and leaves the full DMA geometry unchanged. **Both --bounded and --cadence schedule a camera Linux reboot after the runner exits.** Normal preview does not reboot the camera. All logs above are under .local/out.

## Downstream-first model (back-propagation, 20 December)

Method: freeze the sensor upload. Change one downstream stage at a time, starting at the DMA output and working upstream, and only move upstream once that stage's registers are reproduced bit-exact by the stock emulator. Three upstream-side trials were run before this section was written; their results are recorded here because they constrain the downstream model. All are behind flags (default off): `bench_b5_usb.py --cadence [--zpdctl|--v1430|--h525]`, plumbing through `preview_rawusb._usb_frames` and `test_bayer_senser.build_runner`.

### Downstream chain inventory (output to input)

| Stage | Registers | Values from | Requests |
|---|---|---|---|
| ISP0 AIF3 DMA | `0xf3002380` envelope 6080x2162, repeat4 same base | hand-armed in `b5_single` | armed once, gated by USB completion |
| ISP0 window SGC | `0xf3000420..045c,0488,048c,0408,40c,3c80` | mode-record config words (`b5_pipe`) + `b5_window` overrides | `0xf3000410` level |
| IIF0 decoder | `0xf31224xx,2004,0488,048c` | stock `IifDec8::setup` executed offline (strategy 2, 6080 x record height) | none per frame |
| IIF0 SGC2/SGC3 | `0xf3120320..,0420..` | mode-record stream words (`b5_pipe`) + `b5_window` overrides; `+0x360=192H/72`, `+0x364=(2825<<16)|1` | `0xf3120310/0410` level |
| DFE SGC1/SGC2/SGC3, FOPD, Mwrap, crossbar | `0xfc0a12xx,13xx,14xx,015x,1c00..,d610` | stock DFE setup executed offline (`b5_windows`, 897 writes) | `1210/1310/1410/d610` pulses per frame (`b5_submit_upstream`) |
| IFMT receiver SGC | `0xfc0a12xx` counters | stock setup | ticks at H x 2860 / 72 MHz regardless of SGC0 V (see below) |
| Sensor | SPI uploads `b5_spi_0..2` | stock mode-1 readout replay | stream latch once |

### Bit-exact DFE setup as a function of (H, V)

Offline regeneration with `generate_bayer_init.extract_dfe` (stock code in Unicorn) reproduces the B5 setup exactly, and B4 differs from B5 in only 4 of 897 writes. Patching only the drv_param H words (`+0x38/+0x98`) or V words (`+0x3c/+0x9c`) in the same generator changes only these registers:

| Register | B5 (1050x2860) | B4 (840x2860) | H=525 (emu) | Vtot=1430 (emu) |
|---|---|---|---|---|
| `0xfc0a1120` | `0x04190b2b` | `0x03470b2b` | `0x020c0b2b` | `0x04190595` |
| `0xfc0a1124` | `0x3b5` (H-101) | `0x2e3` (H-101) | `0x1a8` (H-101) | same as B5 |
| `0xfc0a13d0` | `0x0af00000` ((H/6)<<20) | `0x08c00000` | `0x05780000` (87<<20) | same as B5 |
| `0xfc0800f4` | `0x2dd266` | `0x24a84e` | `0x16e92a` | `0x16e92a` (same HxVtot product) |

Everything else in DFE setup — SGC2/SGC3 windows, Mwrap channels, crossbar, FOPD — is H/V-invariant in the generator. Note the runner does not use the stock `0xfc0800f4` value: `syncseq_configure_timing` writes frame-minus-lead (76488 clocks for B5) and the 12 fps path works with that, so this register's stock semantics are still unmodelled. IIF0/ISP0 window values are frozen mode-record constants, except the `b5_window` overrides. Of those, `2825` (0x0b09, ISP0/IIF0 bottom fields) and the `1519/1520/1527` group fields are candidates for Vtot/H scaling, but only the H scaling of `+0x360` (192H/72) is proven (B4 vs B5). The ISP0 window function `stage1_windows.window_writes` is a proven pure model of the ISP0 fields and should be used to predict values instead of hand-scaling.

### Trials recorded 20 December (logs in .local/out)

- `--zpdctl` (b5-zpdctl-cadence.log): adding the stock start tail `0xfc0982a0=0, 0xfc098280=3, 0xfc099110=1` to every upstream submission produced no consecutive-period captures (0/100; settled 83.41 ms, +2 sync / +2 receiver). Early 166 ms segment coincides with the cadence skip-cycle phases, not the trigger writes. The aux trigger is not the missing downstream gate.
- `--v1430` (b5-v1430-cadence.log): SGC0 V halved (sync +4 per capture) but receiver still +2 and interval still 83.41 ms. Receiver tick is therefore not driven by SGC0 V; it follows H x 2860 (downstream IFMT window / sensor raster following XHS rate), consistent with B4 (H840: receiver 33.37 ms ticks, 66.73 ms captures).
- `--h525` (b5-h525-cadence.log): no strips at all. Inconclusive about the sensor link: downstream was inconsistent (`0xfc0a13d0` left at the B5 value instead of the emu H=525 value `0x05780000`).

### Next downstream-only experiments

1. H=525 with emu-consistent downstream (`13d0=0x05780000`, `1124=424`, SyncSeq from timing struct): isolates whether the H525 failure was the SGC2 trigger word or the sensor/decoder rate.
2. Vtot=1430 with downstream windows regenerated (DFE via emu above; IIF0/ISP0 bottom/group fields predicted by `stage1_windows.window_writes` and the IIF0 stream model, not hand-scaled): isolates whether the receiver tick can be halved downstream while the sensor upload stays frozen.
3. Request-protocol probe at the IIF0/ISP0 stage only: toggle `0xf3120310/0410` and `0xf3000410` 0->1 at measured phases (receiver restart +4.61 ms, IFMT +4.86 ms from b5-edges2) while keeping DFE pulses fixed, recording which toggle changes busy start. Previous whole-chain pulse sweeps conflated these stages.

Only after (1)-(3) identify which stage drops the alternate tick should sensor registers be touched.

### IIF0/ISP0 subsystem: finished review (20 December)

- Scope closure: setup, 34-word SGC2/SGC3 stream descriptors, padding/insertion and IFMT PG are replayed offline and verified; this subsystem is complete for the data-moving contract, but not for its continuous-frame ownership/routing contract.
- The IIF0 decoder setup is 11 writes for strategy 2, 6080-pixel width and height 2776/2760. Slot 7 setup is `0x63776569`; slot 8 writes `+2404=1` for modes outside 2/5.
- Hardware probes all stayed at 83.41 ms / 11.988 fps with 0/100 consecutive periods: IRQ acknowledgement, IIF0 request edge/level, decoder `+2404=1`, IIF0 start 6/0x38, individual and combined restoration of IIF0 `0338/0358/033c/034c/035c`.
- Removing IIF0 or ISP0 override groups stopped capture entirely, so the overrides are load-bearing; the result does not justify treating the stock pipe values as a replacement.
- Tickscan separates captured and dropped ticks: captured `0xf3122420` drains `3fff -> 0146 -> 0`; dropped ticks stay `3fff`. That localizes the gate to IIF0/ISP0 buffer ownership, MIF routing/completion or ISP0 arbiter priority — not DFE or sensor cadence.
- Resolved boundary: DFE is not the bottleneck; IIF0/ISP0 window and data-moving work is not the cause of the dropped tick in isolated config probes. Remaining target is the ownership/arbiter contract, named in `STAGE3_HANDOFF.md`: MIF2/MIF3 routing, shared clock-edge latches, BOF arbitration and ISP0 priority.
- The existing ZV-E10 was rebooted after the review via `/tmp/busybox sync` and `/sbin/reboot`; the device returned to USB Mass Storage/Senser-ready state.

### DFE subsystem: finished model (20 December)

Two further DFE-stage-only probes were run in cadence mode (`--dfe-toggle`, `--syncseq-stock`; logs b5-dfetoggle-cadence.log, b5-syncseqstock-cadence.log):

- Request edge vs level: clearing `1210/1310/1410/d610` at EOF and re-pulsing at EOF+4.5 ms (instead of leaving them asserted) gave identical cadence (0/100 consecutive, settled 83.41 ms). The DFE start requests are level-consumed by hardware frame sync; re-assertion phase within this window is not rate-limiting.
- SyncSeq timer: replacing the runner value `0xfc0800f4=76488` (frame-minus-lead, matching the hardcoded 1062 us software commit delay) with the stock emu value `0x2dd266` gave identical cadence. Under the software sequencer trigger the ext-trig timer is unconsumed; it only matters for the hardware frame-sync commit path, where it must be set consistently with the commit delay.

Closed items for this subsystem: setup is bit-exact from the stock generator as a function of (H, V) (table above); the excluded emu ranges are the clock/SGC0 writes (replicated by the runner timing struct), the start writes (replicated and probed above), and the `0xfc0b3000` shuffle LUT, which contains no addresses — the emu fixture bases `0x20000000/0x4000000` appear nowhere in the 897 setup writes, and all 76 Mwrap writes (`0xfc0a1c00..1ed0`) are included in `b5_windows`. Remaining unknowns assigned to neighbouring subsystems: SGC1 programming (runner functions in `cxd90057_pipeline.h`, not emu-generated) and buffer ownership/completion events (IIF0/ISP0 stage). Next subsystem upstream is IIF0 (decoder + SGC2/SGC3 windows).
