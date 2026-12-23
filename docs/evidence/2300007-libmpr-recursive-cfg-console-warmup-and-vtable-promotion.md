# E2300007 — `libmpr.so` Recursive-Descent CFG, Full `im.elf` Snapshot Overlay, `ConsoleLog`/`ConStream` Warmup, and 2-Level Real-Vtable Promotion

- **Date:** 2026-12-13
- **Status:** Verified offline via Unicorn 2.1.4 + Capstone recursive-descent CFG + strict bottom-up Tarjan SCC closure (`REC_DAG_CLOSED`) with zero fabricated returns for `libmpr.so` code and strict rejection of `"U"`, `"V"`, `"S"`, and unverified POSIX/device/thread I/O PLT callees.
- **Scope:** `#libmpr` Exported C++ API (`3,020` symbols, 20% weight) and `.ARM.exidx` Functions (`37,576` functions, 30% weight). Zero edits to `abi_items`, `tags`, `imports`, or `curation_e9659.json` (preserving all 18 `E2752` out-of-process imports `LOCATED`).

## 1. Inputs & SHA-256 Identities (`ILCE-6400` 2.00)

- `libmpr.so`: `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` (`12,740,352` B)
- Live `im.elf` QEMU snapshot (`artifacts/analysis/libmpr/im_snapshot/`):
  - `im_maps.txt`: `sha256:8129c35e7c3659fb6c1b62a1eca0c3a89e0560edc5c5e2676c58dd7733b8090f` (`libmpr.so` text `0x06db7000-0x079b7000`, RW `0x079be000-0x079e6000`, adjacent anon `.bss` `0x079e6000-0x07ab1000`, `[heap]` `0x00015000-0x00059000`)
  - `libmpr_rw_live.bin`: `163,840` B, `sha256:cb7e0e51d1854e219f2994e36a080aa8cfe8e9223614fdf84f0ff49dd3b55d83`
  - `libmpr_bss_live.bin`: `831,488` B (`7,840` non-zero 32-bit words), `sha256:6f2cff3abff20059041828c74a2a8071a7150cf3ecd4b34dc3a6f37dd33f9916`
  - `im_heap_live.bin`: `278,528` B, `sha256:81247ac40ae05a2965ccbe179b55a23c39809900c2b194775148ccd24d85a37f`
  - `im_extra_pages.bin` + `im_extra_pages.json`: `1,515,520` B (`272` live page runs), `sha256:d390c28d85b05b1263e8d60c69f622e7b60c3b8ba42481dc34a74f1d3c86708c`
- **Tool, Tests, Ledgers & Receipt:**
  - Tool: `tools/research/libmpr_vtable_cfg_promote.py`
  - Tests: `tests/test_libmpr_vtable_cfg_promote.py`, `tests/test_libmpr_object_replay.py`
  - Pinned additive ledger: `docs/libmpr-map/linked-internal-vtable-index.json` + `docs/libmpr-map/linked-internal-vtable-01.jsonl` (`5,602` rows, `620,700` B `< 1.4 MiB`, `sha256:eb679901999f5a9afe22eaf6485b5320e540f6477782f04f66319adf84b87076`)
  - Receipt: `artifacts/analysis/libmpr/vtable_cfg_promote_receipt.json` (`sha256:8460b20b7d56b684a43d5bf4094640827dc8ddd68eb69d73e3896ec05ecd5630`)

## 2. Root Causes Identified & Resolved (`[O]` Observations)

