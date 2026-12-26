# E2400025 - libObj.so O9R: five exports that suspend, resume and close the wired remote and the dials replayed

Date: 2026-12-24

Offline Unicorn replay of packaged ILCE-6400 2.00 updater files. No camera, USB, network or live memory capture was
used. Five exports of libObj.so move to `SPEC_READY`: 3 from `LOCATED` and 2 from `DECOMPILED`.

| Part | Before | After |
| --- | ---: | ---: |
| O9R | 93.20 % | 93.21 % |
| Exported C++ API | 98.01 % | 98.17 % |
| Overall libObj.so | 97.36 % | 97.40 % |

## Inputs and command

The inputs are those of [E3700010](3700010-viewunified2-pas-widget-replay.md).

```
python -m tools.research.libobj_dial_service_replay --evidence E2400025 --write    # replay, ledger, shard
python -m tools.research.libobj_dial_service_replay --evidence E2400025 --replay   # replay, compare with ledger
python -m tools.research.libobj_dial_service_replay --evidence E2400025 --check    # no firmware needed
```

Ledger: [`dial-service-replay.json`](../libobj-map/dial-service-replay.json). It lists every address, the case count, and the bytes of each
export that no case executed.

## Observed

The wired remote (`InfraLanc`) and the dials (`InfraDial`) each have one shared service object, like the services of E2400024.

- `infra_lanc_sus` and `infra_lanc_res` get the service, call its virtual function `8` (suspend) or `0xC` (resume) and give it back.
  They write nothing to the trace log themselves.
- `infra_dial_res` does the same with virtual function `0x18` and writes two lines to the trace log. Its argument only goes there.
- `InfraLanc::ReleaseInstance` takes lock 0x11982D3 without a time limit and counts one user less. If the count is then 0 or below
  and the service exists, it deletes the service. A count below 0 stays.
- `infra_lanc_exit` deletes the service without looking at the number of users, clears the pointer and the count, and takes no lock.

If nobody uses a service, suspend and resume open it for the call and close it again.

## Replay

- All widgets and objects come from their original constructors. No Sony function was replaced.
- 29 of 29 cases passed.
- The harness runs the listed steps one by one from the same state with the original routines, undoes them, and runs the
  export. The export must make the same calls in the same order with the same arguments. All writable library memory and
  the heap must match byte for byte, without the stack.
- The original code opened both services. Cases have no user, one, two, and one after a suspend. `ReleaseInstance` also ran with a
  count of 0, set by hand, while the service was open.
- As in E3700013, a call that the rule does not list fails the case.
- Four rules were made wrong on purpose (resume for suspend, count cleared, exit that only gives back, dial suspend for resume).
  All were rejected where the change makes a difference.

## Assumptions and limits

- The rules cover how the exports use other routines, not what these routines do inside.
- The stand-ins of [E3700007](3700007-viewunified2-playback-icon-replay.md) apply. Nothing was drawn, and how this looks on the camera was not established.
- No driver ran, as in E2400024. The harness answered the timer queue 0x910040 in the layout of E0041 and E2747. The numbers of the
  event queues are its own choice, and no timer ever ended.
- No second thread ran, so the end of the worker threads is not shown.
- The replay compares the arguments that the rule lists. It would not notice an extra argument.
- What the virtual functions do inside is not a claim.
