# E1600029 — ILCE-6400 IDT row commands and spatial exposure response

2026-12-27. ILCE-6400 2.00, build 8.2.5.7. Offline only.

**Moving nine high halfwords down one row changed two fields in each
of the two exposure records.** In three startup states, six point
inputs selected the same nine cells of the 44 × 30 sum map. With the
high values inside the selection the fields were `0x14e3`. With all nine
outside they were `0x14dc`. Both rasters had exactly the same histogram.
In settled preview the meter queries changed but the records stayed fixed.

On the producer side the ARM code clears a previously unexplained
byte in both upload banks. In the proposed controller decode it disables
a per-cell upper clamp. The same decode locates a candidate command
using the sum-row pointer among **43 table entries across 17 sections**.
The arithmetic that first fills that row remains unknown.

The ARM results use original instructions in Unicorn. The point records
and nonzero halfwords are constructed inputs. The archived runs supply
real register and RAM observations of emulated cameras with zero planes.
No new QEMU run, camera access, firmware modification, delivery claim
or change to a research grade.

## What happens before the sum row leaves the controller?

[The previous record](1600030-idtdmm-sum-map.md) establishes the
miniRAW banks, the upload at `0xf303108c` and the stationary sum map
at PA `0x1679a390`. The [dispatch checks](../../tests/test_idtdmm_sum_dispatch.py)
use both its linked ARM harness and its saved jobs.

### What the ARM actually writes

At `0x63b33daa` the builder passes staging record +`0x168` to
`0x63db2100`. The store at `0x63db2104` writes one zero byte.
A null argument returns `0x01000000`. Before each active set, the
test marks that byte 1, the next byte `0x5a` and halfword +`0x16a`
`0x8000` or `0x8001`. The store clears only the first byte. The full
copy at `0x63b33f46` preserves the other three bytes at `0x1679dd80`
and `0x1679df00`. Both the validator and builder return zero for both
banks and both geometries. The last four bytes of all 40 original
sampled jobs were zero.

### Conditional dispatch

Controller locations below are file offsets or candidate local addresses
in `idt_cam.bin`. ARM locations are labelled separately.
[The bounded decoder](../../tests/idt_summap_dispatch.py) extends the
[E1600030 slices](../../tests/idt_summap_fragments.py). It tests
`00bR` as a local call with a link, `00df/00cf` as save/restore of
that link, `0003` as return and zero as padding. It treats `33SD` as
a zero test of an AND and `2fSD/30SD` as greater-or-equal only for
operands below bit 31. It rejects ambiguous comparisons, missing
inputs, exits from the segment and steps beyond the 6,144-instruction
budget. It never executes a wait (`0004`) or either opaque operation
(`000a` and `0009`). Subsequent slices are conditional on resumption.

1. Slot 10 enters at `0x9540` and calls local `0x2034`. For all 256
   low-byte values at `0x50080`, low nibble 1 gives 15 at `0x48180`,
   2 gives 2, and the rest give 0. Every path clears `0x50080` and
   writes bit 29 to `0x48208` before the wait at `0x959c`. With the
   E1600030 directory entry at `0x8504`, the post-wait slice describes
   slot 11's header at `0x7a00` and waits with bit 16. **No evidence
   here connects ARM request bit 1 directly to local event bit 29.**
2. Slot 11 enters at `0x9750`, calls `0x2528` and reads `0x5008c`.
   It names local `0x102a0` for the job. At the `0x9cd0` wait the
   harness stops and separately supplies the ARM upload there. The
   call at `0x9cde` reaches the checker at `0x9dd8`. Its result is
   ORed into +`0x164`. Either bit 25 or bit 26 in a control copy
   skips the processing call and sets `0x50088` to 1.
3. On the other path `0x9cf6` calls `0x2878` (file `0x9fc8`).
   The setup clears 3W words at `0xfaa0` and 4W at `0xfce0`. At
   W = 48 these stop exactly at the following regions, `0xfce0`
   and `0xffe0`. They independently constrain the comparison later
   used in the clamp loop. The first call at `0xa7cc` selects
   `0x2034` via `0x24fc`. Later calls enter two bytes later at
   `0x24fe`. At `0x9c60` the wrapper moves r4 to r0 immediately
   before `0009` at `0x9c62`.
