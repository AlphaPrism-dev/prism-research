# E6400011 — Twenty ILCE-6400 movies preserve the static luma input

2026-12-27. ILCE-6400 v2.00 in QEMU 11.1.3. Four cold boots
used the original menu and movie buttons without a TCG plugin,
debugger or single stepping.

**The decoded pictures matched the measured test scene in every
movie.** The original guest selected each mode, submitted pictures
and closed five sets of MP4, XML and JPEG files on each card. The
IMOLA model read a fixed synthetic scene through the guest's picture
descriptor. This extends the [neutral recordings](6400010-sa1-movie-series.md)
to a spatially varying luma signal with neutral chroma.

| Run | XAVC S choice | Pictures per MP4 | Stereo frames at 48 kHz | MP4 bytes |
| --- | --- | --- | ---: | ---: |
| lu2-hd | HD 60p 50M | 150, 120, 120, 150, 150 | 552,552 | 83,909,471 |
| lu4-30 | 4K 30p 100M | 75, 75, 60, 75, 75 | 576,576 | 159,403,862 |
| lu2-60 | 4K 24p 60M | 60, 60, 60, 60, 60 | 600,600 | 104,877,450 |
| lu3-100 | 4K 24p 100M | 72, 72, 72, 72, 60 | 696,696 | 184,569,578 |
| Total | Four cards | 1,698 pictures | 2,426,424 | 532,760,361 |

The [run ledger](manifests/6400011-static-luma-runs.csv) records the
executables, capture and SA1 manifests, combined reports, card and
FAT identities. The [file ledger](manifests/6400011-static-luma-clips.csv)
gives the twenty independent timeline inputs and output identities.
The [QMP observations](manifests/6400011-static-luma-cuts.csv)
give the source and decoded frame hashes, input counts, audio token,
preview handle and byte budget for each clip.

## Checks and boundaries

* Each card had five distinct material IDs. Extraction from FAT32
  agreed with the separately exported media. The checks include
  sidecar durations, thumbnails and embedded images, MP4 sample
  tables, H.264 slice order, composition offsets and elementary
  stream totals. The video samples occupied 482,718,387 bytes.
