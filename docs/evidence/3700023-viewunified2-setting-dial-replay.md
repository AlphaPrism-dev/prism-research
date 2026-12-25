# E3700023 - viewUnified2.so V1C: the last five menu exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of viewUnified2.so move to `SPEC_READY`: 5 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1C | 99.57 % | 100.00 % |
| Exported C++ API | 99.63 % | 99.74 % |
| Overall viewUnified2.so | 98.03 % | 98.06 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_setting_dial_replay --evidence E3700023 --write    # replay, ledger, shard
python -m tools.research.viewunified2_setting_dial_replay --evidence E3700023 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_setting_dial_replay --evidence E3700023 --check    # no firmware needed
```

Ledger: [`setting-dial-replay.json`](../viewunified2-map/setting-dial-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

The menus are the setting trees of the firmware itself, built by its own start-up routines as in E3700010.

- `CmnSettingNodeUtil::setCursorOnItemChange()` follows the belt of a setting menu. It selects the item that the belt shows, with
  its menu above and one level below. If the item that was left keeps a value that is greyed out, it reads the setting from the
  camera and selects the value with the same number (property 0x10) in the old item. The search starts at item 1.
- `PAS_DialSelect::initializeMenuData(node, start, _)` puts the items of a setting on the dial. It clears its state, marks ISO
  (setting number 0x1B, byte `+0x7B5`) and picture effects (0x2B, byte `+0x7B6`), and shows up to four items with two extra
  places, otherwise seven places. Images come from the table `0x7D739C`; the number of an image is property 0x18 for ISO, 0x15
  for effects and 0x14 for the rest. Six places on a circle follow: centre (272, 341), radius 266, spread over 132 degrees, with
  3.1416 for pi.
- For effects, the row of the image is taken from item 1 and not from item `start`.
- `PAS_MenuPopup::openMenuPopup(record)` opens on the current item of a menu, at a place from table `0x802170` moved by (7, 20).
  A popup that is open, or a record without menu, closes it.
- `WrapperSettingUtil::getGenlockStatus()` returns 1 only if a movie or high frame rate mode is chosen, a computer controls the
  camera, event 0x15040010 has state 2, the initial status is 2, byte `+4` is 0, `0x414B28` gives 2 and `0x414EFC` gives 0.
- `WrapperSettingUtil::getBackupValforSaveinPCRemote()` turns setting 0xBF, 0 or 1, into a number from table `0x7AECA0`. All
  other values give 0.

With these five, every export of shard V1C is SPEC_READY.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 84 of 84 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The belt ran in 13 states, the dial with 11 nodes and three starts, the popup with six menus and three places, genlock in 11
  states. Only one of the genlock states gives 1.
- As in E3700013, a call that the rule does not list fails the case.
- Six rules were made wrong on purpose (greyed value kept, genlock without a computer,
  popup place, image row of effects, number of places, exact pi). All were rejected
  where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- Settings, modes and greyed-out values were set by the harness through original functions and backup items. No camera values.
- Event 0x15040010 gets its state from a driver. The harness changed the answer that the input service keeps of it. No driver and
  no genlock signal took part. The name of the event is not known.
- Two variables of the application (initial status and the flag behind `0x41167C`) were written directly.
- The third argument of `initializeMenuData` is not used by the export.
