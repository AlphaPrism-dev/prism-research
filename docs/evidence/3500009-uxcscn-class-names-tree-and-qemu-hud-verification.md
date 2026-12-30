# E3500009 — Scene class and property names, the parent link, LayoutMaster expansion, and the shooting HUD checked in QEMU

- **Date:** 2026-12-24
- **Targets:**
  - ILCE-7RM4A 1.13: `libObj.so` SHA-256 `a73444c617095d93c23c048b0f25fc0a1adce6a771480dbe0cdbb973c7984dc4`, `viewUnified2.so` `d838dd8da94afcd2ebb7c547ce76652b1f1bf86e0d7eef744dd4d4de77a2ad4d`, `share/app/*.uxc` (1,747 `0x7e` records).
  - ILCE-6400 2.00: `libObj.so` `60ffd2b0...`, `viewUnified2.so` `1e2867b6...`, `share/app/*.uxc` (1,539 records).
  - ZV-E10 `share/app/*.uxc` (1,794 records), grammar check only.
- **Tools:** `tools/native/uxc-class-names` (new Rust crate), `tools/research/uxc_scene_decode.py` (`--expand`, `--names`; parent link and `LayoutMaster` expansion added), QEMU `sony-a6400` machine with `RECIPE=ilce_7rm4a` (runs `h1`, `h2`) and an in-guest probe that walks and changes the live widget tree of `im.elf` (not tracked; see *Receipts*).
- **Labels:** [C] observed. [I] inference.
- **Builds on:** E3500002 (scene grammar, value tags, Q16.16), E8538 and E8540 (`ux::wgtsys::Widget`, `Layer`, `gfxeng::Screen`), E0081 (Sugilite render loop).

## Observed: static

- [C] **Grammar re-check.** An independent parser built from the bytes reaches the same grammar as E3500002: node `[u32 class][u32 instance][u32 third][u8][u8 prop_count]`, properties `[u32 id][u8 argc][typed value * argc]`, `0x08` = Q16.16, `0x0e` = two-value vector, `0x0b` = `u16` length plus string, tags `>= 0x80` carry two bytes. It decodes every non-empty record of the three bodies: ILCE-7RM4A 1,727/1,727, ILCE-6400 1,520/1,520, ZV-E10 1,774/1,774. In every node the property stream ends exactly where the next node begins (10,849, 8,815 and 11,261 node boundaries).
- [C] **Class names.** `viewUnified2.so` and `libObj.so` register every scene class as `WidgetClassInfo(class_hash)` or `AnimationClassInfo(class_hash)`, followed by `set*ConverterFactoryMethod(factory)`. The factory stores the converter vtable, whose typeinfo names the converter (`21ACT_IconIrisConverter`). On ILCE-7RM4A, 458 registrations give 456 class names, and they name **12,576/12,576** scene nodes. On ILCE-6400, 397 registrations give 395 names covering **10,335/10,335** nodes. The 395 hashes the two bodies share carry the same name in both (395/395).

  | Hash | Class |
  | --- | --- |
  | `0x169a28b3` | `LayoutMaster` (libObj) |
  | `0x1a5a41f5` | `AnimationNode` (libObj) |
  | `0xf81822bb` | `ACT_IconIris` |
  | `0xa1977083` | `ACT_IconBattery` |
  | `0xff48ba61` | `ACT_DriveMode` |
- [C] **Property IDs.** Converter vtable slot 4 registers one `ux::wgtlay::Value` subclass per property. The tool reads 200 property IDs with their value types. The common ones:

  | ID | Value type | Meaning |
  | --- | --- | --- |
  | `0x0422571b` | `TSingleValue<Vector2>` | position |
  | `0x5580021f` | `TPairValue<float,float>` | size |
  | `0xa7394cc3` | `TSingleValue<bool>` | visible [I] |
  | `0x409b0b1f` | `TSingleValue<WGT_DispLevel>` | |
  | `0x00ed7599` | `TSingleValue<WGT_DispLevelSpecial>` | |
  | `0x7f8cb67f` | `TSingleValue<WGT_AppearanceMode>` | |
  | `0x72dc12e4` | `TSingleValue<u8>` | |
  | `0x62b3c38a` | (group ID, layout ID) | `LayoutMaster` reference (libObj) |
