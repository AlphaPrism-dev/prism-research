# E6400009 — Five consecutive 4K 24p movies at both XAVC S presets

2026-12-27. ILCE-6400 v2.00, offline full-system QEMU. The original
guest selects the recording mode, processes Movie presses and writes
the files. IMOLA produces neutral model pictures. The audio source
is synthetic.

**Two clean-build boots each produced five closed 4K 24p movies.**
The two cards contained ten MP4s, ten associated XMLs and ten JPEGs
with usable embedded images. All 612 pictures decoded both with and
without edit lists. All 1,225,224 stereo frames matched the original
per-movie QEMU audio cuts. No plugin, debugger, stepping or guest
memory writes were used in these two boots.

| Card | Native menu | SYSV bit 1 high on | Pictures in file order | Stereo frames | Total MP4 bytes |
| --- | --- | --- | --- | ---: | ---: |
| u3-60 | 24p 60M | odd | 60, 60, 60, 60, 60 | 600,600 | 104,877,450 |
| u3-100 | 24p 100M | even | 72, 60, 60, 60, 60 | 624,624 | 171,986,402 |

These repeat tests cover the recording and display path. Physical
throughput and sensor quality remain unmeasured. Each 60-picture file
represents 2.5025 media seconds. Host key holds do not measure media
duration. Counts and file identities can differ between boots.

## What changed since the single-file experiment

[E2300049](2300049-imola-24p.md) established the first file.
[E6400007](6400007-movie-channel-sequence.md) established the
three-channel allocation sequence but could still lose the second
24p start. [E6400008](6400008-vph-return-to-preview.md) follows the
display switch that retains the VDF reference. The two timing changes
are independent. SYSV +0x28 bit 1 affects timecode. VPH +0x11c is
read on the way back from recording to preview.

