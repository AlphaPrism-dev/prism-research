# E1300016 — Predicting the next ILCE-6400 exposure job from a QEMU pause

2026-12-26. Verified offline on the ILCE-6400 2.00 updater with Unicorn
2.1.4 and two QEMU 11.1.3 builds. All virtual addresses below belong to
that build of the updater.

**The original worker reproduced both 32-byte output records at all 48
pauses.** The replay starts with the data at the pause and the last
observed instruction site. It runs the original frame handler, MAIN
receivers, exposure job, release callback, slot 0 dispatcher and EC
receiver. A separate reader checks the next complete QEMU interval.
The host supplies a schedule and a nominal clock. It never writes the
target records or the expected count fields.

This is a demanding check of delivery and a weak test of variation.
Copying the old shutter counts would have matched 47 of 48 triples.
All six auxiliary outputs were unchanged at all 48 pairs of endpoints.
Four omissions preserved those outputs and the final counts while
giving the wrong slot, tag or exposure table. The distinctions below
matter for any attempt to run successive frames.

## What matched

Each of eight boots contributes six independent pauses. These are
the initial live-view check, two preview pauses, two pauses after the
first Movie press and one after a second press. The seventh sample
authenticates the end of the run and has no required successor.
The [receipt table](manifests/1300016-ec-next-frame.csv) gives input
and output identities, work counts and controls by run.

| Comparison with the first complete interval after the pause | Result |
| --- | ---: |
| Three shutter-count stores and readbacks, gate, phase, countdown | 48 / 48 |
| Six input words before the new job and six outputs after the post | 48 / 48 |
| Both operands of the tag comparison and the new slot | 48 / 48 |
| Two 16-byte prefixes before dispatch and two 32-byte records after it | 48 / 48 |
| Four ordered halfword arguments to the count converter | 192 / 192 |
| Meter query, all 40 bytes beginning at `0x643e8b24` | 19 / 19 |
| Plane and both output grid prefixes, 16 bytes each | 7 / 7 |

R11's first comparison changes 2/2/2 to 4/4/4. R12 and R14 keep
2/2/2 while 16 bytes change across the two records in each trial.
The new tag differs from the tag in paused RAM 19 times. Seven jobs
read the full grid of 1,320 halfwords. The other jobs read none.
Only the prefixes of the grids are available for the QEMU comparison.

With and without extra CPU probes the 48 positive trials each total
648 execution windows and 14,786,363 instructions per profile. Those
figures count calls in the replay ledger, including the three initialization
windows, and exclude kernel setup, the reservation parser and negative
controls. Both profiles agree on the result, the number of instructions
and digests of the entire restored data range and register transactions.
Both use the kernel's execution boundary checks and external memory guards.

## How an interval is reconstructed

1. **At the pause.** The v4 trace byte count was sampled while QEMU
   was stopped. The [reader](../../tools/research/_avcam_ec_witness.py)
   checks the line boundary and keeps the last site. It joins complete
   intervals between two hits of `0x63924a38`. The two frame arguments
   must equal the paused number plus one. The new job may overlap other
   activity. Only the ordered subset needed for this comparison is checked.
2. **Prior work.** For 23 pauses slot 0 already holds `0x639253e1`.
   The replay starts the next frame directly. In the other 25 cases
   slot 0 still holds `0x6392542d`. The prior EC receiver and a separate
   IDT publication run first. In 23 of those 25 the slot 1 count at
   `0x64542a64` is below two. The original slot 1 dispatcher runs to
   count two, and four messages from the original MBF go through
   `0x6394002c`. When the counter is already two this step is omitted.
   The replay cannot recover work already taken by another live CPU.
3. **Interrupted jobs.** Four cuts ended at the worker site
   `0x63b8ce5c` and one at the plane site `0x63babe00`. These restart
   the original worker at `0x63b8c7e4` after verifying the intact completion
   object in RAM. R11 after Movie ended at `0x639293a2`, before submit.
   A separate interval `0x639295b8..0x63929604` builds and sends the
   job, with SP lowered by 0x800 for the local descriptor. The original
   receiver takes it. All six are explicit restarts. Earlier instructions
   may have already run in QEMU. This does not restore an interrupted
   instruction stream or a suspended CPU context.