- [C] **Layouts.** Each `LG_<group>::Layout<NAME>` class returns three constants from its vtable: slot 2 = group ID, slot 3 = layout ID, slot 9 = scene `0x02xxxxxx`. The resource is `0x7e000000 | (scene & 0xffffff)`. ILCE-7RM4A has 792 layout classes. Examples:
  - `LG_viewstlrec::LayoutST_NORMAL_WITH_INFO_LR` → group `0xcd53a632`, layout `0xf84c57e5`, scene `0x7e008026`;
  - `LG_master_camera::Layoutlayout_CMN_M_REC_OTHER_LR` → group `0x1b906244`, layout `0x5b418c5b`, scene `0x7e09c0b1`.
- [C] **Parent link.** The third node word is the parent: wherever it is non-zero (907 nodes on ILCE-7RM4A), it equals the instance hash of another node of the same scene (907/907). A node with a zero third word belongs to the scene origin.
- [C] **Expansion.** A `LayoutMaster` node opens the scene of its `(group, layout)` at its own absolute position. Nodes with a parent are placed relative to it, the others relative to the scene origin. On ILCE-7RM4A, `0x7e008026` expands to 100 widgets through 16 `LG_master_camera` layouts.

## Observed: QEMU (ILCE-7RM4A 1.13, shooting screen after boot)

- [C] **Live tree.** The probe walks `WidgetSystem` layers `0..7` (`ux::wgtsys::Layer`, list at `WidgetSystem+0x484`). Layer 3 holds the shooting HUD (1,416 objects in the all-info state). Layer 1 holds inactive pooled widgets. The leaves are `GEN_Icon` (image IDs `0x0205xxxx`/`0x020cxxxx`) and `GEN_Label` (text IDs `0x0204fxxx`, static texts `0x0100xxxx`), under `PAS_*` and `ACT_*` widgets.
- [C] **DISP states.** DISP (QEMU key `up`) steps through five states and back. Each press destroys and rebuilds the whole layer-3 tree, with new sequential widget IDs. Each state is one `LG_viewstlrec` layout:

  | State | Objects | Scene | Layout |
  | --- | ---: | --- | --- |
  | all info | 1,416 | `0x7e008026` | `ST_NORMAL_WITH_INFO_LR` |
  | no display info | 1,280 | `0x7e008027` | `ST_NORMAL_INFO_OFF_LR` |
  | histogram | 1,400 | `0x7e00802a` | `ST_NORMAL_HISTOGRAM_LR` |
  | level | 1,378 | `0x7e008029` | `ST_NORMAL_LEVEL_LR` |
  | for viewfinder | 618 | `0x7e008051` | `ST_NORMAL_CLASSICAL_LR` |

  In the "no display info" state, the 14 runtime `LayoutMaster` objects carry exactly the 14 instance hashes of `0x7e008027` (14/14) at object offset `+0x144`. `WidgetNode` objects carry the scene instance hash at `+0x154` and the class hash at `+0x164`. The other scenes match by class and position (next item).
- [C] **Positions.** For every runtime `ACT_*`/`LayoutMaster`/`PAS_ManageChild` whose class also occurs in the expanded scene, the world position matches a static node of that class:

  | Scene | Matching positions |
  | --- | --- |
  | `0x7e008026` | 63/64 |
  | `0x7e008027` | 64/64 |
  | `0x7e00802a` | 65/66 |
  | `0x7e008029` | 65/65 |
  | `0x7e008051` | 43/43 |

  Some rects, static and runtime:
  - `ACT_IconExpMode` (0,9) 70x55;
  - `ACT_IconBattery_Rec` (514,2) 126x64;
  - `ACT_IconShutterSpeed` (76,433) 124x44;
  - `ACT_IconIris` (224,433) 84x44;
  - the two `ACT_ManageShootingInfo` columns at (-10,67) and (510,67).

  The two mismatches are `ACT_EV_Guage`: static x 149/79, runtime x 81/11.
