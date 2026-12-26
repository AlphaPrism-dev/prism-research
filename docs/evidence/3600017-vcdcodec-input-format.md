# E3600017 — What selects the IMOLA input and internal formats

2026-12-26 · ILCE-6400 2.00 updater · vcdcodec F02 · verified offline

The VCD keeps **input ID, coded chroma/depth and field position separate**.
In these runs, changing only `BasebandConf.InputFormat` changed the address
checks and receive configuration. It left the entire 168-byte AVC configuration
message unchanged within each of 148 table rows. The controller used the field
position to select a second write to `0xbf0751b0`. Setup could already have
written that register. A skipped write is not evidence that the value is zero.
Two original 1920×1080 YC profiles led to input IDs 3 and 6 in the same
staged recording path. The earlier choice of those profiles remains open.

Both [U-01 and U-03](../map/coverage.toml) remain **partial**. The test
contains no source pixels, codec completion, bitstream, physical bus transaction
or camera observation. None of the input IDs establishes sample precision,
packing, a usable shooting mode or the number of planes fetched by silicon.

## Inputs and setup

Run [the replay](../../tools/research/vcdcodec_input_path.py) from the research
root with the dependencies in [requirements.txt](../../requirements.txt).
The two SHA-256 pins come from [E0887's replay module](../../tools/research/vcdcodec_mips_replay.py).
Both files are read and checked before creating either emulator.

| Input under `firmware.tar_unpacked/0700_part_image/dev/` | Bytes | SHA-256 |
| --- | ---: | --- |
| `nflasha3_unpacked/av-cam.bin` | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `nflasha15_unpacked/codec/vcd_firmware.bin` | 5,445,340 | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |

```sh
set -e
dev=firmware/extracted_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev
out=$(mktemp -d)
python -m tools.research.vcdcodec_input_path \
  --avcam "$dev/nflasha3_unpacked/av-cam.bin" \
  --vcd "$dev/nflasha15_unpacked/codec/vcd_firmware.bin" \
  > "$out/receipt.json"
python - "$out/receipt.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != "bb1e839c49e09ba283834f989646271139f064e6f30de1ab32d838dc58307de0":
    raise SystemExit("VCD receipt differs")
PY
python -m unittest tests.test_vcdcodec_input_path -q
```

The reproducibility boundary is the pair of extracted images. The unpacker
names the directory after the input file. For example, after
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`
use `extracted_Update_ILCE6400V200` in the path above.
This run used existing local inputs. Both images matched across two
extractions. The [hermetic tests](../../tests/test_vcdcodec_input_path.py) use
constructed bytes only.

## 1. ARM produces a baseband block and a separate stream block

ARM addresses use ORIL base `0x635c6000`. The updater entry is **`0x639c7f3c`**,
called at `0x639cfa6e`. The `0x639d6c98` entry in
[E4054](4054-avcam-s2d-imola-nl-prm.md) belongs to the `dd8f8d0c` capture.
On this updater that address falls inside logging code. This qualifies the
address in VCD08 and [E3600001](3600001-vcdcodec-f01-vcd10-f03-f04-contracts.md).

1. The original `0x639c8af8` search consumes six keys from a fixture open
   request. For each of the 148 rows at `0x63e24648 + 0x64*i`, the test supplies
   stream type, dimensions, record-format ID, rate, scan and quality. It checks
   the **returned row pointer** at context `+0x7e0`. Coding structure is a
   separate input at request `+0x24`. The lookup copies the request to context
   `+0x6e4`. See the [earlier table work](external-bitrate-boost-retail-200/README.md).
2. The SFMC start caller `0x6367644c` passes descriptor and destination to
   `0x63673f74` at `0x636764c4`. At the send boundary `0x636764d4`, `r1` points
   to a 0x74-byte request. Its `+0x2c/+0x30/+0x34` pairs contain canvas size,
   valid offset and valid size. Descriptor byte `+0x2f` becomes request word
   `+0x44` for values 1, 2 and 3, otherwise zero. Nonzero byte `+0x36` becomes
   one at `+0x40`. The store at `0x63673fc8` puts zero at `+0x48`. All 65,536
   byte pairs were exercised with fixed geometry and a nonzero output prefill.
   The diagnostic loads at `0x63675468/9a/cc` name these three words
   `input_image_bit_depth`, `input_image_compress` and `input_image_chroma`.
3. The test passes this argument to the original 0x74-byte copy
   `0x63d56170` (call site `0x639cf75a`) and checks context `+0x76c`.
   `0x639c7f3c` consumes `+0x7ac/+0x7b0/+0x7b4` and stores the ID at
   `0x639c803a` into output `+0x50`. The test stops at `0x639c89ce` before an
   external setting read. The separate lower-level controls supply the three
   request words directly, including **chroma one for IDs 4 and 5**.
   The SFMC caller never emitted those two combinations. Which descriptor
   bytes real camera callers supply remains open.

| Compression | Chroma | Depth selector | Input ID |
| ---: | ---: | ---: | ---: |
| 0 | 0 | ignored | 6 |
| 0 | 1 | 0 / 1 | 4 / 5 |
| 1 | ignored | ignored | 3 |
| 2 | ignored | 0 / 1 | 0 / 1 |
| 3 | ignored | 1 | 2 |

The separate lower-level sweep tested 37 triples. Fourteen returned zero
without a format store, including compression 3 with depth zero. For valid
cases the harness observes the store even when the resulting ID is zero.

The transfer into MIPS is explicit. The updater's ARM handler uses
`output+8` for 0x80 bytes and `output+0x88` for 0x1c0 bytes at
`0x639b6f78` and `0x639b7000`. Call these blocks **B** and **S**.
The harness supplies the two byte-for-byte blocks at distinct bus addresses
in a constructed command envelope. The register and offset names below
come from updater diagnostic loads, cross-checked against the other build's
[handler inventory](4032-avcam-s2d-iml-handler-nl-bands.md).

| Field | Updater ARM load | Meaning here |
| --- | --- | --- |
| B+0, +1 | `0x639b7320` and following dump | ScanMode, InputCropEnable |
| B+4/+8, +0xc/+0x10, +0x14 | `0x639b73c8/73f2/741c` for the sizes and buffer width | x/y, width/height, InputBufferWidth |
| B+0x19, +0x1b, +0x48 | `0x639b7470/74c4/77b8` | ChromaDownConSetting, BypassMode, InputFormat |
| S+2, +0x19, +0x1a | `0x639b785c/7a4c/7a72` | CodingStr, ChromaFormat, BitDepth |
| S+0x1b/+0x1c | `0x639b7a98/7abe` | EbcModeLD, EbcModeCD |

For a picture, the single- and two-descriptor ARM builders `0x63d5690c`
and `0x63d568c8` ran to return. The first takes descriptor word `+0x10`
to output `+0xc`. The second also takes the other descriptor's `+0x10` to
output `+0x14`. In the cleared 0x40-byte **P** block starting at `+0xc`
(copy site `0x639b963c`), this gives `[A,0,0,0]` or `[A,0,B′,0]`.
No companion-address store occurred there in these runs. The harness picks
the builder using the scan fixture and supplies unmapped address tokens.
Tagged four-word and misalignment controls are separate P inputs.

### A recording sequence narrows the source to IDs 3 and 6

The upstream test connects original ARM routines with shared guest RAM. It
keeps the mode keys, active size and AVC row independent. Matching dimensions
do not establish a shooting mode. The table keys below are numeric inputs to
the tested windows, with no camera label assigned.

1. `Initialize/StaticSetInfo.cpp` at `0x638ee430..0x638ee914` runs after
   three external reads. The fixture supplies the register and stack inputs
   there, including the original pointer `[0x645a3998] = 0x64330a94`.
   Each of 21 calls to `0x63d3a036` fills a 0x24-byte profile in BSS,
   starting at bank +0x70. The instruction at `0x63d3a072` stores the
   byte at profile +0x14. The test prefills all 21 flag bytes with 0xa5
   and checks every result. The first profile varies with the byte at
   `0x6442eca8` (key 0..5). Both keys 2 and 3 give 640×480 there,
   with flags 0 and 1 respectively.
2. The `ImageParam_Sync.cpp` window `0x638f7d1a..0x638f839e` uses r4 for
   the sequence context, r5 for the owner and r6 = `0x645a21e4`.
   Let D be `[owner+8]`. The code copies the active size from D+0x634 to
   context +0x14e/+0x150, independently of the profile size. With D+0x74
   set to 4, D+0x84 and D+0x598 zero, and `[[owner+4]+0x18]` zero, the low
   three bits at D+0x685 select the records below. The replay observes
   the actual pointer passed to `0x63d3b4b4`, which copies profile +0x14 to
   context +0x140 and the first size pair to +0x168. Unrelated paths
   through the mode selector are outside this result.

| D+0x685 | Bank offset | Profile dimensions | Input ID after the tested chain |
| --- | ---: | --- | --- |
| 0 | +0x94 | 3840×2160 | 3 |
| 1, 2, 7 | +0x70 | Key-dependent | 6 for key 2, otherwise 3 |
| 3 | +0x340 | 1920×1080 | 6 |
| 4, 5 | +0x28c | 720×480 | 6 |
| 6 | +0x31c | 1920×1080 | 3 |

3. A window of `Sequence_HfrMovieSplit.cpp` from `0x63908d62` to
   `0x63908f26` builds the descriptor and calls the entire `SyncYCOut.cpp`
   writer at `0x6392a6c0` for slot 1. The fixture supplies D+0x689 =
   0x28, context +0x309 and +0xe70 set, a handle, and timing divisor
   1024. It does not execute the sequence scheduler. Context +0x140 goes
   to descriptor +0x3c. The same byte selects the input-buffer width
   calculated from the active width W and stored at descriptor +0x24.
   Zero uses `0x63d3258e` to round W up to 64. Nonzero uses `0x63d36698`.
   This also rounds up to 64 when `(W+127) & 0x300` is nonzero. Otherwise
   it gives `((W+895) & 0xfc00) + 128`. [E1899](1899-avcam-still-extent-selector-routes.md)
   saw the latter rule on a still-image path.
4. The writer copies the buffer width to row +0x18 and reduces descriptor
   +0x3c to **one** at `0x6392a8d0` or **zero** at `0x6392a8e0`, both at
   row +0x2f. Row +0x36 is untouched in these windows. The packaged value
   is zero. A 0xa5 prefill survived and became a depth selector of one
   without changing the resulting ID. Separately, descriptor +0x38
   values 0..5 produced row +0x2e values 2, 0, 1, 6, 3, 4. All 24 tests
   crossing this field with two flag and two prior-depth values preserved
   the result for that flag.
5. The original setter `0x6392adac(1,1)` moved slot 1 at `0x643599fc`
   from 0 to 1 before the writer set it to 2. `0x6392add4` then selected
   index 1 at `0x6392b5e0`. With the slot disabled the row stayed untouched
   and the consumer returned, consistent with [E2556](2556-avcam-recording-geometry-tag-at-packaged-reset.md).
   A separate packing window `0x6392b610..0x6392b6c6` takes this index
   and a scratch metadata buffer. The buffer service between windows was
   not executed. The 60 bytes from `0x64359a44` reappeared at offset 64
   in an `SSYC` packet containing three entries. This extends the geometry
   writer and copy in [E1989](1989-avcam-recording-and-proxy-report-geometry.md)
   and [E2218](2218-avcam-frame-geometry-row-copy.md).
6. The original reader constructor, binding and extraction at
   `0x636309d8`, `0x63c163be` and `0x63c3cf5a` decoded the same bytes
   with the packet unchanged. In a separate call from `0x636a0d28` the
   timing code ran continuously through `0x6369edac → 0x63c3a4c6` and
   `0x6367644c → 0x63673f74` to the send boundary. All four entries saw
   the same pointer to the 60 bytes. The timing object uses the original
   initializer at `0x63c4137e` and a staged source selector of 1 in the
   argument to `0x63d5b396`. Ending the packer at `0x6392b690` left
   the first two entries intact but omitted the third. The timing code
   then branched to `0x636a0dec` before reaching any of the four entries.

For the 48 profile/key pairs, active size was held at 960×540 with AVC
row 127 and the same-channel driver state. Separately, all 256 possible
context +0x140 bytes were supplied directly. Zero gave input 6, RX width
960 and both buffer widths 960. The other 255 gave input 3, RX width 960
and both buffer widths **1152**. All AVC bodies were identical. At W=1922
the two buffer widths were 1984 versus 2176. The producer can choose a
larger width than the VCD minimum. With active size 1920×1080, the
two matching profiles +0x340 and +0x31c both reached the trigger on a
new channel with AVC row 43 and buffer width 1920, using IDs 6 and 3
respectively.

One conditional override matters. With the source flag set, the original
`0x6392ce1c → 0x63da85ec` path replaced 960×540 with staged 640×360,
set the width field to 640 and cleared descriptor +0x3c. Input 3 became
6 only when both bit 0 at `0x64333582` and the byte at `0x643cd7b4`
were set in the four controls. No case above establishes that the camera
chooses these keys or that every producer uses this YC path. VCD10's
broader reachability claim remains an inference.

## 2. Two MIPS checks precede the per-picture request

The common entry `0x800dbc24` runs the `0x800e3900` dispatcher through
`0x8019d490`. The group-zero response at `0x800dc834` goes to
`0xbf044020`. The pointer load uses **`0x8018da48 + 0x18*group + 8`**
(`lui 0x8019` plus signed `-0x25b8`). The base in VCD30 and
[E0873](0873-vcdcodec-boot-mailbox-vui-and-sabin-container-decode.md)
is one 64 KiB interval high. The earlier
[replay ledger](../vcdcodec-map/mips-cxd-e9668-01.jsonl) also records
`0x8018da48` for `0x800dc78c`.

- **Start 0x1e** goes through `0x80116378` to `0x80118c98` with `a1=0`.
  It checks B+0x48 before the buffer-width check. IDs 7 and 255 give
  `0x301e` in the helper and `0x8000371e` at the response register.
  The accepted width field is a multiple of 16 in [64, 65532], at least
  `round_up(w + (crop ? x : 0), alignment)`. The helper returns zero
  for accepted inputs. The upper limit follows from the unsigned comparison
  at `0x80118e00`. The earlier [E0868](0868-vcdcodec-c1c-mailbox-c2a-limits-and-c2b-vbb-decode.md)
  geometry bounds still apply.
- **Decode 0x28** uses `a1=1` at `0x80117c78`. Only this arm takes the
  B+0x49 range test at `0x80118e54`. Values 0, 2, 7 and 255 returned
  `0x351f`. Values 3 through 6 passed that check with B+0x48 set to 255
  and reached `0x3600` for the intentionally missing next pointer.
  All eight B+0x49 values passed the encoder's primary check. This corrects
  the unconditional output-format interpretation in VCD25.
- After the first response the manager runs the dependent checker and
  update functions via `0x8019d5bc + 16*CmdNum`. Start `0x800e4e1c`
  saves B+0 and B+0x48 at `0x802f0a00 + channel*16 + {0,1}`, and w/h at
  +8/+12. Picture **0x1f** first calls `0x80116ba4 → 0x80119420` and
  later `0x800e591c → 0x800e62a0`. The second check reads those saved bytes.

| P word with low bit set | When its alignment is checked | Observed rejection |
| --- | --- | --- |
| +0 | All inputs | First response `0x80003901` |
| +4 | ID 6 | `0x3902` |
| +8 | ScanMode 0 | `0x3903` |
| +0xc | ScanMode 0 and ID 6 | `0x3904` |

The two helpers form local errors `0x3001` and `0x3002..04`. At
`0x80116d84` and `0x800e599c` the callers OR a nonzero result with
`0x3900`. In the last three rejection paths, the first response was
**`0x80000000`**, then
`0x800dc2a4` was called with `a2=1` and `a3` equal to the indicated code.
No RX request was sent. An all-zero companion address passed even for
ID 6. The checks establish address alignment. They cannot establish
plane existence or any access to that address.

The 56 single-slot controls gave 24 rejections and 32 submissions. A
second sweep ended at dispatch. For each of the 16 subsets of slots,
it set one of bits 0..3 in every selected token, across both scan values
and all seven IDs. In 896 cases, 308 queued RX requests and 448, 32, 104
and 4 cases gave `0x3901`, `0x3902`, `0x3903` and `0x3904` respectively.
The first checked misalignment won. In the accepted cases each queued
address pair matched its source words, including unchecked low bits.

## 3. What enters the driver

The MIPS32LE image runs at `0x80000000` with the
[E3600003 CXD hooks](3600003-vcdcodec-cxd-mips32-custom-isa-and-unicorn-promotion.md).
The original code initializes the heap and message library at `0x80004368`,
`0x80007f94`, `0x800080d8`. It builds the adaptor, controller and driver.
Each case starts from the same initialized RAM, with channel 1, sequence
zero, constructed pool capacities, free segments and an uncontended lock.
The original BasicPool vtable `0x8019b84c` handles allocations. An empty
RX pool hit the real assertion at line `0x76a` with only the control update
queued. No allocation, send or receive return was supplied by the harness.

- The manager enters `0x800e1a8c` with mask `0xc`. The VBB adaptor
  `0x800eb744` dispatches start to `0x800ec284` and picture to `0x800ecb48`.
  At `adaptor + 0x188*channel`, +0x20 is the scan flag, +0x24 is the
  zero-extended input ID, +0x28 is the internal ID, and +0x2c through +0x40
  hold crop enable, x, y, width, height and buffer width in order.
- With AVC `S[0]=1`, `0x800f01f8` maps S+0x19 values 1/2 to 0/1.
  The adaptor combines this with S+0x1a as
  **`internal = 2*(ChromaFormat - 1) + BitDepth`**. Crossing the two
  selectors produced all four IDs. Chroma 0 and 3 passed the primary
  range check but asserted in this helper at lines `0x4a` and `0x51`.
  Chroma 4 and depth 2 failed earlier with `0x3849` and `0x384a`.
- On the tested picture path, ScanMode 1 gives one call to `0x800ebc88`
  with P+0/+4. ScanMode 0 gives two, from `0x800ecc8c` and `0x800eccf8`,
  using P+0/+4 then P+8/+0xc. Each call clears and fills a distinct
  64-byte request **R**. Both address slots travel even when only one
  was checked for alignment.
- Queue 6 receives the start `0x8306` (mask `0x20`), a picture update
  `0x8306` (mask `0x1000`) and one or two `0x8316` messages.
  `0x80101468` dispatches these messages. Queue 7 receives the corresponding
  `0x8302` and `0x8320` messages. The test checks the same handles at both
  ends. The driver classifier `0x8000afec` and table `0x8019ba54` select
  `0x800095c8` and `0x80009cb8`. The latter runs
  `0x8000b654 → 0x8000ca24 → 0x8000dd5c → 0x80009008 → 0x8000e6c0`
  on a passing branch, followed by `0x8000e7dc` writing one to `0xbf075010`.

| R offset | Value at submission | Register offset from `0xbf070000` |
| --- | --- | --- |
| +0, +4 | Input ID, internal ID | `0x5110`, `0x5100` |
| +8 | Input extent including enabled crop offsets, width rounded per format and height even | `0x5114` |
| +0xc | Original w/h each rounded up to 16 by the builder | `0x5104` |
| +0x10/+0x18 | Two P words for this request | `0x5120` / `0x5128` |
| +0x14/+0x1c | Same B+0x14 for both slots | `0x5124` / `0x512c` |
| +0x20/+0x24/+0x28 | x/y, original w/h, crop enable | `0x5130` / `0x5134` / `0x5138` |

For each pair the vertical value is in the high halfword. With a constructed
1922×1082 input and (2,4) offset, the input height was 1086 and the coded
extent 1936×1088. All seven submissions used the same four tagged P words
in this control. Each minimum minus 16 and each minimum plus 2 failed
with `0x3708`.

| Input | Alignment | RX width | Minimum accepted B+0x14 |
| --- | ---: | ---: | ---: |
| 0, 1, 2 | 32 | 1952 | 1952 |
| 3 | 64 | 1984 | 1984 |
| 4, 5, 6 | 2 | 1924 | 1936 |

At 1920×1080 with ID 5, buffer widths **1920, 4800 and 65520** all reached
both width registers unchanged and produced the same AVC body. Values
65532 and 65536 failed. At 32×16, 48 failed and 64 passed. Enabled odd
x or y failed with `0x3704/05`. With crop off, stale (3,5) entries produced
`0x5130=0x00060004` while the input extent stayed 1920×1080.
This path supplies no basis to interpret the numeric buffer width as
the physical bytes per line in [E0815](0815-a6400-cxd90045-10bit-pre-imola-donor-audit.md).

### Auxiliary words have a different source

`0x801037c8` takes buffer tokens from handles at a separate object's
+0x140/+0x144. `0x801048b8` transforms each token `t` according to
controller +0x24, derived from S+0x1c through `0x800f0104`. R+0x2c/+0x30
reach `0xbf073114/330c`. R+0x34 reaches `0xbf073410` without that scaling
on the tested branch. The eight mode controls gave the following arithmetic.

| EbcModeCD | Result per token |
| --- | --- |
| 0, 1 | `t` |
| 2 | `floor(t/2)` |
| 3 | `2*floor(t/3)` |
| 4, 5 | `4*floor(t/3)` |
| 6, 7 | `2*t` |

Division precedes multiplication. For example, mode 4 turned the staged
`0x12055000` into `0x18071554`. These transformations never scaled the
source addresses or the two width fields in the observations. They provide
no pixel packing ratio.

## 4. Two writers to 0xbf0751b0

The setup store at **`0x8000e290`** refutes VCD27's exclusivity claim.
B+0x19 goes to init +0x64, then to that store when init +0x68 is zero.
BypassMode 2 derives this flag from normalized chroma. The other branch
writes one to `0xbf0751c0` and skips the setup store.

For each picture, `0x80103e34` puts 3 for ScanMode 1 or the controller's
field phase plus one for ScanMode 0 into bits 17:16 at picture-object +8.
`0x801038ec` copies the two bits into **R+0x38**, passed as
`a3+0xc` by `0x8000cbe0`. The observed ScanMode 0 pair was 1 then 2.
Only for input != 6 and internal < 2 does VBB_RX use this selector.
It writes 2 for 1, 6 for 2, and 4 for 3. This corrects VCD43.
VCD03's predicate describes the per-request path. It cannot establish
whether hardware performs a conversion.

At fixed input 5, with B+0x19 = 7, bypass off and internal 1, the ordered
writes were **7 then 4** for a single request, **7 then 2, then 6** for
two requests. Input 6 or internal 3 left 7 intact. Without the setup write
or an overwrite the nonzero marker `0xa5c3e187` survived. A zero seen
after initialization cannot distinguish an explicit zero from no write.

## 5. Separate encoder consumer

The same manager invocation calls `0x800ed7f4 → 0x800ee244 → 0x800eedc4`.
Its helper `0x800ee5bc` receives **B+0** (ScanMode), not B+0x48 as labeled
in [E0877](0877-vcdcodec-string-xref-callgraph-and-non-avc-decode.md).
The following fields appear in the queue-4 `0x8342` AVC body.

| Body offsets | Observed values |
| --- | --- |
| +0x22/+0x23 | Boolean ScanMode twice |
| +0x2c/+0x2d | S+0x17/+0x18 profile and level |
| +0x2e/+0x2f | `ceil(w/16)-1`, `ceil(h/16)-1` |
| +0x30/+0x31 | S+0x19 minus one, S+0x1a |
| +0x39/+0x3b | Horizontal padding divided by two, vertical padding divided by two for chroma 1 or by one for chroma 2, with S+0x14 bit 0 clear |
| +0x3d | S+2 CodingStr |

The proxy task `0x800063f4` received this message. `0x80042e40 → 0x80043100`
forwarded all 168 body bytes unchanged to queues **5, 8, 9, 10, 12 and 14**.
Task `0x80005b8c` consumed queue 9 through `0x8002e44c → 0x8002d418`
(`mes_mng.cxx`). With matched scan/coding 1/1 or 0/0 it released the
message. A separate open-argument change produced 1/0 and 0/1. Even
after the primary checks, these reached original assert lines `0x86`
and `0x80` respectively. The harness stops at assertion entry.

## 6. Replays, negative controls and limits

The two extractions produced identical 46,431-byte JSON receipts with LF
line endings in normal and optimized Python 3.15.2, Unicorn 2.1.4. SHA-256
was `bb1e839c49e09ba283834f989646271139f064e6f30de1ab32d838dc58307de0`.
The receipt records one body hash per row after
checking equality for every input ID and both driver states. No guest code,
raw message or video bytes are included.

An additional firmware-enabled check of the older [E3600015 string
ledger](../vcdcodec-map/strings-e9900-01.jsonl) did not reproduce its
`0x80191b90` assertion argument from `0x800f56e0` on this host. The
[existing test](../../tests/test_vcdcodec_e9900_promote.py) failed
independently with all its local source and ledger inputs byte-identical
to base `c9acb6db`. This replay does not rely on that assertion or modify
the ledger. The cause of the discrepancy remains open.

The 148 original AVC rows yielded 125 with (chroma, depth) = (1,0) and
23 with (2,1). Twelve rows used ScanMode 0, six in each group. The matrix
used row dimensions, a buffer width rounded up to 64 and matched scan and
coding. It crossed seven input IDs with all keys in each of two driver states.
The stable comparison covers both ARM blocks except the single input ID,
the 0x20c-byte picture output and the entire queue-4 AVC body.

| Independently staged state | Row/ID cases | RX trigger writes | Cases reaching assertion line 0x17f |
| --- | ---: | ---: | ---: |
| New channel | 1,036 | 203 | 875 |
| Already configured, same channel and sequence | 1,036 | 1,120 | 0 |

The trigger count includes both requests for each two-field picture that
reached the driver. On a new channel the setup code at `0x80008db8` wrote
the depth selector to `0xbf073100`. In plain RAM, `0x8000900c` read that
value back. Zero led to the real assertion at `0x8000cd10` before VBB_RX,
accounting for **125 × 7** cases. No read hook supplied readiness. The
same-channel cases started independently with a matching sequence and
skipped setup. They did not resume a failed run. These outcomes depend on
register semantics which have not been verified on hardware.

The initial nonzero words at `0xbf073100/3300/3200/3400` were fixture
values. Clearing each separately produced setup assertion line `0x16c`
or same-channel assertion line `0x17f` with no RX trigger. A nonzero
register marker and ordered store checks distinguish missing writes from
explicit zero. The test checks the destination of the branch-likely at
`0x80118e44` because a Unicorn code hook can fire for an annulled slot.

**Scope of execution.** The harness supplies the ARM object graph, logger
BSS state, timing, video descriptor tokens and VCD command envelopes.
It enters the original functions in a fixed order with fresh stacks and
carries forward the guest RAM. It stops start processing at the report
entry `0x800dc2a4`. For the message consumers it uses the guest queue
routines, original dispatch tables and explicit bounded task entries.
There is no full RTOS scheduling, response delivery, cache-coherence model
or video hardware. Exploratory task 8 and 10 entries without an active
RTOS task reached the task-ID assertion in `0x80092128` (line `0x63`).
Their forwarded messages are counted only at enqueue. The next physical
questions are which profile keys and input buffers a stock mode supplies,
which address slots are actually fetched, and the sample layout and precision
at that boundary. The [existing precision check](../../tools/research/verify_10bit_lsb.py)
remains necessary for any claim beyond eight bits.
