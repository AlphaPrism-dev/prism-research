# E2300034 - Replay six record-pointer sort helpers with the original comparator

2026-12-15. Sony ILCE-6400 2.00 updater, ELF32 ARM libmpr.so, 12,740,352 bytes, SHA-256 40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12. Shard M9R. Offline only; no camera or USB device was used.

Six DECOMPILED M9R functions are the libstdc++ `std::sort` helpers instantiated for an array of four-byte record pointers with a function-pointer comparator. Each was entered directly in Unicorn at load bases 0x02000000 and 0x06000000 with the comparator 0x0092cb09, which is the value the literal 0x92d80c gives the driver 0x92d7f8 (E2300030). In 484 cases per base every run returned to the sentinel with SP and r4-r11 preserved. The final pointer array, the guard words on both sides, the unchanged records and the exact number of comparator calls all matched an independent Python port of the same algorithms. Every decoded instruction of each helper ran. No call was stubbed.

| ELF VA | Index span (bytes) | Instructions | Algorithm | Arguments | Cases |
| --- | ---: | ---: | --- | --- | ---: |
| 0x0092d3cc | 50 | 20 | `__unguarded_linear_insert` | r0 = last, r1 = comp | 108 |
| 0x0092d3fe | 28 | 13 | `__unguarded_insertion_sort` | r0 = first, r1 = last, r2 = comp | 66 |
| 0x0092d53c | 36 | 16 | `__pop_heap` | r0 = first, r1 = last, r2 = result, r3 = comp | 40 |
| 0x0092d560 | 56 | 23 | `__heap_select` | r0 = first, r1 = middle, r2 = last, r3 = comp | 108 |
| 0x0092d5ba | 30 | 11 | `__partial_sort` | r0 = first, r1 = middle, r2 = last, r3 = comp | 108 |
| 0x0092d5fe | 78 | 35 | `__move_median_first` | r0 = a, r1 = b, r2 = c, r3 = comp | 54 |

The names are the libstdc++ algorithm names that match the observed behaviour; the library has no symbols for these rows.

## What each helper does

- **0x92d3cc** saves `*last` and, while `comp(saved, *(last-1))` is nonzero, moves the left neighbour one slot right. It stores the saved pointer in the hole. There is no lower bound check, so a smaller element must exist to the left.
- **0x92d3fe** calls 0x92d3cc for every slot in `[first, last)`.
- **0x92d53c** moves `*first` into `*result` and sifts the old `*result` in from index 0 through 0x92d466 (`__adjust_heap`, E2300030) over `last - first` elements.
- **0x92d560** builds a heap over `[first, middle)` with 0x92d4f8. For each later slot whose record compares below `*first`, it calls 0x92d53c with that slot as `result`.
- **0x92d5ba** calls 0x92d560, then tail-calls 0x92d598 (`__sort_heap`) over `[first, middle)`.
- **0x92d5fe** makes up to three comparator calls on `*a`, `*b` and `*c`. It swaps the median into `a` through 0x92d5f2 (`iter_swap`), or leaves `a` alone when it already holds the median.

The indirect calls are at 0x92d3f2 (`blx r8`), 0x92d57e (`blx r5`) and 0x92d610, 0x92d618, 0x92d620, 0x92d62a and 0x92d632 (`blx r3`/`blx r8`). The heap code they reach also calls the comparator.

## Method

The tool `tools/research/libmpr_sort_helpers.py` builds on `elf_linked_specs.Machine`, which maps the relocated library with its `DT_NEEDED` closure. It keeps every fail-closed hook of that machine: SVCs, unbound imports, kuser helpers, faults, unapplied relocations, writes to the library's writable segments and reads of its startup data all stop or fail the run. The only change is that an indirect `BLX` is admitted when its target register holds the original comparator entry. Any other target stops the run as `indirect-call`.

