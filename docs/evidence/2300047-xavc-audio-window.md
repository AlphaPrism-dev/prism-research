# E2300047. ILCE-6400 XAVC S audio list and postprocessing

2026-12-26. Verified offline, ILCE-6400 v2.00 updater. **The AP
multiplexer can see only the next 80 audio info records.** On the
observed end-of-video path it requires the last visible record to be
type 7. A longer recording left that marker outside the list. The
multiplexer repeatedly declined the final transfer, so the reader
never advanced into range during the observation. No file close or
postprocess request followed in that window.

This explains the divergence in a new pair of virtual recordings and
gives a specific explanation for [E1300023](1300023-avcam-audio-stop-delivery.md)
t3 and t4. The older traces did not observe the AP decision itself.

## Matched observations

All four runs resumed disposable copies of one stock F01 checkpoint
with fresh virtual cards. The [run ledger](manifests/2300047-xavc-gate.csv)
pins the traces, captures, cards and event lines. The
[probe ledger](manifests/2300047-xavc-probes.tsv) gives each address,
read and hit count. N counts channel-zero video inputs. R is the
last consumed audio slot and W is the last written slot, including
the end marker. The table shows the last list fill and later cuts.

| Run | N | R / W at fill | List slots | Last type tested | Final audio R / W | MP4 bytes |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| short | 60 | 16 / 64 | 17–64 | 7 | 64 / 64 | 4,197,841 |
| long | 240 | 116 / 264 | 117–196 | 5 | 116 / 264 | 0 |
| watch | 60 | 16 / 64 | 17–64 | 7 | 64 / 64 | 4,197,841 |
| pilot | 90 | 33 / 96 | 34–96 | unprobed | 96 / 96 | 4,197,977 |

**Short and long** used the same 64 instruction probes. In short, the
first transfer advanced video by 60 slots and audio by 16. In long,
seven transfers advanced video by 60 each and audio by 16, 17, 17, 16,
17, 17 and 16. Those seven counts account for **116**. Transfers
four through seven succeeded with 81, 98, 118 and 133 unread audio
records respectively. The final video marker changes the test.

Short offered the audio marker on line 562 and reached codec event
0x1d on line 563. The multiplexer saw video type 7 on line 568, read
audio type 7 on lines 622–623 and accepted that check on 624. It
transferred 61 video and 48 audio slots including both markers. The
file has 60 video samples and 90,720 stereo PCM frames in two chunks
of 24,016 and 66,704, despite a request for 48,048.

Long offered the audio marker on line 2,799 and reached 0x1d on 2,800.
In **all 183** subsequent end-of-video checks the AP saw W = 264,
R = 116 and selected slot 196. It read type 5 each time. The first
and last rejections were on lines 2,895 and 21,291. Cumulative counts
were 24, 83 and 183 at frames 810, 1,002 and 1,332. Video remained at
420 / 481, normal encoder state at 16 and audio state at 6. The active
MP4 directory entry had size and first cluster zero. No clip XML was
present. The thumbnail existed.

## Original code and shared memory

Addresses below are updater ELF virtual addresses before relocation,
except for the full av-cam addresses and explicit runtime mappings.
The [E9839](9839-libmpr-media-stage-trace-output.md) diagnostic owner
at `libmpr.so+0x59ae74` is the readiness check. Its receiver in watch
had vtable `+0xa4dfc0`, whose type information names
`XavcMultiplexFilter`. The downstream
[E9848](9848-libmpr-xavc-filter-handoff.md) movie writer is a separate
object.

1. **Capacity.** At `0x3e7e90–0x3e7e98` the manager stores 80
   at argument +0x40. The call at `0x3e7eb8` passes the block to
   `0x59a640`, which copies it to receiver +0x30. Receiver +0x70
   supplies the audio list constructor at `0x59aa0e`. The constructor
   at `0x6ce5e8` adds one and records 81 at list +8. Watch lines 24–27
   and 33 connect those inputs, the list pointer at receiver +0x370
   and the readiness receiver. The capacity helper `0x6ce6a2` subtracts
   one from the word at list +8.