4. **Next frame.** The [schedule](../../tools/research/_avcam_ec_next_frame.py)
   uses the prior number plus one, its low bit for SYSV and the prior tick
   plus 33,367 modulo 2³². It does not import the next observed stamp.
   The original handler sends the five MAIN callbacks from
   [E1300014](1300014-avcam-ec-timer-and-queues.md). Two receiver windows
   reach the loop edge `0x63940076`. The second now runs through
   `VD_Pre`, including its three shutter stores. Three messages remain
   queued on MAIN. They are outside this schedule.
5. **Job submission.** `0x63929600` passes the stage at `0x6434cc3c`,
   a completion descriptor and argument 4 to `0x63b8c85c`. The guest
   copies the descriptor to `0x643e72c0` and the 0xbc-byte stage to
   `0x643e7204`. Its send at `0x63b8c8b6` targets task `0x4f` at
   `0x643e89d8`, MBF `0x26`. The replay checks the seven-word message,
   both cursors, remaining space, and the callback that has yet to run.
   One message consumes 32 of 124 free bytes, including the link.
6. **Exposure and release.** The receiver invokes `0x63b8c7e4`. It
   uses `0x643e72d8 + 0xb80 × (slot XOR 1)`, where slot is the byte at
   `0x6449d480`. The job reaches both `0x63b5b5da` and `0x63b5922a`.
   The active slot store at `0x63b8c814` precedes the tail call at
   `0x63b8c81a`. The release target `0x63d3cecc` receives 4. The
   queue is empty again. The two 32-byte results begin at `0x643f09bc`
   and `0x643f0a3c`. Both 16-byte store groups use R0 through R3.
   The checker binds the destination registers LR and R7 at the first
   store and after the second to those bases and their +16 positions.
   All eight words of each QEMU readback must agree with the operands
   before the independent replay comparison.
7. **Post.** The guest has armed slot 0 at the new tick plus 12,000.
   The dispatcher runs, rearms it, and posts to MBF `0x44`. That
   receiver executes `0x63921ad4`, including the ADC transaction and
   all four calls to [the converter](1300013-avcam-ec-count-table.md).
   Their order is A+4, B+4, B+12, A+12 within the two new records.
   The new words at `0x64353570` are available to a later selector.
   They did not supply the three counts already stored in step 4.

## Why two earlier operations matter

**IDT publication.** The job at `0x63b2eba4` is a separately scheduled
original routine. It switches the bank at `0x643d006c`. The row index
at `0x643d0070` selects twelve bytes from
`0x643d0074 + 56 × index + 0x28`. The stores at `0x63b2ed74` and
`0x63b2ee16` copy them to bank +`0x84c` and publish the index at
`0x643d0128`. Profile P1 observed 559 such transfers. All twelve
source bytes match the register triple in all 559. The two routes
were `0x643d009c → 0x643f5b50` (279) and
`0x643d00d4 → 0x643f63b4` (280). Two other index publications in P1
are outside this copy count.

On the next job, `0x63b2e1c0` reads byte +`0x84d` of the selected
bank. The twelve-byte copy at `0x63bacab6` puts that byte at
`0x6449df12`. At `0x63b8be42` the guest compares it with the
earlier tag, observed at `0x643f1730`. The two bytes agree in 29
trials. In those trials the guest took the hold branch and skipped
the meter query. This test checks a published tag, independently
of pixel production or actual DMA.

**HS phase 1.** R14 and R12 both paused in frame 97. The latter already
had selector source 2 at `0x643ec410`. The former still had 1. In R14
the prior timer 1 dispatch is essential. The original MAIN handler
`0x63926104` calls `0x63b8c744` at `0x63926996`. The path through
`0x63b8d5bc` and `0x63ba6418` writes 2 at `0x63ba7c04`.
In the next `VD_Pre`, `0x63dbba24/26` copies that word to
`0x643e9abc`. At `0x63b5d078` the worker loads it for `0x63db67a6`.
In this state, arguments 1 and 2 select the two paths in `0x63b5ceac`
using tables `0x64590a24` and `0x64590a38`. No physical light source
or flicker frequency is inferred from the tables.

