# E2400008 - libObj.so O1C: eight bar, button and list exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Eight exports of libObj.so move to `SPEC_READY`: 4 from `LOCATED` and 4 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1C | 94.33 % | 95.27 % |
| Exported C++ API | 94.66 % | 94.91 % |
| Overall libObj.so | 96.66 % | 96.72 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.libobj_widget_replay --evidence E2400008 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_replay --evidence E2400008 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_replay --evidence E2400008 --check    # no firmware needed
```

Ledger: [`bar-list-replay.json`](../libobj-map/bar-list-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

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

### Button and lists

- `GEN_Button::initButtonState(s)` sets the two bytes at `+0x29D`: state 0 = (0,0), 1 = (1,0),
  5 = (0,1), 6 = (1,1). States 2, 3, 4, 7 and 8 leave them unchanged.
- `GEN_IndexTp::reqContLineScroll(direction, start)`: starting sets `+0x19C` to 4, marks forward
  (directions 1 and 3) at `+0x1C0` or backward (0 and 2) at `+0x1C1`, and turns animation on. Other
  directions do nothing. Ending clears the marks. With smooth scrolling (`+0x338`) it sets `+0x19C`
  to 3 and settles on a target line with an eased ratio, `r * (2 - r)`; without it, animation stops.
- `GEN_GridList::setListItemNum(n)` stores n at `+0x320` and replaces the array at `+0x38C` with a
  zeroed one of ceil(n / step) bytes, where the step is `+0x318`.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 486 of 486 cases passed.
- For each case a rule in the tool predicts the return value and every byte that changes. The replay compares that with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.

## Assumptions and limits

- The stand-ins of [E2400005](2400005-libobj-sprite-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- Bars were run without an image, so image sizes counted as 0. The list for `reqContLineScroll` was empty, so its
  target line was always 0.
- Not run: 0 lines per page (a division by zero), the scroll back in `setListItemNum`, and an unknown bar direction.
- The first run disagreed in the settling step of `reqContLineScroll`. The rule was corrected from functions
  `0x3E88D4` and `0x5F0DF4`.
