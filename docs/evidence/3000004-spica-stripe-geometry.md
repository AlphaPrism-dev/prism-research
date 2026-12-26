# E3000004 — Movie stripe boundaries from RC through SPICA to APL

2026-12-26. ILCE-6400 v2.00 packaged updater. Verified offline in stock
WBI QEMU and bounded Unicorn windows. U-05 remains partial.

**The extra 128 columns are an intersection in the RC descriptors.**
Each half extends 64 columns across the 1920 boundary. SPICA receives
two local 1984×2160 jobs. APL programs two 1920-wide size banks per
side and the movie task keeps separate 3840×2160 and 3840×540 records.
This holds at both 24p and 30p even though two earlier width operands
change from 3912 to 3976. A separate right-side calculation gives a
**128-byte address difference**. The right `SRC_SHFT_XPOS` value
also happens to be 128, with no established conversion to columns
or bytes. The register values alone do not tell us which samples
the engine keeps, discards or blends.

[Scheduled movie calls](3000003-spica-scheduled-movie-taps.md) identified
the two widths and tap submissions. This experiment follows the image
channels and the next call after each SPICA return. The numerical labels
below apply to this updater. Neither the addresses in the other build in
[E0754](0754-a6400-open-gate-round6-avlog-and-3200-3264-candidates.md)
nor the plane interpretation for the ILCE-7RM4A in
[E0825](0825-ilce-7rm4a-movie-live-view-and-thumbnail-fill.md)
were assumed.

## One task, two coordinate systems

Let `P` be the movie parameter in r4 and `S` the movie caller's SP.
The halfwords at `P+0x14e/+0x150` are W and H. At `0x63919206`
the split caller passes `W >> 1` and 64 to `0x63cbb0e2`, which rounds
up to a multiple of 64. Call that result A. The unsigned job test at
`0x63919216..0x6391922e` enables the margin for jobs 2 through 5.
The stores at `0x63919238`, `0x6391923c` and `0x63919240` replace the three words.

| Field at S | Before margin | Job 4 | 3840 case |
| --- | ---: | ---: | ---: |
| `+0x560` left width | A | A + 64 | 1984 |
| `+0x564` right x | A | A − 64 | 1856 |
| `+0x568` right width | W − A | W − A + 64 | 1984 |

The byte at `S+0x55c` is 1 on the first iteration, 0 on the second.
The fifth argument of `0x6392d3e0` points there. The HD caller passes
a null pointer. The three branches at `0x638fc696..0x638fc6ce` select
the full width, the aligned first width with x zero, or the right x
and width. The first-width guard tests the low six bits.

In both descriptors based at `0x6434bfcc`, x and width are halfwords.
The stores to `+0x34/+0x38` are at `0x638fc760/0x638fc78c` and those
to `+0x8c/+0x90` at `0x638fc838/0x638fc862`. The handoff at
`0x638fcaf6` passes that same base in r1. The height at `+0x32`
comes from `P+0x14c` via r2 at `0x638fc74e` and `0x638fc758`, still live at
`0x638fc760`. The second height at `+0x8a` comes from `P+0x150`.

| Scheduled path | First height | Second height | Both horizontal intervals |
| --- | ---: | ---: | --- |
| HD 60p | 1122 | 1080 | `[0,1920)` |
| 4K 24p and 30p | 2376 | 2160 | `[0,1984)` and `[1856,3840)` |

The overlap is `[1856,1984)`. The height difference is a separate
field. Neither interval identifies the sensor readout or an optical crop.
The earlier halfword at `+0x2c` is separate too. The HD caller stores
class 6 at `P+0x834`. The split BL at `0x639193fc` selects 7 for
2160 lines. The table load at `0x638fc68c` gives 56 or 60 respectively
and the store at `0x638fc738` precedes both x fields.

### Which width reaches the RC calculation?

The two width operands of the horizontal calculation survive in r8
and r9 at `0x638fcaf6`. The branch matters. The call at `0x6392d488`
passes `P+0xcdc` in r3 and the pointer `P+0x14a` on the stack. On
the direct path, `0x638fc908` loads r8 through the former and
`0x638fc910` loads r9 through r7, the latter. The operations at
`0x638fc932..0x638fc954` compute an unsigned quotient. Ignoring
the unused high word of the result, the stored step is

