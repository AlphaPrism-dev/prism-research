# E3000006 — Which movie buffer reaches the recorder?

2026-12-27. ILCE-6400 v2.00. SPICA F03, [U-04](../map/coverage.toml)
and [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405).
Stock guest instructions in three cold QEMU runs with codec HLE
and independent Unicorn windows. U-04 stays partial.

**The first address returned by the image Open reaches reader +0x3c.**
In both detailed runs the producer's first extent, the DMM reply,
the setter input and that word agree on all 461 image opens. The
separate metadata Open supplies a pointer to the SSYC packet.
[The earlier replay](3000005-spica-movie-yc-handoff.md) tested a
conditional binding using a saved HD owner. Here the guest supplies
the binding. We cannot retroactively observe that earlier exchange.

**The timing handle can differ from the first picture handle.**
The receiver gets an image format at start. SFMC checks newer rows
against a frame target before sending a picture. In one HD run all
three rows differ. The image address and the metadata index also
have different sources. The same address appears with three indices.

## One 4K frame through the original calls

Line numbers are one-based in the complete `m57-30/tcg.jsonl`.
The camera setting was XAVC S 4K 30p 100M. For each slot-1 offer the
verifier checks the parameter's 40-byte owner against the share input,
matches the full 60-byte REC row at packing and decoding and compares
the 28 timing bytes at each pin update. A parameter slot, packet
address or clock tick by itself does not identify a frame.

| Lines | Observation |
| --- | --- |
| 4352 | At `0x639195de`, r4 is parameter `0x64343c88`. Slot 1 gets its full record at SP+0x170. Record +0x10 points to parameter +0x1c. The owner has handle `0xbdd`, unit `0x2d9`, one extent at `0x287bb000`, length `0x7e9000`. |
| 4353–4356 | `0x6392a712` passes that owner to AllocShare. The call returns zero. The 40 bytes at `0x64359224` have the handle and unit but zero extents. At `0x6392a7b2`, row `0x64359a44` has presence 1, unit `0x2d9` and handle `0xbdd`. |
| 4360–4362 | The packer reads that row and timing at `0x64359654`. At `0x6392b866`, r7 points to `0x7096f700`. Its SSYC header counts six entries. The first 60 payload bytes at +0x40 match the row. |
| 4379–4381 | The metadata Open uses handle `0xbdf` and returns `0x1096f700`, length 4096. The binder at `0x6367a38a` supplies `0x7096f700` and the same length. |
| 4382–4384 | `0x6367a3ac` takes reader `0x60ad5a5c`. The type-0 parser recovers the complete row. At `0x6367a3f6` the local image object begins with `0xbdd` and its address and length arrays are empty. |
| 4385–4387 | At `0x63c16236`, the opcode-5 request carries `0xbdd`. On return at `0x63c1623a`, r0 is zero, SP is `0x60ad53c8` and the reply contains one extent. The decoded object has `0x287bb000` at +4 and `0x7e9000` at +0x34. |
| 4388–4390 | At `0x63c1672c`, r1 is `0x60ad54e8` and reader +0x3c is zero. At `0x6367a466`, only that word has changed in the 64-byte reader. It now contains `0x287bb000`. The YC parser gets the same image and timing rows. |
| 4391–4396 | The timer comparison succeeds. The metadata destination is `0x7177ae10`. The getter sees the same reader. At `0x63c3a61c`, r1/r2/r3 are index 0, address `0x287bb000` and handle `0xbdd`. |
| 4397–4398 | The staged and dispatched 48-byte picture messages agree in full. Ordinal, address and metadata index are at +0x10, +0x18 and +0x20. |
| 4402, 4409, 4471–4473 | Three timing checks use the same metadata. At `0x639d130c`, node `0x641209d8` holds the entire 40-byte payload. At `0x639d131c`, r1+0xc = `0x60ae5a98` contains `0x287bb000`. This is the last image-address boundary checked here. |

### Two Opens and the address setter

