# E2400010 - libObj.so O9R: widget search and two parameter list exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Three exports of libObj.so move to `SPEC_READY`: 2 from `LOCATED` and 1 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O9R | 93.15 % | 93.15 % |
| Exported C++ API | 95.04 % | 95.14 % |
| Overall libObj.so | 96.74 % | 96.76 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.libobj_widget_state_replay --evidence E2400010 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_state_replay --evidence E2400010 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_state_replay --evidence E2400010 --check    # no firmware needed
```

Ledger: [`parameter-list-replay.json`](../libobj-map/parameter-list-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `WidgetSystem::getWidget(id)` searches all layers and their child widgets for the id at `+0x24`, and
  returns the widget or 0.
- `ParamList::get(key, type)` returns the last added parameter with that key and type, or 0. If the byte
  behind `+0x10` is set, the list is first sorted by type and key, then searched by halving.
- `ParamList::clear()` destroys every parameter, empties the list and resets its counter to 1.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 83 of 83 cases passed.
- For each case a rule in the tool predicts the return value and every byte that changes. The replay compares that with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.

## Assumptions and limits

- The stand-ins of [E2400005](2400005-libobj-sprite-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness set the search flag of the parameter lists directly.
- Not run: a widget that reports itself deleted. Sorting a list with two equal entries was not tested.
