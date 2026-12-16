# E2300011 — `libmpr.so` Wave 3: 3-Hop `ConStream` Warmup, Zero-Member & 1-Level Split-Vtable, `Fea-MMgr` Chain C (`0x00a5bb18`), 254–282 Slot `.rel.dyn` Vtables, and Multi-Level Callback Replay

- **Date:** 2026-12-13
- **Status:** Verified offline via Unicorn 2.1.4 + Capstone recursive-descent CFG + strict bottom-up Tarjan SCC closure (`REC_DAG_CLOSED_V4`) with zero fabricated returns for `libmpr.so` code, zero faking of `pthread_create`/`pthread_join`/`MprEvent::Wait`, and strict rejection of `"U"`, `"V"`, `"S"`, NULL-guard-only baselines, and `POSIX_IO_BLOCKED_PLT` on both direct replay and DAG closure.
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
  - Tool: `tools/research/libmpr_wave3_promote.py`
  - Tests: `tests/test_libmpr_wave3_promote.py`, `tests/test_libmpr_object_replay.py`
  - Pinned additive ledger: `docs/libmpr-map/linked-internal-wave3-index.json` (`2,998` B, `sha256:6b177efa8530999c9dd7ed97c55e665e151a88bc2375e0b6dc08009cf29ebbeb`) + `docs/libmpr-map/linked-internal-wave3-01.jsonl` (`548` rows, `75,188` B `< 1.4 MiB`, `sha256:fae0ff54fb537a26eae7fd6018b69a1989a45ca23d8c5ff818c5ba49c4f4c261`)
  - Receipt: `artifacts/analysis/libmpr/wave3_promote_receipt.json` (`12,613` B, `sha256:1f24ee49bea0db0606db53c4c0581ccd5601d50ac9730ec6ecd3c7cf44acfa84`)

## 2. Root Causes Identified & Resolved (`[O]` Observations)

