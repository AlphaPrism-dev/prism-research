# E3600018. Replaying all sixteen Wave 4b codec strings from declared inputs

2026-12-26. Verified offline on the ILCE-6400 v2.00 updater. Addresses
are MIPS32LE guest virtual addresses.

The [Wave 4b ledger](../vcdcodec-map/strings-e9900-01.jsonl) is
reproducible **with additional object fields for seven rows**. The two
engines agree on the diagnostic PC and all four arguments for each of
the fifteen function-entry rows. The remaining row constructs a string
address across an original semaphore call. Following the error branch
also produces a real assertion with that address.

This corrects the replay conditions of
[E3600015 §3.2](3600015-vcdcodec-mbp-boot-warmup-rec-dag-v4-and-hoisted-strings.md).
The original addresses, recorded fills, arguments, ledger bytes, grades
and denominators remain intact. The extra fields below are constructed
inputs. The experiment cannot recover the earlier guest's residual RAM.

## Inputs and setup

Run from the project root using the pinned Python dependencies. Use
`python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe`
if a local extraction is needed. Set `ROOTFS` to its
`firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked` directory.
The read-only command writes JSON to stdout. The existing promoter
without a mode flag has different, file-writing behavior.

```sh
set -eu
export VCD_FIRMWARE_BIN="$ROOTFS/codec/vcd_firmware.bin"
out=$(mktemp -d)
python -m tools.research.vcdcodec_e9900_promote --replay-strings forward > "$out/forward.json"
python -O -m tools.research.vcdcodec_e9900_promote --replay-strings reverse > "$out/reverse.json"
cmp "$out/forward.json" "$out/reverse.json"
python - "$out/forward.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
expected = "a962d6c1cf66d0b092469446de703853ec2323301cfdb0dbd48abea39819f600"
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != expected:
    raise SystemExit("Unexpected VCD string replay")
PY
python -m unittest -q tests.test_vcdcodec_string_replay tests.test_vcdcodec_e9900_promote
```

For independent candidate discovery build a private index from the same
image and its 58 SABIN containers. This step takes longer. It checks the
newly discovered rows against the ledger before replaying the controls.

```sh
set -eu
python -m tools.research.vcdcodec_indexer build --vcd "$VCD_FIRMWARE_BIN" \
    --sabin-dir "$ROOTFS/sabin" --out "$out/index" --map-out "$out/shards"
export VCD_MAP_SQLITE="$out/index/vcdcodec_map.sqlite"
python -m tools.research.vcdcodec_e9900_promote --replay-strings rediscover > "$out/search.json"
cmp "$out/forward.json" "$out/search.json"
```

| Input or result | Size or scope | SHA-256 |
| --- | --- | --- |
| `vcd_firmware.bin` | 5,445,340 bytes, SW_VER_12_21_31_0 | `18b06ba859d7849c702b3d77c9e86c9141f29b70c0989aa036758dc8f1c09cb2` |
| Search input | Sorted function addresses and address/text pairs, compact ASCII JSON | `3ee5e42a330f1a788144f255f8c9abc6f93964f021ef206d46a200fde70ebcb0` |
| Original and rediscovered ledger | 16 rows, 1,652 bytes | `d9b18b0749f37398757e40c8e2512227967c255a2b6d26377bf25fd20d0f487b` |
| Normalized receipt | 7,690 bytes, LF | `a962d6c1cf66d0b092469446de703853ec2323301cfdb0dbd48abea39819f600` |

Two extractions gave the same receipt in forward order on CPython 3.15.2
and reverse order on optimized CPython 3.13.18, both with Unicorn 2.1.4.
Both fresh indexes also reproduced it by rediscovery. Each extraction
passed 52 tests across the ISA, E0887 replay, promotion and new control
modules with the firmware supplied.

## The earlier failure

On the unmodified base `c9acb6dba7`, setting `VCD_FIRMWARE_BIN` and running
`python -m unittest tests.test_vcdcodec_e9900_promote.LiveUnicornE9900SpotTests`
failed for `0x80191b90` via `0x800f56e0`. The old test reused a guest,
ignored exceptions and accepted any diagnostic hook with a matching
argument. Fresh isolated trials reproduced thirteen rows in Unicorn.
Five of those depended on low addresses. The strict Python address
model exposes seven failed loads in six distinct functions.

| Original entry | First unsupported load under the old inputs | Explicit replacement fields |
| --- | --- | --- |
| `0x800f56e0` (two rows) | `0x800f5740` reads 0x20 | Empty output cells, a primary index and a pair descriptor |
| `0x80028a40`, `0x8003070c`, `0x80043b28` | `0x80028a78`, `0x80030744`, `0x80043b60` read 0 | A pointer to a halfword holding message ID 15 |
| `0x80156dd8`, `0x80158f00` | `0x80156dfc`, `0x80158f24` read 0x3c | A parent pointer at object +0x54c4 or +0x4a68, then a null command pointer at parent +0x3c |