```text
fixed_width = (u16[P+0x848] << 12) + u16[P+0x850]
step = floor(fixed_width * u16[P+0xcdc] / (u16[P+0x14a] * W))
```

In the WBI jobs, r7 agrees with `P+0x14a`, r10 is zero and r11 is 2,
the value loaded at `0x638fc7cc`. This distinguishes the direct path
under normal callee preservation. The other branch from `0x638fc90c`
replaces r9 and r8 at `0x638fc9c4` and `0x638fc9c8`. At `0x638fca18` it sets r11
to the high 32 bits of the product of two zero-extended halfwords,
necessarily zero. Neither arm reloads r11 before the handoff.
The zero-dimension repair at `0x638fc8f2..0x638fc8fa` would have
replaced the width with 1000.

| Unzoomed path | `P+0xcdc` | `P+0x14a/+0x14c` | `P+0x14e/+0x150` | RC `+0x36/+0x3e/+0x42` |
| --- | ---: | --- | --- | --- |
| HD | 6000 | 1996×1122 | 1920×1080 | 0 / 0 / 0 |
| 4K 24p | 3912 | 3912×2376 | 3840×2160 | 0 / 1594 / 905 |
| 4K 30p | 3976 | 3976×2376 | 3840×2160 | 2 / 1909 / 4037 |

The last three raw halfwords also distinguish the settings. With
r4 = `P+0x838`, `0x638fc760` still has the preceding `+0x36`
operand in r1. At `0x638fc78c`, r1/r2 supply the next two stores
to `+0x3e/+0x42`. Their sources are `P+0x846/+0x84e/+0x852`.
These values match across sides within each unzoomed recording. The profile
does not identify the entire vertical transform.

In the HD replay, changing only byte `P+0x5c2` to 1 switches the
branch and gives r8/r9/r11 = 2048/1024/0 instead of 6000/1996/2.
The extra factors, including `P+0xcde` = 2048, are fixtures. The
observed widths alone cannot establish the guest's complete step
or the origin of the upstream data.

### A zero multiplier can reach the same split

A fourth WBI boot used Digital Zoom ×2 before MOVIE at 4K 24p.
All 72 jobs still have both horizontal intervals and both pairs
of APL sizes. The input/output links are now 3/5 and 4/6, matching
the earlier `two24` control. The three RC halfwords are 593/3661/2500.
The multiplier in r8 is 3912 on 138 calls but zero on six, while
r9 stays 3912. The first version of the reader rejected line 25401
because it assumed both width operands had to be positive.

| DMM key | Parameter | RC handoff lines | Split copy line |
| --- | --- | --- | ---: |
| `0x42300` | `0x643401e8` | 25401, 25454 | 25503 |
| `0x42500` | `0x64344b30` | 25553, 25606 | 25655 |
| `0x42700` | `0x64343c88` | 25720, 25773 | 25822 |

These are three consecutive two-sided observations between keys
`0x42100` and `0x42900`. Another resource `0x39` acquisition returns
handle 4 at lines 25675–25677, between the second and third jobs.
The trace does not establish a cause. The unchanged trace now reports
these jobs separately with both line numbers. The reader checks the
extra RC context pointer and return site for each zero. It still requires
a positive divisor, matching sides, intact pointers, control words,
returns and an ordinary nonzero case. A zero multiplier never enters
the ordinary width set.

In Unicorn the direct branch with `P+0xcdc = 0` first writes zero
at `0x6434bdb0` and the constructed vertical step 3530 at
`0x6434bdb4`. The branch at `0x638fca3a` takes the repair path.
Stores at `0x638fca4e` and `0x638fca52` write 4096 to the vertical
and then horizontal step. With 3912 as the only changed operand
the same fixture keeps 4172/3530. Both sides agree. A trial beyond
the diagnostic reached an unbound service. The repair control ends
before the BL at `0x638fca58`, with the fatal format at `0x63ef984d`,
`RCWrapper.cpp` at `0x63f14213` and line 625. The QEMU profile
observes the handoff and subsequent movie work. It does not probe
those step stores or record an emitted diagnostic.

