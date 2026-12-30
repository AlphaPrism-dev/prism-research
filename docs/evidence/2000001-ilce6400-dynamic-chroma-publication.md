# E2000001 — ILCE-6400 dynamic chroma from input records to eight CPU stores

2026-12-26. Verified offline on the ILCE-6400 2.00 updater, build 8.2.5.7.

All 24 signed terms of a selected calibration record can affect the eight published
coefficients. In two original paths, increasing a single input by 16 changed exactly
one of the eight output words. The matrix and packed grid stayed identical in each
pair. The callback can also compute a new vector and publish the previous one.
A model that reads only the calculator return misses that case and the rate limiter.

This addresses [#1186](https://github.com/AlphaPrism-dev/prism-research/issues/1186).
The [ZV-E10 note](notes/zve10-color-pipeline/zve10-native-color-porting-reference.md)
suggested the comparison. The addresses, producer decisions and numerical results
below come from the ILCE-6400 image. The test stops at CPU-side stores in a private
Unicorn VM. Pixel equations, physical register behavior and which frames carry a
given setting on a camera remain open.

## What was already known

[E0505](0505-av-cam-cc-3dlut-and-ec-gamma-pipeline.md) identified the dispatcher.
[E2660](2660-avcam-color-coefficient-vectors-q8-blends-and-sample-corrections.md)
established the signed Q8 arithmetic with staged vectors.
[E2662](2662-avcam-color-coefficient-publication-and-three-valued-selector.md)
tested mode and history suffixes, and
[E2666](2666-avcam-producer-selected-mode-three-color-coefficients.md) reached
mode 3 from two photographic caller windows.
[E2665](2665-avcam-photographic-color-matrix-selection-and-dual-publication.md)
followed the matrix to LUT resolver entry.
[E2118](2118-avcam-color-coefficient-record-assembly.md) started a separate
assembly interval after a matrix call.

This replay joins those boundaries using the stock object constructors, independently
reaches modes 1 through 5 from input records, follows the callback's alternating
slots, and checks the signed words issued by both consumers. The
[SetDevelopParam entry](3105-avcam-s1b-100pct-complete-shard-closure.md) and
many of its children already have ledger entries. No maturity grades change.

## Two paths into the same calculation

Addresses below are VAs. File offset is VA minus `0x635c6000`. Let `F` and `H`
be the records pointed to by the first two words of the dispatcher's first
argument. `B` is its second argument, `O = *(B+0x0c)` and `C` is the compact
record. All offsets are bytes.

| Step | Callback | SetDevelopParam |
| --- | --- | --- |
| Source | Seven local command handlers and two snapshots | A constructed develop record at `D+0x20` |
| Object construction | `0x63acddc4` at `0x63ace2f4` | `0x63accb84` at `0x63acd2fe` |
| Compact base | Selected slot + `0x234` | `D+0x4030+0x290` |
| `H`, `O` | `C+0xc8`, `C+0xdc` | `C+0xc4`, `C+0xd8` |
| Input producer | `0x63ae7604` | `0x63ae689c` |
| Tested ordinary `F[1]`, `H[3]`, `H[4]` | 0, 1, 0 | 1, 2, 3 |
| Indirect dispatch | `0x63acfae8` via `0x64560a88`, including index 4 → `0x63d8f4e6` | `0x63ace8d6` via `0x64560a68`, index 0 → `0x63acec0c` |
| BL into `0x63d8fec6` on those entries | `0x63d8f534` | `0x63acedf4` |
| Compact assembly | `0x63ae9e98` → `0x63ae8fd8` | `0x63aea4a4` → `0x63ae8fd8` |
| Chroma staging | `0x63ace3a4` → `0x63d93020` → `0x6445189c` | `0x63acd35e` → `0x63d93020` → `D+0x4258` |
| Submitter BL to `0x63bed060` | `0x63beaea4` | `0x63dc6bf4` |

Both constructors make **`O+0x36` and `H+0x4a` the same address**. The first
copy at `0x63ad2c76` writes eight halfwords there through `0x63d8fb8e`. After
all six dispatcher calls and its tail branch to `0x63ad380c`, the loop at
`0x63ae9004/0x63ae900a` reads them from `H+0x4a` and stores them at
`C+0x2e`. The stage loop at `0x63d9302c/0x63d9302e` preserves order.
The replay checks the effective addresses of all sixteen loads, both ordered
store sequences and the eight values at each boundary.

### Callback and snapshot boundaries

The harness enters the handlers through odd pointers in the stock command
table. Each returns 1 on the packaged report configuration. The request layout
follows [E0771](0771-avcam-imaging-parameter-comparisons.md),
[E0773](0773-avcam-picture-profile-effect-and-stabilization-checks.md),
[E2019](2019-avcam-picture-profile-knee-saturation-and-hue-reports.md),
[E2021](2021-avcam-standalone-color-and-tone-diagnostic-text.md) and
[E2046](2046-avcam-photographic-scene-selection-reports.md).

| Command | Request | Saved and snapshot offsets | Develop offsets | Destination |
| --- | --- | --- | --- | --- |
| `0x401d` scene | +8 | +0x13c | +0xa4 | `F+0x17` for the tested scenes |
| `0x4039` color mode | +8 | +0x634 | +0xec | `F+0x28` when nonzero |
| `0x403a`, `0x403b` contrast, saturation | +8 each | +0x638, +0x639 | +0xf0, +0xf1 | `F+0x2d`, `F+0x2a` |
| `0x404e`, `0x4051` movie and still color space | +8 each | +0x640, +0x644 | +0xf8, +0xfc | `F+0x2f`, `F+0x2e` |
| `0x4066` PP color mode and level | +8, +9 | +0x19c, +0x1a0 | +0x134, +0x138 | color fallback and `F+0x29` |
| `0x4066` PP saturation and hue | +0x15, +0x16 | +0x1b2, +0x1b3 | +0x14a, +0x14b | `F+0x2b`, `F+0x2c` |

The callback experiment uses separate original windows and one shared VM.
It never injects a result at a service call.

1. `0x639220a0..0x639220c8` copies 2,376 bytes from `0x64407c40` to
   `0x64350f04`. The [E2006 constructor](2006-avcam-imaging-snapshot-descriptor-constructor.md)
   builds the first descriptor at `0x6434ca54`. The stage initializer at
   `0x63beaa94` populates `0x6440a244` from image-relative operands.
2. `0x63925b5c..0x63925b84` reads the current slot and calls `0x63d3d0c8`.
   `0x639295b8..0x639295da` executes the complete second snapshot routine
   and descriptor constructor. `0x63929692..0x63ace5ba` copies all 188
   descriptor bytes to `0x643b4b0c` and supplies callback pointer `0x63ace525`.
   These extend [E2005](2005-avcam-color-depth-snapshots-and-consumer.md).
3. The harness invokes that callback pointer separately. From `0x63ace524`
   through the restored frame at `0x63ace55a`, execution is continuous.
   The target is `0x643ae684 + 0x11f0 * (index XOR 1)` with the old index
   at `0x644997d9`. The native copy at `0x63ace280` preserves 0x338 bytes
   starting at the previous `H`. After calculation and compact assembly,
   `0x63ace554` writes the new index. The resulting `O` addresses
   `0x643ae994` and `0x643afb84` reproduce the two pointers observed in
   [E9256](9256-cp13-hub-live-power-off-ids-and-cc-out-pointers.md).
4. The slot getter window runs again. The descriptor at +0x98 now points
   to the new `C`. The VD window `0x63925dee..0x63925e10` fills the stages.
   The SetDevPrm window `0x63903666..0x63903672` calls `0x63d3dc0a` and
   the complete `0x63bead58` with that stage table and prepared objects.

Queueing, the callback's final continuation, intervening frame work, the entry
state of the two consumers and their scheduling are outside those windows.
The develop replay runs **one uninterrupted prefix** from
`0x63d36e48` to `0x63d36eac`, including the calls at `0x63d36ea2` and
`0x63d36ea8`. It supplies the parent record, two constructed IFDs, separate
payload storage and the input to the bank selector. The native directory
lookups run normally. No assertion is made about a complete JPEG or MakerNote.

## Selector and arithmetic checks

The sweeps cover standalone color codes 0–27 and PP values 1–22 with
standalone color zero. The callback reads a 22-byte table at `0x63f6c004`
for the latter case. PP values 1 and 2 give color codes 15 and 16. A nonzero
standalone color wins the tested selection, while a nonzero PP value still
supplies level. With PP zero, the level is 8. PP values 12–20 also set
`F+0xb8`, which replaces the late result with
`(-59,-23,-59,-23,64,64,64,64)` under these conditions.

The two paths supply the same test point from different inputs. In the
callback, saved +0x10c is set to 1. `0x63ae81f6` reads the pair at
`0x64439e64` and the producer writes it at `F+0x1a8`. The develop fixture
sets the contribution at index 9 (counting from zero) to 16, with the other eleven
zero, and loads the point from `P+0x700` where `P = 0x643349b8`. The
harness checks the weights and the resulting pair at `H+0x29c`. Both
routes check the original calculator's packed operand at `0x63ad232e`.
Color code 9 and scene 23 take the alternate `H+0x2e8` source.

For the ordinary selection, `0x63ad5474` reads 24 signed halfwords from
`T+0x900+48*O[1]`, with `T = 0x6442d768`. Selector 30 uses the packaged
zero vector at `0x63e696a4`. The adjustment record starts at `0x6442fb48`
on these paths. Lanes 0–3 use signed bytes at +0x34 through +0x37.
Lanes 4–7 use unsigned bytes at +0x30 through +0x33.
Adding it to the base gives A. Adding the first or second delta group to A
gives B or C. These feed the three separately floored Q8 blends of E2660.

At (19400, 12500), color mode 1 selects row 1. The five weights are
`(144,96,160,0,179)`. The published vector is
`(-32,13,-22,22,70,87,56,119)`. Each independent +16 perturbation
changes just its corresponding lane on both paths.

| Perturbed group | Changes in lanes 0 through 7 in eight separate trials |
| --- | --- |
| Base | 16, 16, 16, 16, 16, 16, 16, 16 |
| First delta | 3, 3, 3, 2, 3, 3, 3, 3 |
| Second delta | 7, 7, 7, 7, 7, 7, 7, 7 |

The header, matrix, weights and packed 1,620-byte bank match the control in
all 48 comparisons. This separates these output parameters from the grid on
the measured paths. It does not determine the order of pixel operations.
The eight published terms also agree across the two routes in all 28
standalone color pairs and all 22 PP pairs with scene zero and matched inputs.

### Five modes from original input records

At (20800, 12345) the ordinary row-1 result is
`(-25,24,-41,46,42,117,66,122)`. The table shows separate trials.
No coefficient mode or selector was written by the harness after entry.

| Input | `O[0],O[1],O[2]` | Published terms |
| --- | --- | --- |
| Scene 23, single Q6 scale 43 | 0, 0, 1 | −31, −4, 0, 2, 67, 36, 39, 71 |
| Scene 27, four Q6 scales | 0, 0, 2 | −26, 24, −41, 46, 33, 113, 84, 139 |
| Scene 26, callback with zero delay | 13, 18, 3 | 9, 63, −50, 54, 0, 129, 87, 132 |
| Scene 26, develop with clear gate | 13, 18, 3 | −8, 24, −41, 46, 42, 117, 66, 122 |
| Standalone color 0, PP 1, level 3 | 6, 4, 4 | −16, 20, −48, 50, 61, 103, 80, 111 |
| Standalone color 0, PP 2, level 3 | 6, 4, 5 | −31, 29, −32, 43, 46, 121, 57, 118 |

Scene 23 substitutes (0, 16000) in the prepared fixture. Modes 1 and 2
multiply lanes 4–7 by signed scales, add 32 and divide by 64 with truncation
toward zero. The single scale comes from `T+0x1010` on both tested paths,
with zero selecting 64. The four scales at `T+0x1028` are (51,62,81,73).
Modes 4 and 5 add the rows at `T+0x1040` and `T+0x1050`, scaled by
`level/8` with arithmetic shift for levels 1–7 and applied in full otherwise.

For the staged controls, hue adds alternating signed multiples of 11 to lanes
0–3. Saturation, PP saturation and contrast apply two Q8 factors to lanes 4–7.
The factors are `max(0,256+13*saturation+7*pp_saturation)` and
`256−17*contrast` for contrast in [−3,3]. The test checks rounding before
the final clamp to [0,255]. The first four lanes clamp to [−256,255].

### History and retention

For scene 26 in the callback, the comparison at `0x63af0742` uses the
halfword at `P+0x326` on the tested path. The writes at `0x63af07a0` and
`0x63aee366` carry the selected value through `0x643b5a8a` to `H+0x248`.
With threshold 2 this gate becomes 256 on call 3. The consumer then selects
B and adds the four signed terms at `T+0x1030` with weight 256. The target
changes to `(9,63,-50,54,-16,129,87,132)` before clipping. At threshold
0 the change is immediate. The develop path with the same scene retains the
clear gate in this fixture.

The callback limits each Q16 history step to `floor(rate*65536/60)`.
At rates 3 and 7 the two limits are 3276 and 7645. The final halfword uses
`(history+32768) >> 16`. These counts are repeated invocations, with no
assumption about frame rate.

| Call | Gate | Q16 lane 0 | Q16 lane 4 | Published terms |
| ---: | ---: | ---: | ---: | --- |
| 1–2 | 0 | −524288 | 2752512 | −8, 24, −41, 46, 42, 117, 66, 122 |
| 3 | 256 | −521012 | 2744867 | −8, 24, −41, 46, 42, 117, 66, 122 |
| 7 | 256 | −507908 | 2714287 | −8, 24, −41, 46, 41, 118, 67, 123 |
| 13 | 256 | −488252 | 2668417 | −7, 25, −42, 47, 41, 118, 67, 123 |

With delay 1 and both rates set to 30, the first limited step is exactly
half a unit. Lane 0 moves from −8 to −7 and lane 4 stays at 42, as expected
for rounding toward the greater integer on a tie. Zero rates preserve both.

Separately, snapshot halfword +6 equal to `0x040d` sets `F[0x42]` at
`0x63ae7a90`. The calculator still returns the new eight terms. Both the
Q16 update and primary publication are suppressed. The previous slot's
`(111,-112,113,-114,115,116,117,118)` survives into the compact record,
stage and CPU stores. The adjacent `0x040c` and `0x040e` controls publish
the new vector. The develop producer clears this byte at `0x63ae6cac`
even for input `0x040d`.

### Conditional second copy and final order

Eight additional windows end at `0x63d8fed8`, before matrix calculation.
They cross the two paths with report bytes 0, 1, 2 and 255 at `0x643b63d9`.
The develop window starts at `0x63acd2de` with prepared registers after
the optional entry log. It makes no claim about that log returning.
Only the three nonzero develop cases copy all eight halfwords to
`B[2]+0x6a` via `0x63ad2ce2` (here `B[2]` means the pointer at byte +8).
The conditions are nonzero `F[3]` and nonzero saved `F[1]`. The regular
submission path above consumes `H+0x4a` even with this copy absent.

The final helper `0x63cc778e` sign-extends each halfword to a 32-bit
store. The offsets are relative to the selected object's supplied base.

| Lane | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Offset | 0x156a4 | 0x156b8 | 0x156a8 | 0x156b4 | 0x156ac | 0x156c0 | 0x156b0 | 0x156bc |
| Store PC low 16 bits, prefix 0x63cc | 7562 | 75ea | 757e | 75ce | 7598 | 761e | 75b2 | 7604 |

The resolver uses object +0x474 with stride 12. The byte at +0x7c8 selects
index 0 for zero and 2 for tested nonzero values 1 and 2. A zero base pointer
at entry +4 suppresses all eight writes. The other bank and all gaps between
LUT windows remain unchanged.

## Inputs and setup

The [replay](../../tools/research/avcam_cc_replay.py) and
[scalar model](../../tools/research/_avcam_cc_oracle.py) use Python 3.15.2,
Unicorn 2.1.4 and Capstone 5.0.9 (binding 5.0.7). The input is the original
16,674,456-byte ORIL v4 `av-cam.bin`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
The [manifest](../avcam-map/denominators.json) pins the input. The
[E2450](2450-avcam-makernote-parent-field-windows.md) index used to locate
callers was checked read-only, including all 58,144 candidate rows and logical
digest `e41c44f2695b38229bee2d5c1c0ccb3c0a0e9636251550bf07e862eb5eeb22b1`.
The verifier itself needs only the repository, its Python dependencies and
the extracted image.

With the local retail installer and the unpacking dependencies in place, run
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`.
The default input is
`firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin`.
For a single pass run `python -m tools.research.avcam_cc_replay` at the
repository root. For the repeat check set `IMAGE_A` and `IMAGE_B` to two
separately unpacked copies. The same receipt covers the
[grid and bank checks](2000002-ilce6400-grid-conversion-and-submission.md).

```sh
set -eu
mkdir -p artifacts/analysis
out=$(mktemp -d artifacts/analysis/cc-1186.XXXXXX)
python -m unittest -q tests.test_avcam_cc_replay
python -m tools.research.avcam_cc_replay "$IMAGE_A" > "$out/a.json"
python -m tools.research.avcam_cc_replay "$IMAGE_B" > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
shasum -a 256 "$out/a.json" "$out/b.json"
```

Both receipts are 276,173 bytes with SHA-256
`df01c96dcbf11c468768c8e0b82ae717f97931a9008ae9cf8d249225a2da1214`.
Each image ran 286 cases in each of two profiles. The 147 callback cases
exercised 261 dispatches, the 131 develop cases exercised 131 dispatches,
and eight separate mirror checks stopped at the chroma return. Three of
the 392 full dispatches had the chroma object deliberately absent. Each of the
other 389 issued eight matching signed words. Each profile used 3,488 bounded
windows. The longest observed window used 137,825 instructions. The two large
paths have a 250,000-instruction cap, the remaining windows 20,000, each with
a five-second limit and an exact required PC.

## Controls and limits

- All executable bytes and all indirect code pointers are stock. The input
  messages, calibration, coordinates, previous slot, metadata storage and
  output objects are constructed. The packaged runtime rows at `T+0x900`,
  the eight adjustment bytes and the three plane sets are zero in this image.
  Nonzero calibration data in the VM are fixtures. The measured numbers are
  unsuitable as factory presets.
- One profile observes instructions and writes. The other has no code or
  memory observation hooks. Both run the same write-only sinks. The two
  profiles compare window-end registers, the final state of the writable
  guest ranges after each pass and the ordered sink writes. No response
  from an OS service, logger or peripheral is supplied. The callback also
  emits one 32-bit store of `0x643b2c18` at `0xf30317e0` from `0x63b2dfc8`.
  Only that store is accepted at this address. The replay makes no claim
  about its device effect.
- Early trials with missing record pointers, missing IFD entries or the
  packaged zero quadratic divisor at `P+0xc58` encountered faults or
  diagnostics. The working fixture supplies disjoint records, explicit
  directory entries and divisor 10000. A global memory-read observer
  perturbed the Thumb predicate at `0x63ad3a82`. Effective source addresses
  are checked at the original load instructions instead.
- A constructed store followed by a load could read back a Unicorn page
  mapped with only `UC_PROT_WRITE`. The final harness uses MMIO callbacks
  with allowlisted word offsets. On any attempted read the VM stops and
  the run fails. The [hermetic tests](../../tests/test_avcam_cc_replay.py)
  include that store/load pair, a store into a window gap and an infinite
  branch under an eight-instruction cap.
- The next independent check is to recover nonzero, build-matched
  calibration and history inputs and compare their output descriptors.
  Effects on live view, JPEG, Movie, other firmware builds and the ZV-E10
  have not been tested here.
