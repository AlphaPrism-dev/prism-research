# E1300021 — Two pauses per frame during ILCE-6400 exposure startup

2026-12-26. Stock ILCE-6400 2.00 updater (8.2.5.7). All executions
were offline, in QEMU or in the bounded Unicorn and original-kernel
replay. Addresses are guest virtual addresses unless marked PA.

**Three different inputs explain three apparent failures of the
next-frame comparison.** A mode response changes four bytes that the
count converter never reads. A subsequent AF command changes one
byte that it does read. Two IDT status words explain why four jobs
in a row can release their slots without replacing either exposure
record. All three are needed to distinguish correct startup behavior
from accidentally matching shutter counts.

The [previous comparison](1300016-avcam-next-ec-frame.md) had one
changed shutter triple in 48 pauses. Here we sample *both sides* of
the post in each of 26 successive frames per boot. Each pause supplies
a separate guest. The experiment asks whether both guests reach the
same next result as the running firmware.

## Result

| Boot | Paused frames | Cursor 32 → 42 | AF delivery | Suppressed jobs | Changed records | Changed triples |
| --- | --- | --- | --- | --- | ---: | ---: |
| B1 | 90–115 | 95 | 98 | 107–110 | 11 | 7 |
| B2 | 90–115 | 95 | 98 | 107–110 | 11 | 7 |
| B3 | 90–115 | 91 | 94 | 103–106 | 8 | 3 |

The cursor and AF columns refer to the **prior** frame. Suppression
refers to the job being checked. The comparison targets frames 91–116.
Count each target once even though it has two independent starts.

- Both starts matched the QEMU trace at every target. There are 156
  comparisons of two 32-byte records, three shutter stores, both
  tag operands, the slot and the six words at each side of EC post.
  Thirty of the 78 target pairs changed at least one record, with
  259 changed bytes across those pairs. Nine changed the six-word
  output relative to the selector's inputs.
- There are 75 further checks against the *next* two QMP samples,
  independent of the instruction stream. Both saved records, the gate,
  countdown, slot, tag, frame and three shutter counts agree. At the
  early pause the six words are the selector's **inputs**. At the
  late pause they are the post's **outputs**. The next comparison
  then consumes those outputs. No sample of frame 116 is required.
- There are 30 target jobs with 1,320 ordered plane reads each.
  The measured plane contains zeros. The test checks the first
  16 bytes of the plane and both computed grid prefixes. It cannot
  establish a response to actual scene light.
- B3 used the new acquisition command after the first two runs and the
  initial replay code had been fixed. The previous-frame mode transition
  and AF delivery both occurred **four frames earlier**. The first
  independently pinned B3 report (before registration as a reference
  and additional flag checks) was
  `f3d6e61498650600dc58a53224b2ec41f3850f02ac39a96f9a5ee95ded6c24f0`.
  The shifts in this table were already present. The final reference
  digests and work counts are in the [run manifest](manifests/1300021-ec-startup.csv).

## From a stored response to an exposure record

The sequencer at `0x64330600` holds a pointer at +12, the length at
+16 and the cursor at +20. The 13 desired halfwords start at +24
and their responses at +50. At cursor 32 of the 43-entry script
`0x63e80f18`, the marker is `0x8a3c`. In B1, response 2 already
holds `0x32e` at the late pause of frame 94. Response 3 is zero
while its target is `0x481`. This still blocks the advance.

The crucial distinction is between the buffer still named by the
frame vector and the bank about to become visible. The selector byte
at `0x644997d9` indexes `0x643ae684 + 0x11f0 × index`. On 25 early
pauses the frame vector at `0x6434ca54`, offset +0x40, still named
that bank. In these cases the replay restarts the pending producer at
`0x63ace524`. Its call to `0x63ace244` processes the other buffer,
then `0x63ace554` toggles the selector. The window ends at
`0x63ace556`, before notification. A data snapshot cannot restore a
partially executed worker. Running this producer again when it has
already published would choose the wrong bank.

The original mode-status window at `0x63925b5c..0x63925b84` obtains
the new pointer from `0x63ace0e8` and installs it through
`0x63d3d0c8`. At phase 3, `0x63926b68` passes slot 3 and the first
halfword of that bank to `0x638e8430`. In B1 frame 95 the halfword
is `0x481`. The poll at `0x638e8444` calls `0x638e85a0`, compares
only the responses selected by the marker, and reaches
`0x63d3812a`. Nine assignments at `0x63d38122` advance the script
to cursor 42, marker `0x897f`. They include `0x118 → 0x102` at
`0x64330618` and `0x32e → 0x302` at `0x6433061c`.

