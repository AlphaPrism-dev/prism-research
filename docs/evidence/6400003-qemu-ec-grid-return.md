# E6400003 — A transient EC grid on the ILCE-6400 return from Movie

2026-12-26. Packaged ILCE-6400 2.00, 2019 update, 8.2.5.7.
Offline QEMU observations and bounded original-code replays.

**The second prefix changes because the previous EC job wrote 117
instead of 113.** The first eight cells of the first array stay at 5. The mode
word has already cleared when the coefficient writer sees a gamma
selector that is still 10. The next grid uses that coefficient before
the writer runs again. In three fresh traces
the resulting 48 × 26 loop passed 234 to the original logarithm on all
1,248 iterations. Its first eight output halfwords were `0x07de`.

The two earlier v4 traces still fail. They record the output and omit the
coefficient at the call. A separate QMP timing mismatch also affects R16.
The two QEMU builds differ in handling the thumbnail fill. Both produced
virtual MP4 containers even though their late EC counts differ.

## Inputs and setup

Use the [EC tool instructions](../../tools/native/ilce6400-ec-trace/README.md)
and [E6400002 acquisition sequence](6400002-qemu-ec-frame-order.md).
The [run manifest](manifests/6400003-ec-grid-return.csv) gives the SHA-256
of each private receipt, plugin, trace, available report including its final
newline, and the files read from each virtual card. Byte cuts and frame
numbers follow acquisition order. R and G use `capture.json`. F and W
are independent diagnostics with `diagnostic.json` and no Rust verdict.
The 21 sets contain 149 pauses. I checked the sample hashes, both
observer configurations where present and every retained trace digest.

