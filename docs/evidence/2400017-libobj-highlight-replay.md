# E2400017 - libObj.so O2D: six exports of the highlight manager replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Six exports of libObj.so move to `SPEC_READY`: 6 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O2D | 94.16 % | 97.66 % |
| Exported C++ API | 96.67 % | 96.80 % |
| Overall libObj.so | 97.08 % | 97.11 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_layout_replay --evidence E2400017 --write    # replay, ledger, shard
python -m tools.research.libobj_layout_replay --evidence E2400017 --replay   # replay, compare with ledger
python -m tools.research.libobj_layout_replay --evidence E2400017 --check    # no firmware needed
```

Ledger: [`highlight-replay.json`](../libobj-map/highlight-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

The highlight manager moves the selection in menus. viewUnified2.so creates it (`0x3F53A1`) and its tables (`0x3F55C9`). It
follows several layouts at once. Fields of the manager:

| Offset | Content |
| --- | --- |
| `+0x08`, `+0x0C` | table of up to 150 items of 0x2C bytes, and their count |
| `+0x10` | index of the chosen item, -1 = none |
| `+0x14` | the frame, a widget |
| `+0x18` | one row of 0x20 bytes for each followed layout ("surface") |
| `+0x1C` | the current surface |

A row holds group, layout, widget, item, kind, a byte "the widget drew it" and a word for the way of drawing (1 = active, 3 =
in the background). An item entry holds widget, item and the area.

- `setHighlightLayout(surface, group, layout, kind)` logs its arguments. Kind 1 closes the surface through
  `notifyCloseLayout`. A layout that is already followed by this or the current surface changes nothing. A higher surface
  becomes the current one, and the old one is redrawn as background. Then the default item is chosen.
- `getHighlightInfoTable(surface)` empties the table and asks every shown widget of the layout whether it has items (virtual
  function `0x17C`), how many (`0x180`) and where (`0x184`). The two menus have six items each.
- `updateHighlightPos(surface, key)`: keys 0, 2, 4 and 6 choose the neighbour that virtual function `0x20` finds; key 8 calls
  `0x188` of the widget with 1 and key 9 with 0. Other keys do nothing. Then the beep function `0x34` is called.
- `updateTarget(surface)` finds the widget of the chosen item and its area. An item that draws itself gets the way of drawing
  through `0x18C`; the frame is placed there but stays hidden.
- `updateHighlightInfo(surface)` lists the items again and looks the chosen one up; a lost item gives way to the default.
  `setDefaultHighlightPos(surface)` chooses the default and updates.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 336 of 336 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The states are: nothing followed, one of three original layouts, two menus at once, a chosen widget that does not exist,
  a layout that does not exist and an item that was not drawn yet. The 11 key numbers 0 to 10 were tried on two surfaces.
- As in E3700013, a call that the rule does not list fails the case.
- Six rules were made wrong on purpose (hidden widgets listed, own drawing not marked, frame shown for own drawing, press and
  release swapped, drawing state of the lower layout, lost item kept). All were rejected where the change makes a difference.
  "Own drawing not marked" passed at first, because the mark was already set in every state. A state without the mark was
  added, the rule was then rejected, and all cases were run again.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness chose 4 surfaces and changed the widget, group number or drawing mark in three states.
- Not run: an item that leaves the drawing of its frame to the manager, because all items of the 16 opened layouts that have
  items draw themselves; a widget list entry without a widget; more than 149 items.
- The names "press", "background" and "frame" follow the calls. How this looks on the camera was not established.
