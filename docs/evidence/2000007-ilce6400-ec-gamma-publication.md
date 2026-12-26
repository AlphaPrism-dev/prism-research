# E2000007 — ILCE-6400 EC gamma order during the movie transition

2026-12-26. Verified offline with the unmodified ILCE-6400 2.00
`av-cam.bin` (8.2.5.7) in full-system QEMU. This follows
[E2000005](2000005-ilce6400-ec-gamma-history.md) and
[E2000003](2000003-ilce6400-ec-gamma-routing.md).

**The first movie marker still produced the preview packet. The next EC
job published row 10.** CamE consumed that row several publications later.
The tone filter ran once per four jobs in the settled preview windows and
once per two in the settled REC windows. The traces separate two orders
that matched the archived REC endpoints equally well.

## What ran

A and B were independent WBI boots. Before B, the expected bank order,
cadences, two input vectors and setter counts were fixed from earlier
observations. The time axis is the original job count at `0x6443e48a`,
incremented at `0x63b8c6aa`. Publication means a completed 420-byte
copy to `0x6440af64` at `0x63b9f844`. The plugin gives execution order.
It supplies no display timestamps.

| Observation | A | B (held out) |
| --- | ---: | ---: |
| EC jobs / publications, whole boot | 532 / 532 | 577 / 577 |
| First snapshot with `stl_mov_select=1` | 339 | 363 |
| First new marker, context `0x324` | 342 | 365 |
| First row 10 publication, context `0x307` | 343 | 366 |
| Last publication before first row 10 PQD call | 351 | 373 |
| First context `0x308` | 347 | 371 |
| Input tag stores / unequal comparisons | 359 / 143 | 400 / 157 |
| Filter calls / interior word stores | 135 / 2,144 | 151 / 2,400 |
| CamE entries / calls to each setter | 144 / 144 | 159 / 159 |
| PQD word stores / flag-one stores | 15,696 / 288 | 17,331 / 318 |

1. The input word at `0x64354fe4+0x140` was already one during the
   last three (A) or two (B) jobs in context `0x302`. Control
   `0x643f0f38+0x2d8` was still zero at dispatch. In `0x324` the
   writer at `0x63ba1fe6` put one at opposite bank +0x726. The load
   at `0x63ba830a` read zero from the other bank. The next job read one.
   The bank bases are `0x643e72d8` and `0x643e7e58`.
2. The builder selected directory slot 1 then 21, always column 1.
   Every build reached the direct loop exit `0x63ba921c`. None entered
   `0x63dbbb88`. This distinguishes the plain path from the two
   numerically neutral lookups in E2000005. There was also **one initial
   build and buffer fill** before job 1. Every job produced the updater
   decoder's 96 codes, 96 positions and nine metadata words.
3. Each job wrote 105 words to the opposite bank at +0x9c0, flipped
   `0x6449d480` at `0x63b8c814`, then refreshed the CamE descriptor
   `0x6434ca54`. Both +0x38 and +0x80 identified the new bank. The
   retention counter increment at `0x63b8c6f8` and control copy at
   `0x63b96ef0` preceded the CamE copy at `0x63b9f840`. The source
   was the refreshed +0x80 pointee plus 0x278. Both runs alternated
   destinations throughout, starting at bank 1.
4. In B, `0x63922818` passed Thumb pointer `0x639219b5` 159 times.
   There were 159 submission calls at `0x63922822` and 159 entries at
   `0x639219b4`. One callback reached `0x63921a12` before the submitter
   reached `0x63922826`. In 19 (A) and 33 (B) entries the next job
   had already incremented its counter. PQD at `0x63bea3f4` still saw
   the last completed publication. The two banks agreed again by
   the first row 10 callback. A separate register-only pilot had
   252 entries but 251 PQD calls. Its 19th destination test at
   `0x639219e8` saw null. See the [earlier submission boundary](0565-qemu-superslow-field-and-pqd-came-dispatch.md).
5. Each handoff matched E2000005's four control, 96 code and nine
   metadata stores at the modeled CamPig base `0xf3000000`. The shared
   setter at `0x63cc4b18` ran 7,082 times across 13 objects in B. Only
   318 writes of one targeted `0x64352288`. The same byte had one
   initialization to zero and one clear per job at `0x63d23d36`.
   The zero found in an isolated dump cannot exclude an earlier call.

## Tag and filter cadence

The last 48 complete publications before the movie key were jobs 283–330
and 307–354. Each window contained 12 calls at `0x63bc3fe0`, four jobs
apart. In REC, jobs 371–522 and 403–568 contained 76 and 83 calls,
two jobs apart. Both windows began with a hold. Aligning the first
change with the first change in E2000005 gives **372–509 and 404–541**.
In both 138-job windows all 138 relative tags and all 138 update
decisions matched 69 change/hold pairs, including the byte wrap.
The alternative with 68 changes, 68 holds and a final change/hold pair
first differed at the second job. It missed 133 tags and 68 decisions.
The actual order in the old [E8146](8146-dfeout-resource-mask-lifetime.md)
run remains unobserved.

