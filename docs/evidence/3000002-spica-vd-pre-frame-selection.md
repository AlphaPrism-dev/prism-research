# E3000002 - VD_Pre snapshot consumers and the movie frame selector

2026-12-26. ILCE-6400 v2.00. Verified offline. SPICA F01, U-05 **partial**.

**The YC callback reads the preceding word at `0x64355f20`.** It supplies
the DCV parser. The 16-byte SPICA record starts at `0x64355f24`. None of
seven publisher/worker replays read those 16 bytes. Replacing just those
bytes changed no other final writable byte or boundary register. This
excludes these windows only.

The two [E8146](8146-dfeout-resource-mask-lifetime.md) recording samples
contain queued movie tasks, both cached tap pairs and a matching unit-0
control record. A separate replay of their original code follows the
primary pair to channel `0x34` across explicit service gaps. These are
**1920×1080** inputs. No scheduled 4K run, DMA read, completion or image
effect was observed. The [verifier](../../tools/research/spica_frame_replay.py)
extends [E3000001](3000001-spica-movie-tap-aif.md).

## Two adjacent fields

The recording samples have four active cache names under `/usr/sabin/`,
`spica_musashi_mov_{y,c}_tap_step{1,2}.bin`, with offsets 0 and 48,000
and sizes 48,000 and 40,000 per owner. The words at `0x6434c424` and `0x6434c45c`
are `0x11e28c00/0x11e3e400`. Each address is paired with length `0x157c0`
(88,000) at the primary, HS and VD_Pre tap slots and at `0x64393ab8`.
Preview has zero records. Equal values alone cannot identify the reader.

| Path | DCV pointer | SPICA address/length pairs |
| --- | --- | --- |
| Load manager | `0x6434c27c`, owner word `0x6434c2a0` | `0x6434c400`, two owners |
| VD_Pre writer | `0x639294ae` → `0x64351e40` | `0x639295a0` → `0x64351e44` |
| Copy load / store | `0x63d3d5cc / 0x63d3d5d0` | `0x63d3d5da / 0x63d3d5dc` |
| Snapshot subobject `0x64355978` | `+0x5a8 = 0x64355f20` | `+0x5ac = 0x64355f24` |

The published vector at `0x6434cc3c` points to `0x64355978` through `+8`.
The windows `0x63929432..0x6392944e`, `0x63929452..0x639295b4` and
`0x639295b8..0x639295ea` run on shared RAM, excluding CPU tracing and
`tmonitor_write`. All end addresses here are exclusive. Both filename
pointers for DCV resolve to `/usr/sabin/dcv_psf_table_movie.bin` in REC.
`0x63d3cb34` reads the cached backing address `0xfe0f5e00`.

## Following all seven publications

Each trial takes one of the separate post-event windows in E3000001.
Six copy all 188 vector bytes and one retains the vector pointer. Each
reaches `0x63d404c4` with a 28-byte request
`[0x63cd60bb, 0, callback|1, 0, 0, 0, 0]` and timeout zero. Queue `0x27`
uses a separate send suffix at `0x637b4c9a` after stopping at `0x637b4c8e`.
The saved byte at `0x641f3716` stays zero. No `ref_flg` result is supplied.

The saved owner invokes `0x6394002c` via `0x63cd6a96`. At `0x63d209f0` the
receive arguments name the same queue and timeout `-1`. As in the
[E8153](8153-dfeout-iif-stream-mode-publication.md) fixture, the harness
copies the produced packet into the independent receive buffer. The
window from `0x6394004a` dispatches through `0x63cd60be`. No queue
delivery or worker scheduling is claimed.

| Publisher | Queue | Callback | Last boundary | Reads, preview / either REC |
| --- | --- | --- | --- | ---: |
| `0x639295ee` | `26` | `0x63b8c7e4` | `0x635dced0`, semaphore wait | 72 / 72 |
| `0x6392961e` | `27` | `0x637b462c` | `0x6376319e`, before reading `0xf3c300e0` | 8 / 9 |
| `0x63929652` | `2a` | `0x63bcc114` | `0x63bcc65c`, after `0x63bc9018` returns | 32 / 32 |
| `0x63929686` | `28` | `0x63ace524` | `0x635dced0`, semaphore wait | 18 / 18 |
| `0x639296ba` | `31` | `0x639a2af0` | `0x635dcf5c`, clear-event arguments | 83 / 86 |
| `0x639296ee` | `29` | `0x63bf95c0` | `0x635dcf5c`, clear-event arguments | 14 / 14 |
| `0x63929724` | `32` | `0x63be40c8` | `0x63a590aa`, before reading `0xf2406018` | 1 / 1 |