- Both [E6400001 extractions](6400001-qemu-packaged-fat-locale.md) give the
  same 16,674,456-byte `av-cam.bin`, ORIL base `0x635c6000`, SHA-256
  `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  Both local packaged sets match all eight [boot pins](../../tools/native/ilce6400-ec-trace/inputs.json).
  Both WBI inputs and the recovered 3,772-byte logging input match too.
  The G, F and W series reuse the same verified packaged set from A.
  G3 uses extraction B for the WBI. The other G, F and W runs use A.
- QEMU 11.1.3, macOS arm64, Python 3.15.2, GLib 2.90.2, Rust 1.100.
  The older system executable is
  `0d749026d3f13fc131bb69837eb2df2f488a403e19bf13df558bfba02c66d441`.
  The newer one is
  `98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50`.
  Both identify as `v11.1.3-dirty`. I checked all three executable hashes
  in each receipt against the corresponding local build.
- Every run starts with a fresh overlay and a private sparse card. The
  driver uses the normal rear-panel Movie control twice, no lens,
  modeled bars and IIF1, `movie-codec-hle=on`, `-net none` and
  `-icount shift=0,sleep=on`. The bound is 540 wall seconds. No debugger,
  guest commands, forced mode, injected return or physical device.
- From the repository root, with the paths prepared as in the tool README,
  use the following commands separately for each build and fresh OUT.
  Set DATA to the verified packaged directory.

```sh
export ALPHAPRISM_EMULATORS="$PWD"
m=tools/native/ilce6400-ec-trace/Cargo.toml
cargo build --release --locked --offline --manifest-path "$m"
python -m tools.research.qemu_ec_capture "$FW" "$OUT" --qemu-dir "$Q" --data-dir "$DATA" --trace-grid
tools/native/ilce6400-ec-trace/target/release/ilce6400-ec-trace --grid "$OUT"
```

For v4 use `--trace` or omit the option for a control. Read v4 without
`--grid`. The [v5 pins](../../tools/native/ilce6400-ec-trace/grid.json)
bind the complete v4 manifest and the [supplement](../../tools/native/ilce6400-ec-trace/grid.tsv).
The original observer fills all 64 probe slots. A second instance of
the same read-only v7 source adds 11 sites and 26 RAM reads. Each
instance flushes each hit and has its own 220,000-event bound. The QMP
driver checks that neither file grows during a pause.

## What the v4 holdouts actually show

The reader built at `1e5fa5c6cb8ad0727dde83af23ddacbf6d78e944` and the
updated reader gave byte-identical stdout and stderr and the same exit
codes on all eleven R runs. All seven R9–R15 reports match E6400002.
I checked the trace and plugin hashes independently, including the ends of
the rejected logs. Each paused RAM set matches its three hashes, lengths
and reported fields. The executable range and both logarithm tables match
the original image at the pauses. Receipt consistency alone cannot prove
who ran the experiment.

| Run | QEMU | EC observation | After and settled |
| --- | --- | --- | --- |
| R9–R15 | Older | R10 and R13 have no plugin | 2,2,2 |
| R16 | Newer | Reject interval 488, frame 515, grid hit 48 | 4,4,4 |
| R17 | Newer | No plugin | 4,4,4 |
| R18 | Newer | Reject interval 466, frame 493, grid hit 47 | 4,4,4 |
| R19 | Older | 47 ordinary grids, v4 accepted | 2,2,2 |

R16 and R18 have 109 and 107 ordinary grids respectively, plus one
changed grid each. At `0x63babe00` the changed calls have r2 = 26,
r10 = 1,248, r6 = 5, r8 = `0x6449d481` and eight zero input halfwords.
The exit at `0x63babe3c` still has r4 = r10 and r0 = r3 = `0x07de`.
The first eight output lanes are 5 at `0x643ea174` and 2,014 at
`0x643eacb4`. No v4 event samples the multiplier byte, the gamma byte
or the table selector directly. At the seven pauses the multiplier
reads 113, 113, 113, 64, 64, 113, 113. Inferring 117 for those two
unsampled instants depends on the original code and tables below.

**A second rejection is hidden in R16.** At byte 18,646,495 the last
event is 43,462 (`countIn`). The latest `shutter` at 43,418 has
frame 770 and field 0. RAM at `0x6435184c` already contains
`771, 771, 0x01930750, 1`. Its tick matches r0 of `arm` at 43,461.
Only after resume do `vdpre` at 43,466, `putC` at 43,476 and
`shutter` at 43,477 show the new frame. The latter two read exactly
those 16 timing bytes. The original handler passes `0x64350f04 + 0x948` to
`0x638f5328` at `0x63924ba8`. This callee stores the tick at
`0x638f5346` and frame/field words on both paths at
`0x638f5374..7a` or `0x638f5392..98`, before `countIn` at
`0x63924c90`. W1 has a similar boot cut, 103/1 versus 104/0.
Neither later readback can be moved before its cut. The R18 selections
match all seven cuts, including a preview pause at `plane`.

## Where 117 comes from

Let S = `0x643f0f38`, I = `0x6449d481`, B = `0x64333ef8` and
W = `0x643e910c`. The three source bytes in B are runtime data.
The seven QMP samples in each G run and every observed selection agree
on B + `0x32` = 64, B + `0x36` = 113 and B + `0x156` = 117.

1. At `0x63bae632` the original writer reads the mode word S + `0x2d8`.
   For 1 through 3 the unsigned subtract/compare selects B + `0x32`
   at `0x63bae63c` and stores it at `0x63bae726`. Only 1 occurred
   on that path here. With word 0, `0x63bae642` stores B + `0x36`
   at I + `0xaf7` = `0x6449df78`.
2. The load at `0x63bae646` gets the nonzero B + `0x156` byte.
   The load and compare at `0x63bae64c..50` test S + `0xb9c`
   (`0x643f1ad4`) against 10. The **conditional STRB at `0x63bae654`**
   overwrites 113 with 117 when equal. A v7 hit there also occurs
   when the predicate is false. The reader checks r2, r3, CPSR.Z,
   the old 113 and the actual byte at `0x63bae72a`. Just before
   the call to `0x63b46868` the observed guard bytes at `0x64425d31` and
   `0x6449ab56` are 1 and 0, excluding the later override. At
   `0x63bae750` r1 and I + `0xaf7` agree. The destination of this
   halfword store is `0x6416ff02`. The paused mirror matches too.
3. The next job can call `0x63babd98` from `0x63bc77e4` **before**
   running its own coefficient writer. The descriptor at `0x643f5054`
   names PA `0x1679a390`, read through VA `0x7679a390`. The dimensions
   at +8 and +10 are copied into the output header. The lower bound
   from `0x64425cf2` is 5, also the fallback for a zero bound.
   The loop at `0x63babe12` reads a halfword, stores the maximum
   of input and bound at `0x63babe20`, loads the byte from
   `[r8 + 0xaf7]` at `0x63babe24`, shifts the halfword right once,
   multiplies and calls `0x63b4cfa0` at `0x63babe2c`. The store at
   `0x63babe30` puts its result `0xb40` bytes above the first lane.
4. Following [E1893](1893-avcam-capture-logarithm-and-exponent-tables.md),
   normalize the nonzero product to bit 31. The index is bits 30..23.
   The byte at `0x6441ca68` was zero at loop entry and exit, selecting
   `0x63f7ab7b`. Both products have highest set bit 7. The result is
   `7 × 256` plus the original indexed byte.

| Geometry | Multiplier | BL r0 | Index | Table byte | Output |
| --- | ---: | ---: | ---: | --- | --- |
| 44 × 30 | 113 | 226 | 196 | `0xd1` | `0x07d1` |
| 48 × 26 | 117 | 234 | 212 | `0xde` | `0x07de` |

The branch is about the mode and gamma inputs. Geometry is a measured
cross-check. The multiplier is read from I, with no division by the
number of grid cells. Only the first eight raw input lanes were sampled
by TCG. Every call argument was captured independently. The whole
44 × 30 plane was zero at the pauses. This gives no measurement of
scene response or physical panel frequency.

## Why the control fields disagree for two jobs

The W1 store watch saw the mode write at `0x63b92dbe`, tag read,
coefficient selection and publication, then a byte store from
`0x63dbbb1a` into `0x643f1ad4`, in that order on 745 complete
writer sequences. The word copy at ARM `0x63ab80d4` before the next
mode write retained the low byte. The final sequence ends after the
tag. In frames 504 and 505 the mode was 0 and the old byte 10.
The final byte store of 505 wrote 0. Selection first saw 0 in 506.

W2 followed both sources over 687 VD_Pre entries, frames 27–713.
At `0x63b92da0` the source word at `0x64355124` was still 1 across
the return. The helper called at `0x63b92dac` also uses the halfword
at S. At `0x63dba976` it passes S + `0x2d4` and S to
`0x63dba8c4`. For input 1 the XOR at `0x63dba964` maps the
observed keys `0x307`, `0x308` and `0x324` to 1, and `0x323`
and `0x302` to 0. The return is stored at S + `0x2d8`.
The alternative `0x63b92dee` did not occur.

The [E2398 gamma preparation](2398-avcam-gamma-work-record-selection.md)
then runs **after** the coefficient store. The marker read at
`0x63ba830a` is at +`0x726` of the alternating object pointed to by
`[0x643e7204 + 0x38]`. Markers 0 and 1 choose lanes 0 and 1.
For the return the row selector at `0x64355120` and the alternate
selector at `0x64355618` are both zero. The lookup at `0x63ba8392`
uses row zero of `0x63f7b439` with bytes 0 and 10. The next store
sets W + `0x639` = `0x643e9745`. The byte agrees at the end of
preparation and at the call to `0x63dbbab6`. The load/store at
`0x63dbbb16..1a` passes it to S + `0xb9c`. Readback at
`0x63dbbb1c` agrees in all 687 cases. The preceding job's readback
matches the next tag-time byte in all 686 adjacent pairs.

| W2 frame | S key | Mode | Byte at tag | Grid multiplier | New multiplier | Marker | Byte after copy |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 463 | `0x307` | 1 | 10 | — | 64 | 1 | 10 |
| 464 | `0x323` | 0 | 10 | — | 117 | 1 | 10 |
| 465 | `0x302` | 0 | 10 | 117 | 117 | 0 | 0 |
| 466 | `0x302` | 0 | 0 | — | 113 | 0 | 0 |

In frame 465 the marker at `0x643e79fe` had cleared. In 464 the
other slot's marker at `0x643e857e` was still 1. This accounts for
the observed lag without assigning a physical meaning to the markers.

## Replication and checks

The [reader](../../tools/native/ilce6400-ec-trace/src/grid.rs)
joins VD_Pre, tag, plane and grid exit by observed order, instruction
identity, CPU, all registers, per-site hit numbers and shared reads.
It checks both cuts at each QMP pause. At each loop the previous
publication, coefficient, table pointer and selector, dimensions,
floor, cursor, every BL input, final return and both eight-lane
prefixes must agree. Each program point still has an absolute object
check for its RAM operands. A callback can migrate to another CPU.

| Run | Build | Closed intervals / adjacent pairs | Loops including tail | BLs | Mode clears | 48 × 26 frame | First later 4,4,4 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| G1 | Newer | 745 / 744 | 113 | 149,088 | 513 | 515 | 516 |
| G2 | Older | 720 / 719 | 41 | 54,120 | — | — | — |
| G3 | Newer | 726 / 725 | 106 | 139,848 | 510 | 511 | 512 |
| G4 | Newer | 668 / 667 | 103 | 135,888 | 439 | 441 | 442 |

G4 used a reader built and set aside before acquisition. It reproduced
the predicted one 48 × 26 loop with multiplier 117 and late handle 4.
Across all four runs the observers joined 6,452 common events. Of
478,944 calls, 3,744 used 234. All other calls used 226. G1 includes
a complete grid in its last open interval. The EC totals exclude that
interval. The 2,855 adjacent pairs include 47 changes. On the common
2,851 triples the six-word lag comparison gave 47, 0 and 43
mismatches at offsets 0, 1 and 2. At four of 28 cuts the most recent
coefficient writer belongs to the previous frame. The sampled byte
and its mirror still agree there.

In G3 the unusual grid occurs one frame after the mode clears.
The selected triple goes directly from 2,2,2 to 4,4,4. In G1 and G4
the grid occurs two frames after the clear, on a single 2,2,4 frame.
In those two runs the **current** job publishes 113 after using
117. In R16 the tag-time mode word first returned to zero at 514, the
unusual grid ran at 515 and 4,4,4 appeared at 516. In R18 these
frames were 491, 493 (2,2,4) and 494. The delay and the intermediate
triple vary.
The G controls place the exceptional loop between the second post-Movie
sample and the first late sample. This does not establish a universal
two-frame latency.

### Independent original-code checks

With Capstone 5.0.7 and Unicorn 2.1.4, Cortex-A9 Thumb, load a private
copy of the checked 24 MiB preview sample at `0x635c6000`, its 4 KiB
statistics sample at `0x7679a000` and a private stack page. Restore
r0–r14 and CPSR from each entry event and overlay its observed RAM
arguments. Start at the translated site with bit zero set. Stop before
the right endpoint, with a one-second bound per slice. No callee
returns were supplied.

- G1 `[0x63bae632,0x63bae752)` for the first occurrence of every
  distinct (word, selector, old coefficient) triple gave eight matching
  RAM results. The only changes allowed in the 24 MiB range were the
  byte and its score mirror. With word 0 and selector 10, varying
  B + `0x156` over 0, 1, 117, 127 and 255 yielded 113, 1, 117, 127
  and 255. These are fixture controls.
- G1 `[0x63babe00,0x63babe3c)` at frames 88 and 515 reproduced all
  1,320 and 1,248 lane pairs with a staged zero plane. Check the two
  arrays, the remaining header copy at output +`0x1696..0x169b`,
  the return registers and unchanged surrounding bytes. With r10 = 1,
  cross both selectors, all 256 multipliers and raw halfwords
  0, 4, 5, 6, 7 and 65,535. All 3,072 results agree with the integer
  formula using the selected image table. For raw zero the only
  (selector, multiplier) pairs yielding 2,001 and 2,014 were (0,113)
  and (0,117). The nonzero-selector table starts at `0x63f7aa5e`.
- W2 `[0x63b92da0,0x63b92dc2)`, `[0x63ba830a,0x63ba83ea)` and
  `[0x63dbbb16,0x63dbbb1c)` matched the 687 mode, row/lane and
  copied-byte observations each. Stage the respective `modeSource`,
  `stage`, `marker` and `row` reads. Preserve the copied byte between
  successive trials. The 539 row-zero lane-zero, 103 row-zero lane-one
  and 45 row-five lane-zero cases exhaust this run.
- Early checks miscounted a stack spill at `0x63bae74e` and the
  remaining header bytes at the chosen loop start. A write-hook run
  also hit an unmapped read at `0x63b46872` on the 0/10 path. The
  reported results use continuous execution without memory hooks
  and compare the resulting RAM. The hook failure remains separate.

## Why the QEMU build matters

The same EC acquisition sees the preview resource `0x37`, handle 2,
drive `0x1e` and then resource `0x39`, handle 3, drive `0x17`.
At the last two pauses the older build retains the latter. The newer
build has reacquired `0x37` with handle **4**. R10, R13 and R17
show the same separation without instruction observers. The controls
weigh against a plugin-only explanation.

The [earlier ILCE-7RM4A diagnosis](0825-ilce-7rm4a-movie-live-view-and-thumbnail-fill.md)
suggested checking the DGI fill. The ILCE-6400 has its own instruction
addresses and timing. In F3 and F4 the first request already occurs
**before recA**, hence before the second Movie input.

| ILCE-6400 observation | F3, older | F4, newer |
| --- | --- | --- |
| First fill / recA / recB frame | 397 / 411 / 433 | 394 / 423 / 446 |
| First callback at `0x639fc81c` | None observed | Frame 394 |
| Wait return at `0x639f87d4` | `0xffffffce` (−50) in 688 | 0 in 394 |
| Fill wait result at `0x639fca02` | `0x24` | 0 |
| Counts at after / settled / extra late pause | 2,2,2 in 560 / 767 / 994 | 4,4,4 in 543 / 770 / 1021 |

The original color store at `0x639f4370` takes bytes `10 10 80 80`
from `0x6403f03c` and writes `0x10801080` to descriptor +`0x68`.
The two reads at `0x639fc9e8` cover 384 bytes at VA `0x75ef8180`,
SHA-256 `e23d0ffd12a36befd1ec3956245e47159752a009604e2527890475a6ea9c5530`
in both runs. The 24-byte submission at `0x639fc9f6` names callback
`0x639fc81d`, operation byte `0x13` and PA `0x15ef8180`.
Width, height, pitch, destination and report are 1,280, 720, 1,920,
`0x1e800000` and `0x15ef8580`. The single extent has words
`0x003fc001` and `0x1e800000` at +`0x120` and +`0x124`.

The old build's `hw/misc/cxd90014_sa.c` matches the file at
`7a0f3425122fa55881ba1c6af46f7a97190d2432`. The new one matches
`c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`. These are file matches.
In the old `sa_jpeg_fill`, the color alone fails the required equality
to `0x00800080`. On failure `sa_done` omits the completion factor.
Change `f8ab077e9f236b440bc332fc03c32e40db16dbd7` removed the color
restriction. In F3 the firmware takes the −50 branch at `0x639f8820`,
loads `0x24` at `0x639f8828`, reports it at `0x639f884e`, returns
it to `0x63d67918` and selects the SDF timeout string `0x63ec67c4`
at `0x636a2302`. In F4 the callback precedes the successful return.
Two subsequent 160 × 15 fills also get callbacks and return zero.
The display, input and codec models also changed between builds.
The descriptor explains a specific refused operation. Isolating the
effect of that one source change on the entire return remains open.

At recA, recB and both later pauses in R9–R19, `0x6403f020` names
`0x15ef8180` and `0x6403f03c` holds the color bytes above.
Only on the newer build did `0x6403ee20` also name `0x15ef8000`,
the second descriptor observed in F4. This is a RAM correlation.
The R traces did not watch the fill or callback sites.

### The cards are an independent observation

After each process exited, I read the private sparse card file without
mounting it. Use the first MBR partition at LBA 8,192, verify both
FAT32 copies, follow the 32 KiB cluster chains from root cluster 2,
and use the live short-name entries and directory lengths. Hash the
file bytes up to each declared length. All 21 cards contain
`PRIVATE/M4ROOT/CLIP/C0001.MP4` and `C0001M01.XML`. The top-level
boxes consume the file exactly, in order `ftyp` 28, `uuid` 148,
`mdat` 4,194,128, `moov` 2,169 and `meta` 1,504 bytes. F1, G4 and
W2 have a 2,033-byte `moov` instead. All ten newer-build cards also
have `PRIVATE/M4ROOT/THMBNL/C0001T01.JPG` (73,628 bytes, JPEG header
1,280 × 720). None of the eleven older-build cards has that entry.

The card hashes were measured separately after shutdown. The EC receipt
pins the initial blank medium through the profile, with no attestation
of later contents. Box boundaries and a JPEG header do not verify
decodability, sample timing, a successful end-to-end recording, live
sensor output or any physical camera behavior.

## Failure controls

An exact private copy of G1 reproduced its report. Eighteen separate
edits to disposable copies failed. I recalculated the affected log
digests except in the deliberate wrong-digest test.

- Alter the tag-time selector, source byte, conditional Z flag or
  conditional readback.
- Alter the first multiplier, cell 777 product, last cursor, entry
  multiplier or table selector.
- Replace both observers' exceptional output and return registers
  with the ordinary result, shift the common input base together with
  its dereference, disagree at a shared register, or change the exit
  in the open tail.
- Move the first cut by a byte, remove the final newline, substitute
  the G2 stream, remove the second plugin identity or spoil the digest.

The reverse profile checks also reject G1 as v4 and R16/R18 as v5.
The strict profile admits the two observed trajectories and excludes
a cut through an unpaired grid or a partially observed writer. Inputs
and failed trials stay intact.

All 28 in-crate tests ran in both debug and release. The focused
Python group ran 48 tests with five optional native checks skipped.
The full offline suite ran 6,928 with 1,123 skips and no failures.
Use `PRISM_DOC_TESTS=1 python -m unittest discover -s tests -q`
with the default project resolver. Keep the in-tree launcher override
local to acquisition. In the first suite attempt it made the resolver
treat the frozen ILCE-6700 sources as a current split checkout. The
status test also caught the prior E6400002 dashboard pin. The updated
card and README passed all seven CI checks.

## Reproducing the auxiliary diagnostics

These runs ask narrower questions than the G verifier. The fill and
control lists use LF endings and the same read-only TCG v7 source. They are
outside the two accepted capture schemas. In the following recipe
set `PROFILE=fill` for F3/F4 or `PROFILE=flow` for W2. Supply
`FW`, `DATA`, `Q` and a fresh `OUT` as environment variables.
The extra F3/F4 pause is 20 wall seconds after settled.

```sh
export ALPHAPRISM_EMULATORS="$PWD"
python - <<'PY'
import json, os, signal, time
from pathlib import Path
from tools.research import qemu_ec_capture as ec

