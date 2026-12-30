# E3700013 - viewUnified2.so V2B: two movie icon exports and the time counter replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Three exports of viewUnified2.so move to `SPEC_READY`: 3 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V2B | 98.10 % | 100.00 % |
| Exported C++ API | 98.71 % | 98.77 % |
| Overall viewUnified2.so | 97.83 % | 97.85 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_value_update_replay --evidence E3700013 --write    # replay, ledger, shard
python -m tools.research.viewunified2_value_update_replay --evidence E3700013 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_value_update_replay --evidence E3700013 --check    # no firmware needed
```

Ledger: [`time-counter-replay.json`](../viewunified2-map/time-counter-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### `WidgetUpdateSync`

Each export sets the icon's sync byte to 1, calls the icon's update routine with a model name, and sets the byte to 0. With
two models it stops at the first for which the routine returns nonzero. See [E3700007](3700007-viewunified2-playback-icon-replay.md).

| Icon | Export | Sync byte | Routine | Models |
| --- | ---: | ---: | ---: | ---: |
| `ACT_IconMovieFormat` | `0x4A1328` | `+0x1D8` | `0x4A1138` | 2 |
| `ACT_MovieQuality` | `0x514834` | `+0x5DC` | `0x514470` | 2 |

### `PAS_TcUbCombo::setTimeCounter(format)`

The widget edits one part of a time code or user bits. The export stores the format at `+0x31BC` and the count of numbers
at `+0x1E4`, gives each number its text and then calls `0x57566C`, which draws the widget.

| Format | Numbers | First text slot | Text of number i |
| ---: | ---: | ---: | --- |
| 0 | 24 | `+0x1E8` | i, two digits |
| 1, 2 | 60 | `+0x368` | i, two digits; i + 1 without a leading zero if byte `+0x1E0` is set |
| 3 | 30 | `+0xD68` | i, two digits |
| 4 and all other values | 25 | `+0xF48` | i, two digits |
| 5 | 6 | `+0x10D8` | 4 * i, two digits |
| 6 | 256 | `+0x1138` | i, two hexadecimal digits |
| 7 | 10 | `+0x2138` | i |
| 8 | 100 | `+0x728` | i |

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 70 of 70 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- New in this record: the replay also fails if the export calls a routine that the rule does not list. Before, such a call
  was seen only if it changed memory. Memory allocation and the printing of a number into a text buffer are the only
  calls that a rule may leave out, because their effect is compared.
- The same test was applied to the nine earlier records that use this method (E3700007 to E3700012, E2400012 to E2400014).
  Eleven of their exports also call helpers that their rules do not mention: the getter of the resource manager
  (`libObj+0x5E9FDC`), a log message (`0x63FD24`), constructors of a 2D point (`0x63EBC8`, `0x63EBCE`), integer division
  (`0xE38A08`, `0xE38C80`, `0xE38F14`, `viewUnified2+0x666934`) and an absolute value (`0x3DF28C`). They are
  `setRectColorResID`, `GEN_IconLoop::setImage`, `GEN_IconBalloon::setBalloonPointWorldPos`, two scroll calls of
  `GEN_GridList`, three position setters of `PAS_IconLevelBarAndSetting`, `PAS_ZoneArea_C::selLocalCoordinates` and both
  `openLevel2Popup`. "The same calls" in those records means the calls that their rules list. Results and memory are the same.
- The replay now compares the arguments of each call with the call that is due at that place. Before, the number of compared
  arguments came from the first listed call of the same routine. E3700007 to E3700012 and E2400012 to E2400014 were
  replayed again with this change and are unchanged.
- Two rules were made wrong on purpose (format 5 without the factor 4, format 6 in decimal). Both were rejected.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The model answers of the two icons were chosen by the harness, as in E3700007.
- The meaning of the format numbers follows from the counts. Which menu uses which format was not established.
