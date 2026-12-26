# E1600003 — The ILCE-6400 IDT sum map and its miniRAW input

2026-12-26. ILCE-6400 2.00, packaged build 8.2.5.7. Offline only.

**The 44 × 30 halfwords at PA `0x1679a390` are the IDT sum map.**
The firmware names the field twice. It reserves one plane inside DMM
unit `0x20600`, independently switches two miniRAW inputs in unit
`0x80020500` and posts an IDT job with both addresses. After Movie,
the job describes **48 × 26 at the same PA**. The caller bypasses the
grid reader, so its local copy still describes 44 × 30.

The strongest candidate for the missing row transfers is **slot 11 of
`idt_cam.bin`**. The ARM path below ran in Unicorn and QEMU. The
controller section is a separate, testable interpretation of the image.
The numeric reduction from miniRAW to the local row remains open.

## Address and identity

The [allocator replay](2774-idtdmm-d1b-idt-register-two-sided-replay.md)
and [literal grants](2786-idtdmm-d2b-avcam-wrapper-literal-grants-replay.md)
establish the allocation context. The new replay starts with
[IDT initialization](2777-idtdmm-d1a-idt-block-handoff-whole-image.md).
The call at `0x63b39086` in `0x63b38fd0` reaches `0x63db2386`, which
calls `0x63b3aa14` and `0x63b3ab10`. Both pass the literal unit, count
one, r3 zero and a stack word of 5 to `0x63940be4`. The last argument
alone does not establish an active allocation rule.

| DMM unit | Request and device store | Result in this build |
| --- | --- | --- |
| `0x20600` | `0x63b3aa32`, `0x63b3aa3e` → `0xf30317c4` | `0x16796000` for `0x25800` bytes. Copy at `0x643d17d8`. |
| `0x80020500` | `0x63b3ab2a`, `0x63b3ab40` → `0xf30317c0` | `0xfe413e80` for `0x5e000` bytes. Second half at `0xfe442e80`. |

The two RAM triples (unit, PA, bytes) start at `0x643d16d0` and
`0x643d1028`. Treat these PAs as observations for this allocation
state. The instructions use the returned addresses.

Let B be the first grant and L be `0x643d1438`. At `0x63b3a7cc`
av-cam loads B from the RAM copy. The adds at `0x63b3a7e8/7f0` and
the store at `0x63b3a7f4` put B + `0x4300` + `0x90` into L + `0x44`.
The adjacent entries bound the layout.

| Field in L | Offset from B | IDT upload field | Firmware diagnostic |
| --- | --- | --- | --- |
| `+0x3c` | `0` | `+0x150` | `4cmap` |
| `+0x40` | `0x2d08` | `+0x154` | `hmap` |
| `+0x44` | `0x4390` | `+0x158` | `smap` |
| `+0x48` | `0x4ed8` | `+0x15c` | `ccout` |
| `+0x4c` | `0x4f28` | `+0x160` | `ecout` |

The first three intervals measure `0x2d08`, `0x1688` and `0xb48`
bytes. These equal 48 × 30 cells at 8, 4 and 2 bytes respectively
plus eight bytes each. The packed CPU outputs are `0xb40` apart.
Neither the interval nor the output stride is the active sample count.

- At `0x63b39b94` the argument to the `smap` format at `0x63f7643f`
  is exactly L + `0x44` dereferenced.
- The check at `0x63b33db4` passes the staging record to
  `0x63db2084`. Its call at `0x63db20a2` passes record + `0x114`
  and + `0x150`. The `summap.adrs` diagnostic at `0x63f751d0` gets
  the second pointer's word +8 at `0x63b31904`. The replay evaluates
  both argument setups up to the call instructions. It also checks
  that clearing only the sum-map pointer in a scratch copy makes
  `0x63b318a8` report `0x04000000`.