def expired(*_):
    raise TimeoutError("540 s")
signal.signal(signal.SIGALRM, expired)
signal.alarm(540)
fw, data, q, out = (Path(os.environ[k]).resolve() for k in ("FW", "DATA", "Q", "OUT"))
for p in (fw, data, q, out):
    ec.safe_argument(p)
for p in (fw, data, q):
    if out.is_relative_to(p) or p.is_relative_to(out):
        raise ValueError("Overlapping output")
kind = os.environ["PROFILE"]
schema = {"fill": "ECFILL02", "flow": "ECFLOW02"}[kind]
spec = Path("docs/evidence/manifests") / f"6400003-{kind}.tsv"
out.mkdir(mode=0o700, parents=True, exist_ok=False)
receipt = ec.ensure_ready(fw, q, data, out, True)
plugin = ec.qemu_tcg_trace.build_plugin(out / "grid.so", q)
probes, refs = [], []
for row in spec.read_text("ascii").splitlines()[1:]:
    key, pc, *reads = row.split("\t")
    probes.append(f"{key}:{pc}")
    refs.extend(f"{key}:{x}" for x in reads)
args = ec.qemu_tcg_trace.format_plugin_arg(
    plugin, out_jsonl=out/"grid.jsonl", probes=probes, derefs=refs,
    ring=0, max_events=ec.MAX_EVENTS)

