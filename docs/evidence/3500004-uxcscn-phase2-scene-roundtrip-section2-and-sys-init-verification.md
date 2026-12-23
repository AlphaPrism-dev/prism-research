# E3500004 - `#uxcscn` Phase 2 Full-Record Scene Round-Trip, Section-2 State-Override Decoder, Live Unicorn Verification Across All 183 Scene Containers, and `WidgetLayouter::sys_initialize`

- **Date:** 2026-12-13
- **Branch / Worktree:** `wave4-uxcscn-e9896` (stacked on audited `E3500003` commit `4c55f3435b8d333540fc449373b118ca60e87403`)
- **Tooling:** `tools/research/uxcscn_phase2_verify.py`, `tests/test_uxcscn_phase2.py`, Unicorn 2.1.4 (ARM/Thumb + VFP CP10/CP11)
- **Canonical Firmware Inputs (ILCE-6400 2.00 `nflasha15_unpacked`):**
  - `lib/libObj.so`: SHA-256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`
  - `lib/viewUnified2.so` .. `lib/viewUnified8.so` (7 DSOs, 183/183 `LG_*::MyLayoutGroupConverter` RTTI bindings; exact SHA-256s below)
  - `share/app/*.uxc`: all 183 `0x7e` scene containers (`X2A` 24 + `X2B` 21 + `X2C` 117 + `X9R` 21)
- **Receipt:** `artifacts/analysis/uxcscn/phase2_e9898_receipt.json` (git-ignored, LF-only, zero raw firmware string text)
- **Exact Commands:**
  ```powershell
  python -m tools.research.uxcscn_phase2_verify --promote
  python -m tools.research.render_uxcscn_status --write
  python -m tools.research.uxcscn_dashboard --check --out docs/uxcscn-map
  python -m tools.research.render_uxcscn_status --check
  python -m unittest tests.test_uxcscn_phase2 tests.test_uxcscn_phase1 tests.test_uxcscn_phase0 tests.test_uxc_scene_scan -v
  ```

## 1. Summary & Maturity Lift (`[O]`)

Phase-2 verification closes **100% of all 183 `0x7e` scene containers (`X2A`, `X2B`, `X2C`, `X9R`)** and **`X1A` `WidgetLayouter::sys_initialize` (`0x005cb700`)** to `SPEC_READY` via live Unicorn 2.1.4 execution of unmodified `libObj.so` machine code paired with a byte-exact `decode -> encode == original_bytes` round-trip proof over **every byte of all `1,539 / 1,539` scene records** (Header + Section 1 widget nodes + Section 2 state-override group tables + Section 3 zero alignment tails, **0 unparsed bytes**). Across the entire 228-container `#uxcscn` corpus, **228 / 228 containers (`100.00%`)** are now `SPEC_READY`. The remaining 8 `X1A` runtime-manager anchors depend on initialized OS/logger/runtime UI trees and remain honestly at `DECOMPILED`.

| Shard | Before (`E3500003`) | After (`E3500004`) | States After |
| --- | ---: | ---: | --- |
| `X1A_container_header_parser` (12 anchors) | `70.00 %` | **`73.33 %`** | `4 SPEC_READY`, `8 DECOMPILED` |
| `X1B_string_color_tables` (37 containers) | `100.00 %` | `100.00 %` (untouched) | `37 SPEC_READY` |
| `X1C_image_icon_atlases` (8 containers) | `100.00 %` | `100.00 %` (untouched) | `8 SPEC_READY` |
| `X2A_root_power_boot_scenes` (24 containers) | `60.00 %` | **`100.00 %`** | `24 SPEC_READY` |
| `X2B_menu_fn_caution_layouts` (21 containers) | `60.00 %` | **`100.00 %`** | `21 SPEC_READY` |
| `X2C_shooting_rec_playback_scenes` (117 containers) | `60.00 %` | **`100.00 %`** | `117 SPEC_READY` |
| `X9R_residue` (21 containers) | `60.00 %` | **`100.00 %`** | `21 SPEC_READY` |
| **Overall `#uxcscn` (240 objects)** | **`68.00 %`** | **`98.67 %`** (`+30.67 pp`) | `0 UNMAPPED`, `0 LOCATED`, `8 DECOMPILED`, `232 SPEC_READY` |

> **Claim Discipline (`docs/map/CLAIM_DISCIPLINE.md`):** `#uxcscn` has no backlog outcome row in `docs/map/coverage.toml`. Reaching `98.67%` (`228/228` containers `SPEC_READY`) verifies binary container/scene-record formats, round-trip serialization, live Unicorn `libObj.so` parser execution, and C++ RTTI converter bindings; it is **not** a full-system live-camera UI rendering or deployment claim.

## 2. Complete Byte-Exact `0x7e` Scene Record Format (`[O]`)

Every one of the `1,539` valid `0x7e` records across all `183` ILCE-6400 scene containers conforms with **0 exceptions** and passes byte-for-byte `encode_scene_record_exact(decode_scene_record_exact(rec)) == rec`:

1. **64-Byte Scene Header (`+0x00..+0x38`):**
   - `+0x00`: `u32 res_id` (`(res_id >> 24) == 0x7e`, `(res_id & 0x1fff) == slot`).
   - `+0x0c`: constant `2`; `+0x14`: constant `9`; `+0x1c`: Section-1 body offset (`0x38` in all 1,539 records).
   - `+0x20`: Section-2 offset relative to `record + 4` (`sec2_start = 4 + u32[+0x20]`).
   - `+0x24` & `+0x28`: Section-2 end / Section-3 start relative to `record + 4` (`u32[+0x24] == u32[+0x28]` in all 1,539 records; `sec2_end = 4 + u32[+0x24]`).
   - `+0x04/+0x08/+0x10/+0x18/+0x2c/+0x30/+0x34`: `0` in all 1,539 records.
2. **Section 1 (`[0x38 : sec2_start]`, Widget Nodes):**
   - `[u32 0][u8 A][u8 B==2A+1][u8 0][(A-1)*u16 LE node offsets relative to body+4]` followed by `A` nodes (`[u32 class_hash][u32 instance_hash][u32 style_hash][u8 sub_flags][u8 prop_count]` + `prop_count` properties `[u32 prop_id][u8 argc][typed_val * argc]`).
   - All `10,335 / 10,335` nodes end byte-exact at their next node offset (or `sec2_start` for the final node), with `9,131` extracted widget rects (`Position 0x0422571b` + `Size 0x5580021f`). The 2 inline string arguments (`tag 0x0b`) are hashed (`byte_len` + `sha256`) with zero raw firmware string text persisted.
3. **Section 2 (`[sec2_start : sec2_end]`, State-Override Group Table — Newly Decoded in `E3500004`):**
   - Directly matches `libObj.so` `0x005c341c` -> `0x005c33a4` -> `0x005c3300` -> `0x005c31a8` -> `0x005c24cc`:
     - `[u8 group_count]` (`0` in `1,001` records; `>= 1` in `538` records)
     - `[group_count * u16 LE group offsets relative to sec2_start]`
     - Each group: `[u32 state_group_hash][u8 target_count]` followed by `target_count` targets `[u32 target_instance_hash][u8 override_prop_count]` + `override_prop_count` typed properties.
   - Across all 183 containers: **`538` non-empty Section-2 tables, `1,259` state groups, `4,055` target widgets, `5,234` override properties**, `0` byte mismatches.
4. **Section 3 (`[sec2_end : len(rec)]`, Empty Count + 4-Byte Alignment Tail):**
   - Always `4 - (sec2_end % 4)` zero bytes (`1..4` bytes: empty Section-3 count byte `0x00` plus `0..3` zero alignment bytes) across all `1,539 / 1,539` records.

## 3. Live Unicorn 2.1.4 Verification Across All 183 Scene Containers (`[O]`)

Unmodified `libObj.so` (`60ffd2b0...`) was loaded with internal `.rel.plt` symbols resolved directly to `ELF_BASE + st_value` and ONLY standard C memory primitives (`malloc`/`calloc`/`free`/`memset`/`memcpy`) bound; any unexpected external import traps fail-closed (0 unexpected external hits across the entire run):

- **`0x0079dc40` & `0x0079d4b4..0x0079d5a4`:** `2,339` live Unicorn slot lookups (100% of valid, sparse, and first-OOB slots across all 183 containers), 0 mismatches.
- **`0x005c31a8` (`parse_property` with built-in `skip_apply=1` flag -> `0x005c24cc`):** `3,034` live Unicorn property parses across Section-1 widget nodes, 0 mismatches.
- **`0x005c3300` (Section-2 target-override parser -> `0x005c31a8` -> `0x005c24cc`):** `1,954` live Unicorn target parses across Section-2 tables, 0 mismatches.
- **`0x005c21f0` (`Q16.16 -> float32` with VFP enabled):** `728` live Unicorn fixed-point conversions, 0 mismatches.

| Shard | Containers | Scenes | Nodes | Rects | Sec-2 Non-Empty | UC Slots | UC Props | UC Sec-2 | Maturity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `X2A_root_power_boot_scenes` | 24 | 602 | 2,489 | 2,039 | 54 (68 grps) | 715 | 1,190 | 84 | **100.00 %** |
| `X2B_menu_fn_caution_layouts` | 21 | 119 | 1,064 | 1,010 | 17 (23 grps) | 169 | 236 | 10 | **100.00 %** |
| `X2C_shooting_rec_playback_scenes` | 117 | 668 | 5,517 | 4,861 | 370 (868 grps) | 1,179 | 1,308 | 1,336 | **100.00 %** |
| `X9R_residue` | 21 | 150 | 1,265 | 1,221 | 97 (300 grps) | 276 | 300 | 524 | **100.00 %** |
| **Total (Phase 2)** | **183** | **1,539** | **10,335** | **9,131** | **538 (1,259 grps)** | **2,339** | **3,034** | **1,954** | **100.00 %** |

## 4. 183 / 183 C++ `LG_*::MyLayoutGroupConverter` RTTI Bindings (`[O]`)

Scanning all `viewUnified*.so` DSOs in `nflasha15_unpacked/lib/` matches **183 / 183 (`100.00%`, 0 unmatched)** scene `.uxc` containers to their exact concrete C++ `LG_<name>::MyLayoutGroupConverter` class and concrete `Layout*` subclass counts:

| DSO | SHA-256 | Matched Scene Containers |
| --- | --- | ---: |
| `viewUnified2.so` | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` | 31 |
| `viewUnified3.so` | `e7dd44b0283d74854aee56d3c0c86f465ae4b867363ba712ef7e15c6fa1bae59` | 24 |
| `viewUnified4.so` | `0fe8f852b0f028ac7d1d55c613726b3949879cf7fdd44074e525ae302a6f2e62` | 67 |
| `viewUnified5.so` | `18c604ae724ce5eb69ff00781b89633c7bc8f79013892a1c4b449e5a44b4f697` | 19 |
| `viewUnified6.so` | `6f4115c7b2d61c720557b3d9746b016da689a9d25576451394f50d2b801cb5fb` | 20 |
| `viewUnified7.so` | `c48cde43ff22d808ad23c42019ddae516fff7da060004eb81ed2bb85012aa538` | 11 |
| `viewUnified8.so` | `a1a7769149a889804b568610e87b471a753487acd74cba4c54a7a683061af7f8` | 11 |
| **Total (7 DSOs)** | — | **183 / 183** |

## 5. `X1A` `WidgetLayouter::sys_initialize` (`0x005cb700`) Live Verification (`[O]`)

Executing unmodified `libObj.so` `0x005cb700` in Unicorn 2.1.4 with zero external stubs beyond `malloc`:
- 1st call allocates the `0xe0`-byte `WidgetLayouter` singleton (`0x40000000`), initializes internal hash tables via `0x005cabc4`, registers the `0x14`-byte root factory entry via `0x005cb6c8`, and returns `1` (`0` unexpected external calls).
- `0x005ca2a0` returns the initialized singleton pointer `0x40000000`.
- 2nd call increments the initialization refcount and returns `0` with identical singleton pointer `0x40000000`.
- The other 8 `X1A` runtime-manager anchors (`ResourceManager::setDatabase`, `syncPrefetchTextImage`, `LayoutGroupManager::open/switchLayout/openLayout`, `LayoutConverter::getWidget`, `ViewSettingMenuToInstance`, `ViewSettingMenu Action1`) hit `ux::core::Log::write` (`vsnprintf`/`snprintf`/`getpid`/`stderr`) or require live OS/UI trees and remain honestly at `DECOMPILED`.