1. **Linear-sweep literal-pool false positives (`[O]`):** `libmpr_symbolic_dag.disassemble_all_functions` decoded trailing Thumb-2 literal pools linearly as instructions, producing phantom `SVC` flags (e.g., `0x0093aaa0`, `531` direct callers, where `.data` literal words `0x00c2dfe4` and `0x00c2dfe0` at `0x0093ab4c`/`0x0093ab50` after `pop.w {..., pc}` decoded as `svc #0xe4`/`svc #0xe0`) and phantom indirect-branch flags, while also omitting `734` exported VAs (`215` `DECOMPILED`) not present in `.ARM.exidx`. Replacing linear sweep with recursive-descent CFG disassembly across all `37,576` functions (`exidx | exports`, tracking Thumb-2 `IT` blocks and `tbb`/`tbh` switch tables) reduces phantom `has_svc` and `has_indirect_branch` flags to `0`.
2. **Incomplete `im_snapshot` overlay in `E2300006` (`[O]`):** `libmpr_qemu_live_promote.py` hardcoded `MPR_RW_LIVE_BASE = 0x079e3000` instead of parsing `libmpr.so`'s `rw-p` base (`0x079be000`) from `im_maps.txt`, and did not load `libmpr_bss_live.bin` (`0x079e6000`) or `im_extra_pages.bin` (`272` live page runs). `LiveSnapshotMachineV2` parses `rw-p` and adjacent anonymous `.bss` dynamically from `im_maps.txt`, overlays all live pages, and maps data arenas (`STACK`, `SCRATCH`, `ARENA`, `TLS`, `HEAP`, `MMAP`, `DMM_POOL`) non-executable (`UC_PROT_READ | UC_PROT_WRITE`).
3. **Unmodified `libmpr.so` `ConsoleLog` & `ConStream` warmup (`[O]`):** Over 60% of previously failing `DECOMPILED` exports and `LOCATED` `M9R` functions faulted inside debug log writers (`0x007ccfcc` reading `NULL` `g_pTxRingBuf` at `0x00cec3cc`, or `0x007cb0c4` reading `NULL` per-subsystem `ConStream` pointers). Populating `libmpr.so`'s 14-entry memory-region table (`0x00ce91a0`, 14 x `0x20` B) with a 1 MiB RW DMM pool (`0x44000000`) allows unmodified `libmpr.so` `ConsoleLog::Init` (`0x007cbd80 -> R`, allocating RX/TX `RingBuf`s at `0x41800060`/`0x41800070`), `ConsoleLog::GlobalInit` (`0x007cc8ac -> R`, setting `g_ConFlushThreshold = 0xffffffff` at `0x00cec910`), and `98/155` zero-arg `ConStream` subsystem initializers (direct callers of `0x007cb0a4` `ConStream::ConStream` / `0x007ccf38` `ConStream::Register`, committed only on clean `R` return) to initialize their singletons natively.
4. **Verified `/dev/uipc` `ioctl` contract (`[O]`):** Disassembling `libosal_uipc.so` `u_osal_*` wrappers (`0x23e8..0x296c`) yields the complete `/dev/uipc` ioctl table `0x80000000..0x8000000f` (including `u_osal_valloc_msg_wait = 0x8000000a`, where `req={id, &sub}`, `sub={ppMsg, size, tmo}` allocates a message buffer and writes its address to `*ppMsg`, and `u_osal_free_msg = 0x8000000b`). `LiveSnapshotMachineV2` implements `0x80000000..0x8000000f` and fails closed (`S`) on all other ioctl codes.
5. **Real `.rel.dyn` 2-level C++ vtable object graphs & strict `U`/`V`/`S`/POSIX-I/O gating (`[O]`):** Scanning `R_ARM_RELATIVE` code-pointer runs (`>= 3` slots, excluding `.init_array` `0x00c07ae4`) discovers `731` real `libmpr.so` vtables (`10,473` virtual methods, `52` exported classes mapped directly to their class vtable). `LiveSnapshotMachineV2` runs 6 fail-closed profiles (`args-zero`, `this-obj-zero`, `obj-zero`, `obj-vtable-2lvl`, `obj-vtable-alt`, `stateful-cpp-2lvl`) across an 8 x 256 KiB (`2 MiB`) RW object arena where every member slot points to a vtable-equipped object (`MMgrIf 0x00b0cb78` / `BgmMMgrIf 0x00b0a0a0` or exact class vtable). Strict `E0886`/`E2300007` gating rejects any `U` (unbound import), `V` (ABI violation), or `S` (disallowed Linux `SVC` / unsupported `ioctl`), excludes any function calling unverified POSIX/device/thread I/O PLT symbols (`open*`, `close`, `read`, `write`, `ioctl`, `lseek*`, `fopen*`, `fclose`, `fread`, `fwrite`, `fsync`, `fdatasync`, `stat*`, `unlink`, `mkdir`, `rmdir`, `rename`, `socket`, `connect`, `send`, `recv`, `pthread_create`, `opendir`, `readdir*`, `closedir`, `dirfd`, `fcntl`) from `REC_DAG_CLOSED`, and never promotes on `args-zero`/`this-obj-zero` NULL-guard early returns alone (`RRFFFF` stays `D`).
6. **`M1A..M2F` domain function synchronization (`[O]`):** Per `tools/research/libmpr_indexer.py`, every function row in `M1A..M2F` (`2,728` rows total) is a unique exported function VA of that domain, whereas prior promotions (`E2300004`/`E2300006`) updated `M1A..M2F` `exports` without updating `M1A..M2F` `functions`. Synchronizing each domain's `functions` counts from its deduplicated export VA states adds `+2,000` `D -> S` across `M1A..M2F` (`M1A +122`, `M1B +1,374`, `M1C +43`, `M2A +231`, `M2B +4`, `M2C +14`, `M2D +19`, `M2E +87`, `M2F +106`).

