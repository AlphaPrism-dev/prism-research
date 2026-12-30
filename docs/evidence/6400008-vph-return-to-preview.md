# E6400008 — Why a second 4K 24p open can lose its start request

2026-12-27. ILCE-6400 v2.00, offline QEMU, original guest code. All
recording tests use disposable images and the native menu. The camera,
sensor and microphone were absent.

**Preview can return while the display is still changing modes.**
The first movie asks VPH to switch from 4 to 6. The reverse transition
waits for two fields in `0xf344011c`. With their original zero readback
the display holds a reference and the next rate request cannot take a
semaphore. The firmware creates another encoder channel, but the
preprocessing packet is absent throughout the observed interval.

The [runs](manifests/6400008-vph-trials.csv), [paused observations](manifests/6400008-vph-cuts.csv)
and [probe profiles](manifests/6400008-vph-probes.csv) keep separate
boots separate. Trace lines below are one-based. VD denotes the most
recent `r0` at `0x63927134` in callback order. Use it to align events
within one trace. It does not measure elapsed time.

## What survives without instruction observation

The [first reopen study](6400006-imola-restart.md) covered a reset
failure before INIT. Here restart and the [thumbnail reduction](6400005-vfx-thumbnail.md)
were both on. In two fresh boots without a plugin, debugger or stepping,
the guest closed one file and issued a second CREATE_CH. The second
ENC_START and file were absent through teardown.

| Run | Setting | First final picture count | Second recording VD | After second stop VD | Input count at both later cuts |
| --- | --- | ---: | ---: | ---: | ---: |
| m0-24 | 60M | 60 | 1,732 | 2,164 | 60 |
| m13c-100 | 100M | 48 | 1,776 | 2,235 | 48 |

At m13c-100's first late cut the original preview row was active
again. Its handle was 4. The display output at `0x6439ce88` was still
6, both transition bytes at `0x64496025` were 1 and the word at
`0x641c5b30` was 1. At the second recording cut the source key was 3,
the requested key was 31 and the rate codes were 0 and 3. No active
handle remained. The count at `0x64351890` was `0xffffffff`.
The 60M control has fewer sampled words. Blank columns are unobserved.

## Trace back from the missing packet

1. In m1-24 the stock IMOLA path reached INIT and CREATE_CH twice.
   The first channel was created at VD 735, the second at VD 1,340.
   Only the first reached `0x639d2c34`, at VD 765. The encoder's
   state store is `0x63c51cbe`. At function entry `r1` is the old state
   and `r2` is the next one. Both opens went from 0 to 1 to 3.
2. The first path entered libObj's recorder bridge at RVA `0x8f6930`
   from `0x918184` and libmpr's PreRecStart at `0x89bce8`. The FeaIf
   request at line 643 had tag `0x40000098`. All 20 parameter bytes
   matched the original FeaCore input at line 646, consistent with
   [E9861](9861-libmpr-stock-feacore-record-requests.md). It entered
   the codec driver via `0x87f87a`. At libObj `0x28ebe4` the guest
   sent 20 bytes, including `0x2003/0x0108`. The entire payload at
   lines 652 and 655 matched at the send and av-cam's `0x63698984`
   receive. SHA-256 was
   `09db67e9b7bc46e400eba38027ff1f8ae8676ad8ca4d26f8fa1c107d86c2f193`.
   The second attempt did not reach the recorder bridge.
3. In m3-24 the first request with key 31 reached `0x63d1fd50`
   at VD 734. The YC pin OPEN branch at libObj `0x917e54` followed
   at VD 743. Resource `0x39` was acquired twice during this movie.
   Preview returned at VD 896. After the second channel creation
   at VD 1,139, preview handle 5 was released at VD 1,161. There was
   no further acquisition request through VD 2,159. In m3-hd the
   second request with key 5 at VD 1,212 preceded pin OPEN at 1,225
   and ENC_START at 1,230.
4. The original VD_Pre code compares the requested and current rate
   words at `0x63928804`. After the rate mirrors agree, the unsigned
   comparison at `0x6392882e` can still skip UpdateModeState. In m6-24
   the first comparison saw `0xffffffff` and then 8 down to 1. The
   763 comparisons from VD 1,244 through 2,006 all saw `0xffffffff`
   against a value from 1 through 4. In m6-30 the corresponding
   sequence was `0xffffffff, 2, 1` at each of three opens.
