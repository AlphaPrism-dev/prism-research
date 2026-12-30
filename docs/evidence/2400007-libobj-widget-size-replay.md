# E2400007 - libObj.so O1C: nine panel, size and index layout exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Nine exports of libObj.so move to `SPEC_READY`: 9 from `LOCATED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1C | 92.96 % | 94.33 % |
| Exported C++ API | 94.30 % | 94.66 % |
| Overall libObj.so | 96.59 % | 96.66 % |

## Inputs and command

The inputs are those of [E3700003](3700003-viewunified2-orientation-af-setters-and-resets-replay.md).

```
python -m tools.research.libobj_widget_replay --evidence E2400007 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_replay --evidence E2400007 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_replay --evidence E2400007 --check    # no firmware needed
```

Ledger: [`widget-size-replay.json`](../libobj-map/widget-size-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### Panel

The sprite at `+0x15C` has five rectangles: 0 = middle, 1 = top, 2 = bottom, 3 = left, 4 = right.
`setColorDirect` colors the middle and `setEdgeColorDirect` the other four. `setEdgeSize(w, h)`
stores top, bottom, left and right at `+0x1EC..+0x1F8`. If the panel has a size, each value is
limited to the panel, and bottom and right give way if two edges overlap. Top and bottom span the
full width; left and right fill the height between them. An edge of size 0 keeps its old rectangle.

### Sizes and layouts

- `GEN_Histogram::setHistoSize` (sprite `+0x160`, count at `+0x15C`) and `GEN_Lines::setLineNum`
  (sprite `+0x15C`, count at `+0x1EC`) store the count and call
  `Widget::initSprite`.
- `GEN_CacheInsImg::setSize` ignores a negative size. Otherwise it sets the widget size and stretches
  rectangle 0 of the sprite at `+0x164` over it.
- `GEN_QRCode::setSize` always sets the widget size and stores it at `+0x1EC` and `+0x1F4`. The
  sprite at `+0x15C` follows only if both values are 0 or more.
- `GEN_Index` and `GEN_IndexTp::setIndexLayout(columns, rows)` store the grid at `+0x318`, `+0x31C`,
  `+0x510` and `+0x514`. The gaps at `+0x324` and `+0x328` become width / columns and height / rows
  in whole pixels.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 140 of 140 cases passed.
- For each case a rule in the tool predicts the return value and every byte that changes. The replay compares that with all
  writable library memory and the heap, so an unexpected write also fails. The stack is excluded.

## Assumptions and limits

- The stand-ins of [E2400005](2400005-libobj-sprite-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- No image was loaded into the cached image and no code into the QR widget.