4. With the scalar setup values and no supplied vector output, the
   first pair gives `0x212c` and `0x21b4`, both with r5 = `0xe800`
   and line 0. The next **separate** read of `0x50080` matters.
   With zero, all 40 uploads reach the `0x221c` operand at
   `0xaa38`, with `0x40288` and stack +`0x3c` both naming `0xf980`.
   With 1, all reach the wait at `0xa9e4` instead. Resuming at
   `0xa9e8` gives 16 at +`0x164` and `0x50094`, and 1 at `0x50088`.
   The ARM diagnostic window `0x63b3f0b8..0x63b3f122` independently
   takes the low byte of `0xf3031094` into bits 31..24 of r3.
   Inputs 16 and `0xab` give `0x10572468` and `0xab572468` with
   independent sentinels in `0xf3031090` and `0xf3030220`.
   This correspondence does not prove a bus alias.

### A last look-ahead and a disabled clamp

The scalar loop starts k at 0, adds two at `0xac04` and compares it
with the image height at `0xac0c`. The tests join just the loop
control, input address and command-selection slices. For every even
k below 240 or 208, the look-ahead source is
`0x4a040000 + 2 × pitch × (k + 2)`. The last starts **at the end**
of the active image, at `0x4a069400` or `0x4a067000`. Another
1,408 or 1,536 bytes would still fit in the `0x2f000` allocation.
The exit at k = height selects `0x2450`. Whether a device reads
the extra pair or how it drains the pipeline is open.

With the uploaded gate fields, the `0x221c` setup is selected for
120 or 104 line pairs. Setting halfword +`0x13a` to 2 omits only
k = 0. Changing +`0x144` from 65535 to 16 omits k = 14, 30, 46, …
(15 or 13 omissions). Changing **+`0x140`** to 16 omits none. The
original ARM checker `0x63b318a8` also accepts each of these inputs.
A command selection alone predicts no row-ready event.

At `0x9fa2..0x9fb6`, flag values 2 and 255 are cleared with
bit 28 added to +`0x164`. Flags 0 and 1 survive. At
`0x9fe0..0x9ffe` the flag, W and the limit from +`0x16a` go to
stack +`0x30/34/38`. The initial zero at `0x107f0` skips the row.
In a distinct slice after that test, given row number 1 and synthetic
local halfwords, only flag 1 enters `0xab2e..0xab48`. It reads W
unsigned halfwords from the saved sum-row pointer and writes the
limit at `0xab3e` only for larger samples. Both widths and both
limits distinguish equality, the sign boundary and `0xffff`. The
tagged local endpoint and `0x4a004390` still follow the loop.
This is a candidate operation on **already computed** values.

### Checking the command layout across sections