1. **3-hop `ConStream` singleton warmup (`[O]`):** Expanding `ConStream` initializer discovery to 1+2+3-hop Thumb-2 `BL` callers of `0x007cb0a4`/`0x007ccf38` (`156/266 -> R`, up from `142/231` in `E2300009`) alongside `ConsoleLog::Init` (`0x007cbd80 -> R`), `ConsoleLog::GlobalInit` (`0x007cc8ac -> R`), and `711/711` `.init_array` static C++ constructors resolves nested derived logging singletons natively.
2. **Count-field budget exhaustion (`B`) & `libc` `memcpy` overflow (`0x04291210 -> 0x40020000`) (`[O]`):** Diagnostic profiling of the remaining `2,601` non-`SPEC_READY` M9R functions and `133` `DECOMPILED` exports revealed `~320` M9R functions + `9` exports hitting the 80k instruction budget (`B`) or `libc-2.11.2.so` `memcpy` (`0x04291210`) running off `SCRATCH_BASE` (`0x40020000`) because pointer-filled member fields (`0x40240000` / `0x40280000`) were read as loop bounds or byte counts. Adding zero-member real-vtable profiles (`vt-zero-prim`, `vt-zero-sec-n1`, `vt-zero-sec-n16`, `vt-zero-cls-e1`), 1-level acyclic split-vtable arenas (`1lvl-cls-ptrs`, `1lvl-sec-n1`, `1lvl-sec-n16`), small-count/index argument tuples (`(A0, A1, 1/4/16/64, A2)`, `(A0, 2, A1, A2)`), and raising `RUN_BUDGET_V4 = 150_000` executes these unmodified paths cleanly (e.g., `CompositChpList::SetChpListDownConRecParam`, `FeaIf::ChangeResumeInfo`, `FeaIf::FlushWriteStill`).
3. **3rd real `Fea-MMgr` chain (`0x00a5bb18`), 4 additional 254–282 slot `.rel.dyn` vtables, & 2/3-level real `mp4lib_io_ops` callback tables (`[O]`):** Pairing unmodified `.rel.dyn` vtable `0x00a5bb18` (`slot +0x18 = 0x005dbbd6`: `ldr r0, [r0, #4]; pop {r7, pc}`) with `fea-chain-a/b/c/d` closes near-miss `Fea-MMgr` functions (`HLWorkChpList::DubbingPostProcess`, `MxfChpList::DubbingPostProcess`, `PlayStill::DecStartStillDecorderFilter`). Adding 4 clean 3-level acyclic `.rel.dyn` vtable families (`0x00a0c9a0` 282 slots, `0x009efcb0` 282 slots, `0x009f0170` 259 slots, `0x00b80a80` 254 slots — verified 0 extra `U`/`S` poisoning) resolves `FeaIf` DVD/Dubbing and `MMgrDcfIfoAcsr`/`MMgrM2psIfoAcsr` vtable dispatch (`FeaIf::DvdIPicRecModeOut`, `FeaIf::DvdIPicRec`, `FeaIf::DvdFinalizeStart`, `FeaIf::SetGroupToDubbingList`, `MMgrDcfIfoAcsr::GetInhInfo`, `MMgrDcfIfoAcsr::GetFolderCreateDate`, `MMgrM2psIfoAcsr::GetFolderCreateDate`) and `13` cascading `REC_DAG_CLOSED_V4` exports. Placing unmodified `mp4lib_io_ops B` (`0x007e8bac`, `cb[3] = 0x00837c53`) across `obj0..2` (`cb-mp4-3lvl`, `vt-cb-2lvl`, `vt-cb-both`) eliminates level-2 NX jumps (`0x40240000`/`0x40280000`).
4. **Strict fail-closed gating & exact VA-by-VA M9R parity (`[O]`):** Every promoted row in `linked-internal-wave3-01.jsonl` (`548` rows) and `wave3_promote_receipt.json` (`35` exports) has zero `"U"`, `"V"`, `"S"`, or `POSIX_IO_BLOCKED_PLT` leaks (`classify_v4_target` rejects `has_blocked_plt=True` unconditionally); `M9R_residue.json` counts (`271 L / 2,024 D / 32,553 S` across `34,848` M9R + `2,641 S / 87 D` across `M1A..M2F` -> `35,194 SPEC_READY` total) are recomputed directly from the exact VA-by-VA union of all ledgers and upstream overlays, enforced by `tests/test_libmpr_object_replay.py`.

## 3. Command, Promotion Counts & Proof-Class Breakdown

Command:
```powershell
python -m tools.research.libmpr_wave3_promote --jobs 8
python -m tools.research.libmpr_dashboard --out docs/libmpr-map
python -m tools.research.render_libmpr_status --write
```

- **Warmup:** `ConsoleLog::Init (0x007cbd80) -> R`, `ConsoleLog::GlobalInit (0x007cc8ac) -> R`, 1+2+3-hop `ConStream` initializers `156/266 -> R`, `.init_array` static constructors `711/711 -> R`.
- **Exports promoted (`DECOMPILED -> SPEC_READY`):** `+35` (`LIVE_VTABLE_V4_REPLAY = 22`, `REC_DAG_CLOSED_V4 = 13`; `2,887 -> 2,922 SPEC_READY`, `98 DECOMPILED`).
- **`M9R` functions promoted:** `+528 SPEC_READY` (`323 D -> S`, `205 L -> S`; `LIVE_VTABLE_V4_REPLAY = 478`, `REC_DAG_CLOSED_V4 = 50`) plus `+20 L -> D` (`LIVE_VTABLE_V4_PARTIAL`; `548` ledger rows total).
- **`M1B..M2F` functions synced from `SPEC_READY` exports:** `+35 D -> S` (`M1B +25`, `M2A +3`, `M2C +1`, `M2E +5`, `M2F +1`).
- **Total functions promoted to `SPEC_READY`:** `+563` (`34,631 -> 35,194 SPEC_READY`, `2,111 DECOMPILED`, `271 LOCATED`, `0 UNMAPPED`).

