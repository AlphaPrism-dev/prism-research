# E3700014 - viewUnified2.so V2C: two ISO icon exports and the ISO backup replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Three exports of viewUnified2.so move to `SPEC_READY`: 3 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V2C | 98.03 % | 100.00 % |
| Exported C++ API | 98.77 % | 98.83 % |
| Overall viewUnified2.so | 97.85 % | 97.86 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_value_update_replay --evidence E3700014 --write    # replay, ledger, shard
python -m tools.research.viewunified2_value_update_replay --evidence E3700014 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_value_update_replay --evidence E3700014 --check    # no firmware needed
```

Ledger: [`iso-value-replay.json`](../viewunified2-map/iso-value-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `ACT_IsoSensitivityPlay::WidgetUpdateSync()` sets the sync byte `+0xB54`, calls `0x4E9DAC` with the playback model and clears
  the byte, as in [E3700007](3700007-viewunified2-playback-icon-replay.md).
- `ACT_ISOSensitivity::WidgetUpdateSync(sync)` stores its argument in byte `+0x177C` and calls `0x5591E0`.
- `CmnViewIsoDataMgr::updateIsoActValToBackup()` asks the table of camera settings (`0x158350`) for setting `0x1B` through
  virtual function `0xC`. If there is a value, it writes the value to backup item `0x1071BE3`. The start value 0xBC is
  replaced by the answer.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 21 of 21 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- A rule that writes to the next backup item was tried on purpose and was rejected.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The ISO setting was read for one untouched camera state and four model answers. These gave two different stored values,
  1 and -1. The meaning of the numbers was not established.
- Not run: a setting without a value.
