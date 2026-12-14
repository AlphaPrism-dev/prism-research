# E9905 - Cross-Body Native Widget/UXC Contracts and `.uxc` Runtime Loading / 8-Slot LRU Cache Lifecycle

- **Date:** 2026-12-13
- **Branch:** `feat/uxc-overlay-probe` (stacked on `origin/main` `0ed05f983`)
- **Tooling:** `tools/research/uxc_overlay_probe.py`, `tests/test_uxc_overlay_probe.py`
- **Canonical Firmware Inputs (verified by SHA-256):**
  - `ILCE-6400 2.00` (`8.2.5.7`): `lib/libObj.so` SHA-256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`, `lib/viewUnified2.so` SHA-256 `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2`, `share/app/global.xdb` (`10,092 B`), `share/app/viewStlrec.uxc`, `share/app/viewmovierecpatch.uxc`, `share/app/viewSettingMenu.uxc`
  - `ILCE-7C 2.03`: `lib/libObj.so` SHA-256 `a05b335ef505cc830d1f7fbead792eca4e77dbdb4e642d2225bd9983201ddfa8`
  - `ILCE-7M3 4.04`: `lib/libObj.so` SHA-256 `1117453a969c9dedeb9bf6b006514fd9c2644a79085590a797189df109d64d23`
- **Exact Commands:**
  ```powershell
  python -m tools.research.uxc_overlay_probe --libobj <path/to/libObj.so> --body ilce_6400_200 --xdb <path/to/global.xdb>
  python -m unittest tests.test_uxc_overlay_probe -v
  python -m tools.research.knowledge_map build
  python -m tools.research.knowledge_map check
  python -m tools.research.ci_check --summary
  ```

## 1. Executive Summary (`[O]`)

1. **Cross-body native widget APIs pinned across 3 bodies:** All 10 exported `libObj.so` widget/resource-manager symbols (`WidgetLayouter::getWidget`, `LayoutConverter::getWidget`, `WidgetSystem::sys_getInstance`, `WidgetSystem::getWidget`, `GEN_Label::setTextDirect`, both `Widget::setMode` overloads, `Widget::getMode`, `ResourceManager::sys_getInstance`, `ResourceManager::setDatabase`) and all internal `libra` archive/cache functions are verified byte-for-byte on `ILCE-6400 2.00`, `ILCE-7C 2.03`, and `ILCE-7M3 4.04`.
2. **Critical `MlBusApi` wrapper ABI finding (`[O]`):**
   - `WidgetLayouter::getWidget(uint32_t group_id, uint32_t layout_id, uint32_t widget_id, ErrorCode *err_out)` is a **static** Thumb method (`r0=group_id, r1=layout_id, r2=widget_id, r3=&err_out` non-NULL) — no `this` pointer is required.
   - UXC-instantiated panels (`class_hash = 0x43c8f9bb`) and labels (`class_hash = 0x76f0b37a`) are `LayoutableWidgetBaseCustom` wrappers that embed `GEN_Panel` / `GEN_Label` at **`this + 0x1d8`** (`viewUnified2.so` constructors `0x005c65cc` and `0x00587874`). The label wrapper's `vtable[+0x1ac]` (`0x005877d6`) executes `add.w r0, r0, #0x1d8; b.w GEN_Label::setTextDirect`. Calling `GEN_Label::setTextDirect` directly on a `0x76f0b37a` pointer without adding `+0x1d8` (or going through `vtable[+0x1ac]`) would write to the wrong object offset.
