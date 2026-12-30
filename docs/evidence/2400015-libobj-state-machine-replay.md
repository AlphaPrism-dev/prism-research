# E2400015 - libObj.so O9R: two state machines, a timer and a layout notice replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Four exports of libObj.so move to `SPEC_READY`: 2 from `LOCATED` and 2 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O9R | 93.15 % | 93.16 % |
| Exported C++ API | 96.38 % | 96.50 % |
| Overall libObj.so | 97.02 % | 97.05 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_state_machine_replay --evidence E2400015 --write    # replay, ledger, shard
python -m tools.research.libobj_state_machine_replay --evidence E2400015 --replay   # replay, compare with ledger
python -m tools.research.libobj_state_machine_replay --evidence E2400015 --check    # no firmware needed
```

Ledger: [`state-machine-replay.json`](../libobj-map/state-machine-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### State machines

`StateMgr` and `StatMgr` keep the state at `+0x08`, a list of tables at `+0x0C`, two locks at `+0x18` and `+0x1C` and a depth at
`+0x20`. A table cell has its row count at `+0x08` and its rows at `+0x0C`. A row holds, as words: state, event, guard, action,
chooser, next state. `StatMgr` has one more word, a detail, after the event; -1 fits every detail.

`ChangeState(event, ...)` takes the lock, raises the depth and looks for a row with the current state and event.

- A guard that returns 0 refuses the row. The search then goes on in the same cell, but not in the next one, and the event
  still counts as handled.
- Else the action runs. The chooser, if there is one, gives the next state; otherwise the row does. The new state is stored
  under the second lock.
- The result is 1 for a handled event and 0 otherwise. An unhandled event, and a call from inside another `ChangeState`,
  are reported to the debug monitor.

### Other

- `TimerManager::add(when, callback, argument)` locks its list, unless word `+0x20` is set, adds a timer with `0x8400F2` and
  returns it. Without a time or callback the result is 0.
- `View::beginLayoutChanging()` hands its fields `+0x24` and `+0x18` to `0x844902`.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 61 of 61 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The replay also fails if an export calls a routine that its rule does not list, as in E3700013.
- Five rules were made wrong on purpose (search goes on after a refused row, detail ignored, action after the new state,
  nested call not reported, timer list left locked). All were rejected where the change makes a difference. The last one had
  passed before the new check of unlisted calls existed.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote the state tables. Their guards, actions and choosers are small functions of libObj.so that return 0, 1 or
  an argument. No table of the camera was used.
- The queue of the debug monitor was built by its original constructor, but `MonDrv::Init` was not run, because it opens the
  serial port. The process id is a constant of the harness.
- Not run: adding a timer from another process, which wakes the owner through a pipe.
