# E3600028 — SA1 Zoom NR stop requests and the audio ring

2026-12-27 · ILCE-6400 v2.00 · vcdcodec C9R · verified offline

**The controller in `sa_zoom_nr.bin` writes 3 to shared word +0x1f8 at
`0x5de00c6a`.** Both 1 and 2 reach this store after producer validation.
Only 2 calls the extra routine at `0x5de00c94` in the enabled cases.
Five retained requests with 377,912 to 592,544 bytes between the input
pointers reached the store with **no PCM memory mapped**. A second
request on the same pair of processors used the opposite slot. The
normal processing control read and wrote the ring.

These are executions of stock audio code with explicit address views,
input data and WAIT scheduling. The retained memory contains the request
2. The store of 3 occurred in the offline replay. Hardware interrupts,
DMA completion, physical camera behavior and a working noise reduction
pipeline remain open. The C9R container stays `DECOMPILED`.

## Inputs and setup

Run [the verifier](../../tools/research/vcdcodec_sa_zoom.py) from the
repository root. It uses [the ZIMA interpreter](../../tools/research/zima_dsp_isa.py)
from [E3600004](3600004-vcdcodec-zima-sabin-dsp-isa-and-replay.md).
For a fresh extraction use
`python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe`.

| Stock file under `nflasha15_unpacked/sabin` | Bytes | SHA-256 |
| --- | ---: | --- |
| `sa_zoom_nr.bin` | 94,212 | `0fb1cba28f5b84e366ebf8fefa7bf9e6991cad71f0db290042c9b8b3fd61b735` |
| `sa_zima_startup_minna1.bin` | 3,204 | `05799cab8f2c231d267bfb8bfa4d46da0146f5b4363bf9caeb48da0ba512601c` |
| `sa_integenc.bin` (HD first slot) | 380,804 | `be96d41105adf2e6eec8fcb61c0e6422e55ba634b1514918f0e5552bb36a6f67` |
| `sa_bd_lpcmenc.bin` (only with `--lpcm-first`) | 65,284 | `e57fa76b48843790ca90ab2c4beed12d46dad877c18f3f83031a19ca4f28a450` |

```sh
set -e
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
out=$(mktemp -d)
python -m tools.research.vcdcodec_sa_zoom \
  --sabin-dir "$dev/nflasha15_unpacked/sabin" > "$out/zoom.json"
python - "$out/zoom.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != "e423581ce6097b1f284c77ab3581e415f984b627901af2b84a56e43d41d2b4b5":
    raise SystemExit("SA1 receipt differs")
PY
python -m unittest tests.test_vcdcodec_sa_zoom -q
```

The stock-only run uses a constructed share with mode `0x28` and no
calibration buffer. It covers the store, selector, range checks, shared
worker command 1, repeated starts and PCM controls. The 16,996-byte
receipt was identical on two extractions, Python 3.15.2 and optimized
3.13.18 (`-O`). [Hermetic tests](../../tests/test_vcdcodec_sa_zoom.py)
use constructed records and instruction units.

### Optional retained inputs

The additional comparison uses an existing `capture.json` and its
`c1c-<lowercase hex PA>.bin` files. Supply the manifest path and the
corresponding digest below. The verifier checks the manifest, then each
selected window against `samples[tag=c1c].hashes`. It never requests a
new capture. The retained files are private and absent from the repository.

```sh
python -m tools.research.vcdcodec_sa_zoom \
  --sabin-dir "$dev/nflasha15_unpacked/sabin" \
  --capture "$manifest" --capture-sha256 "$digest"
```

| Checkpoint | Producer distance | Manifest SHA-256 | Default report SHA-256 |
| --- | ---: | --- | --- |
| m44-control | 0x5c438 | `4c0b69f9abbdfaf4450a159967137ed4199247da7ae8dec9ffbda8c193a4b8b4` | `e580a707e0760d41003132daea49ff9a28f4dbb306a9f03d105367788bc391c8` |
| m44-hd | 0x602d4 | `f7107fcfd067673e41b74c92fc8cc7db0bb9c5e2f11b3ccddbddd9b6cb272779` | `4897aeb89fc0dec6afb071d20c02544ce2af0c7b03a97975f887b145d420dd4b` |
| m49-hd | 0x8bf68 | `dac9921fa42ead478e8f5920b3b4ad0d4844a7eb0173b260cbbb1ea2af08d7dd` | `4384a5b79bcdc60ea3a0c3232c939791630516fc8e51b4a3f98b04cbf6d03b7b` |
| m51-control | 0x73b48 | `9a73e4f656ff5a330588d4c82cc47ad3b702d7ee315bd442786e7b8636fecfb1` | `8ba2d65f6e230cab1bd1fe405ac51357e3f3d6c53165568c3680f8a8189e69b9` |
| m51-hd | 0x90aa0 | `28142a474a0782ba95e22a167006dcd17aa8c049379658a68009e7ab90b936e0` | `82091b686d311ec3368e1343b2276b7fe9881d929dfe2dd9c2149c5604272cbf` |

