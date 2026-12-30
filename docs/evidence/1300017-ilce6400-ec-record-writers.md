# E1300017 — ILCE-6400 EC writers for the two exposure records

2026-12-26. Verified offline on the ILCE-6400 2.00 updater (8.2.5.7).
The two records come from **different stages of the same calculation**.
A change of the sequence tag updates two retained values. On an equal tag,
the first record uses those values while the second uses the current
calculation. This separates two identical numbers in saved preview state.

## Where the four halfwords come from

Let `R = 0x643f07bc`, `C = 0x643f0f38` and `M = 0x643e89f4`. The
updater loads R at `0x63b8ce9a` from GOT `0x645a21e4` + `0x7688`.
The original call at `0x63b8cf78` passes R in r3 to `0x63bb2cac`.
The selected method at `0x63bb3b80` passes it on the stack to both
workers. Each writer below stores four words. The requested halfwords
are the low halves of its second and fourth words.

| Destination | Record offset | Worker and store PC | Preview | Both REC samples | Source on an equal tag |
| --- | --- | --- | --- | --- | --- |
| `0x643f09c0` | R +0x204 | `0x63b5a504` → `0x63b5b5ce` | `13e8` | `14e8` | `0x643f0938` |
| `0x643f09c8` | R +0x20c | same | `13e8` | `14e8` | `0x645909cc` |
| `0x643f0a40` | R +0x284 | `0x63b5916c` → `0x63b59220` | `13e8` | `14e8` | R +0x1a4 |
| `0x643f0a48` | R +0x28c | same | `14e8` | `14e8` | R +0x1ac |

The [verifier](../../tools/research/avcam_ec_writers.py) regenerates
all eight 32-byte records from R +0x1a0 through +0x29f. Number the
four eight-byte entries of each record from zero. In saved preview their
halfwords are `1000, 1000, value, 0900`. In REC the last component is
`0a00`. Numbers in these tables are hexadecimal unless specified.

1. `0x63b5d2d8` seeds the third component in four work tables.
   `0x63b54f4c` writes it at `0x63b5513e` to entries 0, 3, 1, 2 of
   R +0x1a0, in that order. Their tables in **entry order** are
   `0x6443f07c`, `0x6443f86e`, `0x6443f57a` and `0x6443f772`.
   A fifth call uses `0x6443f676` for the separate entry at R +0x148.
2. The worker copies +0x1a0 to +0x1c0. In the equal-tag path
   `0x63b5ac96/9a` replaces entry 0 from R +0x178. The call at
   `0x63b5acb2` replaces entry 2 from `0x645909c8`. After the copy to
   +0x1e0, C +0x7a6 and `0x6442f7a3` are both zero. The load/store at
   `0x63b5b584/88` replaces entry 1 with entry 2. The stores at
   `0x63b5b5ce/d6` publish the full record to +0x200.
3. With C +0x6e8 equal to 2 and C +0xb12 zero, `0x63b55158` copies
   +0x1a0 directly to +0x220. The worker copies this record through
   +0x240 and +0x260 to +0x280. The last two stores are at
   `0x63b59220/26`. The replacements in step 2 do not enter this path.

## Three numeric inputs and a five-slot selection

The stock selector `0x63db5800` searches five 40-byte slots starting at
M +0x158 for a byte at slot +0x14 equal to the tag. `0x63db8092` calls
`0x63db50d6` to add the slot's first four halfwords modulo 65536.
`0x63db80d2` writes the sum to M +0x38. All five slots in each capture
have identical first eight bytes, so equality of those bytes alone cannot
identify the slot. The instruction witness and the neighbor control can.

| [E8146](8146-dfeout-resource-mask-lifetime.md) state | Tag (decimal) | Selected slot | Sum | M +0x13e | M +0x142 | M +0x144 |
| --- | ---: | --- | --- | --- | --- | --- |
| `preview60` | 209 | `0x643e8bc4` | `3ce8` | `3ae8` | `3091` | `34e8` |
| `rec60a` | 87 | `0x643e8b9c` | `3ee8` | `3ce8` | `3384` | `36e8` |
| `rec60b` | 156 | `0x643e8b74` | `3ee8` | `3ce8` | `3384` | `36e8` |

On these paths `0x63b63ac6` writes the sum minus `0x800` to M +0x132.
The call to `0x63b615d4` yields `3ae8` or `3ce8`, stored at M +0x134
by `0x63db8316`. The three query writers then operate as follows.

- `0x63b63b7c` stores M +0x134 minus M +0x3a4 at `0x643e8b32`.
- `0x63b63ba6` stores the result of `0x63db801a` at `0x643e8b36`.
  Here the signed offset at M +0x58 is `-0xd57` or `-0xc64`.
  For magnitude above `0x100`, move the offset `0x100` toward zero
  and add it to M +0x38. The other branch reads M +0x13e.
