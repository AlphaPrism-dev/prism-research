# E3700011 - viewUnified2.so V1C: five Fn menu button and menu popup exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of viewUnified2.so move to `SPEC_READY`: 5 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1C | 97.91 % | 98.35 % |
| Exported C++ API | 98.46 % | 98.57 % |
| Overall viewUnified2.so | 97.78 % | 97.80 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_pas_widget_replay --evidence E3700011 --write    # replay, ledger, shard
python -m tools.research.viewunified2_pas_widget_replay --evidence E3700011 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_pas_widget_replay --evidence E3700011 --check    # no firmware needed
```

Ledger: [`fn-menu-popup-replay.json`](../viewunified2-map/fn-menu-popup-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `PAS_BtnFnMenu`: `setImageWb`, `setImageCs` and `setImageZebra` set the button image at `+0x5A0` and one image per
  child. `setImageCs` always gives the button the empty image `0x205C6BD`. The last argument of `setImageZebra` decides
  whether the first image goes to the button or to a child; the other place becomes empty.
- `PAS_MenuPopup::closeMenuPopup()` switches its parts to widget mode 3, empties their texts and images and clears the
  words `+0x6490` and `+0x6494`. `setFilterAlphaValue(row, alpha)` passes the value on to the chosen row.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 82 of 82 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote the state of an open popup before `closeMenuPopup`.
