# E3000001 - How the movie path selects and submits a SPICA tap buffer

2026-12-26. ILCE-6400 v2.00 updater, `av-cam.bin`, SPICA F01 / U-05. Verified offline.

**The movie reader is `0x6392d7b2`.** It reads the first word of the
16-byte record through a frame pointer. With a nonzero first word it
passes both address/length pairs to the routine named by the
`SpicaApiSetTaneKeisuu` error message. Original code selects one pair and
writes its size, address and control to AIF channel `0x34` or `0x37`.
The byte count for a matching cached 4K pair is 88,000 (`0x157c0`).

There are **two destinations** for the frame copy studied in
[E0863](0863-spica-irq74-ccnr-isr-ycpin-and-4k-tap-runtime-trace.md) and
[E0869](0869-spica-p2a-dual-stripe-p2b-ycpin-callers-and-p1c-tap-copy-decode.md).
The source watch alone cannot distinguish the two. Only the HS destination
supplied the tested movie reader. It can also read the source directly.
This extends the isolated copy and store in
[E9637](9637-avcam-p1c-p9r-loader-reporters.md)
and [E9640](9640-avcam-p1c-tap-record.md).

This corrects the write-only conclusion in [E0846](0846-avcam-spica-4k-tap-descriptor-boundary.md).

U-05 stays **partial**. The backing buffers are fixtures. The tested ARM
code programs registers in passive Unicorn memory. Live scheduling,
coefficient bytes fetched by DMA, engine completion and any scaling or
image-quality effect are unobserved.

## What was replayed

Each trial uses one fresh Cortex-A9 Unicorn instance. Separate bounded
windows share its RAM. No window skips an instruction, hooks a return,
installs an OS service, services a fault, maps the tap payload, or changes
firmware code. The gaps between windows matter. In particular these are
not continuous runs from task entry through the scheduler.

### From the loader to three frame records

`0x639220a0..0x6392237e` builds the primary vector. `0x6392237a` calls
`0x63d3d11e`, whose helper `0x63d3cfa0` stores `frame + 0x994` into
`vector + 8` at `0x63d3cfb4`. The tap field is `0x5ac` bytes farther
into that subobject, hence `frame + 0xf40`.

The window `0x639294b2..0x639295da` runs the gates, path formatting,
resource check, LoadMgr query, store, full frame copy and vector binding.
A nonzero byte at `0x643334e8 + 0xed` bypasses the path builder.
Otherwise **either** word at `0x6434cb64` or `0x64350eb4` being 4 or 5
enters it. The separate `frame + 0x9bc` word selects the filenames.
With value 4 the original formatter produces `mov_4k` Y1, C1, Y2, C2,
in that order. With value 1 the alternate-name controls give `mov` or
`mov_interlace` for step 1 and **`mov` for step 2 in both cases**.
E0846's statement that the second pair keeps the 4K paths is incorrect.

The `0x63920df8` constructor prefix creates the four entry pointers in
`0x6434c400` and assigns two owners in pairs. The warm-cache fixture
supplies active names, offsets 0/48,000, lengths 48,000/40,000 and two
backing addresses. All four original comparisons in `0x63d3cb66` return
action 0. `0x63d3cb1e` reads the entry's `+0xe0` pointer, adds the entry
offset to the backing address and returns the length. `0x63920e44`
combines entries 0/1 and 2/3. `0x639295a0` writes the four words. This
tests a matching cache, including the original string routines, without
assuming a file open or a loader completion.

| Frame | Vector | `vector[+8]` | Tap words start | Original edge |
| --- | --- | --- | --- | --- |
| `0x64350f04` | `0x6434ca54` | `0x64351898` | `0x64351e44` | Primary store and binding |
| `0x64354fe4` | `0x6434cc3c` | `0x64355978` | `0x64355f24` | `VD_Pre` calls at `0x639295ce` and `0x639295d6` |
| `0x6434cda4` | `0x6434c998` | `0x6434d738` | `0x6434dce4` | `HS_Main` calls at `0x63926ca4` and `0x63926cae`, `r4 == 2` |

Both full copies call `0x63d3d7be`. Its BL at `0x63d3d7ec` enters at
`0x63d3d2be`, four bytes before the indexed push at `0x63d3d2c2`.
The instructions at `0x63d3d432` and `0x63d3d436` form the destination
in `r6`. The load at `0x63d3d5da`
and store at `0x63d3d5dc` transfer exactly four words. In the alternate
HS branch (`r4 == 1` tested), `0x63926f0e` copies the 188-byte **vector**
and `0x63926f12` replaces only `+0x24`. The secondary `+8` still points
to the primary subobject. Selecting the secondary vector alone therefore
does not identify the tap buffer.

