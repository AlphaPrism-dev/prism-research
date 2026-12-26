# E2300044 — Why the ILCE-6400 movie can have twice as much audio as video

2026-12-26. Verified offline on the ILCE-6400 v2.00 packaged updater and
the `sony-a6400` QEMU machine. This is a measurement of guest-authored
XAVC S files and an experiment on model timing. No physical input,
camera writes, patched firmware, new libmpr function grade or claim of
sensor output.

**The three track durations can agree without changing the muxer.** On
this stock XAVC S HD 60p route the model supplies about 30 pictures per
virtual second. The file advances one 60,000/1,001 picture per coded
sample. Supplying 48,000 stereo PCM frames every virtual second gives
the recorder too much audio. Linking the 24,000-frame supply to the
existing exclusive STOP handling fixes the short examples. It still
overshoots in longer recordings when late callbacks move the next
frame deadline. Keeping the scheduled frame phase fixes that example
as well. The audio timer can independently change how much is left
to drain.

Three different lengths matter. A 90-picture recording has a video
duration of 90,090 ticks and an equal real-time metadata duration at
60 kHz. It needs 72,072 **stereo frames** at 48 kHz. Its one-picture
edit can leave a host player displaying 89 pictures. A gap of 1,001
video ticks cannot explain the measured audio excess of 80,910 to
84,510 ticks in the original 90-picture controls.

## Inputs and setup

The [reader](../../tools/research/libmpr_stock_media_timeline.py) needs
one regular, independently identified MP4 file plus `ffprobe` and
`ffmpeg` on PATH. The analysis does not need a camera, QEMU, private
directory layout, device node or another PR. Use `mp4_sha256` from
[the clip ledger](manifests/2300044-tracks.csv) when checking an
original file. For a new acquisition record its SHA-256 independently
before running the reader. A different run receives its own identity.
Use the research repository root and the project's Python environment.

```sh
python -m unittest -q tests.test_libmpr_track_clocks
python -m tools.research.libmpr_stock_media_timeline "$clip" --tracks "$expected_sha256" > "$out/track.json"
shasum -a 256 "$out/track.json"
```

The JSON stdout hash includes a final LF. `--tracks` permits 30 through
3,600 coded pictures in steps of 30, at most 120 seconds of audio,
at most 3,600 chunks per track and a 32 MiB input. The older directory
audit retains its 30/60/90 selection. The new cohort is independent of
the earlier 21 inputs from [E9890](9890-libmpr-retained-avc-count-and-media-timelines.md).
Those private files were unavailable here. Their historical ledger was
left unchanged.

The measurement host was macOS arm64 with CPython 3.15.2 and optimized
3.13.18 in reversed traversal within each batch. The two traversals gave identical JSON
bytes for each file. FFmpeg and FFprobe were 9.0.2, executables
`7f6028378534aa10a2dfa07d807ddcc0d18c869bf5c2f64c89efcc18ee88c4ee`
and `bfe676bfc3a889bebe63af07c71a926a6167f568c7a932a79c2f1fe51ae6d5a1`.
The reader checks the time bases, edit policy and synthetic content.
Other host demuxers can present a different number of pictures.

### What the checker measures

1. Walk the movie, media, track and edit headers. Require exactly one
   `vide/avc1`, one `soun/twos` and one `meta/rtmd` track. Check the
   60 kHz movie duration against the maximum track duration. Require
   a single unit-rate edit per track and exact integer agreement of
   `tkhd`, `mdhd`, `elst`, `stts` and `stsz`. The PCM sample entry
   specifies stereo, 16 bits and 48 kHz. Real-time metadata records are
   1,024 bytes each. The selector does not parse their contents.
2. Expand `stsc` against `stco` in table order. Require nonempty,
   disjoint extents within the single `mdat`. Physical alignment gaps
   are allowed. Compare FFprobe video packet offsets, sizes, presentation
   and decode timestamps, key flags and duration with the original
   tables. A composition-offset table is unexpected in this cohort.
3. Require the first video packet at PTS/DTS −1,001 with a discard flag.
   Decode with the edit list enabled and ignored, in passthrough mode,
   checking every presentation timestamp, size and frame digest. The
   original edit was already identified in
   [E0804](0804-qemu-xdmac-descriptor-chain-movie-p-samples.md).
4. Concatenate only the indicated audio extents. Check the stereo words
   against the synthetic oscillator as described below. Keep the signed
   quantity `sound_ticks - video_ticks`. The movie duration alone would
   hide a short audio track.