### The two image channels

At `0x63919434` the input in r3 comes from `S+0x594/598`. The first
stack argument comes from `S+0x57c/580`. The next two words are the
local width and the side 0/1. HD uses `0x63915c6e` with `S+0x4b0`
and `S+0x4bc`. At `0x6392da0a` the execution packet in r1 starts at
the callee's SP +12. The two surfaces at packet offsets 0 and `0x30`
each carry the following fields in Unicorn.

| Offset within a surface | Contents |
| --- | --- |
| `+4` | Link number |
| `+8/+0xc`, `+0x18/+0x1c`, `+0x28/+0x2c` | Local width and H repeated three times |
| `+0x10/+0x14`, `+0x20/+0x24` | Zero pairs on both sides |

The right x of 1856 belongs to RC. It is absent from these local
origins. Both type words at packet `+0x60/+0x64` are 2. At
`0x63a1be90` the driver submits the second surface first, followed
by the first surface at `0x63a1be9a`. Both call `0x63d708dc` with
the link in r1 and twice the local width times H in r2. The helper
sets descriptor byte 5 to 3. That branch at `0x639afa54` places the
link nibble into control bits 16–19 and sets bit 11. The instruction
at `0x639afa80` supplies the constant `0xff000000` for the start word.
These starts cannot be used as the two DMM frame addresses.

| Path | Input / output AIF channels | Length on both | Input / output controls in the first job |
| --- | --- | --- | --- |
| HD | `0x33 / 0x35` | `0x3f4800` | `0x30802 / 0x40802` |
| 4K 24p and 30p left | `0x33 / 0x35` | `0x82c800` | `0x10802 / 0x50802` |
| 4K 24p and 30p right | `0x36 / 0x38` | `0x82c800` | `0x40802 / 0x60802` |

The channel bases are SPICA `+0x1200` and `+0x1280`. The stores
to channel `+0x24`, `+0x20` and `+0` occur in that order. The
88,000-byte tap channel at `+0x1300` is separate. The observed image
links can vary. In E3000003's `two24` and `two30` runs input 3
replaces 1 on the first stripe. Both still have width 1984.
For example, the first `two24` entry and input control are at lines
39294 and 39330. Across its 72 pairs the input/output numbers are
3/5 and 4/6, compared with 1/5 and 4/6 in all 59 unzoomed 24p pairs.
Numerical link IDs alone cannot identify the movie setting.

There is a separate subdivision inside SPICA. In Unicorn,
`0x63a1bcec` takes the local width N and the height class from
packet `+0xf4`. It selects K = 68 for class 2 (4K) or 72 for class
1 (HD). Core `+0x44` receives H. At `+0x50` the guest writes
`((N-K) >> 6) + 2`, at `+0x5c` it writes K and at `+0x64` it writes
`(N-K) & 63`. These triples are (31, 68, 60) on both 4K sides and
(30, 72, 56) in HD. The 64-based arithmetic also runs without an RC split.

## The next consumer is APL

The split caller passes the same output link to `0x6392c48c` from
`0x63919510`. HD calls from `0x63915d14`. The fourth stack argument
is 1 then 2 for split, 0 for HD. It reaches `0x6392c548` and
`0x6394818e`. The conversion at `0x639481c4..0x639481d6` adds one
for these three cases. This explains why the two APL lookups differ
even within one task. The DFE mode 19 seen at 30p in E3000003 is a
different field.

The first 30p task has key `0x32b00`, parameter `0x643401e8` and
three handles `0x84c4..0x84c6`. Lines 16089, 16092 and 16145 give
the split arithmetic and the two x starts. At 16096 and 16149 the
RC handoffs both show 3976/3976. The movie calls at 16098 and 16151
lead to the two size pairs and the copy at 16197.

`0x6375523c` compares width, height, a normalized flag and this selector
against 16-byte rows at `0x63dff1c8`. The matching rows here all have
flag 1. The lookup saves the ordinal and returns the word at row `+12`
through an output pointer. `0x63754e34` selects it per core.

