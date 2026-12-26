# E3700025 - viewUnified2.so V1A: three exports for the main step of a screen and places for remote control replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Three exports of viewUnified2.so move to `SPEC_READY`: 3 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V1A | 98.96 % | 99.58 % |
| Exported C++ API | 99.80 % | 99.86 % |
| Overall viewUnified2.so | 98.07 % | 98.08 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_product_main_replay --evidence E3700025 --write    # replay, ledger, shard
python -m tools.research.viewunified2_product_main_replay --evidence E3700025 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_product_main_replay --evidence E3700025 --check    # no firmware needed
```

Ledger: [`product-main-replay.json`](../viewunified2-map/product-main-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### `ViewBaseProduct::ProductMain(state, layout)`

Every screen handles these events in the same way. All other events go to virtual functions `0xC8`, `0xEC`, `0xF4` and `0xF0` of
the screen, and event 0x11FFF001 also to `0x120`.

- Six events between 0xF01 and 0xF0A move the highlight with `UpdateHighlightPos` in direction 0, 2, 4, 6, 8 or 9.
- Event 0xF0B works on the setting in value 3. The table of camera settings answers six questions about it, which become bits 1 to
  0x20 of a state. The state goes to the log with `view_test_blog`. If value 4 is 8 to 15, the table `0x2F3082` chooses one of the
  virtual functions `0x3C`, `0x40`, `0x44`, `0x48` and `0x4C` of the settings.
- Event 0xF0C calls `0x3EF7B8` for kind 0. For kind 1 it calls `0x3F435C`, which changes one byte of the table of model features,
  writes the table to backup and saves everything (read from the code, not run). This looks like a command for tests.
- Event 0xF0D writes `/tmp/view_vdf.bin` (kind 1, not run) or reads it (kind 2) through `CmnViewAfDraw`.
- Event 0x11014003 follows a change of the layout mode.

### The other two

- `ViewBaseProduct::setConfig(config)` is `ViewBase::setConfig`.
- `CmnViewRemoteUtil::requestNewCoordinatesDuringMovement(screen)` goes through the current menu of the remote helper. For each item
  that `0x32C540` accepts it adds kind 3, a place from `0x330E08` and state 0 to three lists. If there are entries, the lists go to
  a model as parameters 0x103, 0x104 and 0x105 with request 4. Otherwise the parameters are deleted.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 138 of 138 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- `ProductMain` ran on the four original screens of E3700019 with 33 events each, the remote helper with its first menu of 90
  items and with an item without a menu.
- As in E3700013, a call that the rule does not list fails the case.
- Five rules were made wrong on purpose (directions swapped, state bits swapped, two actions swapped, places kept as zero,
  request sent without places). All were rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- Not run: kind 1 of the events 0xF0C and 0xF0D, because the harness has no storage to write to, and the branch of event 0x11014003
  that leaves the viewfinder in layout mode 7.
- The replay of event 0xF0B compares the arguments that the rule lists. It would not notice an extra argument.
- The events were made with the original constructors. No event loop ran, and no real camera took part.
- What sends the events 0xF01 to 0xF0D was not established.
