# E3700001 — `#viewunified2` Wave 5 — Live `im.elf` Snapshot, `.init_array` Warmup, Real `.rel.dyn` Vtable Replay, and Strict Tarjan SCC `REC_DAG_CLOSED` (`85.31% -> 97.33%`)

Date: 2026-12-12

- **Date:** 2026-12-14
- **Track:** `#viewunified2` (`viewUnified2.so`, ILCE-6400 firmware 2.00 updater)
- **Map Claim:** `VWU08` (`docs/map/sources/viewunified2.toml`)
- **Primary Input:** `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/viewUnified2.so` (`11,530,552` bytes, SHA-256 `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2`)
- **Process Dependency Inputs:** `libObj.so` (`60ffd2b0...`, live `im.elf` base `0x0598c000`), `CautionConfig.so` (`12,070,800` B, mapped at `0x12000000`), and the 55 live `im_snapshot` libraries (`libMWF.so`, `libbackup.so`, `libosal_uipc.so`, `libc-2.11.2.so`, `libstdc++.so.6.0.14`, `libm-2.11.2.so`, `libdl-2.11.2.so`, `libpthread-2.11.2.so`, `libgcc_s.so.1`, etc.)
- **Base Checkpoint:** `origin/main` `4741d701228fca2d7dc50cff063273ae463631bb` (`#viewunified2` `85.31%`: exports `75.44%` [`754 S / 1,196 D / 1 L`], functions `67.40%` [`5,746 S / 25,316 D`])
- **Tools:** `tools/research/viewunified2_e9902_promote.py`, `tools/research/viewunified2_dashboard.py`, `tools/research/render_viewunified2_status.py` (Python `3.12`, Unicorn `2.1.4`, Capstone `5.0.7`, pyelftools)

## 1. Objective and Fail-Closed Methodology

Apply the `#libmpr` (`E9661`/`E9892`) fail-closed live-snapshot + real-vtable + Tarjan SCC `REC_DAG_CLOSED` pipeline to `viewUnified2.so` across all `31,062` `.ARM.exidx`/export functions and `1,951` exported C++ symbols, touching ONLY `exports` and `functions` in `docs/viewunified2-map/shards/V*.json` (`abi_items`, `tags`, and `imports` remain untouched at `100.00%`):

1. **[O] Full `im.elf` Process-Scope Mapping & Exact Relocations:**
   - Maps all 55 live `im_snapshot` libraries (excluding `ld-2.11.2.so` from the global symbol table so `libc`/`libstdc++` definitions win), `CautionConfig.so` at `0x12000000`, and `viewUnified2.so` at `0x10000000`.
   - Applies `R_ARM_RELATIVE` (`23`), `R_ARM_ABS32` (`2`, preserving exact in-place addends — `249,474` total slots across loaded SOs), `R_ARM_GLOB_DAT` (`21`), and `R_ARM_JUMP_SLOT` (`22`, `87,693` total slots), overlays live `im_snapshot` RW/BSS/heap/extra pages, and re-applies `.rel.plt` `JUMP_SLOT`s + minimal hooked libc allocator/mutex/`/dev/uipc` ioctl (`0x80000000..0x8000000f` only; all other ioctls fail-closed with `S`).
2. **[O] Unmodified Original-Code Warmup (Commit Dirty Pages Only on Clean `R`):**
   - `libObj.so` `.init_array`: **`269/269`** clean `R` (`0` failed).
   - `libObj.so` zero-arg subsystem initializers (`WidgetLayouter::sys_initialize`, `LayouterWrapper::initialize`, `DataService::dataInitialize`, `initializeModelConfig`, `initializeModelTree`): **`5/5`** clean `R`.
   - `viewUnified2.so` `.init_array`: **`1,427/1,429`** clean `R` (`2` failed & rolled back).
3. **[O] Real `.rel.dyn` Vtable Discovery & 10-Profile Multi-Core Unicorn `2.1.4` Replay:**
   - Scans `4,821` real `.rel.dyn` C++ vtables in `viewUnified2.so` (mapping `17,563` methods directly to their class vtable, with `ViewBaseProduct` `0x008e386c` [74 slots] and `0x008e6228` [78 slots] / `0x008dee54` [61 slots] as fallbacks).
   - Executes all `31,062` functions across 10 fail-closed profiles (`3` baselines `args-zero`/`this-obj-zero`/`obj-zero` strictly excluded from `nontrivial_r`, `3` zero-member real-vtable profiles terminating `std::_Rb_tree` loops cleanly, `3` 1-level acyclic split-vtable profiles, and `1` 2-level acyclic split-vtable profile; budget `60,000` insns).
   - Unconditionally rejects `"U"` (unbound import), `"V"` (ABI violation), `"S"` (disallowed SVC/ioctl), NULL-guard-only baselines (`clean >= 3` AND `nontrivial_r >= 2` required for `LIVE_VTABLE_REPLAY`), `POSIX_IO_BLOCKED_PLT` (`fwrite`/`fread`/`fopen`/`fclose`), and zero-instruction entries (`_init` `0x0014e460` retained `LOCATED`).
