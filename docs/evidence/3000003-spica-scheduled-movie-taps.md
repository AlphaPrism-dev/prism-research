# E3000003 — Scheduled SPICA movie taps in stock HD and 4K

2026-12-26. ILCE-6400 v2.00 packaged updater (2019), QEMU 11.1.3.
Verified offline. SPICA F01, **U-05 partial**.

**The stock Camera 2 menu reaches the split movie path.** MOVIE after
confirming XAVC S 4K schedules two calls through `0x63919434` for one
frame key. Both consume the primary vector. Tap channels `0x34` and
`0x37` receive the first 88,000-byte pair. In HD the single call through
`0x63915c6e` can switch between both pairs while recording. The current
ratio selects the address. A later call uses the previous admitted
ratio to select tables for a 32-word core register block. The
transfer of the coefficients into the engine and their effect
on an image remain open.

[The earlier movie replay](3000001-spica-movie-tap-aif.md) supplied a cache
and passive registers. [The saved-frame experiment](3000002-spica-vd-pre-frame-selection.md)
advanced a counter in a fixture and left DMM and RC between the HD windows.
Here the original guest runs through both calls. No service result,
scheduler input, mode word, zoom ratio, queue packet or button response
was supplied by the observer.

[Menu and resource](#a-setting-a-resource-and-a-scheduled-task) ·
[File reads](#four-reads-before-publication) ·
[Task dispatch](#following-a-task) ·
[Input copies](#a-late-update-can-miss-a-copy) ·
[Selector crossings](#changing-zoom-during-rec) ·
[Core writes](#what-the-later-result-does) ·
[Limits](#boundaries-of-the-observation) ·
[Reproduction](#reproduction) ·
[Receipts](3000003-spica-scheduled-movie-taps/captures.csv)

## A setting, a resource and a scheduled task

Start in P, insert a blank virtual U3 SDHC after live view and wait for
the guest's media preparation. Press MENU, Up, Right, Down, Down, Down,
Center, Up. This **highlights** XAVC S 4K. Pressing MENU here keeps XAVC S HD
60p 50M. Center applies 4K 24p 60M. For 30p 100M also press Down, Center,
Up, Up, Up, Center. The guest shows the applied value in Movie1.

At the highlight the format words at `0x643518c0` and `0x6435190c`
are both zero. After Center they are both 4. Before MOVIE the image
size at `0x64351ecc` is still 1024×684, the active mode and split
are 3 and 0, and the four tap words are zero. In the plain controls,
the handle/resource/drive at `0x641e395c` is `2/0x37/0x1e`. The
record at `0x641e3a7c` is `0xffffff/0x39/0xaf`. A resource number
alone is present even in this state.

| Movie1 setting | DFE drive | Active mode / split | Job 4 callback | Source | Width × height per movie call |
| --- | --- | --- | --- | --- | --- |
| HD 60p 50M | `0x17` | 5 / 0 | `0x63913405` | 1920×1080 | 1920×1080 |
| 4K 24p 60M | `0x04` | 31 / 2 | `0x63917085` | 3840×2160 | 1984×2160 |
| 4K 30p 100M | `0x00` | 19 / 2 | `0x63917085` | 3840×2160 | 1984×2160 |

The HD runs have 0 in both format words. E3000001 also exercised
alternate names with a supplied value of 1. Mode 19 in E3000002 was
a candidate in a 1920×1080 experiment. Here 19 is active at 30p with
the 3840×2160 source. The 24p setting takes a different mode.

The `late24` trace resolves the current versus latched field control in
E3000001. At line 6083, before the MOVIE press, `0x639281de` already
stores 4 at `frame+0xa08` (`0x6435190c`). After the press,
`0x63927f66` stores 4 from `frame+0x24` at `frame+0x9bc`. The
formatter takes 4 on lines 6180–6182. One latch path compares
`[0x6435184c+0x44]` with 1 at `0x639281b8`. Its first observed
operands after MOVIE are `0xffffffff`, 8 through 1, then 0. Line
6276 takes the equality case and 6277 stores 4 at `+0xa08`.
At 30p (`late30`) the observed prefix is `0xffffffff`, 2, 1, 0,
with the equality test and store on lines 6768–6769.
The disassembly also shows an incoming branch from `0x63928196`. The later
selectors actually load 4, including at the crossings. The fixture
that retained an earlier 1 and chose the second pair above threshold
therefore describes a different state.

After MOVIE all three acquire DFE resource `0x39`. The call at `0x63cd64b6` takes
`r1=0x6433dc84`, `0x63cd64dc` sees return 0 and `0x63cd64e6` has the
returned handle in r1. The recording record at `0x641e3a7c` supplies the
matching handle, resource and drive in its first three words. The
preview record now has `0xffffff/0x37/0xaf`.
[E8146](8146-dfeout-resource-mask-lifetime.md) had this resource in HD.
The handle can change on reacquisition. Neither the resource number nor
the owner addresses below identify a format.

## The loader and the scheduled reader

At `0x639294fa` the guest stages the file selector from `frame+0x9bc`.
The original path formatter tests it at `0x6398e8b0`. At `0x63929594`,
r1 names manager `0x6434c400` and r3/r9/r10/r11 hold 48000, 40000,
48000, 40000. The manager response at `0x63920e98` can still be zero
with all four sizes present. The writer at `0x639295a0` then supplies
four zeros. With a nonzero response it supplies two address and length pairs.

| First address | Length | Second address | Length |
| --- | ---: | --- | ---: |
| `0x11e28c00` | 88000 | `0x11e3e400` | 88000 |

The four active entries start at `0x6434c488`, stride `0xf8`. Their
names are `/usr/sabin/spica_musashi_<kind>_<plane>_tap_step<number>.bin`,
in Y1, C1, Y2, C2 order (lowercase plane). Each Y starts at offset 0,
each C at 48000. The owners are `0x6434c418` and `0x6434c450`. Both
**complete** Y+C spans in paused RAM0 match the concatenated original
files. The recorder hashes bounded chunks at the two fixed physical
addresses and discards the chunks.

| Kind | Step | SHA-256 of 48,000 Y bytes followed by 40,000 C bytes |
| --- | ---: | --- |
| `mov` | 1 | `b820638d61e87e92e290a83739b5e61e2023be71f8cacf5f8e0b00e5fe6ecdaa` |
| `mov` | 2 | `79807e4402daadfebe3d29cc8ff7fc6262e82a7a6c6b7d3b5795159d2621ba32` |
| `mov_4k` | 1 | `307d37f0178f1b56310957d688a7296baac15c2bad57cca5f845556ab0ff1d92` |
| `mov_4k` | 2 | `be7909bb63512f3d84b97a2401a0c27d56a24b124c717dd0bc20e87ea846acb7` |

### Four reads before publication

The separate `files` profile checks who filled these spans. In the 24p
trace the four calls to `0x63d3cbd8` from `0x6391ff0e` return 1, with
manager `0x6434c400` in r4 and indices 0 through 3 in r6. VD_Pre writes
zeros on lines 19562 and 19588. The kernel then calls `vfs_read`
(`0x601bef40`) from `sys_read` at `0x601bf0c4`. Its return site is
`0x601bf0c8`. The table pairs those two instruction probes by stack,
file pointer, destination and requested length.

| Plane | Call / return lines | User VA | RAM0 PA | Requested / returned bytes |
| --- | --- | --- | --- | ---: |
| Y1 | 19590 / 19597 | `0x0e318c00` | `0x11e28c00` | 48000 / 48000 |
| C1 | 19598 / 19605 | `0x0e324780` | `0x11e34780` | 40000 / 40000 |
| Y2 | 19607 / 19613 | `0x0e318400` | `0x11e3e400` | 48000 / 48000 |
| C2 | 19614 / 19621 | `0x0e323f80` | `0x11e49f80` | 40000 / 40000 |

The virtual ranges partly overlap. Only the physical addresses are
watch inputs. `file_read_actor` touches the first byte with a zero
at `0x6017bdb0`. The actual word stores at `0x602571f4/0x602571f8`
and `0x6025720c/0x60257210` in `__copy_to_user_std` cover the first
and last eight bytes of each file. The observer sees their VA and PA,
width and value within each call. Concatenating those edges in table
order gives 64 bytes. Their SHA-256 agrees with the extracted 4K files,
`b781b8cf76c6c78d619f89450a3a477a06512fa426429a00f5fe856260170ed4`.
The full-span digests above check the interiors separately.

The CPU store at `0x63940c32` installs the base at each owner +12.
On the next ready request the four entry results at `0x6391ff12`
are all 0. For each entry, `0x63d3cb34` reads the owner word and
adds the entry offset. The address and size stores at
`0x63d3cb3a/0x63d3cb40` match the four physical spans. The first
nonzero VD_Pre store is on line 19651. The first movie call follows
at line 20699. Its tap submissions on lines 20703 and 20711 use
`0x11e28c00` and 88000 on channels `0x34` and `0x37`.

The HD file control also returns all four lengths, with edge digest
`34b310c2f42b8f4be8a7d46e10cc9f4b985b8121781c57d1c79c88817253c401`.
It publishes on line 19186 and submits to `0x34` on line 19801. The
30p control reproduces the four 4K read lengths and edge digest. Its
first publication is on line 21820 and both submissions follow on
lines 22782 and 22790. These observations distinguish the file copy
from the later reads of the 16-byte address record.

The [E0604 size mirror](0604-av-cam-dcv-psf-spica-ram-addresses-and-prototypes.md)
at `0x6435fe90` can stay zero through a 4K submission. In these runs
the byte tested at `0x6398e964` has bit `0x10` clear and the byte at
`0x6398e96c` differs from 13. The branch to `0x6398e998` bypasses the
mirror stores. The four sizes are already in the request.

### Following a task

The applied descriptor starts at `0x6434cb50`. The update byte at
`0x64351965` (`frame+0xa61`) is 1 when `0x639286d0` supplies
`0x64350ea0` as the destination. At `0x638f707c` split 0 uses GOT
offset `0xff0`, split 2 uses `0x1944`. The callback word at
`0x64350ec4` is read by the ARM load at `0x63ab80c8` and written to
`0x6434cb74` by `0x63ab80cc` in the 92-byte copy called at `0x639233b2`.
The observed job store at `0x639233e6` writes 4 to `0x64351e64`.
A later sample with the update byte clear can still have this active
callback. The alternate calculation on the VD_Pre stack is separate.

The constructor loads the callback as part of the list at `0x638a8902`
and stores it at `task+0x10`. Enqueue at `0x63d208a6` supplies queue
`0x6434b9d4`. The dispatcher at `0x638a8a88` has the task in r7.
At `0x63d2040c` r3 is `0x63d26151`. At `0x63d26156` it is the active
Thumb callback and r0 is the task. The callback reads a zero vector
selector at parameter `+0xe94`, uses `0x6434ca54` and obtains
`0x64351898` from vector `+8`. The four loads at `0x6392d7b2`,
`0x6392d7bc`, `0x6392d7c2` and `0x6392d7c6` consume
`0x64351e44..0x64351e53`. Matching HS and VD_Pre copies alone would
not locate this source.

For the first submitting task slot in each `ram:off` run, the load at
`0x638f7a0e` agrees with the last observed store at `0x63928ae8` to
subobject `+0xb0` (`0x64351948`). It is 2 in HD and 4 at both 4K
rates. All three are nonzero and lead to byte 0 at `+0xe94`. This
field can change. Across stores with the frame word at `+0xa64`
equal to 31, the 24p trace includes 182 values of 2 and 14 of 4.
With that word equal to 19, the 30p trace has 204 values of 4.
At 30p with ×2, the first count is 2. That run has 13 values of 2
and 190 of 4 for the same tag. Neither the count nor a mode candidate
alone identifies a submitted task.

The 24p `ram:off` trace illustrates why a task address alone is insufficient.
Line 41938 enters `0x6392330c` from `0x639289b6` (LR `0x639289bb`).
The E3000002 fixture had reached the call at `0x63928994`.
Task `0x6431d7dc` returns 5 at line 42498. It is assigned again at
42660 with callback `0x63917085`, seen in RAM at `0x6431d7ec`.
From this **new** assignment the stages are 0, 1, 1, 1, 1, 2, 2,
with an enqueue before each. The last of these has parameter
`0x643401e8` and enters the movie routine at lines 43054 and 43101
with handles 1 and `0x10000001`. The dispatcher sees return 0 at
43146. No lifetime is inferred across reassignment.

The task profile ends each observed dispatch at `0x63d2044e`. It
counts only stage-2 attempts reaching the job-4 test at `0x63d3df58`.
The store at `0x638f4cf4` supplies the following resource outputs.
Indices are decimal, using base `0x6433dbd0` and stride `0x38`.

| Path | Resource indices in order | RC handles from parameter | SPICA handles from parameter | First image operand from caller SP |
| --- | --- | --- | --- | --- |
| HD | 11, 33, 16, 36, 20 | `+0xcfc` | `+0xe08` | `+0x4b0` |
| 4K | 11, 14, 33, 34, 16, 17, 36, 37, 20, 21 | `+0xcfc/+0xd00` | `+0xe08/+0xe0c` | `+0x594/+0x598` |

The counter store at `0x638f5392` targets `0x6435184c`. Its last
observed value F agrees with the callback load for every job-4
attempt in the table below. The share calls at
`0x6391513a` (HD) and `0x63918dd2` (4K) both supply key
`(F+1)<<8`. HD supplies unit `0x293`. In 4K the width comparison at
`0x63918daa` sees 3840 and chooses `0x2d8`. The packet gets opcode
12 at `0x63940432`, key at `0x63940446` and unit at `0x63940448`. The service
call at `0x635dd780` has LR `0x6394048d`. The observer matches the
packet pointer and stack through `0x635dd782`, `0x6394048c` and the
return to the movie task, all with r0 zero. Other calls through the
same service slot occur in between tasks.

The RC routine `0x6392d3e0` returns to `0x63915c4e` or `0x6391941c`.
The latter continuation can see both 0 and 1 in r0. The movie call
follows in either case. The return to `0x63915c72` or `0x63919438`
and the eventual scheduler result are zero on these accepted paths.
This covers the two gaps in E3000002 without changing diagnostic levels.

In the HD task run, 217 job-4 attempts include 145 admissions and
72 early requests. Resource 11 at `0x6433de38` admits 144 requests at
the lower bound. The first admission has no such comparison. For
example, at F=`0x2b9` task `0x6431d7dc` is admitted. On the same F,
task `0x6431d8dc` requests `0x2b900` against `0x2ba00` at
`0x638f3f00`. SyncGet returns 0 at `0x6391462e` and the task returns
5. At F=`0x2ba` the next admission goes to `0x6431d91c`. This same
one-step advance to a different task occurs after 71 early requests.
The last refusal is at the end of the observation. E3000002's N+1
experiment tested a chosen task in isolation. It did not predict
which task the guest would schedule next.

The split path has a different admission sequence. At `0x6391807c`,
parameter `+0x160` is 3 for 24p and 2 for 30p. In both cases the test
at `0x63918086` sees the word at `+0xd3c`. With zero the task returns
1. With one the call at `0x63918146` passes F in r2. A zero result at
`0x6391814e` leads to task return 5. A result of 1 in these runs leads
through both resource streams, DMM and RC to the two submissions.

At 24p lines 14328, 14448, 14533 and 14600 illustrate a split sequence.
Slot `0x6431d81c` is admitted at F=`0x2b6`. Slot `0x6431d7dc` is
early at the same F. Resource 11 compares `0x2b600` with `0x2b700`.
At F=`0x2b7` the gate at `+0xd3c` is zero. At F=`0x2b8` slot
`0x6431d89c` gets both stripes. The next admission after return 5
is at **F+2**, in a different slot, in 78 cases at 24p and 40 at 30p.
The last 24p refusal has no later admission in the trace. Where both
resource comparisons execute (54 admissions in each split run), the
requested start is `F<<8` against `(F-1)<<8` for both 11 and 14.
The end operands at `0x638f3f08` both equal `(F+1)<<8`.

| Task trace | Job-4 attempts | Early 1 | Early 5 | Through DMM and RC | Movie calls | RC r0 = 0 / 1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| HD | 217 | 0 | 72 | 145 | 145 | 0 / 145 |
| 4K 24p | 240 | 80 | 79 | 81 | 162 | 27 / 135 |
| 4K 30p | 203 | 81 | 40 | 82 | 164 | 27 / 137 |

These are attempts within a bounded interval. A task may reappear, and
the different numbers of attempts do not measure throughput.

## Which selector changes the programmed address?

At job 4, loads at `0x63d3df76/0x63d3df7c` supply the parameter words
at `+0xd04/+0xd08`. The stores at `0x63d3df7a/0x63d3df80` put the
numerator and denominator on the stack. The first four words of this
24-byte row reach `0x6434c868` at `0x63920ef6`. In the sweep traces
the reader checks those words against the new current row, with the
same task parameter, frame key, DMM request and RC continuation. A
split task stages one row before the two RC and movie calls.

### Where the parameter words come from

The parameter constructor at `0x638f79fc` has two potential sources.
At `0x638f84d4` it takes a byte from subobject `+0x686`, or
`0x64351f1e` with the primary vector. It extracts bits 2–6. Values
at most 15 are tested against mask `0xc400`.

* Fields 10, 14 and 15 select an indexed row. The getter
  `0x638fa358` returns `0x6434ba0c`. With row base from `+0x60`
  and index from `+0x68`, the guest adds `44 * index`. Loads at
  `0x638f8528/0x638f8536` fetch the two words at row `+0x1c/+0x20`.
  The stores at `0x638f852a/0x638f8538` supply the parameter.
* Other fields take `0x638f857c`. The immediate at `0x638f8596`
  supplies `65535` to both stores at `0x638f859a/0x638f859e`.

The first version of the observer tested whether this alone explained
the staged values. It **did not**. The instruction-only `origin24`
trial saw the literal writes at lines 19981–19982 and assignment at
19983 for parameter `0x64341090`. Line 20185 stages 16/16. That
52,633-event trace (SHA-256
`76c90e2e9947feedfbffd3958b7cf1f2b88488d5355f74b5539b47d3978495cd`)
is excluded from the full checks.

The `origin` profile adds 48 bytes of fixed CPU memory watches, the
two words in each of six parameter slots. These addresses came from
the three task traces. The parameters start at `0x643401e8` with
stride `0xea8`. The corresponding task slots start at `0x6431d7dc`
with stride `0x40`. Original assignments at `0x638a88f2` and later
copies have different writers. A check requiring an original assignment
in every destination slot also failed. The checker now follows both
source loads and destination stores of each actual copy back to the
original assignment. It matches values, widths, addresses and the
write preceding each individual read. QMP never follows a pointer
from the guest.

In `source24` at fixed ×2, the byte is `0x1c` and the field is 7.
Lines 17728 and 17730 show literal initializer stores. The task gets
parameter `0x643401e8` on line 17731. Later, `0x63904e52/0x63904e62`
write 32/16 at `0x64340eec/0x64340ef0` on lines 17879–17880.
The loads at `0x63d3df76/0x63d3df7c` take those new values at
17921 and 17923. The staging store follows on line 17925.

There is a second way to reach the staging store. On lines 18006–18009
the CPU copies this pair to `0x64342c3c/0x64342c40` in parameter
`0x64341f38`. The two load/store pairs are
`0x63d3b9f8/0x63d3b9fc` and `0x63d3ba00/0x63d3ba04`. At
F=`0x323` that slot stages 32/16 and the task returns 1. At
F=`0x324` the same slot stages the copied pair again and the task
submits both stripes.

### A late update can miss a copy

The same `source24` run shows the origin of one series of
`65535/65535` operands. The first assignment of this series to task
`0x6431d85c` uses parameter `0x64341f38`. It is a new lifetime of
that slot. Lines 25748–25754 show field 7, literal stores, and the
assignment. Reads at 26321 and 26323 take the literals. Both stripes
enter the movie routine at 26374 and 26389. The task returns 0 at
26416.

| F at admission | Parameter | Source of staged pair | Stage line |
| --- | --- | --- | ---: |
| `0x364` | `0x64341f38` | Initial writes 25751 and 25753 | 26325 |
| `0x366` | `0x643401e8` | Copied from `0x64341f38` at 26412–26415 | 26550 |
| `0x368` | `0x64342de0` | Copied from `0x643401e8` at 26653–26656 | 26779 |

The CPU writes 32/16 to the **original** slot on lines 26462–26463,
after the first copy. Reading that slot at its later value would lose
the origin of the next two accepted pairs. A third copy at 26883
reaches early returns 1 and 5. At F=`0x36a` an independently filled
slot already supplies 32/16. Across these four admitted frame keys
the current and retained integers on **each** stripe are 64/128,
64/64, 64/64 and 128/64. Both selectors return zero and both channels
receive `0x11e28c00` throughout. The new DFE handle 4 appears at
26760, after the first two admissions.

The distinction between initial and copied parameters matters even
when the values agree. For all 785 attempts in the three `origin:2x`
runs, the trace leads back to byte `0x1c`, field 7 and the literal
stores. The indexed alternative above is a static path. The table
counts copies **on the way to each admitted task**, including the
two HD tasks reached through more than one copy.

| Trace | Attempts | Admitted | Direct | One copy | Two copies | Three copies |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sourcehd` | 279 | 187 | 93 | 92 | 1 | 1 |
| `source24` | 267 | 91 | 87 | 3 | 1 | 0 |
| `source30` | 239 | 96 | 49 | 47 | 0 | 0 |

All 187 HD and 96 30p admissions in these runs trace back to a
32/16 update of the original slot. The counts describe these
observation intervals only.

### Following the update

The `refresh` profile enters `0x63904bf8` from the indirect call at
`0x63d3c264`. The caller passes a parameter pointer in r0. The helper
at `0x63d3c2c4` tests byte `+0xe70`. On the clear-byte path the
two words at `+0xe68/+0xe6c` enter `0x638f321c`. The return register
at `0x63904c10` controls the branch to the epilogue at `0x63905612`.

The first pilot (`refresh24`) identified `0x6435416c` in r5 at
the input loads, also the address returned by the getter at
`0x63921fbc`. It exposed an observer ambiguity. On lines 37800
and 37813 two calls to the helper use parameter `0x64343c88`.
Their SP and LR pairs are `0x6969fa58/0x63904c11` and
`0x6971fe58/0x63903a09`. The former belongs to this update.
The reader now checks the stack, parameter and continuation. A new
capture adds the two fixed source words to the CPU memory watches.
The pilot (52,210 events, SHA-256
`025e05b1e5298eb8590c4bcc8e66fa8769edd9c9981a09930612e9abd0106312`)
is excluded from the complete checks.

The repeat (`refresh24b`) follows the update through the following
operations between the two MOVIE presses.

1. The entry on line 33213 has r3=`0x63904bf9`, LR=`0x63d3c267`
   and parameter `0x643401e8` in r0 and r1. The byte is zero, the
   mask is `0x42408109`, and the helper returns 1.
2. The pointer from primary vector `+0x24` is `0x6435416c`. The two
   fixed CPU reads at `0x63904e3e/0x63904e56` take 32 and 16 from
   `0x64354280/0x64354284`, offsets `+0x114/+0x118` (lines 33222
   and 33225). The stores to parameter `+0xd04/+0xd08` are on lines
   33223 and 33226.
3. The getter at `0x63921f5c` returns the primary subobject
   `0x64351898`. Stores at `0x639051c6/0x639051d2` write the same
   pair to `0x64351f2c/0x64351f30`, offsets `+0x694/+0x698`
   (lines 33228 and 33230).

All 71 updates in that interval have matching input, parameter and
frame values. The mask values entering the check are `0x42408109`
four times, `0xc240250c` 66 times and `0x36c2736d0c` once. The
producer stores at `0x639350c0/0x639350c4` write the denominator 16
and numerator 32 at the fixed source addresses 68 times each. These
are separate counts. They do not imply one update per producer store.

Of the 67 admitted tasks whose job tests lie between presses, 63 use
values traced to 61 distinct updates. Four use the literal writes on
lines 39419–39420, at F=`0x34c`, `0x34e`, `0x350` and `0x352`.
The first copy is on lines 40172–40175. The update of the original
slot starts at 40242 and stores 32/16 at 40252 and 40255. The next
two copies on lines 40496 and 40734 propagate the earlier literals.
Resource `0x39` returns handle 4 at 40864. This is a second observation
of an update after the first copy. The causal relation to the DFE
reacquisition is open.

The 30p control (`refresh30`) has 42 updates between MOVIE presses.
All 72 admissions in that interval link to 36 distinct updates,
each used twice. This count uses the source **write lines** after
following copies. Equal operands alone would not distinguish any
two of the updates. For example, the stores at 39946 and 39949 in
parameter `0x64341090` supply F=`0x38e`. Both stripes submit at
40076 and 40090. At 40108–40111 the pair is copied to `0x64341f38`.
That parameter is staged at F=`0x38f` (early return) and again at
F=`0x390` (admitted). The 24p run above uses 59 updates once and
two twice. Reusing an input across admissions and submitting two
stripes within one admission are separate operations.

| Fixed ×2 trial | Producer stores per word | Completed updates | Admitted jobs | Distinct updates used | Used once / twice / four times | Jobs using literals |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| HD `refreshhdb` | 78 | 74 | 143 | 71 | 1 / 69 / 1 | 0 |
| 4K 24p `refresh24b` | 68 | 71 | 67 | 61 | 59 / 2 / 0 | 4 |
| 4K 30p `refresh30` | 44 | 42 | 72 | 36 | 0 / 36 / 0 | 0 |

This table uses the interval between MOVIE presses. Every measured
update reads 32/16 at `0x64354280/84` and stores those values in
both destinations. In HD the write at 34041 belongs to an update
that feeds four admissions at F=`0x31f` through `0x322` in slots
`0x6431d81c`, `0x6431d85c`, `0x6431d89c` and `0x6431d8dc`.
The original parameter and one, two and three successive copies
respectively lead to the same pair of source writes.

### A rejected task can stage a different ratio

The `tasks:sweep` run `dynhd` distinguishes the last staged row from
the last admitted row. The three stage-2 attempts below execute the
same parameter-to-manager copy. The first and third go through DMM
and RC. In the middle attempt resource 11 compares `0x40f00` against
`0x41000` at line 41717. SyncGet returns 0 and the dispatcher sees 5.

| Staging line | F | Task | Parameter | Staged n/d | Task result | Current / later integer | Tap start |
| ---: | --- | --- | --- | --- | ---: | --- | --- |
| 41631 | `0x40f` | `0x6431d81c` | `0x64341090` | 25/16 | 0 | 100 / 96 | `0x11e3e400` |
| 41715 | `0x40f` | `0x6431d7dc` | `0x643401e8` | 24/16 | 5 | early return | — |
| 41801 | `0x410` | `0x6431d91c` | `0x64344b30` | 25/16 | 0 | 100 / 100 | `0x11e3e400` |

The later return at line 41852 has r7=100 and r0=1. The rejected
row would give 96 and 0. The reciprocal case is at staging lines
46207, 46291 and 46377, with numerators 24, 25 and 24. The later
return at 46428 has r7=96 and r0=0. In this run 14 admissions had
a different integer staged by the immediately preceding rejected
attempt. In both directions of the threshold crossing the later
calculation used the previous admitted ratio. This also explains
why sampling just the staging store can misidentify the selected
input.

| Task sweep | Job 4 | Return 1 / 5 | Admitted | Movie calls | Rising and falling F | First / later index at the two crossings |
| --- | ---: | --- | ---: | ---: | --- | --- |
| `dynhd` | 427 | 0 / 142 | 285 | 285 | `0x40f`, `0x42f` | 1 / 0, 0 / 1 |
| `dyn24` | 379 | 130 / 119 | 130 | 260 | `0x3d4`, `0x3ee` | 0 / 0 on both stripes |
| `dyn30c` | 358 | 143 / 72 | 143 | 286 | `0x454`, `0x478` | 0 / 0 on both stripes |

The raw ratios also matter. In `dyn24` the guest stages
`65535/65535` on 18 attempts (eight admitted, eight returning 1,
two returning 5). At F=`0x3ee` the two parameter loads feed the
stores on lines 38234–38235. Both stripes return index 0 with current
integer 64 and retained integer 104. In `late24` both calls to the
integer helper also receive `65535/65535` on eight occasions each.
That input and `16/16` both give 64.

There are positive resource events during both groups of transient
values in `dyn24`. The stage stores span lines 33589–34571 and
38236–39212. Resource `0x39` returns new handles 4 and 5 on lines
34212–34214 and 38859–38861. The paused records before the Right
hold, after Right and after Left show handles 3, 4 and 5, with drive
4, mode 31 and 3840×2160 throughout those three samples. In
`late24` the guest obtains handle 4 at lines 9447–9449, during the
first group of such ratios and before the zoom controls. In
`cross241` all three checkpoint handles are 3. This establishes
coincidence in the traces. The cause of the transient inputs and
reacquisitions is open.

### Changing zoom during REC

For the paired `crosshd1` and `cross241` runs, the only changed panel
input in Movie1 is MENU versus Center at the highlighted 4K row.
`cross301` adds the six keys to choose 30p 100M. Enable Digital
Zoom, assign Zoom to Center in the stills Custom Key menu, return to P
and press MOVIE. The firmware shows REC. Press Center, hold Right past
the threshold, then Left back across it. Each press and release uses
QMP `input-send-event`. The current ratio only determines when the
host releases the direction key. It is never written by the host.
The samples after release have current ratios 26/16 and 22/16 in
all three `flow` sweeps. At 22/16 the HD screen shows ×1.4 and the 24p screen
shows ×1.3. The table uses the guest's operands, including the intervening
24/16 and 25/16.

The native calculation takes `uint16(uint32(n << 6) / d)` for the
observed nonzero denominators. In HD the latched word at
`0x6435190c` is 0. The comparison at `0x6398e890` uses byte
`0x6441f928 = 96`. At equality the result is 0. In 4K the word is 4
and execution takes the immediate-zero branch at `0x6398e89a`, even
above the threshold. This tests the movie selector, independently of
the floating-point diagnostic in [E1816](1816-avcam-spica-zoom-and-noise-reports.md).

| Run and frame key | Current n/d | Retained n/d | Integer inputs | First / later indices | Address written |
| --- | --- | --- | --- | --- | --- |
| HD `0x425` | 25/16 | 24/16 | 100, 96 | 1 / 0 | `0x11e3e400` |
| HD `0x445` | 24/16 | 25/16 | 96, 100 | 0 / 1 | `0x11e28c00` |
| 4K 24p `0x402`, both stripes | 25/16 | 24/16 | 100, 96 | 0 / 0 | `0x11e28c00` |
| 4K 24p `0x424`, both stripes | 24/16 | 25/16 | 96, 100 | 0 / 0 | `0x11e28c00` |
| 4K 30p `0x432`, both stripes | 25/16 | 24/16 | 100, 96 | 0 / 0 | `0x11e28c00` |
| 4K 30p `0x45a`, both stripes | 24/16 | 25/16 | 96, 100 | 0 / 0 | `0x11e28c00` |

The HD rows reproduce both directions of E3000002's ratio controls during
one uninterrupted run. They use 25/16 above threshold, where that fixture
used 97/64. For HD key `0x425` the first key store is line 53654 of the
HD sweep trace. For `0x445` it is line 57334. The following steps
occur within each call.

1. At `0x63d3cd9a` the old key differs from F. The shift at `0x63d3cdda`
   moves the previous 24-byte row from `0x6434c880` to `0x6434c898`.
   The store at `0x63d3cdea` installs the row from `0x6434c868`.
   The second stripe in 4K repeats F and preserves the retained row.
2. The call at `0x6398ef36` returns the **current** index at
   `0x6398ef3a`. The word pair loaded at `0x63a1a154/0x63a1a158`
   is at `control+0x98+8*index`. The control bases are `0x64393a20`
   and `0x64393ad4`. At `0x63d709c4` r2/r3 carry the selected pair.
3. The tap submission at `0x63a1b2fa` supplies channel `0x34` or
   `0x37`. The stores at `0x639afa78/0x639afa88/0x639afa8c` write
   88000, the selected address, and 2 at channel offsets `+0x24`,
   `+0x20`, `+0`. The bases are `0xf3811300` and `0xf3911300`.
   The guest's own load at `0x639afa8e` reads back 2.
   The inner return at `0x63a1b2fe` is zero.
4. The next key check sees F again. The retained row comes from
   `0x63920fd0`. When admitted, the call at `0x6398f0f0` returns
   the **later** index at `0x6398f0f4`. Looking only here would reverse
   both HD choices in the table.
5. The tap enable store at `0x639afc3c` writes 3. The following
   guest load at `0x639afc40` reads back 3. At `0x63d70b84` the
   corresponding core receives 1 at `+0x20`. Core bases are
   `0xf3810000` and `0xf3910000`. The reader requires
   the tap stores and inner result, given [E3000001's rejection
   controls](3000001-spica-movie-tap-aif.md#failure-controls).

There is a positive control for channel identity in every sweep call.
The adjacent blocks at core offsets `+0x1200/+0x1280` get address
`0xff000000` and lengths equal to twice the width times the height.
These are `0x3f4800` in HD and `0x82c800` per 4K stripe. Their enable
IDs are `0x33/0x35` on the first core and `0x36/0x38` on the second.
Only the tap block at `+0x1300` gets `0x157c0` and one of the two
RAM addresses. No interpretation of the image address as a physical
buffer is required.

### Why the second call can be absent

A separate tag from `parameter+0x1a0` arrives in r2 at `0x6392d868`.
The helper at `0x63d3ce02` uses `0x6434c8b4`, just after the frame
key. The loader sets byte `+9` to 1 at `0x63920cb4` on empty responses
and on the first successful one. In the first movie call the helper
stores the incoming tag at `+4` (`0x63d3ce14`) and returns 1. Later
comparisons at `0x63d3ce20` with that saved tag also return 1 on a
match. The result at `0x63920fec` reaches r8 at `0x6392d894`.

In the HD sweep the first four F values (899–902) all carry tag 895.
In the 24p sweep F=874 and 876 each carry tag 869 twice. At 30p
F=918 and 920 each carry 913 twice. The explicit
`0x6392d89a` leg bypasses the later calculation. A changed tag takes
`0x6392d8e4` into the second calculation. Both legs occur **after**
the tap address store. These are positive branch observations. Counts
of missing selector hits alone would not identify the predicate.

| Zoom sweep | Frame keys | Tap submissions 0x34 / 0x37 | Index 0 / 1 at first site | Later calls | Different indices |
| --- | ---: | ---: | ---: | ---: | ---: |
| HD | 295 | 295 / 0 | 263 / 32 | 291 | 2 |
| 4K 24p | 141 | 141 / 141 | 282 / 0 | 278 | 0 |
| 4K 30p | 148 | 148 / 148 | 296 / 0 | 292 | 0 |

These are complete calls in the captured interval, including transitions
after the stop request. All six threshold crossings in the three runs
occurred between the two MOVIE presses. Key numbers are local to a run.
The host did not verify file closure, encoded pictures or a frame rate.

### Holding the same input above the threshold

The `flow:2x` controls set Digital Zoom, use the Zoom item to choose ×2
before MOVIE and leave Center unassigned to Zoom. The preview has job
7 and callback `0x638ff565`. The movie has job 4. With the same menu
setting, the REC overlay shows a `C` beside ×2.0 in HD and a `D`
beside ×2.0 at both 4K rates. In these three `flow:2x` controls
the division operands are 32 and 16 at every selector call, giving
128. No conclusion
about the underlying image processing follows from the two icons.

| Mode | First calls / index | Later calls / index | Address at tap channel |
| --- | --- | --- | --- |
| HD | 162 / 1 | 160 / 1 | `0x11e3e400` at `0x34` |
| 4K 24p | 144 / 0 | 140 / 0 | `0x11e28c00` at `0x34` and `0x37` |
| 4K 30p | 160 / 0 | 156 / 0 | `0x11e28c00` at `0x34` and `0x37` |

Both pairs still match the files at the paused recording checkpoints.
The first pair is selected in 4K even with the second pair populated.

The separate `ram:2x` controls check the exact CPU load addresses.
All 195 HD calls read the selected pair at `0x64393ac0/0x64393ac4`
via `0x63a1a154/0x63a1a158`. Without zoom all 190 HD calls read
`0x64393ab8/0x64393abc`. At 4K 24p the two address slots are
`0x64393ab8` and `0x64393b6c`, with 89 reads each. At 30p
there are 96 reads at each of those same slots. In each case
the length comes from the adjacent word.

In `ram242`, four keys also illustrate why a fixed panel setting does
not imply a constant raw ratio. The paused checks still show 32/16.
For F=`0x39e`, `0x3a0`, `0x3a2` and `0x3a4`, the current row
contains `65535/65535` on both stripes. At the first key the store
at `0x63d3cdea` is on line 58994 and the current helper takes that
pair on line 58998. The later helper still has 32/16 at 59018.
Resource `0x39` returns handle 4 at lines 59731–59733. At F=`0x3a6`
the current input is 32/16 and the retained one is `65535/65535`
(60026 and 60046). No Zoom button is held during this interval.

### What the later result does

A separate sweep (`latehd`) follows both decisions into the SPICA
core. Frame keys here belong to this new boot. The first result is
already reflected in bit 0 of the store to core `+0x38` at
`0x63d70b3c`, before submission. The observed word is 0 or `0x101`
in this run. [E3000001](3000001-spica-movie-tap-aif.md) also tested
bit 8 separately by changing its inputs in a fixture.

The later result goes into r8 at `0x6398f0fa`. In HD with r4 equal
to 0, the calls at `0x6398f1e4` and `0x6398f2c0` receive table
addresses `0x64420b2e/0x64420b8e` for index 0 and
`0x64420bee/0x64420c4e` for index 1. The test at `0x6398f33c`
chooses the next pair of code paths. The corresponding first table
addresses passed to `0x6396cd60` are `0x6441fe0e/0x6441fe3e`
or `0x644200ae/0x644200de`. The two sets are parts of the
`0x6441f928` parameter table, separate from the Y+C files.

Let S be the stack pointer at `0x6392d7b2`. The guest builds the
output at S+`0x80`. At `0x6392da0a` it passes S+`0x0c` to
`0x63a19b98`. At `0x63a1bc32` the word at argument `+0x70` is 1.
The loop loads from argument `+0x74` and writes 32 consecutive
words at core `+0x200..+0x27c` via `0x63a1bc4a`. The reader checks
the incremented source, destination and index at every store. Ten
halfwords produced on the selected path match the corresponding
parts of the core stores. On the initial tag bypass the word at
`+0x70` is 0. The explicit stores at `0x63a1bc58..0x63a1bc6c`
write 1 to core `+0x204/+0x244` and 0 to `+0x208/+0x248`.

| HD key | Current / retained numerator over 16 | Indices | AIF start | Core `+0x38` | Core `+0x208` / `+0x248` |
| --- | --- | --- | --- | --- | --- |
| `0x444` | 24 / 24 | 0 / 0 | `0x11e28c00` | 0 | 10 / 10 |
| `0x445` | 25 / 24 | 1 / 0 | `0x11e3e400` | `0x101` | 10 / 10 |
| `0x446` | 25 / 25 | 1 / 1 | `0x11e3e400` | `0x101` | 11 / 11 |
| `0x464` | 25 / 25 | 1 / 1 | `0x11e3e400` | `0x101` | 11 / 11 |
| `0x465` | 24 / 25 | 0 / 1 | `0x11e28c00` | 0 | 11 / 11 |
| `0x466` | 24 / 24 | 0 / 0 | `0x11e28c00` | 0 | 10 / 10 |

Across 295 complete blocks in this run only the two words at
`+0x208/+0x248` varied. The other two calls took the bypass.
The second selector changes table addresses. The retained ratio
also enters the calculation directly, so the 10 to 11 change cannot
be attributed to the selector bit alone.

At 4K 24p and 30p (`late24`, `late30`), r4 is 1 and the second result stays 0.
The first two table operands are `0x64420b34/0x64420b94` and the
next two are `0x6441fe11/0x6441fe41`. All 262 calls at 24p and 308
at 30p write zero to core `+0x38`. There are 258 and 304 complete
blocks respectively, with four initial bypasses per run. With the
index fixed, the two words still vary with the retained integer input.
Both stripes have the same values in these runs.

| Retained input | 64 | 68 | 72 | 76 | 80 | 84 | 88 | 92 | 96 | 100 | 104 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| HD, each of `+0x208/+0x248` | 0 | 1 | 3 | 4 | 6 | 7 | 9 | 10 | 10 | 11 | 11 |
| 4K 24p and 30p, each of `+0x208/+0x248` | 0 | 6 | 12 | 19 | 25 | 32 | 38 | 42 | 42 | 42 | 42 |

These are shared inputs in three independent sweeps. At 24p this
run reached 27/16 before release, giving 108 and two values of 42.
The table describes operand values at store instructions. It measures no
change to image pixels.

### The ratio and index do not determine the whole block

The fixed ×2 `late` control at 24p (`high24`) gives a counterexample
to extrapolating the previous table. With retained integer 128 and
index 0, the words at `+0x208/+0x248` can be 27 or 54. For example,
at F=`0x3f0` and `0x3fa` both current and retained ratios are 32/16.
Both frames submit the first pair and write zero to `+0x38`.
The first core's two block stores are 27 at lines 7957 and 7973,
then 54 at 8825 and 8841.

Another operand differs. The halfword loaded from parameter `+0xd6c`
at `0x63d3df6e` is staged at row offset 8. The caller takes this
halfword from the retained row at `0x6392d878` and stores r9 at
`0x6392d8d8`. The later routine reads it at argument `+0x14`
(`0x6398f09c`, `0x6398f1be`, `0x6398f29a`). For the 132 later
calls at integer 128 in `high24`, all ten with `0x700` have 27 in
both words and all 122 with `0x600` have 54. The other eight later
calls receive `65535/65535` and have zero in both words. These are
observations of covarying inputs. The effect of that halfword alone
has not been isolated.

The HD ×2 control (`highhd`) writes `0x101` at `+0x38` on all
155 calls. All 151 later calls have integer 128 and index 1. Both
words are zero on five calls with halfword `0x700` and 12 on 146
calls with `0x600`. Thus the same limitation applies on the HD path.
In the 30p ×2 control (`high30b`), all 146 calls write zero to
`+0x38`. All 144 later calls have integer 128, halfword `0x600`,
index 0 and value 54 at both offsets.

## Boundaries of the observation

The memory watches cover CPU accesses. For the 16-byte VD_Pre snapshot
they include access starts in `[0x04355f14,0x04355f34)`, with a 16-byte
leading margin. The reader tests overlap by width and sums coalesced
repeats. A four-byte load at `0x639699f6` from `0x64355f20` ends exactly
where the tap record begins. No overlapping reader was identified in the
reported runs. Other workers and other modes remain open.

| RAM trace | First movie update BL | First task / parameter | Movie reads at `0x6392d7b2` | Snapshot stores per word / nonzero | DCV loads / nonzero |
| --- | --- | --- | ---: | ---: | ---: |
| HD, off | `0x63928994` | `0x6431d7dc / 0x643401e8` | 190 | 820 / 202 | 662 / 201 |
| 4K 24p, off | `0x639289b6` | `0x6431d7dc / 0x643401e8` | 180 | 953 / 202 | 790 / 202 |
| 4K 30p, off | `0x639289b6` | `0x6431d81c / 0x64341090` | 184 | 1009 / 205 | 850 / 205 |
| HD, ×2 | `0x63928994` | `0x6431d81c / 0x64341090` | 195 | 955 / 206 | 797 / 206 |
| 4K 24p, ×2 | `0x639289b6` | `0x6431d81c / 0x64341090` | 178 | 959 / 204 | 792 / 204 |
| 4K 30p, ×2 | `0x639289b6` | `0x6431d7dc / 0x643401e8` | 192 | 1073 / 204 | 904 / 204 |

At `0x63d3d5dc` all four snapshot words have equal write counts,
5,769 per word across the six runs, including 1,223 nonzero.
Each nonzero word matches the corresponding primary word.
There is a second destination. In the unzoomed HD trace the first primary
word is read 1,639 times by `0x63d3d5da`, with 820 first-word stores
to the snapshot and 819 to the HS copy at `0x6434dce4`. The two
unzoomed 4K traces give 1,906 (953 + 953) and 2,017 (1,009 + 1,008).
The nonzero DCV value was `0xfe0f5e00`. Another near hit,
`0x6398e9fc`, reads `0x64355f18`. All 1,119 movie calls above loaded
the four primary words, wrote them to the selected control with
`0x63a19e94..0x63a19ea0`, then loaded its first two words.
The RAM observer also matched both key checks, the shift on a changed
key, the two current words and the retained pair of ratio words.

There is a separate model limitation. In the board source used here,
`sony_a6400_create_liveview_pipeline` gives the AIF groups at
`0xf3811000/0xf3911000` three channels each. The tap register block
is group channel 2. In `hw/misc/cxd90045_cam.c`, the change from 2
to 3 in `aif_write` sets the pending bit `0x100` and calls
`aif_schedule`. That group uses a virtual 2 ms timer when ready.
`aif_find_dram_read_ch` requires `ctrl & 0x800` and a line size of
4 through 32768 for its general read path. The alternatives are for
two- and four-channel groups. Control 3 and length 88000 fail both
general tests. The separate core write at `+0x20` schedules
`f381_done_cb` 200 virtual microseconds later. These are source
properties. No timer expiry, interrupt or coefficient transfer is
inferred from a successful guest submission. The virtual live-view
bars and codec HLE supply no test of physical scaling, quality,
sensor timing or delivered video.

## Inputs and setup

Run from the research root. The [QMP harness](../../tools/research/spica_qemu_capture.py)
uses the pinned in-tree launcher, the existing
[WBI media environment](../../tools/research/qemu_wbi_media_flows.py),
the packaged UC2 preset, powered sub-micro frames, no lens, HDMI unplugged,
a fresh sparse 4 GiB FAT32 U3 card and a new qcow2 overlay per process.
The 3,772-byte logger comes from the same package's WBI. The launcher
adds it to the private overlay. The guest makes all settings changes.
There is no physical camera, USB, guest shell, debugger, force option,
preset edit, guest patch or network connection.

The research baseline for the launcher, WBI session and plugin source
is `98d4f1ffba110eb09326331d603220b8ddc37948`.

The board is QEMU 11.1.3 `005c61c0ef6f6ae615283440b4bb7be51b2c6ddd`.
All 35 overlay files in the prepared source tree match this repository's
historical `emulators/qemu-a6400/qemu-overlay` at
`cb779d1b06603aab017416912242ad22398d11d9`. Its patch matches the 11-file
diff apart from the Git index line for `hw/arm/Kconfig`. This is a source
comparison against the existing build tree. The configuration used
`--target-list=arm-softmmu --enable-plugins --disable-werror --disable-docs --disable-sdl --disable-cocoa`.
Build targets are `qemu-system-arm`, `qemu-img` and `qemu-io`. The WBI
environment adds `-icount shift=0,sleep=on`. The harness adds
`-net none -global cxd90045-campig.iif1-model=on`
([the IIF1 one-shot model](0817-qemu-iif1-sgc-run-bit-unblocks-4k-movie-start.md)).
It never enables an execution log or follows an unverified guest pointer.

| Input | SHA-256 |
| --- | --- |
| ORIL, 16,674,456 bytes at `0x635c6000` | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `vmlinux.bin` and `nflasha3-Image`, 4,085,888 bytes at `0x60108000` | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| Rebuilt read-only av-cam SQLite index, discovery only | `04a002dc1ed5d249cc9e4e576a0cac8900c4f11c112c29496ea021a4427ac362` |
| `nflasha5` | `19a702b030306a32f4287131da314e5c89d66163997f0f9a23b0967981b0001b` |
| Packaged manifest, 77 inputs and 8 outputs | `bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148` |
| WBI logger | `a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44` |
| Initial sparse card | `8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2` |
| QEMU executable, macOS arm64 | `0d749026d3f13fc131bb69837eb2df2f488a403e19bf13df558bfba02c66d441` |
| Parameterized `tcg_trace.c` v7 | `3798d07451d23dd295f162db94b97f211373290871a92cfaadb2e79543f2cc51` |
| Built plugin | `e9cddff7f9f5b407a5d4d1b463ff1aea7156681dbc10abe5d822d36132dc4075` |

Both independent extractions matched all 77 manifest input identities.
The harness checks all eight boot outputs and the input files before and
after each successful capture. It compares four bytes at each probed
guest PC against the original ORIL or kernel after startup. For an independent
decode, sort the unique PCs in [sites.tsv](../../tools/native/spica-wbi/sites.tsv).
Decode at file offset `PC-0x635c6000` as little-endian Thumb using
Capstone 5.0.9 and LLVM 21.0.0 (`thumbv7-none-eabi`).
All 114 widths agreed. SHA-256 of ASCII lines
`"%08x:%d\n" % (pc, width_in_bytes)` was
`cc7ca960225d70b325f97400d18a2e1a0d46a55e1ad44679541398d0324d34d8`.
Repeat with [files.tsv](../../tools/native/spica-wbi/files.tsv), its 21
Thumb sites and two kernel ARM sites (offset `PC-0x60108000`,
`armv7-none-eabi`). The 23 widths agreed, with SHA-256
`2406fa92db70c9a1f6eadeed3fb3a3b4a8d9e10ebb81aa13c510605c86bfa138`.
The 64 Thumb sites in [late.tsv](../../tools/native/spica-wbi/late.tsv)
also agreed, with SHA-256
`3d9975075e9e3588f7b71c27948016ca02df9bd1fb14f24aebf63e60077e3096`.
The 64 Thumb sites in [origin.tsv](../../tools/native/spica-wbi/origin.tsv)
gave `d7a122bc0fb9b5ce5f3d2d9959b0a938b1ded4d417113a5b97a01bdefa42bb41`.
The 64 Thumb sites in [refresh.tsv](../../tools/native/spica-wbi/refresh.tsv)
gave `0f05f08b0f1e65a0bd6f4ae745d319975666b771d47e8145ffbbd81baf7581dc`.
The kernel function names come from the packaged image's symbol table
via [decode_kernel_kallsyms](../../tools/research/decode_kernel_kallsyms.py).

Use `probe_hit.va` as the instruction address. The reported PC register
can lag inside a translation block. The board source's
`accel/tcg/plugin-gen.c:gen_cpu_index` retains the single-threaded TCG
label issue described in [E9613](9613-a6700-resume-determinism-fixed-by-run-time-plugin-vcpu-index-and-rr-cursor-in-vmstate.md).
Register and memory accessors in `plugins/api.c` and `plugins/api-system.c`
use `current_cpu`. The checker correlates call sites, stack operands,
task pointers and continuations. It does not assign work to a physical
core or infer a global order from the per-label buffered memory callbacks.

### Reproduction

Set `UPDATER` to the extracted `firmware.tar_unpacked` directory, `QEMU`
to the prepared source tree above and `DATA` to the directory containing
the packaged manifest. To prepare the latter on a new host use
`python -m tools.research.qemu_packaged_inputs "$UPDATER" "$DATA"` with
dosfstools and mtools. Preserve the input timestamps. A different manifest
is rejected. Use paths without spaces or commas. The recorded environment
used Python 3.15.2 with the pinned packages, stable Rust 1.100.0 and
macOS arm64. Use the same QEMU headers when building the plugin.
The optional `--plugin` takes the exact binary above. Omit it to build
a new one with pkg-config and GLib. The three `late` sweeps used this
automatic build with GLib 2.90.2. The macOS build embeds its output name.

```sh
set -eu
umask 077
export ALPHAPRISM_EMULATORS="$PWD"
crate=tools/native/spica-wbi
cargo build --release --locked --manifest-path "$crate/Cargo.toml"
cargo test --locked --manifest-path "$crate/Cargo.toml"
python -m unittest -q tests.test_spica_qemu_capture
mkdir -p artifacts/analysis
work=$(mktemp -d "$PWD/artifacts/analysis/spica.XXXXXXXX")
for mode in hd 4k24 4k30; do
    for test in plain:off files:off tasks:off ram:off ram:2x origin:2x refresh:2x \
                flow:2x flow:sweep late:2x late:sweep tasks:sweep; do
        run="$work/$mode-${test%:*}-${test#*:}"
        python -m tools.research.spica_qemu_capture --updater "$UPDATER" \
          --data-dir "$DATA" --qemu-dir "$QEMU" --out "$run" \
          --mode "$mode" --profile "${test%:*}" --zoom "${test#*:}"
        "$crate/target/release/spica-wbi" "$run"
    done
done
```

[Reader and capture options](../../tools/native/spica-wbi/README.md).
The recorder retains the head-0 screens, PPM digests, key edges, trace
offsets and RAM fields. It waits for the original sequencer to reach
step 42. Every observed profile has at most 64 PC sites, ring off and a
hard 85,000-event ceiling. The wall limits are 370 seconds for register
or plain runs and 960 seconds with RAM callbacks. The slower RAM profile
uses bounded waits on the frame count to pace the keys. Each process
quits via QMP and the temporary card, overlay and staging area are
discarded. Every run starts again from the package.

The profiles are separate full-system executions. The file profile checks
the four reads, CPU copies and first publication. The task profile checks
dispatch through DMM, RC, submission and return on the same invocation.
The RAM profile checks the actual word loads and stores. The flow profile
checks both selector inputs and the hardware-facing writes and readbacks.
The late profile follows the later choice into the core register block.
The origin and refresh profiles add parameter memory watches to
the task checks, with different sets of instruction probes.
A plain run has no instruction or memory plugin. It still includes the
paused QMP samples. All three plain runs showed the guest's red REC
label with the requested format, rate and bitrate. The background
varied between solid green and bars. Only the original overlay and
the measured state are used here. Review the PNGs as well as the machine
checks.

### Reading the receipts

The reported matrix comprises 36 fresh boots, 12 per setting. Three
plain controls ran without a plugin. The other 33 traces contain
1,639,220 selected instruction and memory events in total, at most
73,641 per capture. All 705 retained PNGs reproduce their PPM hashes.
All 195 menu checkpoints match the final checks. The eight trials
discussed separately below and in the two input sections are excluded.

The [capture ledger](3000003-spica-scheduled-movie-taps/captures.csv) records the
schema, mode, profile, zoom, MOVIE press times, line boundaries and
SHA-256 digests of the local receipts, traces and plugins. The line
references in this note are one-based in the corresponding trace,
including memory events. Each time is a host monotonic offset in
seconds from the start of observation. The adjacent line count comes
from the complete lines present in the file before that key-down
command. These are host observations around QMP calls. They do not
give the guest's button interrupt time.

Counts, task slots, user VAs, wall times and raw hashes can change
across boots. Compare the sequence and operands with the
[reader](../../tools/native/spica-wbi/README.md). For an original
capture, hash `capture.json` and `trace.jsonl` directly. Each PNG's
PPM identity can also be checked by hashing the ASCII header
`P6\n640 480\n255\n` followed by its decoded RGB bytes in row order.
The images, traces, firmware and guest storage stay outside Git.

### Replication on a second board build

The [four later controls](3000003-spica-scheduled-movie-taps/holdout.csv)
are independent of the 36-run matrix. A clean release build of the reader
at `8a7e42ec2` first reproduced all 36 reports in reverse capture order.
The local wrapper's case names and capture hashes matched the ledger.
Decoded RGB data for all 705 original screenshots matched the PPM digests.

The four new boots used the same packaged inputs, the second extraction
of the updater, the auto-built observer and QEMU 11.1.3 at the same
upstream commit, rebuilt with overlay tree
`65835897baaf27ed94adb1128432a8f8de601acd` from research revision
`c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`. Its executable SHA-256 was
`98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50`.
Use the reproduction loop above with `flow:sweep` at each setting, then
`ram:off` at 4K 24p. The reader JSON hash includes its final LF.
The four runs contain 261,976 additional events and 97 checked screens.

| Mode / profile | Frame keys | Channel 0x34 / 0x37 | First pair / second pair |
| --- | ---: | ---: | ---: |
| HD, sweep | 267 | 267 / 0 | 239 / 28 |
| 4K 24p, sweep | 124 | 124 / 124 | 248 / 0 |
| 4K 30p, sweep | 141 | 141 / 141 | 282 / 0 |
| 4K 24p, RAM | 94 | 94 / 94 | 188 / 0 |

At HD keys 1,077 and 1,105 the selector pairs were again 1/0 and 0/1
at the 24/16 to 25/16 crossing and its reverse. Both stripes gave 0/0
at 4K keys 1,270 and 1,302 (24p), and 1,038 and 1,074 (30p). The RAM
control saw 659 reads of the neighboring DCV field and 815 first-word
stores to the snapshot, including 205 nonzero stores per word. It found
no overlapping CPU read of the snapshot in the observed interval.

The RAM observer slows execution. The initial recorder could exhaust a
key pacing wait without recording how many frames elapsed. The current
recorder stops on expiry or a reversed frame counter. A first strict
24p attempt reached only four of five requested intervals in five seconds
on the first MENU key-down. Its excluded 14,832-line trace has SHA-256
`71488f4e770a1b7277205218034c13a1bd380dc8833bd37811f0736ba7ac5d8b`.
Using the same 15-second ceiling as key-up preserved the five-interval
requirement and the overall run limit. The new RAM control passed it.
Earlier observations establish the recorded guest state at the checked
boundaries. They cannot establish that every host pacing wait reached
its intended number of frames. A concurrent launch refused by the
per-checkout lock supplied no guest observation.

### Excluded attempts

In addition to the limited [constructor](#where-the-parameter-words-come-from)
and [update](#following-the-update) pilots, the ledger excludes these
six attempts.

The two capped exploratory traces used an extra RAM watch on a
frequently accessed state word or longer waits in the Custom Key
menu. The reported runs keep the same ceiling, observe the count
at specific instructions and reduce the waits during assignment.

| Attempt | Events | Reason | SHA-256 of original JSONL |
| --- | ---: | --- | --- |
| `ram24a` | 85000 | RAM watch reached cap | `aeb11b5418bab0d2487d92a3b85993a6f56ecaea08aa9a36cd63cbefde06ca9b` |
| `sweephd` | 85000 | Longer menu traversal reached cap | `51c4c52c36ce3db74cb64490da9a5f7bf0bc163410d6d3d5dba116a70cc518dc` |
| `dyn30` | 50232 | Zoom timeout | `b061e987ad0e97c93a147298b5af119a0e38d44b877fef96b3bf849b800004b1` |
| `dyn30b` | 55781 | Cut during final dispatch | `7641568af31248ce16cafd11c5a1992478b9098ba24b28dc068798627c714bfd` |
| `refreshhd` | 36776 | Unrecognized ×2 preview background | `572c65d5cfc4df27f61d46c3749021d8ff18933dc8f19950fbe339eb22a1feca` |
| `high30` | 20030 | Cut before the first stripe returned | `d41e79aa39175ad447ed9755ca987a59d139bfdb00f039de72064ab0c85fc65a` |

An initial `tasks:sweep` run at 30p (`dyn30`) timed out at the
Right hold. The screen at step 11 showed page 4/9, Shutter/SteadyShot,
instead of the Zoom page 5/9. The capture now waits longer around the Movie1
transition and checks the guest-rendered menu before the next key
group, including the Zoom page and Center assignment. The new checks
also distinguish the saved screen from every successful navigation.

The next attempt (`dyn30b`) reached the second movie return but the
last job had no dispatcher return before shutdown. The reader rejected
the entire capture. For `tasks` the harness now pauses at shutdown and
checks the final v7 instruction markers. If the last job is still open,
it resumes for 35 ms at a time, with 24 checks at most. The reader
still requires the full dispatch. No trace is trimmed or extended
after exit. A fresh run `dyn30c` passed the menu checks and the
complete reader, including the last dispatch.

The `refreshhd` attempt stopped before MOVIE. The ×2.0 step screen
appeared on black instead of bars. Both RGB images have the same
1,002 orange pixels, using `R > 155`, `R-G > 40`, `G-B > 45` and
`B < 100`. SHA-256 of one byte per pixel (0 or 1, row order) is
`531ba88d524d36ec23749bdd0e3682c71960da76a0ac6f22f75798e82e655fa0`.
The ×1.0 screen on black has 786 such pixels. The capture now accepts
the two exact ×2 PPM hashes in `ZOOM_2X`. The reader checks the same
hashes and requires 32/16 in recording RAM.
The fresh HD run `refreshhdb` passed both checks.

The `high30` capture ended at the kick of the first stripe of
the final pair. There were 135 movie entries but only 134 returns.
The shutdown check now waits for the matching single or final split
return in `flow`, `ram` and `late`, using the same bound as the
dispatcher check. The reader independently checks the stripe order
and frame keys. In a separate fresh boot `high30b` passed with 73
submissions per stripe. The final pause checks accept all 30 relevant
ledger traces and reject the two incomplete tails.