**A nonzero neighbor.** The checker loads a different pointer at
`0x63b318e6` for `shade_map.adrs` (`0x63f7517f`). This is upload
+`0x14c`, from L +`0x38` at PA `0x1679b000`. At `0x63b3a4b0`
av-cam passes it to `0x63b303b8`. The latter can copy a supplied
table or fill `0xb40` bytes. In the linked test the fallback at
`0x63b30434` writes 1,440 halfwords of `0x80`. All 20 RAM samples
contain the same values there. That match alone cannot identify
which branch supplied them in QEMU.

The other function at `0x63b37f3c` reads back B from `0xf30317c4`.
The grid reader calls **`0x63b37f24`**. These adjacent entries have
different sources.

## Original ARM path

1. **Select the miniRAW bank.** `0x63b3ab3a..5c` computes
   `(size >> 1) & ~3 = 0x2f000` and caches the two PAs at
   `0x643d1818` and `0x643d1a50`. In `0x63b397fc`, argument zero
   restores the previous index from byte `0x6449a9ee`. The observed
   argument was one at all 153 calls from `0x63b3b6f2` in S2.
   Byte `0x6449a9ed` selects the PA stored at
   `0x643d152c + 0x60` by `0x63b39828`. The routine saves the
   index and toggles it with XOR 1.
2. **Program the transfer.** In `S_KickFOPD` (`0x63b384ec`),
   `0x63b38814` loads that PA. `0x63db2920` enters `0x63db2902`
   with the output advanced by 16. It stores the PA at +`0xc` and
   `2 × width × height` at +4 from the geometry at `0x6441262c`.
   `0x6376843a` passes channel 18 through `0x63cd2b62` and
   `0x639b1198`. The [AIF table](5001-avcam-s2c-aif-pqd-pages-and-trk-contracts.md)
   row at `0x63e2374c + 18 × 12` gives `0xf3020280`. The error
   path at `0x63768440` names **PBL W0** (`0x63eed176`).
   `0x63768724` writes `width << 16 | height` to `0xf30317c8`.
   Stores at `0x639afa78/88/8c` write size to +`0x24`, PA to
   +`0x20` and 2 to +0. The enable store at `0x639afc3c` writes 3.
3. **Stage the selected input.** `0x63b39ea6` copies `0xe4` bytes
   from `0x643d152c` to `0x643d18d0`. In S2 the selector at
   `0x63b3b52c` was zero, choosing the direct copy at `0x63b3a1b4`
   into `0x643d16f4`. The alternative goes through `0x643d1a58`.
   The staged word +`0x60` goes to L +`0xc` at `0x63b3a39e` and
   into the IDT input at +`0x120` via `0x63db1dc2` and `0x63b33fa0`.
   This is the `miniraw.adrs` operand of the same address checker.
   The failed allocation path at `0x63b3ab60` also names miniRAW.
4. **Build and upload.** `S_SetIDTSA` at `0x63b37978` calls
   `0x63b332d0` at `0x63b37ad6`. The width and height bytes at
   +`0x13c/13d` come from `0x63db1e1a`. `0x63b33488` stores the
   sum-map PA at +`0x158`. The nearby writes at `0x63b334bc/c6` put
   ecout and ccout into `0xf30317d4/d8`. They are different buffers.
   For index i at `0x643d04ec`, the CPU source
   is `0x643d0890 + 0x16c × i`. The destination is
   `align_up([L+0x54] + 0x16c × i, 0x80)`. The copy at `0x63b33f46`
   writes `0x16c` bytes. `0x63b33f82` stores the converted PA again
   at +`0x158`. The call at `0x63b33fb4` reaches `0x63cd2db8`,
   which sets index `0x23` for the word store at `0x63778e0a`,
   giving `0xf303108c`.
5. **Publish the prior descriptor.** At `0x63b37b28` the caller
   reloads L +`0x44` for `0x63b3ea7c`. This writes a 32-byte
   descriptor in `0x643d19b4 + 0x30 × W`. W and R are bytes
   `0x6449a9ef` and `0x6449a9f4`, initialized to 1 and 0.
   On the first active kick byte `0x6449a9df` is clear. On subsequent
   kicks `0x63b393ea` calls `0x63b3ebd0` to copy 32 bytes from slot R
   to `0x643d1b58`. Then `0x63b3eba8` advances both indices modulo two.
   In M1 and S2 the first job with new geometry still published the
   old geometry. Both slots point to the same numeric plane.
