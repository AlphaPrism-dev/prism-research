# E6400006 — The guest checks IMOLA reset again on the next movie

2026-12-27. ILCE-6400 v2.00 WBI, original menu, synthetic sensor
and codec. The [thumbnail change](6400005-vfx-thumbnail.md) let
the firmware reacquire preview. On a subsequent Movie press it
displayed REC and allocated a new movie resource. The first IMOLA
boot had left the reset register cleared.

**The second open returned 0x10002000 before INIT.** In a matched
model experiment, holding the drained device in reset at shutdown
let the same guest release it, wait for the boot interrupt, issue INIT,
create the channel and start encoding again. The release build also
limits channel allocation across shutdowns. The [longer series](6400007-movie-channel-sequence.md)
shows why the fourth open needs a separate check.

## The original branch

The [16-boot ledger](manifests/6400006-imola-restart.csv) includes
two rows per boot, retaining the attempts with no second file.
The [observer table](manifests/6400005-movie-observers.csv) joins
the separate register and instruction traces by run. Addresses are
from the original 16,674,456-byte ORIL at 0x635c6000, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.

1. In R1 and R2 the original message handler at `0x63698984` was
   entered again with the same initial message bytes. At
   `0x63c51cb4` the state went from 0 to 1. The setup at `0x639d2848`
   ran twice. INIT at `0x639d2548` was observed only once. The second
   press reached the guest without creating a second encoder report.
2. The narrower R4 observer included the packet setup at
   `0x639d362a..0x639d3636`. The accessor at `0x639d36ae` loads
   `[r3+0x80]` with r3 = `0xf4000000`. The value in r0 at
   `0x639d36b2` and `0x639d28b0` was 1 at the first open and 0 at
   the second. Zero takes the original CBZ to `0x639d28d8`. The
   literal at `0x639d28e0` supplies 0x10002000. At `0x639b23c4`
   the return was zero, then 0x10002000. The second call skipped
   the mask setup and the store of zero at `0x639d3694`.
3. During the first close, channel command 0x10 was followed by
   core-zero command 0x11 at the common end path. The original code
   calls the acknowledgment check at `0x639d27d0` and the helper
   at `0x639d27dc`. Its store at `0x639d36e8` writes zero to
   `0xf4001004`. The subsequent status read at `0xf4001000` is
   unmodeled. The experiment leaves that read unchanged. No guest
   write of one to +0x80 was seen on this path.

| Trace | First / second VD at +0x80 | Read values | Original returns | Reset releases | Boot IRQs |
| --- | --- | --- | --- | ---: | ---: |
| R4, 4K30 | 751 / 1,177 | 1, 0 | 0, 0x10002000 | 1 | 1 |
| R4, HD60 | 695 / 1,145 | 1, 0 | 0, 0x10002000 | 1 | 1 |
| R8, 4K30 | 790 / 1,174 | 1, 1 | 0, 0 | 2 | 2 |
| R8, HD60 | 688 / 1,118 | 1, 1 | 0, 0 | 2 | 2 |

These are frame labels from `vdpre`. They measure neither execution
latency nor physical IRQ timing. The original status polling and its
simulation limits are separately described in
[E7016](7016-avcam-9r-mmio-closure-and-linked-tags.md).

## Intervention and controls

The T7, T8, R1, both R2, R3 and both R4 boots had **eight** complete
first files and no second file. In T7 and R3 there was no TCG plugin.
R2 and R3 allowed 32 additional wall seconds after the first late
sample and 38 seconds of second dwell. This still yielded one IMOLA
start per boot. These are bounded observations.

- R5 at 4K30 set only the model's reset latch after core-zero END
  and the following zero word at +0x1004, with inactive IRQ, empty
  queues and no unacknowledged results. R6 and R7 at both rates
  instead used the model's ordinary reset assertion at that point.
  R7 had no TCG plugin. Both experiments admitted the next open.
  Therefore clearing all queues is unnecessary in the observed case.
