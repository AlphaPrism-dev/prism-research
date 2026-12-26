# E2000008 — ILCE-6400 packed grids in full-system QEMU

2026-12-26. Verified offline on ILCE-6400 2.00, build 8.2.5.7.

**All 1,620 bytes of bank 0 match the [E2000004 predictions](2000004-ilce6400-qemu-color-selection.md)
in each of 20 new samples.** Two samples in preview and two after the
Movie button came from each of five fresh boots. The three other banks
were zero. Both producer slots and the shared stage agree with the
corresponding [E8146 state](8146-dfeout-resource-mask-lifetime.md#stock-preview-and-recording-on-the-full-system-emulator).
The older captures end before the bank. They remain the only calibration
input to the [updater replay](../../tools/research/avcam_cc_replay.py).

| State | Chroma and matrix row | Reference | Bank 0 SHA-256 |
| --- | ---: | ---: | --- |
| Preview | 0 | 2 | `d0b9b04b4d7250ca5890b78d6ce38bc7d687b31c15f02d369a05f8f061560ec8` |
| REC | 4 | 0 | `ef1578b1b2932e6fe2d4cb068a18c9a701b114e15cb0bbb898bd6eb8318481b2` |

The VPH screendumps immediately after each resume corroborate the two
acquisition states. The ten REC screens show the red REC indicator,
XAVC S HD 60p and PP Off over a green field. The indicator rectangle
(x=70, y=349, 51×32 RGB pixels) agrees across all ten. A separate sample
after the second Movie press kept the same RAM bytes in every run while
the screen was solid green. It is excluded from the 20 comparisons.
The acquired resource and color state alone cannot establish recording.

## What changed in the grid

**Only Y changes in the 276 differing words.** The raw Y, Cb and Cr
planes differ at 296, 102 and 95 bytes. Of these, 20, 102 and 95 pairs
respectively differ only in bit 7. The level-8 path with ConvSD clear
keeps the low seven bits. The two packed chroma fields therefore agree at
every node, even though all eight separate chroma terms change.

There is a compact description of these two tables. Undo the
[405-word permutation](2000002-ilce6400-grid-conversion-and-submission.md#numerical-oracle)
and read bits 22–16 as a signed seven-bit residual. The lowest Y layer
agrees. At the second layer, subtract preview from REC at each of the 81
Cb/Cr positions. The difference `d` is positive at 69 positions and zero
elsewhere, with a maximum of 54. On **each of the remaining three layers**,
`preview = max(-64, REC - d)` at the same position. Omitting the floor
misses eight nodes. This relation was found after comparison. It describes
these grids only and does not establish how the calibration was made.

## CPU path

The [D2B map](../idtdmm-map/shards/D2B_dmm_opengate_budgets.json) places
DMM unit `0x39d` at PA `0x16c8ab20` with size `0x1950`, exactly four
`0x654` banks. At `0x63ad082c` the guest passes this unit to the
[allocation wrapper](0871-dmm-avcam-allocnew-wrapper-census-and-d1a-d1b-idt-decode.md).
The call at `0x63ad0862` receives the PA. The store at `0x63ad0866`
puts VA `0x76c8ab20` in `0x643b5320`. The memory trace independently
records both addresses on the bank accesses.

The callback at `0x63ace524` arrives from BLX `0x63cd60be`.
The indirect call at `0x63acfae8` uses the table at `0x64560a88`.
In both traces watching that call, the initial build uses index 2
(`0x63d8f5a2`, BL `0x63d8f5e4`) during frame code `0x0480`. The REC build
uses index 5 (`0x63d8f4e6`, BL `0x63d8f534`) while the code is still
`0x0405`. Index 4 shares the latter function. Both reach `0x63d8fec6`,
then `0x63d8fee4` calls `0x63ad0fc8` and `0x63ad10aa` calls the builder
`0x63ad0930`. The two builds reuse the same bank even when their output
slots differ.

Across the three traces, all 1,389 dispatches agree with the selector
passed at `0x63ae7748`. At `0x63ad54da` the chroma source in r5 changes
from `0x6442e068` to `0x6442e128`. At `0x63ad55d0` the matrix source
in r9 changes from `0x6442d968` to `0x6442d9b0`. The reference store
at `0x63ad1052` changes from `0x64490cf9` to `0x64490025`.

In the memory trace (`watch1`), three byte stores and 303 word stores
per reference at `0x60258c70/74/7c` and `0x60258e74` populate exactly
the E8146 planes. The three loads at `0x63ad0e66/76/7e` read them in
column order with Y varying fastest. The BL at `0x63ad0e8e` reaches
`0x63ad04dc`. Every node has the expected ordered Cr, Cb+Cr and full
word stores at `0x63ad04fa`, `0x63ad0508` and `0x63ad0516`.

The request passes from output +0x14/+0x18 through compact +0xac/+0xb0
and `0x63d9307c` to stage `0x6440a21c`. The call at `0x63beaeca`
enters `0x63bea654`. Two calls at `0x63bea6bc` reach `0x63cc5cd4`.
Each uses `0x63cc5b84` eight times. The 405 RAM word reads per submission
and all 405 stores to the [eight windows](2000002-ilce6400-grid-conversion-and-submission.md#write-request-tag-comparison-and-transfer)
at base `0xf3000000` agree with the predicted bank. The trace has 84
preview and 173 REC vector issues, including startup and the period after
the second button press. Each writes the eight signed chroma terms and
zero to `0xf3015d40`. The first of each group also brackets the upload
with one and zero. All 3,127 writes in those watched CamPig ranges match.

## When the bank changes

The columns count callback entries seen so far, starting at one. Submission
runs separately. These counts locate events in each trace and do not measure
frame intervals. The last two columns use the old/new comparison at `0x63aea07a`.

| Trace | Preview build / submit | First input with selector 1 | REC build / submit | Clear request / return to phase 0 | 0405 → 0403 | 0403 → 0404 |
| --- | --- | ---: | --- | --- | ---: | ---: |
| PC registers (`pc1`) | 50 / 55 | 333 | 334 / 349 | 350 / 354 | 336 | 359 |
| Memory and PC (`watch1`) | 52 / 57 | 470 | 471 / 471 | 472 / 482 | 473 | 477 |
| Output and stage (`flow1`) | 54 / 57 | 337 | 338 / 339 | 340 / 350 | 340 | 345 |

The first changed callback already selects reference 0 with no request.
The next rebuilds bank 0. The request persists for 16, 1 and 2 callbacks
respectively, with **one** REC upload in each trace. The first matching
tag in phase 2 clears the request and sets valid, the next match in phase 3
returns to phase 0. In `flow1` those matches are `0xb1` and `0xbb`.
All three runs reach the frame-change report at `0x63aea094` after the
upload. The constructed E2000004 tag schedule and direct frame change
are unnecessary for this observation.

In `flow1`, all 359 output observations at `0x63ad11dc` match the
selected matrix, chroma and reference before the route store. All 139
stage samples at `0x63bea654` agree at +0 and +0x0e with the store
operands at `0x63cc59a4` and `0x63cc5b2c` for `0xf3015d00` and
`0xf3015d38`. The first upload has enable 0 and route 1. The next
issue has enable 1 with no request. The REC upload has enable 1 and
route 0. The steady stage pointer and request are clear in both modes.
These observations distinguish planning, RAM contents and CPU submission.
There is no readback of an active ISP copy, proof of latching, encoded
pixel comparison or physical camera result.

## Inputs and setup

Use the [E2000004 inputs](2000004-ilce6400-qemu-color-selection.md#inputs-and-setup)
and the private E2000008 archive. The third positional argument only
checks observations after the original replay. It requires the five run
directories and the memory trace below. No new sample replaces a pinned file.

```sh
set -eu
mkdir -p artifacts/analysis
out=$(mktemp -d artifacts/analysis/cc-grid.XXXXXX)
python -m unittest -q tests.test_avcam_cc_replay
python -m tools.research.avcam_cc_replay "$IMAGE_A" "$RUN60" "$GRIDS" > "$out/a.json"
python -m tools.research.avcam_cc_replay "$IMAGE_B" "$RUN60" "$GRIDS" > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
shasum -a 256 "$out/a.json"
```

The 3,238-byte receipt has SHA-256
`1adafd4352e5759101b4e5d8509c91a92fbcbe7f69dfb52df84c17a6c6922acc`.
The two earlier invocation forms retain their original receipt hashes.
After authentication, 17 separate in-memory changes to trace records
failed their target checks. They included substituting index 4 for 5,
deleting a partial store and shifting a fragment destination by one word.

### Acquisition

Use the packaged ILCE-6400 [WBI session](../../tools/research/qemu_wbi_media_flows.py)
on macOS arm64 with a fresh 4 GiB sparse FAT32 card, private eMMC overlay,
virtual color bars, no lens and the session's movie codec model.
Add `-net none -rtc base=utc -global cxd90045-campig.iif1-model=on`.
No GDB, forced probes or guest patches. The input manifest and its eight
outputs were checked before and after each boot. All five guests exited
with status zero. The following SHA-256 values identify the run inputs.

| Input | SHA-256 |
| --- | --- |
| QEMU 11.1.3 | `0d749026d3f13fc131bb69837eb2df2f488a403e19bf13df558bfba02c66d441` |
| Packaged manifest | `bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148` |
| WBI ulogio | `a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44` |
| Initial virtual SD | `8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2` |
| [TCG v7 observer](../TCG_TRACE_WORKFLOW.md) | `e9cddff7f9f5b407a5d4d1b463ff1aea7156681dbc10abe5d822d36132dc4075` |

Wait for live view and sequencer step 42 (32 bytes at PA `0x04330600`).
Insert the card and wait for mount and model repair. After 8 s, take
two preview samples 1.7 s apart. Wait another 1.7 s, press Movie, wait
10 s and take two samples 2.4 s apart. Wait another 2.4 s, press Movie
again and quit after 10 s. In `watch1` multiply these waits by 80/22
to allow for observation overhead. Wall limits were 522 s and 2,100 s
for the memory trace. `control1` and `control2` had no plugin.

For each sample, stop by QMP, confirm paused before and after the six
`pmemsave` calls and resume. Concatenate these (PA, byte count) pairs
in order into a 7,073-byte file.

```text
041e395c 300    043ae980 132    043afb70 132
0440a21c  25    043b5320   4    16c8ab20 6480
```

Require the fixed VA before sampling the last extent. Identify acquisition
by the two E8146 handle, ID and drive triples at offsets 0 and 0x120.
The intervening byte at +0x2c differs from E8146 in seven preview samples
(0 versus 3). It is outside both triples and all color comparisons.
Concatenating the 20 files in `GRID_RUNS` order, each with `preview.bin`,
`previewB.bin`, `recA.bin`, `recB.bin`, gives SHA-256
`3cddf728685f9fb0744266ac17fa9bbd7222fbbb78c620a4da038f6862f9ceed`.

For `watch1/tcg.jsonl`, use `ring=0,max_events=220000`. Add one named
probe per address. The first column below is the high halfword for every
suffix in its row. The caller check takes r6 and r3 at `0x63acfae8`
and LR at `0x63d8fec6`, `0x63ad0fc8` and `0x63ad0930`.
Prefix each address with `0x` in the plugin options. The memory filters
are half-open and log the guest's own accesses without issuing a device read.

```text
63ac  e524 e542 e554 fae8
63ad  007e 04dc 04fa 0508 0516 082c 0830 0862 0866 0930 0a84 0e2c 0e66 0fc8
63ad  1052 107c 10c4 10cc 10e0 10ee 10fe 1120 1128 11dc 3992 39a4 54da 55d0
63ae  7748 9280 a07a a094 a0a2
63af  209c
63bd  ec3e
63be  a654 a692 a6bc a6c0 a6fc
63cc  5b64 5b84 5bee 5cd4 778e
63d8  f4e6 f54e f5a2 fec6
63d9  1ee2 1ef0 307c 3092 3098
mem   16c8ab20:16c8c470 043b5320:043b5324 043b4c8f:043b4c90 043b0c4c:043b0c50
mem   0440a230:0440a235 04407d80:04407d84 04490025:044904e4 04490cf9:044911b8
vmem  f3017000:f3017880 f3015d40:f3015d44 f30156a4:f30156c4
```

The 35,279 records have SHA-256
`8f63c91043680b2a9429e2e531c1a37eab2340911d144d91d3bc160eb9acd1b0`.
Compare each access stream separately because the observer can buffer the
last event per CPU. The supplementary PC and flow traces have SHA-256
`c7fc40970b8a241dbebe96135c8591d0901ac026a37e10e9e127fdc0de0a9bde`
and `d34125f89e22961ba17361790ec9fb5ee08785a63c1036aa4883c86ada17590a`.
Only the latter reads probe arguments, limited to 112 bytes of output
and 25 bytes of stage RAM at the verified sites. All raw data stay private.
