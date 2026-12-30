# E1300015. Which exposure inputs make AUTO and MAX diverge?

2026-12-26. Original ILCE-6400 v2.00 updater instructions in Unicorn,
with three archived E8146 QEMU states. No physical frame rate was measured.

**Two upstream halfwords and the frame field jointly determine whether
the two still-display requests separate in this replay.** Changing
`0x643f09c0` alone changes the active count. Changing `0x643f0a40` alone
changes the lower bound. On the captured preview input, changing both
to `0x15e8` gives next counts 2 and 1 for AUTO and MAX with the field
bit clear. With the bit set both requests give 2. Image quality selects
different dimensions without changing this distinction.

The [earlier controls](https://github.com/AlphaPrism-dev/prism-research/pull/1646)
varied the published words directly across separate windows. Here the
[frame handler and the EC task](1300014-avcam-ec-timer-and-queues.md)
generate the words. Two original 0x20 message receives then run the
consumer up to the selected endpoint. The harness selects the order.
There is no code dependency on the earlier branch.

## Four inputs, three stores and a retained count

Let F = `0x64350f04`, A = F + 0x266c = `0x64353570` and
S = `0x643f07bc` (GOT +0x7688). The three captures have these
halfwords on entry.

| Source | Preview | Both recording observations | Effect under the measured conditions |
| --- | --- | --- | --- |
| S+0x204 | 0x13e8 | 0x14e8 | First count at A+4 |
| S+0x20c | 0x13e8 | 0x14e8 | Preview pending count at A+0x18 |
| S+0x284 | 0x13e8 | 0x14e8 | Floor at A+0x14 |
| S+0x28c | 0x14e8 | 0x14e8 | Second floor at A+0x20 |

`0x63b79d58` copies S+0x200 into its output at +0x114 in two groups.
Under the captured gate it copies a further 32 bytes from S+0x280
at `0x63b79da8`. The latter transfer uses the original copy routine
and its unaligned destination. The four calls to
[the count converter](1300013-avcam-ec-count-table.md) consume offsets
0x204, 0x284, 0x28c and 0x20c in that order. The first three count
stores at `0x63db5748` address `0x643ebe98`, `0x643ebee4` and
`0x643ebee8`. The fourth targets the caller's stack.

The ordinary branch at `0x63b9dc38` writes A+4 and A+0x14 at
`0x63b9dcbc` and `0x63b9dd24`. A+0x20 receives the second floor.
The store at `0x63b9f3d4` publishes the pending count at A+0x18.
In recording the branch through `0x63b9f358` replaces its candidate
with A+4. The independent single-input tests distinguish this behavior
from preview. Deliberately pre-filling A+4, A+0x14 and A+0x18 with
6, 8 and 7 also reproduces the normal outputs. All three are rewritten.

## The consumer in the original task

The two command handlers at `0x63bde580` and `0x63bdc3f0` receive
separate nine-byte inputs for commands 0x4033 and 0x40e1. These are
explicit command entries. No host code writes the resulting setting
or frame fields. The guest consumes the first frame message and
executes `0x6392527c`. The second message reaches `0x63927134` with
the frame number from the original sender. The harness stops that
iteration at `0x63928d8a`, after the count stores.

- The settings copy passes through the original LIRO semaphore 23.
  The count goes 1 → 0 → 1 at `0x606a1b78` and `0x606a1b0c`.
  The guest handles event bits and the spin lock. The two flag polls
  return −50. The experiment checks these results, including the
  different outgoing task messages.
- The guest reads A+4 at `0x638fadca`, A+0x18 at `0x63928b14` and
  A+0x14 at `0x63928c30`. The recording selector does not visit the
  still-rate read at `0x63927bba`. Still AUTO and MAX supply hints 2
  and 0. Both recording hints are zero.
- For the tested ordinary range, rounding preserves 1 and otherwise
  rounds up to an even count. The active count is the rounded maximum
  of the first count and hint. The pending count is separately rounded.
  The stores to F+0xa44 and F+0xa50 are at `0x63928ae8` and `0x63928b74`.
- Bit zero of the supplied SYSV +0x28 becomes timing +0xc. In the
  field-zero case F+0xecd is 1 and `0x63928bd8` reads the new active
  count. In the field-one case F+0xecd is 0 and `0x63928bde` instead
  reads the previous count at F+0xa24. The selected value is reduced
  to at most 2 before applying A+0x14 and rounding. The parity check
  uses F+0xed8 plus timing +0xc. That sum is even on these trials.
  The guest writes the result at `0x63928c62` to F+0xed0.

| Inputs | Field | Active AUTO / MAX | Pending AUTO / MAX | Next AUTO / MAX |
| --- | ---: | --- | --- | --- |
| Saved preview | 0 or 1 | 4 / 4 | 4 / 4 | 4 / 4 |
| Preview, both changed | 0 | 2 / 1 | 4 / 4 | 2 / 1 |
| Preview, both changed | 1 | 2 / 1 | 4 / 4 | 2 / 2 |
| Saved recording | 0 or 1 | 2 / 2 | 2 / 2 | 2 / 2 |
| Recording, both changed | 0 | 1 / 1 | 1 / 1 | 1 / 1 |
| Recording, both changed | 1 | 1 / 1 | 1 / 1 | 2 / 2 |

“Both changed” means only S+0x204 and S+0x284 switch to 0x15e8.
For each display pair the other source halfwords stay at their captured
values. In preview standard and high resolution select keys 1 and 3,
heights 570 and 800. Recording retains key 5 and height 1122. With
field zero, the private delay latch at `0xf340203c` receives 0xb4c6,
0xbdd8 and 0x12168 for those keys in order. With field one there is no
latch access in the observed interval.

## Two effects of the same timing selector

The frame handler snapshots the word at `0x6433f504` and byte at
`0x644935b3` on the observed path. At `0x63d3aaba` a word of 3 forces
column 2. Otherwise the byte supplies the column. The store at
`0x638f53f4` writes timing +0x18. The two equality tests at
`0x63b97268..0x63b972c0` produce the flags used at the four conversion
calls. The same choice changes the time operands at `0x638f4f6c` and
`0x638f545e`.

| Column | Timing +0x28 | +0x2c | +0x30 | Preview rearm relative to stamp |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 33367 | 8341 | 4170 | 17423 |
| 1 | 40000 | 10000 | 5000 | 22400 |
| 2 | 41708 | 10427 | 5213 | 23681 |

The preview threshold controls set S+0x204, S+0x20c and S+0x284 to
the same input and retain S+0x28c. In column 0 the codes 0x11e8–0x11ea
give ordinary count 17 and frame count 18. At 0x11eb both are 16.
The equivalent transition at 0x10eb is 33 → 32 before rounding and
34 → 32 afterwards. The column 2 change at 0x12cb is 8 → 7 before
rounding, with **8 on both sides** afterwards. Thus similar ROM
residuals need not have the same downstream effect.

## The synchronous input to EC

The default cases use the
[original ADC service](https://github.com/AlphaPrism-dev/prism-research/pull/1652).
The stock registration interval starts at `0x635ddb2e` and stops at
`0x63a59a1e`. It initializes the 48-byte cache to 0xff, including
the other unit. This is a startup fixture. Only the selected unit-zero
channel is compared to the captured value. No ADC sample is synthesized.

The EC callback dispatches command 0xfff0 to queue 0x720018 with
unit 0 and channel 2. The registered service reads `0x64438968` and
writes 0xffff at message +6. Without registration, the send returns
`0xfffffc04` and the load at `0x638641b2` sees the previous allocator
owner's 0xa5a5 or 0x5a5a. The same caller stores the value at
`0x644155d2`, `0x642fdf5a` and `0x644155b4 + 4 * index`. The incoming
index at `0x6448bc06` is 3, 3 and 0 respectively. A fixed address
comparison initially failed on the second recording sample. Checking
the indexed store at `0x63864892` and the separate index advance
explains the difference.

The two missing-service markers change other guest RAM but leave the
tested selector outputs unchanged. Both registered runs reproduce
identical writable ORIL pages regardless of the marker. This does
not establish fresh ADC data or physical light-response behavior.

## Inputs and setup

Use the [E1300014 inputs and commands](1300014-avcam-ec-timer-and-queues.md#inputs-and-setup).
The same receipt covers this experiment. Each trial constructs a new
original kernel and restores the snapshot data separately. Tests use
the same matrix on both extractions in opposite orders.

| Group | Trials |
| --- | ---: |
| Three captures × saved or paired inputs × two qualities × two rates × two field bits | 48 |
| One changed source halfword at a time | 12 |
| Pending status 0 or 0x400, both fields, each sample | 12 |
| Two stale markers, second registered marker, old counts and register alternatives | 15 |
| Ordinary preview threshold neighbors | 12 |
| Four timing input pairs × six probe values | 24 |

The 111 trials with bit zero pending invoke the EC task. In the other
12 the two upstream words change, but the previously published values
remain in place. The frame task consumes those earlier values. In
preview the additional send to buffer 0x22 also disappears. This is
a controlled test of delivery order and cannot identify the hardware
schedule.

## Observation control and an excluded result

In an early run a write observer on A+0x20 changed the trace for the
single S+0x28c control. The original Thumb `ITE HS` at `0x63b9dd2c`
selects one of two stores. With the observer, when the first store
ran at `0x63b9dd2e`, the reported IT bits were 0x2c00 and the next
load at `0x63b9dd42` disappeared. The later store at `0x63b9dd4c`
then left a pointer (0x64425ca8) in the floor copy at 0x6416fab0.
The final shutter count alone did not reveal the error. This behavior
is consistent with the earlier
[Unicorn ITSTATE observations](0657-unicorn-l3-allocator-gles-init-and-sugilite-gpu.md).

The final [checks](../../tools/research/_avcam_ec_selection.py) retain
a read observer on that word. They check the executed conditional
writer, the following load, and the two shadow values at 0x6416fab0
and 0x6416fab4. No instruction or CPSR modification was made. Every
trial now matches the run without extra observers on the result, total
instruction count, register-transfer digest and digest of all 84
writable ORIL pages. The earlier mismatch is excluded from the result.
The normalized row digest is
`1faf7da93feb73dc46f0c87ddc2a5acc2dbbf630b0b3697baba88bc7fec593e1`.

The test ends before the complete sensor, ISP and panel scheduling
chain. The counter values cannot be converted into a measured panel
refresh rate from this evidence.