* QMP saved one complete luma plane at guest physical `0x27000000`
  while recording each movie. All HD cuts had the same hash.
  The UHD cuts gave a second hash. Independent [ARM command and
  ring comparisons](https://github.com/AlphaPrism-dev/prism-research/pull/1670)
  establish where the descriptor points and how the different
  slots hold the same pattern in separate instrumented boots.
  One plane cut alone cannot identify the selected slot.
* FFmpeg decoded 14,687,308,800 YUV420p bytes per edit policy.
  Every output frame had the expected length and SHA-256 of the
  sampled plane followed by chroma bytes of 128. The first
  presentation time was zero with edits and 1,001 ticks without
  them. The decodes agreed on every picture. The audio and video
  track lengths agreed. PCM matched every stereo frame in the
  guest audio cuts with no missing prefix.
* The first HD intra picture can exceed its 104,271-byte allowance.
  Each of the five clips had a 156,543-byte peak. The
  [timeline verifier](../../tools/research/_qemu_codec_timeline.py)
  accounts for earlier excess before checking filler in each
  subsequent unit and requires exact agreement on total and peak.
  The UHD peaks were 404,571, 297,172 and 505,714 in table order.
  Ordinary neutral runs still require the previous fixed size.
* The channel numbers were 1, 2, 3, 1, 2 on every card under this
  allocator. All twenty audio releases completed. The two 4K24
  series returned preview handles 4, 6, 8, 10, 13 and 6, 8, 11,
  14, 16 respectively. The [24p display observations](6400009-vph-24p-series.md)
  check the guest's actual transition and allow extra movie handles.
* Two independent passes using Python 3.15.2 and optimized 3.13.18
  in opposite run order reproduced the private comparison results
  and all three CSV files byte for byte.

This covers a fixed monochrome scene and synthetic audio. Spatial
luma survives the emulated path. It leaves motion, source chroma,
physical sensor timing and hardware compression unverified. The
intra-picture fallback is bounded. An input change during a
session invalidates the static reference. The model has no authority
to create a camera menu selection, firmware queue or MP4.

## Stop timing and excluded attempts

The optional `--wait-encoder` samples three fixed 32-bit words in
the virtual machine after each host hold. It requires two consecutive
paused observations with `0x0419b50c` equal to 8, `0x040d6b94` equal
to 5 and a strictly increasing positive input count at `0x0412d74c`.
It polls at most 31 times, one host second apart. Each attempt saves
the original words under `progress-*` and resumes the guest even if
a sample fails. A stalled count cannot authorize a stop input.

The 4K30 and 4K24 100M series used this option. All ten recordings
met the condition at the second observation. This shows progress
at the sampled instants. It does not isolate a cause for any earlier
failure or guarantee the next stop will succeed. Timing affects
how many pictures the firmware records.

Three other launches on these builds remain outside the totals.

* In lu2-30, the guest wrote all five movies. Independent media
  checks passed for 360 pictures and 576,576 stereo frames. On the
  third recording the Zoom NR share had signal 2. Its input and
  output position pairs at +0x1d8/+0x1dc and +0x1f0/+0x1f4
  all held `0x3e843d08`. That is 6,408 bytes beyond the nominal
  base `0x3e842400`. The release guard required the base in all
  four words and rejected the series. Capture SHA-256
  `571d780be4788d547af7c946cf74d261a4496ad82c7c8a8f37f27de0a37c178c`.
* In lu2-100, the first report ended after CREATE and START.
  The first MP4 directory entry had size zero. The display was
  still in movie mode with handle 4. No second button attempt
  was allowed. Capture SHA-256
  `49c2efad98e5f7d369ebe39f28abcd3d796f23a4d552b9908c6c3d26adcfe345`.
* In lu3-30 the host timed out after the first 75-picture stop
  report. The collector did not produce a final capture manifest.
  Codec report SHA-256
  `5df732fef443987bf004d6414a96c4b770ffac6cd6d807e38a871087e500c400`.
  A stop report alone cannot verify a closed file.

## Inputs and setup

Follow the [F01 and SA1 build](6400010-sa1-movie-series.md#inputs-and-setup)
with the exact earlier revisions listed there. Include the
[CCNR movie stripes](https://github.com/AlphaPrism-dev/emulators/pull/24)
at `09cf6eacd95498fa6322508feb3971fd0f280dbe` and
[static luma](https://github.com/AlphaPrism-dev/emulators/pull/25)
at `e8edae9ff93c77ca026073fb830ba27c5fa1dd7d` in the same tree. The 100M 24p build
also includes the ILCE-6000 overlay. Review the system binary and
supply its digest. Use a new private output directory per boot.
The options enable simulated devices explicitly. No physical camera
or storage device is involved.

```sh
record_luma_series() {
    output_name=$1
    shift
    python -m tools.research.qemu_gop_capture --updater "$updater" --data-dir "$work/data" \
        --qemu-dir "$A6400_QEMU_DIR" --system-sha256 "$system_sha" --out "$work/$output_name" \
        --gop-fidelity --thumbnail box8 --second on --recordings 5 --hold 23 \
        --settle 28 --zoom-nr-release on --imola-static-luma "$@"
}
record_luma_series lu2-hd --mode hd --hd-clock
record_luma_series lu4-30 --mode 4k30 --uhd-clock --wait-encoder
record_luma_series lu2-60 --mode 4k24 --field-clock odd --vph-cadence
record_luma_series lu3-100 --mode 4k24-100 --field-clock even --vph-cadence --wait-encoder
```

Retain the complete capture directory privately. For each clip,
use the matching digests from the acquisition, FFmpeg and ffprobe
on PATH. The first clip uses the output root for `cut`. Later ones
use `second`, `third`, `fourth` or `fifth` under that root.

```sh
out="$work/lu2-hd"
cut="$out/second"
python -m tools.research.qemu_codec_report "$out/C0002.jsonl" --clip "$out/C0002.MP4" \
    --timeline "$report_sha" "$clip_sha" \
    --audio-cut "$cut/driver.bin" "$driver_sha" "$cut/ring.bin" "$ring_sha" \
    --luma-cut "$cut/luma.bin" "$plane_sha"
```

Both capture properties must read back as Boolean true before the
first button input. `--luma-cut` requires a static encoder report,
a pinned plane of the exact size and a matching full decode.
Omitting the new flags preserves the earlier capture policy.
