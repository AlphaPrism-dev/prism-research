# ZV-E10 movie scheduling and resource ownership

Offline analysis of the flat av-cam 2.03 image at 0x635c6000. Run
`uv run research/device/zve10_ram_boot/verify_movie_schedule.py` from the repository root.
The script checks the firmware digest before running Thumb code under Unicorn.

## Result

The controller can keep an output claimed across two callbacks. Re-requesting
that output after the first callback clears a pending retirement flag. The
second callback then leaves the resource alone. This is a lease on a hardware
channel. It says nothing about when the consumer has finished reading pixels.

| Replay of 32 transitions each | Extra control writes per transition | Next idle AIF and IIF submission |
|---|---:|---|
| Request the existing slot between callbacks | 0 | Same three writes |
| Explicitly tear down and reclaim between callbacks | 4 | Same three writes |
| Let the second callback release, then reclaim | 4 | Same three writes |

The middle case deliberately calls the full teardown helper in the gap as a
comparison. Its placement there is synthetic. With another claimant injected,
the claim fails while the original owner holds the channel. After release the
other claimant succeeds and the original controller gets 0x2401 on reacquisition.
Prefer retaining the resource when it is needed again. This does not establish
a throughput advantage or explain the observed half-rate cadence.

## From Movie and MovieSplit to CamCore

Addresses are Thumb instruction addresses with the low bit cleared. The GOT
base is 0x64638120. The function ranges containing the filename references at 0x63943286,
0x63945296 and 0x6394a412 correspond to Movie, MovieSplit and ShsMovie
respectively. The earlier notes paired MovieSplit and ShsMovie by mistake.

* At 0x639414d6, 0x63945050 and 0x63948ebe the sequence tests byte +0x5ca. Zero calls
  Sync_SetCamCore (0x6392fe18) inline. Otherwise it packages that same function
  via GOT +0x6aa4 for 0x63926d34. The latter two also package 0x639308a0 (SetIDTWak).
* At 0x63941646, 0x6394518a and 0x63948fe2 the literals at 0x63942124,
  0x63945d78 and 0x6394986c resolve through GOT +0x7ebc to 0x63931f91.
  All three pass this start callback
  and their sequence object to 0x63d8fd2a, which supplies selector 3 to
  0x63926c64. Registration order alone does not give the physical VD edge.
* Both common functions check 0x63d90074. It rejects a set +0xe78 byte and
  latches that byte if validation of the pair at +0xe70 fails.
  In the start function, 0x63932054 tests [sequence+0x5ac]->+4.
  A nonzero value leads to 0x63932072 calling 0x63d0735e on the +0x5c0
  handle. Zero dispatches through another object's virtual +0x18.
  The direct path looks up the controller by handle at 0x63d07290 and
  calls virtual +0xc, returning 2 on lookup failure.
* On the parameter branch at 0x639305f8 the same handle goes through
  0x63771cec (EE RTTI check), 0x63d09320, 0x63d08e40 (geometry) and
  0x63d08dc6. The latter installs callbacks via 0x63d08a6c and configures
  output requirements via 0x63d08bf4 -> 0x63d081d4. The alternative at
  0x639306f2 passes zero for the callback arguments and install flag.

## Interrupt handoff

EE initialization at 0x63773308 registers two delegates on controller +0x48.
The interrupt source and exact arrival times are external to the replay.

| Registration | Handler | Effect |
|---|---|---|
| virtual +8, mask +0x78 | 0x63d08ea0 | Calls interrupt virtual +0xc with an empty delegate and mask +0x7c. Moves +0x84 to +0x88, clears +0x84, marks present outputs via 0x63d085b6, then consumes +0x80. |
| virtual +0xc, mask +0x7c | 0x63d0887e | Calls 0x63d08610 with zero to retire marked outputs, then consumes +0x88. |

The first client at 0x6392f808 copies 12 bytes from 0x643d7a3c to
0x643d79d0 and one byte from 0x646274bc to 0x646274bd. The parameter path
stages those bytes from sequence +0x19c and a local flag at 0x639305fe.
The second client at 0x6392f954 conditionally handles two flags, publishes
the saved low halfword and byte through 0x6397ed94 and forwards the saved
record to 0x63957490. Changing the staged input after the first callback
did not change the published values in replay. This is a metadata snapshot.
There is no demonstrated pixel pointer swap here.