2. **List fill.** The audio getter clears both list indices through
   `0x6ce738`. The call at `0x56a390` enters `0x565df0` with 820 ring
   slots and a 24-byte stride. It starts at (R + 1) modulo 820 and
   appends pointer/length pairs through `0x6ce63c`. The equality at
   `0x565e42` ends the fill at capacity even when W is farther away.
   The final list in long had 80 entries. Every repeated fill ended at
   the same 80th slot.
3. **Terminal test.** Video type 7 at `0x59b072` sets byte +0x12c
   through `0x59b094`. With a nonempty audio list, `0x59b626` calls
   `0x6ce6ac` for element count minus one. With +0x12c set and
   `audioCodingType` (+0xb8, named at `0x59c808–0x59c80a`) equal to 1,
   `0x59b63c` reads the first byte of that record. The comparison at
   `0x59b63e` and branch at `0x59b640` select the next step. Type 7
   falls through to `0x59b644` and sets +0x12d. Otherwise
   `0x59b8a6` clears the transfer decision in r8 and the audio byte
   count. All 183 long checks had +0x28 clear, skipping the separate
   drain path at `0x59beca`.
4. **Caller decision.** The negative path at `0x59c32a` writes 1 through
   the output argument. At `0x5856b2` r0 was zero on both paths. The
   caller inspects the output word at `0x5856b8`. A 1 skips the virtual
   multiplex call at `0x5856ca`. The count at +0x140 rose from 10 to
   192 during the terminal checks, below the comparison with 600 at
   `0x59c352`. The later error path was not observed.
5. **Transfer.** When all checks pass, `0x59c550` writes zero to the
   output word. The caller takes vtable slot +0x28 to `0x59cf80`.
   With either end byte set, `0x59d758–0x59d778` uses the full audio list
   count including the marker. In short the count field +0x104
   held 47 while r1 at `0x59d778` held 48. The callback at
   `0x8c830c` selected Thumb pointer `+0x56b629`, which routes view
   zero to `0x56b1c8`. The store at `0x56b460` advances the reader by
   one per record. The next probe at `0x56b46e` saw the new index and
   the corresponding 24 bytes.

**Independent address check.** In watch, TCG memory callbacks reported
all 64 nonzero audio reader stores, values 1 through 64, at runtime PC
`0x074df460` through VA `0x27704004` to guest PA `0x1bac0004`. Two
earlier zero stores used a different PC. The video counterpart
`libmpr.so+0x56bd92` wrote 1 through 121 to PA `0x1bac0000`.
The corresponding av-cam writers were `0x6367cf72` to PA
`0x1bac1008` and `0x63684f16` to PA `0x1bac1004`. In short and long
the AP audio reader VA was `0x27604004`. For each run, the nonzero
reader sequence, consumed audio records and final PA slices agree
with the av-cam offers. Only watch had physical-address callbacks.

## Which side sends ENC_POSTPROC

In short, `MUX END` on line 862 preceded the writer stop, `moov` entry
and the return from the E9848 wait at `0x62029e` on line 880. That
return had r0 zero and acknowledgment 0x4403. The postprocess
request followed the close acknowledgment.

- In watch, `MprIf::PostRecStop` at `0x89bd44` had LR
  `libObj.so+0x8f69fb`. The original call at `+0x8f69f6` uses the
  [PostRecStop import](../libobj-map/abi-tables.json). The original
  `FeaIf` call at `libmpr.so+0x552b22` selected API `0x40000099`.
- In short, that API reached FeaCore dispatch `0x51c54c` on line 889.
  The [PostRecStop handler](2300041-relay-media-post-stop-flags.md)
  at `0x532aac` saw state 3 and a nonnull request. The
  [core wrapper](2300029-decoder-and-postproc-completion.md) reached
  `0x35f574`. The builder at `0x35aed4` received 0x210 and 0x8002.
  All 36 bytes offered to `0x3571f0` matched bytes 8–43 of the
  `libObj.so` input at `0x27a12c` and `0x2870fc`.