3. **Definitive `.uxc` runtime loading & caching verdict (`[O]`):**
   - `ResourceManager::setDatabase` (`0x005ea0dc` -> `0x0079ec10` -> `0x007a8418` -> `0x0079d980`) opens **only** `global.xdb` (`uxa\x07`), records the base directory (`db_obj + 0x10`), and does **not** eagerly open `.uxc` containers at boot.
   - Per-view `.uxc` loads go through `libra::getArchive` (`0x0079dcf4`), which first queries a 2-tier RAM cache (`cacheLookup` `0x007a8ba2`: active refcounted list at `cache_mgr + 0x4a8` + **8-slot LRU cache** at `cache_mgr + 0x4a0`, count at `+0x4b0`, evicting the oldest entry only when `count > 7` via `cmp r3, #7; bls` at `0x007a9008`).
   - Only on a cache miss does `openArchiveFromDisk` (`0x0079d6c8`) build `<base_dir>/<filename>`, call `loadFile` (`0x007aacc2`) -> `posixOpen` (`0x007aaaec`: `open(path, O_RDONLY)` @ `0x007aaafe`), validate `uxc\x07` (`0x0079dc40`) or `uxd\x07` (`0x0079dc9c`), and insert the archive into the active list (`0x007a8b86`).
   - **Consequence:** Pre-`im.elf` `sd_boot.sh` `mount --bind /tmp_bt/mods/uxc/<name>.uxc /usr/share/app/<name>.uxc` works for **100% of `.uxc` files**. Post-boot live `mount --bind` works **only** for views not yet loaded (or evicted past the 8-slot LRU) and **fails for `viewStlrec.uxc`** and recently visited views (`viewSettingMenu.uxc`, `viewmovierecpatch.uxc`). Therefore **`MlBusApi::uxc_register_override`** (hooking `libra::getArchive` or `openArchiveFromDisk` + cache invalidation) is definitively required for non-SD-boot hot-reload.

> **Claim Discipline (`docs/map/CLAIM_DISCIPLINE.md`):** `#uxcscn` has no backlog outcome row in `docs/map/coverage.toml`. All observations here are `[O]` static ELF/instruction/container verifications across canonical firmware binaries; live hardware hot-reload execution awaits Phase B camera testing.

## 2. Cross-Body `libObj.so` Native Widget & `libra` VAs (`[O]`)

All exported entry points below are Thumb (`bit 0 = 1`) verified via `.dynsym` and Capstone disassembly; internal `libra` VAs are even code addresses verified across all three bodies with identical relative offsets (`openArchiveFromDisk = parse_xdb - 0x2b8`, `uxc_magic_lit = parse_xdb + 0x310`, `getArchive = parse_xdb + 0x374`, `cacheInsert = db_setdb + 0x76e`, `cacheLookup = db_setdb + 0x78a`, `cacheRelease = db_setdb + 0xbb6`, `lru_cmp7 = db_setdb + 0xbf0`).

| Symbol / Function | `ILCE-6400 2.00` (`60ffd2b0`) | `ILCE-7C 2.03` (`a05b335e`) | `ILCE-7M3 4.04` (`1117453a`) | Notes (`[O]`) |
| --- | --- | --- | --- | --- |
| `WidgetLayouter::getWidget` | `0x005ca857` | `0x005f05ef` | `0x005bc42f` | STATIC (`r0=grp, r1=lay, r2=wgt, r3=&err_out`) |
| `WidgetLayouter::getSingleton` (internal) | `0x005ca2a0` | `0x005f0038` | `0x005bbe78` | Called by `WidgetLayouter::getWidget` |
| `LayoutConverter::getWidget` | `0x005c8f21` | `0x005eecb9` | `0x005baaf9` | `this->vtable[+8/+0xc]` -> `WidgetLayouter::getWidget` |
| `WidgetSystem::sys_getInstance` | `0x005f0da9` | `0x00617025` | `0x005e5dc1` | Singleton accessor |
| `WidgetSystem::getWidget` | `0x005f19f9` | `0x00617c79` | `0x005e6a11` | `(this, const ux::core::ID&)` |
| `GEN_Label::setTextDirect` | `0x003c8947` | `0x0011556f` | `0x0010d26b` | Direct `GEN_Label*` (or `0x76f0b37a + 0x1d8`) |
| `Widget::setMode(Widget::WidgetMode)` | `0x005ed9a1` | `0x00613c1d` | `0x005e29b9` | Virtual thunk (`vtable[+0x18]`, sz=12) |
| `Widget::setMode(ux::wgtsys::WidgetMode)` | `0x005ed545` | `0x006137c1` | `0x005e255d` | Base impl (`[this+0x21]=mode`, `mode==3` hides) |
| `Widget::getMode` | `0x005ed989` | `0x00613c05` | `0x005e29a1` | Reads current `WidgetMode` |
| `ResourceManager::sys_getInstance` | `0x005e9fdd` | `0x00610259` | `0x005deff5` | Singleton accessor |
| `ResourceManager::setDatabase` | `0x005ea0dd` | `0x00610359` | `0x005df0f5` | Tail-calls `resmgr_setdb_impl` |
| `libra::db_setdb` (internal) | `0x007a8418` | `0x0085e110` | `0x008208f0` | Calls `libra::parse_xdb` |
| `libra::parse_xdb` (internal) | `0x0079d980` | `0x00853678` | `0x00815e58` | Opens `global.xdb`, stores base dir at `+0x10` |
| `libra::openArchiveFromDisk` (internal) | `0x0079d6c8` | `0x008533c0` | `0x00815ba0` | Builds `<base_dir>/<fname>` -> `loadFile` -> `open()` |
| `libra::getArchive` (internal) | `0x0079dcf4` | `0x008539ec` | `0x008161cc` | `cacheLookup` -> miss -> `openArchiveFromDisk` -> `cacheInsert` |
| `libra::cacheLookup` (internal) | `0x007a8ba2` | `0x0085e89a` | `0x0082107a` | Scans active (`+0x4a8`) & 8-slot LRU (`+0x4a0`) |
| `libra::cacheRelease` (internal) | `0x007a8fce` | `0x0085ecc6` | `0x008214a6` | Moves refcnt=0 to LRU (`cmp r3, #7; bls` at `+0x3a`) |
| `libra::lru_cmp7` instruction VA | `0x007a9008` | `0x0085ed00` | `0x008214e0` | Verified `0x2b07 0xd9xx` (`cmp r3, #7; bls`) |