- `0x63b63c2a` stores M +0x132 minus M +0x3a8 at `0x643e8b38`.
  The final store at `0x63b63cc4` preserves that value in these runs.
  Both subtrahends are zero in all three observations.

Entries 0 and 3 use the first query. Entry 1 uses the second. Entry 2
receives `3500` for the preview third query and `36e8` for REC.
The primary seed is `13e8` at `0x63b55a46` in preview. In REC the
normalized word C +0x2d8 is 1. The predicate at `0x63db66c0` selects
`14e8` over `15e8` at `0x63b55b2c`. With C +0x190 zero, entry 1
uses the separate `14e8` at `0x63b57802`.

Adding `0x100` to the selected slot's +4 increases the sum and the
last two queries by `0x100`. The first query and **all 256 record
bytes** stay fixed. Applying the same change to the following slot
leaves even the sum and queries unchanged. This tests each capture's
actual slot selection and shows why equal output does not identify a
unique input.

## Controlled changes

Each row starts afresh. An update uses a constructed previous tag one
below the saved tag. A hold uses the observed equal tags. The first
four rows alter a single earlier numeric input to the bounded query
window. They do not establish which values an earlier job can request.
In particular, M +0x134 is itself an **output** of the earlier store
at `0x63db8316`. An edit made before that store can be overwritten.
The [frame-selection study](https://github.com/AlphaPrism-dev/prism-research/pull/1653)
tests the resulting halfwords at the next stage in a separate guest.

| Preview change | `09c0` | `09c8` | `0a40` | `0a48` |
| --- | --- | --- | --- | --- |
| Update M +0x134 to `3ce9` | `13e9` | `13e8` | `13e9` | `14e8` |
| Update M +0x134 to `3ee8` | `15e8` | `13e8` | `15e8` | `14e8` |
| Update M +0x132 to `3ee8` | `13e8` | `15e8` | `13e8` | `14e8` |
| Update M +0x58 to `0400` | `13e8` | `13e8` | `13e8` | `16e8` |
| Hold the original history with the second row's generated queries | `13e8` | `13e8` | `15e8` | `14e8` |
| Hold with neutral history | `1000` | `1000` | `13e8` | `14e8` |
| Hold with C +0x7a6 set to 1 | `13e8` | `14e8` | `13e8` | `14e8` |

Changing just `0x643f0938` or `0x645909cc` to `15e8` in a hold moves
only the first or second halfword respectively. Altering the mirror
at C +0xde leaves all four fixed. In REC, changing only the selection
word at `0x64355124` to zero produces `13e8` in the third position.
Setting C +0x488 to one instead produces `15e8`. On an update each of
these changes reaches the first three positions. The fourth remains
`14e8`. These are internal codes, with no assertion about time units.

After comparing the records, the verifier calls `0x63b54f4c` on the
two guest-built preview tables for entries 0 and 2. At **all 515
integer queries** from `3ce7` through `3ee9`, each table gives
`1000, 1000, clamp(q - 2900, 13e8, 15e8), 0900` except that the last
component becomes `0901` at `3ee9`. This is a local interval only.
Each sequence of 515 little-endian eight-byte outputs hashes to
`63a26a730c4ff2644878b1ee4bc5efaa7feebc08cb19a00378fff79431c96f0e`.
The isolated calls use the two original return addresses and a
1,000-instruction bound. In discovery, reusing a translated caller
block ran past the newly selected exit into a read at `0xab010c38`
from `0x63db6776`. The harness now flushes Unicorn's translation cache
when the exit changes. No guest instruction was modified.

## Bounded replay and first faults

The [input adapter](../../tools/research/_avcam_ec_state.py) pins the roles
of the three 24 MiB QEMU observations. Only the updater supplies executable
bytes, literal pools, code pointers in the callback directory and numeric
tables. The discovery index was opened read-only and immutable with the
[map identity](../avcam-map/denominators.json). The replay needs no index.

- The sparse experiment takes 720 BSS bytes and the initialized word
  `0x6453964c` (1) from each observation. It excludes the three queries,
  histories, output records and five work tables. Of those 720 bytes,
  only the current and previous tags differ between the REC samples.
  The verifier checks the data pointers to `0x64350f04` and `0x63e18438`.
  The descriptor prefix `0x63d3cfa0..0x63d3d026` builds the settings reference.
  `0x63b8ce5c..0x63b91502` supplies the job arguments before the
  reload copy. Scene normalization at `0x63b92d88` and the tag check at
  `0x63b95aba` run separately. The latter compares `0x6449df12` to
  `0x643f1730` and writes C +0x0b, zero in all three snapshots.
  These entry points follow the
  [EC gamma investigation](https://github.com/AlphaPrism-dev/prism-research/blob/917785476737144044bc4628a3ca330d6e717d69/docs/evidence/2000005-ilce6400-ec-gamma-history.md).
- For REC the original selector runs first with preview context `0302`,
  then with `0308`. Direct REC from the updater default on a hold calls
  `0x63dbdcec` and leaves both records untouched. The warm route selects
  `0x64565138` and its +0x0c method. On an update the sparse windows are
  `0x63b8cf08..0x63bb3bf8`, `0x63bb3c42..0x63bb3c4e`,
  `0x63bb3d14..0x63b63962`, `0x63b63b6a..0x63b63cdc` and
  `0x63bb3db6..0x63bb3e08`. They preserve the caller arguments across
  omitted jobs. Both histories and the mirror start with the updater's
  neutral `1000` in every halfword. The two calls to `0x63b595ec` write at `0x63b5a456` to
  `0x645909bc` and `0x645909cc`. The first result is copied to R +0x178.
  The original window `0x63b95560..0x63b9557e` mirrors R +0x1c0 at C +0xda.
- The hold runs `0x63b8cf08..0x63b8cf7c` continuously in a new guest.
  It takes the generated histories, mirror and queries (54 bytes).
  Every one of its **2,406 distinct non-stack byte destinations**
  matches the corresponding saved state. Setting `0x6442f7f2` to zero
  leaves the second 32-byte record untouched. Setting C +0x238 to one
  prevents both writes. The initial discovery run with the updater's
  neutral second history gave `1000` at `0x643f09c8`. With the full BSS,
  leaving `0x6453964c` at its default 3 left twelve other bytes unmatched.
  With the sparse inputs, 3 instead triggers a rejected read at
  `0x6448b47f` from `0x63856540`.
- The longer control supplies the archived BSS as non-executable data.
  The 0x330 bytes at R also appear at `0x643e089c` and `0x643f3d04`
  in each capture. The verifier fills the eight records, both copies of R, all five
  work tables, the sum, M +0x12c, +0x132 and +0x134, and all three queries
  with markers. With neutral histories it runs continuously from
  `0x63b8cf08` in both REC samples or from `0x63bb3d14` in preview,
  ending at `0x63bb3e08`. Only the specified calculations and records
  are compared for this control. Other job state changed in discovery.
- Uninterrupted entry at `0x63b8ce5c` reaches the unset updater service
  at `0x635c6138` in every state. The first unmapped fetch is at zero
  with LR `0x635dced3`. Starting the changed-tag preview callback at
  `0x63b8cf08` reaches a different unset slot, `0x635c63b8`, with LR
  `0x635dd847`. Both faults are repeated without observers. No response
  is supplied and no failed invocation is resumed.

The first exploratory VM protected initialized data and stopped on
writes to `0x645909aa` and then `0x64563b6c`. Both are now private
writable data. Unicorn 2.1.4 memory hooks also changed conditional
execution during discovery. In REC the combined hooks skipped the
literal load at `0x63b5981c`, then faulted at `0x63b59822` reading
address `0x30`. Single-kind hooks also produced stops at `0x63b5a844`
or `0x63d92986`. Updated-tag results use instruction witnesses and
independent hook-free runs. Holds additionally check memory accesses
in order and reject uninitialized BSS or stack reads. The two passes
use different fill bytes. Ordinary windows have a 40,000-instruction
limit. The longer calculation uses 80,000 after the 40,000 limit
expired before the writer pair. Every accepted window has an exact exit.

## Inputs and setup

Use Python 3.15.2, Unicorn 2.1.4 and Capstone distribution 5.0.9.
Extract the local updater with
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`
if needed. Set `IMAGE_A` and `IMAGE_B` to the two independently extracted
`0700_part_image/dev/nflasha3_unpacked/av-cam.bin` files. Each is
16,674,456 bytes of ORIL v4 at `0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
Set `RUN60` to the original E8146 archive directory containing
`preview60.bin`, `rec60a.bin` and `rec60b.bin`. A new capture cannot
replace those identities.

```sh
set -eu
out=$(mktemp -d)
python -m tools.research.avcam_ec_writers "$IMAGE_A" "$RUN60" > "$out/a.json"
python -m tools.research.avcam_ec_writers "$IMAGE_B" "$RUN60" > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
python - "$out/a.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != "93b693cc39bea429594fdd0dbd67dcba7260a2e70b25c2c46c6bc44f7eefd874":
    raise SystemExit("Unexpected EC writer receipt")
PY
python -m unittest -q tests.test_avcam_ec_writers
```

The two JSON receipts matched byte for byte. The 256-byte record hashes
are `51de17eb9da1ebd4692ce51dc540224df8592dbfa4fe80d62642dc879cf5eba2`
for preview and `e8808f9bd162aa2e9e7c87a49b5d0a07a90fbc7369da55da858b182ff5c92226`
for both REC states. The hold digest covers increasing addresses as
little-endian 32-bit addresses followed by their final byte values.

The snapshots contain no execution trace of these jobs. Their actual
order, the earlier producer of the five tagged slots, behavior past the
unset services, and physical exposure remain open. No function grade,
delivery verdict or camera contract changes.