In A and B the first filter call (job 63) expanded without the interior
worker. Job 64 used zero shifts. In the settled windows each update
called `0x63dbeeac` 16 times with shifts five. Taking the initial words
once and applying E2000005's integer recurrence to measured targets
matched all subsequent retained words, including the mode change.
Starting at the 48-job preview windows gave 105 and 115 such updates.
The two target vectors matched those computed from the archived preview
inputs. A separate comparison from each first paused preview regenerated
the 20 words, 20 anchors and 56 expanded halfwords at all three later
preview and REC checkpoints using the updater's expansion routine.

### A change can skip the filter

At A job 354 the compared tag advanced 224 → 228. At B job 376 it
advanced 232 → 236. Both bytes at `0x6449def3` and `0x6449df08` were
one. The comparison stored the new tag. The original window first set
control +0x0b, then cleared it at `0x63b8bf5e` and set +0x239 at
`0x63b8bf62`. The callback took the early exit at `0x63bb3bd0` before
the usual gate read. In a separate Unicorn control, the same jump with
both inputs zero enabled one update. Either high byte suppressed it.

The selector at `0x63b8cf0a` also changes the callback. The sequence
`0x302 → 0x324 → 0x307 → 0x308` produced selectors `3 → 1 → 3 → 3`.
The observed indirect call at `0x63bb2cf6` used `0x63dbd9d9` for 1
and `0x63bb3b81` for 3. The +0x14 method of object `0x64565088` at
`0x63dbd948` returns 3 for `0x307`.

Two independent **plugin-free** controls matched the within-mode
predictions from the earlier words and tag distance (6 and 5 preview
updates, 11 and 12 REC updates). Across modes, fitting the same two
vectors gave 7 + 20 updates for 32 tag units and 8 + 17 for 30.
Both left **five**, contradicting a fixed four-unit adjustment. To test
a possible extra miss, a further PC-only run pressed movie two jobs
after a preview update. At job 367 the tag changed 231 → 232 with
control +0x0b set but selector 1. No filter ran. At job 383 a separate
232 → 236 change took the early exit. This accounts for five in that
trace. It cannot identify either untraced sequence.

## A retrospective fit for E8146

Only `preview60` supplies numeric fields to the
[optional Unicorn replay](../../tools/research/avcam_gamma_history.py).
The update counts were fitted against the saved REC state. The replay
adds 24 configuration bytes read on the preview branch and a bounded
division wrapper at `0x63db832e`.
The original child reads the normalized control byte at `0x63bc383a`
and stores it at tone +0x2a. This selects the parameters at
`0x63bc2060`. The harness changes the mode, selection and tag inputs,
retains the preview numeric fields and reuses the saved tone arguments.
It runs two bank jobs around the change, one inhibited +4 jump and
the active filter windows. Holds and unrelated work are omitted.

Of 94,830 nonnegative pairs `(p,r)` with `p+r <= 434` (the measured
job difference), only **81 preview then 49 movie updates** matched all
16 interior words at `rec60a`. The four-unit gap reconciles their 130
updates with the tag distance of 134. Continuing for 69 movie updates
also matched `rec60b`. Both comparisons include all 232 bytes of words,
anchors and expanded arrays. The fit assumes one switch between two
constant targets and at most one update per job. It recovers neither the
individual hold positions nor a unique physical history.

## Inputs and setup

Set `IMAGE` to the updater ORIL and `RUN60` to the private E8146 directory
from [E2000005](2000005-ilce6400-ec-gamma-history.md). Use Python 3.15.2,
Unicorn 2.1.4 and Capstone 5.0.9. The original
16,674,456-byte ORIL SHA-256 is
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
The replay checks identities, the original instruction windows, permitted
writes and exact exits. A second pass without Unicorn observation hooks
must agree. No code or pointer from a capture is installed.

All ten paused A/B observations matched the updater from `0x635c7000`
through `0x63dd5fff` (8,450,048 bytes, including all gamma probes).
The index's code classification also includes the first ORIL page.
That page differed only at originally zero bytes between offsets
0xd8 and 0x9ad. The entire staged input matched before each boot.

```sh
set -eu
mkdir -p artifacts/analysis
receipts=$(mktemp -d artifacts/analysis/ec-gamma.XXXXXX)
python -m unittest -q tests.test_avcam_gamma_replay tests.test_avcam_gamma_history
check_gamma() {
    file="$receipts/$1.json"
    expected="$2"
    shift 2
    python -m tools.research.avcam_gamma_history "$IMAGE" "$RUN60" --transition "$@" > "$file"
    printf '%s  %s\n' "$expected" "$file" | shasum -a 256 -c -
}
check_gamma transition 811452683d6020e0f851801726e96937897ab48dd791e9751e981b68bf37a558
```

