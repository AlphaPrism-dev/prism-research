# E2400023 - libObj.so O9R: three exports that keep overlays in step with the screen replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Three exports of libObj.so move to `SPEC_READY`: 2 from `LOCATED` and 1 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O9R | 93.17 % | 93.18 % |
| Exported C++ API | 97.54 % | 97.64 % |
| Overall libObj.so | 97.27 % | 97.29 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_overlay_replay --evidence E2400023 --write    # replay, ledger, shard
python -m tools.research.libobj_overlay_replay --evidence E2400023 --replay   # replay, compare with ledger
python -m tools.research.libobj_overlay_replay --evidence E2400023 --check    # no firmware needed
```

Ledger: [`overlay-replay.json`](../libobj-map/overlay-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `LkmIconguide::notifyCloseLayout(widget, layer)` runs when a layout closes. It forgets the guide of another layer
  (`clearResID`), keeps the new layer at `+0x24` and follows the parents of the widget up to the top. Of all open layouts it takes
  the one with this top widget and calls virtual function `0x134` of each widget in it.
- `LkmLineout::reqestForceLineoutRect(layer, line, on, x, y, ...)` stores a request in a row of 0x1C bytes at `+0x18`. The line is
  held back (word 1 of the row) if a layer above its own is visible and its state in the list at `+0x0C` is not 3, or if field
  `+0x10` is 2. If it is not held back, virtual functions `0x20` and `0x1C` draw or remove it. A request with `on` = 0 frees the row.
- `CautionRsrcMgrIF::GetResource(caution, kind)` asks the manager that `0x3CC05C` creates. The manager looks the caution up in
  CautionRsrcConfig.so. Of the tested numbers, cautions 0xA45 and 0xE7E have a resource of kind 1.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 80 of 80 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The icon guide ran with two real menus that were opened as in E2400016, with their top widgets and with widgets inside them.
- The line drawer and the icon guide are the classes of viewUnified2.so, built by their constructors `0x3FFA24` and `0x4095E8`.
- As in E3700013, a call that the rule does not list fails the case.
- Five rules were made wrong on purpose (widgets of all layouts told, guide always forgotten, own layer holds the line back,
  invisible layers hold it back, caution and kind swapped). All were rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- CautionRsrcConfig.so of the same firmware is loaded as one more library for this record. Its SHA-256 is pinned in the tool
  (`ef4efa090db135ad8c82d50f6153b080afd5b9699f29cc725903741b70d116c0`).
- The number of layers (4), their visibility and the states in the list were set by the harness.
- The names of the last four numbers of a line request were not established. They look like the corners of an area.
- Nothing was drawn on a display.