The next worker uses the changed mode. Omitting the earlier report
changes bytes +6 and +30 in **both** records from `0xe6` to `0x12`.
All four converter arguments remain identical. A diagnostic isolated
substitution of the halfword at `0x6433061c` was sufficient to explain
the error. Substituting only `0x64330618` was insufficient. These
substitutions are excluded from the positive replay.

Checking just the command change also missed stale reports in the
next interval. The final comparison includes the complete 76-byte
object at the original poll, all 13 targets and responses, and the
assignment operands. These windows supply other responses:

| Original window or call | Operation |
| --- | --- |
| `0x63925c7c..0x63925ca2` | Select the bank read at vector +0x50 for slot 9. |
| `0x63925d34..0x63925d46` | Call `0x63afa110`, which stores the halfword for slot 10 at `0x64354166`. |
| `0x639263b2..0x639263e6`, R7 = `0x64350f04` | Check the late-phase latch and query flag 17. If bit 1 is clear, `0x637b2df4` and `0x63d3d0b0` publish the pointer for slot 1. |
| `0x63926aae..0x63926ada` | The slot 4 producer `0x63d3fba8 → 0x63938e28` writes the record beginning at `0x643547cc`. |
| `0x63926ada..0x63926c78` | Issue the original twelve report calls and poll. Slot 7 is absent from the calls. |

The flag reference uses a private 0x200-byte stack reservation and
checks the returned mask at SP+0x98. The final two windows use
R5 = GOT `0x645a21e4` and, for the first, R6 = `0x6442ec68` from
GOT+0x5cd8. P24 independently observed the slot 3 store to
`0x64330638` with values `0x480`, 0, `0x481` and `0x405` on
3, 4, 1 and 27 visits respectively in frames 86–120.

## The AF input is external

One parameter message per boot arrives after an early pause and
before the next MAIN phase 1. The input is the ten observed bytes
for command `0x402a`. The host supplies only this request, the
observed input address and channel `0x20002`. A read outside the
ten bytes stops execution. The original code owns the resulting
setting, exposure record and auxiliary count. These three early
comparisons are conditional on that intervening delivery.

