# E3600027 — AVC length accounting and the 0x8322 header notification

2026-12-27 · ILCE-6400 2.00 updater · vcdcodec F04 · verified offline · [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405)

**The length at job +0xe98 advances the elementary stream cursor.
IMG1 sends 0x8322 from a pending header log.** Its 20-byte body has
neither the job pointer nor a length field. The pointer travels earlier
in `0x8321`. In a separate run of the original callback methods, zero
length still reached the header writer. A nonzero length with no COD
weights failed earlier at `sum_isatd`.

This continues [E3600024](3600024-vcdcodec-avc-geometry.md). All
message headers, enqueues, moves and releases below are guest operations.
The experiment enters **separate CPU routines** with data arguments.
It never supplies a device status, UCP value, interrupt, return code or
queue entry. The mailbox transfer is **unobserved**. These measurements
do not establish working hardware, a complete encode or a recording.
[U-03](../map/coverage.toml) remains partial.

## Inputs and setup

Run [the verifier](../../tools/research/vcdcodec_mbp_lengths.py) from the
repository root with [the pinned dependencies](../../requirements.txt).
It uses [E3600025](3600025-vcdcodec-input-format.md)'s two image pins
and E3600024's existing Unicorn runners. For a fresh extraction use
`python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe`.
The extraction directory follows the input basename.

| Under `firmware.tar_unpacked/0700_part_image/dev` | Bytes | SHA-256 |
| --- | ---: | --- |
| `nflasha3_unpacked/av-cam.bin` | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `nflasha15_unpacked/codec/vcd_firmware.bin` | 5,445,340 | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |

```sh
set -e
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
out=$(mktemp -d)
python -m tools.research.vcdcodec_mbp_lengths \
  --avcam "$dev/nflasha3_unpacked/av-cam.bin" \
  --vcd "$dev/nflasha15_unpacked/codec/vcd_firmware.bin" > "$out/lengths.json"
python - "$out/lengths.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != "784f4e23a39f8e5961e7f72c242b16892b4bb386b36a9b1b6e09951d0c244e52":
    raise SystemExit("MBP length receipt differs")
PY
python -m unittest tests.test_vcdcodec_mbp_lengths -q
```

Two extractions gave the same 12,836-byte JSON on Python 3.15.2 and
optimized 3.13.18 (`-O`, `--reverse`), Unicorn 2.1.4. The
[hermetic tests](../../tests/test_vcdcodec_mbp_lengths.py) use constructed
inputs. The receipt includes the operands, measured words, header sizes,
assertion lines and the first unavailable port in each strict probe.
The eight main header cases have digest
`261280ad9906f89234b5519584ed76905a2f6cd42544a0c472ae4d32971058cc`.
The four ES bank controls and two cases with identical slot lengths
are recorded separately. The existing Python CXD interpreter independently
checked 90 complete IMG2 returns, 14 aggregate return values and 126
unavailable-port results.
The mid-function arithmetic measurements use Unicorn alone.
A supplementary MIPS write hook raised exception 20 as in E3600003.
The verifier checks guest memory at call boundaries. A separate
pre-instruction trace of word loads and stores reproduced the receipt.

## 1. Which job and which bank?

- The original ARM open and SFMC windows supply CREATE, baseband and
  stream arguments. The AVC lookup selects row 0 or 37 for the UHD pair
  and again by height for 3240×2160. The stores at `0x639c81b2` and
  `0x639c8184` set stream +1 to 1 and 0 respectively. Both use a
  progressive input, ID 3, pitch rounded to 64. The ARM object graph,
  geometry, timing word and bus ranges are caller inputs as in E3600024.
- IMG1 runs the argument checkers, pool allocation and adaptor methods
  separately from manager startup. `0x800ef094` writes AVC body +0x3f
  as 2 or 0. Queue 4 sends the configuration to the original tasks.
  Queue 10 selects that byte at `0x8003e1e4`. Through `0x8007d54c` and
  `0x800992f8` the guest sets bit 16 at template +0x988 at `0x8009c6f0`.
  Codec bits 15:13 are zero in every tested job.
- The verifier copies the template and the 44-byte environment block
  produced by `0x8003cb64` to an aligned job, with a caller reference
  and two buffer tokens. There is no received picture or GOP attachment.
  `0x80037368` sends `0x8307`, ending this window before sender
  bookkeeping. Queue 12's `0x800281d8 → 0x80025f08` sends the same
  pointer to queue 21 in `0x8307` and queue 14 in `0x8321`, then
  `0x80024ebc` appends the pending records. The task identities and
  stacks come from `0x8019da98`. Order of service is a fixture.
- Rows 0 and 37 have identical CREATE and baseband bytes for each of
  3840×2160 and 3240×2160. Ten stream bytes differ. In the complete
  4,608-byte job at this point, **only bit 16 at +0x988 differs**.
  The verifier checks the entire pair before accepting the comparison.
  The receipt's `slots` field is the part count at job +0xaf7 (1, 4 or
  8). The two accounting records below have a separate 0x5c-byte stride.
