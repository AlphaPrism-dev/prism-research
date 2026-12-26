# E3700022 - viewUnified2.so V2E: the last three playback widget exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Three exports of viewUnified2.so move to `SPEC_READY`: 3 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V2E | 99.30 % | 100.00 % |
| Exported C++ API | 99.57 % | 99.63 % |
| Overall viewUnified2.so | 98.02 % | 98.03 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_playback_list_replay --evidence E3700022 --write    # replay, ledger, shard
python -m tools.research.viewunified2_playback_list_replay --evidence E3700022 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_playback_list_replay --evidence E3700022 --check    # no firmware needed
```

Ledger: [`playback-list-replay.json`](../viewunified2-map/playback-list-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `PAS_Index::setAppearanceMode(mode)` places the image list. Word `+0x4C08` chooses a row of 0x10 bytes in the tables `0x7EE08C` and
  `0x7EDFA0`, which hold an image and a gap for the two scroll parts (`0x594234`, `0x5695D0`). Mode 2 lowers the list to 0.75 of its
  height and moves the list and both gaps down by an eighth of the height. All other modes use full height and place (0, 0).
- `ACT_IconLabelPbDatacode::getDataCodeSizeInfo(answer)` clears 8 bytes and stores width, height and the corner of the date code on
  the screen as four 16-bit numbers. Fractions are cut off, and a negative place becomes 0.
- `ACT_IconTrinityShotPb::WidgetUpdateSync()` sets byte `+0x10C0`, calls `0x54181C` and clears the byte.

With these three, every export of shard V2E is SPEC_READY.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 24 of 24 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The image list ran with modes 0 to 3 in five layouts, the date code with three sizes and places.
- As in E3700013, a call that the rule does not list fails the case.
- Four rules were made wrong on purpose (tables swapped, wrong mode number, rounding, wrong sync byte). All were rejected
  where the change makes a difference. In one layout both tables hold the same gap, so the swap does not show there.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- Widgets may register for backup messages. The number of threads that deliver such messages is normally given by the message
  driver at start-up; the harness gives 0, so no message arrives.
- The constructor of the image list sets the touch panel up. The harness first takes a touch panel instance with the original
  `InfraTp::GetInstance`, as the input service of a running camera does. Without it, the constructor would close the panel and
  wait for a thread that the harness never started. No touch panel took part.
- New stand-in: `getpid` returns a constant.
- Layout number, size and place were set by the harness.