class Diagnostic(ec.Session):
    traced = True
    def launch_environment(self):
        env = super().launch_environment()
        env["QEMU_EXTRA"] += " -plugin " + args
        return env

sd = out / "sd.img"
ec.flow.create_sdhc_fat32_image(sd, size_gib=4)
ec.verify(sd, ec.PINS["card"])
s = Diagnostic(out, sd, ec.PINS["card"], out/"ulogio.bin", data_dir=data,
               idt_cam=data/"idt_cam.bin", extra_env={"A6400_QEMU_DIR": str(q)})
original = (data/"av-cam.bin").read_bytes()
with s:
    s.grid = True  # collect both cuts after launching the diagnostic observer
    receipt.update(ec.observe(s, original))
    if kind == "fill":
        time.sleep(20)
        receipt["samples"].append(ec.sample(s, "late", original))
if s.proc.returncode:
    raise RuntimeError(s.proc.returncode)
ec.boot_inputs(data)
ec.verify(out/"qemu-run/av-cam.bin", ec.PINS["boot"]["av-cam.bin"])
receipt.update(schema=schema, probes=ec.digest(spec), grid_plugin=ec.digest(plugin),
               grid_trace=ec.digest(out/"grid.jsonl"), trace=ec.digest(out/"tcg.jsonl"))
