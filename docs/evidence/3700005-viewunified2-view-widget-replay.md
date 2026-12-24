# E3700005 - viewUnified2.so V1A/V1B: nine view and widget exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files, on the process of
[E2400005](2400005-libobj-widget-replay.md). No camera, USB, network or live memory capture was used.
Nine exports of viewUnified2.so move `DECOMPILED -> SPEC_READY`.

| Part | Before | After |
| --- | ---: | ---: |
| V1A (6 exports) | 95.22 % | 96.47 % |
| V1B (3 exports) | 99.20 % | 99.37 % |
| Exported C++ API | 97.69 % | 97.87 % |
| Overall viewUnified2.so | 97.61 % | 97.65 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.viewunified2_view_widget_replay --write    # replay, ledger, shards
python -m tools.research.viewunified2_view_widget_replay --replay   # replay, compare with ledger
python -m tools.research.viewunified2_view_widget_replay --check    # no firmware needed
```

Ledger: [`view-widget-replay.json`](../viewunified2-map/view-widget-replay.json). It lists every address,
the case count, and the bytes of each export that no case executed.

## Observed

### Highlighted item of a view

A `ViewBaseProduct` keeps its surface number at `+0x120`. Three exports pass it to the
`HighlightManager` object, which has one 0x20-byte slot per surface at `[+0x18]` and a table of 150
items of 0x2C bytes at `[+8]`. The highlighted item is a pair of words at slot `+8` and `+0xC`.

- `GetHighlightPos(a, b)` copies the pair to the two pointers.
- `SetHighlightPos(a, b)` empties the item table and looks for the pair. If it is found, it becomes the
  slot's pair, its index goes to manager `+0x10`, and slot byte `+0x14` and word `+0x18` become 0.
  Otherwise the slot stays as it was.
- `UpdateHighlightInfo()` clears slot `+0x14` and `+0x18`, empties the table and looks for the slot's own
  pair. If it is missing, the slot gets the "no item" pair (`0x02E78155`, -1), and manager `+0x10` gets
  the index of the item whose centre is nearest to (0, 0), or -1 for an empty table.

Both rules hold for a slot without an open screen layout. With an open layout the table is filled from
it; that path was not replayed.

### Other view calls

- `WaitForComp(a, b, function, argument)` appends a 16-byte record of its four arguments to the list at
  `[+0x138]`, unless an equal record is there. A full list moves to one of twice the size.
- `ProductGetOpenAnimationTrigger` and `ProductGetCloseAnimationTrigger` pass all their arguments to
  `UserGetOpenAnimationTriggerParam` and `UserGetCloseAnimationTriggerParam`. In the base class these
  change nothing.

### Widgets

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

- The objects come from their original constructors. Four constructors are not exported; the tool names
  their addresses. No Sony function was replaced.
- 422 of 422 cases passed. The ledger has the count of each export.
- For each case a rule in the tool predicts every byte that changes. The replay compares it with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.
- The six exports that hand a request on (three highlight, two trigger, one dial) are also checked at the
  receiving function: it must be reached exactly once, with exactly the expected arguments.
- The rules restate the disassembly. The first run disagreed only in `setIconPos`: the shared rule for a
  stale position treated every parent as a layer. It now follows the whole chain of parents, as
  `libObj+0x5F0710` does. The ledgers of E2400005 and E2400006 were replayed again and are unchanged.

## Assumptions and limits

- The stand-ins and limits of E2400005 apply: the display driver only reports 640 x 480, the clock stands
  still and nothing was drawn.
- The harness wrote some states directly: the highlight tables, slots and surface number, the default mode
  and display switches, the mover's scale and item pointer, and the dial's range. The constructor of the
  highlight manager does not create its tables. The cases prove what the exports do with these values,
  not when the camera uses them.
- The dial's drag button had an empty range, so it refused every step. Only the request to it is proven,
  not the movement of the dial. The `resetDesc` call ran on a dial without a description, where it
  changes nothing; its arguments were not checked.
- No animation class that overrides the two trigger functions was run.
- `setIconPos` ran without an active item animation.
- The names "surface", "centre" and "limit" follow the arithmetic. How this looks on the camera was not
  established.