- [C] **Function columns.** The function-icon columns (`ACT_DriveMode`, `ACT_IconFocus`, `ACT_IconAfArea`, `ACT_IconWbMode` and others) are children of `ACT_ManageShootingInfo` at run time, but they are not in the view scene. They come from `LG_master_camera` pool layouts such as `CMN_M_REC_SHOOTING_SETTING` (`0x7e09c00c`) and `..._AUTO` (`0x7e09c00d`). At run time the present items sit 60 px apart in the pool scene's order (left column y = 0, 60, ..., 300 relative to the column), not at their stored positions.
- [C] **Changing live widgets.** These changes were made in the live `im.elf` through exported `libObj` setters, on the all-info screen. Each one appears in the next QEMU screenshot:
  - `Widget::setLocalPos` on `ACT_IconIris` moves the aperture value 150 px up;
  - `Widget::setFilterAlpha(0)` on `ACT_IconShutterSpeed` hides the shutter value;
  - `GEN_Label::setTextDirect` under `ACT_IconIris` draws `PRISM` in its place;
  - `GEN_Icon::setImage(0x0205c67a)` under `ACT_IconExpMode` draws the AWB icon in place of `P`.

  30 s later the `ACT_IconExpMode` image is back to `P`, while the move, the alpha and the text remain. A full DISP cycle back to all info rebuilds the tree from the scene: new IDs, `ACT_IconIris` back at (224,433), the shutter value visible again.

## Answer

[I] The shooting HUD is data-driven at two levels:

- **Which elements appear in each DISP state** is decided by one `LG_viewstlrec` layout per state. Its scene lists `LayoutMaster` slots, and each slot opens an `LG_master_camera` sub-layout. Changing a state's element set therefore means changing which layouts it opens, or the nodes inside them.
- **What each element shows** comes from its `ACT_*` controller. The controller writes images and text into its `PAS_*`/`GEN_*` children from camera state and overwrites one-off changes on its next update.

Position, alpha and label text set on a live widget are drawn through the existing widget → `gfxeng` → OSD path. They persist until the next rebuild. A persistent HUD change must therefore act at rebuild time (scene or layout selection) or inside the controller's update, not once on the live tree.

## Not answered here

- Values and use of `WGT_DispLevel` (`0x409b0b1f`, seen as 1, 2 and 12) and `WGT_DispLevelSpecial`. No state switch was traced through them.
- The code that picks the `ACT_ManageShootingInfo` pool layout and its order. `WGT_ArrangeMode` `0xb187fc77` = 14..23 and `WGT_PatternMode` `0xd5c318e3` = 13 are stored, not decoded.
- The renderer side below `gfxeng::Screen` (traversal, Sugilite command build, PPF copy to the OSD buffers) was not traced in this record; E0081 and E8540 hold what is known.
- Adding a new widget (allocation, parent, layer registration) was not tried.
- Movie mode, menus and the EVF were not walked. The ILCE-6400 runtime tree was not walked; only its static tables were compared.
- Nothing here ran on a camera.

## Receipts

Untracked, under `artifacts/qemu-work/hud-2026-12-24/`:
- `dumps/w0..w4.txt`: one tree per DISP state, plus `r0.txt` with 576 raw bytes per object.
- `runs/`: plans, event logs, the serial log and screenshots (`h2-p1..p7`).
- `scratch/`: the in-guest probe sources (`hudprobe.c` ptrace loader, `hudwalk.c` read-only walker, `hudpoke.c` setter calls).

The counts in this record were first produced by a Python reader with Capstone. The tool was then ported to the dependency-free Rust crate `tools/native/uxc-class-names`. On both bodies its JSON is identical to the Python output: same classes, properties and layouts, in the same order (checked 2026-12-24).

| Body | Registrations | Classes | Properties | Layouts |
| --- | ---: | ---: | ---: | ---: |
| ILCE-7RM4A | 458 | 456 | 200 | 792 |
| ILCE-6400 | 397 | 395 | 199 | 777 |

Name tables: `cargo run --release --manifest-path tools/native/uxc-class-names/Cargo.toml -- --lib-dir <nflasha15_unpacked/lib> --out <json>`. Expansion: `python -m tools.research.uxc_scene_decode --app-dir <share/app> --expand 7e008026 --names <json> --out <json>`.
