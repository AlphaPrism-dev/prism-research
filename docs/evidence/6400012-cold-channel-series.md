# E6400012 — Reuse IMOLA channel zero for five movies per boot

2026-12-27. ILCE-6400 v2.00 in QEMU 11.1.3. All six series used
the same executable, the same menu route for a given preset and
a fresh virtual card. No instruction plugin, GDB stub or single
stepping was used.

**Twenty movies used group zero from creation through close.**
The four preset runs each completed five times with the cold
allocator enabled. Two additional controls completed the same
HD 60p and 4K 30p routes using channels 1, 2, 3, 1, 2.

| Run | XAVC S choice | Cold policy | Pictures per MP4 | Stereo frames at 48 kHz |
| --- | --- | --- | --- | ---: |
| nc-hd | HD 60p 50M | on | 180, 150, 150, 150, 150 | 624,624 |
| nc-30 | 4K 30p 100M | on | 75, 75, 75, 75, 75 | 600,600 |
| nc-60 | 4K 24p 60M | on | 60, 72, 60, 60, 72 | 648,648 |
| nc-100 | 4K 24p 100M | on | 60, 60, 60, 60, 72 | 624,624 |
| ncb-hd-off | HD 60p 50M | off | 180, 150, 180, 180, 150 | 672,672 |
| nc-30-off | 4K 30p 100M | off | 75, 75, 75, 75, 75 | 600,600 |

The [run ledger](manifests/6400012-cold-channel-runs.csv) gives
the 20 cold-policy movies a total of 1,791 pictures and 2,498,496
stereo frames. Including the ten control files yields 3,006
pictures, 3,771,768 stereo frames and 805,436,446 MP4 bytes.
The [file ledger](manifests/6400012-cold-channel-clips.csv) and
[paired cuts](manifests/6400012-cold-channel-cuts.csv) pin each
comparison separately.

## What changes with the allocation policy

[The original CPU study](https://github.com/AlphaPrism-dev/prism-research/blob/54deac575bc59f8bb075d2e502583705d01d4f50/docs/evidence/3600031-vcdcodec-activation.md)
found that the first free MIPS index for the measured CREATE
request is zero. The response formatter sets bit 31 separately
from the index. The earlier rotating model reserved group zero
for control commands. The [instruction-level experiment](https://github.com/AlphaPrism-dev/prism-research/blob/4acc4cdb78e85375039c45ad89346e29648937a5/docs/evidence/1300031-avcam-imola-cold-channel.md)
observed the ARM host read `0x80000000` and select group zero.
The two policies have distinct command slots, result rings, locks
and OPA pools. Both still use the same modeled H.264 engine.

The collector checks the requested property on the single IMOLA
device before sending keys. The cold series must have five complete
CREATE, START and STOP triplets, each for channel zero. Explicitly
disabling the policy requires the rotating sequence. The historical
two-clip capture that reused channel 1 remains admissible only when
the new option is omitted. A missing, Boolean or mixed channel
identifier fails the corresponding check before splitting the log.

All ten 4K30 clips contain 75 pictures. Their concatenated MP4 video
sample bytes within each movie have the same SHA-256,
`864c52fb71528353382f3ac1c7bf7f45e67f766e995e90def5cfc18e2de51c05`.
All five pairs also matched on the embedded thumbnail, movie size,
source plane and decoded frame. The first four PCM hashes differed
across boots. The fifth matched. Each complete payload agreed with
its own ring. The whole MP4 hashes differed in all five pairs.

These observations are limited to the two matched series under a
fixed synthetic input. The variable HD lengths show why comparing
filenames or a single final frame would be insufficient. They
are not evidence for a speed or quality difference.

## Independent checks

The [earlier static experiment](6400011-static-luma-series.md)
describes the source-plane, edit, sample timing, audio and FAT32
checks. The same checks here cover 726,389,340 video sample bytes
and 22,282,905,600 decoded YUV420p bytes per edit policy. The guest
assigned five distinct material IDs per card. All SA1 releases
were observed. The 60M 24p preview handles were 5, 7, 9, 13 and 15.
The 100M 24p preview handles were 4, 6, 8, 10 and 12. All thirty
files met the two-sample input progress criterion before Stop.

The first HD control attempt, nc-hd-off, timed out during boot
after the ten-second screen cut. Its codec log was empty. There
was no movie input and no final receipt. It is excluded from all
counts. The successful retry ncb-hd-off used a new output directory
and the same options. The timeout cannot be assigned to IMOLA from
this observation.

Physical INIT acknowledgement, interrupt latency, moving images,
sensor color and camera recording support remain outside the
experiment. The allocator is an explicit hypothesis for a cold
single-encoder lifecycle. The controller's default remains unchanged.

## Inputs and setup

Follow the [static build and F01 acquisition](6400011-static-luma-series.md#inputs-and-setup).
Use the ILCE-6000 overlay as well. Keep the #22, #23 and #24
revisions in that setup and use these two later heads.

* [emulators #21](https://github.com/AlphaPrism-dev/emulators/pull/21)
  at `e2367dc93c09f714fe99875b3461db62fb5f6c39`
* [emulators #25](https://github.com/AlphaPrism-dev/emulators/pull/25)
  at `ef2f13ca94887c1767d86b69edc0b32a97db022d`

The binary used throughout had SHA-256
`0191d5df86059b9d7377c27f59551c08f56a613dd33d792cfecfa5aa56465d74`.
Supply the reviewed SHA-256 of your own executable. Use strictly
private directories and a new name for each run. These commands
run from the research root. The first hold is 23 host seconds.
The next four are 19 seconds each, followed by the progress check.
The wait after each stop is 28 seconds.

```sh
record_channel_series() {
    output_name=$1
    allocator=$2
    shift 2
    python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
        --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$work/$output_name" \
        --gop-fidelity --thumbnail box8 --second on --recordings 5 --hold 23 \
        --settle 28 --zoom-nr-release on --imola-static-luma --wait-encoder \
        --cold-channel "$allocator" "$@"
}
record_channel_series nc-hd on --mode hd --hd-clock
record_channel_series nc-30 on --mode 4k30 --uhd-clock
record_channel_series nc-60 on --mode 4k24 --field-clock odd --vph-cadence
record_channel_series nc-100 on --mode 4k24-100 --field-clock even --vph-cadence
record_channel_series ncb-hd-off off --mode hd --hd-clock
record_channel_series nc-30-off off --mode 4k30 --uhd-clock
```

Use the per-clip `qemu_codec_report` command in E6400011 with
the correct driver, ring and luma digests. Both Python versions
reproduced the comparison reports and all three CSV files in
opposite order. The source images, emulated disks and raw QMP
windows remain private.
