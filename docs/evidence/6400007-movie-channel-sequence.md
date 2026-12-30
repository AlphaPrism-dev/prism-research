# E6400007 — Three encoder mailboxes and five consecutive recordings

2026-12-27. ILCE-6400 v2.00 in F01 QEMU, one fresh WBI boot and
one private card per series. **The guest completed five movies
without rebooting or swapping cards in each of two 4K 30p series
and one HD 60p series.** Across those 15 files, every one of the
1,335 coded pictures was presented. All 1,585,584 stereo frames
matched the corresponding encoder buffers. This is a finite
recorder and container test with synthetic inputs.

## What changed at the fourth open

[E6400006](6400006-imola-restart.md) tested the next open after
the first movie. It did not establish that the allocator had an
unlimited supply of channels. I compared three policies at the same
shutdown boundary. The guest initially uses core 0 for control,
then the CREATE_CH response identifies the channel. The model
implements four mailbox slots at offsets 0x4000 through 0x400c.
In the observed data commands, channel and core numbers were equal.

- **Preserve the allocator.** In Q1-HD and Q1-30 the first three
  CREATE_CH results were 1, 2 and 3. Each was followed by ENC_START
  on that core. The guest opened the device a fourth time, read
  reset 1, released it and got the boot interrupt. The next CREATE_CH
  reported 4. No fourth ENC_START or closed movie was observed.
  The new boundary was beyond guest reset release. This is a model
  limit, without a claim about a physical channel namespace.
- **Reuse 1 after every END.** Q3-30 and Q4-30 completed five each,
  the latter with no TCG plugin. Q3-HD and Q3-24 stopped producing
  new encoder commands after the second channel creation within the
  observation. Q2-24 used an early guard requiring preview handle 4
  and stopped after a single movie when the actual handle was 7.
  It does not count as a second-open trial. The [allocation ledger](manifests/6400006-imola-allocation.csv)
  records 19 complete movies and four incomplete attempts.
- **Wrap after 3.** At an already verified drained shutdown, retain
  the next channel unless it is outside the three data slots. In that
  case start again at 1. This preserves the successful initial order.
  It changes no active channel, buffer contents, report length or
  interrupt state. In Q5 and Q7 the boot, release and data command
  counts were all five. Both open traces have five reads of 1 and
  five successful original returns. Q6 has no instruction observer.

The [five-clip ledger](manifests/6400007-five-clips.csv) binds each
individual file to the combined report, assigned channel, card
listing, MP4, XML, JPEG, guest driver and PCM ring digests. The
[observer table](manifests/6400005-movie-observers.csv) includes
Q1, Q3, Q5 and Q7. Its 226,895 events span the thumbnail, reopen,
allocation and 24p studies. No trace totals are added to the movie
counts.

| Boot | Format | Channel sequence | Pictures per MP4 | Total pictures | Final preview handle |
| --- | --- | --- | --- | ---: | ---: |
| Q5 | 4K30 100M | 1,2,3,1,2 | 45, 60, 60, 60, 75 | 300 | 12 |
| Q6 | 4K30 100M | 1,2,3,1,2 | 45, 75, 75, 75, 75 | 345 | 12 |
| Q7 | HD60 50M | 1,2,3,1,2 | 90, 150, 150, 150, 150 | 690 | 12 |

Q5 and Q6 used the same private relink. It changes only the
assignment following END in the immediate-reuse control, wrapping
when `next_ch_id >= IMOLA_CORES`. Q7 used the public revision.
The relinked IMOLA C source differs from the release only in
comment text and formatting of this conditional. The original
firmware still decides whether to restart and how many pictures to
supply. The common reset and allocation model is an assumption.

## Independent checks

Each session used menu selection, then one MOVIE input to start and
another to stop each clip. The checker reopened the closed FAT32
image with mtools at byte 4,194,304. I compared every exported file
with a fresh read and decoded the outer and embedded JPEGs separately.
I split the original JSONL at whole three-event channel records and
checked that the original sum of bytes was preserved. Each video,
metadata and sound track was checked separately using the
[timeline reader](2300045-imola-gop-menu.md) and its own late
[audio cut](2300048-imola-4k-clock.md). A reused ring address is
insufficient evidence for two clips. The samples are taken before
the firmware can start the next one.

