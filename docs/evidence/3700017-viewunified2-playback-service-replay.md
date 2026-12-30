# E3700017 - viewUnified2.so V2E: four playback exports with the caution service replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Four exports of viewUnified2.so move to `SPEC_READY`: 4 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| V2E | 98.37 % | 99.30 % |
| Exported C++ API | 99.00 % | 99.08 % |
| Overall viewUnified2.so | 97.90 % | 97.91 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.viewunified2_playback_service_replay --evidence E3700017 --write    # replay, ledger, shard
python -m tools.research.viewunified2_playback_service_replay --evidence E3700017 --replay   # replay, compare with ledger
python -m tools.research.viewunified2_playback_service_replay --evidence E3700017 --check    # no firmware needed
```

Ledger: [`playback-service-replay.json`](../viewunified2-map/playback-service-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

### The camera's services start from their own code

The original start-up routines build the caution service (`libObj+0x3FF4F8`) and the configuration (`initializeConfig`).
Both ask the program loader for parts of CautionConfig.so, libObj.so and viewUnified2.so. The harness answers for libraries
that the process already holds.

### The exports

- `CmnViewPbProtect::setCustomProtect()` protects the shown image with request 0xD13 to the playback model, or shows a
  message through `SvcCautionIF::SetTrigger(message, 1, 1)`. The checks run in this order: model busy (`0x2F4248`): message
  0xA45; possible (`0x2F4152`): request; simulated recording (`0x2F4030`): 0x249; message of setting 0xA4, if there is one;
  `0x2F419A`: 0x10C2; else 0xA45.
- `CmnViewPbRating::setCustomRating()` works the same way with request 0xD12 and one parameter (0x11FFFE6B = 1). The messages
  are 0x249 for a simulated recording, that of setting 0x219, or 0x10BA.
- `ACT_FolderView::WidgetUpdateSync()` sets byte `+0x1D8`, asks two models with `0x4E13F8` until one answers, and clears it, as
  in [E3700007](3700007-viewunified2-playback-icon-replay.md).
- `PAS_GridListCalendar::setContentList(list)` hands the list to the calendar at `+0x1D8`, redraws with `0x56A59C` and sets byte
  `+0xB68`. While that byte is set, it does nothing.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 20 of 20 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The playback states are: free, busy, and a medium that reports state 200. The folder view was run for three kinds, with
  and without playback.
- As in E3700013, a call that the rule does not list fails the case.
- Four rules were made wrong on purpose (wrong message, parameter left out, list taken twice, byte left set). All were
  rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- New stand-ins: `dlopen` and `dlsym` answer only for libraries that are already in the process. The updater also has a
  ModelCautionConfig.so, which the caution service asks for; it was not loaded and is reported as missing. The text log and
  the touch panel service do not run, so their queues do not exist. Semaphores follow the contract of E0020 for one thread.
- The harness stored the model answers. The calendar got an empty list.
- Not run: a simulated recording and a setting without a message. What the messages say was not looked up.
