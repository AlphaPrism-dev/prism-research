# E2400009 - libObj.so O1B: six widget mode, layer, hit-test and pointer exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Six exports of libObj.so move to `SPEC_READY`: 6 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B | 95.33 % | 95.90 % |
| Exported C++ API | 94.91 % | 95.04 % |
| Overall libObj.so | 96.72 % | 96.74 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.libobj_widget_state_replay --evidence E2400009 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_state_replay --evidence E2400009 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_state_replay --evidence E2400009 --check    # no firmware needed
```

Ledger: [`widget-state-replay.json`](../libobj-map/widget-state-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

A widget has a tree node at `+0x04` and a graphics element at `+0x30`. Both keep next, previous and
parent links at node offsets `+0x04`, `+0x08` and `+0x0C`. The low two bits of the last two are flags;
bit 1 of `+0x08` means visible.

- `Widget::setMode(mode)` stores the mode byte at `+0x21`. Mode 3 hides the element, every other mode
  shows it. An unchanged mode does nothing.
- `Widget::setLayerID(id)` takes both nodes out of their lists and appends them to those of the layer
  with that id.
- `Layer::setActive(on)` marks the whole 640 x 480 output as changed and shows or hides the layer.
- The element holds its local position at `+0x1C` and scale at `+0x24`. When it is stale (bit 0 of
  `+0x18`), the world position at `+0x2C` becomes `parent + local * parent scale`, the world scale at
  `+0x34` the product of both scales, and the rectangle at `+0x60` is cut to the parent's.
- `Widget::isHit(point)` tests that rectangle, grown by four signed 16-bit margins at `+0x130` (left,
  top, right, bottom). Left and top edges are inside, right and bottom edges are outside. An empty
  rectangle is never hit.
- `Widget::calcLocalMousePos(n)` reads the 16-bit position pair of pointer n at `0x4A8 + 0x14 * n` of
  the widget system and returns `(position - world position) / scale`, or 0 for a scale of 0.
- `AppWidgetBase::setArenaID(id)` stores the byte at `+0x154` of the widget and all its own children.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 248 of 248 cases passed.
- For each case a rule in the tool predicts the return value and every byte that changes. The replay compares that with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.

## Assumptions and limits

- The stand-ins of [E2400005](2400005-libobj-sprite-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote some states directly: scale, hit margins and pointer positions. The cases prove what the exports
  do with these values, not when the camera uses them.
- Not run: the reset of child widgets in `setMode`, the empty id in `setLayerID`, and widget classes with their own hit
  test.
