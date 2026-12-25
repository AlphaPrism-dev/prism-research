# E3700015 - viewUnified2.so V2D: four focus position exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Four exports of viewUnified2.so move to `SPEC_READY`: 4 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V2D | 98.78 % | 99.76 % |
| Exported C++ API | 98.83 % | 98.92 % |
| Overall viewUnified2.so | 97.86 % | 97.88 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_value_update_replay --evidence E3700015 --write    # replay, ledger, shard
python -m tools.research.viewunified2_value_update_replay --evidence E3700015 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_value_update_replay --evidence E3700015 --check    # no firmware needed
```

Ledger: [`focus-position-replay.json`](../viewunified2-map/focus-position-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `ACT_BarFocus_MF::widgetUpdateSync()` calls `0x521420`.
- `CmnViewFocusMagnificationCoordinateMgr::getPosX()` asks `0x353258` for a switch and returns `0x353A76(this, switch)`.
  `getPosY()` returns `0x353ADE(this)`. For the start position and for (100, 50) and (500, 400) the answers were (64, 43),
  (20, 9) and (100, 71).
- `CmnViewFocus::requestCoordinatesForFlexAndExp(x, y)` does nothing while a custom setting is being recalled. Otherwise it
  converts the screen point with `doConvertCoordOsdtoYuv`, hands the result to `0x35F5B8`, and asks `0x19DDD8`. If that
  returns 1, it writes 0xFFFF to backup items `0x107088A` and `0x107088B` and sends request 2 to a model.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 22 of 22 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The switch, the recall and the point were varied. Two rules were made wrong on purpose (recall and setting ignored, wrong
  switch for X). Both were rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote the byte that `0x19DDD8` returns and the recall answer of the camera model.
- The switch from `0x353258` was 0 in all cases.
- What the camera model does with request 2 was not established.
