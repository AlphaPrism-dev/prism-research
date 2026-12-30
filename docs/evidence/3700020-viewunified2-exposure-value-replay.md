# E3700020 - viewUnified2.so V1A: five exposure and sound value exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of viewUnified2.so move to `SPEC_READY`: 5 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1A | 97.92 % | 98.96 % |
| Exported C++ API | 99.37 % | 99.47 % |
| Overall viewUnified2.so | 97.98 % | 98.00 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_view_life_replay --evidence E3700020 --write    # replay, ledger, shard
python -m tools.research.viewunified2_view_life_replay --evidence E3700020 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_view_life_replay --evidence E3700020 --check    # no firmware needed
```

Ledger: [`exposure-value-replay.json`](../viewunified2-map/exposure-value-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

Small helper classes read values from the table of camera settings (`0x158350`) for a screen.

- `WrapperFlashCompensation::getFlashCompensation(screen, value)` reads setting 0x0B and converts it with `0x2D7858`.
  `WrapperAudioRecordingLevel::getAudioRecordingLevel(screen, level)` stores setting 0x40 as it is. Both write 0 first and
  return -1 without a value, else 0.
- `WrapperIso::getIsoNew(screen, value, upper, lower, mode)` reads four numbers with virtual function `0x1C` of the ISO setting
  (`0x3F6030`) and converts three of them, those that are not -1, with `0x3F70B0`.
- `CmnFnWrapper::GetApertureValue(screen)` returns the place of the current f-number in a row of 18 numbers, or -1.
  `GetApertureRange(screen, first, last, special)` stores the places of the smallest and largest f-number of the lens. Setting
  0x155 gives all three, times 100.
- The limits are cut to f/1.8 and f/11. There are three rows of f-numbers: the normal one from f/11 to f/1.8, and two for
  settings byte 0xC2 = 5, from f/8 to f/3.5. One of these has 6.4 and is used if the lens's smallest number is exactly 6.4 (`0x3FA6AC`),
  the other one has 6.3.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 31 of 31 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The states are a camera without values, flash steps -3, 0 and 6, three sets of ISO numbers, and five lenses with different
  ranges. A lens with limits 3.5 and 11 gives places in the normal row; one with 5.7 gives -1.
- As in E3700013, a call that the rule does not list fails the case.
- Three rules were made wrong on purpose (ISO limits swapped, row with 6.4 ignored, wrong setting read). All were rejected
  where the change makes a difference. The swapped limits passed at first, because both limits were equal in every state; a
  state with different limits was added.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The input service was built with its original constructor `libObj+0x3D0708` and registered as `0x3D3D38` does it. The second
  half of that routine was not run, because it opens the drivers of buttons and dials.
- The values of lens, flash and ISO were stored by the harness through the override table of libObj.so. They are not from a
  camera.
- What settings byte 0xC2 = 5 stands for was not established. The rows with 6.3 and 6.4 fit slow zoom lenses.