The `stop` case uses the captured 512-byte share at `0x3e978400`, the
16 KiB block at `0x3e974400` and the loader table at `0x23fe8180` unchanged.
The parameter block SHA-256 was
`7c0863a9acb35523c9574763096e140d8f1ecea3180cf9ce02ba81c3c79de913`
in all five runs. The other cases vary named fields on private copies.

## 1. Two programs in one Zoom NR sub-image

The [C9R entry](../vcdcodec-map/shards/C9R_residue.json) records the
scalar code in the first compact DMA segment. That code waits for
commands at `0xc5c`. It does not contain the controller's stop loop.

The sub-image starts at file +0x200. Its core mask is 5. The entry
words at sub-image +0x40 and +0x44 are 0 and `0x5de00000`. The start
and inclusive end at +0x30/+0x34 select +0x280 through +0x1027f.
This gives a second, 64 KiB **controller** view at file +0x480. The
first compact segment starts at file +0x10480 and supplies the **worker**
at address 0. For the other two compact segments the verifier uses
four times the destination field, giving `0x5800` and `0x9800`. The
worker references the coefficient table at `0x5800` and sets up its
command pointers at `0x9b10..0x9b24`.

**Loader replay.** All 2,692 bytes at `0x23fea200` match
Minna1 from file +0x200. Starting at that address reaches `0x5ff00000`.
The original code reads register `0x481d0` and programs the 56-byte
view at `0x5ff10000`. It reads table words +0x2c and +0x30, respectively
`0xfe000200` and `0xfe2cb880`. With the integrated encoder sub-image at
`0x7ff20000` and the Zoom NR sub-image at `0x5ff20000`, the first sets
entry `0x48104` to `0x5fe00000`. The second sets `0x48108` to zero,
programs `0x49d00` for `0x5de00000..0x5de0ffff` with source
`0xbe2cbb00` and jumps there from `0x5ff2020c`. The two executed audio
programs are the Zoom NR controller and its worker. No encoder routine
of the first slot was invoked.

**Identity checks.** In m44 the two 96 KiB samples beginning
at `0x3e000200` and `0x3e2cb880` are entirely zero. Masking the table
words to 30 bits did not locate either image. In isolation, the original
address helper `0x5de01f04` maps both `0xa02cb880` and `0xa32cb880` to
`0xfe2cb880`. This does not establish that the loader uses that helper.
The three retained m49-hd 128-byte headers matched the integrated
encoder, Zoom NR and Minna1. This was a lead for the full comparison.

At m51-control and m51-hd the complete files at `0xfe000000`,
`0xfe2cb680` and `0x23fea000` matched all three updater pins, respectively.
The verifier checks each complete c1c file both against the manifest and
against its independent stock digest. Adding 0x200 to the first two
origins gives the two loader tokens exactly. This establishes image
identity for those HD samples. Their presence does not establish that
the DSP had executed them.

The initial LPCM assumption is retained as a control with `--lpcm-first`.
The first mapped end at `0x49d18` changes from `0x5fe5cc7f` to
`0x5fe0fbff` and the payload address from `0x5ff7cd00` to `0x5ff2fc80`.
Across all five samples the Zoom NR stop paths and the case results
were identical. A successful stop alone cannot identify the first file.

## 2. Establishing shared state

The caller supplies the table and share addresses as DSP inputs
`0x481d0` and `0x481c0`. These register-to-address associations are
fixtures. The original controller reads `0x481c0` at `0x5de0031e`,
passes size 0x200 and index 2 to `0x5de01a5c`, and programs entry
`0x49f20`. Its words are (1, 0x5e020000, 0x5e0201ff, 0x3e978400).
The code ORs in 0x20000000 and stores the resulting share pointer
`0x7e020000` at `0x5de02038`. The control loop waits at `0x5de003ec`.

