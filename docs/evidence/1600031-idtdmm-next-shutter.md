# E1600031 — When a one-unit spatial change reaches the next shutter count

2026-12-27. ILCE-6400 2.00. Verified offline with original ARM and Thumb code,
the packaged kernel and modules, and saved QEMU states. No guest launch or
camera access. All addresses below are guest virtual addresses.

**Exchanging 419 and 420 across the edge of a metering mask changes the
next pending shutter count from 4 to 2** in three startup replays with
manual-exposure request byte 1. The two planes have identical histograms.
The first count triple is unchanged. Four frames farther into each boot,
a different swap crosses a real count threshold and the next pending
count stays at 4. In settled preview the same request also makes a
previously insensitive record respond to the mask.

The original [nine-bright-cell example](1600029-idtdmm-sum-dispatch-and-meter.md)
gives a separate result. Its two codes both convert to count 3, yet lead
to different values in a later 21-byte firmware record. The test stops
at CPU decisions and memory transfers. No physical exposure time, optical
response, sensor command delivery or display rate follows from them.

## Which two frames?

A and B are the 32-byte records at `0x643f09bc` and `0x643f0a3c`.
F is `0x64350f04`, U is `0x64353570`, and M is `0x643e89f4`.
Offsets in A and B, sample values, counts and tags are decimal.
Codes and member offsets in backticks are hexadecimal.

| Starting pause | First and second jobs | Test |
| --- | --- | --- |
| B1 and B2 l098, B3 l094 | 99–100 or 95–96 | Repeat the E1600029 stripe and separate A from B |
| B1 and B2 l110, B3 l106 | 111–112 or 107–108 | Pending count at the `14e8` threshold |
| B1 and B2 l114, B3 l110 | 115–116 or 111–112 | Rounding control at `1453` |
| G3 previewB, G2 preview and previewB | 345–346, 307–308 and 327–328 | Settled preview with and without the manual request |

The tests use two successive submissions in **one** guest per trial.
In the first interval MAIN has already stored all three counts before
submitting the job. The worker reads 1,320 samples, replaces A and B
and releases its slot. Timer zero then posts to the EC receiver. The
six new words at U feed the next MAIN. That interval's equal tags
select a hold with zero plane reads, but the worker still writes **both**
records. A hold need not preserve every value of B.

