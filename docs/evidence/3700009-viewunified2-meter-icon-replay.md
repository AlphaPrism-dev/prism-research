# E3700009 - viewUnified2.so V9R: five battery, zoom, exposure and meter exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of viewUnified2.so move to `SPEC_READY`: 5 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V9R | 93.58 % | 93.59 % |
| Exported C++ API | 98.16 % | 98.26 % |
| Overall viewUnified2.so | 97.71 % | 97.73 % |

## Inputs and command

The inputs are those of [E3700007](3700007-viewunified2-playback-icon-replay.md).

```
python -m tools.research.viewunified2_icon_update_replay --evidence E3700009 --write    # replay, ledger, shard
python -m tools.research.viewunified2_icon_update_replay --evidence E3700009 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_icon_update_replay --evidence E3700009 --check    # no firmware needed
```

Ledger: [`meter-icon-replay.json`](../viewunified2-map/meter-icon-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

| Export | Stores | Calls |
| --- | --- | --- |
| `ACT_IconZoomBarAssist::checkViewType(view)` | word `+0x1318` | `0x51A39C` |
| `ACT_IconZoomBarAssist::UserSetProperty(on)` | byte `+0x12E8` | `0x51A39C` |
| `ACT_IconBattery::WidgetUpdateSync()` | - | `0x4EF41C` |

- `ACT_ExposureCompensation_Evf::UserSetProperty(value)` sets the image of seven child icons and then calls
  `0x4F3F70`. Value 1 selects image `0x20E8080` for the five at `+0x15EC`, `+0x19F0`, `+0x1DF4`, `+0x21F8` and
  `+0x25FC`, and `0x20E820E` and `0x20E820F` for those at `+0xDE4` and `+0x11E8`. Any other value selects
  `0x20E807F`, `0x20E8081` and `0x20E8082`.
- `ACT_MeterIrisSS::UserSetProperty(property, value)` first styles the meter at `+0x1D8` with
  `0x59C6C8(meter, a, b, c)`. The meter kind comes from `0x4D6C84`. For kind 3 the style is (2, 1, result of
  `0x4D6E18`) if `0x4D6EE6` returns nonzero, else (2, 0, 0). For every other kind it is (3, 0, 0). The meter is
  then shown. Only for property 0, a value of 0 to 3 goes to `0x59BB04` and to word `+0x1B90`, and `0x4D736C`
  runs. Any other value stores 4 there and calls nothing more.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 193 of 193 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The meaning of the meter kinds and of the two image sets was not established.
