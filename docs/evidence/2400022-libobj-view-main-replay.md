# E2400022 - libObj.so O1B: four exports that load and run a screen and serve its widgets replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Four exports of libObj.so move to `SPEC_READY`: 4 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B | 98.96 % | 99.35 % |
| Exported C++ API | 97.46 % | 97.54 % |
| Overall libObj.so | 97.25 % | 97.27 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_view_main_replay --evidence E2400022 --write    # replay, ledger, shard
python -m tools.research.libobj_view_main_replay --evidence E2400022 --replay   # replay, compare with ledger
python -m tools.research.libobj_view_main_replay --evidence E2400022 --check    # no firmware needed
```

Ledger: [`view-main-replay.json`](../libobj-map/view-main-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### Screens

- `ViewBase::onLoad()` chooses the state in which a screen opens. If field `+4` is -10, the screen was not loaded before: virtual
  function `0xA0` names a model and a state, `0x3EC048` follows, and virtual function `0xA4` tells whether the screen can open. If
  not, the state becomes -1 and the caution from virtual function `0xC0` is shown. The state goes to `+0x64`. A screen that was
  loaded before starts with the state from `+0x64`, which virtual function `0xA8` may change.
- `ViewBase::Main(state, layout)` handles the event at `+0x14` with `0x3EDC7C`. If the answer is 1, virtual function `0x90` chooses
  what comes next. `0x3EBF38` ends the step in all cases. Event 0x11012001 with the number of this screen in parameter 0x21 first
  calls `0x3F6768`.

### Widgets

- `LayoutableWidgetBase::callBindUpdate(change, params)` tells the parent about a change with virtual function `0x128`, but only if
  the parent has user widget type 2 and bind type 1. In the method tables of viewUnified2.so and libObj.so, only `PAS_NodeBind` and
  `PAS_BarScroll` have a bind type of their own, 1 and 3. The parameters are deleted in all cases.
- `~LayoutableWidgetBase()` deletes the event list at `+0x160`, gives the color format back if `+0x184` is not 0, deletes the events
  that wait at `+0x188`, and ends with the base class.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 51 of 51 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The screen exports ran on the four original screens of E3700019, each with the original configuration (`getConfig`, `setConfig`).
- As in E3700013, a call that the rule does not list fails the case.
- Five rules were made wrong on purpose (state always kept, loaded screen treated as new, event for the screen not handed on,
  every parent told, waiting events not deleted). All were rejected where the change makes a difference. The fourth passed at
  first, because the parent had another widget type; a parent of type 2 without bind type was added.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- Not run in `onLoad`: a screen that names a model (first answer of virtual function `0xA0` not -1). None of the four does.
- Fields `+4` and `+0x64` of a loaded screen were written by the harness. The events were made with the original constructors.
- No event loop ran. `Main` was called once for each event.