The P9 and P10 memory watches locate the stores at `0x63dbba26`
and `0x63ba7c04`. They also show a separate source at `0x63ba59c4`.
P12 observed the main writer 357 times in phase 1, 338 with 2 and
19 with 1. Its frame copy changed 0 → 2 → 1 → 2 at frames 28, 77
and 96. This sequence varies by boot. The controlled comparison
below keeps R14's pause fixed.

## Negative controls and remaining limits

| Pause | Omitted operation | Difference with unchanged shutter counts and six outputs |
| --- | --- | --- |
| R9 booted | Restart of prior worker | Next slot 1 instead of 0 |
| R11 after | Earlier submission and receiver | Next slot 0 instead of 1 |
| R9 recA | IDT publication | Tags 242/242 instead of 242/243, lost query |
| R14 booted | Prior timer 1 and MAIN work | Selector 1 instead of 2. Two halfwords stay at `0x150f` instead of `0x14e8` |

The four intact-object controls stop at invalid guest reads. R9 booted
stops at `0x606a3320` reading `0x18`. R9 recA, R11 after and R14
booted stop at `0x606a4b3c` reading `0x60b63f20`, `0x60b93f20` and
`0x60b35f20` respectively. The JSON retains PC, arguments, access
type and size. For the positive trials the harness replaces the SEM,
FLG and MBF definitions with the packaged boot records and runs all
50, 36 and 76 original constructors. It does not transplant the
kernel wait lists of the running QEMU image.

This partial schedule leaves **44 HS jump diagnostics** at
`0x63924c25`. The remaining phase interrupts have not all run.
There were 142 flag-33 waits returning −50, 292 nonblocking receives
on `0x000e0218` returning −1022 and 48 synchronous requests to
`0x001504cf` returning −1020. The original receivers and callers
produce and consume those values. All 96 synchronous ADC calls on
`0x00720018` returned zero. These results belong to the isolated
guest. They do not establish that the same services fail in QEMU.

