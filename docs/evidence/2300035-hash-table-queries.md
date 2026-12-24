# E2300035 - Replay four hash-table queries with the original default hash

2026-12-15. Sony ILCE-6400 2.00 updater, ELF32 ARM libmpr.so, 12,740,352 bytes, SHA-256 40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12. Shard M9R. Offline only; no camera or USB device was used.

A generic chained hash table lives in M9R code at 0x2519c6 to 0x252026. Four of its DECOMPILED query functions were replayed in Unicorn at load bases 0x02000000 and 0x06000000. Each replay used the table's original default hash, installed by the library's own setter. All 854 cases per base returned to the sentinel with SP and r4-r11 preserved, and every result matched an independent oracle. No call was stubbed.

| ELF VA | Index span (bytes) | Instructions | Operation | Arguments | Cases |
| --- | ---: | ---: | --- | --- | ---: |
| 0x00251a2c | 102 | 43 | find the link for a key | r0 = table, r1 = key, r2 = &slot | 209 |
| 0x00251b88 | 42 | 19 | contains | r0 = table, r1 = key, r2 = &flag | 215 |
| 0x00251cd2 | 46 | 20 | update the value only if the key exists | r0 = table, r1 = key, r2 = value | 215 |
| 0x00251d00 | 48 | 22 | lookup | r0 = table, r1 = key, r2 = &found, r3 = &node | 215 |

The library has no symbols for these rows; the operation names describe the observed behaviour.

## Table layout (from the original code)

- **Header (0x24 bytes)**, written by the constructor 0x251ac8:
  - +0 key size
  - +4 value size
  - +8 bucket count
  - +0xc bucket array of bucket-count words
  - +0x10 node pool
  - +0x14 to +0x1c zero
  - +0x20 hash function
- **Default hash.** The constructor stores the literal 0x251b44, which holds 0x2519c7 (Thumb 0x2519c6). The setter 0x251b48 stores the same literal when its function argument is null and returns 0.
- **Node**, as the insert path 0x251bb2 builds it: +0 next, +4 key bytes, then the value bytes at +4 + key size.
- **Hash 0x2519c6.** It computes h = 17 and then h = 37·h + byte over the key bytes in 32-bit arithmetic. It stores h mod bucket count, computed with libgcc `__aeabi_uidivmod`, and returns 0.

## What each query does

- **0x251a2c** hashes the key through the call at +0x20 (`blx r3` at 0x251a3e). It starts at the bucket's word and walks the chain, comparing all key-size bytes of each node with the key. It stores the address of the link that holds the matching node, or of the chain's null link, and returns 0. It has no null-key check; its callers check the key first.
- **0x251b88** returns 6 for a null key. Otherwise it stores 1 when the key is present and 0 when it is absent.
- **0x251cd2** returns 6 for a null key. When the key is present it copies value-size bytes into the node through 0x251a0a (`memcpy`). When it is absent it changes nothing. It returns 0 in both cases.
- **0x251d00** returns 6 for a null key. When the key is present it stores 1 and the node address. When it is absent it stores 0 and leaves the node output untouched.

## Method

The tool `tools/research/libmpr_hash_table_ops.py` builds on `elf_linked_specs.Machine` (the relocated library with its `DT_NEEDED` closure) and keeps its fail-closed hooks. It adds two declared relaxations:

1. An indirect `BLX` is allowed only when its target is the original hash 0x2519c6. Any other target stops the run.
2. A computed jump is allowed only inside libc `memcpy` (libc+0x601c0, 816 bytes) and libgcc `__udivsi3` (libgcc_s+0x2660, 604 bytes). The next executed instruction must lie in the same routine, or the run stops. This plays the role for those library routines that `tbb`/`tbh` tables already play inside libmpr.

**Declared fixture.** The table header and node chains are written by the host in the layout above. The original constructor allocates through a per-thread memory-context registry (0x24ff68 looks up `pthread_self()` in a table that 0x24ffb0 builds with its own allocator and mutexes); this replay does not model that registry. The hash pointer at +0x20 is not written by the host: the original setter 0x251b48 is run with a null function first, and the replay checks that it installed 0x2519c7.

