# E1500001. How ILCE-6400 reaches the third OfSgc bank without selecting it

2026-12-26 · ILCE-6400 v2.00 updater · verified offline · DFE-F1

A repeated ZpdPre request can reach **all three OfSgc and both OutSgc units**
even with the original resource mask. When `0xfc099110` bit 0 is still set,
the firmware samples counters and status for a last-frame diagnostic. It
writes **1 to `0xfc0af614`**, reads `0xfc0af618`, and formats that word as
the third `F` counter. It also writes 1 to `0xfc0a7c14/7d14` and reads
`0xfc0a7c18/7d18` as the two `U` counters.

This separates a diagnostic access from a timing program or a selected
output. No default replay wrote `0xfc0af620` or either OutSgc `+0x1c`.
The original [E8146](8146-dfeout-resource-mask-lifetime.md) stock QEMU
traces still contain **zero** writes to bank two or the OutSgc windows.
Both `ofmt-ofsgc-timing` and `outsgc-routing` remain `DECOMPILED`.
The starting points were the [OfSgc object and bank bias](8123-dfeout-formatter-timing-and-sampling.md),
the [SetZpdPreOutParams tag replay](7044-avcam-s9r-7bin-tags-batch1.md)
and the [stock writer roots](8155-dfeout-stock-writer-roots.md).

## Inputs and setup

Run from the repository root with the pinned packages in
[requirements.txt](../../requirements.txt). The measured environment was
CPython 3.15.2, Unicorn 2.1.4 (Cortex-A9), Capstone 5.0.9 and pyelftools 0.33.
Set `DEV` to `0700_part_image/dev` in a locally unpacked Sony 00016147
`firmware.tar_unpacked` tree. The existing preparation command is
`python -m tools.research.unpack_firmware Update_ILCE6400V200.exe`.
The verifier needs only these original files and never unpacks or modifies them.

| File under `DEV` | Bytes | SHA-256 |
| --- | ---: | --- |
| `nflasha3_unpacked/av-cam.bin` | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `nflasha3_unpacked/vmlinux.bin` | 4,085,888 | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| `nflasha15_unpacked/kmod/osal_uipc.ko` | 38,940 | `3743275bc964a2804b80cde4f589f60876b795fbeeccd3cbf2c18a0da2dc8567` |
| `nflasha15_unpacked/kmod/liro.ko` | 65,276 | `72cb5700d34ecac6f8a9475f05268e55c94bf972183884bdb0e6d95edc40d9f7` |

```sh
python -m tools.research.dfeout_ofsgc --dev "$DEV"
python -m unittest -v tests.test_dfeout_ofsgc
# Optional second witness. HISTORY is E8146's dfeout-qemu-8143 directory.
python -m tools.research.dfeout_ofsgc --dev "$DEV" --history "$HISTORY"
```

The [verifier](../../tools/research/dfeout_ofsgc.py) emits JSON on success.
It compares the cold matrix to a fixed digest, exercises the independent
controls below and reports `history: null` unless the six original E8146
files are explicitly supplied. The [hermetic tests](../../tests/test_dfeout_ofsgc.py)
use constructed instructions and trace fragments. The original runs used
both `extracted_ILCE6400V200` and `recheck-goal20-ILCE6400V200` and produced
identical per-key results.

## What the two workers exchange