| Path | Ordinal | Selector | APL ID | Core `+0x24/+0x28` | `+0x4b0` | `+0x2028/+0x202c` | `+0x3028/+0x302c` |
| --- | ---: | ---: | ---: | --- | ---: | --- | --- |
| HD | 4 | 1 | 3 | 1920×1080 | 64 | 1920×648 | 1920×1080 |
| 4K left | 0 | 2 | 0 | 1984×2160 | 64 | 1920×540 | 1920×2160 |
| 4K right | 1 | 3 | 19 | 1984×2160 | 128 | 1920×540 | 1920×2160 |

The bases are `0xf3850000` and `0xf3950000`, which the QEMU model
calls CCNR. `0x63754fe8` copies `0xac` bytes from `0x63dff7a0 + ID*0xac`.
`0x63755004` takes `0x34` bytes from `0x63dff308 + ID*0x34`. The first
table supplies the repeated core width. The second supplies four
7680 words at `+0x460..+0x46c` in 4K and 3840 in HD. Its field
`+0x28` goes to `+0x4b0`. The diagnostic at `0x63753d70` calls it
`SRC_SHFT_XPOS`. Its units and the effect on pixels remain open.

Two other tables at `0x63e4664e` and `0x63e465a6` have eight-byte rows.
The calls to `0x63755204` and `0x63755220` feed `0x639f0158`.
The stores at `0x639f0170` and `0x639f0174` use selectors 0/1 for the first core
and 2/3 for the second. They write the last two columns above.

## Three DMM records and the right offsets

The three `0x63940c50` calls use the same key `(F+1)<<8`, where
F is the frame word in r9 at the first request. At
`0x63940c80` the wrapper writes the handle to the record and at
`0x63940ca2` the first address to record `+8`. In the first 24p job
at lines 11350–11359, `P=0x64341090` and the key is `0x26300`.

| Record | HD unit | 4K unit | First 24p handle / address | APL packet in `0x6392c638` |
| --- | --- | --- | --- | --- |
| `P+0x10c` | `0x293` | `0x2d8` | `0x791 / 0x1f7c1180` | Handle and unit at `+0x14/+0x18` |
| `P+0x94` | `0x20221c` | `0x20221c` | `0x792 / 0x0a000000` | Address at `+0x38` |
| `P+0x1c` | `0x295` | `0x2d9` | `0x793 / 0x27000000` | Handle and address at `+0x30/+0x34` |

The first unit is selected at `0x63918daa` by W > 1920 on the split
path. The third is loaded independently from `P+0x13c`. The three
calls are at `0x63918dd2/0x63918e70/0x63918f4a` for 4K and
`0x6391513a/0x639151d6/0x6391585a` for HD.
Unit `0x20221c` supplies the word at `P+0x9c`. In the isolated
replay this word reaches `+0x434` through `0x637502aa`
(`MV___OUT_ADDR`). The QEMU profile checks its packet operand
at `0x6392c624`, without probing that last setter.

Let B be the first address and M the third. The first APL instance
requests the first unit and handle again at `0x6375458e`. The return
at `0x63754592` is zero. Its address at `0x637545ac` matches B. The
right instance uses the first core's saved entries. On the first pair
in Unicorn the stores at `0x63752b02` and `0x63752f04` write B and M
to `0x641d51b4` and `0x641d523c`. Loads at `0x63752b2c` and
`0x63752f32` read them before the right additions. These are ring
slots, not fixed addresses for every frame.

The two right calls at `0x63754632` and `0x63754872` pass
`(19,1,4)` to `0x63752f40`. The selector-1 return is `3840 >> 1`.
The additions at `0x63754650` and `0x6375488e` add **1920 directly**
to the address words. No multiplication by the SPICA byte ratio occurs.
The driver then subtracts `0x80` from the right ME word at `0x637548ce`
for the copy source. The diagnostic argument loads at
`0x63753be0..0x63753c5c` give the following names.