**Fixture tables.** Six tables:

| Key size (bytes) | Value size (bytes) | Buckets | Keys |
| ---: | ---: | ---: | ---: |
| 1 | 2 | 2 | 6 |
| 4 | 4 | 1 | 5 |
| 4 | 8 | 7 | 20 |
| 8 | 4 | 16 | 30 |
| 13 | 12 | 31 | 40 |
| 16 | 16 | 3 | 25 |

Nodes are inserted at chain heads. The keys are random but fixed by seed 2300035.

**Queries.** Each query uses three kinds of key:

- every stored key;
- eight absent keys;
- for each of the first six stored keys (fewer when a table holds fewer), an absent key that differs only in the last byte and falls in the same bucket, where such a byte exists.

The null key is used for the three queries that check for it.

**Checks.** The oracle computes the bucket and the expected link, flag, node pointer and copied value independently. Each case checks:

- the status and the four output words;
- exactly one hash call per non-null key;
- the copied value for a present key;
- an unchanged header, bucket array and node set.

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above first. Then, from the repository root:

~~~powershell
python -m tools.research.libmpr_indexer build <updater>/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so --out artifacts/analysis/libmpr-map
python -m tools.research.libmpr_hash_table_ops verify
python -m tools.research.libmpr_hash_table_ops verify --reverse
python -m unittest tests.test_libmpr_hash_table_ops -q
~~~

Both verify runs rebuild [`docs/libmpr-map/hash-table-query-contracts.jsonl`](../libmpr-map/hash-table-query-contracts.jsonl) byte for byte. Its SHA-256 is 796df7155ce43ccc1f3ffbbcf0fc95db4b9521af98db302df143998feda7a2b6, and the second run takes cases in reverse order. Observed on Windows with Python 3.14 and Unicorn 2.1.4.

Three negative controls failed closed:

- An oracle with every bucket shifted by one failed at 0x251a2c.
- Admitting 0x2519f2 instead of the hash stopped 0x251a2c at its `blx r3` with `indirect-call`.
- Shrinking the admitted jump ranges to 8 bytes stopped 0x251cd2 inside libc `memcpy`.

The test module repeats the first two when the updater tree is present.

## Coverage

Every decoded instruction of 0x251b88, 0x251cd2 and 0x251d00 ran. In 0x251a2c one instruction, 0x251a84 (`mov r8, r0`), never runs. It keeps a nonzero status from 0x251a22, and that routine always returns 0 (`movs r0, #0`). The hash 0x2519c6 also always returns 0, so its error branch at 0x251a42 is never taken. The ledger records 0x251a84 as unexecuted, and the replay fails if any other instruction is missed.

## Grade change

M9R functions: DECOMPILED 2,024 to 2,020 and SPEC_READY 32,553 to 32,557 relative to main f84a955cf; LOCATED stays 271. The four addresses are recorded in the M9R shard `functions.states` with this evidence. libmpr maturity (raw and curated) moves from 98.9040 % to 98.9052 %. Together with E2300034 (PR #1529), which promotes six other rows, it would be 98.9072 %.

## Assumptions and limits

- The header and chains are host-built in the layout the constructor and insert code use. Whether stock tables ever hold chains in the fixture orders is not shown.
- Only the default hash was exercised. Callers that install another hash with 0x251b48 were not searched for.
- What these tables store in the camera is not established. The caller 0x2457b8 (via 0x243958 and 0x243aa0) is in the same code block.
- MP4 muxer and 3:2 Open Gate: this slice does not move either question.

## Still open

The insert 0x251bb2 and remove 0x251c2a (both DECOMPILED) allocate and free nodes through the pool 0x251efc/0x251f6a/0x251faa. That pool's bitmap is created through the same memory-context registry. Replaying them without host-built pool internals needs the registry modelled: `pthread_self` TLS, the mutexes, and the allocator 0x2e729c.