For a control, the fixture changed only the two backing addresses from
`0x24100000/0x24300000` to `0x25100000/0x25300000` before a second
original VD_Pre window, without another HS copy. The primary and
aliased paths used the new pair.
The HS copy kept the old pair. Both indices were tested. Three further
controls changed only the unselected records to independent decoys.
The verifier compares every read and write overlapping all three slots.

### Where the VD_Pre snapshot goes

The tested movie paths never read `0x64355f24`. Seven separate windows
after the event calls identify immediate recipients of `0x6434cc3c`.
Each ends before later work or dispatch. The first takes `r7` from the
published vector address. No event-service result is supplied.

| Window, exclusive end | Observed handoff |
| --- | --- |
| `0x639295ee..0x63b8c8a2` | Vector copied to `0x643e7204` |
| `0x6392961e..0x637b4c16` | Vector copied to `0x641f3640` |
| `0x63929652..0x63bcc0a2` | Vector address stored at `0x64407684` |
| `0x63929686..0x63ace5b4` | Vector copied to `0x643b4b0c` |
| `0x639296ba..0x639a2b80` | Vector copied to `0x64363114` |
| `0x639296ee..0x63bf9682` | Vector copied to `0x6441022c` |
| `0x63929724..0x63be41b8` | Vector copied to `0x64409d24` |

All 47 words matched in each vector copy. No prefix dereferenced the
snapshot tap slot. A subsequent worker reading it remains possible.

## Following the movie callers

The original routine at `0x638f79fc` (Thumb pointer at `0x645ac1e0`)
runs to return on the prepared frame. It reads
`[[0x6434ca54 + 8] + 0xb0]`. A zero there sets byte `param + 0xe94`
to 1, otherwise it becomes 0. The selector `0x63921ccc` returns
`0x6434c998` for nonzero and `0x6434ca54` for zero. The active
subobject supplies the job word at `+0x5cc` and the width/height
halfwords at `+0x634`. On these fixtures `param + 0xe58` keeps the job
(4 or 5) and `+0x14e/+0x150` receive 3840/2160. The fixture selects
row 1 of a two-row input at `[0x6434ba0c + 0x60]`, stride `0x2c`.
Its `+0x1c/+0x20` become the two ratio words at `param + 0xd04/+0xd08`.
Row 0 carries a different ratio.

Each entry below dereferences the task's first word to get `param` in
`r4`, calls `0x63921ccc` with the selector byte and saves the vector in
`r5`. The entry windows run through the stage-2 dispatch and the BL to
`0x63d3df54`. That helper accepts job 4 or 5, then `0x63920ee4` stores
the ratio and other parameters at manager `+0x468`. The next windows
start at a later dispatch, run up to an RC call to `0x6392d3e0` and
test the **separate** SPICA call sequence after it with preserved
registers and fixture image operands. The RC call is outside the replay.

| Entry | End after staging | Late dispatch | RC BLs, jobs 4 / 5 | Movie BLs, jobs 4 / 5 | Reachable / on paths to movie BLs |
| --- | --- | --- | --- | --- | ---: |
| `0x63913404` | `0x63914426` | `0x63915aee` | `0x63915c4a` / `0x63915ca0` | `0x63915c6e` / `0x63915cc0` | 5,176 / 753 |
| `0x63917084` | `0x63918042` | `0x63919206` | `0x63919418` / `0x6391948a` | `0x63919434` / `0x639194ba` | 4,477 / 939 |
| `0x6391ae64` | `0x6391bcca` | `0x6391d18a` | `0x6391d2ec` / `0x6391d350` | `0x6391d30c` / `0x6391d36c` | 3,612 / 749 |

Static cross-checks use reachable instructions, including the ADR-relative
BX tables and bounded TBB/TBH tables. On the reverse paths to these six
BLs, each procedure has exactly one local definition each of `r4` and
`r5`. Removing either definition or its staging call disconnects both
sites from entry. This assumes ordinary AAPCS callee preservation and
returning call edges. It does not establish that the scheduler reaches
those paths. All six observed BLs enter `0x6392d794` with the expected
link register and `r2` equal to the selected vector.

