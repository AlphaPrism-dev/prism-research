# E3000007 — How APL programs two halves of one movie buffer

2026-12-27. ILCE-6400 v2.00, SPICA F03 and F04,
[U-04](../map/coverage.toml) and
[#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405).
Stock CPU code in archived QEMU runs and bounded Unicorn windows.
The board used a test pattern and codec HLE. U-04 and U-05 stay partial.

**The two 4K calls share a 3840×2160 owner.** Each core gets local
width 1984, a 1920×540 size and a 1920×2160 size. The right core
retrieves the left image entry and adds 1920 to its address. Both
programs return 3840 for the buffer and image widths. Separate HD
calls return 1920 and use only the first core.

**The strongest width check uses unequal values.** One stock lookup
returns a 1472-wide buffer and a 1440-wide image. Original caller
stores distinguish these fields even where their values coincide
in 4K. The byte pitch, pixel packing and treatment of the overlapping
columns by hardware remain open.

## Widths that the ARM caller distinguishes

[E3000004](3000004-spica-stripe-geometry.md) established the RC
intervals `[0,1984)` and `[1856,3840)`, the 128-column overlap and
the two MBL addresses. Here the original lookup, getters, installers
and store windows run for **every** key at `0x63dff1c8`, up to the
sentinel at row 19. These tests require only the updater.

| APL ID | Lookup W×H | Core +0x24 and +0x2c | DCE widths | +0x46c | Caller result, three halfwords |
| --- | --- | ---: | ---: | ---: | --- |
| 0, 19 | 3840×2160 | 1984 | 1920 | 7680 | 3840, 3840, 540 |
| 1, 20 | 4096×2160 | 2112 | 2048 | 8192 | 4096, 4096, 540 |
| 3 | 1920×1080 | 1920 | 1920 | 3840 | 1920, 1920, 648 |
| 10 | 1440×920 | 1440 | 1472 | 2944 | 1472, 1440, 920 |
| 12 | 960×540 | 960 | 960 | 1920 | 960, 960, 544 |
| 17 | 720×240 | 720 | 768 | 1536 | 768, 720, 240 |

* `0x6392c48c` takes the parameter P. P+0x14e/+0x150 supply the
  full dimensions at configuration +4. The fourth stack word
  supplies +0x34. The calls at `0x6392c534` and `0x639481e8` lead
  to the flag input and lookup. HD, 4K30 and 4K24 give raw 0, 2
  and 3. All normalize to 1. HD uses selector 1. The split uses
  2 then 3. Widths 1920, 1984, 3240 and 3264 at height 2160 miss
  all three selectors for both normalized flags. Each miss stores
  `0xffffffff` and reaches `0x637552bc` with r4 = 1.
* The early store at `0x63753b0c` puts the local width at result
  +2. The first DCE row supplies height at +4 and width at +0
  through `0x63754200/02`. After the **second** DCE call the ID
  checks at `0x63754210..32` replace both widths with 3840 for 0/19
  and 4096 for 1/20. Other rows retain the two different sources.
* `0x6392c658..74` saves the first width at P+0x156 and the second
  at P+0x15a. P+0x158 and P+0x15c receive the same first-bank height.
  Feeding those words unchanged into `0x6391955a..9c` places the
  first width in copy +0x24 and the second at +0x2c and +0x34.
  These are the numeric buffer, valid and target widths in the
  [REC layout](3000005-spica-movie-yc-handoff.md). The suffix test
  supplies a scratch owner pointer at SP+0x38, starts after the
  owner check and stops before `0x6392ce1c`. Single-core keys here
  are field controls. No scheduled split is inferred for them.

Across all 19 keys the first width equals W rounded up to 64.
Each DCE width equals that number divided by two for the paired
keys and by one for the rest. The fourth APL size word equals twice that
rounded width. The getters return table data. These equalities
do not establish a hardware stride formula. In particular, treating
the old `ccnr.out_pitch` label for core +0x2c in
[E0856](0856-spica-ccnr-register-writers-and-irq74-handler.md)
as the full movie pitch would give 1984 even on the right 4K core.

## Register programming before the start edge

The bases are `0xf3850000` and `0xf3950000`. Rows are indexed by
APL ID. The following fields distinguish the programs. The store
column gives instruction addresses in this build.

| Offset | HD | 4K left | 4K right | Store |
| --- | --- | --- | --- | --- |
| +0x24/28 | 1920×1080 | 1984×2160 | 1984×2160 | `0x6374f9de/fa06` |
| +0x2c/30 | 1920×648 | 1984×540 | 1984×540 | `0x6374fa2e/fa56` |
| +0xa0 | 0 | 0 | 1 | `0x6374fd3e` |
| +0xf8 | 0 | 0 | 1856 | `0x6374fffe` |
| +0x4a4 | M | M | M + 1920 | `0x6375058a` |
| +0x46c | 3840 | 7680 | 7680 | `0x6375043a` |
| +0x4b0 | 64 | 64 | 128 | `0x637505b6` |
| +0x1c00/04, +0x1c10/14, +0x1c20/24 | 0, 0 | 1, 2 | 1, 1 | `0x63750fa6/fce`, `0x6375101e/46/96/be` |
| +0x1c30 | 0 | 0 | 1 | `0x6375110e` |
| +0x2028/2c | 1920×648 | 1920×540 | 1920×540 | `0x639f0170/74` |
| +0x3028/2c | 1920×1080 | 1920×2160 | 1920×2160 | `0x639f0170/74` |

The core getter `0x63754fe8` reads `0x63dff7a0 + ID*0xac`.
Its +0x14/+0x18 and +0x1c/+0x20 feed the two core dimensions.
+0x68 and +0xa8 supply registers +0xa0 and +0xf8. The value 1856
equals the earlier right RC start. The CPU loads it again from
the table. The other side fields come from `0x63755088` at
`0x63dfb92c + ID*0x38`, installed by `0x63754de0` at
`0x641d541c + core*0x38`. The words +0/+4, +0x0c/+0x10,
+0x18/+0x1c and +0x24 feed the side controls above.

`0x63755004` reads `0x63dff308 + ID*0x34`. The installer
`0x63754adc` stores the row at `0x641d5494 + core*0x34`.
Its +0x0c and +0x28 reach +0x46c and +0x4b0. The corresponding
[diagnostic arguments](1796-avcam-yc-size-and-4k2k-reports.md)
name them `BASE_MBL_SIZE` and `SRC_SHFT_XPOS`. Across all lookup
keys, core +0xf8 plus the X value minus 64 numerically equals
the selector-1 address offset. The MBL address calculation has
no such addition of these two fields.

The two eight-byte rows come from `0x63e4664e` and `0x63e465a6`
plus ID times 8. Calls at `0x637541ee` and `0x6375420c` use the
[separate DCE bank table](6004-avcam-2f-all-22-mmio-pages-original-replay.md)
at `0x63e2e514` through `0x63d669ee → 0x639f0158`. Selectors 0/1
address the first core, 2/3 the second. Both widths are already
present when `0x63754298 → 0x63cb9c0a` writes 0 then 1 at +0x500.
At the MBL address store the current size and side rows have
**yet to be written** to their registers.

## One 24p pair and the next release

Line numbers are one-based in the complete `m67-60/tcg.jsonl`.

| Lines | Observation |
| --- | --- |
| 1618–1623 | The three DMM grants for key `0x48300` have handles `0x9a0`, `0x9a1`, `0x9a2` for units `0x2d8`, `0x20221c`, `0x2d9`. The first extent of the last grant is M = `0x27000000`, length `0x7e9000`. |
| 1624–1635 | P = `0x64341090`. Its three owners agree with the grant outputs. The slot is 1, the selector is 2 and the ID is 0. Packet +0x30/+0x34 hold `0x9a2` and M. |
| 1636–1641 | The separate Open uses the ME handle `0x9a0` and returns `0x1f7c1180`. Type 0 with a nonzero address takes the direct MBL path. Its saved entry has validity byte 1, handle `0x9a2` and M. |
| 1649–1669 | The MBL store uses M. Both DCE calls precede the start edge. The caller saves 3840, 540, 3840, 540. |
| 1670–1691 | Same P, owners and caller stack. Slot `0x80000001`, selector 3, ID 19. The saved left entry is read back. The right addition takes 1920 and M. |
| 1699–1720 | The right ME, copy and MBL addresses are `0x1f7c1900`, `0x1f7c1880`, `0x27000780`. Both sizes precede the right start. REC slot 1 gets handle `0x9a2`, the full extent and frame word `0x483`. |
| 1769–1770 | The next left program releases the preceding ME handle `0x9a0` with the preceding packet's +0x3c/+0x40 values. The recorded return is zero. |

The nonzero word at packet +0x34 passes through `0x637547dc`,
`0x63cb9c7e` and the type-0 arm at `0x637522ac`. On this route
`0x63c01d7c` uses 0x10 and 1 and preserves the address. The guest
keeps the low 31 bits. The right branch follows the
[per-core flag](2135-avcam-yc-size-reports-and-4k2k-flag-selection.md)
at `0x6445dfba + core` through `0x637547ba`. Its call at
`0x63754832` reads the preceding left entry from the four-slot
ring. `0x63754872` passes 19, 1 and 4 to `0x63752f40`. Changing
the third argument to 1 or 2 in isolation preserves the half-width.
`0x6375488e` adds it to M. The saved word at `0x641d53ac + core*56 + 48`
is the source of the MBL store.

**Negative controls.** With no preceding left entry the right
window reaches the diagnostic at `0x63754840`. With a zero direct
word the left window reaches the handle lookup at `0x637547ea`.
Both stop before the call. With the same valid packet and a
different previous address, the first core-table word 7 in IDs
12 and 16 clears the update flag at `0x641d548c`. The branch at
`0x637547b6` skips the MBL update and keeps the previous word.
ID 5 refreshes it. These are isolated branches, without a claim
that any of the three combinations ran on a recording task.

## Separating the other addresses

The two earlier replies at lines 1613–1617 explain the alternating
`+0x418/+0x428` pair left open in F04. The first, for unit
`0x80203264`, has base `0xfe060000` and length `0x44000`. The
second, `0x292`, has base `0xfe0a4000` and length `0x51e00`.
The original continuations store the small base at `0x641d51a0`
and two large bases at `0x641d52f0` and `0x641d52f4`, separated by `0x28000`.
The latter go to +0x4d0 through `0x6375060e`.

`0x63752868` reads count and spacing at `0x63dfb7dc + ID*8`.
For IDs 0 and 19 this gives two entries spaced by `0x1fe00`.
The right offset from `0x63dfb884 + ID*4` goes through `0x637528a2`
and the addition at `0x6375272e`. Calls to `0x63752988` from
`0x63754910/3a` select the current and previous entries. The
right previous entry loses another 256 at `0x63754974`.

| Address | First left | First right | Right minus left |
| --- | --- | --- | ---: |
| +0x418 | `0xfe07fe00` | `0xfe080c00` | 3584 |
| +0x428 | `0xfe060000` | `0xfe060f00` | 3840 |
| +0x420 | `0x1f7c1180` | `0x1f7c1900` | 1920 |
| +0x42c | `0x1f7c1180` | `0x1f7c1880` | 1792 |
| +0x4a4 | `0x27000000` | `0x27000780` | 1920 |

On the next right call the first two become `0xfe060e00` and
`0xfe080d00`. They alternate over all 98 pairs. HD has spacing
`0x13b00`. The address arguments in both other traces and paused
register samples agree. The independent ME copy at +0x42c
supplies the next +0x450 on each core.

**One transient field.** The first right call loads 17280 from core
row +0x6c. At `0x6375442a/32` the right flag is set and its byte
at `0x6445e00f + core` is zero. `0x63754444` substitutes 1080.
`0x6374fd6a` writes that value at +0xa4. Lines 1679–1680 and 1697
show the first case. Lines 1786 and 1803 show 17280 on the next
pair. The counter updates at `0x63754292` stop at two. A separate
DCD getter `0x637550fc` also uses this counter. The +0x4028/2c
program is 64×540 then 64×16740 on the left, 64×1080 then 64×17280
on the right. Neither transition changes the two DCE sizes.

## Controls on the right program

Keep the last 24p state, redirect the result to scratch space and
run `0x63753948..0x63754234`, ending before release and start.
Compare **all 851 writes** in order, including repeated addresses.
Nine experiments independently change just one saved RAM word.
For each, only the indicated register write changes. The result
remains 3840, 3840, 540.

| Saved row | Changed fields, one per run | Respective register |
| --- | --- | --- |
| Core `0x641d63d0` | +0x14 and +0x1c to 1920, +0x68 and +0xa8 to 0 | +0x24, +0x2c, +0xa0, +0xf8 |
| Size `0x641d54c8` | +0x0c to 3840, +0x28 to 64 | +0x46c, +0x4b0 |
| Side `0x641d5454` | +4 to 2, +0x24 to 0 | +0x1c04, +0x1c30 |
| Address `0x641d53e4` | +0x30 to the left address | +0x4a4 |

Now change only the **late ID** at `0x641d6488`, leaving the saved
rows unchanged. ID 20 changes +0x402c and the two DCE widths to
18360, 2048 and 2048. The result becomes 4096, 4096, 540.
ID 3 changes +0x402c and the two DCE heights to 19440, 648 and
1080. The result becomes 1920, 1984, 648. In both tests +0x46c,
+0x4a4 and +0x4b0 stay fixed. These mixed states isolate the
sources. They are outside the scheduled observations.

**Layout boundary.** If the extent were one dense byte per position,
two adjacent 1920-wide contributions per row at step 3840 would
cover its `0x7e9000` bytes exactly. Two contiguous 1984×2160 spans
starting 1920 bytes apart would end at offset 4,287,360 and leave
4,007,040 bytes beyond their union. This arithmetic can discriminate
model layouts. It cannot determine the physical byte step, encoding,
chroma layout, shift units or seam handling.

## Inputs and setup

Run the [verifier](../../tools/research/spica_apl_output.py) from
the root with the [repository dependencies](../../requirements.txt).
IMAGE is the 16,674,456-byte `av-cam.bin`, ORIL base `0x635c6000`,
SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
The first command needs only the updater. It runs 390 windows per
pass, including all 19 keys and 24 missing-key checks.

```sh
python -m tools.research.spica_apl_output "$IMAGE"
python -m tools.research.spica_apl_output "$IMAGE" "$ARCHIVE"
python -m unittest -q tests.test_spica_apl_output tests.test_spica_yc_binding
```

ARCHIVE is the parent of the following private runs. Each has
`capture.json`. The three traced runs also require `launch.json`,
`profile.tsv`, `tcg.jsonl` and the instruction pages at boot, c1record
and final. The four HD/30p runs require both banks at c1before,
c1a, c1record, c1c and c1after. The checks use 0x510 bytes per
core in the two runs without the plugin. P63 adds 64 bytes at
+0x1c00 and eight bytes each at +0x2028 and +0x3028.

| Run | Setting | Events | Tasks / core programs | REC slot 1, zero-based task range | SHA-256 of capture.json |
| --- | --- | ---: | --- | --- | --- |
| m66-30 | 4K30 100M | 12899 | 84 / 168 | 79, 0–78 | `03427905759062cb6aece0ade1520bc9883c7306870704db67cc92392a0c6ec2` |
| m66-hd | HD60 50M | 13084 | 161 / 161 | 148, 8–155 | `d8933261ce080763de2e55e82cdc04496094bc06f76d32c7e364933f3f5aa4d2` |
| m67-60 | 4K24 60M, odd phase | 12332 | 98 / 196 | 91, 0–90 | `4546f6e98f0aa7526db1166a0092b6360c7faffc7c0d4b653c63c2a9be8c88c4` |
| m65-30 | 4K30, no plugin | — | — | — | `772b4cbec2c420e226c4ec72e871fb54ca4b455d1eb0ee256b88efc488b63ac3` |
| m65-hd | HD60, no plugin | — | — | — | `94550b86d4a34044092d3b2ba905d28d421a7e96cc368a1e4aaa8c853a0c0e68` |

These are cold QEMU controls with bars, movie codec HLE, GOP fidelity,
work DMA and SA1 release enabled. The 4K executable hash is
`ede67bdb4743560cbb12041f052923110b562051d5a4ee1abc3475672fe595bc`.
The HD executable hash is
`ce14d13cbab65d9cf6451a298841a61808c7d36d30a3f1ac7e723bd99215b42a`.
The P63 and P64 layouts use 64 sites with 41 and 51 RAM operands
respectively. All 123 instruction-page comparisons matched the
updater. Each P63 paused MBL address agrees with the last store
to that core through the recorded byte position. Both sets of
controls retain geometry after the recording. A paused word alone
does not identify a launch.

**Replay scope.** The 343 tasks have 1029 associated allocation
returns. Follow the three callers by stack, DMM key, parameter,
unit, handle and extent. At `0x63940c6e` replay the recorded
return through the wrapper's stores. The caller windows retain
the dimensions, format and side arguments. The replay omits the
uncaptured P+0x141 load. The observed P+0x160 values 0, 2 and 3
never take case 1, the only arm of `0x6392c414` that uses this
byte. The 318 REC offers match by owner and by
frame word shifted left eight. These are upstream offers, distinct
from [pictures sent](3000006-spica-movie-yc-binding.md).

* P63 captures getter inputs, installed rows and register stores.
  Separate caller, ring and programming windows check 85 writes
  per program. The address assembly window retains the four
  measured words at packet +8, +0x10, +0x20 and +0x2c that it
  does not set. No prior ME release return is assumed.
* P64 captures all 172 configuration bytes and the preceding
  address packet. The zoom loads use P+0xd04/+0xd08. Keep the
  observed halfword for the omitted P+0xd70 copy. The guest runs
  from `0x6392c5ee` through the stores at `0x6392c674`. Stop
  before ME Open at `0x6375458e` and the 97 releases at
  `0x63752b7c`. Compare the call registers and resume from their
  recorded continuations. The right invocations run without either
  gap. Each program has 853 writes, ending in the two +0x500 stores.
  Five later zero writes across the three traces have LR `0x63753719`
  from the shutdown call at `0x63753714`.
* The original open-slot fixture uses the handle generator from
  E3000004. No service is run or answered. Registers are passive
  memory in Unicorn. The program does not map any image surface.

**Failed checks and limits.** A zero-filled zoom tail reached the
diagnostic call at `0x6394a1e6`. The second 4K pair
also required the missing ME release return. P64 supplies both
inputs. An initial whole-word validity check failed eight times.
The byte write replaces only the low byte of a stack word last
written by `0x63948216`. Four pairs with 65535/65535 leave
`0xff` in the next byte. At `0x639491a0` compare only assigned
fields of the selection structure. Thirteen unwritten bytes differ.
At `0x63948108` both arguments and the full 172-byte row agree.
Scratch r3 is 19 on recorded right calls and zero in replay. In a
separate test of `0x639480c6`, either bit of mask 0x42 gives 19
with identical row data. The actual flag byte was not captured.
The late-ID control initially ran beyond its new stop into a
poisoned return. Flush the translated blocks before that window.

Python 3.15.2 and optimized 3.13.18 with Unicorn 2.1.4 agreed on
separate extractions. LF JSON SHA-256 for the image-only check was
`fbab8e19a6217e6e5ee38e0803234b4b83402438bedfed0b40677b770aa71982`.
The full run compared 9820 windows per pass with and without
observation hooks. Its digest was
`53a72f78516cec03e2365f7e112add0dbe662000541700456a88ad6d3b2776fc`.
Capstone 5.0.9 and LLVM 23.1.5 agreed with Unicorn on lengths at
7348 executed starts. The sorted PC/length digest in the E3000004
format was `49844dcc96a6b2153aae03980e88350de7ec51af88d5f9328ee436106d6217ea`.
No physical transfer, stock 3:2 capability or grade change is claimed.