6. **Issue the request.** `S_KickIDTSA` at `0x63b392b0` calls
   `0x63b3f190` at `0x63b39454`. The call at `0x63b3f1da` reaches
   `0x63779240`, which reads `0xf303000c`, ORs in **2** and stores
   at `0x63779248`. The traced store operands were 3 and `0x10003`.
   Neither operand sets bit 2.

Three different records carry the same PA. The second row's pointer
order differs from the first and third.

| Register | Posted PA | Sum-map field | Other fields |
| --- | --- | --- | --- |
| `0xf303108c` | `0x1679dd80`, `0x1679df00` | `+0x158` | miniRAW PA +`0x120`, width and height halfwords +`0x128`, grid bytes +`0x13c` |
| `0xf3031098` | `0x1679e100`, `0x1679e180` | `+8` | mode, 4cmap, smap, hmap. `0x637691de` writes the four words. `0x63769534` switches indices at `0x641e2e84/2ea4`. |
| `0xf30310b0` | `0x167a1d80` | `+0x10` | `mapRC_in` at `0x63b39c22`. Geometry twice, 4cmap, hmap, smap. Device store `0x63b3a8c4`, pointer store `0x63b3a8fc`. |

**The two bank selectors can disagree.** The MSA builder recomputes
B + `0x4390` at `0x63b3a6a8..ba`. `0x637691d4` reads the write index
at `0x641e2e84` to select from the two-entry VA table at `0x641e2e7c`.
`0x63769534` swaps the roles of the indices and posts the filled bank.
At reallocation `0x63769132` reuses the current MSA index at
`0x641e2ea4`. The IDT input index restarts at zero. S2 and M1
respectively had 35 and 33 posts before the second grant. In both runs,
the first post after it pairs **`0x1679dd80` with `0x1679e180`**.
Assuming the two selectors always agree failed on both traces.

## What feeds the miniRAW bank?

On the path from `0x63b386f6` through `0x6376873c` and
[`0x637686c4`](5003-avcam-s2d-craw2-rcraw-prc-mmio-and-codec-tags.md)
the geometry calculator `0x63767774` receives the rate field, area and
aspect from X = `0x643d152c`, offsets `0x64`, `0x68` and `0x42`.
The observed geometry option at `0x6449a9e1` was 1 at each pause.
F1 saw `0x63b8cb60` pass 1 through `0x63db243e` to the store at
`0x63b3c460`. The linked test uses that same setter.
On this path `0x63b3cfea..0x63b3d006` copies the input area from
X +`0x1a..0x20`. The two rate arguments 1 and 0 both reach
`0x63b39ac4` as 1, via the lower bound at `0x63b3b90c`. Row 1
of the table at `0x63e3bf58` gives zero for X +`0x64`.

| Phase | X +`0x68` area and origin | Counts at `0x64412630` | `0xf3020d44` | `0xf3020d60/64` | `0xf3020d68/6c` |
| --- | --- | --- | --- | --- | --- |
| Early | 1996 × 570 at (4, 2) | 5 × 2 | `0x10004` | `0x489 / 0x4c0` | `0x40002 / 0x7cf023b` |
| Preview | 1996 × 800 at (4, 2) | 5 × 3 | `0x20004` | `0x489 / 0x471` | `0x40002 / 0x7cf0321` |
| Movie | 1996 × 1122 at (4, 6) | 4 × 4 | `0x30003` | `0x532 / 0x564` | `0x40006 / 0x7cf0467` |

The calculator produces a ten-byte size record at `0x6441262c` and
a 44-byte register parameter block at `0x641e2d34`. The latter matches
the QEMU RAM samples byte for byte in all three cases. At
`0x63cd2696/26bc` the two counts become count minus one. The caller
copies the block at `0x63768706..14` and selects register set 0 at
`0x637687c6`. The table at `0x63e06a80` gives `0xf3020d40`.
`0x63cd4fe6` writes the two counts minus one, packed y high, x low.
`0x63cd503a/5058` write inclusive bounds, **x high and y low**.

