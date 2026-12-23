# E2300004: libmpr.so Stateful C++ Object-Graph, Fixed TLS/Heap, and Bottom-Up Symbolic Call-DAG Closure

## 1. Objective & Scope

Promote genuine `SPEC_READY` targets across `libmpr.so` (`ILCE-6400` 2.00, `SHA-256: 40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`) from the E2300002 baseline (`1,808` `DECOMPILED` export rows / `1,795` unique VAs and `33,696` non-`SPEC_READY` `M9R` functions in the ledgers: `15,373` `DECOMPILED` + `18,323` `LOCATED`) without modifying existing ledgers (`linked-internal-index.json`, `linked-internal-object-index.json`, `linked-internal-deep-index.json`), `docs/libmpr-map/shards/*.json`, `libmpr_dashboard.py`, or `docs/map/*`.

## 2. Verification Architecture (`tools/research/libmpr_symbolic_dag.py`)

- **Linked Image:** `LinkedImage` (`libmpr.so` + 16 `DT_NEEDED` libraries, `linked_set_sha256: cd3000234aeb8f8b2b6e782d3993cb91f3fbde75d897023cb47b26bceb8797d7`), zero fabricated returns for `libmpr.so` code.
- **Fixed ARM NPTL TLS:** `TPIDRURO = 0x08068800`, `tid = 1` at `TPIDRURO - 0x4C0 + 0x68`.
- **Real Bump-Allocated Heap & Deterministic Linux ARM EABI SVCs:** `brk` (`45`) at `0x09000000..0x0A000000`, anonymous `mmap2` (`192`) at `0x0A000000..0x0B000000`, `munmap` (`91`), `mprotect` (`125`), `getpid`/`gettid` (`20`/`224`), `getuid32..getegid32` (`199..202`), `gettimeofday` (`78`), `clock_gettime` (`263`), `futex` (`240`), `nanosleep` (`162`), `ARM_set_tls` (`0x0F0005`). All I/O or unknown SVCs fail closed (`S`).
- **Stateful C++ Object-Graph Baseline:** Clean `.init_array` entries are executed once to build the global C++ baseline (with failed entries rolled back cleanly). Six concrete profiles are evaluated per target: `args-zero`, `this-obj-zero`, `obj-zero`, `obj-ptr1`, `obj-vtable` (real `_ZTV*` vtable pointer), and `stateful-cpp` (runs real C++ class constructor `_ZN...C1`/`C2` when available, over post-`.init_array` global state).
- **Bottom-Up Tarjan SCC Call-DAG Closure:** All `36,842` `.ARM.exidx` functions are disassembled with Capstone (Thumb-2 / ARM) to extract internal `BL`/`BLX`/`B` edges, resolved PLT `DT_NEEDED` calls, `UNBOUND` calls, `SVC`, and indirect calls/branches. Tarjan's SCC algorithm computes bottom-up `dag_pure` (`9,367` static functions) and `dag_closed` (`20,418` static functions).
- **Fail-Closed Promotion Rules:** Targets with any `U` (unbound import) or `V` (ABI violation: `SP != STACK_INIT` or `r4..r11` clobbered) are never promoted. Targets are never promoted on NULL-guard early returns (`args-zero` / `this-obj-zero`) alone; `SPEC_READY` requires clean `R` returns on `obj-ptr1`, `obj-vtable`, and `stateful-cpp` (`clean >= 3`), classified into:
  - `DAG_PURE`: static `dag_pure`, `0` SVCs executed, and `obj-zero == R`
  - `DAG_CLOSED`: static `dag_closed`
  - `STATEFUL_REPLAY`: requires stateful C++ vtable / constructor / `.init_array` / heap / TLS / allowlisted SVCs

## 3. Exact Results

- **Command:** `C:\Program Files\Python312\python.exe -m tools.research.libmpr_symbolic_dag --jobs 12`
- **Exports promoted (`DECOMPILED` -> `SPEC_READY`):** **136** (out of `1,795` unique `DECOMPILED` export VAs evaluated)
  - `DAG_PURE`: `52`
  - `DAG_CLOSED`: `34`
  - `STATEFUL_REPLAY`: `50`
- **M9R functions promoted to `SPEC_READY`:** **12,570** (out of `33,696` evaluated)
  - `DECOMPILED` -> `SPEC_READY`: **11,567**
  - `LOCATED` -> `SPEC_READY`: **1,003**
  - Proof class breakdown: `DAG_PURE`: `5,995`, `DAG_CLOSED`: `3,983`, `STATEFUL_REPLAY`: `2,592`
- **M9R `LOCATED` -> `DECOMPILED`:** **97**
- **Pinned Artifacts:**
  - `docs/libmpr-map/linked-internal-dag-index.json`
  - `docs/libmpr-map/linked-internal-dag-01.jsonl` (`12,667` rows, `1,091,039` bytes < `1.4 MiB`, SHA-256 pinned)
  - `artifacts/analysis/libmpr/symbolic_dag_receipt.json`

## 4. Verification

- `C:\Program Files\Python312\python.exe -m unittest tests.test_libmpr_symbolic_dag -q`
- `py_compile` on `tools/research/libmpr_symbolic_dag.py` and `tests/test_libmpr_symbolic_dag.py`
- `json.load` on `docs/libmpr-map/linked-internal-dag-index.json` and `artifacts/analysis/libmpr/symbolic_dag_receipt.json`
