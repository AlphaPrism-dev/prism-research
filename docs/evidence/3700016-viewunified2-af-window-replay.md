# E3700016 - viewUnified2.so V9R: three AF window exports and one setting check replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Four exports of viewUnified2.so move to `SPEC_READY`: 4 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V9R | 93.59 % | 93.60 % |
| Exported C++ API | 98.92 % | 99.00 % |
| Overall viewUnified2.so | 97.88 % | 97.90 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_value_update_replay --evidence E3700016 --write    # replay, ledger, shard
python -m tools.research.viewunified2_value_update_replay --evidence E3700016 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_value_update_replay --evidence E3700016 --check    # no firmware needed
```

Ledger: [`af-window-replay.json`](../viewunified2-map/af-window-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `CmnWrpAfWindow::getSelectedZone()`, `setLocalArea(area)` and `setSemiWideArea(area)` get the one AF window object from
  `0x43A424` and call its virtual function `0x34`, `0x68` or `0x70` with their arguments.
- `CmnViewProcessDataElementNormal::isCurrentValueInvalid()` reads the value of a camera setting with virtual function `0x14`.
  Without a value it returns 0. Otherwise it returns what virtual function `0x4C` says about the value.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 16 of 16 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The setting check ran on five settings of the table that the updater itself builds: 1 (valid), 3, 4 and 14 (invalid) and
  11 (without a value).

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The AF window object was the one that the code picks without a camera. Other bodies can get another object.
- The settings were read without a camera, so "invalid" is the answer for empty storage.
