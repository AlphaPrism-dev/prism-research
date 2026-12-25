# E2400019 - libObj.so O1B: six view and drop exports replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Six exports of libObj.so move to `SPEC_READY`: 6 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O1B | 97.52 % | 98.10 % |
| Exported C++ API | 97.00 % | 97.13 % |
| Overall libObj.so | 97.15 % | 97.18 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_service_replay --evidence E2400019 --write    # replay, ledger, shard
python -m tools.research.libobj_service_replay --evidence E2400019 --replay   # replay, compare with ledger
python -m tools.research.libobj_service_replay --evidence E2400019 --check    # no firmware needed
```

Ledger: [`view-input-replay.json`](../libobj-map/view-input-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### Views

- `ViewBase::setCautionTrigger(message, on)`: a view with byte `+0xE4` set reports to the whole camera with
  `SvcCautionIF::SetTrigger(message, 1, on)`. Any other view reports for its own surface with `0x3FF0C8` and its halfwords
  `+0xE6` and `+0xE8`; message 0xFFFF is then ignored.
- `ViewBase::enableCaution(message, on)` calls `0x3FF124`.
- `ViewBase::setConfig(config)` copies eight answers of the application's configuration to `+0x5C`, `+0x60`, `+0x68`, `+0x6C`,
  `+0x70`, `+0x7C`, `+0x98` and `+0x9C`.

### Widgets

- `Widget::findDropReceiveWidget(point, kind, data)` converts the point to the screen and searches the widget there (`0x5F1B44`),
  without the sender itself. The found widget is asked through virtual function `0x9C`. On an open menu the search found the
  menu tiles.
- `Widget::drop(point, target, kind, data)` converts the point to the target, asks it, and calls virtual function `0x98` only if
  it agrees. The question holds sender, place, kind and data.
- All 485 widget method tables of the two libraries use the default answer `sys_isDropReceiveWidget`, which is always 0. So
  no widget of this updater accepts a drop.
- `AppWidgetBase::__onDumpElementProperty(list)` calls virtual function `0xF0`.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 59 of 59 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The point search ran without a menu and on an original menu whose layer takes input, at six points.
- As in E3700013, a call that the rule does not list fails the case.
- Three rules were made wrong on purpose (own surface ignored, two fields swapped, empty question). All were rejected where
  the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- New stand-ins: `dlopen` and `dlsym` answer only for libraries that are already in the process. The updater also has a
  ModelCautionConfig.so, which the caution service asks for; it was not loaded and is reported as missing. The text log and
  the touch panel service do not run, so their queues do not exist. Semaphores follow the contract of E0020 for one thread.
- The harness set byte `+0xE4` and the two halfwords of the view.
- Not run: a target that accepts the drop, because no class does, and a found widget that reports itself deleted.
- The names "kind" and "data" follow the types of the arguments.
