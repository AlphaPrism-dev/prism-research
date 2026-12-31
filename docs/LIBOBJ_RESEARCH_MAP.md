# `libObj.so` research map (Phase 0 output)

![libObj.so deep-analysis progress](https://raw.githubusercontent.com/AlphaPrism-dev/prism-research/status-assets/libobj-status.svg)

This page is the **Phase 0 map of the deep research required per area** of the
ILCE-6400 `libObj.so` shared library (`DefRootView`, `ux`/`ViewBase`/`GEN_*`, `ModelCamera`,
`InfMovieEncoder`/`MprAcsr`, `ObjRenderer`/`ObjDisplay`). It assigns every measured item
to one of ten domain shards (`O1A`–`O1C`, `O2A`–`O2F`, `O9R`).

| Item | Value |
| --- | --- |
| Input (FW 2.00 updater) | `firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so` |
| SHA-256 | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| Size / format | `20,860,436` B, ELF32 ARM little-endian shared object (25 sections) |
| Generated data | `artifacts/analysis/libobj-map/` (`libobj_map.sqlite`, `libobj_index_report.json`, `libobj_progress.md`) |

## 1. Reproduce the skeleton

```powershell
# Scan ELF -> SQLite map -> shards -> progress dashboard
.\venv\Scripts\python.exe -m tools.research.libobj_indexer build `
    firmware\extracted_a6400\firmware.tar_unpacked\0700_part_image\dev\nflasha15_unpacked\lib\libObj.so `
    --out artifacts\analysis\libobj-map

# Read-only shard validation & SVG render
.\venv\Scripts\python.exe -m tools.research.libobj_dashboard --check --out docs/libobj-map
.\venv\Scripts\python.exe -m tools.research.render_libobj_status --write
```

## 2. Measured ELF profile

| Metric | Weight | Denominator | Notes |
| --- | ---: | ---: | --- |
| ELF ABI & Init | 15% | **10** | ELF32 PHDR/GOT, 269 `.init_array` ctors, `.rel.plt`, `.ARM.exidx`, `DefRootView`, `MprAcsr` |
| Exported C++ API | 20% | **1,853** | `.dynsym` defined `FUNC` symbols across 197 C++ classes (`ux`, `ViewBase`, `DefRootView`, `InputService`, `GEN_*`) |
| `[TAG]` Subsystems | 15% | **1,548** | Unique `[TAG]` tokens across `71,852` NUL-terminated `.rodata` strings (`[ObjEffect]`, `[ObjRenderer]`, `[InfMovieEncoder]`, `[MprAcsr]`, ...) |
| `.ARM.exidx` Functions | 30% | **60,213** | `59,614` unique PREL31 unwind starts in `.text` (`0x104910..0xe39c80`) + exported entry points |
| External `UND` Imports | 20% | **1,919** | `.dynsym` undefined external symbols (including `MprIf`/`FeaIf` calls into `libmpr.so`, OSAL/UIPC, GLES) |

## 3. Domain Shards (`O1A`–`O9R`)

| Domain | Phase | Functions | Exports | Imports | Tags | ABI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `O1A` ELF ABI, `.init_array`, OSAL/UIPC & `DefRootView` | 1 | 22 | 22 | 95 | 10 | 5 |
| `O1B` `ux`, `ViewBase`, `InputService` & Layout core | 1 | 407 | 409 | 0 | 13 | 1 |
| `O1C` `GEN_*` widgets & `CmnViewMenuData` | 1 | 472 | 472 | 0 | 36 | 1 |
| `O2A` `ModelCamera`, `M_MEDIA`, `M_REPAIR` & `InfBase` | 2 | 188 | 188 | 0 | 19 | 1 |
| `O2B` `InfMovieEncoder`, `MprAcsr` & Movie/Open Gate | 2 | 14 | 14 | 442 | 9 | 1 |
| `O2C` `ObjEffect`, `InfAVEFCT`, `InfDecoder` & Still | 2 | 21 | 21 | 0 | 61 | 0 |
| `O2D` `ObjRenderer`, `ObjDisplay` & `HighlightManager` | 2 | 35 | 35 | 59 | 7 | 1 |
| `O2E` `ObjSpeaker`, `AudioProcessor` & `ObjMixer` | 2 | 14 | 14 | 2 | 12 | 0 |
| `O2F` USB, PTP, Network & External Interfaces | 2 | 48 | 48 | 74 | 18 | 0 |
| `O9R` Residue: unclassified tags, exports, imports & functions | 2 | 58,992 | 630 | 1,247 | 1,363 | 0 |

## 4. Widget replay

`tools.research.libobj_widget_replay` starts the original widget system, builds widgets with their own constructors
and compares every changed byte of writable memory with a written rule. The first six exports set sprite rectangles
and layer order. [E2400005](evidence/2400005-libobj-sprite-replay.md)

`tools.research.libobj_widget_replay` adds four sprite getters and the layer lookup.
[E2400006](evidence/2400006-libobj-sprite-lookup-replay.md)

`tools.research.libobj_widget_replay` adds nine exports for panel edges and colors, histogram and line counts,
picture sizes and index layout. [E2400007](evidence/2400007-libobj-widget-size-replay.md)

`tools.research.libobj_widget_replay` adds eight exports for progress and scroll bars, button state, continuous line
scroll and list item count. [E2400008](evidence/2400008-libobj-bar-list-replay.md)

`tools.research.libobj_widget_state_replay` adds widget mode, layer change, layer activity, hit test, pointer
position and arena number. [E2400009](evidence/2400009-libobj-widget-state-replay.md)

`tools.research.libobj_widget_state_replay` adds the widget search and the lookup and clearing of a parameter list.
[E2400010](evidence/2400010-libobj-parameter-list-replay.md)

`tools.research.libobj_widget_state_replay` adds blink timers, icon clipping, icon loop, level meter, calendar
highlight, scroll bar update and highlight steps. [E2400011](evidence/2400011-libobj-timer-image-bar-replay.md)

`tools.research.libobj_widget_steps_replay` replays seven exports that hand their work to other routines: widget
reset, update and dirty handling, layer creation, font registration and rectangle colour number.
[E2400012](evidence/2400012-libobj-layout-layer-replay.md)

`tools.research.libobj_widget_steps_replay` adds scrolling and item requests of `GEN_GridList` and the content
checks and events of index and calendar. [E2400013](evidence/2400013-libobj-list-content-replay.md)

`tools.research.libobj_widget_steps_replay` adds labels, panel colours, icon loop, balloons and the centring of
reading and error images. [E2400014](evidence/2400014-libobj-label-panel-balloon-replay.md)

`tools.research.libobj_state_machine_replay` replays the two table-driven state machines, the start of a timer and
the notice that a layout begins to change. [E2400015](evidence/2400015-libobj-state-machine-replay.md)

`tools.research.libobj_layout_replay` opens original screens from the files of the updater and replays the eight
open and switch exports of `WidgetLayouter`. [E2400016](evidence/2400016-libobj-layout-open-replay.md)

`tools.research.libobj_layout_replay` replays six exports of the highlight manager on opened menu screens: following
a layout, listing its items, moving and pressing the selection.
[E2400017](evidence/2400017-libobj-highlight-replay.md)

`tools.research.libobj_service_replay` replays four calls of the caution service and the start of the configuration.
[E2400018](evidence/2400018-libobj-caution-service-replay.md)

`tools.research.libobj_service_replay` replays caution calls and configuration of a view, and the search for a
widget that accepts a drop. [E2400019](evidence/2400019-libobj-view-input-replay.md)

`tools.research.libobj_cache_menu_replay` replays the hand-over of cached images, the loading of a menu table and
two destructors. [E2400020](evidence/2400020-libobj-cache-menu-replay.md)

`tools.research.libobj_view_base_replay` replays nine exports of the screen base class and the input service on four
original screens. [E2400021](evidence/2400021-libobj-view-base-replay.md)

`tools.research.libobj_view_main_replay` replays how a screen is loaded and handles an event, and two functions of
the widget base class. [E2400022](evidence/2400022-libobj-view-main-replay.md)

`tools.research.libobj_overlay_replay` replays how icon guide, overlay lines and caution resources follow the
screen. [E2400023](evidence/2400023-libobj-overlay-replay.md)

`tools.research.libobj_input_service_replay` replays how the camera suspends, resumes and closes its buttons, touch
panel, infrared remote and accessory shoe. [E2400024](evidence/2400024-libobj-input-service-replay.md)

`tools.research.libobj_dial_service_replay` replays how the camera suspends, resumes and closes its wired remote and
its dials. [E2400025](evidence/2400025-libobj-dial-service-replay.md)

`tools.research.libobj_sensor_service_replay` replays how the camera starts its compass and sensor request services,
and how it reads and resets one settings file. [E2400026](evidence/2400026-libobj-sensor-service-replay.md)

`tools.research.libobj_device_service_replay` replays how the camera opens and closes its graphics registers, starts a
graphics helper thread, and starts and stops HDMI-CEC. [E2400028](evidence/2400028-libobj-device-service-replay.md)
