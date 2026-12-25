# E2400011 - libObj.so O1C: ten timer, image, meter, calendar and scroll bar exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Ten exports of libObj.so move to `SPEC_READY`: 6 from `LOCATED` and 4 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1C | 95.27 % | 96.51 % |
| Exported C++ API | 95.14 % | 95.47 % |
| Overall libObj.so | 96.76 % | 96.83 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.libobj_widget_state_replay --evidence E2400011 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_state_replay --evidence E2400011 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_state_replay --evidence E2400011 --check    # no firmware needed
```

Ledger: [`timer-image-bar-replay.json`](../libobj-map/timer-image-bar-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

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
- `GEN_CalcHltInfo::calcNextItemPos(direction, item, out)` steps through a grid: 0 = line back, 1 = line
  on, 2 = item back, 3 = item on. At an edge, loop type 1 wraps and any type other than 1 and 2 stops.
  Type 2 wraps and also changes the other coordinate: line back goes one item on, line on goes one item
  back, item back goes to the previous line and item on to the next. Word `+0x16C` applies to line back, `+0x170` to line on
  and `+0x174` to both item steps. The result is at most the last item. The return value tells whether
  the item changed.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 1268 of 1268 cases passed.
- For each case a rule in the tool predicts the return value and every byte that changes. The replay compares that with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.

## Assumptions and limits

- The stand-ins of [E2400005](2400005-libobj-sprite-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote some states directly: icon image size, meter geometry, calendar grid, bar shapes and highlight
  grid. The cases prove what the exports do with these values, not when the camera uses them.
- One spare scroll bar sent the first notice before the cases, because it computes an event id once.
- Not run: a pending image message in `GEN_CacheInsImg::reset`, the creation of the meter image, a calendar with a
  highlight image, and a registered handler or event number of a scroll bar.