F1 records all 74 sequences from call site `0x63903e86`. The three
rows above occur 13, 37 and 24 times. Every register set 0 matches
the corresponding parameter block. The two AIF loop words at
`0xf30202a8/ac` are written as zero twice per application. On the
traced path the channel-18 enable precedes the writes of 1 at
`0xf3020d10` and `0xf302051c` (stores at `0x63cd5066` and
`0x63cd4fc6`). The stage copy follows. The IDT side writes the packed
dimensions again to `0xf30317c8` at `0x63b3a4ae`. All 221 such
stores match the last staged size. The parameters do not identify
sensor pixels.

## Which geometry does the CPU read?

| Aspect selector | miniRAW geometry | AIF bytes | IDT grid | Packed row | Active bytes |
| --- | --- | --- | --- | --- | --- |
| 1 | 352 × 240 | `0x29400` | 44 × 30 | 88 | `0xa50` |
| 2 | 384 × 208 | `0x27000` | 48 × 26 | 96 | `0x9c0` |

At `0x637677ba` the miniRAW table is `0x63e467d6`, four bytes per
selector. The uploaded +`0x12e` selector also reaches `0x63db1e52`
at `0x63b334c8`. The grid sizes are explicit constants.
`0x63b2d914` checks the available size before publishing the two dimension pairs at
`0x6443e112`. In M1 the width comparisons at `0x63b2da08` were
352 versus 236 or 384 versus 256. The heights at `0x63b2dd34`
were 240 versus 160 or 208 versus 140. None took the small-size path.
The observed factor of eight need not apply to other inputs.

The caller at `0x63bc77da` passes `0x643f0f38` to `0x63dba9b6`.
The latter tests whether the word at +`0x2d8` (`0x643f1210`) lies
in 1..3. A true result skips the call at `0x63bc77e4`.
On the other path `0x63babd98` supplies `0x643f5054` to
`0x63b37f24`. With `0x6449a9db == 1` and a non-null destination,
`0x63b3edd4` copies the published descriptor into this cache.
The count is the product of halfwords +8 and +`0xa`.
`0x63c01d7c(PA, 0x10, 3)` returns `0x7679a390` in the
[uncached window](2776-idtdmm-d1a-idt-load-pa-backup-and-noncache-window.md).

## Candidate IDT controller path

These are **file offsets and inferred local addresses** in the pinned
`idt_cam.bin`. The [section parser](2759-idtdmm-d1a-idt-cam-segment-tables-and-header-classes.md)
establishes the file layout. The [bounded evaluator](../../tests/idt_summap_fragments.py)
tests a proposed decode of selected little-endian 16-bit sequences.
For example, the middle eight bits of a `5iiR` halfword select a word at
`(pc & ~3) + 4 + 4 × ii`. A `4iiR` selects a halfword at
`pc + 4 + 2 × ii`. The assumed `6nSD` and `7nSD` forms read and write
a word with displacement `4 × n`. The tests reject unknown instructions,
undeclared data and register reads, back edges and steps outside a slice.

- With the image PA supplied at local `0x48160`, file `0x37c..0x3d2`
  uses header +`0x1c` and the directory at `0x2b080`. It builds a
  table at `0x8500`. Four separate sequences at `0x5fa`, `0x95ac`,
  `0x9d26` and `0x10218` describe 512-byte header transfers to
  `0x7a00` for slots **10 → 11 → 14 → 12**. The class-B prefixes
  independently reproduce the segment-table pointer, payload start,
  group 2 and slot number. This checks links across the dispatch
  fragments without executing a loader or answering its waits.
- Slot 11 starts its first segment at `0x9750`. At `0x9c7c..0x9cc8`
  the candidate bank read is local `0x5008c`, matching the low offsets
  of the ARM register above. The sequence sets up `0x4a030000` for
  the bank and describes a transfer to `0x102a0` with both size fields
  `0x016b0000`, consistent with `0x16c` bytes.