Slots 0..6 use active pointers +0x28..40, candidates +0x4c..64 and mark
bytes +0x90..96. A fresh claim tests and sets resource byte +8 at 0x63d0fe88,
calls virtual +8 and merges resource +0x1c into the controller mask +0x7c.
An already present slot skips the claim. Successful selection clears its
mark at 0x63d08404. Retirement removes its mask, calls virtual +0xc, clears
the resource byte via 0x63777890 and nulls the active pointer. The nonzero
argument to 0x63d08610 forces teardown even for unmarked slots.

## Submission and limitations

SplitEEController 0x63d09d30 starts the child at +0x1b8 first. An error
returns with 0x8000 added by OR and suppresses the parent. EE 0x63d09154
then uses the common 0x63d07daa dispatcher. It starts unmarked outputs
under region 0x13, then +0x20, the +0x70-dependent processing order, +8
and finally IIF +4. CamAif 0x63d0a846 calls 0x63da20f6. A set request bit
returns -3 locally. The controller ignores that return. An idle fixture
with channel 9 writes 1 to 0xf3102380, followed by IIF +0x410 and +0x310.
A busy fixture omits the AIF write and still returns controller success
when IIF status is clear.

IIF BOF +0x47c bit 0 produces 0x20a and is cleared. Pending +0x410 bit 0
takes precedence with 0x208. Both include the controller prefix at +0x74.
Bit 16 alone does not trigger either error. Even on these errors the current
controller calls IIF virtual +0x10 at 0x6377684c. In the enabled direct path
both requests carry 1 + (IIF byte +0xa6 shifted left eight).

The replay uses synthetic objects, register banks and completion status.
It stubs OS region calls, the EE preamble, interrupt registration sink and
final notification sink. It separately exercises submission, resource
transitions and the metadata callbacks. It does not run the entire task
scheduler. B5 and 1F remain candidate 23.976 profiles from the
[geometry audit](../../firmware/zve10-session-2026-11/movie-bayer-audit/REPORT.md).
The live profile, CamV parity, callback branch, physical AIF
choice, pixel-buffer lifetime and cause of 12 fps remain unproven.


## CamV to HS3 timing

Run `uv run research/device/zve10_ram_boot/verify_movie_hs.py` offline.
This replay uses firmware timing and interrupt code in separate segments
with synthetic contexts. It injects timer delivery at the programmed compare,
records OS posts and supplies a matching sequence to the HS root. It seeds
one queue node using the firmware delegate constructor. OS waits, validation,
the controller lookup, unrelated preparation and notification services are
stubbed. The dispatch test stops after draining the drive queue before the
later DFE processing. No simulated register write proves hardware acceptance.

### Timer and phase

* 0x6391b200 installs the CamV callback 0x6395151c for source 0x1d with
  argument 1. This image returns zero at 0x63d8e8cc. Do not add the optional
  int_CamV_dly offset from the other branch.
* CamV passes its input timestamp to 0x63922524. This stores it at clock +8.
  0x63d8fff6 returns zero so 0x63922120 supplies the base period. Selector
  2 gives 41708 FRC ticks and 0x639221b4 gives 20854167 ns. The latter
  agrees with the diagnostic conversion of tick deltas to microseconds by
  shifting right once at 0x6395107c. The clock's +0x30 field is floor(P/8).
* The CamV path resets the interrupt counter 0x645d1880 and phase byte
  at owner +0x3f61. N at 0x645d1874 defaults to 8 and can be set to 4
  at 0x6394f2f2. 0x63951b54 schedules timer 1 for CamV + floor(8/N)
  times floor(P/8). The int_HS handler 0x639525b4 increments phase every
  N/4 interrupts. At 0x639526b6 it uses the previous compare as its base.
  The timer callback receives that saved compare via 0x63d1dcec.
* At phase 3, 0x63952826 posts 0x63950fd0 for config +0x9c equal to
  0 or 1, with (V counter << 8) + phase. This is a task handoff. The
  computed time below is the nominal enqueue boundary, before task latency.

| Rate selector | P in FRC ticks | HS3 offset for N=4 or 8 | Time from CamV |
|---|---:|---:|---:|
| 0 | 33367 | 25020 | 12.510 ms |
| 1 | 40000 | 30000 | 15.000 ms |
| 2 | 41708 | 31278 | 15.639 ms |

### When the write occurs

0x63950fd0 checks the V counter and phase at 0x63951040. The matching HS3
path waits on event 0x1a mask 0x1000 with final argument 1 at 0x6395114a.
0x63953288 sets that bit after 0x6395325e drains the parameter queue at
0x643d6b3c. A timeout logs a warning and continues. At 0x639512f4 HS3
runs 0x635ce230. Its 0x635ce2a0 call drains the selected drive queue via
0x63926b7c. The queue address is 0x643d6bd4 + 16 times phase. Each entry
is invoked in list order, then the list is cleared. HS3 therefore needs a
fresh entry each time. The movie callback can still reject a sequence or
select the alternate dispatch described above.

