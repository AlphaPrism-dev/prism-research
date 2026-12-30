# E1300020. What an S1 half press changes in the ILCE-6400 mode sequencer

2026-12-26. Verified offline on the ILCE-6400 2.00 updater with original
ARM/Thumb code, twelve independent QEMU traces and two boots without
the plugin. Addresses are ORIL virtual addresses unless marked otherwise.

**The first press request selects CS 0x111. Its own completion selects
0x103 while the key is still down.** In 32 traced presses, the first row
lasted one MAIN interval 23 times and two intervals nine times. The next
shutter count fell from 4 to 2 on every 0x111 and stayed at 2 for **one**
0x103 interval. Its return to 4 preceded key release.

This leaves two different questions. The first is why the calculation
changes on the same display settings. The second is whether the next
value gets copied into the current value. The latter requires a separate
zero-phase gate. Twelve of the 32 short pulses missed that gate entirely.
Only the [comparison profile](../../tools/native/ilce6400-s1/compare.tsv)
observed the downstream SVD comparison itself.

| Interval in the observed route | CS / EC | EC pair read by MAIN | Bound read by MAIN | Active / pending / next | EC writes for the following interval, +0x14 / +0x20 |
| --- | --- | --- | --- | --- | --- |
| Settled preview | 0x102 / 0x302 | +4 / +0x10 | +0x14 = 4 | 4 / 4 / 4 | 4 / 2 |
| First S1 row | 0x111 / 0x303 | +0x18 / +0x1c | +0x20 = 2 | 4 / 4 / 2 | 2 / 2 |
| Extra 0x111 if completion is still unread | 0x111 / 0x303 | +0x18 / +0x1c | +0x20 = 2 | 4 / 4 / 2 | 2 / 2 |
| First successor | 0x103 / 0x304 | +4 / +0x10 | +0x14 = 2 | 4 / 4 / 2 | 4 / 2 |
| Later held intervals | 0x103 / 0x304 | +4 / +0x10 | +0x14 = 4 | 4 / 4 / 4 | 4 / 2 |
| Release | 0x102 / 0x302 | +4 / +0x10 | +0x14 = 4 | 4 / 4 / 4 | 4 / 2 |

The three stores at `0x63928ae8`, `0x63928b74` and `0x63928c62`
write frame fields. Their units here are firmware counts. No panel Hz,
exposure duration, physical S1 latency, autofocus result or distinct
image cadence was measured.

## Inputs and setup

The [reader and capture instructions](../../tools/native/ilce6400-s1/README.md)
give the build, inputs, individual commands and the exact route. The
[run ledger](avcam/1300020-s1-runs.csv) gives per-boot SHA-256
identities, all byte cuts, stamps, widths and outcomes. Space-separated
CS counts are in 0x102, 0x111, 0x103 order. Empty cells indicate that
the profile did not collect the quantity. The reader JSON hash includes
the final LF. Raw traces, RAM, images and firmware stay private.

