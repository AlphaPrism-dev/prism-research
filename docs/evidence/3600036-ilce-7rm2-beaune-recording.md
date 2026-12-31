# E3600036 - ILCE-7RM2 4.01 records two short 4K clips on one emulated card

2026-12-31 · frozencaviar · CXD90014 · External QEMU experiment and offline DSP replay

On one cold boot, Sony's 4.01 recorder returned to standby after the first take,
opened the audio path again and wrote a second MP4 to the same FAT32 image.
The first test verified gallery selection for both entries. A later test
followed a single 36-frame clip through the player to the panel.

## What the experiment exercised

The external emulator ran the ARM guest and the Beaune controller and workers.
The firmware supplied the AVC parameter sets and frame headers, checked the
slice lengths, programmed the transfers, multiplexed the tracks and wrote the
card. The experimental model supplied a moving pattern directly to Beaune,
a restricted AVC slice encoder, silent stereo LPCM and device timing.
The separate host movie recorder was disconnected.

In this mode the encoder uses intra blocks in I, P and B slices. It does not
use libx264. It models activity and prediction costs and returns an empty
motion-vector list. This is a test of the recording path with known pixels.
It does not establish arbitrary scene encoding, sensor fidelity, real-time
performance or the bitrate shown by the 100M menu option.

## How the first stop affects the second start

| Observation in a control run | What changed in the working configuration |
| --- | --- |
| With video alone, the muxer checked for missing audio information 302 times and wrote zero SD blocks. | Beaune delivered silent LPCM and corresponding information records. The last record changed flags from `0x01040000` to `0x01050000`. |
| The muxer and controller had closed but the recorder stayed in state 6 with REC visible. | Completing both measured SA1 JPEG job shapes for operation `0x14` let the recorder post the stop notification and return to state 0. |
| On the next start the ready bytes were `01 01 01 00`. Both AudioIp channels remained at `0x0c`. The audio sequencer reported state 1 on 526 polls. | For the matched SA3 program set, source A produced the configuration reply `0x14`. Modeling the C installation event also produced completion `0x15` and advanced the sequencer to state 2. Firmware released SA3 and restarted it on the next take. |

SA1's JPEG operation and SA3's configuration reply both use the number
`0x14` in different protocols. The C event models installation. An earlier
attempt to signal C alone did not yield a movie. Both successful releases
went through states 2, 3 and 0. The guest acknowledged both controller closes.

## Closed-card checks

The two recordings used PAL XAVC S 4K 25p 100M with 3840 × 2160 AVC and
48 kHz stereo 16-bit big-endian PCM. The pattern restarts on each take.
Each clip had an XML sidecar and a JPEG preview. The native gallery opened
entry 2/2 and moved left to 1/2. Its preview uses the simulated still source.

| File in `PRIVATE/M4ROOT/CLIP` | Bytes | Duration | Matching NV12 frames | Matching coded slices | Silent stereo pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| C0001.MP4 | 2,804,825 | 1.44 s | 36/36 | 288/288 | 69,120 |
| C0002.MP4 | 2,804,825 | 1.44 s | 36/36 | 288/288 | 69,120 |

SHA-256 of the unmodified files from this session, in card order. A new
recording may carry different timestamps.

```text
32888742ab2601914c1a432a1b5a3a1474dabe5c19d83e811c091ffa6333ddec  C0001.MP4
44b73cc1c9f3b9840570a277eac6b99bed1e52d88f12b396398ce7313896e026  C0002.MP4
```

A separate 108-frame take passed 864 slice comparisons, all 108 picture
comparisons and 207,360 stereo pairs over 4.32 seconds. In an early failed
run the peer exported 120 pictures and the card held 96. The checker
rejected the mismatch. The original player stayed at zero seconds.

## Follow-up on the public movie implementation