In the [independent menu holdouts](manifests/6400006-imola-held-out.csv),
C3 and C4 produced two files. C5, with the reset option off, did
not start a second channel. In C1c and C2c, 24p 60M and 100M,
the guest had saved a complete first clip and acquired a second
channel, but there was no second encoder start or file. The
[immediate-reuse comparison](manifests/6400006-imola-reuse.csv)
likewise shows two 4K30 files in C7 and only one HD file in C8.
The release [format controls](2300049-imola-24p.md) include new
HD and 4K30 two-file checks on both extractions.

### Negative and superseded attempts

- The original C1 and C2 probes looked for the VPH in the unattached
  set. The actual device path is `/machine/peripheral/vph`. Those
  attempts exited before recording.
- C1b and C2b rejected a newer preview handle because the diagnostic
  assumed 4. C1b actually moved from 2 to 5 to 9, with correct
  resource IDs. The 24p check now requires an observed movie resource,
  the correct drive, release of the other resource and strictly newer
  handles. HD and 4K30 retain the measured 2→3→4 check.
- In C6 and C9 the first channel had not reported a final picture
  at the late cut. Both resource rows were inactive. Neither was
  credited with a second attempt. An additional C15 24p run had no
  active resource at the recording cut. A later preview handle alone
  did not pass the gate.
- C14 acquired a second 24p channel but had no second start. C16,
  an initial public series using 0.42-second key presses, still had
  the movie resource and no final picture at the first late cut.
  It retained the receipt without starting a second clip. C17 saved
  three HD files and reached channel 1 again on its fourth attempt.
  No fourth encoder start was observed. The resource check prevented
  a fifth attempt. The public collector now uses the Q7 key timings
  for series longer than two. The wrap policy removes the specific
  channel 4 outcome. It does not guarantee that each open succeeds.
- The first Q5-HD and Q6-HD attempts missed the pinned 4K highlight
  before cancellation back to HD. The original gate refused both.
  Q7 uses longer key holds with the same screen identities.

## Inputs and setup

Use the [combined build](6400005-vfx-thumbnail.md#inputs-and-setup)
and the [same two-clock and file verification setup](6400006-imola-restart.md#inputs-and-setup).
Q7 uses executable SHA-256
`5c15d557b402cff26bb1d005986011099a7568df2eef8b5cfd908454a7d6a782`.
The 4K30 pair used `bd6bb536f89051083eb8c1be85b98dc0202ee134117f48c2c64b702560e9aeaf`.
Use an independent digest for a new build.

```sh
out="$work/repeat-4k30"
python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
    --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$out" \
    --mode 4k30 --gop-fidelity --thumbnail box8 --uhd-clock --second on --recordings 5
python -m tools.research.qemu_codec_report "$out/C0005.jsonl" --clip "$out/C0005.MP4" \
    --timeline "$fifth_report_sha" "$fifth_clip_sha" \
    --audio-cut "$out/fifth/driver.bin" "$driver_sha" "$out/fifth/ring.bin" "$ring_sha"
```

For HD use `--mode hd --hd-clock` in place of the two 4K options.
The stock collector has no plugin and a maximum of five recordings.
It preserves the combined report. Only split a complete series.
Later cuts are kept in `second`, `third`, `fourth` and `fifth`
under the output directory. Review each reported digest. The
collector has a 480-second limit for one or two movies, then adds
60 seconds for each additional one.

For the original Q diagnostics, use the
[R4 probes](manifests/6400006-restart.probes) except for the
unobserved controls Q2, Q4 and Q6. Use 0.42 s down and 1.10 s up,
or 0.64 and 1.5 in Q7. Dwell 15 seconds on the first clip and
19 on subsequent clips. Inspect at 8 and 28 seconds after each stop,
then wait another three seconds before the next start. Q3-24 used
15 extra seconds before the repeat and a 29-second second dwell.
The final extra wait is 20 seconds. The public collector uses the
four-second inter-clip wait from R8 and takes fewer samples.
All ledger and per-file results were reproduced in reverse order
on the second Python installation. Longer sequences, the exact
24p reacquisition condition, microphone fidelity and real hardware
remain open.