- R8 at both rates and R9 at 4K30 used the stricter opt-in sequence.
  R9 had no TCG plugin. Require a written final picture on the active
  data channel, allow matching 0x23 releases, require its 0x10 close,
  core-zero 0x11 and the observed zero word at +0x1004. An unrelated
  command cancels the partial match. Check every queue and in-flight
  flag, IRQ status and both timers. A failed drain cannot arm reset.
- The new latch does not supply BOOTED or run the next open. The
  firmware still programs the device and releases reset. The original
  QEMU boot timer raises IRQ 58 after 500 virtual microseconds. The
  read at +0x4030 consumes the boot indication. The optional migration
  subsection retains the partial shutdown state. The migration source
  and destination must use identical options.

All eight changed boots produced two readable MP4s, matching XML
and decodable thumbnails. Across both groups the 24 complete movies
contained 1,710 coded and displayed pictures. All 24 audio tracks
matched their complete occupied encoder rings. No clip was inferred
from a REC screen or an empty directory entry.

The second thumbnail alternated descriptor banks. The data used
descriptor PA `0x15ef8680`, report PA `0x15ef8b80` and source
`0x11e5d400`. Its descriptor SHA-256 was
`725ab907327e0c5909b32a4ca752974db9e9eea401ae29914381a44be538ad8d`.
The fixed output at `0x1bcbf200` and the Exif tables match. Only
the first small source was sampled. Pixel prediction is limited to
that first source. The first validation attempt rejected the second
bank against the first descriptor pin. The second bank was then
checked separately, with the original negative comparison retained.

## Inputs and setup

Use the [combined build and inputs](6400005-vfx-thumbnail.md#inputs-and-setup).
The [model revision](https://github.com/AlphaPrism-dev/emulators/tree/572cbc865e7dda666945d19c9039827ebb8a63a3)
exposes the device switch `-global cxd90045-imola.movie-restart=on`.
The collector verifies the actual property. For an independent
control, use `--second off` with a fresh directory. It preserves
the negative receipt and reports the missing file set.

```sh
out="$work/reopen"
python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
    --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$out" \
    --mode 4k30 --gop-fidelity --thumbnail box8 --uhd-clock --hold 23 --second on
python -m tools.research.qemu_codec_report "$out/C0002.jsonl" --clip "$out/C0002.MP4" \
    --timeline "$second_report_sha" "$second_clip_sha" \
    --audio-cut "$out/second/driver.bin" "$second_driver_sha" "$out/second/ring.bin" "$second_ring_sha"
```

For the first movie use `C0001.jsonl`, `C0001.MP4`, `driver.bin`
and `ring.bin` under `out`. Keep the original combined `codec.jsonl`.
Each component must be a complete create, start and stop triplet.
The reader checks the channel sequence, entire selected format,
directory entries and hashes. The 4K30 gate requires the active
resource to change from (0x37, handle 2, drive 0x1e) to (0x39, 3, 0)
and back to (0x37, 4, 0x1e). At HD60 the movie drive is 0x17. In
24p it is 4 and the handles can advance repeatedly during one clip.
The second input is only attempted after a verified newer preview
handle and release of the other resource.

T7 and T8 shared the first VFX build from E6400005. T8 had the JPEG
observer. R1 and R2 use the [lifecycle profile](manifests/6400006-lifecycle.probes).
R4–R6 and R8 use the [open and reset profile](manifests/6400006-restart.probes).
Each row gives a label, translated Thumb VA and optional dereferences
for the v7 observer, ring 0, 120,000 events maximum. Also enable
`-d unimp` to a private file. The observer ledger checks original
PC, Thumb state and per-site hit number. Its clock and buffer columns
are populated only where those sites were measured.

The first input uses the [same QMP cuts as E6400005](6400005-vfx-thumbnail.md).
Inspect 28 seconds after the first stop. For R1, T7 and T8 wait
another two seconds. R4–R9 use four. Press MOVIE, sample after 7
seconds and again after another 12. Press again, then sample at 8,
28, 47 and 66 seconds. R2 and R3 use the longer waits above. QMP
reads and the TCG observer do not change the guest records. The
remaining boundaries are actual hardware reset semantics, subsequent
allocation and the distinct 24p resource transitions.
