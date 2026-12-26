# E2000003 — ILCE-6400 EC gamma selection, knot spacing and capture copies

2026-12-26. Verified offline on ILCE-6400 2.00 updater build 8.2.5.7.

**The EC and capture callers can supply different curves to the same gamma
entry.** Holding the EC input fixed and changing only `CapMode` from 0 to 17
changed 86 of 96 codes and 62 of 96 knot positions in one pair. Another pair
changed 27 codes with identical spacing. For `PP_GammaType` 10 and 12 the two
selectors agreed on records 28 and 31 respectively. A later replacement can
still change the packet. Separately, a previous selection changed a tone
result from 499 to 551 while all 420 bytes of the current packet stayed fixed.

The [ZV-E10 report](notes/zve10-color-pipeline/zve10-four-stage-color-pipeline.md)
motivated this test for [#1186](https://github.com/AlphaPrism-dev/prism-research/issues/1186).
All addresses and results below come from the ILCE-6400 updater. The original
`EC::PQD_CamE` callback is a candidate for the monitoring path. This experiment
establishes CPU transformations under prepared inputs. It does not identify a
physical live-view frame, JPEG, recorded movie or panel response.

## What changes with mode

A packet consists of 96 little-endian words followed by nine metadata words
(420 bytes). In the ordinary test `scene` is zero, the current bank marker is
one, the adjustment and replacement controls are off and the directory column
is one. Each comparison uses the same scene, profile, marker, column and
inverse query of 600 in both calls. The table counts differences between EC
and capture. The PreReview caller produced the same packet as the develop
caller under the matched inputs.

| Inputs | EC row | Develop row | Changed codes | Changed positions | Changed metadata words | EC / develop inverse |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary, `CapMode` 0 | 10 | 10 | 0 | 0 | 0 | 123 / 123 |
| Ordinary, `CapMode` 17 | 10 | 0 | 86 | 62 | 4 | 123 / 116 |
| `scene` 8, `CapMode` 17 | 11 | 1 | 27 | 0 | 0 | 122 / 122 |
| `PP_GammaType` 10, either mode | 28 | 28 | 0 | 0 | 0 | 129 / 129 |
| `PP_GammaType` 12, either mode | 31 | 31 | 0 | 0 | 0 | 155 / 155 |

The first spacing difference between rows 10 and 0 occurs at zero-based
index 32, with positions 288 and 272. Rows 11 and 1 show why matching exponents
or a single inverse result cannot certify equality of two curves. Of **236
matched mode pairs** in 496 route cases, 63 changed the develop codes and 48
changed the metadata. These counts describe the fixture matrix, including
repeated selectors and both bank indices. They give no usage frequencies.

### Which row and column

1. Original command handlers `0x401d` and `0x4066` receive request records.
   [E2046](2046-avcam-photographic-scene-selection-reports.md) names the
   first two scene bytes `scene` and `stl_mov_select`.
   [E2017](2017-avcam-picture-profile-tone-and-mode-diagnostic-text.md) names
   the PP byte at request +0x1a. The harness resolves both Thumb pointers
   from the updater command table. It executes the 2,376-byte settings copy,
   second snapshot and descriptor constructors described by
   [E2005](2005-avcam-color-depth-snapshots-and-consumer.md) and
   [E2006](2006-avcam-imaging-snapshot-descriptor-constructor.md).
2. The selector at `0x63ba82fc` reads byte +0x726 of the bank addressed by
   the descriptor's +0x38 pointer. Markers 0 and 4 select lane zero. Markers
   1 and 255 select lane one. The primary table is `0x63f7b439` and the
   alternate table is `0x63f7b411`. A nonzero PP gamma byte indexes
   `0x63f7b3ef` in the tested range 1–16. Each table holds paired bytes.
   EC keeps the selected byte at work +0x639 and +0x637 and the pair's
   first byte at +0x638. This extends the earlier
   [E2398](2398-avcam-gamma-work-record-selection.md) boundary at `0x63ba83ea`.
3. The snapshot gate can copy the entire 0x6f0-byte EC work record from
   `0x643e910c` to `0x643e5b34`. The original capture writer at `0x63b87ea8`
   reads the latter. With its +0x474 input word clear, it carries +0x639 to
   parameter +0xfe and +0x638 to +0xff. Values 1 and 2 at capture input
   +0x850 can replace +0xfe with primary-table bytes at +0x10 and +0x12.
4. Let `C` be the caller's frame pointer plus 0x20. The develop routine
   `0x63ba95b4` reads parameter +0xff if the word at `C+0x1e0` is 17 or
   the word at `C+0x9a4` is 2. Otherwise it reads +0xfe. Controls 16, 18,
   0x111, 1, 3 and 0x102 distinguish equality and width. The original
   PreReview diagnostic prefix puts the format at `0x63f6ae27` in r0 and
   `CapMode`, `ExposureID` and `ContID` in r1, r2 and r3, with distinct
   test values. The separate DualRec-linked routine `0x63ba9334` reads
   +0xff throughout. Its inverse query is 255 from configuration +0x3f4
   in these fixtures. EC reads that field for lane zero and configuration
   +0x3e6 for lane one. Capture gets the selected query via parameter
   +0x106.
5. The builder reads slot `2 * row + column` of `0x64564ec8`. The capture
   column at parameter +0xfd normally comes from snapshot byte +0x636.
   A separate gate in `0x63b881ac..0x63b881ea` can change the column
   without changing the row.

In 72 additional cases, eight rows had both columns populated. With
`byte[0x64334359] = 1` and `byte[0x643e163c + 0x2a] = 0`, the writer selected
column zero for a **nonzero signed word** at `0x643e4b7c + 0x348` strictly
below the unsigned threshold byte `0x64334358`. At threshold 6, values 1, 5
and 0xffffffff selected zero. Values 6, 7 and 0x101 selected one. Input zero
first wrote zero and then one. With value 5, clearing the gate or setting the
inhibiting byte kept column one. These are prepared configuration bytes.

All eight rows changed codes between columns. Only row 0 changed spacing.
Holding row 0 and query 255 fixed, columns 1 and 0 differed at 87 codes,
31 positions and two metadata words. Position 64 moved from 1152 to 1088
and the inverse result changed from 32 to 64. Column 0 of row 0 happens to
use the subdivision schedule in the [ZV-E10 offline model](notes/zve10-color-pipeline/zve10-offline-look-model-and-fitting.md).
That schedule is one of five here.

## What the builder interpolates

The complete builder at `0x63ba8e88` separates two domains. For each of nine
bands the stock start and width arrays at `0x63e75c00` and `0x63e75c12`
partition 0–8192 at 32, 64, 128, 256, 512, 1024, 2048 and 4096. Exponent
`e` is the low byte of a word at row +0x180. The `2^e` positions are
`min(8191, start + j * (width >> e))` for **one-based** `j`.
Mode 0 writes the 96 positions at work +0x330, the natural exponent bytes
at +0x1a4 and nine words at +0x180 in source order `1,0,3,2,5,4,7,6,8`.
Mode 1 writes the positions at +0x4b0 and leaves that metadata untouched.

The first two words matter. As a negative control, decoding with the
[ZV-E10 note's order](notes/zve10-color-pipeline/zve10-native-color-porting-reference.md)
`0,1,3,2,5,4,7,6,8` was indistinguishable on 32 records with equal first
exponents. On rows 32–35, column 1, the natural pair was (4, 3) and the
packet held (3, 4). Keeping those words in place predicted position 4
instead of 2 at index zero and missed 23 of 96 positions on each row.
This comparison concerns the ILCE-6400 packet layout alone.

The optional lookup uses the **record value** `v` at each four-byte
stride, loaded as a halfword. The helper at `0x63dbbb88` receives the row
pointer in r2. For `k,f = divmod(v,64)` it reads both halfwords `T[k]` and
`T[k+1]`, including at exact knots, then computes

```text
u = ((64 - f) * T[k] + f * T[k + 1] + 32) // 64
```

The plain route uses `u = v`. Mode 1 keeps `u`. Mode 0 writes
`u // 64`, then conditionally rewrites the word for a final
`min(1023, (u + 32) // 64)`. [E1803](1803-avcam-forward-gamma-and-state-updates.md)
tested the isolated helper with bounded positions and 129 knots. Here the
seven pointers at `0x64564eac` and fourteen at `0x64564e70` resolve to 14
distinct locations holding monotone 1,025-halfword tables. Follow the
pointers individually. An initial assumption of one densely packed
allocation failed at the 196-byte gap after the table at `0x63e77cec`.
Original reads reach neighbor **1024**. In the 158,976 adjusted samples, using the
freshly generated positions instead of `v` gave 155,844 mismatches. Fusing
the two roundings gave 187 mismatches in 79,488 quantized samples.

The 1,944 direct returns cover every populated slot in both modes and 26
control combinations, plus all 36 null slots in both modes. The latter
returned 1 with unchanged work storage. The populated cases check 179,712
positions and the same number of output values. When both adjustments were
enabled, +0x631 took priority over +0x635. A nonzero r3 bypassed both.
Setting only +0x633 caused an unquantized copy and return 1, distinct from
the ordinary return 0. No downstream meaning is assigned to that branch.

Two other original consumers distinguish the axes.

- The inverse routine in [E2407](2407-avcam-photometric-table-arithmetic.md)
  receives the generated codes and natural exponents. The harness checks
  its six report fields, including its own first-band step, against an
  independent search. The [E2317](2317-avcam-three-stage-ec-tone-curve-calculation.md)
  tone evaluator uses both the generated codes and positions. Original code
  also constructs its two 28-point middle arrays, as detailed below.
- In the capture caller, input word +0x110 equal to 1 or 2, byte
  `C+0x7d7` clear and a supplied payload pointer enable a second build at
  `0x63ba985a`. Of 48 cases, 16 executed both passes. Original instructions
  at `0x63ba9896..0x63ba98d6` serialized the **first** axis at work +0x330
  shifted left eight and the full-precision values at +0x1b0 shifted left
  two. The two 512-byte areas at payload +0xb2c and +0xd2c each end in
  128 zero bytes. The replay verifies both clears and all 768 byte stores.
  Modes 0 and 3 and the inhibited cases left the payload sentinel intact.

## Which packet is copied

Each row below describes bounded original CPU execution in private RAM.
The harness chooses the order of the windows. The intervening jobs, event
services and scheduling have no simulated returns.

| Original window or entry | Observed data flow |
| --- | --- |
| `0x639220b4..0x639220c8`, `0x63d3d11e`, `0x639295b8..0x639295e6` | Saved settings at `0x64407c40` reach `0x64350f04` and `0x64354fe4`. The second descriptor is `0x6434cc3c`. |
| `0x639295ee..0x63b8c8a2`, `0x63b8c7e4..0x63b8c6b4` | The 188-byte descriptor reaches `0x643e7204`. The caller chooses the opposite bank using `index XOR 1`, base `0x643e72d8` and stride 0xb80. |
| `0x63b8c6c8..0x63dbbb3a` | One uninterrupted window runs selection, builder, inverse, tone and packet copies. The destination is opposite bank +0x748 +0x278, either `0x643e7c98` or `0x643e8818`. |
| `0x63dbbb3e..0x63dbbb52` | Separate gate and native snapshot copy. A nonzero byte at `0x6448f9a8` preserved the older snapshot in a matched control. |
| `0x63b8c806..0x63b8c816`, `0x63921b90..0x63921ba4` | The index writer toggles `0x6449d480`. The refresh loads the chosen bank and builds descriptor `0x6434ca54` fields +0x38 and +0x80. |
| `0x63b9f80e..0x63b9f864`, `0x639219b4..0x63bea3f4` | The +0x80 pointee supplies the 420 bytes at +0x278 to `0x6440af64`. The CamE wrapper passes `0x6440af64` and `0x6440b0e4` to PQD. A null object control bypasses the call. |
| `0x63b82fac..0x63b8301a`, `0x63b84152..0x63b88320` | Original getters select capture inputs. A second window uses the snapshot and writes the paired parameters at frame +0x1bc4. |
| `0x63d36f3c` and `0x638e12c4` to `0x63b7cf7a` | Develop supplies a side pointer and PreReview supplies null. Both windows finish before the time read and pool acquisition. |
| `0x63b7cfcc` or `0x63b7cfd0` to `0x63b7d030` | The whole `0x63ba95b4` routine returns. The nonnull side pointer gets the original packet. The outer caller copies the final packet to frame +0x3c74. The alternate run uses separate sentinel-filled scratch. |
| `0x63d36fea` and `0x638e12d0` to `0x63dc6da6`, then `0x63dc6daa..0x63bea3f4` | The isolated tail uses the prefix's saved frame and r4–r6. It supplies frame +0x3c74 and +0x3df4 to PQD. The intervening non-gamma BL and its possible effects are unverified. |
| `0x638e14f4..0x63b7ab64` | The DualRec-linked caller executes `0x63ba9334` and writes its own packet at the same relative destination. |

Two bank-order controls changed the saved PP byte after the settings copy.
The first computation still used row 31. After a new snapshot the next
computation used row 28. Refreshing before the separate index writer still
copied the earlier packet. Refreshing after it copied the new packet.

Another 32 sequences tracked `stl_mov_select` from the saved word through
`0x63b92d88..0x63b92df2`, including the native normalizer at `0x63dba976`.
For context halfword 0x307, input 0 became 1. For 0x302, input 1 became 0.
The neighboring 0x308 and 0x301 controls retained the input. The writer at
`0x63ba1fe2` takes the low byte of the word at `0x643f0f38+0x2d8` and
writes it to **opposite** bank +0x726. EC still read the **current** marker.
After separately exercising the flip and descriptor refresh, 12 sequences
changed packets. The row-31 PP controls remained equal. This tests bank
ownership under the stated order, without establishing a frame delay.

Finally, [E1791](1791-avcam-ec-gamma-work-tables.md)'s built-in selectors 1
and 2 at `C+0x636c` replaced the packet **after** inverse evaluation and the
optional side copy. Selector 3 preserved it. For row 31 and selector 1,
all 96 outer codes and seven metadata words changed while the inverse
result stayed 155. A row number alone cannot identify the final packet.

## A prior row can affect the tone result independently

The original EC writer at `0x63dbbb16..0x63dbbb1c` saves the row byte to
`0x643f1ad4`, which is control record `0x643f0f38` +0xb9c. The caller
at `0x63bc3bfa` reads that byte. In **60 two-pass sequences** the second
request always selected row 31, column 1. The packet hash and the result
of the inverse query 255 (5) were identical. The separate tone computation
at `0x63ba88b8` also depends on the earlier row and two gates.

| First row | Gate clear | Gate set, history copied | Gate set, copy skipped |
| --- | ---: | ---: | ---: |
| 31 | 499 | 499 | 499 |
| 32, 33 or 34 | 499 | 551 | 499 |
| 35 | 499 | 499 | 499 |

The table shows tone input 500 and the final halfword at work +0x6c0,
also stored at EC subrecord +0x41c. For the changed case, the first lookup
gave 315 and its log code was 8498. The middle curve raised that code to
9111. The exponent lookup then gave 477 instead of 315. At inputs 84, 500,
700 and 800, 12 of 20 gate pairs changed the result. Skipping the history
copy restored the gate-clear result in every case.

1. The retained control window starts at `0x63b8d106`. With snapshot
   +0x1014 bit 2 clear it copies 0xc16 bytes into `0x643ed99c`, preserving
   the old byte at +0x8df, through `0x63b96ef8`. With the bit set it
   branches to `0x63b9725a` without that copy. The experiment sets the bit
   only for this window, after descriptor preparation. Before each EC
   computation, `0x63b8ce7a..0x63b91506` copies 0xfb8 bytes back into the
   control record. This distinguishes transferred history from simply
   leaving the previous row in the work area.
2. Setup under control halfword 0x302 uses the original call at `0x63b8cf0a`.
   It selects object `0x64565138` through the guest data slot `0x64565134`.
   The dispatch window `0x63b8cf38..0x63bb3bf8` follows its +0x0c pointer
   `0x63bb3b81`. The test keeps that route fixed. It does not derive
   callback selection for other camera states.
3. The separate window `0x63bb3e48..0x63bb3e6e` reuses the saved arguments
   of that callback and runs the entire `0x63bc3808` child. Intervening
   callback jobs are excluded. The child transfers the prior row to
   `0x643f1ef0+0x515`. At control byte +0xb8a equal to 1 and prior rows
   32–35, it calls `0x63bc2758`. Its 28 input levels start at `0x63e7ec02`.
   Rows 32–34 each select a distinct 56-byte adjustment row starting at
   `0x63e7eb5a`. The three rows gave equal offsets. Row 35 uses zero
   adjustment. The original log helper converts the base and adjusted
   levels separately. The observed default path uses `0x63dbf090` to
   expand ten anchors into identical arrays with entry
   `floor(13312 * i / 27)`, for i from 0 through 27.
4. The carrier call at `0x63b8cfcc` receives the tone record as a stack
   argument. The window `0x63ba376c..0x63ba37f2` copies its two arrays at
   +0x40e and +0x446 to opposite bank +0x836 and +0x86e. The EC producer
   copies those bytes again to work +0x64e and +0x686.

The harness supplies the control fields and ordering. These windows show
that retention **can** change the CPU calculation. Whether the jobs run in
that order on successive frames remains open. A preliminary harness used
constructed identity arrays. Replacing them with native construction
preserved all six earlier case digests and enabled this history test.

## Inputs and setup

Use the local ILCE-6400 2.00 updater. If needed, extract it with
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`
from the repository root. The [harness](../../tools/research/avcam_gamma_replay.py)
checks the [manifest](../avcam-map/denominators.json) before execution.
The sole binary input is flat ORIL v4 `av-cam.bin`, 16,674,456 bytes at
`0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
The [catalog](../ISP_TRANSFORM_CATALOG.md) also discusses a different
camera build in [E0505](0505-av-cam-cc-3dlut-and-ec-gamma-pipeline.md).
Its addresses are excluded here.

The discovery pass used the image-matched, 58,144-function SQLite index
in immutable read-only mode. It lists `0x63ba8e88` as 1,196 bytes, with
calls from `0x63ba94dc`, `0x63ba957c`, `0x63ba97f6` and `0x63ba9aa2`.
These are navigation aids. The replay needs no index or live inputs.
No new function grades, delivery verdicts or hardware contracts are added.

Run with Python 3.15.2, Unicorn 2.1.4 and the Capstone 5.0.9 distribution.
Set `IMAGE_A` and `IMAGE_B` to two independent extractions of the updater.
The JSON contains case digests, example packet hashes and per-window counts.

```sh
set -eu
receipts=$(mktemp -d)
python -m tools.research.avcam_gamma_replay "$IMAGE_A" > "$receipts/a.json"
python -m tools.research.avcam_gamma_replay "$IMAGE_B" > "$receipts/b.json"
cmp "$receipts/a.json" "$receipts/b.json"
python - "$receipts/a.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
expected = "783f28ba60838d1fdea8c0ae263e44e63e639146bc1fe931f91b0ad4e15f484e"
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != expected:
    raise SystemExit("Unexpected EC gamma receipt")
PY
python -m unittest tests.test_avcam_gamma_replay -q
```

Both extractions produced identical JSON, SHA-256
`783f28ba60838d1fdea8c0ae263e44e63e639146bc1fe931f91b0ad4e15f484e`.

| Per-extraction corpus | SHA-256 of canonical case results |
| --- | --- |
| Builder | `98a31a7e0682f03345cb1589e976887e26afda8c737ba91376885bb4c8b0ff9d` |
| Routes | `0d35d1482171e63d2a16101e50d24b6ffbb72c9e2146f7e67633fc4326638769` |
| Columns | `3c545b9cb0000228ccf3bc069b6165861b6351732985b17556e168c37c43e5ad` |
| Bank order | `54f073fdbee9e97f61bb0c5c572a9245adb7ef01e1a3c67dbf324b2f0a48ca49` |
| Marker | `46de851d0e7a984320a09940f8e047852339ef4937451224eda111c7d5ffde74` |
| Coordinates | `031edc5784ced045c66f85ad94e7c8b2af56498dbfade9cf5f78c22dc00fa9e2` |
| Tone history | `872a9afd1ce2c48cd1d5c50bfe5cc6866919722bed2a31a6c396610597130703` |

The [integer reference](../../tools/research/_avcam_gamma_oracle.py)
reads the image independently of emulated RAM. The [VM](../../tools/research/_avcam_gamma_vm.py)
uses read-only code and numeric tables, writable guest BSS, private data
and stack, a 40,000-instruction cap per window and exact exit PCs. The
initialized callback page admits writes only during the original routing
window. The four-byte slot is the only permitted change on that page.
The harness checks allowed blocks and non-stack destinations, ordered
reads and stores of interest,
stack depth and callee-saved registers on complete direct returns. Every
case is repeated without the block and memory observation hooks and must
produce the same checked results. Counts above are for one pass. No code
patch, peripheral, service stub or camera participates.

### Limits and next experiment

The request bytes, initial bank state, private frame, neighboring records,
control flags and nonnull CamE object token are fixtures. The harness
specifies the boundaries and the prepared registers for each window.
The pre-review prefix clears frame +0x3e25.
An early attempt at a contiguous pass then reached the unrelated setup
at `0x63bec4f0` and failed the execution bound. The final experiment leaves
that call outside the two windows. The CamE token is never dereferenced.
No window enters a hardware setter. The
[earlier CamE dispatch study](0565-qemu-superslow-field-and-pqd-came-dispatch.md)
also distinguishes a submitted callback from a callback that actually ran.

The strongest next target is the ordering between the marker write,
index toggle, descriptor refresh and consumption by `0x639219b4`. Track
the selected bank and both packet hashes across a naturally scheduled
mode transition before assigning a preview or still-frame lifetime.