[The file ledger](manifests/2300044-tracks.csv) retains the acquisition
and whole-file identities, both elementary payload hashes, the raw
track lengths, terminal audio chunk, sync count and edit and first-video
offsets. [The timing runs](manifests/2300044-clocks.csv) also retain the
QEMU executable and stderr identities, XML and thumbnail checks, command
observations where available, and paused frame counters. Empty cells
mean unobserved. `capture_sha256` is the capture JSON for sampled runs
and the entire movie-flow JSON stdout for unsampled WBI runs.
[The period ledger](manifests/2300044-periods.csv) contains virtual
nanoseconds. Its timing windows exclude draining audio after STOP.

## File observations

The first 21 runs are the R/G/F/W card exports from
[the separate EC study](https://github.com/AlphaPrism-dev/prism-research/blob/63f5cc0c5b8408db418bdb9da94b4b36c4a94f1b/docs/evidence/manifests/6400003-ec-grid-return.csv).
The next nine, prefixed `fill-`, are the independent thumbnail
[fill controls](https://github.com/AlphaPrism-dev/prism-research/blob/63f5cc0c5b8408db418bdb9da94b4b36c4a94f1b/docs/evidence/manifests/6400004-qemu-movie-fill.csv).
All were checked against those file pins. All 30 have longer sound
tracks, including the builds where the guest could not finish the
thumbnail. The two outcomes are separable.

| Cohort | Files | Coded | Displayed with edits | PCM frames |
| --- | ---: | ---: | ---: | ---: |
| R/G/F/W | 21 | 1,800 | 1,779 | 2,760,480 |
| Thumbnail controls | 9 | 750 | 741 | 1,147,680 |
| New timing and transfer experiments | 33 | 32,730 | 32,697 | 26,731,056 |
| All complete files | 63 | 35,280 | 35,217 | 30,639,216 |

Every decoded picture is 1,920 × 1,080 YUV420P, exactly 3,110,400
bytes of value 128. Its SHA-256 is
`00d2ed0a6c04c0d97f3a8085194d956a6892c87f1657ae422307dbd924f68040`.
The AVC payload hash was the same for every file of a given coded
length. This identifies the neutral encoder model. QEMU's display can
show color bars while the recorded movie stays neutral. No evidence of
a live image reaching the encoder follows from successful decoding.

Every video and metadata chunk contains 30 samples. Each of the 1,113
nonfinal audio chunks contains **24,016** stereo frames, eight short
of the 24,024 corresponding to 30 coded pictures. For K chunks and
equal total durations the last audio chunk must therefore contain
`24024 + 8 × (K − 1)`. The 90-picture matched files end with 24,040,
the 300-picture examples with 24,096 and the 2,910-picture example
with 24,792. At 90 pictures the baseline instead ends with 88,768 to
91,648. The excess is concentrated in that final chunk.

### The sample payload is an independent control

For the synthetic test input, table `sine32` in
`hw/misc/cxd90045_audio.c` has 32 left/right pairs indexed by `i` and
`(i + 8) mod 32`. The integer phase step is 300 in units of 1/1,024 of
a table entry. The period is 8,192 stereo frames. The model source
used to derive the reference has SHA-256
`bfa49f26bcf5e3abde134974290898532785922579ad0f84c253b9f3cc65820b`.
The reader compares the digest of the 32 distinct four-byte pairs
sorted lexicographically in each byte order. For a periodic stream
it checks the full canonical big-endian period digest after undoing
the starting rotation, then the entire sequence through its last
partial period. Index `floor(300 × j / 1024) mod 32` at position `j`
reproduces the canonical reference. The phase is a sample offset
modulo 8,192. It cannot identify an absolute microphone start time.

The 11 `prior-old` clips have a `twos` entry but carry the little-endian
pair alphabet. Their nonzero prefixes do not repeat exactly after 8,192
frames. The older implementation uses a shared oscillator and does not
swap the words before handing them to the encoder. The byte-order result
is direct. The attribution of individual discontinuities to a particular
DMA channel is unresolved. The other 52 files match the big-endian
oscillator and its period exactly up to the end or the terminal zero
unit. All 45 files with unequal durations end in **1,440 all-zero
stereo frames**. No matched file has that tail. Zero frames cannot
occur in this quadrature pair alphabet. This discriminator is specific
to this synthetic source.

## Separate pacing, STOP handling and late timers

### Short recordings

The original board leaves `movie_clock` disconnected on ILCE-6400.
The existing IMOLA helper returns 48,000 with no link and 24,000 for
the stock HD60 timing through a link. AudioIp uses that rate for the
PCM write pointer. SA3 consumes up to 1,440 frames per access unit (AU).
Its period is 30 or 60 ms of **virtual** time. The declared file rate
stays at 48 kHz. A linked type 6 LPCM STOP command `0x43` supplies an
exclusive 64-bit position at +8. The earlier linked implementation uses
it only if it is ahead of the published position and the gap fits in
the 1,105,920-byte input ring. Its fallback appends a full silent AU.
The A7C results in [E0892](0892-ilce-7c-203-self-timer-and-media-output.md)
were a lead for this experiment, not evidence for the ILCE-6400.

The four arms used the same boot recipe, original application and
backing images. Two factors were varied in private model builds.
L0 leaves IMOLA disconnected and L1 connects it to both consumers.
R24 and R48 denote the selected **supply**. L1AUTO uses the existing
selector. In a1 the host observed only the seven paused samples and
the files. In a2 a second extraction and the opposite traversal added
a diagnostic line on each START, STOP and final write. That log reports
the guest request before the model chooses a tail.

| Arm | a1 coded / PCM | a2 coded / PCM | a2 STOP request | Published before STOP | Final AU |
| --- | ---: | ---: | ---: | ---: | ---: |
| L0R48 | 90 / 139,680 | 90 / 138,240 | 72,072 | 136,800 | 1,440 |
| L1R48 | 90 / 136,800 | 90 / 138,240 | 72,072 | 136,800 | 1,440 |
| L0R24 | 90 / 69,120 | 60 / 44,640 | 48,048 | 43,200 | 1,440 |
| L1AUTO | 90 / 72,072 | 90 / 72,072 | 72,072 | 69,120 | 72 |

Holding the wall time constant does not fix a frame count. The decisive
comparison is with the actual requested endpoint within each run. L1AUTO
had 2,952 remaining in a2. Two full AUs and a final 72 reach the
requested value exactly. R24 without the link fell short by 2,952 and
3,408 sample frames in a1 and a2 respectively. In a3, both R24 arms
already had 239,040 at STOP for 300 pictures. A full fallback AU reached
240,480, 240 too many. The linked last 1,200 gave exactly 240,240.
In a4 the plain L1AUTO build stored 330 pictures with 264,264 stereo
frames. The short data support both a pacing effect and a separate
decision at STOP.

### A longer recording falsifies the short-run explanation

In a5 the same two 24,000 arms ran with a 205-second first host dwell.
L0R24 produced 1,800 pictures, 30.030 seconds of video and 30.450
seconds of audio. **L1AUTO also failed.** At 1,890 pictures the guest
requested 1,513,512, but SA3 had already produced 1,530,720 and
appended 1,440 more. Video lasted 31.5315 seconds and audio lasted
31.9200 seconds. A longer wall wait could not remove those samples.

In a6, instrumenting the linked build at the picture result and
at each audio write gave 1,830 pictures, mean adjacent spacing
34.322125 ms, and 1,029 full AUs before STOP, mean spacing
60.815331 ms. Against the 33.367 and 60 ms nominal periods, the ratios
differ. Track timing from the movie headers alone cannot tell which
timer is losing phase.

### Cross the two rearm rules

For a7 the link and supply are fixed. The first letter changes SYSV's
`vtick`, the second changes the active SA audio timer. R schedules
`now + period`. A uses `old_deadline + period` if that is later than
`now + guard`, otherwise it starts a fresh period. The guard is 200 µs
for a SYSV pulse and zero for audio. No catch-up callbacks are emitted.
The first deadline is always relative. There were no missed-period
rebases in these windows. Every adjacent encoded picture mapped to the
next VD without a skipped or repeated VD.

| Arm | Pictures | Mean picture / AU, ms | PCM before STOP | Requested | PCM in MP4 | Sound minus video |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| RR | 1,770 | 34.346558 / 60.792632 | 1,434,240 | 1,417,416 | 1,435,680 | +380.5 ms |
| RA | 1,800 | 34.298034 / 59.999413 | 1,476,000 | 1,441,440 | 1,477,440 | +750 ms |
| AR | 1,860 | 33.367147 / 60.813769 | 1,464,480 | 1,489,488 | 1,489,488 | 0 |
| AA | 1,860 | 33.367108 / 60.000374 | 1,484,640 | 1,489,488 | 1,489,488 | 0 |

Keeping only the audio phase increased the gap. Keeping the frame
phase by itself was sufficient in this set. AR needed to drain 25,008
frames in 18 AUs. AA needed 4,848 in four. Both ended in 528, with
identical elementary streams. This does not establish that either
rule is sufficient for every guest schedule.

To reproduce the timing accounting, record `now, due, next` at each VD
and active encoder callback. Check that the next row's `due` equals
the preceding `next`. Record an increasing picture index at the IMOLA
result, and cumulative PCM count and increment at each SA write.
Associate a picture with the most recent preceding VD. Compare the
first through last picture interval with the corresponding VD span
plus the difference in endpoint phases. Count audio intervals between
the first and last full AU at or before STOP. No wall timestamp is
used for these means.

The `slip_ns` columns sum per-callback lateness, excluding the last
callback. Only R adds that sum to the sequence of deadlines. For RR,
1,769 VD intervals accumulated 1,733,185,914 ns while 995 audio
intervals accumulated 787,419,916 ns. For A, lateness still exists but
only the endpoint difference enters the span when there are no rebases.
Consequently the sum of lateness in an A column is **not** timeline
drift. The raw timing endpoints, extrema, late counts and period counts
are in the [period ledger](manifests/2300044-periods.csv).

### Separate guest evidence

The original producer is independently replayable in
[prism-research #1658](https://github.com/AlphaPrism-dev/prism-research/pull/1658).
With unmarked progressive events, equal initial PTS words and this
profile it truncates at 90 kHz and again at 48 kHz. The 21 a-runs in
this note are also the 21 saved comparisons there. Do not double-count
them. No predicted position was seeded into the timed model.

The six `o` runs below are additional controls. At `recB` the retained
prefix was `0x35, 8`. At `after` and `settled` the channel-zero input
counter at `0x6412d74c` selected the same 16-byte command
`(0x43, 16, stop)` at `0x640d76cc`. Treat those fields as little-endian
u32, u32 and u64. Both counters at `0x640d76b8` were zero in the
later cuts. These are command residues. The three cuts per run matched
the original ORIL executable over `[0x635c7000,0x63dd6000)`. At the
[original replay revision](https://github.com/AlphaPrism-dev/prism-research/blob/4d0716a0726b27df1daafe00f8367095750d4e34/tools/research/avcam_audio_stop.py),
`python -m tools.research.avcam_audio_stop "$image" 1860 300 240 2910 300 1740`
produced LF CSV SHA-256
`c8caa495efc9f369a02cf8defad9af278f7a8d7238dbe5de075d01a554254240`
on both extractions. All 12 later command checks agreed with the
prediction, including the two empty files. A matching residue does not
prove that the message was serviced.

### Empty files are an independent outcome

The a3 L0R48 and L1R48 cases each requested 240,240 with 473,760
already emitted. Both ended at 475,200 in the model. Both had
a **zero-length directory entry** for `C0001.MP4`, no clip XML, a
73,628-byte thumbnail and a late count triple of 2/2/2. The unmodified
a4 ORIGINAL control was also empty with an 85-second final dwell.
The last sampled frame was 2,117. The two controls `o1-stock` and
`o2-off` reproduced that empty-file pattern on the split repository.
These five entries have no decodable tracks. Their empty-content
digests are retained separately in the timing ledger. No duration is
ascribed to them. The file observations alone do not identify the
missing firmware event, a deadlock or an infinite wait.


## Reproduce the experiment

### Model and launch identities

The ILCE-6400 v2.00 updater extracts were independent copies of the
same Sony release. The ORIL image, its matching WBI partition, logging
input and packaged manifest have these SHA-256 identities.

| Input | SHA-256 |
| --- | --- |
| `av-cam.bin`, 16,674,456 bytes | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `0700_part_image/dev/nflasha5` | `19a702b030306a32f4287131da314e5c89d66163997f0f9a23b0967981b0001b` |
| WBI `/setting/ulogio.bin`, 3,772 bytes | `a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44` |
| Packaged data manifest | `bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148` |
| Fresh 4 GiB FAT32 card before sampled runs | `8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2` |

Use a local updater, the repository prerequisites, dosfstools 4.2,
mtools 4.0.50 and a native QEMU build. Run the research commands
from the repository root. `UPDATER` means the absolute path to the
extracted `firmware.tar_unpacked` directory. Use new private output
directories and absolute paths without spaces. The input identity
table is a prerequisite for reproducing this particular observation.

```sh
set -eu
umask 077
mkdir -p artifacts/analysis
work=$(mktemp -d "$PWD/artifacts/analysis/track-time.XXXXXXXX")
data="$work/data"
ulogio="$work/ulogio.bin"
LC_ALL=C.UTF-8 LANG=C.UTF-8 python -m tools.research.qemu_packaged_inputs "$UPDATER" "$data"
python - "$UPDATER" "$ulogio" <<'PY'
from pathlib import Path
import hashlib, struct, sys
from tools.research import wbi_logging_trace as wbi
src = Path(sys.argv[1]) / "0700_part_image/dev/nflasha5"
raw = src.read_bytes()
if hashlib.sha256(raw).hexdigest() != "19a702b030306a32f4287131da314e5c89d66163997f0f9a23b0967981b0001b":
    raise ValueError("unexpected WBI")
mem = wbi.PackageMemory(raw)
ptr, count, name = struct.unpack("<III", mem.read(wbi.STATE_PHYSICAL, 12))
if count != 3772 or mem.read(wbi.cached_physical(name), 20) != b"/setting/ulogio.bin\0":
    raise ValueError("unexpected logging descriptor")
blob = mem.read(wbi.cached_physical(ptr), count)
if hashlib.sha256(blob).hexdigest() != "a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44":
    raise ValueError("unexpected logging input")
with Path(sys.argv[2]).open("xb") as file:
    file.write(blob)
PY
```

Both source families used upstream QEMU 11.1.3 commit
`005c61c0ef6f6ae615283440b4bb7be51b2c6ddd`, the corresponding
`emulators/qemu-a6400/setup-qemu.sh` and a fresh dependency checkout.
Configure in its build directory with `../configure --target-list=arm-softmmu
--enable-plugins --disable-werror --disable-docs --disable-sdl --disable-cocoa`
and build `ninja qemu-system-arm qemu-io qemu-img`. Different host builds
get different executable identities. The binary hashes in the ledger
identify what actually ran.

### Sampled runs a1–a7

The initial overlay tree `65835897baaf27ed94adb1128432a8f8de601acd`
and launcher come from research commit
`c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`. The unmodified build
is `98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50`.
For the arms, compile separate scratch copies of only the relevant
model translation units with the build's existing flags and relink.
The research tree's frozen emulator source remains untouched.

- In `hw/arm/sony_a6400.c`, L1 uses the existing IMOLA link for the
  active `sony-a6400` profile in addition to the pre-existing A7C case.
  L0 preserves the original selection. In `hw/misc/cxd90045_imola.c`,
  L0R24 and L1R48 return 24000 and 48000 respectively at the entrance
  to `cxd90045_movie_pcm_rate`. L0R48 and L1AUTO leave its result
  unchanged. Use these only as isolated control builds.
- For a2, a3 and a5 record the initial PCM position, pacing, ring size,
  type and link at `COMMAND_START_ENCODE` in `cxd90014_sa.c`. Record
  `ldq_le_p(qbuf + off + 8)` and `aud_pts_48k` before the STOP branch.
  Record the gap on the drain path and the final total and AU size at
  the two terminal writes. a6 adds a virtual timestamp for START, STOP,
  the PCM increments and `enc_frame_idx` at the IMOLA picture result.
- a7 adds `due` to the scratch state of `cxd90014_vph.c` and SA3.
  Set it to the initial deadline on SYSV enable/reset and encoder START.
  Apply the two rearm rules above independently to the VD callback and
  the active audio callback. Record `now`, `due` and the chosen next
  deadline before replacing `due`. Keep the existing 33,367,000 ns and
  60,000,000 ns periods. No snapshot was restored across these builds.

The driver was the no-plugin control path of
[the E6400002 acquisition](https://github.com/AlphaPrism-dev/prism-research/blob/1e5fa5c6cb8ad0727dde83af23ddacbf6d78e944/tools/research/qemu_ec_capture.py)
at `1e5fa5c6cb8ad0727dde83af23ddacbf6d78e944`, SHA-256
`f1fde17b4c455c65d7ed8e8da5574c12dac230b6b6acb06967a6ce8366c4f92a`.
The driver and profile can be read from that commit independently of
the file checker. The unmodified a1/a2 timing is selected with
`python -m tools.research.qemu_ec_capture "$UPDATER" "$run" --qemu-dir "$build" --data-dir "$data"`
in that revision. Use the same control path with the following
replacement dwells for the other arms. These runs include QMP pauses.
None enabled instruction probes, single stepping or the gdbstub.

| Group | First MOVIE settle, host seconds | Final wait, host seconds | Extra model logging |
| --- | ---: | ---: | --- |
| a1 | 10 | 18 | none |
| a2 | 10 | 18 | start and stop |
| a3 | 34 | 18 | start and stop |
| a4 | 34 | 85 | none |
| a5 | 205 | 35 | start and stop |
| a6 | 205 | 35 | plus packet times |
| a7 | 205 | 35 | plus callback deadlines |

After reaching live view, pause for `booted`, insert the virtual card,
wait for the guest media preparation and wait eight seconds. Sample
`preview` and `previewB`, waiting 1.7 seconds after each. Send MOVIE
with the first settle above. Sample `recA` and `recB`, waiting 2.4
seconds after each. Send MOVIE again with a 10-second settle, sample
`after`, wait the final dwell and sample `settled`. The sampled paths
use `-icount shift=0,sleep=on`, no network, powered sub-micro inputs,
no lens, the UC2 preset, the modeled U3 card, bars, the HLE codec
and `cxd90045-campig.iif1-model=on`. The guest application owns the
recording, container writes and metadata.

After QEMU exited cleanly the FAT32 start in the MBR was sector 8,192
at 512 bytes per sector. Only read **closed, disposable QEMU images**.
Use the actual offset and a fresh output directory. For these files
`mtype -i "$run/sd.img@@4194304" ::/PRIVATE/M4ROOT/CLIP/C0001.MP4`
exports the payload to stdout. Capture it as binary data. Check command
success, byte count and identity before decoding. A successful export
of zero bytes differs from a missing directory entry. Check the
`C0001M01.XML` companion and `THMBNL/C0001T01.JPG` separately.


### Independent builds from the emulator repository

The maintained board now lives in
[AlphaPrism-dev/emulators](https://github.com/AlphaPrism-dev/emulators/pull/21).
The split-repository control used revision
`397cf29fbb9f26719e746aa5bb384d2c47fe715c`. The tested proposal is
[9d7476ba](https://github.com/AlphaPrism-dev/emulators/commit/9d7476ba1634937e267cb3925298cd442374dd1a).
The launcher SHA-256 for the switch is
`62e5945bb1762db396c3afeb2e180eb37ad6bf09fd3cad8475a90b55303a737e`.
The original firmware and packaged data did not change.

The `o` series repeats the same seven-sample procedure with the
split-repository launcher, the exact rear-panel helper and QMP
`qom-get /machine movie-60p-clock` on the builds that expose it.
The new receipt schema is `A6QPH001`. These are separate acquisition
records, outside the E6400002 profile. Set `MOVIE_60P_CLOCK=1` only
for `on`. The final dwell is 35 seconds.

| Build prefix | Policy | Sampled outcome |
| --- | --- | --- |
| `722aeaa0` | Unmodified split control | o1-stock, 300 inputs, empty MP4 |
| `8d42ca7d` | Both phase rules and the IMOLA link | o1-on, 1,860 pictures, 1,489,488 stereo frames |
| `aa1fe08c` | Also checks the machine and reads the full 64-bit START | o2-off, 240 inputs and an empty MP4. o2-on and o3-on, 2,910 and 300 pictures with matching audio |
| `e505bf89` | Also synchronizes DMA, corrects the already-reached STOP case and waits for real descriptor drain | o4-on, 1,740 pictures, 1,393,392 stereo frames |
| `03bf06a1` | Also holds one live AU until more input or STOP and protects against rebinding | Standard WBI runs below |

These are successive builds. Only the last one is the proposed
emulator commit. A model-only test exposed a phase boundary that
put an AU 24 samples past the requested endpoint at the 570th VD.
A pending descriptor could also disappear on a ring rebind. The
proposal reserves one live AU when a matching DMA channel is active.
It never rewrites an already published packet. Insufficient data
delays a publication. An unsupported or already passed endpoint is
reported without an invented completion. Existing units can still be
read from a stopped ring. The one-unit lookahead is a model assumption.
There is no assertion that a camera's DSP implements that delay.

### No-plugin WBI verification without the seven memory pauses

Set `ALPHAPRISM_EMULATORS` to the root of the split repository and
`A6400_QEMU_DIR` to the corresponding build tree. With the verified
inputs above, the short pair runs directly from the research root.
The default command records for 15 host seconds and waits 20 seconds
after the second MOVIE. Both cases use the same launcher. Each output
path must be new.

```sh
export PYTHONPATH="$PWD"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TMPDIR=/tmp
for clock in 0 1; do
    out="$(mktemp -d "$work/stock-$clock.XXXXXXXX")"
    MOVIE_60P_CLOCK="$clock" python -m tools.research.qemu_wbi_media_flows movie \
        --out-dir "$out" --data-dir "$data" --ulogio "$ulogio" > "$out.json"
done
```

For the longer cases the same function takes a first dwell of 205 or 340
seconds and a final dwell of 45 seconds. The firmware does not
run at wall speed. The function creates a disposable SD image and
reopens it only for export after terminating the guest.

```sh
for dwell in 205 340; do
    out="$(mktemp -d "$work/long-$dwell.XXXXXXXX")"
    MOVIE_60P_CLOCK=1 python - "$out" "$ulogio" "$data" "$dwell" > "$out.json" <<'PY'
from pathlib import Path
import json, sys
from tools.research.qemu_wbi_media_flows import run_movie_flow
print(json.dumps(run_movie_flow(Path(sys.argv[1]), Path(sys.argv[2]),
    record_s=int(sys.argv[4]), stop_settle_s=45, data_dir=Path(sys.argv[3])), indent=2))
PY
done
```

The measured process environment contained only PATH, HOME, TMPDIR,
the locale, `PYTHONDONTWRITEBYTECODE=1`, the checkout's `PYTHONPATH`,
the two build roots, `A6400_QEMU_VERSION=11.1.3` and the policy switch.
The WBI flow source at `c9acb6db` has SHA-256
`6997e823280a17851cee1ddb701af421be824ceb18c0d5e804f8c1b2aa2a67ed`.
The short receipts use the CLI's printed JSON, the longer ones the
function's JSON with two-space indentation. Each exported file under
`export_movie/PRIVATE/M4ROOT` was checked against a separate direct
read from `sd_movie.img`. The `Duration` value of the companion XML
matched the coded video count. No TCG observer, timing diagnostics,
debugger or postprocessing of the MP4 was used on this route.

| Build | Switch off, pictures / PCM | Switch on, pictures / PCM |
| --- | --- | --- |
| `aa1fe08c` | wbi-2, 60 / 90,720 | wbi-1, 90 / 72,072 and wbi-3, 1,830 / 1,465,464 |
| `e505bf89` | wbi-5, 60 / 90,720 | wbi-4, 90 / 72,072, wbi-6, 1,710 / 1,369,368 and wbi-7, 2,910 / 2,330,328 |
| `03bf06a1` | wbi-11, 90 / 138,240 | wbi-9, 90 / 72,072, wbi-8, 1,710 / 1,369,368 and wbi-10, 2,850 / 2,282,280 |

The last short pair gives 90 coded pictures in each file. Both have
the same elementary video. The off control has 2.8800 seconds of sound
against 1.5015 seconds of video. The on case has 1.5015 seconds in all
three tracks. The two longer recordings on the proposed build give
28.5285 and 47.5475 seconds in all three tracks. All three have
continuous model PCM through the endpoint. The signed difference
test, separate synthetic file fixtures and [ledger tests](../../tests/test_libmpr_track_clocks.py)
can be repeated without a firmware image or decoder.

## Limits and next boundary

- Treat timing traces, paused samples, successful media files and
  independent instruction replays as different observations. The
  30 earlier files, 21 timing trials, six later sampled
  controls and eleven WBI runs give 68 observations, 63 nonempty
  files and five zero-length entries. Raw images, PCM, frame dumps
  and logs are private.
- A timing match for the retained files does not establish a bounded
  error at every possible STOP phase. The supply and scheduling rules
  are explicit QEMU policies. An end already passed cannot be repaired
  by adding another AU. DMA underruns and long gaps can require a new
  capture. No assumption of continuous real-time behavior is justified.
- This cohort uses the simple HLE encoder with no B pictures. The
  reader deliberately rejects composition offsets. A reordered stream
  needs a separate composition-time analysis. Physical microphones,
  real scene content, other camera models and file playback on a camera
  have not been tested.
