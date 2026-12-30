# E3700024 - viewUnified2.so V9R: three exports for saved settings, remote control and the exposure icon replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Three exports of viewUnified2.so move to `SPEC_READY`: 3 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V9R | 93.60 % | 93.61 % |
| Exported C++ API | 99.74 % | 99.80 % |
| Overall viewUnified2.so | 98.06 % | 98.07 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_setting_save_replay --evidence E3700024 --write    # replay, ledger, shard
python -m tools.research.viewunified2_setting_save_replay --evidence E3700024 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_setting_save_replay --evidence E3700024 --check    # no firmware needed
```

Ledger: [`setting-save-replay.json`](../viewunified2-map/setting-save-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `CmnViewMgrSetSave::saveInfo(place, list)` writes a set of camera settings to one of eight memory places (0 to 7) with
  `Bkup_Write_Setting_Attr`. There are two lists of 0x2F8 backup items; the first has 462 items and the second 176, and number 0
  marks a gap. The values come from the array at `+0x14C`. If word `+4` is 8, each value is asked from the camera with `0x2E5C58`.
- For place 0 and the first list, `0x2EC77C` turns some values around (6400 minus the value) before they are written. This happens
  if value 0x12006015 of the display model is 1 or 5 and the viewfinder is not in use.
- `CmnViewRemoteUtil::CmnViewRemoteUtil()` creates 29 helpers, one for each kind of setting, such as drive mode, white balance,
  focus and ISO. It loads the menu `0xAD0F84` and makes the greyed-out ones among its 0x490 items available.
- `ACT_ExposureCompensation_Classic::UserSetProperty(1)` gives the icon three pictures and calls `0x4A51CC`; all other numbers give
  it seven pictures. Both end with `0x4A6830`.

Only `_init` is left in shard V9R.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 24 of 24 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- `saveInfo` ran with five pairs of place and list in four states, and wrote through the original backup.ko.
- As in E3700013, a call that the rule does not list fails the case.
- Four rules were made wrong on purpose (values turned for all places, gaps written, items left greyed out, pictures
  swapped). All were rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- New stand-in: backup.ko logs a change of some items. The harness gives it debug level 0 and no memory for the record. Then it
  skips the log, on its own error path. The `strlen` that it needs is the one of the original kernel.
- The values in the array and in the display model were set by the harness. What 0x12006015 stands for was not established.
- `Bkup_Write_Setting_Attr` changed the emulated memory only. No camera took part.