The split caller `0x63917084` aligns half of 3840 to a multiple of
64 and adds a 64-pixel margin for jobs 4 and 5. Both tested widths are
1984. The second iteration starts at `0x63919514` with the loop setup
from `0x63919206..0x63919270`. It uses `param + 0xe0c` for the handle,
instead of the first iteration's `+0xe08`. This checks both operand
sets independently. It makes no claim that a first job completed.
The two other callers pass the full width and are tested only through
the coefficient expansion return.

## Selection and hardware-facing writes

1. `0x6392d7b0` loads `[r5+8]`. The four loads at `0x6392d7b2`,
   `0x6392d7bc`, `0x6392d7c2` and `0x6392d7c6` read
   `+0x5ac/+0x5b0/+0x5b4/+0x5b8`. A zero first word skips the other
   three reads. The fallback duplicates `{[param+0x24], 0x157c0}`
   with `0x27000000` as the fixture address.
   Both an empty manager and a busy manager produced zeros at the
   writer and this fallback at the reader.
2. `0x6392d7de` calls `0x63a19ac8` with the handle and `sp+0x20c`.
   Its error string at `0x63f190ca` names `SpicaApiSetTaneKeisuu`.
   For a matching, available handle, `0x63a19e50` requires four
   nonzero words and saves them at `control + 0x98..0xa4`.
   The control address is `0x64393a14 + 0xb4 * unit + 0xc`.
   A zero in any of the last three fields returns 6 and preserves the
   open-time values. A stale handle or busy slot returns 3.
3. `0x63920f58` stages the manager row for `0x63d46834`, a tail
   branch to `0x6398eea4`. At `0x6398e818` a nonzero denominator gives
   `q = uint16(uint32(numerator << 6) / denominator)` using unsigned
   integer division. `0x6398e880` returns index 0 if subobject
   `+0x74 == 4` or `q <= byte[0x6441f928]`. Otherwise it returns 1.
   The latter byte comes through GOT `+0x5428`.
4. `0x6392d848` calls `0x63a19b38` (`SpicaApiExpandParam`).
   `0x63a1a104` checks the configuration via `0x63a1a0c0`. Its loads at
   `0x63a1a154` and `0x63a1a158` read the pair at `control + 0x98 + 8 * cfg[1]`.
   At `0x63d709c4` the pair is in `r2/r3`. The 19 words at core
   `+0x100..+0x148` are independently checked against the coordinate
   polynomial. Changing the selected address or length alone changes
   the AIF operand and leaves those 19 words unchanged.
5. The BL at `0x63d70b42` goes to `0x63a1b2d0`, beyond the
   [E6004](6004-avcam-2f-all-22-mmio-pages-original-replay.md)
   boundary. `0x63c01d7c(address, 0x10, 1)` returns the address
   unchanged on this branch. `0x63a1b2fa` submits to `0x639b1198`.
   The channel comes from `[hw+4+0xc]`. The original table at
   `[0x645ab0bc] = 0x63e2374c` uses `12 * channel + 4` for its base.

| Unit | Channel | Length at `0x639afa78` | Start at `0x639afa88` | Control at `0x639afa8c` |
| --- | --- | --- | --- | --- |
| 0 | `0x34` | `0xf3811324` | `0xf3811320` | `0xf3811300 = 2` |
| 1 | `0x37` | `0xf3911324` | `0xf3911320` | `0xf3911300 = 2` |

The observed order is clear `+0xc`, length, start, control, then 12
additional setup words. The control's low bit is clear. This is
programming only. With idle channels the split path continues to a **different** channel
`0x35/0x38` with start `0xff000000` and extent
`2 * 1984 * 2160 = 0x82c800`, then reaches `0x635dd200`, the unresolved
`get_tid` BLX. The service-table offset is `0x134` from `0x635c60d8`
([service roots](../avcam-map/service-roots.tsv),
[E0765](0765-oril-header-loader-roles.md)). This window stops before a kick.

### Why the diagnostic cannot select the pair for us

In `0x63927dee..0x639282fe` the tested high nibble 4 at subobject
`+0x684` selects `0x63927f56`. `0x63927f66` copies `frame[+0x24]` to
`frame + 0x9bc` (subobject `+0x28`). With matching word/byte keys in
the `0x63928198` path and `[vector[+4]+0x44] == 1`,
`0x639281de` latches this value into `frame + 0xa08` (subobject `+0x74`).
Setting the last gate to zero retains the earlier 1 on this path. Both
cases produce the four 4K names when the current value is 4. Only the
retained-value fixture permits index 1 above threshold.

The separate `0x63992540..0x639925be` prefix in
[E1816](1816-avcam-spica-zoom-and-noise-reports.md) uses floating-point
comparison and a different threshold byte at `0x6441dc48 + 0x11c`.
Both thresholds are set to 96 for this comparison.