## 4. Before -> After Metrics (Wave 2 PR #11 Tip `4e657ade2` -> Wave 3 `E2300011`)

| Metric | Weight | Raw Before | Raw After | Active Denom | Curated Before | Curated After |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 100.00 % | 100.00 % | 12 | 100.00 % | 100.00 % |
| Exported C++ API | 20% | 98.24 % | **98.70 %** | 3,020 | 98.24 % | **98.70 %** |
| `[TAG]` Subsystems | 15% | 100.00 % | 100.00 % | 910 (`88` excl.) | 100.00 % | 100.00 % |
| `.ARM.exidx` Functions | 30% | 96.56 % | **97.21 %** | 37,576 | 96.56 % | **97.21 %** |
| External `UND` Imports | 20% | 100.00 % | 100.00 % | 297 (`289` excl.) | 100.00 % | 100.00 % |
| **Overall** | **100%** | **98.62 %** | **98.90 %** | — | **98.62 %** | **98.90 %** |

## 5. Remaining Honest Boundaries & Claim Discipline

- **Remaining `#libmpr` functions/exports boundaries (`[U]`):** `98` `DECOMPILED` exports, `2,111` `DECOMPILED` + `271` `LOCATED` functions. Diagnosed hard stops retained honestly unpromoted:
  - Cross-thread `pthread_create` (`libpthread-2.11.2.so` `0x040e7718`), `pthread_join` (`0x040e7d80`), and `MprEvent::Wait` (`0x003571f0 -> 0x00721da6` waiting on `pthread_cond_wait` `[0x00c9e7f8]`).
  - Absent/dead `SHN_UNDEF` imports (`ccaTake*`, `mediaCpProxyCountGet`, `ff4_l_*`, `DvdRecBufferFilter` — 0 firmware providers across 273 `.so`s).
  - Direct POSIX/device/thread I/O (`POSIX_IO_BLOCKED_PLT` and Linux `SVC` / unsupported `ioctl` `"S"`).
  - `libc-2.11.2.so` `uselocale` (`0x042508fe`) TLS locale dereference and bespoke multi-thread IPC/encoder/playback graphs.
- **Backlog delivery discipline (`docs/map/CLAIM_DISCIPLINE.md`):** Dashboard coverage percentages do not deliver Tier 1 backlog unlocks (`U-01`..`U-14` remain unchanged).

## 6. Verification Receipts

- `python -m py_compile tools/research/libmpr_wave3_promote.py tests/test_libmpr_wave3_promote.py tests/test_libmpr_object_replay.py`: PASS
- `python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map`: `libmpr shards ok: raw={'abi': 12, 'exports': 3020, 'tags': 998, 'functions': 37576, 'imports': 586} (98.90 %), curated={'abi': 12, 'exports': 3020, 'tags': 910, 'functions': 37576, 'imports': 297} (98.90 %)`
- `python -m tools.research.render_libmpr_status --check`: PASS
- `python -m tools.research.knowledge_map check`: `knowledge map OK`
- `python -m tools.research.claim_coverage --check`: `OK 14 outcomes (delivered=2 partial=12 untouched=0 blocked=0)`
- `python -m unittest tests.test_libmpr_wave3_promote tests.test_libmpr_wave2_promote tests.test_libmpr_vtable_cfg_promote tests.test_libmpr_object_replay tests.test_libmpr_phase0 tests.test_libmpr_deep_verify tests.test_libmpr_tail_witnesses -v`: `Ran 37 tests, OK (skipped=1)` (incl. exact VA-by-VA M9R parity and live Unicorn 2.1.4 spot-checks of 3-hop warmup, 10 M9R rows, and 6 representative Wave 3 exports).
