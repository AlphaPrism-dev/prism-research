# E2400005 - libObj.so O1B/O1C/O9R: 28 widget, sprite and layer exports replayed

Date: 2026-12-23

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live
memory capture was used. 28 exports of libObj.so move to `SPEC_READY`: 23 from `LOCATED` and 5 from
`DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B (6 exports) | 94.33 % | 95.33 % |
| O1C (17 exports) | 92.96 % | 95.27 % |
| O9R (5 exports) | 93.14 % | 93.15 % |
| Exported C++ API | 93.87 % | 94.91 % |
| Overall libObj.so | 96.50 % | 96.72 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.libobj_widget_replay --write    # replay, ledger, shards
python -m tools.research.libobj_widget_replay --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_replay --check    # no firmware needed
```

Ledger: [`widget-replay.json`](../libobj-map/widget-replay.json). It lists every address, the case
count, and the bytes of each export that no case executed.

## Observed

### Sprite rectangles

A sprite holds an array of 0x2C-byte rectangles at `+0x88`, a current count at `+0x8C` and a
capacity at `+0x8E` (both 16-bit).

| Rectangle offset | Content |
| --- | --- |
| `+0x00`, `+0x04` | position (float) |
| `+0x08`, `+0x0C` | width, height (float) |
| `+0x10`, `+0x14` | position inside the image (float) |
| `+0x18`, `+0x1C` | size inside the image (float) |
| `+0x20` | flags: 1 = image is stretched, 2 = image is tiled, 4 = tiling requested |
| `+0x22` | color, four bytes |
| `+0x28` | color resource id, -1 = none |

- `getRectWidth`, `getRectHeight` and `getRectColorResID` return the stored word. `getRectColor`
  returns the address of the color.
- `setCurRectNum`, `setRectPos` and `setRectColor` write only if the value changes. `setRectSize`
  sets both sizes and clears flag 1.
- A change to a visible sprite also clears byte `+0x224` of the graphics engine.
- `Widget::initSprite(sprite, n)` allocates n rectangles, copies the old ones that fit, fills the
  rest with white and id -1, and sets count and capacity to n. On first use it also links the
  sprite below the widget's inner element at `+0xB0`.
- `GEN_Histogram::setHistoSize` (sprite `+0x160`, count at `+0x15C`) and `GEN_Lines::setLineNum`
  (sprite `+0x15C`, count at `+0x1EC`) store the count and call it.

### Panel

The sprite at `+0x15C` has five rectangles: 0 = middle, 1 = top, 2 = bottom, 3 = left, 4 = right.
`setColorDirect` colors the middle and `setEdgeColorDirect` the other four. `setEdgeSize(w, h)`
stores top, bottom, left and right at `+0x1EC..+0x1F8`. If the panel has a size, each value is
limited to the panel, and bottom and right give way if two edges overlap. Top and bottom span the
full width; left and right fill the height between them. An edge of size 0 keeps its old rectangle.

### Sizes and layouts

- `GEN_CacheInsImg::setSize` ignores a negative size. Otherwise it sets the widget size and stretches
  rectangle 0 of the sprite at `+0x164` over it.
- `GEN_QRCode::setSize` always sets the widget size and stores it at `+0x1EC` and `+0x1F4`. The
  sprite at `+0x15C` follows only if both values are 0 or more.
- `GEN_Index` and `GEN_IndexTp::setIndexLayout(columns, rows)` store the grid at `+0x318`, `+0x31C`,
  `+0x510` and `+0x514`. The gaps at `+0x324` and `+0x328` become width / columns and height / rows
  in whole pixels.
- `GEN_GridList::setListItemNum(n)` stores n at `+0x320` and replaces the array at `+0x38C` with a
  zeroed one of ceil(n / step) bytes, where the step is `+0x318`.

### Bars

A `GEN_BarImage` has a head, a middle and a tail. The end lengths are at `+0x284` and `+0x286`, the
length at `+0x28A`, the direction at `+0x27C` (1 = vertical).

- `setLengthTop(length, head, tail)` lays the parts out in a row. The middle takes what the ends
  leave, at least 0. A false flag gives that end size 0.
- `setProgressIndicator(p)` limits p to 100 and stores it at `+0x29C`. The unfilled part is
  `length * (100 - p) / 100`, rounded down. It is taken from the tail of a horizontal bar and from
  the head of a vertical one.

`GEN_BarScroll` holds a `GEN_BarImage` at `+0x190` as the knob.

- `setDivideNum(n)` stores n at `+0x182`. The knob length at `+0x184` is the track length minus both
  margins (`+0xD36`, `+0xD38`), divided by n, but at least both ends plus 1.
- `setLineNumInfo(lines, page)` stores both values and calls it with ceil(lines / page).
- `setBarTopPos(i)` places the knob at `margin + room / (n - 1) * i`, rounded down. The last
  position is computed from the end of the track. An index of n or more gives 0.

### Other

- `GEN_Button::initButtonState(s)` sets the two bytes at `+0x29D`: state 0 = (0,0), 1 = (1,0),
  5 = (0,1), 6 = (1,1). States 2, 3, 4, 7 and 8 leave them unchanged.
- `GEN_IndexTp::reqContLineScroll(direction, start)`: starting sets `+0x19C` to 4, marks forward
  (directions 1 and 3) at `+0x1C0` or backward (0 and 2) at `+0x1C1`, and turns animation on. Other
  directions do nothing. Ending clears the marks. With smooth scrolling (`+0x338`) it sets `+0x19C`
  to 3 and settles on a target line with an eased ratio, `r * (2 - r)`; without it, animation stops.
- `LayerBase::moveLast` moves the layer's list node to the end of the widget system's layer list.
- `WidgetSystem::getLayer(id)` returns the layer with that id, or 0.

## Replay

- The process is that of E3700003. On top of it run libObj.so's own easing setup, graphics engine
  and `WidgetSystem` constructor. All eleven widgets come from their original constructors. No Sony
  function was replaced.
- 823 of 823 cases passed. They include unchanged values, zero, negative and too large sizes, first
  and repeated use, both bar directions and every button state from 0 to 8.
- For each case a rule in the tool predicts every byte that changes. The replay compares it with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.
- The rules restate the disassembly. The first runs disagreed in two places: the default rectangle
  color and the settling step of `reqContLineScroll`. Both rules were corrected from the code
  (constant at `0xFE4A70`; functions `0x3E88D4` and `0x5F0DF4`).

## Assumptions and limits

- The harness stands in for the display driver object behind `0x13EF7D8`. It only reports 640 x 480,
  the size libObj.so asks for at `0x600F94`. The graphics engine creator was stopped at its last step,
  the OpenGL state setup at `0x642858`. Nothing was drawn.
- The harness creates the core object behind `0x13EF810` with the original initializer `0x641220`,
  and `clock_gettime` returns a constant time.
- The widgets stayed on the default layer on which their constructors put them. (Corrected on 2026-12-24:
  this line first said that they were on no layer. The replay and its result are unchanged.)
- Before each case the harness sets graphics-engine byte `+0x224` to 1, so that clearing it is visible.
- Bars were run without an image, so image sizes counted as 0. The list for `reqContLineScroll` was
  empty, so its target line was always 0.
- Not run: the error paths for a rectangle index past the capacity, the warning for an unset color
  id, 0 lines per page (a division by zero), the scroll back in `setListItemNum`, a deleted layer
  and an unknown bar direction.
- Names such as "stretched", "knob" and "track" describe the arithmetic. How the widgets look on the
  camera was not established.
- The host-service and rolled-back-constructor limits of E3700002 also apply.