The fixtures are 32-byte records in the layout the comparator reads (E2300030): `A`, the digits `0000`, five zero bytes, a signed halfword at +10, five zero bytes and 15 zero bytes. Only the halfword at +10 varies. Before the cases run, the original comparator is called on all 1,681 ordered pairs of a 41-record probe set covering the extreme and middle keys and one tie. It must return nonzero exactly when the left key is lower. That makes "lower halfword at +10" the oracle's "less" for these fixtures.

The oracle builds each expected result and comparator-call count with Python ports of the GCC 4.x libstdc++ `__unguarded_linear_insert`, `__unguarded_insertion_sort`, `__push_heap`, `__adjust_heap`, `make_heap`, `__pop_heap`, `__sort_heap`, `__heap_select`, `__partial_sort` and `__move_median_first`. The cases are:

- linear insert over sorted prefixes of 1 to 12 records behind a minimal sentinel;
- insertion sort over 0 to 40 records behind a one- or three-record minimal prefix;
- pop_heap over heaps of 1 to 20 records built by the oracle's `make_heap`, with `result` at `last - 1` or beyond `last`;
- heap_select and partial_sort over every `middle` of arrays up to 12 and sampled `middle` values up to 47;
- move_median over all 27 key orders of three records, ties included, in two slot layouts.

The seed is fixed (2300034) and the cases include equal keys.

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above first. Then, from the repository root:

~~~powershell
python -m tools.research.libmpr_indexer build <updater>/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so --out artifacts/analysis/libmpr-map
python -m tools.research.libmpr_sort_helpers verify
python -m tools.research.libmpr_sort_helpers verify --reverse
python -m unittest tests.test_libmpr_sort_helpers -q
~~~

The tool reads the updater tree from `libmpr_process_scope.DEV`. Both verify runs rebuild the ledger [`docs/libmpr-map/sort-helper-contracts.jsonl`](../libmpr-map/sort-helper-contracts.jsonl) byte for byte. Its SHA-256 is e206557e173a87992188ee4d4b1ec4497404b8212ab6c99fe96cdafd22fbc3ce, and the second run takes the cases in reverse order. Observed on Windows with Python 3.14, Unicorn 2.1.4 and Capstone.

Three negative controls were run by hand and each failed closed:

- An oracle with one extra swap in move_median failed at 0x92d5fe with a different final order.
- An oracle that counted one extra comparator call failed at 0x92d3cc on the call count.
- Admitting a different comparator address (0x92c9e8) stopped 0x92d3cc at the `blx r8` at 0x92d3f2 with `indirect-call`.

The test module repeats the last two when the updater tree is present.

## Grade change

M9R functions: DECOMPILED 2,024 to 2,018 and SPEC_READY 32,553 to 32,559; LOCATED stays 271. The six addresses are recorded in the M9R shard `functions.states` with this evidence. Overall libmpr maturity (raw and curated) moves from 98.9040 % to 98.9059 %.

## Assumptions and limits

- The records are synthetic, and only the +10 key varies. The comparator's other key fields are E2300030's subject, not this record's.
- The functions are entered directly with arguments that meet the libstdc++ preconditions: a smaller element left of `first` for the unguarded helpers, and a valid heap for pop_heap. Behaviour outside those preconditions was not tested.
- The comparator is the one the 0x92d7f8 driver loads. Whether other callers pass these helpers a different comparator was not searched for.
- What the sorted records are in camera terms, how often each path runs on a camera, and sort stability are not established.
- MP4 muxer and 3:2 Open Gate: this slice does not move either question. The helpers order record pointers and touch no box, geometry or encoder field.

## Still open

The other M9R functions around this cluster (0x92d144, 0x92d21c and 0x92d810 LOCATED, 0x92ccaa DECOMPILED) call into the file-system and directory layer and were not replayed. A survey for this session found that nearly every remaining non-SPEC_READY libmpr function or export reaches one of three things. The first is an indirect call through a client-supplied object or callback. The second is an import with no provider in the firmware trees (for example the `ff4_l_vurec_*` MP4 helpers and the `DvAvi*`/`Dvd*` plug functions). The third is an OSAL message call. A zero-stub replay of those needs a model of the client object or the missing provider.
