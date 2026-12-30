# E1300023. ILCE-6400 XAVC S audio STOP, end markers and INACTIVATE delivery

2026-12-26. Verified offline on the ILCE-6400 v2.00 updater. In four
fresh traced `sony-a6400` boots the audio task accepted STOP, published
the SA command and processed the final audio descriptor. **Only the two
runs with a nonempty clip entered timing finalize and sent INACTIVATE.**
The two empty-file traces contain no attempt at that send and no receipt
at the audio task during the observed windows. In t4, the empty run
with additional encoder probes, the normal encoder handler never saw
`ENC_POSTPROC` during that window.

There is a separate report-layout discrepancy. In all four traces the
model's STOP report ID was at slot +4. The firmware consumed the slot
and selected **zero** from +8. Both successful closes took place with
that discrepancy. It cannot by itself distinguish the file outcomes.

## Six fresh runs

The [run ledger](manifests/1300023-audio-delivery.csv) includes two
controls without a plugin and two pairs with [TCG probes](manifests/1300023-audio-probes.tsv).
N counts channel-zero video inputs. S is the requested exclusive position
from [E1300022](1300022-avcam-audio-stop-request.md). The descriptor end
is the last start sample plus the last byte count divided by four. A dash
means there was no MP4 sample table to read.

| Run | Host model | N | S | Last descriptor, start + frames | Audio state at last cut | MP4 bytes | File PCM frames |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| c1-stock | ORIGINAL | 270 | 216,216 | 424,800 + 1,440 | 6 | 0 | — |
| t1-stock | ORIGINAL | 270 | 216,216 | 426,240 + 1,440 | 6 | 0 | — |
| t2-link | L1AUTO | 270 | 216,216 | 216,000 + 216 | 0 | 4,198,795 | 216,216 |
| c2-link | L1AUTO | 270 | 216,216 | 216,000 + 216 | 0 | 4,198,795 | 216,216 |
| t3-short | ORIGINAL | 60 | 48,048 | 89,280 + 1,440 | 0 | 4,197,841 | 90,720 |
| t4-long | ORIGINAL | 240 | 192,192 | 378,720 + 1,440 | 6 | 0 | — |

The first four runs selected the same target. Timing varied even within
one model. The c1 and t1 endpoints differ by one 1,440-frame access unit
(AU). The two L1AUTO clips have 270 coded video samples and 270,270
movie ticks for each track at 60 kHz. The shorter ORIGINAL clip
demonstrates that **excess PCM can coexist with a completed file**.
The runs do not establish an excess-length threshold.

## From request to report

All instruction addresses are Thumb virtual addresses in the updater
build. The traces establish the following chain in each boot with probes.

1. The target at `0x6369ffcc`, audio target store at `0x63c3b7e6` and
   equality call at `0x63c3bbfe` agree with the final video count at
   `0x6412d74c`. The trigger has counters N and zero, and S in r2/r3.
   The 24-byte `0x2103/0x305` record at `0x63672832` matches the record
   at task dispatch `0x639dfa9c` and controller branch `0x639dc2c2`.
   The send to `0x68015f` returned zero. At `0x639de7ca` r2/r3 are
   5/6 and r7 is `0x63d6073f`. State +4 already contains 6, as the
   transition helper stores it at `0x63d600c8` before the action.
2. The 16-byte command (ID `0x43`, length 16, u64 S) at the append
   and flush calls `0x639d6e98` and `0x639d71ca` matches the copy at
   `0x7d00010c` observed at `0x639d71ec`, after the ready store
   through `0x63d5d5d0`. The next notification at `0x639d725e`
   returned zero at `0x639d7262`. At the
   later cuts, local count and size were zero and the shared ready
   flag was clear. The bytes left at `0x640d76cc` alone are residue.
3. The [SA model](../../emulators/qemu-a6400/qemu-overlay/hw/misc/cxd90014_sa.c)
   cycles through ten 32-byte slots at shared +0x200. In
   `sa_aud_post_report` it sets word +0 to 1 and word +4 to the ID.
   The third slot at `0x7d000240` held (1, 0x44, 0) as the guest
   entered `0x63d5d68e`. At `0x63d5d6a4` the same pointer held
   (0, 0x44, 0) and driver +0x24 had advanced from 2 to 3. This
   observes the published slot in guest memory. Neither executable
   logs the host callback time or which pending-stop condition fired.