The initial, more ambitious replay of the entire interval reached
additional unsupplied formatter and clock registers in `VD_Sequence`
and the DMM call at `0x635dd770`. Without the sequence task, the
`VD_Post` wait for mask `0x100` also lacked its producer.
Those are open boundaries. No completion or return from them is
assumed in the replay above. The timer that posts the later
`VD_Post` and the `VD_Drv` task are not executed here. The
publication in step 2 is an explicit input to the schedule.
An earlier diagnostic run that put a write observer across all
writable data diverged around a conditional Thumb store. The final
comparison uses code probes, a GOT write guard and two guarded
external data ranges, following the [observation control in
E1300015](1300015-avcam-ec-shutter-selection.md#observation-control-and-an-excluded-result).

## Inputs and setup

The stock CPU inputs and kernel module pins are those of
[E1300014](1300014-avcam-ec-timer-and-queues.md#inputs-and-setup).
The new comparison needs a traced QMP run in place of its three
historical files. Use the
[pinned E6400002 driver](https://github.com/AlphaPrism-dev/prism-research/blob/1e5fa5c6cb8ad0727dde83af23ddacbf6d78e944/tools/research/qemu_ec_capture.py)
with the [v4 capture profile](https://github.com/AlphaPrism-dev/prism-research/blob/1e5fa5c6cb8ad0727dde83af23ddacbf6d78e944/docs/evidence/6400002-qemu-ec-frame-order.md#inputs-and-setup)
in its own research checkout to acquire new samples. The checker
does not launch QEMU or require the driver to be installed in this
checkout. Keep the data private. Use fresh output directories.

```sh
# Acquisition in the driver checkout. UPDATER holds 0700_part_image.
python -m tools.research.qemu_ec_capture "$UPDATER" "$NEW_RUN" --trace --qemu-dir "$A6400_QEMU_DIR"

# In this checkout, use an archived run or a new independently verified capture.
python -m unittest -q tests.test_avcam_ec_next_frame tests.test_avcam_ec_counts tests.test_avcam_ec_dispatch
python -m tools.research.avcam_ec_dispatch "$DEV" "$ARCHIVED_RUN" --next-frame
python -O -m tools.research.avcam_ec_dispatch "$DEV2" "$ARCHIVED_RUN" --next-frame --reverse
python -m tools.research.avcam_ec_dispatch "$DEV" "$NEW_RUN" --next-frame --capture-sha256 "$REVIEWED_SHA256"
```

`DEV` and `DEV2` end in `0700_part_image/dev`. The local-run option
pins the exact `capture.json` digest. It does not add a reference.
The [reader](../../tools/research/_avcam_ec_witness.py) verifies the
manifest, full trace digest and three file digests at all seven pauses.
The code after the ORIL vector page must match the updater byte for byte.
Only data from `[0x64046000,0x645a21e4)` enters the guest. The
executable and GOT are from the updater. Fixed read-only guards admit
one byte at `0x62e70610` and ordered halfwords in
`[0x7679a390,0x7679ade0)`. There is no general mapping for external RAM.

The [additional guest contracts](../../tools/research/_avcam_ec_next_machine.py)
verify four more LIRO relocations. The CamShadow initialization window
`0x638f1474..0x638f1492` allocates its own semaphore. The kernel's
`0x60495530` processes the three noncached reservations at
`0x14000000`, `0x80000000` and `0x80e00000` from the pinned
`0800_appli/setting/kemco.txt`. The two conversion services therefore
use the original kernel address rules. Neither pointers nor kernel
service tables are taken from the trace.

The opt-in register contract uses the E1300014 defaults with ADC status
zero and the four released-key halfwords at `0x3ff`. It allows a fixed
set of zero-valued reads by PC, address and width. It records only the
listed DFE, IDT and timer stores. Prior slot 1 uses steps of 4,170
and the earlier MAIN group uses 8,660 ticks. Slot 0 and its receiver
use 12,000 and 12,120. The publication uses 18,000. MAIN and the new
job run at 200 and 400 ticks after the new input stamp. These are
declared scheduling points. P2 saw combined timer masks as well as
single-slot events. The experiment isolates individual slots.

### Register and timing observations

The [supplementary v7 profiles](manifests/1300016-ec-observers.toml)
give exact probes, RAM ranges, plugin and trace digests. In the same
stock WBI session use the listed sites and reads as `probes` and
`derefs` to `qemu_tcg_trace.format_plugin_arg`, ring zero, with
`-net none -global cxd90045-campig.iif1-model=on`. The limit was
230,000 events and 580 host seconds. P9 and P10 used 80,000 events
and the single listed virtual watch, no SD insertion, a 450 s
live-view bound and a second sample after 36 s. The remaining probes
used the v4 session's seven-sample input sequence. The experimental
profiles are explanatory controls, outside the v4 comparison set.

- P1 and P2 identify the bank copies and four MAIN phase calls. P2
  saw 756 calls for each index 0 through 3.
- P3 observed 17,984 zero DFE getter results. P4 checked the raw
  operands before masking, all 18,368 zero. P4 also saw 2,296 zero
  loads at `0x63cbf6cc` and 574 zero IDT status reads.
- P11 and P12 follow the HS caller and table inputs. In P12 all nine
  sampled CamCore getter sites returned zero on each of 179 visits.
  The conditional tenth read did not occur. That address is absent
  from the allowed set.

R9, R11, R12, R14, R15 and R19 use ARM QEMU SHA-256
`0d749026d3f13fc131bb69837eb2df2f488a403e19bf13df558bfba02c66d441`.
R16, the untraced control R17, R18 and the P profiles use
`98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50`,
rebuilt at upstream `005c61c0ef6f6ae615283440b4bb7be51b2c6ddd` with
the sony-a6400 overlay from `c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`.
Both used packaged-input manifest
`bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148`.
R17's capture digest is
`a58992a22d358c049cb57571df640623354dd46df046a40a8b547957a90edf33`.

R16 and R18 reached 4/4/4 again after the second Movie press, as did
R17. R19 stayed at 2/2/2. The original full-log checker at the pinned
driver revision rejected one grid prefix in R16 and one in R18, at
intervals 488 and 466 respectively. In both, the second grid began
with 2014 rather than 2001. Neither interval was a target of the six
comparisons per boot. These findings do not establish a recording,
file finalization or a causal difference between emulator builds.

The eight reference reports matched byte for byte on two independent
updater extractions with CPython 3.15.2 and optimized 3.13.18, reversing
the trial order. The two E1300013–15 receipt digests are unchanged.
The next boundary is to sample more changing states, particularly
during startup, and test the missing sequence and drive dependencies.
No real camera, storage medium or USB connection was used.
