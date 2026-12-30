# E1300031 — The first ILCE-6400 encoder can share mailbox group zero

2026-12-27. ILCE-6400 v2.00 in six cold QEMU 11.1.3 boots with
original ARM code and a modeled video device.

**The channel index can be zero while the response register is
nonzero.** In four boots with the optional cold allocator the guest
read `0x80000000` at `0xf4004020`, selected channel 0 and reused
the control slot for every picture. Two controls on the identical
executable read `0x00010000` and used group 1 for pictures. Both
paths completed a movie and returned to preview.

The [six-run ledger](manifests/1300031-imola-create-runs.tsv)
pins the command stream, returned slots, callbacks, elementary
stream spans, MP4 samples and replay reports. All six sessions
used a fixed synthetic scene with neutral chroma.

| Run | XAVC S choice | First index | Pictures | Group 0 / 1 response reads | Result records | Shared by both cuts |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| m73-hd | HD 60p 50M | 0 | 120 | 245 / 0 | 243 | 182 |
| m73-30 | 4K 30p 100M | 0 | 60 | 125 / 0 | 123 | 106 |
| m73-60 | 4K 24p 60M | 0 | 60 | 125 / 0 | 123 | 108 |
| m73-100 | 4K 24p 100M | 0 | 72 | 149 / 0 | 147 | 122 |
| m73-hd-off | HD 60p 50M | 1 | 150 | 3 / 302 | 303 | 204 |
| m73-30-off | 4K 30p 100M | 1 | 75 | 3 / 152 | 153 | 120 |
| Total | Six cards | | 537 | 650 / 454 | 1,092 | 842 |

## Separating the index from the response