4. The original loop at `0x639db384` passes that pointer unchanged to
   `0x63d5e0ba`, a u32 load from **+8**. At `0x639db3aa` r0 was zero
   and the back edge at `0x639db3bc` ran. The same happened for
   0x36 and 0x42 in the preceding slots. Across the four traces, all
   1,662 paired 76-byte `0x2103/0x311` status records matched in
   order at `0x63d5f45a` and `0x6367171e`. Repeated identical records
   cannot be distinguished individually. All had result count zero
   at +0x10. Neither the 0x44 arm at `0x639db3d2` nor the codec's
   `AUDIO_ENC_STOP_DONE` diagnostic at `0x6367151a` ran.

## The separate descriptor path

The four traces cover 775 AUs. The call at `0x63d5f308` reads a
32-byte descriptor from the 64-slot ring at `0x7d003000`. The copy
at `0x63d5f30c` preserves the end bit, elementary stream address and
length. Its start time is the sample position converted to 90 kHz
ticks plus 90,000 in this profile.
The cursor at `0x63d5f336` advances by the descriptor's byte length.
The AU counts at `0x311` +0x48 sum to the observed descriptor count
in each trace.

The final descriptor has bit 31 set. The output action writes the
ordinary type-5 audio info record, then a type-7 end marker through
`0x6367cf62`. At `0x6367daf4` it saves the marker index to
`0x7183d994`. The codec then reaches `0x6367137a` with event 0x1d.
In all four trace orders this call precedes **guest consumption** of
the 0x44 slot. It does not date model emission relative to the call.

The output-audio action `0x6367d5d8` and timing finalize
`0x6369ec90` are different sites. The former ran in **every** trace.
In t3 and t4 it cleared the saved read and end indices at
`0x7183d990/94` to all ones. The comparison at `0x6367d214` last
saw reader index 133 in both t1 and t2, before their markers at 298
and 152. No trace reached the `MPR READ END` arm at `0x6367d24c`.
Its absence alone cannot diagnose an incomplete clip.

The extra QMP cuts in c2, t3 and t4 separate the local ring indices
at `0x71833424` (read) and `0x71833420` (write) from the shared words.
The guest loads `[0x7bac0000+4]` at `0x6367d212` and stores
`[0x7bac1000+8]` at `0x6367cf72`. The corresponding physical words
were sampled at `0x1bac0004` and `0x1bac1008`. The 24-byte type-7
record followed the final type-5 record in all three sampled rings.

| Later cuts | Local read / write | Shared read / write | Normal encoder state |
| --- | --- | --- | --- |
| c2-link | 133 / 152 | 152 / 152 | 0 |
| t3-short | 16 / 64 | 64 / 64 | 0 |
| t4-long, including the extra 30 s | 116 / 265 | 116 / 265 | 16 |

## Where finalization diverges

The two `post` traces used the same ORIGINAL executable. Both show
channel zero moving through `ENC_ENCODING` (8), `ENC_WAIT_STOP` (15)
and `ENC_STOPPED` (16). These are the **normal encoder** states at
`0x6419b50c`. The name lookups at `0x6368fe5c` and `0x6368fe44`
use the state and event tables at `0x6451d0f8` and `0x6451d160`.
The **audio resource** state is at `0x640d6b94`.

- In t3 the normal handler `0x63698984` received a 12-byte
  `0x2003/0x109` (`ENC_POSTPROC`) with r2 = `0x550122`. Its direct
  branch at `0x636991ea` reached `0x63699262` and `0x636926c0`.
  Event 11 changed 16 to 17 (`ENC_POST_PROCESSING`). The row at
  `0x6451eaec + 16 × 12` selected `0x63c56d29`. The indirect call
  at `0x63c57344` entered timing finalize. The `0x8109` reply send
  returned zero at trace line 1,224. The unpacked INACTIVATE record
  appeared at task dispatch on line 1,225 and the controller branch
  on line 1,226. The reply send can precede audio close.
