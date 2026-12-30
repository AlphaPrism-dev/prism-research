# E3700018 - viewUnified2.so V1C: seven menu table exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Seven exports of viewUnified2.so move to `SPEC_READY`: 7 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1C | 98.96 % | 99.57 % |
| Exported C++ API | 99.08 % | 99.22 % |
| Overall viewUnified2.so | 97.91 % | 97.94 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_menu_table_replay --evidence E3700018 --write    # replay, ledger, shard
python -m tools.research.viewunified2_menu_table_replay --evidence E3700018 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_menu_table_replay --evidence E3700018 --check    # no firmware needed
```

Ledger: [`menu-table-replay.json`](../viewunified2-map/menu-table-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

Older menus of the camera are tables in the data of viewUnified2.so. `CmnMenuTableUtil` (menu data in its first word) and
`CmnZakoMenuUtil` (in its second word) read them through `CmnViewMenuData`. The cases use three original tables: `0x950D20` with 20
items, `0xB05908` with 19 items, and `0x950E8C` with 4 items, of which item 3 holds the items 4, 5 and 6.

The chosen item is found in steps: virtual function `0x08` of the menu data gives the current menu, `0x1C` its cursor and `0x64`
the item there. If that item has items of its own (`0x60`), the same is done once more.

- `getMenuId()` returns the number of the chosen item. `getStringResId()`, `getIconResId()` and `getGuideResId()` return what
  virtual functions `0x38`, `0x40` and `0x9C` say about it: the resource numbers of text, icon and guide text.
- `setGreyout(index, on)` finds an item by its index (`0x74`), changes its grey state only if it differs, and returns 1 for a
  change.
- `setCursor(number)` moves the cursor to an item. If the menu above that item is not the current one, the cursor goes there
  first. The result is 1 if both menus were found.
- `CmnZakoMenuUtil::hasThirdLayerItems()` tells whether the chosen item has items of its own.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 77 of 77 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The states are the three menus, the layered menu with the cursor on item 3 and inside it, and menus with a greyed-out item.
  Every byte of the six `CmnMenuTableUtil` exports was executed.
- As in E3700013, a call that the rule does not list fails the case.
- Four rules were made wrong on purpose (one level only, text instead of icon, unchanged state reported, menu above not
  entered). All were rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- Not run: a layered menu without a current item.
- Which screens use these three menus was not established.