5. In m8-24 the call at `0x638f51e2` requested code 3 and returned
   through `0x63c1331e` with zero on both starts. The request makes
   `[0x64191ef0 + 0x1c]` pending with `0xffff0000`. The fifth output
   from `0x63c125e0` carries that value through the status query.
   The store at `0x638f5238` translates it to `0xffffffff` at
   `0x6433f4f4`. The copy at `0x638f53de` publishes that word to
   `0x64351890`. Only a signed positive count decrements. A finite
   target instead takes the subtraction and normalization at
   `0x638f5262..0x638f526c`. In m9-24 the first and return targets
   were `0x2f4` and `0x3ad`. On the next start the worker took the
   queue path at `0x6362ab9e` 770 times, without a new target.

## The VDF interlock

The indirect call at `0x6362abbc` uses slot +0x0c of
`VDF::SubsystemExportIfImpl` at `0x641cac6c`. The constructor installs
`0x644f7470`. Slot +0x0c contains `0x6372bd79` (Thumb). The observed
method at `0x6372bd78` uses a zero-timeout semaphore wait only when the
rate codes differ and one of them is 3. The other path can succeed
without that wait. This explains why a successful 30p repeat is a
poor control for this particular handoff.

The [service table](1900-avcam-uipc-queue-and-msgpump-ring.md) maps
`0x635dd394` and `0x635dd3b0` to `osal_wai_sem_tmo` and `osal_sig_sem`.
The loads at +0x1c4 and +0x1c8 include the descriptor's 0x24-byte
prefix. The corresponding liro relocation offsets are +0x1a0 and
+0x1a4. Both extractions agree.

| m11b-24, semaphore `0x590445` | First start | Return to preview | Second start |
| --- | --- | --- | --- |
| Caller's wait result at `0x6372bdbe` | 0 at line 2,552 | 0 at 3,323 | `0xfffffc02` 774 times from 4,349 |
| Diagnostic code | `0x12e` | `0x12e` | `0x136` |
| Release check at `0x6372be68` | 0 | 0 | Unreached |
| Subsequent signal from `0x6372a70c` | 0 at 2,634 | Absent | Absent |

The display handler can retain a reference after a failed second
wait. The branch at `0x6372a682` sees the rate owner's flag and
increments the word at `0x641c5b30` at `0x6372a68a`. The check at
`0x63cacfc8` requires both reference counts to be zero. A nonzero
count defers the signal even as the owner clears its flag. In m12b-24
the first display change produced a decrement and signal at lines
19,770–19,771. During the reverse change the same reference increment
occurred at 24,914. The first output result tested at `0x637274a0`
changed to 0 with output 6. It skipped the call through slot +0xa34
that would decrement the count. The later clock request therefore
continued to receive the unavailable result.

## The two status fields

The guest sends display commands 6 then 4. On entry, branch 8 programs
the VPH format. On return, branch 23 reaches `0x63a33038`. With its
substep at zero the guest calls `0x63d7987e`. This is the original
read order for the five 32-bit loads of `0xf344011c`.

| Load | Extracted bits | Saved byte | Use in branch 23 |
| --- | --- | --- | --- |
| `0x63a27e0e` | 27:24 | `0x6449602d` | |
| `0x63a27e1e` | 19:16 | `0x6449602e` | |
| `0x63a27e2e` | 11:8 | `0x6449602f` | compare with 9 at `0x63a3306a` |
| `0x63a27e3e` | 4 | `0x64496030` | |
| `0x63a27e4e` | 2:0 | `0x64496031` | compare with 7 first at `0x63a33066` |

In m16-24 the memory observer saw 44,017 reads per load site across
all callers. All 220,085 reads were zero. There were 2,479 samples
inside branch 23, distinct from the total across all callers. Every
one reached the low comparison. None reached the high comparison.
The [E2291 physical sample](../avcam-map/live-mmio-msc.jsonl) of this
page covers only offsets 0 through 0xff. It cannot confirm these bits.

