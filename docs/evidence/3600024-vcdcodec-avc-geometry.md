# E3600024 — Which dimensions reach the ILCE-6400 AVC headers?

2026-12-27 · ILCE-6400 2.00 updater · vcdcodec F04 · verified offline · [#1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405)

**The active YC rectangle sets the visible sample count.** In a staged
3240×2160 example, ARM selected a 3840×2160 channel. The numeric input
pitch was 3264. The original MIPS writer emitted a 3248×2160 coded picture
with four right crop units, yielding 3240×2160 square samples. The original
XAVC recorder rejected that pair as a new recording attribute. Its separate
AVC sample description still used 1920×1080 with an existing HD track,
even when given this SPS.

This extends [E3600025](3600025-vcdcodec-input-format.md) through channel
allocation, GOP metadata, the first MES command and actual header bytes.
It uses **separate original-code windows** with explicit inputs at the
service, clock, receive, encode and recorder boundaries. No frame pixels,
DMA completion, slice, file, physical camera or new QEMU run. [U-03](../map/coverage.toml)
remains partial. These are CPU contracts. They cannot establish a supported
shooting mode or that the selected buffers can hold one.

## Inputs and setup

Run [the verifier](../../tools/research/vcdcodec_avc_geometry.py) from the
repository root with [the pinned dependencies](../../requirements.txt).
It reuses the [E3600025 harness](../../tools/research/vcdcodec_input_path.py)
and checks both inputs before constructing a CPU. Use an existing unpacking
or run `python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe`
into a fresh tree. The extraction directory follows the input basename.

| Relative to `firmware.tar_unpacked/0700_part_image/dev` | Bytes | SHA-256 |
| --- | ---: | --- |
| `nflasha3_unpacked/av-cam.bin` | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `nflasha15_unpacked/codec/vcd_firmware.bin` | 5,445,340 | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |

```sh
set -e
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
out=$(mktemp -d)
python -m tools.research.vcdcodec_avc_geometry \
  --avcam "$dev/nflasha3_unpacked/av-cam.bin" \
  --vcd "$dev/nflasha15_unpacked/codec/vcd_firmware.bin" > "$out/geometry.json"
python - "$out/geometry.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != "5212e077afff2018d0d3ef943fe7c24f06979ea2755d151492b22f123ba1149f":
    raise SystemExit("AVC geometry receipt differs")
PY
python -m unittest tests.test_vcdcodec_avc_geometry tests.test_vcdcodec_input_path -q
```

Python 3.15.2 and optimized 3.13.18 (`-O`, `--reverse`) with Unicorn 2.1.4
produced identical 123,374-byte JSON on two extractions. Reverse order covers both
matrix axes. The receipt contains measurements and hashes, including one
digest per sorted list of (seed, selected rows, outcome, measurement hash).
The [unit tests](../../tests/test_vcdcodec_avc_geometry.py) use constructed
data. The E3600025 receipt still matches its published SHA-256.

## 1. ARM looks up two rows and supplies three independent sizes

- At ORIL base `0x635c6000`, `0x639ce2a0` copies the 0x88-byte open key
  and calls `0x639c8af8`. The selected AVC pointer is at context +0x7e0
  (148 × 100 bytes at `0x63e24648`). The independent 168 × 40 channel
  table at `0x63e28fcc` feeds `0x639ce1c8`. The verifier predicts each
  lookup, checks the AVC pointer and records all channel copy calls.
- Each seed supplies stream, recorder format, rate, scan, quality and its
  own size. The matrix replaces the two halfwords at +8/+0xa together.
  A matching fixed format wins over a wildcard (`-1`). The next searches
  take the first matching stream and size, then stream and height alone.
  The channel copy sites for fixed, wildcard, size and height are
  `0x639ce420`, `0x639ce3da`, `0x639ce488` and `0x639ce4e8`.
  The run stops at `0x639ce53c` before the channel service or at
  `0x639ce5b6` on a miss, with a null AVC pointer and untouched channel bytes.
- For streams 5..7 the selected channel row supplies W and H. A nonzero
  scan key doubles H. The other tested streams use 1920×1080 for rate keys
  6..9 and 3840×2160 otherwise. In separate ARM windows from `0x639be8ee`
  via `0x639b266c` to `0x639d2674` and `0x639d267e..0x639d26c0`, the
  actual packer puts this configuration at CREATE +8. The non-ROI branch,
  three 96 MiB ranges, fourth empty range and command slot are fixtures.
  No lock, service response or transport is supplied.
- In the same open context, `0x639cf756` copies the independently staged
  recording request, checks the ES range and changes sequence 255 → 0.
  `0x639c7ee4` selects skip-slice preparation for 640×480, 1280×720 and
  1920×1080. Stop at `0x639cf7da` or `0x639cf972` before services.
  Re-enter `0x639c7f3c` up to the setting read at `0x639c89ce`.
  `0x639c7fce..0x639c7fe8` uses the YC rectangle and pitch for baseband
  **B**. The AVC row supplies profile and aspect for stream **S**.
  The timing word 30, resource descriptors, profile keys and source
  address tokens are staged as in E3600025. No upstream mode choice is inferred.

## 2. Channel allocation and active dimensions have different checks

The replay initializes the guest heap, messages, static pools
(`0x800f456c`, `0x800f3394`, `0x800e06cc`) and adaptor. It uses a manager
in state 2 with channel 0 occupied, channel 1 free, logging disabled and
an explicit command 0x0d checked through `0x800e3900`. Independent calls
to `0x800e08b4` and `0x800ed7f4` initialize memory and queue 4.
A boot-side trial reached the MBP readiness read at `0x8010b204`
(`0xbf072010`). No successful boot or peripheral reply was assumed.
Running the consumers without a created channel asserted in `venc_mng`
and `header_mng` at lines 0xae and 0x81.

- `0x800dbc24` dispatches **CREATE 0x0f** to `0x80115ccc → 0x80118aac`.
  Width is in [96,4096] and height in [96,2160]. Size failures gave
  `0x80003401/02` at `0xbf044020`. The odd pair 3241×2159 passed here.
  On success the guest builds eight dynamic pools with `0x800f45ac`
  and responds `0x80010000`. Their records start at `0x8019e740`,
  stride `0x14c0`, in verified zero data.
- The caller at `0x8010b8bc` invokes `0x801142e0`, then `0x80114e30`
  and `0x80114e78` for the two resource requirements. Row 0's
  3840×2160 CREATE required **68,452,352 and
  5,373,952 bytes**. An independent CREATE changing only its size to
  3240×2160 required **58,195,968 and 4,653,056**. For nine accepted
  sizes, including 1920×1280 and 3072×2048, the exact minima passed.
  Reducing either argument by one gave `0x80ff6001/02`. No image
  backing of these sizes was accessed.
- **START 0x1e** uses the E3600025 envelopes and checks. With input ID 3,
  widths 3241 and 6000 gave `0x3706`, height 2161 gave `0x3707`.
  3240×2160 at pitch 3248 failed `0x3708`. Pitch 3264 passed through
  x=24, y=6. At x=26 the same pitch failed and 3328 passed.
  A successful window stops at report entry `0x800dc2a4` with both
  dependent status arguments zero. **PICTURE 0x1f** enters separately.

## 3. Results across the 148 AVC seeds

There are **3,552 open requests** including each row's own key and
23 size substitutions per row. Each line below gives counts **per size**.
For this matrix alone the independent YC request uses the key dimensions.
"Frame" means the emitted SPS describes W×H visible samples. "Fields"
means W×2H. Counts include the explicitly separated units in section 4.

| Open key W×H | No row | CREATE 3402 | START 3706 | Frame | Fields |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original row size | 0 | 0 | 0 | 136 | 12 |
| 3840×2160, 4096×2160, **3240×2160** | 82 | 6 | 0 | 60 | 0 |
| 1920×1080, 2048×1080, 1440×1080, **1620×1080**, 3240×1080 | 49 | 0 | 0 | 87 | 12 |
| 1280×720, **1080×720**, 2160×720 | 0 | 0 | 0 | 136 | 12 |
| **810×540**, 1620×540 | 66 | 0 | 0 | 70 | 12 |
| **720×480** | 129 | 0 | 0 | 19 | 0 |
| **540×360** | 80 | 0 | 0 | 68 | 0 |
| **405×270** | 109 | 0 | 39 | 0 | 0 |
| **270×180** | 109 | 0 | 0 | 39 | 0 |
| 1920×1280, 3072×2048, 3840×2560, 1996×1332, 1998×1332, 6000×4000 | 148 | 0 | 0 | 0 | 0 |

- The original keys selected themselves (129 wildcard, 19 fixed). Bold
  entries cover a 3:2 rectangle for **every** table height. Each such
  match needed the height fallback. For 3240×2160, the 60 frame cases
  used **50 UHD and 10 HD** CREATE sizes. The six other matches selected
  3840×4320, rejected before START. At 405×270 the input pitch was
  448, but alignment of the buffer did not make 405 even.
- The 60, 87 and 136 frame cases for 3240×2160, 1620×1080 and 1080×720
  all had aspect ID 1. The 12 field cases at each of 3240×1080,
  2160×720 and 1620×540 produced square-sample 3:2 frames. At 810×540
  only 31 of 70 progressive cases signalled square samples, and at
  270×180 none signalled an aspect. No display ratio is assigned when
  the field is absent.
- Across all keys, 1,938 misses, 18 CREATE failures, 39 START failures,
  1,425 frame and 132 field cases. Identical CREATE packets share a
  rejection replay. All other deduplication requires equality of the
  entire packet and both ARM blocks. This leaves one distinct rejection
  per stage, **232** inputs reaching headers and **157** distinct SPS.
- The negative open results concern the lookup. Keeping a stock HD or
  UHD key and independently supplying an active YC rectangle produced
  1920×1280, 3072×2048, 3840×2560, 1996×1332 and 1998×1332 SPS. The
  3840×2560 example has level byte 51 and a 3840×2160 channel. None of
  these observations establishes level conformance or sufficient storage.

## 4. What actually reaches the header controller

1. `0x800e7718` indexes the stream +0x35 selector. For 36 distinct inputs
   with value 40, START queued `0x8342` and `0x8345`. For 0, 1, 10, 11
   and 12 the first picture did so via `0x800ee434 → 0x800edbb0`.
   The queue-4 proxy sent the same 168-byte AVC body to queues 5, 8, 9,
   10, 12 and 14. The verifier uses original message allocation, send,
   receive and release. Task entries and stack ranges come from
   `0x8019da98`. The current task and order of dispatch are fixture inputs.
2. Queue 8's `0x8006fef0` copies body +0x2c..0x93 to GOP controller +0x70.
   Queue 6 prepares the pending descriptors with `0x80103e34`. Queue 7
   contains the real RX requests and remains unserved. A pending
   descriptor is a separate **input** to `0x80016410 → 0x80019fd4`.
3. With row 0, two PICTURE commands produced times 1501 and 3003, but
   the GOP bound was only 1501. The second stayed in its FIFO at
   `0x80016974`. A third dispatch saw two in flight at state +0x62c,
   copied the command into the backlog (+0x618 count 0 → 1), and
   acknowledged `0x80000000`. No dependent picture check or new timing
   message followed in that call. The six existing control reports were
   unchanged. A trial submitting more than four unreleased field jobs
   hit the real assertion at `0x80103aec`, line 0x176.
4. For the header experiment, the original clock `0x800edf74 → 0x80031938`
   runs separately for additional ticks when needed (144/232 inputs).
   Its `0x8346` messages traverse the proxy and GOP task. The manager
   state stays byte-identical. For 120/232 inputs the last picture also
   needs a separate `0x80103e34` call. It uses the original controller,
   the first job's tokens and only the 12-byte time field replaced by
   the corresponding guest clock output. The verifier compares every
   resulting time with the clock. Row 0 used **1501, 3003, 4504**.
   An earlier repeated-time fixture gave the same headers on the first
   40 controls. The reported matrix uses increasing guest times.
5. The first GOP step installs body +0x5e (u16), +0x60 and +0x62 at
   controller +0x32, +0x34 and +0x35. `0x80070224` uses
   `(N - 1) % M` leading pictures, overridden to two for selector 1.
   M alone mispredicted the N=14, M=2 field case. Observed role bits
   17:15 at picture +0x28 include `3,3,0` for row 0 and `3,3,3,3,0`
   for fields on row 68. On role 0, `0x800125f0 → 0x80013b48` attaches
   the same 104 bytes at allocation +0x14, sets bit 0 at picture +0x184
   and stores the handle at +0x188. Queue 5 `0x8313` has that picture.
6. From a saved copy of the pending data, invoke the actual slot
   `0x800367e0` on this queue-5 body with the queue-10 environment
   arguments used at `0x8003ec18`. This is a controller unit test.
   No MES completion or queue-10 picture is manufactured.
   `0x8007d7a4 → 0x8009938c → 0x800999f0 → 0x80099c74` takes the
   bit-0 path, calling `0x8009c28c` with body +0x2e/+0x2f and then
   `0x8009a77c`. **Correction to [E0873](0873-vcdcodec-boot-mailbox-vui-and-sabin-container-decode.md)
   and VCD28** — `0x80099ac4` is conditional on bit 3. In a separate
   control, `0x80014d9c` attached an explicit 60-byte update at +0x84
   (mask 0x0b). The two geometry calls took (202,134) then (67,44).
   The resulting SPS changed to 1088×720 coded, 1080×720 visible,
   extended SAR 17:19. The origin of such an update in recording is open.
7. `0x80037368` sends `0x8307` to queue 12. Its `0x800281d8` passes the
   same output pointer to queue 21 (`0x80024cb0`, tag `0x8307`) and
   queue 14 (`0x80024c2c`, tag `0x8321`).
   `0x80024188 → 0x8002342c → 0x80079230 → 0x800793a4` queues that
   pointer and returns. There is no `0x8322` completion in the queue.
   The next state and the table at `0x80172274` identify its handler
   as `0x800237f0` via slot +0x1c. The sender at `0x80024d34` and
   handler call at `0x80023910` are static links only.

### The ES buffer and the second MIPS image

The queue-21 handler `0x80109e90` requires driver state 2. Entering the
task with just the pending job hit line 0xde before processing it. A
separate INIT adaptor call (`0x800efe98 → 0x800eff20`) sent `0x8300`.
With the diagnostic ring at `0x80671e98` and zero-initialized register
pages, the task made four setup writes and read `0xbf072010` 256 times
at `0x8010b204`. It asserted at line 0x32 without a command-port write.
Neither test supplies a successful initialization or a completion.

The following windows use the queued job independently. They extend
the earlier isolated [IMG2 replay](../vcdcodec-map/mips-cxd-e9900-01.jsonl)
by checking the argument source, port values and consuming writer.

- On the first CPU, `0x8014c948` fills job +0xb20..0xb33 with the ES
  base, capacity, cursor candidate, header reserve and span. The first
  candidate was the base. Ten subsequent standalone calls on the
  same object gave the one-past-end sentinel. For the tested inputs
  the last word is `ceil1024(ceil(max(10000, value) / 8))`. The inputs
  0, 8192, 10000 and 16384 gave 2048. Input 16385 gave 3072.
  At 1620×1080, rows 6 and 43 gave 0xc0400 and 0xcc000 respectively.
  At 3240×2160 row 0 gave 0x400000. These spans are independent of
  the measured header lengths.
- Copy the unchanged 0x1140 bytes at the queue-21 pointer into an
  independent IMG2 Unicorn instance at the same address. At
  `0x804e3b28..0x804e3b48` the guest clears 16 cursor words at
  `0x80533d28`. `0x804e67b4` indexes them by the low nibble of
  job +0x988. The CXD UCP model has only ports 0 and 0x600..605
  configured, strict reads and writes, and no auto-ready behavior.
  With input 0xa0 at 0x600 the guest returned to the poll after one
  read. With 0xa1 it wrote the destination and span to 0x601/602,
  framing bit to 0x604 and 1 to 0x605. These are explicit input
  conditions and observed guest writes. No response was generated.
- The candidate must be inside the half-open ES range to replace the
  current cursor. With no valid prior cursor, one below the base and
  one at the end both asserted at line 0x388. The end sentinel with a
  valid prior cursor preserved it. An exact fit for reserve plus span
  stayed in place. Moving the candidate 1024 bytes later wrapped to
  the base. Reducing total capacity to 1024 below the required size
  gave line 0x38e.
- Enter `0x804e5e70` independently with the resulting cursor table.
  With bit 5 of job +0xb1c clear, `0x804e5f10 → 0x804e7998` writes
  **cursor + reserve** to job +0xd4c. Stop at `0x804e5f18`. The later
  length read at `0x804e5f20` would use job +0xe98 for this bank.
  All other job bytes and cursor words are checked unchanged.
  Only the four resulting destination bytes are
  transferred back. The two IMG2 windows establish no execution order
  on silicon, actual payload size or automatic progress past driver INIT.

## 5. Serialized bytes, pitch and aspect

The installed `0x8019948c` slot +0x10, `0x800792a8`, is invoked separately.
From ES base `0x25080000` and reserve `0xc00`, IMG2 supplied destination
end `0x25080c00`. The writer selected bank `0x25000000` at `0xbe000068`.
With the original zero destination the test stops before copying and
still observes the same SPS. Only for the writer call, Unicorn maps the 4 KiB
window `0x80000` to separate RAM at `0x03500000`. This avoids aliasing
the image. An early whole-run virtual TLB experiment revisited
`0x800e3900` and lost the return address. The verifier scopes the TLB
and flushes translated blocks at both transitions. It checks untouched
prefill on both sides, reserve, length, NALs, SPS bytes and code identity.
An earlier experiment staged `0x15081000` directly. Moving the fixture ES
base and consuming the IMG2 store preserved the 46 control results and
the entire set of SPS digests. The earlier local receipt
(`b46ff49e6608f5b5bacbb2663b8d0da140a371d0248f413ce3635a56d223c41b`)
predates the ES and destination fields in the current report.

- Stream +1 sets output +0x988 bit 16. Value 1 produced **106** length
  cases (`0x80079e90 → 0x8007aba4`, four-byte big-endian prefix).
  Value 0 produced **126** Annex B cases (`0x800793ac → 0x8007a934`).
  Value 2 failed START with `0x3802`. On row 0 at 3240×2160, SPS/PPS/AUD
  start at 0/53/151 or AUD/SPS/PPS at 0/6/59. SEI types 0/5/1/6 follow
  at 157/180/213/231 and the data ends at 240. The same 49-byte SPS
  also appeared on row 37, SHA-256
  `2fdd933a2f741cc69078edd9d4d9aea21a8d70ffea1a24af3d925e9972338af9`.
- The ARM caller at `0x639ba702` stores zero after nine buffer arguments.
  The separate store window `0x639d2f6c..0x639d2f84` puts that argument
  at PICTURE +0x34. MIPS `0x80036b4c` propagates it to output +0xbdc.
  A nonzero aligned control enabled `0x80074250` to write the NAL count,
  (offset, type, SEI tag) triples and end position, matching an independent
  split. Zero left the canary untouched. All offsets 1..63 failed at
  `0x80116f1c` with `0x80003f00`.
- `0x80071c38` emits the SPS. For the tested even W,H the coded size is
  `ceil16(W) × F·ceil16(H)` with F=1 for frames and 2 for fields. Left
  and top crop were zero. Right crop is the width padding divided by two.
  Bottom crop is the per-input height padding divided by two for 4:2:0
  and unchanged for 4:2:2. The visible size is W×(F·H).

| Active input | Coding | Coded | 4:2:0 right/bottom | 4:2:2 right/bottom |
| --- | --- | --- | --- | --- |
| 1620×1080 | frame | 1632×1088 | 6/4 | 6/8 |
| 1620×540 | fields | 1632×1088 | 6/2 | 6/4 |
| 1996×1332 | frame | 2000×1344 | 2/6 | 2/12 |
| 1998×1332 | frame | 2000×1344 | 1/6 | 1/12 |

The 1996 case is near 3:2. Its 4:2:2 bottom offset was **12**, correcting
E0873's 3. The 1998 case is exactly 3:2. For 1996, switching recording
profiles from input 3 to 6 changed pitch 2176 → 2048. All header bytes
matched within each of rows 6 (High, 8-bit 4:2:0) and 43 (High 4:2:2,
10-bit). Those are signalled formats. Physical sample packing is unknown.

- Exchanging the 3240 and 3840 open keys while holding YC fixed preserved
  the header bytes for each active size. Moving the 3240 origin from
  (0,0) to (24,6) or (26,6) with sufficient pitch also preserved them.
  At UHD, pitch 3968 retained the 3840 header. Changing active width
  to 3968 at that pitch changed the visible width to 3968. The 128-column
  overlap of the two SPICA stripes in [#1642](https://github.com/AlphaPrism-dev/prism-research/pull/1642)
  is a different observation. No stripe-to-VCD buffer handoff was measured.
- ARM stores at `0x639c8414`, `0x639c8420` and `0x639c842c` transfer
  row +0x56..58 to S+0x3e..40,
  then the codec carries these fields in body +0x48..4a. Row 76 on a
  1440×540 key with 1620×540 YC retained extended SAR 4:3. The visible
  1620×1080 therefore implies display ratio 2:1, versus 3:2 on row 68.
  Changing the SAR bytes to 17 and 19 had no effect with ID 1 and
  appeared in `0x800718f0` output with ID 255. Clearing S+0x3d bit 0
  removed aspect information. Clearing S+0x1f removed the VUI.

## 6. Separate first MES command

Starting from the same pre-controller RAM, queues 5 and 9 pass work to
queue 11. `0x8002cc90` reads `0xbf073500`. With an explicit value
`0x80000001`, the first job writes the group grid and macroblock counts
at `0xbf073504` and `0xbf073508`. With zero it asserted at line 0x73 before either
write. No register completion is supplied. The controller experiment
restores the saved state before reading the same picture.

`0x801148b4` uses the 16-padded area. At most `0x65400` samples per
input, group width is 32 through width 2048 and 64 above it. Group
height is 32. Above that area both steps are 64 except that fields
retain height 32 through `0x1fe000`. Paired 864/866×480, 2048/2050×128
and field 1920×1088/1090 controls cross those boundaries.

| Input | Groups | Macroblock bytes |
| --- | ---: | ---: |
| 1620×1080 frame | `0x111a` | `0x4466` |
| 1620×540 fields | `0x111a` | `0x2266` |
| 3240×2160 | `0x2233` | `0x87cb` |
| 3840×2160 | `0x223c` | `0x87f0` |
| 4080×2160 | `0x2240` | `0x87ff` |
| 4082×2160 and 4096×2160 | `0x2240` | `0x8700` |

The last two widths produce 256 columns in the VBB halfword, 255 in
the SPS minus-one field and **zero** in the MES low byte. The silicon
interpretation of that zero remains unknown.

## 7. Original recorder as an independent receiver

This cross-check uses the pinned [#1643 verifier](https://github.com/AlphaPrism-dev/prism-research/blob/b19779f9b077be951a31fe11ff90dcb040c967a9/tools/research/libmpr_record_attributes.py)
and its separate setter, track and sample-description windows. The
additional input is the updater `nflasha15_unpacked/lib/libmpr.so`,
12,740,352 bytes, SHA-256
`40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`.
This is independent of the captured library build. Use the same `dev`
and fresh `out` variables as above and a local checkout containing
the specified Git object. The main verifier has no dependency on that PR.

Across the matrix, 46 named controls and the independent bit-3 update,
**178 distinct emitted SPS** gave **43 visible sizes**. The second parser
agreed on every size and all four crop fields. Two experiments used the
same results in different ways.

- Submit only each visible size to the original `SetRecAttribute`
  with mode 0x34 and rate 5. Seven passed (480×270, 640×360, 800×480,
  1280×720, 1440×1080, 1920×1080, 3840×2160). The other 36 reached
  the dimension diagnostic, line 0x1a0, before the first dimension store.
  All twelve exact 3:2 pairs were in this group — 270×180, 540×360,
  720×480, 810×540, 1080×720, 1620×1080, 1920×1280, 1998×1332,
  2160×1440, 3072×2048, 3240×2160 and 3840×2560. This sample did
  not include the eighth admitted pair in #1643 (640×480).
- Give the **unprefixed NAL bytes** to the first-description consumer on
  a separately accepted **1920×1080** track. `0x94328e → 0x921468`
  and `0x7e3a72 → 0x7dad3c` are separate caller windows. The record
  and NAL stayed intact. The saved arguments went into `0x7da72c` in
  a new frame. All 1,424 combinations per extraction (178 SPS, two
  track profiles, two load bases, with and without access observers)
  constructed 1920×1080 templates. The test stops at external calls.

The stored profile at recorder +0xc0 gates the extension branch at
`0x7daeb6..0x7daeca`. Mode 0x34 (`0x0164002a`) read bytes 4 and 5
after the diagnostic scan. `0x7da608` yielded (1,0,0) on 82 High and
(2,2,2) on 43 High 4:2:2 NALs. Treating every Main SPS as an implied
(1,0,0) here failed. Assuming all zeros then failed on four more inputs.
The raw Exp-Golomb reads, including one skipped bit when the second value
is 3, predict (0,0,0) on 49 and (3,0,2) on four Main NALs. These are
**misinterpreted bits** when a Main NAL meets a High track. Mode 0x3a
(`0x014d0029`, Main) performed only the diagnostic scan and passed the
extension flag clear on all 178. The template's extension bytes were zero.

<details>
<summary>Reproduce the separate receiver experiment</summary>

```sh
set -e
git show b19779f9b077be951a31fe11ff90dcb040c967a9:tools/research/libmpr_record_attributes.py > "$out/attributes.py"
python - "$out/attributes.py" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != "c305c9a9eac3f7c5b0d195f98ca3ff27952d20be0022dc0c23ffe8ec0098493e":
    raise SystemExit("Unexpected receiver source")
PY
PYTHONPATH="$out" python -B - "$dev" <<'PY'
from collections import Counter
from pathlib import Path
import sys
import attributes as m
from tools.research import vcdcodec_avc_geometry as g
from tools.research.qemu_opengate_runner import _BitReader

dev = Path(sys.argv[1])
exp = g.ensure_ready(dev/'nflasha3_unpacked/av-cam.bin', dev/'nflasha15_unpacked/codec/vcd_firmware.bin')
lib = m.ensure_ready(dev/m.SUBPATH)
receipt = g.verify(exp, reverse='--reverse' in sys.argv)
m.check(receipt['emitted_sps']['sha256'],
        '04cae8a89970fe67ec1e0bb94a39dad0c57ed115d8bbd2ae4def5e6179a8bdf6', 'NAL set')
print(receipt['emitted_sps'], flush=True)
frames, groups, sizes = [], Counter(), set()
for nal in exp.v.emitted_sps.values():
    p, t = g.decode_sps(nal), m.parse_h264_sps(nal)
    m.check((t['width'], t['height']), p['visible'], 'geometry')
    m.check(tuple(t['crop_'+k] for k in ('left','right','top','bottom')), p['crop'], 'crop')
    sizes.add(p['visible'])
    bits = _BitReader(nal[4:6])
    m.check(bits.read_ue(), 0, 'SPS id')
    c = bits.read_ue()
    if c == 3:
        bits.read_bits(1)
    ext = (c, bits.read_ue(), bits.read_ue())
    if p['profile'] != 77:
        m.check(ext, (p['chroma'], p['depth']-8, p['depth']-8), 'extension')
    groups[p['profile'], ext] += 1
    frames.append((nal, ext, t))
m.check(groups, {(100,(1,0,0)):82, (122,(2,2,2)):43, (77,(0,0,0)):49, (77,(3,0,2)):4}, 'groups')
three_two = sorted((w,h) for w,h in sizes if 2*w == 3*h)
m.check((len(sizes),len(three_two)), (43,12), 'visible sizes')
print(groups, flush=True)
for base in m.BASES:
    for observe in (True, False):
        setter, high, main = [m.Replay(lib, base, observe=observe) for _ in range(3)]
        for r in (setter, high, main):
            r.initialize()
        accepted = []
        for wh in sorted(sizes):
            line = m.assign(setter, m.rec_attr(wh))
            if line == 0:
                accepted.append(wh)
            else:
                m.check(line, 0x1a0, 'dimension rejection')
        m.check(accepted, [(480,270), (640,360), (800,480), (1280,720), (1440,1080),
                           (1920,1080), (3840,2160)], 'accepted sizes')
        print(hex(base), observe, len(sizes), accepted, three_two, flush=True)
        m.sps_controls(high, frames)
        d = m.rec_attr((1920,1080), 0x3a, 5)
        m.check(m.route(main,d), True, 'route')
        m.check(m.assign(main,d), 0, 'assignment')
        m.track(main,(1920,1080),0)
        m.check(main.words(m.REC+0xc0), (0x014d0029,), 'profile')
        main.put(m.REC+0x100,0,1,0,0)
        for nal,_,_ in frames:
            main.loads.clear()
            main.write(m.SPS,nal)
            main.run(0x94328e,0x7e3a4c,{5:m.LIB,6:0,8:len(nal),9:m.SPS},lr=0x921499,hits=(0x921468,))
            main.args(m.WRAPPER,0,len(nal),m.SPS)
            main.run(0x7e3a72,m.FILL,{6:m.WRAPPER,5:0,8:len(nal),9:m.SPS},
                     lr=0x7da72d,hits=(0x7dad3c,0x7da708))
            main.args(main.reg(7)+0x14,0,16)
            if observe:
                m.check(main.loads,[(0x7dad82,i) for i in range(len(nal))],'diagnostics only')
            saved = {k:main.reg(k) for k in (4,5,6,10,9,8)}
            m.check(tuple(saved.values()),(m.REC,0,0,0,0,0),'no extension')
            m.sample(main,(1920,1080),1,0,extension=saved)
            m.check(main.read(m.TEMPLATE+0x20,3),bytes(3),'zero extension')
            m.check(main.read(m.REC+0x58,0x38),d,'record')
            m.check(main.read(m.SPS,len(nal)),nal,'NAL')
        print('checked both HD profiles',len(frames),flush=True)
PY
```

</details>

An exploratory FFmpeg header-only run exited 234 without a video picture.
The independently parsed NALs and templates establish only metadata.
The next unresolved dependencies are release of the pending pictures,
driver initialization, the actual payload length and the event that
pairs `0x8322` with `0x8321`.