| APL register | Guest label | First 24p left | First 24p right |
| --- | --- | --- | --- |
| `+0x400` | `TAR__IN__ADDR` | `0xff050000` | `0xff060000` |
| `+0x420` | `ME___OUT_ADDR` | B = `0x1f7c1180` | B + 1920 = `0x1f7c1900` |
| `+0x42c` | `COPY_SRC_ADDR` | B | B + 1792 = `0x1f7c1880` |
| `+0x450` | `REF0_OUT_ADDR` | 0 | 0 |
| `+0x4a4` | `MBL__OUT_ADDR` | M = `0x27000000` | M + 1920 = `0x27000780` |

The target is `0xff000000 | (output_link << 16)` here. The first
24p writes are on lines 11404–11408 and 11458–11462. On the next
submission, the left and right `+0x450` words on lines 11594 and
11649 are `0x1f7c1180` and `0x1f7c1880`. Line 11639 shows the
subtraction at `0x6375474a` starting with `0x1f7c1900`. Thus the
right reference is the preceding right copy address, while the
current right copy uses a different B. This relation held after the
first job on each side. In HD both `+0x420` and `+0x42c` hold B,
and `+0x4a4` holds M.

### The two output records

The call at `0x6392c654` receives a three-halfword result from
`0x63753948`. An early store at `0x63753b0c` uses the local width.
At `0x63754200` the guest has the first size bank's height and width.
For IDs 0 and 19, `0x6375421e` and `0x63754220` write **3840 to both widths**.
The caller writes `3840,540,3840,540` at `P+0x156..+0x15c`. HD
returns `1920,648,1920,648`. The first bank's height has survived.

The full record at `S+0x170` points to `P+0x1c` at record `+0x10`.
The split task copies all `0x108` bytes to `S+0x68` at `0x63919548`.
When the first halfword of `P+0x10c` is not `0xffff`, it changes
the copy's owner to `P+0x10c` and populates the fields below.
The first 24p copy is observed at line 11469. The original record
remains intact in Unicorn. The HD path uses `S+0x4c` for the full
record and does not take this split copy path.

| Record | Owner | `+0x24/+0x26` | `+0x2c/+0x2e` | `+0x34/+0x36` |
| --- | --- | --- | --- | --- |
| HD full | `P+0x1c` | 1920×1080 | 1920×1080 | 1920×1080 |
| 4K full | `P+0x1c` | 3840×2160 | 3840×2160 | 3840×2160 |
| 4K copy | `P+0x10c` | 3840×540 | 3840×540 | 3840×540 |

Both intervening pairs of halfwords are zero in these replay windows.
In Unicorn the split caller passes the copy to `0x6392ad94` with r0 = 0
and then the full record with r0 = 3. HD passes the full record with
r0 = 0. The words at `0x643599f8 + 4*r0` are zero in the fixture.
Each invocation takes the branch through `0x6392a6d6` and returns
before consuming the record. The QEMU profile ends its job checks
before these calls. Neither delivery nor rejection in a scheduled
guest can be inferred from this control.

### Address spacing is not an allocation measurement

In the 24p recording the distinct B values were `0x1f7c1180`,
`0x1f9bb580` and `0x1fbb5980`. Six distinct M values started at
`0x27000000`, spaced by `0x7e9000`. At 30p the first two B values
and all six M values appeared. HD also started at these first B
and M values but used two B and ten M values spaced by `0x1fa400`.

Both extractions' `0800_appli/setting/DmmConfig.bin` matched
`3e68b4f482ba24fceea1b572c8e2c5ee132f3fdd93ade64e634df47448bd3abd`.
[parse_dmm](../../tools/research/idtdmm_indexer.py) gives the unit row
offsets below. For an independent check, read little-endian words at
the last two offsets per row in that same file. Each pair starts at the
extent ID in a 20-byte child entry. The table gives the first match
for each ID. The layout is described in the
[DMM table census](0870-dmm-592-unit-census-a7m3-parse-and-live-proc-udm-units.md).

| Unit | Unit row | Extent ID | ID offset / following word offset | Following value |
| --- | --- | --- | --- | --- |
| `0x293` | `0x11a90` | `0x38c` | `0x664c / 0x6650` | `0x184400` |
| `0x295` | `0x11ab0` | `0x38e` | `0x6ebc / 0x6ec0` | `0x1fa400` |
| `0x2d8` | `0x11dc0` | `0x3f0` | `0x66c4 / 0x66c8` | `0x1fa400` |
| `0x2d9` | `0x11dd0` | `0x3f1` | `0x71b4 / 0x71b8` | `0x7e9000` |
| `0x20221c` | `0x10bec` | `0x127` | `0x5cec / 0x5cf0` | `0x6540` |

