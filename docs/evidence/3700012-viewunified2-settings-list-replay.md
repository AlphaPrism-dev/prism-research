# E3700012 - viewUnified2.so V1C: seven settings list and menu helper exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Seven exports of viewUnified2.so move to `SPEC_READY`: 7 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1C | 98.35 % | 98.96 % |
| Exported C++ API | 98.57 % | 98.71 % |
| Overall viewUnified2.so | 97.80 % | 97.83 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_pas_widget_replay --evidence E3700012 --write    # replay, ledger, shard
python -m tools.research.viewunified2_pas_widget_replay --evidence E3700012 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_pas_widget_replay --evidence E3700012 --check    # no firmware needed
```

Ledger: [`settings-list-replay.json`](../viewunified2-map/settings-list-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### The settings tree of the camera menus

CautionConfig.so builds the tree of menu settings in two start-up routines (`0x8251F8`, `0x93B074`). The earlier
records skipped the first one because it needs more than their limit of 3 million instructions. With a larger limit
it ends normally. The process then holds 18,481 settings nodes, up to six levels deep. After a root node's own
initialisation, the nodes answer how many items can be selected and which one is selected.

### Lists and helper

- `CmnSettingNodeUtil`: `getProcVal`, `getGuideTitleText` and `getGuideText` start from the settings node at `+0xC` and
  take its selected item, or the selected item of that item if it has items of its own. They return the item's value
  (`getProcValIdForItem`), its text property 0 or its text property 6. A node without items gives -1.
- `PAS_SelectListTab` and `PAS_SelectListItem`: `openLevel2Popup(node)` prepares the list and asks the node how many
  items can be selected. With none it closes the popup and returns 0. If byte `+0x1D8` is set it returns 0. Otherwise
  it fills the popup from the node, records the result in the open flag (`+0x16055`, `+0x1B3AD`), moves the list to the
  position the popup asks for, enters state 3 and updates the guide text. `closeLevel2Popup()` closes the popup,
  clears the flag, forgets the selected line (-1 at `+0x20C`, `+0xD250`), enters state 2 and redraws the list.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 86 of 86 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The menus ran on five settings trees and three single nodes of the updater. Which item is selected comes from the
  harness's empty storage, not from a camera, so the values show the path taken and not real settings.
- The harness wrote the open popup and its selected line, byte `+0x1D8` of the lists, and a helper that points at a single
  item.
- The branch of `openLevel2Popup` that closes the popup again when it could not be filled was not reached.
