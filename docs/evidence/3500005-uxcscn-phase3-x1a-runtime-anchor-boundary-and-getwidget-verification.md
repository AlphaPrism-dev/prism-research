# E3500005 - `#uxcscn` Phase 3 Live Unicorn Audit of the Final 8 `X1A` Runtime-Manager Anchors (`LayoutConverter::getWidget` Closed, 7 Hard Runtime Walls Verified)

- **Date:** 2026-12-13
- **Branch / Worktree:** `wave4-uxcscn-e9896` (stacked on audited `E3500004` commit `4a2a12771396a588128978858b8f8814d88b98ee`)
- **Tooling:** `tools/research/uxcscn_phase3_verify.py`, `tests/test_uxcscn_phase3.py`, Unicorn 2.1.4 (ARM/Thumb + VFP CP10/CP11)
- **Canonical Firmware Inputs (ILCE-6400 2.00 `nflasha15_unpacked`):**
  - `lib/libObj.so`: SHA-256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`
  - `lib/viewUnified2.so`: SHA-256 `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2`
- **Receipt:** `artifacts/analysis/uxcscn/phase3_e9899_receipt.json` (git-ignored, LF-only)
- **Exact Commands:**
  ```powershell
  python -m tools.research.uxcscn_phase3_verify --promote
  python -m tools.research.render_uxcscn_status --write
  python -m tools.research.uxcscn_dashboard --check --out docs/uxcscn-map
  python -m tools.research.render_uxcscn_status --check
  python -m unittest tests.test_uxcscn_phase3 tests.test_uxcscn_phase2 tests.test_uxcscn_phase1 tests.test_uxcscn_phase0 tests.test_uxc_scene_scan -v
  ```

## 1. Summary & Maturity Lift (`[O]`)

Running unmodified `libObj.so` and `viewUnified2.so` in Unicorn 2.1.4 with internal `.rel.plt` symbols resolved to `ELF_BASE + st_value` and ONLY pure standard C/POSIX primitives (`malloc`/`calloc`/`free`/`memset`/`memcpy`/`strlen`/`strcmp`/`vsnprintf`/`snprintf`/`getpid`/`pthread_getspecific`/`pthread_setspecific`/`fwrite`, plus `stderr`/`stdout` `.rel.dyn` bindings; **zero** fabricated Sony business-logic returns or synthetic singletons):

- **1 anchor promoted to `SPEC_READY`:** `uxc.libobj.layout_converter_get_widget` (`0x005c8f20`) — 100% of its straight-line 15-instruction body (`0x005c8f20..0x005c8f4c`) executed live against the initialized `WidgetLayouter` singleton (`0x005cb700`) via real `WidgetLayouter::getWidget` (`0x005ca856`), proving both `err=0x2` (`ERR_GROUP_NOT_FOUND`) before `LayoutGroup` creation and `err=0x3` (`ERR_LAYOUT_NOT_FOUND`) after real `LayoutGroup(0x1111)` insertion via `0x005c7230`.
- **7 anchors honestly retained at `DECOMPILED`:** Each hits a concrete, live-observed hard runtime boundary (uninitialized `WidgetSystem` singleton at `0x005f1504`, uninitialized `ResourceManager` singleton at `0x0079ec14`/`0x007a1a70`, or external `libAppFw.so` `ViewBase` DSO imports) that would require full-system runtime initialization or disallowed stubbing to bypass.

| Shard | Before (`E3500004`) | After (`E3500005`) | States After |
| --- | ---: | ---: | --- |
| `X1A_container_header_parser` (12 anchors) | `73.33 %` | **`76.67 %`** | `5 SPEC_READY`, `7 DECOMPILED` |
| `X1B` / `X1C` / `X2A` / `X2B` / `X2C` / `X9R` (228 containers) | `100.00 %` | `100.00 %` (untouched) | `228 SPEC_READY` |
| **Overall `#uxcscn` (240 objects)** | **`98.67 %`** | **`98.83 %`** (`+0.16 pp`) | `0 UNMAPPED`, `0 LOCATED`, `7 DECOMPILED`, `233 SPEC_READY` |

> **Claim Discipline (`docs/map/CLAIM_DISCIPLINE.md`):** `#uxcscn` has no backlog outcome row in `docs/map/coverage.toml`. This audit documents exact offline Unicorn boundaries for `X1A` without faking Sony singletons or external DSOs.

## 2. Per-Anchor Live Unicorn Results (`[O]`)

| Anchor ID | Address | Decision | Observed Live Unicorn Evidence & Hard Runtime Boundary |
| --- | --- | --- | --- |
| `uxc.libobj.layout_converter_get_widget` | `0x005c8f20` | **`SPEC_READY`** | 100% body executed live (`ret=0`, `0` unexpected externals); `WidgetLayouter::getWidget` (`0x005ca856`) transitions `err=0x2` -> `err=0x3` after real `LayoutGroup(0x1111)` insertion. |
| `uxc.libobj.layouter_open_layout` | `0x005c7230` | `DECOMPILED` | Verified `NULL -> 3`, `id mismatch -> 3`, `type=2 -> 0xe` (inserting real `LayoutGroup`); valid `type=0` hits uninitialized `WidgetSystem` singleton at `0x005f1504`. |
| `uxc.libobj.layouter_switch` | `0x005c73a8` | `DECOMPILED` | Verified `same layout -> 3`, `NULL conv -> 3`, `type=2 -> 0xe`; distinct valid layout hits `WidgetSystem` at `0x005f1504`. |
| `uxc.libobj.layouter_open` | `0x005c753c` | `DECOMPILED` | Verified `factory_fn` dispatch + `NULL conv -> 3`, `type=2 -> 0xe`; valid `type=0` hits `WidgetSystem` at `0x005f1504`. |
| `uxc.libobj.resmgr_set_database` | `0x005ea0dc` | `DECOMPILED` | Tail-calls `0x0079ec10`; live Unicorn stops at `0x0079ec14` (uninitialized `ResourceManager` singleton). |
| `uxc.libobj.resmgr_sync_prefetch` | `0x005ea334` | `DECOMPILED` | Calls `0x007a1a68`; live Unicorn stops at `0x007a1a70` (uninitialized `ResourceManager` singleton). |
| `uxc.viewunified2.view_setting_menu_instance` | `0x00205574` | `DECOMPILED` | Stops fail-closed at external `libAppFw.so` import `_ZN8ViewBaseC2EP11ViewManager`. |
| `uxc.viewunified2.view_setting_menu_action1` | `0x002127e8` | `DECOMPILED` | Guard states `0`/`5` live-verified in `E3500003`; active state `1` stops fail-closed at external `libAppFw.so` import `_ZN8ViewBase9getWidgetEj`. |
