# E3700006 - viewUnified2.so V1B: three display level, dial and icon position exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Three exports of viewUnified2.so move to `SPEC_READY`: 3 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1B | 99.20 % | 99.37 % |
| Exported C++ API | 97.81 % | 97.87 % |
| Overall viewUnified2.so | 97.63 % | 97.65 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.viewunified2_view_widget_replay --evidence E3700006 --write    # replay, ledger, shard
python -m tools.research.viewunified2_view_widget_replay --evidence E3700006 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_view_widget_replay --evidence E3700006 --check    # no firmware needed
```

Ledger: [`widget-position-replay.json`](../viewunified2-map/widget-position-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `LayoutableWidgetBaseCustom::setDispLevel(level)` stores the level at `+0x1CC`. The widget is hidden
  (mode 3) for level 2, or if one of the bytes `+0x15C`, `+0x15D` and `+0x1D0` is 0. Otherwise it gets
  its default mode from `+0x180`.
- `PAS_BarCtrlDial::moveScale(direction, flag, finish)` asks the drag button at `+0x590` for one step:
  +1 for direction 0, -1 for direction 1. Other directions do nothing. With `finish` and byte `+0x331D`
  set it first calls `Widget::resetDesc`.
- `PAS_IconFlex::setIconPos(x, y, centre, limit)` gives the mover at `+0x1D8` the size of its item and
  places it at (x, y), or half a size to the left and up if `centre` is 1. The item then goes to
  `((x, y) - mover position) / mover scale`, again less half a size for `centre`. With `limit` the item is
  kept inside the mover, which has its size, so it ends at (0, 0). Without an item the size counts as 0
  and only the mover moves.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 232 of 232 cases passed.
- For each case a rule in the tool predicts the return value and every byte that changes. The replay compares that with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.
- The dial request is also checked at the receiving function, with its arguments.
- The first run disagreed in `setIconPos`: the shared rule for a stale position treated every parent as a layer. It now
  follows the whole chain of parents, as `libObj+0x5F0710` does.

## Assumptions and limits

- The stand-ins of [E2400005](2400005-libobj-sprite-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote the default mode and display switches, the mover's scale and item pointer, and the dial's range.
- The dial's drag button had an empty range, so it refused every step. Only the request to it is proven, not the
  movement of the dial. The `resetDesc` call ran on a dial without a description; its arguments were not checked.
- `setIconPos` ran without an active item animation.
