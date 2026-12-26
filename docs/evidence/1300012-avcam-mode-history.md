# E1300012. A mode-state comparison with three saved QEMU frames

2026-12-26. Verified offline on the ILCE-6400 v2.00 updater with three
hash-checked [E8146](8146-dfeout-resource-mask-lifetime.md) inputs.

An independently initialized guest reproduces the complete 124-byte
selector and sequencer region and the three released flags for both
preview and recording. A second experiment supplies **individual report
sources** from each saved frame. The original HS code reads and submits
twelve halfwords and reaches the same completion. In a third experiment
ten of 392 path decisions change between the preview and recording
contexts. Two inputs account for all ten differences under the tested
controls.

## Inputs and setup

Use the [E1300011 directory and kernel setup](1300011-avcam-mode-directory-and-replies.md#inputs-and-setup).
The optional `--history` argument points to E8146's `dfeout-qemu-8143`
directory. The QMP files cover 24 MiB from physical address
`0x035c6000` in the historical emulator. They are read as data at ORIL
base 0x635c6000. Execution uses the checked updater. Bytes in the
executable region from the end of the first page to 0x63dd6000 must
also match the saved files. No service links or executable bytes are
imported from a snapshot.

| File under HISTORY/run60 | Required SHA-256 |
| --- | --- |
| preview60.bin | `5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6` |
| rec60a.bin | `98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1` |
| rec60b.bin | `ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d` |

```sh
set -eu
out=$(mktemp -d)
python -m tools.research.avcam_mode_sequencer --dev "$DEV_A" --timer-counter --history "$HISTORY" > "$out/a.json"
python -m tools.research.avcam_mode_sequencer --dev "$DEV_B" --timer-counter --history "$HISTORY" --reverse > "$out/b.json"
cmp "$out/a.json" "$out/b.json"
python - "$out/a.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
expected = "8cfd9e87d66d3734a6edeb7013aae829c1338cbb7ec1594a13e98980a7ed3e13"
if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != expected:
    raise SystemExit("Unexpected sequencer receipt")
PY
```

The two local extractions reproduced JSON SHA-256
`8cfd9e87d66d3734a6edeb7013aae829c1338cbb7ec1594a13e98980a7ed3e13`
with LF output on CPython 3.15.2 and optimized CPython 3.13.18, Unicorn
2.1.4, pyelftools 0.33. The reverse flag reverses preset, script,
combined mask, route and historical directory traversal. Mode commands
and CS rows are [related to the display tests](https://github.com/AlphaPrism-dev/prism-research/pull/1646).
No code from that change is required.

## Comparison before importing any history

The [cold guest](../../tools/research/avcam_mode_sequencer.py) starts with
its own image and the checked package preset. State 0x77 and request
0x3003 select transition row 246. State 8 and request 0x3001 select
row 320. The verifier sets the prior state and generation explicitly.
Matching responses for this first comparison are generated from each
original command array, before consulting the historical values.

| Compared field | Preview | Both recording samples |
| --- | --- | --- |
| Generation before → after | 3 → 4 | 5 → 6 |
| Selected path / script | 0x63e8261c / 0x63e7f610 | 0x63e82782 / 0x63e80eda |
| First frame command | 0x0102 | 0x0109 |
| Cursor / length | 12 / 13 | 12 / 13 |
| Completion, then second read | 0x3003, 0 | 0x3001, 0 |
| Released mode | 2 | 9 |

The two complete directories, the command halfword at F = 0x64350f04,
the CS bytes at F+0x1018, the 124 bytes starting at 0x643305d0 and
the three bytes at 0x6448f9f6 compare equal. The state comparisons include
the selector, generation, script pointer, cursor, every command and every
response. SHA-256 of the concatenated 124 and three bytes is
`c74d7a521cce7f525039ba365589d0a3edc4a5567dc7516c77977385134693c8`
for preview and
`9719b38c43f05cf069935af0dbc1951af95879ecdc061d8a7267ccc0774f41c6`
for recording. The input state and generation were chosen to reproduce
those observations. They are not independent predictions of the earlier
user action or an assertion that the route was unique.

## Real response aggregation from saved producer fields

A separate guest runs the request through the first wait. Only then
does the verifier supply the per-module fields, four buffer pointers,
the selector control at 0x642fea94, the source override flags and the
HS phase inputs listed in `collect_replies`. All 127 comparison bytes
are checked unchanged by that import. In particular neither the 26-byte
target array nor the 26-byte reply array comes from a capture. One of
the source halfwords, slot 5, remains in the frame that the original
getter sequence just constructed.

1. The request byte at F+0x3270 is 1 in rec60a. In preview60 and rec60b
   it is 0. The latter two take the branch to 0x63926c94 with no reports
   and no progress. The saved inputs have a counter divisor word of 8,
   phase limit 4 and initial counter and phase zero in those two samples.
2. In those two cases six explicitly invoked `int_HS` prefixes at
   `0x63925480..0x639254ce` advance the saved counter from 0 to 6. The
   original phase update executes at 2, 4 and 6. At phase 3 the store
   at `0x639254ca` raises the request. This is a fixed-count experiment
   following [E0557](0557-qemu-a6400-hs-root-order-passes-step-12.md).
   It does not replay the interrupt source, durations or intervening
   handler bodies. No prefixes are required for rec60a.
3. The window at `0x63926ada..0x63926c78` calls the original setter
   `0x638e8430` for zero-based slots 0, 2, 1, 3, 4, 6, 8, 10, 9, 11,
   5 and 12 in that order. Slot 7 remains zero. Twelve halfword stores
   at `0x63d380f6` populate the response array. The window then executes
   the diagnostic at `0x63d38228` and the real poll at `0x638e8444`.
   The two calls to the completion getter verify delivery to the local
   cell and one-shot consumption. The same 127-byte comparison passes.

| Change to the input halfwords | preview60 | rec60a | rec60b |
| --- | --- | --- | --- |
| None | completes | completes | completes |
| First source 0x64351f28 = 0x0100 | held | held | held |
| Final source 0x64354168 XOR 1 | completes | held | held |

The original masks 0x017f and 0x197f distinguish the final source.
These controls alter only the private RAM inputs. An attempt to enter
the upstream VD_Sequence calculation with insufficient state reached an
unbound semaphore request at `0x635dced0`. The table therefore reports
what the HS aggregator does with **available** producer values. It cannot
establish how each module generated its value or when it published it.

## Which path actually changes?

The [selector experiment](../../tools/research/_avcam_mode_paths.py)
uses fresh initialized guests. Fourteen declared BSS pages supply the
callback context. The 124-byte control region and generated directory
are excluded from the import. Every row receives its own source and
request from the stock path directory. The two mutable imager words
at 0x641e43dc and 0x641e43e0 are restored across rows. The verifier
checks the only observed writes in ORIL data, including the two imager
stores on rows 254 and 258.

Each of the 392 pairs is present in `0x63d38194`. The same sources
with a missing 0xffff request fail. `0x63d381c0` calls 334 distinct
original functions. The result ID, selected list, last element, every
intermediate element, cursor advance and terminal predicate are checked
at `0x63d3821c`, `0x63d38206`, `0x63d38210` and `0x63d381f6`.
The two recording samples agree on all indexed results.

| Selected path length | 1 | 2 | 3 | 4 | 5 | 9 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Preview | 198 | 137 | 42 | 12 | 2 | 1 |
| Each recording sample | 196 | 141 | 40 | 12 | 2 | 1 |

The sorted per-row tuples contain the index, source, request, callback,
result ID, list pointer and returned states. SHA-256 of their compact
JSON representation is
`08e5cc1d0e6315c59b87553344684f123a899778ad34875ffacdff97ff722106`
in preview and
`f01c5da6bcbdd91070ef4e9a02a576bc929cb8c2951835e07f3959876a72acc9`
in both recording contexts.

Ten rows differ. For each of them, in each of the three contexts, the
verifier exhausts the sixteen combinations of four fields taken from
that capture or the opposite context. The fourth field is a pointer,
so the referenced data remain in the receiving context. These 480 cases
separate two effects.

| Discriminating input | Preview → recording | Changed directory indices | Example |
| --- | --- | --- | --- |
| Byte at 0x64353597 | 0 → 1 | 97, 98, 106, 107, 239 | State 0x11, request 0x3014 selects [0x13] or [0x13, 0x2a]. |
| Word at 0x64330680 | 1 → 0 | 43, 44, 49, 240, 244 | State 2, request 0x3012 selects [0x29, 0x11] or [0x11]. |

The other inputs are the word at 0x64351044 and the pointer at
0x6434ca8c. Swapping them did not change these ten decisions. That is
a bounded result for this corpus. There is no assignment of global
meaning to either discriminator.

## Boundaries and failed trials

- The decoder counts 665 successive state pairs per capture, including
  the transition from the supplied source. The direct transition directory
  contains 273 distinct matching pairs in preview and 269 in recording.
  Six occurrences per capture have no direct row. Two are self-steps at
  0x20. The other four are 0x20 → 0x1b, 0x20 → 1, 0x6c → 0x5f and
  0x61 → 2. A path return alone does not demonstrate a completed mode
  transition or a missing implementation.
- With only a cold frame vector, 28 callback invocations encountered
  missing context. A partial import left 12 invocations incomplete.
  Two cases initially stopped on
  protected imager data. The final experiment allows those two identified
  stores in the private guest and checks every destination, PC and width.
  Reversing row order reproduces the result.
- These are separate original-code experiments with explicit prior states,
  supplied replies or captured input fields. There was no physical camera
  access, fresh QEMU boot, external sensor or real-time scheduling test.
  The next target is an independently executed producer for each reported
  halfword, followed by a full scheduled transition with the same records.
