# E2400006 - libObj.so O9R: four sprite getters and the layer lookup replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of libObj.so move to `SPEC_READY`: 5 from `LOCATED`.

| Part | Before | After |
| --- | ---: | ---: |
| O9R | 93.14 % | 93.15 % |
| Exported C++ API | 94.10 % | 94.30 % |
| Overall libObj.so | 96.55 % | 96.59 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.libobj_widget_replay --evidence E2400006 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_replay --evidence E2400006 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_replay --evidence E2400006 --check    # no firmware needed
```

Ledger: [`sprite-lookup-replay.json`](../libobj-map/sprite-lookup-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- For a rectangle of a sprite (layout in [E2400005](2400005-libobj-sprite-replay.md)), `getRectWidth`, `getRectHeight` and `getRectColorResID` return the stored word. `getRectColor`
  returns the address of the color.
- `WidgetSystem::getLayer(id)` returns the layer with that id, or 0.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 28 of 28 cases passed.
- For each case a rule in the tool predicts the return value and every byte that changes. The replay compares that with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.

## Assumptions and limits

- The stand-ins of [E2400005](2400005-libobj-sprite-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- Not run: a rectangle index past the capacity, the warning for an unset color id, and a layer that reports itself deleted.