| Input words | Integer `q` | Movie pair when `+0x74` holds 1 | Dual-recording TapStep byte |
| --- | ---: | --- | ---: |
| 95 / 64 | 95 | first | 1 |
| 96 / 64 | 96 | first | 2 |
| 193 / 128 | 96 | first | 2 |
| 97 / 64 | 97 | second | 2 |

The high byte of core `+0x38` is a separate choice. With
`byte[0x6441f928+2] = 1` and subobject byte `+0x6d2 = 1` the same second
pair reaches AIF with register value `1` instead of `0x101`.

### Failure controls

The alignment mask is 7 or 1 according to bit 14 of channel `+0x1c`.
Adding four to the selected address or length returns `-8` with the
first mask and succeeds with the second. An already-enabled channel
returns `-3`. On rejection the original AIF submission routine leaves
both sentinel words intact and issues no tap-channel writes.
`0x63a1b30a` sets `r0` to zero even then. The later expansion return
alone cannot verify a submission.

### A kick is insufficient evidence of an accepted tap pair

Eight **negative controls** use `0x63d4dfc6` to pre-enable both image
channels (`0x33/0x35` or `0x36/0x38`) in passive memory. Their submissions
both return `-3` at `0x63a1b3ba` and `0x63a1b356`, so neither reaches
the idle branch's task-ID service. The original execution path continues
through `0x63a1a386` into `0x63d70b4c`.

- In four cases the tap submission wrote control 2. `0x639afc3c` sets
  the enable bit, changing control to 3.
- In the other four cases the selected length was deliberately increased
  by four bytes. The tap submission returned `-8`. Both address and length
  sentinels remained intact, yet the enable store changed control to 1.

In **all eight**, `0x63d70b84` wrote 1 at core `+0x20`, and the entire
movie routine returned zero to its original BL continuation. This is a
counterexample to treating that return or kick as transfer evidence. It
does not establish an ordinary, successful frame or a hardware response.

## Inputs and setup

Use the repository Python environment and an already extracted, legally
supplied updater. Each input must be the same flat ORIL v4 image at
`0x635c6000`, 16,674,456 bytes, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
The [verifier](../../tools/research/spica_tap_replay.py) checks this pin
from `spica_indexer` before executing and again after the trials. The paths
below use two local extractions of that same build. No SQLite database,
camera, module, network service or tap file is required for replay.

Set `DEV_A` and `DEV_B` to the two extracted `0700_part_image/dev` directories.
Use the same Python environment for both runs. The receipt includes the runtime version.

```sh
set -eu
python -m tools.research.knowledge_map query 0x64351e44
python -m unittest -q tests.test_spica_tap_replay
out=$(mktemp -d)
python -m tools.research.spica_tap_replay "$DEV_A/nflasha3_unpacked/av-cam.bin" > "$out/a.json"
python -m tools.research.spica_tap_replay "$DEV_B/nflasha3_unpacked/av-cam.bin" > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
python - "$out/a.json" <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import sys
report = json.loads(Path(sys.argv[1]).read_text())
digest = sha256(json.dumps(report["trials"], sort_keys=True).encode()).hexdigest()
if digest != report["trials_sha256"] or digest != "705f3773704adf4afff5a4d97e969b0239f8065f1b86b9f02559fd4d70d362f4":
    raise SystemExit("Unexpected SPICA trials")
PY
```

Discovery used the tracked [P1C shard](../spica-map/shards/P1C_open_scope.json),
[linked copy record](../avcam-map/linked-v5-functions-1.jsonl) and the
image-matched av-cam SQLite index in immutable read-only mode. The index SHA-256
was `04a002dc1ed5d249cc9e4e576a0cac8900c4f11c112c29496ea021a4427ac362`.
Integrity was `ok`. Schema 1, image digest, size, base and 285 command
rows with flags 0/1 matched. The useful queries were the `string` /
`string_ref` join for `%spica%`, `function` extents, and `call_edge`
by `callee_va`. The verifier independently checks Thumb BL encodings
at every halfword in `[0x635c6000, 0x63dd6000)`. The seven targets
include both copy routines, the three staging sites, the six movie
calls and the AIF adapter. This scan excludes indirect and tail calls.

