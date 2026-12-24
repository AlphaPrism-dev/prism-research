# E2300009 — `libmpr.so` Wave 2: 2-Hop `ConStream` + `.init_array` Warmup, Acyclic Split-Vtable & 3-Level `Fea-MMgr` Chain, Real `mp4lib_io_ops` Callback Replay, and Strict Tarjan SCC Closure

- **Date:** 2026-12-13
- **Status:** Verified offline via Unicorn 2.1.4 + Capstone recursive-descent CFG + strict bottom-up Tarjan SCC closure (`REC_DAG_CLOSED_V3`) with zero fabricated returns for `libmpr.so` code and strict rejection of `"U"`, `"V"`, `"S"`, NULL-guard-only early returns, and unverified POSIX/device/thread I/O PLT callees.
- **Scope:** `#libmpr` Exported C++ API (`3,020` symbols, 20% weight) and `.ARM.exidx` Functions (`37,576` functions, 30% weight). Zero edits to `abi_items`, `tags`, `imports`, `curation_e9659.json`, or any `#vcdcodec` file.

## 1. Inputs & SHA-256 Identities (`ILCE-6400` 2.00)

- `libmpr.so`: `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` (`12,740,352` B)
- Live `im.elf` QEMU snapshot (`artifacts/analysis/libmpr/im_snapshot/`):
  - `im_maps.txt`: `sha256:8129c35e7c3659fb6c1b62a1eca0c3a89e0560edc5c5e2676c58dd7733b8090f`
  - `libmpr_rw_live.bin`: `163,840` B, `sha256:cb7e0e51d1854e219f2994e36a080aa8cfe8e9223614fdf84f0ff49dd3b55d83`
  - `libmpr_bss_live.bin`: `831,488` B, `sha256:6f2cff3abff20059041828c74a2a8071a7150cf3ecd4b34dc3a6f37dd33f9916`
  - `im_heap_live.bin`: `278,528` B, `sha256:81247ac40ae05a2965ccbe179b55a23c39809900c2b194775148ccd24d85a37f`
  - `im_extra_pages.bin` + `im_extra_pages.json`: `1,515,520` B (`272` live page runs), `sha256:d390c28d85b05b1263e8d60c69f622e7b60c3b8ba42481dc34a74f1d3c86708c`
- **Tool, Tests, Ledgers & Receipt (all LF):**
  - Tool: `tools/research/libmpr_wave2_promote.py`
  - Tests: `tests/test_libmpr_wave2_promote.py`, `tests/test_libmpr_object_replay.py`
  - Pinned additive ledger: `docs/libmpr-map/linked-internal-wave2-index.json` (`2,957` B, `sha256:5a4b18e441308fd4f441c78873b7c6be5664c49847844b71ced32a2ea2c542a7`) + `docs/libmpr-map/linked-internal-wave2-01.jsonl` (`2,788` rows, `326,588` B `< 1.4 MiB`, `sha256:523894c3f39166c24d5cd9b904feb4fbe2a36ae23b7a9e7246862dc2f95a37fb`)
  - Receipt: `artifacts/analysis/libmpr/wave2_promote_receipt.json` (`37,440` B, `sha256:b3fcb999c32e0982e3bce9e887ad043143d6294c1a70ed7ca1d58de12d1e3d1a`)

## 2. Root Causes Identified & Resolved (`[O]` Observations)