- Given the actual ARM-produced record as a separate input, the
  fragment at `0xa114` reads offset +`0x124`, width +`0x128`
  and height +`0x12a`. The first two are equal in every sampled job.
  At `0xa194..0xa1bc` the code binds +`0x120` to `0x4a040000` and
  substitutes that alias. The first record at local `0xefc0` pairs
  the alias with `0xe800` for **two miniRAW lines**, length fields
  `(4 × offset - 1) << 16`. `0xa642` doubles the offset to a byte pitch.
- For even line k, `0xa8b4..0xa9c2` describes the next pair at
  `0x4a040000 + (k + 2) × pitch`. Local `0xe800` and `0xf000` alternate.
  The operand at the call at `0xa9c4` is the other buffer, together
  with width, k and `0x212c`. With the increment at `0xac04`, 120
  pairs of 1,408 bytes or 104 pairs of 1,536 bytes account for
  exactly the two observed AIF sizes. The test stops at the last
  in-image pair. It makes no prediction about draining or prefetch
  beyond the image.
- At `0xa638/63e` the base for the grid fields becomes record +`0x13c`.
  `0xa7f4` reads the original +`0x150` PA for the work window
  `0x4a000000..0x4a02ffff`. `0xa80c..0xa820` then rewrites all five
  map and output addresses with local aliases. In particular `0xa810`
  selects the word at `0xa938` and `0xa816` puts `0x4a004390` at
  +`0x158`. Substituting another non-null +`0x158` in a scratch copy
  leaves this result unchanged. Under this interpretation the window
  base comes from **+`0x150`** even when the old +`0x158` changes.
- At `0xaa20..0xaa2a` the local address `0xf980 + (phase << 11)`
  goes to `0x40288`. The three row records at `0xf7c0/d0/e0` step
  by 8, 4 and 2 bytes per column respectively. In the last record,
  `0xab4c` reads the rewritten +`0x158`. For one-based row j and
  width W, `0xab56..0xab5c` and `0xabd6` produce
  `0x4a004390 + 2 × W × (j - 1)`. The next word is the local
  address with bit 31 set. Both size words are `(2 × W - 1) << 16`.
  The list pointer is at `0x48234` and `0xabfc` writes 1 to
  `0x48230`. The tests check every row with each of the two supplied
  phases. The corresponding last row starts are PA `0x1679ad88`
  and `0x1679acf0`.
- The second input window at `0x4a080000` uses +`0x14c`
  (`0xa1ec..0xa208`). Phase starts at 1 (`0xa814`). Under the
  proposed XOR decode, with initial words `0xffe0 = 1` and `0x107e0 = 0`, the
  next shade address advances 192 bytes from the initial address,
  `0xa896` toggles phase and `0xa8a2` clears the flag. The other
  branch skips those stores. The initial zero at `0x107f0` skips
  all row stores at `0xaa40`. A separate comparison at `0xaa4e`
  rejects a row above the uploaded height. It supplies no lower bound.
  The tests evaluate
  these branches separately from the row calculations.
- Slot 14 uses `0x500b0` and reconstructs the same alias at record
  +`0x10` (`0x1017a`). Slot 12 uses `0x50098`. Its mode-indexed
  tables at file `0xc934/938` give widths 40, 44, 48 and heights
  30, 30, 26. At `0xc480..0xc494` the arguments include
  `0x4a004390` and `2 × W × H`. In the helper at `0xbe70` the two
  endpoint stores put `0x4a004390` and **untagged** local `0xe800`
  at `0x2fa8/2fac`. This is consistent with slot 12 reading a complete
  plane after slot 11's tagged local row transfers.

**A narrower candidate for the numeric operation.** Slot 11 sets
`0x40280/284/288` to the three row buffers. It sets `0x40298/2a0/2a4`
to `0xfff0/107e0/107f0`. The operand `0x221c` at `0xaa36` points
to file `0x996c` under the segment's `0x2000` placement. In the
word sequence up to the next entry (`0x2450`), interpreting low
byte b as `0x40000 + 4 × b` finds each of those six registers once.
Only word **`0x640b07a2` at `0x9b14`** selects the sum-row pointer
`0x40288` by this rule. Across the complete tables, bits 24..30
cover 0..127 in slot 11 and 0..91 in slot 12, matching the second
segment sizes divided by 24. Slot 53 in another group repeats the
slot-11 table and second segment byte for byte. It uses work alias
`0x4c004390` (`0x16cfc`) and local `0x11980` (`0x17014`).
This gives a locator for further decoding. It does not establish an
instruction width or which operation writes a value.