The table below gives the two detailed captures. The 384-byte Open
outputs in these sessions are outside this image analysis. The
verifier pairs every opcode-5 request with its return by order, SP,
output object, handle and reply header. It then identifies the two
calls for each reader using the caller stack and observed lengths.
See [E0866](0866-dmm-live-proc-udm-extents-margins-and-d1c-d2c-decode.md)
for the kernel-side extent format.

| Capture | Full REC offers | Image Opens | SSYC Opens for the same readers | Distinct SSYC bases | Distinct image bases |
| --- | ---: | ---: | ---: | ---: | ---: |
| m57-30 | 79 | 158 | 158 | 6 | 6 |
| m57-hd | 145 | 303 | 303 | 8 | 10 |

* At `0x6367a30e` the metadata path uses the halfword from input
  +0x2c. The call at `0x6367a37c` takes the first address, 0x10 and 2.
  In every matched case, adding `0x60000000` to that returned extent's
  base gives the binder pointer **and** the packer's earlier r7.
  This equality is specific to the captured buffers. The reader keeps
  the 20 input bytes at +0x28 and the packet pointer at +0x1c.
* The image path uses the halfword at image row +8. For each
  `0x6367a3f6` call the service arguments at `0x63c16236` are the
  request at SP+0x70 and the output at SP. The original service
  wrapper `0x6363a5d0` tests the transport, the copy, the marker at
  reply +6 and the sign of the halfword at +2. The recorded replies
  have opcode `0x8005`, status zero, the matching handle at +4 and
  marker `0x1111`. Neither run contains a failing image Open.
* The loop count comes from reply +8 at `0x63c1623c`. On these
  one-extent replies the loads at `0x63c16246/4c` use +0x10/+0x14.
  Stores at `0x63c1624a/4e` separate the address and length. With
  the outer function's SP, the object is at +0x24 and the first
  address at +0x28. The success arm calls `0x63c1672c` on this
  address slot. `0x63c1672e` stores its word to reader +0x3c.
  This address reaches the sender without the metadata translation.
* In the HD trace, lines 3656–3666 and 3680–3699 give the first
  sent image. Parameter `0x64341f38` supplies handle `0xa20`, unit
  `0x295`, address `0x27000000` and size `0x1fa400`. The metadata
  handle is `0xa22`. The same SSYC virtual address as in the 4K
  example is used here for a different image.

The detailed trials have 224 unique rows across the two runs, with
each handle unique within its run. A second HD profile, `m58-hd`,
has 147 more rows and 309 reader observations. All 309 post-setter
addresses also match their producers. This profile omits the DMM
response probes and cannot independently identify the reply loads.

## Why the first picture uses a later handle

At `0x63673f74` the early call from `0x63675fc2` sees an empty row.
The call from `0x636764c8` sees the last YC parse before start.
The subsequent call at `0x63c5763c` sees the last parse before the
timing calculation. In HD another row arrives between these uses.
Ordinals below count the **slot-1 offers** from zero. The first two
columns after the run show ordinal and handle.

| Run | Start row | Timing row | First sent row / handle | Compared main values | Sent REC span |
| --- | --- | --- | --- | --- | --- |
| m57-30 | 5 / `0xbb9` | 5 / `0xbb9` | 9 / `0xbdd` | 1496, 1498, 1500, **1502** | 9–68 |
| m57-hd | 4 / `0x9f0` | 5 / `0x9f6` | 12 / `0xa20` | 1194 through **1200** | 12–131 |
| m58-hd | 5 / `0xa20` | 6 / `0xa26` | 13 / `0xa50` | 1219 through **1225** | 13–132 |

In m57-30, lines 4140–4141, 4148–4150 and 4156 tie the start
row to the **complete** 124-byte `0x2103/0x102` dispatch. Its 116
bytes at +8 equal the source of `0x63d56170`. The 32 SFMC bytes at
request +0x2c agree with the context at `0x639c7f3c`, r0+0x798.
The buffer width and valid and target widths are 3840. Height is
2160. In m57-hd the corresponding lines are 3318–3319, 3329, 3346,
3349 and 3385, with widths 1920 and height 1080. The image fields
match [E3000005](3000005-spica-movie-yc-handoff.md)'s independent
controls. Across 371 producer rows, none of the buffer, image,
valid or target widths is 3240 or 3264. The message carries the
metadata array address and count. The 60-byte REC row stays outside
that message. M58 samples the start row and only 48 bytes at dispatch.

