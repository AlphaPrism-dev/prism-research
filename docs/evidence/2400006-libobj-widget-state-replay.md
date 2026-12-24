# E2400006 - libObj.so O1B/O1C/O9R: 19 widget state, hit-test, timer and parameter-list exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files, on the process of
[E2400005](2400005-libobj-widget-replay.md). No camera, USB, network or live memory capture was used.
19 exports of libObj.so move to `SPEC_READY`: 8 from `LOCATED` and 11 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B (6 exports) | 95.33 % | 95.90 % |
| O1C (10 exports) | 95.27 % | 96.51 % |
| O9R (3 exports) | 93.15 % | 93.15 % |
| Exported C++ API | 94.91 % | 95.47 % |
| Overall libObj.so | 96.72 % | 96.83 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.libobj_widget_state_replay --write    # replay, ledger, shards
python -m tools.research.libobj_widget_state_replay --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_state_replay --check    # no firmware needed
```

Ledger: [`widget-state-replay.json`](../libobj-map/widget-state-replay.json). It lists every address,
the case count, and the bytes of each export that no case executed.

## Observed

### Widget, layer and position

A widget has a tree node at `+0x04` and a graphics element at `+0x30`. Both keep next, previous and
parent links at node offsets `+0x04`, `+0x08` and `+0x0C`. The low two bits of the last two are flags;
bit 1 of `+0x08` means visible.

- `Widget::setMode(mode)` stores the mode byte at `+0x21`. Mode 3 hides the element, every other mode
  shows it. An unchanged mode does nothing.
- `Widget::setLayerID(id)` takes both nodes out of their lists and appends them to those of the layer
  with that id.
- `WidgetSystem::getWidget(id)` searches all layers and their child widgets for the id at `+0x24`, and
  returns the widget or 0.
- `Layer::setActive(on)` marks the whole 640 x 480 output as changed and shows or hides the layer.
- The element holds its local position at `+0x1C` and scale at `+0x24`. When it is stale (bit 0 of
  `+0x18`), the world position at `+0x2C` becomes `parent + local * parent scale`, the world scale at
  `+0x34` the product of both scales, and the rectangle at `+0x60` is cut to the parent's.
- `Widget::isHit(point)` tests that rectangle, grown by four signed 16-bit margins at `+0x130` (left,
  top, right, bottom). Left and top edges are inside, right and bottom edges are outside. An empty
  rectangle is never hit.
- `Widget::calcLocalMousePos(n)` reads the 16-bit position pair of pointer n at `0x4A8 + 0x14 * n` of
  the widget system and returns `(position - world position) / scale`, or 0 for a scale of 0.
- `AppWidgetBase::setArenaID(id)` stores the byte at `+0x154` of the widget and all its own children.

### Timers

A timer is a 0x30-byte record in a list at `+0x504` of the widget system. It holds the widget id, a new
timer id, a type, the interval in milliseconds and the due time in microseconds.

- `GEN_EditBox::setCursorBlinkInterval(ms)` stores the interval at `+0x6D8` and removes the old timer
  (id at `+0x6D4`). An interval other than 0 starts a new one of type 1.
- `GEN_Icon::stopBlink()` removes the timer at `+0x218`, sets the opacity byte `+0x6F` to 255 and
  clears the blink state at `+0x214` and `+0x21C`.

### Images, sizes and bars

- `GEN_Icon::setImageClipScaling(u, v, w, h, x, y, width, height)` shows that part of the image in that
  area of the icon. It does nothing if one of the four sizes is negative or word `+0x1F0` or `+0x1F4`
  is not 0.
- `GEN_IconLoop::setSiftPos(shift)` takes the remainder of shift by the whole-pixel width, with the sign
  of shift, and stores it at `+0x59C`. It splits the loop there between its two icons (`+0x15C` and
  `+0x37C`) and gives each the matching image part.
- `GEN_EditBox::setSize` also sizes the button at `+0x300`. If the whole number at `+0x2E4` is not 0,
  `+0x6CC` becomes width divided by it, rounded down.
- `GEN_CacheInsImg::reset()` drops the image and clears `+0x1F4`, `+0x1F8`, `+0x204` and `+0x208`.
- `GEN_AudioLvMeterBI::updateLvMeter(level, peak)` does nothing for a meter without segments (`+0x61C`)
  or for unchanged values. With step = `+0x620` + `+0x626` - `+0x62A`, the bar is `+0x62A` + level * step
  wide, or 0 for level 0. The peak mark sits at (peak - 1) * step. It is hidden for peak 0 or a level
  above the peak.
- `GEN_Calendar::setHltImage(item, show)` hides the highlight icon at `+0x514`, or places it at column
  `item % columns` and row `item / columns`, times the gaps, plus the offsets at `+0x740`. Its size is at
  `+0x744`.
- `GEN_BarScroll::updateBarScroll(total, page, top, notify)` limits page and top to total. The knob is
  `page * room / total` long and starts at `top * room / total`, where room is the track minus both
  margins. If the knob would be shorter than its two ends, it takes their length and the start is scaled
  to the rest. On the last page the knob ends at the track end. Bytes `+0xD34` and `+0xD35` remember
  whether the knob fills the track; a change builds an event with that flag.

### Highlight and parameter list

- `GEN_CalcHltInfo::calcNextItemPos(direction, item, out)` steps through a grid: 0 = line back, 1 = line
  on, 2 = item back, 3 = item on. At an edge, loop type 1 wraps and any type other than 1 and 2 stops.
  Type 2 wraps and also changes the other coordinate: line back goes one item on, line on goes one item
  back, item back goes to the previous line and item on to the next. Word `+0x16C` applies to line back, `+0x170` to line on
  and `+0x174` to both item steps. The result is at most the last item. The return value tells whether
  the item changed.
- `ParamList::get(key, type)` returns the last added parameter with that key and type, or 0. If the byte
  behind `+0x10` is set, the list is first sorted by type and key, then searched by halving.
- `ParamList::clear()` destroys every parameter, empties the list and resets its counter to 1.

## Replay

- All thirteen widgets come from their original constructors. No Sony function was replaced.
- 1599 of 1599 cases passed. Most belong to `updateBarScroll` (540), `calcNextItemPos` (495) and `isHit`
  (117). The ledger has the count of each export.
- For each case a rule in the tool predicts every byte that changes. The replay compares it with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.
- The rules restate the disassembly. The first runs disagreed in two exports because the harness passed
  only four arguments. It now puts the others on the stack, and the parameter vtable address was
  corrected. No case of E2400005 passes more than four arguments; its ledger was replayed again and is
  unchanged.

## Assumptions and limits

- The stand-ins and limits of E2400005 apply: the display driver only reports 640 x 480, the clock stands
  still and nothing was drawn.
- Some states were written directly by the harness instead of by the code that normally sets them: icon
  image size, scale, hit margins, pointer positions, meter geometry, calendar grid, bar shapes, highlight
  grid and the search flag of a parameter list. The cases prove what the exports do with these values,
  not when the camera uses them.
- One spare scroll bar sent the first notice before the cases, because it computes an event id once.
- Not run: the reset of child widgets in `setMode`, the empty id in `setLayerID`, widget classes with
  their own hit test, a widget that reports itself deleted, a pending image message in
  `GEN_CacheInsImg::reset`, the creation of the meter image, a calendar with a highlight image, and a
  registered handler or event number of a scroll bar.
- Sorting a parameter list with two equal entries was not tested.
- Names such as "opacity", "highlight" and "peak" follow the export names and the arithmetic. How this
  looks on the camera was not established.