**A falsifiable difference.** Per mode, compare the proposed slot-11
checks at `0x9dd8..0x9fa0` with the original ARM checker on 532 copies.
They agree on the unmodified input, a non-null decoy, seven separate
null pointers and all 256 values for each grid byte (40..48 and 26..30
pass). For matching offset and image width from 439 through 449,
the ARM checker accepts through 448 (`0x63b31966`). The controller
interpretation accepts through 440 (literal at `0x9f28`). The eight
disagreements per mode remain in the test. Both observed widths fit.

The input, output and row conventions thus agree at several independent
sites. Actual execution of slot 11, the local bus mapping, transfer direction,
row indicator at `0xfff0`, phase, arithmetic producing each value and
completion timing remain unverified. In particular the opaque operation
reached through the candidate `0x24fe` call at `0xaa38` was not simulated.

## QEMU observations and model gap

Four measured boots, private overlays and generated sparse virtual media.
The [manifest](1600003-idtdmm/summap.toml) pins the inputs, the three
64-site profiles, receipts, launch environments and traces. Each receipt
pins its individual RAM samples. C1 ran without a plugin. No debugger,
forced probes, guest writes by the observer, network or camera.

| Run | IDT posts (selectors 1 / 2) | Prior descriptors published | Reader entered / bypassed | RAM pauses |
| --- | ---: | ---: | ---: | ---: |
| S2, input and bank registers | 467 / 60 | 525 | 116 / 27 | 5 |
| M1, CPU RAM accesses | 117 / 52 | 167 | 29 / 23 | 5 |
| F1, FOPD programming | 171 / 50 | 219 | unobserved | 5 |
| C1, no instruction observer | — | — | — | 5 |

An earlier profile-selection run is excluded. Each trace has two
allocations of the work unit and one first post per
allocation without a publication. S2 has 153 AIF applications, 124 of
`0x29400` bytes and 29 of `0x27000`. **All 527 uploads** take the
most recently staged miniRAW address. In **151** the newly selected
address already differs. Both IDT banks use both miniRAW halves.
In S2, `0x1679dd80` received 141 and 123 of the two PAs respectively,
and `0x1679df00` received 134 and 129. F1 independently matches all
221 uploads to the staged input, including 72 that differ from the
new selection. All **40 sampled jobs**, two per pause, have the
correct geometry and +`0x158` PA. All pass the proposed controller
address checks and produce the same end addresses when supplied to
the last-row calculation. At all eight pauses after Movie the published
shape is 48 × 26 and the cache remains 44 × 30.

M1 records **38,280 zero halfword reads**, exactly 29 at each of the
1,320 addresses `0x1679a390..0x1679adde`, all from `0x63babe12`.
There were no observed CPU stores into the plane. As a positive control,
the same watch sees all 169 copies at `0x63ab80d4`, 169 rewrites at
`0x63b33f82`, 169 four-word store instructions touching the MSA pointer
and two mapRC pointer writes. Use the complete address histogram.
The v7 observer defers one memory record per CPU, including a final
read after later probe events. It cannot see a device DMA write.

All 20 pauses show zero bytes throughout the `0xb48` interval from the
sum map to the next pointer. Both full miniRAW halves are zero at all
15 S2/F1/C1 pauses. The tested build has gaps on both sides of the
miniRAW buffer.

- In `hw/misc/cxd90045_fe.c`, writing 1 to `0xf302051c` starts the
  FOPD channel. `fopd_write` saves the register words and
  `fopd_done_cb` updates status and IRQs, clearing the trigger on
  completion. Neither function computes or stores miniRAW samples.
  The flat memory tree in F1 places FOPD at `0xf3020500..0xf3020fff`,
  priority -200. The AIF region ends at `0xf30204ff`.
