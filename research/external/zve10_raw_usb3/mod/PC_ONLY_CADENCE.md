# ZV-E10 2.03 PC Only RAW cadence

The tested frame size was approximately 24.75 MB. All 53 files from the burst arrived with consecutive IDs. The receiver was restarted at the depth boundary and frame 33 completed on the host but timed out on the camera. Playback showed no new images. Playback is indirect evidence about SD activity.

| Segment | Camera intervals | Median USB submit/wait | Mean converter-entry interval | Mean interval less USB submit/wait |
| --- | ---: | ---: | ---: | ---: |
| Depth 8, frames 1–32 | 31 | 54 ms | 186.13 ms | 131.94 ms |
| Depth 1, frames 34–53 | 19 | 119 ms | 171.00 ms | 50.32 ms |

Source logs are under `.local/captures/hi-plus-depth8-20261213-225603/` and `.local/captures/hi-plus-depth1-20261213-225824/`. Subtract each frame's `remote_usb_ms` from the difference between its `remote_enter_ms` and the next. The result includes everything outside the timed `arw_submit`, from the current transfer's return through to the next frame's converter entry. The depth-8 interval ranged from 122 to 407 ms. The two depths sampled different parts of one burst, so they do not constitute a controlled source-cadence comparison.

## Linux recorder path

| File-relative address in `libObj.so` | Role |
| --- | --- |
| `0xa1dd44` | Recorder dispatch begins. Descriptor unpack at `0xa1dd9c`. |
| `0xa1cc90` | `PreWriteStill` begins. |
| `0xa1d8ea` → `0xa1865c` | Calls the RAW converter intercepted by PC RAW Timing. `remote_enter_ms` measures this hook. The hook synchronously waits for USB, releases its shared DMM handles via `0xa00d61`, then sets sync result `+0x204c = 0` and flag `+0x2044 = 1`. |
| `0xa1d8fe` → `0xa0a934` | Checks the sync flag after taking the lock. A successful mod transfer skips the stock `WaitSignal` path at `0xa0a954`. The mutex and Sony completion work still run. |
| `0xa1d968`, `0xa1dc74`, `0xa1da68` | Manager/bookkeeping call, PC Only branch, then `RequestFileTransferCmp` at `0xa1aac8`. `PreWriteStill` exits at `0xa1db14`. |
| `0xa1ddf0` onward | Outer recorder work continues after `PreWriteStill`. The pseudo-media success path builds `0x3500 / 0x10000004` at `0xa1de38`. |

The PC Remote content manager also has a `NotifyWriteStillCmp` handler at `0x8f38d8`. It dequeues still relay metadata and forwards `0x3700 / 0x1019`. A separate camera completion path at `0xa18a18` emits per-shot status to `StillDataOut0` at `0xb449b8`, whose consumer at `0xaf0e58` removes the matching outstanding ID. The offline test observed event `8` on removal and event `6` when the queue empties without a hold. These are asynchronous completion gates. Their visibility in static code does not establish how long the tested PC Only route spends in them. The `m_captureCntFor10fps` and `m_writeStillCntFor10fps` references at `0x8dbc86` and `0x8dbe00` increment counters.

## RTOS capture start

`av-cam.bin` has an actual software interval gate. `CaptureStart` at `0x638dba0c` calls `0x638db7e8` at `0x638dbc5a`. On its conditional path, `0x638db8e8` invokes `0x638dd7dc`, which checks semaphore `0x50239` (`CAPTURE_INTERVAL`) and, if its count is zero, waits with the `0xffffffff` timeout argument. The timer is configured separately. The `0x63d79950` path passes `ctx+0x800` through the configuration call at `0x638dd988`; for its timer branch, that value reaches timer programming scaled by 1,000. `0x63d79aaa` selects that branch using `ctx+0x208` and `ctx+0x683c`. The alternate path has a 50-unit base and a computed count. On the counted path, `0x638dd644` signals the semaphore when the count reaches its threshold and both state flags are set. The tested Hi+ run contains no trace of the live selector, configured timer period, or semaphore wait duration. This proves a software pacing mechanism exists without tying it to the observed 132 ms.

