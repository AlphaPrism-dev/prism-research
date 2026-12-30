# E6400002 — Exposure work crosses a frame boundary in ILCE-6400 QEMU

2026-12-26. ILCE-6400 2.00, 2019 package, 8.2.5.7. Full-system
emulator observation with a modeled scene.

**The six EC words published late in frame N match the six words at
selection in frame N+1 in all 2,922 adjacent pairs.** At 44 boundaries
they differ from the words just used in N. The sequence also explains
why the field bit alone does not predict which active count the firmware
will read. A countdown supplies the selector. During a mode change the
firmware can replace the countdown after decrementing it.

## Inputs and setup

Follow the [reproduction commands](../../tools/native/ilce6400-ec-trace/README.md).
The [QMP driver](../../tools/research/qemu_ec_capture.py) uses the packaged
[WBI media flow](0785-qemu-f01-wbi-playback-capture-and-movie-flows.md).
The [input list](../../tools/native/ilce6400-ec-trace/inputs.json) pins
the eight boot files, logging input, launcher, rear-panel helper, TCG
source and the [64 instruction sites and 43 RAM reads](../../tools/native/ilce6400-ec-trace/probes.tsv).
[Run identities](manifests/6400002-qemu-ec-frame-order.csv) give the
SHA-256 of each private capture receipt, `A6ECR005` verifier stdout including its
final newline, observer and trace. The sample columns follow acquisition
order. Trace cuts are byte counts. A and B are the two extractions in
[E6400001](6400001-qemu-packaged-fat-locale.md).

- Host macOS arm64, Python 3.15.2, GLib 2.90.2, stable Rust 1.100.
  The local `sony-a6400` QEMU identifies itself as 11.1.3
  (`v11.1.3-dirty`), SHA-256
  `0d749026d3f13fc131bb69837eb2df2f488a403e19bf13df558bfba02c66d441`.
  The reader checks the saved profile and guest identity. Independently
  compiled host executables may have other digests.
- The `nflasha5` tuple at WBI PA `0x089294c4` names
  `/setting/ulogio.bin`. The 3,772 recovered bytes match the E0785
  input. Only the private virtual setting overlay receives the file.
  A fresh emulator process and private storage per run allow independent
  observations from startup. No saved VM is loaded across trials.
- Standard F01 controls, modeled bars and IIF1 enabled, no lens,
  disconnected network, `-icount shift=0,sleep=on`, no debugger or
  forced probes. All runs reached sequencer step 42 and met the
  nonblack screen threshold at the 25 s poll. The card is a generated
  sparse 4 GiB file. Each run has a 540 s bound.
- Collect a boot sample, insert the virtual medium, wait for the mount
  witness and repair screen transition, then wait 8 s. Take two preview
  samples 1.7 s apart. Wait 1.7 s, press Movie, wait 10 s and take two
  samples 2.4 s apart. Wait 2.4 s, press Movie again and sample after
  10 s and 28 s. These delays are host waits, with no claim about
  the guest frame period.
- At each sample stop the virtual CPUs by QMP. Check that they remain
  paused while reading RAM at PA `0x035c6000` (24 MiB),
  `0x02e70000` (20 KiB) and `0x1679a000` (4 KiB). Resume before
  taking a screendump. All 42 samples match the packaged ORIL executable
  from offset 4,096 through `0x80ffff`. The first page carries runtime
  service bindings. No trace, executable or memory dump is published.

## Controls and checks at the same instant

R10 and R13 had no instruction observer. They and the four traced runs
gave the following values at both preview samples and both samples after
the first button press. Resource fields follow the original
[E8146 layout](8146-dfeout-resource-mask-lifetime.md). Record values are
hexadecimal. Counts are integers in firmware units.

| State | Acquired resource, handle, drive | Four halfwords | Active, pending, next |
| --- | --- | --- | --- |
| Preview | `0x37`, 2, `0x1e` | `13e8 13e8 13e8 14e8` | 4, 4, 4 |
| After Movie | `0x39`, 3, `0x17` | `14e8 14e8 14e8 14e8` | 2, 2, 2 |

The second button press left the latter resource and counts in place
at both later samples. Neither a recording file nor a completed stop
was verified. The early boot samples vary. They are excluded from the
settled preview comparison.

The TCG v7 observer flushes after every probe. Its file size stayed
fixed during each pause. At **all 28 trace cuts**, the latest observed
frame number, field, three selected counts, four source halfwords and
six auxiliary words match independently sampled RAM. For example, R9
stops at events 3,925, 16,132, 17,404, 22,066, 23,515, 30,810 and
43,167. The final cut is inside the last, still open interval. Comparing
RAM there adds no completed interval.

The reader checks the absolute object addresses even in this final
interval. It also compares all 16 timing bytes and 36 auxiliary bytes
sampled at the third store against the later selection readback. The
2,275 pairs agree, including one pair in each open tail.