Queue IDs are hexadecimal. Counts include publisher and worker reads
starting in the first `0x700` bytes of the snapshot subobject. For queue
`0x32` the sole read is the publisher's. A separate overlap check includes
reads or writes crossing either edge of the tap record. Each of the 21
trials has a control replacing the four snapshot words after the copy.

### What changes the YC result

1. The vector at `0x64363114` supplies the subobject through `+8`.
   `0x639699f6` reads `+0x5a8`. `0x639699fa` writes `0x64361344`.
   `0x6395c422` reads it into the DCV calculation. In preview this word
   is zero and `0x6395c980` bypasses the search.
2. In REC, `0x6395c9b8` calls `0x63d41b74` with that pointer in `r3`.
   The address is outside the capture. The harness explicitly maps the
   extracted movie table there, read-only. The first byte load is at
   `0x6395b084`. The 104 reads cover exactly `[0, 0x90)` of the file.
   The search returns zero and writes two equal triples at `0x643618c4`,
   each `(base+0x90, base+0x29e8, base+0x29e8)`, with extent `0x2958` at
   `0x643618b8`. This refines the file-loading description in
   [E0604](0604-av-cam-dcv-psf-spica-ram-addresses-and-prototypes.md)
   and [E0609](0609-av-cam-4k-dcv-dynamic-reload-proof.md). These windows
   parse a supplied buffer. They do not establish a file open or read
   of the coefficient payload.
3. Relocating just the DCV owner to `0xfe1f5e00`, or changing only the
   snapshot pointer after the copy, moves all six output pointers by
   `0x100000`. The primary DCV word stays unchanged in the second control.
   The SPICA tap record stays unchanged in both.
4. The worker targets `0x64361390 + 0xeb4 * (byte[0x64494a78] XOR 1)`.
   `0x639a2b20` changes the index from 1 to 0. In independent VD_Post
   `0x63925bf0..0x63925c3a`, a clear bit `0x40` at `frame+0x1014` lets
   `0x63d3d104` bind `primary_vector+0xb0` to `0x643613d4`. Replaying
   the first VD_Pre window imports the six pointers at `0x64353f60`.
   Setting that bit **after** the worker suppresses the binding store.
   REC A keeps `0x64362288` and the old pointers. REC B already points
   at `0x643613d4` and sees the new pointers even without the store.
5. For a negative control set subobject byte `+0xa3` and
   `[published_vector[+4]+0xc]` to 1 after the copy. The publisher now
   reaches the same `(0x11, 0xffffffbf)` clear-event arguments directly,
   with no vector copy, send or bank change.

## Which frame and which task

The primary vector is `0x6434ca54`. Its `+8` points at `0x64351898`.
In the VD_Pre windows starting at `0x639286a0` and `0x63928a38`,
`0x638fadca` takes the count from `0x64353574`. The call at `0x63928ae0`
clamps it and `0x63928ae8` writes 4 in preview or 2 in REC to
`0x64351948` (subobject `+0xb0`). This is distinct from the vector's own
`+0xb0` above. `0x638f7a0e` reads it and the resulting parameter byte
`+0xe94` is zero. Changing only the current mode word `0x6434cb50` to 8
after the update check clamps the count to zero and selects `0x6434c998`.
Its saved `+8` still aliases `0x64351898`.

The descriptor calculated at `sp+0x2b8` and the active one at
`0x6434cb50` can disagree. The constructor writes 89 of 92 bytes.
Offsets `6, 7, 0x1b` retain the stack fill. All 89 written bytes match the
active descriptor on unchanged inputs. In REC the load at `0x638f707c`
uses GOT offset `0xff0` for zero or `0x1944` for nonzero.