- IMG2 receives a copy of this 0x1200-byte job as a function argument.
  With job +0xb1c bit 5 clear, `0x804f3e34` selects the first result bank
  and loads the accounting globals from `job + 0xe40 + 0x5c * slot`.
  The two +0x58 fields are therefore **+0xe98 and +0xef4**.
  The similar stores at `0x8003c578` and `0x8003c760` use a base
  displaced by 0x8000 in a different IMG1 object.

## 2. A slot length, a pair of totals and an independent header size

The first slot uses deliberately distinguishable numeric inputs.
A, B, C, D and E are the words at slot +0x54, +0x1c, +0x20, +0x48
and +0x4c loaded by the guest. The second slot has only A and E set.
No input is presented as an observed encoded length.

1. The `0x804f2960` prefix sets `gp-0x7d7c` to the complement of the
   framing bit. Reloading the counters via `0x804f3e34` is an independent
   arithmetic setup. In `0x804f2fe0..0x804f3078` the guest computes
   `T = A + D + (B >> 3) + (C >> 3)`. It stores T at +0x54. With
   Annex B it stores T at +0x58 at `0x804f3074`. With length prefixes
   the delay-slot store at `0x804f3088` writes **T + E**. For B=17
   and C=31 the two shifts add 5. Shifting the sum would add 6.
2. In an independent `0x804e5e70` call, `0x804e5f20` reads only
   the first slot's +0x58. The cursor advances by the header reserve
   plus this word rounded up to 1024. A cleared cursor with nonzero
   ES base `0x25080000` asserts at line 0x10b. Separate zero-origin
   arithmetic controls use reserve 3072 and capacity 8192 or 4096.
   The 1020 and 1027 inputs advance by **4096 and 5120**. At capacity
   4096 the former wraps to zero and the latter asserts at line 0x113.
   None of the cursor controls supplies an address to the header test.
3. `0x804f308c` sums the two +0x54 words into job +0xd18 via
   `0x804e7948` and the two +0x4c words into +0xd1c via `0x804e7950`.
   Neither +0x58 enters these sums. IMG1 `0x80026468` copies both
   totals into +0xb98 and +0xb9c respectively. At `0x804f3284..0x804f32b4`
   the same IMG2 aggregate routine also copies the two lengths and then
   the two T words to **+0xd7c, +0xd80, +0xd84 and +0xd88**, in that order.

| ARM rows and key | A,B,C,D,E / second A,E | +0xe98 (length / Annex B) | +0xef4 | +0xd18 / +0xd1c | First bit count |
| --- | --- | ---: | ---: | ---: | ---: |
| 0,37 · 3840×2160 | 101,17,31,9,7 / 19,5 | 122 / 115 | 24 / 19 | 134 / 12 | 1184 |
| 0,37 · 3240×2160 | 1006,17,31,9,7 / 19,5 | 1027 / 1020 | 24 / 19 | 1039 / 12 | 8424 |
| 6,43 · 1620×1080 | 101,17,31,9,7 / 19,5 | 122 / 115 | 24 / 19 | 134 / 12 | 1184 |
| 84 · 1080×720 and 37 · 3240×2160 | all zero | 0 / 0 | 0 / 0 | 0 / 0 | 112 |

### What IMG1 checks against its ES allocation

Separate calls on the installed ES object at controller +0x4620 use
`0x8014c948` with span input `0x2000000`, then `0x8014b708` to reserve
the bank through the guest allocator. Omitting that reservation led to
the boundary before a diagnostic timer read at `0x8011b5ac`.
The two 3240×2160 jobs get
a 3072-byte header reserve and a 4 MiB span. The consumer `0x8014bf58`
computes a smaller allocation limit of **5120 bytes** for these inputs.
At `0x8014c0a4` it reads **+0xd7c** and adds the reserve after rounding
this first length up to 1024. The 1020 and 1027 cases above therefore
request 4096 and 5120 bytes, matching the independent IMG2 advances.

Increasing only A to 2034 gives T=2048 and a two-slot total of 2067 in
both jobs. Annex B requests exactly 5120. Length prefixes give 2055,
request 6144 and hit `need_size <= allocated_size` at line 0x11a.
All three in-range calls reach the address assertion at line 0x12e,
comparing the allocated buffer plus reserve (`0x25080c00`) with zero
at +0xd4c. No destination is inserted. The output object stays untouched.
This tests the installed consumer independently of picture release.

## 3. Which operations need an external interface?

The [earlier ledger](../vcdcodec-map/mips-cxd-e9668-01.jsonl) records
UCP-assisted function replays. Here the UCP map stays empty and strict.
The arithmetic above is a separate instruction window. No failed poll is
resumed with a chosen result.

- The full COD setup `0x804e3994` first needs UCP read 0x400.
  `0x804e37e4` reaches a write to 0xa00 at `0x804e7f00`.
  On the AVC accounting side, `0x804e4480` enters `0x804f2d0c` directly
  for the four- and eight-part inputs or via `0x804e6a04` for the
  one-part input. The first unconfigured access is a write to port 0
  at `0x804f2d2c`. The length field is still zero there.