1. **2-hop derived `ConStream` singletons + `.init_array` static constructors (`[O]`):** In `E2300007`, 1-hop `ConStream` warmup (`98/155`) missed derived `ConStream` subclasses whose zero-arg singleton initializers call a subclass constructor (`0x008f8758`, `0x007e7640`, `0x008add98`, `0x007cd3e0`) which in turn calls `ConStream::ConStream` (`0x007cb0a4`). Expanding warmup to 1+2-hop callers (`142/231 -> R`, committing dirty pages only on clean `R`) plus all `711/711` `.init_array` static C++ constructors (`0` failures) natively initializes derived logging singletons (`0x008f8b88`, `0x007e79b4`, `0x008ae148`, `0x007cd62c`) and slashes `0x007cb0c4` null-stream faults by >95%.
2. **Cyclic object-arena infinite loops & short class-vtable over-indexing (`[O]`):** `E2300007`'s `obj-vtable-2lvl` arena linked `obj0 -> obj1 -> ... -> obj7 -> obj0` in a cycle (causing linked-list/tree walks such as `AviMMgrIf::NewUsb/Ssd/Flash/Ms/HddAviMMgr` to hit the instruction budget `B`) and placed short 10–30 slot class vtables on all 8 arena objects (causing member sub-object calls at larger slot offsets to read `.rodata` string bytes past the short vtable). `LiveSnapshotMachineV3` introduces acyclic split-vtable arenas (`obj0` receives `class_vt` or `MMgrIf 0x00b0cb78`; `obj1..obj7` receive 282-slot `BgmMMgrIf 0x00b0a0a0`; leaf objects `obj2..obj7` carry zeroed members to terminate list/tree walks cleanly) plus 128-byte pointer stack arguments (`32` words) for by-value struct parameters (e.g., `MPR::EntryCondition`).
3. **3-level `Fea-MMgr` real-vtable indirection (`[O]`):** `FeaMediaAcsr` (`31/31`), `FeaCore`, `FeaHighlight`, `FeaIf`, and `MprIf` resolve `mediaId` through `0x0054101c -> 0x007af0a0`, which loads `r0 = [mediaId + 0x24]` and calls vtable slot `+0x18` expecting a live `MMgrIf*` pointer. On `BgmMMgrIf 0x00b0a0a0` / `MMgrIf 0x00b0cb78`, slot `+0x18` (`0x007adbf2`) returns constant `0x2c`, causing downstream dereference faults at `0x0000002c`. Wiring `[obj0..3 + 0x24]` to `obj5` equipped with unmodified `.rel.dyn` vtable `0x00a5b6a0` (`slot +0x18 = 0x005db9c6`: `ldr r0, [r0, #4]; pop {r7, pc}`) or `0x00a5b898` (`slot +0x18 = 0x005dbbd6`) returns `obj6` (real `MMgrIf 0x00b0cb78` / `BgmMMgrIf 0x00b0a0a0`) cleanly through unmodified firmware code.
4. **Real `mp4lib_io_ops` callback tables & enum/size argument profiles (`[O]`):** Unmodified `libmpr.so` functions invoking C callback structs or callback member pointers (`0x0080002e`, `0x00800004`, `0x007ffe74`, `0x00818f04`, `0x00818f1a`, and callers) faulted jumping into non-executable data (`0x40240000`/`0x40280000`) under pure vtable arenas. Supplying unmodified `libmpr.so` `mp4lib_io_ops` table B (`0x007e8bac`, 13 real callbacks including `0x00837c53`) alongside real `mp4lib` FileStream vtable `0x00b1a480` (`cb-mp4-b1`, `cb-mp4-b2`, `vt-cb-mix`) and non-NULL enum/length argument tuples (`(A0, 0, A1, A2)`, `(A0, 1, A1, A2)`, `(A0, A1, 16, A2)`) executes unmodified callback and buffer-handling paths cleanly while keeping all `args-zero`/`this-obj-zero`/`obj-zero` baselines strictly excluded from `nontrivial_r` (`outs[3:]`).
5. **Fail-closed gate (`[O]`):** Every promoted row in `linked-internal-wave2-01.jsonl` (`2,788` rows) and `wave2_promote_receipt.json` (`116` exports) has zero `"U"`, `"V"`, or `"S"` outcomes across all 16 profiles; both `LIVE_VTABLE_V3_REPLAY` (`>= 3` total `R` and `>= 2` non-trivial `R` in `outs[3:]`) and strict Tarjan SCC `REC_DAG_CLOSED_V3` over all `37,576` recursive-descent CFG functions unconditionally reject `POSIX_IO_BLOCKED_PLT` (excluding early-error-return POSIX-I/O callers such as `0x004a9da4`) and any `"U"`/`"V"`/`"S"` outcome.

## 3. Command, Promotion Counts & Proof-Class Breakdown

Command:
```powershell
python -m tools.research.libmpr_wave2_promote --jobs 8
python -m tools.research.libmpr_dashboard --out docs/libmpr-map
python -m tools.research.render_libmpr_status --write
```