- At `libObj.so+0x28718e`, `ExecCmd_MC_EncPostProc` calls `+0x50d2e0`
  with r1 = `0x5700f9`, r2 pointing to the record and r3 = 12.
  The three words `(0x01092003, 0x0001000c, 0)` on short line 897
  matched the input at av-cam `0x63698984` on 899, including class
  0x2003 and command 0x109. The receiver had r2 = `0x550122`.
  Timing finalize followed on 902 and INACTIVATE reception on 905.
  The record comparison does not equate the two queue identifiers.

Long reached FeaCore Stop `0x40000011` and five normal encoder
messages. Its trace has no final multiplex transfer, writer stop,
`moov` entry, FeaCore `0x40000099`, 0x210/0x8002 build, object send
or normal 0x109. The captures bound the missing work upstream of
postprocessing. They do not reconstruct every asynchronous callback.

## Applying the result to t3 and t4

The last E1300023 av-cam reader samples before the markers were 16
and 116 at trace lines 1,173 and 3,276. Short and watch match all
64 t3 audio records. Long matches the first **263** t4 records.
Its marker is one record earlier, at 264 instead of 265. In both
long cases slots 117–196 are byte-identical, SHA-256
`65ec91213365180d8759d1f46f48bfcd793e5ee4e6fbe1022ada3817c0b58c2f`
in slot order. The extra t4 record lies beyond that list.

A private original-code replay placed each old 24-byte write offer at
its recorded index, supplied the terminal flag and coding type above
and stopped at the branch successors. The older pair with the **same
N = 270** provides a second comparison. Both had last reader sample
133, but the two models produced different audio endpoints.

| E1300023 trace | R / W supplied | Last visible slot | Type | Original successor | Earlier MP4 bytes |
| --- | ---: | ---: | ---: | --- | ---: |
| t1-stock | 133 / 298 | 213 | 5 | `0x59b8a6` | 0 |
| t2-link | 133 / 152 | 152 | 7 | `0x59b644` | 4,198,795 |
| t3-short | 16 / 64 | 64 | 7 | `0x59b644` | 4,197,841 |
| t4-long | 116 / 265 | 196 | 5 | `0x59b8a6` | 0 |

**Inference for t4.** If its AP took the same terminal path, the marker
149 positions ahead could not enter that list. The old AP branches
and retry counts were not measured. In particular, t1 and t2 lack
later shared pointer cuts. Recording duration alone cannot determine
whether the marker fits in the list.

## Inputs and setup

