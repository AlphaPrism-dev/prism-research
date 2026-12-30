# E2300051 — How XAVC S splits an audio unit across two MP4 chunks

2026-12-27 UTC · ILCE-6400 v2.00 · UHD 24000/1001 60M · original updater code, modeled codec and virtual storage

**The audio reader can legitimately trail the end of a stored chunk
by 1,405 stereo frames.** A second readiness check counts those
frames again when asking how many bytes the current list must hold.
The next file chunk excludes them. This accounts for a temporary
rejection with 31 whole descriptors and an exact match at the end.
The two tests of readiness use different units and different lists.

Eleven closed recordings contained 912 pictures, 41 audio chunks
and 1,825,824 stereo frames. Two controls ran without a TCG plugin.
The MP4 audio payload in each recording equals its own SA3 ring
from the first byte through the exclusive STOP position. All counts
below are from the emulated guest, with no live camera contact.

## The two decisions in one recording

P87 captured both levels on m90a-60. Trace lines count all events
from one. Addresses are Thumb ELF VAs in updater `libmpr.so`.

1. At line 1526, `0x59b8ce` had r8 = 1, 31 audio descriptors and
   184,180 bytes. The first 31 whole units supply 31 × 5,760 =
   178,560 bytes. A prefix of the next unit is also needed.
2. The call at `0x59ba4c` on line 1581 used the byte list at
   receiver +`0x368`. Its 31 length entries totalled 178,560.
   `0x59971c` returned zero at line 1613 and stored that total.
   Execution reached `0x59ba7a`, then the negative exit. The
   output word at the caller was 1.
3. At line 1694 the same request saw 34 entries totalling 195,840.
   The comparison returned 1 and reached `0x59c44e`. The first
   stored chunk contains exactly 46,045 stereo frames. The shared
   audio reader advanced by 31, leaving 1,405 frames already used
   from the next unit.
4. The next request was 184,184 + 4 × 1,405 = 189,804 bytes.
   Only 184,184 bytes went into this chunk. The previous prefix
   accounts for the difference.

| Audio call line | New bytes | Prefix in stereo frames | Required bytes | Available bytes | Return |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1581 | 184,180 | 0 | 184,180 | 178,560 | 0 |
| 1694 | 184,180 | 0 | 184,180 | 195,840 | 1 |
| 2213 | 184,184 | 1,405 | 189,804 | 195,840 | 1 |
| 2732 | 184,184 | 1,371 | 189,668 | 195,840 | 1 |
| 3256 | 184,184 | 1,337 | 189,532 | 201,600 | 1 |
| 3786 | 184,184 | 1,303 | 189,396 | 213,120 | 1 |
| 4270 | 136,140 | 1,269 | 141,216 | 141,216 | 1 |

The final list held 24 spans of 5,760 bytes and one of 2,976.
Increasing either the new byte count by four or the prefix by
one frame, separately, reached the negative successor in the
original caller. The comparison at `0x599728` is unsigned and
accepts equality. The output count is written on either branch.
P87 also traced all seven video list sums. All seven passed,
including the one before the first audio rejection.

The [E2300047](2300047-xavc-audio-window.md) audio **info** list
at +`0x370` carries 24-byte descriptors, has capacity 80 and
controls whole-record release. The **byte** list at +`0x368`
has pointer/length entries. Its list header had 1,537 at +8.
The sum at `0x5996de` walks the lengths through `0x6ce6ac`.
The verifier checks both observed lists independently. Inferring
the byte-list outcome from only the descriptor count would miss
the line 1581 decision.

## Fractional units and clocks

P86 and P87 observed 25 calculations at `0x59b5e2`, including
retries. For the ordinary PCM path, the 90 kHz quantity to divide
is frame +`0x24` minus receiver +`0xf4` plus frame +`0x2c`.
The divisor at receiver +`0xec` is 2,700 ticks per 1,440-frame
unit. The quotient goes to frame +`0x38` and the remainder to
+`0x20`. The ordinary partial branch projects the remainder to
48 kHz at `0x59b84e`. The previous prefix at frame +`0x30` is
subtracted in bytes when consuming the first unit.

| Step | 90 kHz calculation | Complete units | Remainder ticks | New prefix | Frames written |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | 86,336 − 0 + 0 | 31 | 2,636 | 1,405 | 46,045 |
| 2 | 172,672 − 86,334 + 2,634 | 32 | 2,572 | 1,371 | 46,046 |
| 3 | 259,008 − 172,670 + 2,570 | 32 | 2,508 | 1,337 | 46,046 |
| 4 | 345,344 − 259,006 + 2,506 | 32 | 2,444 | 1,303 | 46,046 |
| 5 | 431,680 − 345,343 + 2,443 | 32 | 2,380 | 1,269 | 46,046 |

These are the nonfinal chunks of m90a-60. Integer conversions
matter. The first 2,636 ticks become 1,405 stereo frames by
truncation. Those frames convert back to 2,634 ticks. The commit
at `0x59c55c..0x59c578` retains the input and output prefixes at
receiver +`0x164/+0x168` and the reconverted tick count at
+`0x170`. In the next group, 32 × 1,440 − 1,405 + 1,371 = 46,046.
The five ordinary groups end 1,269 frames into a unit. The last
transfer consumes 24 × 1,440 + 744 − 1,269 = 34,035 frames.

