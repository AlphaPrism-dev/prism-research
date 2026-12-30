# E2400018 - libObj.so O9R: four caution service exports and the configuration replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of libObj.so move to `SPEC_READY`: 5 from `LOCATED`.

| Part | Before | After |
| --- | ---: | ---: |
| O9R | 93.16 % | 93.17 % |
| Exported C++ API | 96.80 % | 97.00 % |
| Overall libObj.so | 97.11 % | 97.15 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_service_replay --evidence E2400018 --write    # replay, ledger, shard
python -m tools.research.libobj_service_replay --evidence E2400018 --replay   # replay, compare with ledger
python -m tools.research.libobj_service_replay --evidence E2400018 --check    # no firmware needed
```

Ledger: [`caution-service-replay.json`](../libobj-map/caution-service-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

- `SvcCautionIF::SetTrigger(message, on, now)`, `SetFactor(factor, on)`, `IsCautionHit(message)` and `IsCautionInvalid()` hand
  their arguments to virtual functions `0x10`, `0x18`, `0x30` and `0x24` of the one caution service, whose address is in the word
  behind `libObj+0x136F1F8`, and return its answer.
- `initializeConfig()` builds the configuration, an object of 0x18 bytes, with `0x3FD794` and publishes it at `0x13EF1C4`. The
  constructor loads three parts: the model configuration of libObj.so, the view configuration of viewUnified2.so and the model
  tree of libObj.so.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 45 of 45 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The service was asked about messages 0x249, 0xA45 and 0x10BA, before and after message 0xA45 was set.
- As in E3700013, a call that the rule does not list fails the case.
- One rule was made wrong on purpose (factor sent as trigger) and was rejected.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- New stand-ins: `dlopen` and `dlsym` answer only for libraries that are already in the process. The updater also has a
  ModelCautionConfig.so, which the caution service asks for; it was not loaded and is reported as missing. The text log and
  the touch panel service do not run, so their queues do not exist. Semaphores follow the contract of E0020 for one thread.
- What the service does with a message was not described. `initializeConfig` was run a second time, after the start-up had
  already done it once.
- Not run: a failed construction of the configuration.