### Row selection

After the timing sample, each call from `0x6367ae9a` opens a fresh
reader at caller SP+0x4c4. For the adjusted path the call at
`0x6367b252` passes timing at SP+0x540 and the image at SP+0x504.
With nonzero image byte +0x10, `0x63c16eb4` returns the first timing
word minus one plus image bytes +0x10 and +0x11, modulo 2²⁴.
The second word is zero in these comparisons. In the 4K example
the last candidate has 1497, 4 and 2, yielding 1502.

At `0x6367aefe → 0x63c3d2d0` both numbers must match the target
at YC `0x71771ff0` +0x24/+0x28. On the match this pair becomes
`0xffffffff, 0`. [E2350](2350-avcam-frame-start-match-and-clear-and-separate-native-text.md)
established the local comparison. M58 lines 1962–1964 through
2092–2095 show the seven input pairs, the unchanged target at each
entry, and the clear on the last comparison. The two m57 traces
sample the target after comparison, starting with a miss.

The [14 earlier timing traces](3000005-spica-movie-yc-handoff/pins.csv)
from the [4K start study](https://github.com/AlphaPrism-dev/prism-research/blob/0cb7bdf6a52fe6d45e6c36cb939a0ea24fa9f5ac/docs/evidence/1300024-avcam-4k-start-timing.md)
and [field controls](https://github.com/AlphaPrism-dev/prism-research/blob/0cb7bdf6a52fe6d45e6c36cb939a0ea24fa9f5ac/docs/evidence/1300025-sysv-field-and-parity.md)
give 786 comparison entries. In the ten with pictures the first
match comes on the fourth through eighth later pin. Each has one
acceptance, and all 390 sends use handles different from the timing
sample. The other four retain target zero through 736 comparisons,
with no acceptance or send. This explains why a join on the earlier
handle fails. Those traces do not expose the per-candidate image
Open replies. Their exact bindings remain unobserved.

### Why some images are opened three times

The first opener on each row has LR `0x63c3da3d`. That walk calls
`0x6367b27c` for the incoming key. At `0x63c3da5e → 0x63d5b238` the
guest computes the forward difference from that key to the current
counter. The unsigned branch at `0x63c3da78` retains the entry while
the difference is at most the word at YC+0x50. A larger difference
takes `0x63c3da7a`.

M58 has 162 such comparisons. Fifteen times the operands at
`0x63c3da76` are 1 and 1. The next walk sees the same REC row.
All 147 rows eventually take the larger-difference arm, then have
one further open outside this walk. For example, lines 1757–1758
retain handle `0xa09` and lines 1764–1765 take the other arm for it.
The other HD run has 13 extra walk visits but lacks the comparison
probe. In 4K there is one walk visit per row. An isolated reset
prefix at `0x63c3cdee` sets the threshold to 1. Arming a target
at `0x63c3ce6a` writes 0 at `0x63c3ce78`. M58 observes the threshold
operands, without observing the stores that changed them.

## Which field selects the image?

The first send takes the matching reader. The following sends take
the stream path via `0x6367a886`, with reader at SP+0x588.
`0x63c3cfec` puts the image and timing rows at metadata +4 and
+0x16c. The independent getter `0x63c1668c` loads reader +0x3c.

| Input to `0x63c3a61c` | First picture | Later pictures |
| --- | --- | --- |
| r1, metadata index | SP+0x580 | SP+0x644 |
| r2, image address from getter | SP+0x574 | SP+0x63c |
| r3, handle at metadata +0xc | `0x6367b182` from r5 | `0x6367ad3c` from r6 |

For **all 300 pictures**, the address at message +0x18 equals the
producer extent. The word at +0x20 selects the metadata record at
`0x7177ae10 + index * 0xb3c`. At `0x639d108e`, r10 points to that
record, with the same image and timing bytes. A record can be
checked repeatedly. The first 48 dispatch bytes are the complete
picture message. Its 40-byte payload matches the node in r2 at
`0x639d130c`. The ordinal moves from message +0x10 to node +8.
An independent join using node +0 failed on picture 1 because that
word is the instance. In `0x63d5690c`, r5 takes the node and r4 the output.
The load at `0x63d56932` takes node +0x10. The store at `0x63d56934`
puts it at output +0xc. The next observed call at `0x639d131c`
has this exact word in its input.

The time probe also distinguishes a queued picture from one that
has reached its scheduled time. At each of the 363 hits, LR is
`0x63d5b1d9`. The store at `0x63d5b19c` preserves r1 and puts it at
the pointer returned in r0, SP+0x2b0. Replay that store separately
with the observed registers. At `0x639d108e..0x639d10b8`, the guest
adds the two metadata words at +0x174/+0x178 modulo 2²⁴. It compares
the forward distances of the sum and clock from r8.

For the first 4K node the sum is 1505+2. The sampled clock values
are 1505, 1506 and 1507. For the first HD node in m57 they are 1202
and 1203 for a sum of 1202+1. In replay all 63 earlier checks across
the runs branch to `0x639d1a04`. The last check for each of the 300
nodes falls through to `0x639d10bc`. The traces establish the
operands and the subsequent node visits. The two branch destinations
are checked in the independent CPU replay.

### Allocation and return in the HD control

In m57-30 each of the six image addresses always appears with a
single metadata index. Those pairs alone cannot distinguish the
selectors. Group the `0x63c3a61c` sends by r2 and count distinct r1
values per group. In m57-hd all ten addresses appear with two or
more indices. Lines 3697, 4356 and 5026 carry image `0x27000000`
with indices 0, 2 and 1. M58 has seven such multi-index addresses
out of ten and shows how the guest reuses metadata.

1. `0x63686a80` initializes 20 records and puts 20 index entries in a
   list at output object +0x84844. Each `0x63686f88` call takes the
   first clear entry. `0x63686fa6` reads byte +4. `0x63686fb2`
   marks it, `0x63686fc4` returns its index through the first output
   argument and `0x63686fd0` stores the computed pointer through
   the second. `0x63686fde` queues the index with two zero flag bytes
   on a **different** list at +0x849fc.
2. The 120 scans visited 184 candidates. Indices 0, 1 and 2 were
   chosen 59, 58 and 3 times. At lines 4946–4952 the first two
   entries are busy. The third is clear. The guest assigns record
   `0x7177c488` and sends ordinal 55 with index 2, handle `0xba7`
   and address `0x27bdd800` at line 4956. The same address appears
   with index 1 at line 4446 and index 0 at line 8126.
3. Two calls to `0x63686754` per picture carry consecutive first
   words and the same index in the second word. The call at
   `0x636867d0 → 0x63686594` selects the first pending item with
   byte +4 clear and marks it. The metadata used at `0x636867fe`
   matches the original image and timing rows. `0x63686848 →
   0x6368651c` marks pending byte +5 **by index**.
4. `0x63686620` requires both bytes. It calls `0x636864a0`, which
   clears the original index entry at `0x636864e4`. The pending
   node is then removed. Lines 2146–2161 give the first example.
   The replay uses the native call order through the final clear
   at line 8528 and reproduces all 120 index choices. In separate
   controls, retaining both marks makes the first three allocations
   0, 1, 0. Omitting either mark or both gives 0, 1, 2.

## Inputs and setup

Run from the root with the [repository dependencies](../../requirements.txt).
The [verifier](../../tools/research/spica_yc_binding.py) uses the original
16,674,456-byte `av-cam.bin`, ORIL base `0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
ARCHIVE contains the three private run directories below, each with
`capture.json`, `launch.json`, `profile.tsv`, `tcg.jsonl` and the original
probe pages at boot, c1record and final. TIMING is the separate E3000005 trace
parent. Omitting it skips only the 14-run comparison.

```sh
python -m tools.research.spica_yc_binding "$IMAGE" "$ARCHIVE" "$TIMING"
python -m unittest -q tests.test_spica_yc_binding
```

| Run | Setting | Events | SHA-256 of capture.json |
| --- | --- | ---: | --- |
| m57-30 | 4K 30p 100M | 10,720 | `7ad6133858dc9c565951b5840b86d0f96f66f9cf42f724aff61cd74484ea82b6` |
| m57-hd | HD 60p 50M | 13,297 | `0a90e990c4ec5bb10154d13f5028a351a33110f63afc06f0f30fb92146587baf` |
| m58-hd | HD 60p 50M | 9,260 | `e6a043952f0ddffacae2f57843514180d6008b5dfa8ea72d99a658c27cb12456` |

The coordinator used QEMU 11.1.3, binary SHA-256
`ede67bdb4743560cbb12041f052923110b562051d5a4ee1abc3475672fe595bc`,
with the combined emulators #21, #22 and #23 changes and opt-in SA1
release enabled. The pinned `launch.json` files specify
`LIVEVIEW_SOURCE=bars`, `MOVIE_CODEC_HLE=1`, `MOVIE_4K30_CLOCK=1`,
`GOP_FIDELITY=1` and `WORK_DMA=1`. Completion and reuse timing are
observations on this configuration.
The receipts pin the 42-site and 56-site layouts, plugins and full
traces. Each trace stayed below 95,000 hits. All 171 sampled
instruction pages matched the updater. Separately, the coordinator's
media audit receipts `hd-extra31/clips.json` and `hd-extra32/clips.json`
match the export hashes and report 60, 120 and 120 pictures respectively.
The CPU check uses no media content.

**Replay boundaries.** Use the actual 124-byte packet prefix and
binder inputs for each detailed reader. The guest constructor and
binder reproduce its 64 bytes. A getter before image Open gives zero.
The type-0 parser reads no packet byte past +123. Stop at
`0x6367a3e6`, before looking up the component ID. Re-enter at the
recorded call site `0x6367a3f6` and compare all 15 registers and the
request prefix at `0x63c16236`. No service is run or answered.
Start the continuation at `0x63c1623a` from its observed registers
and 48 captured bytes of stack. The original loop reads just the
count and the two extent words from the reply. Its stores reproduce
the 100-byte local object and the bound reader. For the 180 sends
in these runs the getter uses the guest's unchanged setter output.

The SFMC image projection, 116-byte request copy, timer arithmetic,
metadata lists and final address store are independent windows. The
four list controls replay the original prefix or omit one or both
marking calls. An early check that required only one timing sample
per node missed a removed intermediate visit. The final verifier
also checks consecutive clock values and every comparison. The
share check covers only slot 1. Removing a preview share after
decoding has no effect on that check. The input hash covers all slots.

With the earlier traces, 5,674 windows per pass agreed on boundary
registers, CPSR and final mutable memory digests with and without
observation hooks. Each window is bounded to 40,000 instructions.
Python 3.15.2 and optimized 3.13.18
with Unicorn 2.1.4 on separate extractions gave LF JSON SHA-256
`7f4fa0f979e1127fe39c8bd5743c3cd40193dd89deb9d5d15773a3ef63228a43`.
Capstone 5.0.9 and LLVM 23.1.5 agreed with Unicorn on the lengths
of all 1,191 visited instruction starts. The sorted PC/length digest
in the E3000005 format is
`7065a62c76caf48349502235bf2919530c36269bc47e201f72078025c42a237a`.

The observations cover one-extent guest replies on the tested board.
No new physical-camera work, image fetch or pixel interpretation is
claimed. Multi-extent selection, physical plane layout, actual picture
content and any stock 3:2 producer remain open. No grade or delivery
verdict changes.
