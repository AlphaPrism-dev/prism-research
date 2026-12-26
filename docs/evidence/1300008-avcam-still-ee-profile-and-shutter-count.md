# E1300008. Display quality selects an imager profile and still EE rate feeds a shutter count

2026-12-26. Verified offline on the ILCE-6400 v2.00 updater. This follows
[#1535](https://github.com/AlphaPrism-dev/prism-research/issues/1535) past
the two command handlers. The companion [application-side experiment](https://github.com/AlphaPrism-dev/prism-research/pull/1641)
defines the STD, HIGH, AUTO and MAX labels. The operands here are **command
bytes**, after the application has translated its Backup values.

| Resolution (0x4033) | Rate (0x40e1) | IMX284 key / index | Geometry fields | H × V | DFE drive | Delay word | Current → next shutter | ZAF comparison value |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 STD | 0 AUTO | 1 / 4 | 1996 × 570 | 619 × 1940 | 0x15 | 0xb4c6 | 1 → 2 | 1 |
| 0 STD | 1 MAX | 1 / 4 | 1996 × 570 | 619 × 1940 | 0x15 | 0xb4c6 | 1 → 1 | 0 |
| 1 HIGH | 0 AUTO | 3 / 9 | 1996 × 800 | 619 × 1940 | 0x1e | 0xbdd8 | 1 → 2 | 1 |
| 1 HIGH | 1 MAX | 3 / 9 | 1996 × 800 | 619 × 1940 | 0x1e | 0xbdd8 | 1 → 1 | 0 |

These are **four matched fixture cases**. The qualification below matters.
For example, on the same image, setting one policy byte to zero makes both
resolution choices use profile 3. Other controls make both rates give a next
shutter count of 1, or both give 2. A setting readback alone cannot establish
the imager geometry, physical sensor period, rear-panel refresh or the number
of distinct frames shown.

## Inputs and setup

Use the repository's pinned Python dependencies and an independently unpacked
ILCE-6400 2.00 `nflasha3_unpacked/av-cam.bin`. The loader requires ORIL base
`0x635c6000`, 16,674,456 bytes and SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
It verifies the four dispatch rows and both constructor addresses. The
corresponding camera build has a different identity. No address translation
or physical observation is used.

From the root, set `IMAGE_A` and `IMAGE_B` to two independently extracted
copies of that file. Use a fresh directory for each run.

```sh
python -m tools.research.knowledge_map query "still EE"
python -m unittest -q tests.test_avcam_still_ee
out=$(mktemp -d)
python -m tools.research.avcam_still_ee "$IMAGE_A" > "$out/default-a.json"
python -m tools.research.avcam_still_ee --reverse "$IMAGE_B" > "$out/default-b.json"
python -m tools.research.avcam_still_ee --delay-latch "$IMAGE_A" > "$out/latch-a.json"
python -m tools.research.avcam_still_ee --reverse --delay-latch "$IMAGE_B" > "$out/latch-b.json"
cmp "$out/default-a.json" "$out/default-b.json"
cmp "$out/latch-a.json" "$out/latch-b.json"
```

[Replay and expectations](../../tools/research/avcam_still_ee.py) ·
[Unicorn windows](../../tools/research/_avcam_still_ee_vm.py) ·
[Hermetic controls](../../tests/test_avcam_still_ee.py).

The two extractions produced identical LF receipts with CPython 3.15.2 and
optimized 3.13.18 in opposite orders, Unicorn 2.1.4 Cortex-A9. Each receipt
runs 208 cases under two scratch layouts (`0x18000000` and `0x21000000`)
with distinct stack and register markers, each with and without CPU
instruction and memory observers. Each instance has its own RAM. The reverse
run also reverses command order. Counts in the table are **per pass**.

| Policy | Windows | Terminal observations | SHA-256 of JSON |
| --- | ---: | --- | --- |
| Default | 2,268 | 20 flag service boundaries, 188 before the delay write | `11638ceb2f5ef38c5a55cef2d7ea1fc433bb2aafcb7c296b659b12947c730f3a` |
| Optional delay latch | 3,208 | Same 20 flag boundaries, 134 comparisons without a report, 54 before a mismatch report | `66859f98e7a224ca4a734ecd213ecb039f0ec4e46d1bd3a76ae6efb442e54a5b` |

Every window has a five-second timeout and an instruction budget, at most
70,000 in this experiment. A window ends before its designated instruction.
A fault, limit, missing store or different result fails verification. The
only peripheral model is an explicitly enabled, private 32-bit latch for
one delay store and its immediate readback. The control without CPU hooks
uses exactly the same latch policy. Neither run supplies any OS replies.

## How the command bytes reach the frame

The input format and handler addresses follow the
[local dispatcher](0769-avcam-local-setting-dispatch.md) and
[setting comparisons](0771-avcam-imaging-parameter-comparisons.md).
The verifier supplies nine-byte requests of type 5 and sequence 0 at the
actual handler entry, separately from any queue, inter-CPU transport or
application code. It starts each destination at the opposite value.

| Command | Handler | Byte 8 stored as a word under 0x64407c40 |
| --- | --- | --- |
| 0x4033 | 0x63bde580 | +0xac, display resolution |
| 0x40e1 | 0x63bdc3f0 | +0xbc, still EE rate |
| 0x40ec | 0x63bdc33c | +0xc8, EE rate by EVF |
| 0x410d | 0x63bdc3b4 | +0xc0, high-speed still EE rate |

The startup window `0x639220a0..0x6392237e` calls the original getter
`0x63be0710`, copies the 0x948-byte settings block and constructs the
47-pointer vector at `0x6434ca54`. This extends the
[settings snapshot](2005-avcam-color-depth-snapshots-and-consumer.md) and
[constructor](2006-avcam-imaging-snapshot-descriptor-constructor.md).
The verifier compares all 0x948 bytes. The ARM copy stores the two primary
words at `0x63ab80cc/0x63ab80d4`. Let F = `0x64350f04`. Pointers at
vector offsets 0, 4, 8 and 12 point to F, F+0x948, S = F+0x994 and
F+0x266c. A zeroed auxiliary object, a zeroed argument and inputs 1 and
0x5c are fixtures. The subsequent frame windows start from this snapshot.

Initializer 244 (`0x637898c4`) constructs the
[DFE parameter families](8129-dfeout-preview-setup-and-standalone-comparison.md).
Initializer 245 calls the original IMX284 constructor. Its first window ends
at `0x6378d80c` with the destructor registration arguments. The tail
`0x6378d810` uses the saved registers and stack to link controller
`0x641e42a4` into `0x641e46d4`. Registration itself is outside both windows.
The sensor's original vtable initializes bank zero with a private auxiliary
block at `0x63cde7ac`. These identities agree with the
[mode records](8143-dfeout-mode-timing-and-preview-callers.md) and
[staging controller](8135-dfeout-sensor-mode-wire-payloads.md).

## One continuous selection window

The first VD_Pre window starts at `0x639277e2` with r4 = GOT
`0x645a21e4` and r10 = `0x643334e8`. The reference cases set
S+0x684, +0x685 and +0x688 to 2, 1 and 0x0a. The byte at
`0x6442ec9e` and word at `0x6431d644` are both 1. The two EVF-related
commands are zero. Other runtime fields retain their initialized or packaged
values unless listed in the JSON control definition. These choices do not
establish the camera's active state.

1. With stage 2, flag bit 1, the EVF word clear and `0x6448f9a6` clear,
   `0x63927bba` reads F+0xbc. The original store at `0x63927c7c` writes
   2 for AUTO or 0 for MAX to F+0xeb8, also S+0x524. The first selector
   `0x638fada4` reads this field. The request travels through
   `0x639286d0 → 0x638fac84 → 0x638f6b30 → 0x638f61a4`.
2. The heat check at `0x63be3d94` precedes the resolution load at
   `0x638f6216`. HIGH tries key 3 via controller slot +0xec. With the
   auxiliary field at vector[3]+0xc set to 2 it tries 0xa8 first. The
   original 19-entry lookup at `0x63cdde38` has no such key and falls back
   to 3. STD falls through to key 1 under the reference policy.
3. `0x638f66ee` publishes the candidate at `0x64350ea0`. UpdateModeState
   copies its 92 bytes to `0x6434cb50` and writes the key at F+0xa64
   (`0x639233c2`). `0x6392342a → 0x638a6954` requests the actual imager
   record via `0x6378d524` and two DFE records via `0x638a81e4`. Both
   family calls at `0x637897c8` receive drive 0x15 or 0x1e and selectors
   0 and 1. The two 140-byte DFE records match for each reference profile.
4. The key at F+0xb20, width and height at F+0xb50/+0xb70 and timing
   at F+0xb28/+0xb2c agree with the original keys at `0x63e12f8c` and
   the [E0739 tables](0739-a6400-10bit-raw-video-feasibility-and-external-raw-stub.md).
   Geometry comes from `0x63e129e8 + index × 0x4c`, offsets 0x1c and
   0x3c. The first two words at `0x63e13284 + index × 0x18` are H and V.

All 188 cases reaching this mode update stop before the unbound service
at `0x635dcfb4`, r0 = 17, r1 = starting SP − 0x74, r2 = 0x6914, r3 = 0.
Four phase-zero cases stop earlier at `0x635dcf5c` with flag 27 and mask
`0xfffffffb`, before selecting a candidate. Sixteen cases reach
`0x635dcf40` with flag 26 and mask 0x4000. Those include stage 4, manager
modes 1 and 4 and the EVF plus high-speed pair. A candidate exists there
but the active key remains zero. These twenty cases end at those boundaries.

## Delay and two shutter selectors

For the 188 profile cases, an **independent** window at `0x639289c4` uses
the resulting RAM and the saved selector at the new SP+0x430. The lock,
remaining UpdateModeState work and event service have not run. The new
entry takes r4 = GOT, r5 = the timing manager at `0x6434c3c8` and r10 =
`0x643334e8`. The experiment makes no claim that the omitted calls preserve
this state in a running camera.

The SystemDelay.cpp window `0x6392c2d0` reads S+0x16e when S+0x5d1 is
set. The resulting input is **757 or 800**. The low profile's 757 differs
from its geometry height 570. In the reference cases the code adds 100,
stores 857 or 900 at `0x64542a6c`, then multiplies by 54 at `0x63d3d9a6`.
The default replay ends at `0x639f04c6` with r0 = `0xf340203c` and r1 =
46278 or 48600. The optional latch accepts precisely that store and a read
at `0x639f04cc`, checks the mirror at `0x6438d644`, and rejects all other
accesses. There is no modeled physical delay or device acknowledgement.

The two original calls to `0x638fb4e0` use the active descriptor and a
separate candidate at SP+0x2b8. Both reach the clamp at `0x63d3c1fe`.
The first result lands at F+0xa44 (`0x63928ae8`), the second at F+0xa50
(`0x63928b74`). In these cases `0x63928c62` copies the **first** result
to F+0xed0, also S+0x53c. The second need not agree.

| Change to the AUTO fixture | F+0xeb8 | First | Second | S+0x53c |
| --- | ---: | ---: | ---: | ---: |
| Reference | 2 | 2 | 2 | 2 |
| S+0x688 = 2, clearing bit 3 | 2 | 2 | 1 | 2 |
| S+0x688 = 11, setting bit 0 | 2 | 1 | 2 | 1 |
| Word 0x6431d644 = 0 | 2 | 1 | 2 | 1 |
| Prior value 4 at vector[3]+0x18 | 2 | 2 | 4 | 2 |
| S+0x688 = 8, clearing bit 1 | 0 | 1 | 1 | 1 |
| Timing word at F+0x954 = 1 | 2 | 1 | 1 | 1 |

A separate halfword control `0xc340` at flags+0x14 selects a different
delay input and sets S+0x514. In that case even MAX produces two 2s.
The stage and low flag sweeps cover every value 0..7 and 0..15 separately.
All request pairs also run with each EVF-related command alone.

## Independent HS and ZAF observations

The HS preparation window at `0x63926ada` stops before the notification
call at `0x63926c90`. The next window begins at `0x63926c94` with the
index as an explicit input. Index 2 copies F to `0x6434cda4` and rebuilds
the secondary vector at `0x6434c998` before `0x63926cb2`. The shutter word
passes through `0x63d3d4d4/0x63d3d4d8`. Index 1 copies the primary vector,
redirects only pointer +0x24 to a private 772-byte subrecord and keeps
pointer +8 aimed at S. The check stops before `0x63926f16`.

At `0x63923ee6..0x63923f5c` the HS_Drv window uses the secondary vector
and stores the next shutter word at SP+0xa4 before another service call.
A separate ZAF window at `0x63923f72` again reads through the secondary
vector. The initialized classification is 4, VdNum at S+0x174 is 1 and
svr_num at S+0x21a is 1. The multiply at `0x63923fa4` and subtraction at
`0x63923fb2` give **next × 1 − 1**. The comparison at `0x63923fce` either
reaches `0x63924004` or calls the logger, where the replay stops before
execution. The format at `0x63f17d14` names the first two operands
`shut(now)` and `shut(next)`. The other two operands are the old and
computed SVD values. Changing the comparison halfword from 0 to 1 reverses
the mismatch result for both reference rates, without changing either
shutter value. The mismatch is specific to the supplied
comparison halfword. No camera error was observed.

## Controls, failures and remaining questions

- The policy byte is at GOT[+0x5cd8] + 0x36. With zero, the STD fallback
  also checks key 3. The separate override at `0x6434bac4` forces key 1.
- The heat test uses **constructed** thresholds 40 and 38 at
  `0x6441ed84/85`. With a clear previous byte at `0x644d135b`, signed
  inputs 3999 and 4000 at `0x64590b22` straddle the transition. With
  previous state 1 the edge moves to 3799/3800. The active branch skips
  the HIGH resolution load and uses key 1 in the paired fixture. This
  says nothing about actual temperatures or a safe operating range.
- A cold trial without initializer 244 reached the missing DFE parameter
  diagnostic. A first pass without a supplied auxiliary object failed
  inside the startup copy. A first HS comparison assumed an unchanged
  pointer vector and failed on the redirect at `0x63926f12`. An early
  prediction propagated hint 1 or 4 into the selector. The compare at
  `0x638faddc` admits only 2 there. These failures led to explicit
  construction, controls and endpoint checks in this replay.
- Next identify the producer of S+0x684..0x688 and the policy byte on a
  matched build. Then verify service delivery and compare the selected
  profile, vertical intervals and distinct displayed frames on one time
  axis. No body, USB link or physical memory was accessed. The experiment
  verifies no display refresh rate, image quality improvement, deployment
  path or cross-build equivalence.
