# E2400002 — libObj.so Wave 5 Live `im.elf` Snapshot Vtable/Container Replay & Strict Tarjan SCC Promotion

- **Date:** 2026-12-13
- **Subject:** `libObj.so` (ILCE-6400 firmware 2.00 updater, `20,860,436` B, SHA-256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`)
- **Tool:** [`tools/research/libobj_wave5_promote.py`](../../tools/research/libobj_wave5_promote.py)
- **Tests:** [`tests/test_libobj_wave5_promote.py`](../../tests/test_libobj_wave5_promote.py)
- **Scope (`CLAIM_DISCIPLINE.md`):** This record grades `libObj.so` **Exported C++ API** (`n=1,853`) and **`.ARM.exidx` Functions** (`n=60,213`) only across `docs/libobj-map/shards/O*.json` (`abi_items`, `tags`, `imports`, and `denominators.json` are completely untouched). Per `docs/map/CLAIM_DISCIPLINE.md`, mapped/verified function maturity is **not** a backlog delivery claim.

## 1. Exact Inputs & Live Snapshot Identities

| Artifact | SHA-256 |
| --- | --- |
| `nflasha15_unpacked/lib/libObj.so` (`20,860,436` B) | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `artifacts/analysis/libmpr/im_snapshot/im_maps.txt` | `8129c35e7c3659fb6c1b62a1eca0c3a89e0560edc5c5e2676c58dd7733b8090f` |
| `artifacts/analysis/libmpr/im_snapshot/im_heap_live.bin` | `81247ac40ae05a2965ccbe179b55a23c39809900c2b194775148ccd24d85a37f` |
| `artifacts/analysis/libmpr/im_snapshot/im_extra_pages.bin` | `d390c28d85b05b1263e8d60c69f622e7b60c3b8ba42481dc34a74f1d3c86708c` |
| `artifacts/analysis/libobj/wave5_promote_receipt.json` (`70,490` B, git-ignored) | `754b7a13aa674578142b03ff7bbf1c05f60e0bcc31eaf22880f463cb13a11d50` |

## 2. Command & Execution Policy

```powershell
python -m tools.research.libobj_wave5_promote --jobs 8
python -m tools.research.libobj_wave5_promote --check
python -m tools.research.libobj_dashboard --out docs/libobj-map
python -m tools.research.render_libobj_status --write
```

- **Full live 55-DSO `im.elf` snapshot (`LiveSnapshotMachineLibObj`):** Maps `libObj.so` at its live `im.elf` base `0x0598c000` alongside all 55 live shared libraries (`libmpr.so`, `libMWF.so`, `libBizFw.so`, `libBizFw2.so`, `dataflowInfraFramework.so`, `libmprctrl.so`, `libc-2.11.2.so`, `libstdc++.so.6.0.14`, `libpthread-2.11.2.so`, etc.) plus 42 live `libObj.so` RW pages from `im_extra_pages.bin`. Enables ARMv7 VFP CP10/CP11 (`CPACR |= 0x00F00000`, `FPEXC = 0x40000000`).
- **Unmodified warmup (`270/270` clean `R`):** Executes `libObj.so` `.init_array` (`269/269` clean `R`, `0` failed) and `ux::wgtlay::WidgetLayouter::sys_initialize()` (`0x005cb700`, `1/1` clean `R`), committing dirty pages into `_baseline_pages` only on clean `R`.
- **16-profile real-vtable / container / callback replay:** Uses `3,682` scanned `.rel.dyn` vtables (primary `0x012fed10`, secondary `0x00f070f0`, tertiary `0x0134b9a0`, quaternary `0x00f0d180`), empty `std::list` self-pointer ring sentinels (`self-all`, `vt-self-prim`, `vt-self-sec-n1`), zero-member / 1-level / 2-level acyclic vtable arenas, and real unmodified `libObj.so` Thumb leaf callback `0x00e38c48` (`movs r0, #0; bx lr`).
- **Strict fail-closed invariants:**
  - Zero fabricated returns for `libObj.so` code; all 7 unresolved `SHN_UNDEF` relocations in `libObj.so` route to `UNBOUND_BASE` (`"U"`).
  - Unconditionally rejects `"U"`, `"V"`, `"S"`, NULL-guard-only baselines (indices `0..2`), and `POSIX_IO_BLOCKED_PLT` on both `LIVE_VTABLE_OBJ_REPLAY` and `REC_DAG_CLOSED_OBJ` (`1,002` functions explicitly blocked).
  - Linux `SYS_write` (`r7=4`) is serviced **only** for `stdout`/`stderr` (`fd in (1, 2)`, `0 <= count <= 4096`, readable guest buffer verified via `uc.mem_read`) so `UXEngine` stderr diagnostic logs do not falsely abort clean functions; all other file descriptors (`fd == 0` or `fd >= 3`) fail closed as `"S"`.
  - Parallel recursive-descent CFG across all `60,213` functions (`60,176` Tarjan SCCs) followed by strict bottom-up `REC_DAG_CLOSED_OBJ` closure.

## 3. Observed Results (`4741d7012 -> E2400002`)

| Metric | Baseline (`4741d7012`) | After `E2400002` | Delta |
| --- | ---: | ---: | ---: |
| **Exported C++ API** (`20%`, `n=1,853`) | `56.44%` (`403 S / 801 D / 649 L / 0 U`) | **`93.87%`** (`1,661 S / 87 D / 105 L / 0 U`) | `+37.43 pp` (`+1,258 S`) |
| **`.ARM.exidx` Functions** (`30%`, `n=60,213`) | `29.89%` (`2,980 S / 14,972 D / 24,138 L / 18,123 U`) | **`92.89%`** (`53,939 S / 1,217 D / 5,057 L / 0 U`) | `+63.00 pp` (`+50,959 S`, `0 UNMAPPED`) |
| **Overall `#libobj` (before `E2400003` merge)** | `43.36%` | **`69.75%`** | `+26.39 pp` |

- **Proof-class breakdown (`53,285` VA-by-VA rows written):**
  - `LIVE_VTABLE_OBJ_REPLAY` (`SPEC_READY`): `38,519`
  - `REC_DAG_CLOSED_OBJ` (`SPEC_READY`): `12,390`
  - `LIVE_VTABLE_OBJ_PARTIAL` (`DECOMPILED`): `835`
  - `STATIC_CFG_LOCATED` (`LOCATED`): `1,541`
  - Explicitly blocked fail-closed (`POSIX_IO_BLOCKED_PLT` / `U` / `V` / `S`): `1,002`

## 4. Pinned Ledger Chunks (`docs/libobj-map/linked-internal-wave5-index.json`)

| File | Rows | Bytes (LF) | SHA-256 |
| --- | ---: | ---: | --- |
| `linked-internal-wave5-01.jsonl` | `13,205` | `1,349,921` | `22a2ea0410d016a2a1a26a8ec3ab90772081ccc5656034c5ae81a353d613049c` |
| `linked-internal-wave5-02.jsonl` | `13,024` | `1,349,952` | `4efb7865c753ebbf9b420715467e192472f987c9cd6b619af41712c71048eccb` |
| `linked-internal-wave5-03.jsonl` | `13,017` | `1,349,941` | `cb8cde37081da85edab3d49a905d6e5879493fc9070dc289be584eaa79711e70` |
| `linked-internal-wave5-04.jsonl` | `12,641` | `1,349,992` | `c1b38092126de2ec033cb7e8888b713c00a5a83833e054b2bd4832e9552bcc09` |
| `linked-internal-wave5-05.jsonl` | `1,398` | `138,854` | `10c2719a51cac288582f7ffb28b9b55eb01bc34eaf8f40582e0788dbcfff1fb3` |

## 5. Verification & Remaining Boundary

- Verified offline and live with `py_compile`, `libobj_wave5_promote --check`, `libobj_dashboard --out docs/libobj-map --check`, `render_libobj_status --check`, `knowledge_map check`, `claim_coverage --check`, and `unittest` (`test_libobj_wave5_promote`, `test_libobj_phase0`, `test_libobj_abi_replay`).
- Remaining `1,217` `DECOMPILED` and `5,057` `LOCATED` functions (`105` `LOCATED` and `87` `DECOMPILED` exports) include the `1,002` POSIX-IO/SVC/unbound-blocked routines plus functions requiring multi-object runtime IPC/display state outside this static+snapshot harness and are honestly retained below `SPEC_READY`.
