# E2000005 — ILCE-6400 EC gamma in saved preview and recording state

2026-12-26. Verified offline on the ILCE-6400 2.00 updater (8.2.5.7)
and the three archived [E8146](8146-dfeout-resource-mask-lifetime.md)
QEMU observations. Follow-up to [E2000003](2000003-ilce6400-ec-gamma-routing.md)
for [#1186](https://github.com/AlphaPrism-dev/prism-research/issues/1186).

**Preview held row 0 and both recording samples held row 10, all in
column 1.** The original EC producer reconstructed the entire 420-byte
packet at both bank addresses and in the CamE buffer in each observation.
Between the two REC samples the 96 codes stayed fixed while 46 of the 56
middle-curve halfwords changed. In a search from 1 to 138 updates,
**69 was the only count** that reproduced the second sample's filter
state. A retained gate rules out one of three tested orders.

## Saved state and row selection

E8146 captured 24 MiB from PA `0x035c6000` with QMP during preview at the
60p setting and twice after the REC button. The replay indexes those bytes
at ORIL VA `0x635c6000`. Each row below combines measured fields with the
original-code reconstruction checked against them.

| Capture | Context | Both bank markers | CamE descriptor bank | EC job counter | Tag | Row | Inverse query → result | Tone input → result |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `preview60` | `0x302` | 0 | 0 | 283 | 209 | 0 | 616 → 122 | 1024 → 1015 |
| `rec60a` | `0x308` | 1 | 1 | 717 | 87 | 10 | 592 → 120 | 1024 → 1019 |
| `rec60b` | `0x308` | 1 | 0 | 855 | 156 | 10 | 592 → 120 | 1024 → 1019 |

The saved settings and both snapshots agree on scene zero, no alternate
and a zero PP gamma byte. `stl_mov_select` changes from 0 to 1. Under these
contexts the normalization at `0x63b92d88` keeps the selection and the
writer at `0x63ba1fe2` stores it at bank +0x726. For the two initial
reconstructions the harness uses that writer to establish a stable starting
marker, then alternates the original producer and index writer twice.
This is a chosen order. The three observations do not cover the transition
itself.

The numeric source is the **updater** directory at `0x64564ec8`. The
producer reads slot 1 (`0x63e4020c`) or 21 (`0x63e3ebe8`) with the
optional resampler inactive. The replay checks the original reads, writes
and inverse report against the [integer reference](../../tools/research/_avcam_gamma_oracle.py).
The rows differ at 86 codes, 62 positions and four metadata words.
The work area at `0x643e910c` and its capture copy at `0x643e5b34`
each match all 1,776 bytes, including unchanged zero storage. The
1,492 distinct EC producer destinations include two cumulative counters.
Their starting values are supplied only in the interval experiment.

**Packet identity distinguishes the source slot but leaves the lookup
path ambiguous.** A separate 540-call control ran the original builder
on all 36 populated slots, each with a direct copy and 14 distinct
lookup addresses. Only slot 1 reproduced preview and only slot 21
reproduced REC. For each, the direct copy and the tables at
`0x63e79db8` and `0x63e78db4` gave identical values even before
quantization. Neither built-in replacement matched. The evidence for
the direct path in the reconstruction comes from the producer's reads
and zero entries to `0x63dbbb88`. The dumps contain no instruction trace
of that choice.

The tone input 1024 exceeds the last code in both rows. The original
search reports slots 96 and 95 before the position cap. Both positions
become 8191, so evaluating at the last code gives the same first-stage
result. Only the reference uses that reduction. Unicorn receives 1024.
The first value clips to 4095 and the log result 12288 clips to 12287.
The two 28-point axes agree within each observation. The exponent lookup
gives 4093 in all three cases. The final inverse interpolation uses the
current 96-point schedules. This extends the admitted input boundary of
[E2317](2317-avcam-three-stage-ec-tone-curve-calculation.md) for these cases.

## Which bank reaches CamE

The index byte `0x6449d480` is **1 in all three captures**. The second
descriptor and producer object both point to bank 0. The CamE descriptor
at `0x6434ca54` points to bank 0, 1, 0 in capture order. Its +0x38 and
+0x80 fields agree with each other. In particular, re-reading the index
would misidentify the saved descriptor in two observations.

The original window `0x63b9f80e..0x63b9f864` loads the +0x80 pointee and
copies from its +0x278 (`0x643e7c98` or `0x643e8818`) to `0x6440af64`.
Both banks hold the same packet within each observation. Their bytes
alone cannot tell which copy ran last. A control changed just the initial
current marker. The first job then read that marker while writing the
new one to the opposite bank. After two jobs, publishing before descriptor
refresh still gave the other row despite the index flip. Refresh at
`0x63921b90` switched all 86 differing codes to the observed result.
This verifies the distinction under controlled ordering.

## Reconstructing the second REC observation

The first REC state supplies the numeric inputs and prior filter words.
The second contributes only two interval fields to the prediction, the
job count and the tag. The remaining comparisons happen after generation.
This is a retrospective test. During discovery, the hypothesis of one
update per EC job failed. Searching the retained values found the 69-step
match before the separate tag writer and its consumer were identified.

1. The original selector call at `0x63b8cf0a` depends on its existing
   object. From the updater default `0x64565150`, REC context `0x308`
   alone leaves selector 0 and dispatches to `0x63dbdcec`, which returns
   immediately. Applying the observed preview context `0x302` first
   selects `0x64565138`. Its +0x14 method at `0x63dbdc3c` keeps selector
   3 for `0x308`. The warm sequence matches the saved object and selector
   pair. The call at `0x63b8cf78` reaches callback `0x63bb3b80` through
   the updater's own directory. No saved callback pointer is installed.
2. The job counter at `0x6443e48a` increments at `0x63b8c6aa`. The
   16-bit difference is 138. The first-stage and log clipping counters at
   `0x64170406` and `0x6417040c` both move from 154 to 36 modulo 256.
   The 8-bit tag at `0x6449df12` moves from 87 to 156. With control
   +0xbcb clear, `0x63b8be0c` reads this tag from `0x6449d481` +0xa91
   and compares it with `0x643f1730` (control `0x643f0f38` +0x7f8). With the
   captured gates, a change stores the new tag and sets control +0x0b
   (`0x643f0f43`) to one. An equal tag writes zero there. At `0x63bb3e08`
   only a byte equal to one continues towards the tone child. A single jump from 87 to
   156 followed by a hold produced just **one** filter update.
3. On a change, the harness runs `0x63bb3e48..0x63bc3eae` with the
   callback's saved arguments and then `0x63bc3eae..0x63bc4010` with
   its live registers and a fresh stack. The latter window checks for
   unexpected reads from the old caller frame. The first transfers the
   prior row and column from `0x643f1ad4` into tone record `0x643f1ef0`
   at +0x515. Here the ordinary active branch runs. E2000003's default
   expansion and its special prior-row cases describe different inputs.
   The callback supplies the numeric source at `0x643f0c6c`. The first
   window copies 40 words from its +0xa4 to tone +0x2b4. The second
   window selects parameters at `0x63bc2060`, constructs the
   two sets of targets and invokes `0x63bc2164`. The intervals cover
   1,379 distinct byte destinations together. All match the second REC
   observation after the reconstructed updates.
4. The retained words start at tone +0x480. Each axis has two fixed
   endpoints and eight filtered interiors. For the measured shifts of
   five, let `s` be the previous word and `x` the original halfword
   target before filtering. The observed worker `0x63dbeeac` uses
   `b = 16` if `s > 32*x + 16`, otherwise `b = -16`. It writes
   `s' = s + x - floor((s + b) / 32)` and returns `s' >> 5`. The replay
   checks all 16 updates and the endpoint stores in order. The original
   `0x63dbf090` expands the two ten-point arrays at +0x3be and +0x3d2
   to 28 points each at +0x40e and +0x446. The carrier at `0x63ba376c`
   and EC preparation at `0x63dba69e` copy these into the bank and work
   record.

| Filter updates with REC inputs held fixed | Unequal words of 20 | Unequal anchors of 20 | Unequal expanded halfwords of 56 |
| ---: | ---: | ---: | ---: |
| 1 | 14 | 14 | 46 |
| 68 | 14 | 8 | 24 |
| 69 | 0 | 0 | 0 |
| 70 | 14 | 6 | 20 |
| 138 | 14 | 14 | 46 |

## What the retained gate rules out

The two axes contain equal values, so the counts above include repetitions.
The sampled settings, gates and filter inputs agree between the REC
endpoints apart from the two sets of eight retained interior words. The
intervening inputs are unknown. All three of the following orders match
the packets, filter and clip counts under that constant-input assumption.
A separate history byte distinguishes them.

The other job counter at `0x6443e48e` advances from 717 to 854. We
modeled a retention after each of the first 137 EC jobs and none after
the 138th. The harness executes the counter increment at `0x63b8c6f8`
and the copy window `0x63b8d106..0x63b96ef8` separately. The reload at
`0x63b8ce7a..0x63b91506` carries the history at `0x643ed99c` into the
next control record.
The two +0xfb4 bytes advance from 204 (control) and 205 (history) to
86 in both. The second sample has the **current gate clear** but the
**retained gate set** at `0x643ed9a7`.

| Order in the controlled interval | Final current gate | Final retained gate | Matches both saved gates |
| --- | ---: | ---: | --- |
| 69 change/hold pairs | 0 | 1 | Yes |
| 68 changes, 68 holds, one change, one hold | 0 | 1 | Yes |
| 69 changes, then 69 holds | 0 | 0 | No |

The third order first appeared to match when only the filter and packet
were checked. It fails the retained byte under the proposed copy timing.
This distinguishes a late change in that model. It does not establish a
fixed frame cadence, exclude tag skips or wraps, or locate an actual
display frame.

**The same model fails across the mode change.** A separate control starts
with the preview tag, retained words and ten-point pairs, then holds the
first REC inputs fixed. The tag distance from 209 to 87 is 134 modulo
256. None of the counts 1–134 matched. Ranked by unequal words, anchors
and expanded halfwords, the closest result at 49 still differed by 2, 2
and 10 respectively. At 134 the differences were 14, 14 and 46.
The tag distance bounds this experiment only. We cannot recover the
sequence of changing inputs between preview and the first REC sample.

## PQD and hypothetical capture

The sampled logging bit is set. The callback prefix reaches the
`EC::PQD_CamE` diagnostic at `0x639219d0`. A separate window from
`0x639219d4` to `0x639219fa` excludes the logger and executes the original
PQD wrapper `0x63bea3f4` and both setters. The saved slot base is
`0xf3000000`. Only a **private RAM** base is used for execution.

- `0x63cc543a` writes four control words at relative offsets +0x15480,
  +0x15484, +0x15488 and +0x154b8, then sets object byte +8 to one.
- `0x63cc5478` copies the 96 words at +0x15300 and the nine metadata
  words at +0x15494, then sets +8 to one again. All 111 non-stack stores
  match in order. A null destination bypasses PQD.
- The saved +8 byte is **zero** in all three observations. No callback
  execution time, hardware latch, display or recorded image is established.
  See [E0565](0565-qemu-superslow-field-and-pqd-came-dispatch.md) for the
  submission versus execution boundary.

The develop and DualRec work areas are zero in all three captures. In a
separate test of the **generated** shadow, E2000003's private capture
frame and quiet reporter allow the pre-review and develop windows to
run. The saved reporter setting instead reached an unmodeled formatting
call at `0x63ab9ecc`. Both callers selected row 0 for preview at CapMode
0 and 17 (query 616, result 122). With the first REC inputs, mode 0
selected row 10 (592 → 120) and mode 17 selected row 0 (592 → 113).
Only develop wrote the side packet. Neither changed the CamE buffer.
These are conditional CPU results. There is no still capture in this run.

## Inputs and setup

Use Python 3.15.2, Unicorn 2.1.4 and the two independent extractions
described in [E2000003](2000003-ilce6400-ec-gamma-routing.md). The
16,674,456-byte updater `av-cam.bin` has SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
Set `IMAGE_A` and `IMAGE_B` to those files. Set `RUN60` to the original
archived E8146 directory containing `preview60.bin`, `rec60a.bin` and
`rec60b.bin`. A new QEMU session cannot recreate those exact identities.

```sh
set -eu
receipts=$(mktemp -d)
python -m tools.research.avcam_gamma_history "$IMAGE_A" "$RUN60" > "$receipts/a.json"
python -m tools.research.avcam_gamma_history "$IMAGE_B" "$RUN60" > "$receipts/b.json"
cmp "$receipts/a.json" "$receipts/b.json"
python - "$receipts/a.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
expected = "8fdf51d0f71666756e0213383b12047f11925d73d26c122b3e1706d146bf41c5"
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != expected:
    raise SystemExit("Unexpected EC gamma receipt")
PY
python -m unittest -q tests.test_avcam_gamma_replay tests.test_avcam_gamma_history
```

Both [history replays](../../tools/research/avcam_gamma_history.py) produced
identical JSON, SHA-256
`8fdf51d0f71666756e0213383b12047f11925d73d26c122b3e1706d146bf41c5`.
The original updater-only reports still match E2000003 byte for byte,
`783f28ba60838d1fdea8c0ae263e44e63e639146bc1fe931f91b0ad4e15f484e`.

| Checked result | SHA-256 |
| --- | --- |
| Preview packet | `2c25bdb37c71a4029cc91b2d698f3f9fb7fb84fee6657adda6a09464de4901e0` |
| Both REC packets | `cf048996193e47682e9e6921eb658681fe3df87298eee493aa139df9d6ecd01a` |
| Second REC retained words | `73ea3c4816689044ce92c07559bf80f0f3b071446d5f7ef6e54d5700773fecb0` |
| Second REC middle arrays | `061a30484ef04b32e5380f4ba339466ec707f2281913c45a9613ea252fae0c01` |
| Builder candidates, slot, lookup address and packet digest | `75b2de0164795d1636157e6b9a5156f79b0ef88f412f2cd8937039698f16b5ab` |
| Alternating job trace | `8b368b38b781bbdf6bc28bb1caf312bd30a892bcefbbd74d1a1c8f7fca1b6290` |
| Late change trace | `971ed4c7f545f3c8b6ee9116e0403672d7d338d7a2732e1e5c572af405e2fcdf` |
| All changes first, negative control | `e0c80201f03d8babc39f382ea528b3647058006107b3e582a7f3f12c63fa2ef6` |

The [input adapter](../../tools/research/_avcam_gamma_qemu.py) pins each
dump to its E8146 role and verifies the original instruction ranges and
numeric table identities. It supplies numeric fields only. Initial
preview and first REC runs use the ten-point pairs as inputs. Neither
28-point outputs nor 96-point packets are loaded. The earlier discovery
pass used the upstream 28-point arrays to predict the EC packet before
comparing the saved buffers. The final experiment also regenerates those
arrays. Numeric packet and array hashes use little-endian bytes. The three
trace hashes cover canonical JSON job tuples in execution order.

The 58,144-function updater index was used read-only for navigation.
The replay uses no index, device access or emulated service returns.
Each window has a 40,000-instruction cap, an exact exit and restricted
destinations. A fresh pass without block or memory observers must give
the same results. The harness selects the order, preserves the callback
arguments across excluded jobs and stops before the event call or the
unmeasured continuations. The observation does not promote a function
grade, a hardware contract or a delivery verdict.