With one valid entry, the direct enabled IIF fixture wrote +0x410 then
+0x310 once. An HS1 event left the HS3 entry intact. A second HS3 without
another entry issued nothing. The same pair was written with bit 16 already
set and pending clear, and separately after an injected wait timeout.
No AIF was attached to this timing fixture. The earlier AIF test used
channel 9 on the other bank, whereas the B5 runner uses ISP0 channel 3.

### Implication for the B5 runner

B5 has two 1430-line VD periods per 2860-line sensor frame. If the first
VD is the reference, candidate HS3 offsets are 31278 and 72986 FRC ticks
(15.639 and 36.493 ms). The source code does not prove which VD carries a
queued movie start in this profile. Neither offset is measured from DMA EOF.
The current runner uses 0xf240310c and a DFE SGC0 frame counter. Sony reads
0xf3c300e0. Equal nominal tick rates do not establish a shared epoch.

The earlier tick scan only sampled status. The cadence path waits for EOF
and USB ownership before requesting again. A 36.77 ms busy duration leaves
about 4.94 ms per 41.71 ms frame, less than the documented 12 ms drain.
The 55.67 ms strip submission span is a separate issue for single-buffer
streaming. Test capture-only first with independently owned destinations.
Compare the two VD phases with the same DFE schedule, preserving channel
ownership. Record accepted AIF requests, IIF pending and active separately,
decoder progress, DMA start intervals and distinct completed frames. Do not
overwrite a buffer being read by USB. The actual CamV-to-sensor offset,
dispatch latency and the cause of alternate-frame loss remain open.

## ZV-E10 hardware follow-up

The capture-only --hs3 option for test_bayer_senser.py --mode b5-burst
uses two independent 48 MiB DMM allocations. AIF3 repeat entries alternate
A/B/A/B. The probe samples an SGC0 count transition as the phase origin.
There is no USB video payload or per-frame 12 ms drain.

| Log under .local/out | First 24 periods | Second 24 periods | DMA completions | Median start interval |
|---|---|---|---:|---:|
| b5-hs3-01/log.txt (paired) | Both at 31278 | Both at 72986 | 12 + 12 | 83.414 ms |
| b5-hs3-02/log.txt (stagger) | DFE 1200, downstream 72986 | DFE 31278, downstream 72986 | 12 + 12 | 83.414 ms |
| b5-hs3-03/log.txt (reissue) | Both at 31278 | Both at 72986 | 12 + 12 | 83.414 ms |

Offsets are in nominal 2 MHz runner ticks. Reissue also writes when pending.
The late guard suppressed one of 48 downstream submissions in that run.
Across 69 measured start intervals the minimum was 166807 ticks. Every run
had 24 distinct sparse sample hashes and alternating slot IDs, cleared both
leases and reported CLEANED_IDLE. Hash diversity does not verify all pixels.

HS rows give period index, actual downstream offset, hex state, DMA start
interval, busy duration, slot (1 or 2), and sample hash. A completion is
logged against the latest phase sample, which can be later than its trigger.
State bits 0/1/2 record IIF3/ISP3/IIF2 SGC pending respectively, with
active flags 16 bits higher. Bit 8 means the downstream write block ran.
Bit 31 records AIF busy. Runs 02 and 03 add DFE +1210 bits 0/16 shifted
left three and IIF BOF at bit 30. The latter was clear at all issue samples.

The observed cadence persists with two destinations, early rearm and no
USB video traffic. The SGC0 proxy has no proven phase relationship to CamV.
The pending samples alone cannot distinguish an unsatisfied input condition
from an internal acceptance gate. The next useful firmware trace is the
SetImgRd callback and the DFE SyncTransStart phase flags preceding HS drive.

## SetImgRd and SyncTransStart trace

Static analysis of av-cam 2.03. Addresses are Thumb instruction addresses
with bit zero cleared. No stock UHD mode selection is assumed.

### SetImgRd

At 0x6392fb08, guard 0x63d90074 checks sequence +0xe78 and the pair at
+0xe70. A latched byte skips the operation. The descriptor selected by
+0xe9c via 0x6394fa84 supplies **12 bytes** (LDM of three words) from
[descriptor+0x2c]+0x14. The first halfword is replaced via 0x63d31d5e.
Flag +0x1d bit 1 overrides analog and digital gain at record +2/+4
with 0xf00/0 (gain diagnostic 0x63f8a162). Descriptor +0x38 supplies
additional fields from offsets 0x20, 0x10, 0x14, 0x1c, 0x18.

