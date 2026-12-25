# E3700007 - viewUnified2.so V1B/V1C: 22 widget and settings-menu exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files, with the method of
[E3700006](3700006-viewunified2-icon-update-replay.md). No camera, USB, network or live memory capture was used.
Twenty-two exports of viewUnified2.so move `DECOMPILED -> SPEC_READY`.

| Part | Before | After |
| --- | ---: | ---: |
| V1B (10 exports) | 99.37 % | 99.94 % |
| V1C (12 exports) | 97.91 % | 98.96 % |
| Exported C++ API | 98.38 % | 98.83 % |
| Overall viewUnified2.so | 97.76 % | 97.86 % |

## Inputs and command

The inputs are those of E3700006 plus two resource files from `0700_part_image/dev/nflasha15_unpacked/share/app`:

| File | SHA-256 |
| --- | --- |
| `color_cmn.uxc` | `0bcce3983df45ac38e888f556e4f359c06e51ff8550e5e69b239d7b486dc485b` |
| `image_DSLR_Only_169.uxc` | `ebe8caa9880294296701fe8f12798122bf80e09f40badd799643130d3016fd21` |

```
python -m tools.research.viewunified2_pas_widget_replay --write    # replay, ledger, shards
python -m tools.research.viewunified2_pas_widget_replay --replay   # replay, compare with ledger
python -m tools.research.viewunified2_pas_widget_replay --check    # no firmware needed
```

Ledger: [`pas-widget-replay.json`](../viewunified2-map/pas-widget-replay.json), with every address, case count and
the bytes that no case executed.

## Observed

### The settings tree of the camera menus

CautionConfig.so builds the tree of menu settings in two start-up routines (`0x8251F8`, `0x93B074`). The earlier
records skipped the first one because it needs more than their limit of 3 million instructions. With a larger limit
it ends normally. The process then holds 18,481 settings nodes, up to six levels deep. After a root node's own
initialisation, the nodes answer how many items can be selected and which one is selected.

### Widgets

- `PAS_IconLevelBarAndSetting`: `setMinusPosSize`, `setChannelPosSize` and `setPlusPosSize(x, y, width, height)` move
  the child at `+0xA8C`, `+0x16D4` or `+0xE90`, size it with `0x575CCE` and give it image `0x205D497`, `0x205D499` or
  `0x205D498`. `setFocusOn(on)` calls `0x5A3F68` with 0 or 1. `initBar()` calls `0x5A4414` and `0x5A3E48`, then
  `0x5A3F68` with 2 if word `+0x1DC` is set, else 0.
- `PAS_BtnImageTpBalloon`: `setImage` and `setAlign` pass their arguments to `0x5991C4` and `0x5990FC` of the child at
  `+0x1D8`.
- `PAS_FocusWindow::setMagnificationRate(rate)` stores the float at `+0x2C34` and calls `0x581768` and `0x583CF0`.
- `PAS_ZoneArea_C::setIconSize(other, kind)` stores width and height at `+0x1DC` and `+0x1E0` and applies them to 25
  icons of 0x404 bytes from `+0x2AC`. `selLocalCoordinates(other, kind)` places the same icons on a grid of five by
  five, one unit apart, and keeps the positions from `+0x1E4`. The executable rules `zone_size_steps` and
  `zone_position_steps` list the size and grid origin for every panel shape and zone kind.
- `PAS_BtnFnMenu`: `setImageWb`, `setImageCs` and `setImageZebra` set the button image at `+0x5A0` and one image per
  child. `setImageCs` always gives the button the empty image `0x205C6BD`. The last argument of `setImageZebra` decides
  whether the first image goes to the button or to a child; the other place becomes empty.

### Menus

- `CmnSettingNodeUtil`: `getProcVal`, `getGuideTitleText` and `getGuideText` start from the settings node at `+0xC` and
  take its selected item, or the selected item of that item if it has items of its own. They return the item's value
  (`getProcValIdForItem`), its text property 0 or its text property 6. A node without items gives -1.
- `PAS_SelectListTab` and `PAS_SelectListItem`: `openLevel2Popup(node)` prepares the list and asks the node how many
  items can be selected. With none it closes the popup and returns 0. If byte `+0x1D8` is set it returns 0. Otherwise
  it fills the popup from the node, records the result in the open flag (`+0x16055`, `+0x1B3AD`), moves the list to the
  position the popup asks for, enters state 3 and updates the guide text. `closeLevel2Popup()` closes the popup,
  clears the flag, forgets the selected line (-1 at `+0x20C`, `+0xD250`), enters state 2 and redraws the list.
- `PAS_MenuPopup::closeMenuPopup()` switches its parts to widget mode 3, empties their texts and images and clears the
  words `+0x6490` and `+0x6494`. `setFilterAlphaValue(row, alpha)` passes the value on to the chosen row.

## Replay

- As in E3700006, the harness runs the listed steps one by one with the original routines, undoes them, and
  runs the export. All writable library memory and the heap must match byte for byte, without the stack.
- The export must also make the same calls in the same order, with the same arguments and the same watched word. New
  here: for an argument that is passed by address, such as a position, the bytes it points to are compared.
- 554 of 554 cases passed.
- Eight rules were made wrong on purpose. Seven were rejected. The eighth, a missing write of -1, passed, because the
  word already held -1 in every start state. The start states were changed to hold another value, the rule was then
  rejected, and all exports were replayed again.
- All widgets and the menu helper were built by their original constructors. No Sony function was replaced.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The menus ran on five settings trees and three single nodes of the updater. Which item is selected comes from the
  harness's empty storage, not from a camera, so the values show the path taken and not a real camera's settings.
- The harness wrote some start states: the panel kind, `+0x1DC` of the level bar, the open popup and its selected line,
  the byte `+0x1D8` of the lists, and a menu helper that points at a single item.
- The branch of `openLevel2Popup` that closes the popup again when it could not be filled was not reached.
- The stand-ins are those of E3700006. Nothing was drawn. The meaning of the zone kinds was not established.