Run the [bounded replay](../../tools/research/libmpr_xavc_audio_window.py)
with the [E1300022 unpacking steps](1300022-avcam-audio-stop-request.md#inputs-and-setup).
The harness uses the [E2749 hash-checked 17-module set](2749-libmpr-libobj-linked-export-replay.md),
[E9816 Python Unicorn machine](9816-libmpr-mp4-buffered-writer-contracts.md),
original PLT stubs and updater libgcc arithmetic.
Python 3.15.2 and Unicorn 2.1.4 produced identical output on two
extractions, including optimized Python. Each call has a
50,000-instruction bound.

```sh
dev=firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.libmpr_xavc_audio_window "$dev"
python -m unittest -q tests.test_libmpr_xavc_audio_window
```

The CSV with a header, eleven data rows and LF endings has SHA-256
`2aeca7e56861f1a5e4159671ab9e1a1e73b3f2e8d3966086ffe46fca10f29be7`.
At both load bases, `0x02000000` and `0x06000000`, a marker at unread
distance 80 reached the next check and distance 81 deferred, also
across wrap. Two deliberately invalid rings retain the marker at 265.
Changing only the type byte at 195 to 7 still deferred. Changing only
196 to 7 passed. Clearing the video end flag instead exercised the
ordinary quota of 16 with the same 116 / 265 inputs.

The fixtures supply the list storage, mode, 48 kHz rate, 5,760-byte
ordinary records, a quota with zero carry and caller registers. The
list reset, fill, count and decision from `0x59b60a` run on original
instructions. A positive result stops at the next check `0x59b970`.
Separate slices test the conditional publication argument and reader
loop. No harness supplies service results or sends a message. The
test does not execute the rest of the multiplexer or close a file.

An additional offline sweep used one final marker and every modular
distance 0–819. Starting at reader 0 on the first layout and 817 on
the second, distances 1–80 alone reached the next check. With R = 116
and W = 265, changing one type byte at a time in slots 117–196
selected the positive branch only for 196. These are isolated controls,
separate from the four virtual recordings.

### Virtual capture recipe

- Research base `518e7e131b918e79d57f7cb156a710f0fdc2841d`. Use the
  [E1300023 ORIGINAL setup](1300023-avcam-audio-stop-delivery.md#virtual-capture-recipe-and-limits)
  with its archived E6400002 driver, movie codec HLE, simulated bars
  and storage. QEMU 11.1.3 SHA-256
  `98a74194ebfdb928f302a7c32de08e9becb768c4758e97638780c8807258ed50`.
  The existing v7 observer from t3 has SHA-256
  `1c3d18e6b03f384a9153856bd495d47780e98750ee5164c94305687649ea90d4`.
- Use short QMP and serial socket paths. A first host launch failed
  during socket setup and yielded no guest observations. Boot without
  a plugin and with an empty SD slot. After live view
  at step 42, read the virtual guest's process maps and mounts, pause
  and save the `ag25` snapshot. The private overlay SHA-256 was
  `c7894a981eb1f41b0a0e8aca43d59e7d4b88d6aeadbd3a2c1e609dc6b9b62597`.
  The read-only ext2 at eMMC offset `0x2e000000` matched the
  [E9838](9838-libmpr-stock-xavc-muxer-ownership.md) updater partition.
  Both extracted files matched the corresponding mapped inodes.
- Resolve file-zero executable bases for each fresh checkpoint. Here
  `mpr` was `libmpr.so` at `0x06f74000`, inode 14207, SHA-256
  `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`.
  `obj` was `libObj.so` at `0x05b49000`, inode 14169, SHA-256
  `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`.
  Add the base to the TSV address for that module. Use `av` unchanged.
  Each profile column gives probe order then dereferences. A dash
  means unarmed, zero means armed with no hit. Use `ring=0`,
  `max_events=95000`. Watch also used half-open `mem` ranges
  `0x1bac0000:0x1bac0008` and `0x1bac1004:0x1bac100c`.
- Resume each copy with the plugin, then add a fresh validated 4 GiB
  SDHC image with QMP and require the E1300023 mount and repair
  witnesses. Repeat its preview and Movie sequence. First waits were
  8 s for short, 27 s for long and 10 s for pilot. After the two
  recording cuts, short and long polled the input count at 1 s
  intervals until at least 22 and 208 respectively, observing 26 and
  214 before the second press. Take later cuts at +10 and +28 s,
  with +58 s in long. For the slower watch, scale preview waits by
  2.5884, poll every 3 s for counts of at least 6 and 30, then take
  later cuts at about +26 and +57 s. Compare actual counts.
- Pause for QMP cuts, including the shared words and all 820 audio
  records from PA `0x1ba29000` at the second recording and later cuts.
  Recheck probed av-cam code pages against the updater. After exit,
  cross-check both FAT copies, mtools and the MP4 sample tables as in
  E1300023. All four exits were zero. Line numbers are one-based
  callback order. Memory events may be buffered per CPU. No run hit
  its event cap. No GDB, stepping, firmware patches or injected
  replies were used. The four traces, cards and memory remain private.

These are finite emulator observations. They establish neither a
permanent wait nor a camera defect. Why the model produced that
audio lead and what happens after more retries remain open. No
delivery verdict or function grade changes.