The shared byte at VA `0x62e70610` is zero throughout these samples.
The descriptor at `0x643f5054` gives PA `0x1679a390` and 44 × 30
halfwords. The entire 2,640-byte rectangle is zero at all 42 pauses.
On 180 entries into the grid path the trace sees the same first eight
zero samples. The original loop at `0x63babe12` reads each halfword,
applies a lower bound and calls `0x63b4cfa0` after scaling. At
`0x63babe3c` the first eight values are 5 at `0x643ea174` and 2,001
at +`0xb40`. This does not show scene-responsive metering.

## Original instruction order

Let F = `0x64350f04`, A = F +`0x266c`, S = `0x643f07bc`.
An interval starts at `0x63924a38` and needs another such entry to
close. The [reader](../../tools/native/ilce6400-ec-trace/src/frame.rs)
checks the following order in each of 2,926 complete intervals.

1. MAIN callback `0x63927134` receives the frame number. The stores
   at `0x63928ae8` and `0x63928b74` publish F +`0xa44` and
   +`0xa50`. Either `0x63928c84` copies the first count, or
   `0x63928c62` stores the floor and parity result at F +`0xed0`.
   At `0x63928d5c` the observer reads these three words, the original
   tick, the frame number and A. This is the consumer side of the
   [separate isolated replay](https://github.com/AlphaPrism-dev/prism-research/pull/1653).
2. The call at `0x63929600` passes the completion descriptor and
   argument 4. The EC submission at `0x63b8c8b6` names the task at
   `0x643e89d8` and the Thumb job `0x63b8c7e5`. The job runs through
   `0x63b8c694` and `0x63b8ce5c`. Its second argument alternates
   between `0x643e72d8` and `0x643e7e58`. The compare at
   `0x63b8be42` reads the incoming tag at `0x6449df12` and the prior
   byte at `0x643f1730`. There were 1,970 equal tags.
3. At `0x63b8cf78` read S +`0x204`, +`0x20c`, +`0x284`,
   +`0x28c`. In 2,171 intervals the original
   [record writers](https://github.com/AlphaPrism-dev/prism-research/pull/1654)
   ran. The first 16 bytes of each store at `0x63b5b5ce` and
   `0x63b59220` agree with the corresponding readbacks at
   `0x63b5b5da` and `0x63b5922a`. In the other 755 intervals the
   lookup arguments match the four values seen at dispatch.
   The original slot toggle, the 20-byte completion descriptor and
   callback `0x63d3cecc(4)` precede the timer callback.
4. The timer path through `0x63925054` reaches `0x6392542c`
   with the initial tick plus 12,000. The EC receiver `0x63921ad4`
   gets the same frame number as MAIN. The four calls to
   `0x63db5676` consume the halfwords in order 0, 2, 3, 1.
   Both flags are zero. The first 63 thresholds at `0x63e6ac30`
   have stride six bytes. The first threshold no greater than the
   input selects its one-based count. The fallback is 64. In 50
   of 11,704 calls the observed secondary code is 4. The reader
   checks that distinct branch separately.
5. The six words at A +`4, 0x10, 0x14, 0x18, 0x1c, 0x20`
   at `0x63b9f3de` agree with the observed stores and conversions.
   The minimum count is at least one. All six agree with the next
   interval's selection readback. The four inputs also reappear
   at the next dispatch. This compares only adjacent intervals
   within a run. It never joins two boots.

As a timing control, compare the six outputs of each interval with
selection in the same interval, one interval later, and two intervals
later. Use only starts with both successors inside that run. On the
same **2,918** starts the three offsets give **44, 0 and 40**
mismatches respectively. This breaks the ambiguity caused by long
stretches of equal values.

The isolated test can choose a worker order. Here the original
selection comes **before** the job and timer work with its own frame
number. The timer setup site occurs after entry to MAIN VD_Pre in five
intervals. Three jobs start before the submitter's return probe.
Two of those starts occurred on the submitter's own CPU. The reader
checks the order within each dependency and allows interleaving.
It uses the translated instruction's `va` and records
how often the sampled PC register differs. Treating the block PC as
the instruction site would misidentify 98,524 of 172,919 events.

## Why the field bit sometimes gives the wrong answer

The handler reads the old byte at F +`0xecd`. If set, it copies the
active count into F +`0xa24` and F +`0xec0` at `0x63924ca8` and `0x63924cac`.
Otherwise the old count and countdown persist. At `0x63924cfa` a
nonzero countdown takes the subtract-and-store path. The selector at
`0x639289ee..0x63928a06` publishes 1 exactly when the resulting
countdown is zero. This includes the following exception to a plain
decrement rule.

The diagnostic string at `0x63f17abe` identifies `UpdateModeState`.
In the traced profile the call at `0x6392330c` reaches a second
writer at `0x6392338e`. On the branch with line argument `0xaba`,
field one and a nonzero countdown, the caller passes 1. In R9
frame 117 the observed old value at the store is 3, the store register
is 1 and the later read is 1. The same transition occurs in R11
frame 375, R12 frames 117 and 363, and R14 frame 117. The other
23 mode writes keep the countdown unchanged. The alternative store
at `0x6392337c` remains outside the admitted profile.

On 655 direct copies the third count equals the active count. On
2,271 floor paths the new byte selects F +`0xa44` when set and
F +`0xa24` otherwise. Predicting that choice only from a clear
field bit fails 198 times. Only two of those choices involve different
numeric values. Both pairs agree after the cap. The 198 observations
distinguish branch selection without showing 198 different outputs.
The chosen value is capped at two before
applying A +`0x14` as a floor. A value above one rounds up to even.
If F +`0xed8` plus the field is odd, the final count becomes one.
That last change occurred once in each trace.

## Repeatability and failures

| Run | Complete frames | Adjacent pairs | Pairs with changing EC outputs | First and second transition frames | Frames at 4,4,2 |
| --- | ---: | ---: | ---: | --- | ---: |
| R9 | 730 | 729 | 11 | 369, 387 | 18 |
| R11 | 727 | 726 | 11 | 376, 377 | 1 |
| R12 | 726 | 725 | 11 | 364, 365 | 1 |
| R14 | 743 | 742 | 11 | 373, 391 | 18 |

At the first listed transition, the third halfword moves to `14e8`
while the first stays at `13e8`. The following frame gives 4,4,2.
At the second, the first also moves to `14e8`. The following frame
gives 2,2,2. The length of the intermediate state varies.

- Each final trace includes one leading shadow call. The trailing 60,
  38, 42 and 59 events respectively lack the next frame entry and
  are excluded from the interval totals. The 220,000-event limit
  was never reached.
- The first reader required timer setup before VD_Pre. The original
  IRQ and MAIN timelines interleaved at interval 575 in a discovery
  run. The two sites now have separate ordering checks.
- A later discovery run stopped verification at interval 105, frame
  130. The value 3 before decrement was followed by 0 at the selector.
  That profile did not observe the intervening mode writer. It stays
  unexplained for that run. The final profile adds both potential
  writer sites, replacing four ADC probes with a single bounded
  readback of their four results.
- A copy of R9 passed. Six separate copies failed as expected after
  altering the six-word readback, moving the timer before completion,
  changing the mode store, changing an instruction site, moving a
  checkpoint into a line or removing the last newline. Each changed
  log had its own explicitly recomputed test digest. These failures test
  the checks beyond file identity.
- Review exposed five accepted but inconsistent copies. The earlier
  reader missed a shifted base in the open tail, two contradictory
  RAM observations at the third store, missing launch provenance
  and seven copies of the same boot sample in the control. All five
  now fail. The `A6ECF004` inputs are unchanged. Only the derived report
  format and its result digests changed when adding the extra checks
  and lag comparison. All previously reported fields match.

## Additional run after review

R15 is a separate holdout from extraction A, using the same profile
and a rebuilt observer. Its 44,710 events and seven cuts are outside
the six-run totals above. The updated reader accepted 755 complete
intervals and 754 adjacent comparisons. The common set of 753 triples
gave 10, 0 and 9 mismatches at offsets zero, one and two.

- Frame 125 includes the previously observed 3 to 1 replacement.
  In frame 384 the pre-decrement value was 3, the word at
  `0x6392338e` before the store was 2, and the original store register
  was 0. The mode entry took arguments 0, 0, `0xac1` with LR
  `0x63928999`. The selector read 0 and published 1. This demonstrates
  a way to produce the unexpected countdown in discovery interval
  105. The earlier capture still lacks a witness at that store.
- In frame 384 the control word at `0x643f1210` first showed 1 during
  this transition. The four inputs still had the preview values.
  All four changed to `14e8` or retained that value at frame 385.
  The selected triple changed straight from 4,4,4 to 2,2,2 in
  frame 386. The intermediate 4,4,2 state is therefore optional
  across these trials.
- SHA-256 values for the private capture, observer, trace and verifier
  output are respectively
  `97e067d021012b90c2402f2b40d0be0211cc8d149bd204b33beea5bd650d9d02`,
  `25ca3e8742f48db75fbb145c021171e562bba5fb69b5db48358452b6d02edfc5`,
  `6b5efc548b845e026252c3495b991418e126c4ef111fa0f339e75ac579b3f13b`
  and `bd7cda1cd1ca2ba233bb4f3a5f93cf367636cdd55486854a08ab51f701eb178d`.

The local offline Python suite at `5cc77ac4b` ran 6,927 tests with
1,126 skips and no failures (`PRISM_DOC_TESTS=1 python -m unittest discover -s tests -q`).
With the native compiler, QEMU, Pillow and mtools available, all 47
focused Python checks ran. All 18 Rust tests passed offline in debug
and release. The generated knowledge map and status checks passed.

No image, queue, ioctl result or memory value was supplied to the
guest by the observer. The QEMU peripheral and media models remain
assumptions. In particular these results establish neither physical
LCD refresh nor exposure time, image quality, live sensor data or a
complete recording pipeline.