The 4K numbers equal `3840 × 540` and `3840 × 2160`. The HD
counterexample matters. Unit `0x293` has `0x184400` in this table
and in the [mode-0 grant replay](2803-idtdmm-d2b-avcam-rendezvous-grants.md),
yet the two observed HD B values differ by `0x1fa400`. A difference
between base addresses cannot prove the allocation size, bytes per
sample or row pitch.

## Verification and limits

The [replay](../../tools/research/spica_stripe_replay.py) uses the
bounded Cortex-A9 machine from [E3000001](3000001-spica-movie-tap-aif.md).
Only the updater image is required. Each trial starts a fresh VM.
Instructions, literal pools, GOT, service table, AIF table and the page
containing diagnostic level 3 at `0x64556594` stay read-only. MMIO pages
are passive storage. Explicit fixtures include the task and stack, open
slots, RC dimensions and handles, link numbers and address words. No image buffers
are mapped. No guest instruction, callee return or OS service is patched.

The windows preserve these boundaries.

- The two open-time diagnostics between `0x63a1a024` and `0x63a1a03e`
  are outside the replay. The open prefix ends before IRQ installation
  at `0x63a1baf6`.
- The share site and the later record builder are separate. The RC
  window ends at `0x638fc662`. The next runs from `0x638fc67e` to
  the call at `0x638fcaf6`.
  No RC service result is supplied. The caller resumes at its own
  post-RC address with callee-preserved registers.
- The movie prefix ends before `0x6392d7ac`. The geometry window
  starts on the initial-tag bypass at `0x6392d89a`. The caller packet
  and the hardware routine are tested separately. The subdivision
  window reaches the unbound diagnostic BLX at `0x635dd4bc` with
  r4 zero and LR `0x63a1c01f`. Two independent image channel windows
  start at `0x63a1be88` and `0x63a1be94` with the caller's saved
  registers. Both end before `get_tid` at `0x639b1220`.
- The first APL window ends before the DMM call at `0x6375458e`.
  A separate window starts at `0x637545a4` with the address field
  supplied in RAM. The second APL call executes through the end of
  the two-iteration loop. The copy window starts at `0x63919540`
  after the intervening call. The offer windows start at `0x639195a0`
  and `0x63915d84`. QEMU observes the actual DMM return and both APL
  invocations in the scheduled task.

The twelve HD, UHD and table-control trials compare register and mutable
memory digests with and without observation hooks. Each HD trial uses
24 windows and each split trial uses 42. Separate changes
to the ME, MBL and MV bases distinguish `+0x420/+0x42c`, `+0x4a4`
and `+0x434`. Replacing only the second packet's MBL input leaves
the right `+0x4a4` on the saved first base plus 1920. Repeating the
copy with an invalid owner leaves all 66 words identical to the full
record. A history control places one prior entry using `0x63752ae4`.
For right inputs 128 and 129 the address at record `+0x28` is 0 and
1 respectively. The former stops before the diagnostic call.

The `left-link` control changes only the first input link in the
unzoomed 4K fixture from 1 to 3. Comparing all 1,864 passive MMIO
stores in order, including repeated addresses, gives one difference.
At `0x639afa8c` the word at `0xf3811200` changes from `0x10802` to
`0x30802`. This isolates the link operand in the windows tested.
It does not equate two complete recordings at different zoom settings.

An initial invalid-owner repeat ran into the previously translated
`0x639195a0` block and faulted on its first load. This address became
the new exclusive end after serving as the offer window's entry.
The verifier now flushes Unicorn's translation cache before the repeat
and requires the exact end PC. No RAM or instruction bytes are restored.

The first exploratory windows used E3000001's diagnostic filter.
Restoring level 3 in that layout led to a fetch at zero through
`0x635dd4bc`. The final windows keep level 3 and verify the service
boundary instead. All eleven trials in that comparison retained the
same geometry and addresses. The link-only control was added afterwards.