- **Warmup:** `ConsoleLog::Init (0x007cbd80) -> R`, `ConsoleLog::GlobalInit (0x007cc8ac) -> R`, 1+2-hop `ConStream` initializers `142/231 -> R`, `.init_array` static constructors `711/711 -> R`.
- **Exports promoted (`DECOMPILED -> SPEC_READY`):** `+116` (`LIVE_VTABLE_V3_REPLAY = 95`, `REC_DAG_CLOSED_V3 = 21`; `2,771 -> 2,887 SPEC_READY`, `133 DECOMPILED`).
- **`M9R` functions promoted:** `+2,570 SPEC_READY` (`954 D -> S`, `1,616 L -> S`; `LIVE_VTABLE_V3_REPLAY = 2,017`, `REC_DAG_CLOSED_V3 = 553`) plus `+218 L -> D` (`LIVE_VTABLE_V3_PARTIAL`).
- **`M1A..M2F` functions synced from `SPEC_READY` exports:** `+112 D -> S` (`M1B +23`, `M1C +33`, `M2A +10`, `M2C +9`, `M2E +27`, `M2F +10`).
- **Total functions promoted to `SPEC_READY`:** `+2,682` (`31,948 -> 34,630 SPEC_READY`, `998 DECOMPILED`, `1,948 LOCATED`, `0 UNMAPPED`).

## 4. Before -> After Metrics (Wave 1 `d13258381` -> Wave 2 `E2300009`)

| Metric | Weight | Raw Before | Raw After | Active Denom | Curated Before | Curated After |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 100.00 % | 100.00 % | 12 | 100.00 % | 100.00 % |
| Exported C++ API | 20% | 96.70 % | **98.24 %** | 3,020 | 96.70 % | **98.24 %** |
| `[TAG]` Subsystems | 15% | 91.70 % | 91.70 % | 910 (`88` excl.) | 98.15 % | 98.15 % |
| `.ARM.exidx` Functions | 30% | 90.49 % | **95.05 %** | 37,576 | 90.49 % | **95.05 %** |
| External `UND` Imports | 20% | 80.15 % | 80.15 % | 297 (`289` excl.) | 100.00 % | 100.00 % |
| **Overall** | **100%** | **91.27 %** | **92.95 %** | — | **96.21 %** | **97.89 %** |

## 5. Remaining Gaps & Claim Discipline

- **Remaining `#libmpr` functions/exports gaps (`[U]`):** `133` `DECOMPILED` exports, `998` `DECOMPILED` + `1,948` `LOCATED` functions. Major honest boundaries include cross-thread `MprEvent::Wait` (`0x003571f0` -> `0x00721da6` waiting on `pthread_cond_wait` `[0x00c9e7f8]`), direct POSIX/device/thread I/O (`POSIX_IO_BLOCKED_PLT` / `S`), dead/unbound `SHN_UNDEF` imports (`U`), and bespoke stateful IPC/encoder/playback multi-object graphs.
- **Backlog delivery discipline (`docs/map/CLAIM_DISCIPLINE.md`):** Dashboard coverage percentages do not deliver Tier 1 backlog unlocks (`U-01`..`U-14` remain unchanged; `F02` runtime non-16:9 `tkhd` clip-close store and `F05` remaining `CXD90045` bodies stay open).

## 6. Verification Receipts

- `python -m py_compile tools/research/libmpr_wave2_promote.py tests/test_libmpr_wave2_promote.py tests/test_libmpr_object_replay.py`: PASS
- `python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map`: `libmpr shards ok: raw={'abi': 12, 'exports': 3020, 'tags': 998, 'functions': 37576, 'imports': 586} (92.95 %), curated={'abi': 12, 'exports': 3020, 'tags': 910, 'functions': 37576, 'imports': 297} (97.89 %)`
- `python -m tools.research.render_libmpr_status --check`: PASS
- `python -m tools.research.knowledge_map check`: `knowledge map OK`
- `python -m tools.research.claim_coverage --check`: `OK 14 outcomes (delivered=2 partial=12 untouched=0 blocked=0)`
- `python -m unittest tests.test_libmpr_wave2_promote tests.test_libmpr_vtable_cfg_promote tests.test_libmpr_object_replay tests.test_libmpr_phase0 tests.test_libmpr_deep_verify tests.test_libmpr_tail_witnesses -v`: `Ran 30 tests, OK (skipped=1)` (enforces 0 `"U"`/`"V"`/`"S"` in all promoted ledger & receipt rows, LF-only pins, disjointness from prior ledgers, and live Unicorn 2.1.4 spot-checks of warmup, 10 promoted `M9R` rows, and 5 representative Wave 2 exports).
