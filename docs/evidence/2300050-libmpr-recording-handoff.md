# E2300050 — From a recording request to six MP4 boxes on the ILCE-6400

2026-12-27 UTC · ILCE-6400 2.00 updater 00016147 · [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405) · [F02](../map/libmpr.md#f02) · [U-13](../map/coverage.toml) remains partial

**The original updater recorder rebuilt all three track headers and all
three sample descriptions of four closed QEMU movies, byte for byte.**
These 2,216 bytes include the video dimensions, audio rate and timed
metadata entry. The replay starts with an empty recorder. No movie header,
track skeleton or preselected geometry is an input to the replay.

The recorded movies use the opt-in IMOLA model. The firmware chose the
parameters and wrote the files. The model supplied the coded video. These
observations cover four 16:9 settings. Physical readout and native encoding
at 3:2 remain open.

## What selected the size

Each row follows one menu selection from the request through the
recorder and first encoder START. The target column decodes the rate
word in the ARM parameter block. The nominal value comes from the recorder's video profile.
They differ by 3 Mbit/s on both UHD quality settings.

| Setting | Request +8 | Definition | RecAttr mode | Rate ID | Nominal / target Mbit/s | Video / movie clocks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| HD 60p 50M | 14 | 2 | `0x34` | 5 | 50 / 50 | 60000 / 60000 |
| UHD 24p 60M | 10 | 3 | `0x33` | 0 | 60 / 57 | 24000 / 48000 |
| UHD 24p 100M | 12 | 3 | `0x31` | 0 | 100 / 97 | 24000 / 48000 |
| UHD 30p 100M | 12 | 3 | `0x31` | 3 | 100 / 97 | 30000 / 90000 |

Each movie began with the same CREATE bounds, 3840×2160. In particular,
looking only at CREATE would have misidentified HD. At ARM `0x639d2cd6`
registers r9 and r8 point to `0xa1e8ea00` and `0xa1e8ee00`. Their
bus aliases appear at START +`0xc` and +`0x10` at `0x639d2d42`.
The first block's +`0xc/+0x10/+0x14` give width, height and pitch.
The second gives slice count at +`0x15`, AVC profile and level at
+`0x17/+0x18`, rate at +`0x24` and timing at +`0x36/+0x38`.
The first 64 bytes of that block also agree with the model report.
All four use time scale 240000. Tick counts in table order are 2002,
5005, 5005 and 4004. The ARM sender reuses the CREATE packet slot
and its tail from +`0x1c`. The verifier checks each picture number
and only the final picture has the terminal flag.

## The asynchronous handoff

[E2300043](2300043-libmpr-xavc-record-attributes.md) observed separate
copy requests. P84 checks the pointers and both sides of the actual
copies. The following addresses are updater `libmpr.so` ELF VAs.

1. RecStart at `0x531e70` and `0x3db644` share the same 48-byte input
   and r2 address. The definition at +`0x18` selects the packed size.
   The first destination is MovieRecorder +`0x44ec`. Its aspect is at
   +`0x18`, its u16 dimensions at +`0x1c/+0x1e` and its rate at +`0x74`.
2. `0x401b0e` copies four successive `0x1cc`-byte records into Multi
   +`0x39b0`. The virtual call at `0x407cba` takes that address and
   the BNI object. The vtable at `0x9db9e0` has a relative relocation
   at +`0x54` to Thumb `0x3e8f15`. The actual return is `0x407cbd`.
   All four copies at `0x3e8f3a` into BNI +`0x8d8` agree across the
   handoff, including the three empty records.
3. The observed caller of `0x3f0f28` is `0x3ef058`. `0x3f0f48`
   copies record zero to Line +`0x60`. The call at `0x3f6644`
   reaches `0x3e87c8` with that pointer. This resolves which of the
   candidate call sites ran in these four traces. The alternative
   caller at `0x3eda38` had zero hits in the earlier P81 traces (m82-hd and m82-60).
4. The manager widens the dimensions into words at +`0x10/+0x14`.
   `0x61f55a` copies all 88 bytes into the filter at +`0x250`.
   `0x61ed82` supplies the 56-byte RecAttr to `0x93da6c`. Its
   pointer persists through the stream-zero route and the setter at
   `0x7d86ec`. Stores at `0x7d8c60` and `0x7d8c64` put width and height at
   recorder +`0x64/+0x66` and aspect at +`0x68`.
5. The same 56 bytes are present at track creation, first SPS, AVC
   sample creation, metadata preparation and close. The recorder,
   MP4 handle and XAVC owner are checked separately. Constructor
   addresses can recur. In m86-60 the last two constructors use the
   same destination with different owners. The last construction
   before assignment is the relevant one in all four traces.
6. The original source has a 52-byte SPS followed immediately by
   a 17-byte PPS. `0x7db108` receives the latter. The close-time
   list at `0x7dc7cc` points at recorder +`0x232` and agrees with
   the input. The XML video record gets its layout from the profile.
   The XML sidecar equals the embedded XML and shares the material
   identifier with `MEDIAPRO.XML`.

## Independent reconstruction

The [linked harness](../../tools/research/_libmpr_recording_replay.py)
uses the original object constructor `0x7d851c`, diagnostic object,
updater libc allocator, a bounded arena and an XAVC owner fixture.
The replay supplies the observed RecAttr to `0x7d86ec`. It calls
`0x7d8f58` with r1 zero, r2 `0x400000`, r3 zero and an eight-byte
output on the argument stack. The first attempt omitted the fifth
argument and faulted at the final store `0x7d9e9e`. P84 records
the actual pointer on entry, the destination and both halves of
the result. The function returns zero, creates IDs 1, 2 and 3, and
sets both the output and recorder +`0x48` to **192**. This is the
start of the media payload after the 28-byte `ftyp`, 148-byte `uuid`
and 16-byte `mdat` header. Its 88-byte video-track argument and
40-byte profile match the QEMU observations.

The original `0x7dad3c` parses the observed SPS and creates the first
AVC description, configuration and SPS list. The original `0x7db108`
stores the PPS. The input buffer is then overwritten. A separate
`0x7dc790..0x7dc886` cut enters the PPS loop with the preceding
metadata status declared successful and a fresh stack frame. It
runs the original `0x7eae24 → 0x7f6542` insertion. This cut tests
only that loop. The enclosing close, date service and sample writes
are outside this Unicorn experiment.

The track list runs from movie +`0x60` through each track +`0x16c`.
For each track, `0x824642` prepares an empty sample table using the
original track. Its call at `0x8246b2` passes track +`0x88` as the
media time scale and +`0xcc` as the description source. An early
direct translation with r2 zero matched video and metadata but
wrote zero at audio `stsd` +48. With the original caller, those
bytes encode 48000 in 16.16 form. A zero-scale control changes
only that field. `0x82e7d4` emits the complete descriptions.

For `tkhd` the replay supplies a version-zero envelope over the
first 96 native track bytes, creation and modification time from
the sidecar's UTC `lastUpdate`, and a duration calculated from
picture count, 1001 and the two native clocks. This is an explicit
timing fixture. The matrix, ID, volume, flags and geometry come
from the created track. The original `0x837238` writer emits the
header. The first two passes over the three observed headers have
no output stream. The last three writes and the final visual and
configuration writes use the observed file stream.

| File | Pictures | TCG events | MP4 bytes | SHA-256 prefix of the six reconstructed boxes |
| --- | ---: | ---: | ---: | --- |
| m86-hd | 150 | 432 | 16,782,027 | `6d3fdcf113129aec` |
| m86-60 | 60 | 252 | 20,975,490 | `02c7afb7c492269a` |
| m86-100 | 72 | 276 | 37,752,794 | `324777230f58d5a5` |
| m86-30 | 75 | 282 | 33,558,530 | `507c09eb8de6e6a0` |

Each digest concatenates the three 92-byte track headers followed
by the 194-byte video, 52-byte audio and 32-byte timed metadata
descriptions in track order. All six matched at both ELF biases.
These are 554 bytes per file. The replay does not claim to rebuild
the populated sample tables or an entire movie.

## Aspect, dimension and decoding controls

- Changing only the 32-bit aspect from 1 to 0 or 3 preserved all six
  boxes and the NRT layout on every mode. The original getter returned
  the changed attribute. The subsequent profile still yielded aspect 1.
- Changing only the width to 1620 or 3240, or only the height to
  1280 or 2560, selected error `0xb0810001` at line `0x1a0` in
  each matching mode. The previous 56 bytes survived. These tests use
  the E2300043 split at the error reporter and the independent return
  continuation. A linked HD pilot entered `osal_valloc_msg_wait`
  via `0x1928e8` in the diagnostic path. No OS reply was supplied.
  Rejected attributes never feed the writer.
- Five independent QMP-only restores produced HD 150, UHD 24p 60M
  96 and 72, UHD 24p 100M 60, and UHD 30p 100M 90 pictures.
  All nine completed clips together contain 825 pictures. The verifier
  checks `stsc/stco/stsz`, sample boundaries and the 4 or 8 VCL slices,
  rebuilds Annex B with the AVC parameter sets, and decodes that stream
  and the MP4 separately. The visible dimensions and every YUV420
  frame hash agree. HD has 120×68 macroblocks with four bottom crop
  units (eight lines). UHD has 240×135 with no crop. Neither stream
  contains in-band parameter replacements.
- Completion was variable. QMP-only m85-60 produced a final picture
  at 72 but no closed MP4 at the last cut. The earlier traced m82-60
  had the same outcome. QMP-only m85c-60 closed at 72, so frame
  count alone does not distinguish success. In m85-30 picture input
  continued to 210 after the second key, with no final-picture report.
  Two earlier 30p menu trials stayed on 24p 60M and the screen check
  refused to record. The ledger contains successful comparisons only.
  No stop cause, completion rate or hardware behavior is inferred.

## Inputs and setup

Use the [recording setup and five pinned emulator revisions](https://github.com/AlphaPrism-dev/prism-research/blob/a6b4de31244708dfddcf12deac0ca357a3a6210f/docs/evidence/6400014-imola-result-cuts.md#inputs-and-setup).
The QEMU 11.1.3 executable had SHA-256
`d364ba894215096b683f606c2ae9d15885f0b3207fa71a201b9c8c702b7e26a5`.
The two extracted updater copies matched the [E2300043](2300043-libmpr-xavc-record-attributes.md#inputs-and-setup)
identity. The linked runs also require the provider files and kernel
helper specified by [E9826](9826-libmpr-avc-sample-entry-producer.md).
Keep the updater, virtual cards, movies and guest observations local.

1. Boot the disposable WBI board to live view without a card.
   Enable cold channel zero, boot mailbox, result batching, static
   luma, CCNR stripes, SA1 release and interior start. Use the
   movie clocks and even SYSV phase with 24p cadence for the 24p
   runs. Keep the HD and 30p runs on the other boot with no 24p
   cadence. Read the mapping of `libmpr.so` in the emulated guest.
   The pre-menu checkpoints used `0x070da000` and `0x07019000`
   for HD/30p and 24p respectively.
2. Use the [P84 profile](manifests/2300050-recorder-probes.tsv)
   with the [TCG workflow](../TCG_TRACE_WORKFLOW.md). For each row
   add the load bias to the `mpr` address and use the `av` address
   unchanged. The third column is the probe name. Each remaining
   field is one dereference for that name. Use `ring=0` and
   `max_events=95000`. The profile uses 64 sites and 64 reads.
   The controls omit the plugin. No debugger or single stepping
   was used.
3. Restore a fresh copy for each movie. Attach a new 4 GiB FAT32
   virtual card, wait for the guest to finish repair and use the
   firmware menu to choose the setting. The key sequences are in
   [the QMP collector](https://github.com/AlphaPrism-dev/prism-research/blob/a6b4de31244708dfddcf12deac0ca357a3a6210f/tools/research/qemu_gop_capture.py).
   Check the selected row before confirming. Record one movie, wait
   for preview and eject the virtual card before export. Collect
   `C0001.MP4`, `C0001M01.XML`, `MEDIAPRO.XML`, `codec.jsonl` and
   `tcg.jsonl` in the same private directory. Use the actual load
   bias for a fresh trace. A fresh run has its own identity.
4. Install the project Python dependencies and FFmpeg with H.264
   decoding and the framehash muxer. Run from the repository root.

```sh
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.libmpr_recording_handoff --tree "$dev" \
    --run "$capture" --mode 4k30 --load-bias "$bias"
python -m unittest -q tests.test_libmpr_recording_handoff tests.test_libmpr_record_attributes
```

For the archived [nine-run ledger](manifests/2300050-recordings.csv)
the root contains the named directories and the original capture,
launch and probe manifest receipts. The four traced cases each
use two replay bases (`0x02000000` and `0x06000000`), original
setter controls with and without observation hooks and three native
assemblies per base, one per aspect. The [verifier](../../tools/research/libmpr_recording_handoff.py)
checks the hashes and launch options before the historical comparisons.

```sh
python -m tools.research.libmpr_recording_handoff --tree "$dev" --root "$work" > report.json
python -O -m tools.research.libmpr_recording_handoff --tree "$dev" --root "$work" --reverse > reverse.json
cmp report.json reverse.json && shasum -a 256 report.json
```

Python 3.15.2 and optimized Python 3.13.18, independent extractions,
opposite orders and FFmpeg 9.0.2 gave SHA-256
`b6de5188f9c6a3d8e4d007c9f144a7f29fe27412f16424749eacb27a6093971d`.
The [unit tests](../../tests/test_libmpr_recording_handoff.py) use
synthetic inputs. The separate captured build and native 3:2
encoding remain open.
