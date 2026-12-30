# E2400021 - libObj.so O1B: nine exports of the screen base class and the input service replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Nine exports of libObj.so move to `SPEC_READY`: 9 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B | 98.10 % | 98.96 % |
| Exported C++ API | 97.26 % | 97.46 % |
| Overall libObj.so | 97.21 % | 97.25 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_view_base_replay --evidence E2400021 --write    # replay, ledger, shard
python -m tools.research.libobj_view_base_replay --evidence E2400021 --replay   # replay, compare with ledger
python -m tools.research.libobj_view_base_replay --evidence E2400021 --check    # no firmware needed
```

Ledger: [`view-base-replay.json`](../libobj-map/view-base-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### Screens

- `ViewBase::Constructor(answer)` starts a screen: `0x3EC056`, the screen's own set-up in virtual function `0xB4`, and then the event
  filter at `+0x28` gets the number 0x13000000 + 0x1000 * the number of the screen. `Destructor()` calls virtual function `0xB8` and
  `0x3EC0C8`, which withdraws the cautions of the screen.
- `isNeedTransformToFuncEvent()` and the two `transformToFuncEvent` exports ask virtual function `0xC4` which table of key meanings
  the screen uses, and hand it to `0x3D01D0`, `0x3D037C` or `0x3D0334`. So the same key can mean something else on each screen.

### Input

- `InputService::pushFilterEvent(event)` works under semaphore 0x107035E. A function of the application may take the event over;
  without one it goes into the queue at `+0x0C`. Then all queued events are sent with `0x3E775A`, and `0x3E7768` wakes the main loop.
- `callback_direct(source, record)` hands a record of the input driver to `0x3D2B7C` and restarts the timer of the power-saving
  mode. `callback_direct_not_user_operation_and_not_reload_mss` does the same without the timer.
- `callback_mode_dial(source, record)` calls `0x3D1FF0` under semaphore 0x1070360.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 61 of 61 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The screen exports ran on the four original screens of E3700019, with four event numbers. The input exports ran with four
  driver records and one event.
- As in E3700013, a call that the rule does not list fails the case.
- Four rules were made wrong on purpose (screen number shifted wrongly, key table ignored, timer not restarted, lock left
  held). All were rejected where the change makes a difference. The wrong shift passed at first, because all screens had
  number 0; a state with another number was added.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The input service was built with its original constructor `libObj+0x3D0708` and registered as `0x3D3D38` does it. The second
  half of that routine was not run, because it opens the drivers of buttons and dials.
- New stand-in: the one byte with which the event manager wakes the main loop is accepted. No main loop ran.
- The driver records were made by the harness. No function of the application filtered an event.
