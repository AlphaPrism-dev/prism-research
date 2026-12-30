# E3600034 — IMOLA boot status, late results and acknowledgement

2026-12-27 · ILCE-6400 v2.00 · vcdcodec C1C / C2B · verified offline · [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405)

**One notification can cover many results.** In six replays, immediate
service produced 543 notifications. Deferring the first acknowledgement
in each run produced 12. Both schedules gave byte-identical MIPS records
and corresponding ARM allocation requests in the same order. A separate
repeat crossed position 255. The ARM cursor wrapped to 0 while the
16-bit result serial reached 256.

These are **late error results**. The inputs come from the same
[six modeled recordings](https://github.com/AlphaPrism-dev/prism-research/blob/4acc4cdb78e85375039c45ad89346e29648937a5/docs/evidence/1300031-avcam-imola-cold-channel.md)
as [E3600033](3600033-vcdcodec-command-results.md). The MIPS manager
remains in state 1 with INIT incomplete. The sender follows its captured
command order even after the native CREATE rejection. These windows
show how a VCD diagnostic reaches the ARM consumer under stated
conditions. They do not predict the schedule or results of a working
encoder.

## Inputs and setup

Run [the result verifier](../../tools/research/vcdcodec_result_ring.py)
from the root with the repository dependencies. Use the four
[verified updater images](3600031-vcdcodec-activation.md#inputs-and-setup)
and the [six private P72/P73 archives](3600033-vcdcodec-command-results.md#inputs-and-setup).
The P62 logs are unnecessary here. The verifier checks the image sizes,
digests, LIRO relocations, archive manifests, recorded slots and
parameter blocks before replay. No system or camera is started.

```sh
DEV=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.vcdcodec_result_ring --dev "$DEV" \
  --captures "$CAPTURES" > results.json
python -O -m tools.research.vcdcodec_result_ring --dev "$DEV" \
  --captures "$CAPTURES" --reverse > reverse.json
cmp results.json reverse.json && shasum -a 256 results.json
python -m unittest -q tests.test_vcdcodec_result_ring
```

The two updater extractions, Python 3.15.2 and 3.13.18, both traversal
orders and Unicorn 2.1.4 give 4,950 bytes with SHA-256
`38a125f897eecaea10513fe5d5e6aeab3f480b3bcdc0511a0311dea5c8ed1ebd`.
The [ledger](manifests/3600034-vcdcodec-result-ring.tsv) contains
digests only. The hermetic test reconstructs every stream digest
from the declared layouts, counts and schedules without private data.

## 1. Boot status supplies the initial cursors

A first attempt to follow the state reporter from the pending INIT
snapshot reached a copy with **no initialized ring destination**.
The header was present, but none of the four writer descriptors had
been constructed. That run supplies no result transfer evidence.

In [E3600031](3600031-vcdcodec-activation.md), IMG2 task 9 prepares
`(0x10000, 0)`. The IMG1 decoder and tasks 22 and 3 carry tag
`0x4c0` to `0x800df42c`. This path needs the unavailable load of
`0xbf048000` at `0x800e72d4`. A separate hook-free prologue control
leaves the page unmapped. No readiness value is supplied.

The **independent** callee at `0x800df474` is `0x800e0db8`.
Its arguments are the observed service at receiver +8 and the relay
tag. Before a fresh INIT, the guest constructor `0x800e0bd0` returns
the same service at `0x802ee400`. The callee reads header +0x14
(group count 4), +0x16 (capacity 256) and +0x1c + 8 × group
(result base). For each lane it builds a five-word descriptor at
service +0x1c + 20 × group. The words are start, bytes, exclusive
end, next write and next unread. All four ranges span 0x4000 bytes.
A normal INIT preserves these descriptors. The verifier checks each
pointer against its own bus origin after each dispatch and return.

`0x800e196c` parses the version fields. At `0x800e0f38` IMG1 stores
`0x81221310` to `0xbf044104`. In an independent ARM interrupt
iteration the mask and group tables at `0x63e23e9c` and `0x63e23eb0`
select mask `0x100`, group `0xff`. The corresponding load and
clear at `0x639d38f2` and `0x639d3946` use `0xf4004104`.
Bit 31 selects the BOOTED loop. It sets all eight cursor bytes to
255, clears all eight phase words and prepares a 76-byte request
with a boot indication and group 255. Selecting only mask `0x10`
at this iteration leaves the boot word untouched.

This differs from the [device model examined here](https://github.com/AlphaPrism-dev/emulators/blob/e2367dc93c09f714fe99875b3461db62fb5f6c39/emulators/qemu-a6400/qemu-overlay/hw/misc/cxd90045_imola.c),
whose boot timer uses group 0, mask `0x10` and `0x80000000` at
`0xf4004030`. The experiment identifies compatible producers and
consumers. The physical mapping between these processors, the earlier
hardware load and interrupt assertion remain unverified.

## 2. From a command reply to a late result

After the immediate register write in E3600033, the same dispatch
continues through `0x800dc2a4`. START and PICTURE each produce one
record. CREATE, release, close and END follow their previously measured
error paths. In this experiment no additional result comes from INIT.
The three additional diagnostic log rings use the guest freeze
operation at `0x800f7000` with IDs 17, 18 and 20, avoiding timer reads.

| Offset | Operand in the measured 64-byte records |
| --- | --- |
| +0, +1 | Mailbox group and encoder index, both 0 or both 1 |
| +2, +3 | Type 0 for START or 1 for PICTURE, then indicator 1 |
| +4 | Little-endian halfword 0x2000 |
| +6 | Little-endian serial from the original increment at 0x800e2030 |
| +8 | Command byte +5, zero here |
| +0x0a | Picture command halfword +6, zero for START |

The remaining bytes are zero in these trials. The writer
`0x800e0f44` copies 64 bytes, executes cache operation 0x1a and
advances the pointer by 64 with wrap at the exclusive end. The
first pending result invokes `0x800e16dc`. Its store at
`0x800e17cc` sends `0x20000000 | index` to
`0xbf044030 + 4 × group`, leaving state 1. A second result before
acknowledgement changes state to 2. Later writes advance the cursor
without overwriting the outstanding notification.

## 3. ARM consumption and return to the writer

For each observed output, start at `0x639bac08` with an explicit
mask and table offset. The unmatched mask control retains the original
word. The selected path loads and clears `0xf4004030` or
`0xf4004034`. Bit 29 and the low byte select the latest announced
slot. The two byte arrays at `0x644951e7` and `0x644951eb` track
the announced and processed positions. The corresponding phase words
at `0x64370af4` and `0x64370ae4` flip on wrap.

The interrupt loop visits each live position. The original slot reader
and copy preserve the eight-byte header and place the picture number
at ARM body +8. The verifier checks every byte of the 76-byte request,
the saved group, index and return address. At `0x639bab82` the guest
requests length 76 from OS object `0x6800f3` with flag 1. This is the
boundary before allocation. No OS message or service return is supplied.

Each continuation at `0x639bad46` is a separate argument window
using the saved group and index. Intermediate slots prepare another
request. The end of the batch invokes `0x639d2c04` and stores
`0x80000000 | index` at `0xf4004010` or `0xf4004014`.
Given this exact output at the corresponding IMG1 input, the original
interrupt path enqueues tag `0x204` or `0x205` on queue 3. Task 3
calls `0x800e12d8` and advances the read pointer. A matching return
in state 1 clears the state. In state 2 it publishes the latest written
position and leaves state 1 until that position is acknowledged.

## 4. Scheduling controls

| Input | Records | Immediate notifications | Deferred notifications | Last slot |
| --- | ---: | ---: | ---: | ---: |
| m73-hd | 121 | 121 | 2 | 120 |
| m73-30 | 61 | 61 | 2 | 60 |
| m73-60 | 61 | 61 | 2 | 60 |
| m73-100 | 73 | 73 | 2 | 72 |
| m73-hd-off | 151 | 151 | 2 | 150 |
| m73-30-off | 76 | 76 | 2 | 75 |
| Repeat m73-hd-off twice in the same ring | 302 | 302 | 4 | 45 |

The last row reuses the same commands and keeps the writer and reader
state across the boundary. It is a scheduling control. In the deferred
case the announced endpoints are 0, 150, 151 and 45. The last batch
covers 152 through 255 and 0 through 45. At serial 256 the repeated
picture is 104 and the slot is 0. No interval contains a full ring of
unread results. All four descriptors, pending flags, channel serials,
queue counts and port writes are checked. After each schedule the
read and write pointers agree and the pending flag is clear.

The register input origins are `0x81000000` and `0x80000000`.
The second uses an ARM instance without hooks and different stack
padding. Both schedules at each origin must agree on every result and
request. Signal digests cover little-endian pairs of notification and
acknowledgement words. The tests do not establish OS delivery, real
bus timing, interrupt coalescing on hardware, image fetch or encoding.