The [model](https://github.com/AlphaPrism-dev/emulators/commit/98172741b6a4921d5bc54b1563c3e14dd870784d)
defaults off. In the exact configuration observed at movie entry,
each output vsync advances a shared phase modulo 40. For phase
`p`, bits 11:8 carry `p % 10` and bits 2:0 carry `p % 8`. Reads
preserve the remaining bits and never advance time. The first joint
match after configuration is tick 39. The guest explicitly programs
9 in all three format banks. The eight-state period is inferred from
the width of the second field. These are candidate periods and an
assumed phase relationship. No physical trace establishes them.

### Single-field controls

The four private pilot arms used one executable, identical 60M menu
choices and the same two initial key sequences. Each counter started
at zero. For these controls, the program recognized mode 6 and the
enabled main format bank with limit 9. The published implementation
additionally requires the complete six-register configuration. The
pilot's single-field switches are absent from the published device.

| Run | Moving fields | Pair at first late cut | Output mode | Remaining second reference | Second start |
| --- | --- | --- | ---: | ---: | --- |
| x4-none | Neither | 0, 0 | 6 | 1 | No |
| x2-high | Upper | 9, 0 | 6 | 1 | No |
| x3-low | Lower | 0, 3 | 6 | 1 | No |
| x1-24 | Both | 9, 7 | 4 | 0 | Yes |

In all four cases the guest had a new DFE preview handle. Both
single-field controls and the original model issued another CREATE_CH
but did not start a second movie in the recorded interval. The paired
pilot produced three files. A separate 100M pilot produced five.

## Receipts and limits

- The [series ledger](manifests/6400009-vph-series.csv) separates
  planned counts, channel creation, encoder start, final pictures and
  independently verified files. The x runs are pilot measurements.
  The v runs used the final VPH source relinked into the earlier
  combined QEMU build. The v2 pair is the **same pair** as E6400008.
  All u runs used the repository collector, including its stock menu
  highlight and final selection gates.
- The [per-file ledger](manifests/6400009-vph-clips.csv) pins each
  movie, sidecar, JPEG, embedded image, driver and ring. Both FAT
  copies agreed. A separate FAT32 walk checked allocation chains
  and file contents against mtools on each closed card. For each
  verified movie, the media index and sidecar agree on identity,
  video dimensions, duration, frame rate and two LPCM channels.
  The [timeline reader](2300045-imola-gop-menu.md) checked individual
  slices, timestamps, composition order and the full PCM payload.
  The driver and ring come from the same recording. Ring addresses
  can be reused after a stop.
- The [observation ledger](manifests/6400009-vph-observations.csv)
  records original guest fields and the resource pair hash. A blank
  completion flag denotes an exploratory run without the new collector
  check. The status pair in RAM is the **last sampled** pair. It can
  persist into the next clip. The active recording mode and the
  return to preview must both be observed.

The first collector version took just one recording cut. In u1-100
it sampled two inactive resources at VD 2,589 even though the fourth
file closed. It retained four files and declined a fifth press.
The relinked v1-60 run independently caught an inactive interval at
VD 1,841. The current collector keeps up to three additional cuts,
0.6 s apart, only while both resources are inactive and the other
fields identify settled movie mode. A wrong drive, a stale handle,
an unexpected mode, a nonzero reference or a changed hash cannot be
accepted through this path.

The u4 and u5 24p trials also include the ILCE-6000 overlay on
the shared build. In u4-100 the first recording cut at VD 1,136
fell between handles.
A later cut found a movie handle. At the end the guest was still in
display mode 6, with a movie handle and no final picture. The card
had a zero-byte MP4 entry, no clip XML, and one JPEG. It contributes
zero verified movies. This attempt never reached the measured reverse
transition. The cause of the missing stop is unresolved. In u4-hd
two files verified, but the second preview handle was 7 where the
older HD check required 6. The collector retained that rejection.
On the next 100M boot, u5-100, the first four files verified. The
fifth channel started but never reported a final picture through
VD 3,116. Its MP4 entry had length zero and the guest still held
movie handle 22. In u5-hd the third channel opened and had no start
through teardown. The guest still had movie handle 7 on the late cut.
The HD runs kept the original board clock options without the VPH
change. These are separate limits of the measured series.

The ledger covers 20 runs and 67 nonempty, verified files, including
the files completed before a later rejection. Verification was repeated
with Python 3.13.18 after 3.15.2, reopening the run groups in reverse
order. The file reports and all six CSVs in this study and E6400008
reproduced byte for byte. No video or firmware is distributed.

## Inputs and setup

Use the [authenticated F01 package](2300045-imola-gop-menu.md#inputs-and-setup)
and [combined overlay instructions](6400005-vfx-thumbnail.md#inputs-and-setup).
Build QEMU 11.1.3 at `005c61c0ef6f6ae615283440b4bb7be51b2c6ddd` with
[the movie-clock change](https://github.com/AlphaPrism-dev/emulators/pull/21)
at `98172741b6a4921d5bc54b1563c3e14dd870784d` and
[the VFX change](https://github.com/AlphaPrism-dev/emulators/pull/22)
at `5749df0eb2af990e4f451b1792040da387c34a8b`. Both changes include
the same upstream instruction-file repair. Apply it only once. The
VPH source SHA-256 is
`4851733f193d7581e9d716f045827e500d8490295d9ec714342eb2766a4f704f`.
The u3 system binary SHA-256 in the ledger identifies that local
build. Use the reviewed digest of the binary actually being tested.
The two extractions agreed on the required firmware inputs.

From the research root, with the same absolute paths and environment
as E6400007, run each command into a new private directory.

```sh
python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
    --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$work/series-60" \
    --mode 4k24 --field-clock odd --vph-cadence --gop-fidelity \
    --thumbnail box8 --second on --recordings 5 --hold 23
python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
    --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$work/series-100" \
    --mode 4k24-100 --field-clock even --vph-cadence --gop-fidelity \
    --thumbnail box8 --second on --recordings 5 --hold 23
```

Each run verifies the selected board properties over QMP. The new
cuts use only bounded, paused guest RAM under QEMU. They retain
the clock, the mode request and current key, the VDF output and
references, the transition state and both DFE resources. Check all
three stages and any intermediate recording observations in
`capture.json`. Read `C0001.jsonl` through `C0005.jsonl` against their
own clips using [the per-clip command](6400006-imola-restart.md#inputs-and-setup).
Use the driver and ring in the output root, then in `second`, `third`,
`fourth` and `fifth`, with the corresponding recorded hashes. Keep
the original `codec.jsonl` even if a run ends before all five files.

The QEMU tests separately walked 80 output ticks. The joint match
occurred twice. A saved phase of 37 was recovered in the same process
and in a fresh one. An initial qtest comparison had advanced virtual
time past the restored timer deadline and observed an extra tick.
Matching the save instant separated the restored phase from a newly
due timer. Loading an idle snapshot cleared the phase.