- The active AIF group at `0xf3020000` has live-view channel -1 and
  frame sync off. The machine connects no live-view source to this
  group. In `hw/misc/cxd90045_cam.c`, `aif_complete_mask` can clear
  the arm bit and update status without a payload. Both channel-18
  lengths exceed the 32,768-byte destination limit of
  `aif_copy_dram_to_dram`. The frame-synchronous still Bayer fill
  has its own 16,384-byte row limit. The F01 bars do not demonstrate
  sensor samples in these banks.
- The active IDT region at `0xf3030000` has priority -450.
  In `hw/arm/sony_a6400.c`, `cxd90045_rcraw_idt_write` handles bits
  0, 16 and 2..4 at +`0xc`. There is no bit-1 path that follows the
  uploaded pointers or runs the controller. Bit 0 and bit 16 can
  still be present in the same store. The bit-2 path in
  `cxd90045_rcraw_idt_fire_ch` can write a 99-cell fixture at the
  outputs in +`0x155c` and +`0x109c`. The latter was `0x1679e280`.
  Neither that fixture nor the earlier register-readback contract
  implements the sum map.

## Inputs and setup

Run from the research root with the pinned Python dependencies in
[requirements.txt](../../requirements.txt). The firmware test needs only
the unpacked ILCE-6400 2.00 updater. The linked harness checks the
[seven binary inputs](2774-idtdmm-d1b-idt-register-two-sided-replay.md),
`CX62600_UC2.bin`, `DmmConfig.bin` and `kemco.txt`. The test separately
checks `sabin/idt_cam.bin`. All ARM VAs use the updater's 16,674,456-byte
`av-cam.bin`, SHA-256 prefix `90d515cf`, loaded at `0x635c6000`. The
SQLite index in the manifest is a locator only. Both stock extractions
gave the same assertions. The `idt_cam_container --json` summaries
were identical (SHA-256 prefix `c0263771` with LF). Using CRLF gives
the earlier E2759 digest `91b36ace…`. No second checkout or private
capture is needed for the ARM and controller checks.

```sh
python -m unittest tests.test_idtdmm_summap tests.test_idtdmm_summap_traces -v
PRISM_SUMMAP_UPDATER=/path/to/firmware.tar_unpacked \
  python -m unittest tests.test_idtdmm_summap -v
```

[The linked test](../../tests/test_idtdmm_summap.py) constructs input
windows and calls `0x63b41184`, `0x63b38fd0`, the parameter setters,
one or two bank requests and `0x63b384ec` in a fresh VM. The early
case ends here. Preview and Movie continue through three set/kick
pairs each. Each complete call must return to the harness sentinel within
one million instructions. The caller slice starts at `0x63bc77da` and
must reach `0x63bc77e8` within 300,000 instructions. Register pages
are plain VM memory, so the bit-1 request here writes 2. The harness
provides memory primitives, single-thread lock operations and a clock
input of zero. Post-setup import counts are checked. No unlinked service
slot or forced kernel return is accepted on the measured path.

The preview case first reads zeros, then places a **synthetic** sequence
at the output address from the `0x1679df00` upload in Unicorn alone.
Another full set/kick pair posts `0x1679dd80` and publishes slot 0
without accessing the samples. No completion or result flag is injected.
All 1,320 subsequent reads and both halfword arrays match the
original clamp and table conversion. A zero configured floor defaults to
5. With fixture context byte +`0xaf7` set to 113, the conversion takes
`(max(5, sample) >> 1) × 113` into `0x63b4cfa0` with table
`0x63f7ab7b`. A zero sample therefore gives 5 and 2,001 at offsets
+0 and +`0xb40`. In a separate VM control word 1 leaves the
cache untouched. These checks do not establish an exposure decision.

