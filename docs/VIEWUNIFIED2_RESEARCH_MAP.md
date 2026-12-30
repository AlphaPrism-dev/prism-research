# `viewUnified2.so` research map (Phase 0 output)

![viewUnified2.so deep-analysis progress](https://raw.githubusercontent.com/AlphaPrism-dev/prism-research/status-assets/viewunified2-status.svg)

This page is the **Phase 0 map of the deep research required per area** of the
ILCE-6400 `viewUnified2.so` shared library (`ViewBaseProduct` / `PAS_*` / `CmnPanelCommonPattern` /
`MovieRecView` / `CmnViewAfDraw` / `ViewSinglePb`). It assigns every measured item to one of ten
domain shards (`V1A`–`V1C`, `V2A`–`V2F`, `V9R`) at `UNMAPPED` (`0.00 %` starting maturity).

| Item | Value |
| --- | --- |
| Input (FW 2.00 updater) | `firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/viewUnified2.so` |
| SHA-256 | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |
| Size / format | `11,530,552` B, ELF32 ARM little-endian shared object (25 sections) |
| Physical camera build | `fa534aa2160fc3e9c93119a85bdd9f1988b5f9f64b62c43fad178fabe4fa823d` (`11,530,508` B, `artifacts/hardware/live-libs/viewUnified2.so`) |
| Generated data | `artifacts/analysis/viewunified2-map/` (`viewunified2_map.sqlite`, `viewunified2_index_report.json`, `viewunified2_progress.md`) |

## 1. Reproduce the skeleton

```powershell
# Scan ELF -> SQLite map -> shards -> progress dashboard
.\venv\Scripts\python.exe -m tools.research.viewunified2_indexer build `
    firmware\extracted_a6400\firmware.tar_unpacked\0700_part_image\dev\nflasha15_unpacked\lib\viewUnified2.so `
    --out artifacts\analysis\viewunified2-map

# Read-only shard validation & SVG render
.\venv\Scripts\python.exe -m tools.research.viewunified2_dashboard --check --out docs/viewunified2-map
.\venv\Scripts\python.exe -m tools.research.render_viewunified2_status --write
```

## 2. Measured ELF profile

| Metric | Weight | Denominator | Notes |
| --- | ---: | ---: | --- |
| ELF ABI & Init | 15% | **10** | ELF32 PHDR/GOT, 1,429 `.init_array` ctors, `.rel.plt`, `.ARM.exidx`, panel aspect & `_169` layout contracts |
| Exported C++ API | 20% | **1,951** | `.dynsym` defined `FUNC` symbols (`CmnForUseMultipleViewStatus`, `ViewBaseProduct`, `LG_master_*`, `PAS_*`, ...) |
| `[TAG]` Subsystems | 15% | **42** | Unique `[TAG]` tokens across `4,981` NUL-terminated `.rodata` strings (`[ANK]`, `[CKG_DEBUG]`, `[ACT_HLG]`, `[MovieRecView]`, ...) |
| `.ARM.exidx` Functions | 30% | **31,062** | `30,463` unique PREL31 unwind starts in `.text` (`0x156588..0x666968`) + exported entry points |
| External `UND` Imports | 20% | **1,639** | `.dynsym` undefined external symbols (`ux`, `ViewBase`, `InputService`, `LayoutableWidgetBase`, `GEN_*`, `DefRootView`) |

### Open Gate / LCD Aspect Priority (`V2A` & `V2B`)

Rear-LCD aspect handling in `viewUnified2.so` uses enum values.
`CmnPanelCommonPattern::getPanelDisplayPattern()` (`0x2BF8EC`) selects a
pattern from settings. `isPanelAspect16_9` (`0x2FB768`) tests whether the
target aspect enum is 2 or 4. The movie REC layout family is `_169`-only.
[E0754](evidence/0754-a6400-open-gate-round6-avlog-and-3200-3264-candidates.md#4-movie-rear-lcd-aspect-640x360-169-versus-640x428-32-observed)
· [E9319](evidence/9319-viewunified2-v2a-panel-aspect.md)

- The AF-drag boundary checker at `0x2C1804` reads the 6×9 `{f64 x, f64 y,
  f64 w, f64 h}` table at `0x77D090`. It includes the stock 3:2 rectangle
  `(0, 26, 640, 428)` and the 16:9 rectangle `(0, 60, 640, 360)`.
- `CmnViewFocus::doConvertCoordOsdtoYuv` at `0x2CC9B0` uses the parallel
  table at `0x785158`. The `CmnViewFocus` constructor installs the table
  through GOT slot `0x94D814` into the pointer at `0xB2B530`.
- The widget-geometry functions read integer rectangles at `0x7C35B4`.
  The runtime binding to `.uxc` resources remains open.

The V2B factory binds eight Movie REC `_169` layout IDs. Two of those
IDs appear in `viewmovierecpatch.uxc` for the left and right Fn layouts.
The `MovieRecView` widget-update path uses `isPanelAspect16_9()` for
widget positioning. Which layout the camera selects under each panel
setting remains open. The `ACT_HLG` tag has four static logging consumers.
[E9377](evidence/9377-viewunified2-v2b-movie-rec-and-hlg.md)

### Per-orientation AF getters (`V2D`)

Twenty-seven `CmnWrpOrientationRegisterAF` getters are replayed from updater files alone, through their
singleton and vtable, with `tools.research.viewunified2_orientation_replay`.
[E3700002](evidence/3700002-viewunified2-orientation-af-getters-replay.md). The other fifteen
exports of the class (setters, resets, one predicate, one getter) are replayed against original `backup.ko`
with `tools.research.viewunified2_orientation_requests`.
[E3700003](evidence/3700003-viewunified2-orientation-af-setters-and-resets-replay.md)

### Focus-area cursor moves (`V1A`)

`tools.research.viewunified2_focus_cursor_replay` replays the twenty `CmnFocusPos::moveCursor...`
exports. Ten move the focus area on a 19 x 17 grid, limited to a centered rectangle that depends on
model info. Ten step between fifteen wide zones.
[E3700004](evidence/3700004-viewunified2-focus-cursor-replay.md)

### Widget, icon and menu replay

`tools.research.viewunified2_view_widget_replay` replays six `ViewBaseProduct` exports on an object built by its
original constructor: highlighted item, wait list and animation triggers.
[E3700005](evidence/3700005-viewunified2-view-highlight-replay.md)

`tools.research.viewunified2_view_widget_replay` adds a widget's display level, one dial step and the position of a
movable icon. [E3700006](evidence/3700006-viewunified2-widget-position-replay.md)

`tools.research.viewunified2_icon_update_replay` replays six exports of playback icons. The original resource
manager runs on the image and font files of the updater.
[E3700007](evidence/3700007-viewunified2-playback-icon-replay.md)

`tools.research.viewunified2_icon_update_replay` adds eight `WidgetUpdateSync` exports of print, GPS, panorama, HDR,
DRO and exposure icons. [E3700008](evidence/3700008-viewunified2-sync-icon-replay.md)

`tools.research.viewunified2_icon_update_replay` adds five exports of the battery icon, zoom bar, viewfinder
exposure scale and exposure meter. [E3700009](evidence/3700009-viewunified2-meter-icon-replay.md)

`tools.research.viewunified2_pas_widget_replay` replays ten exports of the level bar, image balloon, focus window
and zone area widgets. [E3700010](evidence/3700010-viewunified2-pas-widget-replay.md)

`tools.research.viewunified2_pas_widget_replay` adds the image setters of the Fn menu button and two calls of the
menu popup. [E3700011](evidence/3700011-viewunified2-fn-menu-popup-replay.md)

`tools.research.viewunified2_pas_widget_replay` adds the second-level popups of the two settings lists and three
getters of the menu helper. The original settings tree of CautionConfig.so (18,481 nodes) is built by its own
start-up code. [E3700012](evidence/3700012-viewunified2-settings-list-replay.md)

`tools.research.viewunified2_value_update_replay` replays the time code and user bit counter and the updates of the
movie format and movie quality icons. [E3700013](evidence/3700013-viewunified2-time-counter-replay.md)

`tools.research.viewunified2_value_update_replay` adds two ISO icon updates and the copy of the ISO value in use to
backup. [E3700014](evidence/3700014-viewunified2-iso-value-replay.md)

`tools.research.viewunified2_value_update_replay` adds the position of the magnified focus frame, the request for a
flexible focus point and the manual focus bar. [E3700015](evidence/3700015-viewunified2-focus-position-replay.md)

`tools.research.viewunified2_value_update_replay` adds three calls of the AF window object and the check whether a
camera setting has an invalid value. [E3700016](evidence/3700016-viewunified2-af-window-replay.md)

`tools.research.viewunified2_playback_service_replay` starts the caution service and the configuration of the camera
with their original code and replays protection, rating, folder view and calendar.
[E3700017](evidence/3700017-viewunified2-playback-service-replay.md)

`tools.research.viewunified2_menu_table_replay` replays seven exports that read and set the older menu tables, on
three original menus of the application. [E3700018](evidence/3700018-viewunified2-menu-table-replay.md)

`tools.research.viewunified2_view_life_replay` builds original screens of the camera and replays seven of their
life-cycle exports. [E3700019](evidence/3700019-viewunified2-view-life-replay.md)

`tools.research.viewunified2_view_life_replay` adds five helpers that read flash compensation, sound level, ISO
limits and f-numbers. [E3700020](evidence/3700020-viewunified2-exposure-value-replay.md)

`tools.research.viewunified2_hdmi_mode_replay` replays how the camera switches its displays for HDMI and USB output,
and two icon switches. [E3700021](evidence/3700021-viewunified2-hdmi-mode-replay.md)

`tools.research.viewunified2_playback_list_replay` replays the image list, the date code and one still icon, which
completes the playback shard V2E. [E3700022](evidence/3700022-viewunified2-playback-list-replay.md)

`tools.research.viewunified2_setting_dial_replay` replays the setting belt, the dial, the menu popup and two mode
questions, which completes the menu shard V1C. [E3700023](evidence/3700023-viewunified2-setting-dial-replay.md)

`tools.research.viewunified2_setting_save_replay` replays how a set of camera settings is saved, the start of the
remote control helper and the pictures of the exposure icon.
[E3700024](evidence/3700024-viewunified2-setting-save-replay.md)

`tools.research.viewunified2_product_main_replay` replays the main step that all camera screens share, their
configuration and the places for remote control. [E3700025](evidence/3700025-viewunified2-product-main-replay.md)

## 3. Domain Shards (`V1A`–`V9R`)

| Domain | Phase | Functions | Exports | Imports | Tags | ABI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `V1A` ELF ABI, `.init_array`, `ViewBaseProduct` & OSAL | 1 | 177 | 177 | 22 | 4 | 5 |
| `V1B` `PAS_*`/`GEN_*` widgets, `ux`, `InputService` & `Lkm` | 1 | 223 | 223 | 947 | 1 | 0 |
| `V1C` Menus, Fn, `CmnZakoMenuUtil` & Settings wrappers | 1 | 247 | 249 | 423 | 0 | 1 |
| `V2A` Panel display patterns, 3:2/16:9 aspect & `ShootingInfo` | 2 | 181 | 181 | 2 | 2 | 1 |
| `V2B` Movie REC, `_169` layouts, `HLG`, `TcUb` & Audio UI | 2 | 60 | 60 | 1 | 4 | 1 |
| `V2C` Still REC, Drive, WB, ISO, Interval & Color UI | 2 | 57 | 57 | 0 | 8 | 0 |
| `V2D` Focus, AF draw, Focus Magnification & Orientation AF | 2 | 163 | 163 | 0 | 1 | 1 |
| `V2E` Playback, `PAS_Index`, Calendar, Rating & Folder UI | 2 | 170 | 170 | 0 | 2 | 1 |
| `V2F` Network, Bluetooth Remote, USB/HDMI & External UI | 2 | 72 | 72 | 3 | 1 | 0 |
| `V9R` Residue: unclassified tags, exports, imports & functions | 2 | 29,712 | 599 | 241 | 19 | 0 |