The [updated model](https://github.com/frozencaviar/a7r2-emulator/blob/43c5086fc08e8239b588e35e0301f28999d4d9f4/docs/MOVIES.md#limits-and-earlier-controls)
splits writes across the ends of the video, PCM and index rings and tracks
space returned by the ARM guest. In a separate 24.00 s test the guest
acknowledged close (`00000202`) and returned to standby. The extracted MP4
matched all 600 expected NV12 frames (215 distinct), 4,800 slices and
1,152,000 silent stereo pairs. Its SHA-256 was
`a79a95e97bacc564dbfd1b79242012a14a7a5f755688718ff2b1bb1a171f9ffa`.
The guest timer showed 29 s. A 25.44 s file passed validation but the
controller failed during shutdown. File validity alone does not prove recovery.

A [separate playback test](https://github.com/frozencaviar/a7r2-emulator/blob/43c5086fc08e8239b588e35e0301f28999d4d9f4/docs/MOVIES.md#beaune-playback)
used a 1.44 s clip, FFmpeg reconstruction and QMP pacing. With pixel
transport disabled the time bar advanced over black video. Without flow
control some frames were replaced before display. With both enabled, the
two VFX inputs latched the same picture. All 36 decoded UHD pictures matched
a reference decode in presentation order. All 36 complete channel 51
surfaces matched the expected 1024 × 576 UYVY conversion. The 640 × 480
panel showed 36 distinct interiors and the counter passed one second.

## Playback close after the last picture

The clip-end acknowledgement (`0x03220000`) precedes player teardown.
In the earlier run, pressing P triggered an assertion on event `0x8509`
while the audio manager was still in state 2. A late `0x032b0000` also
returned error `0x13` in a timing control.

In the [subsequent audio test](https://github.com/frozencaviar/a7r2-emulator/blob/272d16c587e58b5e66d5db98e256c469f330a3d1/docs/MOVIES.md#playback-audio-and-shutdown),
the peer consumed one 5,760-byte PCM output block per submitted descriptor
and advanced the modeled output clock by 2,700 ticks per block. Repeating
the interrupt without a submitted block overflowed the task queue in a
control. Leaving the clock at zero produced repeated timing reports.

The isolated test consumed 48 silent blocks (69,120 stereo pairs) and the
audio manager returned from state 3 to 1. The controller required timer
and scheduler ticks after the close request `0x02040000`. The controller
firmware returned `0x02020000` with no output descriptors left queued.
To repeat this test, use the published playback fixture instructions,
keep `--pcm` enabled on the peer and run the following in the standalone
checkout at `272d16c587e58b5e66d5db98e256c469f330a3d1` with local inputs.

```sh
python3 -B -m unittest discover -s tests -p 'test_a7r2_beaune.py' -k player_pcm_drain
```

On a separate full-system cold boot the 36 panel surfaces matched, the
ARM guest acknowledged both clip end and player close, and P returned to
gallery entry 2/2. Returning to live view, seeking, speaker output, repeat
playback and long clips remain open. The player ran below real time.

## Separate Zoom NR replay

Three 4.01 shared-memory snapshots came from the first recording, standby
and the second recording. Each replay started a fresh DSP controller and
worker under the [AlphaPrism scalar interpreter](3600028-vcdcodec-sa-zoom.md).
The 7RM2 controller needs the writable region at image offset `0x1fd0`,
16 bytes earlier than the comparison build. Each input had start 1 and
stop 2. After a worker exchange the original controller wrote the following
values in order, then returned to WAIT at `0x5de003ec`.

| DSP instruction | Offset in shared memory | Value written |
| --- | --- | --- |
| `0x5de00bf2` | `+0x1cc` | 1 |
| `0x5de00c22` | `+0x1c8` | 0 |
| `0x5de00c6a` | `+0x1f8` | 3 |

The final store confirms the stop acknowledgement in these replays.
The replay uses supplied memory views and scheduling. It neither writes
the live guest's stop word nor establishes the timing of that store in QEMU.

## Reproduction and independent checks

The two-take and Zoom NR observations originated at contributor revision
`bd6264cd11687f1ac61582d0767de08dbafbba41`. The later public implementation
and [run instructions](https://github.com/frozencaviar/a7r2-emulator/blob/43c5086fc08e8239b588e35e0301f28999d4d9f4/docs/MOVIES.md#record-a-short-4k-clip)
are pinned to `43c5086fc08e8239b588e35e0301f28999d4d9f4`. Run from the
standalone repository root with an owner-supplied 4.01 update and a disposable
PAL profile with an empty 4 GiB virtual card. The Windows updater SHA-256 is
`257690fc2a8e3cc81cc0bfb257de89de3c4cd30c846526fba20c8ebfe2210cb8`.
The Beaune IPL and main image both identify as `SW_VER_03_11_03`.

1. Use the external checkout's `docs/MOVIES.md`, section “Record a short 4K clip”.
   Start the peer with `--moving-bars --input-divider 2 --avc-probe "$run/stream.h264" --pcm`.
   Use `-icount shift=1,sleep=off`, omit `--follow-parameters` and leave the host recorder off.
2. Press R to start and R to stop. Wait for REC to clear and SA3 to release.
   Repeat on the same boot and card. Check both gallery entries. Wait for
   card activity to end and quit QEMU before reading the image.
3. Set `card` to the closed image and `run` to the peer output directory.
   Choose new output names. The checker walks both FAT copies and compares
   every coded video slice with the associated export. It checks 40 ms
   presentation spacing, NV12 samples in display order and silent audio.

```sh
python3 -B tools/a7r2_beaune_check.py "$card" "$run/stream.h264" "$run/C0001.MP4" --clip-number 1 --moving-bars
python3 -B tools/a7r2_beaune_check.py "$card" "$run/stream-0002.h264" "$run/C0002.MP4" --clip-number 2 --moving-bars
for f in "$run/C0001.MP4" "$run/C0002.MP4"; do
  ffprobe -v error -show_entries stream=codec_name,width,height,avg_frame_rate,nb_frames,sample_rate,channels,duration "$f"
  ffmpeg -nostdin -v error -xerror -err_detect explode -i "$f" -map 0:v:0 -map 0:a:0 -f null -
done
```

For the DSP check only, set `PRISM` to a research checkout at
`0dbc1882166d16a08a26a9eda201aefd6950e6be`, `A7R2_SABIN` to the extracted
4.01 SABIN directory and `SNAPSHOT` to a private capture of 0x340 bytes
at guest physical address `0x83e81a00` with the pending requests above.
Run from the external emulator tree. Keep the capture and binaries local.

```sh
PYTHONPATH="$PRISM" python3 -B tools/a7r2_zoom_replay.py --stop --sabin-dir "$A7R2_SABIN" "$SNAPSHOT"
```

## Comparison sources

- Oein's A5000 [thumbnail](https://github.com/Oein/a5000-emulator/blob/05742f1/docs/RE/movie/0009.%20final-gop-and-thm-thumbnail.md)
  and [second-clip](https://github.com/Oein/a5000-emulator/blob/05742f1/docs/RE/movie/0010.%20clip-end-silence-second-clip-and-other-formats.md)
  investigations suggested separating preview completion from audio release.
- AlphaPrism's [readiness trace](2400027-movie-start-readiness.md),
  [audio delivery study](1300023-avcam-audio-stop-delivery.md),
  [MBP accounting](3600027-vcdcodec-mbp-lengths.md) and
  [A6400 IMOLA model](https://github.com/AlphaPrism-dev/emulators/blob/397cf29/emulators/qemu-a6400/qemu-overlay/hw/misc/cxd90045_imola.c)
  informed the comparisons. The 7RM2 uses the external Beaune PCIe path.
- [Gimmer268's 4.01 cross-reference tool](https://github.com/Gimmer268/lzpt-tools/blob/a8e4b71/research/tools/avcam_xrefs.py)
  helped locate SA3 references in the matching firmware.