## 3. Command, Promotion Counts & Proof-Class Breakdown

Command:
```powershell
python -m tools.research.libmpr_vtable_cfg_promote --jobs 8
python -m tools.research.libmpr_dashboard --out docs/libmpr-map
python -m tools.research.render_libmpr_status --write
```

- **Exports promoted (`DECOMPILED -> SPEC_READY`):** `935` unique VAs (`939` export rows including `4` symbol aliases): `LIVE_VTABLE_REPLAY = 747`, `REC_DAG_CLOSED = 188`.
- **`M9R` functions promoted:** `5,381 SPEC_READY` (`658 D -> S`, `4,723 L -> S`; `LIVE_VTABLE_REPLAY = 3,777`, `REC_DAG_CLOSED = 1,604`) plus `221 L -> D` (`LIVE_VTABLE_PARTIAL`).
- **`M1A..M2F` functions synced from `SPEC_READY` exports:** `+2,000 D -> S`.
- **Total functions promoted to `SPEC_READY`:** `+7,381` (`24,567 -> 31,948 SPEC_READY`, `1,846 DECOMPILED`, `3,782 LOCATED`, `0 UNMAPPED`).

## 4. Before -> After Metrics (`E2300006` -> `E2300007`)

| Metric | Weight | Raw Before | Raw After | Active Denom | Curated Before | Curated After |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 90.00 % | 90.00 % | 12 | 90.00 % | 90.00 % |
| Exported C++ API | 20% | 84.26 % | **96.70 %** | 3,020 | 84.26 % | **96.70 %** |
| `[TAG]` Subsystems | 15% | 82.89 % | 82.89 % | 910 (`88` excl.) | 88.48 % | 88.48 % |
| `.ARM.exidx` Functions | 30% | 78.02 % | **90.49 %** | 37,576 | 78.02 % | **90.49 %** |
| External `UND` Imports | 20% | 77.85 % | 77.85 % | 297 (`289` excl.) | 95.45 % | 95.45 % |
| **Overall** | **100%** | **81.76 %** | **87.99 %** | — | **86.12 %** | **92.35 %** |

## 5. Remaining Gaps & Claim Discipline

- **Remaining `#libmpr` functions/exports gaps (`[U]`):** `249` `DECOMPILED` exports, `1,846` `DECOMPILED` + `3,782` `LOCATED` functions (direct POSIX/device/thread I/O such as `FlashLib` `open`/`ioctl` and `0x007cb7c8`, dead/unbound imports such as `ff4_l_*`/`DvdMultiplexFilter`, or bespoke non-vtable pointer graphs).
- **Backlog delivery discipline (`docs/map/CLAIM_DISCIPLINE.md`):** Dashboard coverage percentages do not deliver Tier 1 backlog unlocks (`U-01`..`U-14` remain unchanged; `F02` runtime non-16:9 `tkhd` clip-close store and `F05` remaining `CXD90045` bodies stay open).

## 6. Verification Receipts

- `python -m py_compile tools/research/libmpr_vtable_cfg_promote.py tests/test_libmpr_vtable_cfg_promote.py tests/test_libmpr_object_replay.py`: PASS
- `python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map`: `libmpr shards ok: raw={'abi': 12, 'exports': 3020, 'tags': 998, 'functions': 37576, 'imports': 586} (87.99 %), curated={'abi': 12, 'exports': 3020, 'tags': 910, 'functions': 37576, 'imports': 297} (92.35 %)`
- `python -m tools.research.render_libmpr_status --check`: PASS
- `python -m tools.research.knowledge_map check`: `knowledge map OK`
- `python -m tools.research.claim_coverage --check`: `OK 14 outcomes (delivered=2 partial=12 untouched=0 blocked=0)`
- `python -m unittest tests.test_libmpr_vtable_cfg_promote tests.test_libmpr_object_replay tests.test_libmpr_phase0 tests.test_libmpr_deep_verify tests.test_libmpr_tail_witnesses -v`: `Ran 27 tests, OK (skipped=1)` (enforces 0 `"U"`/`"V"`/`"S"` in all promoted ledger & receipt rows, plus live Unicorn 2.1.4 spot-check of warmup and 10 promoted `LIVE_VTABLE_REPLAY` rows).
