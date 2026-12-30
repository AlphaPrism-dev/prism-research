# E2400005 - libObj.so O1B: six sprite rectangle and layer order setters replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Six exports of libObj.so move to `SPEC_READY`: 5 from `LOCATED` and 1 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B | 94.33 % | 95.33 % |
| Exported C++ API | 93.87 % | 94.10 % |
| Overall libObj.so | 96.50 % | 96.55 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.libobj_widget_replay --evidence E2400005 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_replay --evidence E2400005 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_replay --evidence E2400005 --check    # no firmware needed
```

Ledger: [`sprite-replay.json`](../libobj-map/sprite-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

A sprite holds an array of 0x2C-byte rectangles at `+0x88`, a current count at `+0x8C` and a
capacity at `+0x8E` (both 16-bit).

| Rectangle offset | Content |
| --- | --- |
| `+0x00`, `+0x04` | position (float) |
| `+0x08`, `+0x0C` | width, height (float) |
| `+0x10`, `+0x14` | position inside the image (float) |
| `+0x18`, `+0x1C` | size inside the image (float) |
| `+0x20` | flags: 1 = image is stretched, 2 = image is tiled, 4 = tiling requested |
| `+0x22` | color, four bytes |
| `+0x28` | color resource id, -1 = none |

- `setCurRectNum`, `setRectPos` and `setRectColor` write only if the value changes. `setRectSize`
  sets both sizes and clears flag 1.
- A change to a visible sprite also clears byte `+0x224` of the graphics engine.
- `Widget::initSprite(sprite, n)` allocates n rectangles, copies the old ones that fit, fills the
  rest with white and id -1, and sets count and capacity to n. On first use it also links the
  sprite below the widget's inner element at `+0xB0`.
- `LayerBase::moveLast` moves the layer's list node to the end of the widget system's layer list.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 169 of 169 cases passed.
- For each case a rule in the tool predicts the return value and every byte that changes. The replay compares that with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.
- The first run disagreed in the default rectangle color. The rule was corrected from the constant at `0xFE4A70`.

## Assumptions and limits

- The harness stands in for the display driver object behind `0x13EF7D8`. It only reports 640 x 480, the size libObj.so
  asks for at `0x600F94`. The graphics engine creator was stopped at its last step, the OpenGL state setup at `0x642858`.
  Nothing was drawn, and how the widgets look on the camera was not established.
- The harness creates the core object behind `0x13EF810` with the original initializer `0x641220`, and `clock_gettime`
  returns a constant time.
- Before each case the harness sets graphics-engine byte `+0x224` to 1, so that clearing it is visible.
- The host-service and rolled-back-constructor limits of E3700002 also apply.
- Not run: the error path for a rectangle index past the capacity.
