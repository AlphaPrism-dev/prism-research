# E1300022. How the ILCE-6400 chooses the XAVC S audio stop sample

2026-12-26. Verified offline on the ILCE-6400 v2.00 updater build. The
original YC event action at `0x63c3bb74` requests an **exclusive PCM sample
position**. For progressive 60000/1001 video, unmarked events, equal initial
PTS words and 48 kHz audio, it performs two integer conversions.

```text
T(N) = floor(N × 90000 × 1001 / 60000)
S(N) = floor(T(N) × 48000 / 90000)
```

Here N is the caller's frame target. T counts 90 kHz ticks. S counts stereo
sample frames from the common origin. At N = 5, truncating 7,507.5 ticks
gives **4,003** samples. A single division would give 4,004. At N = 2,
3,003 ticks convert to 1,601.6 samples and the firmware keeps **1,601**.

| N | T(N) | Previous codec position | Requested S(N) |
| ---: | ---: | ---: | ---: |
| 2 | 3,003 | 800 | 1,601 |
| 5 | 7,507 | 3,203 | 4,003 |
| 60 | 90,090 | 47,246 | 48,048 |
| 90 | 135,135 | 71,270 | 72,072 |
| 300 | 450,450 | 239,438 | 240,240 |
| 330 | 495,495 | 263,462 | 264,264 |
| 1,800 | 2,702,700 | 1,440,638 | 1,441,440 |

The [saved runs](manifests/1300022-audio-stop.csv) separate the request
from the amount written. All 21 retain the predicted 16-byte SA command.
Of the 18 nonempty MP4s, six contain exactly S(N) PCM frames, ten contain
more and two contain fewer. Three other cards contain zero-length entries.

## Inputs and setup

The [stock replay](../../tools/research/avcam_audio_stop.py) needs only
the original `av-cam.bin`. It reuses the `avcam_leaf_specs` image check.
The linked multi-image harness also needs kernel modules and a preset.
This smaller harness uses Unicorn's Cortex-A9 CPU model for ARM and
Thumb execution, private caller objects and a 12,000-instruction bound
per call. It rejects a wrong image, count or exit PC, including under
`python -O`.

Use the repository dependencies and an already unpacked updater, or use
the local `fwtool.py` checkout and the following commands from the repo root.
The unpacker derives the output directory from the installer basename.

```sh
python -m pip install -r requirements.txt
python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe
image=firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin
python -m tools.research.avcam_audio_stop "$image"
python -O -m tools.research.avcam_audio_stop "$image" 11 13 15 19 25 37 43 173 191 295 335 347 349 1775 1805 1835 1865 1895 10000
python -m unittest -q tests.test_avcam_audio_stop
```