[The native allocation study](https://github.com/AlphaPrism-dev/prism-research/blob/54deac575bc59f8bb075d2e502583705d01d4f50/docs/evidence/3600031-vcdcodec-activation.md)
traces the type-zero MIPS selector and the independent response
formatter. The first free index is zero. The formatter sets bit 31
separately. The successful CREATE path through the native INIT
handshake remains unobserved. These boots test the **conditional
encoding** at the interface to ARM with the existing HLE.

The group-zero load at `0x639d37ee` reads the word at +0x20
from `0xf4004000`. For group 1 the load at `0x639d37f8` uses +0x24.
The adjacent probes record r6 after each load. The [verifier](../../tools/research/_avcam_imola_capture.py)
checks all 1,104 doorbells, the paired reads, the value entering
`0x639d26ca`, the selected r4 at `0x639d26e4` and the return at
`0x639d26de`. Only the CREATE response changed its framing. All
other observed command acknowledgements remained `0x00010000`.

Two original Thumb windows independently check the polling decision
at `0x639d380e` and the field decoder at `0x639d26ca`. A raw zero
returns to the wait path. Setting the low error bit on either
observed word produced 255. No timer completion or service return
is supplied. Separate checks use the driver field and pool address
saved by the guest and the four initialization loops, including
all 2,048 block insertions.

| ARM field | Cold allocator | Rotating allocator, first movie |
| --- | --- | --- |
| Lock address pair, before and after the OS call | `0x639d2dec` / `0x639d2df0` | `0x639d2e0e` / `0x639d2e12` |
| Lock identifier | `0x6805e7` | `0x6805e8` |
| Packet address on the bus | `0x81d80100` | `0x81d84140` |
| Result ring | `0x81d80140` | `0x81d84180` |
| Free pool | `0x64370b14` | `0x64371b28` |
| START block 0 | `0x81e8ea00` | `0x81f0ea00` |
| First PICTURE block 0 | `0x81e8fa00` | `0x81f0fa00` |
| Doorbell | `0xf4004000` | `0xf4004004` |

The driver stayed at `0x643778f4`. Its workspace was `0xa1d91800`
for `0x3f480` bytes. The resource tag at +0x4bc4 stayed 2 on
both paths. The selected pool retained the nonsequential return
order from [E1300028](1300028-avcam-imola-picture.md).
The other pool remained untouched at both checks. The START
tail from +0x1c still contained CREATE bytes on the shared slot.

## A returned quota can precede the release command

The ARM code at `0x639d3078` sends opcode 0x23 for each picture.
In these recordings the sender rewrote the slot with the same
channel and sequence and changed only byte 1 from 0x1f to 0x23.
The verifier runs before and after the lock, compares the complete
packet with the next observed slot and checks the first 48 bytes
against the device log. Independent windows at `0x639d26ec` and
`0x639d27a8` produce the channel close and common END. The final
slot or slots matched the paused guest RAM capture.

An initial check requiring the release opcode on every idle cut
failed on m73-30. At a completed count of 52 and outstanding quota
zero, the slot held picture 51. The original picture report was
trace line 10,444, the last record at the first pause. The release
doorbell was line 10,453. The observed 64 bytes matched the picture
packet exactly. In the other five sessions the release had already
passed at the recorded trace offset. All five matched the release
packet. The verifier derives the phase from the authenticated
prefix and requires the independently paused RAM to agree. A
transition between the two observations can invalidate this test.

## Reading the result ring through original ARM code

There are two distinct streams. A command receives one register
word. Separately, INIT and START publish one result each, each
picture publishes two and STOP publishes one. In three captures
the STOP result reached the ring before the last 0x23. In the
other three it appeared after that release. Both orders precede
channel close and END.

The [result verifier](../../tools/research/_avcam_imola_results.py)
checks the exact address and lap for every logged result. One
slot occupies 64 bytes. All groups use 256 positions. In
m73-hd-off the picture group produced 302 results, so the final
capture had already lost the first 46. The earlier capture provided
each of them. The 204 common entries, including the independent
INIT on group 0, matched byte for byte. Across all six runs the
two cuts had 842 records in common. A missing generation or any
overlap mismatch fails verification.

The original store at `0x639d2876` writes the captured r6 value
256 to `0x64385694`. The verifier places each observed packet into
its original slot and runs `0x639bad0a..0x639bad42` with the
group and index. The interrupt-side code clears a temporary
buffer, calls `0x639d2908` and copies the resulting 64 bytes
into the outgoing message. The window ends before the OS send.

For type 2, `0x639d299e` takes the picture number from +0x0a
and writes it at +8. The result addresses at +0x10 and +0x14
pass through `0x63c01d7c` and reach +0x0c and +0x10 as uncached
aliases. All **537 translated records** matched the complete
observed ARM callback arguments. The invalid group 4, index 256
and null destination returned `0x10003100`, `0x10003200` and
`0x10003300` without changing the sentinel output.

As a separate check, `0x639d2c04` writes `0x80000000 | index`
to the selected acknowledgement port at +0x10 or +0x14.
This establishes the operand for an individual index. It does
not measure interrupt coalescing, physical latency or message
delivery.

The replay used 94,114 trace events, 2,811 submission and retirement
windows and 2,208 additional result windows per pass. It checked
5,931 block returns, all 137,007,625 MP4 video sample bytes and
4,161,715,200 decoded bytes per edit policy. The independent
audio check matched 696,696 stereo frames. The 24p 60M recording
retains a plane index discontinuity at line 11,356 (1 to 2)
after the final release at line 11,280. No hardware encoding,
moving scene or physical 3:2 capability follows from these runs.

## Inputs and setup

Use [the updater and P62 recipe](1300028-avcam-imola-picture.md#inputs-and-setup)
and [the static model](1300030-avcam-imola-static-luma.md#inputs-and-setup).
The combined board includes the ILCE-6000 overlay and the changes
below. No firmware, movie or raw memory bytes are included here.

| Emulator review | Revision |
| --- | --- |
| [#21](https://github.com/AlphaPrism-dev/emulators/pull/21) | `e2367dc93c09f714fe99875b3461db62fb5f6c39` |
| [#22](https://github.com/AlphaPrism-dev/emulators/pull/22) | `5749df0eb2af990e4f451b1792040da387c34a8b` |
| [#23](https://github.com/AlphaPrism-dev/emulators/pull/23) | `438ad4adf8ccf21e9d1afd22c19f12d53a0bc54c` |
| [#24](https://github.com/AlphaPrism-dev/emulators/pull/24) | `09cf6eacd95498fa6322508feb3971fd0f280dbe` |
| [#25](https://github.com/AlphaPrism-dev/emulators/pull/25) | `ef2f13ca94887c1767d86b69edc0b32a97db022d` |

All six boots used system SHA-256
`0191d5df86059b9d7377c27f59551c08f56a613dd33d792cfecfa5aa56465d74`.
The IMOLA C source had SHA-256
`4b4156146396d4c40310eb2fe633001edf028fde3e1f61f21ac03d7b167b4341`.
Enable `movie-restart=on` and the static and CCNR options. Set
`-global cxd90045-imola.cold-channel=on` for P73 and `off` for
P72. In the manifest set `requested_cold` to integer 1 or 0
and record the read-back Boolean as `cold_channel`. Use the
original hold and field choice in the ledger. An earlier pilot
used P72 on both paths and therefore missed the group-zero lock.
It stays outside the six complete comparisons.

Append the [seven register probes](manifests/1300031-imola-create-probes.tsv)
to the 57 P62 probes for P72. For P73 also move `lock` to
`0x639d2dec` and `relock` to `0x639d2df0`. Keep the 95,000-event
cap and `-d unimp`. At `c1record` retain `trace` and `model`
as byte offsets in the trace and device log, each following a
complete record. Take both during the first pause. The second
pause saves the extended windows. Keep the P62 windows plus both
pool cuts (0x1010 bytes at `0x04370b14` and `0x04371b28` at
`c1record` and `c1c`) and 0xd000 bytes at `0x81d80000` at
`c1record` and `c1after`. Both cuts must cover all result generations.

```sh
python -m tools.research.avcam_imola_picture --dev "$dev" \
    --capture "$work/m73-hd/capture.json" \
    --capture-sha256 f5a9a8368d725ed0a7066f3b666371655893562bef1cb77772ad10b5b6598100 \
    --ccnr-movie-stripes on --imola-static-luma --cold-channel on
PRISM_IMOLA_DEV="$dev" PRISM_IMOLA_CREATE="$work" PRISM_IMOLA_P62="$work" \
    PRISM_LUMA_CAPTURES="$work" PRISM_CCNR_CAPTURES="$work" \
    python -m unittest -v tests.test_avcam_imola_picture
```

All six reports and the ledger were reproduced byte for byte
with independent extractions on Python 3.15.2 and optimized
3.13.18 in opposite order. The earlier P62 and QMP-only reports
retain their original identities.