- In t4 the same handler saw five records, none with ID `0x109`.
  Neither direct nor deferred postprocess dispatch was observed.
  The normal state remained 16 at frames 684, 867 and 1,181.
  The audio state-6 polling action ran 314 more times between the
  last two cuts. The other empty trace, t1, had 164 such visits
  between its `after` and `settled` cuts. Its profile omitted the
  upper command probes.

In **both** nonempty traces the timing call reached audio finalize
`0x63673198`. The `0x6367323a` send returned zero. Its 16-byte
`0x2103/0x302` record (target 0, codec 3) matched at the task and
`0x639dc1ba`. The controller took 6 → 7 through `0x63d60777`.
Module +0x49 was 1 at the idle test. The SA close call at
`0x639d7172` returned zero, the guest reached `0x639d7370`,
the codec called back with 0x1f, and `0x30f` reached state 0.
Neither empty trace showed those calls or an unpacked 0x302.

**Historical check.** The 63 pinned `recB`, `after` and `settled`
slices from the [21 E1300022 runs](manifests/1300022-audio-stop.csv)
give the same split. During recording all 21 had normal state 8,
audio state 5 and report cursor 2 at `0x640d76c0`. At both later cuts,
the three empty cases had states 16 and 6. The 18 nonempty cases had
states 0 and 0. All 21 had cursor 3. Those old slices do not contain
the shared slots or a trace of their dispatch.

The next boundary is the producer of `ENC_POSTPROC` and the shared
reader's progress through the last group of AUs. No trace here
identifies the writer of the reader word, explains the missing
postprocess request, or establishes a deadlock or an MP4 writer bug.

## Independent controls on original code

The [report replay](../../tools/research/avcam_audio_report.py) uses
the E1300022 Unicorn gate, Cortex-A9 model and 12,000-instruction
bound per call. Private inputs supply channel zero, a driver in state
2, module +0x49 set, quiet logging and an empty descriptor ring.
The guest builds a `0x311` at `0x63d5f6fe`. The harness stops before
OS allocation at `0x63a93972` and supplies that exact record to
`0x636716dc` on a different stack. It checks slot reads and writes,
the selector, result list, command buffer and codec branches.

| Synthetic slot (+0, +4, +8) | Index | Selector | Result | Local command |
| --- | --- | --- | --- | --- |
| 1, 0x44, 0 | 2 → 3 | 0 | none | none |
| 1, 0x44, 0x44 | 2 → 3 | 0x44 | 0x4005 | 0x23 |
| 1, 0, 0x44 | 2 → 3 | 0x44 | 0x4005 | 0x23 |
| 1, 0x36, 0x44 | 9 → 0 | 0x44 | 0x4005 | 0x23 |
| 0 or 2, 0x44, 0x44 | 2 → 2 | unread | none | none |

Two more cases with ready 1 and 0x36 or 0x42 at +4 also selected zero.
Only a ready slot with 0x44 at +8 produced `0x4005`, appended the
eight-byte `COMMAND_ENTRY_IDLE` and reached the codec's STOP_DONE
diagnostic. These fixtures never entered QEMU. The experiment neither
establishes the hardware meaning of +4 nor tests a model change.

A separate private control paired t3's 12-byte postprocess record
with the saved t4 state headers from each of the three later cuts.
With relocated objects, supplied pointer joins, an empty internal
queue and quiet logging, the original handler reached 17 and the
entry to `0x6369ec90` in all three trials on both extractions. This
tests a possible continuation only. It stops before timing finalize.

## Inputs and setup