Both extractions are 16,674,456 bytes, ORIL v4 at `0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
Python 3.15.2 and optimized 3.13.18, both with Unicorn 2.1.4 and Capstone
5.0.9 (binding 5.0.7), reproduced the following SHA-256 values for CSV
stdout with LF endings.

| Counts | SHA-256 |
| --- | --- |
| 17 defaults | `949ab544b8cb2e1a7d1661e2ddfd396e1f5711e040380d406a921bba2c4794c9` |
| 19 additional counts above, held out from the default list | `537ca477afaa95fccd05b24fa1dce7d7c368d95e6be50b29f1f140d8c1fe28d9` |

The additional counts exercise off-grid truncation and the 10,000-event
replay bound. They are synthetic inputs. All recorded target counts are
multiples of 30 and by themselves cannot distinguish the two formulas.

## Original code path

Addresses below are ORIL virtual addresses. Fields are little endian.
The input object I contains YC at I+8 and audio A at I+0x1838.

1. **Set both targets.** The handler at
   [`0x6369ffcc`](9635-avcam-p2b-completion.md) reads the first u64
   of the timing record (`param.num_of_frames`). Its ordinary call at
   `0x636a027e` enters `0x63678dd8`. The two calls at
   `0x63678e20/32` pass N to the [video helper](2340-avcam-frame-count-scaling-and-retained-minimum.md)
   and `0x63c3b7e6`. In this profile YC+0x38 and A+0xc0 both receive N.
   The video whistle-stop record `0x2103/0x10b` also carries N at +0x10.
2. **Count and compare.** Each `0x6367b1cc` suffix supplies an unmarked
   event to `0x63c3b7be`. The ACTIVE table at `0x64517624` selects
   `0x63c3b72d` (Thumb), leading to `0x63c3bb74`. It increments u64 C
   at A+0xc8 and, for a nonzero event byte, u64 D at A+0xd0. In progressive
   mode it converts C and tests C−D for equality with the target. An
   overshoot misses. One marked event from `0x6367a97a` with target 5
   moves the trigger to event 6 and the request to 4,804.
3. **Convert.** `0x63c3bb4e` calls `0x63678c78`. Selector 5 at A+0x50
   gives 60000/1001 through `0x63678c0c`. The first quotient is observed
   in r0/r1 at `0x63c3bb5a`. The guest adds A+0x28 and subtracts A+0x20
   before `0x63678974` converts ticks using A+0xb8. That routine scales
   whole seconds and the remainder separately. All three unsigned divisions
   use `0x63ac4100`. The equations above assume no overflow.
4. **Select the stop.** A preceding ordinary event saves its result through
   `0x63c3bc3e → 0x63c3a5d8 → 0x63c39a36` at codec-audio +0x63c0.
   On equality `0x63c3bbfe → 0x63c3a66e → 0x63672794` passes the new
   S in r2/r3, low word first. The prior field still holds S(N−1) at the
   send boundary. Changing that field to 7 or `0xbeadcafe01234567`
   before event 60 left the request at 48,048.
5. **Pack and dispatch.** `0x63c39e6c` builds a 24-byte `0x2103/0x305`
   record with target zero at +8, padding at +12 and S at +16.
   `0x63a92bfc` copies it into an envelope. Both sends end before OS
   allocation at `0x63a93972`. Across that transport cut the audio
   receiver suffix at `0x639dfa6e` unpacks the same envelope on another
   stack. `0x639df880` routes it to the [controller](6008-avcam-2f-8-tags-and-26-functions-spec-ready.md)
   at `0x639dc108`. The table branch at `0x639dc13e` selects
   `0x639dc2c2`. Event 4 reaches `0x639de698` through `0x63d60fa2`.
   The state-5 row selects `0x63d6073f` and advances ENCODING (5) to
   TO_STOPPED0 (6).
6. **Append and flush.** `0x63d5f522 → 0x63d5f416` builds the SA command.
   The fields are u32 ID 67 (`0x43`), u32 size 16 and u64 S.
   `0x639d5eb8` selects the `COMMAND_STOP_ENCODE` branch at
   `0x639d6a9a`. The copy at `0x639d6e98` appends it to driver +0x30.
   A separate invocation of `0x63d5f092 → 0x639d7194` copies the command
   to shared base +0x10c. The stores at `0x639d722a/2c` clear the local
   count and used size while leaving the bytes intact. The replay ends
   this call before notification at `0x639d725e`.

**Why exclusive.** A separate input-buffer suffix at `0x63678ce8` calls
the original converter for N−1 and N. At the descriptor call `0x63678d2e`
the start in r2/r3 equals the previous codec position and the length on
the stack equals S(N)−S(N−1). The public replay checks that start plus
length equals the command value. A further 14 private descriptor trials
through `0x63c3ba3c` include N = 346, where the 1,105,920-byte PCM ring
splits 801 stereo frames into 820 and 2,384 bytes.

## Saved QEMU comparisons

The [ledger](manifests/1300022-audio-stop.csv) pins each capture, QEMU
executable, stderr, five RAM cuts, FAT directory entry and each nonempty
MP4 by SHA-256. Its SHA-256 is
`cabbf6b914cfb3e9587d7d9b737d743edcd52cf2968e45b7216c853e8907a772`.
All 21 completed captures have schema `A6ECF004`, input pin
`8ca01dc27e0e9dcec1990ab0fc326e18c9e724f74f6aaeab748847c8cf0a3797`
and no guest trace plugin. The code interval `[0x635c7000,0x63dd6000)`
matches the updater in all 105 cuts, excluding the mutable first page.
The cases use different host model builds. No new QEMU run was needed.

| Witness | a1–a4 | a5–a7 | What it establishes |
| --- | ---: | ---: | --- |
| Two later RAM cuts | 14 | 7 | Stable driver residue and finite controller state |
| `AVCLOCK` | 8 | 7 | Request read by the model, prior PCM position and tail |
| Additional `AVTIME` | 0 | 5 | Per-run model frame sequence and cumulative audio |
| Nonempty MP4 | 11 | 7 | Stored video and audio counts |
| Guest instruction trace of the saved run | 0 | 0 | Dynamic guest attribution relies on separate Unicorn calls |

The video witness is the channel-zero input counter at `0x6412d74c`.
The video task at `0x6411e678` points at +0x2fc to instance `0x6411e980`
during recording. Dispatch at `0x639e2da4` uses its `0x639c7ced` entry.
For message `0x103`, the store at `0x639d213e` increments the word at
instance +8+0xedc4 before downstream encode handling. The `0x10b` path at
`0x639d226c` leaves it unchanged. Paired dispatches verified this on
all 42 recA/recB cuts. Where a `0x103` record remained, its ordinal was
one below the counter in 23 short and eight long cuts. The other 11
contained different records. This counter measures requests.

The initial candidate search used the 11 nonempty short files. The three
zero-length cases and seven long runs were separate checks. For each
extraction the stock replay first produced predictions for 30 through 360
and 1,650 through 1,980 in steps of 30, plus each preceding count.
The counter rose from zero at previewB through recA and recB, then agreed
at after and settled. That final count selected the 16-byte command at
`0x640d76cc` in both later cuts of every run. The earlier prefix was
`0x35`, size 8. Driver `0x640d769c` +0x1c/+0x20 were both zero in
the later cuts, so these are **residual bytes**, with no pending command
inferred. The N−1 predictions missed every residue.

For each nonempty file, video `stsz` independently equals N. There is no
`ctts` and the video edit starts at 1,001 ticks, leaving N−1 coded
timestamps inside the edit. The sound track uses `twos` with four bytes
per stereo frame, `stts` delta 1 and a 48,000 Hz media clock. Counts
agree with chunk extents, `mdhd`, `tkhd` and the edit duration. The
60,000 Hz movie clock converts each sound count to 5/4 as many ticks.

### Short runs a1–a4

L0/L1 denote the host movie-clock link disabled/enabled. R24 and R48
identify the model's 24,000 or 48,000 pacing setting. AUTO uses the
linked selection. ORIGINAL is the comparison executable without the
study changes. The eight a2/a3 `AVCLOCK` observations record the SA
model's command value, its PCM position **before** choosing the tail and
its final position. All eight requests match the residue. All eight prior positions
differ from S. The a1/a4 runs have no such observer. A dash means
unobserved or unavailable.

| Run | N | Request | Model before → final | File PCM frames |
| --- | ---: | ---: | ---: | ---: |
| a1-L0R24 | 90 | 72,072 | — | 69,120 |
| a1-L0R48 | 90 | 72,072 | — | 139,680 |
| a1-L1AUTO | 90 | 72,072 | — | 72,072 |
| a1-L1R48 | 90 | 72,072 | — | 136,800 |
| a2-L0R24 | 60 | 48,048 | 43,200 → 44,640 | 44,640 |
| a2-L0R48 | 90 | 72,072 | 136,800 → 138,240 | 138,240 |
| a2-L1AUTO | 90 | 72,072 | 69,120 → 72,072 | 72,072 |
| a2-L1R48 | 90 | 72,072 | 136,800 → 138,240 | 138,240 |
| a3-L0R24 | 300 | 240,240 | 239,040 → 240,480 | 240,480 |
| a3-L0R48 | 300 | 240,240 | 473,760 → 475,200 | — |
| a3-L1AUTO | 300 | 240,240 | 239,040 → 240,240 | 240,240 |
| a3-L1R48 | 300 | 240,240 | 473,760 → 475,200 | — |
| a4-L1AUTO | 330 | 264,264 | — | 264,264 |
| a4-ORIGINAL | 300 | 240,240 | — | — |

Direct FAT32 traversal found `PRIVATE/M4ROOT/CLIP/C0001.MP4` on all
14 cards. The three dashes in the file column are active directory entries
at card offset `0x3a34040` with length zero and first cluster zero.
All three show state 6 at `0x640d6b94` and an ES offset of 1,900,800
bytes at both later cuts.
All 11 nonempty MP4s show state 0 (CLOSED). Four contain exactly S, five
contain more and two contain fewer PCM frames. The cause of the three
incomplete files remains open.

### Independent long runs a5–a7

All seven have `AVCLOCK` witnesses and nonempty files. Each request
matches the residue and each final position matches the sound count.
The a6/a7 `AVTIME` observations additionally enumerate model frame
indices from zero in each run, 9,120 in total, and corroborate the
pre-stop audio totals. The a7 labels give the video and audio timer
choices in that order. R schedules relative to now. A advances the
previous deadline where possible.

| Run | N | Request | Model before | Model final = file PCM | Tail |
| --- | ---: | ---: | ---: | ---: | --- |
| a5-L0R24 | 1,800 | 1,441,440 | 1,460,160 | 1,461,600 | fallback |
| a5-L1AUTO | 1,890 | 1,513,512 | 1,530,720 | 1,532,160 | fallback |
| a6-L1AUTO | 1,830 | 1,465,464 | 1,481,760 | 1,483,200 | fallback |
| a7-RR | 1,770 | 1,417,416 | 1,434,240 | 1,435,680 | fallback |
| a7-AA | 1,860 | 1,489,488 | 1,484,640 | 1,489,488 | precise |
| a7-RA | 1,800 | 1,441,440 | 1,476,000 | 1,477,440 | fallback |
| a7-AR | 1,860 | 1,489,488 | 1,464,480 | 1,489,488 | precise |

In the observed model, a linked big-endian LPCM stream with a positive
remaining count within the PCM ring drains to S. The fallback appends a
full 1,440-frame unit. The model pacing parameter is separate from the
48 kHz sample clock. The ES cursor at `0x640d7840` advances independently
by descriptor byte length at `0x63d5f336`. Its offset from `0x1d152000`
matches `(4 × final) mod 0x480000` wherever a final count is available.
All seven long files exceed one ring capacity. A cursor alone cannot
recover the number of wraps.

## Controls and limits

The public harness supplies channel-zero objects, progressive mode, ACTIVE
and ENCODING states, queue identities, an idle driver and an initialized
logger with quiet diagnostic levels. The constructor suffix at
`0x63c3bf80` sets the selector, sample rate, zero PTS bases and counters.
The original code writes the targets, messages and command. The harness
never completes an OS send or SA notification. The local command and
shared area start with nonzero fill. A separate path check verified
42 instruction sites at N = 1, 5, 60, 90, 300, 330, 1,800 and 1,890.
It checked every prior codec store, all three divisions per conversion
and guest writes covering all 16 bytes at both copy destinations.

An additional private replay used pre-stop controller state and constructed
caller records. The input objects lie outside the 24 MiB cuts. The open
logger at `0x63697e64` identifies bytes +0x35/+0x36 as audio/video format
and +0x48/+0x49 as frame rate/scan mode. With values 1, 6, 5 and 1
(LPCM, XAVC_LONG, 59_94 and PROGRESSIVE), the original open producer
matched the 44 held-out bytes at `0x640d7688+0x208` on all 21 recB cuts.
The start command matched 56 of 60 bytes. The fixture used the ring base
in place of the varying start address. This is one compatible profile.

The 108 private trials per extraction covered 4,952 event actions,
4,878 conversions, 104 stop builds, 100 appends and 98 shared copies.
Interlaced mode skipped odd events and halved both counts on even events.
For unequal PTS bases the converter added the video lower word at start
record +0x2c and subtracted the audio lower word at +0x30, both zero-extended.
A one-event control with the counter initialized to 5,399,999 packed
4,324,320,000 at command +8, exercising the high word. Wrong sender,
target or state prevented the append. With 228 bytes used the final 16
bytes fit. At 232 the driver returned 2 without appending, even after
the transition to state 6. A busy shared area prevented the copy.

In a separate counterfactual, the original finalize producer at
`0x63673198` used an empty-list fixture and the open profile's codec ID.
Supplying its `0x302` inactivate message across the same transport cut
to the six later controller fixtures from the three zero-length cases
reached state 7 and the pre-close call at `0x639d7172`. A target mismatch
left state 6. This shows a possible continuation. It does not show
whether those runs sent or received the inactivate message.

The caller's choice of N, actual event scheduling, queue delivery,
notification, finalization and the MP4 writer are outside this contract.
The snapshots establish finite observations only. This record changes no
function grades and makes no physical-camera or other-build claim.