The split-only controls give `(1920,1920,1920)` for job 1 at 3840,
`(2048,1920,1940)` for job 4 at 3860 and `(1984,1856,1985)` at
3841. The 4096×2160 table control selects IDs 1/20, widths 2112
and a right addition of 2048. These are isolated input controls.
No 4096 recording or alternate firmware mode is claimed.

### Inputs and setup

Two independent ILCE-6400 v2.00 updater extractions matched the
16,674,456-byte `av-cam.bin`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
Thumb addresses use base `0x635c6000`. The read-only discovery index
had SHA-256 `04a002dc1ed5d249cc9e4e576a0cac8900c4f11c112c29496ea021a4427ac362`.
The code and image operands were checked directly. No external
ledger or cross-body register assignment is required.

Use the [E3000003 package and capture setup](3000003-spica-scheduled-movie-taps.md#inputs-and-setup)
with a prepared QEMU 11.1.3 tree. `UPDATER` names `firmware.tar_unpacked`,
`DATA` the packaged manifest directory and `QEMU` the source tree.
`PLUGIN` names the pinned, prebuilt v7 observer. For a new host the
[recorder](../../tools/native/spica-wbi/README.md) can build the same
source by omitting the plugin argument. The measurements used the
existing plugin, a rebuilt board and Rust 1.100.0 on macOS arm64.

```sh
set -eu
umask 077
export ALPHAPRISM_EMULATORS="$PWD"
crate=tools/native/spica-wbi
python -m tools.research.spica_stripe_replay "$UPDATER/0700_part_image/dev/nflasha3_unpacked/av-cam.bin"
python -m unittest -q tests.test_spica_stripe_replay tests.test_spica_qemu_capture
cargo test --locked --manifest-path "$crate/Cargo.toml"
cargo build --release --locked --manifest-path "$crate/Cargo.toml"
mkdir -p artifacts/analysis
work=$(mktemp -d "$PWD/artifacts/analysis/stripes.XXXXXXXX")
for mode in hd 4k24 4k30; do
    python -m tools.research.spica_qemu_capture --updater "$UPDATER" \
      --data-dir "$DATA" --qemu-dir "$QEMU" --plugin "$PLUGIN" \
      --mode "$mode" --profile stripe --zoom off --out "$work/$mode"
    "$crate/target/release/spica-wbi" "$work/$mode"
done
python -m tools.research.spica_qemu_capture --updater "$UPDATER" \
  --data-dir "$DATA" --qemu-dir "$QEMU" --plugin "$PLUGIN" \
  --mode 4k24 --profile stripe --zoom 2x --out "$work/zoom24"
"$crate/target/release/spica-wbi" "$work/zoom24"
```

The Unicorn CLI output including the final LF matched on Python 3.15.2
and optimized Python 3.13.18 with Unicorn 2.1.4. SHA-256 was
`036bfa063dcb6ce9d6c11b9fc6d4ea31e1809ba93bda714eeeb26d3805956b01`.
Capstone 5.0.9 (Python module version string 5.0.7) and LLVM 23.1.5
agreed on instruction lengths, mnemonics and operands at all 64
[probe sites](../../tools/native/spica-wbi/stripe.tsv) after normalizing
register aliases, number bases and PC-relative branch targets.
For sorted unique PCs, hash ASCII `"%08x:%d\n" % (pc, length)`.
The resulting SHA-256 was
`fbd92b01d290dfc2b55194f5549d51080e0b4113ee279eed0d230fa39cd53430`.
Use a fresh LLVM disassembler per sparse site. A reused Thumb
context initially rejected `0x635d9b2e` and `0x6394a084` across
gaps in IT blocks. With independent contexts, both decoders and
Unicorn agreed at all 10,137 visited PCs (9,955 Thumb and 182 ARM).
The replay reports this count by mode. Its `sites.pc_length_sha256` was
`6ec9d508ba0b9c7fcfa04c0e652c8ba80495fcb2c20a099efae313cc794df157`.

### QEMU receipts

| Input | SHA-256 |
| --- | --- |
| QEMU system ARM | `98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50` |
| `qemu-img` | `d5c337de898e00c7757080647f5c1e2be217b69247c5fef6a6a3ab9560b232ad` |
| `qemu-io` | `2a9d03b438a5b026f395e2cf8f9d953f660ff902bf1e31e37d84d4eeaa449b07` |
| Packaged manifest | `bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148` |
| v7 observer | `e9cddff7f9f5b407a5d4d1b463ff1aea7156681dbc10abe5d822d36132dc4075` |
| `stripe.tsv` | `8a26176e7790f40169feb75b3fe3170bee42de40f2222891f6e749f4684cd27e` |

Each boot starts from the original guest menu and uses panel keys
through QMP. The recorder checks all 77 manifest inputs, eight
outputs and four RAM bytes at each probed PC. The trace has an
85,000-event ceiling and a 370-second wall bound. The
[reader](../../tools/native/spica-wbi/src/stripe.rs) uses the matched
instruction VA, stacks, parameter addresses and return sites. It
requires the last complete stripe and the APL continuation. The
vCPU label is not used for ownership. All line numbers are one-based
in the complete trace.

The shutdown check originally waited for the APL continuation.
Before the ×2 control it also began checking for a subsequent DMM
share with the movie caller's return address. All four original tails
pass the final check. No trace was trimmed.

| Setting | Events | Jobs | SPICA calls | First job lines | Lines before MOVIE presses |
| --- | ---: | ---: | ---: | --- | --- |
| HD | 22621 | 109 | 109 | 12730–12793 | 12222, 20355 |
| 4K 24p | 22398 | 59 | 118 | 11350–11470 | 10491, 19008 |
| 4K 30p | 28598 | 66 | 132 | 16078–16198 | 15300, 25184 |
| 4K 24p ×2 | 32909 | 72 | 144 | 19930–20050 | 19161, 28911 |

| Setting | `capture.json` SHA-256 | `trace.jsonl` SHA-256 |
| --- | --- | --- |
| HD | `febc2b5002e4f7cd46f126169a19fde6ce1aa82286909dd8020ff7d9d9deb071` | `c42fe3adb542a230a3c5e1b3e58086525c2ff2415e177c35cb15fc6e77dc8b22` |
| 4K 24p | `6996ed667399f192ad1434233bb5aaee27dfa0771aeebdbe1077a4acbc32c948` | `f5b684954011d5555a6a48d3d79b39c75651639081946b87c6b0d8a2128281aa` |
| 4K 30p | `1044dfab4afee988471a833b99f8008d30c55d70d3d3fa97cf907c6ab263d52d` | `7ec7bbc082dfac099852d165f3a19431cde99d222cb71cd8f7ad839796538848` |
| 4K 24p ×2 | `2151a98d3039af8d139fcc9cd986e1e7cd35b8b009a6601586d9abdb9ec975bc` | `6c98c36a2242cd78e8e9f365a365724bf562cad4ec3b03232d8e8b92bda88974` |

The three unzoomed runs contain 234 jobs and 359 SPICA calls. With
the ×2 control the totals are 306 jobs, 503 SPICA calls and 106,526
trace events. All 58 retained RGB screens reproduce the original PPM
hashes. The red REC overlays show XAVC S HD 60p 50M, XAVC S 4K
24p 60M, XAVC S 4K 30p 100M and 24p 60M with digital zoom ×2.
For a regression check the reader also reproduced the
36 original [E3000003 reports](3000003-spica-scheduled-movie-taps/captures.csv)
without changing any of those captures.

For an independent check on the three share units, in the six earlier
`tasks` traces follow the calls to `0x6394040c` between the first
share and RC. Match LR `0x63940c6f`, SP `S-0x88`, r4 equal to each
record pointer and r1 equal to the same key. The unit in r0 follows
the order above in 430 HD, 211 24p and 225 30p jobs. For example,
`tasks24` lines 13903, 13912 and 13919 precede RC at 13926.
Those traces do not supply the APL stores.

The observation intervals do not measure throughput. The displayed
REC overlay verifies the guest state. No synthetic image
content, modeled completion, hardware fetch, actual clip, blend,
chroma layout or encoded output is used as evidence. No live camera
was accessed. No maturity grade or delivery verdict changes.