The earlier [record writer](https://github.com/AlphaPrism-dev/prism-research/pull/1654),
[EC and MAIN](https://github.com/AlphaPrism-dev/prism-research/pull/1653) and
[frame order](https://github.com/AlphaPrism-dev/prism-research/pull/1656)
experiments identify these stages separately. Here the only changed
photographic inputs are point registration, sum-map halfwords and
explicit requests to the original dispatcher. After the starting state
is installed, the guest creates the queues, sends the messages and
computes the new queries, records, counts and service results.

## A split in the pending count

Register points 0–5 through `0x63826124` with the E1600029 qualification
and a stamp for the incoming tag. They select cells 91–99 of the
44 × 30 grid. Fill 91–98 with 420. Put 419 at 99 and 420 at 143.
Exchange just the last two values for the other case. They are in the
same column one row apart. The histogram, occupied columns, sum, and
every halfword except the two exchanged samples are identical.

Submit [manual-exposure mode](2067-avcam-iris-and-auto-exposure-preference-reports.md)
`0x40ac` with byte 1 before the first MAIN. The dispatcher
`0x63be0cd4` calls the checker and writer from row `0x64577d08`.
The store at `0x63bdcb72` reaches `0x64407ed4`, copied into F +`294`.
The worker reads the frame copy at `0x63b93a44`. With the previous
state zero, `0x63b93a52` sets `0x643f0f38 + 2ec` to 1.
The choice at `0x63b5ff2a` gives 2 at M +`22c`. The table branch at
`0x63db8284` now reaches `0x63db8290`. It copies
`[0x643f07bc + 12c]` into **both** M +`134` and +`132`. The usual
`0x63db8316` store is absent. A preliminary check requiring that
store on every update failed on precisely this route.

| Observation | 419 inside | 420 inside |
| --- | ---: | ---: |
| Selected logarithmic mean | 3719 | 3720 |
| Signed weighted term at M +`3d4` | −81 | −82 |
| Subtrahends at M +`3a4`, +`3a8` | 0, −12 | 0, −13 |
| Queries at M +`13e`, +`144` | `3ddb, 3de7` | `3ddb, 3de8` |
| A +4, +12 | `14db, 14e7` | `14db, 14e8` |
| B +4, +12 | `14db, 14e8` | `14db, 14e8` |
| Post counts at U +4, +`14`, +`18` | 3, 3, 3 | 3, 3, 2 |
| First MAIN, active / pending / next | 4 / 4 / 4 | 4 / 4 / 4 |
| Following MAIN | **4 / 4 / 4** | **4 / 2 / 4** |

Comparing both complete records shows differences only at A +12,
A +20 and B +20. The first 16 bytes are checked against
the writer registers at `0x63b5b5ce` and `0x63b59220`. Of the four
calls to `0x63db5676` in order A +4, B +4, B +12, A +12, only the last
operand changes. The load at `0x63b9f318` and call at `0x63b9f342`
give 3 or 2. At `0x63b9f3d4` this reaches U +`18`. The next MAIN loads
it at `0x63928b14`, passes it to `0x638fac84` and `0x638fb4e0`, and
stores the rounded result at `0x63928b74` (F +`a50`, `0x64351954`).
The copy at `0x63d3d3a4` preserves it at `0x64355a34`.

### Moving the boundary with an earlier setting

The [exposure-bias request](2035-avcam-exposure-bias-fields-and-report-order.md)
`0x4055` supplies signed byte d, step 1 and switch 1. Step 1 selects
divisor 3 at `0x63b93320`. The signed division of −256d at
`0x63b9332a` truncates toward zero. At `0x63b9332e` and `0x63b6263e`
the result reaches the mode field +`30c` and M +`236`.
The other seven inputs summed at `0x63db8418` are zero here.

For these nine selected cells use the stock logarithm and weight 69.
The reference is `3415 + M[0x132] − M[0x38] + 85d` for d in {−1, 0, 1}.
Let D be the absolute difference from the selected mean multiplied by
69 and divided by 256, truncated. Let h = floor(D/2), z = max(0, h − 16).
The two adjustment magnitudes are min(8, floor((z+32)/64)) and
min(72, floor((z+1)/2)). They are subtracted from M +`134` and +`132`
when the mean is lower than the reference and added when higher.
All products use the actual table bytes. The arithmetic is limited to
the initial filters in the table above.

| Bias input | Uniform value in cells 91–98 | Exchange 99 and 143 | Selected means | Result in all three boots |
| --- | ---: | --- | --- | --- |
| −1 | 334 | 333 / 334 | 3634 / 3635 | `14e7` / `14e8`, then pending 4 / 2 |
| Unchanged (0) | 420 | 419 / 420 | 3719 / 3720 | Same split |
| +1 | 528 | 527 / 528 | 3804 / 3805 | Same split |

Keeping the original 419/420 pair at +1 gives `14e2` and pending 4
on both sides. At −1 both give `14e8` and pending 2. A separate
[meter-mode input](2100-avcam-metering-and-capture-exposure-option-reports.md)
`0x4038` with bytes 1, 1, 0 changes only the first of the three
incoming settings. The worker stores 1 at `0x643f1314` and the test
at `0x63b64d8e..94` exits to `0x63b65b02`. The plane is still read,
but there are no `0x63b6550a` reductions. Both pending counts are 4. Omitting
point registration in a separate pair also leaves both counts at 4.
Sending the same request **between** jobs preserves the earlier split.
The equal tag prevents a second reduction.

**Rounding control.** Four intervals later, put 40 in 91–93 and 42
in 94–98, then swap 41 and 42 at 99 and 143. The manual base is now
`3d68` with M +`38` still `3ddb`. The reference falls to 3300.
The means 2861 and 2863 give queries `3d52` and `3d53`, codes
`1452` and `1453`, and counts 4 and 3. Both round to 4. An early
prediction using 3415 again instead placed the boundary near 57/58.
That exchange produced `145a` on both sides.

## Where the original stripe survives

Move the same nine 65535 samples from outside to inside the mask.
In B1 and B2 the update is frame 99 and the hold is 100. In B3 they
are 95 and 96. The only differing bytes in the records are +4 and +28
of A and B. Both A +4 values fall between the inclusive thresholds
`1453` and `14e8`. Both intervals give an active count and a floor of
3 at U +4 and U +`14`. MAIN stores 2/2/2 on the update
and 4/4/4 on the hold. There is finer information elsewhere.

| Quantity | Nine outside | Nine inside |
| --- | ---: | ---: |
| Main input in both jobs | `14dc` | `14e3` |
| Immediate word U +`c0` on first post | 8,819,091 | 8,653,442 |
| Selected code on first post | `14e8` | `14e8` |
| First packed field | `00ec` | `00ec` |
| Selected word U +`b8` on second post | 8,819,091 | 8,653,442 |
| Second line value and phase | 908 and 1 | 946 and 1 |
| Second packed field | **`7e2f`** | **`80bd`** |

1. `0x63b79d6a/6e` loads and stores the first half of A. The load
   at `0x63b976d4` reads A +4 from the copy at `0x643ec28c`.
   [The stock exponent](1893-avcam-capture-logarithm-and-exponent-tables.md)
   at `0x63b4cfe8` produces the word written at `0x643ee8d0`.
   `0x63b9f1b2/c0` publishes it at U +`c0` = `0x64353630`.
2. Copies of the main record at `0x643ec288`, `0x643ec2f4`,
   `0x643eb9fc` and `0x643ebb5c` carry the same halfword. At
   `0x63b8bdb4..c2` a zero countdown at F +`ec0` gives 1 at
   `0x643ed9a6`. The copy at `0x63b76b78/7a` supplies
   `0x643eb84d`. At `0x63b77cf8..d12` it becomes argument 0 to
   `0x63b76280`. With countdown 1 the eight-byte copy at
   `0x63b762d8` selects `0x643ebc6c`, with countdown 0 it selects
   `0x643ebb5c`. Both go to `0x643ebbac`.
3. On the equal-tag job the current A has itself been rebuilt.
   `0x63b5ac96/9a` reads the accepted entry containing
   `0x643f0938`, and `0x63b5acb2` copies the entry containing
   `0x645909cc`. `0x63b5b584/88` replaces entry 1 from entry 2.
   Thus the later selection takes the regenerated record. It does
   not need the earlier exponent as a substitute for A.
4. The selected code goes through `0x63db8c6c..cc2` to
   `0x643ebc00` and through the copy at `0x63b76714` to
   `0x643ebc58`. The four calls at `0x63b78994` apply the exponent
   to the four lanes. `0x63b9f12e..136` separately converts the
   halfword at `0x643ebc5c` for U +`b8`. The residual at U +`a0`
   equals the active count times `0x412b56` less that result here.

### Turning the fine value into two bytes

The first lane of `0x63b77294` takes the exponent result T and the
descriptor at `0x643eb884`. With the observed flags and constants,
the following gives the guest outputs. All divisions round down.

```text
whole, residual = divmod(T, 0x412b56)
line = max(2, 969 - max(0, residual - (0x1c94 - 0x144)) / 0x1134)
phase = active_count - 1 - whole
raw = (line * 0x1134 + (phase & 1) * 0x412b56) >> 8
```

The quotient is stored at `0x63b772b4`. The unsigned clamp at
`0x63b7730c..18` supplies the line word. The destinations are
`0x643ebeb0` and `0x643ebec0`. The copy at
`0x63b74fe8..ffe` puts line and whole at `0x643ef8d8 + 134/154`.
`0x63b76146/70` stores the formatter operands at
`0x643efc30 + 2c/32`. The clear-flag path at `0x63db8a48`
applies a lower bound of 236 and moves three short intervals of 406
values up to `2179`, `8342` or `a3cf`. Only the range generated
by codes `13e8..14e8` was swept. The [independent calculation](../../tests/idt_summap_timing.py)
agrees with the original code on all 257 inputs for four intervals.

The call at `0x63db8b88` reaches the halfword store at `0x63d10f20`
to `0x642fd83c`. The byte loads and stores at `0x63864824..2e`
put the low and high bytes at +1 and +2 of
`0x6448bc08 + 21 × index`, with the incoming index at `0x6448bc06`.
The original code reassembles them at `0x63863d9e..a6` into
`0x642fde82`. Equal-histogram partners have identical observed
peripheral transfers despite this difference in RAM.

### Two ways to separate the branches

**Scene selection.** Insert [request 0x401d](2046-avcam-photographic-scene-selection-reports.md)
with input bytes 2, 0, 0 between the two jobs in B1 and B3.
The table lower bound becomes `4200`. On the hold, A +4 still
follows history. B +4 becomes `15e8` in both cases. U +`bc` follows
the alternative input through `0x63b9f1ec..230`, while U +`b8` and
the two packed fields keep the original distinction. U +`14` drops
from 3 to 1. An additional MAIN consumes that output and at
`0x63928c62` stores 2 instead of 4 at F +`ed0`. The third triples
are 4/4/2 with the request and 4/4/4 without it. This tests a changed
scene byte on a held tag. No S1 input was sent.

**Settled preview.** Put 484 at cells 91–98 and exchange 483 and 484
at 99 and 143. Both unmodified-mode queries M +`13e` are `3aed`.
On the earlier, larger E1600029 stripe they were `3ae9` and `3af0`.
All are below the `3ce8` end of the flat region of the tested
table. At the separate fifth lookup the bounds from
`0x643f07bc + 72/74` also matter. The lower bound at `0x63b59470`
replaces `34e8` with `3500` on the unmodified plane. Checking all
five calls against raw queries alone initially missed this.

With the same manual request as above, both bases are `3ce8`.
The selected means 3771 and 3772 give weighted magnitudes 95 and 96.
Now the first queries are `3ce8` and `3ce9`. A +4 and B +4 are
`13e8` and `13e9`. The next packed fields are `00ec` and `00f0`,
where the lower bound changes the first raw value from 51 to 236.
All three MAIN counts remain 4. Both G2 pauses and the G3 pause
gave these results. Which UI actions can issue these inputs during
this exact phase remains open.

### A report and an unused callback input

In the trials with a third MAIN, the HS report load at
`0x6393900c` takes U +`b8`. The store at `0x6393901a` writes it to
`0x6435b4fc`. The copy at `0x64316108` agrees. A separate path in the next frame passes
U +`a0` at argument +16 through the registered `0x63924e20` call.
The two inputs are `7e1bc5` and `80a2d6`. The destination
`0x6388edb8` tests the word at `0x64315b98`. It is 3 here, so the
guest calls `0x6388833c` at `0x6388edd2`. It skips the +16 load
at `0x6388ee5a` and the ratio store at `0x6388ee72`. Passing that
changed operand does not demonstrate a ratio adjustment on this path.
The third MAIN ends after submission, before a third worker runs.

## Replay boundaries and independent observations

The [harness](../../tests/idt_summap_post.py) extends the pinned
[E1300021 startup experiment](https://github.com/AlphaPrism-dev/prism-research/blob/e7f709c9aa6a056d7cd1e052feea39a663cba4dc/docs/evidence/1300021-avcam-ec-startup.md).
Each fresh guest imports the cut's writable ORIL interval
`[0x64046000,0x645a21e4)`, leaving code, immutable tables and GOT
with the updater. The original LIRO creation loops use packaged buffer
definitions. The private allocator warm-up, kernel stack, register
inputs and registered ADC service follow E1300021. The ADC value is
its initial `ffff`. The
MAIN synchronous call returning −1020 and the four nonblocking
receives returning −1022 per EC post stay visible. Additional
`get_tid`, `loc_cpu` and `unl_cpu` bindings match the LIRO relocations.
The point registration calls both original lock functions. A registered
job exceeded the earlier empty-ring limit of 650,000 instructions.
Only that receive window now allows 1,100,000, with the same required exit.

- A request uses the dispatcher's input address and sender argument
  `0x20002`. The supplied fields are command family 5, command ID,
  a zero word and the indicated payload. The checker, setter and
  subsequent frame copy execute in firmware. This is a counterfactual
  input at an entry point. No matching UI delivery is assumed.
- After `0x63924a38` and five MAIN receives, the job is consumed by
  its original receiver. On intervals continued through publication,
  recorded event 30's descriptor at `0x641dcf90` names
  `0x639242d8`. Schedule it at the frame stamp plus 500, the observed
  difference in the starting snapshots. Its message to `0x6434cd00`
  runs `0x63923874` and sets bit `100` of flag 26. Phase 1 precedes
  the post alarm at +12,000. Phase 2 precedes the rearmed alarm at
  +17,423. Timer interrupts enter `0x637635bc`.
- The late receiver at `0x639258c4` posts to task `0x6434cd1c`.
  Its callback `0x63922d40` runs the original kick, including all
  84 synchronization accesses and the IDT publication at `0x63b2ee16`.
  This receive window ends at `0x63923076` after the release. Extending
  it in discovery reached an unbound DMM request for unit `0xe0b00`
  at `0x635dd770`. No grant is supplied. The following phase uses
  E1300021's separate timer prefixes and three report windows. A full
  phase-3 attempt also reached a flag-24 wait outside this model.
  Those paths remain open. On the final post of a two-interval test,
  only MAIN, the job, phase 1 and EC post are scheduled. An exploratory
  second event-30 receive on settled data reached an unbound DMM call
  from `0x63940488`. The trials with a third MAIN do run the second
  sequence and the late windows. These schedules are bounded choices,
  independent of the order among other runnable tasks.
- Twelve unchanged starts predict **24** later trace intervals.
  The checks cover two complete records per interval, both tags, slot,
  the gate and countdown, six input and output words, the grid path
  and all three MAIN counts. Sixteen available later startup pauses
  additionally agree on both records, the 36 bytes at U +`a0`,
  the first four exponent and line words, the two formatter inputs,
  the 21-byte indexed record and the mirror. No late QMP image of
  B1 or B2 frame 116 is required. An earlier comparison of the whole
  16-byte report at `0x64316100` across different HS cuts had
  mismatches, including B3 l096. That report is checked at its own
  instruction window only.
- On G2, posting the preceding interval and running just the tag
  publisher predicted the first jobs correctly. For frames 308 and
  328 it then predicted `212 → 211` and `217 → 216` with 1,320
  reads apiece. The traces show equal tags and zero reads. Adding
  just the sync call still missed both. Executing the preceding
  phase 2, late receiver and actual kick gives the observed holds.
  The short route remains a failing control.
- Fresh empty event flags led to a wait at LIRO PC `0x606a3320`,
  address `0x18`. The successful windows preserve the captured
  patterns for flags 20 and 26 only after checking the other bytes
  against the stock objects and the empty wait lists. In particular,
  the late task waits for flag 26 mask `80` at `0x63922d74`.
  The original startup mask at `0x63922576` also contains this bit.

### What the fixtures supply

The constructed grid enters at the CPU reader. No reduction from
miniRAW is assumed. The only other prior bytes admitted in the extra
DMM pages are 26 bytes identical across all 20 E1600030 samples.
A read of another uninitialized byte fails. The two retained register traces
are in the startup directory.

| Run | SHA-256 of `tcg.jsonl` |
| --- | --- |
| producer19 | `190da8b28485309baefeffca0f3ab1d61a6dd56477319eac59233bc091ab8096` |
| producer21 | `7903389e0bda2f96e3a8a5ef1174efabf2f6cdba7c5b01f75a4d6ebea6dc0a41` |

The verifier checks singleton read values by PC, address, direction
and width. At `0xfc0a13d0`, two reads were zero and 106 were
`06720000`. The warm profile uses the latter. The descriptor and
two original script entries separately check the formatter inputs.
The IDT request latch starts at 3. No device performs DMA.

The status words at `0xf3030220`, `0xf30310c0/c4` and
`0xf30310f8` are unmeasured. The main trials use `13572468` with
its complement at +`10c4`. Changing the marker to zero and the
complement to all ones opens a separate statistics path at
`0x63b2d236`, with the first missing input at
`0x767a1e10`. The test first requires that failure. In separate
controls it supplies two 60-byte buffers at `0x767a1e00/80`, filled
with `51` or `ae`. Both versions change the peripheral trace while
preserving both exposure results for each side of the B1 count edge
and G2 fine edge. These are sensitivity tests, with no inference
about the true register or buffer contents.

## Inputs and setup

Run from the repository root with assertions enabled and the pinned
[Python dependencies](../../requirements.txt). The
[tests](../../tests/test_idtdmm_sum_timing.py) use the existing
seven-binary Unicorn harness for the updater-only sweep. Both local
extractions use the 16,674,456-byte ORIL at `0x635c6000`, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
The matching read-only SQLite index is a locator only. No private
input is needed for the default arithmetic and histogram tests.

```sh
export PRISM_SUMMAP_UPDATER=/path/to/firmware.tar_unpacked
python -m unittest -v tests.test_idtdmm_sum_timing
```

For the linked cases use the
[E1600029 archived inputs](1600029-idtdmm-sum-dispatch-and-meter.md#inputs-and-setup)
with the G2 directory beside G3 and producer19 and producer21 beside
the three boot directories. The two additional G2 cuts share the
manifest `e9ed03e6168cf2ee59eeda4223e6fbe48577decedfd0c57b508f783eb271dd2f`.
The controller, firmware, raw traces and RAM stay local. The verifier
checks the 11 companion Python modules before import. If they are
absent from this revision, expose only those modules from the local
E1300021 commit in the Python namespace.

```sh
set -eu
export PRISM_SUMMAP_UPDATER=/path/to/firmware.tar_unpacked
mkdir -p artifacts/tests
extra=$(mktemp -d artifacts/tests/ec-inputs.XXXXXX)
git archive e7f709c9aa6a056d7cd1e052feea39a663cba4dc -- \
    'tools/research/_avcam_ec_*.py' tools/research/avcam_ec_counts.py | tar -xf - -C "$extra"
export PRISM_SUMMAP_RUNS=/path/to/directory-containing-s2-m1-f1-c1
export PRISM_SUMMAP_G3=/path/to/g3
export PRISM_SUMMAP_STARTUP=/path/to/directory-containing-the-boots-and-producers
PYTHONPATH="$PWD/$extra" PRISM_SUMMAP_POST=1 python -m unittest -v tests.test_idtdmm_sum_timing
```

The main matrix repeats **70 inputs** with and without additional
register probes. Ten continue to a third MAIN. The full imported ORIL
data interval, instruction counts per window and CPU register transfers
must match in each pair.
The control without those extra probes retains the kernel harness
and its access guards. Twelve additional runs compare the two metadata
fills to the marker case. Four expected boundaries test the empty flags,
missing side input and two incomplete G2 schedules.

The two extractions gave byte-identical ledgers. One pass over the 70
inputs covers **4,210** windows and **96,959,034** instructions,
excluding kernel setup outside the counted windows. For each return
from `LinkedTiming.execute` in unittest order, use the supplied
options only and append one row.

```python
rows.append([run, role, trial.label, commands, options, len(result.windows),
             sum(n for _, n in result.windows), result.ram, result.ports,
             result.successor])
```

Serialize with
`json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()`
without a trailing LF. The SHA-256 on CPython 3.15.2 and Unicorn 2.1.4
is `6936126724871a0d08240a48097e5ac4fdff7dbfea1e89b3b1dd5561d87175df`.
No hardware or delivery grade changes.
