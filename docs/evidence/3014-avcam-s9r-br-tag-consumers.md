# E3014 - S9R `BR` tag has no static consumer on `dd8f8d0c`

2026-11-30. Offline static analysis of the packaged ILCE-6400 2.00 updater. No
camera, USB or network. Input `artifacts/qemu-a6400/inputs-a/av-cam.bin`,
16,803,048 bytes, base `0x635c6000`, SHA-256
`dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209`. Index
`loop/scratch/avcam-map/avcam_map.sqlite` (image SHA in `meta`). capstone 5.0.7.

This record keeps shard `S9R_residue` item `BR` at `LOCATED`. It cannot be
promoted to `DECOMPILED`: `DECOMPILED` requires reading an enclosing consumer
body, and the exhaustive searches below find no code that reads the table. The
44 `BR` strings are name fields of a data-only descriptor table. This record also
re-derives the stale `90d515cf` note's addresses for `dd8f8d0c` and replaces its
open question ("the code that reads this table" was never searched) with a
completed, negative search.

## String set and index coverage

The `BR` tag is exactly the 44 `string_tag` rows with `tag = 'BR'`, from
`0x63f17dab` `[BR]uc_pwm_mode` through `0x63f18092` `[BR]suc_CPU_Brake2`.

| Index relation | Rows |
| --- | ---: |
| `string` rows tagged `BR` | 44 |
| `string_ref` rows for those strings | 0 |
| `string_pointer` rows whose pointer is a `BR` string | 44 |
| `string_pointer` row locations | each record start `0x64556ae8 + 16*i` |

The 44 `string_pointer` rows are the table's own name fields. There is no
`string_ref` row and no pointer row outside the table.

## Descriptor table on `dd8f8d0c`

44 consecutive 16-byte records at `0x64556ae8..0x64556d98` (end-exclusive
`0x64556da8`). Observed layout `{word0 = name VA, word1 = size (1/2/4),
word2 = 0, word3 = global/base VA}`; all 44 `word2` are zero.

| Record | Address | word0 name | word1 | word2 | word3 |
| --- | --- | --- | ---: | ---: | --- |
| first (`BR`) | `0x64556ae8` | `0x63f17dab` `[BR]uc_pwm_mode` | 1 | 0 | `0x64319efc` |
| last (`BR`) | `0x64556d98` | `0x63f18092` `[BR]suc_CPU_Brake2` | 1 | 0 | `0x645b090f` |
| before | `0x64556ad8` | `0x63f15cb4` `dummy` | 0 | 0 | 0 |
| after | `0x64556da8` | `0x63f180a5` `uc_SetBearLatch_LatchChange_StepperCam` | 1 | 0 | `0x6431a40c` |

43 of the 44 `word3` values are globals in the contiguous BSS block
`0x64319efc..0x64319f3b` (with natural-alignment padding at `0x64319f06..f07`,
`f15..f17`, `f25..f27`); the last record's `word3` is `0x645b090f` in `.data`.
The table is embedded in a larger descriptor region: a `dummy` record directly
precedes it and the `uc_SetBearLatch_*` records directly follow it, matching the
old note's structure.

## Negative search for a consumer

Each method was run independently by one worker over the raw bytes and re-run by
one independent read-only verifier; all four worker results passed with no
invented or omitted address (one off-by-8 table end in a worker was corrected to
`0x64556da8`; it changes no hit).

| Method | Result |
| --- | --- |
| Aligned 4-byte words image-wide equal to a `BR` string VA | 44, all at `word0` of `0x64556ae8 + 16*i`; 0 elsewhere |
| Unaligned byte-offset words equal to a `BR` string VA | 1 coincidental (`0x63aa8bc9 -> 0x63f17e48`), formed by Thumb code bytes, not a pointer |
| Aligned words equal to any record start `0x64556ae8 + 16*i` | 0 |
| Aligned words equal to the table base or in `[0x64556000,0x64557000)` | 0 |
| Code `MOVW`/`MOVT` raw decode, `[0x635c6000,0x63de465a)` | 28,671 `MOVW`, 4,305 `MOVT`, 4,303 pairs, 662 resolved constants in the data window; 0 in `[0x64554000,0x6455a000)`, 0 at `0x6455xxxx` |
| `MOVT` high-half pages adjacent to the table | `0x6454` = 0, `0x6455` = 0, `0x6456` = 1 (`0x6374db58`, r11, resolves to `0x64565118`, not the table) |
| 16-bit `ADR` (`ADD Rd,pc`) targets in `[0x64540000,0x64560000)` | 0 of 10,593 decoded |
| PC-relative `ADD.W`/`SUB.W` targets in `[0x64540000,0x64560000)` | 0 of 3,347 sites |
| Aligned data words in `[0x64540000,0x64560000)` | 3,488 words / 2,052 distinct values; 0 with word VA or value in `[0x64556000,0x64557000)` |
| Nearest referenced base vs table | `0x64557cd4` (`0x645c4394`), 3,900 bytes from the table end; only `0x64557cd4`/`0x64557cdc` fall within a single Thumb add/sub immediate (max 4,092), and both are raw data-word values not loaded by any literal pool, `MOVW`/`MOVT` or `ADR` |
| `LDR`-literal pools (16-bit, 32-bit `LDR.W`, A32 check) with a word in `0x6455xxxx` | 0 |
| Aligned references to the 44 `word3` globals outside the table | 0/44 (each value appears only in its own `word3` slot) |

No alignment method, no PC-relative constant materialisation and no reachable
data base addresses the table. Because a consumer cannot be found, the `BR`
strings and their globals remain static metadata in this image (the likely
reader is outside `av-cam.bin`, which this checkout cannot supply).

## Stale `90d515cf` note correction

The old note's field layout `{name, size, 0, pointer}` is correct, but every VA
in it belongs to `90d515cf` and is stale on `dd8f8d0c`:

| Field | `90d515cf` | `dd8f8d0c` | Shift |
| --- | --- | --- | --- |
| first string | `0x63f008a2` | `0x63f17dab` | `+0x17509` |
| table start | `0x64537a08` | `0x64556ae8` | `+0x1f0e0` |
| first global | `0x642fd754` | `0x64319efc` | `+0x1c7a8` |
| last `word3` | `0x6459135b` | `0x645b090f` | `+0x1f5b4` |

## Conclusion

`BR` stays `LOCATED` on `dd8f8d0c`: the 44 strings and their descriptor table
are fully located and attributed, but no static consumer exists in `av-cam.bin`.
No `DECOMPILED`/`SPEC_READY` claim is made because no consumer body was read.
Future loops should not re-run absolute-pointer, `MOVW`/`MOVT`, `ADR`,
`LDR`-literal or single-`add/sub` base+offset searches for this table.

## Shard evidence

| Worker | Shard | Verifier | Result |
| --- | --- | --- | --- |
| W1 | absolute/unaligned pointer scan, record/base/word scan, index counts | V1 | PASS (table end corrected to `0x64556da8`) |
| W2 | raw `MOVW`/`MOVT` pair resolution and 16-bit `ADR` | V2 | PASS |
| W3 | base+offset reachability and `LDR`-literal pools | V3 | PASS |
| W4 | record layout, boundary records, global-reference and index counts | V4 | PASS (alignment-padding caveat) |

Scratch sources (gitignored): `loop/scratch/avcam-map/br/` (`w{1..4}.json`,
`v{1..4}.json`, `recon.py`, `recon2.py`, `recon3.py`, `recon4.py`).