| REC input changes | Candidate mode / split | Candidate callback | New task callback |
| --- | --- | --- | --- |
| None | 5 / 0 | `0x63913404` | `0x63913404` |
| Frame word `+0x9bc = 4` | 19 / 2 | `0x63917084` | `0x63913404` |
| Same and frame byte `+0xa61 = 1` | 19 / 2 | `0x63917084` | `0x63917084` |
| Byte `+0xa61 = 1` and `byte[0x643334f8] = 2` | 5 / 1 | `0x63917084` | `0x63917084` |
| Same and `byte[primary_vector[+0x54]+0x5d] = 1` | 5 / 0 | `0x63913404` | `0x63913404` |

With the update enabled the earlier call at `0x639286d0` also builds a
descriptor at `0x64350ea0`. On the two changed paths `0x63928994` enters
`UpdateModeState`, `0x639233b2` copies it to the active slot and `0x639233e6`
writes job 4 at `frame+0xf60`. These probes still produce 1920×1080.

The independent VD_Sequence suffix at `0x63923984` supplies the active
callbacks to `0x638f8fb0`. Original free-list operations, parameter setup
via `0x638f79fc` and task construction share RAM. The spin-lock calls at
`0x63d3bcac`, `0x63d3bcc0`, `0x63d2039e` and `0x63d203b2` are outside the windows.
The new stage-0 task reaches `0x63d208b6` before the enqueue lock.
No later stage is assigned to it.

### Existing queue entries and the frame counter

The list at `0x6434b9d8` contains five REC tasks. The sort called at
`0x638a8a5a` changes their stage order from `1,2,4,2,3` to `1,2,2,3,4`.
Each stage-2 member (`0x6431d81c`, `0x6431d7dc`) is tested separately as
`r7` at `0x638a8a88`, without simulating a dequeue or an earlier job.
The indirect path via `0x63d26150` reaches `0x63913404` with the original
task. Its parameter points to job 4 and selects the primary vector.

* The saved count N is `0x2e8` or `0x372`. Resource 11 at `0x6433de38`
  has `+0x14/+0x18 = (N+1, N+2) << 8`. The requested start at
  `0x638f3f00` is one frame early. SyncGet returns zero and the movie
  callback returns 5 before reading the taps.
* In paired counter controls, run `0x63924b7a..0x63924bac` with the saved
  timestamp and passive `0xf3402098` set to N or N+1. Other clock inputs
  are zero. `0x638f5392` writes the count used at `0x6391349c`. Repeating
  N reproduces the rejection. N+1 admits requests for resources
  `11,33,16,36,20` (decimal). `0x638f4cf4` writes 3 and 4 to stack
  offsets `0x4b0/0x4bc` and handle 1 to parameter `+0xe08`, initially
  0 or 1. The uninterrupted dispatch reaches `0x635dd780` before
  `dmm_direct_call` for opcode 12, unit `0x293`, key `(N+2)<<8`.
* Separate trials stop before that request at `0x6391513a`. They reuse
  `r4/r5/sp` and the original stack operands in `0x63915ad2..0x63915c4a`
  and a window from `0x63915c4e`. DMM, intervening setup and the RC call
  are unverified. With diagnostic level 3, the tap reads precede the
  unavailable service at `0x635dd4bc`. With level 0 the code writes
  length 88,000 to `0xf3811324`, address `0x11e28c00` to `0xf3811320`
  and control 2 to `0xf3811300`. Changing only the first
  tap owner before VD_Pre changes the programmed address to `0x25100000`.
  Replacing the snapshot alone leaves the original address. All 28
  programming trials, including the ratio controls below, end at
  `0x635dd200` on image channel `0x35`.

### Two selector results in one movie call

The two calls to `0x6398e880` can disagree. Only the first determines
the tap address written in these windows. The frame key is a word at
`0x6434c8b0`. In `0x63d3cdc6` a change of key moves the current 24-byte
row at `0x6434c880` to `0x6434c898` before the new row replaces it.
`0x6392d7fa` reads the new numerator. The AIF store at `0x639afa88`
precedes the second key check in `0x63d3cda4`. Its key is unchanged.
`0x63920fd0` reads the retained row for the later calculation.

