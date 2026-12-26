# E1300025 — Alternating the SYSV field admits 24 Hz, but parity also matters

2026-12-27. ILCE-6400 v2.00 F01, offline full-system QEMU and bounded
Unicorn. The original guest processes each input and writes any files.
The sensor, clocks and codecs are models.

**The guest applied 24 Hz with either alternating phase.** Five traced
24p runs and one run without the TCG observer reached the requested rate.
The original proxy, FIFO and start calculation can now be followed
through a matching YC picture. The private 60M and 100M tests included
readable MP4 entries.

There is a second way to see picture requests. In two new controls the
requested rate stayed pending and the timecode payload still held 4.
An odd frame counter let the fallback reach a usable target. The
[earlier misses](1300024-avcam-4k-start-timing.md) all had even
counters at that calculation. The previous observations stand within
that condition. **A picture request alone cannot prove application of
the requested timecode rate.**

## What was measured

The [ledger](manifests/1300025-field-counter.csv) identifies nine
completed observations. Trace lines start at 1. The MP4 column is a
closed-directory size paired with successful `mtype`. A blank means
no such entry. The separate [media study](https://github.com/AlphaPrism-dev/prism-research/pull/1660)
checks actual video and audio bytes on separately retained cards.

| Boot | Setting | Bit 1 high on | Applied / requested / pending | ABCD | First match | Picture requests | MP4 bytes |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| F2 | 24p 60M | even | 24 / 24 / 0 | 0 | 4 | 36 | 12,586,630 |
| F3 | 24p 60M | odd | 24 / 24 / 0 | 0 | 4 | 36 | 12,586,630 |
| F6 | 24p 100M | even | 24 / 24 / 0 | 0 | 4 | 24 | 12,586,466 |
| F7 | 30p 100M | even | 30 / 30 / 0 | 4 | 4 | 60 | |
| F8 | 24p 60M, no plugin | even | 24 / 24 / 0 | | | 48 | 16,781,022 |
| F9b | 24p 60M | even | 24 / 24 / 0 | 0 | 4 | 48 | |
| F10 | 24p 100M | odd | 24 / 24 / 0 | 0 | 8 | 36 | |
| F11 | 24p 60M | unchanged | 30 / 24 / 1 | 4 | 7 | 36 | |
| F12 | 24p 60M | unchanged | 30 / 24 / 1 | 4 | 6 | 24 | |

F2 through F8 change only the SYSV read in the E1300024 board build.
F9b through F12 use a common separate board with the shared movie
clock on. Neither group enables the additional 4K24 audio policy.
The two groups differ in several inputs. Compare the field policies
within a group. Both polarities admit the rate, and neither
establishes the physical polarity. File closure is a separate result.

## Instruction checks

Across 673,964 events on the eight traced runs, the verifier matched
the 64-site profile, per-site ordinals, Thumb state and requested
dereference addresses and lengths. It matched 8,448 IRQ shadow stores
against the earlier clock reads by output pointer, count and bit.
The creation delay remained 2. At the proxy, 3,219 decisions were
positive and 5,228 negative. Each positive decision reached the call.
The total includes the initial 30 Hz period. A positive decision with
no pending request does not imply a rate change.

The verifier compared all 8,447 pushed records with the same frame's
rate and ten input bytes. Each of 5,233 successful lookups matched a
prior 28-byte record. At the timing handoff it checked the common YC
and audio target, the incoming step-two sequence and each equality
result. The 300 recorded `0x2103/0x103` ordinals agree with the
300 stores at `0x639d213e`. F8 adds a late sampled count of 48.

For example, in F2 the request at line 36,501 is followed by a shadow
store of 1 in line 36,513. The 10-byte proxy record at line 36,540 has
field zero. The return is 1. The call at line 36,542 precedes the
applied word 24 at line 36,545 and the FIFO entry at line 36,547.
The timecode byte used for the selected 24 Hz records was zero. In
F11 and F12 the converter instead received byte 0x40 with rate 30.
The rate consumer is observed through its effect. No identity is
assigned to the nested rejection flag on these traces.

## Why the negative control still got pictures

The guest's normal 24p handler at `0x6369bfa0` takes the fallback at
`0x6369c070` on ABCD 4. It starts with zero. At `0x6369c07a` the
parity of the current VFC and the top-field flag decide whether to
subtract one modulo 2²⁴. With flag 0 and even VFC, the result becomes
`0xffffff`. The later normalization of that odd value yields zero.

F11 has **odd** VFC `0x2c5`, flag 0 and adjusted pin `0x2c2`. It
skips the subtraction. The signed difference at `0x6369c09a` is
negative. With the observed minimum lead 5, the instructions at
`0x6369c09e..0x6369c0ae` advance to the next suitable multiple of
eight, `0x2d0`. The target matches pair seven, from `0x2c4` through
`0x2d0`. In F12, VFC `0x2bf` similarly reaches `0x2c8` on pair six.
Both have zero successful proxy decisions throughout their traces.

The [original-code replay](../../tools/research/avcam_4k_start.py)
uses each of the seven observed 24p profiles with its own VFC, pin,
two offsets, transfer counter, rate, byte and flag. It reproduces
the pre-normalization start, both armed targets and the first match
in all seven cases. Two independent controls per case flip only the
flag or decrease only the VFC by one. In F11 and F12 **each** control
restores the original zero-target miss. These are isolated input
changes in memory fixtures. No hardware status was edited in the guest.

## Inputs and setup

Use the [E1300024 guest, installation and QEMU setup](1300024-avcam-4k-start-timing.md#inputs-and-setup).
The original `avcam_4k_start` output stays byte identical without the
new option. With the option the two extractions produced LF JSON
SHA-256 `c898cf6083ff0857b7774c5a5be7e84a9dc1d1a988b1b03ba41a40d2c145d43b`
under Python 3.15.2 and optimized 3.13.18, Unicorn 2.1.4.

```sh
python -m tools.research.avcam_4k_start "$IMAGE" --field-trials
python -m unittest -q tests.test_avcam_4k_start
```

For F2–F8 use QEMU `005c61c0ef6f6ae615283440b4bb7be51b2c6ddd` and
the exact E1300024 toolchain. In separate build copies change only
the return for `sysv_read` offset 0x28 in `hw/misc/cxd90014_vph.c`.
The original source SHA-256 is
`7dff0a238edb9f5d9ba6bf3480b34632ad540b1850802fc93b5d9f2cacd6acec`.
Retain the upper 30 bits and return bit 0 equal to the frame LSB.
For F2, F6, F7 and F8 let bit 1 be the complement of bit 0. For F3
let it equal bit 0. I recompiled one object with the existing flags,
relinked the existing remaining objects and signed each private
executable using the build's normal entitlement step. The two
private source hashes are `dc1d2f43be00abced1839e3f9a4189a471a28fa95900c637cee4154ac3d6b8a4`
and `97ae3a5cb3b997d88151a19863c2bbf701f93bef89b0048fd6f4e07f163eaedb`.
Use the original capture command with these builds.

For the independent phase selector use the split
[emulator board](https://github.com/AlphaPrism-dev/emulators/pull/21).
Apply the ILCE-6400 and ILCE-6000 setups before building. Supply the
independently reviewed digest of that build. The launcher must match
`3a78bd9fd7be91718c0e6a0d07619f270dce27d761f49dd63e869bee85994d8e`.
The collector checks the board clock and the actual VPH property over
QMP. The `off` arm preserves bit 1 from the register. The `even` and
`odd` arms synthesize only its phase. Use separate private output
paths and one capture at a time per checkout.

```sh
export ALPHAPRISM_EMULATORS=/path/to/emulators
python -m tools.research.avcam_4k_capture 24-60 trace \
    "$UPDATER" "$DATA" "$A6400_QEMU_DIR" artifacts/analysis/field-even \
    --sysv-field even --system-sha256 "$system_sha"
```

Repeat with `24-100` and `odd`, and `24-60` and `off`. Retain the
receipt, codec JSONL and trace. F9b and F12 used the second extraction.
The later media integration additionally reinitializes the encoder
channel on shutdown. That transition is outside this first-start
experiment. No absolute host time, throughput, sensor capture or
second recording follows from this table.

## Failed and excluded attempts

The first constant-high experiment reached neither an accepted live
view nor the required step-42 observation in 38 five-second checks.
The retained trace is incomplete. This is a bounded timeout. It does
not show a permanent guest stop. Three concurrent attempts met the
exclusive output lock before launching. The first split launch failed
before the QMP monitor was available. With a declared research Python
path and the VPH device addressed under `/machine/peripheral/vph`,
F9b completed. One accidental duplicate F10 launch met the same lock.
The ledger uses the successful receipt and full trace, never the
interleaved progress log.

The two [archived physical samples](2291-avcam-live-msc-vs-liveview-mmio-diff-and-pointers.md)
both had bit 1 set. They do not determine field cadence during capture.
The next boundary is to distinguish a physical field sequence from
these two sufficient emulator inputs and to separate the recurring
24p resource transitions from first-picture acquisition.
