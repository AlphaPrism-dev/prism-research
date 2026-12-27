# E3000005 — From the movie REC pin to the IMOLA picture address

2026-12-27. ILCE-6400 v2.00 updater. SPICA F03, [U-04](../map/coverage.toml)
and [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405).
Original ARM/Thumb windows in Unicorn and a new reading of retained
QEMU observations. U-04 stays partial.

**The stock 4K inputs tested here produce 3840×2160 at buffer width
3840.** The controls reach 3240×2160 at 3264 only after a change to
the second width in a RAM profile. A second width of 3264 gives the
same pitch. Both controls miss both APL lookups. The number 3264
alone cannot distinguish them. Pitch here means the numeric width
supplied by the CPU. Physical byte stride remains unverified.

**The active size comes from a second pair in the profile.** In the HD
preparation controls, changing only the requested SizeH from 1 to 0
selects a profile with **1920×1080** at its start and **1440×920**
at +0x0a. The sync callback changes the nominal width to 1440.
REC has nominal 1440×1080, valid and target 1440×920, and numeric
buffer width 1472. The IMOLA builder gets 1440, 920 and 1472 in the
independent image test.

**The regular split movie offers its full record to REC.** The third call,
just beyond the [stripe replay](3000004-spica-stripe-geometry.md), is
`0x639195de`. The two earlier calls offer preview records. In 14 archived
4K runs, the timing callback sees unit `0x2d9`, a 3840×2160 valid rectangle
and numeric buffer width 3840. No observed row has width 3240 or pitch 3264.
The [earlier codec study](https://github.com/AlphaPrism-dev/prism-research/blob/72b913239f9644e7ee9d3d62ee6f3980f313edc9/docs/evidence/3600025-vcdcodec-input-format.md)
used an HFR split fixture and supplied picture tokens. This test starts
from the regular movie callbacks, retained owners and a saved encoder.

**The first picture and the end of the encoder wait are separate events.**
The IMOLA picture message can enter a queue while SFMC still reports
`ENC_WAIT_ENCODE`. The latter transition needs both video and audio
notifications in the tested state. The original guest can also build a
complete-looking geometry row with an invalid owner, or reach the parameter
copy with address zero. None of these CPU results establishes a DMA fetch.

## From a format request to a movie task

These are paired CPU experiments. The 4K one combines the p4 HD
preview cut, local request fields and two pending clock operands
recovered from [E3000003](3000003-spica-scheduled-movie-taps.md).
The HD comparison uses the p4 recA cut and its saved clock.
The same preparation request is an isolated input in each case.
The experiment never satisfies a sequencer wait or changes the clock
model. The REC offer is tested separately in an already recording VM.

### Requested, stored and latched fields

1. The `0x4000` handler word at `0x645773cc` is `0x63bdfd41`.
   The full entry reaches an unbound call at `0x635dd4bc` before
   local validation. The separate interval `0x63bdfdee..0x63bdff02`
   starts after the comparisons and tracing in
   [E2029](2029-avcam-movie-format-comparison-and-packing.md).
   Supply the four request bytes at +8, +9, +0xa and +0xd.
   The stored proxy and raw fields are retained as inputs.
   This is independent of dispatcher policy and command completion.
2. With Size 4, the rate validator `0x63bdb108` rejects rate 0 from
   the HD cut. With rate 2 the SizeH validator `0x63bdb138` rejects
   SizeH 1. Both tests reach the invalid-parameters call at
   `0x63bdfec8` with settings unchanged. For rates 2 and 3, SizeH 0
   becomes **6** at `0x63bdb15c`. With Size and rate both 0, SizeH 0
   becomes **2**. [E1904](1904-avcam-setting-dispatch-boundaries.md)
   measured these validators on the separate Movie EE init command.
3. The four stores at `0x63bdff44/4c/4e/5a` fill +0x24/+0x28/+0x30/+0x34
   at `0x64407c40`. VD_Pre `0x639276c4` passes F = `0x64350f04` to
   `0x63be071c`. Stop before the lock call at `0x63be0724`. In the
   separate copy arm `0x63be072a..0x63be0754`, `0x63be0738` copies all
   0x948 bytes into F. The application labels are Size, Fr, Asp and
   SizeH ([E1800](1800-avcam-frame-record-diagnostics.md)).

D = `[0x6434ca54+8]` = F+0x994 = `0x64351898`. In the saved recA
case, importing the locally validated 4/2/0/6 changes F. Command
`0x109` at sequencer `0x64330600` +0x18 keeps the change flag
**F+0xa61 = D+0xcd** clear. The branch at `0x639279da` leaves both
target D+0x28 and latched D+0x74 at zero. A settings write alone
is insufficient.

In the preparation tests the original selector `0x63d3813e` with
inputs (2, 8) finds `0x63e7fc98` and issues targets through step 12,
the first wait `0x8004` (see the [sequencer layout](0544-qemu-a6400-mode-sequencer-waits-at-step-12.md)).
This standalone input is also used on recA for the paired HD tests.
VD_Pre `0x639276e4..0x6392869c` consumes
target `0x107` at `0x6392776c`. The table at `0x63e1f978` supplies
12 bytes per low-byte index. The guest writes 1 at F+0xa61. In
this branch Size, SizeH and Asp pass through D+0x28/+0x2c/+0x34 to
D+0x74/+0x78/+0x80. The derived **byte** at D+0x30, stored at
`0x63928066`, becomes D+0x7c at `0x63928206`. It is 1 for SizeH 1
and 0 for 2 and 6 here.

For the 4K cases only, initialize F+0x980 and F+0x98c from the
[late traces](3000003-spica-scheduled-movie-taps/captures.csv).
At `0x639281b8`, r1 is F+0x948. The comparison at `0x639281a4`
requires [r1+0x38] to equal r0. The load at `0x639281b6` gives
r5 = [r1+0x44]. The preview-based tests reproduce r0 through r6
and LR at the observed gate. Each test starts afresh.

| Trace and line | r0 / r5 | Active mode / split | New task callback | D+0x634 |
| --- | --- | --- | --- | --- |
| late30 6752 | 2 / 2 | 19 / 2 | No task tested | 1024×684 retained |
| late30 6768 | 2 / 1 | 19 / 2 | `0x63917085` | 3840×2160 |
| late24 6276 | 3 / 1 | 31 / 2 | `0x63917085` | 3840×2160 |

These are **replay outputs** with the listed clock inputs. The
original traces establish the operands and the later scheduled
movie modes independently. With count 2 the target changes to 4
but D+0x74 remains zero, F+0xec0 is 1 and the rectangle does not
refresh. Even the callback alone cannot establish geometry.
On the recA cut with the same 2/2 inputs only the candidate callback
changes. The active callback stays `0x63913405`.

### Where VD_Pre gets the active rectangle

The original StaticSetInfo window `0x638ee430..0x638ee914` runs after
the setting reads, with the saved bank at `0x64330a94`, GOT at SP+0x2c
and the saved bank word +0x24 at SP+0x30. After prefilling every second
pair, 21 calls to `0x63d3a036` reproduce all 21 saved 36-byte profiles
in p4 preview and recA. For the UHD entry the caller at `0x638ee478`
passes 3840 and 2160 in r1/r2 **and** at SP+4/+8. The stores at
`0x63d3a062/64` and `0x63d3a06e/70` put the pairs at +0 and +0x0a.
Neither width 3240 nor 3264 occurs in either pair in these profiles.

The VD_Pre window `0x63928db8..0x63928f32` reaches the BL at
`0x63928f2e` with r1 = F+0xf70. SyncRCCalc `0x63920028` writes its
pair at r1+0x58 = **D+0x634**. For HD the copy at `0x639201fa`
takes `0x64330b56`. For format 4 the call at `0x6392014e` takes
`0x64330b32`. The unaligned copy reads two aligned words at profile
+8/+0xc (`0x63ab8184`, `0x63ab8250`, ARM). The one store at
`0x63ab8258` publishes the middle four bytes to `0x64351ecc`.
The subsequent sync callback reads those four bytes individually.

With D+0x685 low bits zero, format zero and saved HD rate zero, the
two SizeH requests give these results. The `0x63d3b4fe` store copies
the first pair to parameter +0x168. When D+0x78 is 2,
`0x638f7ffa → 0x638f794c` converts that enum to 1440 and
`0x638f7ffe` replaces **only the nominal width**. A first experiment
changed the derived byte directly and missed this second store.

| SizeH request → saved | D+0x7c | Profile | First pair | Pair at +0x0a | IMOLA W / H / buffer width | APL ID |
| --- | ---: | --- | --- | --- | --- | ---: |
| 1 → 1 | 1 | `0x64330b4c` | 1920×1080 | 1920×1080 | 1920 / 1080 / 1920 | 3 |
| 0 → 2 | 0 | `0x64330bdc` | 1920×1080 | 1440×920 | 1440 / 920 / 1472 | 10 |

In a separate format-4 control on recA, byte `0x643334f8` = 2 keeps
unit `0x2d9` and the split callback, now with split 1. After copying
3840×2160, `0x63920162/66` overwrite the active pair with 1920×1080
and `0x638f7f20/24` replace the nominal pair to match.

Both a4 and a5 below originally contain 1920×1080. Prefill D+0x634
with 3240×2160 after testing their saved rows. At `0x63928a06`
the guest writes F+0xecd = (F+0xec0 == 0). On a4 this gives 1 and
the guest restores 1920×1080. On a5 the byte is zero and `0x63928dcc`
branches past the call, leaving the prefill intact. Inverting only
F+0xec0 in each trial reverses both results. A retained value alone
does not establish a fresh producer.

## The recording slot and its owner

In p4 recA, follow the active list at `0x6434b9d8` using
[the existing membership checks](../../tools/research/spica_frame_replay.py).
Task `0x6431d8dc` is at stage 3 with callback `0x63913405` and job 4.
Its parameter P is `0x64343c88`. At P+0x1c the handle is `0x6d0`, followed
by one extent, unit `0x295`, address `0x281cc400` and size `0x1fa400`.
These are retained values. Replaying a builder on P does not rewind the task.

1. VD_Sequence consumes the pair at `0x6434cb84` and +8. The call
   through `0x63d3ad5a` reaches ImageParam_Sync at `0x638f79fc` on
   a fresh parameter from the saved free list. Its selected
   vector is `0x6434ca54`. The copy call at `0x638f7de0` takes D+0x634
   to P+0x14e. This joins the [prepared frame](3000001-spica-movie-tap-aif.md)
   and [movie size measurement](3000003-spica-scheduled-movie-taps.md)
   to the profile read above.
2. The independent profile call at `0x63d3b4b4` uses `0x64330b4c`.
   Profile +0x10/+0x14 supply P+0x13c/+0x140, the unit and flag. Its first
   pair goes to P+0x168. These fields, the active size, P+0x164 and the
   offer controls agree with the queued parameter.
3. `0x638f7ad2` first writes 1 at P+0x309. With the saved masks,
   D+0x689 bit 3 enables REC in `0x638f8c3c` and preserves this byte in
   `0x63d3db5a`. The full-record offer also excludes P+0xe74 values 1
   and 2. That word is zero here. The HD and split sites are `0x63915db6`
   and `0x639195de`. Each passes slot 1 and its full record.
4. With the captured flag 1, `0x63915986` or `0x6391906e` calls
   `0x63d36698` on the **active** width. The flag-zero arm calls
   `0x63d3258e` with 64. The split copy's 540 lines never enter these
   calculations. For each tested width, `(W+127) & 0x300` is nonzero
   and the helper uses `(W+63) & 0xffc0`. Other widths can take a
   different arm ([E1899](1899-avcam-still-extent-selector-routes.md)).

| Quantity | P | Full record | 60-byte REC row | SFMC start request |
| --- | --- | --- | --- | --- |
| Nominal pair | +0x168 | +0x20 | +0x14 | outside image extent copy |
| Numeric buffer width, height | helper, +0x150 | +0x24 | +0x18 | +0x2c |
| Valid origin and size | zero, +0x14e | +0x28/+0x2c | +0x1c/+0x20 | +0x30/+0x34 |
| Target origin and size | zero, +0x14e | +0x30/+0x34 | +0x24/+0x28 | +0x38/+0x3c |
| Asp | +0x164 | +0x38 | +0x2e, remapped | outside image extent copy |
| Compression selector | +0x140 | +0x3c | +0x2f | +0x44 |

**Offer control.** The new task is at stage 0 before enqueue. The
guest initializes its owner to `0xffff` at `0x63cd1f26`. Save the
parameter slot (0xea8 bytes) at this boundary. In the preparation VM,
command `0x107` gives D+0x689 = `0x40`. Both slot state and offer
byte become zero. The writer is never called. In a separate recA VM,
give the same parameter to the corresponding movie windows at a
scratch address. The retained command `0x109` gives `0x58`. The
offer is enabled. No task is advanced past a wait. This tests the
consumer of a prepared parameter, without asserting a continuous
transition from preview to REC.

**Saved HD owner.** Only the unchanged stage-3 test follows this
particular share request. The fresh HD parameter is a cross-check.
The HD offer enters `0x6392ad94 → 0x6392a6c0` with record SP+0x4c.
The guest sets `0x643599fc` to 2, takes the ordinary share branch
(`0x64493634` byte zero) and requests DMM operation 2 with handle
`0x6d0` and unit `0x295`. End at `0x635dd780` before the service.
The separate writer suffix at `0x6392a7b2` keeps the saved owner prefix.
With the twelve extent halfwords, compression byte and first four timing
words prefilled, the resulting 60 bytes at `0x64359a44` and 28 bytes at
`0x64359654` match both complete saved rows. Some bytes are untouched.

Two more cuts retain state 2 and a populated share cache at `0x64359224`.
In the independent `0x6392a73a` window, loads at `0x6392a7a6/aa` obtain
the handle and unit from this cache. Stores at `0x6392a7ae/b0` replace
prefills at row +8/+4. Both complete rows again match. Cache +8 is zero.

| Cut | P in the active stage-3 task | Handle in P, cache and REC | First address in P |
| --- | --- | --- | --- |
| a4 | `0x64344b30` | `0x895b` | `0x275eec00` |
| a5 | `0x643401e8` | `0xa489` | `0x277e9000` |

## What survives into a picture

The recording index reaches `0x6392b5e0` in `0x6392add4`. Enter
`0x6392b610` independently with a 4096-byte metadata buffer. The original
packer writes **six** SSYC entries of types 0, 1, 2, 6, 4 and 5,
including the REC row at +0x40 and the timing row at +0xe0. Both
type-10 lookups in the HD test return `0xfffffff2` at `0x63c165b2`.
This window ends before any later insertion of type 10.
Run the binder `0x63c163be` from call site `0x6367a38a`
independently on this buffer. The separate
image opener `0x6367a3ac` reads the handle and presence byte, requesting
DMM operation 5 for `0x6d0` at `0x6363a5d0`. No open result is supplied.

The parser `0x63c3cf5a` and getter `0x63c3cd3c` preserve the 60 bytes.
In the timing copy at `0x6369fe08`, SP+0x2c becomes SP+0x10c. The argument
at `0x6369fdb4` is SP+0xf8, hence the row is at argument +0x14.
The call at `0x63c5763c` uses slot +8 after a 16-byte push. This explains
the observed r1 = SP+0x108 and LR `0x6369fdef`.

In a separate SFMC call from `0x6367644c` with the getter's row,
`0x63673f74` reproduces the 32 bytes at +0x2c of the **independently
saved** request at `0x6411f104`. Transfer these 32 bytes into a copy
of that request and execute `0x63d56170` on it. The IMOLA builder at `0x639c7f3c`
loads valid W/H from context `0x6411e998` +0x7a0/+0x7a2 and buffer
width from +0x798. Its output +0x14/+0x18/+0x1c is 1920/1080/1920,
with input ID 3 at +0x50. These are isolated image arguments. With
only the fresh constructor's audio input, `0x636a0dd8` obtains the YC
row but `0x63c3b808` returns zero and the caller takes `0x636a0dec`.

### The pointer is separate from the metadata index

- The image opener's success arm at `0x6367a45e` passes SP+0x28 to
  `0x63c1672c`, which stores the first word at reader +0x3c. Test that
  setter separately on the saved first extent P+0x24. This is the
  **assumed binding** across the missing DMM exchange.
- The guest constructor at `0x6363c16c` rebuilds the uncaptured SFMC
  objects. `0x63686a80` initializes 20 metadata records, each 0xb3c
  bytes. `0x6367affa → 0x63686f88` takes the first free index.
  `0x63c3cfec` puts image and timing rows at record +4/+0x16c.
  `0x63c1668c` separately copies the reader's address word.
- At `0x6367b1a2 → 0x63c3a61c`, r1/r2/r3 are index 0, address
  `0x281cc400` and handle `0x6d0`. The staged `0x2103/0x103` message
  has ordinal 0 at +0x10, address at +0x18 and index at +0x20.
  Stop at `0x63677428`. Transfer the exact 48 bytes into the independent
  dispatcher window at `0x639e2d8a`. No send or receive result is modeled.
- The BLX at `0x639e2da4` takes `0x639c7ced` from the saved instance
  vtable. **IMOLA** changes 5 → 6 at `0x640d60e4` and inserts the
  complete 40-byte payload in the empty linked list at `0x641209a0`.
  Node `0x641209d8` now has the address at +0x10 and index at +0x18.
  Changing only message +8 to instance 1 leaves the counter and list empty.
- SYS_V selector `0xc2019f` enters `0x639ce7d0` and reaches an unbound
  lock. The independent window at `0x639ce7de` uses the state-6 action
  through `0x63d588d6 → 0x63d57ab0 → 0x639d1aac`.
  The stock channel callback `0x63d4edec` finds 24 command slots
  available. With all 24 in use the code reaches the diagnostic at
  `0x639d0f8a`. Changing only open +0x1c to 1 selects the paired path.
  One queue entry is insufficient there.

At `0x639d108e/92` the guest reads the timing pair at metadata +0x174/+0x178.
These words came from full record +0x14/+0x18 via `0x6392aa18/20`.
The guest compares the sum modulo 2²⁴ with the clock, measuring both
forward differences from 432. Here 437 + 1 gives distance 6. With the
saved shadow at `0x641b08f4` equal to 436, or with only that word changed
to 437, the list entry does not reach the picture builder. At 438 it
does. The second check uses the updated reference. The original
`0x63d5690c` fills the first slot. At `0x639baa6c` the next copy would
send 64 bytes to `0xa1f0fa00`. Its first four words are
`[0x281cc400, 0, 0, 0]`. The copy is outside the experiment.

Reserving two records first moves the timing reads from `0x7177ae10` +0x174/+0x178
to `0x7177c488` +0x174/+0x178. The address stays unchanged. Omitting only
the separate address binding leaves the getter result zero. The same
copy boundary is reached with four zero words. The later HD cut at
counter 452 independently contains one linked picture, ordinal 13,
index 1. Its address `0x277e9000` matches the unique active movie task
with unit `0x295` and REC handle `0x731`.

The latest REC row need not name the queue head. In the independent
[E8146](8146-dfeout-resource-mask-lifetime.md) rec60b cut, follow
`[0x641209a0]` then +0x2c to the sole linked node `0x64120fa8`.
Its +0x10 contains `0x27fd2000`. REC handle `0x8824` instead matches
stage 3 at P=`0x64344b30`, with P+0x24 = `0x281cc400`. This is a
separate snapshot check. Address equality alone cannot identify a frame.

## Which event leaves ENC_WAIT_ENCODE?

The SFMC and IMOLA names come from different tables. The GOT entries at
`0x645a21e4` +0x47d8 and +0x8304 point to SFMC state names at
`0x6451d0f8` and events at `0x6451d160`. Entry 7 is the pointer at
`0x6451d114` to `ENC_WAIT_ENCODE`. This resolves the indirect reference
missing in the [earlier string search](9631-avcam-p2b-yc-pin-handoff-slice.md).
The [stop handler](9635-avcam-p2b-completion.md) at `0x6369ffcc`
operates on a different field.

The video notification follows the zero send-result arm and a nonzero
first-picture flag at `0x63677576`. The first sender above supplies 1.
The audio notification follows the zero-result branch at `0x636726ce`.
Replay the notification sites **independently**, starting at
`0x63677576` and `0x63672710`. No underlying send is assumed to succeed.

| Notification order | Output state at `0x640b6424` | SFMC at `0x6419b50c` |
| --- | --- | --- |
| Video, audio | 9 → 11 → 12 | 7 → 7 → 8 |
| Audio, video | 9 → 10 → 12 | 7 → 7 → 8 |
| Video twice | 9 → 11, then NO_TRANS | 7 throughout the window |
| Audio twice | 9 → 10, then NO_TRANS | 7 throughout the window |

The original video and audio objects share callback `0x7177ad78`.
The two +8 calls take `0x63c3a726`, then `0x63c48f22`. In
`0x63682984`, selectors `0x1a/0x1b` choose events 17/18,
`codec_start_comp_v/a`. The transition tables at `0x64518228` and
`0x64517d18` use 12-byte rows. Only the complementary second event
takes the tested action through `0x63c48ddc`. With first-picture flag
zero the video arm issues no such callback.

That action issues **callback 3**. The constructed vtables route it
through `0x63682b02 → 0x63c3db98 → 0x63c574fc → 0x63693b30`.
The call at `0x63693b9e` selects `0x63692bdc`, event 8
(`enc_start_comp`). Its state-7 row at `0x6451f0e0` selects 8.
`0x63692cfc` passes `(0x6419b508, 7, 8, 8)` to `0x63c51cb4`.
The store at `0x63c51cbe` precedes action entry `0x63694bcc`,
the end of this window. IMOLA remains at 5 in this separate test.

For an independent check, use the p3 profiles in the
[retained VPH ledger](https://github.com/AlphaPrism-dev/prism-research/blob/00adccd6238a6719983bffd42754fa5e6c864926/docs/evidence/manifests/6400008-vph-trials.csv).
In the complete `tcg.jsonl`, count `send` hits and `dispatch` messages
with family `0x2103` and command `0x103` between these `enc_change`
lines. Each exit has the same four arguments above and LR `0x63692d01`.
These observations establish the order, without observing both internal
notifications in the same trace.

| Capture | 6 → 7 | 7 → 8 | Sends / dispatches before exit |
| --- | ---: | ---: | ---: |
| m3-24 | 7883 | 8365 | 3 / 3 |
| m3-hd, first | 7779 | 8084 | 4 / 4 |
| m3-hd, second | 15558 | 15863 | 4 / 4 |

## 4K checks and the 3240 control

### The same Size and SizeH occur in preview and recording

This is a separate archive check on the 14 runs in the
[E6400008 ledger](https://github.com/AlphaPrism-dev/prism-research/blob/00adccd6238a6719983bffd42754fa5e6c864926/docs/evidence/manifests/6400008-vph-trials.csv).
Use each `run/capture.json` matching `receipt_sha256` and the hashes in
`samples` for `<tag>-<hex PA>.bin`. All 192 pairs at PA `0x4351898`
(208 bytes) and `0x4351948` (1168 bytes) agree on the 32-byte overlap.
Join at D+0xb0. Select the 30 tags matching `^c[1-3]record$`.
Read target Size/Fr/Asp/SizeH at D+0x28/1c/34/2c, latched Size/Asp/SizeH
at +0x74/80/78 and mode at +0xd0. Read ModeChangeable and the first refresh gate
at +0xcd/ce. Cross-check SFMC against the word at PA `0x419b508` +4.

| Cuts | Target | Latched | ModeChangeable / first gate | Mode | SFMC |
| ---: | --- | --- | --- | ---: | ---: |
| 14 | 4 / 3 / 0 / 6 | 4 / 0 / 6 | 0 / 1 | 31 | 8 |
| 3 | 4 / 2 / 0 / 6 | 4 / 0 / 6 | 0 / 1 | 19 | 8 |
| 11 | 4 / 3 / 0 / 6 | 4 / 2 / 6 | 1 / 0 | 3 | 3 |
| 2 | 0 / 0 / 0 / 1 | 0 / 0 / 1 | 0 / 1 | 5 | 8 |

For example m3-24 c1record at VD 844 and c2record at VD 1527 have
the same target. In the latter cut the gate at `0x63928dc2` would
skip refresh. The difference in Asp is an observation, with no claim
that it causes the different outcomes. Neither cut spans D+0x634.

In the 784-byte samples at PA `0x411e678`, inspect the message slot
at +0x120. None of the 192 headers is an IMOLA start. Eleven identify
a 48-byte picture and each ordinal plus one agrees with the word at
PA `0x412d74c`. In 50 samples the word at slot +0x54 alone looks like
3840×2160. All 50 have SFMC state 3 and 600 at slot +4. They provide
no evidence of an encoder start rectangle.

### Direct timing rows and picture messages

The [trace manifest](3000005-spica-movie-yc-handoff/pins.csv) pins all 14
same-profile traces from the [start](https://github.com/AlphaPrism-dev/prism-research/blob/0cb7bdf6a52fe6d45e6c36cb939a0ea24fa9f5ac/docs/evidence/manifests/1300024-4k-start.csv)
and [field](https://github.com/AlphaPrism-dev/prism-research/blob/0cb7bdf6a52fe6d45e6c36cb939a0ea24fa9f5ac/docs/evidence/manifests/1300025-field-counter.csv)
series. Line numbers start at 1. `select` observes 128 bytes at r1.
The 60-byte row at +0x14 agrees on **all 36 bytes** at row +0x14..+0x37
across the 14 runs, including d24, e24, p24 and p100 with no dispatch
of a picture. The start message **precedes** this sample in each run.
Its observed 36-byte prefix contains the metadata base and count,
but omits the image fields. Testing each observed row in the SFMC
image window and transferring the 32 resulting bytes into an otherwise
unchanged HD request gives 3840/2160/3840 and ID 3 in the independent
ARM builder. The observed row cannot identify the exact earlier packet.

All 390 picture dispatch prefixes match the preceding sender's address
and metadata index, with ordinal 0 onward and the final flag on the
last picture in each of ten traces. The image addresses cycle through
six bases starting at different phases of `0x27000000 + i*0x7e9000`.
They agree with the **set** of MBL addresses in E3000004. The metadata
indices alternate 0 and 1. This is specific to these runs. In m3-hd,
lines 8169/8171, 8454/8456 and 9309/9311 carry the **same**
`0x27dd7c00` with indices 2, 1 and 0 respectively.

**A direct handle join fails.** On the first picture `0x6367b182`
loads metadata +0xc into r3. Later calls use `0x6367ad3c`. This is
the halfword at image row +8. None of the 390 sends has the handle
from its run's timing sample. In F7 the timing row on line 56804 has
`0x84da`. The first send on line 57575 has `0x8502`.

The traces permit a better check on metadata identity. At `0x63d86c6e`
r6 is the SSYC base and r1 is the payload. Before each type-10 reader
at `0x63c165b2`, the YC parser takes offsets +0x40, +0xe0 and +0x5a0.
The per-picture reader takes +0x40, +0xa0, +0xe0, +0x340 and +0x5a0.
Across the 390 pairs the last YC parse and per-picture read have
the same SSYC base and reader pointer r5. The latter r6 equals
`0x7177ae10 + 0xb3c * sender_index` and r4 is r6+0x3d0. In F7 see
lines 57552–57555 and 57567–57572. In d30 and p30 each run reuses a
single SSYC base for all 45 pictures despite six rotating image
addresses. The metadata packet address cannot identify an image.

A first comparison incorrectly required zero words at message +0xc and
+0x1c for nonfinal pictures. F11 line 55206 failed at ordinal 25.
With 0xa5 and 0x5a stack prefills, +0xc..0xf and +0x1d..0x1f retain
the prefill. The final field at +0x1c is one byte.

### Which input changes the rectangle?

The 4K preparation cases select profile `0x64330b28` and unit
`0x2d9`. The guest supplies 3840×2160 from the regenerated profile.
For controls vary one width in the initialized RAM profile per trial,
keeping the request and captured clock inputs of the rate-2 trial.
The full record is at SP+0x170. No 4K allocation is provided.

| Input change | Nominal W | Buffer width | Valid / target W | APL left / right result words |
| --- | ---: | ---: | ---: | --- |
| No profile change | 3840 | 3840 | 3840 | 0 / 19 |
| First W = 3240 | 3240 | 3840 | 3840 | 0 / 19 |
| Second W = 3240 | 3840 | 3264 | 3240 | both `0xffffffff` |
| Second W = 3264 | 3840 | 3264 | 3264 | both `0xffffffff` |

Even with the invalid handle, slot 1 reaches state 2 and its geometry
is populated. The unchanged profile reproduces the 36-byte projection above.
Presence and unit are **zero** and the parsed row makes no image-open
request. The separate image-argument test still gives IMOLA
3240/2160/3264 or 3264/2160/3264. Even at that boundary a width
argument does not establish an available source.
Separate APL queries at `0x6392c48c` load the active pair at
`0x6392c4a4/ac`. For selectors 2 and 3, `0x637552ba` writes the
result. Misses end before the diagnostic call at `0x637552ce`.
No subsequent behavior is inferred. The [codec-side control](https://github.com/AlphaPrism-dev/prism-research/blob/72b913239f9644e7ee9d3d62ee6f3980f313edc9/docs/evidence/3600024-vcdcodec-avc-geometry.md)
has no demonstrated source in those 14 observations.

Changing the request **Asp** byte at +0xa through 0..5 with the
unmodified 4K profile changes only byte +0x2e of the 60-byte row.
`0x638f8392/9a` take D+0x80 to P+0x164. `0x63919096/a2` carry it
to record +0x38. The conversion previously tested on the record
in E3600025 gives 2, 0, 1, 6, 3 and 4 respectively. The 32 SFMC
image bytes are identical in all six trials. Independent APL queries
use a different conversion of P+0x164 at `0x6392c4c2 → 0x6392c3b4`.
Asp 0, 1, 2 and 4 reach IDs 0 and 19. Asp 3 and 5 both stop before
the `EnumConverter.h` diagnostic at `0x6392c3d0`, before table lookup.
An initial run expecting six hits fetched at zero inside the logger.
This tests local enums, without assigning any value a menu meaning.

## Inputs and setup

Run the [verifier](../../tools/research/spica_yc_replay.py) with
[project dependencies](../../requirements.txt). IMAGE is the stock
16,674,456-byte `av-cam.bin`, ORIL base `0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
The read-only discovery index matched E3000004. No index is needed to run.

ARCHIVE holds these prior 24 MiB cuts beginning at PA `0x035c6000`.
Each matched its original capture manifest. The p4-hd captures used
QEMU 11.1.3, the shared clock and GOP model, with no instruction plugin.
TIMING optionally contains the [pinned traces](3000005-spica-movie-yc-handoff/pins.csv)
under `4k24/` and `field24/`, each ending in `trace.jsonl`.
These are private inputs. New boots can produce different hashes.
Without TIMING, the same 39 CPU trials run and the trace checks are omitted.

| Relative path | SHA-256 |
| --- | --- |
| `gop/p4-hd/preview.bin` | `4ebae93d7a0b98042cc827e1f4a765be9987d444d8fb23f915bcb9ace672e955` |
| `gop/p4-hd/recA.bin` | `4290b9a54b981e68d8e5588e67675850656f80d32993df0551f32567e1609fd0` |
| `gop/p4-hd/recB.bin` | `e197ec5a958e998e2a7e7a2cbf6a0db1db7b3ca987544f0231f4c5b2526c8380` |
| `clockstudy/a4-ORIGINAL/recB.bin` | `5c13c84b79242ddce8a2d8a16cb5753d83ccaf1c987f6696dc743e85a58511fc` |
| `clockstudy/a5-L1AUTO/recB.bin` | `e2ad34daac34b1b92dca447755cba98093751aa9ee27f6657258918025b240e4` |

```sh
python -m tools.research.spica_yc_replay "$IMAGE" "$ARCHIVE" "$TIMING"
python -m unittest -q tests.test_spica_yc_replay
```

As in [E3000002](3000002-spica-vd-pre-frame-selection.md), overlay
`[0x64040000,0x645a21e4)` only. Keep the updater code, GOT and service
slots. Exclude the changed first page from the text comparison and
reject execution there. The uncaptured heap at `0x71771638` uses explicit
component arguments, original constructors and saved owner pointers.
The controls are separate entries on fresh VMs. In VD_Pre exclude the
two events at `0x639276dc/e0` and the call at `0x6392869c`. Enter
`0x639286a0` independently. End at `0x639289c0` or, for mode installation,
after the callback copy and job stores at the `0x639233fc` boundary.
A longer attempt reached a protected store at `0x638a6c92`.
The separate suffix starts at `0x639289c4` with r5 from GOT+0xa628.
On a mode change stop before the `0x203d` notification at `0x63928d9a`.
Resume observation in the independent size window at `0x63928db8`.
The four lock boundaries between `0x63923984` and `0x63d208b6` are
the same as in E3000002.

The HD builder starts
at `0x63915900` after the rendezvous gap, the split builder at
`0x63918fe8`. Keep the caller's stack and preserved registers.
The diagnostic gaps are the BLs at `0x639caa02`, `0x6367e4a8` and
`0x6368ffec`. Each clock read excludes the lock BLs at `0x636d8a28`
and `0x636d8a4a`. Exploratory runs into the diagnostic and lock services
fetched at zero. An early attempt to rebuild on a freshly synchronized
parameter also reset P+0xe38 and reached the delay-overflow diagnostic.
The baseline keeps the actual queued P and compares fresh fields separately.
A first APL check counted earlier
SFMC writes to reused stack space. The final check covers every store
to the result word during the APL calls only.

An unrestricted memory-read hook in Unicorn 2.1.4 caused
`UC_ERR_INSN_INVALID` at `0x638f4f56` after the ITE at `0x6392c328`.
On the same input a control without observers and a code-hook-only
trial both passed that instruction. Read observation now excludes
only F+0x984..0x987, the first ITE load. The guest instructions and
memory permissions there are unchanged.

With all traces, 53 trials cover 955 windows per run with and without observation
hooks. Each pair agrees on boundary registers, CPSR and final mutable-memory
digests. The constructor bound is 400,000 instructions, all others 40,000.
Two extractions on Python 3.15.2 and optimized 3.13.18, Unicorn 2.1.4,
produced LF JSON SHA-256
`a5c0389067f0e847e75927113239a2c0c038e72b3bc7a6f6bbf88c7e0a67149b`.
All 16,050 visited starts (11,002 narrow Thumb, 4,860 wide Thumb and
188 ARM) agreed in length with Capstone 5.0.9 and LLVM 23.1.5 using
a fresh decoder per sparse LLVM site. Hashing sorted ASCII
`"%08x:%d\n" % (pc, length)` gives
`77c650df9a766b23814def461c3d0b4ccbeeecb2e2a7bd05d2226f38982e196c`.

No camera access or new QEMU execution. No physical line packing,
other planes, image quality, hardware readiness, 3:2 capability or
recording outcome follows. No grades or delivery verdicts change.