with (out/"diagnostic.json").open("x") as f:
    json.dump(receipt, f, indent=2)
PY
```

[Fill sites](manifests/6400003-fill.tsv) and [control sites](manifests/6400003-flow.tsv)
use the translated `va`. Compare each stream's site, sequential hit
number and dereference address/width, then join the common instructions
by CPU, all registers and overlapping RAM samples. F3, F4 and W2
respectively matched 2,992, 3,342 and 1,582 common events. The two
initial fill-only trials F1/F2 used just the fill list as the first
stream. They took the low-display repair path at poll 27 (16,427 and
14,567 nonblack pixels) and fail the bright-display prerequisite.
Their first descriptors and wait outcomes agreed with F3/F4. They
are retained separately.

W1 uses the [E8149 observer build](8149-dfeout-stock-mode-trace-recipe.md)
as the second plugin with the [fixed read-only watch](manifests/6400003-fields.txt)
and `log=$OUT/grid.jsonl` (text in this diagnostic). Its source SHA-256
is `30db512444512a7865237cbb1fe41bfea8dffe8da0c1d00daf9566f0e7157dd2`.
The seven watches have `set=0 nops=0`. The store filter covers
`[0x643f1ac4,0x643f1ad8)` for PCs in `[0x635c6000,0x63dd0000)`.
No guest memory or registers were changed by any observer.
