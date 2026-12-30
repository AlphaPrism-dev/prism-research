# E6400010 — Four five-clip series with the ILCE-6400 SA1 release enabled

2026-12-27. ILCE-6400 v2.00, F01, QEMU 11.1.3. All six boots here
used the original menu and movie button. No TCG plugin, debugger,
single-step operation, guest memory write by the collector or camera
was involved.

**The first movie can be complete while its audio driver is still
closing.** With the optional SA1 release disabled, the guest created
the next channel and kept the old audio token. With the option enabled
on the same executable, the next start used a fresh token. Separate
five-clip runs at all four presets produced **20 distinct movies**,
each with a clip XML and a JPEG containing a second thumbnail.

The [run ledger](manifests/6400010-sa1-runs.csv) separates the four
series from the two HD controls. The [48 paused observations](manifests/6400010-sa1-cuts.csv)
include the attempt that never reached encoder start. The
[23 closed clips](manifests/6400010-sa1-clips.csv) include three
movies from the controls. Counts in the table below exclude them.

| Run | XAVC S menu choice | Coded pictures in file order | Stereo frames at 48 kHz | MP4 bytes |
| --- | --- | ---: | ---: | ---: |
| z3-hd | HD 60p 50M | 180, 180, 180, 180, 150 | 696,696 | 100,688,375 |
| z3-30 | 4K 30p 100M | 90, 75, 75, 90, 60 | 624,624 | 167,792,702 |
| z3-60 | 4K 24p 60M | 72, 72, 60, 72, 60 | 672,672 | 117,460,626 |
| z3-100 | 4K 24p 100M | 72, 72, 72, 60, 60 | 672,672 | 180,375,186 |
| Total | Four fresh cards | 1,932 | 2,666,664 | 566,316,889 |

## Same build, same first video, different second start

The paired tests used identical F01 inputs, program hashes, HD clock,
restart, thumbnail reduction, boot step, menu choice and MOVIE timings.
Both first clips have 150 pictures, 120,120 stereo frames and
16,782,027 bytes. Their encoded video, decoded video and embedded
thumbnail digests agree. The PCM and file digests differ. Each sound
track matches its own guest buffer. The only differences in the
first IMOLA stop reports were the virtual elapsed time (4.9713 and
4.9715 s) and the derived frame rate. The channel-1 creation, first
start and channel-2 creation records are byte-identical.

| Cut or event | z2-hd-off | z4-hd |
| --- | --- | --- |
| First recording | Driver 3/3, token 9, bank 0, signal 0 | Same |
| After first stop | Driver 4/5, token 9, bank 0, signal 2 | Driver 0/0, token 0, bank 1, signal 3 |
| Second recording attempt | Driver 4/5, token 9, bank 0, signal 2 | Driver 3/3, token 16, bank 1, signal 0 |
| After second button pair | Still 4/5 with signal 2 | Driver 0/0, token 0, bank 0, signal 3 |
| Codec events | One complete triplet and a second creation | Two complete triplets |
| Second file | Absent | 150 pictures, 120,120 stereo frames |

The disabled run returned an incomplete-file error and retained the
card and both sets of cuts. Only the first three lines of the codec
report form a complete triplet. Its fourth line and the absence of a
second material entry are part of the result. The second button pair
did not produce a new encoder start within the observation period.
Earlier runs could record several clips without this model when an
early stop allowed a different close route. This pair does not make
the model necessary for every timing.