The original dispatcher at `0x63be0cd4` calls checker `0x63bd7570`
and setter `0x63bdf9a4`. With word 1 at `0x6453964c`,
`0x638614a0` now executes `0x63d10184` and returns zero. This
resolves one of [E1901's AF boundaries](1901-avcam-forwarded-setting-rows-and-af-mode-boundaries.md#0x402a-af-mode-setter)
for the measured request. Byte +8 is zero. It does not take
`0x638ea4cc`, so the event-sender case remains open.

The store at `0x63bdf9e0` changes the word at `0x64408170` from
4 to 0 and the next store updates `0x644080c4`. Both values,
`0x64408178`, `0x64407e4a`, the saved channel and the original
return of 1 are checked. In B1, omitting this request leaves the
first record's +12 code at `0x14e8` rather than `0x13e8`.
The post publishes 2 rather than 4 at `0x64353570 + 0x18`.
The earlier shutter triple has already been selected.

This is not a general AF policy. In the separate P15 boot the
setter ran after the job was released in frame 96. A later change
to the field in memory alone cannot date the original command.
The host neither predicts that request nor simulates its sender.

## Two IDT publications, one hold

The two status objects change on different sides of a bank switch.
Executing only the tag publisher from E1300016 can match the new tag
and still hold an old result.

1. The first original producer `0x63b306fc` selects a source at
   `0x643d0890` or `0x643d09fc`. At `0x63b30b3c` it reads
   +0x164. The OR operand from `0xf3031094` was zero. In the
   measured runs this leaves 0 or 4. The store at `0x63b30bd0`
   writes +0x50 of `0x643f519c` or `0x643f5250`, and
   `0x63b30c12` publishes the index at `0x643d02f0`. The two
   status mirrors at `0x7679af20` and `0x7679afa0` must agree.
2. The second producer `0x63b2eba4` examines a separate 56-byte
   row. For example, at `0x63b2ebfa` a byte other than 1 at
   row +0x35 gives bit 2. The store at `0x63b2ed60` writes +0x858
   of `0x643f5304` or `0x643f5b68`. It copies the tag-bearing
   twelve bytes and publishes its own index at `0x643d0128`.
   The two indices are opposite in the selected intervals.
3. `0x63b30628` returns the first result through
   `0x643d04e0[index]`. The consumer reads the two statuses at
   `0x63bac83a` and `0x63baca50`. It produces the two flags at
   `0x6449def3` and `0x6449df08` and their following words.
   The test compares all 35 bytes observed at `0x63b8bede`.
4. On the observed error path, `0x63b8bf62` sets byte
   `0x643f1171` to 1. Of the three guards at `0x63bb3b80`,
   +0x238 is clear, +0x239 is set and +0x203 is clear. The branch
   at `0x63bb3bd0` returns before the query and both writers.
   The slot still changes and the release callback still executes.
   The full readback at `0x63b8cf7c` must match both saved records.
   Absence of the two writer events alone is insufficient.

In the first suppressed job the tag changes by three in every boot
(68 → 71, 71 → 74 and 67 → 70). The other three jobs retain it.
The next job resumes both writers. The IDT statuses are CPU-side
observations. The meaning of the underlying device condition, the
physical DMA data and the reason it persists for four frames remain open.

## Omission controls

These are separate B1 guests. Each control must reproduce the
specified difference and leave the three selected counts unchanged.

| Pause | Omission | Observed effect |
| --- | --- | --- |
| b091 | Restart of `0x63ace524` | Response 3 remains `0x480` instead of 0. The exposure records still agree. |
| b095 | Report and poll | Cursor stays at 32. Four bytes differ in total, at offsets 6 and 30 of both records. |
| b096 | Slot 4 producer | Response 4 stays at `0x580` instead of `0x502`. The exposure records still agree. |
| b098 | AF delivery | Byte 13 of the first record is `0x14` instead of `0x13`. One auxiliary word differs. |
| b110 | First IDT publication | The changed tag reaches the comparator but the old status suppresses the job. At +4 and +28 in both records `0xdb` survives instead of `0x68`. |

Only the AF omission changes the six auxiliary outputs. The
[verifier](../../tools/research/_avcam_ec_startup.py) checks all
64 bytes for each negative, including the two expected exact matches.

## Inputs and setup

Use the [E1300014 stock kernel inputs](1300014-avcam-ec-timer-and-queues.md#inputs-and-setup)
and the [E1300016 reservations and register policy](1300016-avcam-next-ec-frame.md#inputs-and-setup).
All three runs used the newer QEMU 11.1.3 build, SHA-256
`98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50`,
and the same packaged inputs, firmware, WBI logger and virtual
board settings as E1300016. B1 and B2 used the v4 acquisition
driver with its probes and observation loop replaced by the
[startup profile](https://github.com/AlphaPrism-dev/prism-research/blob/63f5cc0c5b8408db418bdb9da94b4b36c4a94f1b/tools/native/ilce6400-ec-trace/startup.tsv)
and a 3 s tail. B3 used the
[pinned acquisition CLI](https://github.com/AlphaPrism-dev/prism-research/blob/63f5cc0c5b8408db418bdb9da94b4b36c4a94f1b/tools/research/qemu_ec_capture.py)
through frame 117. No card insertion or key event was requested.

```sh
# In the pinned acquisition checkout, with a new private output directory.
python -m tools.research.qemu_ec_capture "$UPDATER" "$NEW_DIRECTORY" \
  --qemu-dir "$A6400_QEMU_DIR" --data-dir "$DATA" --trace-startup

# In this checkout. Supply a reviewed digest for a new local capture.
python -m tools.research.avcam_ec_dispatch "$DEV" "$NEW_DIRECTORY" --startup \
  --capture-sha256 "$REVIEWED_SHA256"
python -m tools.research.avcam_ec_dispatch "$DEV" "$ARCHIVED_RUN" --startup
python -O -m tools.research.avcam_ec_dispatch "$DEV2" "$ARCHIVED_RUN" --startup --reverse
python -m unittest -q tests.test_avcam_ec_startup tests.test_avcam_ec_next_frame \
  tests.test_avcam_ec_counts tests.test_avcam_ec_dispatch
```

`UPDATER` is the extracted `firmware.tar_unpacked` directory. The
two device paths end in `0700_part_image/dev`. The checker reads
the private files directly. The acquisition driver is only needed
to obtain a new run. Keep both captures and controller data private.
The [reader](../../tools/research/_avcam_ec_startup_log.py) pins the
input profile, all three sample hashes at 52 stops and the entire
event file. It requires the observed release or MAIN3 cut and
the next complete interval between frame handlers. A late stop
or an unsupported ordering fails the comparison.

The [additional guest windows](../../tools/research/_avcam_ec_startup_machine.py)
use a new machine per trial. Early pauses first finish the pending
work described above. Slot 1 pulses 1 and 2, the first MAIN group,
and the prior slot 0 post follow E1300016. Pulses 3–6 call
`0x63925480` at multiples of 4,170 through `0x63925598`, after
the real rearm and before the subsequent sends. The mode windows
run at +17,000, the two IDT routines at +17,500 and +18,000,
and the final status collection at +25,300. Late pauses start at
this last collection with the publications already present. The
remaining schedule follows E1300016. These are explicit clock inputs.

The SEM, FLG and MBF tables use the original boot definitions.
Flag 17 additionally retains the saved pattern at `0x64506988`
only after checking the definition and the self-linked empty list.
Seven early cuts keep bit 1 set. All late cuts have zero there.
The first IDT producer has access to a further 260 bytes from
the captured statistics page at `0x7679aed8`. All 84 operations
must match a pinned sequence of PCs, types, addresses and widths.
The guard on the shared GOT page admits a separate byte below
the GOT at `0x645a20c4` only at the three measured stores.

The [auxiliary profiles](manifests/1300021-ec-status.toml)
give the v7 options and identities for independent calibration.
Use the same WBI launcher with one plugin, `ring=0`, the listed
`probes`, `derefs`, `vmem_ranges` and `max_events`, and the ordinary
live-view test (90 polls at 5 s). Take a second sample after
`pause` host seconds. Each process had a 580 s limit.
In frames 86–120, P19 recorded 35 zero reads at each of
`0xf3031090` and `0xf3031094`. Each status mirror was 0 on 31
writes and 4 on four. P21 recorded 35 zero reads at each of
`0xf3015600` and `0xf3015604` and both variants of the ten
nearby writes. P15 and P24 supply the command and report checks.
The CPU replay authorizes a fixed PC, address, width and value
set. No generic register readback is enabled.

## Repeatability and failures

The 156 positive comparisons used 3,226 windows and 56,452,951
instructions per observation profile with Unicorn 2.1.4. The base
profile keeps the execution and memory guards. Additional probes
check each intermediate value. Both profiles must agree on all
outputs, instruction totals, restored RAM and register-event digests.
The totals include initialization windows and exclude the kernel
reservation parser and five controls.

The three final JSON reports matched byte for byte with CPython
3.15.2 on the original extraction and optimized CPython 3.13.18
on the second extraction in reverse sample order. The earlier eight
E1300016 reports also retained their digests on both extractions.
The host tests use synthetic tables, packets and frame events only.

The negative service results remain visible. Across the 156 jobs
there were 156 HS jump diagnostics, 468 flag-33 waits returning
−50, 936 receives on `0x000e0218` returning −1022 and 156
requests to `0x001504cf` returning −1020. The 312 ADC requests
on `0x00720018` returned zero.

The first attempts failed at `0x63bb1ebe` writing `0x64565020`
and `0x63b3e6c0` writing `0x643d1050`. Their data pages now
belong only to this startup experiment. An early attempt to
observe the whole data area caused a read at `0x63d92986` from
`0x32e` or `0x302`. The comparison avoids that observer.
Exploratory runs before the statistics plane was initialized
reported an all-zero descriptor. They are outside this profile.

A separate attempt to run all later MAIN messages first reached
an unsupplied flag-26 waiter at `0x606a3320`. Retaining the
already-set flag pattern in a diagnostic guest exposed additional
image-engine transactions including a read of `0xfc088304`
at `0x6378b4bc`. The selected schedule does not execute those
remaining messages, synthesize their success or resume a suspended
kernel task. It is not a continuous boot. No observation here
measures physical shutter speed, panel frequency or recording safety.