The system binary was the rebuilt plugin-enabled QEMU 11.1.3,
SHA-256 `98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50`.
Each boot used a fresh overlay and sparse card, one common packaged
input manifest (`bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148`),
the same DX2 preset (`241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154`)
and the updater WBI logging bytes. The two updater extractions agreed on
the 16,674,456-byte ORIL image, base `0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
At both ends of each run, the executable bytes from `0x635c7000` up to
`0x63dd6000` matched that image. Service data on the first page is
excluded. These checks do not identify the firmware running on a body.

The model used generated color bars, no E-mount lens, HDMI disconnected,
rear controls, shutter edge IRQs, the F01 peripheral, storage, still,
JPEG and codec models, CAMPIG readback and IIF1 enabled. The
[collector](../../tools/research/qemu_s1_capture.py) records the exact
model options. The launcher used `-icount shift=0,sleep=on` and
`-net none`. There was no guest shell, GDB, physical device or menu edit.
The four S1 holds per positive boot were monitor, monitor, finder,
monitor. Idle boots kept the waits and eye toggles. The plugin did read-only
instruction logging. Neither QMP pauses nor instruction tracing establish
an observer-free timing measurement.

For the independent ARM replay use the two extraction roots from
[E1300011](1300011-avcam-mode-directory-and-replies.md#inputs-and-setup).
The replay uses the original kernel and modules, plus the 1,655-byte
`0800_appli/setting/kemco.txt`. It needs no trace, QEMU or other PR.

```sh
set -eu
umask 077
mkdir -p artifacts/analysis
out=$(mktemp -d "$PWD/artifacts/analysis/s1-replay.XXXXXXXX")
python -m unittest -q tests.test_avcam_s1 tests.test_avcam_mode_sequencer
python -m tools.research.avcam_mode_sequencer --s1 --dev "$DEV_A" > "$out/a.json"
python -O -m tools.research.avcam_mode_sequencer --s1 --dev "$DEV_B" --reverse > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
shasum -a 256 "$out/a.json"
```

`--s1` selects this experiment alone and includes the fixed guest counter.
Adding `--history "$HISTORY"` checks 45 field spans against the isolated
[E8146 preview](1300012-avcam-mode-history.md#inputs-and-setup). It
checks both banks, the prior reply and secondary pointers. The historical
byte at `0x6435000c+8` was **0**. The comparison control explicitly
supplies **1**, as read on the enabled path in the new boots.

| LF JSON receipt | SHA-256 |
| --- | --- |
| S1, two extractions in opposing orders | `1091afc671021be0263ab1312f9e0047c90dac1441f134922d028f7b3cddeb7c` |
| S1 with the historical preview | `13854a5eb9688b6e08eede800aaaa3bab24fa01ee768d2d0c7113ced6762579e` |

The historical check was repeated under CPython 3.15.2 and 3.13.18
with Unicorn 2.1.4. The earlier sequencer and timer-plus-history
receipts still match [E1300011](1300011-avcam-mode-directory-and-replies.md)
and [E1300012](1300012-avcam-mode-history.md) byte for byte.

## What the boots establish

Each trace has 47 shared sites and 17 profile-specific sites. A complete
interval starts at `0x63924a38` and ends immediately before its next
occurrence. The reader starts after the first paused checkpoint and
requires consecutive frame numbers, matching callback arguments,
original rows, per-instruction branch order and all four conversions.
The columns below count intervals. Widths and open gates follow press
order. A three-interval pulse can reach the gate twice.

| Run | Complete | 0x102 / 0x111 / 0x103 | Widths of 0x111 | 4/4/2 | Open gates per pulse |
| --- | ---: | --- | --- | ---: | --- |
| press1 | 788 | 465 / 6 / 317 | 2 1 2 1 | 10 | 1 1 1 1 |
| press2 | 851 | 511 / 4 / 336 | 1 1 1 1 | 8 | 1 1 0 1 |
| idle1 | 882 | 882 / 0 / 0 | — | 0 | — |
| response1 | 812 | 478 / 6 / 328 | 2 1 1 2 | 10 | 0 0 1 2 |
| response2 | 826 | 488 / 4 / 334 | 1 1 1 1 | 8 | 1 1 0 0 |
| responseidle | 864 | 864 / 0 / 0 | — | 0 | — |
| records2 | 817 | 481 / 6 / 330 | 1 1 2 2 | 10 | 1 1 0 2 |
| records3 | 855 | 506 / 6 / 343 | 2 1 2 1 | 10 | 1 0 1 0 |
| recordsidle | 915 | 915 / 0 / 0 | — | 0 | — |
| compare1 | 838 | 503 / 4 / 331 | 1 1 1 1 | 8 | 0 1 1 1 |
| compare2 | 811 | 481 / 5 / 325 | 1 2 1 1 | 9 | 0 0 1 0 |
| compareidle | 890 | 890 / 0 / 0 | — | 0 | — |

The positive repeats `press2`, `response2`, `records3` and `compare2`
were collected after fixing the respective profiles and predictions.
Their original checks passed. The final reader rechecked every input,
including the added phase and token checks. The four idle traces gave
3,551 complete intervals, all 0x102. Of 10,149 complete intervals
overall, 41 used 0x111 and 32 more were the first 0x103. Those 73 were
the only 4/4/2 observations. The 17 checkpoints on each of all 14 boots,
including `plain1` and `plainidle1` without a plugin, showed only 4/4/4.
A paused screen alone would miss the change.

The [receipt test](../../tests/test_avcam_s1.py) also checks the table
without firmware. For a first-row width w and starting phase p, the
possible open offsets in the pulse are p, p+2, … up to and including w.
This predicts all 32 per-press gate counts from the public ledger.

The reader validated 579,280 event lines, including pre-cut traffic.
The register PC differed from the translated instruction VA 384,904
times. Site identity uses the latter. The complete-interval denominator
excludes 94 leading and 427 trailing events after the first cuts.
At least one writer used a different CPU from the EC transition in
5,012 intervals. The reader checks the actual stack offsets, argument
pointers, writes and subsequent readback without fixing a worker CPU.

### Independent checks of the preliminary logs

These three earlier boots suggested the experiment. They are **excluded**
from the table and totals. Their original steps, trace digests, code and
preset identities, 51 checkpoint groups and PPM hashes were checked
independently. Each event's VA, hit number and read address and length
were checked against that run's option list. The frame checks used the
available sites, including the first eight CS bytes, both clamps, the
three stores, the menu tuple and the EC readback. The extended route
and record profiles above provide the missing branch witnesses.

| Preliminary run | Complete | 0x102 / 0x111 / 0x103 | 4/4/2 | Trace SHA-256 |
| --- | ---: | --- | ---: | --- |
| half1 | 835 | 499 / 6 / 330 | 10 | `a75e7ed23def23bd23c956e3673d335fdc0d8d12626cc12c8d89158e7253219f` |
| fulls1 | 866 | 517 / 4 / 345 | 8 | `2b0146d24d0c2e3fde6baed0d002b9bbbe9d25769238aa4434d60ffa7abcf8ab` |
| idles1 | 874 | 874 / 0 / 0 | 0 | `581e3da0c4f1da1090b36f5907cdba2427cbc50c324849c8529785b8e122ab73` |

An initial audit wrongly required a sampled preset byte at guest PA
`0x02f3a53a` to stay 2. The saved files give 1 at steps 09–12 on the
finder and 2 elsewhere. The original inputs and failed check were retained.

## From the QMP edge to the selected script

Only `s` drives the test contact. In both contact traces, each of the
eight edges per boot entered `0x638a4a20` with IRQ 122. The tuple at
`0x6431d55c` was (port 0, bit 1, IRQ 122, 0). The first GPIO read and
the accepted second read at `0x638a4334` were low on press and high on
release. The saved delay operand was 500. No S2 handler at `0x638a49c0`
was observed. No duration is inferred from that operand.

1. The accepted-edge code posts a type-5 `0xd00f` to queue `0x40193`.
   The buffer seen at `0x63d1f472` is the same one that was submitted.
   Bytes 8 and 9 are (0, 1) on press and (0, 0) on release.
   `0x638a5304` also emits notice `0x1f1` to `0x7a0020`. The comparison
   at `0x63d1f6d8` sees priority 6 against 0 on press and 0 against 6
   on release. The second pass sees the updated priority.
2. The three packets on `0x30001` reach `0x638e9e14` in input order.
   Actions on `0x302d9` have tag 0. Completions use tag 1. The reader
   compares the 32-byte post, the received payload at pointer +4 and the
   actual target of the dispatch at `0x638ea7bc`. The action number and
   the CS command are in different namespaces.
3. For action `0x102` the method at `0x63d38920` admits the input to
   `0x638ebaa4`. At `0x638ebbf4` the call to `0x638ed820` receives
   the object `0x6433079c`, the press token and **r2 = 1**. The object
   retains the token at +4 and r2 at +0x18. This rules out the `0x0a`
   branch to `0x301d` and the conditional `0x15` branch to `0x3034`.
   The ordinary path loads `0x3012` at `0x638ed874`. The trace enters
   `0x63d39796` with LR `0x638ebbf9`. Tokens 1, 3, 5 and 7 recur on
   the associated internal successor. Release uses zero.

| Edge | Outer packets | Inner actions | Subsequent completion codes |
| --- | --- | --- | --- |
| S1 down | 302b, 3013, 3038 | 8301, 0102, 8307 | 0310, 0311 |
| S1 up | 302c, 3015, 3039 | 8302, 8201, 0103, 8308 | 0321 |

All numbers in this table are hexadecimal. In particular, the outer
`0x3015` on **release** is distinct from the internal mode request
`0x3015` submitted **before release**.

`0x638e81f0` queues each mode request. `0x63d397b0` stores its
generation at `0x64407c40+0x18`. The equal-generation decision at
`0x638e82f8` precedes the callback at `0x63d381dc`. For `0x3012` from
state 2, the callback enters `0x63dc4350`. The byte at
`[[0x6434ca54+0x38]+0x0a]` and the two results at `0x63dc437a` and
`0x63dc4380` were zero. This selects the one-hop path to 0x11.

| Event | Mode request | State change | Path row / callback / result | Transition row / script / halfwords | Last marker |
| --- | --- | --- | --- | --- | --- |
| Down | 0x3012 | 2 → 0x11 | 43 / 0x63be3bd8 / 0x63e8200c | 25 / 0x63e80c84 / 12 | 0x8026 |
| Completion 0x310 | 0x3015 | 0x11 → 0x3b | 99 / 0x63be3c10 / 0x63e824ea | 34 / 0x63e814b8 / 13 | 0x8027 |
| Up | 0x3026 | 0x3b → 2 | 104 / 0x63be3c40 / 0x63e823d8 | 51 / 0x63e7ee20 / 13 | 0x800f |

Rows are zero-based decimal. The reader compares the live records to
the packaged path directory at `0x6457b5f0` and transition source at
`0x64579548`. It checks every assignment at `0x63d38122`, then all
thirteen slots at the marker. Row 25 retains slot 11 at `0x0c02`.
The 12 frame getters use slot order 0, 2, 1, 3, 4, 5, 6, 8, 9, 10, 11,
12. The two leading halfwords therefore carry CS and EC.

**Why 0x111 is short.** The poll at `0x638e85a0` for marker `0x8026`
requires slots 1, 2 and 5. It does not wait on CS slot 0. All 32 first
polls passed. A completion read at `0x638e851e` returns the request
once. The tag-1 `0x310` handler at `0x638ec4d4` sees zero at both
`0x638ec800` and `0x638ec806`. The first is the byte getter
`0x63d39220` at object +0x1c. The second calls `0x637b44a8`, whose
path through `0x63ce5132` tests the constant 2 returned at
`0x63d0d42c`. The taken branch at `0x638ec808` reaches
`0x638eccf2`, reuses the saved token and calls `0x63d39870` to
request `0x3015`. The same byte getter is called again at
`0x638ec844` after that request. In all nine two-interval cases,
another MAIN read of 0x111 occurred after the passing poll and before
the nonzero completion read. This is observed ordering, with no fixed
one- or two-frame deadline inferred. All 32 successor polls passed.

## Why the first successor still gives 4/4/2

Let F = `0x64350f04`, S = F+0x994 and A = F+0x266c. The original
lookup at `0x638f54a4` supplies 12 bytes at F+0x1018 from
`0x63e1f978 + 12 * (CS & 255)`. The reader compares all twelve bytes.
In the measured rows the important bytes are as follows.

| CS | Updater VA | Byte 2 | Byte 4 | Active count and flag | Lower bound |
| --- | --- | --- | --- | --- | --- |
| 0x102 | 0x63e1f990 | 04 | 72 | A+4, A+0x10 | A+0x14 |
| 0x111 | 0x63e1fa44 | 94 | 00 | A+0x18, A+0x1c | A+0x20 |
| 0x103 | 0x63e1f99c | 08 | 02 | A+4, A+0x10 | A+0x14 |

`0x638fadb4` and `0x63928c1c` both test **bit 7 of byte 2** at
S+0x686. The actual pair loads at `0x638fadc2` and `0x638fadca`
distinguish the two paths when both values are (4, 0). Since 4 exceeds
1 at `0x638fadd4`, the hint override is bypassed. The pending count
also starts at A+0x18. The first two stores to F+0xa44 and F+0xa50
both gave 4. In the later calculation `0x63928bce` uses the new active
count or F+0xa24 according to F+0xecd. Both inputs were 4 and the
value arriving at the lower-bound load was 2.

The 0x111 row takes `0x63928c2a` and loads A+0x20. The other rows
take `0x63928c30` and load A+0x14. At `0x63928c32` the unsigned
comparison keeps the larger of that bound and 2. Values above 1 are
rounded up to even. F+0xed8 plus the field number was even at
`0x63928c52`, excluding the subsequent odd-phase override to 1.
The observed result at F+0xed0 was always the selected bound.
Always using +0x14 would miss 32 results, one per press. Always using
+0x20 would miss 10,076. The equality of the active inputs alone
cannot identify which pair was loaded.

### Which EC record produces each bound

MAIN reads the previous publication. In interval n the EC worker
later updates A for interval n+1. The six words at A offsets
`04 10 14 18 1c 20` (hex) are (4, 0, 4, 4, 0, 2) or
(4, 0, 2, 4, 0, 2). The publication at `0x63b9f3de` matched the
next MAIN input in all **10,137 adjacent pairs**. Comparing against
MAIN at n, n+1 and n+2 on a common 10,125 triples gave 64, 0 and
64 mismatches respectively. Constant idle data alone fits all lags.

At `0x63bb2c56` the prior descriptor from `0x64565134` supplies the
method at +0x14. With override byte `0x6449aa57` clear, the returned
index selects a new descriptor and its job at +0x0c. The entries
below are Thumb pointers, including the low bit.

| Index | Descriptor | Decision / job | Worker command in the traced route | Selected scalar in the second bank |
| ---: | --- | --- | --- | --- |
| 3 | 0x64565138 | 0x63dbdc3d / 0x63bb3b81 | 0x302 | +0x284 = 0x13e8 |
| 4 | 0x645651bc | 0x63dbde77 / 0x63dbdee3 | 0x303 | +0x28c = 0x14e8 |
| 5 | 0x645650a0 | 0x63bb2531 / 0x63bb25c1 | 0x304 | +0x294 = 0x13e8 |

The prior index matters. The nine Unicorn combinations give 3 for
0x302 and 4 for 0x303 from all three states. For 0x304, prior state
3 stays 3, whereas 4 and 5 give 5. A standalone injected 0x103 row
would miss this history.

B = `0x643f07bc`. At `0x63b5b5ce` the first 16-byte write at
B+0x200 takes B+0x204 to 0x14e8 during 0x111. This is a tempting
but incorrect explanation for the changed +0x14 bound. In that
interval the second writer at `0x63b59220` is absent. Its group
at B+0x280 retains four records with scalar values
`13e8 14e8 13e8 13e8`. The EC index changes which one is selected.

The `--records` boots follow this chain in 2,587 complete intervals.

1. `0x63b79d58` copies B+0x200 into G+0x114, where G =
   `0x643ec174`. With `[0x6442f728+0xca] = 1` the copy at
   `0x63b79da8` takes B+0x280 to G+0x13e. The adjustment at
   `0x63b7a038` for index 4 uses the third record of the first bank.
2. `0x63b7a190` carries the second group to G+0x1cc.
   `0x63b76ec0` carries those 32 bytes to `0x643eb840+0x23c`.
   A further copy at `0x63b78ab8..0x63b78ad2` reaches C+0x440,
   with C = `0x643ebb5c`.
3. `0x63b7910a` passes C+0x440, the index byte at
   `0x643eb840+4` and C+0x460 to `0x63db8e18`. The eight-byte
   copy at `0x63db8e46` reads offsets 0, 8 and 16 for 3, 4 and 5.
   A neighboring selection from C+0x468 uses C+0x568 and writes
   to C+0x488. Its index can differ. The reader checks both destinations.
4. `0x63b79140` reads C+0x464 from the selected record.
   `0x63b7915a` always reads C+0x44c from the second record.
   The four calls to `0x63db5676` receive 0x13e8, the selected
   code, 0x14e8 and 0x13e8. On this path the first inclusive
   threshold in the six-byte rows at `0x63e6ac30` gives 4 for
   0x13e8 and 2 for 0x14e8. The middle results land at C+0x388
   and C+0x38c.
5. The minimum in r11 was 1. For indices 4 and 5, `0x63b9dd14`
   compares the first result with this minimum. `0x63b9dd24`
   writes A+0x14. Independently `0x63b9dd2a` compares the second
   result against r11 and the lower branch stores 2 at A+0x20.
   With the group disabled, the separate fallback at `0x63b9dd36`
   writes the same active value to both fields.

Changing one code at a time to `0x15e8` in the private ARM replay
isolated the four inputs. Each entry below gives the offset from B.
The matrix covers all eight candidate fields at each of three indices.
These controls supply only source records and surrounding data. The
original copy, selection and threshold instructions produce the operands.

| Index | First conversion | +0x14 conversion | +0x20 conversion | Fourth input |
| ---: | --- | --- | --- | --- |
| 3 | 0x204 | 0x284 | 0x28c | 0x20c |
| 4 | 0x214 | 0x28c | 0x28c | 0x214 |
| 5 | 0x214 | 0x294 | 0x28c | 0x20c |

For index 4, changing B+0x204 left all four inputs alone. Changing
B+0x28c moved both bounds. Index 5 restores the ordinary bound to 4
only **after** the first 0x103 MAIN calculation has consumed the 2.

## Which pulses reach the next comparison

The diagnostic string at `0x63f17d14` calls the fields at F+0xa3c
and F+0xed0 `shut(now)` and `shut(next)`. The **now** field is
separate from both 4s in 4/4/2.

- At `0x639289d4` a zero return from `0x63d3cab4` would copy
  F+0xec0 into F+0xed8. The getter reads its object's +0x14 word.
  A nonzero value preserves the independent phase. The historical
  preview has 0x17 there. The new traces identify the object in r5
  as `0x6434c3c8` at the first store and at F. They do not sample
  that word at the getter.
- `0x63928a06` sets the new-active selector F+0xecd from F+0xec0.
  `0x63928a12` separately sets F+0xedc when F+0xed8 is zero.
  The two predicates differed in 1,305 intervals. The latter was
  true 2,548 times. `0x63928c76` advances the byte at F+0xed4 on
  that gate.
- On the following tick `0x63924d1a` reads the gate and copies it
  to F+0xa41. When open it copies the tag to F+0xa40 and the prior
  next count to **both** F+0xa3c and F+0xed8 at
  `0x63924d30/34`. The phase decrements if positive. When closed,
  now and the saved tag hold, and only the positive phase decrements.
  These predictions matched the next F snapshot in all 10,137 pairs.
  An unconditional copy of next into now missed 59.

The zero-phase gate was open once in 18 pulses, twice in two pulses
and never in 12. This gives 22 opportunities to copy a 2. There were
44 intervals with now = 2 and 40 changes in now. A longer hold on
0x103 does not extend the pulse. This accounts for a short request
that can disappear before the next gated use.

### Direct HS and ZAF observations

The secondary vector `0x6434c998` still points to S and A. In the
three comparison boots, `[S+0x46e]` was 1 and `[S+0xa8]` was 2 or
4. The path through `0x63923f0e` requires S+0x548 (F+0xedc) and
the flag at `[vector+0x24]+8`. The latter was 1 whenever reached.
The stack words presented at `0x63923f5c` were F+0xa24, F+0xec0
and **next**. After that call the eight-byte copy at `0x63923f68`
read `0x64354470+0x20`, including the comparison halfword.

`0x63d1fcc4` returned 1. The factor at S+0x174 and multiplier at
S+0x21a were both 1. The product at `0x63923fa4` and subtraction
at `0x63923fb2` give **next × 1 − 1**. The load at `0x63923fd4`
and the actual compare at `0x63923fd6` distinguish the inputs.

| Observed now | Observed next | Loaded / computed SVD | Comparisons |
| ---: | ---: | --- | ---: |
| 4 | 4 | 3 / 3 | 629 |
| 4 | 2 | 1 / 1 | 4 |
| 2 | 4 | 3 / 3 | 4 |

There were 637 comparisons and 1,902 closed intervals. None took the
mismatch diagnostic. **Eight comparisons distinguish next from now**.
Using now minus one fails all eight. Using the active count minus one
fails four. In `compare1` the differing pairs were at stamps 468/470,
694/696 and 896/898. The repeat `compare2` gave 672/674 on the finder.
One of the four observed 1s occurred on 0x111 and three on the first
0x103. Idle had 223 comparisons, all 3 against 3. This verifies which
word the firmware compares. It does not show a new sensor image.

### Independent comparison after freezing the reader

The [additional pair](avcam/1300020-s1-holdout.csv) is separate from the
14 boots and 10,149 intervals above. An independent release build from
the locked dependencies at `51cc30aa1` reproduced all 14 published JSON
hashes in reverse order. Both updater
extractions reproduced both S1 replay digests above. Two new boots then
used the second extraction for the WBI, the same packaged inputs,
the same QEMU executable and the unchanged comparison profile.

```sh
collect_s1 compare-new press --compare
collect_s1 compare-new-idle idle --compare
```

In the press boot 837 intervals split into 497 / 4 / 336. Each 0x111
lasted one interval. The four starting phases 0 / 3 / 1 / 1 predicted
one, zero, one and one open gates. The three observed SVD values of 1
were on 0x111 once and the first 0x103 twice. At six of 211 comparisons
`now` differed from `next`. Using `now` failed all six, using `active`
failed three, and using `next` matched all 211. In the 886-interval idle
control the same eye events produced no 0x111, no 0x103 and no SVD
value of 1 in 221 comparisons. Both new boots retained zero errors at
the one-interval lag. The zero- and two-interval alternatives each
missed eight intervals in the press boot.

## Why release can wait after CS returns to preview

All 32 releases switched CS to 0x102. Marker 0x800f waits for slots
0 through 3. The first unequal slot was 2 on 440 polls, with 0x304
retained against 0x302. There were 12, 13, 14 or 15 rejected polls on
4, 11, 6 or 11 releases respectively. The 32 final polls passed.
The [response profile](../../tools/native/ilce6400-s1/response.tsv)
observed the producer over 2,502 complete intervals, including eight
actual releases and an idle control.

1. W = `0x643f0f38`. The incoming byte comparison at `0x63b8be42`
   sets W+0x0b. Its 625 changes coincided with F+0xec0 = 1. A
   command change resets the saturating byte at `0x6449e19a` before
   increment. There were 24 resets. In this branch W+0x6e8 was 2,
   W+0x208 was 4, and W+0x30, W+0x204 and W+0xbcb were zero.
2. `0x63b9c640` uses a **strict** age threshold of
   `3 × max(1, scale)`. With those inputs the ordinary path requires
   age > 12 and a changed tag. `0x63b9c67a` also permits age > 30.
   Eight first accepted release ages were 14, 16, 14, 14 and
   16, 13, 14, 16. The timeout was unnecessary on those releases.
3. `0x63ba3b04` writes W+0x720. The 0xc16-byte copy at `0x63b96ef0`
   carries it to `0x643ed99c+0x720`. `0x63bb2d6e` passes it to
   the byte at +0x0f of the stack record for `0x63bb3028`. On the
   0x302 path the previous reply from W+6 survives until the gate
   admits the state-5 store at `0x63bb33b6`.
4. `0x63dbdc18` publishes the resulting halfword at A. With the
   `0x04` override mask clear at `0x643334e8+0x8e`, HS reads it at
   `0x63926b20` and supplies slot 2 at `0x63926b24`. The response
   record, A, the HS input and the actual poll agree.

## Independent ARM controls and failure boundaries

The [S1 replay](../../tools/research/_avcam_mode_s1.py) starts from
the [cold sequence](1300011-avcam-mode-directory-and-replies.md).
An additional original VD refresh is necessary. The final startup
assignment has already changed but the previous snapshot still reads
0x105 / 0x320. After refresh it reads 0x102 / 0x302. The first preview
pass uses the measured prior reply and record groups, then runs the
original EC decision, publication and HS read.

The original LIRO service links are checked against ARM ABS32 entries
before use. The original kernel parser at `0x60492d54` consumes the
seven `memrsv` entries from the pinned configuration. The key setup
reads backup key `0xfa006c` via the original provider and resolves
`0x20028000` to private RAM at `0x80028000`. Following the [LIRO ABI](1906-avcam-liro-task-sync-and-irq-delivery-abi.md),
the replay supplies one task context and preallocated objects. Original
initializers set up semaphore 23 and flag 26. The timer input is
`0x456789`. No service return is supplied by the host.

- The native contact windows start **after** the accepted read, at
  `0x638a4952` or `0x638a489e`. An earlier attempt to include the
  wait reached the unresolved `hwtimer_mod_timer` after three clock
  reads. The IRQ and accepted GPIO values are QEMU observations.
  The replay does not claim debounce or interrupt scheduling.
- Original UIPC receive, dispatch and free paths run at `0x638a3af4`,
  `0x638eded0` and `0x638ed098`. Four independent cycles each ran
  22 message receives and frees plus 38 consumed log submissions.
  The worker at `0x63b8d0f4` separately performs four zero-timeout
  reads of `0xe0218` per transfer. All returned `0xfffffc02` from
  the empty queue. Two key notices and three `0x20002` peer messages
  remain unconsumed per cycle. The observer records their pointers
  without placing any message back into guest memory.
- Without the original prior key selection, only a notice survives.
  With selection but without action admission at `0x6433076c`, all
  three actions arrive and no mode request follows. Holding semaphore
  23 makes the original snapshot poll return −50. The old generation
  cannot advance. Releasing it admits the still-pending request.
- Sixteen trigger cases include r2 = 0x0a and 0x15. For the latter,
  changing F+0x7e4 from 0 to 1 in the tested context switches the
  request from 0x3034 to 0x3012. Eight path controls vary the context
  byte, `0x64330680` and F+0x85c. They can prepend 0x0f, 0x29, both
  or neither to 0x11.
- Eleven other module replies are explicit data. Slot 7 is untouched.
  Only slot 2 is produced by the EC and HS replay. Across all 8,192
  mismatch subsets per marker the original poll accepts 1,024, 512
  and 512 respectively. Four supplied tag phases reproduce 12–15
  rejections. An independent 896-case age sweep admits 155 cases.
  Choosing whether one extra MAIN refresh precedes the completion
  read reproduces the one- and two-interval cases. This is a schedule
  control, with no scheduler implemented in Unicorn.
- [Frame controls](../../tools/research/_avcam_mode_s1_frame.py) run
  27 active-pair cases, 12 rate/eye cases, 216 lower-bound and parity
  cases and 60 separate tests of the two publication maxima. In 24
  hint controls the only promotions were from 1 to 2 on 0x102 and
  0x103, with rate and eye both zero. The same row with input 4
  bypassed that comparison. Twelve more runs exchange 1 and 4 between
  the new and previous inputs. With both floors set to 1 they expose
  the choice at `0x63928bd8` or `0x63928bde` before the cap. Six
  threshold controls at 13e7/13e8/13e9 and 14e7/14e8/14e9 give
  5/4/4 and 3/2/2. The record fixture begins at B. The two worker
  writers are observed in QEMU. The ARM replay executes their
  downstream copies and the three initial conversions, then uses
  separate report and publication windows. It checks the fourth
  input and the unmodified positive-cycle lookup. The intervening
  calculations are outside those windows.
- Thirty-two controls vary the phase selector, phase and active
  countdown independently. Another 64 exercise the latch and tag
  wrap, including 16 gated HS cases. Flipping only the input SVD
  gives eight mismatches. Those stop before the diagnostic call.
  An exploratory continuous HS replay reached LIRO `liro_malloc`
  and the unresolved `__kmalloc` for 24 bytes. The committed native
  checks end before `0x63923f5c` and restart independently at
  `0x63923f72`. The QEMU profile covers the call and copy between
  the two windows. No allocator, sensor or success reply is invented.

A pilot record profile failed at interval 617. The checker compared
the neighboring selection to the **first** eight bytes at C+0x468.
The destination is C+0x488. The final profile captures both indices,
both groups and both destinations. The pilot (`records1`, capture
`601e74b7cc4bbe12644f67441b385aeda7c76ec11006920d8c5df23e8ae4b72f`)
is excluded.

A separate broad Unicorn write hook over `0x64046000..0x645a21e4`
disturbed the timer replay. In a repeat at index 4 the trace first
differed after `0x63b78a14`. It visited `0x63b78a1c` instead of
`0x63b78a16` and missed the specified endpoint within the 30,000
instruction budget. This is a tooling failure, with no inference about
a firmware halt. The positive cycles use instruction observations and
readbacks. A hook limited to the eight bytes at C+0x388 gave the same
22,077 instruction addresses across the two transfer windows as the
index-4 control without a write hook. All 24 single-field controls
also check the PC, destination, width and value of both stores at
`0x63db5748` with that narrow observer.

Forty private negative tests changed copies of inputs and recomputed
the trace digest and byte cuts where applicable. All were rejected.
They cover the key edge, pointer identity, priority, generation, script,
poll, site counter, register or dereference, trace tail, model, route,
phase, response age, HS source, neighboring lanes, both bounds and
the comparison operands. The original inputs retained their hashes.

## What this says about the display lead

[dino2048's ZV-E10 report in #1535](https://github.com/AlphaPrism-dev/prism-research/issues/1535)
motivated the half-press test. All addresses, records and branches above
come from the ILCE-6400 updater. The active imager key stayed 3 and
the sampled geometry stayed 1996 × 800. The tuple at F offsets
`ac bc c0 c4 c8` (hex) was (1, 0, 0, 0, 0) on the monitor and
(1, 1, 0, 0, 1) on the finder. The rate and EVF words moved together.
The 24 monitor presses and eight finder presses all produced the same
CS route. Of 41 intervals on 0x111, 30 were monitor and 11 finder.

At `0x63927ba0` bit 1 of CS byte 4 is clear on 0x111. The other
two rows can reach the EVF check at `0x63927bb4`. The rate read at
`0x63927bba` occurred 7,717 times, all on the monitor outside 0x111
and all reading zero. These yielded hint 2. The remaining intervals
gave hint 0. No menu setting was varied independently on QEMU. The
result isolates a row and history effect with the same settings inside
each hold. It supplies no cross-body equivalence, physical rate,
deployable change or coverage promotion.