The [application-side gate](https://github.com/AlphaPrism-dev/prism-research/pull/1666)
explains how audio completion can prevent a new start. Independent
[original CPU and scalar comparisons](https://github.com/AlphaPrism-dev/prism-research/pull/1667)
supply the operation implemented in [emulators #23](https://github.com/AlphaPrism-dev/emulators/pull/23).
The program and 16 KiB preset identity checks apply to both controls.
The modeled operation publishes the opposite bank, consumes the start
and writes 3 last when it finds the terminal request. The model
neither sends an audio close packet nor changes the file system.
Its polling rate is an assumption. Ordinary Zoom NR processing and
the physical SA1 wakeup remain open.

## What was checked

The collector reads SA1's QOM index, base, codec enable and release
property before the first button input. At the recording and end
cuts it pauses QEMU, verifies stopped status twice and saves fixed
RAM ranges. Each cut contains all three original program files,
the startup payload, the table prefix, the preset, the shared
512 bytes and control words. See the [exact ranges and checks](../../tools/research/_qemu_sa_zoom_release.py).

All 20 recordings showed audio state 2 and sequencer step 5,
driver 3/3, a pending input, mode 9, start 1 and signal 0.
The tokens were 9, 16, 23, 30 and 37 in every series. The corresponding
IMOLA channels were 1, 2, 3, 1 and 2. At every end the driver, state,
sequencer, pending input, token and start were clear. The bank changed,
signal 3 was present, the now selected cursor was unchanged and
neither cut showed an error. These two observations bound the result.
They do not count intermediate service iterations. For 24p all ten
[VPH checks](6400009-vph-24p-series.md) also observed the 9/7 pair,
release of the movie resource and a new preview handle.

An earlier 60M run (z2-60) produced five file sets. Its two samples
of the resource array disagreed by one word at +0x2c on the first
return. The word changed from 0 to 3 across separate pauses. The
strict comparison rejected the observation. The final collector
makes the two 300-byte reads in one pause and still requires exact
agreement. The z3-60 and z3-100 trials repeated the experiment from
cold boots. Earlier pilots are excluded from the table.

The independent card walk compared both FAT copies, checked cluster
bounds and ownership, and matched every file under CLIP and THMBNL
and the media index against the exported bytes. The media index and
sidecars agreed on clip ID, dimensions, duration, frame rate, codec
and links. All JPEGs decoded at 1280×720 and their Exif thumbnails at
160×120. The timeline checks used the actual sample extents, timing,
picture order and separate audio ring for every movie. Both edit-list
policies decoded the same number of pictures with identical YUV
digests. All three track endpoints agreed at the movie timescale.
No audio prefix was missing. The run, clip and cut tables reproduced
byte for byte with Python 3.15.2 and optimized 3.13.18 in reverse
run order.

The sensor and audio sources are synthetic. The codec emits neutral
video. The guest owns the menus, transitions, timing tables, muxing
and file writes. This is a finite series and does not establish
long-recording reliability or physical camera behavior.

## Inputs and setup

Use the [F01 files and virtual card](2300045-imola-gop-menu.md#inputs-and-setup)
and [combined QEMU build](6400009-vph-24p-series.md#inputs-and-setup).
Keep #21 at `98172741b6a4921d5bc54b1563c3e14dd870784d` and #22 at
`5749df0eb2af990e4f451b1792040da387c34a8b`. Also apply the SA1
device change from [#23](https://github.com/AlphaPrism-dev/emulators/pull/23)
at `438ad4adf8ccf21e9d1afd22c19f12d53a0bc54c` to the same overlay.
The common instruction-file fix is needed only once. The second
build includes the ILCE-6000 overlay as well. The ledger records the
exact executables used. Supply the reviewed digest of your own build.

Use a separate new private directory per run. These commands start
in the research root. The environment and absolute paths follow
[E6400007](6400007-movie-channel-sequence.md#inputs-and-setup).
All runs hold the first recording for 23 host seconds, later ones
for 19 and wait 28 after each stop. Scheduling can change the number
of pictures and which stop route the guest takes.

```sh
record_sa1_series() {
    output_name=$1
    count=$2
    release=$3
    shift 3
    python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
        --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$work/$output_name" \
        --gop-fidelity --thumbnail box8 --second on --recordings "$count" --hold 23 \
        --settle 28 --zoom-nr-release "$release" "$@"
}
record_sa1_series z3-hd 5 on --mode hd --hd-clock
record_sa1_series z3-30 5 on --mode 4k30 --uhd-clock
record_sa1_series z3-60 5 on --mode 4k24 --field-clock odd --vph-cadence
record_sa1_series z3-100 5 on --mode 4k24-100 --field-clock even --vph-cadence
record_sa1_series z4-hd 2 on --mode hd --hd-clock
record_sa1_series z2-hd-off 2 off --mode hd --hd-clock
```

The final command can exit nonzero. Read the receipt and keep the
combined report even then. The option `off` selects the same QMP
measurements with the model disabled. Omitting `--zoom-nr-release`
leaves the previous launcher behavior and creates no SA1 directory.

For a complete series use the [per-clip command](6400006-imola-restart.md#inputs-and-setup)
with the individual report, MP4, driver and ring SHA-256 values.
The first cut is in the output root and later ones use `second`,
`third`, `fourth` and `fifth`. For the disabled control, inspect
the four combined events, retain the original and select only the
first complete triplet for the single-file check.

A pending first close with bank 0, mode 9, start 1 and signal 2
also supplies the optional original DSP replay in E3600028.
Run that command in the [#1667 checkout](https://github.com/AlphaPrism-dev/prism-research/pull/1667)
with its dependencies and the same unmodified v2.00 extraction.
Use the separate Zoom NR manifest digest printed during acquisition.

```sh
python -m tools.research.vcdcodec_sa_zoom --sabin-dir "$dev/nflasha15_unpacked/sabin" \
    --capture "$work/z2-hd-off/zoom-nr/capture.json" --capture-sha256 "$sa1_sha"
```

For z2-hd-off the optional DSP replay returned SHA-256
`da60fd00b14debe9b8792c29c7a26d39654057b67d8e602951fad43852e85aa0`
on both extractions. Already released cuts are outside that replay's
input contract. Keep the firmware, all QMP windows, virtual cards,
images and movie payloads private.