The harness explicitly sequences bounded calls on a common guest. It takes
the 19 public keys from [E8129's default rows](manifests/8129-dfeout-driver-sequences.csv)
and checks the resulting drive, handle and mask. The extra `0x2f` **resource**
comparison row is excluded. Public **key** `0x2f` remains in the matrix.

1. `0x638a6954` builds the sensor packet and two mode records. This continues
   beyond [E8153](8153-dfeout-iif-stream-mode-publication.md)'s `0x638a69a0`
   boundary. When the first record's byte `+0x8a` is zero the mode word
   `0x6431d5ac` is zero. Otherwise the observed packet pairs
   `(word +0x20, byte +0x1d)` are `(1,0)` and `(3,1)`, producing 1 and 4.
   The original HS tail `0x639241ce..0x639241fa` publishes the key and copies
   324 bytes from `0x643519f4` to `0x64351b38`.
2. The acquisition interval `0x638fda2c..0x638fdaf0` requests row 14 via
   `0x638a973c` and calls `0x638a612c` with the returned channel.
   It stores handle 1 at `0x6453d6b4`. The next request for the same key
   reuses the handle without repeating `0x6377f56c` or making a device access.
   The caller context and sequence numbers `0x42, 0x43` are fixtures.
3. The complete VD routine `0x63921294` calls `0x638a62f0` at `0x639213e0`.
   For these inputs `0x638a6352` stores the effective request byte at
   `0x6448f9ab`. The parameter call reaches `0x63d1fff2` at `0x638a63c6`.
   The original channel mask at `+0x28` stays equal to the baseline at
   `+0x20`. None contains bits 10, 11 or 12.
4. The complete HS routine `0x63923c1c` checks the acquired row and request
   byte. At `0x639240ac` it calls `0x63ce7298`. In the measured null-child
   case (`[0x64366e6c+4] == 0`), `0x63d4ba9c` takes `0x63d4bace`, returns
   pattern 0 and obtains the address via `0x63d4ce82(1)`. The table word
   `[0x63e22044+0x20] = 0x01f92780` minus `0x02000000` at `0x63d4c3ca`
   yields `0xfff92780`. The caller packs two words at `sp+0x110` and
   passes them to `0x638a61d8` at `0x639241a0`.
5. For state 1 the call at `0x638a6260` invokes `0x63d20090` immediately.
   For state 4, `0x638a6246` copies `(1,0xfff92780)` to `0x6431d5b4`
   and `0x638a624e` sets pending byte `0x6448f9ac`. The producer's
   `0x638a61a0` clears the request byte while leaving pending intact.
   A second HS invocation without rearming produced no new transfer.
6. HS_Main runs from `0x63926104` through the return at `0x6392679a`.
   The `0x638a964c(1,14)` predicate and pending must both be true to
   call `0x63d20090` from `0x638a6182`. `0x638a618c` clears pending
   even on a false predicate. A subsequent true predicate alone sent nothing.
   Work after the continuation is outside the experiment.

| State | Public keys (hex) | Result with the request sequence above |
| ---: | --- | --- |
| 0 | `0a 0f 2f` | No ZpdPre transfer in either worker |
| 1 | `0b 13 1f 37 4e 68 89` | Seven immediate transfers per pass |
| 4 | `01 03 05 07 08 12 44 46 66` | Nine deferred transfers per pass |

For the 16 active keys, `0x63d20090` loads the byte at `request+1` and word
at `request+4`. Its call to `0x63cd65de` tails to `0x6377ef40` at
`0x63cd660a`. The latter checks the handle, the family table and its pattern
mask (halfword `+0xb8 = 0x0fff`), the Ifmt selection and ZpdPre bit 20.
With `0x64040240` options zero, pattern 11 passed and 12 returned 1
at `0x63d200a0`. That failure removed the address store and diagnostic.
The caller still invoked `0x63cd6614` and wrote the start bit. The last
store alone cannot establish successful parameter acceptance. A nonzero
option byte at `+0x44` supplies its value minus one before validation.
Values 1 and 13 admitted raw pattern 12 and rejected raw pattern 11,
respectively. The same substitutions at `+0x45` occur after the test and
did not change admission. The diagnostic kept the raw request byte.

The accepted path writes `0xfc0982a0` at `0x63cd6d04`. The input word
is incremented by the offset at `0x641e3e38+0x18`. For `0x46` the header
`0x6452c914` points at `0x63e4814e` through `+0x58`. Its signed X and Y
fields are 300 and 0, giving a byte offset of 600 (`0x258`) at
`0x63cd7bb4`. This produces `0xfff929d8` under the supplied schedule.
The other 15 active rows have offset zero. The HFR trace has a distinct
`0xfffa0258` setup store and no `0xfff929d8`. This conditional HS run
does not reconstruct a sustained 120p sequence.

## The diagnostic branch and a timing read control

The call at `0x6377f08e` enters `0x6377ead4` after the address store.
`0x63cd7ca4` obtains the ZpdPre child's bias and `0x63780c32` reads
`0xfc099110` bit 0. On the first request the bit is clear. The subsequent
`0x6377eb90` start sets it at `0x63780c48`. With RAM-backed registers it
remains set at the next accepted request. The firmware formats a misfire
diagnostic with the resource type, calls `0x6377df9c` at `0x6377eb3c`
and tails to `0x6377e1a8` at `0x6377eb46`. The same branch distinguishes
`0x00010000` from `0x00010001` when all other inputs are held fixed.

| Report | Original access sequence | Checked consumer |
| --- | --- | --- |
| OfSgc counters | `0x6377e056/60/6a` call `0x63cd9bce` on the three GOT children. `0x63786170` writes 1 at `+0x614`, `0x63786206` reads `+0x618` | First three integers (`r1..r3`) of format `0x63ef2573` |
| OutSgc counters | `0x6377e074/7e` call `0x63cd7a24`. `0x63cd79aa` writes 1 at `+0x14`, `0x63cd79ae` reads `+0x18` | Next two integers (`[sp], [sp+4]`) of the same format |
| Status and start | OfSgc `+0x610` and OutSgc `+0x10`, first bit 16 and then bit 0 | Three `F` and two `U` fields in each of `0x63ef25e4`, `0x63ef2629` |

All five distinct marker words survive the original formatter through
`0x6393ff30`. The three OfSgc children are `0x641e3ca0/3fc8/3ce8`.
The third GOT offset `0x42e8` from `0x645a21e4` gives `0x645a64cc`,
whose entry points to `0x641e3ce8` with bias `0xfc002000`. The two
OutSgc children are `0x641e3fa4/3cdc`. The report uses those objects
directly, independently of the unit-selection loop.

The same reports have nine more caller pairs. Each single-bit control
below runs through the enclosing worker under key 5 with the original
mask. These are **diagnostic option fixtures**. The first 80 bytes at
`0x64040240` are zero in all three checked E8146 snapshots.

| Caller | Option byte offsets | Counter / status bits as masks | Corresponding BL pairs |
| --- | --- | --- | --- |
| DrvSgc0 start | `+3`, `+2` on a change versus `0x6452c130` | `2 / 4` | `0x6377ea40/4e`, `0x6377ea92/a0` |
| SetParam | `+5`, `+4` on drive change | `2 / 4` | `0x6377e66a/78`, `0x6377e6d4/e2` |
| Start | `+7`, `+6` on drive change | `2 / 4` | `0x6377e89c/aa`, `0x6377e8f2/900` |
| StartZpdPre | `+7`, `+6` on drive change | `0x20 / 0x40` | `0x6377e978/86`, `0x6377e9ce/dc` |
| SetZpdPreOutParams | `+0xb` | `2 / 4` | `0x6377eb0e/1c` |

A different detailed report at `0x6377e7b4` needs a drive change
(`resource+8 != resource+0xc`) and `options[12] & 2`. It selects units
with `0x63cd6436`. With resource `0x39` it reaches OfSgc0 only. Adding
**fixture bit 10** admits the third object at `0x6377e83a`. Its
`0x63786294` reads `0xfc0af620` at `0x63cd9baa` and samples the counter
twice. The printed HV value matches the marker. It never writes the HV
word. Removing the option or repeating the same drive suppresses this
report even with bit 10 set.

## A second address producer in the still pipeline

There is a separate verified source for the different address in the
`fullmodes` still watch. For public key `0x0b` the following bounded calls
share a constructed context. Their invocation order is explicit. No claim
is made that the entire still task ran.

1. With the original `0x6380eb20` initializer, `0x638daea8(ctx)` prepares
   the per-drive records. The virtual call at `0x63d00b8c` invokes slot
   `+0x14`, whose callback `0x63d35cf2` posts event flag `0x13` mask 8.
   The wait returns zero at `0x63d35caa`. The next virtual call at
   `0x63d007da` invokes slot `+0x18` of `0x644fc170` with
   `r3 = ctx+0x6cbc`. The original `0x6380e7f0` writes pattern byte 0
   at `+1` and loads **literal `0xfff60000` from `0x6380e820`**, storing
   it at `+4` at `0x6380e81a`. These replace distinct sentinels.
   In six isolated controls, the first enabled record (byte `+0x92`,
   then `+0x11e` relative to the method's `r2`) supplies its preceding
   halfword to `0x63d03ad0`. The least set bit becomes the pattern
   (`0x8020` gives 5, `0x8000` gives 15). An empty mask or no enabled
   record gives 0. The output address is constant and byte 0 is preserved.
2. `0x638ded00` calls `0x638e53ac` and `0x63d37fbc` to acquire the
   channel at `ctx+0x6bc4`. `0x638de658` gets the mode descriptor,
   copies its `+0x8a` byte to `ctx+0x6cbc` at `0x638de69a`, then calls
   `0x63d1fc34` at `0x638de780`. The pair is now `(1,0xfff60000)`.
   The active record is resource `0x39`, drive `0x16`, header
   `0x6452d0d0`, mask `0x01902111`.
3. At `0x638cb9ec..0x638cba82` the ordinary single-channel branch
   (`ctx+0x774 = 0` in the fixture) supplies the pair to `0x63d1fc4e`
   at `0x638cba7e`. The input at `sp+0x338` is the observed callback
   `0x63d353b3`. The ZpdPre branch at `0x63d1fc70` writes `0xfff60000`
   to `0xfc0982a0`, 3 to `0xfc098280`, then 1 to `0xfc099110`.
   The following eight stores reproduce the [E8143](8143-dfeout-mode-timing-and-preview-callers.md)
   start digest `ac5e6dc9fb210b88a8a8da8d60a6d790650e4cb711d88aa47499085ba1d60956`.
4. The independent stock watch at 935771.325100 records LR `0x638cba83`,
   channel 3, `r4=0x70b3c580`, `r1=0x70b4323c` (exactly `r4+0x6cbc`),
   the same two words and callback. Channel 1 in the fresh fixture and
   channel 3 in that run generate identical **11 consecutive stores**.
   The SHA-256 over count then ordered (PC, address, value) little-endian
   u32 triples is `983dcee33f80eab686a40c0c51c057e5d27cea39d1d15305d0b7c7d69ae983df`.
   The watch witnesses the consumer. It does not record every earlier
   instruction that built the pair.
5. The sibling `0x638cbb66..0x638cbb80` clears the gate and yields just
   the last eight stores. A repeated enabled branch with bit 0 retained
   gives the same bank-two diagnostic as the frame worker. This repeat
   ends at `0x63d1fc74` before another callback registration.

## What selects the output byte

The two VD/HS callers at `0x63921294` and `0x63921474` both set
`sync[6]` to zero (`0x6392137c`, `0x639214f8`). They return on each
of the three E8146 memory fixtures. `0x63d1fff2` loads `sync[6]` at
`0x63d20038` and writes it at `sp+0x3c`, which becomes **argument
`r2+0x30`** for `0x6377d57c`. The sensor packet in `r1` also has a
`+0x30` field, but that one is the mode key. This disambiguates the
intermediate described by [E8126](8126-dfeout-output-unit-linked-accessors.md).

At `0x6377d788` the byte is copied through builder `0x6377d318` and
the masked slot-4 dispatcher `0x6377ec4c`. With `sync[6]=0x97`, high
nibbles 0, 1, 2 and 3 of `options[0x26]` produce respectively `0x97`,
0, 1 and `0x97` at OfSgc0 `0xfc0ad61c`. Neither OutSgc child receives
the descriptor. Only the explicit **mask control** adding bits 10–12
also writes those values to `0xfc0af61c`, `0xfc0a7c1c` and `0xfc0a7d1c`.

One other static candidate, `SuperSlowManagerMainLsi` slot `0x644fe1fc`,
contains a store of 1 to the sync byte on its admitted path. From all
three saved states the original `0x6391e718` instead needs DMM unit
`0x332`. The verifier stops at `0x635dd780` before the unbound dispatch.
A separate suffix experiment at `0x6391e7fa` with constructed live-ins
wrote 1 to OfSgc0 only. That experiment cannot establish admission.
See [E0739](0739-a6400-10bit-raw-video-feasibility-and-external-raw-stub.md)
for the unprovisioned DMM entry.

## Independent trace check

The optional verifier checks the three 24 MiB `run60` snapshots and three
complete trace hashes published in [E8146](8146-dfeout-resource-mask-lifetime.md).
It imports only guest data `[0x64000000,0x645a21e4)` onto the pinned
original code and service table. At `0x6392678e..0x6392679a` all three
return a true predicate. With `0xfc098280` seeded to 2, the two
`0xfc099110` inputs (0, 1) give **12, 137** MMIO accesses in `rec60a`
(pending 1, handle 3), and **0, 0** in `preview60` and `rec60b`
(pending 0). Snapshot RAM does not supply these MMIO inputs.

| Trace | Logged stores | Address / channel / start triples | Previous logged `0xfc099110` value also 1 | LR `0x6377f085` watches (resource `0x37 / 0x39`) | Zero `0xfc0ad61c` stores |
| --- | ---: | ---: | ---: | ---: | ---: |
| `fullmodes` | 69,203 | 89 | 85 | 88 / 1 | 316 |
| `full-idle` | 743,852 | 762 | 758 | 43 / 719 | 1,573 |
| `runHFR/idle` | 93,582 | 404 | 398 | no such watch | 1,459 |

Each triple is consecutive in logged store order at PCs
`0x63cd6d04 / 0x63cd6c20 / 0x63780c48`. For the 851 watched inputs
`r2 == r8` and the next store has that address word. The table counts
entire sessions, including transitions. It does not assign all 404
stores to HFR. Across 1,241 repeated ones there is no intervening
logged clear at the same address. Simply retaining the last CPU store
in RAM gives a diagnostic absent from these traces. This constrains a
replay model. The observer did not sample the bit at the deciding read,
prove its clearing mechanism, or establish cross-core causation from
adjacency. The existing [E8155](8155-dfeout-stock-writer-roots.md) caller
and interrupt evidence remains separate.

## Method, limits and negative results

- The discovery pass used the DFE knowledge map, O2A/O2B shards, S9R tags
  and linked-function ledgers. The `trunk-index/avcam_map.sqlite` file was opened
  with `mode=ro&immutable=1`. Its SHA-256 was
  `04a002dc1ed5d249cc9e4e576a0cac8900c4f11c112c29496ea021a4427ac362`,
  with the same image hash, size, ORIL v4 base `0x635c6000` and 58,144
  candidate functions. The static pass followed `literal_ref` GOT offsets,
  `call_edge` and direct Thumb tail branches. File offset is VA minus
  `0x635c6000`. The index's `0x6377e1ac` candidate misses two preceding
  instructions. The actual calls land at `0x6377e1a8`. The historical
  checkout at `c9736336655e93d48dcac8c7b3a892782bfd0550` supplied the
  cited E8146 files read-only. No ZV-E10 or external ISP data are inputs.
- The SQLite query `SELECT site_va, callee_va FROM call_edge WHERE callee_va IN (0x6377df9c,0x6377e1a8)`
  returned exactly ten counter calls and nine status calls. The
  [return decoder](../../tools/research/dfeout_call_context.py) checked
  all 19 BL sites against both original images, using `site_va+5` as
  the Thumb link. The extra status edge is a `B.W` at `0x6377eb46`.
  Capstone also confirmed tails at `0x6377e83a` and `0x63cd660a`.
  This bounds the direct indexed callers. Indirect calls can exist.
- The [guest](../../tools/research/dfeout_replay.py) loads ORIL and the
  kernel at `0x60108000`, relocates OSAL and LIRO at `0x61000000` and
  `0x61020000`, and uses the relocated LIRO service table. Kernel
  kallsyms must uniquely identify `__kmalloc`, `memset` and both raw
  IRQ-save spin operations. Unresolved imports remain unmapped.
  The original task and 32-byte slab fixture follows
  [E8130](8130-dfeout-crossbar-clocks-and-native-graph.md). There are
  no fabricated service returns. Each foreground segment allows two
  million instructions. Each supplied ISR allows 100,000, with at most
  four per HS call. Function returns require the sentinel, restored
  stack and preserved `r4..r11`. Interior stops are explicit and clear
  cached translation blocks after a trial ran past a changed stop.
- This is a cold subset of constructors with constructed frame pointers,
  request flags, clock words 1 and 72, two divisor slots `0x8257`,
  the initialized empty phase list, phase 3 producer, phase 0 consumer,
  RAM-backed registers and no autonomous device changes. The harness
  explicitly invokes the event producer `0x638a7360`. For kind-2 P2S
  triggers only it supplies vector 0 to IRQ 136 as in
  [E8157](8157-dfeout-p2s-events-and-first-arm.md). The 38 HS calls
  used 52 such interrupts. These fixtures do not establish scheduling,
  real interrupt timing, sensor acceptance or physical output.
- The matrix checks **24,208** MMIO events in acquisition, VD, HS and
  HS_Main order for two passes of every key. Each stage hashes a u32
  count and (PC, Unicorn access kind, address, width, value) u32 rows,
  little-endian. SHA-256 of the ascending one-byte keys each followed
  by its 32-byte per-key digest is
  `34e7b1e7777b1fc9e98aac926c46f964cb5569d13157ff542671fda317361d48`.
  Initializers, explicit flag setup and separate controls are outside
  this digest.
- The cold guest lacks a functioning OSAL message pool. All 1,254
  message-allocation returns in the measured matrix were `0xfffffc01`.
  Only original formatting was verified. Cold acquisition also reports
  uninitialized MIPI-Tx D-PHY and CSI-2. The fixed shutter fixture
  produces an `svd_zaf` mismatch for keys `08`, `12` and `46`.
  Earlier runs without flag creation gave P2S wait errors, without the
  frame divisor reached `0x63c01de6`, and without linked kernel spin
  operations reached an unresolved import. Longer still-task attempts
  required missing context or the timed scheduler. No suffix of a
  failed run is counted.
- A timing claim still needs an attributable writer or a mode-qualified
  state for bank two. An active routing claim still needs an enabled
  stock selector and an independently identified receiver. No hardware,
  device access, emulator modifications or delivery upgrade are involved.
