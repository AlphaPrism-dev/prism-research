# E3500003 - `#uxcscn` Phase 1 Live Unicorn Verification of `X1A` Parser/Converters, All 37 `X1B` Resource Tables, and All 8 `X1C` `uxd\x07` Image Atlases

- **Date:** 2026-12-13
- **Branch / Worktree:** `wave4-uxcscn-e9896` (based on `4aad8141827e6f8bea5d3952f8143ac7631e0f0a`)
- **Tooling:** `tools/research/uxcscn_phase1_verify.py`, `tests/test_uxcscn_phase1.py`, Unicorn 2.1.4 (ARM/Thumb), `src/a6400/devices/cxd90045_peripherals.py:ldec_lz77_decode`
- **Canonical Firmware Inputs (ILCE-6400 2.00 `nflasha15_unpacked`):**
  - `lib/libObj.so`: SHA-256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`
  - `lib/viewUnified2.so`: SHA-256 `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2`
  - `share/app/*.uxc`: 45 Phase-1 containers (`37` `X1B` `uxc\x07` tables + `8` `X1C` `uxd\x07` image atlases)
- **Receipt:** `artifacts/analysis/uxcscn/phase1_e9896_receipt.json` (git-ignored, deterministic, zero raw firmware string text)
- **Exact Commands:**
  ```powershell
  python -m tools.research.uxcscn_phase1_verify --promote
  python -m tools.research.render_uxcscn_status --write
  python -m tools.research.uxcscn_dashboard --check --out docs/uxcscn-map
  python -m tools.research.render_uxcscn_status --check
  python -m unittest tests.test_uxcscn_phase1 tests.test_uxcscn_phase0 tests.test_uxc_scene_scan -v
  ```

## 1. Summary & Maturity Lift (`[O]`)

Phase-1 verification closes **100% of all 45 `X1B` and `X1C` data containers** and **3 self-contained `X1A` parser/factory anchors** to `SPEC_READY` via live Unicorn 2.1.4 execution of unmodified `libObj.so` and `viewUnified2.so` code paired with exhaustive fail-closed payload decoders (0 errors across 264,452 string slots, 134 color/lang/style records, and 11,650 image descriptors). Runtime-manager `X1A` anchors (`ResourceManager`, `LayoutGroupManager`, `WidgetLayouter::sys_initialize`, `ViewSettingMenuToInstance`, `ViewSettingMenu Action1`) remain honestly at `DECOMPILED` (`Action1` lifted from `LOCATED` to `DECOMPILED`).

| Shard | Before (`4aad8141`) | After (`E3500003`) | States After |
| --- | ---: | ---: | --- |
| `X1A_container_header_parser` (12 anchors) | `54.17 %` | **`70.00 %`** | `3 SPEC_READY`, `9 DECOMPILED` |
| `X1B_string_color_tables` (37 containers) | `25.00 %` | **`100.00 %`** | `37 SPEC_READY` |
| `X1C_image_icon_atlases` (8 containers) | `25.00 %` | **`100.00 %`** | `8 SPEC_READY` |
| `X2A` / `X2B` / `X2C` / `X9R` (183 containers) | `60.00 %` | `60.00 %` (untouched) | `183 DECOMPILED` |
| **Overall `#uxcscn` (240 objects)** | **`53.58 %`** | **`68.00 %`** (`+14.42 pp`) | `0 UNMAPPED`, `0 LOCATED`, `192 DECOMPILED`, `48 SPEC_READY` |

> **Claim Discipline (`docs/map/CLAIM_DISCIPLINE.md`):** `#uxcscn` has no backlog outcome row in `docs/map/coverage.toml`. This record verifies offline container formats, binary parser/factory contracts, and `/dev/ldec` texture decompression in Unicorn 2.1.4; it is **not** a full-system live-camera OSD rendering proof or a firmware deployment claim.

## 2. `X1A` Findings & Open Questions Closed (`[O]`)

1. **Inner header flags `u8[0] >> 7` (`0x0079d4b4`) and `u8[1]` (`0x0079d4de`):**
   - `0x0079d4b4` (`u8[0] >> 7`) is the **external/on-demand container flag**. All 4 callers (`0x0079daac`, `0x0079dd06`, `0x0079de2a`, `0x0079de9e`) test `0x0079d4b4(r0) != 0` to query the cache (`0x007a8ba2`) or load from disk (`0x0079dcf4`) using the filename pointer at `0x0079d4be` (`r0 + 1`). When `0` (all 228 on-disk `.uxc` files), the container is already memory-resident.
   - `0x0079d4de` (`u8[1]`) is a container auxiliary sub-flags byte checked only at `0x0079db14` and `0x0079db2c` (`0x00` in all 228 files).
   - `0x0079d5e2` (`(outer_flags >> 26) & 1`) is the **`O_DIRECT` external-file flag**, set (`0x04000000`) exclusively on `image_cmn_o_direct_169.uxc`.
   - All 11 inner-header/lookup functions (`0x0079d4b4..0x0079d5a4`) and outer magic/flag validators (`0x0079dc40`, `0x0079dc9c`, `0x0079d5c4`, `0x0079d5ce`, `0x0079d5e2`) executed cleanly in Unicorn 2.1.4 across real `mode=0`, real `mode=3`, synthetic `mode=1`/`bit7=1`/`u8[1]=0x5a`, `O_DIRECT`, and negative bad-magic inputs.
2. **Concrete `LayoutGroupConverter` & `LayoutConverter` subclasses for `viewRootPowerSw.uxc` and `viewSettingMenu.uxc`:**
   - **`viewSettingMenu.uxc`** (layout group hash `0xaadca2c7`, registered at `0x00210976` via `ViewBase::setLayoutManagementInformation(0xaadca2c7, factory_fn=0x00204fb5)` from GOT `0x0094d2b8`):
     - Executing unmodified `0x00204fb4` in Unicorn 2.1.4 (with a bump-allocator binding on `malloc` GOT `0x009450f0` and real base ctor `0x001582d8`) constructs **`LG_viewsettingmenu::MyLayoutGroupConverter`** (`0x00204f90`, vtable `0x008e15e0 + 8`).
     - `.rodata` RTTI enumerates **19 classes** under `LG_viewsettingmenu`: `MyLayoutGroupConverter`, `LayoutConverterBase`, and **17 concrete `LayoutConverter` subclasses** (`LayoutCHANGE_BROWSER_VIEW_MODE`, `_5`, `_6`, `LayoutCUSTOM_PAGE_MENU`, `LayoutEXEC_SHOW_MESSAGE`, `LayoutFIRST_LEVEL_MENU`, `LayoutFUNCTION_HELP_GUIDE`, `LayoutMY_MENU_ADD_DELETE_MSG`, `LayoutMY_MENU_CONFIRMATION`, `LayoutMY_MENU_OPTION`, `LayoutMY_MENU_SELECTION_POS1`, `POS2`, `LayoutPROTECTION_MENU`, `LayoutSECOND_LEVEL_MENU`, `LayoutSECOND_LEVEL_PAGE_FN_MENU`, `LayoutSECOND_LEVEL_PAGE_MYDIAL_MENUE`, `LayoutSHOW_MSG`).
   - **`viewRootPowerSw.uxc`** (layout group hash `0xfb002cb9`):
     - Executing unmodified `0x002321f0` + `vtable[2]` (`0x00231688`) in Unicorn 2.1.4 constructs **`LG_viewrootpowersw::MyLayoutGroupConverter`** (vtable `0x008e28d8 + 8`) and returns `0xfb002cb9`.
     - `.rodata` RTTI enumerates **10 classes** under `LG_viewrootpowersw`: `MyLayoutGroupConverter`, `LayoutConverterBase` (`0x002320ac`), and **8 concrete `LayoutConverter` subclasses** (`LayoutHALTING`, `LayoutPOWER_OFF`, `LayoutPOWER_ON`, `LayoutPOWER_ON_EVF`, `LayoutPOWER_ON_MOV_CLASSICAL`, `LayoutPOWER_ON_NORMAL`, `LayoutPOWER_ON_ST_CLASSICAL_WRITING`, `LayoutPOWER_ON_STL_CLASSICAL`).
3. **`ViewSettingMenu Action1` (`0x002127e8`, promoted `LOCATED -> DECOMPILED`):**
   - Dispatches on state `[this + 0x14c]`: states `1`/`2` query widget `0xa056f604` (`0x5ab424`/`0x207c4a`/`0x5ac044`) transitioning between `1` and `2`; states `3`/`4` query widget `0xdabd8bcb` (`0x562b18`/`0x20c39c`/`0x562f26` + `0x2122b8`/`0x211bbc`/`0x209294`/`0x209248`) transitioning between `3` and `4`. Out-of-range states (`0`, `5`) live-verified in Unicorn to return immediately without mutating `[this + 0x14c]`.

## 3. `X1B` All 37 Resource Tables Verified (`[O]`, Refinements to `E0857`/`UXC04`)

Total live Unicorn 2.1.4 calls to unmodified `libObj.so` `0x0079d5a4` across `X1B`: **`16,054`** (0 mismatches).

1. **`string_*.uxc` (all 34 localization tables, `0x1e` namespace, zero raw string text persisted):**
   - Total scanned: **`264,452` slots** (`245,344` valid + `19,108` sparse sentinels, `12,882,556` UTF-8 payload bytes) — 100% pass `res_id == 0x1e04e000 | slot`, NUL termination, and strict UTF-8 decoding.
   - **Why `string_canadianfrench.uxc` uses `table_mode=0` while the other 33 use `table_mode=3`:** `mode=0` (`0x0079d550`) stores 16-bit offsets `<< 2` with `0xffff` sentinel, capping the maximum byte offset at `0xfffe * 4 = 262,136` B. `string_canadianfrench.uxc` has payload span `254,360` B (`max_rel_offset = 254,352 <= 262,136`), whereas all 33 other string tables exceed `262,136` B (ranging from `string_simplifiedchinese.uxc` at `299,552` B, `split_idx=3191`, up to `string_hindi.uxc` at `778,872` B, `split_idx=1199`), requiring `mode=3` (`header_size=12`, `u16 split_idx` at `r0 + 8 = file + 16`, bit-15 `0x8000` halfword extension `((u16[0] & 0x7fff) << 16 | u16[1]) << 2` per `0x0079d564..0x0079d596`).
   - Full `7,779`-slot live Unicorn sweeps passed on both `string_canadianfrench.uxc` (`mode=0`) and `string_english.uxc` (`mode=3`), plus live Unicorn boundary/threshold/sentinel/OOB sweeps on all 32 remaining string tables.
2. **`color_cmn.uxc` (`312` B, SHA-256 `0bcce398...`):** All `36` slots (`28` valid + `7` sparse + `1` OOB) live-verified via `0x0079d5a4`; every record is `(u32 res_id 0x3a094000|slot, u8 R, u8 G, u8 B, u8 A)` matching `libObj.so` `0x0079e666` (`stella::CColor(r,g,b,a)`).
3. **`lang_cmn.uxc` (`1,048` B, SHA-256 `29d40af5...`) — refines `E0857`/`UXC04`:**
   - Earlier `E0857` described all 47 records as `0x36` font names. Fail-closed verification proves `lang_cmn.uxc` is a **mixed `0x36` + `0x26` table**:
     - **Slots `0..4` (`5` records, `ns = 0x36`):** NUL-terminated ASCII font names (`FONT_UNIVERS`, `FONT_JAPANESE`, `FONT_KOREAN`, `FONT_S_CHINESE`, `FONT_T_CHINESE`).
     - **Slots `5..46` (`42` records, `ns = 0x26`, 20 B each):** `alcor::FontAttribute` records (`36` with `presence_mask = 0x0001` mapping camera languages to font IDs `0x02066000..0x02066004`, plus `3` with `mask = 0x0100` and `3` with `mask = 0x0200`).
   - All `48` slot lookups + `78` live Unicorn calls to `libObj.so` `0x00789876` (`has_font_id`) and `0x00789884` (`get_font_id`) passed with 0 mismatches.
4. **`style_cmn.uxc` (`1,864` B, SHA-256 `23cd955b...`) — refines `E0857`/`UXC04`:**
   - Earlier `E0857` described all 59 records as 36-byte records. Fail-closed verification paired with `libObj.so` `0x007a05f4` (`namespace 9 = 0x26 >> 2`) and `0x00789868..0x0078998e` proves `style_cmn.uxc` has **two `alcor::FontAttribute` record layouts** gated by the `u16` presence bitmask at `record + 4`:
     - **`33` records (`24` B, `presence_mask = 0x0006`):** `bit 1` (`has_font_size` at `attr + 2`) + `bit 2` (`has_font_width` at `attr + 3`).
     - **`26` records (`36` B, `presence_mask = 0x0008`):** `bit 3` (`has_fore_color` RGBA8888 at `attr + 8..11`).
   - All `60` slot lookups + `302` live Unicorn calls to `libObj.so` `0x00789876..0x0078991c` passed with 0 mismatches.

## 4. `X1C` All 8 `uxd\x07` Image Atlases Verified (`[O]`, `11,650 / 11,650` Exact Matches)

Matching `libObj.so` `0x007a2696..0x007a278e` (`desc = record + 4` after `u32 res_id`):
- `0x007a2696`: `flags >> 31` (`bit 31` alpha/blend flag; `0` in `0x60000000`, `1` in `0xe0000000`/`0xe8000000`/`0x80000000`).
- `0x007a26a0`: `(flags >> 28) & 7` (`6` = `/dev/ldec` LZ77 compressed; `0` = raw `O_DIRECT` uncompressed).
- `0x007a26ba`: `(flags >> 27) & 1` (**9-patch / stretchable slice metadata present**, set in all `110` `0xe8000000` records — refines `E0857`/`UXC04` which assumed fixed 20-byte descriptors for all entries!).
- `0x007a272c`: returns pointer to `(u32 comp_or_raw_size, u32 data_offset relative to desc)`:
  - When `bit 27 == 0` (`0x007a2780`): `desc + 0x08` (`20`-byte descriptor).
  - When `bit 27 == 1` (`0x007a2754..0x007a2772`): `desc + (u8[desc + 8] << 3) + 0x0c` (`40`-byte descriptor for `n_slices = 2`).

Live Unicorn 2.1.4 verified `229` calls across all 8 files (`0x0079dc9c`, `0x0079d5e2`, `0x0079d5a4`, and `0x007a2696..0x007a272c`), and exhaustive decompression/bounds verification closed **100% (`11,650 / 11,650`)** of descriptors with **0 errors**:

| Container | Size (B) | Valid / Slots | `flags` Breakdown | Verified Payload | Uncompressed (B) |
| --- | ---: | ---: | --- | --- | ---: |
| `image_cmn_169.uxc` | 26,227,968 | 6,550 / 7,016 | `0xe0`: 6,457; `0xe8`: 90; `0x60`: 3 | 6,550/6,550 LDEC (`8x8` RGBA4444) | 141,462,784 |
| `image_cmn_o_direct_169.uxc` | 1,229,312 | 2 / 2 | `0x80000000`: 2 (`O_DIRECT` bit26=1) | 2/2 raw `640x480x2` (512B-aligned) | 1,228,800 |
| `image_DSC_Entry_Only_169.uxc` | 521,036 | 264 / 264 | `0xe0`: 262; `0xe8`: 2 | 264/264 LDEC | 3,000,960 |
| `image_DSC_Only_169.uxc` | 12,142,684 | 2,207 / 2,521 | `0xe0`: 2,199; `0xe8`: 5; `0x60`: 3 | 2,207/2,207 LDEC | 46,324,608 |
| `image_DSLR_Only_169.uxc` | 2,743,984 | 676 / 750 | `0xe0`: 660; `0xe8`: 13; `0x60`: 3 | 676/676 LDEC | 11,042,688 |
| `image_EVF.uxc` | 2,929,504 | 1,746 / 2,145 | `0xe0`: 1,744; `0x60`: 2 | 1,746/1,746 LDEC | 16,724,736 |
| `image_Fn_Menu_169.uxc` | 148,160 | 37 / 37 | `0xe0`: 37 | 37/37 LDEC | 468,864 |
| `image_Rich_Help_Guide_169.uxc` | 4,708,728 | 168 / 183 | `0xe0`: 168 | 168/168 LDEC | 17,255,424 |
| **Total (8 `uxd\x07` atlases)** | **50,651,560** | **11,650 / 12,918** | `0xe0`: 11,527; `0xe8`: 110; `0x60`: 11; `0x80`: 2 | **11,648 LDEC + 2 raw = 11,650/11,650** | **237,508,864** |

## 5. Assumptions, Boundaries, and Next Steps (`[U]`)

- **Unverified / Remaining `DECOMPILED`:** The 9 runtime-manager anchors in `X1A` (`ResourceManager::setDatabase`, `syncPrefetchTextImage`, `LayoutGroupManager::open/switchLayout/openLayout`, `LayoutConverter::getWidget`, `WidgetLayouter::sys_initialize`, `ViewSettingMenuToInstance`, `ViewSettingMenu Action1` states 1..4) require initialized `libObj.so` / `WidgetLayouter` runtime state and stay honestly at `DECOMPILED`.
- **Phase-2 scope (untouched here):** All 183 `0x7e` scene containers (`X2A`/`X2B`/`X2C`/`X9R`) remain at `DECOMPILED` (`60.00%`) awaiting live `WidgetLayouter` / `LayoutConverter` scene-instantiation replay.
