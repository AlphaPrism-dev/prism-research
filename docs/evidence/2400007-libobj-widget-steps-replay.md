# E2400007 - libObj.so O1B/O1C/O2D/O9R: 30 widget, list and highlight exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files, with the method of
[E3700006](3700006-viewunified2-icon-update-replay.md). No camera, USB, network or live memory capture was used.
30 exports of libObj.so move to `SPEC_READY`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B (7 exports) | 95.90 % | 96.75 % |
| O1C (20 exports) | 96.51 % | 99.22 % |
| O2D (2 exports) | 94.16 % | 95.33 % |
| O9R (1 export) | 93.15 % | 93.16 % |
| Exported C++ API | 95.47 % | 96.46 % |
| Overall libObj.so | 96.83 % | 97.04 % |

## Inputs and command

The inputs are those of [E3700007](3700007-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_widget_steps_replay --write    # replay, ledger, shards
python -m tools.research.libobj_widget_steps_replay --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_steps_replay --check    # no firmware needed
```

Ledger: [`widget-steps-replay.json`](../libobj-map/widget-steps-replay.json), with every address, case count and the
bytes that no case executed. The executable rules in the tool list the exact steps of each export.

## Observed

### `GEN_GridList`

The list keeps items per line at `+0x318`, lines per page at `+0x31C`, cached lines on each side at `+0x334`, the
first line at `+0x194` and the loop switch at `+0x1D4`. Requests for item widgets wait in a queue at `+0x350`.

- `startItemRequest()` limits the first line, empties the queue and frees its nodes. With byte `+0x369` set it then
  queues one 0x14-byte request for each item of the page and of the cached lines, and sets byte `+0x314`.
- `unsetListItem(item)` clears the widget pointer (`+0x08`) of the first request whose widget has that item id.
- `reqScrollTo(direction, mode, count, wait, rate)` moves by `count` lines in mode 1 and by `count` pages in mode 2,
  forward for directions 1 and 3 and backward otherwise. Any other mode goes to line 0.
- `reqScrollTo(item, place, wait)` scrolls so that the item stands in line `place` of the page. A looped list takes
  the shorter way.
- `setScrollAreaPos(line, offset, keep)` limits the line to the allowed range, unless the list is looped. While
  requests are active it passes the values on to `0x3E8F84`.
- `reqScrollByBarScroll(size, unused, place)` sets the pixel position `place * lines * line height / size` and splits
  it into a line and a rest. A size of 0 or less does nothing.

### Texts, icons and balloons

- `GEN_Label`: `stopBlink` removes the timer at `+0x160`, asks for full opacity and clears the halfword `+0x15C`.
  `setSize` stores the size at `+0x164`, sizes the text and reads backup item `0x1070CC7`. `setAutoHScroll` does
  nothing for an unchanged switch (`+0x370`).
- `GEN_Panel`: `setColor` colours rectangle 0 of the sprite at `+0x15C`, `setEdgeColor` rectangles 1 to 4 until one
  is refused. `Sprite::setRectColorResID` refuses -1, else it stores the colour number and redraws on a change.
- `GEN_IconLoop::setImage` gives both icons the image, takes the image's size and returns to shift 0.
- `GEN_Balloon` and `GEN_IconBalloon::setBalloonPointWorldPos` store the point. A visible balloon with a size is then
  placed so that its tail points there.
- `GEN_CacheInsImg::setReadingImageCenter` and `setErrorImageCenter` both call virtual function `0x128`.

### Contents

- `isContent(index)` of `GEN_Index` and `GEN_IndexTp` asks the widget for the content in a new list and deletes that
  list. `GEN_Index` answers yes only if both numbers of the first entry are not 0.
- `GEN_Index::onThumnailRelease(index)` and `GEN_Calendar::onHighlightEnterKey(key)` post the event at `+0x59C` or
  `+0x74C` with the content as its parameter. Without valid content they post nothing.

### Widget system, highlight and view

- `Widget::reset` releases the capture of all four pointers if the system has word `+0x520` set.
- `LayoutableWidgetBase::widgetUpdate` and `checkAndHandleDirtyEvent` run the update and the dirty handlers.
- `AppWidgetBase::widgetUserTest(params)` calls virtual function `0xE0` and `0x3FED92`, and nothing for a null list.
- `WidgetSystem::createLayer(id)` builds a 0x3C-byte layer. `TextLayout::registerFontFaceFile` passes its arguments
  on to the font engine.
- `HighlightManager::setDefaultHighlightPos` and `updateHighlightInfo` choose the default highlight, or look the old
  one up in the rebuilt table first. `View::beginLayoutChanging` hands its fields `+0x24` and `+0x18` to `0x844902`.

## Replay

- As in E3700006, the harness runs the listed steps one by one with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory
  and the heap must match byte for byte, without the stack.
- 646 of 646 cases passed.
- Seven rules were made wrong on purpose. Six were rejected at once, although the wrong scroll bar rule only in the
  one state built for it. The seventh, `stopBlink` without clearing `+0x15C`, passed, because the field was
  already 0 in every start state. A state with another value was added and the rule was then rejected.
- Two first rules were wrong and were corrected from the disassembly: `unsetListItem` stops at the first match, and
  `reqScrollByBarScroll` asks for the line height three times.
- The widgets were built by their original constructors. No Sony function was replaced.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The harness wrote some start states: the list geometry and first line, the scroll bar and request fields, two item
  widgets in the queue, the table of an index with one group of 12 items and the small routine that answers this
  count, the calendar's day count, event numbers, and the dirty, pointer and blink fields.
- The original item factory was not used. The list's factory answers "no widget".
- Not run: the backup flag branch of `GEN_Label::setSize`, a missing font engine, an invalid rectangle number, a
  successful search in `updateHighlightInfo`, the handler for a widget that answers yes to virtual function `0x178`,
  and the clean-up after a C++ exception. One branch of `reqScrollTo` needs a negative number of lines.
- `registerFontFaceFile` ran with a file name that does not exist. No font was loaded and nothing was drawn.