4. **[O] Recursive-Descent ARM/Thumb-2 CFG & Strict Tarjan SCC Closure (`REC_DAG_CLOSED`):**
   - Decodes all `2,433` `.rel.plt` stubs against the live process-scope symbol table, runs recursive-descent CFG disassembly across all `31,062` functions (handling Thumb-2 IT blocks and `tbb`/`tbh` jump tables without linear-sweep literal-pool false positives), and closes bottom-up Tarjan SCCs whose members have `insns > 0`, zero indirect calls/branches, zero SVCs, zero unbound calls, zero `POSIX_IO_BLOCKED_PLT`, and zero `U`/`V`/`S` outcomes.

## 2. Exact Commands and Reproducibility

```powershell
python -m tools.research.viewunified2_e9902_promote --jobs 12
python -m tools.research.viewunified2_e9902_promote --check
python -m tools.research.viewunified2_dashboard --check --out docs/viewunified2-map
python -m tools.research.render_viewunified2_status --check
python -m unittest tests.test_viewunified2_e9902_promote tests.test_viewunified2_phase0 tests.test_viewunified2_process_scope -v
```

## 3. Observed Results `[O]`

### 3.1 Weighted Maturity (`85.31% -> 97.33%`, `+12.02 pp`)

| Metric | Weight | Before (`4741d7012`) | After (`E3700001`) | States (`SPEC_READY / DECOMPILED / LOCATED / UNMAPPED`) |
|---|---:|---:|---:|---|
| ELF ABI & Init (untouched) | 15% | `100.00%` | `100.00%` | `10 / 0 / 0 / 0` |
| Exported C++ API | 20% | `75.44%` | **`96.41%`** | **`1,777 / 173 / 1 / 0`** (`+1,023` `SPEC_READY`) |
| `[TAG]` Subsystems (untouched) | 15% | `100.00%` | `100.00%` | `42 / 0 / 0 / 0` |
| `.ARM.exidx` Functions | 30% | `67.40%` | **`93.49%`** | **`26,006 / 5,056 / 0 / 0`** (`+20,260` `SPEC_READY`) |
| External `UND` Imports (untouched) | 20% | `100.00%` | `100.00%` | `1,639 / 0 / 0 / 0` |
| **Overall `#viewunified2`** | **100%** | **`85.31%`** | **`97.33%`** | **`+12.02 pp`** |

### 3.2 Proof Breakdown (`26,001` VA-by-VA Ledger Rows)

- **`LIVE_VTABLE_REPLAY`:** **`17,346`** functions verified live in Unicorn `2.1.4` (`clean >= 3`, `nontrivial_r >= 2`, `0` `U`/`V`/`S`/`POSIX_IO_BLOCKED_PLT`).
- **`REC_DAG_CLOSED`:** **`8,655`** functions verified via strict bottom-up Tarjan SCC closure over recursive-descent CFG (`insns > 0`, `0` indirect/SVC/unbound/`POSIX_IO_BLOCKED_PLT`).
- **Blocked / Honestly Retained `DECOMPILED` (`5,056` functions, `173` exports, `1` `LOCATED` `_init`):** `1,982` VAs explicitly blocked (`POSIX_IO_BLOCKED_PLT`, `U`/`V`/`S`, or `insns == 0`), plus remaining functions requiring deeper uninitialized `libObj.so` singletons (`ViewManager::s_instance`, `WidgetSystem::s_instance`) or unseeded object invariants.

### 3.3 Domain Shards (`V1A..V9R`)

| Domain | Title | Functions | Exports | Maturity |
|---|---|---:|---:|---:|
| `V1A` | ELF ABI, .init_array, ViewBaseProduct & OSAL | 177 | 177 | **91.06%** |
| `V1B` | PAS_*/GEN_* widgets, ux, InputService & Lkm | 223 | 223 | **99.20%** |
| `V1C` | Menus, Fn, CmnZakoMenuUtil & Settings wrappers | 247 | 249 | **97.74%** |
| `V2A` | Panel display patterns, 3:2/16:9 aspect & ShootingInfo | 181 | 181 | **98.69%** |
| `V2B` | Movie REC, _169 layouts, HLG, TcUb & Audio UI | 60 | 60 | **98.10%** |
| `V2C` | Still REC, Drive, WB, ISO, Interval & Color UI | 57 | 57 | **98.03%** |
| `V2D` | Focus, AF draw, Focus Magnification & Orientation AF | 163 | 163 | **89.02%** |
| `V2E` | Playback, PAS_Index, Calendar, Rating & Folder UI | 170 | 170 | **96.97%** |
| `V2F` | Network, Bluetooth Remote, USB/HDMI & External UI | 72 | 72 | **100.00%** |
| `V9R` | Residue: unclassified tags, exports, imports & functions | 29,712 | 599 | **93.56%** |

## 4. Artifact Digests (LF-only, 0 BOM, `< 1.4 MiB` per chunk)

| File | Rows | Bytes | SHA-256 |
|---|---:|---:|---|
| `docs/viewunified2-map/linked-internal-e9902-index.json` | — | `1,362` | `05a9d74369797169c5a2c8acb201cf2eb75a948b860d3b8b817733831cc42c2b` |
| `docs/viewunified2-map/linked-internal-e9902-01.jsonl` | `17,319` | `1,399,915` | `adc23dc0c17e9348f012b911c88c16ab07230ed42a0aa336deb2bbc9eed07a38` |
| `docs/viewunified2-map/linked-internal-e9902-02.jsonl` | `8,682` | `697,223` | `b3bf08e95f78181e144fa845d1769d010c593646b3629bae84cb354b5a7d45d7` |