Early isolated attempts omitted the geometry binding at `0x63b3ca80`
and faulted at `0x63b35a6a`. Incomplete dimensions reached the native
zero-divisor trap at `0x63c01de6`. Partial side inputs still produced
uploads with status bits including `0x211960`, `0x100860` and `0x820`.
The final test passes ordinary finite windows and thresholds through the
setters and checks zero status at both the validator and builder returns.
It never treats an address write alone as acceptance.

The upload word +`0x164` also carries enable bits. Omitting caller
field +`0x10` in one input variant gave 6 there despite a zero checker
return. With caller value 3, `0x63b3e374..398` sets X +`0xb/c` to 1.
Together with +`0xa` these give 7 at L +`0x50` (`0x63b3a520..536`),
and `0x63b3349c/b8` writes `7 XOR 7 = 0` to +`0x164`. Both RAM
records match the sampled path.

### Repeating the observation

Use the [packaged WBI setup](0785-qemu-f01-wbi-playback-capture-and-movie-flows.md)
with the pinned manifest, QEMU 11.1.3 and the v7 observer, macOS arm64
and Python 3.15.2 here. The exact build sources differ from the frozen
tree in still-image paths. The IDT write, channel and OPD fill functions,
FOPD write and completion callbacks, and AIF completion and DRAM copy
functions match it. Host builds may have different hashes.

1. Use `wbi_logging_trace.PackageMemory` on packaged `nflasha5`.
   At PA `0x089294c4` read the pointer, size and name pointer. Check
   `/setting/ulogio.bin` and the 3,772-byte file against the manifest.
   Supply it only to the private overlay. Use
   `qemu_media.create_sdhc_fat32_image` for a new sparse 4 GiB image.
2. Use `qemu_wbi_media_flows.build_wbi_env` with only PATH, HOME, TMPDIR,
   C locale and no Python bytecode writes inherited. Keep F01 defaults
   including no lens, still capture and Movie codec. Append
   `-net none -global cxd90045-campig.iif1-model=on` to `QEMU_EXTRA`.
   For S2/M1/F1 append `-plugin` with `qemu_tcg_trace.format_plugin_arg`,
   ring zero, the profile's limit, ordered `key:0xVA` probes from
   `sites` and `pc`, and only the listed M1 half-open PA ranges as
   `mem_ranges`. No dereferences or virtual memory watches. Bound
   each process to 540 s.
3. Use `WbiQemuSession.wait_liveview` at 5 s intervals, 38 polls
   maximum (58 for M1), for sequencer step 42 and at least 1,000
   nonblack pixels. Sample, insert
   the virtual medium, wait for the mount witness and use the ModelRepair
   screen heuristic. S2 took its low-pixel exit at poll 27. This does
   not verify a repair or recording. Wait 8 s, sample twice 1.7 s apart,
   wait 1.7 s, press Movie, wait 10 s and sample twice 2.4 s apart.
   M1 uses 12 s, 25 s and 5.5 s in place of 8 s, 10 s and 2.4 s.
4. At each sample stop the virtual CPUs by QMP. Check paused state
   and an unchanged trace length around the fixed RAM saves. Resume.
   Use PA `0x041e2000`, `0x043f5000`, `0x0443e000`, `0x04412000`,
   `0x0449a000` (4 KiB each), `0x043d0000` (8 KiB), `0x16796000`
   (`0x9280` bytes) and `0x167a1d80` (32 bytes). On S2/F1/C1 first
   verify that the flat memory tree maps `0xfe100000..0xfe7fffff`
   as RAM, then include `0xfe413e80` (`0x5e000` bytes). At boot also
   compare offsets `0x1000..0x80ffff` of PA `0x035c6000` with the
   packaged executable. The first page carries runtime bindings.

[The receipt checks](../../tests/test_idtdmm_summap_traces.py) use
`PRISM_SUMMAP_RUNS` pointing at the private directory of `s2`, `m1`,
`f1` and `c1`. Also set `PRISM_SUMMAP_UPDATER` for the controller
checks on saved jobs. Run `python -m unittest tests.test_idtdmm_summap_traces -v`.
Those digests and totals describe these runs only. No raw image, RAM,
trace or screenshot is distributed. No hardware or delivery grade changes.
