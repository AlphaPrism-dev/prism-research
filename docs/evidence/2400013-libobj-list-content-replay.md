# E2400013 - libObj.so O1C: ten grid list, index and calendar exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Ten exports of libObj.so move to `SPEC_READY`: 8 from `LOCATED` and 2 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1C | 96.51 % | 97.90 % |
| Exported C++ API | 95.66 % | 96.03 % |
| Overall libObj.so | 96.87 % | 96.95 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_widget_steps_replay --evidence E2400013 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_steps_replay --evidence E2400013 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_steps_replay --evidence E2400013 --check    # no firmware needed
```

Ledger: [`list-content-replay.json`](../libobj-map/list-content-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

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

### Contents

- `isContent(index)` of `GEN_Index` and `GEN_IndexTp` asks the widget for the content in a new list and deletes that
  list. `GEN_Index` answers yes only if both numbers of the first entry are not 0.
- `GEN_Index::onThumnailRelease(index)` and `GEN_Calendar::onHighlightEnterKey(key)` post the event at `+0x59C` or
  `+0x74C` with the content as its parameter. Without valid content they post nothing.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 370 of 370 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- Two first rules were wrong and were corrected from the disassembly: `unsetListItem` stops at the first match, and
  `reqScrollByBarScroll` asks for the line height three times.
- A scroll bar rule that was made wrong on purpose was rejected only in the one state built for it.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote the list geometry and first line, the scroll bar and request fields, two item widgets in the queue,
  the table of an index with one group of 12 items and the small routine that answers this count, the calendar's day
  count, and event numbers.
- The original item factory was not used. The list's factory answers "no widget".
- One branch of `reqScrollTo` needs a negative number of lines and was not run.
