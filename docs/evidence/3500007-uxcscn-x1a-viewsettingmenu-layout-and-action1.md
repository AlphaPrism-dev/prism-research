# E3500007 — X1A `ViewSettingMenu` layout factory (`0xaadca2c7`) and Action1 widget dispatch (`0x002127e8`)

Date: 2026-12-15
Scope: Offline disassembly of the two remaining `LOCATED` anchors in `docs/uxcscn-map/shards/X1A_container_header_parser.json` from captured ILCE-6400 `viewUnified2.so`. No camera, USB, Wi-Fi, SD card, service mode, `/dev/mem`, or hardware access.

## 1. Inputs and Identities

| Input | Size (B) | SHA-256 |
| --- | ---: | --- |
| `viewUnified2.so` (captured ILCE-6400 `nflasha15`) | 11,531,596 | `fa534aa2160fc3e9c93119a85bdd9f1988b5f9f64b62c43fad178fabe4fa823d` |
| `viewSettingMenu.uxc` (`nflasha15/share/app`) | — | verified present in 228-file `.uxc`/`.uxd` corpus |

Note: `ViewSettingMenuToInstance` (`0x00205575`, size `36`), `0x00210976`, and `0x002127e8` sit at identical ELF virtual addresses in the captured `fa534aa2...` image and the `1e2867b6...` updater image referenced by `X1A_container_header_parser.json`.

Tools: `pyelftools 0.33`, `capstone 5.0.9`.

## 2. `uxc.viewunified2.view_setting_menu_layout_info` (`0x00210976`) — `DECOMPILED`

1. At `0x00210928` (`ldr r6, [pc, #0xfc]` -> `0x00733d5a`) and `0x00210942` (`add r6, pc`), `ViewSettingMenu` computes GOT base `r6 = 0x009446a0`.
2. At `0x0021096a..0x00210976`, it loads `r1 = 0xaadca2c7` (`[0x00210a24]`) and `r2 = *(u32*)(0x009446a0 + 0x8c18) = *(u32*)(0x0094d2b8) = 0x00204fb5` (`R_ARM_RELATIVE` slot), and calls PLT `0x0014ee54` (`_ZN8ViewBase30setLayoutManagementInformationEjPFPN2ux6wgtlay20LayoutGroupConverterEvE`), followed at `0x0021097c..0x00210980` by `ViewBase::setCautionMode(0x209)` (PLT `0x00155a9c`).
3. `factory_fn` (`0x00204fb5`, 22 B) allocates 4 bytes via `operator new` (`0x00150738`) and constructs the concrete `ux::wgtlay::LayoutGroupConverter` subclass via `0x00204f90` (calls base ctor `0x001582d8` and writes vtable pointer `*(u32*)(0x0094edd8) + 8 = 0x008e15e8`).
4. Vtable `0x008e15e8`:
   - `[0]` `0x00200ed9` / `[1]` `0x00200efd` (destructors)
   - `[2]` `0x001fffa5` (12 B): returns `0xaadca2c7` (the layout group ID matching `viewSettingMenu.uxc`)
   - `[3]` `0x00205279` (18 B): passes `r0 = 0xaadca2c7` and tail-branches to `0x00204fcc` (widget-hash factory switch for `0xaadca2c7`)
   - `[4]` `0x001fffb1` (8 B): returns `0`

This answers the `X1A` question regarding which concrete `LayoutConverter`/`LayoutGroupConverter` subclass binds `viewSettingMenu.uxc` (`0xaadca2c7`).

## 3. `uxc.viewunified2.view_setting_menu_action1` (`0x002127e8`) — `DECOMPILED`

Function `0x002127e8..0x00212886` (160 B, Thumb-2) dispatches on menu view state `*(u32*)(this + 0x14c)`:

- **State `1` or `2` (`PAS_MenuListTab`):**
  1. Calls `ViewBase::getWidget(this, 0xa056f604)` (PLT `0x0014f328`), then `0x005ab424` (`PAS_MenuListTab` cast/lookup). Returns immediately if either is `NULL`.
  2. Calls `0x00207c4a(this)` to obtain tab/menu data; if non-null, calls `0x005ac044(tab_widget, menu_data)`.
  3. Transitions `*(u32*)(this + 0x14c)` to `2` if `0x005ac044` returns non-zero, else `1`.
- **State `3` or `4` (`PAS_MenuListCategorizedItem`):**
  1. Calls `ViewBase::getWidget(this, 0xdabd8bcb)` (PLT `0x0014f328`), then `0x00562b18` (`PAS_MenuListCategorizedItem` cast/lookup). Returns immediately if `NULL`.
  2. Queries `0x0020c39c(this)`: if non-zero, calls `0x0020c020(this)`, else `0x00207f28(this)` to obtain item data; returns if `NULL`.
  3. Calls `0x00562f26(cat_widget, item_data)`:
     - If non-zero: calls `0x002122b8(this, 0)`, `0x00211bbc(this, 0)`, `0x00209294(this, 0)`, `0x00209248(this)`, and transitions `*(u32*)(this + 0x14c)` to `4`.
     - If zero: transitions `*(u32*)(this + 0x14c)` to `3`.
- **Other states:** returns without modifying `this + 0x14c`.

## 4. Shard Update

`docs/uxcscn-map/shards/X1A_container_header_parser.json`:
- `uxc.viewunified2.view_setting_menu_layout_info`: `LOCATED -> DECOMPILED` (`["E0511", "E3500007"]`)
- `uxc.viewunified2.view_setting_menu_action1`: `LOCATED -> DECOMPILED` (`["E0511", "E3500007"]`)
- Note: Neither anchor is marked `SPEC_READY` (static disassembly only; no Unicorn execution).