Using [E2759's parser](2759-idtdmm-d1a-idt-cam-segment-tables-and-header-classes.md),
all 17 sections with a kind-2 segment have one matching wrapper.
Starting 52 bytes into the first segment and ending at that wrapper
gives 2,058 words. Splitting after a zero word followed by three
words with key 1 and zero lower 24 bits predicts 43 entry addresses.
Independently, scanning the scalar suffix for PC-relative word
loads into r4 with a literal pointing inside the command range gives
54 hits. Their sets match the predicted entries in all 17 sections.
This is a structural check, with no assertion that every hit executes.

Bits 24..30 cover exactly `0..(kind-2 bytes / 24 − 1)` in 17/17
sections. Using the full upper byte works in four. Taking seven bits
at offsets 0, 8 or 16 works in none. The 1,238 key positions include
repeated programs. There are 13 distinct kind-2 payloads.

For each divisor d of 24, partition a payload of 24N bytes into
24/d consecutive arrays of N entries of d bytes each. Compare the
tuple for key 0 across sections, then for key 1. Only **d = 8**
gives one common tuple for each key. Contiguous 24-byte entries give
six and eleven distinct tuples. At d = 8 key 2 already gives ten.
Under this layout, the sum-pointer word at `0x9b14` selects key
100 at `0xb130`, `0xb530` and `0xb930`. That tuple occurs only
at key 100 in slots 11 and 53. This locates candidate data for
the opaque operation. It supplies no rule for reducing miniRAW.

## How a nonzero plane changes exposure

### Original inputs and point registration

The [meter replay](../../tests/test_idtdmm_sum_meter.py) uses the
[linked seven-binary VM](2774-idtdmm-d1b-idt-register-two-sided-replay.md).
Two original av-cam windows load the packaged calibration. Before
size discovery, `0x638f0ea4..0x638f0ecc` returns 0 and the
coefficient block is empty. `0x638f1422..0x638f1444` returns
`0x23b74`, the sum of 169 lengths. The repeated bulk read now
returns 169. The three arrays at `0x64541df4`, `0x64542360` and
`0x6433c950` supply unit, destination and size. The complete rows
below agree with the BK4 parser and all six replay input pauses.

| Index | Unit | Preset payload offset | Destination | Bytes | Use here |
| ---: | --- | --- | --- | ---: | --- |
| 25 | `0x30064` | `0x46460` | `0x6442fd48` | 360 | mask radius, count weights and filter limits |
| 35 | `0x30079` | `0x47b74` | `0x64425ca8` | 512 | lower bound 5 at +`0x4a` |
| 51 | `0x30145` | `0x55660` | `0x64333ef8` | 1,280 | multiplier 113 at +`0x36` |

The saved point ring at `0x640d2310` has counter zero and eight
unused tags. The experiment supplies a caller object and two metadata
bytes to **`0x63826124`**. The original code registers its own
pointer and qualification byte, then increments the counter. Each
32-byte input at object +`0xa0` carries a status word and a signed
offset at +4. The tag at buffer +`0x57f8` is the frame tag shifted
left eight places. No result, readiness flag or meter output is patched.

The lookup at `0x63b65022` reaches `0x63d0c2a2` and `0x63d0c0fe`.
A duplicate submission leaves one entry. A newer tag one step in
the future leaves two, but the earlier matching record supplies the
points. Of 703 converted records, the group tables in this state
select the first 425. Ordinals 425 and 702 alone select nothing.
The status check at `0x63d01b24` requires a bit in `0x30` and no
bit in `0x90cf`. With a zero-offset reference, both −17 and 17
pass, while −18 and 18 fail the strict window. At `0x63b6526c`
the threshold is `(2355 × 3 × 167) >> 16 = 18`. Here 2355 comes
from `floor(9.2 × 1024) × 256 >> 10`, 3 is the byte at
`0x6442fe48` and 167 is `floor(0xb03 × 256 / 0x10d1)` for the
observed image-size selector 1. Clearing either of
the two caller bytes at +2 and +3 preserves the mask but removes
its weight. The accepted case uses both bytes set to one and zero
at buffer +`0x57f4`. The stock threshold call at `0x638261a0`
runs in that case.

### From coordinates to queries

The call at `0x63b8cf78` reaches `0x63bb2cac`. The latter loads
the selected object from `0x64565134` and calls its +12 method.
Here the object is `0x64565138` and the Thumb method starts at
`0x63bb3b80`. Its call at `0x63bb3c6c` reaches the sum-map reader
via `0x63bc7668` and `0x63babd98`. Its later call at `0x63bb3d4c`
passes the same grid to `0x63b63934`. This owner tests the two
dimensions and calls `0x63b64d08` at `0x63b63b66`. The independent
updater-only replay enters the reader and owner separately.

The [independent predictions](../../tests/idt_summap_meter.py) use
the 25 × 17 lattice at `0x63e64aaa` and the geometry from the
[original builder](2348-avcam-high-resolution-frame-geometry-and-native-status-text.md).
In G3 preview, point (i,j) has x = 44 + 23i and y = 29 + 23j.
The two coordinates at `0x63db5e9a` are the nearest integers to
`43 × 103 × (x − 1) / 65536` and `29 × 153 × y / 65536`.
The original code sets cells at `0x63b65374`, dilates and then
erodes with a 5 × 5 square in rows of stride 58. The resulting
packed mask at `0x6449c6bc` is MSB first, with no row padding.
The tests compare all 180 bytes. All 425 points together give
988 cells. The first six alone give nine, indices 91 through 99.

The CPU reader at `0x63babe12` fills two arrays at `0x643ea174`
and +`0xb40`. It floors each halfword at 5. The second array
uses the [stock logarithm](1893-avcam-capture-logarithm-and-exponent-tables.md)
of `(floored >> 1) × 113`. The separate copy to `0x64446c3c`
contains the first array. The reducer at **`0x63b6550a` reads the
second array**. The two sums divided by their own counts give the
means at M +`0x3c4/3c6`, M = `0x643e89f4`. An empty selection
gives zero for its mean and no call to `0x63b64b4c`.

For n selected cells with qualification enabled, the weight at
M +`0x3d8` follows the first rule through n = 400 and the second
above it. All divisions below are floors of nonnegative magnitudes.

```text
min(256, n × 256 / 33)           where 33 = 1320 / 40
max(0, (500 − n) × 256 / 100)   for 400 < n < 500, then zero
```

Measured weights at n = 32/33/34, 399/400/401 and 499/500/501
are 248/256/256, 256/256/253 and 2/0/0. At n = 499 even a
uniform 65535 gives an adjustment of only −32. At n = 500 it is 0.

On the tested profiles the eight signed adjustment terms summed by
`0x63db8418` are zero. M +`0x132` is M +`0x38` minus `0x800`.
The reference code is `log_code(0x2880) − 0x800 = 1367`.
For a nonempty selection, let m be the selected mean and w the weight.
The reduction below is specific to these initial filter states.
The first value is at M +`0x3d4`. The following three are the
subtrahends at M +`0x3a2/3a4/3a8` after the original filter
`0x63db8556`, mixing at `0x63b64a3c` and the final bound.

```text
adjustment = −floor((m − 1367) × w / 256)
h = floor(abs(adjustment) / 2)
d = max(0, h − 16)
a = −min(128, h)
b = −min(8, floor((d + 32) / 64))
c = −min(72, floor((d + 1) / 2))
```

The stores at `0x63b63b7c` and `0x63b63c2a` produce M +`0x13e`
and +`0x144` as M +`0x134` minus b and M +`0x132` minus c.
M +`0x14a` uses a. The middle query at +`0x142` remains fixed
in each profile. For a single point, uniform 21 and 22 give
adjustments −33 and −34. The third query moves by one.

### Matched histograms and withheld output records

Start with six registered points (indices 0..5). Put nine identical
high samples at columns 3..11 in rows 2 or 3, with all other samples
zero. Move one sample at a time into row 2. Each step preserves
both the histogram and the occupied columns. The stock instructions
consume the same input pointer in each trial.

| Profile and overlap, peak 65535 | Selected / other mean | Adjustment | First / third query | Exposure field |
| --- | --- | ---: | --- | --- |
| Startup, 0 of 9 | 2001 / 2025 | −170 | `3ddc / 376d` | `14dc` |
| Startup, 9 of 9 | 5585 / 2001 | −1136 | `3de3 / 3792` | `14e3` |
| Settled preview, 0 of 9 | 2001 / 2025 | −170 | `3ae9 / 350b` | `13e8` |
| Settled preview, 9 of 9 | 5585 / 2001 | −1136 | `3af0 / 3530` | `13e8` |

The last two columns are hexadecimal. In each startup comparison the
two 32-byte records begin at `0x643f09bc` and `0x643f0a3c`. At
+4 and +28 in **both** records, overlap 0..9 gives the following
low bytes with high byte `0x14`. All remaining bytes must match
the independent unmodified readback.

| High sample | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 65535 | dc | dd | de | df | df | e0 | e1 | e2 | e3 | e3 |
| 16382 | dc | dd | de | de | df | e0 | e0 | e1 | e2 | e3 |

**Order matters.** With one 65535 inside, the mean of the nine
logarithmic values is 2399. Taking the logarithm after averaging the
floor-limited samples gives 4774 and predicts `0x14e2` in place of
`0x14dd`. For each peak, this alternative misses eight of ten means
and seven of ten bounded b terms. The two endpoints alone miss this
distinction.

Without registration or with weight disabled the startup field
remains `0x14db`. On the settled preview path, all eight 32-byte
records from `0x643f095c` match their initial values despite the
changed queries. This experiment ends before release, ADC and
shutter-count conversion. It measures internal decisions, with
no prediction of a physical exposure.

## Inputs and setup

Run from the repository root with [the pinned dependencies](../../requirements.txt)
and assertions enabled. Both extracted ILCE-6400 2.00 updaters
match the [E1600030 manifest](1600030-idtdmm/summap.toml).
`av-cam.bin` is 16,674,456 bytes at ORIL base `0x635c6000`,
SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
`sabin/idt_cam.bin` is 176,528 bytes,
SHA-256 `d21e2c0b6b87f49f70ccf451781093037db8093b5a378587ec0029a16dcaef92`.
The VM checks the kernel, five modules, preset, DMM config and
`kemco.txt` as in E2774. Python 3.15.2, Unicorn 2.1.4 and
pyelftools 0.33 were used. The pinned av-cam SQLite index and
Capstone 5.0.9 were locators.

```sh
export PRISM_SUMMAP_UPDATER=/path/to/firmware.tar_unpacked
python -m unittest -v tests.test_idtdmm_sum_dispatch tests.test_idtdmm_sum_meter
```

**Updater alone.** The original FOPD setup and three set/kick pairs
produce a descriptor for each height (570 and 800). The two
calibration windows above and the selector at
`0x63bae620..0x63bae750` supply the coefficient. The typed
`caller_fields` fixtures supply geometry, mode, a lens selector,
9.2 as the fallback double, reference and prior history fields.
The separate saved-state test checks these inputs at `0x63b63934`
on B1 and G3. A first incomplete attempt without the lens pointer
faulted at `0x638445a6`. The original meter owner now returns at
the harness sentinel in all 40 spatial cases after the caller
slice `0x63bc77da..0x63bc77e8`. This form checks through the
queries and raw copy. It does not construct the final records.

**Private controls.** Use the [G3 acquisition manifest](https://github.com/AlphaPrism-dev/prism-research/blob/63f5cc0c5b8408db418bdb9da94b4b36c4a94f1b/docs/evidence/manifests/6400003-ec-grid-return.csv)
and [B1–B3 startup manifest](https://github.com/AlphaPrism-dev/prism-research/blob/e7f709c9aa6a056d7cd1e052feea39a663cba4dc/docs/evidence/manifests/1300021-ec-startup.csv).
The checks pin each capture, TCG log, 24 MiB ORIL snapshot, its
executable range and the statistics page at PA `0x1679a000`.
The 20 archived E1600030 descriptors match the corresponding
early, preview and recording profiles across all 32 bytes.

```sh
export PRISM_SUMMAP_RUNS=/path/to/directory-containing-s2-m1-f1-c1
export PRISM_SUMMAP_G3=/path/to/g3
export PRISM_SUMMAP_STARTUP=/path/to/directory-containing-boot01-boot02-boot03
python -m unittest -v tests.test_idtdmm_sum_dispatch tests.test_idtdmm_sum_meter \
  tests.test_idtdmm_summap tests.test_idtdmm_summap_traces
```

- **G3.** Start `0x63b8ce5c` with the last work arguments before
  each cut, restoring paused data. Frames 325, 344 and 429 are
  independent restarts. At 344 the preceding job had tags 219/219.
  The restart sees 219/220 and reads a plane. At 429 the mode
  bypasses both grid traversals even with a registered input.
  These starts do not reproduce the scheduler.
- **B1/B2/B3.** Start with the late pause of frame 98, 98 or 94.
  The original calls `0x63be071c`, `0x637b2fb4` and `0x63d3d7be`
  propagate the AF state to the frame copy. The isolated job alone
  left byte +13 of the first record at `0x14` instead of `0x13`.
  Omitting just the middle call repeats that error in all three
  runs. The fuller diagnostic path through `0x637b31ec` encountered
  an unmapped read at `0x00304b48`. The three-call schedule covers
  the flag projection only. At `0x63b8c7e4` the original code
  selects its input slot. Compare with work hits 71, 74 and 70.
  Both unchanged records agree with both endpoint reads and the
  next early pause. Those later bytes are used only for checking.
- **Boundaries.** Registration and the three setup calls are bounded
  at 100,000 instructions each. Each job ends at `0x63b8cf7c`
  within one million instructions. The linked setup inherits E2774's
  memory and lock contracts. A new point registration uses one
  declared zero clock input and one read of the private timer word
  at `0xf3c300e0`. The measured job admits no new imports, unlinked
  services, forced kernel returns or device accesses. A broad write
  observer in an exploratory run changed execution at `0x63b5a844`,
  with a read at `0xffff`. The final comparison uses narrow reads
  and selected instruction sites, then runs the reverse order in
  a fresh VM without these probes and with a different stack fill.
  Input and service guards remain active.
- **Repetition.** Per extraction and observation profile there are
  491 G3 and 72 startup trials. The 425 individual point trials
  cycle through all 65,536 halfword inputs. The instrumented pass
  records 740,520 map reads and 724,680 converted-cell reads.
  The two profiles match the full 5,620,196 bytes from
  `0x64046000` up to `0x645a21e4` by SHA-256 per trial. The tests
  pin the digest of the concatenated digests in case order for
  each group. Combining G3 then B1–B3 gives
  `2f1a25c09dc8bc6862bd60b073f298dc42a57aee628b8d3c8cb127fe4168e253`
  on both extractions. Firmware, RAM and traces stay private.
