# E3700010 - viewUnified2.so V1B: ten level bar, balloon, focus window and zone exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Ten exports of viewUnified2.so move to `SPEC_READY`: 10 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1B | 99.37 % | 99.94 % |
| Exported C++ API | 98.26 % | 98.46 % |
| Overall viewUnified2.so | 97.73 % | 97.78 % |

## Inputs and command

The inputs are those of [E3700007](3700007-viewunified2-playback-icon-replay.md).

The inputs also include two resource files from `0700_part_image/dev/nflasha15_unpacked/share/app`:

| File | SHA-256 |
| --- | --- |
| `color_cmn.uxc` | `0bcce3983df45ac38e888f556e4f359c06e51ff8550e5e69b239d7b486dc485b` |
| `image_DSLR_Only_169.uxc` | `ebe8caa9880294296701fe8f12798122bf80e09f40badd799643130d3016fd21` |

```
python -m tools.research.viewunified2_pas_widget_replay --evidence E3700010 --write    # replay, ledger, shard
python -m tools.research.viewunified2_pas_widget_replay --evidence E3700010 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_pas_widget_replay --evidence E3700010 --check    # no firmware needed
```

Ledger: [`pas-widget-replay.json`](../viewunified2-map/pas-widget-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `PAS_IconLevelBarAndSetting`: `setMinusPosSize`, `setChannelPosSize` and `setPlusPosSize(x, y, width, height)` move
  the child at `+0xA8C`, `+0x16D4` or `+0xE90`, size it with `0x575CCE` and give it image `0x205D497`, `0x205D499` or
  `0x205D498`. `setFocusOn(on)` calls `0x5A3F68` with 0 or 1. `initBar()` calls `0x5A4414` and `0x5A3E48`, then
  `0x5A3F68` with 2 if word `+0x1DC` is set, else 0.
- `PAS_BtnImageTpBalloon`: `setImage` and `setAlign` pass their arguments to `0x5991C4` and `0x5990FC` of the child at
  `+0x1D8`.
- `PAS_FocusWindow::setMagnificationRate(rate)` stores the float at `+0x2C34` and calls `0x581768` and `0x583CF0`.
- `PAS_ZoneArea_C::setIconSize(other, kind)` stores width and height at `+0x1DC` and `+0x1E0` and applies them to 25
  icons of 0x404 bytes from `+0x2AC`. `selLocalCoordinates(other, kind)` places the same icons on a grid of five by
  five, one unit apart, and keeps the positions from `+0x1E4`. The executable rules `zone_size_steps` and
  `zone_position_steps` list the size and grid origin for every panel shape and zone kind.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 386 of 386 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- For an argument that is passed by address, such as a position, the bytes it points to are compared too.
- Eight rules of the tool, for this record and E3700011 and E3700012, were made wrong on purpose. Seven were rejected. The
  eighth, a missing write of -1, passed, because the word already held -1 in every start state. The start states were
  changed, the rule was then rejected, and all exports were replayed again.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote the panel kind and word `+0x1DC` of the level bar. The meaning of the zone kinds was not established.