At video end, the original type-7 path instead takes the sum
of the remaining payload lengths, subtracts the old prefix and
clears the new one. The calls at `0x59d754/0x59d778` publish
one extra descriptor on each track for the markers. Across nine
traced clips all 1,100 audio offers, including markers, matched
the reader's records byte for byte. The verifier also checked all
1,569 video reader increments. All 30 end-of-video list checks
were within the 80-entry limit. Of these, 21 found a final visible
type 5 and deferred until another attempt. Nine found type 7 and
advanced. Each of the nine closes reached the 0x4403 writer
acknowledgment, the matching 12-byte ENC_POSTPROC send and receive,
timing finalization and the 16-byte INACTIVATE handoff.

## Cross-checks and limits

| Runs | Pictures each | Stereo frames in successive MP4 chunks |
| --- | ---: | --- |
| m87a (control), m87b | 60 | 46,045 · 46,046 · 28,029 |
| m88a (control), m88b/c/d, m89a | 72 | 46,045 · 46,046 · 52,053 |
| m87c | 84 | 46,045 · 46,046 · 46,046 · 30,031 |
| m87d, m89b | 108 | 46,045 · 46,046 · 46,046 · 46,046 · 32,033 |
| m90a | 132 | 46,045 · 46,046 · 46,046 · 46,046 · 46,046 · 34,035 |

The [run ledger](manifests/2300051-audio-carry.csv) includes
the `-60` suffix and per-recording identities. Both control runs
had the same chunk layouts as their traced counterparts. The
PCM bytes may vary between restores. No cross-recording byte
equality is assumed. The actual cumulative number of stereo
frames minus the sum of released whole-unit lengths gives an
independent measurement of the prefix. This agrees with the
observed commit fields at every P86 and P87 publication.

Two earlier 72-picture tests with the same model had no closed
file at the final cut, one without an instruction plugin. See
[the earlier outcomes](https://github.com/AlphaPrism-dev/prism-research/blob/20357eb838ab654b4176bd545bab4e14d29f353a/docs/evidence/2300050-libmpr-recording-handoff.md).
They lack these list observations. Five completed 72-picture
recordings here rule out that count alone as a sufficient cause.
The short audio list in m90a recovered and the movie closed.
This work does not assign that temporary rejection to the older
empty files, or establish the outcome of any hardware recording.

## Inputs and setup

Use the updater extraction and Python dependencies from
[E2300047](2300047-xavc-audio-window.md#inputs-and-setup).
The [recording environment](https://github.com/AlphaPrism-dev/prism-research/blob/20357eb838ab654b4176bd545bab4e14d29f353a/docs/evidence/2300050-libmpr-recording-handoff.md#inputs-and-setup)
is the even-phase WBI boot, with the 24p cadence, cold channel
zero and the same opt-in codec settings. The pre-menu checkpoint
SHA-256 was `936b7937cb8a325b23c13e14c2233d4728f936699e07583b68ccdd9538ec2439`.
For each fresh FAT32 card select UHD 24p 60M. Keep the two
controls free of instruction probes and use no debugger or
single stepping.

- In the [profiles](manifests/2300051-audio-probes.tsv), the first
  number in a profile column is the probe order. Each remaining
  field is one dereference. Add `0x07019000` for `mpr` and
  `0x05bee000` for `obj` on this checkpoint. The `av` addresses
  are absolute. Use `ring=0` and `max_events=95000`.
- For m87a/b/c/d, request stop after nominal host intervals of
  22, 22, 26 and 31 seconds. For m88a/b/c/d, m89a/b and m90a,
  use half-second QMP samples of the guest input counter at
  PA `0x0412d74c` and a stop key at or above 63, 63, 65, 66,
  63, 99 and 129 respectively. Counter overshoot and the eventual
  GOP endpoint are measured separately.
- At the two post-stop pauses retain the eight-byte reader and
  writer pairs from guest PA `0x1bac0000` and `0x1bac1004`.
  Retain the first pause's 0x220-byte driver at `0x040d769c` and
  the bounded 0x480000-byte SA3 ring at `0x1d152000`. Use only
  simulated guest memory. Eject before exporting the closed MP4.
- The [replay](../../tools/research/libmpr_xavc_audio_carry.py)
  consumes archived capture and launch receipts, codec events,
  MP4s, those PA cuts and, when armed, the exact probe profiles
  and TCG logs. Fresh captures have different hashes. No
  proprietary material is included.

```sh
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.libmpr_xavc_audio_carry --tree "$dev" --root "$work" > carry.json
python -O -m tools.research.libmpr_xavc_audio_carry --tree "$dev" --root "$work" --reverse > reverse.json
cmp carry.json reverse.json && shasum -a 256 carry.json
python -m unittest -q tests.test_libmpr_xavc_audio_carry tests.test_libmpr_xavc_audio_window
```

The replay uses the original linked ARM code at `0x02000000`
and `0x06000000`. For each check it constructs a bounded list
from only the observed prefix, with slot zero as the initial
reader. It enters the arithmetic with the observed list inputs
and stops at `0x59b8ce`. The `0x59971c` and `0x59ba30` tests
use separate span fixtures. The conditional descriptor publication
and reader loops are the separate E2300047 cuts. No service is
answered and no guest decision is supplied to advance the recording.

Two independent extractions, Python 3.15.2 and optimized 3.13.18
in reverse order yielded an 8,631-byte report with SHA-256
`988a49fd574886b373aca39073e195aee883d24838e98d83479b3064a06c282b`.
The [default tests](../../tests/test_libmpr_xavc_audio_carry.py)
use constructed records and check the published manifest.