With the two original private v7 logs, continue in the same shell.
The [input adapter](../../tools/research/_avcam_gamma_qemu.py) pins both
complete logs. The verifier uses the probe VA and hit order. It expands
memory repeats and compares values and widths per destination. The plugin
can flush a pending access after another vCPU's events, so the memory
lines alone cannot establish global order.

```sh
check_gamma a 9b56787a80193a80ed6f23e44319feb4c6d17064b3a997dfb0fcc99363978397 --tcg "$LOG_A"
check_gamma b c4661f5b36020aa098a1a49b48150aa8cfc03926641711f6b0b90852a0caa954 --tcg "$LOG_B"
```

| Run | JSONL events | Trace SHA-256 |
| --- | ---: | --- |
| A | 290,061 | `e4cc8cda7427cc1a16e14a58213785898cb18fc2693610a8e68537d21693f3f4` |
| B | 322,462 | `23680681f0b098bbc5dbf56bd1adc70eece540eff7dbec70593f62ddaf027a7b` |

The supplementary logs stay outside the two-run verifier. The pilot
and phase test ended with an additional toggle but no corresponding
publication before QMP quit. The two controls had no TCG plugin or gdb.
Their run logs pin each paused capture by role and SHA-256.

| Private receipt | SHA-256 |
| --- | --- |
| Register-only pilot, 756 publications | `35207f60d2cfbe0fab57eb9ffe68365f1f2a9e7acae0ba35c6df8b11efd8ae71` |
| Preliminary PC and RAM trace, 985 publications, first movie marker 398 and packet 399 | `1495bd533722284e949e0c5e70285674003c1e9057eb78dc0674584a586a8270` |
| PC and RAM phase test, 496 publications | `ae23327350bffebf22808ace43b45dee8d67e32b25d193b978b922bdd4376272` |
| Plugin-free control 1 | `ccc83b63b43de0437fef24c34b5545db2f0ef157191de3ea61c59b720af4d3ef` |
| Plugin-free control 2 | `ae3f91a50b3441d5c6fd84e6ac429354ab66001ba7fa692e6b3fb02ce700db92` |

### Fresh measurement

Use a private directory with the eight outputs of
`python -m tools.research.qemu_packaged_inputs UNPACKED OUTPUT`.
Verify every size and SHA-256 against the prepared manifest before
and after each run. These inputs were pinned as follows.

| Input | SHA-256 |
| --- | --- |
| Packaged manifest | `bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148` |
| QEMU 11.1.3, sony-a6400 | `0d749026d3f13fc131bb69837eb2df2f488a403e19bf13df558bfba02c66d441` |
| WBI launcher | `75bcac5470dc3344acb7b133bb75f3f25e7d74476bb2aea53bb023f0d2fc0446` |
| Ulogio stand-in on the private overlay | `a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44` |
| Parameterized `tcg_trace` v7 plugin | `e9cddff7f9f5b407a5d4d1b463ff1aea7156681dbc10abe5d822d36132dc4075` |
| Fresh sparse 4 GiB FAT32 card | `8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2` |

Use [WbiQemuSession](../../tools/research/qemu_wbi_media_flows.py) with
packaged IDT, powered submicro frames, no lens, generated bars, modeled
movie codec, fresh qcow2, `-icount shift=0,sleep=on -net none -rtc base=utc
-global cxd90045-campig.iif1-model=on`, no gdb or forced probes. Check
the staged ORIL, wait for live view and step 42, insert the virtual card
and wait for mount and model repair. At consecutive dispatches in
`0x302`, take preview samples after 60 then 48 further calls (B, 73
then 57). Press movie with QMP `send-key r`, 180 ms hold. In `0x308`
sample after 24 then 152 further calls (B, 32 then 166). Pause for
each QMP `pmemsave` of 24 MiB at PA `0x035c6000`, check paused
status and the updater ranges, then continue. Press movie again,
wait three seconds, quit through QMP and require exit zero. The wall
bound was 2,400 seconds. No return to still preview is inferred.

Use [v7 probes](../TCG_TRACE_WORKFLOW.md) with `ring=0` and
`max_events=1150000`. Start with registers alone. Verify each RAM
base before adding any dereference. The decisive probes, in addition
to the sites above, are `0x63929600` (r9+2 and +0x13c), `0x63b8be42`
(r2/r3, r4+0xa72 and +0xa87), `0x63b8cf78` (r0+0 and +0x238),
`0x63bc3fe0/3fe4` (r4+0x3be and +0x480), `0x63ba830e` (r3),
`0x63ba8ec2` (r3/r6), `0x63921b94` (r0) and `0x63b9f840` (r0–r2).
Read the packet at r0 in 256 + 164 bytes at publication and PQD
entry. Use passive `vmem` ranges for the two bank markers, both bank
packets, CamE, the counters, index, descriptor fields, gates, retained
words, tag, slot flag and `0xf3015300..0xf301548c`,
`0xf3015494..0xf30154bc` (end exclusive). Never dereference a device.
Fresh boots have different job numbers and hashes. All observations
concern guest code and modeled stores. No physical latch, image
response, recording quality, function grade or delivery verdict follows.