- Static data flow carries UCP 0x3da into the running count at
  `0x804f2d88..0x804f2da0`. The final-part arm also adds an earlier
  counter and shifts at `0x804f2dd8..0x804f2de4`. Job +0x528 bit 13
  selects additional 0x3db and 0x3dc operations. Independent probes
  refuse unconfigured reads of 0x3d9..0x3dc. The first 0x3d9 observation
  was initially attributed to PC `0x804f2d48` alone. The runner reports
  the branch at `0x804f2d44` and executes that read in its delay slot.
  The full finalizer `0x804f2fc0` needs port 0, then bit 0 of 0x3c0
  before the write of `0x40000000`. Actual counts and readiness are open.
- Heap setup `0x804e0424` and `0x804e39fc..0x804e3b48` create the
  internal rings and clear the ES cursors. The guest inserts the job at
  `0x804e3efc` and moves its pointer into the second ring in the prefix
  of `0x804e4480`. A separate state-table entry (`0x8052de54`,
  `0x804e4274`) reads that pointer, calls the aggregate routine and
  requests **(0x30, 0)** at `0x804e2db8`. This does not establish a
  transition from the `0x8052de34` entry on a running device.
- With only heap and rings, semaphore 1 is empty and the sender takes
  the wait arm at `0x8050b634`. Adding the original RTOS initializer
  through `0x8050c6b4` copies its initial count of 1 from `0x8052fef4`
  to `0x805339c4`. The sender consumes it and reaches `0x804e2df0`,
  immediately before the first read of `0xbe000010`. Bit 1 gates the
  stores to `0xbe000000/04`. No mailbox write was observed.

## 4. How IMG1 gets to 0x8322

**Static link across the missing interface.** IMG2's COD sender at
`0x804e38bc` requests (0x20, 0). The CBE request above is (0x30, 0).
On IMG1, `0x80007128` tests bit 3 of `0xbf072010` and reads
`0xbf072008/0c`. With a zero second word, 0x20 and 0x30 select
queue-21 tags 0x234 and 0x236. The table at `0x801942dc` selects
`0x80107208` and `0x801073ec`. The test stops the interrupt routine
before its first status read. The register transfer and IRQ are open.

**Executed CPU units.** The cold queue-21 driver asserts at line 0xde
on the real `0x8307`. In a separate sequencer instance, the original
constructor `0x80105b6c` initializes the queues. A type-zero request
uses the job pointer and sender ID from `0x8307`. `0x80106460` adds a
COD entry before the command poll at `0x8010b204`. No driver status
is assigned. Diagnostics use the original pool constructor and guest
log-freeze method `0x800f7000` for IDs 0x25..27 and 0x2d. Without
freezing 0x2d, the earlier diagnostic timestamp read is `0xbe0000ac`.

- Enter each sequencer callback directly with its object only. Calling
  CBE first asserts at line 0x10b with an empty CBE queue. In order,
  COD → CBE → BSIO depths are (1,0,0), (0,1,0), (0,0,1). The guest
  sends `0x30b` then `0x30c` to queue 12. The driver input remains
  pending on queue 21 throughout. No interrupt delivery is inferred.
- Without the COD weights, `0x30b` hits `sum_isatd` line 0x264 even
  with +0xe98 = 1027 and +0xd18 = 1039. Bits 17:16 at job +0xb1c
  select the COD path at `0x804e7b10..0x804e7b6c`. For selectors 0
  and 1, separate IMG2 calls to `0x804ec640` and `0x804ef244` read eight
  cold table zeros, substitute one per entry and write **8** to +0xcf8.
  These are guest fallback values. No image statistics were measured.
  The original queue-12 consumer produces seven 12s and a final 16.
- `0x30c → 0x8002847c → 0x80026468 → 0x80024d34` consumes the pending
  header log and sends `0x8322`. Queue 14 takes the 24-byte `0x8321`
  and then this 20-byte notification. `0x800237f0 → 0x80023910`
  enters `0x800792a8` with the retained job. This template has PPS and
  AUD only, 14 bytes, no SPS or GOP attachment. The run ends **before**
  copying to the still-zero destination. An independent `0x80074080`
  call reaches `0x80074120` with
  `8 × (job[0xb98] + manager[0x1ae4] + manager[0x1ae8])`, here
  `8 × (combined + 14 + 0)`. The separate suffix total does not enter
  that first call.

**Same lengths, different counts.** Repeat the 3240×2160 row-0 job
with the second slot's (A, E) changed from (19, 5) to either (50, 5)
or (19, 36). Both give **1027 and 55** in the two length words. The
guest sends a 20-byte `0x8322` in each case. The totals at
`+0xb98` and `+0xb9c` are (1070, 12) and (1039, 43), respectively. The
first call takes **8672 and 8424 bits**. Moving 31 between the two
operands changes the count by 248 bits while preserving both lengths.

The remaining dependency is a correlated on-chip command, counter and
interrupt trace through real driver initialization. This experiment
establishes where those observations would enter and how the CPU uses
their data. No slice payload or final file size was recovered.
