# E2000004 — ILCE-6400 color selection in QEMU preview and recording

2026-12-26. Verified offline on ILCE-6400 2.00, build 8.2.5.7.
Follow-up to [#1186](https://github.com/AlphaPrism-dev/prism-research/issues/1186).

**Changing `stl_mov_select` alone switches the chroma and matrix rows from
0 to 4 and the grid reference from 2 to 0** in this replay. Changing only
the frame code and its cache leaves both color choices unchanged. The two
routes produce different values in all eight chroma lanes and seven of nine
matrix entries. Both use the same calibration and the same five blend weights.

Starting with empty slots, the original updater code reproduces **829 of
829 selected bytes** in each of the three [E8146 QEMU snapshots](8146-dfeout-resource-mask-lifetime.md#stock-preview-and-recording-on-the-full-system-emulator).
The second REC sample was held out while identifying the inputs and selecting
the comparison ranges on preview and the first REC sample. It has different
descriptor bindings but repeats the first REC sample's selected bytes.
Both recording samples belong to the same run and have the same scene setting.

## What enters the replay

The optional [verifier](../../tools/research/avcam_cc_replay.py) extends
[E2000001](2000001-ilce6400-dynamic-chroma-publication.md) and
[E2000002](2000002-ilce6400-grid-conversion-and-submission.md). It checks
the full size and SHA-256 of each file before reading any fields. The
updater supplies all executable bytes, call targets and constant tables.
After the runs, a host-only comparison found that all 60,682 distinct
instruction bytes observed across the ten trials match the bytes at the
same addresses in every capture. This checks code identity only. The RAM
images do not say which of those instructions QEMU executed.
The verifier extracts 56 fixed calibration spans totaling 5,648 bytes
(`CALIBRATION_FIELDS`). They agree across all three samples. The 30
48-byte rows at `0x6442e068` contain 870 nonzero bytes. The three
1,215-byte references have 507, 520 and 679 nonzero bytes respectively.

The seven ordinary command handlers receive the reconstructed scalar
settings shared by the saved record and both input snapshots. Scene, color
and picture profile are zero. The manual coordinate switch at snapshot
+0x10c is clear. Only `0x401d` request byte +9 changes between the two
command sets. Frame code comes separately from snapshot +6. The callback
objects, descriptor backing, bank allocation, tag sequence and write-only
destinations are fixtures. The 829 target bytes start at zero in the updater.
No slot data, calculated weights, history, stages, bank contents or captured
pointers enter the VM.

As in E2000001, `C` is the compact record at slot +0x234, `H = C+0xc8`,
`O = H+0x14`, and `F` holds the produced input flags. The two slots start
at `0x643ae684` with stride `0x11f0`. The 20 disjoint ranges in
`MEASUREMENTS` cover the following fields.

- In each slot, 132 bytes from `H` include the full 112-byte output at
  `O`. The comparison also covers 12 bytes at `H+0x244`, 68 bytes at
  `H+0x29c`, 84 bytes at `H+0x510+0x23c` and 16, 18 and 5 bytes at
  `C+0x2e`, `C+0x99` and `C+0xac`.
- Shared fields cover 52 bytes at `0x643b4c68`, 64 at `0x643b61f4`,
  four validity bytes at `0x643b0c4c`, 16 chroma bytes at `0x6445189c`
  and the grid stage's 18-byte prefix and five bytes at +0x14 from
  `0x6440a21c`. The count includes zeros and repeated information. Guest
  stores touch 824 of the 829 bytes. State +2 and +3 and three unused
  validity bytes stay zero.

Neither slot is selected for scoring by looking for a match. Both are
checked even when the descriptor pointers disagree. At `0x644997d9`,
the index is 0 in preview and 1 in both REC samples. The +0x98 compact
pointers in the first, second and queued descriptors name slot 0 throughout
preview and the second REC sample. Only the first descriptor names slot 1
in the first REC sample. An index alone cannot date a stage update.

## Selector and numerical checks

[E2046](2046-avcam-photographic-scene-selection-reports.md) identified
`stl_mov_select` at `0x64407d80`. The writer at `0x63bdec3e` stores the
request byte there. The snapshots carry it at +0x140. The load and store
at `0x63ae7744/48` pass it to `F+0x18`. With `F[1] = 0`, the branch at
`0x63acfe46` and store at `0x63ad007e` give `H[3] = 1` for input 0 and
`H[3] = 0` for input 1. The original selector and consumers then give
these two paths.

- Preview reads `T+0x150` at `0x63ad39a4`, where `T = 0x6442d768`.
  The selected chroma and matrix addresses are `T+0x900` and `T+0x200`.
  The stores at `0x63ad509c` and `0x63ad50a2` publish the two zero
  selectors. `O+0x64` points to reference 2.
- REC reads `T+0x158` at `0x63ad3992` with `F[0x16] = 0`.
  The branch at `0x63ad47e2` reaches the pair of fours at
  `0x63ad488e/90`, published at `0x63ad4a90/96`.
  The chroma and matrix sources advance by four rows of 48 and 18 bytes.
  `O+0x64` points to reference 0. The mode here is the one previously
  called SA in [E9287](9287-m3-subgates-lutmode-b8-live-verify.md).
  The run labels describe the QEMU acquisition state. They do not establish
  which consumer produces the encoded picture.

The [integer model](../../tools/research/_avcam_cc_oracle.py) selects
both rows from the command before checking the source registers at
`0x63ad54da` and `0x63ad55d0`. Under the measured weights, each
calculated vector is unique among all 30 candidate rows. Each matrix is
unique among the 15 direct rows. In the four combinations of frame code
and selection, changing just the selector reproduces the REC material
except for four bytes (the current and previous mode in each slot).
Changing the frame code alone leaves 96 differing bytes versus REC.

### Where the coordinates come from

Let `P = 0x643349b8`. The first callback follows table entry 1 to
`0x63d8f5f6`. The initializer at `0x63af2044` reads the pair at `P+0x604`
and writes the retained pair at `H+0x2c4`. It and `0x63af3cb8` populate
two four-entry Q16 histories through `0x63d9074a`. Subsequent callbacks
have twelve zero fresh contributions. The fallback at `0x63af2ab2` reads
the retained pair. Its weight equals the total, `P[0x6a1] << 4`.
The derived pair at `H+0x2b0` enters the calculator through `0x63ad22ea`.

The ordinate is itself the nominal peak at `P+0x606`. On this segment
the regional B weight is `floor(256*(y-fall)/(end-fall))`, with `fall`
and `end` from `P+0x40c` and `P+0x408`. The remaining weight goes to C.
The model computes the horizontal center and dead band independently.
The original point lies inside the dead band, so the final result is
the corrected base plus the first delta. Four signed and four unsigned
adjustment bytes come from `0x6442fb48`. Both the calculated and published
vectors match, including all eight ordered Q16 stores and the signed CPU
stores at the private sink.

Subtracting 1024 from only the initializer's abscissa in the private VM
changes six lanes in each route, with identical grids. The same change
at `P+0x700`, which contains an identical candidate point but has zero
contribution, changes none of the 829 bytes. This distinguishes the two
sources despite their equal values. Clearing only `P+0x0f` bit 5 skips
the second callback's compact copy at `0x63ae9fa4`. The calculator and
Q16 stores already have their new values. The stage catches up on the
third callback and both final comparisons still match.

### Three later flags

The original comparison ends before the three bytes at `H+0x2e0`.
Those adjacent flags still differ on calls 7 and 12. A separate check
extends the paired trial through call 53, with the same settings and tag
as on call 12. It uses the six comparison thresholds at `P+0x740` and
the counter seeds at `P+0x74c`, `P+0x74e` and `P+0x76f`. It never
imports the running counters at `0x643b62da`.

On call 2 the first coordinate pair is initialized but its filtered copy
is still empty at the comparison. The first counter reloads at
`0x63af3518`. The other two start decrementing. On subsequent stable
comparisons each flag becomes one on the call **after** its counter
reaches zero. The three stores at `0x63af351e`, `0x63af35ac` and
`0x63af3612` first set their flags on calls 35, 52 and 14 respectively.
By call 53 both slots have the final flags. These six bytes and the three
counters then match the common state in all three captures. The 829
bytes from call 12 and the packed bank stay unchanged at call 53.
The nine extra bytes were investigated after the held-out comparison.

## Grid and transition limits

The two comparison points follow seven preview callbacks and five more
under the second settings. The constructed input tag starts at 2 and changes to
3, 7 and 8 on calls 6, 10 and 11. The first bank is built on call 3 and
sent again on call 4. Matching the counter enables it on call 5. A second
match takes `0x63ad111a..0x63ad1128` back to phase 0. Holding the tag
at 2 leaves phase 3 and changes just one of the 829 preview bytes.

The first callback with the new selector has the new chroma and reference
but keeps the old packed bank enabled. The next callback builds and sends
the new bank. In the captured 18-byte grid stage prefix, **only +0x0e
changes**. The store at `0x63ad11dc` sets `O+0x0f` to one when
`H[3] = 0` and zero for mode 1. The comparison at `0x63ae9240` inverts
that bit into `C+0xa7`. The stage copy at `0x63d9307c` carries it to
`0x6440a22a`, one in preview and zero in both REC samples. The pointer
and request are clear in all three samples.

Both paths use level 8 with ConvSD clear. The independent
model matches all 405 words per build and all eight transfer fragments.
The two banks differ at 276 nodes. Setting just bit 4 at `T+0x150` changes
400 preview words without changing chroma. The preview bank digest starts
with `d0b9b04b`, matching the published prefix from E9287's separate run.

The captured bank pointer `0x76c8ab20` is outside the 24 MiB range in
every sample. No complete predicted bank occurs elsewhere in those bytes.
The bank comparisons are between the model and the updater in Unicorn.
The QEMU snapshots check the reference, state and staging fields only.

A cold attempt with recording code `0x0404` reached the unbound service
call at `0x635dd4bc`. The steady replay sets only the cached prior frame
code at `0x643b45a0` to its observed counterpart before starting the
second settings. A separate transition control retains the old `0x0405`
and ends at `0x63aea094`, before the report call. The new chroma and
inverted grid bit are already in the compact record, while both stages and
the slot index retain their preview values. No service is supplied or
resumed. The test establishes neither
the actual callback sequence nor a physical color response. A synchronized
capture including the bank allocation would test the remaining prediction.

## Inputs and setup

Use the [E2000001 setup](2000001-ilce6400-dynamic-chroma-publication.md#inputs-and-setup)
with two original updater extractions. Each `av-cam.bin` is 16,674,456 bytes
at `0x635c6000` with SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
The read-only [E2450 index](2450-avcam-makernote-parent-field-windows.md)
matched logical digest `e41c44f2695b38229bee2d5c1c0ccb3c0a0e9636251550bf07e862eb5eeb22b1`.
It is unnecessary for replay. Set `RUN60` to the archived E8146 directory
containing `preview60.bin`, `rec60a.bin` and `rec60b.bin` with the hashes
linked above. A new run cannot replace these files. Omitting the directory
runs the original constructed suite.

```sh
set -eu
mkdir -p artifacts/analysis
out=$(mktemp -d artifacts/analysis/cc-8146.XXXXXX)
python -m unittest -q tests.test_avcam_cc_replay
python -m tools.research.avcam_cc_replay "$IMAGE_A" "$RUN60" > "$out/a.json"
python -m tools.research.avcam_cc_replay "$IMAGE_B" "$RUN60" > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
shasum -a 256 "$out/a.json" "$out/b.json"
```

The two 2,872-byte receipts have SHA-256
`2924d43160b79d657e7dd2d06e92a1fb21e97eb0a94014e9ce944d1c394b3bae`.
Each extraction ran ten trials and 1,233 bounded windows per profile.
The longest observed window used 128,035 instructions under E2000001's
unchanged limits. The profile without instruction or memory observation
hooks matched register and state digests, write-only sink events and
predictions. The default 276,173-byte receipt retains SHA-256
`df01c96dcbf11c468768c8e0b82ae717f97931a9008ae9cf8d249225a2da1214`.
No calibration table, capture or executable is distributed.