The same observer saw 41 writes in the selected control windows. The
guest wrote 0x11 then 0x10 at +0x108, 0x21010000 at +0x100 and
0x10000 then 0x10002 at +0x1e4. Each of +0x15c, +0x19c and +0x1ec
received 0x01000000 once and 0x01090000 eleven times. These writes
define the narrow activation condition for the
[optional VPH model](https://github.com/AlphaPrism-dev/emulators/commit/98172741b6a4921d5bc54b1563c3e14dd870784d).

## Paired observations on the same rebuilt executable

In v2-off there were 2,022 branch-23 samples, all (0, 0). The second
request made 762 unsuccessful zero-timeout waits. In v2-60, of 59
samples, three reached `0x63a33070`. Each had `r1 = 7`, `r2 = 9`.
The following rows are callback positions within v2-60. The initial
signal at line 69 belongs to boot and is excluded from the three pairs.

| Movie | Command 4 | Accepted | Control write `0x21000000` | Busy byte cleared | Signal returned 0 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 8,842 | 8,999 | 9,004 | 9,014 | 9,023 |
| 2 | 14,122 | 14,183 | 14,188 | 14,198 | 14,207 |
| 3 | 19,541 | 19,923 | 19,928 | 19,938 | 19,948 |

The second and third encoder starts occurred at VD 1,176 and 1,686.
All three MP4s on this card decoded, with 168 pictures and 336,336
stereo frames. The display state machine, clock requests, release
and encoder starts were all guest operations. The two counter periods,
their common origin and their relation to output vsync are hypotheses.
The model does not establish a physical cadence.

## Inputs and setup

Use the [E6400007 setup](6400007-movie-channel-sequence.md#inputs-and-setup)
and [E2300049 inputs](2300049-imola-24p.md#inputs-and-setup).
The m-series used the E6400007 combined build. The v2 pair used the
same QEMU 11.1.3 tree with only VPH recompiled from the linked
revision. Keep the 60p and 4K30 clocks, IIF1, box8, GOP fidelity,
codec limits and restart on. For 24p use the even SYSV field and
24p clock. Add `-global cxd90014-vph.movie-24p-cadence=on` only for
v2-60. Leave GDB and stepping off.

Start with an empty slot. For runs with a resume hash, boot to step
42, wait three seconds, read the guest im.elf mappings, stop, save
an internal snapshot to the private overlay and resume a fresh copy.
Use QMP to add a freshly created 4 GiB virtual card, insert, check
mount and repair, and wait eight seconds. Use the same native key
route with 0.64 s down and 1.5 s up. The manifest gives first and
later Movie dwell, gap after the 28 s close cut and final extra wait.
Sample at 7 s and before stop, then at 8 and 28 s after stop. For
the slower m16 watch, use 1.16/2.45 s keys, scale menu group waits
by 1.85, wait 18 s after repair and 8 s after leaving the menu,
and take the earlier cut at 16 s and post-stop cuts at 18 and 60 s.
Use wall waits to find the windows and recorded counters for guest timing.

For each trace use the corresponding rows in the probe CSV with
`tools.research.qemu_tcg_trace.format_plugin_arg`, ring zero and the
listed cap. Use `av` addresses directly. For `obj` and `mpr` add the
executable mapping with file offset zero for libObj.so and libmpr.so
respectively. Recompute bases from that boot. The two SHA-256 values are
`60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`
and `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`.
Check each av-cam code page against the updater via the paused QMP
mapping at VA minus 0x60000000. For m16 add the half-open physical
windows `0xf3440100..10c`, `0xf344011c..120`, `0xf344015c..160`,
`0xf344019c..1a0` and `0xf34401e4..1f0` with the full prefix on
both ends. Check device, width, address and the repeat field.
Memory events can be buffered per CPU. Use the translated site for
instruction identity. The trace and guest/card bytes remain private.

The initial m11 and m14 profiles exhausted their caps. The first
m12 profile repeated a site and was refused before launch. The m10
observer requested a message through a register before its pointer
load. The missing bytes are excluded. None of those four attempts
contributes to the accepted ledger.
