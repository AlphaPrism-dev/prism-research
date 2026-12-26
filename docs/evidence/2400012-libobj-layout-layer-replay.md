# E2400012 - libObj.so O1B: seven widget update, layer creation and font exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Seven exports of libObj.so move to `SPEC_READY`: 2 from `LOCATED` and 5 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B | 95.90 % | 96.75 % |
| Exported C++ API | 95.47 % | 95.66 % |
| Overall libObj.so | 96.83 % | 96.87 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_widget_steps_replay --evidence E2400012 --write    # replay, ledger, shard
python -m tools.research.libobj_widget_steps_replay --evidence E2400012 --replay   # replay, compare with ledger
python -m tools.research.libobj_widget_steps_replay --evidence E2400012 --check    # no firmware needed
```

Ledger: [`layout-layer-replay.json`](../libobj-map/layout-layer-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `Widget::reset` releases the capture of all four pointers if the system has word `+0x520` set.
- `LayoutableWidgetBase::widgetUpdate` and `checkAndHandleDirtyEvent` run the update and the dirty handlers.
- `AppWidgetBase::widgetUserTest(params)` calls virtual function `0xE0` and `0x3FED92`, and nothing for a null list.
- `WidgetSystem::createLayer(id)` builds a 0x3C-byte layer. `TextLayout::registerFontFaceFile` passes its arguments
  on to the font engine.
- `Sprite::setRectColorResID` refuses -1, else it stores the colour number and redraws on a change.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 55 of 55 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- Seven rules of the tool, for this record and E2400013 and E2400014, were made wrong on purpose. Six were rejected at
  once. The seventh is described in E2400014.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- The harness wrote the dirty and pointer fields.
- Not run: an invalid rectangle number, a missing font engine, and the handler for a widget that answers yes to virtual
  function `0x178`.
- `registerFontFaceFile` ran with a file name that does not exist. No font was loaded.