## 3. Verified UXC Widget `class_hash`, `prop_id`, and `global.xdb` Group Contracts (`[O]`)

Extracted from `viewUnified2.so` `WidgetClassInfoC1Ej` registrations (`386` classes), `applyProperties` methods (`0x003db8b4` and `0x003d8270`), and `global.xdb` (`189` entries):

- **Widget `class_hash` (`style_hash = 0x00000000`, `sub_flags = 0x00`):**
  - `0x43c8f9bb`: `GEN_Panel` layoutable wrapper (ctor `0x005c65cc`, embedded `GEN_Panel` at `+0x1d8`, `vtable[+0x1b0]` -> `GEN_Panel::setColor`).
  - `0x76f0b37a`: `GEN_Label` layoutable wrapper (ctor `0x00587874`, embedded `GEN_Label` at `+0x1d8`, `vtable[+0x1ac]` -> `GEN_Label::setTextDirect`, `+0x1b0` -> `setText`, `+0x1b4` -> `setFontSize`, `+0x1b8` -> `setFontStyle`, `+0x1bc` -> `setHorizontalAlign`, `+0x1c0` -> `setVerticalAlign`).
  - `0x5f07f17d`: `PAS_Icon` (`_ZN8PAS_IconC1Ev`).
  - `0x1a5a41f5`, `0x169a28b3`: Built-in `libObj.so` layout root/slot structural widgets.
- **Property `prop_id` hashes (`[O]`):**
  - Common: `0x0422571b` Position (`vec2(0x0e)[q16, q16]` -> `Widget::setLocalPos`), `0x5580021f` Size (`q16, q16` -> `Widget::setSize`), `0xa7394cc3` DispState/Visibility (`u8(0x11) 0|1` -> `LayoutableWidgetBase::setDispState`), `0x409b0b1f` DispLevel (`ref(0x90)` -> `setDispLevel`), `0x72dc12e4` FilterAlpha (`u8` -> `Widget::setFilterAlpha`), `0x00ed7599` View/Type ID (`vtable[+0x198]`).
  - Panel (`0x43c8f9bb`): `0x9234bdc3` Color ResID (`ref(0x8d)` -> `GEN_Panel::setColor`).
  - Label (`0x76f0b37a`): `0x905a43e0` Text ResID (`ref(0x8d)` -> `setText`), `0xbfad4621` FontSize (`ref(0x8d)`), `0x410d7649` FontStyle (`ref(0x8d)`), `0x6c0acfdb` HAlign (`ref(0x8d)`), `0x25cecb0f` VAlign (`ref(0x90)`).
- **`global.xdb` (`uxa\x07`, 189 entries) -> `0x7e` `res_id` base (`0x7e000000 | (group_index << 13)`):**
  - `viewStlrec.uxc`: `group_index = 0x0004`, `res_id_base = 0x7e008000` (`24` scene records `0x7e008000..0x7e008054`).
  - `viewmovierecpatch.uxc`: `group_index = 0x001d`, `res_id_base = 0x7e03a000` (`34` scene records).
  - `viewSettingMenu.uxc`: `group_index = 0x004c`, `res_id_base = 0x7e098000` (`17` scene records).