In the first case, the fill covers 0x4000 bytes per buffer. The pointer
`0x82008000` lies beyond those bytes. Its first word is zero, leading
to the load at 0x20. A permissive trial later stopped at
`0x800f58cc` with an invalid read. In the message cases the original
image's first halfword is 15. Supplying this number in a declared
object removes the accidental dependence on address zero. All seven
old failures remain checked as negative controls. No guest fault can
qualify a row.

## Original execution and controls

The [replay](../../tools/research/_vcdcodec_string_replay.py) uses the
existing Wave 4b boot state, including the three MBP warmup entries
`0x804e0424`, `0x804e0484` and `0x8052a914` with a 200,000-instruction
cap each. They must reach the return sentinel. Four MBP words at
`0x80532518`, `0x80532524`, `0x8053bc5c` and `0x80541d80` contribute to
the 292-word fixture. The UCP ready bank includes 0x370 set to 1.
The stack begins at 0x83ff0000. Each trial restores registers and
modified guest pages. Named fields follow the original fill and warmup.

The search examines 6,786 active functions from 11,764 indexed entries.
Of 1,937 strings, 1,491 were already verified and 404 excluded. The
remaining 42 yield 54 candidate function starts. A reference execution
must reach a declared stop before Unicorn attempts a witness. Each
function-entry trial is capped at 6,000 steps. The first visit to a
nonterminal logger can be checked separately. For a later endpoint
the interpreter starts over at entry and executes through earlier calls.
Both engines use the existing CXD custom instructions. They share that
decoder. Python step counts and Unicorn hook counts have different
delay-slot accounting.

The [control harness](../../tools/research/_vcdcodec_wave4b_controls.py)
checks actual argument registers and the in-guest NUL-terminated bytes.
Fourteen rows stop before `0x80006cec` and one before `0x804e11ec`.
The MBP branch at `0x8052ba18` reaches six instructions from
`0x8052bcdc` through the call's delay slot at `0x8052bcf0`. These lie
inside the Wave 4 search extent and beyond the generic ISA inventory's
IMG2 endpoint. Only this measured block supplements the replay ranges.

### PairSeg checks two counts in sequence

The original function consumes one primary count at `0x802edf28`. The
two secondary tests at `0x800f5a00` and `0x800f5a30` use the same
second counter, `0x802edf30`, for the declared object. The initial
primary count is 1. The second count is an isolated RAM control. Its
values do not imply a corresponding active kernel semaphore.

| Secondary input | Guest endpoint | Remaining secondary count |
| ---: | --- | ---: |
| 0 | Assertion line 0x53 | 0 |
| 1 | Assertion line 0x54 | 0 |
| 2 | Before output store at 0x800f5a4c | 0 |
| 3 | Before output store at 0x800f5a4c | 1 |

Both errors pass `0x80191b90` and `0x80191bac` in a0 and a1. Reaching
the store does not establish a completed allocation.

### Message ID and parser controls

The three callers each pass the halfword via a branch delay slot to
`0x80008344`. At `0x8000821c` the guest compares unsigned ID minus one
with 22. For IDs 1 through 22 the empty-input fixture reaches the caller's
own diagnostic at line 0x5da, 0x1fa or 0x1a2. IDs 0, 23 and 0xffff
instead reach the common line 0x77 with a0 equal to 0x801706b0.
These 75 trials supply no message or successful receive.

A second control gives each parser a command and a payload. Both then
return normally with saved registers and stack intact. The first reads
payload +8 and masks with 0xc00. The second extracts bits 23 and 24 at
the same offset. They return whether either selected bit is set. Both
engines agree for zero, each single bit, all bits, the mask and its
complement, 36 inputs per function. These 64-step trials use no warmup.

### The semaphore string crosses a call

The direct window starts at `0x8011b8a4` and executes through the
`addiu` at `0x8011b8bc`, capped at 128 steps. It includes a real call to
`0x800f1590` with semaphore ID 1. The guest constructs `0x80170144`
in a0. Extending the same window to 512 steps distinguishes construction
from use. With no pending waiter and an initial count of 1, the native
limit check at `0x800f16f4` produces −43. The guest passes the string,
file pointer `0x80170094` and line 0x16d to the SPU diagnostic.

An initial count of zero permits one signal. With s0 equal to zero the
guest reaches `0x8011b8dc` without asserting. With s0 equal to one a
second signal reaches the same limit and diagnostic. All four combinations
leave a count of one. This starts inside the routine. The preceding
queue and scheduler state has not been demonstrated.

The next boundary is production of the live object fields and semaphore
state by the runtime. No camera, hardware queue, physical timing, video
stream or complete codec boot was involved.
