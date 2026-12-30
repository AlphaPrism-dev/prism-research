# E1300026 — The original VPH service reads five times before restoring preview

2026-12-27. ILCE-6400 2.00 updater. CPU replay, an empty qtest board and
separate full-system emulator observations. No physical camera.

**The service tests two different loads.** On branch 23 it uses bits
11–8 of the third status word and bits 2–0 of the fifth. Stable status
`0x907` works. In a deliberately split read experiment the service
restored preview even though none of the five words contained that pair.
The full-system traces below test what happened with the emulator clock.
The split experiment tests what the instructions allow.

This extends [E6400008](https://github.com/AlphaPrism-dev/prism-research/blob/00adccd6238a6719983bffd42754fa5e6c864926/docs/evidence/6400008-vph-return-to-preview.md)
with a [standalone ARM replay](../../tools/research/avcam_vph_transition.py).
It runs the request writer and the display manager with every called
instruction intact. The verifier can feed the original loads from five
explicit values, an instrumented run, or a separately pinned QEMU device.

## What changes during the handoff

The writer starts at `0x63a32d4c`. It copies the word at r0 to
`0x6439ced8` and sets the byte at `0x6439ced4`. Its caller returns to
`0x63a28bc6` in the observed full-system sequence. The service begins
at **`0x63a33c10`**, two bytes before the indexed push at
`0x63a33c12`. The initial literal load matters. The service reads the
busy byte at `0x64496026`. When clear, it copies the pending command
to `0x6439cecc` and clears the pending byte. During a transition the
busy path leaves the pending slot alone.

The harness starts from selected preview fields observed in the x1-24
and x4-none cuts of E6400008. The control words at
`0x6439ce00 + {80,88,90,98,9c,cc,d4,d8,dc}` (offsets in hex) are
`1,4,0,1,4,4,0,4,0`. Bytes +25 and +26 at `0x64496000` start clear.
Bytes +44 and +45 start at 2. The state pages at `0x6439c000` through
`0x6439efff` and `0x64496000` use the updater contents elsewhere,
apart from the side flag below. These are selected inputs to a function,
not a saved process. A private entry frame supplies the argument and
return address. The instruction budget is 12,000 per call. Code and
tables stay read-only. Only the four state pages, stack/argument range
and VPH register page are writable.

| Original operation | Output at 0x6439ce88 | Target at 0x6439ce9c | Busy bytes +25/+26 | Pending byte / word |
| --- | ---: | ---: | --- | --- |
| Request 4 on 4 | 4 | 4 | 0 / 0 | 0 / 4 |
| Request 6 | 6 | 6 | 0 / 0 | 0 / 6 |
| Request 4, status 0 | 6 | 4 | 1 / 1 | 0 / 4 |
| Request 6 while busy, status 7 | 6 | 4 | 1 / 1 | 1 / 6 |
| Service only, status 0x907 | 4 | 4 | 0 / 0 | 1 / 6 |
| Service only, next invocation | 6 | 6 | 0 / 0 | 0 / 6 |

The last three rows are constructed timing controls. A second request
can sit pending even after the first handoff at `0x63a32d6c`.
This establishes a single slot. The experiment does not establish
delivery or loss of any particular camera request.

## Distinguishing the two directions

The 4 → 6 path selects branch 8. The load at `0x63a27dee` extracts
bit 28 of VPH +0x118. With that bit set, the request changed the target
to 6 while the output stayed 4 and the service made zero VPH stores.
Clearing that input and calling the service again produced the complete
forward program. Leaving the same bit set during the reverse experiment
did not prevent a return with `0x907`.

The 6 → 4 path selects branch 23. With the substep at zero the code at
`0x63a33038` calls `0x63d7987e`. All five loads read VPH +0x11c
(`0xf344011c`). The destination is five consecutive bytes at
`0x6449602d`.

| Load PC | Bits | Comparison |
| --- | --- | --- |
| 0x63a27e0e | 27–24 | |
| 0x63a27e1e | 19–16 | |
| 0x63a27e2e | 11–8 | 9 at 0x63a3306a |
| 0x63a27e3e | 4 | |
| 0x63a27e4e | 2–0 | 7 at 0x63a33066, first |

The low comparison must pass before the high comparison executes. Test
all 128 combinations twice, with the other 25 bits clear and set.
Only `0x00000907` and `0xfffff9ff` restored 4. Every failed invocation
left both busy bytes set and made zero VPH stores. Each trial starts
from a fresh image state and runs the forward transition first.

Two more inputs separate individual loads from a single-word test.

- `0x0f000000, 0x10000, 0x900, 0x10, 7` gave bytes
  `0f 01 09 01 07` and restored 4.
- `0x907, 0x907, 7, 0x907, 0x907` left the high byte zero and output
  at 6, even with four individually matching samples.

## Why the first replay had two extra writes

The m16-24 trace observed six configuration words at offsets
`0x100, 0x108, 0x15c, 0x19c, 0x1e4, 0x1ec`. The original CPU
reproduced all 41 stores there. A wider observation also included
`0xc0, 0xc8, 0x1e0`, plus `0x40` and `0x48`. With the updater's
initial zero word at `0x6439d064` the isolated replay made **46**
stores, two more than the wider first movie observation.

The load at `0x63a34dd0` returned **1** to `0x63a334d2` in the
m26-60 movie calls. That value skips the call at `0x63a334d8` to
`0x63d75096`. Values 0 and 2 both produced the same first 44 writes,
followed by `0x10000` at +0x40 and `0x100` at +0x48 from
`0x63a25f5e` and `0x63a25f76`. Both negative controls are retained.

The initial board inputs include the earlier preview writes
`0x70077, 0x10010b77, 0x21000000, 0x10` at +0x40, +0x48,
+0x100 and +0x108 respectively. Starting +0x1e4 at 2 gave the
right final value but the wrong first store. The trace read zero
at `0x63a283fe` before the first movie. The first pair was
`0x10000, 0x10002`. After a return the register retains 2, so the
next movie writes `0x10002` twice. The replay compares whole ordered
programs and keeps the first and later programs separate.

## Driving the modeled device

In qtest, Unicorn runs the CPU instructions. The guest stores go to
the board in order and each load reads the board. The test has no
emulated guest disk, running QEMU CPU, camera or network. It only
initializes the four preview control words above. It never writes
either status port. QEMU's clock advances by 16,666,666 ns per tick.

With [movie-24p-cadence](https://github.com/AlphaPrism-dev/emulators/blob/98172741b6a4921d5bc54b1563c3e14dd870784d/emulators/qemu-a6400/qemu-overlay/hw/misc/cxd90014_vph.c)
left off, the register stayed zero on all 81 sampled invocations,
ticks 0 through 80. The guest kept output 6. With the opt-in device,
the paired fields follow `(tick % 10, tick % 8)`. The first return
occurred at tick 39. In the next cycle, deliberately omitting the
service invocation at tick 39 delayed the first success to tick 79.
The pulse is not latched for the caller.

For a third cycle, advance 27 ticks after the movie program, then one
tick between each consecutive load at +0x11c. The five returned words
were `0x703, 0x804, 0x905, 0x006, 0x107`. The real comparisons
succeeded on the values at ticks 29 and 31. This deliberately slow
schedule is a counterexample to the requirement for one simultaneous
pair throughout the interval. It does not show that live hardware,
or an ordinary QEMU invocation, ever crosses a tick between the loads.

## Comparing the replay with full-system QEMU

The independent observation m26-60 recorded a cold boot, one repair
of a disposable card and three complete 4K 24p 60M recordings.
Command 0 came at VD 26 and command 4 at VD 28. The replay starts
after those two publications. For each subsequent request compare
the stores between the request writer and publication, restricted to
the eleven configuration offsets above. Use the complete sequence
of guest PC, register VA, width and value. For each reverse invocation
capture the five actual status reads, check the stored bytes against
them, and supply just those reads to the independent ARM invocation.
The service gets one queue call for a request, regardless of how many
times it runs before publication.

| m26-60 clip | Enter VD | Return VD range | First phase | Service calls on return | High comparisons | Joint matches |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| 1 | 578 | 810–825 | 9 | 31 | 4 | 1 |
| 2 | 1000 | 1233–1247 | 12 | 28 | 4 | 1 |
| 3 | 1412 | 1646–1660 | 12 | 28 | 4 | 1 |

VD is the most recently observed r0 at `0x63927134` in trace order.
It is an alignment marker. Multiple manager calls can share it.
The phase column is inferred by looking up the first observed pair
in the 40-tick cycle. Each subsequent sample matched the next phase.
Within each of these **87** calls all five words agreed. The check
compared 435 individual status reads and the same number of stored
field bytes. All **258** selected writes matched. This includes the
direction-dependent differences at +0x1e4. The service invoked the
publication function once per completed command.

The recorded files each contained 84 coded pictures and 168,168
stereo PCM frames. Their display duration is `84 × 1001 / 24000`
seconds. Both edit-list policies and the saved audio cuts were
checked with the [independent timeline verifier](https://github.com/AlphaPrism-dev/prism-research/blob/00adccd6238a6719983bffd42754fa5e6c864926/tools/research/_qemu_codec_timeline.py).
The board supplied neutral test pictures. These files are a control
for firmware sequencing, with no conclusion about camera image quality.

A separate cold boot m26d-100 selected the 100M setting and even
SYSV phase. The verifier ran without changing its CPU inputs, store
expectations or status extraction.

| m26d-100 clip | Enter VD | Return VD range | First phase | Service calls on return | High comparisons | Joint matches |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| 1 | 759 | 1015–1028 | 14 | 26 | 4 | 1 |
| 2 | 1243 | 1473–1491 | 4 | 36 | 5 | 1 |
| 3 | 1721 | 1948–1948 | 39 | 1 | 1 | 1 |

This adds 63 reverse invocations. The third return took the first
sample. All 258 writes matched again, down to each issuing PC.
The three exports contained 96, 84 and 84 coded pictures and
192,192, 168,168 and 168,168 stereo PCM frames. The late preview
handles were 6, 8 and 11. At every late cut the requested and current
mode were both 3, output was 4, both busy bytes were clear and all
three reference words were zero. Across the two series all 150
five-load samples were internally consistent. No deliberately split
sample was used in either full-system comparison.

### Write fingerprints

Concatenate little-endian `<4I` records in bus order. The columns are
instruction address, register address, size in bytes and value. Hash
the concatenation with SHA-256. These hashes cover the selected ports
only. They exclude unrelated traffic on the same display page.

| Program | Count | SHA-256 |
| --- | ---: | --- |
| First movie, six configuration words | 41 | `4feb44a22331e921d7fdaecafcd9cacd2f1c87318211a6b41c93d9e3b66268db` |
| First movie, wider selection | 44 | `00418ee59442841978d88859f15860dbed80c668100d0a220ffb03127c861092` |
| Later movie, wider selection | 44 | `7b2cefafe9ac5fd1f982cc40bc23b08ee5c544f78d981c42b5d05fbddf06c648` |
| Return, wider selection | 42 | `28b3c44161cfc6c82605b237c7e00af10a2e42265ca7bb706a8fe04210c57142` |

### Attempts outside the successful series

- An early isolated attempt started at the switch below the queue.
  It lacked the caller's initialization and did not verify publication.
  Starting from cold, uninitialized ORIL data instead reached the
  unresolved signal import `0x635dd3b0` for command 0. A separate
  trial of the initial transition to 4 reached the allocation import
  `0x635dd4ac`. Neither import was treated as successful. The replay
  covers an initialized preview and later transitions.
- In m25-60, the observed menu showed Lens Compensation at the
  selection checkpoint. The driver rejected that input. In m25b-60
  the correct menu and the 44-store program were present, but no
  stop appeared before the end of observation. Its trace SHA-256
  is `5820ae18230768d378e5d7dfce6c26ea516311ab65b1042c2760e3824204f2ed`.
- At 100M the first trial m26-100 published five requests
  `0, 4, 6, 4, 6`. The first reversal took 18 calls and matched
  the same 42 stores. The second movie was still active at the last
  cut. The verifier rejects this trace for two full cycles.
  SHA-256 `912e71bcd6d53700473216d0a3acd0438e11a6e2d3122c960a380db15be4fdec`.
  In m26b-100 the last cursor move did not reach the expected menu
  frame. It was excluded before recording.
- In m26-100 the second MP4 directory entry had size and first
  cluster zero. The first file independently passed its 96-picture
  and 192,192-frame checks. A later run m26c-100 reached a codec stop
  but still had no material in `MEDIAPRO.XML` and no published return
  at the final cut. It was excluded from the count. Its trace
  SHA-256 is `d1f7f84b37833e07d29bfa8638e7b2debead36c25c1d3f08cf26c05db029b3a`.


## Inputs and setup

Run from the research root. The [ARM harness](../../tools/research/avcam_vph_transition.py)
uses the pinned [Python requirements](../../requirements.txt), including Unicorn 2.1.4.
Use a private ILCE-6400 v2.00 updater with
`python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe` if an
extraction is needed. The output directory follows the input basename.
The harness checks [the existing ORIL identity](../../tools/research/avcam_leaf_specs.py)
before creating the CPU. The 16,674,456-byte file has SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.

```sh
set -eu
image=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin
work=$(mktemp -d)
python -m tools.research.avcam_vph_transition --image "$image" > "$work/arm.json"
python -O -m tools.research.avcam_vph_transition --image "$image" --reverse > "$work/reverse.json"
cmp "$work/arm.json" "$work/reverse.json"
PRISM_VPH_AVCAM="$image" python -m unittest -q tests.test_avcam_vph_transition
```

The 864-byte report including its trailing LF had SHA-256
`8a0819c02e6c2836295cb7c94f2763da949dc49497423c7f8b31b82dcf1ca258`
on Python 3.15.2 and optimized 3.13.18 with two independent extractions.
Reversing the steady sweep did not change it.

### Optional board check

Use [the external board build](https://github.com/AlphaPrism-dev/emulators/blob/98172741b6a4921d5bc54b1563c3e14dd870784d/emulators/qemu-a6400/README.md#setup--build)
at `98172741b6a4921d5bc54b1563c3e14dd870784d`. The qtest experiment needs
only QEMU with the movie-clock change. The VPH source SHA-256 is
`4851733f193d7581e9d716f045827e500d8490295d9ec714342eb2766a4f704f`.
Build the configured target with `ninja -C build qemu-system-arm` in
the QEMU tree. Back at the research root set `A6400_QEMU_DIR` to that
tree and `SYSTEM_SHA256` to the reviewed local executable digest.
The verifier checks the binary before and after the board run.

```sh
python -m tools.research.avcam_vph_transition --image "$image" \
    --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$SYSTEM_SHA256"
PRISM_VPH_AVCAM="$image" PRISM_VPH_QEMU_DIR="$A6400_QEMU_DIR" \
  PRISM_VPH_QEMU_SHA256="$SYSTEM_SHA256" python -m unittest -q tests.test_avcam_vph_transition
```

The application is the only client on a private qtest socket.
The board starts with `movie-codec-hle=on,audio-io=on,movie-60p-clock=on`
and a second invocation adds `-global cxd90014-vph.movie-24p-cadence=on`.
Three builds gave identical results after accounting for the executable
digest. Their SHA-256 values were as follows.

| QEMU 11.1.3 build | Executable SHA-256 |
| --- | --- |
| Movie clock only | `cc89354b5c40e5181fdae3bc72ae4e6dc3a8b2457e5b75ab429c568b98d31f39` |
| Plus movie thumbnail change | `900e8a786a160d09df01015e8ed636897746f0fc47a870427a0d6240ed4ef0d1` |
| Both plus ILCE-6000 support | `bcd4fabaadd98e049fa842ac4a2090e25f19bbc154b8b81543263cc8fba7455c` |

### Optional complete guest comparison

The full-system inputs and virtual media follow
[E6400009](https://github.com/AlphaPrism-dev/prism-research/blob/00adccd6238a6719983bffd42754fa5e6c864926/docs/evidence/6400009-vph-24p-series.md#inputs-and-setup).
Use the combined movie clock and thumbnail build above, with 24p
cadence enabled. Capture the original guest via the v7 TCG plugin in
[the emulators checkout](https://github.com/AlphaPrism-dev/emulators/blob/98172741b6a4921d5bc54b1563c3e14dd870784d/emulators/qemu-a6400/tools/tcg_trace.c)
(SHA-256 `3798d07451d23dd295f162db94b97f211373290871a92cfaadb2e79543f2cc51`).
Use `tools.research.qemu_tcg_trace.format_plugin_arg` with ring zero,
a 1,400,000-event bound and a physical memory watch on the half-open
interval `0xf3440040:0xf34401f0`. Preserve the original JSONL in
callback order. The comparison needs the following named probes.

| Probe | Thumb VA | Before-instruction dereference |
| --- | --- | --- |
| write_cmd | 0x63a32d4c | r0:4 |
| manager | 0x63a33c10 | |
| flag_cmp | 0x63a334d2 | |
| return23 | 0x63a33038 | |
| sampled | 0x63a33052 | r6:5 |
| publish | 0x63a32d6c | |

The [probe list](manifests/1300026-vph-probes.tsv) includes the
additional observations in these runs. Each row gives the image
(`av` denotes av-cam), hexadecimal VA, probe name and any dereferences.
Check all touched text pages at the first and final paused cuts
using the E6400008 VA-to-PA mapping. Reject a partial event, a reached
cap, any missing dereference or a failed menu selection. Retain the
codec log and full card even for a rejected run.

For m26-60 use odd SYSV phase and the 60M menu route from E6400009.
Start with a fresh virtual card, wait 16 s after repair, use 0.64 s
key presses with 3.5 s release gaps during menu selection and another
4 s to check the first page. Wait for the recorded highlight and
final selection. Allow three seconds after leaving the menu. Use
0.64/1.50 s Movie keys, 65 s to the first stop and 57 s for subsequent
stops, then 49 s to the late cut and 6 s before the next start.
Use the counters and original comparisons to identify transitions.
Wall delays depend on host speed.

For m26d-100 use even SYSV phase and the 100M route. Check the
menu after each group of keys and retain failed frames. The last
single upward move can be retried once only if the previous checked
page is still displayed. The successful run did not need that retry.
Use 1.60/2.50 s Movie keys, with the same 65/57 s dwell times and
6 s gap. Starting 49 s after the stop key, require a complete codec
triplet, idle encoder and controller, returned preview resource,
inactive movie resource and the mode, busy and reference checks
above. The driver allowed nine cuts at seven-second intervals.
All three cycles passed at the first cut. The durations and extra
checks changed together, so this does not isolate a cause of any
of the earlier missed transitions.

```sh
python -m tools.research.avcam_vph_transition --image "$image" \
    --tcg-log "$TRACE" --tcg-sha256 "$TRACE_SHA256" --cycles 3
```

The compared sequence starts with 0 and 4, then exactly the requested
number of 6 → 4 cycles. Only the reverse input words enter the
CPU from the trace. The observed outputs are held aside for comparison.
In m26-60 there were 362,042 JSONL records with SHA-256
`c2f01c39e38f80eb26d634e240c0d5c960287e083cf6400a9ea73f6f7c438a92`.
The corresponding 1,872-byte report had SHA-256
`d0a51fad9f096c431a6a3ffd9383f63698570fa99903f40dac80b377a4ad6dc5`.
In m26d-100 the 427,497 records had SHA-256
`d8bff20cabba1e2a23ac40d19c51bb26fcb416eb41bd84c5a9655e57e9e871c9`.
The 1,871-byte report had SHA-256
`442e9cbac7b9af230314579888eb93c407163c1207e8ec99bd6012496fb9a547`.
The two extractions and both Python versions agreed on each report.
An independent run can reach a different phase before the first
return call. Its complete log and report will then have new identities.