An independent LLVM 21.0.0 Thumb decode matched Capstone's instruction
lengths at 869 starts across selected windows. The four displacement
loads and length/start/control stores were also checked operand by operand.
For a second check, collect the `starts` dictionary passed to `run_case`
in the observed profile. For each sorted PC, decode the original image
at `PC - 0x635c6000` with `LLVMDisasmInstruction` for `thumbv7-none-eabi`
or `armv7-none-eabi` according to CPSR.T. A first sparse decode omitted
IT slots and failed at `0x635d9b2e`, `0x63a1bd06` and `0x63ab7850`.
Consuming the remaining slots of each Thumb IT block in order (38 extra
slots, excluded from the observed counts) matched **all 9,204 observed
instruction widths**. These comprise 4,959 16-bit and 4,079 32-bit Thumb
starts plus 166 ARM starts. This checks decode boundaries independently.
The execution results still come from Unicorn alone.

### Fixtures and results

- Python 3.15.2, the pinned Capstone 5.0.9 distribution and Unicorn
  2.1.4 were used for the recorded runs. The Capstone binding in that
  wheel reports `__version__ = 5.0.7`. The JSON records both versions.
- The verifier uses stock ARM and Thumb code, read-only literals and
  explicit writable guest data pages. Each window has an exclusive stop,
  a 40,000-instruction budget and poisoned unspecified general registers.
  The observed profile checks the actual reader and writer PCs, data
  transfers, argument registers and inner return codes. The control
  installs no observation hooks. GPRs and CPSR at each boundary and a
  final digest of writable pages must agree.
- The two singleton constructor windows end before destructor registration.
  `0x63d7095e` initializes both register maps. Resource switch cases
  `0x10/0x11` build `{0,3,1,1,1,1,1}`. A separate control-object setup
  uses those parameters through `0x63a1baf6`, before IRQ installation.
  Handle acquisition, active cache state, interpolation rows, mode
  flags, frame operands and passive MMIO are explicit fixtures.
- The diagnostic filter at `0x64556594` is zero in the replay fixture.
  Restoring its image value 3 for the movie call reaches the unresolved
  logging-service BLX at `0x635dd4bc` before the setter. Actual VD_Pre
  and HS entry controls reach the event-service BLX at `0x635dcf5c`.
  The separate later windows make no assertion about these services.
- Early exploratory runs hit the formatter's protected runtime data
  at `0x6455e6d4`, unresolved service calls and unmapped clock and
  auxiliary register pages. The final harness permits
  the formatter's writable data page as in
  [E2128](2128-avcam-native-spica-zoom-and-noise-report-text.md),
  provides passive clock pages at `0xf3400000` and `0xf3402000`,
  and maps unit `+0x7000` only for the busy-image control. It ends
  before unavailable service calls. No failed run counts below.

Each extract produced **152 observed trials and 152 controls**, 2,574
windows per profile. The base matrix covers three callers, jobs 4/5,
both units, all three routes, the two latch states and both split-loop
positions. Perturbations cover individual address and length changes,
zero fields, changed backing buffers, threshold comparisons, the
alternate gate and filenames, fallback, handle and AIF rejection.

| Final movie boundary | Trials per profile | Meaning |
| --- | ---: | --- |
| `0x6392d84c` | 48 | Expansion returned to the two full-width callers' shared callee |
| `0x635dd200` | 87 | Split setup reached the next channel's `get_tid` dispatch |
| `0x6392d7e2` | 8 | Setter returned 6 in six cases and 3 in two |
| `0x635dd4bc` | 1 | Logging service unavailable with the stock filter |
| `0x63919438` / `0x639194be` | 4 / 4 | Movie returns with both image submissions rejected |

Of the 143 trials that called the tap AIF routine, 136 programmed the
selected pair and seven rejected it. Both extracts and a repeat with
`python -O` produced byte-identical reports. The `trials_sha256` was
`705f3773704adf4afff5a4d97e969b0239f8065f1b86b9f02559fd4d70d362f4`.
The observed PC/mode/width digest was
`cbeb9b8af5918d603c38faac8d15c24bd00afc94e79059e0e54b61d95e2e82fa`.
An earlier fixture wrote all three callers' image operands on every
stack. Restricting the setup to each caller's own slots changed the
RAM digests. All other trial fields and the observed starts matched.

## Next discriminating observation

A scheduled 4K run would need to correlate the frame vector at
`0x6392d7b0`, the selected pair at `0x63a1a154`, and a transfer reading
the programmed span after enable. Distinguish the `+0x1300` tap
channel from `+0x1280` image traffic. A matching register write alone
cannot show that the engine fetched either table. A read of
`0x64355f24` by a later worker would identify a separate snapshot
consumer outside these windows.
