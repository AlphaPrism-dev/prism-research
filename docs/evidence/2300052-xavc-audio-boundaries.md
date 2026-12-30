# E2300052 — Predicting PCM chunk boundaries in 477 virtual XAVC S movies

2026-12-27 UTC · ILCE-6400 v2.00 · 24000/1001, 30000/1001 and 60000/1001 progressive

**One integer rule matches all 863 interior audio boundaries and
all 477 final sample counts.** The inputs are the video time scale
and picture count. The [ledger](manifests/2300052-xavc-chunks.csv)
lets anyone compare the rule with four alternatives without a
firmware image, movie or emulator.

## The rule

Let `F` be the video media time scale, one of 24000, 30000 or 60000.
Each picture lasts 1001 ticks. Let `G = F / 1000`. Video and timed
metadata chunks hold G pictures, except for a possible final half
group. These recordings all end on whole GOPs of G/2 pictures.
Count boundaries from one and use integer division throughout.

```python
step = (G - 1) * 1001 * 90000 // F
interior_end = k * step * 48000 // 90000
final_end = pictures * 1001 * 48000 // F
```

The result is the exclusive end in stereo frames. Subtract the
previous end to get one `stsc` size. Use the final rule even when
the last video chunk is full. A one-chunk movie has no interior
comparison.

The order of operations follows a lead from the [original quota
replays](2300051-xavc-audio-carry.md). At 24p the nonfinal target
advanced by 86,336 ticks. The earlier audio prefix and its clock
counterpart carried forward separately. Here the step is fixed once
per mode and the projection uses the cumulative position. This is
a measured file-level model. Only the 24p 60M subset has the direct
instruction evidence in E2300051. The underlying timing source for
every other rate is still open.

| Menu | Nonempty MP4s | Pictures | Stereo frames | Interior ends | 90 kHz step |
| --- | ---: | ---: | ---: | ---: | ---: |
| HD 60p 50M | 205 | 28,620 | 22,918,896 | 336 | 88,588 |
| UHD 30p 100M | 98 | 7,140 | 11,435,424 | 171 | 87,087 |
| UHD 24p 60M | 105 | 6,912 | 13,837,824 | 212 | 86,336 |
| UHD 24p 100M | 69 | 4,644 | 9,297,288 | 144 | 86,336 |
| Total | 477 | 47,316 | 57,489,432 | 863 | |

**A discriminating file.** The fourth movie in m53-30 has 105
pictures split 30, 30, 30 and 15. Its stereo chunks are 46,446,
46,446, **46,447** and 28,829. Repeating the first size would
move the third boundary by one stereo frame. This was the only
30p clip long enough to expose that difference. Both 24p presets
use the same rule across the tested durations.

## Competing hypotheses

Every comparison uses the same complete set of 863 interior
positions. The last sample count is held out of this comparison
because all hypotheses can use the separate STOP rule.

| Calculation at boundary k | Wrong positions | Movies affected |
| --- | ---: | ---: |
| Truncate one 90 kHz step, accumulate, then convert | 0 | 0 |
| Multiply the first projected audio length by k | 326 | 302 |
| Convert k × (G − 1) pictures directly to audio | 692 | 367 |
| Accumulate k × (G − 1) pictures before truncating to ticks | 147 | 146 |
| Use k full video groups before converting to audio | 863 | 462 |

Fifteen one-chunk movies contribute only endpoints. There are
1,340 audio chunks in total. The [tests](../../tests/test_libmpr_xavc_audio_carry.py)
also reject a shifted interior sample with a compensating change
in another chunk, even when the file total is correct.

## Independent file and packet checks

The cohort consists of 230 retained virtual capture receipts with
explicit movie entries. Of 601 listed paths, 116 have no exported
entry and eight refer to empty files. Those rows remain in the
ledger and do not enter the fit. Some requested repetitions were
never attempted. These counts cannot establish a completion rate.
The 477 nonempty movies come from 224 directories and have distinct
file digests, but only 41 distinct compressed video payloads. They
are repeated synthetic inputs. They include the E2300051 movies
and overlap other recording studies.

The private check ties every retained MP4 to its capture digest
and its indexed CREATE, START and final-picture report. Each START
uses M = 3 and the reordered GOP policy. For each file, the
[reader](../../tools/research/libmpr_xavc_audio_carry.py) expands
the actual `stsc` runs over `stco` entries. It checks `stsz`, `stts`,
the media and track durations, audio rate and timed metadata
grouping before calculating expected audio sizes.

A second pass with FFprobe 9.0.2 reconstructed chunks using only
the gaps between physical PCM packet extents. All 477 layouts
agreed under both edit policies. Packet PTS values were contiguous
from zero and all sample counts matched the MP4 tables.

**Duration diagnostic.** With edits enabled, audio `duration_ts`
matched the sample count on every file. With `-ignore_editlist 1`,
it exceeded that count by 2,402 ticks on 201 HD movies, 4,805 on
all 98 UHD 30p movies and 6,006 on all 174 UHD 24p movies. The
four 30-picture HD movies still had zero difference. Treat this
as an observation of that host tool version. It supplies no
evidence of extra PCM samples. Check packet sizes, the last packet
endpoint and the native sample tables before attributing an
apparent mismatch to a camera clock.

## Inputs and setup

Run from the repository root with Python 3.11 or newer. The first
command needs only the public table, project modules and standard
library. A clean-environment check caught a transitive Capstone import
from the separate E2300051 replay. That import now occurs only when
calling the original-code helpers. The unit test suite still uses
the project dependencies. The single
movie command accepts a local file from the same declared profiles.
It exits with status 1 when observed and predicted chunks differ.
The scope excludes the older non-reordered codec configuration and
the unmatched clocks described in the [earlier timing study](https://github.com/AlphaPrism-dev/prism-research/blob/109c69d0c98020083937918b5fecaa85688f9684/docs/evidence/2300044-ilce6400-movie-track-clocks.md).

```sh
python -S -m tools.research.libmpr_xavc_audio_carry --boundaries
python -m tools.research.libmpr_xavc_audio_carry --movie "$movie"
python -m unittest -q tests.test_libmpr_xavc_audio_carry
```

The following commands require the named private capture directories
with `capture.json`, `codec.jsonl` and exported MP4s. The packet
check additionally needs `ffprobe` on PATH. The optional switches
keep table-only results distinct from a replay of archived files.

```sh
python -m tools.research.libmpr_xavc_audio_carry --boundaries --root "$work"
python -O -m tools.research.libmpr_xavc_audio_carry --boundaries --root "$work" --reverse --ffprobe
```

Forward Python 3.15.2 and reverse optimized 3.13.18 produced the
following report identities. The packet summary includes the
observed host duration differences, so its digest is version-specific.

| Check | SHA-256 |
| --- | --- |
| Public ledger | `f7e9942908376e73f067eb0edafcaef7647d4c0763588fa9bc983b3313eaac62` |
| Archived files | `1e095c05d225703900a538a800853ba40c91d7cf7b1ce585dfdbf618c9aabfea` |
| Archived files and packet grouping | `dc63e937357050a606422ecf88249bf6af0b6239d7bf1b9203a9a1217b326b3c` |