All offsets in the following controller paths are relative to
`0x5de00000`. The worker uses addresses relative to zero.

1. On a scheduled iteration, +0x22c toggles the word at +0x1fe8.
   +0xbf2 publishes the new index to share +0x1cc. With the active
   word at +0x1fe4 clear, +0xc0a reads share +0x1c8. Input 0 stays
   idle. Input 2 sets bit 0 of share +0x1fc. Input **1** sets active,
   clears share +0x1c8 at +0xc22 and starts setup.
2. +0x98c takes two base/capacity pairs from share +0x1d0/+0x1d4 and
   +0x1e8/+0x1ec. Both are (0x3e842400, 0x10e000). The guest programs
   windows at `0x49ec0` and `0x49ed0` with starts 0x5b000000 and
   0x5c000000. On the initial toggle to 1 the setup reads +0x1dc,
   +0x1e4 and +0x1f4. The iteration later samples the opposite slot.
   Moving each of the six position words individually to the exclusive
   end produced setup result 0x200000 only for those three offsets,
   sampled at +0x19ca. A separate second ring at 0x3c842400 with
   length 0x8000 and a valid cursor still allowed the stop.
3. +0x1924 initializes the command area. The controller writes pending
   value 1 at `0x16004`, a command to `0x16000` and 4 to both
   `0x48218` and `0x48208`.
   The worker starts at 0, waits at 0xc5c, reads the command at 0xc66
   or 0xc8a and dispatches through the byte table at 0xcd4. For each
   request below the original worker writes zero at `0x16004`, writes
   1 to `0x48218` and `0x48208` and waits again at 0xc80. The caller
   switches processors at these waits and supplies no reply.
4. Captured mode 9 selects the pointer at share +4. The guest programs
   `0x49f30` for `0x5e030000..0x5e033fff` with source 0x3e974400.
   The parameter header selects submode 1. +0xd70 copies 0x1058 bytes
   from parameter +8 to `0x16800`. Commands 3 and 2 follow command 1.
   The three worker result stores are 0xc04, 0xbb4 and 0xbdc. The
   controller reads the first result at +0x197e without branching on
   it. Later checks at +0xdc0 and +0x18a8 test the other two results.
   This distinguishes the observed exchange from a claim that every
   zero result is a necessary condition.

A first combined run mistakenly gave the loader and worker separate
storage for the final 88 bytes at `0x17800..0x17857`. The controller
retried command 3 and set 0x400 at share +0x18c. The current runs share
one region across both processors, reject overlapping regions per CPU
and compare the complete worker copy against the input. The original
mode-9 replay now reports zero at +0x18c on both extractions.

## 3. What conditions the store of 3?

+0x147c samples producer slot `share + 0x1e0 + 4 * (new_index ^ 1)`
and copies share +0x1f8 at +0x14b4 into a local record. +0x434
validates the selected producer against the half-open input ring.
The stop word is sampled **before** this check, then dispatched
**after** a successful return. +0xc50 reads the saved request.

| Input +0x1f8 | Observed branch with valid producer and enabled processing |
| ---: | --- |
| 0 | +0x1b0 handles PCM. No store of 3. |
| 1 | +0x2cc calls +0x198 directly. |
| 2 | +0x2d4 selects +0x2c0. With processing enabled, +0x2ca calls +0xc94 before +0x198. |
| 3 or 4 | +0xc86 sets bit 1 at +0x1fc. No store to +0x1f8, even when its initial value is already 3. |

+0x19e loads 3 into r4. +0x1a0 clears active. +0x1a6 jumps to +0xc60,
which loads the bound share pointer and adds 0x1bc. The store at
**+0xc6a** writes r4 at displacement 60, or **share +0x1f8**. In the
five unchanged stop cases the controller executed 7,368 instructions,
the worker 30,543. No ring data was available to either processor.
All six shared position words and both base/capacity pairs were unchanged.

### Complete share delta and repeated start

The verifier reconciles the ordered stores with all 512 bytes before
and after every iteration. Each `share_stores` entry contains the PC,
offset, old and new word, and number of completed worker exchanges.
There were exactly three aligned 32-bit stores on the first stop and
again after re-arming, with only three bytes differing each time.

| PC | Offset | First request | Second request | Worker exchanges already complete |
| --- | --- | --- | --- | --- |
| `0x5de00bf2` | +0x1cc | 0 → 1 | 1 → 0 | 0 |
| `0x5de00c22` | +0x1c8 | 1 → 0 | 1 → 0 | 0 |
| `0x5de00c6a` | +0x1f8 | 2 → 3 | 2 → 3 | 3 in captured mode 9 |

