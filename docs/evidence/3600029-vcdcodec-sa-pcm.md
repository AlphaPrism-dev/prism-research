# E3600029 — SA1 PCM timing, stereo packing and the worker boundary

2026-12-27 · ILCE-6400 v2.00 · vcdcodec C9R · verified offline

**On the tested mode-9 request-0 path, the controller retains one
1024-byte block and returns earlier stereo pairs bit for bit.** How
much the producer offers on the first transfer matters. Offering six
blocks at once caused a leading block of zeroes. Offering two blocks
then four gave the same cursor advances and preserved the first block.
In both cases a later stop left the retained block unflushed.

This continues [E3600028](3600028-vcdcodec-sa-zoom.md) with a
[separate verifier](../../tools/research/vcdcodec_sa_pcm.py). The
controller and worker execute stock instructions in the existing ZIMA
interpreters. All PCM inputs are synthetic counters or isolated
impulses. No captured PCM is read. Address views, producer timing and
WAIT scheduling are explicit inputs. These observations establish no
camera latency, noise reduction quality, DMA completion or IRQ delivery.

## Inputs and setup

Run from the repository root with the three default ILCE-6400 v2.00
audio images [pinned in E3600028](3600028-vcdcodec-sa-zoom.md#inputs-and-setup).
The first program is `sa_integenc.bin`. For a fresh extraction use
`python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe`.

```sh
set -e
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
out=$(mktemp -d)
python -m tools.research.vcdcodec_sa_pcm \
  --sabin-dir "$dev/nflasha15_unpacked/sabin" > "$out/pcm.json"
python - "$out/pcm.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != "a9ada9578ed3dcacbd01eae6d46c97ca1b9d0f17a4456b7607d1d9e5b24e2388":
    raise SystemExit("SA1 PCM receipt differs")
PY
python -m unittest tests.test_vcdcodec_sa_pcm -q
```

This 8,713-byte **stock-only control** uses mode 0x28, which initializes
the worker with command 1 without a calibration block. Mode 9 requires
the separate input below. Its ordinary scheduling and stereo results
matched the stock-only control. The worker exchanges differ.
[Hermetic tests](../../tests/test_vcdcodec_sa_pcm.py) check the comparison
logic, failed accesses, signed boundaries, circular transfers and pins.

### Mode 9 with retained metadata

Supply a private `capture.json` and its digest from the table. The tool
uses only the `c1record` checkpoint and checks each selected window against
its manifest hash. The full audio images at 0xfe000000, 0xfe2cb680 and
0x23fea000 must also match the independent updater pins. Other inputs are
the loader table at 0x23fe8180, the 512-byte share at 0x3e978400 and
the 16 KiB parameter block at 0x3e974400, SHA-256
`7c0863a9acb35523c9574763096e140d8f1ecea3180cf9ce02ba81c3c79de913`.
The original captures remain private. The tool makes no new captures.

```sh
python -m tools.research.vcdcodec_sa_pcm \
  --sabin-dir "$dev/nflasha15_unpacked/sabin" \
  --capture "$manifest" --capture-sha256 "$digest"
```

| Run | Manifest SHA-256 | Report SHA-256 |
| --- | --- | --- |
| m51-control | `9a73e4f656ff5a330588d4c82cc47ad3b702d7ee315bd442786e7b8636fecfb1` | `f1fa29a5d53fa16b0294fedfebcce9751eee11047c7eb7982226e22d0ef2676b` |
| m51-hd | `28142a474a0782ba95e22a167006dcd17aa8c049379658a68009e7ab90b936e0` | `678fe17e0d0596c78b404b176fcd476e55eef735263c93cabc46c9cc3a6e3ecd` |
| m56-100 | `09a305e34ceceb195251007a727bade1fc13c07ecc420c94cbbbc0907ee461e6` | `eb64f536d63fa6f5ac90978b8df1596f02471516cda23c10da2bf806e34c77c5` |
| m56-30 | `cf0257fb4a6c24ff9c9ffc0529ce17ae7beb287cc8a5936dc113602163b9f347` | `fc525fe7a2acef0d13f9cf0e3101f457c657d77c44d8f5139548f4cefc41aa12` |
| m56-60 | `b8d3c63cd5f640ac0c3e5c8ee65c7b12a171f183248f727193edc2a432f3a73e` | `82b6b672bd84fe4160c92c8d803e17dcfa59860a5cf1df883ee2dee2366ac54d` |
| m56-hd | `63650d5e4a2aa8f98a49f58ff58f480406cbf3cd1d93c3a50a0d013a1acb3c07` | `706c78dcff3af4116fede44e9544245aa8a953f708c7ec1a30a7b2bcb655c53a` |
| m56-off | `e1002d745043f4b2a59a2831df98cce4f04282dcc5e2b549e935550eb79f3744` | `c8b2fff358f8c6b18b64ef0d6e1153e93005ed607dd57b915ec1fe50c9dd862d` |

Two independent stock extractions gave the same eight reports on
Python 3.15.2 and optimized 3.13.18 (`-O`, opposite run order). The
earlier SA1 verifier, its receipts and the ZIMA interpreters are unchanged.

## 1. First transfer versus retained state

Controller offsets here are relative to 0x5de00000. Worker PCs are
relative to zero. A block holds 256 little-endian pairs of two
16-bit samples. +0x22c toggles the index and +0x147c samples the
opposite producer at share +0x1e0 or +0x1e4. Request 0 reaches +0x1b0.
+0x618 measures the forward distance from the input cursor modulo the
ring size. +0x16bc shifts the byte distance right by 10. Let N be that
number of whole blocks.

| State at the call | Input action | Output action |
| --- | --- | --- |
| First, N = 0 or 1 | No advance. Still waiting for two blocks. | No writes. |
| First, N = 2 through 5 | Read N blocks. | Publish the first N−1. |
| First, N > 5 | Advance past N−5 blocks and read the last five. | Write N−5 zero blocks, then four blocks from the input tail. |
| Already primed | Read N blocks. | Emit N blocks starting with the previously retained block. |

The initial flag is at `0x160ac`. It clears at +0x1678 after successful
output publication. The large first transfer uses +0x13b0 to advance
the input, +0x890 to clear the output span via the original guest memset,
and +0x1410 to publish that span. On subsequent transfers +0x16e8
through +0x1700 OR bit 2 into share +0x1fc when N is outside {3, 4}.
That diagnostic did not suppress copying. It persisted through later
in-range iterations and stop. A six-block **warm** transfer copied all
six blocks without the initial skip.

### Unchanged recording shares

The two rings in the retained shares have the same base 0x3e842400
and capacity 0x10e000. The verifier supplies one counter buffer for both.
The retained share is byte-for-byte unchanged on entry to the measured
iteration. For published index 1, an independent preceding stop request
first gives the guest its internal index 1. Only start and request are
then restored from the input. This is a controlled history. A fresh
pair with the identical share gives the alternate result in the last
column. No private ring contents are used.

| Run | Slot | Offered bytes | Input advance | Input bytes read | Output zero prefix | Output advance | Fresh pair offered |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| m51-control | 0 | 377848 | 376832 | 5120 | 371712 | 375808 | same |
| m51-hd | 0 | 429320 | 429056 | 5120 | 423936 | 428032 | same |
| m56-100 | 1 | 680128 | 679936 | 5120 | 674816 | 678912 | 3400 |
| m56-30 | 1 | 477192 | 477184 | 5120 | 472064 | 476160 | 2600 |
| m56-60 | 1 | 539444 | 538624 | 5120 | 533504 | 537600 | 3400 |
| m56-hd | 0 | 400428 | 400384 | 5120 | 395264 | 399360 | same |
| m56-off, request 2 | 0 | 403708 | 0 | 0 | 0 | 0 | same |

The six request-0 rows are **first-service controls** with large
backlogs. They do not reconstruct the number or timing of missed
iterations on a running device. The last row is a terminal control.

### Later recording attempts

The [24 recording cuts](manifests/3600029-sa-pcm-recordings.tsv)
use the six plugin-free boot receipts in
[E6400010](https://github.com/AlphaPrism-dev/prism-research/blob/30efc25033196a569bbac0f22483c38e2eae56ec/docs/evidence/6400010-sa1-movie-series.md).
Select the separate `zoom-nr/capture.json` digest in its run ledger
and one recording attempt. The verifier derives the checkpoint name
from the bounded attempt number and checks each file again.

```sh
python -m tools.research.vcdcodec_sa_pcm --sabin-dir "$dev/nflasha15_unpacked/sabin" \
    --capture "$work/z3-hd/zoom-nr/capture.json" --capture-sha256 "$sa1_sha" --attempt 3
```

In the four z3 series the selected producer was 404,992 to 573,364
bytes from the base. Four cuts selected slot 0. For the other 16, a
fresh controller given the **same share** selected only 2,600 bytes
six times and 3,400 bytes ten times. The independent prelude above
made the original code select slot 1 in those 16 cases. In each
of these 20 first-service trials the controller read five blocks
and left one block unpublished. Its leading zeroes result from
presenting the entire backlog to a new controller in the harness.
They make no prediction about silence in the movie files.

The four remaining attempts form the paired HD control. Three have
request 0. At z2-hd-off attempt 2, the old token was still 9 and the
producer was 586,104 bytes from the base. Request 2 caused **zero**
reads and no cursor advance. This is a recording-time sample of an
attempt with no new encoder start. Across both extractions the 24
reports and the TSV reproduced byte for byte in opposite traversal
orders. Omitting `--attempt` preserves the first-cut report format.

## 2. Successive calls, stereo packing and wrap

The controlled schedules retain both CPUs and every byte of internal
state. Only the producer slot, newly offered labels and eventual request
2 are supplied by the caller. The input ring has 8192 bytes and starts
four bytes before its end. The output ring has 5120 bytes and starts
twelve bytes before its end. The experiment uses separate backing at
0x3e842400 and 0x3c842400. The guest translation table selects the
0x9b000000 and 0x9c000000 views with full-word register readback.
Eleven earlier translation entries are explicit nonmatching ranges.
Hardware translation is unverified.

- +0x1278 reads 512 pairs on the first transfer, then 256 per block.
  The first wrap reads one word at +0x1350 and 511 at +0x1378. The
  first output wraps after three stores at +0x15c6 and 253 at +0x15e2.
  +0x13f4 publishes the input position to +0x1d8 or +0x1dc. +0x1462
  publishes the output position to +0x1f0 or +0x1f4 for the same slot.
  The verifier checks every publication, including multiple wraps.
- Both 16-bit lanes survive signed endpoints. Low halfwords occupy
  the 512-sample plane at 0x15000 and high halfwords the plane at
  0x15400. +0xe90 retains the later half of each plane on subsequent
  calls. +0xef8 interleaves the first 256 pairs into 0x15800. The
  verifier compares every ring address and word, both planes, the
  interleaved buffer and the complete output ring after each call.
- The report's `ticks` rows contain cumulative bytes offered, selected
  slot, bytes read, bytes written, cumulative input and output advances,
  and share +0x1fc. `paced` offers three or four new blocks after setup.
  `burst` includes partial distances 2047 and 5123, a repeated producer,
  and one-, two- and five-block increments. `warm_six` writes 6144
  bytes in one tick, more than the output ring. The trace retains every
  store even when newer data replaces it in memory.

All three counter schedules consumed 22528 bytes and emitted the same
21504-byte prefix, SHA-256
`05bd7260bf05cb931ddb1092d0c0259a5c2732d89769d37d57f71e8e1b20ca46`.
The corresponding impulse control places isolated values independently
in each lane around 256-pair boundaries. It matched every expected word.
The final request 2 offered another 1024 bytes. It wrote 3 without
reading those bytes, publishing the held block or issuing another
worker command. The held and unread blocks are distinct.

**Capacity versus availability.** With 2048 bytes offered and exactly
1024 bytes of output space, all 256 output words reached memory before
+0x548 rejected the advance. The input cursor advanced 2048, the output
cursor stayed put and +0x1fc gained 0x40000. With capacity 1152 the
same block was published. With no input mapping, +0x12f8 required
0x9b000000 before advancing either pointer. With only the output
mapping absent, +0x1576 required 0x9c000000 after the input advance.
No missing read or write was completed on the host.

### Controlled packing variants

Holding the low byte 9 fixed, the following caller inputs test the
upper byte of share +0x1c4. The paired counters begin with low 0x7ffe
and high 0xffff. Only 0x0009 was observed in the retained shares.

| Control | First output word | Additional behavior |
| --- | --- | --- |
| 0x0009 | 0xffff7ffe | Output only |
| 0x0109 | 0xffff7ffe | 256 stores back into the input |
| 0x5109 | 0xffffffff | Duplicate the high halfword in both lanes |
| 0x5309 | 0x7ffe7ffe | Duplicate the low halfword in both lanes |
| 0x6109 | 0xffff7ffe | Set 0x10 at share +0x18c |

In each nonzero upper-byte control +0x101a also wrote the 256 pairs
to the input. +0xe40 performed the channel copy in the two duplication
cases. The original upper half of the 2048-byte input remained intact.

## 3. Which worker path ran?

Each retained mode-9 setup executed commands 1, 3 and 2 as in E3600028.
With share +0x194 = 5 and +0x198 = 0, the dispatch at +0x163e..+0x1650
selected the scalar interleaver. Subsequent ordinary calls needed no
worker exchange. The identity result applies to this branch.

Changing only +0x194 to 1 reaches +0xae4. Command 9 returned zero in
the original worker. Command 10 reached **worker PC 0x9e0**, immediately
before PE synchronization, with 1 still pending at 0x16004. The input
had been read into the two planes. No output word or cursor was
published. Setting +0x198 to 1 as well selected the scalar path again.

The default scalar decoder first lacked the floating-point operation
at 0x1c24. Enabling the project's existing Wave 5 FPU support reached
the parameter stores to 0x40008..0x40010. The worker's original
0x2798 routine loaded **38** templates from 0x6828 into three 304-byte
planes at 0x44000, 0x44400 and 0x44800. The resulting bytes match the
source table. At 0x9e0 r4..r7 were (0x50, 0x10000, 0x15000, 0x800).

Two independent PE probes start at stream offset 0x50 with the observed
pre-sync arguments. Neither advances the scalar across synchronization.

- The [codec interpreter](../../tools/research/zima_codec_pe.py)
  read local words 3, 4 and 2, then requested word 0. Only words 2..4
  had guest-provided values (0x400, 0x100, 0xf000). Word 0 remains
  unavailable.
- The [Wave 5 interpreter](../../tools/research/zima_dsp_isa.py) read
  3, 4 and 2, then rejected template 6 at stream offset 0x60, M1
  operation 0x209. Both probes reported four cycles. No PE return,
  processed samples or subsequent command are inferred.

An independent pass using the original scalar interpreter without the
additional observers matched registers, steps, MMIO records and all
mapped bytes across the six schedules and retained-share comparisons.
All measurements are offline. No C9R grade or delivery verdict changes.
