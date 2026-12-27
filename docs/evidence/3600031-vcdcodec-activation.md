# E3600031 — INIT routing and the first encoder channel

2026-12-27 · ILCE-6400 v2.00 · vcdcodec C1B / C1C · verified offline · [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405)

**Channel zero works as a service index in the original code.** The cold
MIPS allocator selects 0. Passing that index to the independent ARM
service consumer binds the first encoder driver to pool 0. Its START
and first PICTURE pass both original MIPS channel checks. The HD and
UHD image tokens survive through the queue-7 driver. The captured
P62 virtual camera used 1 because its device model starts at 1.
[E3600033](3600033-vcdcodec-command-results.md) compares that model
choice with four subsequent recordings using the optional cold index.

The other [E3600030](3600030-vcdcodec-picture-opa.md) boundary remains.
Task 21 needs bit 1 of `0xbf072010`. The two observed guest values, 1
and 4, both fail that test. The additional IMG2 windows below identify
what would cross the interface and which tasks consume it. No device
response, manager readiness, physical channel assignment, frame transfer
or successful encode is claimed.

## Inputs and setup

Run [the activation verifier](../../tools/research/vcdcodec_activation.py)
from the repository root with [the pinned dependencies](../../requirements.txt).
Extract the unmodified updater using
`python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe`.
The existing [ARM service study](https://github.com/AlphaPrism-dev/prism-research/blob/195152c70552593865faf515e72e295d145259ff/docs/evidence/1300028-avcam-imola-picture.md)
describes the two LIRO service bindings. The verifier checks the original
relocations and uses the updater's kernel implementation for both address
conversions. No code bytes are changed.

| Under `firmware.tar_unpacked/0700_part_image/dev` | Bytes | SHA-256 |
| --- | ---: | --- |
| `nflasha3_unpacked/av-cam.bin` | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `nflasha3_unpacked/vmlinux.bin` | 4,085,888 | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| `nflasha15_unpacked/kmod/liro.ko` | 65,276 | `72cb5700d34ecac6f8a9475f05268e55c94bf972183884bdb0e6d95edc40d9f7` |
| `nflasha15_unpacked/codec/vcd_firmware.bin` | 5,445,340 | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |

The private archive contains both [P62 receipts](3600030-vcdcodec-picture-opa.md#inputs-and-setup)
and two independent device-model readback logs. Each log identifies the
same executable as its paired `capture.json`. The logs exercise four
synthetic CREATE calls per executable without an intervening END. The
first model result agrees with each trace. P62 itself has no probe of
the CREATE response register. These are QEMU WBI inputs, with modelled
media, peripherals and HLE replies. The verifier launches no QEMU
process and never supplies an HLE result to the MIPS manager.

| P62 case | File under `status/` | SHA-256 of separate readback log |
| --- | --- | --- |
| `m64-hd` | `create-response-hle1.log` | `9282d809f81b33e54f60b8942d54c8187e96f8e3b227aa558b74ccb559a50348` |
| `m64-30` | `create-response-hle2.log` | `1114808f5e466f23be89b9c677235cb69f265d6295ed588305e248a3f418800d` |

```sh
set -e
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
out=$(mktemp -d)
python -m unittest -q tests.test_vcdcodec_activation
python -m tools.research.vcdcodec_activation --dev "$dev" \
  --captures "$P62_ARCHIVE" > "$out/activation.json"
python - "$out/activation.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != "de990d36e5c9655a1a1e19e0bc3613873819bf022997b6460bb4578eafe17bd0":
    raise SystemExit("unexpected activation result")
PY
```

The two stock extractions produced identical LF JSON on Python 3.15.2
and optimized 3.13.18 with Unicorn 2.1.4. Only the constructed tests can
run without the private inputs. The captures and model logs stay outside
the repository.

## 1. Why the first channel differs

The original ARM consumer reads group 0 at `0x639d37ee` from
`0xf4004020`. At `0x639d380e` raw zero selects another wait. For a nonzero
word the guest clears the register at `0x639d358c`. CREATE at
`0x639d26ca..0x639d26e4` returns 255 on a nonzero low halfword, otherwise
bits 16 through 23. The tests enter the decoder with measured words,
leaving the preceding timer service, device load and lock calls separate.

| Word source | Word | Decoder result |
| --- | --- | --- |
| Guest clear | 0 | Wait arm, before the next timer call |
| Original MIPS INIT | `0x80000000` | 0 |
| Original MIPS CREATE while INIT is incomplete | `0x80ff2000` | 255 |
| Original PICTURE check with image address +1 | `0x80003901` | 255 |
| Two model-only readback series | `0x00010000` through `0x00040000` in steps of `0x10000` | 1, 2, 3, 4 |

The INIT and PICTURE words are field controls. They do not stand in for
successful CREATE. The MIPS packer `0x800dc78c` combines bit 31, the
low eight bits of a3 shifted left 16 and the low halfword of a2. In
the successful CREATE arm the static call at `0x800ddf24` uses the
selector in s3 and zero error. Thus index zero has a nonzero encoding.
The model's first word also satisfies the nonzero test, with index 1.
No increment occurs in the ARM decoder. The four readbacks test field
extraction only. They do not establish four allocatable encoder channels.

`0x800dcbf0` tests the occupancy byte at manager +0x6a8 + 0x688×index
for the recorded type-zero request. The captured header +0x38 is 1.
In this branch the limit is three and the first byte is free, so the
guest returns 0. [E3600030](3600030-vcdcodec-picture-opa.md#3-separate-channel-and-driver-windows)
paired a fresh channel 0 with a channel-1 START and obtained `0x2001`.
Here the same cold result becomes an **index argument** to the independent
ARM service consumer at `0x639b2a1c`. No port accepts a fabricated CREATE
word. The MIPS manager remains in state 1 with occupancy byte zero.

## 2. Objects, pools and the original packet producers

The singleton caller supplies common object `0x64370b0c` and owner
`0x643778e8`. The global owner service is outside the experiment.
The local constructor window `0x63d51764..0x63d51840` initializes two
encoder objects, quota 24, the free-driver ring and a separate ring of
resource values 2 and 3. The four passes through `0x639bb278` in P62
match the descriptors and address bounds built by `0x639bb1ac`. Each
pool contains 512 entries spaced by 1024 bytes. The verifier checks all
2048 guest entries against that layout.

The two request FIFOs receive an encoder configuration and a callback
reference through `0x639bb71a`. Three external bank pairs come from the
recorded CREATE. The fourth pair comes from the original workspace
FIFO via `0x639bb4d4`. The guest packs CREATE over INIT in slot 0.
The resulting 64 bytes match P62. From the saved caller frame, the
service inserts its channel keys, removes the first available driver
and stores the key at driver +8 via `0x63d4f078`. The window ends before
the client callback. Both choices take **driver `0x643778f4`, workspace
`0xa1d91800` of size `0x3f480` and resource value 2 at driver +0x4bc4**.

| Binding | Cold selector 0 | P62 index 1 |
| --- | --- | --- |
| Driver +0x0c / +0x10 | `0x64375868 / 0x64383204` | `0x6437607c / 0x64383a18` |
| Pool object at driver +0x14 | `0x64370b14` | `0x64371b28` |
| Driver +0x4ba4 | `0x64374b98` | `0x64374ecc` |
| Lock operand | `0x6805e7` | `0x6805e8` |
| Command bus slot | `0x81d80100` | `0x81d84140` |
| ARM doorbell | `0xf4004000` | `0xf4004004` |
| START +0x0c / +0x10 | `0x81e8ea00 / 0x81e8ee00` | `0x81f0ea00 / 0x81f0ee00` |
| PICTURE +0x10 | `0x81e8fa00` | `0x81f0fa00` |

START uses the five observed input fields and four stable P62 blocks.
PICTURE uses the first 524-byte parameter. The ARM functions at
`0x639b6f20` and `0x639b95f0` consume four and eleven blocks, leaving
497. The pre-lock and post-lock windows are independent. There is no
lock acquisition, reply, credit return or release between them. The
same channel-1 commands match both P62 slots byte for byte. Hook-free
controls with different START padding reproduce all four command pairs.
The channel-zero START reuses the CREATE slot and retains its byte +0x0b
and bytes +0x1c through +0x3f. The original validator accepts that input.

The group-zero ISR and manager still reach the `0x2000` report.
In separate calls the recorded CREATE already has byte +4 equal to the
cold index. The original pool, channel, checker, adaptor and controller
functions accept the consistent channel-zero START and PICTURE. At
`0x800089d8` RX +0x3d is 0. RX +0x10 is `0x271fa400` for HD or
`0x287bb000` for UHD, with grids of 120×68 and 240×135 respectively.
Changing the OPA pool preserved the image token. No source pixels were
mapped.

## 3. What the missing INIT exchange would carry

These are **independent argument windows**, with the original RTOS
initializers and diagnostic ring controls. Each decoder receives the
other CPU's measured pending operands. No queue entry is written by the
host. Physical transfer, event order and register semantics remain open.

1. Task 21 prepares `(0x100, 0x8075f240)`. Its guest handle points to
   128 bytes. +0x24 and +0x2c split 60 MiB into adjacent regions of
   `0x141d800` and `0x27e2800` bytes. Changing the conditional bus origin
   from `0x81000000` to `0x80000000` changes only +0x0c, from `0x8175fd00`
   to `0x8075fd00`. The handle and command pointer stay fixed.
2. IMG2's receiver needs `0xbe000010` at `0x804e2c94`. Its separate
   decoder at `0x804e1bc4` takes the two fields in its stack frame.
   The original interrupt send routine `0x8050b9c8` puts the pointer
   on data queue 1 and `(0x8200, pointer)` on queue 5.
3. With every UCP port unavailable, task 3 reaches the write to 0x11 at
   `0x804e6150` and task 4 reaches the delay-slot write to 0x10 at
   `0x804e1acc`. A second experiment records only guest **outputs**.
   A store destination exists for that instruction alone. Reads and
   waits still have no value, including a direct read of the written port.
   From independent copies of the dispatcher output, task 3 emits three
   UCP writes and needs `0xbe000050`. Task 4 receives both queue-5 words,
   invokes `0x8050d8e4`, sends `0x8203` to queue 7 and emits 19 UCP
   writes. It requests `(0, 0)` at `0x804e2db8` before the reverse
   `0xbe000010` poll. No device accepting those writes is established.
4. The IMG1 decoder at `0x80007174` classifies this pair as `0x242`
   on queue 21. The original INIT remains queued. Calling `0x80109608`
   on this early input asserts at line `0xaa`. The actual driver state
   is still 0. Stores at `0x80108f24/28` would set state 1 and the sender
   only after the send returns. No `0x4c1` report reaches queue 3.
5. The separate IMG2 task-9 startup request `(0x10000, 0)` instead gives
   `0x4c0` through queues 22 and 3. The manager writes 1 to `0xbf048004`
   and reaches the load of `0xbf048000` at `0x800e72d4`. Hook-free
   two-instruction controls reproduce the unmapped addresses of each
   device load above, including the IMG1 ISR status load at `0x80007154`.

A bounded search of both text ranges for LW, SW, ORI and ADDIU with
immediate `0x2010` finds five sites in IMG1 and none in IMG2.
`0x80007154` tests the receive side and `0x8010b204` tests send readiness.
The ISR writes 4 at `0x800072a4`. A separate sender `0x800ad9cc` forms
the address at `0x800ad9e8`, writes command `(0x81, 0)` and stores 1 in
the return delay slot. Its IMG2 classification produces only `0x8205`
on queue 5. The regular sender's store of 1 at `0x8010b24c` follows the
readiness check. The search cannot exclude indirect aliases.

Keeping 1 or 4 in RAM after the actual guest stores led to 256 reads
and the line-0x32 assertion in each separate sender control. Neither
value supplies the required bit. This control establishes only the polling
behavior with a retained RAM value. The next missing evidence is the device-side
transition for the command port and its peer. [U-03](../map/coverage.toml)
remains partial.