After the first stop the caller supplies start 1, advances +0x1e4 to
base +0x8800 and supplies request 2. Both processors retain their
state. The controller selects +0x1e4, issues 1, 3 and 2 again and the
worker reads all three at 0xc8a. Setting +0x1e4 to the end instead
gives the same first two stores and exchanges, then +0x1fc gains
0x200000 and +0x1f8 remains 2.

In another restart, request 0 and +0x1e4 at base +2048 select the
alternate lane for normal processing. +0x1dc advances by 2048 and
+0x1f4 by 1024. A subsequent stop while active selects +0x1e0 and
only writes +0x1cc (0 → 1) and +0x1f8 (2 → 3), without new worker
commands. The second and subsequent requests are controlled inputs
to the offline replay. The retained files are unchanged.

**Why internal state matters.** Start a fresh pair with exactly the same
512 bytes as a running pair immediately before its next iteration.
For (start, published index, request) = (1, 1, 2), the fresh controller
writes 1 over the existing 1 at +0x1cc and selects +0x1e0. The retained
controller writes 0 and selects +0x1e4. Both acknowledge. After the
2048-byte PCM control, the identical (0, 1, 2) share also gives different
results. The active controller acknowledges. The fresh one only writes
1 over 1 and leaves 2 pending. The share alone does not determine the
next action. The index and active flag are separate controller state.

### Distinguishing controls

- The extra procedure for 2 exits early with bit 4 of mode 9 clear.
  Changing only share +0x1c4 to 0x19 adds commands **4, 5 and 6**
  and 1,046 word stores back to the parameter block starting at +8.
  The final parameter bytes matched the original in this case. With
  request 1, setting the same bit adds no commands or writeback.
- An empty ring and a producer one byte below the end both allowed
  the store. A producer below the base or exactly at the end left
  request 2 pending and ORed 0x200000 into +0x1fc. In the exact-end
  case the next tick toggled +0x1cc to zero, used the valid +0x1e4
  slot and wrote 3 with the previous diagnostic still set. There was
  no new command or host edit between these ticks.
- A separate request-0 control followed by a caller
  request 2 used +0x1e4 on the second tick. It wrote 3 without further
  PCM reads, PCM writes or worker commands.

## 4. Positive processing control and limits

The request-0 tests use interleaved pairs of distinct 16-bit counters.
For these tests only, translation slots 1 through 11 are inactive. With
the interpreter's full-word register readback, +0x1ec4 selects the first
matching ring view. Both directions access the same synthetic PCM storage
at `0x9b000000`. The mechanism for physical address translation is open.

| Producer distance | Bytes read | Bytes written | +0x1d8 advance | +0x1f0 advance |
| ---: | ---: | ---: | ---: | ---: |
| 2,047 | 0 | 0 | 0 | 0 |
| 2,048 | 2,048 | 1,024 | 2,048 | 1,024 |
| 6,144 | 5,120 | 5,120 | 6,144 | 5,120 |

+0x16bc measures availability in units of 1024. The middle case reads
512 stereo pairs and writes the first 256. In the last case the controller
skips the first 1024 input bytes, clears 1024 output bytes and then writes
4096 bytes from input offset 1024. The verifier checks addresses and
values for every transferred word. These inputs have share +0x194 = 5.
The results give no noise reduction quality or latency measurement.

The six loader WAITs, worker dispatch and control ticks are scheduled
boundaries. Original stores and register reads execute in the existing
interpreter. The caller supplies reset masks, an identity view for the
startup bytes, no optional descriptor pointer at `0x481c4`, and a nonzero
`0x48170` for the whole bounded read loop over the supplied program view.
The independent missing-input probes report the first unbound reads
of `0x481c0`, `0x481d0`, `0x481c4`, `0x48100` and `0x48170`.
Without the parameter window mode 9 reached +0x184e and left request 2
unchanged. A 256-byte prefix alone reached +0x1e58 and needed byte 256.

A second pass using the interpreter directly without the instruction
and word observers matched the final registers, steps, MMIO records and
all mapped bytes for 14 stock-only and 16 cases per retained share.
These checks establish CPU behavior under the stated inputs. The DSP
mailbox wiring, additional descriptor source, actual wake sequence,
other recording modes and PE execution remain unverified.