| REC perturbation under the N+1 counter fixture | Result at `0x6398ef3a` | Tap address | Later result at `0x6398f0f4` |
| --- | ---: | --- | ---: |
| None | 0 | `0x11e28c00` | 0 |
| Task parameter `+0xd04/+0xd08` set to 97/64 | 1 | `0x11e3e400` | 0 |
| Only the old current row set to 97/64 | 0 | `0x11e28c00` | 1 |
| Same old row, key pre-set to N+1 | 0 | `0x11e28c00` | 0 |

Each row held for both tasks in both samples. With the repeated key,
the shift at `0x63d3cdda` disappears and the retained ratio stays 16/16.
The last selector result alone would misidentify the programmed pair.

## Inputs and setup

Use the repository Python environment and local ILCE-6400 v2.00 files.
The three private 24 MiB samples start at QEMU PA `0x035c6000`. Restore
the exact [E8146 captures](8146-dfeout-resource-mask-lifetime.md#stock-preview-and-recording-on-the-full-system-emulator)
as `preview60.bin`, `rec60a.bin`, `rec60b.bin`. A fresh capture is not
interchangeable. The verifier checks all five sizes and SHA-256 values
before and after replay. The updater files are the E3000001 ORIL image
(16,674,456 bytes, SHA-256
`90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`)
and `nflasha15_unpacked/sabin/dcv_psf_table_movie.bin` (10,728 bytes,
`1e7f6bb2842bc828143473ae4f9e39e3ceaa407bb1e003215d237014b82d2004`).
The E3000001 index was used read-only for discovery. Replay needs no index.

Set `DEV_A` and `DEV_B` to the two extracted `0700_part_image/dev` directories.
Set `RUN60` to the directory holding the three authenticated snapshots.
Use the same Python environment for both runs. The receipt includes the runtime version.

```sh
set -eu
python -m unittest -q tests.test_spica_tap_replay tests.test_spica_frame_replay
out=$(mktemp -d)
python -m tools.research.spica_frame_replay "$DEV_A" "$RUN60" > "$out/a.json"
python -m tools.research.spica_frame_replay "$DEV_B" "$RUN60" > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
python - "$out/a.json" <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import sys
report = json.loads(Path(sys.argv[1]).read_text())
digest = sha256(json.dumps(report["trials"], sort_keys=True).encode()).hexdigest()
if digest != report["trials_sha256"] or digest != "d5e3a80ef1589573aa70efa92c06731ef51d4a35cbd4529d69f04ecdffc15a3f":
    raise SystemExit("Unexpected SPICA trials")
PY
```

Unicorn 2.1.4 runs the original updater code. The data overlay is
`[0x64040000,0x645a21e4)`. Service slots and GOT retain updater values.
The observed profile rejects writes into the GOT on the page shared
with runtime data. Both profiles compare that page's GOT bytes with the
image. No SPICA tap payload is mapped. Unspecified GPRs are poisoned.
Each window has a 40,000-instruction ceiling, 100,000 for worker dispatch.

Both extracts and an optimized Python 3.15.2 repeat gave identical JSON.
Python 3.13.18 differed only in its version field. There were **107 trials
and 703 windows per profile**. Each observed run matched a run without
observation hooks on boundary registers, CPSR, final writable RAM and
passive registers. The four snapshot words are checked separately.
The trial digest was `d5e3a80ef1589573aa70efa92c06731ef51d4a35cbd4529d69f04ecdffc15a3f`.
The PC/mode/width digest was `942a4d15930ece8d05c87b2ac79972fc58c18f75c6113ac2dd6d1116c9323712`.
All 41,620 executed starts matched the saved instruction bytes. Collect
the `seen` dictionaries in `verify` to reproduce the independent decode. The
[E3000001 LLVM check](3000001-spica-movie-tap-aif.md#inputs-and-setup)
matched their widths (25,020 narrow Thumb, 16,378 wide Thumb, 222 ARM,
325 additional IT slots consumed for decoding).

Early probes hit unmapped DCV data and unsupported service calls.
A zero-filled stack also hid three unwritten descriptor bytes. The
recorded stack fill is `0xa5`. Repeating `verify(dev, run60, stack_byte=...)`
with `0x5a` and zero preserved every reported outcome. Zero added five
formatter instruction starts at `0x63abbafc..0x63abbb0c`. The failed
exploratory windows are excluded from the counts.