0x6392fbac calls IMG_SET_READ (0x638d0584, state 5, 0x637aae88,
virtual slot +0x3c). Success and flag +0x45 bit 0 enable a variadic
record (0xa, 8, 3, ...) through 0x63d94494. Both outcomes reach
0x6394cce0 which increments +0x18 unless it is -1. No direct HS
request is visible here. The optional record has no established link
to the sync event below.

### Two different synchronization mechanisms

* The VD position path calls 0x63926b18, queues callback 0x63951fc0
  at 0x6395327e and signals event group 0x1a mask 0x1000 at 0x63953288
  via 0x635df194. This signals dispatch, without waiting for that callback
  to finish. HS root index 3 checks this mask at 0x6395114a via
  0x635df1cc with timeout argument 1. Timeout logs and falls through.
  0x63950b74 also waits on it. 0x63950d78 contains DummyCamOutV handling.
  The earlier identification of this wait as SyncTransStart was wrong.
* CamV code schedules Thumb callback 0x639525b5 via 0x6377fcb4 at
  0x63951b88. The target is r5 + config[+0x30] * (8 / divisor).
  The callback reschedules from its incoming target at 0x639526c8.
  Its incremented substep count modulo (divisor >> 2) controls advancing
  the HS index at +0x3f61. It checks the count against 0x643d84fc
  before testing byte [0x6451f9b3 + HS index]. On a match and nonzero
  byte it calls 0x638cf490 at 0x63952666, logs SyncTransStart failure
  on error and clears the indexed byte even after error. The active
  divisor, producer of this byte and enabled slots in UHD remain unknown.

### TrsSGC hardware path

0x638cf490 zeroes two records (0x14c and 0x24 bytes), takes the acquire
ID from 0x645cc350 and calls 0x63d73666 then 0x6379c680 (TrsSgcStart
diagnostic 0x63f6542a). After ID validation, 0x63d22c70 selects eligible
channels 0 and 1. For each, 0x63d260bc programs base +0xa1520 bits
13:0 and 29:16 with decremented parameters and mirrors the second
decremented field to +0xa1524. The zero-filled inputs matter here.
Do not substitute the output resolution for those parameters.

0x637a3a00 checks object +9, pending (+0xa1510 bit 0), running
(bit 16), then +0xa1508 bit 0. With that last bit clear the diagnostic
says SSG SYNC MODE and software skips the request. With it set and
all guards passing, 0x637a3914 sets +0xa1510 bit 0 by read-modify-write.
The first DFE mapping gives 0xfc0a1508 and 0xfc0a1510. These offsets
are distinct from SGC3 at 0xfc0a1410.

The HS3 experiments varied downstream timing against an SGC0 proxy.
They did not resolve TrsSGC mode or prove a missing pulse. Compare
stock UHD and the runner at CamV and each HS slot using 0xfc0a1500,
1508, 1510, 1520 and 1524 alongside IIF BOF and DMA start. A steady
clear mode bit makes manual starts inconsistent with this Sony path.
A set mode bit warrants checking for a pending transition at the
scheduled slot. Neither case alone proves IIF consumes that signal.

### B5 route eligibility supersedes the manual TrsSGC hypothesis

Run `uv run research/device/zve10_ram_boot/audit_movie_sync.py` offline.
For drive 0x94, resource 0x39, the native setup emitted SGC0 timing
0x04190b2b (1050 by 2860) and no first-bank TrsSGC writes. The channel
predicate 0x63d22c70 extracts bits 17 and 18 of operation +0x28
(0x01902111). Both are clear. Even with the channel enabled and software
mode forced in emulated memory, 0x6379c680 returned zero with no MMIO
writes. With synthetic handle resolution to 0x3b, timing writes appeared
in both modes and the request appeared only in software mode. This tests
dispatch with zero records, not live ownership or stock mode selection.

Saved diagnostic strip intervals in .local/out, 100 samples each

| Log | Median ms | Receiver delta 2 |
| --- | ---: | ---: |
| b5-364off.log | 83.414 | 100 |
| b5-b4native.log | 66.731 | 96 |
| b5-v1430-cadence.log | 114.666 | 50 |

The first two medians track twice each nominal period. Halving V did
not recover full cadence. Receiver deltas measure RCVSGC counter ticks.
To locate the first lost image, compare payload changes after DFE writes
on successive ticks with IIF BOF and AIF3 completions. Check the B5
commit override (bytes 5 and 11 changed from 0 to 3) before treating
the runner as an exact replay of the native sensor sequence.