Run from the research root with the [E1300022 dependencies and unpacked
updater](1300022-avcam-audio-stop-request.md#inputs-and-setup).
The two 16,674,456-byte ORIL v4 extractions at `0x635c6000` match
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.

```sh
image=firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin
python -m tools.research.avcam_audio_report "$image"
python -m unittest -q tests.test_avcam_audio_report tests.test_avcam_audio_stop
```

Python 3.15.2 and Unicorn 2.1.4 produced the same eight-row CSV on
both extractions, including optimized Python. SHA-256 with LF endings
is `997e9f43fce9b70f30c1f6125573c10a295cecb91517e7e6b0837a46ebecbe56`.

### Virtual capture recipe and limits

- Research base `5546a3569b5a55c867c49da5cf8996e96d0f4c80`. The
  separate archived E6400002 driver `tools.research.qemu_ec_capture`
  at `1e5fa5c6cb8ad0727dde83af23ddacbf6d78e944` supplies the input
  checks and WBI session. Its input manifest SHA-256 is
  `8ca01dc27e0e9dcec1990ab0fc326e18c9e724f74f6aaeab748847c8cf0a3797`.
  Each run checked the packaged updater inputs before and after boot,
  used a fresh qcow2 overlay over the same read-only eMMC backing,
  the packaged WBI logging configuration and a fresh sparse 4 GiB
  SDHC image with SHA-256
  `8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2`.
- Both private QEMU 11.1.3 builds used `sony-a6400`, F01 WBI,
  simulated bars, movie codec HLE, `-icount shift=0,sleep=on`,
  `-net none` and `-global cxd90045-campig.iif1-model=on`. ORIGINAL
  is the unlinked build. L1AUTO is the earlier experiment linking the
  IMOLA movie clock to both audio input and SA3 on this profile. Its
  build log and sources indicate 24,000 pacing, the existing exact-tail
  logic and unchanged timer scheduling. The model rate and tail branch
  were not logged in these runs. This comparison cannot isolate pacing
  from tail handling. No emulator was rebuilt. Neither binary establishes
  behavior of a later release.
- The private QMP adaptation (`A6STOP23`) retained the driver's
  live-view gate (step 42), virtual mount and repair checks. Wait 8 s,
  take two preview cuts each followed by 1.7 s, press Movie, wait
  `first_s`, take two recording cuts each followed by 2.4 s, press
  Movie again, wait 10 s for `after`, then 18 s for `settled`.
  Only t4 adds a further 30 s. The ledger's `frames` starts with the
  boot cut. These are host waits under variable load. Compare actual
  counts. All six QEMU exits were zero within a 540 s bound.
- The two controls omit instruction observers. No boot used GDB,
  single-stepping, firmware patches or injected messages. For the
  traced runs the [v7 plugin](../../emulators/qemu-a6400/tools/tcg_trace.c)
  used `ring=0,max_events=60000` with the 64 sites of the named
  profile. In the TSV each profile cell gives the option order followed
  by any `deref` expressions. Pass `site:pc` and `site:expression`
  to `qemu_tcg_trace.format_plugin_arg`. A dash means unarmed and 0
  means armed with no hit. The plugin's `va` identifies the registered
  instruction. The reported `pc` register can lag within a translated
  block. Line numbers give callback order across CPUs, without a
  guest-time measurement. All 15,737 lines had consecutive per-site
  hits and the requested reads. No trace reached its cap.
- Pause with QMP for bounded `pmemsave` cuts. Check paused status
  and a stable trace length before resuming. The controller, shared
  SA area and descriptor ring are at physical `0x040d6b90` (0xe00),
  `0x1d000000` (0x500) and `0x1d003000` (0x800). Each traced run
  compared every probed 4 KiB code page against the updater at
  `recB` and `settled`, using PA = VA − `0x60000000`. Live trace
  and card data stay private. The CSV pins the captures, traces,
  executable and plugin identities, final cuts, post-exit card images
  and file receipts.
  Blank fields denote unavailable observations or missing events.
- After exit, direct traversal of both FAT copies and `mtype` at
  partition byte offset 4,194,304 agreed on `PRIVATE/M4ROOT/CLIP/C0001.MP4`.
  All three empty entries were active at `0x3a34040` with first
  cluster zero and no clip XML. All six cards had a thumbnail. For
  nonempty files, `stsz`, `stts`, `mdhd`, the edit and chunk extents
  agree. File counts establish the stored samples. Playback, physical
  behavior and other firmware builds remain untested.