`verify_prompt_grouping.py` demonstrated one final count for groups of 1, 11, and 110 frames. `verify_write_cmp.py` demonstrated 110 matching per-shot completions and 110 stale completions. `verify_capture_interval.py` runs the mode selector, timer-state setup, wait decision, and counted release against the extracted firmware with OSAL stubbed. These tests verify branch behavior and message handling. They cannot measure camera timing.

## Path to 11 fps without ISP or SD changes

The 11 fps budget is 90.91 ms per frame. The measured USB service takes about 54 ms, leaving about 37 ms for everything serialized with it. The most useful discriminator is a shot-ID keyed trace at RTOS interval wait entry/exit and RAW publication, followed by Linux recorder dispatch, DMA return, DMM release, `PreWriteStill` return, and per-shot completion. Record in RAM and dump after the burst.

`build_zve10.py --pc-remote-recorder-timing` builds `PcRawRecorderTiming.mod` as a separate, manually enabled package. It emits `pc_recorder_timing 00000001` on activation and logs the Linux recorder phases to `/tmp_bt/mods/mod_loader.log`. `analyze_pc_recorder_timing.py <log>` reports only complete successful shots from the latest activation. The dispatch and `PreWriteStill` entry probes precede identification of the shot, so the analyzer requires the expected order and skips incomplete or interleaved sequences. The exit-to-next-dispatch measurement combines outer recorder work with any upstream wait. This build does not instrument the RTOS. Probe writes to the RAM log add some overhead to the measured path.

## RTOS timing payload

`build_rtos_recorder_timing.py` builds a separate RAM payload and a manifest of three guarded four-byte Thumb call-site replacements. It verifies the 2.03 image hash and original bytes. The caller supplies a reserved executable RTOS page and a separate zeroed, writable trace buffer of 16,388 bytes. The `rtos-unicorn` output uses emulator-only addresses. A live installer needs a verified free mapping and a way to synchronize the RTOS instruction cache after installing or reverting the branches. ModLoaderV2's Linux hook relocation does not supply either for `av-cam.bin`.

| RTOS call site | Measurement |
| --- | --- |
| `0x638db8e8` | Entry and return of the complete interval check at `0x638dd7dc`. This includes the fast path when the semaphore is ready. |
| `0x638dd7fa` | Entry and return of the actual `osal_wai_sem` call for `0x50239`. The return status is recorded. |
| `0x638fc146` | Return of `NotifyStillInfo`'s 684-byte type-4 packet (`0x1006`) send to Linux. Records success/failure and two packet words for correlation. This is the still descriptor handoff. `NID_RAW_BUFFER_NOTIFY` (`0x1004`, `0x638fc6b0`) instead signals buffer availability threshold changes. |

The RTOS probes read the stock 2 MHz counter at `0xf240310c` and append to a 1,024-record buffer in RAM. Run `analyze_rtos_recorder_timing.py <buffer-dump>` for actual semaphore waits, complete interval checks, and `NotifyStillInfo` publication cadence. The packet words are available for cross-layer matching once their relationship to the Linux shot IDs is verified. RTOS ticks and Linux monotonic milliseconds have separate origins, so the analyzers calculate durations within each clock. Compare RTOS publication cadence with Linux dispatch cadence to locate the delay without subtracting absolute timestamps across clocks.

`test_rtos_recorder_timing.py` ran the original interval check with modeled OSAL status and wait calls, compared stock and traced call state, and verified fast and blocking paths, successful and failed publication, timer wrap, and the buffer limit. No RTOS hooks have been installed on the camera.

If captures and RAW publication already arrive near 91 ms while recorder dispatch lags, overlap the existing still export with the next frame's recorder work. Use a bounded RAM queue of pinned extents, keep frame ownership through the last DMA completion, and deliver Sony's per-shot completion through its existing PC Only path. The synchronous hook cannot be made asynchronous simply by returning success early, because completion can recycle the buffers. If the RTOS wait itself accounts for the delay, find the stock capture policy that selects the interval for this mode and validate its faster setting. If ready frames arrive slowly even with a short interval wait, the remaining bottleneck is upstream of USB and requires tracing the stock capture/readout or RAW producer before changing the writer.
