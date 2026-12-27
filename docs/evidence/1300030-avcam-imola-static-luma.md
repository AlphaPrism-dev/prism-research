# E1300030 — Match the ILCE-6400 picture input to decoded MP4 luma

2026-12-27. ILCE-6400 v2.00 in QEMU 11.1.3. Four instrumented
cold boots with original ARM firmware and an opt-in static test scene.

**Every visible luma sample in all 330 decoded pictures matched
the input plane.** All chroma samples were 128. This extends
[the CCNR comparison](1300029-avcam-ccnr-movie-stripes.md), where
the corrected 4K scene in memory still gave neutral video.
[The new IMOLA option](https://github.com/AlphaPrism-dev/emulators/pull/25)
reads the image selected by the original picture command.

The [four-run ledger](manifests/1300030-static-luma-runs.tsv)
pins the command stream, feedback, movie, input scene, decoded frame
and independent replay report. The counts below refer to one
decode policy. Each movie was decoded with the edit list in effect
and with the list ignored.

| Run | XAVC S mode | Pictures | Matched MP4 video bytes | Decoded YUV420p bytes |
| --- | --- | ---: | ---: | ---: |
| m71-hd | HD 60p 50M | 150 | 15,639,537 | 466,560,000 |
| m71-30 | 4K 30p 100M | 60 | 24,273,758 | 746,496,000 |
| m71-60 | 4K 24p 60M | 60 | 17,829,747 | 746,496,000 |
| m71-100 | 4K 24p 100M | 60 | 30,342,267 | 746,496,000 |
| Total | Four independent cards | 330 | 88,085,309 | 2,706,048,000 |

## Three independent comparisons

1. **Command and source.** [E1300028](1300028-avcam-imola-picture.md)
   checks the 32-node list, the image operand in the 524-byte parameter
   and the copy at the first OPA address. The six UHD or ten HD slots
   all held the same static test pattern at the recording checkpoint.
   The first selected bases were `0x271fa400`, `0x287bb000`,
   `0x2978d000` and `0x277e9000` in table order. For each picture,
   the model reads the channel's block pointer at command +0x10,
   then the plane address at block +0. The stale bytes at +0x0d..0x0f
   never select the plane. The model checks each input against the
   first published scene, even for inter pictures.
2. **Response and file.** The original ARM callback returned 3,646
   blocks including the start reservations. The second reported ranges
   matched the MP4 samples byte for byte. The other 2,761 bytes were
   SPS/PPS pairs or delimiters. There were 19 nested descriptor
   updates. Neither clocking nor the asynchronous device response is
   implemented by the CPU replay. It uses actual emulated responses.
3. **Decoded samples.** The [file and QMP check](../../tools/research/_avcam_imola_media.py)
   constructs the expected frame from a measured luma plane and two
   neutral chroma planes. It compares all FFmpeg frame hashes and
   both timestamp origins. A separate streaming raw-video comparison
   checked the bytes directly under both policies. The independent
   [timeline and audio audit](https://github.com/AlphaPrism-dev/prism-research/pull/1660)
   also matched all 456,456 stereo frames against the original guest
   audio buffers.

The complete HD YUV420p frame had SHA-256
`9e33ae3ed78ce7a21cc82d9e35c820000884a83f5fbd6ffad469f2bfcbd9f4b6`.
All three UHD modes gave
`5ed26287be01c9fc03d682aaf30769e54383983d9585debc7ed1c248e2a62a9c`.
These are hashes of decoded pictures. The plane hashes in E1300029
cover luma only.

## Where the extra intra bytes went

The model uses vertical or horizontal prediction only where all
samples agree with the available edge inside the slice. Other blocks
use I_PCM. It disables deblocking for this experiment and repeats
the last visible HD line through the eight coded padding rows.
The static reference permits the existing skipped inter pictures.

In HD the nominal budget was 104,271 bytes per access unit. The
first picture used 156,542 bytes. The next used 52,000. These sum
to exactly twice the budget. The maximum was 156,543 at pictures
60 and 120, followed by 51,999 each time. The non-IDR intra pictures
at 30 and 90 used 156,306 each, followed by 52,236. The 150 units
totaled 15,640,650 bytes. All three UHD runs fit within the nominal
budget on every picture. The adjustment changes the filler size.
It does not discard any recorded source samples.

An independent qtest put different scenes at two valid locations,
selected the second by moving the descriptor and set the unused word
to the first block address. FFmpeg returned the selected scene,
including the changed bottom-right pixel. Another qtest changed one
pixel after the first command. The device refused to advance or
publish a replacement result for the changed scene. A new start
accepted it.

## Limits and retained exceptions

The earlier m70 controls used a development build before the added
pitch and timing checks. All four passed the frame comparison. The
table uses new boots on the builds with the checks enabled. The two
24p runs again have a post-close discontinuity. In m71-60 the last
release was line 11,103 and the next exception was line 11,175
(expected index 1, observed 2). In m71-100 these were lines 11,397
and 11,473 (expected 4, observed 5). Neither exception occurred
during the recording.

This is a fixed, synthetic, monochrome scene. It demonstrates
address selection and test-image preservation under the optional
HLE. Motion, source chroma, arbitrary camera pictures, bit depth,
physical codec execution and native 3:2 capability remain open.
The MIPS comparison in [the VBB study](https://github.com/AlphaPrism-dev/prism-research/pull/1648)
is a separate result.

## Inputs and setup

Use the [authenticated updater and P62 inputs](1300028-avcam-imola-picture.md#inputs-and-setup)
and [CCNR setup](1300029-avcam-ccnr-movie-stripes.md#inputs-and-setup).
The system builds include [emulators #25](https://github.com/AlphaPrism-dev/emulators/pull/25)
at `e8edae9ff93c77ca026073fb830ba27c5fa1dd7d`. The two 24p builds also include
the ILCE-6000 overlay. Enable `imola-static-luma=on`,
`ccnr-movie-stripes=on`, the codec HLE, codec limits and GOP
fidelity on the ILCE-6400 profile. Record `requested_luma` as
integer 1 and read `imola-static-luma` on `/machine` into the Boolean
`imola_static_luma`. Keep the two register banks, device flags,
profile, single-clip media and per-cut files as in E1300029.
Use FFmpeg with H.264 decoding and the framehash muxer on PATH.

```sh
python -m tools.research.avcam_imola_picture --dev "$dev" \
    --capture "$work/m71-hd/capture.json" --capture-sha256 ff8b56b273fe19284a094b83039204ac889ce7e0b786fd881b707eaf2a4ad018 \
    --ccnr-movie-stripes on --imola-static-luma
PRISM_IMOLA_DEV="$dev" PRISM_LUMA_CAPTURES="$work" \
    python -m unittest -v tests.test_avcam_imola_picture
```

The verification used 57,501 trace records and 1,038 original
ARM windows per pass. The four reports matched across both extractions,
Python 3.15.2 and optimized 3.13.18 in opposite orders. No menu,
firmware, frame or movie bytes are distributed here.
